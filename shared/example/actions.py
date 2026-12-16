from shared.actions import action
from shared.import_export import Proposal, Row
from shared.records import stamp

from .models import Note


@action(kind="read", level="view")
def list_notes(person):
    """List all notes."""
    return list(Note.objects.select_related("changed_by").order_by("id"))


@action(kind="change", level="owner")
def add_note(person, text):
    """Add a note."""
    note = Note(text=text)
    stamp(note, person)
    note.full_clean()
    note.save()
    return note


@action(kind="propose", level="owner")
def propose_notes(person, files):
    """Propose notes from CSV rows (column "text"); existing texts are skipped."""
    proposal = Proposal("Import notes")
    seen = set(Note.objects.values_list("text", flat=True))
    for name, rows in files.items():
        for number, row in enumerate(rows, start=2):
            text = (row.get("text") or "").strip()
            where = f"{name} row {number}"
            if not text:
                proposal.problems.append(Row(where, reason="No text"))
            elif len(text) > 200:
                proposal.problems.append(Row(where, reason="Over 200 characters"))
            elif text in seen:
                proposal.skipped.append(Row(text, reason="Already there"))
            else:
                seen.add(text)
                proposal.new.append(Row(text, detail=where))
    return proposal


@action(kind="change", level="owner")
def add_proposed_notes(person, proposal):
    """Save the new notes of a proposal."""
    Note.objects.bulk_create([Note(text=row.label) for row in proposal.new])
    return {"new": len(proposal.new)}
