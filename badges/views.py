import base64
import json
from datetime import date
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import dateformat, timezone
from django.views.decorators.http import require_GET, require_http_methods

from shared.access.models import Person
from shared.access.views import no_access, require_person
from shared.actions import NotAllowed
from shared.import_export import Proposal, Row, confirm_flow, read_csv_files

from .catalogue import list_catalogue
from .catalogue_import import CatalogueRow
from .guides import get_guide
from .members import (
    StaleConfirmation,
    add_member,
    counting_completions,
    counting_withdrawable_events,
    list_members,
    list_withdrawals,
    mark_member_left,
    propose_member_left,
    withdraw_events,
)
from .members_import import ImportRow, apply_members_import, propose_members_import
from .models import Event, Item, Member
from .outstanding import member_outstanding
from .presented import mark_presented, owed_badges, propose_presented
from .progress import member_progress
from .recording import record_many, recording_page
from .report_content import (
    ADDRESS_NAME,
    IMAGE_NAMES,
    MAX_IMAGE_SIZE,
    get_report_content,
    propose_report_content,
    save_report_content,
)


class RecordingForm(forms.Form):
    item = forms.ModelMultipleChoiceField(
        queryset=Item.objects.filter(kind_id__in=("UMA", "SBP", "IBP")).select_related(
            "parent"
        )
    )
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    members = forms.ModelMultipleChoiceField(queryset=Member.objects.filter(left=False))


class MemberForm(forms.Form):
    initials = forms.RegexField(
        regex=r"\A[A-Za-z]{1,3}\Z",
        strip=False,
        widget=forms.TextInput(
            attrs={"autocapitalize": "characters", "aria-describedby": "initials-hint"}
        ),
        error_messages={
            "invalid": "Enter 1 to 3 letters.",
            "required": "Enter 1 to 3 letters.",
        },
    )


@require_person
@require_http_methods(["GET", "POST"])
def members(request):
    if request.method == "POST" and request.person.level != Person.Level.OWNER:
        return no_access(request)
    form = MemberForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            member = add_member(request.person, form.cleaned_data["initials"])
        except NotAllowed:
            return no_access(request)
        except ValueError as error:
            form.add_error("initials", str(error))
        else:
            request.session["badges_added_member_id"] = member.id
            return redirect("badges_members")
    try:
        contents = member_progress(request.person, list_members(request.person))
    except NotAllowed:
        return no_access(request)
    return render(
        request,
        "badges/members.html",
        {
            "members": contents,
            "form": form,
            "can_add_member": request.person.level == Person.Level.OWNER,
            "added_member_id": request.session.pop("badges_added_member_id", None),
        },
    )


@require_person
@require_GET
def withdrawals(request):
    try:
        contents = list_withdrawals(request.person)
    except NotAllowed:
        return no_access(request)
    return render(request, "badges/withdrawals.html", {"withdrawals": contents})


@require_person
@require_http_methods(["GET", "POST"])
def badges_owed(request):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    if request.method == "POST":
        try:
            pairs = [json.loads(value) for value in request.POST.getlist("pair")]
            if any(
                not isinstance(pair, dict)
                or set(pair) != {"badge", "member", "snapshot"}
                or any(not isinstance(value, str) for value in pair.values())
                for pair in pairs
            ):
                raise ValueError
            inputs = {"pairs": pairs, "date": request.POST.get("date", "")}
            propose_presented(request.person, inputs)
        except NotAllowed:
            return no_access(request)
        except StaleConfirmation:
            messages.warning(request, "The selection has changed. Please try again.")
            return redirect("badges_owed")
        except (ValueError, TypeError):
            messages.warning(
                request, "Choose at least one owed badge and a valid date."
            )
            return redirect("badges_owed")
        token = uuid4()
        request.session[f"badges_presented_{token}"] = inputs
        return redirect("badges_presented_confirm", token=token)

    try:
        groups = owed_badges(request.person)
    except NotAllowed:
        return no_access(request)
    groups = [
        {
            "badge": group.badge,
            "choices": [
                {
                    "member": member,
                    "value": json.dumps(
                        {
                            "badge": group.badge.pk,
                            "member": member.pk,
                            "snapshot": member.presentation_snapshot,
                        }
                    ),
                }
                for member in group.members
            ],
        }
        for group in groups
    ]
    return render(
        request,
        "badges/owed.html",
        {"groups": groups, "today": timezone.localdate()},
    )


