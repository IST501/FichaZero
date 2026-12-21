"""
Registro de tipos de campo — o ponto modular do sistema.

Para criar um tipo novo:

    @register
    class PhoneType(TextType):
        code = "phone"
        name = _("Telefone")

        def get_validators(self, field):
            return [RegexValidator(r"^\\(?\\d{2}\\)?\\s?9?\\d{4}-?\\d{4}$", _("Telefone inválido."))]

Ele aparece automaticamente na lista de tipos do admin (sem migration).
"""

import re
from datetime import date, time
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.utils.translation import gettext_lazy as _

from .validators import validate_cpf, validate_signature

FIELD_TYPES = {}


def register(cls):
    FIELD_TYPES[cls.code] = cls()
    return cls


def get_choices():
    return [(code, handler.name) for code, handler in FIELD_TYPES.items()]


class BaseFieldType:
    code = ""
    name = ""
    uses_options = False  # exige preencher "options"
    uses_option_regions = False  # no PDF, cada opção tem sua própria região
    fixed_choices = ()  # opções fixas (valor, rótulo), sem cadastrar "options"
    settings = ()  # configurações extras exibidas no editor de regiões
    is_automatic = False  # preenchido pelo sistema no envio, sem campo para o operador

    def get_kwargs(self, field):
        kwargs = {
            "label": field.label,
            "required": field.required,
            "help_text": field.help_text,
        }
        attrs = {"placeholder": field.placeholder} if field.placeholder else {}
        widget = self.get_widget(field, **attrs)
        if widget is not None:
            kwargs["widget"] = widget
        validators = self.get_validators(field)
        if validators:
            kwargs["validators"] = validators
        return kwargs

    def get_widget(self, field, **attrs):
        """Widget do campo; None usa o widget padrão do Django."""
        return None

    def get_validators(self, field):
        return []

    def build_form_field(self, field):
        raise NotImplementedError

    def serialize(self, value):
        """Converte o valor limpo para algo que cabe em JSON."""
        if isinstance(value, (date, Decimal)):
            return str(value)
        return value

    def format(self, value):
        """Converte o valor salvo em texto para o PDF."""
        return "" if value is None else str(value)

    def validate_config(self, field):
        """Validações da configuração do campo (rodam no admin)."""
        return []

    def get_automatic_value(self, moment, user):
        """Valor dos tipos automáticos no envio (moment já no fuso local)."""
        raise NotImplementedError


# ---------------- textos ----------------
@register
class TextType(BaseFieldType):
    code = "text"
    name = _("Texto curto")
    settings = ("placeholder", "min_length", "max_length", "regex", "regex_message")

    def get_widget(self, field, **attrs):
        return forms.TextInput(attrs=attrs)

    def get_validators(self, field):
        if field.regex:
            return [RegexValidator(field.regex, field.regex_message or _("Formato inválido."))]
        return []

    def build_form_field(self, field):
        return forms.CharField(
            max_length=field.max_length, min_length=field.min_length, **self.get_kwargs(field)
        )

    def validate_config(self, field):
        if field.regex:
            try:
                re.compile(field.regex)
            except re.error:
                return [_("Expressão regular inválida.")]
        return []


@register
class LongTextType(TextType):
    code = "long_text"
    name = _("Texto longo")

    def get_widget(self, field, **attrs):
        return forms.Textarea(attrs={"rows": 5, **attrs})


@register
class EmailType(BaseFieldType):
    code = "email"
    name = _("E-mail")
    settings = ("placeholder", "max_length")

    def get_widget(self, field, **attrs):
        return forms.EmailInput(attrs=attrs)

    def build_form_field(self, field):
        return forms.EmailField(max_length=field.max_length, **self.get_kwargs(field))


@register
class CPFType(TextType):
    code = "cpf"
    name = _("CPF")
    settings = ()

    def get_widget(self, field, **attrs):
        return forms.TextInput(attrs={"placeholder": "000.000.000-00", **attrs})

    def get_validators(self, field):
        return [validate_cpf]

    def build_form_field(self, field):
        return forms.CharField(max_length=14, **self.get_kwargs(field))


