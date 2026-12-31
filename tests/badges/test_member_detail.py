from html import escape
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse
from django.utils import timezone

from badges.members import mark_member_left, withdraw_events
from badges.members_import import apply_members_import
from badges.models import Event, Item, Member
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


def sign_in(client, email):
    session = client.session
    session["person_email"] = email
    session.save()


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_member_list_links_to_progress_for_both_roles(client, samples, role):
    sign_in(client, f"{role}@example.invalid")
    response = client.get(reverse("badges_members"))
    assert response.status_code == 200
    assert b'href="/members/print/">Print all</a>' in response.content
    assert b'href="/members/CC_00000003/"' in response.content
    assert b'href="/members/CC_00000003/report/">Parent report</a>' in response.content
    response = client.get("/members/CC_00000003/")
    assert response.status_code == 200
    assert b'href="/members/CC_00000003/report/">Parent report</a>' in response.content


def test_member_overview_cards_show_shared_progress_strips(client, samples):
    sign_in(client, "viewer@example.invalid")
    Event.objects.create(
        member_id="GG_00000007",
        item_id="GAC",
        type_id="COMPLETED",
        date="2026-12-08",
    )
    response = client.get("/members/")
    assert "badges/progress_strip.html" in [t.name for t in response.templates]
    content = response.content.decode()
    cards = content.split('<article class="card">')[1:]
    assert len(cards) == 11
    assert (
        content.count("Each theme: Interest Badge · Skills Builder · UMA minutes") == 1
    )
    first = cards[0]
    assert [
        first.index(f">{code}</span>") for code in ("KM", "HA", "BW", "EM", "SF", "TA")
    ] == sorted(
        first.index(f">{code}</span>") for code in ("KM", "HA", "BW", "EM", "SF", "TA")
    )
    assert first.count('<progress value="0"') == 18
    assert "progress-strip__theme--complete" in cards[1]
    assert all("Award:" not in card for card in cards)
    assert all(card.count("<progress ") == 18 for card in cards)
    assert '<time datetime="2026-12-08">08 Dec 26</time>' in cards[6]

    response = client.get("/members/CC_00000003/")
    assert "badges/progress_strip.html" in [t.name for t in response.templates]
    detail_strip = (
        response.content.decode()
        .split('<ul class="progress-strip"')[1]
        .split("</ul>")[0]
    )
    card_strip = cards[2].split('<ul class="progress-strip"')[1].split("</ul>")[0]
    summary = (
        "Know Myself: 3 of 3 Interest Badge parts, "
        "3 of 4 Skills Builder parts, 280 of 240 UMA minutes"
    )
    for strip in (card_strip, detail_strip):
        assert f'title="{summary}"' in strip
        assert f'<span class="visually-hidden">{summary}</span>' in strip
        assert '<progress value="75" max="100"' in strip
        assert strip.count('<progress value="100" max="100"') >= 2


