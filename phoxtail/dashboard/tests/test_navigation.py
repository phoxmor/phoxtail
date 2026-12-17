"""The dashboard's chrome below the sidebar's breakpoint: a top bar that
holds who is signed in and their menu, and the dock whose More sheet holds
the site's menu. The navigation's look is core's."""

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


def _site_menu(*entries):
    from wagtail.models import Locale, Site

    from phoxtail.dashboard.models import Menu

    site = Site.objects.get(is_default_site=True)
    return Menu.objects.create(site=site, locale=Locale.get_default(), items=list(entries))


def test_the_more_sheet_holds_the_sites_menu(rf, member):
    menu = _site_menu({"type": "external_link", "value": {"url": "https://example.com", "label": "Elsewhere"}})
    html = _render(
        "phoxtail_dashboard/navigation/dock.html", rf, member, dashboard_dock={"overflow": []}, dashboard_menu=menu
    )

    sheet = html[html.index('id="dock-sheet"') : html.index("<nav")]
    assert "Elsewhere" in sheet
    assert 'id="dock-more-btn"' in html


def test_with_nothing_for_the_sheet_there_is_no_more_button(rf, member):
    html = _render("phoxtail_dashboard/navigation/dock.html", rf, member, dashboard_dock={"overflow": []})

    assert 'id="dock-more-btn"' not in html
