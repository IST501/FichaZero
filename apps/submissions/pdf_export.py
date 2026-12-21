"""Gera o PDF original preenchido com uma resposta."""

import io

from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from apps.formbuilder.validators import decode_signature

FONT = "Helvetica"
MAX_FONT_SIZE = 10
MIN_FONT_SIZE = 4
PADDING = 2


def render_submission(submission):
    """PDF com uma resposta; numa folha com colunas, na coluna dela."""
    return _render(submission.form, [submission])


def render_sheet(sheet):
    """PDF da folha com todas as colunas já preenchidas, como o papel."""
    return _render(sheet.form, sheet.submissions.order_by("column"))


def _render(dynamic_form, submissions):
    with dynamic_form.pdf.open("rb") as pdf:
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf.read())))

    regions = {}
    for field in dynamic_form.fields.prefetch_related("regions"):
        for region in field.regions.all():
            regions.setdefault(region.page, []).append((field, region))

    for number, page in enumerate(writer.pages, start=1):
        if number not in regions:
            continue
        if page.rotation:
            page.transfer_rotation_to_content()
        items = [
            (field, region, submission.data, dynamic_form.get_column_offset(submission.column or 1))
            for submission in submissions
            for field, region in regions[number]
        ]
        overlay = _draw_overlay(page.cropbox, items)
        page.merge_translated_page(overlay, page.cropbox.left, page.cropbox.bottom)

    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def _draw_overlay(page_box, items):
    """items: (campo, região, dados da resposta, deslocamento da coluna)."""
    page_width, page_height = float(page_box.width), float(page_box.height)
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(page_width, page_height))
    for field, region, data, offset in items:
        value = data.get(field.name)
        if value in (None, "", []):
            continue
        width, height = region.width * page_width, region.height * page_height
        # No PDF a origem é o canto inferior esquerdo
        box = ((region.x + offset) * page_width, page_height * (1 - region.y) - height, width, height)
        _draw_value(canvas, field, region, value, box)
    canvas.showPage()
    canvas.save()
    buffer.seek(0)
    return PdfReader(buffer).pages[0]


def _draw_value(canvas, field, region, value, box):
    if field.type_handler.uses_option_regions:
        selected = value if isinstance(value, list) else [value]
        if region.option in selected:
            _draw_check(canvas, *box)
    elif field.field_type == "yes_no":
        if value == "Sim":
            _draw_check(canvas, *box)
    elif field.field_type == "signature":
        x, y, width, height = box
        image = ImageReader(io.BytesIO(decode_signature(value)))
        canvas.drawImage(image, x, y, width, height, preserveAspectRatio=True, mask="auto")
    else:
        _draw_text(canvas, field.type_handler.format(value), *box)


def _draw_check(canvas, x, y, width, height):
    size = min(width, height, 14) * 0.6
    left, bottom = x + (width - size) / 2, y + (height - size) / 2
    canvas.setLineWidth(max(1, size * 0.15))
    canvas.line(left, bottom, left + size, bottom + size)
    canvas.line(left, bottom + size, left + size, bottom)


def _draw_text(canvas, text, x, y, width, height):
    """Diminui a letra até o texto caber; em último caso, corta o excesso."""
    available = max(width - 2 * PADDING, 1)
    size = min(MAX_FONT_SIZE, height * 0.7)
    while True:
        lines = simpleSplit(text, FONT, size, available)
        fits = len(lines) * size * 1.15 <= height and all(
            stringWidth(line, FONT, size) <= available for line in lines
        )
        if fits or size <= MIN_FONT_SIZE:
            break
        size = max(size - 0.5, MIN_FONT_SIZE)

    lines = lines[: max(1, int(height / (size * 1.15)))]
    canvas.saveState()
    clip = canvas.beginPath()
    clip.rect(x, y, width, height)
    canvas.clipPath(clip, stroke=0)
    canvas.setFont(FONT, size)
    top = y + (height + len(lines) * size * 1.15) / 2
    for index, line in enumerate(lines):
        canvas.drawString(x + PADDING, top - size * (0.95 + 1.15 * index), line)
    canvas.restoreState()
