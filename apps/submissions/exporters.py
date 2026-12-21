"""Exportação das respostas para CSV e Excel."""

import csv
import io

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font

from apps.formbuilder.validators import SIGNATURE_PREFIX

MIN_COLUMN_WIDTH = 10
MAX_COLUMN_WIDTH = 60


def format_value(value):
    if isinstance(value, list):
        return ", ".join(value)
    if isinstance(value, str) and value.startswith(SIGNATURE_PREFIX):
        return "[assinatura]"  # a imagem não cabe em uma célula
    return "" if value is None else value


def build_table(dynamic_form):
    """Retorna o cabeçalho e as linhas com as respostas do formulário."""
    submissions = list(dynamic_form.submissions.select_related("user").order_by("created_at"))
    columns = {field.name: field.label for field in dynamic_form.fields.all()}
    # Campos que existiam antes e foram removidos
    for submission in submissions:
        for name in submission.data:
            columns.setdefault(name, f"{name} (removido)")

    header = ["ID", "Enviado em", "Usuário", *columns.values()]
    rows = [
        [
            submission.pk,
            timezone.localtime(submission.created_at).strftime("%d/%m/%Y %H:%M"),
            submission.user.get_username() if submission.user else "",
            *(format_value(submission.data.get(name)) for name in columns),
        ]
        for submission in submissions
    ]
    return header, rows


def export_csv(header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(header)
    writer.writerows(rows)
    # utf-8-sig inclui o BOM, para o Excel reconhecer os acentos
    return buffer.getvalue().encode("utf-8-sig")


def export_xlsx(header, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Respostas"
    sheet.append(header)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(row)
    for column in sheet.columns:
        width = max(len(str(cell.value or "")) for cell in column) + 2
        letter = column[0].column_letter
        sheet.column_dimensions[letter].width = min(MAX_COLUMN_WIDTH, max(MIN_COLUMN_WIDTH, width))
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


EXPORTERS = {
    "csv": (export_csv, "text/csv; charset=utf-8"),
    "xlsx": (
        export_xlsx,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
}
