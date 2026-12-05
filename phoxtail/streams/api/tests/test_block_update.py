"""A block update is all or nothing: a refused page type writes no field."""

from __future__ import annotations

import pytest

from phoxtail.streams.api.v1._helpers import block_etag

pytestmark = pytest.mark.django_db


def test_an_invalid_page_type_leaves_the_block_unchanged(client, block):
    response = client.patch(
        f"/streams/v1/blocks/{block.id}/",
        json={"name": "Renamed", "page_types": ["nowhere.NoPage"]},
        headers={"If-Match": block_etag(block)},
    )

    assert response.status_code == 400
    block.refresh_from_db()
    assert block.name != "Renamed"


def test_valid_page_types_are_set_with_the_fields(client, block):
    response = client.patch(
        f"/streams/v1/blocks/{block.id}/",
        json={"name": "Renamed", "page_types": ["wagtailcore.Page"]},
        headers={"If-Match": block_etag(block)},
    )

    assert response.status_code == 200, response.content
    assert response.json()["page_types"] == ["wagtailcore.page"]
    block.refresh_from_db()
    assert block.name == "Renamed"
