from django.core.exceptions import ValidationError
from django.core.validators import (
    FileExtensionValidator,
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from apps.catalog.models import Machine, Part, normalize_code

from . import field_types


class DynamicFormQuerySet(models.QuerySet):
    def with_overview(self):
        """Contagens e páginas usadas nas listagens, sem N+1."""

        # Uma subconsulta por contagem: juntar as tabelas multiplicaria as linhas
        def count(relation):
            same_form = self.model.objects.filter(pk=models.OuterRef("pk")).order_by()
            return models.Subquery(
                same_form.annotate(total=models.Count(relation)).values("total")
            )

        return self.annotate(
            field_count=count("fields"),
            region_count=count("fields__regions"),
            submission_count=count("submissions"),
        ).select_related("part", "machine").prefetch_related(
            models.Prefetch("pages", queryset=FormPage.objects.defer("guides"))
        )


MAX_SHEET_COLUMNS = 31


class DisplayMode(models.TextChoices):
    PDF = "pdf", _("Sobre o PDF")
    SCREEN = "screen", _("Tela para tablet/celular")


class DynamicForm(models.Model):
    title = models.CharField(_("título"), max_length=200)
    slug = models.SlugField(
        _("link público"), max_length=80, unique=True, help_text=_("Endereço do formulário: /f/<link>/")
    )
    description = models.TextField(_("descrição"), blank=True)
    # Peça e máquina da ficha; PROTECT: não se apaga um cadastro ainda usado
    part = models.ForeignKey(
        Part,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="forms",
        verbose_name=_("peça"),
    )
    machine = models.ForeignKey(
        Machine,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="forms",
        verbose_name=_("máquina"),
    )
    pdf = models.FileField(
        _("documento PDF"),
        upload_to="forms/pdfs/",
        blank=True,
        validators=[FileExtensionValidator(["pdf"])],
        help_text=_("Opcional. Depois de salvar, use “Mapear regiões” para definir onde ele é preenchido."),
    )
    scan_code = models.CharField(
        _("código do QR code"),
        max_length=200,
        blank=True,
        db_index=True,
        help_text=_(
            "Texto do QR code da folha de processo / operação que abre este formulário em /ler/. "
            "Ex.: RCF0030A0180 | 010P2. Se não souber, leia o QR em /ler/: a página mostra o texto lido."
        ),
    )
    display_mode = models.CharField(
        _("modo de preenchimento"),
        max_length=10,
        choices=DisplayMode.choices,
        blank=True,
        help_text=_("Em branco: “Sobre o PDF” quando houver PDF; senão, “Tela”."),
    )
    # Folha com várias colunas de registro (ex.: início e meio de turno): cada
    # resposta preenche a próxima coluna livre; configurado em "Mapear regiões"
    sheet_columns = models.PositiveSmallIntegerField(
        _("colunas de registro"),
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(MAX_SHEET_COLUMNS)],
    )
    # Deslocamento horizontal de cada coluna em relação à primeira (fração da largura da página)
    column_offsets = models.JSONField(_("posição das colunas"), default=list, blank=True)
    is_active = models.BooleanField(_("aceitando respostas"), default=True)
    login_required = models.BooleanField(_("exigir login para responder"), default=False)
    one_submission_per_user = models.BooleanField(
        _("uma resposta por usuário"),
        default=False,
        help_text=_("Só vale quando o login é exigido."),
    )
    success_message = models.CharField(
        _("mensagem após envio"), max_length=300, default="Resposta enviada. Obrigado!"
    )
    created_at = models.DateTimeField(_("criado em"), auto_now_add=True)
    updated_at = models.DateTimeField(_("atualizado em"), auto_now=True)

    objects = DynamicFormQuerySet.as_manager()

    class Meta:
        verbose_name = _("formulário")
        verbose_name_plural = _("formulários")
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.display_mode:
            self.display_mode = DisplayMode.PDF if self.pdf else DisplayMode.SCREEN
        self.scan_code = normalize_code(self.scan_code)
        super().save(*args, **kwargs)

    @property
    def uses_sheets(self):
        """Respostas agrupadas em folhas, uma coluna por resposta."""
        return self.sheet_columns > 1

    def get_column_offset(self, column):
        """Deslocamento da coluna (1 = primeira); 0 se não houver posição salva."""
        offsets = self.column_offsets or []
        return offsets[column - 1] if 0 < column <= len(offsets) else 0

    @property
    def uses_pdf_screen(self):
        return self.display_mode == DisplayMode.PDF

    def get_absolute_url(self):
        return reverse("submissions:submit", args=[self.slug])

    @property
    def cover_url(self):
        """Imagem da primeira página do PDF, se houver."""
        pages = self.pages.all()
        return pages[0].get_image_url(self) if pages else ""


class FormPage(models.Model):
    """Página do PDF já convertida em imagem."""

    form = models.ForeignKey(
        DynamicForm, on_delete=models.CASCADE, related_name="pages", verbose_name=_("formulário")
    )
    number = models.PositiveSmallIntegerField(_("número"))
    image = models.FileField(_("imagem"), upload_to="forms/pages/")
    width = models.FloatField(_("largura"))
    height = models.FloatField(_("altura"))
    guides = models.JSONField(_("guias"), default=dict)

    class Meta:
        verbose_name = _("página")
        verbose_name_plural = _("páginas")
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["form", "number"], name="unique_page_number_per_form")
        ]

    def __str__(self):
        return f"{self.form} — {self.number}"

    def get_image_url(self, form):
        # O "v" muda quando o PDF é trocado, para não reaproveitar o cache do navegador
        url = reverse("submissions:page_image", args=[form.slug, self.number])
        return f"{url}?v={self.pk}"


