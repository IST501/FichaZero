from urllib.parse import urlsplit

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve, reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_safe

from apps.formbuilder.models import DynamicForm, FormPage
from apps.formbuilder.services import find_forms_by_scan

from .exporters import EXPORTERS, build_table
from .forms import SubmissionForm
from .models import Sheet, Submission
from .pdf_export import render_sheet, render_submission
from .pdf_layout import build_layout
from .screen_layout import build_screen, get_context_values, get_header_chips
from .services import create_submission, get_next_column, get_open_sheet


def _render_message(request, dynamic_form, message, status=200, again_url=""):
    context = {"dynamic_form": dynamic_form, "message": message, "again_url": again_url}
    return render(request, "submissions/message.html", context, status=status)


# Texto lido no QR code; acima disso não é um código de folha
MAX_SCAN_LENGTH = 500


def _own_form_path(request, text):
    """QR code com o endereço de um formulário deste sistema: o caminho dele (com a identificação)."""
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or parts.netloc != request.get_host():
        return ""
    try:
        match = resolve(parts.path)
    except Resolver404:
        return ""
    if match.view_name != "submissions:submit":
        return ""
    return f"{parts.path}?{parts.query}" if parts.query else parts.path


@require_safe
def scan(request):
    """Abre o formulário pelo QR code da folha de processo / operação (/ler/)."""
    text = request.GET.get("codigo", "").strip()[:MAX_SCAN_LENGTH]
    forms = []
    if text:
        own_path = _own_form_path(request, text)
        if own_path:
            return redirect(own_path)
        forms = find_forms_by_scan(text)
        if len(forms) == 1:
            return redirect(forms[0].get_absolute_url())
    status = 404 if text and not forms else 200
    return render(request, "submissions/scan.html", {"text": text, "forms": forms}, status=status)


@require_http_methods(["GET", "HEAD", "POST"])
def submit(request, slug):
    dynamic_form = get_object_or_404(DynamicForm, slug=slug)
    user = request.user

    if not dynamic_form.is_active and not user.is_staff:
        message = _("Este formulário não está aceitando respostas.")
        return _render_message(request, dynamic_form, message, status=403)
    if dynamic_form.login_required:
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if (
            dynamic_form.one_submission_per_user
            and dynamic_form.submissions.filter(user=user).exists()
        ):
            return _render_message(request, dynamic_form, _("Você já respondeu este formulário."))

    pages = dynamic_form.pages.defer("guides")
    on_pdf = dynamic_form.uses_pdf_screen and pages.exists()
    # Identificação que veio pelo link ou QR code (ex.: ?maquina=INJ-07)
    context_values = get_context_values(dynamic_form.fields.filter(is_context=True), request.GET)
    data = None
    if request.method == "POST":
        data = request.POST.copy()
        if not on_pdf:
            # No modo Tela esses campos ficam travados: vale o que veio no link
            for name, value in context_values.items():
                data[name] = value

    form = SubmissionForm(data, initial=context_values, dynamic_form=dynamic_form)
    if request.method == "POST" and form.is_valid():
        author = user if user.is_authenticated else None
        submission = create_submission(
            dynamic_form,
            form.get_serialized_data(author),
            author,
            request.META.get("REMOTE_ADDR"),
            context_values,
        )
        if submission.sheet_id:
            # Mostrado na página de confirmação
            request.session["last_column"] = [submission.sheet.number, submission.column]
        # Redireciona para que atualizar a página não reenvie a resposta
        done_url = reverse("submissions:submit_done", args=[slug])
        query = request.GET.urlencode()
        return redirect(f"{done_url}?{query}" if query else done_url)

    # Folha com colunas: as anteriores aparecem preenchidas; esta resposta vai na próxima
    sheet = get_open_sheet(dynamic_form, context_values)
    column = get_next_column(sheet) if dynamic_form.uses_sheets else None
    context = {"dynamic_form": dynamic_form, "form": form, "sheet": sheet, "column": column}
    if on_pdf:
        filled = sorted(sheet.submissions.all(), key=lambda item: item.column) if sheet else []
        context["pages"], context["unplaced"] = build_layout(
            form, pages, offset=dynamic_form.get_column_offset(column or 1), filled=filled
        )
        return render(request, "submissions/pdf_form.html", context)
    context["sections"] = build_screen(form, locked=context_values)
    context["chips"] = get_header_chips(form, user)
    return render(request, "submissions/screen_form.html", context)


@require_safe
def submit_done(request, slug):
    dynamic_form = get_object_or_404(DynamicForm, slug=slug)
    # Preencher outra ficha com a mesma identificação (ex.: a mesma máquina)
    query = request.GET.urlencode()
    again_url = f"{dynamic_form.get_absolute_url()}?{query}" if query else dynamic_form.get_absolute_url()
    message = dynamic_form.success_message
    last_column = request.session.pop("last_column", None)
    if last_column and dynamic_form.uses_sheets:
        number, column = last_column
        message = _("%(message)s Registrado na coluna %(column)d de %(total)d da folha %(number)d.") % {
            "message": message, "column": column, "total": dynamic_form.sheet_columns, "number": number,
        }
        if column >= dynamic_form.sheet_columns:
            message += " " + _("Folha completa: o próximo registro abre uma folha nova.")
    return _render_message(request, dynamic_form, message, again_url=again_url)


@require_safe
def page_image(request, slug, number):
    """Imagem de uma página do PDF, com as mesmas restrições do formulário."""
    page = get_object_or_404(
        FormPage.objects.select_related("form").defer("guides"), form__slug=slug, number=number
    )
    if not page.form.is_active and not request.user.is_staff:
        raise Http404
    if page.form.login_required and not request.user.is_authenticated:
        raise Http404
    return FileResponse(
        page.image.open("rb"),
        content_type="image/png",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@staff_member_required
@require_safe
def submission_pdf(request, pk):
    if not request.user.has_perm("submissions.view_submission"):
        raise PermissionDenied
    submission = get_object_or_404(Submission.objects.select_related("form"), pk=pk)
    if not submission.form.pdf:
        raise Http404
    filename = f"{submission.form.slug}_{submission.pk}.pdf"
    return HttpResponse(
        render_submission(submission),
        content_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@staff_member_required
@require_safe
def sheet_pdf(request, pk):
    """PDF da folha com todas as colunas preenchidas até agora."""
    if not request.user.has_perm("submissions.view_sheet"):
        raise PermissionDenied
    sheet = get_object_or_404(Sheet.objects.select_related("form"), pk=pk)
    if not sheet.form.pdf:
        raise Http404
    filename = f"{sheet.form.slug}_folha_{sheet.number}.pdf"
    return HttpResponse(
        render_sheet(sheet),
        content_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@staff_member_required
@require_safe
def export(request, pk, file_format):
    if file_format not in EXPORTERS:
        raise Http404
    dynamic_form = get_object_or_404(DynamicForm, pk=pk)

    exporter, content_type = EXPORTERS[file_format]
    content = exporter(*build_table(dynamic_form))
    filename = f"respostas_{dynamic_form.slug}.{file_format}"
    return HttpResponse(
        content,
        content_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
