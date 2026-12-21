"""Monta a página do operador: os campos posicionados sobre o PDF."""

from django.utils.html import format_html

from apps.formbuilder.validators import SIGNATURE_PREFIX

# Tamanho da letra em % da largura da página
MAX_FONT_SIZE = 1.5
FONT_HEIGHT_RATIO = 0.6
CHECK_MARK = "✕"


def build_layout(form, pages, offset=0, filled=()):
    """
    Retorna as páginas com suas regiões e os campos que não estão no PDF.

    offset: deslocamento horizontal da coluna sendo preenchida (folhas com colunas).
    filled: respostas anteriores da mesma folha, mostradas travadas nas colunas delas.
    """
    pages_by_number = {
        page.number: {"number": page.number, "pk": page.pk, "page": page, "regions": [], "filled": []}
        for page in pages
    }
    unplaced = []
    for field in form.dynamic_fields:
        bound = form[field.name]
        regions = field.get_placed_regions(pages_by_number.keys())
        if not regions:
            unplaced.append(bound)
        elif field.type_handler.uses_option_regions:
            widgets = {str(widget.data["value"]): widget for widget in bound.subwidgets}
            for region in regions:
                if region.option in widgets:
                    _add_region(pages_by_number, region, offset, bound, widgets[region.option].tag())
        else:
            attrs = {"aria-label": bound.label, "style": _font_style(pages_by_number, regions[0])}
            _add_region(pages_by_number, regions[0], offset, bound, bound.as_widget(attrs=attrs))

    # Data, hora e responsável: o sistema preenche no envio
    for field in form.automatic_fields:
        for region in field.get_placed_regions(pages_by_number.keys())[:1]:
            html = format_html('<span class="pdf-auto" style="{}">{}</span>', _font_style(pages_by_number, region), "auto")
            pages_by_number[region.page]["filled"].append(
                {"style": _region_style(region, offset), "html": html, "title": f"{field.label}: preenchido no envio"}
            )

    fields = [*form.dynamic_fields, *form.automatic_fields]
    for submission in filled:
        column_offset = form.dynamic_form.get_column_offset(submission.column)
        for field in fields:
            _add_filled(pages_by_number, field, submission, column_offset)
    return list(pages_by_number.values()), unplaced


def _font_style(pages, region):
    page = pages[region.page]["page"]
    size = region.height * page.height / page.width * 100 * FONT_HEIGHT_RATIO
    return f"font-size:{min(size, MAX_FONT_SIZE):.3f}cqw"


def _region_style(region, offset):
    return (
        f"left:{(region.x + offset) * 100:.3f}%;top:{region.y * 100:.3f}%;"
        f"width:{region.width * 100:.3f}%;height:{region.height * 100:.3f}%"
    )


def _add_region(pages, region, offset, bound, html):
    pages[region.page]["regions"].append(
        {"bound": bound, "option": region.option, "html": html, "style": _region_style(region, offset)}
    )


def _add_filled(pages, field, submission, offset):
    """Valor de uma coluna já enviada, só para leitura (como a tinta no papel)."""
    value = submission.data.get(field.name)
    if value in (None, "", []):
        return
    regions = field.get_placed_regions(pages.keys())
    handler = field.type_handler
    title = f"{field.label} (coluna {submission.column})"
    for region in regions if handler.uses_option_regions else regions[:1]:
        if handler.uses_option_regions:
            selected = value if isinstance(value, list) else [value]
            if region.option not in selected:
                continue
            html = format_html('<span class="pdf-check">{}</span>', CHECK_MARK)
        elif field.field_type == "yes_no":
            if value != "Sim":
                continue
            html = format_html('<span class="pdf-check">{}</span>', CHECK_MARK)
        elif isinstance(value, str) and value.startswith(SIGNATURE_PREFIX):
            html = format_html('<img src="{}" alt="">', value)
        else:
            html = format_html(
                '<span class="pdf-text" style="{}">{}</span>', _font_style(pages, region), handler.format(value)
            )
        pages[region.page]["filled"].append({"style": _region_style(region, offset), "html": html, "title": title})
