"""Core's icons in Wagtail's sprite."""

import re
from pathlib import Path

CORE = Path(__file__).resolve().parents[1]


def test_every_icon_id_is_unique():
    """Wagtail's sprite reads an icon by its id: two files with one id draw
    one shape for both names."""
    ids = [
        re.search(r'id="(icon-[^"]+)"', path.read_text()).group(1)
        for path in sorted((CORE / "templates/phoxtail_core/svgs").glob("*.html"))
        if 'id="icon-' in path.read_text()
    ]
    assert sorted({i for i in ids if ids.count(i) > 1}) == []
