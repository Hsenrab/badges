import pytest

pytestmark = pytest.mark.area_example


@pytest.mark.django_db
def test_owner_can_add_notes(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    client.post("/example/", {"text": "first note"})
    response = client.get("/example/")
    assert b"first note" in response.content
    assert b"Add note" in response.content
    assert b"/static/shared/style.css" in response.content
    assert b'<label for="note-text">Note</label>' in response.content


@pytest.mark.django_db
def test_owner_cannot_add_note_longer_than_200_characters(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    response = client.post("/example/", {"text": "x" * 201})
    assert response.status_code == 400
    assert b"Ensure this value has at most 200 characters" in response.content
    assert b"x" * 201 not in response.content
    assert b'role="alert"' in response.content


@pytest.mark.django_db
def test_empty_note_shows_error_summary(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    response = client.post("/example/", {"text": "  "})
    assert response.status_code == 400
    assert b'href="#note-text"' in response.content
    assert b"This field is required." in response.content
    assert b'aria-describedby="note-error"' in response.content


@pytest.mark.django_db
def test_view_only_cannot_add_notes(client):
    client.post("/dev/people/", {"email": "viewer@example.invalid"})
    client.post("/example/", {"text": "sneaky"})
    response = client.get("/example/")
    assert b"You can't add notes" in response.content
    assert b"sneaky" not in response.content


@pytest.mark.django_db
def test_actions_stamp_created_and_changed_by():
    from shared.access.models import Person
    from shared.example.actions import add_note
    from shared.records import stamp

    first = Person.objects.create(email="a@example.invalid", level="owner")
    second = Person.objects.create(email="b@example.invalid", level="owner")
    note = add_note(first, "hello")
    assert note.created_by == note.changed_by == first
    assert note.created_at == note.changed_at
    stamp(note, second)
    note.save()
    note.refresh_from_db()
    assert note.created_by == first
    assert note.changed_by == second
    assert note.changed_at > note.created_at


@pytest.mark.django_db
def test_page_shows_who_changed_note(client):
    from django.utils import timezone

    client.post("/dev/people/", {"email": "owner@example.invalid"})
    client.post("/example/", {"text": "first note"})
    response = client.get("/example/")
    today = timezone.localdate()
    from django.utils.dateformat import format

    assert (
        f'Changed by owner@example.invalid, <time datetime="{today:%Y-%m-%d}">{format(today, "d M y")}</time>'.encode()
        in response.content
    )
