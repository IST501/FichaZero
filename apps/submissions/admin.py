from django.contrib import admin
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from apps.formbuilder.validators import SIGNATURE_PREFIX

from .exporters import format_value
from .models import Submission


def _format_answer(value):
    if isinstance(value, str) and value.startswith(SIGNATURE_PREFIX):
        return format_html('<img src="{}" alt="" class="signature">', value)
    return format_value(value)


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ["id", "form", "summary", "user", "created", "pdf_link"]
    list_filter = ["form", "created_at"]
    list_select_related = ["form", "user"]
    date_hierarchy = "created_at"
    readonly_fields = ["form", "user", "ip_address", "created_at", "pdf_link", "formatted_data"]
    exclude = ["data"]

    def has_add_permission(self, request):
        return False

    @admin.display(description=_("enviado em"), ordering="created_at")
    def created(self, obj):
        return date_format(timezone.localtime(obj.created_at), "d/m/Y H:i")

    @admin.display(description=_("resumo"))
    def summary(self, obj):
        values = list(obj.data.values())[:3]
        return " | ".join(str(format_value(value)) for value in values)[:120]

    @admin.display(description=_("PDF preenchido"))
    def pdf_link(self, obj):
        if not obj.form.pdf:
            return "-"
        url = reverse("submissions:submission_pdf", args=[obj.pk])
        return format_html('<a href="{}" target="_blank">PDF</a>', url)

    @admin.display(description=_("respostas"))
    def formatted_data(self, obj):
        labels = dict(obj.form.fields.values_list("name", "label"))
        rows = format_html_join(
            "",
            "<tr><th scope='row'>{}</th><td>{}</td></tr>",
            ((labels.get(name, name), _format_answer(value)) for name, value in obj.data.items()),
        )
        return format_html('<table class="answers">{}</table>', rows)
