# Formulários dinâmicos (Django)

Você cria formulários pelo admin, definindo para cada campo o tipo, o limite de caracteres, os valores mín./máx., as opções, uma regex etc. Cada formulário ganha um link público (`/f/<link>/`) para os usuários preencherem. As respostas ficam no banco e podem ser exportadas para Excel ou CSV.

## Rodar localmente

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Acesse http://127.0.0.1:8000/admin e crie um **Formulário**, com os campos na própria tela (inline).
Link público: `http://127.0.0.1:8000/f/<link>/`

## Estrutura

```
config/          settings e urls
formularios/     models Formulario e Campo, admin, tipos.py (registro de tipos de campo)
respostas/       model Resposta (JSON), view pública, exportação, form dinâmico
templates/       páginas públicas
static/css/      estilo do formulário público
```

## Tipos de campo disponíveis

Texto curto, Texto longo, E-mail, CPF (com dígito verificador), Número inteiro, Número decimal (aceita vírgula), Data, Lista suspensa, Múltipla escolha (uma), Caixas de seleção (várias), Sim/Não.

### Criar um tipo novo

Em `formularios/tipos.py`:

```python
@registrar
class TipoTelefone(TipoTexto):
    codigo = "telefone"
    nome = "Telefone"

    def validadores(self, campo):
        return [RegexValidator(r"^\(?\d{2}\)?\s?9?\d{4}-?\d{4}$", "Telefone inválido.")]
```

O tipo aparece no admin sem precisar de migration.

## Opções por formulário

- **Aceitando respostas:** abre ou fecha o formulário.
- **Exigir login:** só usuários autenticados respondem. Crie os usuários no admin.
- **Uma resposta por usuário:** bloqueia reenvio (só vale com login).
- **Duplicar:** ação na lista de formulários.

Alterar campos depois de ter respostas é seguro: as respostas antigas são mantidas, e campos removidos aparecem na exportação como "(removido)".

## Produção

Variáveis de ambiente:

| Variável | Exemplo |
|---|---|
| `DJANGO_SECRET_KEY` | string longa aleatória |
| `DJANGO_DEBUG` | `0` |
| `DJANGO_ALLOWED_HOSTS` | `formularios.suaempresa.com.br` |
| `DJANGO_CSRF_ORIGINS` | `https://formularios.suaempresa.com.br` |
| `DB_ENGINE` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_HOST` | para PostgreSQL (opcional) |

```bash
python manage.py collectstatic --noinput
python manage.py migrate
gunicorn config.wsgi -b 0.0.0.0:8000                 # Linux
waitress-serve --listen=0.0.0.0:8000 config.wsgi:application   # Windows
```

Coloque um proxy com HTTPS na frente (Nginx, Caddy, IIS) ou use uma plataforma como Railway, Render ou PythonAnywhere.

## Testes

```bash
python manage.py test
```
