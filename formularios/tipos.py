"""
Registro de tipos de campo — o ponto modular do sistema.

Para criar um tipo novo:

    @registrar
    class TipoTelefone(TipoTexto):
        codigo = "telefone"
        nome = "Telefone"

        def validadores(self, campo):
            return super().validadores(campo) + [RegexValidator(r"^\\(?\\d{2}\\)?\\s?9?\\d{4}-?\\d{4}$", "Telefone inválido.")]

Ele aparece automaticamente na lista de tipos do admin (sem migration).
"""
import re
from datetime import date
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

TIPOS = {}


def registrar(cls):
    TIPOS[cls.codigo] = cls()
    return cls


def choices():
    return [(k, t.nome) for k, t in TIPOS.items()]


class TipoBase:
    codigo = ""
    nome = ""
    usa_opcoes = False          # exige preencher "opções"
    usa_caracteres = False      # usa min/max de caracteres
    usa_limites = False         # usa valor mínimo/máximo

    def kwargs(self, campo):
        kw = {"label": campo.rotulo, "required": campo.obrigatorio, "help_text": campo.ajuda}
        if campo.placeholder:
            kw["widget"] = self.widget(campo, placeholder=campo.placeholder)
        else:
            w = self.widget(campo)
            if w is not None:
                kw["widget"] = w
        v = self.validadores(campo)
        if v:
            kw["validators"] = v
        return kw

    def widget(self, campo, **attrs):
        return None

    def validadores(self, campo):
        return []

    def form_field(self, campo):
        raise NotImplementedError

    def serializar(self, valor):
        """Converte o valor limpo para algo que cabe em JSON."""
        if isinstance(valor, (date, Decimal)):
            return str(valor)
        return valor

    def validar_config(self, campo):
        """Validações da configuração do campo (rodam no admin)."""
        return []


# ---------------- textos ----------------
@registrar
class TipoTexto(TipoBase):
    codigo, nome = "texto", "Texto curto"
    usa_caracteres = True

    def widget(self, campo, **attrs):
        return forms.TextInput(attrs=attrs) if attrs else None

    def validadores(self, campo):
        if campo.regex:
            return [RegexValidator(campo.regex, campo.mensagem_regex or "Formato inválido.")]
        return []

    def form_field(self, campo):
        return forms.CharField(max_length=campo.max_caracteres, min_length=campo.min_caracteres,
                               strip=True, **self.kwargs(campo))

    def validar_config(self, campo):
        if campo.regex:
            try:
                re.compile(campo.regex)
            except re.error:
                return ["Expressão regular inválida."]
        return []


@registrar
class TipoTextoLongo(TipoTexto):
    codigo, nome = "texto_longo", "Texto longo"

    def widget(self, campo, **attrs):
        return forms.Textarea(attrs={"rows": 5, **attrs})


@registrar
class TipoEmail(TipoBase):
    codigo, nome = "email", "E-mail"
    usa_caracteres = True

    def widget(self, campo, **attrs):
        return forms.EmailInput(attrs=attrs) if attrs else None

    def form_field(self, campo):
        return forms.EmailField(max_length=campo.max_caracteres, **self.kwargs(campo))


def _cpf_valido(v):
    d = re.sub(r"\D", "", v)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if int(d[n]) != (s * 10 % 11) % 10:
            return False
    return True


def validar_cpf(v):
    if not _cpf_valido(v):
        raise ValidationError("CPF inválido.")


@registrar
class TipoCPF(TipoTexto):
    codigo, nome = "cpf", "CPF"
    usa_caracteres = False

    def validadores(self, campo):
        return [validar_cpf]

    def form_field(self, campo):
        kw = self.kwargs(campo)
        kw.setdefault("widget", forms.TextInput(attrs={"placeholder": "000.000.000-00"}))
        return forms.CharField(max_length=14, **kw)


