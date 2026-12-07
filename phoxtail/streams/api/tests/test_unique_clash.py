"""A unique value taken between the check and the save answers 409 and writes nothing.

Each test lets a rival request land in that gap: it writes the clashing value
with a queryset ``update()`` (no ``save()``, so the patched method does not
run again) right after the endpoint's check.
"""

from __future__ import annotations

import pytest
from django.db.models import QuerySet

from phoxtail.streams.api.v1._helpers import (
    block_category_etag,
    collection_etag,
    variant_etag,
)
from phoxtail.streams.models import BlockCategory, BlockVariant, VariantCollection
from phoxtail.streams.tests.factories import (
    BlockVariantFactory,
    VariantCollectionFactory,
)

pytestmark = pytest.mark.django_db


def _variant_query(queryset):
    return queryset.model is BlockVariant


def _rival_after(monkeypatch, owner, name, rival, when=lambda *args: True):
    """Run ``rival`` once, right after the first call to ``owner.name`` that ``when`` accepts."""
    original = getattr(owner, name)
    pending = [rival]

    def patched(*args, **kwargs):
        result = original(*args, **kwargs)
        if pending and when(*args):
            pending.pop()()
        return result

    monkeypatch.setattr(owner, name, patched)


def test_a_category_slug_taken_after_the_check_answers_409(client, monkeypatch):
    other = BlockCategory.objects.create(name="Other", slug="other")
    _rival_after(
        monkeypatch,
        BlockCategory,
        "full_clean",
        lambda: BlockCategory.objects.filter(pk=other.pk).update(slug="heroes"),
    )

    response = client.post("/streams/v1/block-categories/", json={"name": "Heroes", "slug": "heroes"})

    assert response.status_code == 409, response.content
    assert not BlockCategory.objects.filter(name="Heroes").exists()


def test_a_category_rename_taken_after_the_check_answers_409(client, category, monkeypatch):
    other = BlockCategory.objects.create(name="Other", slug="other")
    _rival_after(
        monkeypatch,
        BlockCategory,
        "full_clean",
        lambda: BlockCategory.objects.filter(pk=other.pk).update(slug="renamed"),
    )

    response = client.patch(
        f"/streams/v1/block-categories/{category.id}/",
        json={"slug": "renamed", "name": "Renamed"},
        headers={"If-Match": block_category_etag(category)},
    )

    assert response.status_code == 409, response.content
    category.refresh_from_db()
    assert (category.slug, category.name) == ("heroes", "Heroes")


def test_a_collection_rename_taken_after_the_check_answers_409(client, monkeypatch):
    collection = VariantCollectionFactory()
    other = VariantCollectionFactory()
    _rival_after(
        monkeypatch,
        VariantCollection,
        "full_clean",
        lambda: VariantCollection.objects.filter(pk=other.pk).update(identifier="renamed"),
    )

    response = client.patch(
        f"/streams/v1/collections/{collection.id}/",
        json={"identifier": "renamed", "description": "Changed"},
        headers={"If-Match": collection_etag(collection)},
    )

    assert response.status_code == 409, response.content
    before = collection.identifier, collection.description
    collection.refresh_from_db()
    assert (collection.identifier, collection.description) == before


def test_a_variant_identifier_taken_after_the_check_answers_409(client, block, monkeypatch):
    other = BlockVariantFactory(block=block, collection=None)
    _rival_after(
        monkeypatch,
        QuerySet,
        "exists",
        lambda: BlockVariant.objects.filter(pk=other.pk).update(identifier="taken"),
        when=_variant_query,
    )

    response = client.post(
        "/streams/v1/variants/",
        json={"identifier": "taken", "name": "New", "block_id": block.id},
    )

    assert response.status_code == 409, response.content
    assert not BlockVariant.objects.filter(name="New").exists()


def test_a_variant_rename_taken_after_the_check_answers_409(client, block, monkeypatch):
    variant = BlockVariantFactory(block=block, collection=None)
    other = BlockVariantFactory(block=block, collection=None)
    _rival_after(
        monkeypatch,
        QuerySet,
        "exists",
        lambda: BlockVariant.objects.filter(pk=other.pk).update(identifier="taken"),
        when=_variant_query,
    )

    response = client.put(
        f"/streams/v1/variants/{variant.id}/",
        json={"identifier": "taken", "name": "Renamed"},
        headers={"If-Match": variant_etag(variant)},
    )

    assert response.status_code == 409, response.content
    before = variant.identifier, variant.name
    variant.refresh_from_db()
    assert (variant.identifier, variant.name) == before


def test_a_variant_identifier_in_a_collection_taken_after_the_check_answers_409(client, block, monkeypatch):
    collection = VariantCollectionFactory()
    other = BlockVariantFactory(block=block, collection=collection)
    _rival_after(
        monkeypatch,
        QuerySet,
        "exists",
        lambda: BlockVariant.objects.filter(pk=other.pk).update(identifier="taken"),
        when=_variant_query,
    )

    response = client.post(
        "/streams/v1/variants/",
        json={"identifier": "taken", "name": "New", "block_id": block.id, "collection_id": collection.id},
    )

    assert response.status_code == 409, response.content
    assert not BlockVariant.objects.filter(name="New").exists()


def test_two_defaults_at_once_answer_409(client, block, monkeypatch):
    """Two variants made the default at once: the later one is refused, nothing written.

    That race lives inside the update's transaction (between clearing the old
    default and saving), so the rival writes there, just before the save, and
    the rollback takes its write too; a real rival's would stay.
    """
    old_default = BlockVariantFactory(block=block, collection=None, is_default=True)
    variant = BlockVariantFactory(block=block, collection=None)
    rival = BlockVariantFactory(block=block, collection=None)
    save = BlockVariant.save

    def rival_first(self, *args, **kwargs):
        BlockVariant.objects.filter(pk=rival.pk).update(is_default=True)
        save(self, *args, **kwargs)

    monkeypatch.setattr(BlockVariant, "save", rival_first)

    response = client.put(
        f"/streams/v1/variants/{variant.id}/",
        json={"is_default": True, "name": "Renamed"},
        headers={"If-Match": variant_etag(variant)},
    )

    assert response.status_code == 409, response.content
    assert "default" in response.json()["detail"]
    variant.refresh_from_db()
    old_default.refresh_from_db()
    assert not variant.is_default and variant.name != "Renamed"
    assert old_default.is_default


def test_a_new_default_racing_another_answers_409(client, block, monkeypatch):
    """Created as the default while another request makes a different variant the default."""
    rival = BlockVariantFactory(block=block, collection=None)
    save = BlockVariant.save

    def rival_first(self, *args, **kwargs):
        BlockVariant.objects.filter(pk=rival.pk).update(is_default=True)
        save(self, *args, **kwargs)

    monkeypatch.setattr(BlockVariant, "save", rival_first)

    response = client.post(
        "/streams/v1/variants/",
        json={"identifier": "new", "name": "New", "block_id": block.id, "is_default": True},
    )

    assert response.status_code == 409, response.content
    assert "default" in response.json()["detail"]
    assert not BlockVariant.objects.filter(identifier="new").exists()
