from django.urls import path

from . import views

app_name = "respostas"

urlpatterns = [
    path("f/<slug:slug>/", views.preencher, name="preencher"),
    path("exportar/<int:pk>.<str:fmt>", views.exportar, name="exportar"),
]