# ---------------- números e datas ----------------
@registrar
class TipoInteiro(TipoBase):
    codigo, nome = "inteiro", "Número inteiro"
    usa_limites = True
    conv = int
    classe = forms.IntegerField

    def widget(self, campo, **attrs):
        return forms.NumberInput(attrs=attrs) if attrs else None

    def _lim(self, v):
        return self.conv(v) if v not in (None, "") else None

    def form_field(self, campo):
        return self.classe(min_value=self._lim(campo.valor_minimo), max_value=self._lim(campo.valor_maximo),
                           **self.kwargs(campo))

    def validar_config(self, campo):
        try:
            a, b = self._lim(campo.valor_minimo), self._lim(campo.valor_maximo)
        except (ValueError, ArithmeticError):
            return [f"Mínimo/máximo devem ser do tipo '{self.nome}'."]
        if a is not None and b is not None and a > b:
            return ["Valor mínimo maior que o máximo."]
        return []


@registrar
class TipoDecimal(TipoInteiro):
    codigo, nome = "decimal", "Número decimal"
    conv = Decimal
    classe = forms.DecimalField

    def _lim(self, v):
        return Decimal(str(v).replace(",", ".")) if v not in (None, "") else None

    def form_field(self, campo):
        f = super().form_field(campo)
        f.localize = True
        f.widget = forms.TextInput(attrs={"inputmode": "decimal", "placeholder": campo.placeholder or ""})
        return f


@registrar
class TipoData(TipoInteiro):
    codigo, nome = "data", "Data"
    classe = forms.DateField

    def _lim(self, v):
        return date.fromisoformat(v) if v not in (None, "") else None

    def widget(self, campo, **attrs):
        a = {"type": "date"}
        if campo.valor_minimo:
            a["min"] = campo.valor_minimo
        if campo.valor_maximo:
            a["max"] = campo.valor_maximo
        return forms.DateInput(attrs=a, format="%Y-%m-%d")

    def form_field(self, campo):
        kw = self.kwargs(campo)
        a, b = self._lim(campo.valor_minimo), self._lim(campo.valor_maximo)

        def limites(v):
            if a and v < a:
                raise ValidationError(f"Data mínima: {a:%d/%m/%Y}.")
            if b and v > b:
                raise ValidationError(f"Data máxima: {b:%d/%m/%Y}.")
        kw["validators"] = kw.get("validators", []) + [limites]
        return forms.DateField(input_formats=["%Y-%m-%d", "%d/%m/%Y"], **kw)

    def validar_config(self, campo):
        try:
            return super().validar_config(campo)
        except ValueError:
            return ["Use datas no formato AAAA-MM-DD."]


# ---------------- escolhas ----------------
@registrar
class TipoLista(TipoBase):
    codigo, nome = "lista", "Lista suspensa"
    usa_opcoes = True

    def _choices(self, campo):
        return [(o, o) for o in campo.lista_opcoes()]

    def form_field(self, campo):
        kw = self.kwargs(campo)
        kw.pop("widget", None)
        return forms.ChoiceField(choices=[("", "Selecione...")] + self._choices(campo), **kw)


@registrar
class TipoRadio(TipoLista):
    codigo, nome = "radio", "Múltipla escolha (uma)"

    def form_field(self, campo):
        kw = self.kwargs(campo)
        kw["widget"] = forms.RadioSelect
        return forms.ChoiceField(choices=self._choices(campo), **kw)


@registrar
class TipoMultipla(TipoLista):
    codigo, nome = "multipla", "Caixas de seleção (várias)"

    def form_field(self, campo):
        kw = self.kwargs(campo)
        kw["widget"] = forms.CheckboxSelectMultiple
        return forms.MultipleChoiceField(choices=self._choices(campo), **kw)

    def serializar(self, valor):
        return list(valor)


@registrar
class TipoSimNao(TipoBase):
    codigo, nome = "sim_nao", "Caixa de confirmação (sim/não)"

    def form_field(self, campo):
        kw = self.kwargs(campo)
        kw.pop("widget", None)
        return forms.BooleanField(**kw)

    def serializar(self, valor):
        return "Sim" if valor else "Não"
