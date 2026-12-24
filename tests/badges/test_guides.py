from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import pytest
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

    def handle_starttag(self, tag, attrs):
        if tag == "label":
            self.in_label += 1
        if tag == "a" and self.in_label:
            self.link_in_label = True

    def handle_endtag(self, tag):
        if tag == "label":
            self.in_label -= 1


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
    assert ".guide-screen-link" in print_styles and "display: none" in print_styles
