from uuid import uuid4

from django import forms
from django.conf import settings
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from shared.access.models import Person
from shared.access.views import no_access, require_person
from shared.actions import NotAllowed
from shared.import_export import Proposal, Row, confirm_flow, read_csv_files

from .catalogue import list_catalogue
from .catalogue_import import CatalogueRow
from .members import list_members
from .members_import import ImportRow, apply_members_import, propose_members_import
from .models import Item, Member
from .outstanding import member_outstanding
from .recording import (
    completion_history,
    record_many,
    recording_page,
    withdraw_completion,
    withdrawable_completion,
)


class RecordingForm(forms.Form):
    item = forms.ModelMultipleChoiceField(
        queryset=Item.objects.filter(kind_id__in=("UMA", "SBP", "IBP")).select_related(
            "parent"
        )
    )
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    members = forms.ModelMultipleChoiceField(queryset=Member.objects.filter(left=False))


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
        if results:
            completions = completion_history(request.person, results[0].member)
    except NotAllowed:
        return no_access(request)
    if not results:
        raise Http404
    return render(
        request,
        "badges/member_detail.html",
        {"report": results[0], "completions": completions},
    )


@require_person
@require_POST
def start_completion_withdrawal(request, member_id):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    try:
        event_id = int(request.POST.get("event_id", ""))
        completion = withdrawable_completion(request.person, member_id, event_id)
    except ValueError:
        raise Http404
    except NotAllowed:
        return no_access(request)
    if completion is None:
        return redirect("badges_member_detail", member_id=member_id)
    token = uuid4()
    request.session[f"badges_withdrawal_{token.hex}"] = {
        "member_id": member_id,
        "event_id": event_id,
    }
    return redirect("badges_confirm_withdrawal", token=token)


@require_person
@require_http_methods(["GET", "POST"])
def confirm_completion_withdrawal(request, token):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    key = f"badges_withdrawal_{token.hex}"
    inputs = request.session.get(key)
    if inputs is None:
        return redirect("badges_members")

    def propose(withdrawal_inputs):
        completion = withdrawable_completion(
            request.person,
            withdrawal_inputs["member_id"],
            withdrawal_inputs["event_id"],
        )
        if completion is None:
            raise ValueError("Completion is no longer counting")
        label = (
            f"{completion.item.parent}: " if completion.item.parent_id else ""
        ) + str(completion.item)
        return Proposal(
            title="Withdraw completion?",
            new=[Row(label, detail=f"Completed on {completion.date:%Y-%m-%d}")],
        )

    def apply(_proposal):
        withdraw_completion(request.person, inputs["member_id"], inputs["event_id"])
        return {"withdrawn": 1}

    try:
        response = confirm_flow(
            request,
            propose,
            apply,
            key,
            back=reverse("badges_member_detail", args=[inputs["member_id"]]),
        )
    except NotAllowed:
        return no_access(request)
    except ValueError:
        request.session.pop(key, None)
        return redirect("badges_member_detail", member_id=inputs["member_id"])
    if request.method == "POST" and "save" in request.POST:
        return redirect("badges_member_detail", member_id=inputs["member_id"])
    return response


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
def record(request):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    form = RecordingForm(
        request.POST if request.method == "POST" else None,
        initial={"date": timezone.localdate()},
    )
    if request.method == "POST" and form.is_valid():
        try:
            result = record_many(
                request.person,
                form.cleaned_data["item"],
                form.cleaned_data["date"],
                form.cleaned_data["members"],
            )
        except ValueError as error:
            form.add_error(None, str(error))
        except NotAllowed:
            return no_access(request)
        else:
            items = {item.pk: item for item in form.cleaned_data["item"]}
            request.session["recording_result"] = {
                "count": len(result),
                "notes": [
                    f"{member}, "
                    f"{f'{items[item].parent}: ' if items[item].parent_id else ''}"
                    f"{items[item]}: {note}"
                    for (member, item), note in result.items()
                    if note
                ],
            }
            return redirect("badges_record")
    params = request.POST if request.method == "POST" else request.GET
    theme = params.get("theme", "")
    search = params.get("search", "").strip()
    item_ids = [
        item_id for item_id in params.getlist("item") if item_id != params.get("remove")
    ]
    try:
        contents = recording_page(request.person, theme, search, item_ids)
    except NotAllowed:
        return no_access(request)
    contents.update(
        {
            "theme": theme,
            "search": search,
            "change": bool(params.get("change")),
            "form": form,
            "checked_members": request.POST.getlist("members"),
            "result": request.session.pop("recording_result", None),
        }
    )
    return render(request, "badges/record.html", contents)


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
