from django.urls import path

from . import views

urlpatterns = [
    path("", views.notes, name="example_notes"),
    path("import/", views.import_notes, name="example_import"),
    path("import/confirm/", views.confirm_import, name="example_import_confirm"),
]