def test_member_overview_empty_and_query_count_is_fixed(client, samples):
    sign_in(client, "viewer@example.invalid")
    with CaptureQueriesContext(connection) as many:
        response = client.get("/members/")
    assert response.status_code == 200
    Member.objects.exclude(pk="AA_00000001").update(left=True)
    with CaptureQueriesContext(connection) as one:
        response = client.get("/members/")
    assert response.status_code == 200
    assert len(one) == len(many)
    Member.objects.update(left=True)
    response = client.get("/members/")
    assert b'<p class="empty-state">No members yet.</p>' in response.content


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
    assert "280 / 240 +" in content
    assert "3\u2009/\u20094" in content
    assert "3\u2009/\u20093" in content
    assert "In progress" in content
    assert "finish my Skills Builder" in content
    assert "1 more part, choose from: Tailor Made, Team Effort" in content
    assert "Next award: Bronze · 2 more themes" in content
    assert 'aria-label="Network: 3 of 4 done"' in content
    assert 'aria-label="Part 1, done: Picture Partners, Done 07 Oct 25"' in content
    assert 'aria-label="Part 4, not done: Tailor Made, Not done yet"' in content

    content = client.get("/members/KK_00000010/").content.decode()
    assert "5\u2009/\u20094" in content
    content = client.get("/members/EE_00000005/").content.decode()
    assert "✓ Completed" in content
    assert "Bronze ✓ · Next: Silver · 2 more themes" in content


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_progress_page_shows_theme_and_award_dates(client, samples, role):
    sign_in(client, f"{role}@example.invalid")
    content = client.get("/members/EE_00000005/").content.decode()
    assert "Show dates" in content
    assert "Achieved <time" not in content
    assert "To present" not in content
    assert "Know Myself</h2>\n    <span>✓ Completed</span>" in content
    content = client.get("/members/EE_00000005/?dates=1").content.decode()
    assert "Hide dates" in content
    know_myself = content.split("<h2>Know Myself</h2>")[1].split("</section>")[0]
    assert (
        'Theme Award: Achieved <time datetime="2026-09-01">01 Sep 26</time>'
        in know_myself
    )
    awards = content.split('<section class="card progress-awards">')[1].split(
        "</section>"
    )[0]
    bronze, silver = awards.split('class="progress-awards__award"')[1:]
    assert "Bronze ✓ Completed" in bronze
    assert "bar-container" not in bronze
    assert 'Completed <time datetime="2026-10-06">06 Oct 26</time>' in bronze
    assert 'aria-label="2 of 4 done:' in silver
    assert "Achieved " not in silver
    assert "Gold" not in awards

    Event.objects.create(
        member_id="GG_00000007",
        item_id="GAC",
        type_id="COMPLETED",
        date="2026-12-08",
    )
    content = client.get("/members/GG_00000007/").content.decode()
    assert "Gold Award Challenge: Done" in content
    assert "Gold Award Challenge: Done <time" not in content
    awards = content.split('<section class="card progress-awards">')[1].split(
        "</section>"
    )[0]
    gold = awards.split('class="progress-awards__award"')[-1]
    assert "Gold ✓ Completed" in gold
    assert "bar-container" not in gold
    content = client.get("/members/GG_00000007/?dates=1").content.decode()
    gold = (
        content.split('<section class="card progress-awards">')[1]
        .split("</section>")[0]
        .split('class="progress-awards__award"')[-1]
    )
    assert (
        'Gold Award Challenge: Done <time datetime="2026-12-08">08 Dec 26</time>'
        in gold
    )
    assert 'Completed <time datetime="2026-12-08">08 Dec 26</time>' in gold


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_progress_page_shows_achieved_and_counting_presentation(client, samples, role):
    member = Member.objects.get(pk="CC_00000003")
    badge = Item.objects.get(pk="IB_KM_ASPIRATIONS")
    presentation = Event.objects.create(
        member=member, item=badge, type_id="PRESENTED", date="2026-12-08"
    )
    sign_in(client, f"{role}@example.invalid")
    response = client.get(f"/members/{member.pk}/")
    content = response.content.decode()
    assert "shared/patterns/bar.html" in [t.name for t in response.templates]
    assert not (
        Path(__file__).resolve().parents[2]
        / "badges/templates/badges/progress_bar.html"
    ).exists()
    popovers = [
        popover.split("</div>")[0]
        for popover in content.split('<div class="bar__label-pop"')[1:]
    ]
    status = (
        'Completed <time datetime="2026-03-10">10 Mar 26</time> · '
        'Presented <time datetime="2026-12-08">08 Dec 26</time>'
    )
    assert "Achieved <time" not in content
    assert 'class="tag">To present</span>' not in content
    content = client.get(f"/members/{member.pk}/?dates=1").content.decode()
    assert popovers and all(
        "Achieved " not in pop and "Presented " not in pop for pop in popovers
    )
    interest, skills = content.split("<h3>Skills Builders</h3>", 1)
    skills = skills.split("<h3>UMA minutes</h3>", 1)[0]
    assert (
        interest.count(f'<p class="report-badge-status"><small>{status}</small></p>')
        == 1
    )
    assert 'class="report-badge-status"' not in skills
    assert (
        "Achieved <time datetime="
        not in client.get(f"/members/{member.pk}/report/").content.decode()
    )

    Event.objects.create(
        member=member,
        item=badge,
        type_id="WITHDRAWN",
        date="2026-12-09",
        withdraws=presentation,
    )
    content = client.get(f"/members/{member.pk}/").content.decode()
    assert "To present" not in content
    assert "Achieved <time" not in content
    content = client.get(f"/members/{member.pk}/?dates=1").content.decode()
    awaiting = 'Completed <time datetime="2026-03-10">10 Mar 26</time>'
    assert (
        content.count(f'<p class="report-badge-status"><small>{awaiting}</small></p>')
        == 1
    )
    assert 'Presented <time datetime="2026-12-08">' not in content

    Event.objects.create(
        member=member,
        item_id="SBP_KM_NETWORK_3_04",
        type_id="COMPLETED",
        date="2026-12-10",
    )
    content = client.get(f"/members/{member.pk}/").content.decode()
    assert "To present" not in content
    content = client.get(f"/members/{member.pk}/?dates=1").content.decode()
    network_status = 'Completed <time datetime="2026-12-10">10 Dec 26</time>'
    skills = content.split("<h3>Skills Builders</h3>", 1)[1].split(
        "<h3>UMA minutes</h3>", 1
    )[0]
    assert (
        skills.count(
            f'<p class="report-badge-status"><small>{network_status}</small></p>'
        )
        == 1
    )
    assert "Team Effort" in skills and "Not done yet" in skills
    if role == "viewer":
        assert client.get(reverse("badges_owed")).status_code == 403


