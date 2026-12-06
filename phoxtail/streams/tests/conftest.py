from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model

from .factories import (
    BlockFactory,
    BlockVariantFactory,
    VariantCollectionFactory,
)

User = get_user_model()


@pytest.fixture
def user():
    return User.objects.create_user(username="testuser", email="test@example.com", password="testpass123")


@pytest.fixture
def superuser():
    return User.objects.create_superuser(username="admin", email="admin@example.com", password="testpass123")


@pytest.fixture
def block():
    return BlockFactory()


@pytest.fixture
def collection():
    return VariantCollectionFactory()


@pytest.fixture
def variant(block, collection):
    return BlockVariantFactory(block=block, collection=collection)


@pytest.fixture
def clears_at_once(monkeypatch):
    """Runs each cache clear at the write, as autocommit would: the test's
    transaction never commits, so a clear waiting for commit never runs."""
    from phoxtail.streams import signals

    monkeypatch.setattr(signals, "transaction", SimpleNamespace(on_commit=lambda fn: fn()))


@pytest.fixture(autouse=True)
def empty_block_caches():
    """Every test starts with empty block caches: a write clears them only
    when it commits, and a test's transaction never does, so a test would
    read what an earlier one cached. The shared generation is left alone."""
    from phoxtail.streams.cache import _clear_local_caches

    _clear_local_caches()
