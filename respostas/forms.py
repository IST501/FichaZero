from django import forms


def montar_form(formulario):
    """Gera uma classe de Form do Django a partir dos campos cadastrados."""
    campos = list(formulario.campos.all())
    attrs = {c.nome: c.form_field() for c in campos}
    attrs["_campos"] = campos
    return type(f"Form_{formulario.slug.replace('-', '_')}", (forms.Form,), attrs)


def serializar(form):
    return {c.nome: c.tipo_obj.serializar(form.cleaned_data.get(c.nome)) for c in form._campos}
