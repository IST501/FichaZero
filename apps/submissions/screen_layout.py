"""Monta a página do operador no modo Tela: etapas (abas) com blocos de campos."""

from django import forms
from django.utils.text import slugify
from django.utils.translation import gettext as _

MAX_CONTEXT_LENGTH = 200
HEADER_CHIPS = 3

# Cor do botão selecionado, pelo texto da opção
OPTION_TONES = {
    "ok": {"c", "conforme", "aprovado", "aprovada", "ok", "sim", "s"},
    "nok": {"nc", "não conforme", "nao conforme", "reprovado", "reprovada", "nok", "não", "nao", "n"},
    "neutral": {"na", "n/a", "não aplicável", "nao aplicavel", "n.a."},
}

# Tipos que viram uma linha de checklist (ou de pílulas, se não tiverem grupo)
CHECK_TYPES = {"conformity", "yes_no"}
CHOICE_TYPES = {"radio", "select", "checkboxes"}
NUMBER_TYPES = {"integer", "decimal"}
TEXT_WIDGETS = (forms.TextInput, forms.NumberInput, forms.EmailInput)


def option_tone(value, label):
    for text in (str(value), str(label)):
        normalized = text.strip().lower()
        for tone, words in OPTION_TONES.items():
            if normalized in words:
                return tone
    return "primary"


def _query_keys(field):
    return {field.name, slugify(field.label).replace("-", "_")}


def get_context_values(fields, query):
    """Valores dos campos de identificação que vieram no link (ex.: ?maquina=INJ-07)."""
    values = {}
    for field in fields:
        if not field.is_context:
            continue
        for key in _query_keys(field):
            value = query.get(key, "").strip()[:MAX_CONTEXT_LENGTH]
            if value:
                values[field.name] = value
                break
    return values


def _get_kind(field):
    if field.is_context:
        return "context"
    if field.field_type in NUMBER_TYPES:
        return "number"
    if field.field_type in CHECK_TYPES or (field.field_type == "radio" and field.group):
        return "check"
    if field.field_type in CHOICE_TYPES:
        return "pills"
    return "card"


def _use_buttons(form_field):
    """Troca a lista suspensa por opções clicáveis (sem a opção vazia)."""
    if isinstance(form_field.widget, forms.Select) and not isinstance(
        form_field.widget, (forms.RadioSelect, forms.CheckboxSelectMultiple)
    ):
        form_field.widget = forms.RadioSelect()
        form_field.widget.choices = [choice for choice in form_field.choices if choice[0] != ""]


def _build_options(bound):
    return [
        {"widget": widget, "tone": option_tone(widget.data["value"], widget.choice_label)}
        for widget in bound.subwidgets
    ]


def build_screen(form, locked):
    """
    Retorna as etapas com seus blocos. Os campos em `locked` vieram pelo link e
    ficam só para leitura.
    """
    sections = {}
    for field in form.dynamic_fields:
        form_field = form.fields[field.name]
        kind = _get_kind(field)
        if kind in ("check", "pills"):
            _use_buttons(form_field)
        if kind == "number":
            form_field.widget.attrs.setdefault(
                "inputmode", "numeric" if field.field_type == "integer" else "decimal"
            )
        is_locked = (
            field.name in locked
            and isinstance(form_field.widget, TEXT_WIDGETS)
        )
        if is_locked:
            form_field.widget.attrs["readonly"] = True

        bound = form[field.name]
        item = {
            "field": field,
            "bound": bound,
            "kind": kind,
            "locked": is_locked,
            "multiple": isinstance(form_field.widget, forms.CheckboxSelectMultiple),
        }
        if kind in ("check", "pills") and field.field_type != "yes_no":
            item["options"] = _build_options(bound)

        title = field.section.strip() or _("Geral")
        section = sections.setdefault(title, {"title": title, "blocks": [], "has_error": False})
        section["has_error"] |= bool(bound.errors)
        blocks = section["blocks"]
        # Campos seguidos do mesmo tipo ficam no mesmo bloco (grade, tabela, lista)
        if kind != "card" and blocks and blocks[-1]["kind"] == kind:
            blocks[-1]["items"].append(item)
        else:
            blocks.append({"kind": kind, "items": [item]})

    for number, section in enumerate(sections.values(), start=1):
        section["number"] = number
        position = 0
        for block in section["blocks"]:
            for item in block["items"]:
                if block["kind"] == "check":
                    position += 1
                    item["position"] = position
    return list(sections.values())


def get_header_chips(form, user):
    """Identificação mostrada no cabeçalho: os primeiros campos de contexto e o operador."""
    chips = [
        {"label": field.label, "name": field.name, "value": form[field.name].value() or ""}
        for field in form.dynamic_fields
        if field.is_context
    ][:HEADER_CHIPS]
    if user.is_authenticated:
        chips.append({"label": _("Operador"), "name": "", "value": user.get_full_name() or user.get_username()})
    return chips
