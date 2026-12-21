# FichaZero — dynamic forms (Django)

Create forms in the admin, defining each field's type, character limit, min/max values, options, regex and more. Each form gets a public link (`/f/<link>/`) for people to fill in. Submissions are stored in the database and can be exported to Excel or CSV.

## Running locally

```bash
python -m venv venv
venv\Scripts\activate            # Windows  (Linux/Mac: source venv/bin/activate)
pip install -r requirements/base.txt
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
  catalog/           Part and Machine registers (hidden for now)
  formbuilder/       DynamicForm and FormField models, admin, field type registry
  submissions/       Submission model, public views, CSV/Excel export
templates/           admin theme, dashboard and public pages
static/              CSS and JavaScript (admin.css holds the admin theme)
requirements/        base, development and production dependencies
```

Code is written in English; the user interface, code comments and docstrings are in Portuguese.

## Available field types

Short text, Long text, Email, CPF (with check digits), Integer, Decimal (accepts a comma), Date, Time, Dropdown, Multiple choice (one), Checkboxes (many), Conformity (C / NC / NA, fixed options), Yes/No, Signature.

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
   - For C / NC / NA rows, hold Shift, click each box of the row and choose **Amarrar como Conformidade**. For other choices, use **Amarrar: só um pode ser marcado**.
   - **Repetir abaixo** copies the field to the next table rows.
4. Save and share the public link. People fill in the form directly on the PDF.

In the admin, each submission has a **PDF** link to the filled document. Fields without a region appear below the PDF. Replacing the PDF keeps the fields, but also changes the background of filled PDFs from earlier submissions.

Uploaded files are stored in `media/`; include it in backups.

## Sheets with several record columns (Folhas)

For paper sheets with several record columns (e.g. "início e meio de turno"), each response fills the next column of the same sheet, keeping the PDF filled like the paper one:

1. In **Mapear regiões**, map only the **first column**, including the Data, Hora, Aprovado and Responsável rows.
2. In **Colunas de registro**, set the number of columns; **Detectar colunas** finds the other columns from the PDF table (or type the distance between columns). The other columns show dashed.
3. Use the automatic types for the record rows: **Data do registro**, **Hora do registro** and **Responsável** (logged-in user; turn on **exigir login para responder**, the admin warns otherwise). They are filled by the server on submit; the operator cannot type them. For A / AC / R, use a **Lista suspensa** with those options.

The operator sees the previous columns filled and locked, and fills the next free one (columns cannot be skipped). The sheet is complete when every column is filled; the next response opens a new sheet. With identification values in the QR link (e.g. `?maquina=JM-668`), each identification has its own sheet in progress.

**Folhas** in the admin lists the sheets (progress, opened / completed) with the PDF of each sheet. Records cannot be edited; a sheet with records cannot be deleted on its own. In the Excel / CSV export each response is still one row.

## Screen mode (tablet and phone)

**Modo de preenchimento** chooses how operators fill in the form: **Sobre o PDF** (above) or **Tela para tablet/celular**. Left blank, it uses the PDF when there is one. Both modes save the same fields and submissions, so a form can switch modes at any time.

In screen mode the form becomes steps (tabs), one per field **Etapa**, plus a final **Envio** step with a summary and the list of missing required fields:

- Conformity fields, and single choices with a **Grupo**, become checklist rows with large C / NC / NA (or option) buttons.
- Integer and decimal fields become a parameter table, with the field **Unidade**.
- Other single and multiple choices become large buttons; text, date, time and signature fields become cards.
- **Campo de identificação** fields are shown first and in the header. They can come from the link, by identifier or label, e.g. `/f/checklist/?maquina=INJ-07&molde=M-214` (useful for a QR code on the machine); values from the link are locked.

## Parts and machines (hidden for now)

> Hidden from the admin for now: the QR code's **Código do QR code** already links sheets to forms. The models and database columns stay; to bring the screens back, uncomment the lines marked "Peças e máquinas ocultas por enquanto" (`apps/catalog/admin.py`, `apps/formbuilder/admin.py`, `label.html`, `scan.html`) and the skipped tests.

**Cadastros → Peças** (part number, revision, name, customer, customer code) and **Cadastros → Máquinas** (code, description, type / location). Codes are saved in upper case with single spaces, so `jm  668` and `JM 668` are the same machine.

