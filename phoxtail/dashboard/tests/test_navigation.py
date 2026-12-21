"""The dashboard's chrome below the sidebar's breakpoint: a top bar that
holds who is signed in and their menu, and the dock whose More sheet holds
the site's menu. The navigation's look is core's."""

import re

import pytest
from django.template.loader import render_to_string

pytestmark = [pytest.mark.django_db, pytest.mark.urls("phoxtail.dashboard.tests.chrome_urls")]


@pytest.fixture
def member(django_user_model):
    return django_user_model.objects.create_user(
        username="member", email="member@example.com", password="x", first_name="Ada", last_name="Lovelace"
    )


def _render(template, rf, user, **context):
    request = rf.get("/")
    request.user = user
    return render_to_string(template, {"request": request, "user": user, **context}, request=request)


def test_the_top_bar_holds_the_account_menu(rf, member):
    html = _render("phoxtail_dashboard/navigation/topbar.html", rf, member)

    assert 'id="dash-account-menu"' in html
    assert "Ada Lovelace" in html
    assert "Sign out" in html


def test_the_account_menu_leads_to_the_site_while_its_home_is_live(rf, member):
    from wagtail.models import Site

    assert "Site" in _render("phoxtail_dashboard/navigation/topbar.html", rf, member)

    Site.objects.get(is_default_site=True).root_page.unpublish()
    assert "Site" not in _render("phoxtail_dashboard/navigation/topbar.html", rf, member)


def test_the_account_menu_offers_the_admin_only_to_those_who_may_enter_it(rf, member):
    html = _render("phoxtail_dashboard/navigation/account_items.html", rf, member)

    assert "Admin" not in html


def test_someone_who_may_enter_the_admin_is_offered_it(rf, member):
    from django.contrib.auth.models import Permission

    member.user_permissions.add(Permission.objects.get(codename="access_admin"))
    html = _render("phoxtail_dashboard/navigation/account_items.html", rf, member)

    assert "Admin" in html


def test_the_page_loads_cores_navigation_before_its_own(rf, member):
    html = _render("phoxtail_dashboard/base.html", rf, member)

    assert html.index("phoxtail_core/css/components/navigation.css") < html.index(
        "phoxtail_dashboard/css/dashboard.css"
    )


def test_the_page_carries_the_theme_the_member_saved(rf, member):
    from wagtail.users.models import UserProfile

    profile = UserProfile.get_for_user(member)
    profile.theme = "dark"
    profile.save()
    member.refresh_from_db()

    assert re.search(r'<html lang="[^"]+" data-phx-theme="dark">', _render("phoxtail_dashboard/base.html", rf, member))


def _site_menu(*entries):
    from wagtail.models import Locale, Site

    from phoxtail.dashboard.models import Menu

    site = Site.objects.get(is_default_site=True)
    return Menu.objects.create(site=site, locale=Locale.get_default(), items=list(entries))


def test_the_more_sheet_holds_the_sites_menu(rf, member):
    menu = _site_menu({"type": "external_link", "value": {"url": "https://example.com", "label": "Elsewhere"}})
    html = _render("phoxtail_dashboard/navigation/dock.html", rf, member, dashboard_dock={}, dashboard_menu=menu)

    sheet = html[html.index('id="dock-sheet"') : html.index("<nav")]
    assert "Elsewhere" in sheet
    assert 'id="dock-more-btn"' in html


def test_the_more_sheet_ends_with_the_account_so_more_is_always_there(rf, member):
    html = _render("phoxtail_dashboard/navigation/dock.html", rf, member, dashboard_dock={})

    sheet = html[html.index('id="dock-sheet"') : html.index("<nav")]
    assert "Account" in sheet
    assert "Sign out" in sheet
    assert "Admin" not in sheet
    assert "Portal" not in sheet
    assert "Dashboard" in sheet
    assert re.findall(r'class="phx-nav-label">([^<]+)<', sheet)[-2:] == ["Account", "Sign out"]
    assert 'id="dock-more-btn"' in html


def test_the_dock_shows_short_labels_and_the_sheet_full_ones(rf, member):
    from phoxtail.dashboard.registry import DashboardNavItem

    short = DashboardNavItem(label="Your bookings", url_name="users:account", icon="event", short_label="Bookings")
    center = DashboardNavItem(label="Home page", url_name="users:account", icon="event")
    dock = {"left": [short], "center": center, "right": []}
    html = _render(
        "phoxtail_dashboard/navigation/dock.html", rf, member, dashboard_dock=dock, dashboard_nav_items=[short]
    )

    sheet, bar = html.split("<nav", 1)
    assert "Bookings" in bar and "Your bookings" not in bar
    assert "Your bookings" in sheet and ">Bookings<" not in sheet


@pytest.fixture
def staff(django_user_model):
    from django.contrib.auth.models import Permission

    user = django_user_model.objects.create_user(username="staff", email="staff@example.com", password="x")
    user.user_permissions.add(Permission.objects.get(codename="access_admin"))
    return user


def _labels(html):
    return [label.strip() for label in re.findall(r'class="phx-nav-label">([^<]+)<', html) if label.strip()]


def test_the_menu_sheet_ends_with_the_platform_then_the_language_and_the_account(rf, staff, settings):
    from django.utils import translation

    settings.LANGUAGES = [("en", "English"), ("el", "Ελληνικά")]
    with translation.override("en"):
        html = _render("phoxtail_dashboard/navigation/dock.html", rf, staff, dashboard_dock={})
    sheet = html[html.index('class="phx-nav-separator"') : html.index("<nav")]

    assert _labels(sheet) == ["Dashboard", "Admin Portal", "Site", "English", "Account", "Sign out"]
    assert 'action="/i18n/setlang/"' in sheet


@pytest.mark.parametrize("template", ["sidebar.html", "topbar.html"])
def test_the_logo_leads_to_the_dashboard(rf, member, template):
    """The link the logo is given; the image itself shows only once a site sets one."""
    from django.test.signals import template_rendered
    from django.urls import reverse

    links = []

    def record(sender, template, context, **kwargs):
        if template.name == "phoxtail_cms/brand.html":
            links.append(context["href"])

    template_rendered.connect(record)
    try:
        _render(f"phoxtail_dashboard/navigation/{template}", rf, member)
    finally:
        template_rendered.disconnect(record)
    assert links == [reverse("dashboard:index")]
