from django import template
from django.forms.utils import flatatt
from django.utils.translation import gettext
from wagtail.admin.menu import admin_menu
from wagtail.admin.search import admin_search_areas

register = template.Library()


def _item(component):
    """One sidebar row from one of Wagtail's sidebar components.

    Wagtail hands its React sidebar a tree of components (a link, a submenu
    holding more of them); this keeps only what a row draws. attrs are the
    item's own HTML attributes (an app's item may open a dialog through
    them), written once here as Django writes a widget's (flatatt): values
    escaped, a true flag bare, a false one left out.
    """
    children = [_item(child) for child in getattr(component, "menu_items", [])]
    return {
        "name": component.name,
        "label": component.label,
        "url": getattr(component, "url", ""),
        "icon": component.icon_name,
        "attrs": flatatt(component.attrs),
        "children": children,
        "active": False,
    }


def _links(items):
    for item in items:
        if item["children"]:
            yield from _links(item["children"])
        elif item["url"]:
            yield item


def _search_row(request, links):
    """The Search row: Wagtail's first search area for the user, where its
    own sidebar's search box leads (pages, or images for a user who may not
    edit pages); None when the user has none.

    It is current through one contest with the menu's rows: the longest URL
    that starts the request's path wins, as in Wagtail's sidebar. The
    search page's URL starts with the Pages URL, so on it Search wins; a
    menu row with the same URL (Images, when search is the images search)
    wins a tie, since Search is a way into a place the menu already has.
    """
    areas = admin_search_areas.search_items_for_request(request)
    if not areas:
        return None
    url = areas[0].url
    active = request.path.startswith(url) and not any(
        request.path.startswith(link["url"]) and len(link["url"]) >= len(url) for link in links
    )
    return {"label": gettext("Search"), "url": url, "active": active}


def admin_menu_links(request):
    """The admin menu's links the user is shown, submenus flattened: as the
    sidebar's rows, Wagtail's own (every app's menu item decides who sees
    it), each with its label, url and icon."""
    return list(_links([_item(component) for component in admin_menu.render_component(request)]))


@register.simple_tag(takes_context=True)
def admin_sidebar(context):
    """The admin's navigation for the current user: the main menu's rows
    and the Search row, for the sidebar and the dock.

    The rows are Wagtail's own (every app's register_admin_menu_item, its
    permissions and order), so only their drawing is ours. One row is
    current: the Search row (_search_row) or else the menu link whose URL is
    the longest start of the request's path, as in Wagtail's sidebar; a
    submenu holding it is current too.
    """
    request = context["request"]
    items = [_item(component) for component in admin_menu.render_component(request)]
    links = list(_links(items))
    search = _search_row(request, links)
    matches = [link for link in links if request.path.startswith(link["url"])]
    if matches and not (search and search["active"]):
        current = max(matches, key=lambda link: len(link["url"]))
        current["active"] = True
        for item in items:
            if any(link is current for link in _links(item["children"])):
                item["active"] = True
    return {"items": items, "search": search}


@register.simple_tag(takes_context=True)
def admin_search_area(context, name=None):
    """Wagtail's search area for the user: the one of this name, or with no
    name the first, in Wagtail's order (where its own sidebar's search box
    leads: pages, or images for a user who may not edit pages); None when
    the user may use none. Wagtail decides: each registered area
    (register_admin_search_area) says who sees it. Its url is where a search
    box sends its q, and its search page links to the user's other areas.

    Usage: {% admin_search_area as search_area %}
    """
    for area in admin_search_areas.search_items_for_request(context["request"]):
        if name is None or area.name == name:
            return area
    return None


# Wagtail's panels about the user's own pages and snippets, which the
# homepage draws under its Content heading (core's copies of their
# templates, wagtailadmin/home/).
# The panel the homepage draws first, above Content: an app's
# construct_homepage_panels panel of that name (the dashboard's apps).
HOMEPAGE_APPS_PANEL = "phoxtail_apps"

CONTENT_PANELS = (
    "user_objects_in_workflow_moderation",
    "workflow_objects_to_moderate",
    "recent_edits",
    "locked_pages",
)


@register.simple_tag
def homepage_panels(panels):
    """The homepage's panels in three lists, in their own order: the apps
    panel, drawn first, the content panels, drawn under the Content heading,
    and any other an app adds (construct_homepage_panels), drawn after it as
    they come."""
    apps = [panel for panel in panels if getattr(panel, "name", None) == HOMEPAGE_APPS_PANEL]
    content = [panel for panel in panels if getattr(panel, "name", None) in CONTENT_PANELS]
    others = [panel for panel in panels if getattr(panel, "name", None) not in (*CONTENT_PANELS, HOMEPAGE_APPS_PANEL)]
    return {"apps": apps, "content": content, "others": others}
