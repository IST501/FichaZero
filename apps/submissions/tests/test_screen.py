from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.formbuilder.models import DynamicForm, FormField
from apps.submissions.models import Submission
from apps.submissions.screen_layout import option_tone

FIELDS = [
    {"section": "Identificação", "name": "machine", "label": "Máquina", "is_context": True, "required": True},
    {"section": "Identificação", "name": "mold", "label": "Molde", "is_context": True},
    {"section": "Identificação", "name": "reason", "label": "Motivo", "field_type": "select",
     "options": "Setup\nTroca de molde"},
    {"section": "Verificações", "name": "guards", "label": "Proteções", "group": "Segurança",
     "field_type": "conformity", "required": True},
    {"section": "Verificações", "name": "nozzle", "label": "Bico", "group": "Molde", "field_type": "conformity"},
    {"section": "Parâmetros", "name": "pressure", "label": "Pressão", "field_type": "decimal", "unit": "bar"},
    {"section": "Parâmetros", "name": "cycle", "label": "Ciclo", "field_type": "integer", "unit": "s"},
    {"section": "Primeira peça", "name": "first_part", "label": "Primeira peça", "field_type": "radio",
     "options": "Aprovado\nReprovado", "group": "Peça"},
    {"section": "Primeira peça", "name": "notes", "label": "Observação", "field_type": "long_text"},
]


class ScreenModeTests(TestCase):
    def setUp(self):
        self.form = DynamicForm.objects.create(title="Liberação", slug="liberacao")
        for order, field in enumerate(FIELDS, start=1):
            FormField.objects.create(form=self.form, order=order, **field)
        self.url = self.form.get_absolute_url()

    def test_steps_and_blocks(self):
        response = self.client.get(self.url)
        self.assertEqual(self.form.display_mode, "screen")
        self.assertTemplateUsed(response, "submissions/screen_form.html")
        sections = response.context["sections"]
        self.assertEqual(
            [section["title"] for section in sections],
            ["Identificação", "Verificações", "Parâmetros", "Primeira peça"],
        )
        self.assertEqual(
            [[block["kind"] for block in section["blocks"]] for section in sections],
            [["context", "pills"], ["check"], ["number"], ["check", "card"]],
        )
        # A aba "Envio" é gerada, não é uma etapa cadastrada
        self.assertContains(response, 'id="tab-send"')
        self.assertContains(response, 'role="tab"', count=5)
        # A lista suspensa vira botões, sem a opção vazia
        self.assertContains(response, 'type="radio" name="reason"', count=2)
        self.assertContains(response, 'inputmode="decimal"')
        self.assertContains(response, "Segurança")

    def test_option_tones(self):
        self.assertEqual(option_tone("C", "Conforme"), "ok")
        self.assertEqual(option_tone("NC", "Não conforme"), "nok")
        self.assertEqual(option_tone("NA", "N/A"), "neutral")
        self.assertEqual(option_tone("Reprovado", "Reprovado"), "nok")
        self.assertEqual(option_tone("Setup", "Setup"), "primary")

    def test_context_from_link_is_locked(self):
        response = self.client.get(f"{self.url}?machine=INJ-07&molde=M-214")
        self.assertContains(response, 'value="INJ-07"')
        self.assertContains(response, 'value="M-214"')  # pelo rótulo "Molde"
        self.assertContains(response, "Preenchido pelo QR code", count=2)
        chips = {chip["label"]: chip["value"] for chip in response.context["chips"]}
        self.assertEqual(chips, {"Máquina": "INJ-07", "Molde": "M-214"})

        # Alterar o campo travado não vale: fica o que veio no link
        data = {"machine": "OUTRA", "guards": "NC", "pressure": "1320,5", "first_part": "Aprovado"}
        response = self.client.post(f"{self.url}?machine=INJ-07", data)
        done = reverse("submissions:submit_done", args=[self.form.slug])
        self.assertRedirects(response, f"{done}?machine=INJ-07")
        submission = Submission.objects.get()
        self.assertEqual(submission.data["machine"], "INJ-07")
        self.assertEqual(submission.data["guards"], "NC")
        self.assertEqual(submission.data["pressure"], "1320.5")
        # A página final oferece preencher outra ficha da mesma máquina
        self.assertContains(self.client.get(f"{done}?machine=INJ-07"), f"{self.url}?machine=INJ-07")

    def test_errors_mark_the_steps(self):
        response = self.client.post(self.url, {"pressure": "abc"})
        self.assertFalse(Submission.objects.exists())
        flags = {section["title"]: section["has_error"] for section in response.context["sections"]}
        self.assertEqual(
            flags,
            {"Identificação": True, "Verificações": True, "Parâmetros": True, "Primeira peça": False},
        )
        self.assertContains(response, "data-error", count=3)

    def test_fields_without_section_and_operator_chip(self):
        other = DynamicForm.objects.create(title="Simples", slug="simples")
        FormField.objects.create(form=other, label="Nome", name="name")
        user = get_user_model().objects.create_user("op1042", first_name="Ana", last_name="Souza")
        self.client.force_login(user)
        response = self.client.get(other.get_absolute_url())
        self.assertEqual([section["title"] for section in response.context["sections"]], ["Geral"])
        self.assertEqual(response.context["chips"], [{"label": "Operador", "name": "", "value": "Ana Souza"}])
