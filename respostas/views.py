import csv
import io

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font

from formularios.models import Formulario

from .forms import montar_form, serializar
from .models import Resposta


def _msg(request, formulario, texto, status=200):
    return render(request, "respostas/mensagem.html", {"formulario": formulario, "texto": texto}, status=status)


def preencher(request, slug):
    formulario = get_object_or_404(Formulario, slug=slug)
    if not formulario.ativo and not request.user.is_staff:
        return _msg(request, formulario, "Este formulário não está aceitando respostas.", 403)
    if formulario.exigir_login and not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if (formulario.exigir_login and formulario.uma_resposta_por_usuario
            and formulario.respostas.filter(usuario=request.user).exists()):
        return _msg(request, formulario, "Você já respondeu este formulário.")

    Form = montar_form(formulario)
    form = Form(request.POST or None)
    if request.method == "POST" and form.is_valid():
        Resposta.objects.create(
            formulario=formulario,
            dados=serializar(form),
            usuario=request.user if request.user.is_authenticated else None,
            ip=request.META.get("REMOTE_ADDR"),
        )
        return _msg(request, formulario, formulario.mensagem_final)
    return render(request, "respostas/preencher.html", {"formulario": formulario, "form": form})


def _tabela(formulario):
    respostas = list(formulario.respostas.order_by("criado_em"))
    cols = [(c.nome, c.rotulo) for c in formulario.campos.all()]
    conhecidos = {c[0] for c in cols}
    for r in respostas:  # campos que existiam antes e foram removidos
        for k in r.dados:
            if k not in conhecidos:
                cols.append((k, f"{k} (removido)"))
                conhecidos.add(k)
    cab = ["ID", "Enviado em", "Usuário"] + [c[1] for c in cols]
    linhas = []
    for r in respostas:
        vals = []
        for nome, _ in cols:
            v = r.dados.get(nome, "")
            vals.append(", ".join(v) if isinstance(v, list) else ("" if v is None else v))
        linhas.append([r.pk, timezone.localtime(r.criado_em).strftime("%d/%m/%Y %H:%M"),
                       r.usuario.get_username() if r.usuario else ""] + vals)
    return cab, linhas


@staff_member_required
def exportar(request, pk, fmt):
    formulario = get_object_or_404(Formulario, pk=pk)
    cab, linhas = _tabela(formulario)
    nome = f"respostas_{formulario.slug}"
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(cab)
        w.writerows(linhas)
        resp = HttpResponse("﻿" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    elif fmt == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "Respostas"
        ws.append(cab)
        for c in ws[1]:
            c.font = Font(bold=True)
        for l in linhas:
            ws.append(l)
        for col in ws.columns:
            larg = max(len(str(c.value or "")) for c in col)
            ws.column_dimensions[col[0].column_letter].width = min(60, max(10, larg + 2))
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        out = io.BytesIO()
        wb.save(out)
        resp = HttpResponse(out.getvalue(),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    else:
        raise Http404
    resp["Content-Disposition"] = f'attachment; filename="{nome}.{fmt}"'
    return resp
