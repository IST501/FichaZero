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
