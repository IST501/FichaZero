from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.formbuilder.models import DynamicForm


class Submission(models.Model):
    form = models.ForeignKey(
        DynamicForm, on_delete=models.CASCADE, related_name="submissions", verbose_name=_("formulário")
    )
    data = models.JSONField(_("dados"), default=dict)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="submissions",
        verbose_name=_("usuário"),
    )
    ip_address = models.GenericIPAddressField(_("endereço IP"), null=True, blank=True)
    created_at = models.DateTimeField(_("enviado em"), auto_now_add=True)

    class Meta:
        verbose_name = _("resposta")
        verbose_name_plural = _("respostas")
        ordering = ["-created_at"]

    def __str__(self):
        return f"Resposta #{self.pk} — {self.form}"
