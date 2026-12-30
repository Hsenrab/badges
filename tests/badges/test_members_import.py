from datetime import date
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError

from badges.catalogue_import import apply_catalogue_import
from badges.members_import import (
    COMPLETIONS,
    MEMBERS,
    apply_members_import,
    propose_members_import,
)
from badges.models import Event, Item, Member, Theme
from shared.access.models import Person
from shared.actions import NotAllowed
from shared.import_export import read_csv_files

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]
SAMPLES = Path(__file__).resolve().parents[2] / "sample-data"


@pytest.fixture
def owner():
    return Person.objects.get(email="owner@example.invalid")


def sample_files(names):
    return read_csv_files(
        [SimpleUploadedFile(name, (SAMPLES / name).read_bytes()) for name in names]
    )


CATALOGUE_FILES = (
    "Export_Themes.csv",
    "Export_UMA_Catalog.csv",
    "Export_Skills_Builders.csv",
    "Export_SkillsBuilder_Parts.csv",
    "Export_Interest_Badges.csv",
    "Export_InterestBadge_Parts.csv",
)


def completion(member="AA_00000001", item="GAC", when="2026-01-01"):
    return {"member_id": member, "activity_id": item, "completion_date": when}


def test_calculated_awards_cannot_be_imported_as_completions(owner):
    Theme.objects.create(code="KM", name="Know Myself")
    awards = [
        {"award_id": "TA_KM", "name": "Theme", "theme_id": "KM", "parent_id": ""},
        {"award_id": "AW_GOLD", "name": "Gold", "theme_id": "", "parent_id": ""},
        {
            "award_id": "GAC",
            "name": "Challenge",
            "theme_id": "",
            "parent_id": "AW_GOLD",
        },
    ]
    files = {
        "Export_Awards.csv": awards,
        COMPLETIONS: [completion(item=item) for item in ("TA_KM", "AW_GOLD", "GAC")],
    }
    proposal = propose_members_import(owner, files, "update")
    assert len(proposal.problems) == 2
    assert all("calculated" in row.reason for row in proposal.problems)
    apply_members_import(owner, files, "update")
    assert list(Event.objects.values_list("item_id", flat=True)) == ["GAC"]
    assert Item.objects.get(pk="GAC").parent_id == "AW_GOLD"


def test_sample_import_and_repeat(owner):
    files = sample_files((*CATALOGUE_FILES, MEMBERS, COMPLETIONS))
    assert len(files[COMPLETIONS]) == 268
    proposal = propose_members_import(owner, files, "add")
    assert proposal.counts() == {"new": 863, "changed": 0, "skipped": 0, "problems": 0}
    assert not Member.objects.exists()
    assert not Theme.objects.exists()
    assert apply_members_import(owner, files, "add") == {
        "new": 584,
        "changed": 0,
        "members": 11,
        "completions": 257,
        "presented": 11,
    }
    assert Theme.objects.count() == 6
    assert Item.objects.count() == 579
    assert Member.objects.count() == 11
    assert Event.objects.filter(type_id="COMPLETED").count() == 257
    assert Event.objects.filter(type_id="PRESENTED").count() == 11
    member = Member.objects.get(pk="AA_00000001")
    event = Event.objects.first()
    assert member.created_by == member.changed_by == owner
    assert event.created_by == event.changed_by == owner
    assert propose_members_import(owner, files, "update").counts() == {
        "new": 0,
        "changed": 0,
        "skipped": 863,
        "problems": 0,
    }
    assert apply_members_import(owner, files, "update") == {
        "new": 0,
        "changed": 0,
        "members": 0,
        "completions": 0,
        "presented": 0,
    }


