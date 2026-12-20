"""The admin's chrome: its sidebar and dock draw Wagtail's menu for the
user, and its homepage draws core's parts."""

import re

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.messages.storage.fallback import FallbackStorage
from wagtail.admin.menu import admin_menu
from wagtail.admin.views.home import HomeView

from phoxtail.core.templatetags.phoxtail_admin_tags import _item, admin_sidebar


@pytest.fixture
def admin_site(settings):
    settings.WAGTAIL_SITE_NAME = "Test"
    settings.ROOT_URLCONF = "phoxtail.core.tests.admin_urls"


def _request(rf, user, path="/admin/"):
    request = rf.get(path)
    request.user = user
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


@pytest.fixture
def superuser(django_user_model):
    return django_user_model.objects.create_superuser(username="admin", email="admin@example.com", password="x")


@pytest.fixture
def editor(django_user_model):
    """Into the admin, and nothing more."""
    user = django_user_model.objects.create_user(username="editor", email="editor@example.com", password="x")
    group = Group.objects.create(name="Admin only")
    group.permissions.add(Permission.objects.get(codename="access_admin"))
    user.groups.add(group)
    return user


def test_an_item_writes_its_attributes_once_and_safely():
    class Component:
        name = "x"
        label = "X"
        url = "/admin/x/"
        icon_name = "cog"
        menu_items = []
        attrs = {"data-said": 'he said "hi" <b>', "data-on": True, "data-off": False}

    assert str(_item(Component())["attrs"]) == ' data-said="he said &quot;hi&quot; &lt;b&gt;" data-on'


def _editor(django_user_model, name, *grant):
    """A user who may enter the admin, plus what ``grant`` gives their group."""
    user = django_user_model.objects.create_user(username=name, email=f"{name}@example.com", password="x")
    group = Group.objects.create(name=name)
    group.permissions.add(Permission.objects.get(codename="access_admin"))
    for give in grant:
        give(group)
    user.groups.add(group)
    return user


def _pages(group):
    from wagtail.models import GroupPagePermission, Page

    GroupPagePermission.objects.create(
        group=group, page=Page.get_first_root_node(), permission=Permission.objects.get(codename="change_page")
    )


def _images(group):
    from wagtail.models import Collection, GroupCollectionPermission

    GroupCollectionPermission.objects.create(
        group=group,
        collection=Collection.get_first_root_node(),
        permission=Permission.objects.get(codename="add_image"),
    )


def _wagtail_links(components):
    for component in components:
        if getattr(component, "menu_items", None):
            yield from _wagtail_links(component.menu_items)
        elif getattr(component, "url", ""):
            yield component.url


def _drawn_links(html):
    """The menu's links as drawn: the main menu's nav and its submenu cards
    (sidebar), or the Menu sheet's groups and rows (dock), without the
    footer's fixed rows."""
    from django.urls import reverse
    from wagtail.models import Site

    fixed = {reverse("wagtailadmin_account"), reverse("wagtailadmin_home")}
    # View site: the site's own address, outside the admin's menu.
    fixed |= {site.root_url for site in Site.objects.all()}
    return {href for href in re.findall(r'<a href="([^"]+)"', html) if href not in fixed}


@pytest.mark.django_db
@pytest.mark.usefixtures("admin_site")
class TestSidebarRows:
    @pytest.mark.parametrize("grant", [(), (_pages,), (_images,)], ids=["admin-only", "pages", "images"])
    def test_the_sidebar_and_the_dock_draw_wagtails_menu_for_the_user(self, rf, django_user_model, grant):
        from django.template.loader import render_to_string

        user = _editor(django_user_model, "editor", *grant)
        request = _request(rf, user)
        nav = admin_sidebar({"request": request})
        expected = set(_wagtail_links(admin_menu.render_component(request)))
        if nav["search"]:
            expected.add(nav["search"]["url"])

        for template in ("phoxtail_core/admin/sidebar.html", "phoxtail_core/admin/dock.html"):
            html = render_to_string(template, {"nav": nav, "request": request, "user": user})
            assert _drawn_links(html) == expected, template

    def test_the_superusers_menu_is_drawn_whole(self, rf, superuser):
        from django.template.loader import render_to_string

        request = _request(rf, superuser)
        nav = admin_sidebar({"request": request})
        html = render_to_string("phoxtail_core/admin/sidebar.html", {"nav": nav, "request": request})

        assert set(_wagtail_links(admin_menu.render_component(request))) <= _drawn_links(html)

    def test_a_user_who_may_not_edit_pages_gets_no_pages_row_nor_search(self, rf, editor):
        nav = admin_sidebar({"request": _request(rf, editor)})

        assert "explorer" not in [item["name"] for item in nav["items"]]
        assert nav["search"] is None

    def test_an_images_only_user_searches_images(self, rf, django_user_model):
        from django.urls import reverse

        nav = admin_sidebar({"request": _request(rf, _editor(django_user_model, "imager", _images))})

        assert nav["search"]["url"] == reverse("wagtailimages:index")

    def test_the_longest_matching_row_is_current(self, rf, superuser):
        nav = admin_sidebar({"request": _request(rf, superuser, "/admin/pages/2/")})

        current = [item["name"] for item in nav["items"] if item["active"]]
        assert current == ["explorer"]


