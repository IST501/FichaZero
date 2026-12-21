"""Monta a página do operador: os campos posicionados sobre o PDF."""

# Tamanho da letra em % da largura da página
MAX_FONT_SIZE = 1.5
FONT_HEIGHT_RATIO = 0.6


def build_layout(form, pages):
    """Retorna as páginas com suas regiões e os campos que não estão no PDF."""
    pages_by_number = {
        page.number: {"number": page.number, "pk": page.pk, "page": page, "regions": []}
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
                    _add_region(pages_by_number, region, bound, widgets[region.option].tag())
        else:
            page = pages_by_number[regions[0].page]["page"]
            size = regions[0].height * page.height / page.width * 100 * FONT_HEIGHT_RATIO
            attrs = {
                "aria-label": bound.label,
                "style": f"font-size:{min(size, MAX_FONT_SIZE):.3f}cqw",
            }
            _add_region(pages_by_number, regions[0], bound, bound.as_widget(attrs=attrs))
    return list(pages_by_number.values()), unplaced


def _add_region(pages, region, bound, html):
    pages[region.page]["regions"].append(
        {
            "bound": bound,
            "option": region.option,
            "html": html,
            "style": (
                f"left:{region.x * 100:.3f}%;top:{region.y * 100:.3f}%;"
                f"width:{region.width * 100:.3f}%;height:{region.height * 100:.3f}%"
            ),
        }
    )
