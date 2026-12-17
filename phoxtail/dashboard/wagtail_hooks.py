from django.utils.translation import gettext_lazy as _
from wagtail import hooks
from wagtail.admin.ui.components import Component
from wagtail.admin.viewsets.model import ModelViewSetGroup

from phoxtail.core.templatetags.phoxtail_admin_tags import HOMEPAGE_APPS_PANEL, admin_menu_links
from phoxtail.dashboard.registry import registry
from phoxtail.dashboard.viewsets import MenuViewSet


@hooks.register("register_admin_viewset")
class DashboardViewSetGroup(ModelViewSetGroup):
    """One home in the admin for everything an editor writes for the platform.

    A group rather than a lone menu item because the menu is the first of
    several — what sits at the edges of the dashboard is written here too.
    """

    menu_label = _("Platform")
    menu_icon = "dashboard"
    show_in_menu = True
    menu_order = 410
    items = (MenuViewSet,)


class AppsPanel(Component):
    """The apps' admin widgets on the admin homepage, those whose links the
    admin menu shows the user, drawn as the dashboard index draws its own."""

    name = HOMEPAGE_APPS_PANEL
    # Wagtail sorts the panels by it; core's homepage draws this one first.
    order = 50
    template_name = "phoxtail_dashboard/widgets/groups.html"

    class Media:
        css = {"all": ["phoxtail_dashboard/css/widgets.css"]}

    def __init__(self, groups):
        self.groups = groups

    def get_context_data(self, parent_context=None):
        return {"groups": self.groups}


@hooks.register("construct_homepage_panels")
def add_apps_panel(request, panels):
    # Only when the user is shown at least one widget: no empty section.
    groups = registry.get_admin_widget_groups(admin_menu_links(request))
    if groups:
        panels.append(AppsPanel(groups))