@pytest.mark.django_db
@pytest.mark.usefixtures("admin_site")
def test_the_homepage_draws_cores_parts(rf, superuser):
    response = HomeView.as_view()(_request(rf, superuser))
    html = response.render().content.decode()

    for part in ("phx-admin-sidebar", "phx-admin-dock", "phx-account", "phx-home-overview", "phx-chips"):
        assert part in html
    assert "phoxtail_core/css/components/navigation.css" in html
    assert "static/phoxtail_dashboard/" not in html


def _dock_labels(html):
    nav = html[html.index('<nav class="phx-dock') :]
    return re.findall(r'class="phx-dock__label">([^<]+)<', nav)


@pytest.mark.django_db
class TestDock:
    @pytest.fixture(autouse=True)
    def _urls(self, settings):
        settings.WAGTAIL_SITE_NAME = "Test"
        settings.ROOT_URLCONF = "phoxtail.core.tests.admin_dock_urls"

    def _render(self, rf, user):
        from django.template.loader import render_to_string

        request = _request(rf, user)
        nav = admin_sidebar({"request": request})
        return render_to_string("phoxtail_core/admin/dock.html", {"nav": nav, "user": user}, request=request)

    def test_the_dock_holds_pages_the_dashboard_and_the_menu(self, rf, superuser):
        assert _dock_labels(self._render(rf, superuser)) == ["Pages", "Dashboard", "Menu"]

    def test_the_sheet_leads_to_the_portal_with_its_icon(self, rf, superuser):
        from django.urls import reverse

        html = self._render(rf, superuser)
        sheet = html[html.index('id="phx-admin-dock-sheet"') : html.index('<nav class="phx-dock')]
        portal = sheet[sheet.index(f'href="{reverse("dashboard:index")}"') :]
        assert portal.index('id="icon-door-open"') < portal.index("Portal") < portal.index("</a>")

    def test_the_sheet_ends_with_the_three_sides_and_the_account(self, rf, superuser):
        html = self._render(rf, superuser)
        footer = html[html.index('class="phx-nav-separator"') : html.index('<nav class="phx-dock')]
        labels = re.findall(r'class="phx-nav-label">([^<]+)<', footer)
        assert labels == ["Dashboard", "Public Portal", "Site", "Account", "Sign out"]

    def test_no_site_row_while_the_sites_home_is_not_live(self, rf, superuser):
        from wagtail.models import Site

        Site.objects.get(is_default_site=True).root_page.unpublish()
        html = self._render(rf, superuser)
        footer = html[html.index('class="phx-nav-separator"') : html.index('<nav class="phx-dock')]
        assert re.findall(r'class="phx-nav-label">([^<]+)<', footer) == [
            "Dashboard",
            "Public Portal",
            "Account",
            "Sign out",
        ]


def test_the_account_menu_leaves_the_profile_to_the_portal(rf, superuser, settings):
    from django.template.loader import render_to_string

    settings.ROOT_URLCONF = "phoxtail.core.tests.admin_dock_urls"
    html = render_to_string("phoxtail_core/admin/account_items.html", {"request": _request(rf, superuser)})
    assert "Profile" not in html
    assert "Account" in html


def _admin_css():
    from django.contrib.staticfiles import finders

    with open(finders.find("phoxtail_core/css/wagtailadmin/base.css")) as css:
        return css.read()


def test_a_clicked_link_shows_no_dotted_line_and_the_keyboard_keeps_its_ring():
    """Wagtail dots every focused link (a:focus); only the pointer's focus
    gives it up, so the keyboard's ring (:focus-visible) stays."""
    assert re.search(r"a:focus:not\(:focus-visible\)\s*\{\s*outline:\s*none;", _admin_css())


def test_a_tab_draws_one_ring():
    """A tab rings itself inside its strip; Wagtail's ring gives way."""
    assert re.search(r"\.phx-tabs__tab:focus-visible\s*\{\s*outline:\s*none !important;", _admin_css())
