"""Sugestão de campos por IA (Claude API) a partir do PDF ou da foto de uma ficha."""

import base64
import io
from typing import Literal

from django.conf import settings
from django.utils.translation import gettext as _
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel

MAX_IMAGE_SIDE = 2000
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Tipos que a IA pode sugerir. Data, hora e assinatura ficam de fora: o sistema
# registra quando e quem enviou (o admin ainda pode escolher esses tipos na revisão).
SUGGESTED_TYPES = (
    "text",
    "long_text",
    "integer",
    "decimal",
    "conformity",
    "radio",
    "select",
    "checkboxes",
    "yes_no",
)

INSTRUCTIONS = """\
Você recebe uma ficha em papel (checklist, formulário de inspeção, registro de \
setup etc.) e deve propor os campos para digitalizá-la num aplicativo de \
preenchimento em tablet. Escreva tudo em português.

Regras:
- Não copie a grade do papel. Colunas repetidas por dia, turno, horário, \
"1º/2º", "1ª verificação/2ª verificação" etc. viram um único campo de escolha \
"Momento da verificação" (com essas colunas como opções): cada envio do \
aplicativo é uma verificação.
- Não crie campos de data, hora ou responsável/assinatura/visto: o sistema \
registra sozinho quando e quem enviou.
- Valores com "nominal ± tolerância" ou "mín ~ máx" viram número (integer ou \
decimal). Coloque a unidade em "unit" e a especificação em "help_text", \
ex.: "Especificado: 1200 ± 100 bar".
- Itens marcados com C / NC (ou C / NC / NA) viram "conformity". Itens com \
A / AC / R ou opções parecidas viram "radio" com as opções escritas por extenso \
quando o papel trouxer a legenda (ex.: Aprovado, Aprovado com concessão, Reprovado).
- Identificação do que está sendo verificado (máquina, molde, produto, OP, \
lote, cliente) usa "is_context": true e fica na seção "Identificação".
- Agrupe em seções na ordem do documento (ex.: Identificação, Verificações, \
Parâmetros, Primeira peça). "group" é uma etiqueta curta da linha \
(ex.: Segurança, Molde, Material) ou vazio.
- Se a característica tiver código no papel, mantenha-o no início do rótulo, \
ex.: "600 · Pressão de injeção (P1)".
- "options" só para radio, select e checkboxes; vazio nos outros tipos. \
"max_length" só para textos curtos, quando o espaço do papel indicar um limite; \
senão null.
- "required": true só para o que a ficha claramente exige.
- "confidence": "baixa" quando o texto estiver ilegível ou você tiver deduzido \
o campo; "média" quando houver dúvida no tipo ou nas opções; senão "alta".
"""


class SuggestedField(BaseModel):
    section: str
    group: str
    label: str
    field_type: Literal[SUGGESTED_TYPES]
    required: bool
    help_text: str
    unit: str
    options: list[str]
    max_length: int | None
    is_context: bool
    confidence: Literal["alta", "média", "baixa"]


class Suggestion(BaseModel):
    fields: list[SuggestedField]


class SuggestionError(Exception):
    """Erro mostrado ao usuário (sem detalhes técnicos)."""


def is_configured():
    return bool(settings.ANTHROPIC_API_KEY)


def prepare_image(data):
    """Corrige a rotação (EXIF) e reduz a foto para no máximo 2000 px. Retorna PNG ou JPEG."""
    try:
        image = Image.open(io.BytesIO(data))
        image = ImageOps.exif_transpose(image)
    except (UnidentifiedImageError, OSError) as error:
        raise SuggestionError(_("A imagem não pôde ser lida.")) from error
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    output = io.BytesIO()
    if image.mode in ("RGBA", "LA", "P"):
        image.save(output, format="PNG", optimize=True)
        return output.getvalue(), "image/png"
    image.convert("RGB").save(output, format="JPEG", quality=88)
    return output.getvalue(), "image/jpeg"


def _source_block(data, media_type):
    if media_type == "application/pdf":
        block_type = "document"
    else:
        data, media_type = prepare_image(data)
        block_type = "image"
    encoded = base64.standard_b64encode(data).decode("ascii")
    return {"type": block_type, "source": {"type": "base64", "media_type": media_type, "data": encoded}}


def _create_client():
    import anthropic

    return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)


def suggest_fields(data, media_type):
    """Envia o documento à Claude API e devolve a lista de campos sugeridos (dicionários)."""
    import anthropic

    request = {
        "model": settings.FICHAZERO_AI_MODEL,
        "max_tokens": 64000,
        "system": INSTRUCTIONS,
        "messages": [
            {
                "role": "user",
                "content": [
                    _source_block(data, media_type),
                    {"type": "text", "text": "Proponha os campos desta ficha."},
                ],
            }
        ],
        "output_format": Suggestion,
    }
    if settings.FICHAZERO_AI_FALLBACKS:
        # Se o modelo recusar o pedido, a própria API tenta de novo em outro modelo
        request.update(betas=[FALLBACK_BETA], fallbacks="default")

    try:
        with _create_client().beta.messages.stream(**request) as stream:
            message = stream.get_final_message()
    except anthropic.AuthenticationError as error:
        raise SuggestionError(_("A chave ANTHROPIC_API_KEY foi recusada.")) from error
    except anthropic.RateLimitError as error:
        raise SuggestionError(_("Limite de uso da IA atingido. Tente de novo em alguns minutos.")) from error
    except anthropic.BadRequestError as error:
        raise SuggestionError(_("A IA recusou o documento: %(message)s") % {"message": error.message}) from error
    except anthropic.APIStatusError as error:
        raise SuggestionError(_("A IA está indisponível agora (erro %(code)s).") % {"code": error.status_code}) from error
    except anthropic.APIConnectionError as error:
        raise SuggestionError(_("Sem conexão com a IA. Verifique a internet do servidor.")) from error

    if message.stop_reason == "refusal":
        raise SuggestionError(_("A IA não analisou este documento."))
    if message.stop_reason == "max_tokens":
        raise SuggestionError(_("A ficha é grande demais para uma análise. Envie menos páginas."))
    if message.parsed_output is None:
        raise SuggestionError(_("A IA não devolveu campos."))
    return [field.model_dump() for field in message.parsed_output.fields]