def test_members_page_shows_sample_progress_and_latest_dates(client, owner):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    files = sample_files((*CATALOGUE_FILES, MEMBERS, COMPLETIONS))
    apply_members_import(owner, files, "add")

    response = client.get("/members/")

    assert response.status_code == 200
    assert len(response.context["members"]) == 11
    members = {result.member.id: result for result in response.context["members"]}
    assert members["AA_00000001"].member.latest_completion_date is None
    assert b"AA_00000001" in response.content
    assert "Latest completion: —" in response.content.decode()
    latest = members["BB_00000002"].member.latest_completion_date
    assert latest.strftime("%d %b %y").encode() in response.content
    left_member = Member.objects.get(pk="KK_00000010")
    left_member.left = True
    left_member.save()
    response = client.get("/members/")
    assert len(response.context["members"]) == 10
    assert b"KK_00000010" not in response.content

    client.post("/dev/people/", {"email": "viewer@example.invalid"})
    assert client.get("/members/").status_code == 200


def test_members_page_shows_latest_completion_with_formatted_date(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    member = Member.objects.create(id="AV_21EE83B6")
    Event.objects.create(
        member=member, type_id="COMPLETED", item_id="GAC", date=date(2026, 12, 8)
    )

    response = client.get("/members/")

    assert b'Latest completion: <time datetime="2026-12-08">08 Dec 26</time>' in (
        response.content
    )


def test_owner_can_add_member_and_new_member_appears_on_record(client, owner):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    Item.objects.create(id="TEST_UMA", name="Test UMA", kind_id="UMA")

    response = client.post("/members/", {"initials": "av"}, follow=True)

    assert response.status_code == 200
    assert b"1 to 3 letters" in response.content
    assert b'autocapitalize="characters"' in response.content
    assert b'aria-describedby="initials-hint"' in response.content
    member = Member.objects.get(pk__startswith="AV_")
    assert (
        f'Added <a href="/members/{member.id}/">{member.id}</a>.'.encode()
        in response.content
    )
    assert member.created_by == member.changed_by == owner
    assert member.id.encode() in response.content

    response = client.get("/record/", {"item": "TEST_UMA"})

    assert response.status_code == 200
    assert f'value="{member.id}"'.encode() in response.content


@pytest.mark.parametrize("initials", ["A1", "ABCD", "Ä"])
def test_add_member_page_shows_clear_validation_error(client, initials):
    client.post("/dev/people/", {"email": "owner@example.invalid"})

    response = client.post("/members/", {"initials": initials})

    assert response.status_code == 200
    assert response.content.count(b"Enter 1 to 3 letters.") == 1
    assert "maxlength" not in str(response.context["form"]["initials"])
    assert not Member.objects.exists()


def test_view_only_cannot_add_member_from_page(client):
    client.post("/dev/people/", {"email": "viewer@example.invalid"})

    response = client.post("/members/", {"initials": "AV"})

    assert response.status_code == 403
    assert not Member.objects.exists()


def test_owner_can_import_all_files_on_page_and_repeat(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    names = (*CATALOGUE_FILES, MEMBERS, COMPLETIONS)

    def upload():
        return client.post(
            "/import/",
            {
                "files": [
                    SimpleUploadedFile(name, (SAMPLES / name).read_bytes())
                    for name in names
                ],
                "mode": "add",
            },
            follow=True,
        )

    preview = upload()
    assert preview.context["proposal"].title == "Import members and completions — Add"
    assert preview.context["proposal"].counts() == {
        "new": 863,
        "changed": 0,
        "skipped": 0,
        "problems": 0,
    }
    assert [(title, len(rows)) for title, rows in preview.context["sections"]] == [
        ("New catalogue items", 584),
        ("New members", 11),
        ("New completions", 257),
        ("Presented", 11),
        ("Changed", 0),
    ]
    html = preview.content.decode()
    catalogue, members, completions = (
        html.split("<h2>New catalogue items</h2>")[1].split("<h2>New members</h2>")[0],
        html.split("<h2>New members</h2>")[1].split("<h2>New completions</h2>")[0],
        html.split("<h2>New completions</h2>")[1],
    )
    assert "AA_00000001" not in catalogue
    assert "AA_00000001" in members
    assert "completion date:" not in members
    assert "BB_00000002:" in completions
    assert "completion date:" in completions
    assert not Theme.objects.exists()
    assert not Member.objects.exists()
    assert not Event.objects.exists()

    saved = client.post(preview.redirect_chain[-1][0], {"save": "1"})
    assert (
        b"Saved: 584 new, 0 changed, 11 members, 257 completions, 11 presented"
        in saved.content
    )
    counts = (Theme.objects.count(), Item.objects.count(), Member.objects.count())
    assert counts == (6, 579, 11)
    assert Event.objects.count() == 268

    repeated = upload()
    assert repeated.context["proposal"].counts() == {
        "new": 0,
        "changed": 0,
        "skipped": 863,
        "problems": 0,
    }
    saved = client.post(repeated.redirect_chain[-1][0], {"save": "1"})
    assert b"Saved: 0 new, 0 changed, 0 members, 0 completions" in saved.content
    assert (
        Theme.objects.count(),
        Item.objects.count(),
        Member.objects.count(),
    ) == counts
    assert Event.objects.count() == 268


def test_completions_only_imports_when_catalogue_exists(client, owner):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    apply_catalogue_import(owner, sample_files(CATALOGUE_FILES), "add")
    items_before = Item.objects.count()
    completion_rows = sample_files([COMPLETIONS])[COMPLETIONS]

    preview = client.post(
        "/import/",
        {
            "files": SimpleUploadedFile(
                COMPLETIONS, (SAMPLES / COMPLETIONS).read_bytes()
            ),
            "mode": "add",
        },
        follow=True,
    )
    assert preview.context["proposal"].counts() == {
        "new": 268 + len({row["member_id"] for row in completion_rows}),
        "changed": 0,
        "skipped": 0,
        "problems": 0,
    }
    saved = client.post(preview.redirect_chain[-1][0], {"save": "1"})
    member_count = len({row["member_id"] for row in completion_rows})
    assert b"<h2>New catalogue items</h2>" not in preview.content
    assert b"<h2>New members</h2>" in preview.content
    assert b"<h2>New completions</h2>" in preview.content
    assert (
        f"Saved: 0 new, 0 changed, {member_count} members, 257 completions".encode()
        in saved.content
    )
    assert Item.objects.count() == items_before
    assert Member.objects.count() == len({row["member_id"] for row in completion_rows})
    assert Event.objects.count() == 268


@pytest.mark.parametrize("mode", ["add", "update"])
def test_completion_adds_unknown_member_and_skips_duplicates(owner, mode):
    files = {COMPLETIONS: [completion(), completion(), completion(when="2026-02-01")]}
    proposal = propose_members_import(owner, files, mode)
    assert proposal.counts() == {"new": 2, "changed": 0, "skipped": 2, "problems": 0}
    apply_members_import(owner, files, mode)
    assert Member.objects.count() == Event.objects.count() == 1
    assert Event.objects.get().date == date(2026, 1, 1)


def test_withdrawn_date_stays_skipped_but_new_date_is_added(owner):
    files = {COMPLETIONS: [completion()]}
    apply_members_import(owner, files, "add")
    original = Event.objects.get()
    Event.objects.create(
        member=original.member,
        item=original.item,
        type_id="WITHDRAWN",
        date=date(2026, 1, 2),
        withdraws=original,
    )
    files[COMPLETIONS].append(completion(when="2026-02-01"))
    proposal = propose_members_import(owner, files, "update")
    assert proposal.counts() == {"new": 1, "changed": 0, "skipped": 1, "problems": 0}
    apply_members_import(owner, files, "update")
    assert list(
        original.member.counting_completions().values_list("date", flat=True)
    ) == [date(2026, 2, 1)]
    assert propose_members_import(owner, files, "add").counts()["skipped"] == 2


def test_bad_rows_are_reported_without_creating_members(owner):
    files = {
        MEMBERS: [{"member_id": "invalid"}, {"member_id": "BB_00000002"}],
        COMPLETIONS: [
            completion(item="UNKNOWN"),
            completion(when="2026-02-30"),
            {"member_id": "CC_00000003"},
            completion(member="DD_00000004"),
        ],
    }
    proposal = propose_members_import(owner, files, "add")
    assert proposal.counts() == {"new": 3, "changed": 0, "skipped": 0, "problems": 4}
    assert "UNKNOWN" in proposal.problems[1].reason
    apply_members_import(owner, files, "add")
    assert set(Member.objects.values_list("pk", flat=True)) == {
        "BB_00000002",
        "DD_00000004",
    }
    assert Event.objects.count() == 1


def test_rejected_catalogue_item_is_not_usable_for_completions(owner):
    files = {
        "Export_UMA_Catalog.csv": [
            {"uma_id": "UMA_1", "name": "Activity", "theme_id": "XX", "minutes": "30"}
        ],
        COMPLETIONS: [completion(item="UMA_1")],
    }
    proposal = propose_members_import(owner, files, "add")
    assert proposal.counts() == {"new": 0, "changed": 0, "skipped": 0, "problems": 2}
    assert "Unknown activity UMA_1" in proposal.problems[1].reason


def test_catalogue_updates_are_saved_with_completions(owner):
    files = {"Export_Themes.csv": [{"theme_id": "KM", "theme_name": "Original"}]}
    apply_members_import(owner, files, "add")
    files["Export_Themes.csv"][0]["theme_name"] = "Updated"
    files[COMPLETIONS] = [completion()]
    proposal = propose_members_import(owner, files, "update")
    assert proposal.counts() == {"new": 2, "changed": 1, "skipped": 0, "problems": 0}
    assert apply_members_import(owner, files, "update") == {
        "new": 0,
        "changed": 1,
        "members": 1,
        "completions": 1,
        "presented": 0,
    }
    assert Theme.objects.get(pk="KM").name == "Updated"
    assert Event.objects.count() == 1


def test_only_active_owners_can_propose_or_apply(owner):
    viewer = Person.objects.get(email="viewer@example.invalid")
    owner.active = False
    for person in (viewer, owner):
        with pytest.raises(NotAllowed):
            propose_members_import(person, {COMPLETIONS: [completion()]}, "add")
        with pytest.raises(NotAllowed):
            apply_members_import(person, {COMPLETIONS: [completion()]}, "add")
    assert not Member.objects.exists()


def test_save_is_atomic_if_database_rejects_event(owner, monkeypatch):
    def reject_event(self, *args, **kwargs):
        raise IntegrityError("Rejected event")

    apply_members_import(
        owner,
        {"Export_Themes.csv": [{"theme_id": "KM", "theme_name": "Original"}]},
        "add",
    )
    monkeypatch.setattr(Event, "save", reject_event)
    files = {
        "Export_Themes.csv": [
            {"theme_id": "KM", "theme_name": "Updated"},
            {"theme_id": "HA", "theme_name": "Have Adventures"},
        ],
        "Export_UMA_Catalog.csv": [
            {"uma_id": "UMA_1", "name": "Activity", "theme_id": "KM", "minutes": "30"}
        ],
        COMPLETIONS: [completion(item="UMA_1")],
    }
    with pytest.raises(IntegrityError):
        apply_members_import(owner, files, "update")
    assert not Member.objects.exists()
    assert list(Theme.objects.values_list("pk", "name")) == [("KM", "Original")]
    assert not Item.objects.filter(pk="UMA_1").exists()


@pytest.mark.parametrize("mode", ["add", "update"])
def test_presented_import_and_preview(owner, client, mode):
    apply_catalogue_import(owner, sample_files(CATALOGUE_FILES), "add")
    member = Member.objects.create(id="BB_00000002")
    for number in range(1, 4):
        Event.objects.create(
            member=member,
            item_id=f"IBP_KM_ASPIRATIONS_0{number}",
            type_id="COMPLETED",
            date=date(2026, 1, number),
        )
    rows = (
        "member_id,activity_id,completion_date,presented_date\n"
        "BB_00000002,IB_KM_ASPIRATIONS,ignored,2026-02-01\n"
        "BB_00000002,SB_KM_NETWORK_3,,2026-02-02\n"
    )
    client.post("/dev/people/", {"email": owner.email})
    preview = client.post(
        "/import/",
        {"files": SimpleUploadedFile(COMPLETIONS, rows.encode()), "mode": mode},
        follow=True,
    )
    presented = dict(preview.context["sections"])["Presented"]
    assert len(presented) == 2
    assert "not achieved yet" not in presented[0].detail
    assert "not achieved yet" in presented[1].detail
    assert b"<h2>Presented</h2>" in preview.content
    assert Event.objects.filter(type_id="PRESENTED").count() == 0
    saved = client.post(preview.redirect_chain[-1][0], {"save": "1"})
    assert b"0 completions, 2 presented" in saved.content
    assert set(
        Event.objects.filter(type_id="PRESENTED").values_list("item_id", "date")
    ) == {
        ("IB_KM_ASPIRATIONS", date(2026, 2, 1)),
        ("SB_KM_NETWORK_3", date(2026, 2, 2)),
    }


def test_presented_duplicates_and_withdrawals(owner):
    apply_catalogue_import(owner, sample_files(CATALOGUE_FILES), "add")
    badge = "IB_KM_ASPIRATIONS"
    row = {**completion(item=badge, when=""), "presented_date": "2026-01-01"}
    files = {COMPLETIONS: [row, {**row, "presented_date": "2026-01-02"}]}
    proposal = propose_members_import(owner, files, "add")
    assert proposal.counts() == {"new": 2, "changed": 0, "skipped": 1, "problems": 0}
    apply_members_import(owner, files, "add")
    original = Event.objects.get(type_id="PRESENTED")
    Event.objects.create(
        member=original.member,
        item=original.item,
        type_id="WITHDRAWN",
        date=date(2026, 1, 3),
        withdraws=original,
    )
    proposal = propose_members_import(owner, files, "update")
    assert proposal.counts() == {"new": 1, "changed": 0, "skipped": 1, "problems": 0}
    apply_members_import(owner, files, "update")
    assert Event.objects.filter(type_id="PRESENTED").count() == 2
    assert propose_members_import(owner, files, "add").counts()["skipped"] == 2


def test_invalid_presented_rows_are_not_used(owner):
    apply_catalogue_import(owner, sample_files(CATALOGUE_FILES), "add")
    files = {
        COMPLETIONS: [
            {**completion(item="IB_KM_ASPIRATIONS", when=""), "presented_date": ""},
            {
                **completion(item="IB_KM_ASPIRATIONS", when=""),
                "presented_date": "2026-02-30",
            },
            {
                **completion(item="IBP_KM_ASPIRATIONS_01"),
                "presented_date": "2026-01-01",
            },
            {
                **completion(item="UMA_KM_BALLOON_FRENZY"),
                "presented_date": "2026-01-01",
            },
            completion(item="IB_KM_ASPIRATIONS", when=""),
        ]
    }
    proposal = propose_members_import(owner, files, "add")
    assert proposal.counts() == {"new": 0, "changed": 0, "skipped": 0, "problems": 5}
    apply_members_import(owner, files, "add")
    assert not Member.objects.exists()
    assert not Event.objects.exists()


def test_presented_save_is_atomic(owner, monkeypatch):
    apply_catalogue_import(owner, sample_files(CATALOGUE_FILES), "add")
    original_save = Event.save

    def reject_presentation(self, *args, **kwargs):
        if self.type_id == "PRESENTED":
            raise IntegrityError("Rejected presentation")
        return original_save(self, *args, **kwargs)

    monkeypatch.setattr(Event, "save", reject_presentation)
    files = {
        COMPLETIONS: [
            completion(item="IBP_KM_ASPIRATIONS_01"),
            {
                **completion(item="IB_KM_ASPIRATIONS", when=""),
                "presented_date": "2026-01-01",
            },
        ]
    }
    with pytest.raises(IntegrityError):
        apply_members_import(owner, files, "add")
    assert not Member.objects.exists()
    assert not Event.objects.exists()