def test_progress_date_toggle_preserves_page_state(client, samples):
    sign_in(client, "owner@example.invalid")
    member_url = "/members/CC_00000003/"
    content = client.get(member_url).content.decode()
    assert f'href="{member_url}?dates=1">Show dates</a>' in content
    content = client.get(member_url, {"dates": "1"}).content.decode()
    assert f'href="{member_url}">Hide dates</a>' in content

    content = client.get(member_url, {"dates": "1", "all": "1"}).content.decode()
    assert f'href="{member_url}?all=1">Hide dates</a>' in content
    content = client.get(member_url, {"dates": "1", "withdraw": "1"}).content.decode()
    assert f'href="{member_url}?withdraw=1">Hide dates</a>' in content
    assert 'href="?all=1&amp;withdraw=1&amp;dates=1"' in content


def test_sample_progress_has_mixed_presentations_and_partial_member(client, samples):
    sign_in(client, "viewer@example.invalid")
    gg = client.get("/members/GG_00000007/?dates=1").content.decode()
    assert 'Presented <time datetime="2026-12-08">08 Dec 26</time>' in gg
    assert "To present" not in gg
    gg_report = client.get("/members/GG_00000007/").context["report"]
    achieved_badges = [
        badge
        for theme in gg_report.themes
        for badge in theme.progress.skills_builders + theme.progress.interest_badges
        if badge.complete
    ]
    assert len(achieved_badges) == 12
    assert sum(badge.presented_date is not None for badge in achieved_badges) == 10

    response = client.get("/members/LL_00000011/?dates=1")
    ll = response.content.decode()
    themes = {
        theme.progress.theme.code: theme.progress
        for theme in response.context["report"].themes
    }
    have_adventures = themes["HA"]
    assert have_adventures.complete
    assert have_adventures.uma_minutes == 245
    assert have_adventures.interest_badges[0].done == 3
    have_adventures_card = ll.split("<h2>Have Adventures</h2>")[1].split("</section>")[
        0
    ]
    theme_award_line = have_adventures_card.split("Theme Award: Achieved", 1)[1].split(
        "</small>", 1
    )[0]
    assert 'datetime="2026-11-14">14 Nov 26' in theme_award_line
    assert "Presented" not in theme_award_line
    assert themes["BW"].uma_minutes == 120
    assert themes["TA"].uma_minutes == 60
    assert themes["KM"].uma_minutes == 0
    assert not themes["KM"].interest_badges and not themes["KM"].skills_builders
    skills_for_future = themes["SF"]
    assert len(skills_for_future.interest_badges) == 2
    assert len(skills_for_future.skills_builders) == 2
    assert all(not badge.complete for badge in skills_for_future.interest_badges)
    assert all(not badge.complete for badge in skills_for_future.skills_builders)
    assert 'Presented <time datetime="2026-12-01">01 Dec 26</time>' in ll


def test_interest_badge_segment_labels_use_counting_completions(
    client, samples, django_assert_num_queries
):
    Item.objects.filter(pk="IBP_EM_ARTIST_01").update(name="Drawing")
    Item.objects.filter(pk="IBP_EM_ARTIST_02").update(name="Printing")
    member = Member.objects.get(pk="JJ_00000009")
    original = Event.objects.get(member=member, item_id="IBP_EM_ARTIST_01")
    duplicate = Event.objects.create(
        member=member, item=original.item, type_id="COMPLETED", date="2025-02-01"
    )
    sign_in(client, "viewer@example.invalid")
    with django_assert_num_queries(8):
        response = client.get("/members/JJ_00000009/")
    content = response.content.decode()
    assert 'aria-label="Part 1, done: Drawing, Done 31 Dec 24"' in content
    assert 'aria-label="Part 2, not done: Printing, Not done yet"' in content
    assert 'aria-label="Artist: 1 of 3 done"' in content

    Event.objects.create(
        member=member,
        item=original.item,
        type_id="WITHDRAWN",
        date="2025-03-01",
        withdraws=original,
    )
    content = client.get("/members/JJ_00000009/").content.decode()
    assert 'aria-label="Part 1, done: Drawing, Done 01 Feb 25"' in content

    Event.objects.create(
        member=member,
        item=original.item,
        type_id="WITHDRAWN",
        date="2025-03-02",
        withdraws=duplicate,
    )
    Event.objects.create(
        member=member,
        item_id="IBP_EM_ARTIST_03",
        type_id="COMPLETED",
        date="2025-03-03",
    )
    content = client.get("/members/JJ_00000009/").content.decode()
    assert 'aria-label="Part 1, not done: Drawing, Not done yet"' in content
    assert 'aria-label="Artist: 1 of 3 done"' in content
    parent = client.get("/members/JJ_00000009/report/").content.decode()
    assert 'aria-label="Part 1: complete"' in parent
    assert "bar__label-pop" not in parent

    Item.objects.filter(pk="IB_EM_ARTIST").update(parts_needed=2)
    content = client.get("/members/JJ_00000009/").content.decode()
    assert 'aria-label="Artist: 1 of 2 done"' in content
    assert 'aria-label="Part 1, not done: Drawing, Not done yet"' in content


