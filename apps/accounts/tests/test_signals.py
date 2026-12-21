import os
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.accounts.signals import create_superuser

User = get_user_model()


class CreateSuperuserTests(TestCase):
    def setUp(self):
        User.objects.all().delete()

    def run_signal(self, **env):
        with mock.patch.dict(os.environ, env):
            if "DJANGO_SUPERUSER_PASSWORD" not in env:
                os.environ.pop("DJANGO_SUPERUSER_PASSWORD", None)
            create_superuser(apps.get_app_config("accounts"), using="default", verbosity=0)

    @override_settings(DEBUG=True)
    def test_creates_only_one_superuser(self):
        self.run_signal()
        self.run_signal(DJANGO_SUPERUSER_USERNAME="other", DJANGO_SUPERUSER_PASSWORD="pw")
        self.assertEqual(User.objects.filter(is_superuser=True).count(), 1)

    @override_settings(DEBUG=False)
    def test_requires_password_in_production(self):
        self.run_signal()
        self.assertFalse(User.objects.exists())
        self.run_signal(DJANGO_SUPERUSER_USERNAME="root", DJANGO_SUPERUSER_PASSWORD="pw")
        self.assertTrue(User.objects.get(username="root").check_password("pw"))
