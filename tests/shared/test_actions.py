import pytest

from shared.access.models import Person
from shared.actions import ACTIONS, NotAllowed
from shared.example.actions import add_note, list_notes
from shared.example.models import Note

pytestmark = pytest.mark.area_actions


def person(email):
    return Person.objects.get(email=email)


@pytest.mark.django_db
def test_action_access_for_both_levels():
    owner = person("owner@example.invalid")
    viewer = person("viewer@example.invalid")
    add_note(owner, "hello")
    assert [note.text for note in list_notes(owner)] == ["hello"]
    assert [note.text for note in list_notes(viewer)] == ["hello"]
    with pytest.raises(NotAllowed):
        add_note(viewer, "nope")
    assert len(list_notes(viewer)) == 1


@pytest.mark.django_db
def test_inactive_people_cannot_read_or_change_actions():
    for email in ("owner@example.invalid", "viewer@example.invalid"):
        inactive_person = person(email)
        inactive_person.active = False
        inactive_person.save()

        with pytest.raises(NotAllowed):
            list_notes(inactive_person)
        with pytest.raises(NotAllowed):
            add_note(inactive_person, "nope")

    assert Note.objects.count() == 0


def test_actions_are_listed_with_descriptions():
    assert {(a.__name__, a.kind, a.level, a.description) for a in ACTIONS} >= {
        ("list_notes", "read", "view", "List all notes."),
        ("add_note", "change", "owner", "Add a note."),
    }
