from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.formbuilder.models import DynamicForm, FormField
from apps.submissions.models import Submission

User = get_user_model()

FIELDS = [
    {"field_type": "text", "name": "name", "required": True, "max_length": 10},
    {"field_type": "email", "name": "email"},
    {"field_type": "integer", "name": "age", "min_value": "18", "max_value": "99"},
    {"field_type": "decimal", "name": "amount"},
    {"field_type": "date", "name": "date", "min_value": "2026-01-01"},
    {"field_type": "select", "name": "sector", "options": "Production\nQuality"},
    {"field_type": "checkboxes", "name": "shifts", "options": "1º\n2º\n3º"},
    {"field_type": "yes_no", "name": "accept", "required": True},
    {"field_type": "cpf", "name": "cpf"},
    {"field_type": "long_text", "name": "notes"},
    {"field_type": "radio", "name": "size", "options": "S\nL"},
]


class SubmissionFlowTests(TestCase):
    def setUp(self):
        self.form = DynamicForm.objects.create(title="Registration", slug="registration")
        for order, field in enumerate(FIELDS, start=1):
            FormField.objects.create(form=self.form, order=order, label=field["name"], **field)
        self.url = self.form.get_absolute_url()

    def get_data(self, **overrides):
        return {
            "name": "Ana",
            "email": "ana@example.com",
            "age": "30",
            "amount": "10,5",
            "date": "2026-05-10",
            "sector": "Quality",
            "shifts": ["1º", "3º"],
            "accept": "on",
            "cpf": "529.982.247-25",
            **overrides,
        }

    def login_admin(self):
        self.client.force_login(User.objects.create_superuser("adm", "a@example.com", "x"))

    def test_get(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Registration")
        self.assertContains(response, 'maxlength="10"')

    def test_valid_submission(self):
        response = self.client.post(self.url, self.get_data(), follow=True)
        self.assertRedirects(response, reverse("submissions:submit_done", args=[self.form.slug]))
        self.assertContains(response, "Obrigado")
        data = Submission.objects.get().data
        self.assertEqual(data["amount"], "10.5")
        self.assertEqual(data["shifts"], ["1º", "3º"])
        self.assertEqual(data["accept"], "Sim")

    def test_decimal_formats(self):
        for value, expected in [("10.5", "10.5"), ("1.234,56", "1234.56"), ("7", "7")]:
            with self.subTest(value=value):
                Submission.objects.all().delete()
                self.client.post(self.url, self.get_data(amount=value))
                self.assertEqual(Submission.objects.get().data["amount"], expected)

    def test_invalid_submission(self):
        invalid = {
            "name": "x" * 11,
            "age": "10",
            "sector": "Other",
            "cpf": "111.111.111-11",
            "date": "2025-01-01",
            "accept": "",
        }
        response = self.client.post(self.url, self.get_data(**invalid))
        self.assertFalse(Submission.objects.exists())
        for field in invalid:
            self.assertIn(field, response.context["form"].errors)

    def test_closed_form(self):
        DynamicForm.objects.update(is_active=False)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_login_and_single_submission(self):
        DynamicForm.objects.update(login_required=True, one_submission_per_user=True)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(User.objects.create_user("ana"))
        self.client.post(self.url, self.get_data())
        self.assertContains(self.client.get(self.url), "já respondeu")

    def test_export(self):
        self.client.post(self.url, self.get_data())
        xlsx, csv, pdf = (
            reverse("submissions:export", args=[self.form.pk, file_format])
            for file_format in ("xlsx", "csv", "pdf")
        )
        self.assertEqual(self.client.get(xlsx).status_code, 302)  # sem login
        self.login_admin()
        self.assertEqual(self.client.get(xlsx).status_code, 200)
        self.assertIn("1º, 3º", self.client.get(csv).content.decode("utf-8-sig"))
        self.assertEqual(self.client.get(pdf).status_code, 404)

    def test_admin_pages(self):
        self.client.post(self.url, self.get_data())
        self.login_admin()
        urls = [
            reverse("admin:formbuilder_dynamicform_changelist"),
            reverse("admin:formbuilder_dynamicform_change", args=[self.form.pk]),
            reverse("admin:submissions_submission_changelist"),
            reverse("admin:submissions_submission_change", args=[Submission.objects.get().pk]),
            reverse("admin:accounts_user_changelist"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
