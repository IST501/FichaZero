from django import forms
from django.core.validators import FileExtensionValidator
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from . import field_types
from .models import DynamicForm, FormField
from .pdf import validate_pdf

MAX_PDF_SIZE = 20 * 1024 * 1024
MAX_UPLOAD_SIZE = 20 * 1024 * 1024
IMAGE_EXTENSIONS = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def make_field_name(label, used_names):
    """Identificador gerado a partir do rótulo, sem repetir os já usados."""
    base = slugify(label).replace("-", "_")[:40].strip("_")
    if not base or not base[0].isalpha():
        base = f"field_{base}".rstrip("_")
    candidate, number = base, 1
    while candidate in used_names:
        number += 1
        candidate = f"{base}_{number}"
    return candidate


class DynamicFormAdminForm(forms.ModelForm):
    class Meta:
        model = DynamicForm
        fields = "__all__"
        # O admin mostra a ajuda como HTML: o "<link>" do model sumiria
        help_texts = {"slug": _("Endereço do formulário, depois de /f/. Ex.: checklist-torno")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        mode = self.fields["display_mode"]
        mode.choices = [("", _("Automático (pelo PDF)")), *list(mode.choices)[1:]]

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
            "section",
            "group",
            "unit",
        ]

    def __init__(self, *args, form, used_names, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.form = form
        self.used_names = used_names
        self.fields["name"].required = False

    def clean_name(self):
        """Sem identificador informado, gera um a partir do rótulo."""
        name = self.cleaned_data["name"]
        return name or make_field_name(self.data.get("label", ""), self.used_names)


class SuggestionSourceForm(forms.Form):
    """Documento enviado para a IA sugerir os campos."""

    document = forms.FileField(
        label=_("PDF ou foto da ficha"),
        required=False,
        validators=[FileExtensionValidator(["pdf", *IMAGE_EXTENSIONS])],
        help_text=_("PDF, JPG, PNG ou WEBP, até 20 MB."),
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png,.webp"}),
    )
    use_form_pdf = forms.BooleanField(label=_("Usar o PDF já enviado neste formulário"), required=False)

    def __init__(self, *args, dynamic_form, **kwargs):
        super().__init__(*args, **kwargs)
        self.dynamic_form = dynamic_form
        if dynamic_form.pdf:
            self.fields["use_form_pdf"].initial = True
        else:
            del self.fields["use_form_pdf"]

    def clean(self):
        cleaned = super().clean()
        document = cleaned.get("document")
        if document:
            if document.size > MAX_UPLOAD_SIZE:
                raise forms.ValidationError(_("O arquivo deve ter no máximo 20 MB."))
            extension = document.name.rsplit(".", 1)[-1].lower()
            content = document.read()
            if extension == "pdf":
                validate_pdf(content)
            cleaned["source"] = (content, IMAGE_EXTENSIONS.get(extension, "application/pdf"))
        elif cleaned.get("use_form_pdf"):
            with self.dynamic_form.pdf.open("rb") as pdf:
                cleaned["source"] = (pdf.read(), "application/pdf")
        elif not self.errors:
            raise forms.ValidationError(_("Envie um PDF ou uma foto da ficha."))
        return cleaned


class SuggestedFieldForm(forms.Form):
    """Uma linha da tabela de revisão das sugestões da IA."""

    include = forms.BooleanField(label=_("incluir"), required=False, initial=True)
    section = forms.CharField(label=_("etapa"), max_length=100, required=False)
    group = forms.CharField(label=_("grupo"), max_length=60, required=False)
    label = forms.CharField(label=_("rótulo"), max_length=300, required=False)
    name = forms.CharField(label=_("identificador"), max_length=50, required=False)
    field_type = forms.ChoiceField(label=_("tipo"), choices=field_types.get_choices)
    required = forms.BooleanField(label=_("obrigatório"), required=False)
    unit = forms.CharField(label=_("unidade"), max_length=20, required=False)
    options = forms.CharField(label=_("opções"), required=False, widget=forms.Textarea(attrs={"rows": 2}))
    help_text = forms.CharField(label=_("ajuda"), max_length=300, required=False)
    max_length = forms.IntegerField(label=_("máx. de caracteres"), min_value=1, required=False)
    is_context = forms.BooleanField(label=_("identificação"), required=False)
    confidence = forms.CharField(required=False, widget=forms.HiddenInput)

    # Na tabela vários campos dividem a mesma célula: o texto de exemplo diz qual é qual
    PLACEHOLDERS = {
        "section": _("Etapa"),
        "group": _("Grupo"),
        "label": _("Rótulo"),
        "name": _("Identificador (automático)"),
        "unit": _("Unidade"),
        "options": _("Opções (uma por linha)"),
        "help_text": _("Texto de ajuda"),
        "max_length": _("Máx. de caracteres"),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs["aria-label"] = field.label
            if name in self.PLACEHOLDERS:
                field.widget.attrs["placeholder"] = self.PLACEHOLDERS[name]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("include") and not cleaned.get("label", "").strip():
            self.add_error("label", _("Informe o rótulo."))
        return cleaned


SuggestedFieldFormSet = forms.formset_factory(SuggestedFieldForm, extra=0)


class FieldTableForm(forms.ModelForm):
    """Linha da tabela de campos: só o que costuma mudar entre fichas parecidas."""

    class Meta:
        model = FormField
        fields = ["section", "group", "label", "help_text", "unit", "required"]
        widgets = {"help_text": forms.TextInput(attrs={"placeholder": _("Ex.: Especificado: 100 ± 20 bar")})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("aria-label", field.label)


FieldTableFormSet = forms.modelformset_factory(FormField, form=FieldTableForm, extra=0)
