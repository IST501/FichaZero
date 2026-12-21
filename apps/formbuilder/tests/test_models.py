from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.formbuilder.models import DynamicForm, FormField
from apps.formbuilder.services import duplicate_form


class FormFieldConfigTests(TestCase):
    def setUp(self):
        self.form = DynamicForm.objects.create(title="Registration", slug="registration")

    def assert_invalid(self, **kwargs):
        with self.assertRaises(ValidationError):
            FormField(form=self.form, label="X", name="x", **kwargs).full_clean()

    def test_select_requires_options(self):
        self.assert_invalid(field_type="select")

    def test_limits(self):
        self.assert_invalid(field_type="integer", min_value="10", max_value="5")
        self.assert_invalid(field_type="integer", min_value="abc")
        self.assert_invalid(field_type="decimal", min_value="abc")
        self.assert_invalid(field_type="date", min_value="31/12/2026")

    def test_invalid_regex(self):
        self.assert_invalid(field_type="text", regex="(")


class DuplicateFormTests(TestCase):
    def test_copies_form_and_fields(self):
        form = DynamicForm.objects.create(title="Registration", slug="registration")
        FormField.objects.create(form=form, label="Name", name="name")

        first, second = duplicate_form(form), duplicate_form(form)

        self.assertEqual([first.slug, second.slug], ["registration-copy", "registration-copy-2"])
        for item in (form, first, second):
            self.assertEqual(item.fields.count(), 1)


class ConformityTests(TestCase):
    def setUp(self):
        form = DynamicForm.objects.create(title="Checklist", slug="checklist")
        self.field = FormField.objects.create(
            form=form, label="Proteções", name="guards", field_type="conformity"
        )

    def test_fixed_options_without_config(self):
        self.field.full_clean()
        self.assertEqual(self.field.get_options(), ["C", "NC", "NA"])
        choices = self.field.build_form_field().choices
        self.assertEqual([label for _value, label in choices], ["Conforme", "Não conforme", "N/A"])


class DynamicFormDefaultsTests(TestCase):
    def test_display_mode_follows_pdf(self):
        without_pdf = DynamicForm.objects.create(title="A", slug="a")
        with_pdf = DynamicForm.objects.create(title="B", slug="b", pdf="forms/pdfs/b.pdf")
        chosen = DynamicForm.objects.create(
            title="C", slug="c", pdf="forms/pdfs/c.pdf", display_mode="screen"
        )
        self.assertEqual(without_pdf.display_mode, "screen")
        self.assertEqual(with_pdf.display_mode, "pdf")
        self.assertEqual(chosen.display_mode, "screen")
