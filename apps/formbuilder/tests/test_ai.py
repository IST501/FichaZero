import base64
import io
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.formbuilder import ai
from apps.formbuilder.models import DynamicForm, FormField
from apps.submissions.tests.test_pdf_forms import make_pdf

SUGGESTIONS = [
    {"section": "Identificação", "group": "", "label": "Máquina", "field_type": "text",
     "required": True, "help_text": "", "unit": "", "options": [], "max_length": 20,
     "is_context": True, "confidence": "alta"},
    {"section": "Verificações", "group": "Segurança", "label": "Proteções no lugar",
     "field_type": "conformity", "required": True, "help_text": "", "unit": "", "options": [],
     "max_length": None, "is_context": False, "confidence": "média"},
    {"section": "Parâmetros", "group": "", "label": "600 · Pressão de injeção (P1)",
     "field_type": "decimal", "required": False, "help_text": "Especificado: 1200 ± 100 bar",
     "unit": "bar", "options": [], "max_length": None, "is_context": False, "confidence": "alta"},
    {"section": "Verificações", "group": "", "label": "Momento da verificação",
     "field_type": "radio", "required": True, "help_text": "", "unit": "",
     "options": ["Início do turno", "Meio do turno"], "max_length": None, "is_context": False,
     "confidence": "baixa"},
]


class FakeClient:
    """Imita o cliente da Claude API: guarda o pedido e devolve a resposta combinada."""

    def __init__(self, fields=SUGGESTIONS, stop_reason="end_turn"):
        self.requests = []
        parsed = ai.Suggestion(fields=fields) if stop_reason == "end_turn" else None
        self.message = SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed)
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

    @contextmanager
    def stream(self, **request):
        self.requests.append(request)
        yield SimpleNamespace(get_final_message=lambda: self.message)


def rotated_photo():
    """Foto 3000×1500 marcada no EXIF para girar 90° (como sai do celular em pé)."""
    image = Image.new("RGB", (3000, 1500), "white")
    exif = Image.Exif()
    exif[0x0112] = 6
    output = io.BytesIO()
    image.save(output, format="JPEG", exif=exif)
    return output.getvalue()