def test_skills_builder_labels_exclude_withdrawals(
    client, samples, django_assert_num_queries
):
    member = Member.objects.get(pk="CC_00000003")
    completion = Event.objects.get(member=member, item_id="SBP_KM_NETWORK_3_01")
    Event.objects.create(
        member=member,
        item=completion.item,
        type_id="WITHDRAWN",
        date="2026-01-01",
        withdraws=completion,
    )
    sign_in(client, "viewer@example.invalid")
    with django_assert_num_queries(8):
        content = client.get("/members/CC_00000003/").content.decode()
    assert 'aria-label="Network: 2 of 4 done"' in content
    assert 'aria-label="Part 1, not done: Picture Partners, Not done yet"' in content
    assert (
        'aria-label="Part 2, done: Put Your Best Feelings Forward, Done 08 Apr 25"'
        in content
    )
    parent = client.get("/members/CC_00000003/report/").content.decode()
    assert "bar__label-pop" not in parent


def test_silver_progress_page_shows_award_and_uncapped_minutes(client, samples):
    sign_in(client, "viewer@example.invalid")
    response = client.get("/members/FF_00000006/")
    assert response.status_code == 200
    content = response.content.decode()
    assert "4 / 6 themes completed" in content
    assert "Bronze ✓ · Silver ✓ · Next: Gold" in content
    assert "445 / 240 +" in content


def test_progress_summary_uses_shared_grid_without_duplicate_cards(client, samples):
    sign_in(client, "viewer@example.invalid")
    response = client.get("/members/DD_00000004/")
    content = response.content.decode()
    assert "badges/report_grid.html" in [
        template.name for template in response.templates
    ]
    assert "badges/member_theme_content.html" not in [
        template.name for template in response.templates
    ]
    assert '<article class="card"' not in content
    assert "<h2>Summary</h2>" not in content
    assert "0 / 6 themes completed" in content
    colours = ["#00b0f0", "#92d050", "#9966ff", "#ff66cc", "#ffb7ff", "#ff9933"]
    strip = content.split('<ul class="progress-strip"')[1].split("</ul>")[0]
    themes = strip.split('<li class="progress-strip__theme')[1:]
    assert len(themes) == 6
    for theme, colour in zip(themes, colours, strict=True):
        assert f'style="--card-colour: {colour}"' in theme
        assert theme.count("<progress ") == 3
    adventures = content.split('<section class="report-theme">')[2].split("</section>")[
        0
    ]
    assert "<details>" in adventures
    assert "How do I complete this theme?" in adventures
    assert "130 / 240" in adventures
    assert "Backwoods Cooking" in adventures and "2 / 3" in adventures
    assert 'class="bar__segments"' in adventures
    assert "Not started" in content
    description = (
        "Have Adventures: 2 of 3 Interest Badge parts, "
        "4 of 4 Skills Builder parts, 130 of 240 UMA minutes"
    )
    assert f'title="{description}"' in themes[1]
    assert f'<span class="visually-hidden">{description}</span>' in themes[1]
    assert (
        "Each theme: Interest Badge parts · Skills Builder parts · UMA minutes / 240"
        in content
    )
    assert (
        "Under each theme: Interest Badge parts · Skills Builder parts · UMA minutes (the grid below shows the details)"
        in content
    )

    content = client.get("/members/GG_00000007/").content.decode()
    strip = content.split('<ul class="progress-strip"')[1].split("</ul>")[0]
    themes = strip.split('<li class="progress-strip__theme')[1:]
    assert len(themes) == 6
    assert all("progress-strip__theme--complete" in theme for theme in themes)
    assert all(theme.count("<progress ") == 3 for theme in themes)
    assert all("✓ Completed" in theme for theme in themes)
    assert "status--complete" not in content
    assert "Next award: Gold · Gold Award Challenge" in content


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
    assert b'class="removed-page"' in response.content
    assert b'class="removed-banner">Removed</p>' in response.content