# ---------------- números e datas ----------------
class LimitedFieldType(BaseFieldType):
    """Base dos tipos que aceitam valor mínimo e máximo."""

    invalid_limit_message = ""
    settings = ("min_value", "max_value")

    def parse_limit(self, value):
        raise NotImplementedError

    def get_limits(self, field):
        return tuple(
            self.parse_limit(value) if value else None
            for value in (field.min_value, field.max_value)
        )

    def validate_config(self, field):
        try:
            minimum, maximum = self.get_limits(field)
        except (ValueError, ArithmeticError):
            return [self.invalid_limit_message]
        if minimum is not None and maximum is not None and minimum > maximum:
            return [_("Valor mínimo maior que o máximo.")]
        return []


@register
class IntegerType(LimitedFieldType):
    code = "integer"
    name = _("Número inteiro")
    invalid_limit_message = _("Mínimo e máximo devem ser números inteiros.")
    settings = (*LimitedFieldType.settings, "unit")

    def parse_limit(self, value):
        return int(value)

    def get_widget(self, field, **attrs):
        return forms.NumberInput(attrs=attrs)

    def build_form_field(self, field):
        minimum, maximum = self.get_limits(field)
        return forms.IntegerField(min_value=minimum, max_value=maximum, **self.get_kwargs(field))


class CommaDecimalField(forms.DecimalField):
    """DecimalField que aceita vírgula como separador decimal."""

    def to_python(self, value):
        if isinstance(value, str) and "," in value:
            value = value.replace(".", "").replace(",", ".")
        return super().to_python(value)


@register
class DecimalType(LimitedFieldType):
    code = "decimal"
    name = _("Número decimal")
    invalid_limit_message = _("Mínimo e máximo devem ser números decimais.")
    settings = (*LimitedFieldType.settings, "unit")

    def parse_limit(self, value):
        return Decimal(value.replace(",", "."))

    def get_widget(self, field, **attrs):
        # TextInput porque o input numérico do navegador pode recusar a vírgula
        return forms.TextInput(attrs={"inputmode": "decimal", **attrs})

    def build_form_field(self, field):
        minimum, maximum = self.get_limits(field)
        return CommaDecimalField(min_value=minimum, max_value=maximum, **self.get_kwargs(field))

    def format(self, value):
        return "" if value is None else str(value).replace(".", ",")


@register
class DateType(LimitedFieldType):
    code = "date"
    name = _("Data")
    invalid_limit_message = _("Use datas no formato AAAA-MM-DD.")

    def parse_limit(self, value):
        return date.fromisoformat(value)

    def get_widget(self, field, **attrs):
        attrs["type"] = "date"
        if field.min_value:
            attrs["min"] = field.min_value
        if field.max_value:
            attrs["max"] = field.max_value
        return forms.DateInput(attrs=attrs, format="%Y-%m-%d")

    def get_validators(self, field):
        minimum, maximum = self.get_limits(field)

        def validate_limits(value):
            if minimum and value < minimum:
                raise ValidationError(
                    _("Data mínima: %(date)s."), params={"date": f"{minimum:%d/%m/%Y}"}
                )
            if maximum and value > maximum:
                raise ValidationError(
                    _("Data máxima: %(date)s."), params={"date": f"{maximum:%d/%m/%Y}"}
                )

        return [validate_limits]

    def build_form_field(self, field):
        return forms.DateField(input_formats=["%Y-%m-%d", "%d/%m/%Y"], **self.get_kwargs(field))

    def format(self, value):
        return f"{date.fromisoformat(value):%d/%m/%Y}" if value else ""


@register
class TimeType(BaseFieldType):
    code = "time"
    name = _("Hora")

    def get_widget(self, field, **attrs):
        return forms.TimeInput(attrs={"type": "time"}, format="%H:%M")

    def build_form_field(self, field):
        return forms.TimeField(**self.get_kwargs(field))

    def serialize(self, value):
        return value.strftime("%H:%M") if isinstance(value, time) else None


