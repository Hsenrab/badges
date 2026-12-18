from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from badges.members_import import apply_members_import
from badges.models import Event, Item, Rule
from badges.progress import calculate_progress
from shared.access.models import Person
from shared.actions import NotAllowed
from shared.import_export import read_csv_files

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]
SAMPLES = Path(__file__).resolve().parents[2] / "sample-data"


@pytest.fixture
def samples():
    owner = Person.objects.get(email="owner@example.invalid")
    names = (
        "Export_Themes.csv",
        "Export_UMA_Catalog.csv",
        "Export_Skills_Builders.csv",
        "Export_SkillsBuilder_Parts.csv",
        "Export_Interest_Badges.csv",
        "Export_InterestBadge_Parts.csv",
        "Export_Members.csv",
        "Export_Completions.csv",
    )
    files = read_csv_files(
        [SimpleUploadedFile(name, (SAMPLES / name).read_bytes()) for name in names]
    )
    apply_members_import(owner, files, "add")
    return owner


def themes_for(progress, member):
    return {entry.theme.code: entry for entry in progress[member].themes}


def test_sample_progress_for_all_members(samples, django_assert_num_queries):
    viewer = Person.objects.get(email="viewer@example.invalid")
    with django_assert_num_queries(4):
        progress = calculate_progress(viewer)

    assert len(progress) == 10
    assert [entry.theme.code for entry in progress["AA_00000001"].themes] == [
        "KM",
        "HA",
        "BW",
        "EM",
        "SF",
        "TA",
    ]
    assert all(
        entry.uma_minutes == 0
        and not entry.skills_builders
        and not entry.interest_badges
        and not entry.complete
        for entry in progress["AA_00000001"].themes
    )
    assert themes_for(progress, "FF_00000006")["EM"].uma_minutes == 445
    assert themes_for(progress, "DD_00000004")["HA"].uma_minutes == 130
    cc = themes_for(progress, "CC_00000003")["KM"]
    assert (
        cc.skills_builders[0].parts_done,
        cc.skills_builders[0].item.parts_needed,
    ) == (
        3,
        4,
    )
    assert not cc.skills_builders[0].complete
    assert cc.interest_badges[0].parts_done == 3
    assert cc.interest_badges[0].complete
    assert not cc.complete
    kk = themes_for(progress, "KK_00000010")["TA"].skills_builders[0]
    assert (kk.parts_done, kk.item.parts_needed, kk.complete) == (5, 4, True)
    assert [
        entry.theme.code for entry in progress["BB_00000002"].themes if entry.complete
    ] == ["KM"]


def test_duplicate_and_withdrawn_events_match_counting_completions(samples):
    original = Event.objects.get(
        member_id="DD_00000004", item_id="UMA_HA_BLACK_HOLE_BREAKOUT"
    )
    duplicate = Event.objects.create(
        member=original.member,
        item=original.item,
        type_id="COMPLETED",
        date=date(2026, 12, 1),
    )
    part = Event.objects.get(member_id="CC_00000003", item_id="SBP_KM_NETWORK_3_01")
    duplicate_part = Event.objects.create(
        member=part.member, item=part.item, type_id="COMPLETED", date=date(2026, 12, 1)
    )
    progress = calculate_progress(samples)
    assert themes_for(progress, "DD_00000004")["HA"].uma_minutes == 130
    assert themes_for(progress, "CC_00000003")["KM"].skills_builders[0].parts_done == 3
    for event in (original, part):
        Event.objects.create(
            member=event.member,
            item=event.item,
            type_id="WITHDRAWN",
            date=date(2026, 12, 2),
            withdraws=event,
        )
    progress = calculate_progress(samples)
    assert themes_for(progress, "DD_00000004")["HA"].uma_minutes == 130
    assert themes_for(progress, "CC_00000003")["KM"].skills_builders[0].parts_done == 3

    Event.objects.create(
        member=duplicate_part.member,
        item=duplicate_part.item,
        type_id="WITHDRAWN",
        date=date(2026, 12, 3),
        withdraws=duplicate_part,
    )
    Event.objects.create(
        member=duplicate.member,
        item=duplicate.item,
        type_id="WITHDRAWN",
        date=date(2026, 12, 3),
        withdraws=duplicate,
    )
    progress = calculate_progress(samples)
    assert themes_for(progress, "DD_00000004")["HA"].uma_minutes == (
        130 - original.item.minutes
    )
    assert themes_for(progress, "CC_00000003")["KM"].skills_builders[0].parts_done == 2


def test_invalid_withdrawals_do_not_hide_completions(samples):
    original = Event.objects.get(
        member_id="DD_00000004", item_id="UMA_HA_BLACK_HOLE_BREAKOUT"
    )
    other = Event.objects.filter(member_id="CC_00000003").first()
    Event._base_manager.bulk_create(
        [
            Event(
                member=other.member,
                item=original.item,
                type_id="WITHDRAWN",
                date=date(2026, 12, 1),
                withdraws=original,
            ),
            Event(
                member=original.member,
                item=other.item,
                type_id="WITHDRAWN",
                date=date(2026, 12, 1),
                withdraws=original,
            ),
        ]
    )
    assert original in original.member.counting_completions()
    assert (
        themes_for(calculate_progress(samples), "DD_00000004")["HA"].uma_minutes == 130
    )


def test_thresholds_are_read_from_catalogue(samples):
    badge = Item.objects.get(pk="SB_KM_NETWORK_3")
    badge.parts_needed = 3
    badge.save()
    rule = Rule.objects.get(pk="UMA_MINUTES_PER_THEME")
    rule.value = 10000
    rule.save()
    km = themes_for(calculate_progress(samples), "CC_00000003")["KM"]
    assert km.skills_builders[0].complete
    assert not km.complete
    rule.value = 1
    rule.save()
    assert themes_for(calculate_progress(samples), "CC_00000003")["KM"].complete


def test_inactive_person_cannot_read_progress(samples):
    samples.active = False
    with pytest.raises(NotAllowed):
        calculate_progress(samples)
