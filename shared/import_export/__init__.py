import csv
import io
from dataclasses import dataclass, field

from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render


@dataclass
class Row:
    label: str
    detail: str = ""
    reason: str = ""


@dataclass
class Proposal:
    title: str
    new: list = field(default_factory=list)
    changed: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    problems: list = field(default_factory=list)

    def counts(self):
        return {
            "new": len(self.new),
            "changed": len(self.changed),
            "skipped": len(self.skipped),
            "problems": len(self.problems),
        }


def read_csv_files(uploaded_files, problems=None):
    """Return {file name: list of row dicts}; files that aren't UTF-8 CSV are added to problems."""
    result = {}
    for uploaded in uploaded_files:
        try:
            text = uploaded.read().decode("utf-8-sig")
            if "\0" in text:
                raise ValueError("binary data")
            rows = list(csv.DictReader(io.StringIO(text), strict=True))
            if any(None in row for row in rows):
                raise ValueError("surplus fields")
            result[uploaded.name] = rows
        except (UnicodeDecodeError, ValueError, csv.Error):
            if problems is not None:
                problems.append(Row(uploaded.name, reason="Not a CSV file"))
    return result


def apply_all_or_nothing(fn, *args):
    """Run fn(*args) in one transaction: if it raises, nothing is saved."""
    with transaction.atomic():
        return fn(*args)


def confirm_flow(request, propose, apply, key, back="/", *, simple=None):
    """Show the proposal for the inputs kept in the session under key; Save applies it, Cancel drops it; both go back to `back` afterwards.

    propose(inputs) returns a Proposal and changes nothing; apply(proposal) saves it and returns a dict of saved counts.
    """
    inputs = request.session.get(key)
    if inputs is None:
        return redirect(back)
    proposal = propose(inputs)
    if request.method == "POST":
        saved = None
        if "save" in request.POST:
            saved = apply_all_or_nothing(apply, propose(inputs))
        del request.session[key]
        if saved is None:
            return redirect(back)
        messages.success(
            request,
            "Saved: " + ", ".join(f"{count} {name}" for name, count in saved.items()),
        )
        if simple is not None:
            return redirect(back)
        return render(
            request, "shared/confirm.html", {"proposal": proposal, "saved": saved}
        )
    if simple is not None:
        return render(
            request,
            "shared/confirm_simple.html",
            {"proposal": proposal, "simple": simple},
        )
    return render(request, "shared/confirm.html", {"proposal": proposal})
