from django import forms


class SubmissionForm(forms.Form):
    """Formulário público montado a partir dos campos cadastrados."""

    def __init__(self, *args, dynamic_form, **kwargs):
        super().__init__(*args, **kwargs)
        self.dynamic_fields = list(dynamic_form.fields.prefetch_related("regions"))
        for field in self.dynamic_fields:
            self.fields[field.name] = field.build_form_field()

    def get_serialized_data(self):
        return {
            field.name: field.type_handler.serialize(self.cleaned_data.get(field.name))
            for field in self.dynamic_fields
        }
