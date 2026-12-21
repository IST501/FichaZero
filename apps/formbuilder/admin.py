import json

from django.conf import settings
from django.contrib import admin, messages
from django.db import transaction
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from . import ai, field_types, qr
from .forms import (
    DynamicFormAdminForm,
    FieldTableFormSet,
    SuggestedFieldFormSet,
    SuggestionSourceForm,
)
from .models import DynamicForm, FieldRegion, FormField
from .services import (
    ColumnsError,
    RegionsError,
    add_suggested_fields,
    duplicate_form,
    rebuild_pages,
    save_regions,
)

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
    "section",
    "group",
    "unit",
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
                    ("section", "group", "is_context"),
                ]
            },
        ),
        (
            _("Regras de validação"),
            {
                "classes": ["collapse"],
                "fields": [
                    ("min_length", "max_length"),
                    ("min_value", "max_value", "unit"),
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
    list_filter = [
        "is_active",
        # Peças e máquinas ocultas por enquanto: o código do QR já faz a vinculação. Para reativar, descomente.
        # ("part", admin.RelatedOnlyFieldListFilter),
        # ("machine", admin.RelatedOnlyFieldListFilter),
        "login_required",
    ]
    search_fields = ["title", "slug", "scan_code"]
    # Peças e máquinas ocultas por enquanto: o código do QR já faz a vinculação. Para reativar, descomente.
    # search_fields = ["title", "slug", "part__code", "part__name", "machine__code", "scan_code"]
    # autocomplete_fields = ["part", "machine"]
    prepopulated_fields = {"slug": ["title"]}
    inlines = [FormFieldInline]
    fieldsets = [
        (
            None,
            {"fields": ["title", "slug", "description", "pdf", "display_mode", "success_message"]},
        ),
        (_("QR code"), {"fields": ["scan_code"]}),
        # Peças e máquinas ocultas por enquanto: o código do QR já faz a vinculação. Para reativar, descomente.
        # (_("Peça, máquina e QR code"), {"fields": [("part", "machine"), "scan_code"]}),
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
            path(
                "<int:pk>/duplicate/",
                self.admin_site.admin_view(self.duplicate_view),
                name="formbuilder_dynamicform_duplicate",
            ),
            path(
                "<int:pk>/qr/",
                self.admin_site.admin_view(self.qr_view),
                name="formbuilder_dynamicform_qr",
            ),
            path(
                "<int:pk>/fields/",
                self.admin_site.admin_view(self.fields_view),
                name="formbuilder_dynamicform_fields",
            ),
            path(
                "<int:pk>/suggest/",
                self.admin_site.admin_view(self.suggest_view),
                name="formbuilder_dynamicform_suggest",
            ),
            *super().get_urls(),
        ]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "pdf" in form.changed_data:
            rebuild_pages(obj)
            if change and obj.pdf and FieldRegion.objects.filter(field__form=obj).exists():
                self.message_user(
                    request,
                    _("PDF trocado. As regiões foram mantidas: confira em “Mapear regiões” se a folha nova tem o mesmo layout."),
                    messages.WARNING,
                )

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
                        "fixedOptions": [value for value, _label in handler.fixed_choices],
                        "settings": handler.settings,
                    }
                    for code, handler in field_types.FIELD_TYPES.items()
                ],
                "fields": self._serialize_fields(dynamic_form),
                "columns": {"count": dynamic_form.sheet_columns, "offsets": dynamic_form.column_offsets},
            },
        }
        return render(request, "admin/formbuilder/dynamicform/regions.html", context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        dynamic_form = self.get_object(request, object_id)
        if (
            request.method == "GET"
            and dynamic_form
            and not dynamic_form.login_required
            and dynamic_form.fields.filter(field_type="auto_user").exists()
        ):
            self.message_user(
                request,
                _("Este formulário tem o campo “Responsável” automático, mas não exige login: ele ficará em branco. Marque “exigir login para responder”."),
                messages.WARNING,
            )
        extra_context = {**(extra_context or {}), "ai_enabled": settings.FICHAZERO_AI_ENABLED}
        return super().change_view(request, object_id, form_url, extra_context)

    def duplicate_view(self, request, pk):
        """Duplica o formulário (POST) e abre a cópia para ajuste."""
        dynamic_form = get_object_or_404(DynamicForm, pk=pk)
        if request.method != "POST":
            return redirect("admin:formbuilder_dynamicform_change", pk)
        if not (self.has_view_permission(request, dynamic_form) and self.has_add_permission(request)):
            raise PermissionDenied
        copy = duplicate_form(dynamic_form)
        self.message_user(
            request,
            _("Cópia criada, ainda sem aceitar respostas e sem código de QR. Ajuste o título e o link, "
              "troque o PDF se for de outra peça e revise as especificações em “Editar campos em tabela”."),
        )
        return redirect("admin:formbuilder_dynamicform_change", copy.pk)

    def qr_view(self, request, pk):
        """QR code do formulário: página com o QR, downloads (?format=png|svg) e etiqueta (?label=1)."""
        dynamic_form = get_object_or_404(DynamicForm.objects.select_related("part", "machine"), pk=pk)
        if not self.has_view_permission(request, dynamic_form):
            raise PermissionDenied
        base_url = qr.get_base_url(request)
        url = qr.get_qr_url(dynamic_form, base_url)
        code = qr.make_qr(url)

        file_format = request.GET.get("format")
        if file_format in ("png", "svg"):
            if file_format == "png":
                response = HttpResponse(qr.to_png(code), content_type="image/png")
            else:
                response = HttpResponse(qr.to_svg(code), content_type="image/svg+xml")
            response["Content-Disposition"] = f'attachment; filename="qr-{dynamic_form.slug}.{file_format}"'
            return response

        context = {
            **self.admin_site.each_context(request),
            "opts": self.opts,
            "original": dynamic_form,
            "title": _("QR code"),
            "qr_svg": qr.to_svg(code, inline=True),
            "qr_url": url,
            "configured_base": bool(settings.FICHAZERO_PUBLIC_URL),
            "unstable_host": qr.is_unstable_host(base_url),
        }
        template = "label" if request.GET.get("label") else "qr"
        return render(request, f"admin/formbuilder/dynamicform/{template}.html", context)

    def fields_view(self, request, pk):
        """Edição rápida dos campos em tabela (rótulos, especificações, unidades)."""
        dynamic_form = get_object_or_404(DynamicForm, pk=pk)
        if not self.has_change_permission(request, dynamic_form):
            raise PermissionDenied
        queryset = dynamic_form.fields.all()
        formset = FieldTableFormSet(request.POST or None, queryset=queryset)
        if request.method == "POST" and formset.is_valid():
            with transaction.atomic():
                formset.save()
            self.message_user(request, _("Campos salvos."))
            return redirect("admin:formbuilder_dynamicform_change", pk)
        context = {
            **self.admin_site.each_context(request),
            "opts": self.opts,
            "original": dynamic_form,
            "title": _("Editar campos em tabela"),
            "formset": formset,
        }
        return render(request, "admin/formbuilder/dynamicform/fields.html", context)

    def suggest_view(self, request, pk):
        """
        Sugestão de campos por IA: envia o documento, mostra a tabela de revisão e
        só então cria os campos.
        """
        if not settings.FICHAZERO_AI_ENABLED:
            raise Http404
        dynamic_form = get_object_or_404(DynamicForm, pk=pk)
        if not self.has_change_permission(request, dynamic_form):
            raise PermissionDenied
        context = {
            **self.admin_site.each_context(request),
            "opts": self.opts,
            "original": dynamic_form,
            "title": _("Sugerir campos com IA"),
            "configured": ai.is_configured(),
            "model_name": settings.FICHAZERO_AI_MODEL,
        }
        source_form = SuggestionSourceForm(dynamic_form=dynamic_form)
        formset = None

        if request.method == "POST" and context["configured"]:
            if "form-TOTAL_FORMS" in request.POST:
                formset = SuggestedFieldFormSet(request.POST)
                if formset.is_valid():
                    try:
                        created = add_suggested_fields(dynamic_form, formset.cleaned_data)
                    except RegionsError as error:
                        for index, messages in error.errors.items():
                            for message in messages:
                                formset.forms[index].add_error(None, message)
                    else:
                        self.message_user(
                            request,
                            _("%(count)d campo(s) adicionado(s) ao formulário.") % {"count": len(created)},
                        )
                        return redirect("admin:formbuilder_dynamicform_change", pk)
            else:
                source_form = SuggestionSourceForm(
                    request.POST, request.FILES, dynamic_form=dynamic_form
                )
                if source_form.is_valid():
                    try:
                        suggestions = ai.suggest_fields(*source_form.cleaned_data["source"])
                    except ai.SuggestionError as error:
                        source_form.add_error(None, str(error))
                    else:
                        initial = [
                            {**field, "include": True, "options": "\n".join(field["options"])}
                            for field in suggestions
                        ]
                        formset = SuggestedFieldFormSet(initial=initial)
                        if not initial:
                            source_form.add_error(None, _("A IA não encontrou campos neste documento."))
                            formset = None

        context.update(source_form=source_form, formset=formset)
        return render(request, "admin/formbuilder/dynamicform/suggest.html", context)

    def _save_regions(self, request, dynamic_form):
        try:
            payload = json.loads(request.body)
            with transaction.atomic():
                save_regions(dynamic_form, payload["fields"], payload["deleted"], payload.get("columns"))
        except RegionsError as error:
            return JsonResponse({"errors": error.errors}, status=400)
        except ColumnsError as error:
            return JsonResponse({"errors": {}, "columns": str(error)}, status=400)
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
        # Peças e máquinas ocultas por enquanto: o código do QR já faz a vinculação. Para reativar, descomente.
        # identification = " · ".join(item.code for item in (obj.part, obj.machine) if item)
        # return format_html(
        #     '<span class="form-card">{}<span><strong>{}</strong>{}<small>{}</small></span></span>',
        #     cover,
        #     obj.title,
        #     format_html('<small class="form-ident">{}</small>', identification) if identification else "",
        #     obj.get_absolute_url(),
        # )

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
