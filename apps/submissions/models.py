from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.formbuilder.models import DynamicForm


class Sheet(models.Model):
    """
    Folha de registro: agrupa as respostas de um formulário com várias colunas
    (ex.: início e meio de turno), uma coluna por resposta, como no papel.
    """

    form = models.ForeignKey(
        DynamicForm, on_delete=models.CASCADE, related_name="sheets", verbose_name=_("formulário")
    )
    number = models.PositiveIntegerField(_("número"))
    # Identificação que veio pelo link / QR code (ex.: máquina): uma folha em andamento para cada
    context = models.JSONField(_("identificação"), default=dict, blank=True)
    context_key = models.CharField(max_length=500, blank=True, editable=False)
    created_at = models.DateTimeField(_("aberta em"), auto_now_add=True)
    closed_at = models.DateTimeField(_("completa em"), null=True, blank=True)

    class Meta:
        verbose_name = _("folha")
        verbose_name_plural = _("folhas")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["form", "number"], name="unique_sheet_number_per_form"),
            # No máximo uma folha em andamento por formulário e identificação
            models.UniqueConstraint(
                fields=["form", "context_key"],
                condition=models.Q(closed_at__isnull=True),
                name="one_open_sheet_per_context",
            ),
        ]

    def __str__(self):
        return f"{self.form} — folha {self.number}"

    @property
    def is_complete(self):
        return self.closed_at is not None


class Submission(models.Model):
    form = models.ForeignKey(
        DynamicForm, on_delete=models.CASCADE, related_name="submissions", verbose_name=_("formulário")
    )
    # RESTRICT: não se apaga uma folha com registros; apagar o formulário inteiro leva tudo
    sheet = models.ForeignKey(
        Sheet,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="submissions",
        verbose_name=_("folha"),
    )
    column = models.PositiveSmallIntegerField(_("coluna"), null=True, blank=True)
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
        constraints = [
            models.UniqueConstraint(fields=["sheet", "column"], name="unique_column_per_sheet"),
        ]

    def __str__(self):
        return f"Resposta #{self.pk} — {self.form}"