class FormField(models.Model):
    form = models.ForeignKey(
        DynamicForm, on_delete=models.CASCADE, related_name="fields", verbose_name=_("formulário")
    )
    order = models.PositiveIntegerField(_("ordem"), default=0)
    field_type = models.CharField(
        _("tipo"), max_length=30, choices=field_types.get_choices, default="text"
    )
    label = models.CharField(_("pergunta / rótulo"), max_length=300)
    name = models.CharField(
        _("identificador"),
        max_length=50,
        validators=[
            RegexValidator(
                r"^[a-z][a-z0-9_]*$",
                _("Use letras minúsculas, números e _ (começando com letra)."),
            )
        ],
        help_text=_("Nome interno da coluna (ex.: nome_completo)."),
    )
    help_text = models.CharField(_("texto de ajuda"), max_length=300, blank=True)
    placeholder = models.CharField(_("texto de exemplo"), max_length=200, blank=True)
    required = models.BooleanField(_("obrigatório"), default=False)
    min_length = models.PositiveIntegerField(_("mín. de caracteres"), null=True, blank=True)
    max_length = models.PositiveIntegerField(_("máx. de caracteres"), null=True, blank=True)
    min_value = models.CharField(
        _("valor mínimo"), max_length=30, blank=True, help_text=_("Número ou data (AAAA-MM-DD).")
    )
    max_value = models.CharField(_("valor máximo"), max_length=30, blank=True)
    options = models.TextField(_("opções"), blank=True, help_text=_("Uma opção por linha."))
    section = models.CharField(
        _("etapa"),
        max_length=100,
        blank=True,
        help_text=_("Aba no modo Tela. Ex.: Identificação, Verificações, Parâmetros."),
    )
    group = models.CharField(
        _("grupo"), max_length=60, blank=True, help_text=_("Etiqueta curta. Ex.: Segurança, Molde.")
    )
    unit = models.CharField(_("unidade"), max_length=20, blank=True, help_text=_("Ex.: bar, °C, s."))
    is_context = models.BooleanField(
        _("campo de identificação"),
        default=False,
        help_text=_("Máquina, molde, OP, produto, lote… Pode vir preenchido pelo link ou QR code."),
    )
    regex = models.CharField(_("validação (regex)"), max_length=200, blank=True)
    regex_message = models.CharField(_("mensagem de erro da regex"), max_length=200, blank=True)

    class Meta:
        verbose_name = _("campo")
        verbose_name_plural = _("campos")
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["form", "name"], name="unique_field_name_per_form")
        ]

    def __str__(self):
        return self.label

    @property
    def type_handler(self):
        return field_types.FIELD_TYPES[self.field_type]

    def get_options(self):
        if self.type_handler.fixed_choices:
            return [value for value, _label in self.type_handler.fixed_choices]
        return [option.strip() for option in self.options.splitlines() if option.strip()]

    def clean(self):
        handler = field_types.FIELD_TYPES.get(self.field_type)
        if handler is None:
            raise ValidationError({"field_type": _("Tipo desconhecido.")})

        errors = []
        if handler.uses_options and not self.get_options():
            errors.append(_("Informe as opções (uma por linha)."))
        if self.min_length and self.max_length and self.min_length > self.max_length:
            errors.append(_("Mín. de caracteres maior que o máximo."))
        errors += handler.validate_config(self)
        if errors:
            raise ValidationError(errors)

    def get_placed_regions(self, page_numbers):
        """
        Regiões que cobrem o campo no PDF. Retorna vazio se o campo não puder ser
        preenchido só por elas (ex.: uma opção sem região).
        """
        regions = [region for region in self.regions.all() if region.page in page_numbers]
        if self.type_handler.uses_option_regions:
            if not set(self.get_options()) <= {region.option for region in regions}:
                return []
        return regions

    def build_form_field(self):
        return self.type_handler.build_form_field(self)


FRACTION_VALIDATORS = [MinValueValidator(0), MaxValueValidator(1)]


class FieldRegion(models.Model):
    """
    Área do PDF onde o campo é preenchido. Coordenadas de 0 a 1 em relação à
    página, a partir do canto superior esquerdo.
    """

    field = models.ForeignKey(
        FormField, on_delete=models.CASCADE, related_name="regions", verbose_name=_("campo")
    )
    page = models.PositiveSmallIntegerField(_("página"))
    x = models.FloatField(validators=FRACTION_VALIDATORS)
    y = models.FloatField(validators=FRACTION_VALIDATORS)
    width = models.FloatField(_("largura"), validators=FRACTION_VALIDATORS)
    height = models.FloatField(_("altura"), validators=FRACTION_VALIDATORS)
    # Só para tipos com uma região por opção (ex.: C / NC / NA)
    option = models.CharField(_("opção"), max_length=300, blank=True)

    class Meta:
        verbose_name = _("região")
        verbose_name_plural = _("regiões")
        ordering = ["id"]

    def __str__(self):
        return f"{self.field} — {self.page}"
