from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection
from django.test.utils import CaptureQueriesContext

from badges.catalogue import list_catalogue
from badges.catalogue_import import (
    GUIDE_URL_PROBLEM,
    apply_catalogue_import,
    propose_catalogue_import,
)
from badges.models import Item, Theme
from shared.access.models import Person
from shared.actions import NotAllowed
from shared.import_export import read_csv_files

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]
SAMPLES = Path(__file__).resolve().parents[2] / "sample-data"
FILENAMES = (
    "Export_Themes.csv",
    "Export_UMA_Catalog.csv",
    "Export_Skills_Builders.csv",
    "Export_SkillsBuilder_Parts.csv",
    "Export_Interest_Badges.csv",
    "Export_InterestBadge_Parts.csv",
)


@pytest.fixture
def owner():
    return Person.objects.get(email="owner@example.invalid")


@pytest.fixture
def files():
    return read_csv_files(
        [SimpleUploadedFile(name, (SAMPLES / name).read_bytes()) for name in FILENAMES]
    )


def test_real_catalogue_is_previewed_saved_and_reimported(owner, files):
    proposal = propose_catalogue_import(owner, files, "add")
    assert proposal.counts() == {"new": 584, "changed": 0, "skipped": 0, "problems": 0}
    assert Theme.objects.count() == 0
    assert Item.objects.count() == 1

    assert apply_catalogue_import(owner, files, "add") == {"new": 584, "changed": 0}
    assert Theme.objects.count() == 6
    assert {
        kind: Item.objects.filter(kind_id=kind).count()
        for kind in ("UMA", "SB", "SBP", "IB", "IBP")
    } == {"UMA": 170, "SB": 36, "SBP": 180, "IB": 48, "IBP": 144}
    part = Item.objects.get(pk="SBP_HA_CAMP_3_01")
    assert (part.parent_id, part.sort_order, part.minutes) == ("SB_HA_CAMP_3", 1, 30)
    assert part.created_by == part.changed_by == owner
    assert Item.objects.get(pk="SB_HA_CAMP_3").parts_needed == 4
    assert Item.objects.get(pk="IB_EM_ARTIST").parts_needed == 3
    assert Item.objects.get(pk="UMA_SF_DO_IT_YOURSELF").name == "Do It Yourshelf"

    again = propose_catalogue_import(owner, files, "update")
    assert again.counts() == {"new": 0, "changed": 0, "skipped": 584, "problems": 0}
    assert apply_catalogue_import(owner, files, "update") == {"new": 0, "changed": 0}


def test_add_shows_difference_and_update_saves_it(owner, files):
    apply_catalogue_import(owner, files, "add")
    row = files["Export_UMA_Catalog.csv"][0]
    item = Item.objects.get(pk=row["uma_id"])
    old_name = item.name
    row["name"] = "A changed name"
    subset = {"Export_UMA_Catalog.csv": [row]}

    add = propose_catalogue_import(owner, subset, "add")
    assert add.counts() == {"new": 0, "changed": 0, "skipped": 1, "problems": 0}
    assert old_name in add.skipped[0].reason
    assert "A changed name" in add.skipped[0].reason
    apply_catalogue_import(owner, subset, "add")
    item.refresh_from_db()
    assert item.name == old_name

    update = propose_catalogue_import(owner, subset, "update")
    assert update.counts() == {"new": 0, "changed": 1, "skipped": 0, "problems": 0}
    assert "A changed name" in update.changed[0].detail
    apply_catalogue_import(owner, subset, "update")
    item.refresh_from_db()
    assert item.name == "A changed name"
    assert item.created_by == item.changed_by == owner


