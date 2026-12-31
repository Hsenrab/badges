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
    with django_assert_num_queries(5):
        progress = calculate_progress(viewer)

    assert len(progress) == 11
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
        "LL_00000011": (0, 245, 120, 0, 0, 60),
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
        assert [
            (award.name, award.achieved, award.themes_needed, award.challenge_needed)
            for award in result.awards
        ] == [
            ("Bronze", *bronze, False),
            ("Silver", *silver, False),
            ("Gold", *gold),
        ]


def test_summary_measures_and_closest_started_badge(samples):
    member = Member.objects.get(pk="DD_00000004")
    Event.objects.create(
        member=member,
        item_id="IBP_HA_DAY_TRIPPER_01",
        type_id="COMPLETED",
        date=date(2026, 12, 1),
    )
    progress = {
        result.member.pk: result
        for result in member_progress(
            samples,
            [
                Member.objects.get(pk="AA_00000001"),
                member,
                Member.objects.get(pk="BB_00000002"),
            ],
        )
    }

    untouched = themes_for(progress, "AA_00000001")["KM"]
    assert (untouched.interest_measure.done, untouched.interest_measure.needed) == (
        0,
        3,
    )
    assert (untouched.skills_measure.done, untouched.skills_measure.needed) == (0, 4)
    assert (untouched.uma_measure.done, untouched.uma_measure.needed) == (0, 240)
    assert (
        untouched.interest_measure.fill,
        untouched.skills_measure.fill,
        untouched.uma_measure.fill,
    ) == (0, 0, 0)

    part_done = themes_for(progress, "DD_00000004")["HA"]
    assert [badge.item.pk for badge in part_done.interest_badges] == [
        "IB_HA_BACKWOODS_COOKING",
        "IB_HA_DAY_TRIPPER",
    ]
    assert part_done.interest_measure.counts == "2\u2009/\u20093"
    assert (
        part_done.interest_measure.fill,
        part_done.skills_measure.fill,
        part_done.uma_measure.fill,
    ) == (66, 100, 54)

    complete = themes_for(progress, "BB_00000002")["KM"]
    assert complete.complete
    assert (
        complete.interest_measure.fill,
        complete.skills_measure.fill,
        complete.uma_measure.fill,
    ) == (100, 100, 100)
    assert complete.screen_reader_summary == (
        "Know Myself: 3 of 3 Interest Badge parts, "
        "4 of 4 Skills Builder parts, 280 of 240 UMA minutes"
    )


def test_progress_award_summaries(samples):
    Rule.objects.filter(pk="BRONZE_THEMES").update(value=1)
    progress = {
        result.member.pk: result
        for result in member_progress(
            samples,
            [
                Member.objects.get(pk="AA_00000001"),
                Member.objects.get(pk="FF_00000006"),
                Member.objects.get(pk="GG_00000007"),
            ],
        )
    }
    bronze = progress["AA_00000001"]
    assert bronze.award_summary == "Next award: Bronze · 1 more theme"
    assert ";" not in bronze.award_summary

    gold = progress["FF_00000006"]
    assert (
        gold.award_summary
        == "Next award: Gold · 2 more themes and Gold Award Challenge"
    )
    assert "Bronze ✓ · Silver ✓ · Next: Gold" in gold.wide_award_summary
    assert ";" not in gold.award_summary

    challenge = progress["GG_00000007"]
    assert challenge.award_summary == "Next award: Gold · Gold Award Challenge"
    assert ";" not in challenge.award_summary

    Event.objects.create(
        member=Member.objects.get(pk="GG_00000007"),
        item_id="GAC",
        type_id="COMPLETED",
        date=date(2026, 12, 1),
    )
    achieved = member_progress(samples, [Member.objects.get(pk="GG_00000007")])[0]
    assert achieved.award_summary == "All awards completed"
    assert ";" not in achieved.award_summary


