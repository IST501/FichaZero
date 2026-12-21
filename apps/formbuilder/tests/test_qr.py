from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Machine, Part
from apps.formbuilder import qr
from apps.formbuilder.models import DynamicForm

User = get_user_model()


class QrUrlTests(TestCase):
    def test_with_code_goes_through_scanner(self):
        form = DynamicForm.objects.create(title="CL", slug="cl", scan_code="RCF0030A0180 | 010P2")
        self.assertEqual(
            qr.get_qr_url(form, "http://fichazero.local"),
            "http://fichazero.local/ler/?codigo=RCF0030A0180+%7C+010P2",
        )

    def test_without_code_goes_to_form(self):
        form = DynamicForm.objects.create(title="CL", slug="cl")
        self.assertEqual(qr.get_qr_url(form, "http://fichazero.local"), "http://fichazero.local/f/cl/")

    def test_unstable_hosts(self):
        for url in ["http://192.168.0.50:8000", "http://localhost:8000", "http://127.0.0.1", "http://[::1]:8000"]:
            self.assertTrue(qr.is_unstable_host(url), url)
        self.assertFalse(qr.is_unstable_host("http://fichazero.empresa.local"))


class QrAdminTests(TestCase):
    def setUp(self):
        self.part = Part.objects.create(code="RCF0030A0180", name="Corpo do Canister")
        self.machine = Machine.objects.create(code="JM 668")
        self.form = DynamicForm.objects.create(
            title="Check list de processo", slug="cl-010p2", scan_code="RCF0030A0180 | 010P2",
            part=self.part, machine=self.machine,
        )
        self.url = reverse("admin:formbuilder_dynamicform_qr", args=[self.form.pk])
        self.client.force_login(User.objects.create_superuser("adm", "a@example.com", "x"))

    def test_page_shows_qr_and_link(self):
        change = self.client.get(reverse("admin:formbuilder_dynamicform_change", args=[self.form.pk]))
        self.assertContains(change, self.url)
        response = self.client.get(self.url)
        self.assertContains(response, "<svg")
        self.assertContains(response, "http://testserver/ler/?codigo=RCF0030A0180+%7C+010P2")
        self.assertContains(response, "o QR impresso continua valendo")
        # testserver não é IP: sem aviso de endereço instável, mas sugere fixar
        self.assertNotContains(response, "param de funcionar")
        self.assertContains(response, "FICHAZERO_PUBLIC_URL")

    @override_settings(FICHAZERO_PUBLIC_URL="http://fichazero.empresa.local/")
    def test_configured_address_is_used(self):
        response = self.client.get(self.url)
        self.assertContains(response, "http://fichazero.empresa.local/ler/?codigo=")
        self.assertNotContains(response, "FICHAZERO_PUBLIC_URL")

    @override_settings(ALLOWED_HOSTS=["192.168.0.50", "testserver"])
    def test_warnings(self):
        DynamicForm.objects.filter(pk=self.form.pk).update(scan_code="", is_active=False)
        response = self.client.get(self.url, HTTP_HOST="192.168.0.50:8000")
        self.assertContains(response, "http://192.168.0.50:8000/f/cl-010p2/")
        self.assertContains(response, "Sem “Código do QR code”")
        self.assertContains(response, "não está aceitando respostas")
        self.assertContains(response, "param de funcionar")

    def test_downloads(self):
        png = self.client.get(self.url, {"format": "png"})
        self.assertEqual(png["Content-Type"], "image/png")
        self.assertEqual(png["Content-Disposition"], 'attachment; filename="qr-cl-010p2.png"')
        self.assertTrue(png.content.startswith(b"\x89PNG"))
        svg = self.client.get(self.url, {"format": "svg"})
        self.assertEqual(svg["Content-Type"], "image/svg+xml")
        self.assertIn(b"<svg", svg.content)

    def test_label(self):
        response = self.client.get(self.url, {"label": "1"})
        self.assertContains(response, "<svg")
        self.assertContains(response, "RCF0030A0180 | 010P2")
        self.assertContains(response, "Check list de processo")
        # Peças e máquinas ocultas por enquanto. Para reativar, descomente.
        # self.assertContains(response, "Corpo do Canister")
        # self.assertContains(response, "JM 668")

    def test_view_permission_is_enough(self):
        user = User.objects.create_user("staff", password="x", is_staff=True)
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        user.user_permissions.add(Permission.objects.get(codename="view_dynamicform"))
        self.assertEqual(self.client.get(self.url).status_code, 200)
