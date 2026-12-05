"""
Signal handlers for cache invalidation in the dynamic blocks system.

Every clear waits for the transaction to commit: a clear before commit lets
another worker cache the old rows under the new generation, where they stay.
Outside a transaction, Django runs the clear at once.
"""

from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save


def _clear_blocks_on_commit(**kwargs):
    from phoxtail.streams.cache import clear_block_cache

    transaction.on_commit(clear_block_cache)


def _clear_blocks_if_links_changed(action, **kwargs):
    if action in ("post_add", "post_remove", "post_clear"):
        _clear_blocks_on_commit()


def _clear_shared_blocks_on_commit(**kwargs):
    from phoxtail.streams.cache import clear_shared_block_cache

    transaction.on_commit(clear_shared_block_cache)


def _clear_shared_cache_if_page_referenced(sender, instance, **kwargs):
    from django.contrib.contenttypes.models import ContentType
    from wagtail.models import ReferenceIndex

    from phoxtail.streams.models import SharedBlock

    # Asked now: after a delete commits, the references may be gone.
    shared_block_ct = ContentType.objects.get_for_model(SharedBlock)
    is_referenced = ReferenceIndex.get_references_to(instance).filter(base_content_type=shared_block_ct).exists()
    if is_referenced:
        _clear_shared_blocks_on_commit()


def connect_cache_signals():
    from wagtail.models import Page
    from wagtail.signals import page_published, page_unpublished

    from phoxtail.streams.models import Block, BlockVariant, SharedBlock

    post_save.connect(_clear_blocks_on_commit, sender=Block)
    post_delete.connect(_clear_blocks_on_commit, sender=Block)
    post_save.connect(_clear_blocks_on_commit, sender=BlockVariant)
    post_delete.connect(_clear_blocks_on_commit, sender=BlockVariant)
    m2m_changed.connect(_clear_blocks_if_links_changed, sender=Block.page_types.through)
    post_save.connect(_clear_shared_blocks_on_commit, sender=SharedBlock)
    post_delete.connect(_clear_shared_blocks_on_commit, sender=SharedBlock)

    page_published.connect(_clear_shared_cache_if_page_referenced)
    page_unpublished.connect(_clear_shared_cache_if_page_referenced)
    post_delete.connect(_clear_shared_cache_if_page_referenced, sender=Page)
