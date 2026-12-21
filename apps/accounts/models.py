from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Usuário próprio do projeto, para permitir novos campos no futuro."""
