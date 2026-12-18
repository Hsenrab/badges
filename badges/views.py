from uuid import uuid4

from django.conf import settings
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from shared.access.models import Person
from shared.access.views import no_access, require_person
from shared.actions import NotAllowed
from shared.import_export import Row, confirm_flow, read_csv_files

from .catalogue import list_catalogue
from .catalogue_import import CatalogueRow
from .members import list_members
from .members_import import ImportRow, apply_members_import, propose_members_import
from .models import Member
from .outstanding import member_outstanding


@require_person
@require_GET
def members(request):
    try:
        contents = list_members(request.person)
    except NotAllowed:
        return no_access(request)
    return render(request, "badges/members.html", {"members": contents})


@require_person
@require_GET
def member_detail(request, member_id):
    try:
        results = member_outstanding(
            request.person, Member.objects.filter(pk=member_id)
        )
    except NotAllowed:
        return no_access(request)
    if not results:
        raise Http404
    return render(request, "badges/member_detail.html", {"report": results[0]})


@require_person
@require_GET
def catalogue(request):
    try:
        contents = list_catalogue(request.person)
    except NotAllowed:
        return no_access(request)
    return render(request, "badges/catalogue.html", contents)


@require_person
@require_http_methods(["GET", "POST"])
def import_catalogue(request):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    if request.method == "POST":
        uploaded = request.FILES.getlist("files")
        mode = request.POST.get("mode", "")
        if not uploaded or mode not in {"add", "update"}:
            return render(
                request,
                "badges/import.html",
                {"error": "Choose files and an import mode."},
                status=400,
            )
        problems = []
        files = read_csv_files(uploaded, problems)
        token = uuid4().hex
        request.session["badges_catalogue_import"] = {
            "token": token,
            "files": files,
            "problems": [row.label for row in problems],
            "mode": mode,
        }
        return redirect(f"{reverse('badges_import_confirm')}?token={token}")
    return render(request, "badges/import.html")


@require_person
@require_http_methods(["GET", "POST"])
def confirm_catalogue_import(request):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    person = request.person
    inputs = request.session.get("badges_catalogue_import")
    if not inputs or request.GET.get("token", "") != inputs.get("token"):
        return redirect("badges_import")

    def propose(import_inputs):
        proposal = propose_members_import(
            person, import_inputs["files"], import_inputs["mode"]
        )
        proposal.title = (
            f"Import members and completions — {import_inputs['mode'].title()}"
        )
        proposal.problems[:0] = [
            Row(name, reason="Not used (not a CSV file)")
            for name in import_inputs["problems"]
        ]
        return proposal

    try:
        if request.method == "GET":
            proposal = propose(inputs)
            sections = [
                (
                    "New catalogue items",
                    [row for row in proposal.new if isinstance(row, CatalogueRow)],
                ),
                (
                    "New members",
                    [
                        row
                        for row in proposal.new
                        if isinstance(row, ImportRow) and row.is_member
                    ],
                ),
                (
                    "New completions",
                    [
                        row
                        for row in proposal.new
                        if isinstance(row, ImportRow) and not row.is_member
                    ],
                ),
                ("Changed", proposal.changed),
            ]
            return render(
                request,
                "badges/import_confirm.html",
                {"proposal": proposal, "sections": sections},
            )
        return confirm_flow(
            request,
            propose,
            lambda proposal: apply_members_import(
                person, inputs["files"], inputs["mode"]
            ),
            "badges_catalogue_import",
            back=reverse("badges_import"),
        )
    except NotAllowed:
        return no_access(request)


@require_person
def home(request):
    template = "shared/dev_home.html" if settings.DEVELOPMENT else "badges/home.html"
    return render(
        request, template, {"app_title": settings.APP_TITLE, "person": request.person}
    )
