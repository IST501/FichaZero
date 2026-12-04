from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase

from formularios.models import Campo, Formulario
from respostas.models import Resposta


class FluxoCompleto(TestCase):
    def setUp(self):
        self.f = Formulario.objects.create(titulo="Cadastro", slug="cadastro")
        c = lambda **kw: Campo.objects.create(formulario=self.f, **kw)
        c(ordem=1, tipo="texto", rotulo="Nome", nome="nome", obrigatorio=True, max_caracteres=10)
        c(ordem=2, tipo="email", rotulo="E-mail", nome="email")
        c(ordem=3, tipo="inteiro", rotulo="Idade", nome="idade", valor_minimo="18", valor_maximo="99")
        c(ordem=4, tipo="decimal", rotulo="Valor", nome="valor")
        c(ordem=5, tipo="data", rotulo="Data", nome="data", valor_minimo="2026-01-01")
        c(ordem=6, tipo="lista", rotulo="Setor", nome="setor", opcoes="Produção\nQualidade")
        c(ordem=7, tipo="multipla", rotulo="Turnos", nome="turnos", opcoes="1º\n2º\n3º")
        c(ordem=8, tipo="sim_nao", rotulo="Aceito", nome="aceito", obrigatorio=True)
        c(ordem=9, tipo="cpf", rotulo="CPF", nome="cpf")
        self.url = "/f/cadastro/"

    def dados(self, **kw):
        d = {"nome": "Ana", "email": "ana@x.com", "idade": "30", "valor": "10,5", "data": "2026-05-10",
             "setor": "Qualidade", "turnos": ["1º", "3º"], "aceito": "on", "cpf": "529.982.247-25"}
        d.update(kw)
        return d

    def test_get(self):
        r = self.client.get(self.url)
        self.assertContains(r, "Cadastro")
        self.assertContains(r, 'maxlength="10"')

    def test_envio_valido(self):
        r = self.client.post(self.url, self.dados())
        self.assertContains(r, "Obrigado")
        d = Resposta.objects.get().dados
        self.assertEqual(d["valor"], "10.5")
        self.assertEqual(d["turnos"], ["1º", "3º"])
        self.assertEqual(d["aceito"], "Sim")

    def test_erros(self):
        r = self.client.post(self.url, self.dados(nome="x" * 11, idade="10", setor="Outro",
                                                  cpf="111.111.111-11", data="2025-01-01", aceito=""))
        self.assertEqual(Resposta.objects.count(), 0)
        for campo in ["nome", "idade", "setor", "cpf", "data", "aceito"]:
            self.assertIn(campo, r.context["form"].errors)

    def test_fechado_e_login(self):
        self.f.ativo = False
        self.f.save()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.f.ativo, self.f.exigir_login = True, True
        self.f.save()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_exportar(self):
        self.client.post(self.url, self.dados())
        self.assertEqual(self.client.get("/exportar/%d.xlsx" % self.f.pk).status_code, 302)  # sem login
        User.objects.create_superuser("adm", "a@a.com", "x")
        self.client.login(username="adm", password="x")
        for fmt in ("xlsx", "csv"):
            r = self.client.get(f"/exportar/{self.f.pk}.{fmt}")
            self.assertEqual(r.status_code, 200)
        self.assertIn("1º, 3º", r.content.decode("utf-8"))

    def test_validacao_config(self):
        c = Campo(formulario=self.f, tipo="lista", rotulo="X", nome="x")
        self.assertRaises(ValidationError, c.full_clean)
        c = Campo(formulario=self.f, tipo="inteiro", rotulo="X", nome="y", valor_minimo="10", valor_maximo="5")
        self.assertRaises(ValidationError, c.full_clean)

    def test_admin(self):
        User.objects.create_superuser("adm", "a@a.com", "x")
        self.client.login(username="adm", password="x")
        for url in ["/admin/formularios/formulario/", f"/admin/formularios/formulario/{self.f.pk}/change/",
                    "/admin/respostas/resposta/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
