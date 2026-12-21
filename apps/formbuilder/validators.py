import base64
import binascii
import io
import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from PIL import Image

SIGNATURE_PREFIX = "data:image/png;base64,"
MAX_SIGNATURE_LENGTH = 200_000
MAX_SIGNATURE_SIDE = 2000


def is_valid_cpf(value):
    """Confere o tamanho e os dois dígitos verificadores do CPF."""
    digits = re.sub(r"\D", "", value)
    if len(digits) != 11 or digits == digits[0] * 11:
        return False
    for position in (9, 10):
        total = sum(int(digits[i]) * (position + 1 - i) for i in range(position))
        if int(digits[position]) != (total * 10 % 11) % 10:
            return False
    return True


def validate_cpf(value):
    if not is_valid_cpf(value):
        raise ValidationError(_("CPF inválido."))


def decode_signature(value):
    return base64.b64decode(value.removeprefix(SIGNATURE_PREFIX), validate=True)


def validate_signature(value):
    """Aceita somente uma imagem PNG de tamanho razoável."""
    error = ValidationError(_("Assinatura inválida."))
    if not value.startswith(SIGNATURE_PREFIX) or len(value) > MAX_SIGNATURE_LENGTH:
        raise error
    try:
        with Image.open(io.BytesIO(decode_signature(value)), formats=["PNG"]) as image:
            if max(image.size) > MAX_SIGNATURE_SIDE:
                raise error
            image.load()
    except (binascii.Error, OSError, ValueError, SyntaxError) as exc:
        raise error from exc
