"""A block has one default variant: making a new one the default takes it from the old one."""

from __future__ import annotations

import pytest

from phoxtail.streams.models import BlockVariant
from phoxtail.streams.tests.factories import BlockVariantFactory

pytestmark = pytest.mark.django_db


def test_a_new_default_variant_takes_the_default_from_the_old_one(client, block):
    old = BlockVariantFactory(block=block, collection=None, is_default=True)

    response = client.post(
        "/streams/v1/variants/",
        json={"identifier": "new", "name": "New", "block_id": block.id, "is_default": True},
    )

    assert response.status_code == 201, response.content
    assert response.json()["is_default"] is True
    old.refresh_from_db()
    assert not old.is_default
    assert list(BlockVariant.objects.filter(block=block, is_default=True).values_list("identifier", flat=True)) == [
        "new"
    ]


def test_a_new_plain_variant_leaves_the_default_alone(client, block):
    old = BlockVariantFactory(block=block, collection=None, is_default=True)

    response = client.post("/streams/v1/variants/", json={"identifier": "new", "name": "New", "block_id": block.id})

    assert response.status_code == 201, response.content
    old.refresh_from_db()
    assert old.is_default


def test_a_new_default_leaves_other_blocks_alone(client, block):
    elsewhere = BlockVariantFactory(collection=None, is_default=True)

    response = client.post(
        "/streams/v1/variants/",
        json={"identifier": "new", "name": "New", "block_id": block.id, "is_default": True},
    )

    assert response.status_code == 201, response.content
    elsewhere.refresh_from_db()
    assert elsewhere.is_default
