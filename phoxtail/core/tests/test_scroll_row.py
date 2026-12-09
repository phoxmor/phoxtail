"""A row that outgrows its box scrolls sideways as a scroll row
(.phx-scroll-row).

Its fades are CSS, driven by the scroll, and keeping its picked item in
view is JS, so what is pinned here is the contract: every page with core
loads both, the fades need no script, and the picked item is found by the
ARIA a caller already writes, or by a checked radio.
"""

import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.template.loader import render_to_string


def _static(path):
    """The file's code, without its /* */ comments, so a comment that names
    a property is never taken for the property itself."""
    text = Path(finders.find(f"phoxtail_core/{path}")).read_text()
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def test_every_page_with_core_loads_the_scroll_row():
    assert "phoxtail_core/js/scroll_row.js" in render_to_string("phoxtail_core/scripts.html")
    stylesheets = Path(__file__).parents[1] / "templates/phoxtail_core/stylesheets.html"
    assert "phoxtail_core/css/components/scroll_row.css" in stylesheets.read_text()
    assert finders.find("phoxtail_core/css/components/scroll_row.css")


def test_the_scroll_drives_the_fades_where_it_can():
    """No script marks a fade, so a redraw has nothing to drop; a browser
    without scroll timelines gets no fade rather than one stuck on."""
    css = _static("css/components/scroll_row.css")
    supports = css.index("@supports (animation-timeline: scroll())")
    assert css.index("mask-image") > supports
    assert css.index("animation-timeline: scroll(self inline), scroll(self inline);") > supports
    assert "classList" not in _static("js/scroll_row.js")


def test_the_picked_item_is_kept_clear_of_one_registered_length():
    """The script reads the fade's width in pixels, which only a registered
    length gives back, and the browser's own scrolling keeps the same room."""
    css = _static("css/components/scroll_row.css")
    assert "@property --phx-scroll-row-fade {" in css
    assert "scroll-padding-inline: var(--phx-scroll-row-fade);" in css
    assert "--phx-scroll-row-fade" in _static("js/scroll_row.js")


def test_the_picked_item_is_the_one_its_caller_marks_for_a_screen_reader():
    script = _static("js/scroll_row.js")
    assert (
        """var PICKED = '[aria-current]:not([aria-current="false"]), [aria-selected="true"], """
        """[type="radio"]:checked + label';"""
    ) in script


def test_a_checked_radio_is_followed_through_its_change():
    """Checking a radio, by a click or an arrow key, changes no attribute,
    so the row hears of it from the change event."""
    script = _static("js/scroll_row.js")
    assert "document.addEventListener('change'," in script
