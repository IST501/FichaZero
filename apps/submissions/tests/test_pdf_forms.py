import base64
import io
import json
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from apps.formbuilder.models import DynamicForm, FieldRegion, FormField
from apps.formbuilder.services import duplicate_form, rebuild_pages
from apps.submissions.models import Submission

MEDIA_ROOT = tempfile.mkdtemp()


def make_pdf():
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(400, 400))
    canvas.drawString(20, 350, "Machine:")
    canvas.rect(100, 340, 200, 30)
    canvas.save()
    return buffer.getvalue()


def make_signature():
    buffer = io.BytesIO()
    Image.new("RGBA", (60, 20), (0, 0, 255, 128)).save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def region(x, option="", **overrides):
    return {
        "page": 1, "x": x, "y": 0.1, "width": 0.2, "height": 0.1, "option": option, **overrides
    }


FIELDS = [
    {"order": 1, "field_type": "text", "label": "Machine", "required": True, "regions": [region(0.1)]},
    {
        "order": 2,
        "field_type": "radio",
        "label": "Status",
        "options": "C\nNC",
        "regions": [region(0.4, "C"), region(0.6, "NC")],
    },
    {"order": 3, "field_type": "time", "label": "Start", "regions": [region(0.1, y=0.5)]},
    {"order": 4, "field_type": "signature", "label": "Signature", "regions": [region(0.4, y=0.5)]},
]


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class PdfFormTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.form = DynamicForm.objects.create(
            title="Checklist", slug="checklist", pdf=ContentFile(make_pdf(), name="c.pdf")
        )
        rebuild_pages(self.form)
        self.url = self.form.get_absolute_url()
        self.regions_url = reverse("admin:formbuilder_dynamicform_regions", args=[self.form.pk])
        self.admin = get_user_model().objects.create_superuser("adm", "a@example.com", "x")
        self.client.force_login(self.admin)

    def save_regions(self, fields, deleted=()):
        return self.client.post(
            self.regions_url,
            json.dumps({"fields": fields, "deleted": list(deleted)}),
            content_type="application/json",
        )

    def test_upload_creates_pages_and_rejects_invalid_files(self):
        data = {"title": "X", "slug": "x", "success_message": "ok",
                "fields-TOTAL_FORMS": 0, "fields-INITIAL_FORMS": 0}
        url = reverse("admin:formbuilder_dynamicform_add")
        bad = SimpleUploadedFile("bad.pdf", b"not a pdf")
        self.assertContains(self.client.post(url, {**data, "pdf": bad}), "não é um PDF válido")
        good = SimpleUploadedFile("good.pdf", make_pdf())
        self.assertEqual(self.client.post(url, {**data, "pdf": good}).status_code, 302)
        page = DynamicForm.objects.get(slug="x").pages.get()
        self.assertTrue(page.guides["horizontal"])
        self.assertEqual(page.guides["texts"][0][4], "Machine:")

    def test_editor_saves_fields_and_regions(self):
        self.assertEqual(self.client.get(self.regions_url).status_code, 200)
        response = self.save_regions(FIELDS)
        self.assertEqual(response.status_code, 200)
        saved = response.json()["fields"]
        self.assertEqual({f["name"] for f in saved}, {"machine", "status", "start", "signature"})
        # Salvar de novo não duplica; remover apaga o campo
        self.save_regions(saved[1:], deleted=[saved[0]["id"]])
        self.assertEqual(self.form.fields.count(), 3)

    def test_editor_errors_save_nothing(self):
        bad_region = {**FIELDS[0], "regions": [region(1.5)]}
        bad_page = {**FIELDS[0], "regions": [region(0.1, page=9)]}
        response = self.save_regions([FIELDS[0], bad_region, bad_page])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()["errors"]), {"1", "2"})
        self.assertFalse(FormField.objects.exists())

    def test_grouped_boxes_need_different_options(self):
        field = {**FIELDS[1], "regions": [region(0.4, "C"), region(0.6, "C")]}
        self.assertEqual(self.save_regions([field]).status_code, 400)

    def test_grouping_replaces_separate_fields(self):
        boxes = [
            {"order": i, "field_type": "yes_no", "label": label, "regions": [region(i / 10)]}
            for i, label in enumerate(["C", "NC", "NA"], start=1)
        ]
        first, *others = self.save_regions(boxes).json()["fields"]
        group = {
            **first,
            "field_type": "radio",
            "options": "C\nNC\nNA",
            "regions": [region(0.1, "C"), region(0.2, "NC"), region(0.3, "NA")],
        }
        self.save_regions([group], deleted=[field["id"] for field in others])
        field = self.form.fields.get()
        response = self.client.get(self.url)
        # O mesmo name nos três inputs é o que garante uma única escolha
        self.assertContains(response, f'type="radio" name="{field.name}"', count=3)
        # Enviar duas opções à força não passa a valer como duas
        self.client.post(self.url, {field.name: ["C", "NC"]})
        self.assertEqual(Submission.objects.get().data, {field.name: "NC"})

    def test_editor_cannot_change_fields_of_other_forms(self):
        other = DynamicForm.objects.create(title="O", slug="o")
        field = FormField.objects.create(form=other, label="A", name="a")
        self.save_regions([], deleted=[field.pk])
        response = self.save_regions([{**FIELDS[0], "id": field.pk}])
        self.assertEqual(response.status_code, 400)
        field.refresh_from_db()
        self.assertEqual(field.label, "A")

    def test_editor_requires_permission(self):
        staff = get_user_model().objects.create_user("staff", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.regions_url).status_code, 403)
        self.assertEqual(self.save_regions(FIELDS).status_code, 403)

    def test_operator_fills_in_and_admin_gets_pdf(self):
        self.save_regions(FIELDS)
        FormField.objects.create(form=self.form, label="No region", name="extra")
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(len(response.context["pages"][0]["regions"]), 5)
        self.assertEqual([f.name for f in response.context["unplaced"]], ["extra"])
        self.assertContains(self.client.post(self.url, {"status": "X"}), "Corrija os campos")

        answers = {"machine": "Injetora 12", "status": "NC", "start": "07:30",
                   "signature": make_signature()}
        self.assertEqual(self.client.post(self.url, answers).status_code, 302)
        submission = Submission.objects.get()
        self.assertEqual(submission.data["start"], "07:30")

        pdf_url = reverse("submissions:submission_pdf", args=[submission.pk])
        self.assertEqual(self.client.get(pdf_url).status_code, 302)  # sem login
        self.client.force_login(self.admin)
        text = PdfReader(io.BytesIO(self.client.get(pdf_url).content)).pages[0].extract_text()
        for expected in ("Machine:", "Injetora 12", "07:30"):
            self.assertIn(expected, text)

    def test_invalid_signature(self):
        self.save_regions(FIELDS)
        for value in ("abc", "data:image/png;base64,AAAA", "data:image/png;base64,é"):
            response = self.client.post(self.url, {"machine": "A", "signature": value})
            self.assertIn("signature", response.context["form"].errors)

    def test_page_image_follows_form_access(self):
        url = reverse("submissions:page_image", args=["checklist", 1])
        self.client.logout()
        response = self.client.get(url)
        self.assertTrue(b"".join(response.streaming_content).startswith(b"\x89PNG"))
        DynamicForm.objects.update(login_required=True)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_duplicate_copies_regions(self):
        self.save_regions(FIELDS)
        copy = duplicate_form(self.form)
        self.assertEqual(copy.pages.count(), 1)
        self.assertEqual(FieldRegion.objects.filter(field__form=copy).count(), 5)
        self.assertEqual(FieldRegion.objects.filter(field__form=self.form).count(), 5)

    def test_new_pdf_on_copy_keeps_regions(self):
        """Ficha de outra peça com o mesmo layout: troca o PDF da cópia e as regiões ficam."""
        self.save_regions(FIELDS)
        copy = duplicate_form(self.form)
        old_page = copy.pages.get()
        copy.pdf = ContentFile(make_pdf(), name="outra-peca.pdf")
        copy.save()
        rebuild_pages(copy)
        self.assertNotEqual(copy.pages.get().pk, old_page.pk)
        self.assertEqual(FieldRegion.objects.filter(field__form=copy).count(), 5)
        self.assertEqual(self.form.pages.get().image, old_page.image)
        self.assertNotEqual(self.form.pdf.name, copy.pdf.name)

    def test_conformity_on_pdf(self):
        field = {
            "order": 1,
            "field_type": "conformity",
            "label": "Proteções",
            "regions": [region(0.1, "C"), region(0.2, "NC"), region(0.3, "NA")],
        }
        wrong = {**field, "regions": [region(0.1, "C"), region(0.2, "Opção 2")]}
        self.assertEqual(self.save_regions([wrong]).status_code, 400)
        self.assertEqual(self.save_regions([field]).status_code, 200)

        name = self.form.fields.get().name
        response = self.client.get(self.url)
        self.assertContains(response, f'type="radio" name="{name}"', count=3)
        self.client.post(self.url, {name: "NC"})
        self.assertEqual(Submission.objects.get().data, {name: "NC"})

    def test_same_form_in_both_modes(self):
        self.save_regions(FIELDS)
        self.assertEqual(self.form.display_mode, "pdf")
        self.assertIn("pages", self.client.get(self.url).context)

        self.form.display_mode = "screen"
        self.form.save()
        response = self.client.get(self.url)
        self.assertNotIn("pages", response.context)
        answers = {"machine": "Injetora 12", "status": "C"}
        self.assertEqual(self.client.post(self.url, answers).status_code, 302)
        self.assertEqual(Submission.objects.get().data["status"], "C")
