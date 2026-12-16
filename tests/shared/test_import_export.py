import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from shared.example.models import Note
from shared.import_export import apply_all_or_nothing, read_csv_files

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
