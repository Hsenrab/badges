import pytest

from badges.models import Item, Kind, Rule

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]


def test_catalogue_kinds_can_be_saved():
    expected_kinds = {"UMA", "SB", "SBP", "IB", "IBP", "GAC", "TA", "AW"}
    assert set(Kind.objects.values_list("code", flat=True)) == expected_kinds

    for kind in Kind.objects.all():
        Item.objects.create(id=f"TEST_{kind.code}", kind=kind)

    assert Item.objects.filter(id__startswith="TEST_").count() == len(expected_kinds)


def test_catalogue_rules_and_gold_award_challenge_are_seeded():
    assert dict(Rule.objects.values_list("code", "value")) == {
        "UMA_MINUTES_PER_THEME": 240,
        "BRONZE_THEMES": 2,
        "SILVER_THEMES": 4,
        "GOLD_THEMES": 6,
    }

    challenge = Item.objects.get(id="GAC")
    assert challenge.name == "Gold Award Challenge"
    assert challenge.kind_id == "GAC"
    assert challenge.theme is None


@pytest.mark.parametrize(("kind_code", "sort_order"), [("SBP", 1), ("IBP", 2)])
def test_unnamed_parts_use_their_sort_order(kind_code, sort_order):
    part = Item(
        kind=Kind.objects.get(code=kind_code),
        name="",
        sort_order=sort_order,
    )

    assert str(part) == f"Part {sort_order}"
