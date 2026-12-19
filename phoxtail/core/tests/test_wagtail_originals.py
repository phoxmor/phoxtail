"""Wagtail templates core copies whole, because Wagtail gives no block for
what core changes. When Wagtail's original changes, its test fails: compare
the copy with the new original, carry the change over, then update the
hash here."""

import hashlib
from pathlib import Path

import pytest
import wagtail

WAGTAIL = Path(wagtail.__file__).parent

ORIGINALS = {
    # core/templates/wagtailadmin/skeleton.html: the theme mark on <html>.
    "admin/templates/wagtailadmin/skeleton.html": "e24190d53b6e85615e568efc48aae72468f08c0dde5e38a3122673c8bd11b0e2",
}


@pytest.mark.parametrize("path", ORIGINALS)
def test_the_copied_original_is_unchanged(path):
    digest = hashlib.sha256((WAGTAIL / path).read_bytes()).hexdigest()
    assert digest == ORIGINALS[path], f"Wagtail changed {path}: compare core's copy, then update the hash."