def test_awards_file_add_update_and_catalogue_page(client, owner, files):
    files["Export_Awards.csv"] = read_csv_files(
        [
            SimpleUploadedFile(
                "Export_Awards.csv", (SAMPLES / "Export_Awards.csv").read_bytes()
            )
        ]
    )["Export_Awards.csv"]
    apply_catalogue_import(owner, files, "add")
    assert Item.objects.filter(kind_id="TA").count() == 6
    assert Item.objects.filter(kind_id="AW").count() == 3
    assert Item.objects.get(pk="GAC").parent_id is None

    awards = {"Export_Awards.csv": files["Export_Awards.csv"]}
    awards["Export_Awards.csv"][0]["name"] = "Renamed theme award"
    apply_catalogue_import(owner, awards, "update")
    assert Item.objects.get(pk="TA_KM").name == "Renamed theme award"
    assert Item.objects.get(pk="GAC").parent_id == "AW_GOLD"
    assert propose_catalogue_import(owner, awards, "update").counts() == {
        "new": 0,
        "changed": 0,
        "skipped": 10,
        "problems": 0,
    }

    client.post("/dev/people/", {"email": "owner@example.invalid"})
    content = client.get("/catalogue/").content.decode()
    assert "8 Interest Badges<br>Renamed theme award</div>" in content
    assert (
        content.index("Bronze Award")
        < content.index("Silver Award")
        < content.index("Gold Award")
    )
    assert "<li>Gold Award<ul><li>Gold Award Challenge</li></ul></li>" in content


@pytest.mark.parametrize(
    "row",
    [
        {"award_id": "TA_BAD", "name": "Bad", "theme_id": "XX", "parent_id": ""},
        {"award_id": "AW_BAD", "name": "Bad", "theme_id": "KM", "parent_id": ""},
        {"award_id": "TA_BAD", "name": "Bad", "theme_id": "KM", "parent_id": "AW_GOLD"},
        {"award_id": "GAC", "name": "Bad", "theme_id": "", "parent_id": "AW_SILVER"},
        {"award_id": "GAC", "name": "Bad", "theme_id": "KM", "parent_id": "AW_GOLD"},
        {"award_id": "OTHER", "name": "Bad", "theme_id": "", "parent_id": ""},
    ],
)
def test_bad_award_rows_are_unusable(owner, row):
    Theme.objects.create(code="KM", name="Know Myself")
    Item.objects.create(id="AW_GOLD", name="Gold", kind_id="AW")
    proposal = propose_catalogue_import(owner, {"Export_Awards.csv": [row]}, "update")
    assert len(proposal.problems) == 1
    assert not proposal.new and not proposal.changed


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "https://drive.google.com/file/d/fake-file_id-123/edit?usp=sharing",
            "https://drive.google.com/file/d/fake-file_id-123/view",
        ),
        (
            "https://drive.google.com/open?id=fake-file_id-123",
            "https://drive.google.com/file/d/fake-file_id-123/view",
        ),
        (
            "https://drive.google.com/file/d/fake-id/view?usp=sharing&resourcekey=0-fake_key",
            "https://drive.google.com/file/d/fake-id/view?resourcekey=0-fake_key",
        ),
        (
            "https://drive.google.com/open?id=fake-id&resourcekey=0-fake_key",
            "https://drive.google.com/file/d/fake-id/view?resourcekey=0-fake_key",
        ),
        (
            "https://www.girlguiding.org.uk/fake-guide.pdf",
            "https://www.girlguiding.org.uk/fake-guide.pdf",
        ),
        (
            "https://assets.foleon.com/fake-guide.pdf",
            "https://assets.foleon.com/fake-guide.pdf",
        ),
    ],
)
def test_guide_url_is_validated_and_normalized_for_new_rows(owner, source, expected):
    Theme.objects.create(code="KM", name="Know Myself")
    row = {
        "uma_id": "UMA_GUIDE_TEST",
        "name": "Guide test",
        "theme_id": "KM",
        "minutes": "30",
        "guide_url": source,
    }
    files = {"Export_UMA_Catalog.csv": [row]}
    proposal = propose_catalogue_import(owner, files, "add")
    assert proposal.counts() == {"new": 1, "changed": 0, "skipped": 0, "problems": 0}
    assert proposal.new[0].values["guide_url"] == expected

    apply_catalogue_import(owner, files, "add")
    assert Item.objects.get(pk="UMA_GUIDE_TEST").guide_url == expected


