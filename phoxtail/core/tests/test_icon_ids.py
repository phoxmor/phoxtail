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


def test_every_icon_the_admin_draws_is_in_wagtails_sprite(db):
    """Wagtail's icon tag names an icon by its id after "icon-" (core's
    photo_camera is photo-camera there), not by its file name: a wrong name
    draws an empty box, without a word."""
    from wagtail.admin.icons import get_icons

    registered = set(re.findall(r'id="icon-([^"]+)"', get_icons()))
    package = CORE.parent
    used = {
        (str(path.relative_to(package)), name)
        for path in package.glob("*/templates/**/*.html")
        for name in re.findall(r'{%\s*icon\s+name="([^"]+)"', path.read_text())
    }
    assert sorted((path, name) for path, name in used if name not in registered) == []
