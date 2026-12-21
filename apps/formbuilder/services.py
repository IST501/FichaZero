from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction

from apps.catalog.models import normalize_code
from django.utils.translation import gettext as _

from .forms import RegionFieldForm, make_field_name
from .models import MAX_SHEET_COLUMNS, DynamicForm, FieldRegion, FormField, FormPage
from .pdf import read_pages


def _get_copy_slug(slug):
    # Reserva espaço para o sufixo dentro do limite de 80 caracteres
    base = f"{slug[:65]}-copy"
    candidate, number = base, 1
    while DynamicForm.objects.filter(slug=candidate).exists():
        number += 1
        candidate = f"{base}-{number}"
    return candidate


@transaction.atomic
def duplicate_form(form):
    """Cria uma cópia do formulário com todos os seus campos."""
    copy = DynamicForm.objects.get(pk=form.pk)
    copy.pk = None
    copy._state.adding = True
    copy.title = f"{form.title[:190]} (cópia)"
    copy.slug = _get_copy_slug(form.slug)
    # Só aceita respostas depois de ajustada (PDF, especificações)
    copy.is_active = False
    # O QR code é de outra folha / operação: o original continua sendo aberto por ele
    copy.scan_code = ""
    copy.save()

    # As cópias compartilham os arquivos, que nunca são alterados nem apagados
    for page in form.pages.all():
        page.pk = None
        page._state.adding = True
        page.form = copy
        page.save()

    for field in form.fields.all():
        regions = list(field.regions.all())
        field.pk = None
        field._state.adding = True
        field.form = copy
        field.save()
        for region in regions:
            region.pk = None
            region._state.adding = True
            region.field = field
            region.save()
    return copy


# Códigos muito curtos achariam formulários por acaso dentro de qualquer texto
MIN_CONTAINED_CODE = 4


def find_forms_by_scan(text):
    """
    Formulários ativos abertos pelo texto lido num QR code: primeiro o código
    exato; senão, os códigos que aparecem dentro do texto (QR com mais dados,
    como revisão ou endereço).
    """
    code = normalize_code(text)
    if not code:
        return []
    forms = DynamicForm.objects.filter(is_active=True).exclude(scan_code="").select_related("part", "machine")
    exact = list(forms.filter(scan_code=code))
    if exact:
        return exact
    return [
        form for form in forms.order_by("title")
        if len(form.scan_code) >= MIN_CONTAINED_CODE and form.scan_code in code
    ]


@transaction.atomic
def rebuild_pages(form):
    """Recria as páginas a partir do PDF atual do formulário."""
    form.pages.all().delete()
    if not form.pdf:
        return
    with form.pdf.open("rb") as pdf:
        pages = read_pages(pdf.read())
    for number, data in enumerate(pages, start=1):
        FormPage.objects.create(
            form=form,
            number=number,
            image=ContentFile(data.image, name=f"{form.pk}-{number}.png"),
            width=data.width,
            height=data.height,
            guides=data.guides,
        )


class RegionsError(Exception):
    """Erros de uma lista de campos (editor de regiões ou sugestões da IA), pela posição na lista."""

    def __init__(self, errors):
        super().__init__(errors)
        self.errors = errors


class ColumnsError(Exception):
    """Configuração das colunas de registro inválida (mensagem para o editor)."""


def _clean_columns(columns):
    """Quantidade e deslocamento de cada coluna; a primeira fica sempre em 0."""
    count = columns.get("count")
    offsets = columns.get("offsets") or []
    if not isinstance(count, int) or not 1 <= count <= MAX_SHEET_COLUMNS:
        raise ColumnsError(_("Use de 1 a %(max)d colunas.") % {"max": MAX_SHEET_COLUMNS})
    if count == 1:
        return 1, []
    if len(offsets) != count or not all(isinstance(value, (int, float)) for value in offsets):
        raise ColumnsError(_("Detecte ou informe a posição das colunas antes de salvar."))
    offsets = [0.0, *(round(float(value), 5) for value in offsets[1:])]
    if any(not -1 < value < 1 for value in offsets):
        raise ColumnsError(_("Posição de coluna inválida."))
    return count, offsets


def _check_columns_fit(form):
    """Todas as regiões, em todas as colunas, precisam caber na página."""
    if not form.uses_sheets:
        return
    for region in FieldRegion.objects.filter(field__form=form):
        for column, offset in enumerate(form.column_offsets, start=1):
            if region.x + offset < -0.001 or region.x + offset + region.width > 1.001:
                raise ColumnsError(
                    _("Na coluna %(column)d, a região de “%(label)s” sai da página.")
                    % {"column": column, "label": region.field.label}
                )


