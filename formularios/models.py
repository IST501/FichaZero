from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.urls import reverse

from . import tipos


class Formulario(models.Model):
    titulo = models.CharField("título", max_length=200)
    slug = models.SlugField("link público", max_length=80, unique=True,
                            help_text="Endereço do formulário: /f/<link>/")
    descricao = models.TextField("descrição", blank=True)
    ativo = models.BooleanField("aceitando respostas", default=True)
    exigir_login = models.BooleanField("exigir login para responder", default=False)
    uma_resposta_por_usuario = models.BooleanField(
        "uma resposta por usuário", default=False, help_text="Só vale quando o login é exigido.")
    mensagem_final = models.CharField("mensagem após envio", max_length=300,
                                      default="Resposta enviada. Obrigado!")
    criado_em = models.DateTimeField("criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        verbose_name = "formulário"
        verbose_name_plural = "formulários"
        ordering = ["-criado_em"]

    def __str__(self):
        return self.titulo

    def get_absolute_url(self):
        return reverse("respostas:preencher", args=[self.slug])


class Campo(models.Model):
    formulario = models.ForeignKey(Formulario, on_delete=models.CASCADE, related_name="campos")
    ordem = models.PositiveIntegerField(default=0)
    tipo = models.CharField(max_length=30, choices=tipos.choices, default="texto")
    rotulo = models.CharField("pergunta / rótulo", max_length=300)
    nome = models.CharField(
        "identificador", max_length=50,
        validators=[RegexValidator(r"^[a-z][a-z0-9_]*$", "Use letras minúsculas, números e _ (começando com letra).")],
        help_text="Nome interno da coluna (ex.: nome_completo).")
    ajuda = models.CharField("texto de ajuda", max_length=300, blank=True)
    placeholder = models.CharField("texto de exemplo", max_length=200, blank=True)
    obrigatorio = models.BooleanField("obrigatório", default=False)
    min_caracteres = models.PositiveIntegerField("mín. caracteres", null=True, blank=True)
    max_caracteres = models.PositiveIntegerField("máx. caracteres", null=True, blank=True)
    valor_minimo = models.CharField("valor mínimo", max_length=30, blank=True,
                                    help_text="Número ou data (AAAA-MM-DD).")
    valor_maximo = models.CharField("valor máximo", max_length=30, blank=True)
    opcoes = models.TextField("opções", blank=True, help_text="Uma opção por linha.")
    regex = models.CharField("validação (regex)", max_length=200, blank=True)
    mensagem_regex = models.CharField("mensagem de erro da regex", max_length=200, blank=True)

    class Meta:
        verbose_name = "campo"
        verbose_name_plural = "campos"
        ordering = ["ordem", "id"]
        constraints = [models.UniqueConstraint(fields=["formulario", "nome"], name="nome_unico_por_formulario")]

    def __str__(self):
        return self.rotulo

    @property
    def tipo_obj(self):
        return tipos.TIPOS[self.tipo]

    def lista_opcoes(self):
        return [o.strip() for o in self.opcoes.splitlines() if o.strip()]

    def clean(self):
        erros = []
        t = tipos.TIPOS.get(self.tipo)
        if t is None:
            raise ValidationError({"tipo": "Tipo desconhecido."})
        if t.usa_opcoes and not self.lista_opcoes():
            erros.append("Informe as opções (uma por linha).")
        if self.min_caracteres and self.max_caracteres and self.min_caracteres > self.max_caracteres:
            erros.append("Mín. de caracteres maior que o máximo.")
        erros += t.validar_config(self)
        if erros:
            raise ValidationError(erros)

    def form_field(self):
        return self.tipo_obj.form_field(self)
