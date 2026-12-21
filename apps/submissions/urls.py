from django.urls import path

from . import views

app_name = "submissions"

urlpatterns = [
    path("f/<slug:slug>/", views.submit, name="submit"),
    path("f/<slug:slug>/done/", views.submit_done, name="submit_done"),
    path("f/<slug:slug>/pages/<int:number>.png", views.page_image, name="page_image"),
    path("submissions/<int:pk>.pdf", views.submission_pdf, name="submission_pdf"),
    path("export/<int:pk>.<str:file_format>", views.export, name="export"),
]
