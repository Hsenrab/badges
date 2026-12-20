from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("members/", views.members, name="badges_members"),
    path("members/<str:member_id>/", views.member_detail, name="badges_member_detail"),
    path(
        "members/<str:member_id>/withdraw/",
        views.start_completion_withdrawal,
        name="badges_start_withdrawal",
    ),
    path(
        "members/withdrawals/<uuid:token>/confirm/",
        views.confirm_completion_withdrawal,
        name="badges_confirm_withdrawal",
    ),
    path("catalogue/", views.catalogue, name="badges_catalogue"),
    path("record/", views.record, name="badges_record"),
    path("import/", views.import_catalogue, name="badges_import"),
    path(
        "import/confirm/",
        views.confirm_catalogue_import,
        name="badges_import_confirm",
    ),
]
