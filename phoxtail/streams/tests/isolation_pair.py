"""Run on its own by ``test_cache_isolation.py``, in this order; the name
keeps it out of the suite's collection."""

from phoxtail.streams import cache


def test_fills_the_cache():
    cache._block_cache["left-behind"] = object()


def test_starts_empty():
    assert cache._block_cache == {}
