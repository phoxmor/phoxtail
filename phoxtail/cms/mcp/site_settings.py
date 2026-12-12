"""``phoxtail_site_settings_*`` MCP tools for reading and updating SiteSetting."""

from __future__ import annotations

import json

from phoxtail.cms.mcp._error import error_envelope
from phoxtail.cms.mcp._http import request
from phoxtail.mcp import mcp_server
from phoxtail.mcp.authorization import scoped

# The fields phoxtail_site_settings_clear empties: every one the API sets to null.
CLEARABLE = frozenset(
    {
        "logo_id",
        "logo_dark_id",
        "favicon_id",
        "favicon_dark_id",
        "og_image_id",
        "og_image_dark_id",
        "logo_admin_id",
        "logo_admin_dark_id",
        "symbol_admin_id",
        "symbol_admin_dark_id",
        "pwa_icon_id",
        "pwa_icon_maskable_id",
        "pwa_start_page_id",
        "pwa_start_internal_link_id",
        "pwa_theme_role_id",
        "pwa_theme_shade",
        "pwa_background_role_id",
        "pwa_background_shade",
    }
)


@mcp_server.tool(
    name="phoxtail_site_settings_get",
    auth=[scoped("phoxtail_cms.view_sitesetting")],
    description=(
        "Get the branding and theming settings for a Wagtail site. "
        "Auto-creates a blank SiteSetting if none exists yet. "
        "Use phoxtail_sites_list to find available site IDs. "
        "Returns image FK IDs for logo, favicon, og_image, and admin branding "
        "(null when not set), and the pwa_* fields: the site as an app installed "
        "on a phone or computer. Use phoxtail_images_list to find image IDs. "
        "The response includes `_etag` which MUST be passed to "
        "phoxtail_site_settings_update for concurrency control."
    ),
)
def site_settings_get(site_id: int) -> str:
    resp = request("GET", f"/site-settings/{site_id}/")
    env = error_envelope(resp)
    if env is not None:
        return env
    data = resp.json()
    data["_etag"] = resp.headers.get("ETag", "")
    return json.dumps(data, indent=2)


