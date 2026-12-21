"""Leitura dos PDFs enviados: imagem de cada página e guias para o editor de regiões."""

import io
import threading
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_PAGES = 20
MAX_IMAGE_SIDE = 2200
BOX_CHARACTERS = "☐□▢❏❑❒◻◽○◯"
BOX_PADDING = 2.5  # folga em pontos, para a caixinha ficar fácil de tocar
LINE_THICKNESS = 2.0  # em pontos
MAX_TEXT_GAP = 12  # distância em pontos entre palavras do mesmo texto

# O PDFium não é seguro para uso em várias threads ao mesmo tempo
_pdfium_lock = threading.Lock()


@dataclass
class PageData:
    image: bytes
    width: float
    height: float
    guides: dict


def validate_pdf(content):
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise ValidationError(_("PDFs protegidos por senha não são aceitos."))
        page_count = len(reader.pages)
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        raise ValidationError(_("Este arquivo não é um PDF válido.")) from error
    if not 1 <= page_count <= MAX_PAGES:
        raise ValidationError(_("O PDF deve ter entre 1 e %(max)d páginas.") % {"max": MAX_PAGES})


def read_pages(content):
    """Converte cada página do PDF em imagem e extrai suas guias."""
    with _pdfium_lock:
        document = pdfium.PdfDocument(content)
        try:
            return [_read_page(document[index]) for index in range(len(document))]
        finally:
            document.close()


def _read_page(page):
    width, height = page.get_size()
    image = page.render(scale=MAX_IMAGE_SIDE / max(width, height)).to_pil()
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return PageData(buffer.getvalue(), width, height, _read_guides(page, width, height))


def _read_guides(page, width, height):
    """
    Extrai caixinhas, linhas e textos, com coordenadas de 0 a 1 a partir do
    canto superior esquerdo. O editor usa isso para encaixar as regiões.
    """
    guides = {"boxes": [], "horizontal": [], "vertical": [], "texts": []}
    if page.get_rotation():
        return guides  # as coordenadas internas não batem com a imagem girada

    left, bottom, *_rest = page.get_cropbox()

    def normalize(x0, y0, x1, y1):
        return [
            round(value, 5)
            for value in (
                (x0 - left) / width,
                1 - (y1 - bottom) / height,
                (x1 - left) / width,
                1 - (y0 - bottom) / height,
            )
        ]

    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_PATH], max_depth=3):
        x0, y0, x1, y1 = obj.get_bounds()
        nx0, ny0, nx1, ny1 = normalize(x0, y0, x1, y1)
        if y1 - y0 <= LINE_THICKNESS:
            guides["horizontal"].append([(ny0 + ny1) / 2, nx0, nx1])
        elif x1 - x0 <= LINE_THICKNESS:
            guides["vertical"].append([(nx0 + nx1) / 2, ny0, ny1])
        else:  # retângulo: cada borda conta como uma linha
            guides["horizontal"] += [[ny0, nx0, nx1], [ny1, nx0, nx1]]
            guides["vertical"] += [[nx0, ny0, ny1], [nx1, ny0, ny1]]

    textpage = page.get_textpage()
    characters = [
        chr(pdfium_c.FPDFText_GetUnicode(textpage.raw, index))
        for index in range(textpage.count_chars())
    ]
    for index, character in enumerate(characters):
        if character in BOX_CHARACTERS:
            x0, y0, x1, y1 = textpage.get_charbox(index)
            guides["boxes"].append(
                [
                    *normalize(
                        x0 - BOX_PADDING, y0 - BOX_PADDING, x1 + BOX_PADDING, y1 + BOX_PADDING
                    ),
                    _read_box_text(textpage, characters, index),
                ]
            )
    for index in range(textpage.count_rects()):
        rect = textpage.get_rect(index)
        text = "".join(c for c in textpage.get_text_bounded(*rect) if c not in BOX_CHARACTERS)
        text = " ".join(text.split())
        if any(c.isalnum() for c in text):
            guides["texts"].append([*normalize(*rect), text])
    return guides


def _read_box_text(textpage, characters, box_index):
    """Texto logo após a caixinha, até a próxima caixinha ou um espaço grande."""
    text = ""
    *_rest, previous_x1, _top = textpage.get_charbox(box_index)
    for index in range(box_index + 1, min(box_index + 80, len(characters))):
        character = characters[index]
        if character in BOX_CHARACTERS or character in "\r\n":
            break
        if not character.isspace():
            x0, _bottom, x1, _top = textpage.get_charbox(index)
            if not -MAX_TEXT_GAP <= x0 - previous_x1 <= MAX_TEXT_GAP:
                break
            previous_x1 = x1
        text += character
    return text.strip(" —-") if any(c.isalnum() for c in text) else ""
