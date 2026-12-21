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


class DuplicateAndTableTests(TestCase):
    def setUp(self):
        self.form = DynamicForm.objects.create(title="Check list JM 668", slug="jm-668")
        FormField.objects.create(
            form=self.form, order=1, label="Pressão de injeção (P1)", name="p1",
            field_type="decimal", help_text="Especificado: 100 ± 20 bar", unit="bar",
        )
        FormField.objects.create(form=self.form, order=2, label="Ciclo", name="ciclo", field_type="decimal")
        self.client.force_login(User.objects.create_superuser("adm", "a@example.com", "x"))

    def test_duplicate_button_opens_inactive_copy(self):
        change = self.client.get(reverse("admin:formbuilder_dynamicform_change", args=[self.form.pk]))
        self.assertContains(change, "Duplicar")
        self.assertContains(change, "Editar campos em tabela")

        url = reverse("admin:formbuilder_dynamicform_duplicate", args=[self.form.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(DynamicForm.objects.count(), 1)

        response = self.client.post(url, follow=True)
        copy = DynamicForm.objects.exclude(pk=self.form.pk).get()
        self.assertRedirects(response, reverse("admin:formbuilder_dynamicform_change", args=[copy.pk]))
        self.assertContains(response, "Cópia criada")
        self.assertFalse(copy.is_active)
        self.assertTrue(DynamicForm.objects.get(pk=self.form.pk).is_active)
        self.assertEqual(
            list(copy.fields.values_list("name", "help_text")),
            [("p1", "Especificado: 100 ± 20 bar"), ("ciclo", "")],
        )

    def test_duplicate_requires_add_permission(self):
        user = User.objects.create_user("staff", password="x", is_staff=True)
        user.user_permissions.add(Permission.objects.get(codename="change_dynamicform"))
        self.client.force_login(user)
        url = reverse("admin:formbuilder_dynamicform_duplicate", args=[self.form.pk])
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(DynamicForm.objects.count(), 1)

    def table_data(self, changes=None):
        changes = changes or {}
        data = {"form-TOTAL_FORMS": 2, "form-INITIAL_FORMS": 2}
        for index, field in enumerate(self.form.fields.all()):
            row = {"id": field.pk, "section": "", "group": "", "label": field.label,
                   "help_text": field.help_text, "unit": field.unit}
            row.update(changes.get(index, {}))
            data.update({f"form-{index}-{key}": value for key, value in row.items()})
        return data

    def test_table_edits_all_fields(self):
        url = reverse("admin:formbuilder_dynamicform_fields", args=[self.form.pk])
        self.assertContains(self.client.get(url), "Especificado: 100 ± 20 bar")

        data = self.table_data({
            0: {"help_text": "Especificado: 120 ± 10 bar", "section": "Parâmetros"},
            1: {"help_text": "Especificado: 81 ± 2 s", "unit": "s"},
        })
        response = self.client.post(url, data)
        self.assertRedirects(response, reverse("admin:formbuilder_dynamicform_change", args=[self.form.pk]))
        self.assertEqual(
            list(self.form.fields.values_list("section", "help_text", "unit", "field_type")),
            [("Parâmetros", "Especificado: 120 ± 10 bar", "bar", "decimal"),
             ("", "Especificado: 81 ± 2 s", "s", "decimal")],
        )

    def test_table_saves_nothing_on_error(self):
        url = reverse("admin:formbuilder_dynamicform_fields", args=[self.form.pk])
        data = self.table_data({0: {"help_text": "novo"}, 1: {"label": ""}})
        response = self.client.post(url, data)
        self.assertContains(response, "Corrija as linhas marcadas")
        self.assertEqual(self.form.fields.get(name="p1").help_text, "Especificado: 100 ± 20 bar")

    def test_table_only_edits_this_form(self):
        other = DynamicForm.objects.create(title="Outro", slug="outro")
        foreign = FormField.objects.create(form=other, label="Alheio", name="alheio")
        url = reverse("admin:formbuilder_dynamicform_fields", args=[self.form.pk])
        data = self.table_data({0: {"id": foreign.pk, "label": "Invadido"}})
        self.client.post(url, data)
        foreign.refresh_from_db()
        self.assertEqual(foreign.label, "Alheio")
