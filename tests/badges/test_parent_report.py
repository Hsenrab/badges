from datetime import date
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection

from badges.members_import import apply_members_import
from badges.models import Event, Member, Theme
from shared.access.models import Person
from shared.import_export import read_csv_files

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]
SAMPLES = Path(__file__).resolve().parents[2] / "sample-data"


@pytest.fixture
def samples():
    owner = Person.objects.get(email="owner@example.invalid")
    files = read_csv_files(
        [
            SimpleUploadedFile(path.name, path.read_bytes())
            for path in sorted(SAMPLES.glob("Export_*.csv"))
        ]
    )
    apply_members_import(owner, files, "add")


def sign_in(client, role):
    session = client.session
    session["person_email"] = f"{role}@example.invalid"
    session.save()


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_parent_report_title_theme_order_and_access(client, samples, monkeypatch, role):
    monkeypatch.setattr("badges.views.timezone.localdate", lambda: date(2026, 12, 1))
    sign_in(client, role)
    response = client.get("/members/GG_00000007/report/")
    assert response.status_code == 200
    content = response.content.decode()
    assert "Programme Record GG_00000007 Dec-26" in content
    names = [
        "Know Myself",
        "Have Adventures",
        "Be Well",
        "Express Myself",
        "Skills For My Future",
        "Take Action",
    ]
    assert [content.index(name) for name in names] == sorted(
        content.index(name) for name in names
    )
    assert content.count('class="report-theme"') == 6
    assert content.count("✓ Completed") == 6
    assert 'class="report-footer' not in content
    assert client.get("/members/ZZ_00000000/report/").status_code == 404


def test_print_all_reports_in_id_order_and_omits_left_members(
    client, samples, django_assert_num_queries
):
    sign_in(client, "viewer")

    with django_assert_num_queries(8):
        response = client.get("/members/print/")

    assert response.status_code == 200
    ids = [
        "AA_00000001",
        "BB_00000002",
        "CC_00000003",
        "DD_00000004",
        "EE_00000005",
        "FF_00000006",
        "GG_00000007",
        "HH_00000008",
        "JJ_00000009",
        "KK_00000010",
        "LL_00000011",
    ]
    assert [report.member.pk for report in response.context["reports"]] == ids
    assert response.content.count(b'class="parent-report"') == 11

    Member.objects.filter(pk="FF_00000006").update(left=True)
    response = client.get("/members/print/")
    assert [report.member.pk for report in response.context["reports"]] == [
        member_id for member_id in ids if member_id != "FF_00000006"
    ]
    assert response.content.count(b'class="parent-report"') == 10
    assert b"FF_00000006" not in response.content


def test_parent_report_started_badges_minutes_and_colour(client, samples):
    sign_in(client, "viewer")
    content = client.get("/members/JJ_00000009/report/").content.decode()
    for name in ("Artist", "Codebreaking", "Be Prepared"):
        assert f">{name}</span>" in content
    assert content.count(">1 / 3</span>") == 3
    assert content.count('aria-label="Part 1: complete"') == 3
    assert content.count('aria-label="Part 2: not complete"') == 3
    assert content.count('aria-label="Part 3: not complete"') == 3
    assert "Artist: Part 2, Part 3" in content
    assert "No badges started yet" in content
    assert "<details>" in content and "<details open" not in content

    content = client.get("/members/FF_00000006/report/").content.decode()
    express = content.split("<h2>Express Myself</h2>")[1].split("</section>")[0]
    assert 'width="100%" height="100%" fill="#ff66cc"' in express
    assert "445 / 240 +" in express
    content = client.get("/members/DD_00000004/report/").content.decode()
    adventures = content.split("<h2>Have Adventures</h2>")[1].split("</section>")[0]
    assert 'width="54%" height="100%" fill="#92d050"' in adventures
    assert "130 / 240" in adventures
    assert "Backwoods Cooking: Part 3" in adventures
    assert "110 more minutes of UMAs" in adventures

    Theme.objects.filter(pk="EM").update(colour="#123456")
    content = client.get("/members/FF_00000006/report/").content.decode()
    express = content.split("<h2>Express Myself</h2>")[1].split("</section>")[0]
    assert 'fill="#123456"' in express


def test_parent_report_theme_edges_use_full_colours(client, samples):
    sign_in(client, "viewer")
    content = client.get("/members/AA_00000001/report/").content.decode()
    cards = content.split('<section class="report-theme">')[1:]
    colours = ["#00b0f0", "#92d050", "#9966ff", "#ff66cc", "#ffb7ff", "#ff9933"]
    assert len(cards) == len(colours)
    for card, colour in zip(cards, colours, strict=True):
        edge = card.split("</svg>", 1)[0]
        assert f'fill="{colour}"/>' in edge
        assert "opacity" not in edge
        assert card.count(f'fill="{colour}" opacity="0.18"') == 2