@override_settings(FICHAZERO_AI_ENABLED=True, ANTHROPIC_API_KEY="test-key", FICHAZERO_AI_MODEL="modelo-teste")
class SuggestFieldsTests(TestCase):
    def setUp(self):
        self.form = DynamicForm.objects.create(title="Setup", slug="setup")
        FormField.objects.create(form=self.form, order=5, label="Já existe", name="maquina")
        self.url = reverse("admin:formbuilder_dynamicform_suggest", args=[self.form.pk])
        self.admin = get_user_model().objects.create_superuser("adm", "a@example.com", "x")
        self.client.force_login(self.admin)

    def analyze(self, upload, client=None):
        client = client or FakeClient()
        with mock.patch.object(ai, "_create_client", return_value=client):
            response = self.client.post(self.url, {"document": upload})
        return response, client

    def rows(self, overrides=None):
        """Dados da tabela de revisão como o navegador envia."""
        overrides = overrides or {}
        data = {"form-TOTAL_FORMS": len(SUGGESTIONS), "form-INITIAL_FORMS": 0}
        for index, field in enumerate(SUGGESTIONS):
            row = {**field, "include": "on", "options": "\n".join(field["options"]),
                   "max_length": field["max_length"] or "", "name": ""}
            row.update(overrides.get(index, {}))
            for key, value in row.items():
                if value is True:
                    value = "on"
                if value not in (False, None):
                    data[f"form-{index}-{key}"] = value
        return data

    def test_disabled_by_default(self):
        with override_settings(FICHAZERO_AI_ENABLED=False):
            change = self.client.get(reverse("admin:formbuilder_dynamicform_change", args=[self.form.pk]))
            self.assertNotContains(change, "Sugerir campos com IA")
            with mock.patch.object(ai, "_create_client") as create:
                self.assertEqual(self.client.get(self.url).status_code, 404)
                response = self.client.post(self.url, {"document": SimpleUploadedFile("f.pdf", make_pdf())})
                self.assertEqual(response.status_code, 404)
            create.assert_not_called()

    def test_without_key_explains_setup(self):
        with override_settings(ANTHROPIC_API_KEY=""):
            change = self.client.get(reverse("admin:formbuilder_dynamicform_change", args=[self.form.pk]))
            self.assertContains(change, "Sugerir campos com IA")
            response = self.client.get(self.url)
            self.assertContains(response, "ANTHROPIC_API_KEY")
            with mock.patch.object(ai, "_create_client") as create:
                self.client.post(self.url, {"document": SimpleUploadedFile("f.pdf", make_pdf())})
            create.assert_not_called()

    def test_pdf_goes_to_the_api_and_returns_review_table(self):
        response = self.client.get(self.url)
        self.assertContains(response, "provedor de IA")

        pdf = make_pdf()
        response, client = self.analyze(SimpleUploadedFile("ficha.pdf", pdf))
        request = client.requests[0]
        self.assertEqual(request["model"], "modelo-teste")
        self.assertIs(request["output_format"], ai.Suggestion)
        self.assertEqual(request["fallbacks"], "default")
        document = request["messages"][0]["content"][0]
        self.assertEqual(document["type"], "document")
        self.assertEqual(base64.b64decode(document["source"]["data"]), pdf)
        self.assertIn("Não copie a grade do papel", request["system"])

        # Nada é salvo antes da revisão
        self.assertEqual(self.form.fields.count(), 1)
        self.assertEqual(len(response.context["formset"].forms), 4)
        self.assertContains(response, "600 · Pressão de injeção (P1)")
        self.assertContains(response, 'class="low-confidence"', count=1)

    def test_uses_the_form_pdf(self):
        self.form.pdf = SimpleUploadedFile("c.pdf", make_pdf())
        self.form.save()
        with mock.patch.object(ai, "_create_client", return_value=FakeClient()) as create:
            self.client.post(self.url, {"use_form_pdf": "on"})
        self.assertEqual(len(create.return_value.requests), 1)

    def test_photo_is_rotated_and_reduced(self):
        _, client = self.analyze(SimpleUploadedFile("foto.jpg", rotated_photo()))
        block = client.requests[0]["messages"][0]["content"][0]
        self.assertEqual(block["type"], "image")
        image = Image.open(io.BytesIO(base64.b64decode(block["source"]["data"])))
        self.assertEqual(image.size, (1000, 2000))

    def test_invalid_upload_does_not_call_the_api(self):
        for upload in (SimpleUploadedFile("a.txt", b"oi"), SimpleUploadedFile("a.pdf", b"not a pdf"), None):
            with self.subTest(upload=upload), mock.patch.object(ai, "_create_client") as create:
                response = self.client.post(self.url, {"document": upload} if upload else {})
                create.assert_not_called()
                self.assertIsNone(response.context["formset"])

    def test_api_errors_are_shown(self):
        response, _ = self.analyze(
            SimpleUploadedFile("ficha.pdf", make_pdf()), FakeClient(stop_reason="refusal")
        )
        self.assertContains(response, "A IA não analisou este documento.")
        response, _ = self.analyze(
            SimpleUploadedFile("ficha.pdf", make_pdf()), FakeClient(stop_reason="max_tokens")
        )
        self.assertContains(response, "grande demais")

    def test_add_reviewed_fields(self):
        rows = self.rows({1: {"include": False}, 2: {"label": "Pressão P1"}})
        response = self.client.post(self.url, rows)
        self.assertRedirects(response, reverse("admin:formbuilder_dynamicform_change", args=[self.form.pk]))

        fields = list(self.form.fields.all())
        self.assertEqual(
            [(field.order, field.name) for field in fields],
            [(5, "maquina"), (6, "maquina_2"), (7, "pressao_p1"), (8, "momento_da_verificacao")],
        )
        machine, pressure, moment = fields[1:]
        self.assertTrue(machine.is_context)
        self.assertEqual(machine.max_length, 20)
        self.assertEqual((pressure.unit, pressure.field_type, pressure.max_length), ("bar", "decimal", None))
        self.assertEqual(moment.get_options(), ["Início do turno", "Meio do turno"])
        self.assertEqual(moment.section, "Verificações")

    def test_add_is_all_or_nothing(self):
        response = self.client.post(self.url, self.rows({3: {"options": ""}}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.form.fields.count(), 1)
        self.assertContains(response, "Informe as opções")

    def test_requires_change_permission(self):
        staff = get_user_model().objects.create_user("staff", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
