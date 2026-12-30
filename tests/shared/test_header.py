import pytest
from django.conf import settings
from django.template import Context, Template
from django.template.loader import get_template
from django.test import override_settings
from django.utils.html import escape

pytestmark = pytest.mark.area_pages


def test_page_asset_blocks():
    template = Template(
        '{% extends "shared/base.html" %}{% load static %}'
        '{% block head %}<link rel="stylesheet" href="{% static "map/map.css" %}">'
        "{% endblock %}{% block scripts %}"
        '<script type="module" src="{% static "map/map.js" %}"></script>'
        "{% endblock %}"
    )
    content = template.render(Context())
    stylesheet = '<link rel="stylesheet" href="/static/map/map.css">'
    script = '<script type="module" src="/static/map/map.js"></script>'
    assert content.index("shared/htmx-2.0.8.min.js") < content.index(stylesheet)
    assert (
        content.index("<head>") < content.index(stylesheet) < content.index("</head>")
    )
    assert content.index("</main>") < content.index(script) < content.index("</body>")
    assert content.split(script, 1)[1].strip() == "</body>\n</html>"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("email", "level"),
    [("owner@example.invalid", "Owner"), ("viewer@example.invalid", "View only")],
)
def test_header_on_home_and_example(client, email, level):
    client.post("/dev/people/", {"email": email})
    for path in ("/", "/example/"):
        content = client.get(path).content.decode()
        assert (
            f'<a class="site-name" href="/">{escape(settings.APP_TITLE)}</a>' in content
        )
        assert f"Signed in as {email} ({level})" in content
        assert 'href="/example/"' in content


@pytest.mark.django_db
def test_app_nav_overrides_default_and_hides_owner_links(client, tmp_path, monkeypatch):
    app = tmp_path / "menu_test_app"
    templates = app / "templates"
    templates.mkdir(parents=True)
    (app / "__init__.py").write_text("")
    (templates / "nav.html").write_text(
        '<a href="/all/">Everyone</a>'
        '{% if person.level == "owner" %}<a href="/owner/">Owner link</a>{% endif %}'
    )
    other_app = tmp_path / "other_menu_test_app"
    (other_app / "templates").mkdir(parents=True)
    (other_app / "__init__.py").write_text("")
    (other_app / "templates" / "nav.html").write_text("Other menu")
    monkeypatch.syspath_prepend(str(tmp_path))

    with override_settings(INSTALLED_APPS=[]):
        assert get_template("nav.html").origin.name.endswith("shared/defaults/nav.html")
    with override_settings(
        INSTALLED_APPS=[
            "menu_test_app",
            "other_menu_test_app",
            *settings.INSTALLED_APPS,
        ]
    ):
        assert get_template("nav.html").origin.name == str(templates / "nav.html")
        for email, owner_link in (
            ("owner@example.invalid", True),
            ("viewer@example.invalid", False),
        ):
            client.post("/dev/people/", {"email": email})
            content = client.get("/").content.decode()
            assert 'href="/all/"' in content
            assert ('href="/owner/"' in content) is owner_link
            assert 'href="/example/"' in content


@pytest.mark.django_db
def test_header_without_signed_in_person(client):
    content = client.get("/dev/people/").content.decode()
    assert f'<a class="site-name" href="/">{escape(settings.APP_TITLE)}</a>' in content
    assert "Signed in as" not in content


@pytest.mark.django_db
def test_current_example_link_is_marked(client):
    client.post("/dev/people/", {"email": "owner@example.invalid"})
    content = client.get("/example/").content.decode()
    assert 'href="/example/" aria-current="page"' in content
