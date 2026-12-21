from django.db import models
from django.utils.translation import gettext_lazy as _


def normalize_code(code):
    """Códigos em maiúsculas e com espaços simples, para não cadastrar o mesmo item duas vezes."""
    return " ".join(code.split()).upper()


class CatalogItem(models.Model):
    """Base dos cadastros: cada um declara seu "code" (único) e "name"."""

    is_active = models.BooleanField(
        _("ativo"), default=True, help_text=_("Inativos não aparecem na escolha de novos formulários.")
    )
    created_at = models.DateTimeField(_("criado em"), auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} — {self.name}" if self.name else self.code

    def save(self, *args, **kwargs):
        self.code = normalize_code(self.code)
        super().save(*args, **kwargs)

    def validate_unique(self, exclude=None):
        # Compara já normalizado: "jm  668" é o mesmo que "JM 668"
        self.code = normalize_code(self.code)
        super().validate_unique(exclude)


class Part(CatalogItem):
    """Peça (part number)."""

    code = models.CharField(
        _("part number"), max_length=50, unique=True, help_text=_("Ex.: RCF0030A0180")
    )
    revision = models.CharField(_("revisão"), max_length=20, blank=True, help_text=_("Ex.: 02"))
    name = models.CharField(
        _("nome da peça"), max_length=200, blank=True, help_text=_("Ex.: Corpo do Canister FCA 341")
    )
    customer = models.CharField(_("cliente"), max_length=100, blank=True)
    customer_code = models.CharField(_("código no cliente"), max_length=50, blank=True)

    class Meta(CatalogItem.Meta):
        verbose_name = _("peça")
        verbose_name_plural = _("peças")


class Machine(CatalogItem):
    code = models.CharField(_("código"), max_length=50, unique=True, help_text=_("Ex.: JM 668"))
    name = models.CharField(_("descrição"), max_length=200, blank=True)
    location = models.CharField(
        _("tipo / local"), max_length=100, blank=True, help_text=_("Ex.: Injetora")
    )

    class Meta(CatalogItem.Meta):
        verbose_name = _("máquina")
        verbose_name_plural = _("máquinas")
