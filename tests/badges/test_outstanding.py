from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from badges.members_import import apply_members_import
from badges.models import Event, Item, Member, Rule
from badges.outstanding import member_outstanding
from shared.access.models import Person
from shared.actions import NotAllowed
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
    return owner


def calculate(person):
    return {
        result.member.pk: {theme.progress.theme.code: theme for theme in result.themes}
        for result in member_outstanding(person, Member.objects.order_by("id"))
    }


def test_sample_theme_requirements(samples, django_assert_num_queries):
    viewer = Person.objects.get(email="viewer@example.invalid")
    with django_assert_num_queries(5):
        results = calculate(viewer)

    assert len(results) == 10
    assert len(results["AA_00000001"]) == 6
    for theme in results["AA_00000001"].values():
        assert theme.requirements == [
            "earn an Interest Badge",
            "earn a Skills Builder",
            "240 more minutes of UMAs",
        ]
        assert theme.badges == []
    assert results["DD_00000004"]["HA"].requirements == [
        "finish my Interest Badge",
        "110 more minutes of UMAs",
    ]
    assert results["CC_00000003"]["KM"].requirements == ["finish my Skills Builder"]
    assert results["KK_00000010"]["TA"].requirements == [
        "earn an Interest Badge",
        "180 more minutes of UMAs",
    ]
    for member in results.values():
        for theme in member.values():
            if theme.progress.complete:
                assert theme.requirements == ["Theme Completed!"]
            assert all(not badge.badge.complete for badge in theme.badges)
    assert all(
        theme.requirements == ["Theme Completed!"]
        for theme in results["GG_00000007"].values()
    )


def test_remaining_badge_parts_and_choices(samples):
    results = calculate(samples)
    cc = results["CC_00000003"]["KM"].badges
    assert len(cc) == 1
    assert [part.pk for part in cc[0].parts] == [
        "SBP_KM_NETWORK_3_04",
        "SBP_KM_NETWORK_3_05",
    ]
    assert cc[0].message == "1 more part, choose from: Tailor Made, Team Effort"
    for theme in results["JJ_00000009"].values():
        for badge in theme.badges:
            assert badge.badge.done == 1
            assert badge.badge.needed == 3
            assert [str(part) for part in badge.parts] == ["Part 2", "Part 3"]
            assert badge.message == "Part 2, Part 3"
    assert sum(len(theme.badges) for theme in results["JJ_00000009"].values()) == 3
    dd = results["DD_00000004"]["HA"].badges
    assert len(dd) == 1
    assert dd[0].message == "Part 3"


def test_query_count_does_not_grow_with_members(samples, django_assert_num_queries):
    with django_assert_num_queries(5):
        results = member_outstanding(samples, Member.objects.filter(pk="CC_00000003"))
    assert len(results) == 1


def test_withdrawn_and_duplicate_parts(samples):
    original = Event.objects.get(member_id="CC_00000003", item_id="SBP_KM_NETWORK_3_01")
    duplicate = Event.objects.create(
        member=original.member,
        item=original.item,
        type_id="COMPLETED",
        date=date(2026, 12, 1),
    )
    Event.objects.create(
        member=original.member,
        item=original.item,
        type_id="WITHDRAWN",
        date=date(2026, 12, 2),
        withdraws=original,
    )
    assert len(calculate(samples)["CC_00000003"]["KM"].badges[0].parts) == 2
    Event.objects.create(
        member=duplicate.member,
        item=duplicate.item,
        type_id="WITHDRAWN",
        date=date(2026, 12, 3),
        withdraws=duplicate,
    )
    badge = calculate(samples)["CC_00000003"]["KM"].badges[0]
    assert [part.pk for part in badge.parts] == [
        "SBP_KM_NETWORK_3_01",
        "SBP_KM_NETWORK_3_04",
        "SBP_KM_NETWORK_3_05",
    ]
    assert badge.message.startswith("2 more parts, choose from: ")


def test_catalogue_thresholds_and_names(samples):
    Item.objects.filter(pk="IBP_HA_BACKWOODS_COOKING_03").update(name="Cook outdoors")
    Rule.objects.filter(pk="UMA_MINUTES_PER_THEME").update(value=130)
    result = calculate(samples)["DD_00000004"]["HA"]
    assert result.requirements == ["finish my Interest Badge"]
    assert result.badges[0].message == "Cook outdoors"
    Item.objects.filter(pk="IB_HA_BACKWOODS_COOKING").update(parts_needed=2)
    result = calculate(samples)["DD_00000004"]["HA"]
    assert result.requirements == ["Theme Completed!"]
    assert result.badges == []


def test_inactive_person_cannot_read_outstanding(samples, django_assert_num_queries):
    samples.active = False
    with django_assert_num_queries(0), pytest.raises(NotAllowed):
        member_outstanding(samples, Member.objects.all())
