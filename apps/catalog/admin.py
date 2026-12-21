from django.contrib import admin
from django.db.models import Count
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Machine, Part


class CatalogItemAdmin(admin.ModelAdmin):
    """Base dos cadastros: contagem de formulários e atalhos para eles."""

    list_editable = ["is_active"]
    list_filter = ["is_active"]
    # Nome do filtro desse cadastro na lista de formulários (ex.: "part")
    form_lookup = ""

    def get_search_results(self, request, queryset, search_term):
        # Na escolha da peça / máquina de um formulário, só os ativos
        queryset, may_have_duplicates = super().get_search_results(request, queryset, search_term)
        if request.GET.get("model_name") == "dynamicform":
            queryset = queryset.filter(is_active=True)
        return queryset, may_have_duplicates

    def get_queryset(self, request):
        # Com a contagem (GROUP BY) o Django ignora a ordem padrão: repete aqui
        return super().get_queryset(request).annotate(form_count=Count("forms")).order_by("code")

    @admin.display(description=_("formulários"), ordering="form_count")
    def forms_link(self, obj):
        url = reverse("admin:formbuilder_dynamicform_changelist")
        return format_html('<a href="{}?{}__id__exact={}">{}</a>', url, self.form_lookup, obj.pk, obj.form_count)

    @admin.display(description=_("atalhos"))
    def new_form_link(self, obj):
        url = reverse("admin:formbuilder_dynamicform_add")
        return format_html(
            '<span class="shortcuts"><a href="{}?{}={}">{}</a></span>', url, self.form_lookup, obj.pk, _("Novo formulário")
        )


# Peças e máquinas ocultas por enquanto: o código do QR já faz a vinculação. Para reativar, descomente.
# @admin.register(Part)
class PartAdmin(CatalogItemAdmin):
    list_display = ["code", "revision", "name", "customer", "customer_code", "forms_link", "is_active", "new_form_link"]
    list_display_links = ["code"]
    search_fields = ["code", "name", "customer", "customer_code"]
    fields = [("code", "revision"), "name", ("customer", "customer_code"), "is_active"]
    form_lookup = "part"


# Peças e máquinas ocultas por enquanto: o código do QR já faz a vinculação. Para reativar, descomente.
# @admin.register(Machine)
class MachineAdmin(CatalogItemAdmin):
    list_display = ["code", "name", "location", "forms_link", "is_active", "new_form_link"]
    list_display_links = ["code"]
    search_fields = ["code", "name", "location"]
    fields = ["code", "name", "location", "is_active"]
    form_lookup = "machine"
