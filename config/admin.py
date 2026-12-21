from datetime import timedelta

from django.contrib.admin import AdminSite
from django.utils import timezone

# Ordem das seções no menu; as demais vão para o fim
APP_ORDER = ["formbuilder", "catalog", "submissions", "accounts", "auth"]


class FichaZeroAdminSite(AdminSite):
    site_header = "Gestão de Formulários"
    site_title = "FichaZero"
    index_title = "Painel"
    index_template = "admin/dashboard.html"
    # O menu fica em templates/admin/base_site.html
    enable_nav_sidebar = False

    def get_app_list(self, request, app_label=None):
        apps = super().get_app_list(request, app_label)
        position = {label: index for index, label in enumerate(APP_ORDER)}
        return sorted(apps, key=lambda app: position.get(app["app_label"], len(position)))

    def index(self, request, extra_context=None):
        return super().index(request, {**self._dashboard_context(request), **(extra_context or {})})

    def _dashboard_context(self, request):
        # Importação tardia: os models ainda não existem quando o site é criado
        from apps.formbuilder.models import DynamicForm
        from apps.submissions.models import Submission

        context = {}
        if request.user.has_perm("formbuilder.view_dynamicform"):
            context["forms"] = DynamicForm.objects.with_overview()
            context["open_form_count"] = DynamicForm.objects.filter(is_active=True).count()
        if request.user.has_perm("submissions.view_submission"):
            today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
            submissions = Submission.objects.select_related("form", "user")
            context["latest_submissions"] = submissions[:8]
            context["today_count"] = submissions.filter(created_at__gte=today).count()
            context["week_count"] = submissions.filter(
                created_at__gte=today - timedelta(days=6)
            ).count()
        return context