@pytest.mark.parametrize(("extra", "accepted"), [(0, True), (1, False)])
def test_drive_canonical_url_length_is_checked(owner, extra, accepted):
    Theme.objects.create(code="KM", name="Know Myself")
    canonical_prefix = "https://drive.google.com/file/d/"
    file_id = "x" * (2048 - len(canonical_prefix) - len("/view") + extra)
    source = f"https://drive.google.com/open?id={file_id}"
    assert len(source) < 2048
    files = {
        "Export_UMA_Catalog.csv": [
            {
                "uma_id": "UMA_GUIDE_TEST",
                "name": "Guide test",
                "theme_id": "KM",
                "minutes": "30",
                "guide_url": source,
            }
        ]
    }
    proposal = propose_catalogue_import(owner, files, "add")
    if accepted:
        assert proposal.counts()["new"] == 1
        apply_catalogue_import(owner, files, "add")
        assert Item.objects.get(pk="UMA_GUIDE_TEST").guide_url == (
            f"{canonical_prefix}{file_id}/view"
        )
    else:
        assert proposal.counts()["problems"] == 1
        assert proposal.problems[0].reason == GUIDE_URL_PROBLEM
        apply_catalogue_import(owner, files, "add")
        assert not Item.objects.filter(pk="UMA_GUIDE_TEST").exists()


@pytest.mark.parametrize(
    "source",
    [
        "http://drive.google.com/file/d/fake-id/view",
        "https://drive.google.com.evil.invalid/file/d/fake-id/view",
        "https://drive.google.com/open?id=",
        "https://drive.google.com/open?id=first&id=second",
        "https://drive.google.com/open?id=fake&resourcekey=",
        "https://drive.google.com/open?id=fake&resourcekey=one&resourcekey=two",
        "https://drive.google.com/open?id=fake&resourcekey=not%2Fvalid",
        "https://www.girlguiding.org.uk/not-a-pdf",
        "https://girlguiding.org.uk/fake-guide.pdf",
        "https://assets.foleon.com.evil.invalid/fake-guide.pdf",
        "https://unknown.example.invalid/fake-guide.pdf",
        "https://www.girlguiding.org.uk/" + ("x" * 2049) + ".pdf",
        "https://www.girlguiding.org.uk/fake\x00-guide.pdf",
        "https://assets.foleon.com/fake\x7f-guide.pdf",
        "https://drive.google.com/open?id=fake\n-id",
    ],
)
def test_invalid_guide_urls_are_problems(owner, source):
    proposal = propose_catalogue_import(
        owner,
        {
            "Export_UMA_Catalog.csv": [
                {
                    "uma_id": "UMA_GUIDE_TEST",
                    "name": "Guide test",
                    "theme_id": "KM",
                    "minutes": "30",
                    "guide_url": source,
                }
            ]
        },
        "add",
    )
    assert proposal.counts() == {"new": 0, "changed": 0, "skipped": 0, "problems": 1}
    assert proposal.problems[0].reason == GUIDE_URL_PROBLEM
    assert not Item.objects.filter(pk="UMA_GUIDE_TEST").exists()


def test_guide_url_missing_column_preserves_and_blank_update_removes(owner):
    apply_catalogue_import(
        owner,
        {
            "Export_Themes.csv": [{"theme_id": "KM", "theme_name": "Know Myself"}],
            "Export_UMA_Catalog.csv": [
                {
                    "uma_id": "UMA_GUIDE_TEST",
                    "name": "Guide test",
                    "theme_id": "KM",
                    "minutes": "30",
                    "guide_url": "https://drive.google.com/open?id=fake-file_id-123",
                }
            ],
        },
        "add",
    )
    item = Item.objects.get(pk="UMA_GUIDE_TEST")
    assert item.guide_url == "https://drive.google.com/file/d/fake-file_id-123/view"

    without_column = {
        "Export_UMA_Catalog.csv": [
            {
                "uma_id": "UMA_GUIDE_TEST",
                "name": "Updated without link column",
                "theme_id": "KM",
                "minutes": "30",
            }
        ]
    }
    change = propose_catalogue_import(owner, without_column, "update").changed[0]
    assert "guide_url" not in change.values
    apply_catalogue_import(owner, without_column, "update")
    item.refresh_from_db()
    assert item.guide_url == "https://drive.google.com/file/d/fake-file_id-123/view"

    without_column["Export_UMA_Catalog.csv"][0]["guide_url"] = ""
    apply_catalogue_import(owner, without_column, "update")
    item.refresh_from_db()
    assert item.guide_url == ""