@require_person
@require_http_methods(["GET", "POST"])
def presented_confirm(request, token):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    back = reverse("badges_owed")
    key = f"badges_presented_{token}"
    inputs = request.session.get(key)
    if inputs is None:
        return redirect(back)

    def propose(inputs):
        return propose_presented(request.person, inputs)

    def apply(proposal):
        saved = mark_presented(request.person, inputs)
        return {"badges marked presented": len(saved)}

    try:
        count = len(inputs["pairs"])
        presented_on = dateformat.format(
            date.fromisoformat(inputs["date"]), settings.DATE_FORMAT
        )
        return confirm_flow(
            request,
            propose,
            apply,
            key,
            back=back,
            simple={
                "button_text": "Mark as presented",
                "lines": [
                    f"{count} {'badge' if count == 1 else 'badges'} on {presented_on}.",
                ],
            },
        )
    except NotAllowed:
        return no_access(request)
    except (StaleConfirmation, ValueError):
        request.session.pop(key, None)
        messages.warning(request, "The selection has changed. Please try again.")
        return redirect(back)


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
    report = results[0]
    completions = list(counting_completions(request.person, report.member))
    show_all = request.GET.get("all") == "1"
    show_dates = request.GET.get("dates") == "1"
    withdraw_mode = (
        request.person.level == Person.Level.OWNER
        and request.GET.get("withdraw") == "1"
    )
    date_toggle_query = request.GET.copy()
    if show_dates:
        date_toggle_query.pop("dates", None)
    else:
        date_toggle_query["dates"] = "1"
    date_toggle_url = reverse("badges_member_detail", args=[report.member.id])
    if date_toggle_query:
        date_toggle_url += f"?{date_toggle_query.urlencode()}"
    displayed_events = (
        list(counting_withdrawable_events(request.person, report.member))
        if withdraw_mode
        else completions
    )
    notice = request.session.pop("badges_withdrawal_notice", None)
    if notice and notice["member"] != member_id:
        request.session["badges_withdrawal_notice"] = notice
        notice = None
    return render(
        request,
        "badges/member_detail.html",
        {
            "report": report,
            "completions": completions if show_all else completions[:10],
            "completion_count": len(completions),
            "displayed_events": (
                displayed_events if show_all else displayed_events[:10]
            ),
            "displayed_count": len(displayed_events),
            "show_all": show_all,
            "show_dates": show_dates,
            "date_toggle_url": date_toggle_url,
            "withdraw_mode": withdraw_mode,
            "withdrawal_notice": notice,
        },
    )


@require_person
@require_GET
def member_left(request, member_id):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    member = get_object_or_404(Member, pk=member_id)
    back = reverse("badges_member_detail", args=[member_id])
    if member.left:
        return redirect(back)
    token = uuid4()
    key = f"badges_member_left_{token}"
    request.session[key] = {
        "member": member_id,
        "version": member.changed_at.isoformat() if member.changed_at else None,
    }
    return redirect("badges_member_left_confirm", member_id=member_id, token=token)


@require_person
@require_http_methods(["GET", "POST"])
def member_left_confirm(request, member_id, token):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    back = reverse("badges_member_detail", args=[member_id])
    key = f"badges_member_left_{token}"
    inputs = request.session.get(key)
    if not isinstance(inputs, dict) or inputs.get("member") != member_id:
        return redirect(back)

    def propose(inputs):
        return propose_member_left(request.person, inputs)

    def apply(proposal):
        mark_member_left(request.person, inputs["member"], inputs["version"])
        return {"members": 1}

    try:
        return confirm_flow(
            request,
            propose,
            apply,
            key,
            back=back,
            simple={
                "button_text": "Remove member",
                "lines": [
                    "She'll be hidden from the members list, Record and Print all.",
                    "Her badges and records are kept, and this page still opens.",
                ],
                "danger": True,
            },
        )
    except NotAllowed:
        return no_access(request)
    except StaleConfirmation:
        request.session.pop(key, None)
        messages.warning(
            request,
            (
                "Removal cannot be confirmed because this member has no recorded version."
                if inputs["version"] is None
                else "Member changed since confirmation. Please try again."
            ),
        )
        return redirect(back)


