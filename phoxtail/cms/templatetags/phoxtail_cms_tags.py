import logging

from django import template
from django.template.loader import render_to_string
from django.urls import NoReverseMatch, reverse
from django.utils.safestring import mark_safe

logger = logging.getLogger(__name__)
register = template.Library()


def render_site_wide_block(block, shared_row, context_dict, request=None, content_type_id=None):
    """Render one site-wide block from its resolved SharedBlock row.

    Body-slot renders are wrapped in an addressable fragment element
    (``data-phoxtail-bar-shared-block-id``) so the Studio can refresh and
    target them; head slots hold invisible markup and render bare.
    """
    from phoxtail.streams.cache import get_default_variant, get_dynamic_block_instance
    from phoxtail.streams.constants import BlockSiteSlot

    ref_block = get_dynamic_block_instance(block.identifier, content_type_id=content_type_id)
    if ref_block is None:
        return ""

    inner = ref_block.render({"_shared_row": shared_row}, context_dict)
    if not inner:
        return ""

    if block.site_slot in (BlockSiteSlot.HEAD_START, BlockSiteSlot.HEAD_END):
        return inner

    try:
        fragment_url = reverse(
            "phoxtail_agent:render_shared_block_fragment",
            kwargs={"shared_block_id": shared_row.pk},
        )
    except NoReverseMatch:
        fragment_url = ""

    return render_to_string(
        "phoxtail_cms/partials/shared_block_fragment.html",
        {
            "shared_block": shared_row,
            "block_identifier": block.identifier,
            "slot": block.site_slot,
            "variant": shared_row.variant or get_default_variant(block.identifier),
            "fragment_url": fragment_url,
            "rendered": inner,
        },
        request=request,
    )


@register.simple_tag(takes_context=True)
def block_site_slot(context, slot):
    """Render every site-wide block pinned to the given slot.

    The site provides the block by default; a page whose body places the
    block itself takes over — the automatic render skips that page. A block
    with page-type restrictions renders only on pages of those types.
    """
    from wagtail.models import Locale, Site

    from phoxtail.streams.cache import get_blocks_for_site_slot, get_shared_block

    pinned = get_blocks_for_site_slot(slot)
    if not pinned:
        return ""

    request = context.get("request")
    page = context.get("page")

    site = getattr(request, "site", None)
    if not site and request:
        site = Site.find_for_request(request)
    locale = page.locale if page is not None and hasattr(page, "locale") else Locale.get_default()

    # Top-level block types in the page body — a page carrying its own copy
    # of a site-wide block overrides the automatic render.
    body = getattr(page, "body", None)
    overridden = {child.block_type for child in body} if body else set()

    suppress_untracked = bool(getattr(request, "in_preview_panel", False)) or bool(
        context.get("phoxtail_screenshot_mode")
    )

    page_content_type_id = getattr(page, "content_type_id", None)

    context_dict = context.flatten()
    parts = []
    for block in pinned:
        if block.identifier in overridden:
            continue
        if suppress_untracked and not block.render_in_preview:
            continue
        allowed_types = block.page_types.all()
        if allowed_types and page_content_type_id not in {ct.pk for ct in allowed_types}:
            continue
        shared_row = get_shared_block(block.identifier, site, locale)
        if shared_row is None:
            continue
        rendered = render_site_wide_block(
            block, shared_row, context_dict, request=request, content_type_id=page_content_type_id
        )
        if rendered:
            parts.append(rendered)
    return mark_safe("".join(parts))


@register.inclusion_tag("phoxtail_cms/pwa_head.html", takes_context=True)
def pwa_head(context):
    """What a browser needs in the head to install the site as an app.

    Nothing until the site has a usable app icon. A project whose URLs do
    not include the app's addresses, or an icon whose file cannot be read,
    renders nothing rather than failing the page.
    """
    from phoxtail.cms import pwa
    from phoxtail.cms.models import SiteSetting

    request = context.get("request")
    if request is None:
        return {}
    try:
        # The request's own copy, which the page has usually read already.
        setting = SiteSetting.for_request(request)
    except SiteSetting.DoesNotExist:
        # No site answers this host and none is the default.
        return {}
    if not pwa.installable(setting):
        return {}
    try:
        manifest_url = reverse("phoxtail_cms:pwa_manifest")
    except NoReverseMatch:
        return {}
    # The manifest leaves the app out too when its icon cannot be rendered.
    touch_icon_url = pwa.touch_icon_url(setting)
    if touch_icon_url is None:
        return {}
    return {
        "manifest_url": manifest_url,
        "touch_icon_url": touch_icon_url,
        "theme_color": pwa.colors(setting).get("theme_color"),
    }


# Phoxtail's own pair, the admin's when a site has set none: each field's
# image for a light and for a dark ground, and its shape.
PHOXTAIL_BRAND = {
    "logo": ("phoxtail_core/phoxtail/logo/wordmark-on-{mode}.svg", "1434/340"),
    "symbol": ("phoxtail_core/phoxtail/logo/symbol-on-{mode}.svg", "1"),
}


def _brand_rendition(image):
    """The image at the brand's size, or ``None`` when it cannot be made.

    The brand is on every admin page and every page of the dashboard, so a
    file that is missing or cannot be read leaves its mode unset rather
    than failing the page.
    """
    from django.db import DatabaseError

    try:
        return image.get_rendition("height-256")
    except DatabaseError:
        # A fault of the database, not of the image: it is not hidden here.
        raise
    except Exception as error:  # noqa: BLE001 - the image pipeline raises many kinds
        logger.warning("Brand image %s could not be rendered: %s", image.pk, error)
        return None


@register.inclusion_tag("phoxtail_cms/brand.html", takes_context=True)
def brand(context, field, admin=False, href="", link_class="", img_class="", row_class=""):
    """The site's logo or symbol (``field``), one image for each color mode.

    Each mode shows its own image, never the other mode's nor the other
    field's: a mode the site left empty shows phoxtail's own in the admin
    (``admin``) and nothing on the site's own pages. The site's images carry
    the site's name and phoxtail's carry phoxtail's.

    On a page whose root is marked with a theme (theme_attributes) only
    that theme's image; otherwise both, the page's theme showing one
    (main.css). ``row_class`` draws them
    in a row of their own, marked for the one mode it holds when the other
    is missing, so the row too shows only in that mode.
    """
    from django.templatetags.static import static

    from phoxtail.cms.models import SiteSetting
    from phoxtail.core.theme import page_theme

    request = context.get("request")
    setting = None
    if request is not None:
        try:
            setting = SiteSetting.for_request(request)
        except SiteSetting.DoesNotExist:
            pass
    name = (setting.site.site_name or setting.site.hostname) if setting else ""
    images = []
    for mode, suffix in (("light", ""), ("dark", "_dark")):
        image = getattr(setting, f"{field}{suffix}", None) if setting else None
        rendition = _brand_rendition(image) if image is not None else None
        if rendition is not None:
            images.append(
                {"mode": mode, "url": rendition.url, "ratio": f"{rendition.width}/{rendition.height}", "alt": name}
            )
        elif admin:
            path, ratio = PHOXTAIL_BRAND[field]
            images.append({"mode": mode, "url": static(path.format(mode=mode)), "ratio": ratio, "alt": "Phoxtail"})
    theme = page_theme(request)
    if theme:
        images = [image for image in images if image["mode"] == theme]
    only = images[0]["mode"] if len(images) == 1 else ""
    return {
        "images": images,
        "href": href,
        "link_class": link_class,
        "img_class": img_class,
        "row_class": row_class,
        "only": only,
    }
