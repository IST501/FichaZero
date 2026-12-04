from django.contrib import admin
from django.utils.html import format_html, format_html_join

from .models import Resposta


@admin.register(Resposta)
class RespostaAdmin(admin.ModelAdmin):
    list_display = ["id", "formulario", "resumo", "usuario", "criado_em"]
    list_filter = ["formulario", "criado_em"]
    date_hierarchy = "criado_em"
    readonly_fields = ["formulario", "usuario", "ip", "criado_em", "dados_formatados"]
    exclude = ["dados"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="resumo")
    def resumo(self, obj):
        itens = list(obj.dados.items())[:3]
        return " | ".join(f"{v}" for _, v in itens)[:120]

    @admin.display(description="respostas")
    def dados_formatados(self, obj):
        rotulos = {c.nome: c.rotulo for c in obj.formulario.campos.all()}
        linhas = format_html_join(
            "", "<tr><th style='text-align:left;padding-right:16px'>{}</th><td>{}</td></tr>",
            ((rotulos.get(k, k), ", ".join(v) if isinstance(v, list) else v) for k, v in obj.dados.items()),
        )
        return format_html("<table>{}</table>", linhas)
