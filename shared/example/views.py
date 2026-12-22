from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from shared.access.models import Person
from shared.access.views import no_access, require_person
from shared.actions import NotAllowed
from shared.import_export import Row, confirm_flow, read_csv_files

from .actions import add_note, add_proposed_notes, list_notes, propose_notes


class NoteForm(forms.Form):
    text = forms.CharField(
        max_length=200, label="Note", widget=forms.TextInput(attrs={"id": "note-text"})
    )


@require_person
@require_http_methods(["GET", "POST"])
def notes(request):
    can_add = request.person.level == Person.Level.OWNER
    form = NoteForm()
    if request.method == "POST":
        if can_add:
            form = NoteForm(request.POST)
            if form.is_valid():
                try:
                    add_note(request.person, form.cleaned_data["text"])
                except ValidationError as error:
                    form.add_error("text", error.messages[0])
            if form.errors:
                return render(
                    request,
                    "example/notes.html",
                    {
                        "notes": list_notes(request.person),
                        "can_add": can_add,
                        "form": form,
                    },
                    status=400,
                )
            messages.success(request, "Note saved.")
        return redirect("example_notes")
    return render(
        request,
        "example/notes.html",
        {"notes": list_notes(request.person), "can_add": can_add, "form": form},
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
