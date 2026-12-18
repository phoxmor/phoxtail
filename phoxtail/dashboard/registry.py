import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from django.urls import NoReverseMatch, reverse

logger = logging.getLogger(__name__)


@dataclass
class DashboardNavItem:
    label: str
    url_name: str
    icon: str
    order: int = 100
    mobile: bool = True
    center: bool = False
    # The dock's narrow slots show this when set; everywhere else shows label.
    short_label: str = ""

    @property
    def dock_label(self):
        return self.short_label or self.label


DEFAULT_WIDGET_TEMPLATE = "phoxtail_dashboard/widgets/widget.html"


@dataclass
class DashboardWidget:
    """A card on the dashboard index, advertising one of a module's views.

    The default template renders ``title``/``description``/``icon`` as a link
    to ``url_name``, so the common case needs no template of its own and no
    per-request work. Passing ``template_name`` opts out: a widget that draws
    something the default card cannot may also pass a ``context_function``,
    whose return value is merged into that template's context.

    ``name`` identifies the widget within its module so a site can drop or
    replace it (see ``DashboardModule.remove_widget``).

    ``title`` and ``description`` are read at import time (a module's
    ``dashboard.py`` runs during autodiscovery, before any request has a
    locale), so translated values must be lazy.
    """

    name: str = ""
    title: str = ""
    description: str = ""
    icon: str = ""
    url_name: str = ""
    template_name: str = DEFAULT_WIDGET_TEMPLATE
    context_function: Callable | None = None
    order: int = 100
    css_files: list = field(default_factory=list)
    permissions: tuple = ()

    def is_shown(self, user):
        """Whether ``user`` may see the widget: ``permissions`` are Django
        permission names (``app_label.codename``), all of which the user
        needs, as ``user.has_perms`` checks them (a widget leading to a view
        that refuses some users names what that view asks)."""
        return user.has_perms(self.permissions)

    def __post_init__(self):
        # A lone name passed as a string would be checked letter by letter,
        # and a name without its app label matches nothing: either hides the
        # widget from everyone but superusers, without a word.
        if isinstance(self.permissions, str) or any(name.count(".") != 1 for name in self.permissions):
            raise ValueError(
                f"Dashboard widget '{self.name or self.title}' takes its permissions as a tuple of "
                "'app_label.codename' names."
            )
        # The default template links the whole card, so a missing url_name
        # would raise NoReverseMatch at render time and take the dashboard
        # down for every user. Fail at import instead.
        if self.template_name == DEFAULT_WIDGET_TEMPLATE and not self.url_name:
            raise ValueError(f"Dashboard widget '{self.name or self.title}' needs a url_name.")


ADMIN_WIDGET_TEMPLATE = "phoxtail_dashboard/widgets/admin_widget.html"


@dataclass
class AdminWidget:
    """A card on the Wagtail admin's homepage for one of the admin menu's
    links, drawn as a dashboard widget.

    It names the link by ``url_name`` and adds only a ``description``: its
    title, icon and who sees it are the menu item's (Wagtail's
    register_admin_menu_item or a viewset's), so the card cannot drift from
    the menu; a user who is not shown the link is not shown the card.
    ``description`` is read at import time, so a translated one must be
    lazy, as a ``DashboardWidget``'s.
    """

    name: str
    url_name: str
    description: str = ""
    order: int = 100


class DashboardModule:
    """One app's contribution to the dashboard: nav items, widgets and URLs,
    and the widgets it puts on the Wagtail admin's homepage.

    ``verbose_name`` is what the index prints above the module's widgets. It
    defaults to a readable form of ``app_name``, which is right often enough
    that most modules never set it — but a module whose key is an internal
    slug, or one that wants a translated heading, passes its own (lazily, as
    ``dashboard.py`` is imported before any request has a locale).
    """

    def __init__(self, app_name, url_prefix="", url_patterns=None, verbose_name=None, icon=""):
        self.app_name = app_name
        # Leads the module's heading over its widgets: one of core's icons,
        # named as a widget's icon is.
        self.icon = icon
        self.verbose_name = verbose_name or app_name.replace("_", " ").replace("-", " ").title()
        self.url_prefix = url_prefix
        self.url_patterns = url_patterns or []
        self._nav_items = []
        self._widgets = []
        self._admin_widgets = []

    def add_nav_item(self, **kwargs):
        self._nav_items.append(DashboardNavItem(**kwargs))

    def add_widget(self, **kwargs):
        self._widgets.append(DashboardWidget(**kwargs))

    def add_admin_widget(self, **kwargs):
        """A card for the Wagtail admin's homepage (``AdminWidget``)."""
        self._admin_widgets.append(AdminWidget(**kwargs))

    def remove_admin_widget(self, name):
        """Drop one of this module's admin widgets by name, as
        ``remove_widget`` drops a widget."""
        if not name:
            raise ValueError("remove_admin_widget needs a widget name.")
        before = len(self._admin_widgets)
        self._admin_widgets = [widget for widget in self._admin_widgets if widget.name != name]
        if len(self._admin_widgets) == before:
            raise KeyError(f"Dashboard module '{self.app_name}' has no admin widget named '{name}'.")

    def remove_widget(self, name):
        """Drop one of this module's widgets by name.

        A site removes another app's widget from its own ``dashboard.py``,
        which autodiscovery imports after that app's — so the site app must
        come later in INSTALLED_APPS.
        """
        if not name:
            raise ValueError("remove_widget needs a widget name.")
        before = len(self._widgets)
        self._widgets = [widget for widget in self._widgets if widget.name != name]
        if len(self._widgets) == before:
            raise KeyError(f"Dashboard module '{self.app_name}' has no widget named '{name}'.")

    def remove_nav_item(self, url_name):
        """Drop one of this module's nav items by its url name.

        Not by label: labels are translated, so the same item reads
        differently in every language.
        """
        before = len(self._nav_items)
        self._nav_items = [item for item in self._nav_items if item.url_name != url_name]
        if len(self._nav_items) == before:
            raise KeyError(f"Dashboard module '{self.app_name}' has no nav item for url name '{url_name}'.")


