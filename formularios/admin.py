from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .models import Campo, Formulario


class CampoInline(admin.StackedInline):
    model = Campo
    extra = 0
    ordering = ["ordem", "id"]
    fieldsets = [
        (None, {"fields": [("ordem", "tipo", "obrigatorio"), ("rotulo", "nome"), ("ajuda", "placeholder")]}),
        ("Regras de validação", {
            "classes": ["collapse"],
            "fields": [("min_caracteres", "max_caracteres"), ("valor_minimo", "valor_maximo"),
                       "opcoes", ("regex", "mensagem_regex")],
        }),
    ]


@admin.register(Formulario)
class FormularioAdmin(admin.ModelAdmin):
    list_display = ["titulo", "link_publico", "ativo", "qtd_campos", "qtd_respostas", "exportar", "criado_em"]
    list_editable = ["ativo"]
    list_filter = ["ativo", "exigir_login"]
    search_fields = ["titulo", "slug"]
    prepopulated_fields = {"slug": ["titulo"]}
    inlines = [CampoInline]
    fieldsets = [
        (None, {"fields": ["titulo", "slug", "descricao", "mensagem_final"]}),
        ("Acesso", {"fields": ["ativo", "exigir_login", "uma_resposta_por_usuario"]}),
    ]
    actions = ["duplicar"]

    @admin.display(description="link público")
    def link_publico(self, obj):
        url = obj.get_absolute_url()
        return format_html('<a href="{}" target="_blank">{}</a>', url, url)

    @admin.display(description="campos")
    def qtd_campos(self, obj):
        return obj.campos.count()

    @admin.display(description="respostas")
    def qtd_respostas(self, obj):
        n = obj.respostas.count()
        url = reverse("admin:respostas_resposta_changelist") + f"?formulario__id__exact={obj.pk}"
        return format_html('<a href="{}">{}</a>', url, n)

    @admin.display(description="exportar")
    def exportar(self, obj):
        return format_html(
            '<a href="{}">Excel</a> · <a href="{}">CSV</a>',
            reverse("respostas:exportar", args=[obj.pk, "xlsx"]),
            reverse("respostas:exportar", args=[obj.pk, "csv"]),
        )

    @admin.action(description="Duplicar formulários selecionados")
    def duplicar(self, request, queryset):
        for f in queryset:
            campos = list(f.campos.all())
            f.pk = None
            f.titulo += " (cópia)"
            base, i = f.slug + "-copia", 1
            f.slug = base
            while Formulario.objects.filter(slug=f.slug).exists():
                i += 1
                f.slug = f"{base}-{i}"
            f.save()
            for c in campos:
                c.pk = None
                c.formulario = f
                c.save()
        self.message_user(request, "Formulário(s) duplicado(s).")