def test_parent_report_segments_follow_catalogue_order(client, samples):
    for item_id in ("IBP_EM_ARTIST_03", "IBP_EM_CONFECTIONERY_02"):
        Event.objects.create(
            member_id="JJ_00000009",
            item_id=item_id,
            type_id="COMPLETED",
            date=date(2026, 12, 1),
        )
    sign_in(client, "viewer")
    content = client.get("/members/JJ_00000009/report/").content.decode()
    artist = content.split(">Artist</span>")[1].split("</div>")[0]
    assert artist.index("Part 1: complete") < artist.index("Part 2: not complete")
    assert artist.index("Part 2: not complete") < artist.index("Part 3: complete")
    assert ">2 / 3</span>" in artist
    assert artist.count('fill="#ff66cc"') == 2
    assert artist.count('fill="#e3dfd8"') == 1
    express = content.split("<h2>Express Myself</h2>")[1].split("</section>")[0]
    assert ">Confectionery</span>" in express


@pytest.mark.parametrize(
    ("member", "sentences"),
    [
        ("AA_00000001", ["two more Themes for your Bronze Award"]),
        (
            "BB_00000002",
            [
                "one more Theme for your Bronze Award",
                "three more Themes for your Silver Award",
            ],
        ),
        ("EE_00000005", ["Award completed!", "two more Themes for your Silver Award"]),
        ("FF_00000006", ["two more Themes for your Gold Award"]),
        ("GG_00000007", ["Gold Award Challenge still to do."]),
    ],
)
def test_parent_report_awards(client, samples, member, sentences):
    sign_in(client, "viewer")
    content = client.get(f"/members/{member}/report/").content.decode()
    awards = content.split("<h2>Awards</h2>")[1]
    for sentence in sentences:
        assert sentence in awards
    assert "zero more" not in awards
    assert "Achieved <time" not in content
    assert "Presented <time" not in content
    assert "Awaiting presentation" not in content
    assert 'class="tag">To present' not in content


def test_parent_report_gold_achieved(client, samples):
    Event.objects.create(
        member_id="GG_00000007",
        item_id="GAC",
        type_id="COMPLETED",
        date=date(2026, 12, 1),
    )
    sign_in(client, "viewer")
    content = client.get("/members/GG_00000007/report/").content.decode()
    gold = content.split("<h3>Gold Award</h3>")[1]
    assert "Award completed!" in gold
    assert "Gold Award Challenge still to do" not in gold


def test_parent_report_fixed_sections_follow_themes(client, samples):
    sign_in(client, "viewer")
    content = client.get("/members/AA_00000001/report/").content.decode()
    assert content.index("<h2>Take Action</h2>") < content.index(
        "<h2>Our programme</h2>"
    )
    for filename in ("programme.png", "find-out-more-qr.png"):
        assert f"/static/{filename}" in content
    assert (
        'alt="Girlguiding programme diagram showing six themes and how Skills Builders, '
        'Unit Meeting Activities and Interest Badges combine for Theme and Section awards"'
        in content
    )
    assert 'alt="QR code for more programme information"' in content
    for text in (
        "Find out more",
        "Ask your leader for the Interest Badge resources link",
        "What next?",
        "Awards",
    ):
        assert text in content
    assert "Choose an Interest Badge" in content
    assert "three challenges" in content
    assert "through the stages" in content
    assert "ready-to-go activities" in content
    assert (
        '<a href="https://www.girlguiding.org.uk/what-we-do/our-badges-and-activities/'
        'programme-for-every-girl/programme-overview/">Find out more</a>' in content
    )
    assert (
        "<figcaption>Ask your leader for the Interest Badge resources link.</figcaption>"
        in content
    )
    assert ">Resources for Interest Badges</a>" not in content
    assert ">https://example.invalid<" not in content
    assert "placeholder" not in content.lower()
    assert "What do I need to do to complete each theme?" not in content


def test_parent_report_fixed_query_count_and_inactive_access(
    client, samples, django_assert_num_queries
):
    sign_in(client, "viewer")
    with django_assert_num_queries(8):
        assert client.get("/members/AA_00000001/report/").status_code == 200
    with django_assert_num_queries(8):
        assert client.get("/members/GG_00000007/report/").status_code == 200
    Person.objects.filter(email="viewer@example.invalid").update(active=False)
    assert client.get("/members/GG_00000007/report/").status_code == 403
    assert client.get("/members/ZZ_00000000/report/").status_code == 403


def test_migration_populates_blank_colours_without_overwriting_existing():
    Theme.objects.create(code="KM", name="Know Myself")
    Theme.objects.create(code="HA", name="Have Adventures", colour="#123456")
    migration = import_module("badges.migrations.0003_theme_colours")
    migration.set_theme_colours(apps, SimpleNamespace(connection=connection))
    assert Theme.objects.get(pk="KM").colour == "#00b0f0"
    assert Theme.objects.get(pk="HA").colour == "#123456"
