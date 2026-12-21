import io
import shutil
import tempfile
from datetime import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db.models import RestrictedError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from pypdf import PdfReader

from apps.formbuilder.models import DynamicForm, FieldRegion, FormField
from apps.formbuilder.services import RegionsError, rebuild_pages, save_regions
from apps.submissions.models import Sheet, Submission
from apps.submissions.services import create_submission

from .test_pdf_forms import make_pdf

MEDIA_ROOT = tempfile.mkdtemp()
User = get_user_model()


def add_field(form, order, label, field_type="decimal", x=0.1, **extra):
    field = FormField.objects.create(
        form=form, order=order, label=label, name=f"f{order}", field_type=field_type, **extra
    )
    FieldRegion.objects.create(field=field, page=1, x=x, y=0.1 * order, width=0.1, height=0.05)
    return field


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class SheetTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.form = DynamicForm.objects.create(
            title="Check list", slug="check", pdf=ContentFile(make_pdf(), name="c.pdf"),
            sheet_columns=3, column_offsets=[0, 0.2, 0.4], login_required=True,
        )
        rebuild_pages(self.form)
        add_field(self.form, 1, "Pressão")
        add_field(self.form, 2, "Data", "auto_date")
        add_field(self.form, 3, "Hora", "auto_time")
        add_field(self.form, 4, "Responsável", "auto_user")
        self.user = User.objects.create_user("ana", password="x", first_name="Ana", last_name="Silva")
        self.client.force_login(self.user)
        self.url = self.form.get_absolute_url()

    def send(self, value, query=""):
        return self.client.post(f"{self.url}{query}", {"f1": value})

    # ---------- regras ----------
    def test_columns_fill_in_order_and_sheet_closes(self):
        for value in ["100", "101", "102", "103"]:
            self.send(value)
        sheets = list(Sheet.objects.order_by("number"))
        self.assertEqual([sheet.number for sheet in sheets], [1, 2])
        self.assertTrue(sheets[0].is_complete)
        self.assertFalse(sheets[1].is_complete)
        self.assertEqual(
            [(item.column, item.data["f1"]) for item in sheets[0].submissions.order_by("column")],
            [(1, "100"), (2, "101"), (3, "102")],
        )
        self.assertEqual(list(sheets[1].submissions.values_list("column", flat=True)), [1])

    def test_one_open_sheet_per_identification(self):
        FormField.objects.create(form=self.form, order=9, label="Máquina", name="maquina", is_context=True)
        self.send("100", "?maquina=JM-668")
        self.send("200", "?maquina=JM-700")
        self.send("101", "?maquina=JM-668")
        machine_668 = Sheet.objects.get(context={"maquina": "JM-668"})
        self.assertEqual(machine_668.submissions.count(), 2)
        self.assertEqual(Sheet.objects.get(context={"maquina": "JM-700"}).submissions.count(), 1)

    def test_automatic_fields_are_filled_on_submit(self):
        moment = timezone.make_aware(datetime(2026, 12, 21, 14, 35))
        with mock.patch("apps.submissions.forms.timezone.localtime", return_value=moment):
            # O operador não consegue mandar outro valor
            self.client.post(self.url, {"f1": "100", "f2": "2000-01-01", "f4": "Outra pessoa"})
        data = Submission.objects.get().data
        self.assertEqual((data["f2"], data["f3"], data["f4"]), ("2026-12-21", "14:35", "Ana Silva"))

    def test_forms_without_columns_have_no_sheets(self):
        form = DynamicForm.objects.create(title="Simples", slug="simples")
        submission = create_submission(form, {}, None, None, {})
        self.assertIsNone(submission.sheet)
        self.assertFalse(Sheet.objects.filter(form=form).exists())

    def test_records_are_protected(self):
        self.send("100")
        with self.assertRaises(RestrictedError):
            Sheet.objects.get().delete()
        # Apagar o formulário inteiro leva folhas e respostas juntas
        self.form.delete()
        self.assertFalse(Submission.objects.exists())

    # ---------- tela do operador ----------
    def test_operator_sees_previous_columns_locked(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Folha nova · preenchendo a coluna 1 de 3")

        self.send("100,5")
        response = self.client.get(self.url)
        self.assertContains(response, "Folha 1 · preenchendo a coluna 2 de 3")
        self.assertContains(response, 'class="pdf-filled" style="left:10.000%;top:10.000%')
        self.assertContains(response, "100,5")
        self.assertContains(response, "Ana Silva")
        # O campo editável está na coluna 2 (deslocado 20%)
        regions = [region for page in response.context["pages"] for region in page["regions"]]
        self.assertEqual([region["style"][:11] for region in regions], ["left:30.000"])
        self.assertNotIn("f2", response.context["form"].fields)

    def test_done_page_shows_column(self):
        self.send("100")
        response = self.client.get(reverse("submissions:submit_done", args=["check"]))
        self.assertContains(response, "Registrado na coluna 1 de 3 da folha 1.")
        self.send("101")
        self.send("102")
        response = self.client.get(reverse("submissions:submit_done", args=["check"]))
        self.assertContains(response, "Folha completa")

    # ---------- PDF ----------
    def test_sheet_pdf_has_all_columns(self):
        for value in ["100", "101"]:
            self.send(value)
        admin = User.objects.create_superuser("adm", "a@example.com", "x")
        self.client.force_login(admin)
        sheet = Sheet.objects.get()
        response = self.client.get(reverse("submissions:sheet_pdf", args=[sheet.pk]))
        self.assertEqual(response["Content-Type"], "application/pdf")
        positions = {}

        def visit(text, cm, tm, font, size):
            if text.strip():
                positions[text.strip()] = round(tm[4])

        PdfReader(io.BytesIO(response.content)).pages[0].extract_text(visitor_text=visit)
        page_width = 400
        # Cada valor na sua coluna: 1ª em 10% da largura, 2ª em 30%
        self.assertAlmostEqual(positions["100"], page_width * 0.1 + 2, delta=2)
        self.assertAlmostEqual(positions["101"], page_width * 0.3 + 2, delta=2)

        submission = sheet.submissions.get(column=2)
        single = self.client.get(reverse("submissions:submission_pdf", args=[submission.pk]))
        positions.clear()
        PdfReader(io.BytesIO(single.content)).pages[0].extract_text(visitor_text=visit)
        self.assertNotIn("100", positions)
        self.assertAlmostEqual(positions["101"], page_width * 0.3 + 2, delta=2)

    # ---------- admin ----------
    def test_admin_pages(self):
        self.send("100")
        self.client.force_login(User.objects.create_superuser("adm", "a@example.com", "x"))
        sheet = Sheet.objects.get()
        changelist = self.client.get(reverse("admin:submissions_sheet_changelist"))
        self.assertContains(changelist, "1 / 3 (em andamento)")
        detail = self.client.get(reverse("admin:submissions_sheet_change", args=[sheet.pk]))
        self.assertContains(detail, reverse("submissions:sheet_pdf", args=[sheet.pk]))
        submissions = self.client.get(reverse("admin:submissions_submission_changelist"))
        self.assertContains(submissions, "1 · 1")

    def test_admin_warns_when_responsible_has_no_login(self):
        self.client.force_login(User.objects.create_superuser("adm", "a@example.com", "x"))
        url = reverse("admin:formbuilder_dynamicform_change", args=[self.form.pk])
        self.assertNotContains(self.client.get(url), "ficará em branco")
        DynamicForm.objects.filter(pk=self.form.pk).update(login_required=False)
        self.assertContains(self.client.get(url), "ficará em branco")


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ColumnsConfigTests(TestCase):
    def setUp(self):
        self.form = DynamicForm.objects.create(title="CL", slug="cl", pdf=ContentFile(make_pdf(), name="c.pdf"))
        rebuild_pages(self.form)
        self.field = add_field(self.form, 1, "Pressão", x=0.5)
        self.fields_data = [{
            "id": self.field.pk, "order": 1, "field_type": "decimal", "label": "Pressão", "name": "f1",
            "regions": [{"page": 1, "x": 0.5, "y": 0.1, "width": 0.1, "height": 0.05, "option": ""}],
        }]

    def save(self, columns):
        try:
            save_regions(self.form, self.fields_data, [], columns)
        finally:
            self.form.refresh_from_db()

    def test_saves_columns(self):
        self.save({"count": 3, "offsets": [0.01, 0.1, 0.2]})
        self.assertEqual((self.form.sheet_columns, self.form.column_offsets), (3, [0.0, 0.1, 0.2]))
        self.save({"count": 1, "offsets": [0, 0.1]})
        self.assertEqual((self.form.sheet_columns, self.form.column_offsets), (1, []))

    def test_rejects_invalid_columns(self):
        from apps.formbuilder.services import ColumnsError

        for columns in [{"count": 0}, {"count": 40}, {"count": 3, "offsets": [0, 0.1]}, {"count": 2, "offsets": [0, "x"]}]:
            with self.assertRaises(ColumnsError, msg=columns):
                self.save(columns)
        # Coluna 3 fora da página (0,5 + 0,45 + 0,1 > 1): nada é salvo
        with self.assertRaises(ColumnsError):
            self.save({"count": 3, "offsets": [0, 0.2, 0.45]})
        self.assertEqual(self.form.sheet_columns, 1)

    def test_region_errors_keep_old_columns(self):
        self.fields_data[0]["label"] = ""
        with self.assertRaises(RegionsError):
            self.save({"count": 2, "offsets": [0, 0.1]})
        self.assertEqual(self.form.sheet_columns, 1)
