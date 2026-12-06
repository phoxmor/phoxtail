"""A block update is all or nothing: a refused page type or a name clash writes no field."""

from __future__ import annotations

import pytest

from phoxtail.streams.api.v1._helpers import block_etag
from phoxtail.streams.models import Block
from phoxtail.streams.tests.factories import BlockFactory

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


def test_a_name_taken_after_the_check_answers_409(client, block, monkeypatch):
    """Another rename that lands between the check and the save is a conflict, not a 500."""
    other = BlockFactory()
    full_clean = Block.full_clean

    def rival_takes_the_name(self, *args, **kwargs):
        full_clean(self, *args, **kwargs)
        Block.objects.filter(pk=other.pk).update(name="Renamed")

    monkeypatch.setattr(Block, "full_clean", rival_takes_the_name)

    response = client.patch(
        f"/streams/v1/blocks/{block.id}/",
        json={"name": "Renamed", "page_types": ["wagtailcore.Page"]},
        headers={"If-Match": block_etag(block)},
    )

    assert response.status_code == 409, response.content
    block.refresh_from_db()
    assert block.name != "Renamed"
    assert not block.page_types.exists()