@mcp_server.tool(
    name="phoxtail_site_settings_update",
    auth=[scoped("phoxtail_cms.change_sitesetting")],
    description=(
        "Update branding images and app fields for a site. Pass only the fields you want to set — "
        "omitted fields are left untouched. Pass an empty string to clear a name; "
        "to clear an image, a start page, a start link or a color use phoxtail_site_settings_clear. "
        "Requires `etag` from a prior phoxtail_site_settings_get call. "
        "Writable fields: logo_id, logo_dark_id, favicon_id, favicon_dark_id, "
        "og_image_id, og_image_dark_id, logo_admin_id, logo_admin_dark_id, "
        "symbol_admin_id, symbol_admin_dark_id, pwa_name, pwa_short_name, "
        "pwa_start_page_id, pwa_start_internal_link_id, pwa_icon_id, pwa_icon_maskable_id, "
        "pwa_theme_role_id, pwa_theme_shade, pwa_background_role_id, pwa_background_shade. "
        "pwa_name defaults to the site name, pwa_short_name to pwa_name. "
        "Set at most one of pwa_start_page_id (a page of this site) and "
        "pwa_start_internal_link_id; with neither, the app opens on the home page. "
        "App icons must be square, at least 512 pixels and not SVG; the site is "
        "installable while pwa_icon_id names an icon that passes those checks. Each color is a palette role (see "
        "phoxtail_palette_roles_list) with a shade (50, 100, 200 … 900, 950), set together; "
        "it takes the palette the site gives that role. "
        "Use phoxtail_images_list to find image IDs. "
        "Returns the updated settings with a fresh `_etag`."
    ),
)
def site_settings_update(
    site_id: int,
    etag: str,
    logo_id: int | None = None,
    logo_dark_id: int | None = None,
    favicon_id: int | None = None,
    favicon_dark_id: int | None = None,
    og_image_id: int | None = None,
    og_image_dark_id: int | None = None,
    logo_admin_id: int | None = None,
    logo_admin_dark_id: int | None = None,
    symbol_admin_id: int | None = None,
    symbol_admin_dark_id: int | None = None,
    pwa_name: str | None = None,
    pwa_short_name: str | None = None,
    pwa_start_page_id: int | None = None,
    pwa_start_internal_link_id: int | None = None,
    pwa_icon_id: int | None = None,
    pwa_icon_maskable_id: int | None = None,
    pwa_theme_role_id: int | None = None,
    pwa_theme_shade: int | None = None,
    pwa_background_role_id: int | None = None,
    pwa_background_shade: int | None = None,
) -> str:
    fields: dict = {}
    local_vars = {
        "logo_id": logo_id,
        "logo_dark_id": logo_dark_id,
        "favicon_id": favicon_id,
        "favicon_dark_id": favicon_dark_id,
        "og_image_id": og_image_id,
        "og_image_dark_id": og_image_dark_id,
        "logo_admin_id": logo_admin_id,
        "logo_admin_dark_id": logo_admin_dark_id,
        "symbol_admin_id": symbol_admin_id,
        "symbol_admin_dark_id": symbol_admin_dark_id,
        "pwa_name": pwa_name,
        "pwa_short_name": pwa_short_name,
        "pwa_start_page_id": pwa_start_page_id,
        "pwa_start_internal_link_id": pwa_start_internal_link_id,
        "pwa_icon_id": pwa_icon_id,
        "pwa_icon_maskable_id": pwa_icon_maskable_id,
        "pwa_theme_role_id": pwa_theme_role_id,
        "pwa_theme_shade": pwa_theme_shade,
        "pwa_background_role_id": pwa_background_role_id,
        "pwa_background_shade": pwa_background_shade,
    }
    for key, value in local_vars.items():
        if value is not None:
            fields[key] = value

    resp = request(
        "PATCH",
        f"/site-settings/{site_id}/",
        json_body=fields,
        headers={"If-Match": etag},
    )
    env = error_envelope(resp)
    if env is not None:
        return env
    data = resp.json()
    data["_etag"] = resp.headers.get("ETag", "")
    return json.dumps(data, indent=2)


@mcp_server.tool(
    name="phoxtail_site_settings_clear",
    auth=[scoped("phoxtail_cms.change_sitesetting")],
    description=(
        "Clear (set to null) one or more image, start page, start link or app color fields on a site's settings. "
        "Clear a color's role and shade together. "
        "Requires `etag` from a prior phoxtail_site_settings_get call. "
        "Pass a comma-separated list of field names to clear, e.g. "
        "'logo_id,logo_dark_id'. Valid field names: logo_id, logo_dark_id, "
        "favicon_id, favicon_dark_id, og_image_id, og_image_dark_id, "
        "logo_admin_id, logo_admin_dark_id, symbol_admin_id, symbol_admin_dark_id, "
        "pwa_icon_id, pwa_icon_maskable_id, pwa_start_page_id, pwa_start_internal_link_id, "
        "pwa_theme_role_id, pwa_theme_shade, pwa_background_role_id, pwa_background_shade. "
        "Returns the updated settings with a fresh `_etag`."
    ),
)
def site_settings_clear(site_id: int, etag: str, fields: str) -> str:
    to_clear = [f.strip() for f in fields.split(",") if f.strip()]
    unknown = [f for f in to_clear if f not in CLEARABLE]
    if unknown:
        return json.dumps({"error": True, "status": 400, "detail": f"Unknown fields: {unknown}"})

    body = {f: None for f in to_clear}
    resp = request(
        "PATCH",
        f"/site-settings/{site_id}/",
        json_body=body,
        headers={"If-Match": etag},
    )
    env = error_envelope(resp)
    if env is not None:
        return env
    data = resp.json()
    data["_etag"] = resp.headers.get("ETag", "")
    return json.dumps(data, indent=2)
