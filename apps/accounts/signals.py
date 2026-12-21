import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connections


def create_superuser(sender, using, verbosity=1, **kwargs):
    """Após o migrate, cria um superusuário se ainda não existir nenhum."""
    User = get_user_model()
    # Em um migrate parcial, a tabela de usuários pode ainda não existir.
    if User._meta.db_table not in connections[using].introspection.table_names():
        return

    users = User.objects.db_manager(using)
    if users.filter(is_superuser=True).exists():
        return

    username = os.environ.get("DJANGO_SUPERUSER_USERNAME", "Admin")
    email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
    # A senha padrão só vale em desenvolvimento; em produção a variável é obrigatória.
    password = os.environ.get("DJANGO_SUPERUSER_PASSWORD") or ("@Admin123" if settings.DEBUG else None)
    if not password or users.filter(username=username).exists():
        return

    users.create_superuser(username, email, password)
    if verbosity >= 1:
        print(f"Superuser '{username}' created.")
