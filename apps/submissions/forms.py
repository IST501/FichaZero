from django import forms
from django.utils import timezone


class SubmissionForm(forms.Form):
    """Formulário público montado a partir dos campos cadastrados."""

    def __init__(self, *args, dynamic_form, **kwargs):
        super().__init__(*args, **kwargs)
        self.dynamic_form = dynamic_form
        fields = list(dynamic_form.fields.prefetch_related("regions"))
        # Data, hora e responsável do registro: preenchidos no envio, não pelo operador
        self.automatic_fields = [field for field in fields if field.type_handler.is_automatic]
        self.dynamic_fields = [field for field in fields if not field.type_handler.is_automatic]
        for field in self.dynamic_fields:
            self.fields[field.name] = field.build_form_field()

    def get_serialized_data(self, user=None):
        data = {
            field.name: field.type_handler.serialize(self.cleaned_data.get(field.name))
            for field in self.dynamic_fields
        }
        moment = timezone.localtime()
        for field in self.automatic_fields:
            data[field.name] = field.type_handler.get_automatic_value(moment, user)
        return data