@transaction.atomic
def save_regions(form, fields_data, deleted_ids, columns=None):
    """Salva os campos e as regiões enviados pelo editor; ou salva tudo, ou nada."""
    if columns is not None:
        form.sheet_columns, form.column_offsets = _clean_columns(columns)
        form.save(update_fields=["sheet_columns", "column_offsets"])
    form.fields.filter(pk__in=deleted_ids).delete()
    existing = {field.pk: field for field in form.fields.all()}
    used_names = {field.name for field in existing.values()}
    page_numbers = set(form.pages.values_list("number", flat=True))
    errors = {}

    for index, data in enumerate(fields_data):
        try:
            field = _save_field(form, data, existing, used_names)
            _save_field_regions(field, data.get("regions", []), page_numbers)
        except ValidationError as error:
            errors[index] = error.messages
    if errors:
        raise RegionsError(errors)
    _check_columns_fit(form)


def _save_field(form, data, existing, used_names):
    instance = None
    if data.get("id") is not None:
        instance = existing.get(data["id"])
        if instance is None:
            raise ValidationError(_("Este campo não existe mais. Recarregue a página."))

    field_form = RegionFieldForm(data, instance=instance, form=form, used_names=used_names)
    if not field_form.is_valid():
        raise ValidationError(
            [
                message if name == "__all__" else f"{field_form.fields[name].label}: {message}"
                for name, messages in field_form.errors.items()
                for message in messages
            ]
        )
    field = field_form.save(commit=False)
    field.full_clean()
    field.save()
    used_names.add(field.name)
    return field


def _save_field_regions(field, regions_data, page_numbers):
    if not field.type_handler.uses_option_regions:
        regions_data = regions_data[:1]
    elif len({data.get("option") for data in regions_data}) != len(regions_data):
        # Com nomes iguais, duas caixinhas seriam marcadas ao mesmo tempo
        raise ValidationError(_("Cada quadrado precisa de uma opção com nome diferente."))
    fixed = field.get_options() if field.type_handler.fixed_choices else None
    if fixed and any(data.get("option") not in fixed for data in regions_data):
        raise ValidationError(
            _("Use só as opções %(options)s.") % {"options": " / ".join(fixed)}
        )

    field.regions.all().delete()
    for data in regions_data:
        region = FieldRegion(
            field=field,
            page=data.get("page"),
            x=data.get("x"),
            y=data.get("y"),
            width=data.get("width"),
            height=data.get("height"),
            option=data.get("option", ""),
        )
        region.full_clean()
        if region.page not in page_numbers:
            raise ValidationError(_("Página inválida."))
        region.save()


SUGGESTION_FIELDS = [
    "section", "group", "label", "field_type", "required", "unit", "help_text", "is_context",
]


@transaction.atomic
def add_suggested_fields(form, rows):
    """
    Cria, depois dos campos existentes, os campos revisados da sugestão da IA.
    Ou cria todos, ou nenhum.
    """
    used_names = set(form.fields.values_list("name", flat=True))
    order = max(form.fields.values_list("order", flat=True), default=0)
    errors = {}
    created = []
    for index, row in enumerate(rows):
        if not row.get("include"):
            continue
        order += 1
        field = FormField(
            form=form,
            order=order,
            name=row.get("name") or make_field_name(row["label"], used_names),
            options="\n".join(
                line.strip() for line in row.get("options", "").splitlines() if line.strip()
            ),
            max_length=row.get("max_length"),
            **{key: row.get(key) for key in SUGGESTION_FIELDS},
        )
        # Limite de caracteres e opções só valem para os tipos que os usam
        if "max_length" not in field.type_handler.settings:
            field.max_length = None
        if not field.type_handler.uses_options:
            field.options = ""
        if "unit" not in field.type_handler.settings:
            field.unit = ""
        try:
            if field.name in used_names:
                raise ValidationError({"name": _("Identificador repetido.")})
            field.full_clean(validate_constraints=False)
        except ValidationError as error:
            errors[index] = error.messages
            continue
        used_names.add(field.name)
        created.append(field)
    if errors:
        raise RegionsError(errors)
    FormField.objects.bulk_create(created)
    return created
