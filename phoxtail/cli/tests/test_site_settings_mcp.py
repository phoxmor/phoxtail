"""The site-settings MCP tools carry the app fields to the API."""

from __future__ import annotations

import inspect
import json

from pytest_httpx import HTTPXMock

from phoxtail.cms.mcp.site_settings import CLEARABLE, site_settings_clear, site_settings_update


def test_update_offers_every_field_the_api_writes():
    from phoxtail.cms.api.v1.site_settings import SiteSettingPatch

    assert set(SiteSettingPatch.model_fields) <= set(inspect.signature(site_settings_update).parameters)


def test_clear_offers_every_field_the_api_sets_to_null():
    from types import NoneType
    from typing import get_args

    from phoxtail.cms.api.v1.site_settings import SiteSettingPatch

    nullable = {name for name, field in SiteSettingPatch.model_fields.items() if NoneType in get_args(field.annotation)}
    assert nullable == CLEARABLE


def test_update_sends_only_the_fields_given(httpx_mock: HTTPXMock):
    httpx_mock.add_response(json={"pwa_name": "Studio"}, headers={"ETag": 'W/"new"'})

    site_settings_update(1, etag='W/"old"', pwa_name="Studio", pwa_start_page_id=7)

    assert json.loads(httpx_mock.get_request().content) == {"pwa_name": "Studio", "pwa_start_page_id": 7}


def test_an_empty_name_is_sent_so_it_can_be_cleared(httpx_mock: HTTPXMock):
    httpx_mock.add_response(json={}, headers={"ETag": 'W/"new"'})

    site_settings_update(1, etag='W/"old"', pwa_short_name="")

    assert json.loads(httpx_mock.get_request().content) == {"pwa_short_name": ""}


def test_a_refused_update_names_why(httpx_mock: HTTPXMock):
    reason = "Choose a start page or a start link, not both."
    httpx_mock.add_response(status_code=422, json={"detail": [reason]})

    result = json.loads(site_settings_update(1, etag='W/"old"', pwa_start_page_id=7, pwa_start_internal_link_id=3))

    assert result == {"error": True, "status": 422, "detail": [reason]}


def test_clear_unsets_the_app_icons_start_fields_and_colors(httpx_mock: HTTPXMock):
    httpx_mock.add_response(json={}, headers={"ETag": 'W/"new"'})
    fields = (
        "pwa_icon_id,pwa_icon_maskable_id,pwa_start_page_id,pwa_start_internal_link_id,"
        "pwa_theme_role_id,pwa_theme_shade,pwa_background_role_id,pwa_background_shade"
    )

    site_settings_clear(1, etag='W/"old"', fields=fields)

    assert json.loads(httpx_mock.get_request().content) == dict.fromkeys(fields.split(","))
