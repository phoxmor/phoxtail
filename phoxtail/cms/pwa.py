"""A site as an installable app: a progressive web app, or PWA.

A browser installs a site from its manifest, a public JSON file that the
page's head links to. Everything here reads the site's ``SiteSetting``; the
views, the head tag and the model's checks call it.
"""

from __future__ import annotations

import logging
import re

from django.db import DatabaseError
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from phoxtail.design import css
from phoxtail.design.models import SHADES

logger = logging.getLogger(__name__)

# The smallest icon browsers need to install, and the largest they ask for.
ICON_SIZES = (192, 512)
ICON_SPECS = {f"fill-{size}x{size}|format-png": f"{size}x{size}" for size in ICON_SIZES}
# The icon for devices that prefer an apple-touch-icon to the manifest's.
TOUCH_ICON_SPEC = "fill-180x180|format-png"

HEX_COLOR = re.compile(css.HEX_COLOR)

# Each manifest color and the role and shade fields that choose it.
COLOR_FIELDS = {
    "theme_color": ("pwa_theme_role", "pwa_theme_shade"),
    "background_color": ("pwa_background_role", "pwa_background_shade"),
}


def icon_problem(image):
    """Why ``image`` cannot be an app icon, or ``None`` when it can."""
    if image.is_svg():
        return _("Use a PNG or JPEG image, not SVG: phones cannot install an SVG icon.")
    if image.width != image.height:
        return _("Use a square image.")
    if image.width < max(ICON_SIZES):
        return _("Use an image at least %(size)s pixels wide.") % {"size": max(ICON_SIZES)}
    return None


def installable(setting):
    """Whether the site has an app icon that passes the checks.

    Asked of the image itself, not only of the choice: an image's file can be
    replaced after it was chosen.
    """
    icon = setting.pwa_icon
    return icon is not None and icon_problem(icon) is None


def on_site(page, site):
    """Whether ``page`` is the site's home page or one below it, in any language.

    Each language's home is a sibling of the site's home, and Wagtail serves
    it as the same site.
    """
    homes = site.root_page.get_translations(inclusive=True)
    return any(page.pk == home.pk or page.is_descendant_of(home) for home in homes)


def name(setting):
    return setting.pwa_name or setting.site.site_name or setting.site.hostname


def colors(setting):
    """The manifest's colors, from the palettes this site gives the chosen roles.

    A color whose role the site gives no palette is left out, so the browser
    chooses, as when none is set.
    """
    chosen = {
        key: (getattr(setting, f"{role}_id"), getattr(setting, shade))
        for key, (role, shade) in COLOR_FIELDS.items()
        if getattr(setting, f"{role}_id")
    }
    if not chosen:
        return {}
    links = setting.palettes.filter(role_id__in=[role for role, _shade in chosen.values()])
    palettes = {link.role_id: link.palette for link in links.select_related("palette")}
    found = {}
    for key, (role, shade) in chosen.items():
        # Written by the checks, but a script or a data load can skip them:
        # anything but a palette's shade and a #rrggbb value is left out.
        if role in palettes and shade in SHADES:
            value = getattr(palettes[role], f"shade_{shade}")
            if HEX_COLOR.fullmatch(value or ""):
                found[key] = value
    return found


def _renditions(image, *specs):
    """The image's renditions, or ``None`` when they cannot be made.

    The icons reach the head of every page, so a file that is missing or
    cannot be read leaves them out rather than failing the page.
    """
    try:
        return image.get_renditions(*specs)
    except DatabaseError:
        # A fault of the database, not of the image: it is not hidden here.
        raise
    except Exception as error:  # noqa: BLE001 - the image pipeline raises many kinds
        logger.warning("App icon %s could not be rendered: %s", image.pk, error)
        return None


def touch_icon_url(setting):
    renditions = _renditions(setting.pwa_icon, TOUCH_ICON_SPEC)
    return renditions[TOUCH_ICON_SPEC].url if renditions else None


def icons(setting):
    entries = []
    for image, purpose in ((setting.pwa_icon, "any"), (setting.pwa_icon_maskable, "maskable")):
        if image is None or icon_problem(image) or (renditions := _renditions(image, *ICON_SPECS)) is None:
            continue
        for spec, sizes in ICON_SPECS.items():
            entries.append({"src": renditions[spec].url, "sizes": sizes, "type": "image/png", "purpose": purpose})
    return entries


def manifest(setting):
    """The manifest, or ``None`` when the app's own icon cannot be rendered."""
    entries = icons(setting)
    if not any(entry["purpose"] == "any" for entry in entries):
        return None
    data = {
        # Fixed, so a new start address never turns the app into another one.
        "id": "/",
        "name": name(setting),
        "start_url": reverse("phoxtail_cms:pwa_start"),
        "scope": "/",
        "display": "standalone",
        "icons": entries,
    }
    # Left out when empty, so the browser's own choice applies.
    if setting.pwa_short_name:
        data["short_name"] = setting.pwa_short_name
    data.update(colors(setting))
    return data


def start(setting, request):
    """Where the app opens, in the language of the person opening it.

    Asked again at every launch, so a changed choice reaches apps already
    installed. A choice that no longer leads anywhere falls back to the
    site's home page.
    """
    page = setting.pwa_start_page
    if page is not None and page.live and on_site(page, setting.site):
        if url := page.localized.get_url(request):
            return url
    link = setting.pwa_start_internal_link
    if link is not None:
        url = link.url
        # A link back to the app's own addresses would open on a loop or on JSON.
        if url not in {"#", reverse("phoxtail_cms:pwa_start"), reverse("phoxtail_cms:pwa_manifest")}:
            return url
    return setting.site.root_page.localized.get_url(request) or "/"
