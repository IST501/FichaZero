from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from apps.formbuilder.models import DynamicForm, FormField
from apps.submissions.models import Submission

User = get_user_model()


class AdminPagesTests(TestCase):
    def setUp(self):
        self.form = DynamicForm.objects.create(title="Checklist", slug="checklist")
        FormField.objects.create(form=self.form, label="Nome", name="nome")
        self.submission = Submission.objects.create(form=self.form, data={"nome": "Ana"})
        self.superuser = User.objects.create_superuser("adm", "a@example.com", "x")

    def test_dashboard(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("admin:index"))
        self.assertContains(response, "Checklist")
        self.assertContains(response, "1 campo, 1 resposta")
        self.assertEqual(response.context["today_count"], 1)

    def test_dashboard_lists_newest_form_first(self):
        DynamicForm.objects.create(title="Mais novo", slug="mais-novo")
        self.client.force_login(self.superuser)
        forms = self.client.get(reverse("admin:index")).context["forms"]
        self.assertEqual([form.title for form in forms], ["Mais novo", "Checklist"])

    def test_dashboard_query_count_does_not_grow(self):
        self.client.force_login(self.superuser)
        url = reverse("admin:index")
        with self.assertNumQueries(8):
            self.client.get(url)
        for number in range(5):
            DynamicForm.objects.create(title=f"Outro {number}", slug=f"outro-{number}")
        with self.assertNumQueries(8):
            self.client.get(url)

    def test_dashboard_respects_permissions(self):
        user = User.objects.create_user("staff", password="x", is_staff=True)
        self.client.force_login(user)
        response = self.client.get(reverse("admin:index"))
        self.assertNotContains(response, "Checklist")

        user.user_permissions.add(Permission.objects.get(codename="view_dynamicform"))
        response = self.client.get(reverse("admin:index"))
        self.assertContains(response, "Checklist")
        self.assertNotContains(response, "Últimas respostas")
        self.assertNotContains(response, "Novo formulário")

    def test_pages_render(self):
        self.client.force_login(self.superuser)
        model_pages = ["changelist", "add"]
        object_pages = ["change", "delete", "history"]
        urls = [reverse(f"admin:formbuilder_dynamicform_{page}") for page in model_pages]
        urls += [
            reverse(f"admin:formbuilder_dynamicform_{page}", args=[self.form.pk])
            for page in object_pages
        ]
        urls += [
            reverse("admin:app_list", args=["formbuilder"]),
            reverse("admin:password_change"),
            reverse("admin:submissions_submission_changelist"),
            reverse("admin:submissions_submission_change", args=[self.submission.pk]),
            reverse("admin:accounts_user_changelist"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), "css/admin.css")

    def test_login_page(self):
        self.assertContains(self.client.get(reverse("admin:login")), "FichaZero")
