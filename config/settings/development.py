"""Configurações de desenvolvimento (usadas pelo manage.py por padrão)."""

from .base import *  # noqa: F401,F403

# Chave insegura: nunca usar fora do desenvolvimento
SECRET_KEY = "insecure-development-key"
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