def test_owner_confirms_member_has_left_and_keeps_history(client, samples):
    member = Member.objects.get(pk="CC_00000003")
    events = list(Event.objects.filter(member=member).values_list("pk", flat=True))
    assert events
    sign_in(client, "owner@example.invalid")
    page = reverse("badges_member_detail", args=[member.pk])
    url = reverse("badges_member_left", args=[member.pk])

    active_page = client.get(page).content.decode()
    assert "removed-page" not in active_page
    assert active_page.rindex("</section>") < active_page.index("Remove member…")
    confirmation = client.get(url).url
    response = client.get(confirmation)
    assert "shared/confirm_simple.html" in [
        template.name for template in response.templates
    ]
    html = response.content.decode()
    assert "Remove CC_00000003?" in html
    assert (
        "She&#x27;ll be hidden from the members list, Record and Print all." in html
        or ("She'll be hidden from the members list, Record and Print all." in html)
    )
    assert "Her badges and records are kept, and this page still opens." in html
    assert ">Remove member</button>" in html
    assert ">Cancel</button>" in html
    assert 'class="button--primary button--danger"' in html
    main = html.split("<main>")[1].split("</main>")[0]
    assert all(text not in main for text in ("new", "changed", "skipped", ">Save<"))
    member.refresh_from_db()
    assert not member.left
    assert client.post(confirmation, {"cancel": "1"}).url == page
    member.refresh_from_db()
    assert not member.left
    assert client.post(confirmation, {"save": "1"}).url == page
    member.refresh_from_db()
    assert not member.left
    confirmation = client.get(url).url
    other_url = reverse("badges_member_left", args=["DD_00000004"])
    other_confirmation = client.get(other_url).url
    assert not Member.objects.get(pk="DD_00000004").left
    assert client.post(confirmation, {"save": "1"}).url == page
    member.refresh_from_db()
    assert member.left
    assert member.changed_by.email == "owner@example.invalid"
    assert (
        list(Event.objects.filter(member=member).values_list("pk", flat=True)) == events
    )
    response = client.get(page)
    assert b"Saved: 1 members" in response.content
    assert b'class="removed-page"' in response.content
    assert b'class="removed-banner">Removed</p>' in response.content
    assert "Remove member…" not in response.content.decode()
    assert "Withdraw…" in response.content.decode()
    assert b"CC_00000003" not in client.get(reverse("badges_members")).content
    response = client.get(reverse("badges_record"), {"item": "UMA_HA_ANIMAL_ATHLETES"})
    assert b"CC_00000003" not in response.content
    assert b"DD_00000004" in response.content
    assert b"CC_00000003" not in client.get(reverse("badges_parent_reports")).content
    assert client.post(other_confirmation, {"cancel": "1"}).status_code == 302
    assert client.get(url).url == page


def test_mark_left_requires_active_owner(client, samples):
    member = Member.objects.get(pk="CC_00000003")
    viewer = Person.objects.get(email="viewer@example.invalid")
    owner = Person.objects.get(email="owner@example.invalid")
    owner.active = False
    owner.save()
    for person in (viewer, owner):
        with pytest.raises(NotAllowed):
            mark_member_left(person, member.pk)
    sign_in(client, viewer.email)
    page = reverse("badges_member_detail", args=[member.pk])
    url = reverse("badges_member_left", args=[member.pk])
    assert "Remove member…" not in client.get(page).content.decode()
    assert client.get(url).status_code == 403
    sign_in(client, "owner@example.invalid")
    owner.active = True
    owner.save()
    confirmation = client.get(url).url
    sign_in(client, viewer.email)
    assert client.get(confirmation).status_code == 403
    assert client.post(confirmation, {"save": "1"}).status_code == 403
    member.refresh_from_db()
    assert not member.left


@pytest.mark.parametrize("method", ["get", "post", "apply"])
def test_removal_rejects_member_changed_after_confirmation(client, samples, method):
    member = Member.objects.get(pk="CC_00000003")
    sign_in(client, "owner@example.invalid")
    url = reverse("badges_member_left", args=[member.pk])
    confirmation = client.get(url).url
    assert client.get(confirmation).status_code == 200
    if method == "apply":

        def changed_before_apply(*args):
            Member.objects.filter(pk=member.pk).update(changed_at=timezone.now())
            return mark_member_left(*args)

        with patch("badges.views.mark_member_left", side_effect=changed_before_apply):
            response = client.post(confirmation, {"save": "1"})
    else:
        Member.objects.filter(pk=member.pk).update(changed_at=timezone.now())
        response = (
            client.get(confirmation)
            if method == "get"
            else client.post(confirmation, {"save": "1"})
        )
    assert response.url == reverse("badges_member_detail", args=[member.pk])
    member.refresh_from_db()
    assert not member.left
    assert b"Member changed since confirmation" in client.get(response.url).content
    assert client.post(confirmation, {"save": "1"}).url == response.url


