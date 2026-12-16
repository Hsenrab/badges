from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from shared.access.models import Person
from shared.access.views import no_access, require_person
from shared.actions import NotAllowed
from shared.import_export import Row, confirm_flow, read_csv_files

from .actions import add_note, add_proposed_notes, list_notes, propose_notes


@require_person
@require_http_methods(["GET", "POST"])
def notes(request):
    can_add = request.person.level == Person.Level.OWNER
    if request.method == "POST":
        text = request.POST.get("text", "").strip()
        if text and can_add:
            try:
                add_note(request.person, text)
            except ValidationError as error:
                return render(
                    request,
                    "example/notes.html",
                    {
                        "notes": list_notes(request.person),
                        "can_add": can_add,
                        "error": error.messages[0],
                    },
                    status=400,
                )
        return redirect("example_notes")
    return render(
        request,
        "example/notes.html",
        {"notes": list_notes(request.person), "can_add": can_add},
    )


@require_person
@require_http_methods(["GET", "POST"])
def import_notes(request):
    if request.person.level != Person.Level.OWNER:
        return no_access(request)
    if request.method == "POST" and request.FILES.getlist("files"):
        problems = []
        files = read_csv_files(request.FILES.getlist("files"), problems)
        request.session["example_import"] = {
            "files": files,
            "problems": [row.label for row in problems],
        }
        return redirect("example_import_confirm")
    return render(request, "example/import.html")


@require_person
@require_http_methods(["GET", "POST"])
def confirm_import(request):
    person = request.person

    def propose(inputs):
        proposal = propose_notes(person, inputs["files"])
        proposal.problems[:0] = [
            Row(name, reason="Not a CSV file") for name in inputs["problems"]
        ]
        return proposal

    try:
        return confirm_flow(
            request,
            propose,
            lambda proposal: add_proposed_notes(person, proposal),
            "example_import",
            back=reverse("example_import"),
        )
    except NotAllowed:
        return no_access(request)
