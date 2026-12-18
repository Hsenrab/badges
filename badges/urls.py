from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("members/", views.members, name="badges_members"),
    path("catalogue/", views.catalogue, name="badges_catalogue"),
    path("import/", views.import_catalogue, name="badges_import"),
    path(
        "import/confirm/",
        views.confirm_catalogue_import,
        name="badges_import_confirm",
    ),
]