@pytest.mark.parametrize("method", ["get", "post"])
def test_removal_rejects_member_without_recorded_version(client, samples, method):
    member = Member.objects.get(pk="CC_00000003")
    Member.objects.filter(pk=member.pk).update(changed_at=None)
    sign_in(client, "owner@example.invalid")
    confirmation = client.get(reverse("badges_member_left", args=[member.pk])).url
    key = f"badges_member_left_{resolve(confirmation).kwargs['token']}"
    assert client.session[key]["version"] is None

    response = (
        client.get(confirmation, follow=True)
        if method == "get"
        else client.post(confirmation, {"save": "1"}, follow=True)
    )
    assert response.redirect_chain[-1][0] == reverse(
        "badges_member_detail", args=[member.pk]
    )
    messages = list(response.context["messages"])
    assert len(messages) == 1
    assert messages[0].tags == "warning"
    assert str(messages[0]) == (
        "Removal cannot be confirmed because this member has no recorded version."
    )
    assert key not in client.session
    member.refresh_from_db()
    assert not member.left


def test_gold_award_challenge_and_fixed_query_count(
    client, samples, django_assert_num_queries
):
    sign_in(client, "owner@example.invalid")
    with django_assert_num_queries(8):
        client.get("/members/CC_00000003/")
    with django_assert_num_queries(8, exact=False):
        response = client.get("/members/GG_00000007/")
    content = response.content.decode()
    assert "Next award: Gold · Gold Award Challenge" in content
    awards = content.split('<p class="progress-award">')[1].split("</p>")[0]
    assert ";" not in awards
    Event.objects.create(
        member=Member.objects.get(pk="GG_00000007"),
        item_id="GAC",
        type_id="COMPLETED",
        date="2026-12-01",
    )
    with django_assert_num_queries(8, exact=False):
        response = client.get("/members/GG_00000007/")
    assert b"Next award: Gold" not in response.content
    assert b"All awards completed" in response.content


def test_unknown_member_and_inactive_person(client, samples):
    sign_in(client, "viewer@example.invalid")
    assert client.get("/members/ZZ_00000000/").status_code == 404
    person = Person.objects.get(email="viewer@example.invalid")
    person.active = False
    person.save()
    assert client.get("/members/CC_00000003/").status_code == 403
    assert client.get("/members/ZZ_00000000/").status_code == 403


def test_completion_date_matches_withdraw_checkbox_label(client, samples):
    Event.objects.create(
        member_id="GG_00000007",
        item_id="GAC",
        type_id="COMPLETED",
        date="2026-12-08",
    )
    sign_in(client, "owner@example.invalid")
    page = "/members/GG_00000007/"
    for query in ("", "?withdraw=1"):
        content = client.get(page + query).content.decode()
        assert '<time datetime="2026-12-08">08 Dec 26</time>' in content
        if query:
            assert 'aria-label="08 Dec 26 Gold Award Challenge"' in content


