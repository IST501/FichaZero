from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

admin.site.site_header = "Gestão de Formulários"
admin.site.site_title = "Formulários"
admin.site.index_title = "Administração"

urlpatterns = [
    path("", RedirectView.as_view(url="/admin/", permanent=False)),
    path("admin/", admin.site.urls),
    path("", include("respostas.urls")),
]
