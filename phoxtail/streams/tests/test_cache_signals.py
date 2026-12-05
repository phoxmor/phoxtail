"""A block write clears the caches when its transaction commits, not before:
a clear before commit lets another worker cache the old rows for good."""

import pytest
from django.db import transaction
from wagtail.models import Locale, Site

from phoxtail.streams.cache import get_cache_generation
from phoxtail.streams.models import SharedBlock

from .factories import BlockFactory, BlockVariantFactory

pytestmark = pytest.mark.django_db


def make_shared_block():
    return SharedBlock.objects.create(
        block=BlockFactory(is_shared=True),
        site=Site.objects.get(is_default_site=True),
        locale=Locale.get_default(),
    )


WRITES = {
    "block": BlockFactory,
    "variant": BlockVariantFactory,
    "shared block": make_shared_block,
}


@pytest.mark.parametrize("write", WRITES.values(), ids=WRITES.keys())
def test_a_write_clears_on_commit(write, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        row = write()
        before = get_cache_generation()
        row.save()
        assert get_cache_generation() == before
    assert get_cache_generation() != before


@pytest.mark.parametrize("write", WRITES.values(), ids=WRITES.keys())
def test_a_delete_clears_on_commit(write, django_capture_on_commit_callbacks):
    row = write()
    before = get_cache_generation()
    with django_capture_on_commit_callbacks(execute=True):
        row.delete()
        assert get_cache_generation() == before
    assert get_cache_generation() != before


def test_a_rolled_back_write_clears_nothing(django_capture_on_commit_callbacks):
    before = get_cache_generation()
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(RuntimeError), transaction.atomic():
            make_shared_block()
            raise RuntimeError
    assert get_cache_generation() == before


def test_deleting_a_page_a_shared_block_links_to_clears_on_commit(django_capture_on_commit_callbacks):
    import uuid

    from django.contrib.contenttypes.models import ContentType
    from wagtail.models import Page, ReferenceIndex

    page = Page.get_first_root_node().add_child(instance=Page(title="Linked", slug="linked"))
    shared = make_shared_block()
    ReferenceIndex.objects.create(
        content_type=ContentType.objects.get_for_model(SharedBlock),
        base_content_type=ContentType.objects.get_for_model(SharedBlock),
        object_id=str(shared.pk),
        to_content_type=ContentType.objects.get_for_model(Page),
        to_object_id=str(page.pk),
        model_path="content",
        content_path="content",
        content_path_hash=uuid.uuid4(),
    )
    before = get_cache_generation()
    with django_capture_on_commit_callbacks(execute=True):
        page.delete()
        assert get_cache_generation() == before
    assert get_cache_generation() != before


def _page_type():
    from django.contrib.contenttypes.models import ContentType
    from wagtail.models import Page

    return ContentType.objects.get_for_model(Page)


LINK_CHANGES = {
    "add": lambda block: block.page_types.add(_page_type()),
    "remove": lambda block: block.page_types.remove(_page_type()),
    "clear": lambda block: block.page_types.clear(),
}


@pytest.mark.parametrize("change", LINK_CHANGES.values(), ids=LINK_CHANGES.keys())
def test_a_page_types_change_clears_on_commit(change, django_capture_on_commit_callbacks):
    block = BlockFactory()
    if change is not LINK_CHANGES["add"]:
        block.page_types.add(_page_type())
    before = get_cache_generation()
    with django_capture_on_commit_callbacks(execute=True):
        change(block)
        assert get_cache_generation() == before
    assert get_cache_generation() != before