def test_completions_list_and_confirmed_withdrawal(client, samples):
    member = Member.objects.get(pk="DD_00000004")
    completion = member.counting_completions().get(item_id="UMA_HA_ANIMAL_ATHLETES")
    other = member.counting_completions().get(item_id="UMA_HA_BIODIVERSITY_BLITZ")
    presentation = Event.objects.create(
        member=member,
        item=Item.objects.get(pk="IB_KM_ASPIRATIONS"),
        type_id="PRESENTED",
        date="2026-09-08",
    )
    sign_in(client, "owner@example.invalid")
    page = reverse("badges_member_detail", args=[member.pk])
    url = reverse("badges_withdraw", args=[member.pk])
    response = client.get(page)
    completions = list(response.context["completions"])
    assert len(completions) == 10
    assert completions == sorted(
        completions, key=lambda e: (e.date, e.pk), reverse=True
    )
    assert b"Animal athletes" in response.content
    content = response.content.decode()
    assert 'href="?withdraw=1">Withdraw…</a>' in content
    assert 'href="?all=1">Show all (11)</a>' in content
    assert "Black hole breakout" not in content
    assert ">08 Sep 26</time>" in content
    assert '<h3 class="completion-date">' not in content
    assert "Camp — Stage 3: All Pitch In" in content
    assert ">Done</a>" not in content
    assert 'name="event"' not in content
    rows = content.split('<ul class="completions">')[1].split("</ul>")[0]
    assert rows.count('datetime="2026-09-08"') == 2
    rows = [row.split("</li>")[0] for row in rows.split("<li>")[1:]]
    assert len(rows) == len(completions)
    for row, event in zip(rows, completions, strict=True):
        assert f'<time datetime="{event.date.isoformat()}">' in row
        assert escape(str(event.item)) in row
    response = client.get(page, {"withdraw": "1"})
    content = response.content.decode()
    assert f'href="{page}">Done</a>' in content
    assert content.count('name="event"') == len(response.context["displayed_events"])
    assert (
        f'href="?all=1&amp;withdraw=1">Show all ({response.context["displayed_count"]})</a>'
        in content
    )
    rows = content.split('<ul class="completions">')[1].split("</ul>")[0]
    rows = [row.split("</li>")[0] for row in rows.split("<li>")[1:]]
    assert len(rows) == len(response.context["displayed_events"])
    for row, event in zip(rows, response.context["displayed_events"], strict=True):
        assert f'name="event" value="{event.pk}"' in row
        assert row.index("<input ") < row.index("<time ") < row.index("<span>")
        assert f'<time datetime="{event.date.isoformat()}">' in row
        if event.type_id == "PRESENTED":
            assert f"<span>Presented: {escape(str(event.item))}</span>" in row
            assert event.date.strftime("%d %b %y") in row
        else:
            assert escape(str(event.item)) in row
    response = client.get(page, {"withdraw": "1", "all": "1"})
    assert len(response.context["completions"]) == 11
    assert f'href="{page}?all=1">Done</a>' in response.content.decode()
    assert b"Black hole breakout" in response.content
    assert b"Show all" not in response.content
    response = client.get(page, {"all": "1"})
    assert 'href="?withdraw=1&amp;all=1">Withdraw…</a>' in response.content.decode()
    before = next(
        theme.progress.uma_minutes
        for theme in response.context["report"].themes
        if theme.progress.theme.pk == "HA"
    )
    count = Event.objects.count()

    assert client.post(url, {"save": "1"}).status_code == 302
    assert Event.objects.count() == count
    selection = {
        "start": "1",
        "event": [completion.pk, other.pk, presentation.pk],
    }
    confirmation = client.post(url, selection).url
    response = client.get(confirmation)
    assert b"Withdraw events?" in response.content
    assert b"Animal athletes" in response.content
    assert b"Biodiversity blitz" in response.content
    assert b"Presented: Aspirations" in response.content
    assert completion.date.isoformat().encode() in response.content
    assert other.date.isoformat().encode() in response.content
    assert b"Presented 2026-09-08" in response.content
    assert Event.objects.count() == count
    assert client.post(confirmation, {"cancel": "1"}).url == page
    assert Event.objects.count() == count

    confirmation = client.post(url, selection).url
    assert client.post(confirmation, {"save": "1"}).url == page
    for selected in (completion, other, presentation):
        withdrawal = Event.objects.get(type_id="WITHDRAWN", withdraws=selected)
        assert withdrawal.member == member and withdrawal.item == selected.item
        assert withdrawal.created_by.email == "owner@example.invalid"
        assert Event.objects.filter(pk=selected.pk, type_id=selected.type_id).exists()
    response = client.get(page)
    assert completion not in response.context["completions"]
    assert other not in response.context["completions"]
    assert withdrawal not in response.context["completions"]
    assert b"Withdrew 3 events." in response.content
    assert b'name="event"' not in response.content
    after = next(
        theme.progress.uma_minutes
        for theme in response.context["report"].themes
        if theme.progress.theme.pk == "HA"
    )
    assert after == before - completion.item.minutes - other.item.minutes
    assert client.post(confirmation, {"save": "1"}).url == page
    assert Event.objects.filter(withdraws=completion).count() == 1
    with pytest.raises(Event.DoesNotExist):
        withdraw_events(
            Person.objects.get(email="owner@example.invalid"),
            member.pk,
            [completion.pk],
        )
    assert Event.objects.filter(withdraws=completion).count() == 1


def test_owner_can_withdraw_presentation_and_badge_is_owed(client, samples):
    member = Member.objects.get(pk="CC_00000003")
    badge = Item.objects.get(pk="IB_KM_ASPIRATIONS")
    presentation = Event.objects.create(
        member=member,
        item=badge,
        type_id="PRESENTED",
        date="2026-12-08",
    )
    sign_in(client, "owner@example.invalid")
    page = reverse("badges_member_detail", args=[member.pk])
    url = reverse("badges_withdraw", args=[member.pk])
    response = client.get(page, {"withdraw": "1"})

    assert b'<time datetime="2026-12-08">08 Dec 26</time>' in response.content
    assert b"<span>Presented: Aspirations</span>" in response.content
    assert f'name="event" value="{presentation.pk}"'.encode() in response.content

    confirmation = client.post(url, {"start": "1", "event": str(presentation.pk)}).url
    response = client.get(confirmation)
    assert b"Presented: Aspirations" in response.content
    assert b"Presented 2026-12-08" in response.content
    assert client.post(confirmation, {"save": "1"}).url == page
    assert Event.objects.filter(type_id="WITHDRAWN", withdraws=presentation).exists()

    response = client.get(page)
    assert b"To present" not in response.content
    owed = client.get(reverse("badges_owed"))
    assert any(
        group["badge"].pk == badge.pk
        and any(choice["member"].pk == member.pk for choice in group["choices"])
        for group in owed.context["groups"]
    )


