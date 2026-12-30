from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections

from badges.members import StaleConfirmation
from badges.models import Event, EventQuerySet, EventType, Item, Member, Theme
from badges.presented import mark_presented, owed_badges, propose_presented
from shared.access.models import Person
from shared.actions import NotAllowed
from shared.import_export import Proposal

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]
DAY = date(2026, 12, 1)


@pytest.fixture
def setup_badges():
    owner = Person.objects.get(email="owner@example.invalid")
    theme = Theme.objects.create(code="AA", name="Theme")
    skills = Item.objects.create(
        id="SB1", name="Skills", kind_id="SB", theme=theme, stage=1, parts_needed=1
    )
    interest = Item.objects.create(
        id="IB1", name="Interest", kind_id="IB", theme=theme, parts_needed=1
    )
    skill_part = Item.objects.create(id="SP1", kind_id="SBP", parent=skills)
    interest_part = Item.objects.create(id="IP1", kind_id="IBP", parent=interest)
    first = Member.objects.create(id="AA_00000001")
    second = Member.objects.create(id="BB_00000002")
    left = Member.objects.create(id="CC_00000003", left=True)
    for member in (first, second, left):
        for item in (skill_part, interest_part):
            Event.objects.create(
                member=member, item=item, type_id="COMPLETED", date=DAY
            )
    return owner, skills, interest, skill_part, interest_part, first, second, left


def selection(groups):
    return {
        "date": "2026-12-02",
        "pairs": [
            {
                "member": member.pk,
                "badge": group.badge.pk,
                "snapshot": member.presentation_snapshot,
            }
            for group in groups
            for member in group.members
        ],
    }


def test_owed_grouped_in_catalogue_order_for_current_members(setup_badges):
    owner, skills, interest, _, _, first, second, _ = setup_badges
    groups = owed_badges(owner)
    assert [group.badge.pk for group in groups] == [skills.pk, interest.pk]
    assert [[member.pk for member in group.members] for group in groups] == [
        [first.pk, second.pk],
        [first.pk, second.pk],
    ]


def test_presentations_count_until_withdrawn_and_not_affected_by_duplicates(
    setup_badges,
):
    owner, skills, _, skill_part, _, first, _, _ = setup_badges
    completion = Event.objects.filter(member=first, item=skill_part).get()
    Event.objects.create(member=first, item=skill_part, type_id="COMPLETED", date=DAY)
    Event.objects.create(
        member=first,
        item=skill_part,
        type_id="WITHDRAWN",
        date=DAY,
        withdraws=completion,
    )
    presented = Event.objects.create(
        member=first, item=skills, type_id="PRESENTED", date=DAY
    )
    groups = owed_badges(owner)
    assert first.pk not in [member.pk for member in groups[0].members]
    Event.objects.create(
        member=first, item=skills, type_id="WITHDRAWN", date=DAY, withdraws=presented
    )
    assert first.pk in [member.pk for member in owed_badges(owner)[0].members]


@pytest.mark.parametrize("kind", ["TA", "AW"])
def test_awards_can_be_presented(setup_badges, kind):
    _, _, _, _, _, member, _, _ = setup_badges
    award = Item.objects.create(id=f"{kind}_TEST", name="Award", kind_id=kind)
    event = Event.objects.create(
        member=member, item=award, type_id="PRESENTED", date=DAY
    )
    assert event.item_id == award.pk


def test_propose_and_record_all_pairs_with_audit_and_no_duplicates(setup_badges):
    owner, _, _, _, _, _, _, _ = setup_badges
    inputs = selection(owed_badges(owner))
    proposal = propose_presented(owner, inputs)
    assert isinstance(proposal, Proposal)
    assert len(proposal.new) == 4
    assert not Event.objects.filter(type_id="PRESENTED").exists()
    events = mark_presented(owner, inputs)
    assert len(events) == 4
    assert all(
        event.date == date(2026, 12, 2)
        and event.created_by == owner
        and event.changed_by == owner
        for event in events
    )
    assert owed_badges(owner) == []
    with pytest.raises(StaleConfirmation):
        mark_presented(owner, inputs)
    assert Event.objects.filter(type_id="PRESENTED").count() == 4


