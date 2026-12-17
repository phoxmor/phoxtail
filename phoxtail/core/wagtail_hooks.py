import os
from pathlib import Path

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from wagtail import hooks
from wagtail.admin.utils import get_valid_next_url_from_request
from wagtail.models import ReferenceIndex

from .deletion import count_by_model, protected_objects

_APP_DIR = Path(__file__).resolve().parent
_TEMPLATES_DIR = _APP_DIR / "templates"


@hooks.register("register_icons")
def register_icons(icons):
    svg_icons = []
    svg_dir = _TEMPLATES_DIR / "phoxtail_core" / "svgs"

    if svg_dir.exists():
        for root, dirs, files in os.walk(svg_dir):
            for file in files:
                if file.endswith(".html"):
                    relative_path = os.path.relpath(
                        os.path.join(root, file),
                        str(_TEMPLATES_DIR),
                    )
                    svg_icons.append(relative_path)

    return icons + svg_icons


@hooks.register("construct_main_menu")
def change_main_menu(request, menu_items):
    # Wagtail's Help holds only Wagtail's own guides and release notes.
    menu_items[:] = [item for item in menu_items if item.name != "help"]
    for item in menu_items:
        if item.name == "settings":
            item.icon_name = "settings"


@hooks.register("construct_reports_menu")
def change_reports_menu_icons(request, menu_items):
    for item in menu_items:
        if item.name == "locked-pages":
            item.icon_name = "lock"
        if item.name == "workflows":
            item.icon_name = "flowchart"
        if item.name == "workflow-tasks":
            item.icon_name = "keep"
        if item.name == "site-history":
            item.icon_name = "history"
        if item.name == "aging-pages":
            item.icon_name = "schedule"
        if item.name == "page-types-usage":
            item.icon_name = "docs"


@hooks.register("construct_settings_menu")
def change_settings_menu_icons(request, menu_items):
    for item in menu_items:
        if item.name == "workflows":
            item.icon_name = "flowchart"
        if item.name == "workflow-tasks":
            item.icon_name = "keep"
        if item.name == "users":
            item.icon_name = "person"
        if item.name == "groups":
            item.icon_name = "group"
        if item.name == "sites":
            item.icon_name = "globe"
        if item.name == "locales":
            item.icon_name = "globe-location-pin"
        if item.name == "collections":
            item.icon_name = "folder-open"
        if item.name == "redirects":
            item.icon_name = "directions"


# A page row's "…" menu: View draft and View live both show a page, so each
# takes what it opens, as the homepage lists do. Its items carry no name,
# only Wagtail's icon.
_PAGE_MORE_ICONS = {"draft": "preview", "doc-empty": "open-in-new"}


@hooks.register("construct_page_listing_buttons")
def change_page_listing_icons(buttons, page, user, context=None):
    for button in buttons:
        for item in getattr(button, "dropdown_buttons", ()):
            item.icon_name = _PAGE_MORE_ICONS.get(item.icon_name, item.icon_name)


def refuse_protected_delete(request, instances, back_url):
    """Refuse a delete Django would refuse, where Wagtail's own Delete screen doesn't already.

    Wagtail's Delete screens refuse on their own only for PROTECT links in
    its reference index. Any other refusal (a RESTRICT link, a link from a
    model the index doesn't cover, a PROTECT link reached through a cascade)
    would end in a server error. Answers a redirect to ``next`` (or to what
    ``back_url()`` returns) with a message naming what still uses each
    refused item, or None when the delete may go ahead.
    """
    instances = list(instances)
    indexed = ReferenceIndex.get_grouped_references_to_in_bulk(instances)
    blocked = []
    for instance in instances:
        if indexed[instance].is_protected:
            continue
        protected = protected_objects([instance])
        if protected:
            blocked.append((instance, protected))
    if not blocked:
        return None

    if len(blocked) == 1:
        instance, protected = blocked[0]
        uses = ", ".join(f"{count} {name}" for count, name in count_by_model(protected))
        messages.error(
            request,
            _("“%(object)s” can't be deleted while other items use it: %(uses)s.") % {"object": instance, "uses": uses},
        )
    else:
        messages.error(
            request,
            ngettext(
                "%(count)d of the selected items can't be deleted while other items use them: %(objects)s.",
                "%(count)d of the selected items can't be deleted while other items use them: %(objects)s.",
                len(blocked),
            )
            % {"count": len(blocked), "objects": ", ".join(f"“{instance}”" for instance, _protected in blocked)},
        )
    return redirect(get_valid_next_url_from_request(request) or back_url())


@hooks.register("before_delete_snippet")
def refuse_protected_snippet_delete(request, instances):
    """A snippet's Delete, single and bulk: runs before the confirm screen and before the delete."""
    instances = list(instances)
    if not instances:
        return None
    return refuse_protected_delete(
        request, instances, lambda: reverse(instances[0].snippet_viewset.get_url_name("list"))
    )


@hooks.register("before_delete_user")
def refuse_protected_user_delete(request, user):
    """A user's Delete: runs before the confirm screen and before the delete."""
    return refuse_protected_delete(request, [user], lambda: reverse("wagtailusers_users:index"))


@hooks.register("before_bulk_action")
def refuse_protected_user_bulk_delete(request, action_type, objects, action_class_instance):
    """Users' bulk Delete (snippets have their own hook above)."""
    if action_type != "delete" or action_class_instance.model is not get_user_model():
        return None
    return refuse_protected_delete(request, objects, lambda: reverse("wagtailusers_users:index"))
