from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_safe

from apps.formbuilder.models import DynamicForm, FormPage

from .exporters import EXPORTERS, build_table
from .forms import SubmissionForm
from .models import Submission
from .pdf_export import render_submission
from .pdf_layout import build_layout


def _render_message(request, dynamic_form, message, status=200):
    context = {"dynamic_form": dynamic_form, "message": message}
    return render(request, "submissions/message.html", context, status=status)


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

    form = SubmissionForm(request.POST or None, dynamic_form=dynamic_form)
    if request.method == "POST" and form.is_valid():
        Submission.objects.create(
            form=dynamic_form,
            data=form.get_serialized_data(),
            user=user if user.is_authenticated else None,
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        # Redireciona para que atualizar a página não reenvie a resposta
        return redirect("submissions:submit_done", slug=slug)

    context = {"dynamic_form": dynamic_form, "form": form}
    pages = dynamic_form.pages.defer("guides")
    if pages:
        context["pages"], context["unplaced"] = build_layout(form, pages)
        return render(request, "submissions/pdf_form.html", context)
    return render(request, "submissions/form.html", context)


@require_safe
def submit_done(request, slug):
    dynamic_form = get_object_or_404(DynamicForm, slug=slug)
    return _render_message(request, dynamic_form, dynamic_form.success_message)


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
