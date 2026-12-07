"""Core's UI colors and motion are defined once, page-wide, in main.css:
every UI color turns for a dark page, and every movement takes its length
from one duration scale."""

import re
from pathlib import Path

import phoxtail

PACKAGE = Path(phoxtail.__file__).parent
MAIN = PACKAGE / "core/static/phoxtail_core/css/main.css"
SHEETS = sorted(PACKAGE.glob("*/static/**/*.css"))
TEMPLATES = sorted(PACKAGE.glob("*/templates/**/*.html"))
TIME = re.compile(r"(?<![\w.-])\d*\.?\d+m?s\b")
UI_COLORS = ("text", "text-muted", "line", "line-faint", "fill", "brand", "on-brand", "danger")


def _block(css, opening):
    start = css.index(opening) + len(opening)
    return css[start : css.index("\n}", start)]


def test_core_borrows_no_md_sys_names():
    borrowing = [path.relative_to(PACKAGE) for path in SHEETS + TEMPLATES if "--md-sys-" in path.read_text()]

    assert borrowing == []


def test_every_ui_color_turns_for_a_dark_page():
    css = MAIN.read_text()
    dark = re.search(r"@media \(prefers-color-scheme: dark\) \{\s*:root \{([^}]*--phx-text:[^}]*)\}", css).group(1)

    for color in UI_COLORS:
        assert len(re.findall(rf"--phx-{color}: [^;]+;", css)) == 2
        assert f"--phx-{color}:" in dark


def test_every_movement_takes_its_length_from_the_scale():
    # Only an endless loop keeps its own rhythm, with the delays that stagger
    # it; a zero length is no movement at all.
    literal = [
        f"{sheet.relative_to(PACKAGE)}: {line.strip()}"
        for sheet in SHEETS
        if sheet != MAIN
        for line in sheet.read_text().splitlines()
        if "infinite" not in line
        and not re.search(r":nth-child\(.*animation-delay", line)
        and any(time.group() != "0s" for time in TIME.finditer(line))
    ]

    assert literal == []


def test_reduced_motion_ends_every_movement_at_once():
    css = MAIN.read_text()
    scale = set(re.findall(r"(--phx-duration-[\w-]+):", css))
    reduced = dict(
        re.findall(
            r"(--phx-duration-[\w-]+):\s*([^;]+);",
            _block(css, "@media (prefers-reduced-motion: reduce) {"),
        )
    )

    assert scale and set(reduced) == scale
    # After the scale, or the cascade keeps the full lengths.
    assert css.index("@media (prefers-reduced-motion: reduce)") > css.index("--phx-duration-long4:")
    # Above 0, so every animation still ends and the modal hears it.
    assert set(reduced.values()) == {"0.01ms"}


def test_the_drawer_and_the_scrim_are_on_the_scale():
    css = MAIN.read_text()

    for length in ("--phx-drawer-duration", "--phx-scrim-duration"):
        assert re.search(length + r": var\(--phx-duration-\w+\);", css)
