# FichaZero — dynamic forms (Django)

Create forms in the admin, defining each field's type, character limit, min/max values, options, regex and more. Each form gets a public link (`/f/<link>/`) for people to fill in. Submissions are stored in the database and can be exported to Excel or CSV.

## Running locally

```bash
python -m venv venv
venv\Scripts\activate            # Windows  (Linux/Mac: source venv/bin/activate)
pip install -r requirements/development.txt
python manage.py migrate
python manage.py runserver
```

In development, the first `migrate` creates a superuser: `admin` / `admin`.

Open http://127.0.0.1:8000/admin and create a **Form**, adding its fields on the same page.
Public link: `http://127.0.0.1:8000/f/<link>/`

## Structure

```
config/              urls, wsgi, asgi, admin site (dashboard and menu order)
  settings/          base, development and production settings
apps/
  accounts/          custom User model, superuser signal
  formbuilder/       DynamicForm and FormField models, admin, field type registry
  submissions/       Submission model, public views, CSV/Excel export
templates/           admin theme, dashboard and public pages
static/              CSS and JavaScript (admin.css holds the admin theme)
requirements/        base, development and production dependencies
```

Code is written in English; the user interface, code comments and docstrings are in Portuguese.

## Available field types

Short text, Long text, Email, CPF (with check digits), Integer, Decimal (accepts a comma), Date, Time, Dropdown, Multiple choice (one), Checkboxes (many), Yes/No, Signature.

### Adding a new type

In `apps/formbuilder/field_types.py`:

```python
@register
class PhoneType(TextType):
    code = "phone"
    name = _("Phone")

    def get_validators(self, field):
        return [RegexValidator(r"^\(?\d{2}\)?\s?9?\d{4}-?\d{4}$", _("Invalid phone."))]
```

The type shows up in the admin with no migration needed.

## PDF forms

1. Create the form in the admin and upload a file in **Documento PDF** (up to 20 MB and 20 pages).
2. Click **Mapear regiões**. Click a table cell or a ☐ box to create a region, or drag to draw one.
3. In the side panel, choose how the region is filled in (text, number, date, time, choice, signature...) and its rules.
   - For choices such as C / NC / NA, hold Shift, click each box of the row and choose **Amarrar: só um pode ser marcado**.
   - **Repetir abaixo** copies the field to the next table rows.
4. Save and share the public link. People fill in the form directly on the PDF.

In the admin, each submission has a **PDF** link to the filled document. Fields without a region appear below the PDF. Replacing the PDF keeps the fields, but also changes the background of filled PDFs from earlier submissions.

Uploaded files are stored in `media/`; include it in backups.

## Form options

- **Accepting submissions:** opens or closes the form.
- **Require login:** only authenticated users can submit. Create the users in the admin.
- **One submission per user:** blocks resubmission (only applies with login).
- **Duplicate:** action in the form list.

Changing fields after receiving submissions is safe: existing submissions are kept, and removed fields are exported as "(removido)".

## Production

Environment variables:

| Variable | Example |
|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.production` (needed for every `manage.py` command) |
| `DJANGO_SECRET_KEY` | long random string (required) |
| `DJANGO_ALLOWED_HOSTS` | `forms.example.com` |
| `DJANGO_CSRF_ORIGINS` | `https://forms.example.com` |
| `DJANGO_USE_HTTPS` | `1` (default); use `0` only when serving without HTTPS |
| `DJANGO_SUPERUSER_PASSWORD` | initial superuser password; without it none is created |
| `DJANGO_SUPERUSER_USERNAME` / `DJANGO_SUPERUSER_EMAIL` | optional (default username: `admin`) |
| `DB_ENGINE` | `postgresql` (optional; default is SQLite) |
| `DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` | PostgreSQL connection |

```bash
pip install -r requirements/production.txt
python manage.py collectstatic --noinput
python manage.py migrate
gunicorn config.wsgi -b 0.0.0.0:8000                           # Linux
waitress-serve --listen=0.0.0.0:8000 config.wsgi:application   # Windows
```

Put an HTTPS proxy in front of it (Nginx, Caddy, IIS) that sets `X-Forwarded-Proto`, or use a platform such as Railway, Render or PythonAnywhere.

## Tests

```bash
python manage.py test
```