def test_withdraw_presented_skills_builder_stages_are_distinguishable(client, samples):
    member = Member.objects.get(pk="CC_00000003")
    events = [
        Event.objects.create(
            member=member,
            item_id=f"SB_KM_NETWORK_{stage}",
            type_id="PRESENTED",
            date="2026-12-08",
        )
        for stage in (3, 4)
    ]
    sign_in(client, "owner@example.invalid")
    page = reverse("badges_member_detail", args=[member.pk])
    content = client.get(page, {"withdraw": "1", "all": "1"}).content.decode()
    for event in events:
        label = f"Presented: Network — Stage {event.item.stage}"
        assert f'aria-label="08 Dec 26 {label}"' in content
        assert f"<span>{label}</span>" in content

    url = reverse("badges_withdraw", args=[member.pk])
    confirmation = client.post(
        url, {"start": "1", "event": [event.pk for event in events]}
    ).url
    content = client.get(confirmation).content.decode()
    for stage in (3, 4):
        assert f"Presented: Network — Stage {stage}" in content


def test_viewer_cannot_withdraw_and_sees_only_counting_completions(client, samples):
    member = Member.objects.get(pk="DD_00000004")
    completion = member.counting_completions().first()
    presentation = Event.objects.create(
        member=member,
        item=Item.objects.get(pk="IB_KM_ASPIRATIONS"),
        type_id="PRESENTED",
        date="2026-12-08",
    )
    owner = Person.objects.get(email="owner@example.invalid")
    withdraw_events(owner, member.pk, [completion.pk])
    sign_in(client, "viewer@example.invalid")
    response = client.get(reverse("badges_member_detail", args=[member.pk]))
    assert completion not in response.context["completions"]
    remaining = list(response.context["completions"])
    assert remaining
    for event in remaining:
        assert escape(str(event.item)) in response.content.decode()
        assert (
            f'<time datetime="{event.date.isoformat()}">' in response.content.decode()
        )
    for query in ("", "?withdraw=1"):
        content = client.get(
            reverse("badges_member_detail", args=[member.pk]) + query
        ).content.decode()
        assert "Withdraw…" not in content
        assert ">Done</a>" not in content
        assert 'name="event"' not in content
    url = reverse("badges_withdraw", args=[member.pk])
    assert client.get(url).status_code == 403
    assert client.post(url, {"start": "1"}).status_code == 403
    with pytest.raises(NotAllowed):
        withdraw_events(
            Person.objects.get(email="viewer@example.invalid"),
            member.pk,
            [completion.pk],
        )
    with pytest.raises(NotAllowed):
        withdraw_events(
            Person.objects.get(email="viewer@example.invalid"),
            member.pk,
            [presentation.pk],
        )


def test_withdrawal_rejects_wrong_member_and_stale_confirmation(client, samples):
    member = Member.objects.get(pk="DD_00000004")
    completion, other = list(member.counting_completions()[:2])
    wrong = Member.objects.get(pk="CC_00000003").counting_completions().first()
    owner = Person.objects.get(email="owner@example.invalid")
    sign_in(client, "owner@example.invalid")
    url = reverse("badges_withdraw", args=[member.pk])
    page = reverse("badges_member_detail", args=[member.pk])
    for selected in (
        [],
        [completion.pk, wrong.pk],
        [completion.pk, "bad"],
        [completion.pk, completion.pk],
        [completion.pk, "9223372036854775808"],
    ):
        response = client.post(url, {"start": "1", "event": selected}, follow=True)
        assert response.redirect_chain[-1][0] == page
        assert (
            b"Choose at least one" in response.content
            if not selected
            else b"no longer available" in response.content
        )
        assert not Event.objects.filter(withdraws__in=[completion, other]).exists()
    confirmation = client.post(
        url, {"start": "1", "event": [completion.pk, other.pk]}
    ).url
    assert client.get(confirmation).status_code == 200
    withdraw_events(owner, member.pk, [completion.pk])
    response = client.post(confirmation, {"save": "1"}, follow=True)
    assert response.redirect_chain[-1][0] == page
    assert b"no longer available" in response.content
    assert Event.objects.filter(withdraws=completion).count() == 1
    assert not Event.objects.filter(withdraws=other).exists()
    with pytest.raises(Event.DoesNotExist):
        withdraw_events(owner, member.pk, [completion.pk, other.pk])
    assert not Event.objects.filter(withdraws=other).exists()
