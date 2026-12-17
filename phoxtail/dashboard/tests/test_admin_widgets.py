"""Widgets and who sees them: an admin widget follows the admin menu's link
it names; a dashboard widget asks the permissions it names."""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.messages.storage.fallback import FallbackStorage
from wagtail.admin.views.home import HomeView

from phoxtail.core.templatetags.phoxtail_admin_tags import HOMEPAGE_APPS_PANEL, admin_menu_links, homepage_panels
from phoxtail.dashboard.registry import DashboardModule, DashboardRegistry, DashboardWidget, registry


@pytest.fixture
def admin_site(settings):
    settings.WAGTAIL_SITE_NAME = "Test"
    settings.ROOT_URLCONF = "phoxtail.core.tests.admin_urls"


def _user(django_user_model, name, *codenames):
    """A user in a group holding the given permissions."""
    user = django_user_model.objects.create_user(username=name, email=f"{name}@example.com", password="x")
    group = Group.objects.create(name=name)
    group.permissions.add(*Permission.objects.filter(codename__in=codenames))
    user.groups.add(group)
    return user


def _request(rf, user):
    request = rf.get("/admin/")
    request.user = user
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def _registry():
    """Images is in Wagtail's menu for whoever may use images; the
    admin's own home is in no menu."""
    reg = DashboardRegistry()
    module = DashboardModule("booking", verbose_name="Booking", icon="calendar_month")
    module.add_admin_widget(name="images", url_name="wagtailimages:index", description="Tile images")
    module.add_admin_widget(name="home", url_name="wagtailadmin_home", description="Tile home")
    module.add_admin_widget(name="gone", url_name="no_such_view", description="Tile gone")
    # The front dashboard's widgets stay off the admin homepage.
    module.add_widget(name="front", title="Tile front", url_name="wagtailadmin_home")
    reg.register(module)
    return reg


@pytest.mark.django_db
@pytest.mark.usefixtures("admin_site")
def test_an_admin_widget_takes_its_menu_links_title_icon_and_url(rf, django_user_model):
    user = django_user_model.objects.create_superuser(username="admin", email="admin@example.com", password="x")

    (group,) = _registry().get_admin_widget_groups(admin_menu_links(_request(rf, user)))

    assert group["title"] == "Booking"
    (widget,) = group["widgets"]
    assert (widget["title"], widget["icon"], widget["url"]) == ("Images", "image", "/admin/images/")


@pytest.mark.django_db
@pytest.mark.usefixtures("admin_site")
def test_an_admin_widget_hides_with_its_menu_link(rf, django_user_model):
    user = _user(django_user_model, "editor", "access_admin")

    assert _registry().get_admin_widget_groups(admin_menu_links(_request(rf, user))) == []


@pytest.mark.django_db
@pytest.mark.usefixtures("admin_site")
def test_the_homepage_draws_the_widgets_before_content(rf, django_user_model):
    from django.utils import timezone
    from wagtail.models import Page

    user = django_user_model.objects.create_superuser(username="admin", email="admin@example.com", password="x")
    # A page the user locked fills the Content section.
    page = Page.objects.get(depth=1).add_child(instance=Page(title="Locked", slug="locked"))
    page.locked, page.locked_by, page.locked_at = True, user, timezone.now()
    page.save()

    with patch("phoxtail.dashboard.wagtail_hooks.registry", _registry()):
        html = HomeView.as_view()(_request(rf, user)).render().content.decode()

    heading = html[html.index('id="widget-group-1"') : html.index("</h2>", html.index('id="widget-group-1"'))]
    assert 'id="icon-calendar-month"' in heading and "Booking" in heading
    assert "Tile images" in html
    assert "Tile home" not in html and "Tile gone" not in html and "Tile front" not in html
    assert "phoxtail_dashboard/css/widgets.css" in html
    assert html.index('id="widget-group-1"') < html.index('id="content-heading"')


@pytest.mark.django_db
@pytest.mark.usefixtures("admin_site")
def test_no_section_without_a_widget_to_show(rf, django_user_model):
    user = _user(django_user_model, "editor", "access_admin")

    with patch("phoxtail.dashboard.wagtail_hooks.registry", _registry()):
        html = HomeView.as_view()(_request(rf, user)).render().content.decode()

    assert "widget-group" not in html
    assert "widgets.css" not in html


def test_core_draws_the_apps_panel_before_the_content_panels():
    class Panel:
        def __init__(self, name):
            self.name = name

    groups = homepage_panels([Panel("recent_edits"), Panel("other"), Panel(HOMEPAGE_APPS_PANEL)])

    assert [[panel.name for panel in groups[key]] for key in ("apps", "content", "others")] == [
        [HOMEPAGE_APPS_PANEL],
        ["recent_edits"],
        ["other"],
    ]


def test_an_admin_widget_can_be_removed_by_name():
    module = DashboardModule("booking")
    module.add_admin_widget(name="images", url_name="wagtailimages:index")

    module.remove_admin_widget("images")

    assert module._admin_widgets == []
    with pytest.raises(KeyError):
        module.remove_admin_widget("images")
    with pytest.raises(ValueError):
        module.remove_admin_widget("")


@pytest.mark.parametrize("permissions", ["wagtailadmin.access_admin", ("access_admin",)])
def test_permissions_must_be_full_names_in_a_tuple(permissions):
    with pytest.raises(ValueError, match="app_label.codename"):
        DashboardWidget(name="x", title="X", url_name="wagtailadmin_home", permissions=permissions)


@pytest.mark.django_db
def test_the_dashboards_admin_widget_is_for_admin_users_only(django_user_model):
    (widget,) = [widget for widget in registry.get_module("users")._widgets if widget.name == "admin"]

    assert not widget.is_shown(_user(django_user_model, "member"))
    assert widget.is_shown(_user(django_user_model, "editor", "access_admin"))


@pytest.mark.django_db
@pytest.mark.usefixtures("admin_site")
def test_an_admin_widget_shows_to_a_limited_user_the_menu_shows_its_link(rf, django_user_model):
    from wagtail.models import Collection, GroupCollectionPermission

    user = _user(django_user_model, "imager", "access_admin")
    GroupCollectionPermission.objects.create(
        group=user.groups.get(),
        collection=Collection.get_first_root_node(),
        permission=Permission.objects.get(codename="add_image"),
    )

    (group,) = _registry().get_admin_widget_groups(admin_menu_links(_request(rf, user)))

    assert [widget["name"] for widget in group["widgets"]] == ["images"]


@pytest.mark.django_db
def test_the_dashboard_leaves_out_widgets_a_user_may_not_see(django_user_model):
    reg = DashboardRegistry()
    module = DashboardModule("users", verbose_name="Account")
    module.add_widget(
        name="admin", title="Admin", url_name="wagtailadmin_home", permissions=("wagtailadmin.access_admin",)
    )
    module.add_widget(name="profile", title="Profile", url_name="wagtailadmin_home")
    reg.register(module)

    (member,) = reg.get_widget_groups(_user(django_user_model, "member"))
    (editor,) = reg.get_widget_groups(_user(django_user_model, "editor", "access_admin"))

    assert [widget.name for widget in member["widgets"]] == ["profile"]
    assert [widget.name for widget in editor["widgets"]] == ["admin", "profile"]


@pytest.mark.usefixtures("admin_site")
def test_an_admin_widget_naming_an_unknown_url_is_logged(caplog):
    _registry().get_admin_widget_groups([])

    assert "Admin widget 'gone' names an unknown url 'no_such_view'" in caplog.text
