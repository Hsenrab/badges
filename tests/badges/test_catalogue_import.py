from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError

from badges.catalogue_import import apply_catalogue, propose_catalogue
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
    proposal = propose_catalogue(owner, files, "add")
    assert proposal.counts() == {"new": 584, "changed": 0, "skipped": 0, "problems": 0}
    assert Theme.objects.count() == 0
    assert Item.objects.count() == 1

    assert apply_catalogue(owner, proposal) == {"new": 584, "changed": 0}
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

    again = propose_catalogue(owner, files, "update")
    assert again.counts() == {"new": 0, "changed": 0, "skipped": 584, "problems": 0}
    assert apply_catalogue(owner, again) == {"new": 0, "changed": 0}


def test_add_shows_difference_and_update_saves_it(owner, files):
    apply_catalogue(owner, propose_catalogue(owner, files, "add"))
    row = files["Export_UMA_Catalog.csv"][0]
    item = Item.objects.get(pk=row["uma_id"])
    old_name = item.name
    row["name"] = "A changed name"
    subset = {"Export_UMA_Catalog.csv": [row]}

    add = propose_catalogue(owner, subset, "add")
    assert add.counts() == {"new": 0, "changed": 0, "skipped": 1, "problems": 0}
    assert old_name in add.skipped[0].reason
    assert "A changed name" in add.skipped[0].reason
    apply_catalogue(owner, add)
    item.refresh_from_db()
    assert item.name == old_name

    update = propose_catalogue(owner, subset, "update")
    assert update.counts() == {"new": 0, "changed": 1, "skipped": 0, "problems": 0}
    assert "A changed name" in update.changed[0].detail
    apply_catalogue(owner, update)
    item.refresh_from_db()
    assert item.name == "A changed name"
    assert item.created_by == item.changed_by == owner


def test_unknown_parent_is_reported_and_valid_rows_save(owner, files):
    files["Export_InterestBadge_Parts.csv"][0]["parent_id"] = "IB_UNKNOWN"
    proposal = propose_catalogue(owner, files, "add")
    assert proposal.counts() == {"new": 583, "changed": 0, "skipped": 0, "problems": 1}
    assert "IB_UNKNOWN" in proposal.problems[0].reason
    apply_catalogue(owner, proposal)
    assert not Item.objects.filter(pk="IBP_EM_ARTIST_01").exists()
    assert Item.objects.filter(pk="IBP_EM_ARTIST_02").exists()


def test_save_is_atomic_if_database_rejects_a_row(owner, files):
    proposal = propose_catalogue(owner, files, "add")
    proposal.new[-1].label = proposal.new[-2].label
    with pytest.raises(IntegrityError):
        apply_catalogue(owner, proposal)
    assert not Theme.objects.exists()
    assert Item.objects.count() == 1


def test_only_active_owners_can_propose_or_apply(owner, files):
    proposal = propose_catalogue(owner, files, "add")
    viewer = Person.objects.get(email="viewer@example.invalid")
    owner.active = False
    for person in (viewer, owner):
        with pytest.raises(NotAllowed):
            propose_catalogue(person, files, "add")
        with pytest.raises(NotAllowed):
            apply_catalogue(person, proposal)
    assert not Theme.objects.exists()


def test_bad_rows_are_reported_and_files_can_be_imported_separately(owner):
    apply_catalogue(
        owner,
        propose_catalogue(
            owner,
            {"Export_Themes.csv": [{"theme_id": "KM", "theme_name": "Know Myself"}]},
            "add",
        ),
    )
    proposal = propose_catalogue(
        owner,
        {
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
        },
        "add",
    )
    assert proposal.counts() == {"new": 1, "changed": 0, "skipped": 0, "problems": 3}
    apply_catalogue(owner, proposal)
    assert Item.objects.filter(pk="UMA_1").exists()


def test_theme_and_item_ids_cannot_overlap(owner):
    files = {
        "Export_Themes.csv": [{"theme_id": "KM", "theme_name": "Know Myself"}],
        "Export_UMA_Catalog.csv": [
            {"uma_id": "KM", "name": "Duplicate", "theme_id": "KM", "minutes": "30"}
        ],
    }
    proposal = propose_catalogue(owner, files, "add")
    assert proposal.counts() == {"new": 1, "changed": 0, "skipped": 0, "problems": 1}
    apply_catalogue(owner, proposal)
    assert (
        propose_catalogue(
            owner, {"Export_UMA_Catalog.csv": files["Export_UMA_Catalog.csv"]}, "add"
        ).counts()["problems"]
        == 1
    )
