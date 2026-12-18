from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from badges.members_import import apply_members_import
from badges.models import Event, Item, Kind, Member, Rule
from badges.progress import member_progress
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


def calculate_progress(person):
    return {
        result.member.pk: result
        for result in member_progress(person, Member.objects.order_by("id"))
    }


def test_sample_progress_for_all_members(samples, django_assert_num_queries):
    viewer = Person.objects.get(email="viewer@example.invalid")
    with django_assert_num_queries(4):
        progress = calculate_progress(viewer)

    assert len(progress) == 10
    expected_minutes = {
        "AA_00000001": (0, 0, 0, 0, 0, 0),
        "BB_00000002": (280, 0, 0, 0, 0, 0),
        "CC_00000003": (280, 0, 0, 0, 0, 0),
        "DD_00000004": (0, 130, 0, 0, 0, 0),
        "EE_00000005": (280, 0, 245, 0, 0, 0),
        "FF_00000006": (280, 250, 245, 445, 0, 0),
        "GG_00000007": (280, 250, 245, 260, 295, 255),
        "HH_00000008": (145, 95, 105, 90, 125, 90),
        "JJ_00000009": (0, 0, 0, 0, 0, 0),
        "KK_00000010": (0, 0, 0, 0, 0, 60),
    }
    assert {
        member: tuple(theme.uma_minutes for theme in result.themes)
        for member, result in progress.items()
    } == expected_minutes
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
    assert (cc.skills_builders[0].done, cc.skills_builders[0].needed) == (3, 4)
    assert not cc.skills_builders[0].complete
    assert cc.interest_badges[0].done == 3
    assert cc.interest_badges[0].complete
    assert not cc.complete
    kk = themes_for(progress, "KK_00000010")["TA"].skills_builders[0]
    assert (kk.done, kk.needed, kk.complete) == (5, 4, True)
    assert [
        entry.theme.code for entry in progress["BB_00000002"].themes if entry.complete
    ] == ["KM"]


def test_sample_awards_and_outstanding_requirements(samples):
    progress = calculate_progress(samples)
    expected = {
        "AA_00000001": (0, (False, 2), (False, 4), (False, 6, True)),
        "EE_00000005": (2, (True, 0), (False, 2), (False, 4, True)),
        "FF_00000006": (4, (True, 0), (True, 0), (False, 2, True)),
        "GG_00000007": (6, (True, 0), (True, 0), (False, 0, True)),
    }
    for member, (count, bronze, silver, gold) in expected.items():
        result = progress[member]
        assert result.completed_themes == count
        assert count == sum(theme.complete for theme in result.themes)
        assert (
            result.awards["BRONZE"].achieved,
            result.awards["BRONZE"].themes_needed,
        ) == bronze
        assert (
            result.awards["SILVER"].achieved,
            result.awards["SILVER"].themes_needed,
        ) == silver
        award = result.awards["GOLD"]
        assert (
            award.achieved,
            award.themes_needed,
            award.gold_challenge_needed,
        ) == gold


def test_gold_challenge_completion_and_withdrawal(samples):
    member = Member.objects.get(pk="GG_00000007")
    challenge = Item.objects.get(pk="GAC")
    completion = Event.objects.create(
        member=member, item=challenge, type_id="COMPLETED", date=date(2026, 12, 1)
    )
    duplicate = Event.objects.create(
        member=member, item=challenge, type_id="COMPLETED", date=date(2026, 12, 1)
    )
    Event.objects.create(
        member_id="EE_00000005",
        item=challenge,
        type_id="COMPLETED",
        date=date(2026, 12, 1),
    )
    award = calculate_progress(samples)["EE_00000005"].awards["GOLD"]
    assert not award.achieved and award.themes_needed == 4
    assert not award.gold_challenge_needed
    award = calculate_progress(samples)[member.pk].awards["GOLD"]
    assert (award.achieved, award.themes_needed, award.gold_challenge_needed) == (
        True,
        0,
        False,
    )
    Event.objects.create(
        member=member,
        item=challenge,
        type_id="WITHDRAWN",
        date=date(2026, 12, 2),
        withdraws=completion,
    )
    assert calculate_progress(samples)[member.pk].awards["GOLD"].achieved
    Event.objects.create(
        member=member,
        item=challenge,
        type_id="WITHDRAWN",
        date=date(2026, 12, 3),
        withdraws=duplicate,
    )
    award = calculate_progress(samples)[member.pk].awards["GOLD"]
    assert not award.achieved
    assert award.gold_challenge_needed


def test_award_thresholds_are_read_from_catalogue(samples):
    for code, value in (("BRONZE_THEMES", 3), ("SILVER_THEMES", 5), ("GOLD_THEMES", 4)):
        Rule.objects.filter(pk=code).update(value=value)
    Event.objects.create(
        member_id="FF_00000006",
        item_id="GAC",
        type_id="COMPLETED",
        date=date(2026, 12, 1),
    )
    progress = calculate_progress(samples)
    bronze = progress["EE_00000005"].awards["BRONZE"]
    silver = progress["FF_00000006"].awards["SILVER"]
    gold = progress["FF_00000006"].awards["GOLD"]
    assert not bronze.achieved and bronze.themes_needed == 1
    assert not silver.achieved and silver.themes_needed == 1
    assert gold.achieved and gold.themes_needed == 0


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
    assert themes_for(progress, "CC_00000003")["KM"].skills_builders[0].done == 3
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
    assert themes_for(progress, "CC_00000003")["KM"].skills_builders[0].done == 3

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
    assert themes_for(progress, "CC_00000003")["KM"].skills_builders[0].done == 2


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
    assert km.uma_needed == 10000
    assert not km.complete
    ff = calculate_progress(samples)["FF_00000006"]
    assert ff.completed_themes == 0
    assert ff.awards["BRONZE"].themes_needed == 2
    rule.value = 1
    rule.save()
    assert themes_for(calculate_progress(samples), "CC_00000003")["KM"].complete


def test_missing_badge_threshold_uses_kind_default_or_is_omitted(samples):
    badge = Item.objects.get(pk="SB_KM_NETWORK_3")
    badge.parts_needed = None
    badge.save()
    result = themes_for(calculate_progress(samples), "CC_00000003")["KM"]
    assert result.skills_builders[0].needed == 4
    kind = Kind.objects.get(pk="SB")
    kind.default_parts_needed = None
    kind.save()
    result = themes_for(calculate_progress(samples), "CC_00000003")["KM"]
    assert result.skills_builders == []


def test_members_return_in_requested_order(samples):
    members = list(Member.objects.filter(pk__in=["AA_00000001", "BB_00000002"]))
    members.sort(key=lambda member: member.pk, reverse=True)
    assert [result.member for result in member_progress(samples, members)] == members


def test_inactive_person_cannot_read_progress(samples):
    samples.active = False
    with pytest.raises(NotAllowed):
        calculate_progress(samples)
