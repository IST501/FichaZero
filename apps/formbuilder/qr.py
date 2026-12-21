"""QR code que abre o formulário (para colar na folha de processo)."""

import io
import ipaddress
from urllib.parse import urlencode, urlsplit

import segno
from django.conf import settings
from django.urls import reverse

# Nível M: aguenta ~15% da etiqueta suja ou riscada sem ficar grande demais
ERROR_LEVEL = "m"


def get_base_url(request):
    """Endereço do servidor nos QR codes: o configurado ou, sem ele, o da página atual."""
    return (settings.FICHAZERO_PUBLIC_URL or request.build_absolute_uri("/")).rstrip("/")


def get_qr_url(form, base_url):
    """
    Com código de QR, o link passa por /ler/: o QR impresso continua valendo
    quando outro formulário (nova revisão) assume o código. Sem código, aponta
    direto para o formulário.
    """
    if form.scan_code:
        return f"{base_url}{reverse('submissions:scan')}?{urlencode({'codigo': form.scan_code})}"
    return f"{base_url}{form.get_absolute_url()}"


def is_unstable_host(base_url):
    """IP ou localhost: o QR impresso para de funcionar se o endereço mudar."""
    host = urlsplit(base_url).hostname or ""
    if host == "localhost":
        return True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def make_qr(url):
    return segno.make(url, error=ERROR_LEVEL)


def to_svg(qr, inline=False):
    """SVG sem tamanho fixo (só viewBox): escala pelo CSS ou no programa de edição."""
    if inline:
        return qr.svg_inline(scale=1, omitsize=True, title="QR code")
    buffer = io.BytesIO()
    qr.save(buffer, kind="svg", scale=10, border=4)
    return buffer.getvalue()


def to_png(qr):
    buffer = io.BytesIO()
    qr.save(buffer, kind="png", scale=12, border=4)
    return buffer.getvalue()