@pytest.mark.parametrize(
    "change", ["left", "presented", "withdrawn", "completion", "catalogue"]
)
def test_changed_selection_is_stale_and_saves_nothing(setup_badges, change):
    owner, skills, _, skill_part, _, first, _, _ = setup_badges
    inputs = selection(owed_badges(owner))
    if change == "left":
        Member.objects.filter(pk=first.pk).update(left=True)
    elif change == "presented":
        Event.objects.create(member=first, item=skills, type_id="PRESENTED", date=DAY)
    elif change == "withdrawn":
        completion = Event.objects.get(member=first, item=skill_part)
        Event.objects.create(
            member=first,
            item=skill_part,
            type_id="WITHDRAWN",
            date=DAY,
            withdraws=completion,
        )
    elif change == "completion":
        Event.objects.create(
            member=first, item=skill_part, type_id="COMPLETED", date=DAY
        )
    else:
        Item.objects.filter(pk=skills.pk).update(name="Renamed")
    before = Event.objects.filter(type_id="PRESENTED").count()
    with pytest.raises(StaleConfirmation):
        propose_presented(owner, inputs)
    with pytest.raises(StaleConfirmation):
        mark_presented(owner, inputs)
    assert Event.objects.filter(type_id="PRESENTED").count() == before


@pytest.mark.parametrize("invalid", ["empty", "duplicate", "date", "malformed"])
def test_invalid_input_rejected(setup_badges, invalid):
    owner, *_ = setup_badges
    inputs = selection(owed_badges(owner))
    if invalid == "empty":
        inputs["pairs"] = []
    elif invalid == "duplicate":
        inputs["pairs"].append(inputs["pairs"][0])
    elif invalid == "date":
        inputs["date"] = "2026-02-30"
    else:
        inputs["pairs"] = [None]
    with pytest.raises(ValueError):
        mark_presented(owner, inputs)
    assert not Event.objects.filter(type_id="PRESENTED").exists()


def test_bulk_failure_rolls_back_the_whole_selection(setup_badges, monkeypatch):
    owner, *_ = setup_badges
    inputs = selection(owed_badges(owner))
    bulk_create = EventQuerySet.bulk_create

    def fail_after_one(queryset, objects, *args, **kwargs):
        bulk_create(queryset, objects[:1], *args, **kwargs)
        raise RuntimeError("failed")

    monkeypatch.setattr(EventQuerySet, "bulk_create", fail_after_one)
    with pytest.raises(RuntimeError, match="failed"):
        mark_presented(owner, inputs)
    assert not Event.objects.filter(type_id="PRESENTED").exists()


def test_actions_are_owner_only(setup_badges):
    owner, *_ = setup_badges
    inputs = selection(owed_badges(owner))
    viewer = Person.objects.get(email="viewer@example.invalid")
    for action, args in (
        (owed_badges, ()),
        (propose_presented, (inputs,)),
        (mark_presented, (inputs,)),
    ):
        with pytest.raises(NotAllowed):
            action(viewer, *args)


@pytest.mark.parametrize("method", ["save", "clean", "bulk"])
@pytest.mark.parametrize("kind", ["GAC", "SBP", "IBP", "UMA"])
def test_presented_rejects_non_badges(setup_badges, method, kind):
    _, _, _, _, _, first, _, _ = setup_badges
    item = Item.objects.create(id=f"BAD_{kind}", kind_id=kind)
    event = Event(member=first, item=item, type_id="PRESENTED", date=DAY)
    with pytest.raises(ValidationError, match="presentation must target"):
        if method == "save":
            event.save()
        elif method == "clean":
            event.clean()
        else:
            Event.objects.bulk_create([event])


def test_presented_event_type_seeded(setup_badges):
    assert EventType.objects.get(pk="PRESENTED").name == "Presented"


@pytest.mark.django_db(transaction=True)
def test_concurrent_confirmations_record_only_once(setup_badges):
    owner, *_ = setup_badges
    inputs = selection(owed_badges(owner))
    barrier = Barrier(2)

    def confirm():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            try:
                mark_presented(owner, inputs)
                return "saved"
            except StaleConfirmation:
                return "stale"
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: confirm(), range(2)))
    assert sorted(results) == ["saved", "stale"]
    assert Event.objects.filter(type_id="PRESENTED").count() == len(inputs["pairs"])
