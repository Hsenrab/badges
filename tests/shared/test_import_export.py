import pytest
from django.contrib import messages
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.shortcuts import redirect

from shared.actions import ACTIONS, NotAllowed, action
from shared.example.actions import add_note, add_proposed_notes, propose_notes
from shared.example.models import Note
from shared.import_export import (
    Proposal,
    apply_all_or_nothing,
    confirm_flow,
    read_csv_files,
)
from shared.records import stamp

pytestmark = pytest.mark.area_example


def csv_file(text, name="notes.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8-sig"))


def sign_in(client, who="owner"):
    client.post("/dev/people/", {"email": f"{who}@example.invalid"})


def preview(client, text="text\nold\nnew one\n"):
    return client.post("/example/import/", {"files": csv_file(text)}, follow=True)


@pytest.mark.django_db
def test_preview_shows_new_and_skipped_and_save_adds_only_new(client):
    Note.objects.create(text="old")
    sign_in(client)
    response = preview(client)
    assert b"new one" in response.content
    assert b"Skipped (1)" in response.content
    assert Note.objects.count() == 1
    response = client.post("/example/import/confirm/", {"save": "1"})
    assert b"Saved: 1 new" in response.content
    assert sorted(Note.objects.values_list("text", flat=True)) == ["new one", "old"]


@pytest.mark.django_db
def test_cancel_adds_nothing(client):
    sign_in(client)
    preview(client)
    client.post("/example/import/confirm/", {"cancel": "1"})
    assert Note.objects.count() == 0
    assert client.get("/example/import/confirm/").status_code == 302


@pytest.mark.django_db
def test_view_only_is_refused(client):
    sign_in(client, "viewer")
    assert client.get("/example/import/").status_code == 403
    assert preview(client).status_code == 403
    assert Note.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("danger", [False, True])
def test_simple_confirm_rebuilds_proposal_and_returns_back(client, danger):
    sign_in(client)
    request = client.get("/example/").wsgi_request
    request.session["simple"] = {"notes.csv": [{"text": "new one"}]}
    simple = {
        "button_text": "Add note",
        "lines": ["First line.", "Second line."],
        "danger": danger,
    }

    def show():
        return confirm_flow(
            request,
            lambda inputs: propose_notes(request.person, inputs),
            lambda proposal: add_proposed_notes(request.person, proposal),
            "simple",
            back="/example/",
            simple=simple,
        )

    content = show().content.decode()
    assert "<h1>Import notes</h1>" in content
    assert "First line." in content and "Second line." in content
    assert ">Add note</button>" in content and ">Cancel</button>" in content
    assert 'name="csrfmiddlewaretoken"' in content
    assert ("button--danger" in content) == danger
    assert "<table" not in content and "Skipped" not in content
    Note.objects.create(text="new one")
    request.method = "POST"
    request.POST = QueryDict("save=1")
    response = show()
    assert response.url == "/example/"
    assert Note.objects.count() == 1
    assert "simple" not in request.session


@pytest.mark.django_db
def test_simple_confirm_cancel_and_owner_checks(client):
    sign_in(client)
    request = client.get("/example/").wsgi_request
    request.session["simple"] = {"notes.csv": [{"text": "new one"}]}
    request.method = "POST"
    request.POST = QueryDict("cancel=1")

    def show():
        return confirm_flow(
            request,
            lambda inputs: propose_notes(request.person, inputs),
            lambda proposal: add_proposed_notes(request.person, proposal),
            "simple",
            back="/example/",
            simple={"button_text": "Add note"},
        )

    assert show().url == "/example/"
    assert Note.objects.count() == 0
    assert show().url == "/example/"
    sign_in(client, "viewer")
    request = client.get("/example/").wsgi_request
    request.session["simple"] = {"notes.csv": [{"text": "new one"}]}
    with pytest.raises(NotAllowed):
        show()
    request.method = "POST"
    request.POST = QueryDict("save=1")
    with pytest.raises(NotAllowed):
        show()
    assert Note.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("change_when", [None, "before_post", "during_apply"])
def test_simple_confirm_checks_record_version(client, change_when, monkeypatch):
    sign_in(client)
    request = client.get("/example/").wsgi_request
    note = add_note(request.person, "Original")
    request.session["simple"] = {"id": note.pk, "version": note.changed_at.isoformat()}
    inputs = request.session["simple"]
    monkeypatch.setattr("shared.actions.ACTIONS", ACTIONS.copy())

    class StaleConfirmation(Exception):
        pass

    @action(kind="propose", level="owner")
    def propose_remove_note(person, inputs):
        note = Note.objects.filter(pk=inputs["id"]).first()
        if note is None or note.changed_at.isoformat() != inputs["version"]:
            raise StaleConfirmation
        return Proposal(f"Remove {note.text}?")

    @action(kind="change", level="owner")
    def remove_note(person, inputs):
        note = Note.objects.select_for_update().filter(pk=inputs["id"]).first()
        if note is None or note.changed_at.isoformat() != inputs["version"]:
            raise StaleConfirmation
        note.delete()
        return {"removed": 1}

    def change_note():
        note.text = "Changed"
        stamp(note, request.person)
        note.save()

    def apply(proposal):
        if change_when == "during_apply":
            change_note()
        return remove_note(request.person, inputs)

    def show():
        try:
            return confirm_flow(
                request,
                lambda inputs: propose_remove_note(request.person, inputs),
                apply,
                "simple",
                back="/example/",
                simple={"button_text": "Remove note"},
            )
        except StaleConfirmation:
            request.session.pop("simple", None)
            messages.warning(request, "The note changed. Please try again.")
            return redirect("/example/")

    assert b"Remove Original?" in show().content
    if change_when == "before_post":
        change_note()
    request.method = "POST"
    request.POST = QueryDict("save=1")
    if change_when:
        assert show().url == "/example/"
        assert "note changed" in str(list(get_messages(request))[-1])
        assert "simple" not in request.session
        note.refresh_from_db()
        assert note.text == ("Changed" if change_when == "before_post" else "Original")
    else:
        assert show().url == "/example/"
        assert not Note.objects.filter(pk=note.pk).exists()


@pytest.mark.django_db
def test_error_during_apply_saves_nothing():
    def fail():
        Note.objects.create(text="x")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        apply_all_or_nothing(fail)
    assert Note.objects.count() == 0


def test_read_csv_files_reads_bom_and_reports_non_csv():
    problems = []
    files = [csv_file("text\nhello\n"), SimpleUploadedFile("x.bin", b"\xff\xfe\0")]
    assert read_csv_files(files, problems) == {"notes.csv": [{"text": "hello"}]}
    assert [row.label for row in problems] == ["x.bin"]


def test_read_csv_files_reports_unterminated_quoted_field():
    problems = []
    files = [csv_file('text\n"first\nsecond\n')]

    assert read_csv_files(files, problems) == {}
    assert [row.label for row in problems] == ["notes.csv"]


def test_read_csv_files_reports_surplus_fields():
    problems = []
    files = [csv_file("text\nBuy milk,eggs\n")]

    assert read_csv_files(files, problems) == {}
    assert [row.label for row in problems] == ["notes.csv"]
