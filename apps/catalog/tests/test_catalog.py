from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from unittest import skip

from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Machine, Part
from apps.formbuilder.models import DynamicForm


class CatalogModelTests(TestCase):
    def test_codes_are_normalized(self):
        machine = Machine.objects.create(code="  jm   668 ")
        self.assertEqual(machine.code, "JM 668")
        self.assertEqual(str(machine), "JM 668")
        part = Part.objects.create(code="rcf0030a0180", name="Corpo do Canister FCA 341")
        self.assertEqual(str(part), "RCF0030A0180 — Corpo do Canister FCA 341")

    def test_same_code_written_differently_is_duplicate(self):
        Machine.objects.create(code="JM 668")
        with self.assertRaises(ValidationError) as error:
            Machine(code="jm  668").full_clean()
        self.assertIn("code", error.exception.message_dict)

    def test_used_items_cannot_be_deleted(self):
        part = Part.objects.create(code="RCF0030A0180")
        DynamicForm.objects.create(title="Check list", slug="check", part=part)
        with self.assertRaises(ProtectedError):
            part.delete()


@skip("Peças e máquinas ocultas no admin por enquanto (o código do QR faz a vinculação)")
class CatalogAdminTests(TestCase):
    def setUp(self):
        self.part = Part.objects.create(code="RCF0030A0180", name="Corpo do Canister", customer="S-RIKO")
        self.machine = Machine.objects.create(code="JM 668", location="Injetora")
        self.other_machine = Machine.objects.create(code="JM 700")
        self.form = DynamicForm.objects.create(
            title="Check list de processo", slug="cl-jm668", part=self.part, machine=self.machine
        )
        DynamicForm.objects.create(title="Sem peça", slug="sem-peca")
        self.client.force_login(get_user_model().objects.create_superuser("adm", "a@example.com", "x"))

    def test_pages_render(self):
        for name in ["part", "machine"]:
            for page in ["changelist", "add"]:
                response = self.client.get(reverse(f"admin:catalog_{name}_{page}"))
                self.assertEqual(response.status_code, 200, (name, page))
        response = self.client.get(reverse("admin:catalog_part_change", args=[self.part.pk]))
        self.assertContains(response, "RCF0030A0180")

    def test_list_counts_forms_and_links_to_them(self):
        response = self.client.get(reverse("admin:catalog_machine_changelist"))
        forms_url = reverse("admin:formbuilder_dynamicform_changelist")
        self.assertContains(response, f'href="{forms_url}?machine__id__exact={self.machine.pk}">1</a>', html=False)
        self.assertContains(response, f"?machine={self.machine.pk}")

        response = self.client.get(forms_url, {"machine__id__exact": self.machine.pk})
        self.assertEqual([form.title for form in response.context["cl"].result_list], ["Check list de processo"])
        self.assertContains(response, "RCF0030A0180 · JM 668")

    def test_search_forms_by_part_number(self):
        url = reverse("admin:formbuilder_dynamicform_changelist")
        response = self.client.get(url, {"q": "rcf0030"})
        self.assertEqual([form.title for form in response.context["cl"].result_list], ["Check list de processo"])

    def test_new_form_comes_with_part_and_machine(self):
        url = reverse("admin:formbuilder_dynamicform_add")
        response = self.client.get(url, {"part": self.part.pk, "machine": self.machine.pk})
        form = response.context["adminform"].form
        self.assertEqual(form.initial["part"], str(self.part.pk))
        self.assertEqual(form.initial["machine"], str(self.machine.pk))

    def test_autocomplete_hides_inactive(self):
        self.other_machine.is_active = False
        self.other_machine.save()
        response = self.client.get(reverse("admin:autocomplete"), {
            "app_label": "formbuilder", "model_name": "dynamicform", "field_name": "machine", "term": "JM",
        })
        self.assertEqual([item["text"] for item in response.json()["results"]], ["JM 668"])
        # Na própria lista de máquinas, os inativos continuam aparecendo
        response = self.client.get(reverse("admin:catalog_machine_changelist"), {"q": "JM"})
        self.assertEqual(len(response.context["cl"].result_list), 2)

    def test_duplicate_keeps_part_and_machine(self):
        self.client.post(reverse("admin:formbuilder_dynamicform_duplicate", args=[self.form.pk]))
        copy = DynamicForm.objects.get(slug="cl-jm668-copy")
        self.assertEqual((copy.part, copy.machine), (self.part, self.machine))
