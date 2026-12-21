from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Machine, Part
from apps.formbuilder.models import DynamicForm
from apps.formbuilder.services import duplicate_form, find_forms_by_scan


class ScanLookupTests(TestCase):
    def setUp(self):
        self.form = DynamicForm.objects.create(
            title="Check list de processo", slug="cl-010p2", scan_code="  rcf0030a0180 |  010p2 "
        )

    def test_code_is_normalized_on_save(self):
        self.assertEqual(self.form.scan_code, "RCF0030A0180 | 010P2")

    def test_exact_code(self):
        self.assertEqual(find_forms_by_scan("RCF0030A0180 | 010P2"), [self.form])
        self.assertEqual(find_forms_by_scan(" rcf0030a0180  |  010p2\t"), [self.form])

    def test_code_inside_longer_text(self):
        # QR com mais dados (revisão, endereço do PLM): o código aparece dentro do texto
        self.assertEqual(find_forms_by_scan("https://plm/doc?id=RCF0030A0180 | 010P2&rev=02"), [self.form])

    def test_short_codes_are_not_searched_inside_text(self):
        DynamicForm.objects.create(title="Curto", slug="curto", scan_code="10")
        self.assertEqual(find_forms_by_scan("OP 010P2"), [])

    def test_inactive_and_empty_codes_are_ignored(self):
        DynamicForm.objects.create(title="Inativo", slug="inativo", scan_code="XYZ-1", is_active=False)
        DynamicForm.objects.create(title="Sem código", slug="sem-codigo")
        self.assertEqual(find_forms_by_scan("XYZ-1"), [])
        self.assertEqual(find_forms_by_scan("   "), [])

    def test_duplicate_does_not_copy_code(self):
        self.assertEqual(duplicate_form(self.form).scan_code, "")


class ScanViewTests(TestCase):
    def setUp(self):
        self.url = reverse("submissions:scan")
        self.part = Part.objects.create(code="RCF0030A0180")
        self.machine = Machine.objects.create(code="JM 668")
        self.form = DynamicForm.objects.create(
            title="Check list de processo", slug="cl-010p2", scan_code="RCF0030A0180 | 010P2",
            part=self.part, machine=self.machine,
        )

    def test_page_without_code(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Abrir formulário pelo QR code")
        self.assertContains(response, 'capture="environment"')
        self.assertContains(response, "vendor/jsqr/jsQR.js")

    def test_one_form_opens_directly(self):
        response = self.client.get(self.url, {"codigo": "RCF0030A0180 | 010P2"})
        self.assertRedirects(response, "/f/cl-010p2/")

    def test_several_forms_are_listed(self):
        DynamicForm.objects.create(title="Check list de setup", slug="setup-010p2", scan_code="RCF0030A0180 | 010P2")
        response = self.client.get(self.url, {"codigo": "rcf0030a0180 | 010p2"})
        self.assertContains(response, "Escolha o formulário")
        self.assertContains(response, 'href="/f/cl-010p2/"')
        self.assertContains(response, 'href="/f/setup-010p2/"')
        # Peças e máquinas ocultas por enquanto. Para reativar, descomente.
        # self.assertContains(response, "RCF0030A0180 · JM 668")

    def test_unknown_code_shows_text_read(self):
        response = self.client.get(self.url, {"codigo": "ABC <b>123</b>"})
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Nenhum formulário para este QR code", status_code=404)
        self.assertContains(response, "ABC &lt;b&gt;123&lt;/b&gt;", status_code=404)

    def test_qr_with_own_form_address(self):
        response = self.client.get(self.url, {"codigo": "http://testserver/f/cl-010p2/?maquina=JM-668"})
        self.assertRedirects(response, "/f/cl-010p2/?maquina=JM-668", fetch_redirect_response=False)

    def test_other_sites_are_not_followed(self):
        for text in ["http://evil.example/f/cl-010p2/", "http://testserver/admin/", "javascript:alert(1)"]:
            response = self.client.get(self.url, {"codigo": text})
            self.assertEqual(response.status_code, 404, text)

    def test_message_page_links_back_to_scanner(self):
        response = self.client.post("/f/cl-010p2/", {})
        self.assertRedirects(response, "/f/cl-010p2/done/")
        self.assertContains(self.client.get("/f/cl-010p2/done/"), 'href="/ler/"')
