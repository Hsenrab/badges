from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection
from django.test.utils import CaptureQueriesContext

from badges.members_import import apply_members_import
from badges.models import Event, Item, Member
from badges.progress import member_progress
from badges.recording import record_completions, record_many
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


def test_record_for_three_members_updates_progress(samples):
    item = Item.objects.get(pk="UMA_TA_A_GAME_OF_NO_NOISE")
    members = list(
        Member.objects.filter(
            pk__in=["AA_00000001", "BB_00000002", "HH_00000008"]
        ).order_by("pk")
    )
    before = member_progress(samples, members)
    with CaptureQueriesContext(connection) as queries:
        result = record_completions(samples, item, date(2026, 12, 1), members)
    member_queries = [
        query for query in queries if 'FROM "badges_member"' in query["sql"]
    ]
    assert len(member_queries) == 1
    assert result == {member.pk: None for member in members}
    events = Event.objects.filter(item=item, member__in=members)
    assert events.count() == 3
    assert all(
        event.type_id == "COMPLETED"
        and event.date == date(2026, 12, 1)
        and event.created_by == samples
        and event.changed_by == samples
        and event.created_at is not None
        and event.changed_at is not None
        for event in events
    )
    after = member_progress(samples, members)
    for old, new in zip(before, after, strict=True):
        old_theme = next(
            theme for theme in old.themes if theme.theme.pk == item.theme_id
        )
        new_theme = next(
            theme for theme in new.themes if theme.theme.pk == item.theme_id
        )
        assert new_theme.uma_minutes == old_theme.uma_minutes + item.minutes


def test_record_completions_accepts_any_catalogue_item_and_empty_members(samples):
    item = Item.objects.get(pk="GAC")
    member = Member.objects.get(pk="AA_00000001")
    assert record_completions(samples, item, date(2026, 12, 1), []) == {}
    assert record_completions(samples, item, date(2026, 12, 1), [member]) == {
        member.pk: None
    }
    assert Event.objects.filter(member=member, item=item, type_id="COMPLETED").exists()


@pytest.mark.parametrize("kind", ["TA", "AW"])
def test_recording_rejects_calculated_awards(samples, kind):
    award = Item.objects.create(id=f"{kind}_TEST", name="Award", kind_id=kind)
    member = Member.objects.get(pk="AA_00000001")
    with pytest.raises(ValueError, match="calculated"):
        record_many(samples, [award], date(2026, 12, 1), [member])
    assert not Event.objects.filter(item=award).exists()


def test_duplicate_completion_reports_counting_date_and_still_records(samples):
    item = Item.objects.get(pk="UMA_TA_A_GAME_OF_NO_NOISE")
    member = Member.objects.get(pk="AA_00000001")
    old = Event.objects.create(
        member=member, item=item, type_id="COMPLETED", date=date(2026, 1, 1)
    )
    Event.objects.create(
        member=member,
        item=item,
        type_id="WITHDRAWN",
        date=date(2026, 1, 2),
        withdraws=old,
    )
    assert record_completions(samples, item, date(2026, 2, 1), [member]) == {
        member.pk: None
    }
    assert record_completions(samples, item, date(2026, 3, 1), [member, member]) == {
        member.pk: "already completed on 1 Feb 2026"
    }
    assert member.counting_completions().filter(item=item).count() == 2
    theme = next(
        theme
        for theme in member_progress(samples, [member])[0].themes
        if theme.theme.pk == item.theme_id
    )
    assert theme.uma_minutes == item.minutes


@pytest.mark.parametrize("invalid", ["left", "unknown_member", "unknown_item"])
def test_invalid_batch_saves_nothing(samples, invalid):
    item = Item.objects.get(pk="UMA_TA_A_GAME_OF_NO_NOISE")
    members = list(Member.objects.filter(pk__in=["AA_00000001", "BB_00000002"]))
    if invalid == "left":
        Member.objects.filter(pk=members[1].pk).update(left=True)
        message = "has left"
    elif invalid == "unknown_member":
        members.append(Member(pk="ZZ_00000000"))
        message = "Unknown member"
    else:
        item = Item(pk="UNKNOWN")
        message = "Unknown item"
    count = Event.objects.count()
    with pytest.raises(ValueError, match=message):
        record_completions(samples, item, date(2026, 12, 1), members)
    assert Event.objects.count() == count


def test_database_error_rolls_back_batch(samples):
    item = Item.objects.get(pk="UMA_TA_A_GAME_OF_NO_NOISE")
    members = list(Member.objects.filter(pk__in=["AA_00000001", "BB_00000002"]))
    count = Event.objects.count()
    with pytest.raises(IntegrityError):
        record_completions(samples, item, None, members)
    assert Event.objects.count() == count


def test_record_many_is_atomic_and_reports_each_previous_completion(samples):
    items = list(
        Item.objects.filter(
            pk__in=["UMA_TA_A_GAME_OF_NO_NOISE", "UMA_TA_A_MOMENT_IN_TIME"]
        ).order_by("pk")
    )
    members = list(
        Member.objects.filter(
            pk__in=["AA_00000001", "BB_00000002", "HH_00000008"]
        ).order_by("pk")
    )
    Event.objects.create(
        member=members[1], item=items[0], type_id="COMPLETED", date=date(2026, 12, 1)
    )
    result = record_many(samples, items, date(2026, 12, 2), members)
    assert len(result) == 6
    assert result[(members[1].pk, items[0].pk)] == "already completed on 1 Dec 2026"
    assert sum(note is not None for note in result.values()) == 1
    assert (
        Event.objects.filter(
            item__in=items, member__in=members, date=date(2026, 12, 2)
        ).count()
        == 6
    )


@pytest.mark.parametrize("invalid", ["no_items", "no_members", "unknown", "left"])
def test_record_many_rejects_invalid_batches(samples, invalid):
    items = [Item.objects.filter(kind_id="UMA").first()]
    members = [Member.objects.get(pk="AA_00000001")]
    if invalid == "no_items":
        items = []
        message = "at least one activity"
    elif invalid == "no_members":
        members = []
        message = "at least one member"
    elif invalid == "unknown":
        items.append(Item(pk="UNKNOWN"))
        message = "Unknown item"
    else:
        members.append(Member.objects.get(pk="BB_00000002"))
        Member.objects.filter(pk=members[-1].pk).update(left=True)
        message = "has left"
    count = Event.objects.count()
    with pytest.raises(ValueError, match=message):
        record_many(samples, items, date(2026, 12, 1), members)
    assert Event.objects.count() == count


def test_record_many_query_count_is_independent_of_batch_size(samples):
    items = list(Item.objects.filter(kind_id="UMA").order_by("pk")[:2])
    members = list(Member.objects.order_by("pk")[:3])
    with CaptureQueriesContext(connection) as one:
        record_many(samples, items[:1], date(2026, 12, 1), members[:1])
    with CaptureQueriesContext(connection) as many:
        record_many(samples, items, date(2026, 12, 1), members)
    assert len(one) == len(many)


@pytest.mark.parametrize("who", ["viewer", "inactive_owner", "inactive_viewer"])
def test_record_requires_active_owner(samples, who):
    person = (
        samples
        if who == "inactive_owner"
        else Person.objects.get(email="viewer@example.invalid")
    )
    if who.startswith("inactive"):
        person.active = False
    with pytest.raises(NotAllowed):
        record_completions(person, Item(pk="UNKNOWN"), date(2026, 12, 1), [])
