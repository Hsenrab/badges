from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from badges.members_import import apply_members_import
from badges.models import Event, Member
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


def sign_in(client, email):
    session = client.session
    session["person_email"] = email
    session.save()


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_member_list_links_to_progress_for_both_roles(client, samples, role):
    sign_in(client, f"{role}@example.invalid")
    response = client.get(reverse("badges_members"))
    assert response.status_code == 200
    assert b'href="/members/CC_00000003/"' in response.content
    assert client.get("/members/CC_00000003/").status_code == 200


def test_progress_page_shows_themes_badges_and_outstanding(client, samples):
    sign_in(client, "viewer@example.invalid")
    response = client.get("/members/CC_00000003/")
    report = response.context["report"]
    assert [theme.progress.theme.code for theme in report.themes] == [
        "KM",
        "HA",
        "BW",
        "EM",
        "SF",
        "TA",
    ]
    content = response.content.decode()
    assert "Completions" in content
    assert "Withdraw" not in content
    assert "280/240" in content
    assert "3/4 (in progress)" in content
    assert "3/3 (complete)" in content
    assert "Theme not complete" in content
    assert "finish my Skills Builder" in content
    assert "1 more part, choose from: Tailor Made, Team Effort" in content
    assert "Bronze:" in content and "2 more themes" in content
    assert "Gold Award Challenge still to do" in content

    content = client.get("/members/KK_00000010/").content.decode()
    assert "5/4 (complete)" in content
    content = client.get("/members/EE_00000005/").content.decode()
    assert "Theme Completed!" in content
    assert "Award achieved!" in content


def test_silver_progress_page_shows_award_and_uncapped_minutes(client, samples):
    sign_in(client, "viewer@example.invalid")
    response = client.get("/members/FF_00000006/")
    assert response.status_code == 200
    content = response.content.decode()
    assert "Silver: Award achieved!" in " ".join(content.split())
    express_myself = content.split("<h2>Express Myself</h2>")[1].split("</section>")[0]
    assert "445/240" in express_myself


def test_left_member_is_hidden_from_list_but_progress_remains_accessible(
    client, samples
):
    member = Member.objects.get(pk="CC_00000003")
    member.left = True
    member.save()
    sign_in(client, "viewer@example.invalid")
    response = client.get(reverse("badges_members"))
    assert response.status_code == 200
    assert b"CC_00000003" not in response.content
    assert b"FF_00000006" in response.content
    response = client.get("/members/CC_00000003/")
    assert response.status_code == 200
    assert b"CC_00000003 progress" in response.content


def test_gold_award_challenge_and_fixed_query_count(
    client, samples, django_assert_num_queries
):
    sign_in(client, "owner@example.invalid")
    with django_assert_num_queries(9):
        client.get("/members/CC_00000003/")
    with django_assert_num_queries(9, exact=False):
        response = client.get("/members/GG_00000007/")
    assert b"0 more themes; Gold Award Challenge still to do" in response.content
    Event.objects.create(
        member=Member.objects.get(pk="GG_00000007"),
        item_id="GAC",
        type_id="COMPLETED",
        date="2026-12-01",
    )
    with django_assert_num_queries(9, exact=False):
        response = client.get("/members/GG_00000007/")
    assert b"Gold Award Challenge still to do" not in response.content
    assert response.content.count(b"Award achieved!") == 3


def test_completion_history_is_newest_first_and_view_only(client, samples):
    Event.objects.create(
        member_id="CC_00000003",
        item_id="UMA_HA_BLACK_HOLE_BREAKOUT",
        type_id="COMPLETED",
        date=date(2099, 1, 1),
    )
    Event.objects.create(
        member_id="CC_00000003",
        item_id="GAC",
        type_id="COMPLETED",
        date=date(2099, 1, 2),
    )
    withdrawn = Event.objects.create(
        member_id="CC_00000003",
        item_id="GAC",
        type_id="COMPLETED",
        date=date(2099, 1, 3),
    )
    Event.objects.create(
        member_id=withdrawn.member_id,
        item_id=withdrawn.item_id,
        type_id="WITHDRAWN",
        date=date(2099, 1, 4),
        withdraws=withdrawn,
    )
    sign_in(client, "viewer@example.invalid")
    response = client.get("/members/CC_00000003/")
    completions = response.context["completions"]
    assert [completion.date for completion in completions[:2]] == [
        date(2099, 1, 2),
        date(2099, 1, 1),
    ]
    content = response.content.decode()
    assert content.index("2099-01-02") < content.index("2099-01-01")
    assert "2099-01-03" not in content
    assert "2099-01-04" not in content
    assert "Gold Award Challenge" in content
    assert "Withdraw" not in content


def test_owner_confirms_withdrawal_and_progress_no_longer_counts_it(client, samples):
    original = Event.objects.get(
        member_id="DD_00000004", item_id="UMA_HA_BLACK_HOLE_BREAKOUT"
    )
    sign_in(client, "viewer@example.invalid")
    assert (
        client.post(
            "/members/DD_00000004/withdraw/", {"event_id": original.pk}
        ).status_code
        == 403
    )
    sign_in(client, "owner@example.invalid")
    before = client.get("/members/DD_00000004/")
    assert b"Withdraw" in before.content
    ha_before = next(
        theme.progress.uma_minutes
        for theme in before.context["report"].themes
        if theme.progress.theme.pk == "HA"
    )
    assert ha_before == 130
    event_count = Event.objects.count()

    start = client.post("/members/DD_00000004/withdraw/", {"event_id": original.pk})
    assert start.status_code == 302
    confirm_url = start.url
    confirmation = client.get(confirm_url)
    assert confirmation.status_code == 200
    assert b"Withdraw completion?" in confirmation.content
    assert b"Save" in confirmation.content and b"Cancel" in confirmation.content
    assert Event.objects.count() == event_count

    saved = client.post(confirm_url, {"save": "1"})
    assert saved.status_code == 302
    assert saved.url == "/members/DD_00000004/"
    withdrawal = Event.objects.get(withdraws=original)
    assert withdrawal.type_id == "WITHDRAWN"
    assert withdrawal.member_id == original.member_id
    assert withdrawal.item_id == original.item_id
    assert Event.objects.filter(pk=original.pk, type_id="COMPLETED").exists()
    assert Event.objects.count() == event_count + 1
    assert not original.member.counting_completions().filter(pk=original.pk).exists()

    after = client.get(saved.url)
    assert original.pk not in [
        completion.pk for completion in after.context["completions"]
    ]
    assert b"Withdrawn" not in after.content
    assert f'name="event_id" value="{original.pk}"'.encode() not in after.content
    ha_after = next(
        theme.progress.uma_minutes
        for theme in after.context["report"].themes
        if theme.progress.theme.pk == "HA"
    )
    assert ha_after == ha_before - original.item.minutes


def test_unknown_member_and_inactive_person(client, samples):
    sign_in(client, "viewer@example.invalid")
    assert client.get("/members/ZZ_00000000/").status_code == 404
    person = Person.objects.get(email="viewer@example.invalid")
    person.active = False
    person.save()
    assert client.get("/members/CC_00000003/").status_code == 403
    assert client.get("/members/ZZ_00000000/").status_code == 403