@require_person
@require_http_methods(["GET", "POST"])
def withdraw(request, member_id):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    back = reverse("badges_member_detail", args=[member_id])
    key = "badges_withdrawal"

    def reject(message):
        request.session.pop(key, None)
        request.session["badges_withdrawal_notice"] = {
            "member": member_id,
            "message": message,
        }
        return redirect(back)

    if request.method == "POST" and "start" in request.POST:
        member = get_object_or_404(Member, pk=member_id)
        raw_ids = request.POST.getlist("event")
        if not raw_ids:
            return reject("Choose at least one event to withdraw.")
        if any(
            not value.isascii()
            or not value.isdecimal()
            or len(value) > 19
            or int(value) > 9223372036854775807
            for value in raw_ids
        ):
            return reject("The selected events are no longer available.")
        event_ids = [int(value) for value in raw_ids]
        found = counting_withdrawable_events(request.person, member).filter(
            pk__in=event_ids
        )
        if len(found) != len(event_ids):
            return reject("The selected events are no longer available.")
        token = uuid4().hex
        request.session[key] = {
            "member": member_id,
            "events": event_ids,
            "token": token,
        }
        url = reverse("badges_withdraw", args=[member_id])
        return redirect(f"{url}?token={token}")

    inputs = request.session.get(key)
    if (
        not inputs
        or inputs["member"] != member_id
        or inputs["token"] != request.GET.get("token")
    ):
        return redirect(back)

    def propose(inputs):
        member = get_object_or_404(Member, pk=inputs["member"])
        events = list(
            counting_withdrawable_events(request.person, member).filter(
                pk__in=inputs["events"]
            )
        )
        if len(events) != len(inputs["events"]):
            raise Event.DoesNotExist
        return Proposal(
            title="Withdraw events?",
            changed=[
                Row(
                    f"{member}: "
                    f"{'Presented: ' if event.type_id == 'PRESENTED' else ''}"
                    f"{f'{event.item.parent}: ' if event.item.parent_id else ''}"
                    f"{event.item}"
                    f"{f' — Stage {event.item.stage}' if event.type_id == 'PRESENTED' and event.item.stage else ''}",
                    detail=(
                        f"{'Presented' if event.type_id == 'PRESENTED' else 'Completed'} "
                        f"{event.date.isoformat()}"
                    ),
                )
                for event in events
            ],
        )

    def apply(proposal):
        withdraw_events(request.person, member_id, inputs["events"])
        return {"withdrawn": len(inputs["events"])}

    try:
        response = confirm_flow(request, propose, apply, key, back=back)
    except Event.DoesNotExist:
        return reject("The selected events are no longer available.")
    if request.method == "POST" and "save" in request.POST:
        request.session["badges_withdrawal_notice"] = {
            "member": member_id,
            "message": f"Withdrew {len(inputs['events'])} events.",
        }
        return redirect(back)
    return response


@require_person
@require_GET
def parent_report(request, member_id):
    try:
        results = member_outstanding(
            request.person, Member.objects.filter(pk=member_id)
        )
    except NotAllowed:
        return no_access(request)
    if not results:
        raise Http404
    return render(
        request,
        "badges/parent_report.html",
        {
            "reports": results,
            "today": timezone.localdate(),
            "resources": get_report_content(request.person),
        },
    )


@require_person
@require_GET
def parent_reports(request):
    try:
        results = member_outstanding(
            request.person, Member.objects.filter(left=False).order_by("id")
        )
    except NotAllowed:
        return no_access(request)
    return render(
        request,
        "badges/parent_report.html",
        {
            "reports": results,
            "today": timezone.localdate(),
            "resources": get_report_content(request.person),
        },
    )


@require_person
@require_GET
def catalogue(request):
    try:
        contents = list_catalogue(request.person)
    except NotAllowed:
        return no_access(request)
    return render(request, "badges/catalogue.html", contents)


