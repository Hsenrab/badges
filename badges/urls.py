from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("members/", views.members, name="badges_members"),
    path("withdrawals/", views.withdrawals, name="badges_withdrawals"),
    path("owed/", views.badges_owed, name="badges_owed"),
    path(
        "owed/confirm/<uuid:token>/",
        views.presented_confirm,
        name="badges_presented_confirm",
    ),
    path("members/print/", views.parent_reports, name="badges_parent_reports"),
    path(
        "members/<str:member_id>/report/",
        views.parent_report,
        name="badges_parent_report",
    ),
    path("members/<str:member_id>/", views.member_detail, name="badges_member_detail"),
    path("members/<str:member_id>/left/", views.member_left, name="badges_member_left"),
    path(
        "members/<str:member_id>/left/<uuid:token>/",
        views.member_left_confirm,
        name="badges_member_left_confirm",
    ),
    path(
        "members/<str:member_id>/withdraw/",
        views.withdraw,
        name="badges_withdraw",
    ),
    path("catalogue/", views.catalogue, name="badges_catalogue"),
    path("guide/<str:item_id>/", views.guide, name="badges_guide"),
    path("record/", views.record, name="badges_record"),
    path("import/", views.import_catalogue, name="badges_import"),
    path(
        "import/confirm/",
        views.confirm_catalogue_import,
        name="badges_import_confirm",
    ),
]
