from django.contrib import admin
from django.db.models import Count
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from apps.formbuilder.validators import SIGNATURE_PREFIX

from .exporters import format_value
from .models import Sheet, Submission


def _format_answer(value):
    if isinstance(value, str) and value.startswith(SIGNATURE_PREFIX):
        return format_html('<img src="{}" alt="" class="signature">', value)
    return format_value(value)


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ["id", "form", "sheet_column", "summary", "user", "created", "pdf_link"]
    list_filter = ["form", "created_at"]
    list_select_related = ["form", "user", "sheet"]
    date_hierarchy = "created_at"
    readonly_fields = [
        "form", "sheet_column", "user", "ip_address", "created_at", "pdf_link", "formatted_data",
    ]
    exclude = ["data", "sheet", "column"]

    def has_add_permission(self, request):
        return False

    @admin.display(description=_("enviado em"), ordering="created_at")
    def created(self, obj):
        return date_format(timezone.localtime(obj.created_at), "d/m/Y H:i")

    @admin.display(description=_("folha / coluna"), ordering="sheet__number")
    def sheet_column(self, obj):
        if not obj.sheet_id:
            return "-"
        url = reverse("submissions:sheet_pdf", args=[obj.sheet_id])
        return format_html('<a href="{}" target="_blank">{} · {}</a>', url, obj.sheet.number, obj.column)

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


@admin.register(Sheet)
class SheetAdmin(admin.ModelAdmin):
    """Folhas de registro: só consulta; os registros não se alteram (rastreabilidade)."""

    list_display = ["number", "form", "identification", "progress", "opened", "completed", "pdf_link"]
    list_filter = ["form", ("closed_at", admin.EmptyFieldListFilter)]
    list_select_related = ["form"]
    search_fields = ["form__title", "context"]
    readonly_fields = ["form", "number", "identification", "progress", "opened", "completed", "pdf_link", "entries"]
    exclude = ["context", "closed_at"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(filled=Count("submissions"))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description=_("identificação"))
    def identification(self, obj):
        return " · ".join(str(value) for value in obj.context.values()) or "-"

    @admin.display(description=_("colunas"), ordering="filled")
    def progress(self, obj):
        status = _("completa") if obj.is_complete else _("em andamento")
        return f"{obj.filled} / {obj.form.sheet_columns} ({status})"

    @admin.display(description=_("aberta em"), ordering="created_at")
    def opened(self, obj):
        return date_format(timezone.localtime(obj.created_at), "d/m/Y H:i")

    @admin.display(description=_("completa em"), ordering="closed_at")
    def completed(self, obj):
        return date_format(timezone.localtime(obj.closed_at), "d/m/Y H:i") if obj.closed_at else "-"

    @admin.display(description=_("PDF"))
    def pdf_link(self, obj):
        if not obj.form.pdf:
            return "-"
        url = reverse("submissions:sheet_pdf", args=[obj.pk])
        return format_html('<a href="{}" target="_blank">PDF</a>', url)

    @admin.display(description=_("registros"))
    def entries(self, obj):
        rows = format_html_join(
            "",
            "<tr><td>{}</td><td>{}</td><td>{}</td><td><a href='{}'>#{}</a></td></tr>",
            (
                (
                    submission.column,
                    date_format(timezone.localtime(submission.created_at), "d/m/Y H:i"),
                    submission.user or "-",
                    reverse("admin:submissions_submission_change", args=[submission.pk]),
                    submission.pk,
                )
                for submission in obj.submissions.select_related("user").order_by("column")
            ),
        )
        return format_html(
            '<table class="answers"><tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th></tr>{}</table>',
            _("Coluna"), _("Enviado em"), _("Usuário"), _("Resposta"), rows,
        )
