from django.contrib.admin.apps import AdminConfig


class FichaZeroAdminConfig(AdminConfig):
    default_site = "config.admin.FichaZeroAdminSite"