@pytest.mark.parametrize(
    ("filename", "id_column", "kind", "extra"),
    [
        ("Export_UMA_Catalog.csv", "uma_id", "UMA", {"minutes": "30"}),
        ("Export_Skills_Builders.csv", "skill_builder_id", "SB", {"stage": "3"}),
        ("Export_Interest_Badges.csv", "interest_badge_id", "IB", {}),
    ],
)
@pytest.mark.parametrize("mode", ["add", "update"])
@pytest.mark.parametrize(
    "previous_url", ["", "https://assets.foleon.com/fake-old-guide.pdf"]
)
def test_guide_url_add_and_update_existing_catalogue_items(
    owner, filename, id_column, kind, extra, mode, previous_url
):
    theme = Theme.objects.create(code="KM", name="Know Myself")
    Item.objects.create(
        id="EXISTING",
        name="Existing",
        kind_id=kind,
        theme=theme,
        guide_url=previous_url,
        minutes=30 if kind == "UMA" else None,
        stage=3 if kind == "SB" else None,
    )
    guide = "https://www.girlguiding.org.uk/fake-new-guide.pdf"
    files = {
        filename: [
            {
                id_column: "EXISTING",
                "name": "Existing",
                "theme_id": "KM",
                "guide_url": guide,
                **extra,
            },
            {
                id_column: "NEW",
                "name": "New",
                "theme_id": "KM",
                "guide_url": guide,
                **extra,
            },
        ]
    }

    proposal = propose_catalogue_import(owner, files, mode)
    assert proposal.counts() == {
        "new": 1,
        "changed": int(mode == "update"),
        "skipped": int(mode == "add"),
        "problems": 0,
    }
    difference = (
        proposal.changed[0].detail if mode == "update" else proposal.skipped[0].reason
    )
    assert f"guide_url: {previous_url} → {guide}" in difference
    apply_catalogue_import(owner, files, mode)
    assert Item.objects.get(pk="NEW").guide_url == guide
    assert Item.objects.get(pk="EXISTING").guide_url == (
        guide if mode == "update" else previous_url
    )


def test_parts_do_not_import_guide_urls(owner):
    Theme.objects.create(code="KM", name="Know Myself")
    Item.objects.create(id="SB_KM_TEST_1", name="Builder", kind_id="SB")
    files = {
        "Export_SkillsBuilder_Parts.csv": [
            {
                "activity_id": "SBP_KM_TEST_1_01",
                "parent_id": "SB_KM_TEST_1",
                "name": "Part",
                "minutes": "",
                "guide_url": "https://www.girlguiding.org.uk/fake-guide.pdf",
            }
        ]
    }
    proposal = propose_catalogue_import(owner, files, "add")
    assert proposal.counts() == {"new": 1, "changed": 0, "skipped": 0, "problems": 0}
    assert "guide_url" not in proposal.new[0].values
    apply_catalogue_import(owner, files, "add")
    assert Item.objects.get(pk="SBP_KM_TEST_1_01").guide_url == ""


def test_theme_order_is_imported_and_updated(owner, files):
    Theme.objects.create(code="KM", name="Know Myself")
    apply_catalogue_import(owner, files, "add")
    assert Theme.objects.get(pk="KM").sort_order == 0
    assert list(
        Theme.objects.order_by("sort_order", "code").values_list("pk", flat=True)
    ) == ["KM", "HA", "BW", "EM", "SF", "TA"]
    apply_catalogue_import(owner, files, "update")
    assert list(
        Theme.objects.order_by("sort_order", "code").values_list(
            "sort_order", flat=True
        )
    ) == [1, 2, 3, 4, 5, 6]