@require_person
@require_GET
def guide(request, item_id):
    try:
        result = get_guide(request.person, item_id)
    except NotAllowed:
        return no_access(request)
    if not result:
        raise Http404
    item, url, is_drive = result
    if not is_drive:
        return redirect(url)
    path, separator, query = url.partition("?")
    return render(
        request,
        "badges/guide.html",
        {
            "item": item,
            "theme": item.theme or (item.parent.theme if item.parent else None),
            "guide_url": url,
            "preview_url": path.removesuffix("/view") + "/preview" + separator + query,
        },
    )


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
            count = len(result)
            messages.success(
                request, f"Recorded {count} completion{'s' if count != 1 else ''}."
            )
            for (member, item), note in result.items():
                if note:
                    messages.success(
                        request,
                        f"{member}, "
                        f"{f'{items[item].parent}: ' if items[item].parent_id else ''}"
                        f"{items[item]}: {note}",
                    )
            return redirect("badges_record")
    params = request.POST if request.method == "POST" else request.GET
    clear = params.get("clear") == "1"
    theme = "" if clear else params.get("theme", "")
    search = "" if clear else params.get("q", params.get("search", "")).strip()
    kind_choices = (
        ("UMA", "UMA", "UMA"),
        ("SBP", "SB", "Skills Builder"),
        ("IBP", "IB", "Interest Badge"),
    )
    kinds = [
        kind
        for kind, _, _ in kind_choices
        if not clear
        and (kind in params.getlist("kind") or params.get(f"kind_{kind}") == "1")
    ]
    minutes = "" if clear else params.get("minutes", "")
    if minutes not in {"15", "30", "60"}:
        minutes = ""
    item_ids = [
        item_id
        for item_id in params.getlist("chosen" if "picker" in params else "item")
        if item_id != params.get("remove")
    ]
    try:
        contents = recording_page(
            request.person,
            theme,
            search,
            item_ids,
            kinds,
            minutes,
            request.POST.getlist("members"),
        )
    except NotAllowed:
        return no_access(request)
    contents.update(
        {
            "theme": theme,
            "search": search,
            "kinds": kinds,
            "minutes": minutes,
            "change": bool(params.get("change")) or clear,
            "form": form,
            "picker_id": "activities",
            "filters": {"q": search},
            "total": contents["total_item_count"],
            "choice_legend": "Activities and parts",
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
        resource_uploads = [
            f for f in uploaded if f.name in {*IMAGE_NAMES, ADDRESS_NAME}
        ]
        files = read_csv_files(
            [f for f in uploaded if f not in resource_uploads], problems
        )
        resources = {}
        resource_error = ""
        for item in resource_uploads:
            if item.name in resources:
                resource_error = f"Duplicate file: {item.name}"
                resources = {}
                break
            resources[item.name] = base64.b64encode(
                item.read(MAX_IMAGE_SIZE + 1)
            ).decode("ascii")
        token = uuid4().hex
        request.session["badges_catalogue_import"] = {
            "token": token,
            "files": files,
            "problems": [row.label for row in problems],
            "mode": mode,
            "resources": resources,
            "resource_error": resource_error,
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
        if import_inputs.get("resource_error"):
            proposal.problems.append(
                Row("Interest Badge resources", reason=import_inputs["resource_error"])
            )
        content, problem = propose_report_content(
            person, import_inputs.get("resources", {}), import_inputs["mode"]
        )
        if problem:
            proposal.problems.append(problem)
        elif content:
            proposal.changed.append(
                Row("Interest Badge resources", detail=content["address"])
            )
        return proposal

    def apply(proposal):
        saved = apply_members_import(person, inputs["files"], inputs["mode"])
        content, _ = propose_report_content(
            person, inputs.get("resources", {}), inputs["mode"]
        )
        if content:
            save_report_content(person, inputs["resources"], inputs["mode"])
            saved["report content"] = 1
        return saved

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
                        if isinstance(row, ImportRow)
                        and row.values.get("type_id") == "COMPLETED"
                    ],
                ),
                (
                    "Presented",
                    [
                        row
                        for row in proposal.new
                        if isinstance(row, ImportRow)
                        and row.values.get("type_id") == "PRESENTED"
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
            apply,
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
