from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils.translation import gettext as _

from .forms import RegionFieldForm
from .models import DynamicForm, FieldRegion, FormPage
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
    """Erros do editor de regiões, agrupados pela posição do campo na lista."""

    def __init__(self, errors):
        super().__init__(errors)
        self.errors = errors


@transaction.atomic
def save_regions(form, fields_data, deleted_ids):
    """Salva os campos e as regiões enviados pelo editor; ou salva tudo, ou nada."""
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
