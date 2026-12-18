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
    with django_assert_num_queries(8):
        client.get("/members/CC_00000003/")
    with django_assert_num_queries(8, exact=False):
        response = client.get("/members/GG_00000007/")
    assert b"0 more themes; Gold Award Challenge still to do" in response.content
    Event.objects.create(
        member=Member.objects.get(pk="GG_00000007"),
        item_id="GAC",
        type_id="COMPLETED",
        date="2026-12-01",
    )
    with django_assert_num_queries(8, exact=False):
        response = client.get("/members/GG_00000007/")
    assert b"Gold Award Challenge still to do" not in response.content
    assert response.content.count(b"Award achieved!") == 3


def test_unknown_member_and_inactive_person(client, samples):
    sign_in(client, "viewer@example.invalid")
    assert client.get("/members/ZZ_00000000/").status_code == 404
    person = Person.objects.get(email="viewer@example.invalid")
    person.active = False
    person.save()
    assert client.get("/members/CC_00000003/").status_code == 403
    assert client.get("/members/ZZ_00000000/").status_code == 403