def test_unknown_parent_is_reported_and_valid_rows_save(owner, files):
    files["Export_InterestBadge_Parts.csv"][0]["parent_id"] = "IB_UNKNOWN"
    proposal = propose_catalogue_import(owner, files, "add")
    assert proposal.counts() == {"new": 583, "changed": 0, "skipped": 0, "problems": 1}
    assert "IB_UNKNOWN" in proposal.problems[0].reason
    apply_catalogue_import(owner, files, "add")
    assert not Item.objects.filter(pk="IBP_EM_ARTIST_01").exists()
    assert Item.objects.filter(pk="IBP_EM_ARTIST_02").exists()


def test_save_is_atomic_if_database_rejects_a_row(owner, files, monkeypatch):
    original_save = Item.save

    def fail_on_part(item, *args, **kwargs):
        if item.kind_id == "IBP":
            raise IntegrityError("Rejected row")
        return original_save(item, *args, **kwargs)

    monkeypatch.setattr(Item, "save", fail_on_part)
    with pytest.raises(IntegrityError):
        apply_catalogue_import(owner, files, "add")
    assert not Theme.objects.exists()
    assert Item.objects.count() == 1


def test_only_active_owners_can_propose_or_apply(owner, files):
    viewer = Person.objects.get(email="viewer@example.invalid")
    owner.active = False
    for person in (viewer, owner):
        with pytest.raises(NotAllowed):
            propose_catalogue_import(person, files, "add")
        with pytest.raises(NotAllowed):
            apply_catalogue_import(person, files, "add")
    assert not Theme.objects.exists()


def test_bad_rows_are_reported_and_files_can_be_imported_separately(owner):
    apply_catalogue_import(
        owner,
        {"Export_Themes.csv": [{"theme_id": "KM", "theme_name": "Know Myself"}]},
        "add",
    )
    files = {
        "Export_UMA_Catalog.csv": [
            {"uma_id": "UMA_1", "name": "Valid", "theme_id": "KM", "minutes": "30"},
            {
                "uma_id": "UMA_2",
                "name": "Invalid",
                "theme_id": "XX",
                "minutes": "30",
            },
            {
                "uma_id": "UMA_3",
                "name": "Invalid",
                "theme_id": "KM",
                "minutes": "-1",
            },
            {"uma_id": "UMA_4", "name": "Missing columns"},
        ]
    }
    proposal = propose_catalogue_import(owner, files, "add")
    assert proposal.counts() == {"new": 1, "changed": 0, "skipped": 0, "problems": 3}
    apply_catalogue_import(owner, files, "add")
    assert Item.objects.filter(pk="UMA_1").exists()


def test_theme_and_item_ids_cannot_overlap(owner):
    files = {
        "Export_Themes.csv": [{"theme_id": "KM", "theme_name": "Know Myself"}],
        "Export_UMA_Catalog.csv": [
            {"uma_id": "KM", "name": "Duplicate", "theme_id": "KM", "minutes": "30"}
        ],
    }
    proposal = propose_catalogue_import(owner, files, "add")
    assert proposal.counts() == {"new": 1, "changed": 0, "skipped": 0, "problems": 1}
    apply_catalogue_import(owner, files, "add")
    assert (
        propose_catalogue_import(
            owner, {"Export_UMA_Catalog.csv": files["Export_UMA_Catalog.csv"]}, "add"
        ).counts()["problems"]
        == 1
    )


def test_repeated_rows_are_skipped_but_conflicts_are_problems(owner):
    files = {
        "Export_Themes.csv": [
            {"theme_id": "KM", "theme_name": "Know Myself"},
            {"theme_id": "KM", "theme_name": "Know Myself"},
            {"theme_id": "KM", "theme_name": "Different"},
        ]
    }
    for mode in ("add", "update"):
        proposal = propose_catalogue_import(owner, files, mode)
        assert proposal.counts() == {
            "new": 1,
            "changed": 0,
            "skipped": 1,
            "problems": 1,
        }
    apply_catalogue_import(owner, files, "add")
    assert Theme.objects.get(pk="KM").name == "Know Myself"


