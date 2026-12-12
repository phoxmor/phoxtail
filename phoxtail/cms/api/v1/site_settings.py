"""``/api/cms/v1/site-settings/{site_id}/`` — SiteSetting read/update.

SiteSetting is a singleton per Wagtail Site (one-per-site). There is no
create or delete — GET auto-creates a blank record if none exists yet.

Endpoints:
- GET   /{site_id}/   — get (or auto-create) settings for a site, sets ETag
- PATCH /{site_id}/   — update branding images and the app fields (requires If-Match)
"""

from __future__ import annotations

from typing import Annotated

from django.http import HttpRequest, HttpResponse
from ninja import Schema
from ninja.errors import HttpError
from pydantic import Field

from phoxtail.api.auth import scoped
from phoxtail.api.pagination import Router
from phoxtail.cms.api.v1._permissions import require_settings_access
from phoxtail.cms.api.v1._settings_helpers import (
    require_if_match,
    resolve_setting,
    site_setting_etag,
)

router = Router()

# The app's names, refused here as a 422 naming the field. An empty name
# means unset: it falls back to the site's.
PwaName = Annotated[str, Field(max_length=255)]


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class SiteSettingDetail(Schema):
    site_id: int
    logo_id: int | None
    logo_dark_id: int | None
    favicon_id: int | None
    favicon_dark_id: int | None
    og_image_id: int | None
    og_image_dark_id: int | None
    logo_admin_id: int | None
    logo_admin_dark_id: int | None
    symbol_admin_id: int | None
    symbol_admin_dark_id: int | None
    pwa_name: str
    pwa_short_name: str
    pwa_start_page_id: int | None
    pwa_start_internal_link_id: int | None
    pwa_icon_id: int | None
    pwa_icon_maskable_id: int | None
    pwa_theme_role_id: int | None
    pwa_theme_shade: int | None
    pwa_background_role_id: int | None
    pwa_background_shade: int | None


class SiteSettingPatch(Schema):
    logo_id: int | None = None
    logo_dark_id: int | None = None
    favicon_id: int | None = None
    favicon_dark_id: int | None = None
    og_image_id: int | None = None
    og_image_dark_id: int | None = None
    logo_admin_id: int | None = None
    logo_admin_dark_id: int | None = None
    symbol_admin_id: int | None = None
    symbol_admin_dark_id: int | None = None
    pwa_name: PwaName = ""
    pwa_short_name: PwaName = ""
    pwa_start_page_id: int | None = None
    pwa_start_internal_link_id: int | None = None
    pwa_icon_id: int | None = None
    pwa_icon_maskable_id: int | None = None
    pwa_theme_role_id: int | None = None
    pwa_theme_shade: int | None = None
    pwa_background_role_id: int | None = None
    pwa_background_shade: int | None = None


class Error(Schema):
    detail: str


# ---------------------------------------------------------------------------
# Image FK fields on the model
# ---------------------------------------------------------------------------

_IMAGE_FIELDS = (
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
)


def _validate_image_ids(data: dict) -> None:
    """Raise 400 for any image FK that refers to a non-existent image."""
    from wagtail.images import get_image_model

    image_ids = [v for k, v in data.items() if k in _IMAGE_FIELDS and v is not None]
    if not image_ids:
        return
    Image = get_image_model()
    found = set(Image.objects.filter(pk__in=image_ids).values_list("pk", flat=True))
    missing = set(image_ids) - found
    if missing:
        raise HttpError(400, f"Image(s) not found: {sorted(missing)}")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/{site_id}/",
    response={200: SiteSettingDetail, 404: Error},
    summary="Get site settings",
    auth=scoped("phoxtail_cms.view_sitesetting"),
)
def get_site_setting(request: HttpRequest, response: HttpResponse, site_id: int):
    setting = resolve_setting(site_id)
    require_settings_access(request.auth.user, setting)
    response["ETag"] = site_setting_etag(setting)
    return setting


@router.patch(
    "/{site_id}/",
    response={
        200: SiteSettingDetail,
        400: Error,
        404: Error,
        412: Error,
        422: Error,
        428: Error,
    },
    summary="Update site settings",
    auth=scoped("phoxtail_cms.change_sitesetting"),
)
def patch_site_setting(
    request: HttpRequest,
    response: HttpResponse,
    site_id: int,
    payload: SiteSettingPatch,
):
    setting = resolve_setting(site_id)
    require_settings_access(request.auth.user, setting)
    require_if_match(request, site_setting_etag(setting))

    data = payload.model_dump(exclude_unset=True)
    _validate_image_ids(data)
    for field, value in data.items():
        setattr(setting, field, value)
    # The model's own checks, such as one start field at most; the shared API
    # answers a ValidationError with 422.
    setting.full_clean()
    setting.save()

    response["ETag"] = site_setting_etag(setting)
    return setting