Each form can be linked to a part and a machine (section **Peça e máquina**, with search). In the parts and machines lists, the **Formulários** column opens that item's forms and **Novo formulário** creates one already linked to it. The form list can be filtered by part and machine and searched by part number. Inactive items stay in the lists but are not offered for new forms; an item used by a form cannot be deleted (deactivate it instead).

## QR code for the process sheet

On the form page, **QR code** shows the form's QR code, with **Imprimir etiqueta** (a label with title, part, machine and code), **Baixar PNG** (for Word / Excel) and **Baixar SVG** (any print size). Print it at least 2.5 cm wide. Reading it with the phone or tablet camera app opens the form; no app is needed and plain `http://` works.

- With **Código do QR code** filled, the QR points to `/ler/?codigo=...` instead of the form itself. When a new revision replaces the form, put the same code in the new form and deactivate the old one: printed QR codes keep working. Without a code, the QR points straight to the form.
- `FICHAZERO_PUBLIC_URL`: server address written in the QR codes, e.g. `http://fichazero.empresa.local`. Without it, the address the admin was opened with is used. Prefer a fixed network name: if the QR holds an IP address and it changes, every printed QR code stops working (the page warns about this).

## Opening a form by QR code (/ler/)

QR codes generated above open directly with the camera app. **/ler/** is the in-app alternative: operators open it (bookmark it on the tablet or phone), point the camera at the QR code or type the code, and the matching form opens. It also reads QR codes that contain only a code, without an address.

- In the form, fill **Código do QR code** with the text the QR code contains (e.g. `RCF0030A0180 | 010P2`). Case and extra spaces do not matter. If you do not know the text, read the QR code at /ler/: when no form matches, the page shows the text read, ready to copy.
- If the QR code holds more than the code (a revision, an address), the form is still found when its code appears inside the text (codes of 4 characters or more).
- One form: it opens directly. Several forms with the same code: the page lists them. A QR code with the address of a form of this site (`/f/...`) opens it, keeping the link's identification values.
- Only forms that accept responses are found. **Duplicar** does not copy the code.
- **Live camera needs HTTPS** (or `localhost`): browsers block the camera on plain `http://` addresses. Without HTTPS, **Tirar foto do QR code** still works: it opens the device's camera app and reads the photo. Typing the code is always possible.
- Reading uses the browser's built-in detector when available, otherwise [jsQR](https://github.com/cozmo/jsQR) (Apache 2.0, in `static/vendor/jsqr/`, works offline).

## Similar forms (same sheet, another part)

When many sheets share the structure and only the part and its specifications change:

1. Build one form completely, including the regions.
2. On its page, click **Duplicar**. The copy keeps fields, pages and regions, and does not accept responses yet.
3. Change title and link, and replace the PDF with the new part's sheet. The regions are kept: if the new sheet has the same layout, they still fit; otherwise adjust the ones that moved in **Mapear regiões**.
4. In **Editar campos em tabela**, change the specifications (e.g. `Especificado: 100 ± 20 bar`), units and labels.
5. Mark **aceitando respostas**.

## Suggesting fields with AI (optional)

On the form page, **Sugerir campos com IA** sends a PDF (or the form's own PDF) or a photo (JPG, PNG, WEBP, up to 20 MB; photos are rotated by their EXIF data and reduced to 2000 px) to the Claude API, which proposes the fields: step, group, label, type, required, unit, options and help text. Nothing is saved until you review the suggestions in an editable table (low-confidence rows are yellow); **Adicionar campos ao formulário** creates the selected fields after the existing ones, all or nothing. In PDF mode, mark the regions afterwards in **Mapear regiões**.

The document is sent to Anthropic: check that this is allowed for customer documents.

The feature is **disabled by default**: the button does not appear and the page returns 404.

Configuration (environment variables):

- `FICHAZERO_AI_ENABLED`: set to `1` to enable it.
- `ANTHROPIC_API_KEY`: required. Without it, the page explains how to configure it.
- `FICHAZERO_AI_MODEL`: model id, default `claude-opus-5-5`.
- `FICHAZERO_AI_FALLBACKS`: `1` (default) lets the API retry on another model when the model declines the document. Set it to `0` for a model that does not support this.

## Form options

- **Accepting submissions:** opens or closes the form.
- **Require login:** only authenticated users can submit. Create the users in the admin.
- **One submission per user:** blocks resubmission (only applies with login).
- **Duplicate:** button on the form page (or action in the form list). The copy starts not accepting responses.
- **Editar campos em tabela:** edit step, group, label, help text, unit and required of all fields on one page.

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