class DashboardRegistry:
    def __init__(self):
        self._modules = {}

    def register(self, module):
        if module.app_name in self._modules:
            raise ValueError(f"Dashboard module '{module.app_name}' is already registered.")
        self._modules[module.app_name] = module

    def unregister(self, app_name):
        """Remove a whole module — nav items, widgets and URLs alike.

        The escape hatch for a site that wants to replace an app's dashboard
        contribution wholesale rather than amend it.
        """
        try:
            del self._modules[app_name]
        except KeyError:
            raise KeyError(f"Dashboard module '{app_name}' is not registered.") from None

    def get_module(self, app_name):
        """Return a registered module so a site can amend it."""
        try:
            return self._modules[app_name]
        except KeyError:
            raise KeyError(f"Dashboard module '{app_name}' is not registered.") from None

    def get_nav_items(self):
        items = []
        for module in self._modules.values():
            items.extend(module._nav_items)
        return sorted(items, key=lambda x: x.order)

    def get_mobile_nav_items(self):
        items = []
        for module in self._modules.values():
            items.extend(item for item in module._nav_items if item.mobile)
        return sorted(items, key=lambda x: x.order)

    def get_url_patterns(self):
        return [(module.url_prefix, module.url_patterns) for module in self._modules.values() if module.url_patterns]

    def get_widgets(self):
        widgets = []
        for module in self._modules.values():
            widgets.extend(module._widgets)
        return sorted(widgets, key=lambda x: x.order)

    def get_widget_groups(self, user):
        """The dashboard's widgets that ``user`` may see, under their
        module's heading; a module with none is left out.

        Groups are ordered by the first widget each contains, so a module
        places itself on the page through the same ``order`` its widgets
        already use — there is no second ordering to keep in sync.
        """
        groups = []
        for module in self._modules.values():
            widgets = sorted((widget for widget in module._widgets if widget.is_shown(user)), key=lambda x: x.order)
            if widgets:
                groups.append({"title": module.verbose_name, "icon": module.icon, "widgets": widgets})
        return sorted(groups, key=lambda group: group["widgets"][0].order)

    def get_admin_widget_groups(self, menu_links):
        """The admin homepage's widgets, grouped and ordered as
        ``get_widget_groups``, as template data: each one whose link is
        among ``menu_links`` (the admin menu's links a user is shown), with
        that link's title, icon and url."""
        links = {link["url"]: link for link in menu_links}
        groups = []
        for module in self._modules.values():
            widgets = []
            for widget in sorted(module._admin_widgets, key=lambda x: x.order):
                try:
                    link = links.get(reverse(widget.url_name))
                except NoReverseMatch:
                    # Hidden from everyone, as an unknown icon draws nothing:
                    # said in the log, not on the page.
                    logger.warning("Admin widget '%s' names an unknown url '%s'", widget.name, widget.url_name)
                    link = None
                if link:
                    widgets.append(
                        {
                            "template_name": ADMIN_WIDGET_TEMPLATE,
                            "name": widget.name,
                            "title": link["label"],
                            "description": widget.description,
                            "icon": link["icon"],
                            "url": link["url"],
                            "order": widget.order,
                        }
                    )
            if widgets:
                groups.append({"title": module.verbose_name, "icon": module.icon, "widgets": widgets})
        return sorted(groups, key=lambda group: group["widgets"][0]["order"])

    def get_widget_css_files(self):
        seen = set()
        files = []
        for widget in self.get_widgets():
            for css_file in widget.css_files:
                if css_file not in seen:
                    seen.add(css_file)
                    files.append(css_file)
        return files


registry = DashboardRegistry()
