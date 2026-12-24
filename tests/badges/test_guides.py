from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import pytest
from django.template.engine import Engine
from django.urls import reverse

from badges.guides import get_guide
from badges.models import Event, Item, Member, Theme
from shared.access.models import Person
from shared.actions import NotAllowed

pytestmark = [pytest.mark.area_badges, pytest.mark.django_db]

DRIVE = "https://drive.google.com/file/d/example_123/view"
PDF = "https://www.girlguiding.org.uk/resources/example.pdf"


@pytest.fixture
def catalogue():
    theme = Theme.objects.create(code="XX", name="Example", sort_order=99)
    uma = Item.objects.create(
        id="TEST_UMA",
        name="Example UMA",
        kind_id="UMA",
        theme=theme,
        guide_url=DRIVE,
        minutes=30,
    )
    sb = Item.objects.create(
        id="TEST_SB",
        name="Example Skills",
        kind_id="SB",
        theme=theme,
        stage=1,
        parts_needed=2,
        guide_url=DRIVE,
    )
    ib = Item.objects.create(
        id="TEST_IB",
        name="Example Interest",
        kind_id="IB",
        theme=theme,
        parts_needed=2,
        guide_url=PDF,
    )
    sbp = Item.objects.create(
        id="TEST_SBP", name="Skills part", kind_id="SBP", parent=sb, sort_order=1
    )
    ibp = Item.objects.create(
        id="TEST_IBP", name="Interest part", kind_id="IBP", parent=ib, sort_order=1
    )
    Item.objects.create(
        id="TEST_IBP2", name="Other part", kind_id="IBP", parent=ib, sort_order=2
    )
    return uma, sb, ib, sbp, ibp


def sign_in(client, role):
    session = client.session
    session["person_email"] = f"{role}@example.invalid"
    session.save()


def link(item):
    return reverse("badges_guide", args=[item.pk])


def test_guide_routes_for_both_roles_and_unsafe_urls(client, catalogue):
    uma, sb, ib, sbp, ibp = catalogue
    assert client.get(link(uma)).status_code == 302
    for role in ("owner", "viewer"):
        sign_in(client, role)
        for item in (uma, sb, sbp):
            response = client.get(link(item))
            assert response.status_code == 200
            assert (
                b'src="https://drive.google.com/file/d/example_123/preview"'
                in response.content
            )
            assert b'title="' in response.content
            assert DRIVE.encode() in response.content
            assert response.content.index(b"<iframe") < response.content.index(
                b"Open in Google Drive"
            )
        response = client.get(link(uma))
        assert b"Example \xc2\xb7 30 minutes" in response.content
        for item in (ib, ibp):
            response = client.get(link(item))
            assert response.status_code == 302
            assert response["Location"] == PDF
        assert client.get("/guide/not-found/").status_code == 404
        assert client.get("/guide/GAC/").status_code == 404
    uma.guide_url = "https://drive.google.com.attacker.invalid/file/d/test/view"
    uma.save()
    assert client.get(link(uma)).status_code == 404
    inactive = Person.objects.get(email="viewer@example.invalid")
    inactive.active = False
    with pytest.raises(NotAllowed):
        get_guide(inactive, uma.pk)


def test_drive_resource_key_is_kept_in_view_and_preview(client, catalogue):
    uma = catalogue[0]
    uma.guide_url = "https://drive.google.com/file/d/view/view?resourcekey=0-fake_key"
    uma.save()
    sign_in(client, "viewer")
    content = client.get(link(uma)).content.decode()
    assert (
        'src="https://drive.google.com/file/d/view/preview?resourcekey=0-fake_key"'
        in content
    )
    assert f'href="{uma.guide_url}"' in content


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_catalogue_guide_visibility_and_new_tab_accessibility(client, catalogue, role):
    uma, sb, ib, sbp, ibp = catalogue
    sign_in(client, role)
    content = client.get("/catalogue/").content.decode()
    for item in (ib, ibp):
        assert f'href="{PDF}" target="_blank" rel="noopener"' in content
    assert "(opens in a new tab)" in content
    for item in (uma, sb):
        assert (f'href="{link(item)}"' in content) == (role == "owner")
    assert f'href="{link(sbp)}"' not in content


class LabelsAndLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_label = 0
        self.link_in_label = False
        self.in_summary = 0
        self.link_in_summary = False

    def handle_starttag(self, tag, attrs):
        if tag == "label":
            self.in_label += 1
        if tag == "a" and self.in_label:
            self.link_in_label = True
        if tag == "summary":
            self.in_summary += 1
        if tag == "a" and self.in_summary:
            self.link_in_summary = True

    def handle_endtag(self, tag):
        if tag == "label":
            self.in_label -= 1
        if tag == "summary":
            self.in_summary -= 1


def test_catalogue_and_record_part_links_identify_parent(client, catalogue):
    _, _, _, sbp, ibp = catalogue
    sbp.name = ibp.name = ""
    sbp.save()
    ibp.save()
    sign_in(client, "owner")
    content = client.get("/catalogue/").content.decode()
    parser = LabelsAndLinks()
    parser.feed(content)
    assert not parser.link_in_summary
    for url in ("/catalogue/", "/record/"):
        content = client.get(url).content.decode()
        assert " — Example Skills, Stage 1</span>" in content
        assert " — Example Interest</span>" in content


def test_catalogue_reuses_compiled_guide_template(client, catalogue, monkeypatch):
    calls = []
    original = Engine.get_template

    def track(engine, name):
        if name == "badges/guide_link.html":
            calls.append(name)
        return original(engine, name)

    monkeypatch.setattr(Engine, "get_template", track)
    sign_in(client, "owner")
    assert client.get("/catalogue/").status_code == 200
    assert len(calls) == 1


def test_record_and_withdraw_controls_keep_links_outside_labels(client, catalogue):
    uma, _, _, _, ibp = catalogue
    member = Member.objects.create(id="ZZ_12345678")
    Event.objects.create(
        member=member, item=ibp, type_id="COMPLETED", date=date(2026, 1, 1)
    )
    sign_in(client, "owner")
    for url, params in [
        ("/record/", {"item": uma.pk}),
        (f"/members/{member.pk}/", {"withdraw": "1"}),
    ]:
        content = client.get(url, params).content.decode()
        parser = LabelsAndLinks()
        parser.feed(content)
        assert not parser.link_in_label
        assert ">Guide<span" in content
    assert link(uma) in client.get("/record/").content.decode()


@pytest.mark.parametrize("role", ["owner", "viewer"])
def test_progress_reports_and_withdrawals_show_guides(client, catalogue, role):
    _, sb, _, sbp, ibp = catalogue
    member = Member.objects.create(id="ZZ_12345678")
    for item in (sbp, ibp):
        Event.objects.create(
            member=member, item=item, type_id="COMPLETED", date=date(2026, 1, 1)
        )
    sign_in(client, role)
    content = client.get(f"/members/{member.pk}/").content.decode()
    assert f'href="{PDF}"' in content
    assert (f'href="{link(sb)}"' in content) == (role == "owner")
    assert f'href="{link(sbp)}"' not in content
    assert '<span class="guide-print-name">Example Interest</span>' in content
    assert 'aria-label="Example Interest: 1 of 2 done"' in content
    assert 'aria-label="Part 1, done: Interest part, Done 01 Jan 26"' in content
    assert 'aria-label="Example Skills: 1 of 2 done"' in content
    assert 'aria-label="Part 1, done: Skills part, Done 01 Jan 26"' in content
    report = client.get(f"/members/{member.pk}/report/").content.decode()
    assert PDF not in report and link(sb) not in report
    assert "Example Interest" in report and "Interest part" in report
    if role == "owner":
        completion = Event.objects.filter(member=member, item=ibp).first()
        Event.objects.create(
            member=member,
            item=ibp,
            type_id="WITHDRAWN",
            date=date(2026, 1, 2),
            withdraws=completion,
        )
        content = client.get("/withdrawals/").content.decode()
        assert f'href="{PDF}"' in content


def test_print_styles_show_plain_names_and_hide_links():
    css = Path("badges/static/app.css").read_text()
    print_styles = css.rsplit("@media print", 1)[1]
    assert ".guide-print-name" in print_styles and "display: inline" in print_styles
    assert "a.guide-screen-link" in print_styles and "display: none" in print_styles
