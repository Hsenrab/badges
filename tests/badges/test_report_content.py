import base64
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from badges.models import Member, ReportContent
from badges.report_content import propose_report_content, save_report_content
from shared.access.models import Person
from shared.actions import NotAllowed

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]
SAMPLES = Path(__file__).resolve().parents[2] / "sample-data"


def sign_in(client, role):
    session = client.session
    session["person_email"] = f"{role}@example.invalid"
    session.save()


def upload(name, data=None):
    return SimpleUploadedFile(
        name, data if data is not None else (SAMPLES / name).read_bytes()
    )


def test_owner_imports_resources_and_both_reports_show_picture(client):
    Member.objects.create(id="AA_00000001")
    sign_in(client, "owner")
    response = client.post(
        "/import/",
        {
            "mode": "update",
            "files": [
                upload("interest-badges-qr.svg"),
                upload("interest-badges-url.txt"),
            ],
        },
    )
    assert response.status_code == 302
    preview = client.get(response.url)
    assert b"Interest Badge resources" in preview.content
    assert not ReportContent.objects.exists()
    assert client.post(response.url, {"save": "1"}).status_code == 200
    content = ReportContent.objects.get()
    assert bytes(content.image) == (SAMPLES / "interest-badges-qr.svg").read_bytes()
    assert content.address == "https://example.invalid"
    assert (
        content.created_by
        == content.changed_by
        == Person.objects.get(email="owner@example.invalid")
    )

    sign_in(client, "viewer")
    for url in ("/members/AA_00000001/report/", "/members/print/"):
        html = client.get(url).content.decode()
        assert (
            f"data:image/svg+xml;base64,{base64.b64encode(content.image).decode()}"
            in html
        )
        assert 'alt="QR code for Interest Badge resources"' in html
        assert (
            '<a href="https://example.invalid">Resources for Interest Badges</a>'
            in html
        )
        assert (
            '<a href="https://www.girlguiding.org.uk/what-we-do/our-badges-and-activities/'
            'programme-for-every-girl/programme-overview/">Find out more</a>' in html
        )
        assert html.count("https://example.invalid") == 1
        assert ">https://example.invalid<" not in html
        assert "Ask your leader" not in html


def test_viewer_cannot_import_resources(client):
    sign_in(client, "viewer")
    assert (
        client.post(
            "/import/",
            {
                "mode": "update",
                "files": [
                    upload("interest-badges-qr.svg"),
                    upload("interest-badges-url.txt"),
                ],
            },
        ).status_code
        == 403
    )
    assert (
        client.post("/import/confirm/?token=anything", {"save": "1"}).status_code == 403
    )
    viewer = Person.objects.get(email="viewer@example.invalid")
    with pytest.raises(NotAllowed):
        propose_report_content(viewer, {}, "update")
    with pytest.raises(NotAllowed):
        save_report_content(viewer, {}, "update")


@pytest.mark.parametrize(
    ("mode", "image", "address"),
    [
        (
            "add",
            b'<svg xmlns="http://www.w3.org/2000/svg"/>',
            b"https://example.invalid",
        ),
        ("update", b"not an image", b"https://example.invalid"),
        (
            "update",
            b'<svg xmlns="http://www.w3.org/2000/svg"/>',
            b"javascript:alert(1)",
        ),
        (
            "update",
            b'<!DOCTYPE svg [<!ENTITY x "x">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>',
            b"https://example.invalid",
        ),
    ],
)
def test_invalid_or_add_import_does_not_replace_resources(client, mode, image, address):
    sign_in(client, "owner")
    response = client.post(
        "/import/",
        {
            "mode": mode,
            "files": [
                upload("interest-badges-qr.svg", image),
                upload("interest-badges-url.txt", address),
            ],
        },
    )
    assert b"Interest Badge resources" in client.get(response.url).content
    client.post(response.url, {"save": "1"})
    assert not ReportContent.objects.exists()


def test_png_update_and_incomplete_pair(client):
    sign_in(client, "owner")
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC"
    )
    response = client.post(
        "/import/", {"mode": "update", "files": [upload("interest-badges-qr.png", png)]}
    )
    client.post(response.url, {"save": "1"})
    assert not ReportContent.objects.exists()
    response = client.post(
        "/import/",
        {
            "mode": "update",
            "files": [
                upload("interest-badges-qr.png", png),
                upload("interest-badges-url.txt"),
            ],
        },
    )
    client.post(response.url, {"save": "1"})
    assert bytes(ReportContent.objects.get().image) == png


def test_update_replaces_resources_only_after_confirmation(client):
    sign_in(client, "owner")

    def files(address):
        return [
            upload("interest-badges-qr.svg"),
            upload("interest-badges-url.txt", address),
        ]

    response = client.post(
        "/import/", {"mode": "update", "files": files(b"https://example.invalid/first")}
    )
    client.post(response.url, {"save": "1"})
    first = ReportContent.objects.get()
    response = client.post(
        "/import/",
        {"mode": "update", "files": files(b"https://example.invalid/second")},
    )
    assert b"https://example.invalid/second" in client.get(response.url).content
    client.post(response.url, {"cancel": "1"})
    first.refresh_from_db()
    assert first.address == "https://example.invalid/first"
    response = client.post(
        "/import/",
        {"mode": "update", "files": files(b"https://example.invalid/second")},
    )
    client.post(response.url, {"save": "1"})
    first.refresh_from_db()
    assert first.address == "https://example.invalid/second"
    assert ReportContent.objects.count() == 1