def test_new_preview_shows_values_to_be_saved(owner, files):
    proposal = propose_catalogue_import(owner, files, "add")
    for row in proposal.new:
        assert all(f"{key}: {value}" in row.detail for key, value in row.values.items())


def upload_catalogue(client, mode="add", extra_files=()):
    uploaded = [
        SimpleUploadedFile(name, (SAMPLES / name).read_bytes()) for name in FILENAMES
    ]
    uploaded.extend(extra_files)
    return client.post("/import/", {"files": uploaded, "mode": mode}, follow=True)


def test_owner_can_preview_save_and_repeat_catalogue_import(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    extra = SimpleUploadedFile("Export_Unknown.csv", b"column\nvalue\n")
    preview = upload_catalogue(client, extra_files=(extra,))
    assert preview.context["proposal"].title == "Import members and completions — Add"
    assert "<h1>Import members and completions — Add</h1>" in preview.content.decode()
    assert b"584 new" in preview.content
    assert b"Export_Unknown.csv" in preview.content
    assert b"Not used" in preview.content
    assert not Theme.objects.exists()

    saved = client.post(preview.redirect_chain[-1][0], {"save": "1"})
    assert b"Saved: 584 new" in saved.content
    assert Theme.objects.count() == 6
    item_count = Item.objects.count()

    repeated = upload_catalogue(client)
    assert b"584 skipped" in repeated.content
    client.post(repeated.redirect_chain[-1][0], {"save": "1"})
    assert Theme.objects.count() == 6
    assert Item.objects.count() == item_count


def test_cancel_catalogue_import_saves_nothing(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    preview = upload_catalogue(client)
    client.post(preview.redirect_chain[-1][0], {"cancel": "1"})
    assert "badges_catalogue_import" not in client.session
    assert not Theme.objects.exists()
    assert Item.objects.count() == 1


def test_owner_can_update_catalogue_from_page(client, owner, files):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    apply_catalogue_import(owner, files, "add")
    row = files["Export_UMA_Catalog.csv"][0]
    changed_csv = (
        (SAMPLES / "Export_UMA_Catalog.csv")
        .read_bytes()
        .replace(row["name"].encode(), b"Updated catalogue name", 1)
    )
    uploaded = SimpleUploadedFile("Export_UMA_Catalog.csv", changed_csv)

    preview = client.post(
        "/import/", {"files": uploaded, "mode": "update"}, follow=True
    )
    assert (
        preview.context["proposal"].title == "Import members and completions — Update"
    )
    assert (
        "<h1>Import members and completions — Update</h1>" in preview.content.decode()
    )
    assert b"1 changed" in preview.content
    assert b"Updated catalogue name" in preview.content
    saved = client.post(preview.redirect_chain[-1][0], {"save": "1"})
    assert b"Saved: 0 new, 1 changed" in saved.content
    assert Item.objects.get(pk=row["uma_id"]).name == "Updated catalogue name"


@pytest.mark.parametrize("button", ["save", "cancel"])
@pytest.mark.parametrize("stale_url", [True, False])
def test_stale_or_missing_confirmation_cannot_use_another_upload(
    client, owner, button, stale_url
):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    Theme.objects.create(code="KM", name="Original", created_by=owner, changed_by=owner)
    first = upload_catalogue(client)
    second = client.post(
        "/import/",
        {
            "files": SimpleUploadedFile(
                "Export_Themes.csv", b"theme_id,theme_name\nKM,Updated\n"
            ),
            "mode": "update",
        },
        follow=True,
    )
    first_url = first.redirect_chain[-1][0]
    second_url = second.redirect_chain[-1][0]
    assert first_url != second_url
    rejected_url = first_url if stale_url else "/import/confirm/"
    assert client.get(rejected_url).url == "/import/"
    assert client.post(rejected_url, {button: "1"}).url == "/import/"
    assert Theme.objects.get(pk="KM").name == "Original"
    assert Item.objects.count() == 1
    assert (
        client.get(second_url).context["proposal"].title
        == "Import members and completions — Update"
    )

    saved = client.post(second_url, {"save": "1"})
    assert b"Saved: 0 new, 1 changed" in saved.content
    assert Theme.objects.get(pk="KM").name == "Updated"
    assert client.post(second_url, {"save": "1"}).url == "/import/"


def test_view_only_cannot_open_catalogue_import(client):
    client.post("/dev/people/", {"email": "viewer@example.invalid"})
    assert client.get("/import/").status_code == 403
    assert client.post("/import/").status_code == 403
    assert client.get("/import/confirm/").status_code == 403
    assert not Theme.objects.exists()


def test_catalogue_page_lists_items_and_parts_in_order(
    client, owner, files, django_assert_num_queries
):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    apply_catalogue_import(owner, files, "add")

    with django_assert_num_queries(8):
        catalogue = list_catalogue(owner)
    assert [
        (theme.uma_count, theme.skills_builder_count, theme.interest_badge_count)
        for theme in catalogue["themes"]
    ] == [(31, 6, 8), (25, 6, 8), (28, 6, 8), (26, 6, 8), (32, 6, 8), (28, 6, 8)]

    with CaptureQueriesContext(connection) as sample_queries:
        content = client.get("/catalogue/").content.decode()

    themes = [
        "Know Myself",
        "Have Adventures",
        "Be Well",
        "Express Myself",
        "Skills For My Future",
        "Take Action",
    ]
    assert [content.index(theme) for theme in themes] == sorted(
        content.index(theme) for theme in themes
    )
    for code, name, count in zip(
        ("KM", "HA", "BW", "EM", "SF", "TA"), themes, (31, 25, 28, 26, 32, 28)
    ):
        assert f'<a href="#theme-{code}">{name}</a>' in content
        assert f'id="theme-{code}" style="--card-colour: #' in content
        assert (
            f"<h2>{name}</h2>{count} UMAs · 6 Skills Builders · 8 Interest Badges"
            in content
        )
    assert '<a href="#awards">Awards</a>' in content
    assert content.count("<details>") == 6 + 36 + 48 + 1
    assert "<details open" not in content
    assert "<td>A game of no noise</td><td>30</td>" in content
    assert "<p>Feel Good — Stage 3</p>" in content
    assert (
        '5 parts <span class="visually-hidden">for Feel Good, Stage 3</span>' in content
    )
    camp_parts = [
        content.index(name)
        for name in (
            "All Pitch In",
            "Best Fire for the Job",
            "Invent a Gadget",
            "Night Under the Stars",
        )
    ]
    assert camp_parts == sorted(camp_parts)
    assert "<p>Artist</p>" in content
    assert '3 parts <span class="visually-hidden">for Artist</span>' in content
    assert content.index("Part 1") < content.index("Part 2") < content.index("Part 3")
    assert content.index("Take Action") < content.index("Gold Award Challenge")

    extra_theme = Theme.objects.create(code="EX", name="Extra", sort_order=99)
    Item.objects.create(id="extra", name="Extra", kind_id="UMA", theme=extra_theme)
    with CaptureQueriesContext(connection) as more_queries:
        extra_content = client.get("/catalogue/").content.decode()
    assert len(sample_queries) == len(more_queries)
    assert (
        "<h2>Extra</h2>1 UMA · 0 Skills Builders · 0 Interest Badges" in extra_content
    )
    assert "No Skills Builders yet." in extra_content
    assert "No Interest Badges yet." in extra_content

    client.post("/dev/people/", {"email": "viewer@example.invalid"})
    assert client.get("/catalogue/").status_code == 200


@pytest.mark.parametrize(
    ("email", "has_import_link"),
    [("owner@example.invalid", True), ("viewer@example.invalid", False)],
)
def test_catalogue_menu_is_public_and_import_is_owner_only(
    client, email, has_import_link
):
    client.post("/dev/people/", {"email": email})
    content = client.get("/").content
    assert b'href="/members/"' in content
    assert b'href="/catalogue/"' in content
    assert (b'href="/import/"' in content) is has_import_link


def test_import_page_explains_add_and_update_scope(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    page = client.get("/import/")
    assert b"Add or Update affects catalogue items" in page.content
    assert b"Update also saves an Interest Badge resources QR picture" in page.content
