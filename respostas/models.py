from django.conf import settings
from django.db import models

from formularios.models import Formulario


class Resposta(models.Model):
    formulario = models.ForeignKey(Formulario, on_delete=models.CASCADE, related_name="respostas")
    dados = models.JSONField(default=dict)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    ip = models.GenericIPAddressField(null=True, blank=True)
    criado_em = models.DateTimeField("enviado em", auto_now_add=True)

    class Meta:
        verbose_name = "resposta"
        verbose_name_plural = "respostas"
        ordering = ["-criado_em"]

    def __str__(self):
        return f"Resposta #{self.pk} — {self.formulario}"
