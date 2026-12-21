import json

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from . import field_types
from .forms import DynamicFormAdminForm
from .models import DynamicForm, FormField
from .services import RegionsError, duplicate_form, rebuild_pages, save_regions

EDITOR_FIELDS = [
    "id",
    "order",
    "field_type",
    "label",
    "name",
    "help_text",
    "placeholder",
    "required",
    "min_length",
    "max_length",
    "min_value",
    "max_value",
    "options",
    "regex",
    "regex_message",
]
REGION_FIELDS = ["page", "x", "y", "width", "height", "option"]


class FormFieldInline(admin.StackedInline):
    model = FormField
    extra = 0
    ordering = ["order", "id"]
    fieldsets = [
        (
            None,
            {
                "fields": [
                    ("order", "field_type", "required"),
                    ("label", "name"),
                    ("help_text", "placeholder"),
                ]
            },
        ),
        (
            _("Regras de validação"),
            {
                "classes": ["collapse"],
                "fields": [
                    ("min_length", "max_length"),
                    ("min_value", "max_value"),
                    "options",
                    ("regex", "regex_message"),
                ],
            },
        ),
    ]


@admin.register(DynamicForm)
class DynamicFormAdmin(admin.ModelAdmin):
    form = DynamicFormAdminForm
    list_display = [
        "form_card",
        "is_active",
        "field_count",
        "submission_count",
        "created",
        "shortcuts",
    ]
    list_editable = ["is_active"]
    list_filter = ["is_active", "login_required"]
    search_fields = ["title", "slug"]
    prepopulated_fields = {"slug": ["title"]}
    inlines = [FormFieldInline]
    fieldsets = [
        (None, {"fields": ["title", "slug", "description", "pdf", "success_message"]}),
        (_("Acesso"), {"fields": ["is_active", "login_required", "one_submission_per_user"]}),
    ]
    actions = ["duplicate"]

    def get_urls(self):
        return [
            path(
                "<int:pk>/regions/",
                self.admin_site.admin_view(self.regions_view),
                name="formbuilder_dynamicform_regions",
            ),
            *super().get_urls(),
        ]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "pdf" in form.changed_data:
            rebuild_pages(obj)

    def regions_view(self, request, pk):
        """Editor visual das regiões: GET abre a página, POST salva (JSON)."""
        dynamic_form = get_object_or_404(DynamicForm, pk=pk)
        if not self.has_change_permission(request, dynamic_form):
            raise PermissionDenied
        if request.method == "POST":
            return self._save_regions(request, dynamic_form)
        if not dynamic_form.pages.exists():
            self.message_user(request, _("Envie um PDF e salve antes de mapear as regiões."))
            return redirect("admin:formbuilder_dynamicform_change", pk)

        context = {
            **self.admin_site.each_context(request),
            "opts": self.opts,
            "original": dynamic_form,
            "title": _("Mapear regiões"),
            "editor_data": {
                "pages": [
                    {
                        "number": page.number,
                        "url": page.get_image_url(dynamic_form),
                        "width": page.width,
                        "height": page.height,
                        "guides": page.guides,
                    }
                    for page in dynamic_form.pages.all()
                ],
                "types": [
                    {
                        "code": code,
                        "name": str(handler.name),
                        "optionRegions": handler.uses_option_regions,
                        "settings": handler.settings,
                    }
                    for code, handler in field_types.FIELD_TYPES.items()
                ],
                "fields": self._serialize_fields(dynamic_form),
            },
        }
        return render(request, "admin/formbuilder/dynamicform/regions.html", context)

    def _save_regions(self, request, dynamic_form):
        try:
            payload = json.loads(request.body)
            save_regions(dynamic_form, payload["fields"], payload["deleted"])
        except RegionsError as error:
            return JsonResponse({"errors": error.errors}, status=400)
        except (ValueError, KeyError, TypeError, AttributeError):
            return JsonResponse({"errors": {}}, status=400)
        return JsonResponse({"fields": self._serialize_fields(dynamic_form)})

    @staticmethod
    def _serialize_fields(dynamic_form):
        return [
            {
                **{name: getattr(field, name) for name in EDITOR_FIELDS},
                "regions": [
                    {name: getattr(region, name) for name in REGION_FIELDS}
                    for region in field.regions.all()
                ],
            }
            for field in dynamic_form.fields.prefetch_related("regions")
        ]

    def get_queryset(self, request):
        return super().get_queryset(request).with_overview()

    @admin.display(description=_("formulário"), ordering="title")
    def form_card(self, obj):
        if obj.cover_url:
            cover = format_html('<img class="sheet" src="{}" alt="" loading="lazy">', obj.cover_url)
        else:
            cover = format_html('<span class="{}"></span>', "sheet")
        return format_html(
            '<span class="form-card">{}<span><strong>{}</strong><small>{}</small></span></span>',
            cover,
            obj.title,
            obj.get_absolute_url(),
        )

    @admin.display(description=_("campos"), ordering="field_count")
    def field_count(self, obj):
        return obj.field_count

    @admin.display(description=_("respostas"), ordering="submission_count")
    def submission_count(self, obj):
        url = reverse("admin:submissions_submission_changelist")
        return format_html(
            '<a href="{}?form__id__exact={}">{}</a>', url, obj.pk, obj.submission_count
        )

    @admin.display(description=_("criado em"), ordering="created_at")
    def created(self, obj):
        return date_format(timezone.localtime(obj.created_at), "d/m/Y H:i")

    @admin.display(description=_("atalhos"))
    def shortcuts(self, obj):
        links = [
            (obj.get_absolute_url(), _("Abrir")),
            (reverse("submissions:export", args=[obj.pk, "xlsx"]), "Excel"),
            (reverse("submissions:export", args=[obj.pk, "csv"]), "CSV"),
        ]
        if obj.pdf:
            url = reverse("admin:formbuilder_dynamicform_regions", args=[obj.pk])
            links.insert(0, (url, _("Mapear")))
        return format_html(
            '<span class="shortcuts">{}</span>',
            format_html_join("", '<a href="{}">{}</a>', links),
        )

    @admin.action(description=_("Duplicar formulários selecionados"))
    def duplicate(self, request, queryset):
        for form in queryset:
            duplicate_form(form)
        self.message_user(request, _("Formulário(s) duplicado(s)."))
