from django import forms
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from .models import DynamicForm, FormField
from .pdf import validate_pdf

MAX_PDF_SIZE = 20 * 1024 * 1024


class DynamicFormAdminForm(forms.ModelForm):
    class Meta:
        model = DynamicForm
        fields = "__all__"
        # O admin mostra a ajuda como HTML: o "<link>" do model sumiria
        help_texts = {"slug": _("Endereço do formulário, depois de /f/. Ex.: checklist-torno")}

    def clean_pdf(self):
        pdf = self.cleaned_data["pdf"]
        if pdf and "pdf" in self.changed_data:
            if pdf.size > MAX_PDF_SIZE:
                raise forms.ValidationError(_("O PDF deve ter no máximo 20 MB."))
            validate_pdf(pdf.read())
            pdf.seek(0)
        return pdf


class RegionFieldForm(forms.ModelForm):
    """Valida um campo enviado pelo editor de regiões."""

    class Meta:
        model = FormField
        fields = [
            "order",
            "field_type",
            "label",
            "name",
            "help_text",
            "placeholder",
            "required",
            "min_length",
            "max_length",
            "min_value",
            "max_value",
            "options",
            "regex",
            "regex_message",
        ]

    def __init__(self, *args, form, used_names, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.form = form
        self.used_names = used_names
        self.fields["name"].required = False

    def clean_name(self):
        """Sem identificador informado, gera um a partir do rótulo."""
        name = self.cleaned_data["name"]
        if name:
            return name
        base = slugify(self.data.get("label", "")).replace("-", "_")[:40].strip("_")
        if not base or not base[0].isalpha():
            base = f"field_{base}".rstrip("_")
        candidate, number = base, 1
        while candidate in self.used_names:
            number += 1
            candidate = f"{base}_{number}"
        return candidate
