"""Configurações de produção (usadas pelo wsgi/asgi por padrão)."""

import os

from .base import *  # noqa: F401,F403


def env_list(name):
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


# Falha logo na inicialização se a chave não estiver definida
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_ORIGINS")

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Defina DJANGO_USE_HTTPS=0 somente se o site for servido sem HTTPS.
# O proxy precisa enviar (e sobrescrever) o cabeçalho X-Forwarded-Proto.
if os.environ.get("DJANGO_USE_HTTPS", "1") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