def test_gold_challenge_completion_and_withdrawal(samples):
    member = Member.objects.get(pk="GG_00000007")
    challenge = Item.objects.get(pk="GAC")
    challenge.parent = Item.objects.create(id="AW_GOLD", name="Gold", kind_id="AW")
    challenge.save()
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
    award = calculate_progress(samples)["EE_00000005"].awards[2]
    assert not award.achieved and award.themes_needed == 4
    assert not award.challenge_needed
    award = calculate_progress(samples)[member.pk].awards[2]
    assert (award.achieved, award.themes_needed, award.challenge_needed) == (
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
    assert calculate_progress(samples)[member.pk].awards[2].achieved
    Event.objects.create(
        member=member,
        item=challenge,
        type_id="WITHDRAWN",
        date=date(2026, 12, 3),
        withdraws=duplicate,
    )
    award = calculate_progress(samples)[member.pk].awards[2]
    assert not award.achieved
    assert award.challenge_needed
    assert award.challenge_date is None
    assert award.achieved_date is None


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
    bronze = progress["EE_00000005"].awards[0]
    silver = progress["FF_00000006"].awards[1]
    gold = progress["FF_00000006"].awards[2]
    assert not bronze.achieved and bronze.themes_needed == 1
    assert not silver.achieved and silver.themes_needed == 1
    assert gold.achieved and gold.themes_needed == 0
    assert [bronze.themes_required, silver.themes_required, gold.themes_required] == [
        3,
        5,
        4,
    ]
    assert gold.achieved_date == date(2026, 12, 1)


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


def test_achieved_dates_use_earliest_counting_parts_and_required_threshold(samples):
    member = Member.objects.get(pk="AA_00000001")
    interest_parts = Item.objects.filter(parent_id="IB_EM_ARTIST").order_by("id")
    skills_parts = Item.objects.filter(parent_id="SB_KM_NETWORK_3").order_by("id")
    for parts in (interest_parts, skills_parts):
        for day, part in enumerate(parts, start=1):
            Event.objects.create(
                member=member, item=part, type_id="COMPLETED", date=date(2026, 10, day)
            )
    first = Event.objects.get(member=member, item=interest_parts[0])
    Event.objects.create(
        member=member, item=first.item, type_id="COMPLETED", date=date(2026, 10, 4)
    )
    Event.objects.create(
        member=member,
        item=first.item,
        type_id="WITHDRAWN",
        date=date(2026, 10, 5),
        withdraws=first,
    )

    progress = themes_for(calculate_progress(samples), member.pk)
    assert progress["EM"].interest_badges[0].achieved_date == date(2026, 10, 4)
    assert progress["KM"].skills_builders[0].achieved_date == date(2026, 10, 4)


@pytest.fixture
def dated_themes(samples):
    member = Member.objects.get(pk="AA_00000001")
    theme_codes = [
        theme.theme.pk for theme in member_progress(samples, [member])[0].themes
    ][::-1]
    source = Event.objects.filter(
        member_id="GG_00000007", type_id="COMPLETED"
    ).select_related("item", "item__parent")
    events = []
    for event in source:
        item = event.item
        theme_id = item.theme_id if item.kind_id == "UMA" else item.parent.theme_id
        day = (
            3 * theme_codes.index(theme_id)
            + {
                "UMA": 1,
                "SBP": 2,
                "IBP": 3,
            }[item.kind_id]
        )
        events.append(
            Event(
                member=member,
                item=item,
                type_id="COMPLETED",
                date=date(2026, 1, day),
            )
        )
    Event.objects.bulk_create(events)
    return member, theme_codes, events


def test_theme_and_award_dates_use_counted_thresholds(samples, dated_themes):
    member, theme_codes, _ = dated_themes
    result = member_progress(samples, [member])[0]
    themes = {theme.theme.pk: theme for theme in result.themes}
    assert [themes[code].achieved_date for code in theme_codes] == [
        date(2026, 1, day) for day in (3, 6, 9, 12, 15, 18)
    ]
    bronze, silver, gold = result.awards
    assert (bronze.themes_required, bronze.achieved_date) == (2, date(2026, 1, 6))
    assert (silver.themes_required, silver.achieved_date) == (4, date(2026, 1, 12))
    assert (gold.themes_required, gold.achieved_date, gold.challenge_date) == (
        6,
        None,
        None,
    )
    assert not gold.achieved and gold.challenge_needed


@pytest.mark.parametrize(
    ("challenge_date", "expected"),
    [(date(2026, 1, 1), date(2026, 1, 18)), (date(2026, 1, 25), date(2026, 1, 25))],
)
def test_gold_date_is_later_of_challenge_and_theme_threshold(
    samples, dated_themes, challenge_date, expected
):
    member, _, _ = dated_themes
    Event.objects.create(
        member=member, item_id="GAC", type_id="COMPLETED", date=challenge_date
    )
    gold = member_progress(samples, [member])[0].awards[2]
    assert gold.achieved
    assert (gold.achieved_date, gold.challenge_date) == (expected, challenge_date)


def test_withdrawal_moves_theme_and_award_dates(samples, dated_themes):
    member, theme_codes, events = dated_themes
    original_events = [
        event
        for event in events
        if event.date in (date(2026, 1, 4), date(2026, 1, 5), date(2026, 1, 6))
    ]
    for event in original_events:
        Event.objects.create(
            member=member, item=event.item, type_id="COMPLETED", date=date(2026, 2, 1)
        )
    challenge = Event.objects.create(
        member=member, item_id="GAC", type_id="COMPLETED", date=date(2026, 1, 20)
    )
    Event.objects.create(
        member=member, item_id="GAC", type_id="COMPLETED", date=date(2026, 2, 2)
    )
    before = member_progress(samples, [member])[0]
    assert before.awards[0].achieved_date == date(2026, 1, 6)
    assert before.awards[2].achieved_date == date(2026, 1, 20)

    for event in [*original_events, challenge]:
        Event.objects.create(
            member=member,
            item=event.item,
            type_id="WITHDRAWN",
            date=date(2026, 2, 3),
            withdraws=event,
        )
    after = member_progress(samples, [member])[0]
    themes = {theme.theme.pk: theme for theme in after.themes}
    assert themes[theme_codes[1]].achieved_date == date(2026, 2, 1)
    assert [award.achieved_date for award in after.awards] == [
        date(2026, 1, 9),
        date(2026, 1, 15),
        date(2026, 2, 2),
    ]
    assert after.awards[2].challenge_date == date(2026, 2, 2)

    for event in events:
        if event.date == date(2026, 1, 3):
            Event.objects.create(
                member=member,
                item=event.item,
                type_id="WITHDRAWN",
                date=date(2026, 2, 4),
                withdraws=event,
            )
    after = member_progress(samples, [member])[0]
    themes = {theme.theme.pk: theme for theme in after.themes}
    assert not themes[theme_codes[0]].complete
    assert themes[theme_codes[0]].achieved_date is None
    assert not after.awards[2].achieved
    assert after.awards[2].achieved_date is None


@pytest.mark.parametrize("last_kind", ["UMA", "SBP", "IBP"])
def test_theme_date_tracks_whichever_requirement_finishes_last(samples, last_kind):
    member = Member.objects.get(pk="AA_00000001")
    events = Event.objects.filter(
        member_id="GG_00000007", type_id="COMPLETED"
    ).select_related("item", "item__parent")
    for event in events:
        item = event.item
        theme_id = item.theme_id if item.kind_id == "UMA" else item.parent.theme_id
        if theme_id == "KM":
            Event.objects.create(
                member=member,
                item=item,
                type_id="COMPLETED",
                date=date(2026, 1, 2 if item.kind_id == last_kind else 1),
            )
    theme = themes_for(calculate_progress(samples), member.pk)["KM"]
    assert theme.complete and theme.achieved_date == date(2026, 1, 2)


def test_incomplete_theme_and_awards_have_no_achieved_dates(samples):
    member = Member.objects.get(pk="CC_00000003")
    Event.objects.create(
        member=member, item_id="GAC", type_id="COMPLETED", date=date(2026, 1, 1)
    )
    result = member_progress(samples, [member])[0]
    assert all(theme.achieved_date is None for theme in result.themes)
    assert all(award.achieved_date is None for award in result.awards)
    assert result.awards[2].challenge_date == date(2026, 1, 1)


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
    assert ff.awards[0].themes_needed == 2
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
