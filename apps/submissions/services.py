"""Regras do envio de respostas: folhas com várias colunas de registro."""

import json

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from .models import Sheet, Submission


def get_context_key(context):
    """Chave estável da identificação (ex.: máquina), para achar a folha em andamento."""
    return json.dumps(sorted(context.items()), ensure_ascii=False)[:500]


def get_open_sheet(form, context):
    """Folha em andamento para esta identificação, ou None se a próxima resposta abrir uma nova."""
    if not form.uses_sheets:
        return None
    return (
        form.sheets.filter(context_key=get_context_key(context), closed_at__isnull=True)
        .prefetch_related("submissions")
        .first()
    )


def get_next_column(sheet):
    """Próxima coluna livre: sem pular colunas, como no papel."""
    return (sheet.submissions.count() if sheet else 0) + 1


def create_submission(form, data, user, ip_address, context):
    """
    Grava a resposta. Em formulários com colunas, ocupa a próxima coluna livre da
    folha em andamento (ou abre uma nova) e fecha a folha na última coluna.
    """
    submission = Submission(form=form, data=data, user=user, ip_address=ip_address)
    if not form.uses_sheets:
        submission.save()
        return submission

    # Dois envios ao mesmo tempo disputam a mesma coluna ou a abertura da folha: tenta de novo
    for attempt in range(3):
        try:
            with transaction.atomic():
                return _place_in_sheet(form, submission, context)
        except IntegrityError:
            if attempt == 2:
                raise
    return submission


def _place_in_sheet(form, submission, context):
    key = get_context_key(context)
    sheet = (
        Sheet.objects.select_for_update()
        .filter(form=form, context_key=key, closed_at__isnull=True)
        .first()
    )
    if sheet is None:
        last = form.sheets.aggregate(last=Max("number"))["last"] or 0
        sheet = Sheet.objects.create(form=form, number=last + 1, context=context, context_key=key)

    submission.pk = None
    submission.sheet = sheet
    submission.column = sheet.submissions.count() + 1
    submission.save()
    if submission.column >= form.sheet_columns:
        sheet.closed_at = timezone.now()
        sheet.save(update_fields=["closed_at"])
    return submission