# ---------------- escolhas ----------------
class ChoiceFieldType(BaseFieldType):
    """Base dos tipos que usam a lista de opções."""

    uses_options = True

    def get_option_choices(self, field):
        return [(option, option) for option in field.get_options()]


@register
class SelectType(ChoiceFieldType):
    code = "select"
    name = _("Lista suspensa")
    settings = ("options",)

    def build_form_field(self, field):
        choices = [("", _("Selecione...")), *self.get_option_choices(field)]
        return forms.ChoiceField(choices=choices, **self.get_kwargs(field))


@register
class RadioType(ChoiceFieldType):
    code = "radio"
    name = _("Escolha única (só uma opção)")
    uses_option_regions = True

    def get_widget(self, field, **attrs):
        return forms.RadioSelect()

    def build_form_field(self, field):
        return forms.ChoiceField(choices=self.get_option_choices(field), **self.get_kwargs(field))


@register
class CheckboxesType(ChoiceFieldType):
    code = "checkboxes"
    name = _("Caixas de seleção (várias)")
    uses_option_regions = True

    def get_widget(self, field, **attrs):
        return forms.CheckboxSelectMultiple()

    def build_form_field(self, field):
        return forms.MultipleChoiceField(
            choices=self.get_option_choices(field), **self.get_kwargs(field)
        )

    def serialize(self, value):
        return list(value)


@register
class ConformityType(BaseFieldType):
    """Checklist com opções fixas: Conforme, Não conforme e N/A."""

    code = "conformity"
    name = _("Conformidade (C / NC / NA)")
    uses_option_regions = True
    fixed_choices = (("C", _("Conforme")), ("NC", _("Não conforme")), ("NA", _("N/A")))

    def get_widget(self, field, **attrs):
        return forms.RadioSelect()

    def build_form_field(self, field):
        return forms.ChoiceField(choices=self.fixed_choices, **self.get_kwargs(field))


@register
class YesNoType(BaseFieldType):
    code = "yes_no"
    name = _("Caixa de confirmação (sim/não)")

    def build_form_field(self, field):
        return forms.BooleanField(**self.get_kwargs(field))

    def serialize(self, value):
        return "Sim" if value else "Não"


# ---------------- assinatura ----------------
@register
class SignatureType(BaseFieldType):
    """Assinatura desenhada na tela, salva como imagem PNG em data URL."""

    code = "signature"
    name = _("Assinatura")

    def get_widget(self, field, **attrs):
        # O static/js/signature.js transforma este input em um botão de assinar
        return forms.HiddenInput(attrs={"data-signature": ""})

    def get_validators(self, field):
        return [validate_signature]

    def build_form_field(self, field):
        return forms.CharField(**self.get_kwargs(field))


# ---------------- automáticos (registro do envio) ----------------
class AutomaticFieldType(BaseFieldType):
    """Preenchido pelo sistema no envio: o operador não digita (rastreabilidade)."""

    is_automatic = True

    def build_form_field(self, field):
        return None


@register
class RecordDateType(AutomaticFieldType):
    code = "auto_date"
    name = _("Data do registro (automática)")

    def get_automatic_value(self, moment, user):
        return moment.date().isoformat()

    def format(self, value):
        return f"{date.fromisoformat(value):%d/%m/%Y}" if value else ""


@register
class RecordTimeType(AutomaticFieldType):
    code = "auto_time"
    name = _("Hora do registro (automática)")

    def get_automatic_value(self, moment, user):
        return moment.strftime("%H:%M")


@register
class RecordUserType(AutomaticFieldType):
    code = "auto_user"
    name = _("Responsável (usuário logado, automático)")

    def get_automatic_value(self, moment, user):
        if not user or not user.is_authenticated:
            return ""
        return user.get_full_name() or user.get_username()
