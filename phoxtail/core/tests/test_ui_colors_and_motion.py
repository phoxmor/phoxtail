"""Core's UI colors and motion are defined once, page-wide, in main.css:
every UI color turns for a dark page, the colors that carry meaning take
a stronger shade for More contrast, and every movement takes its length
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


SAVED_DARK = ':root:where([data-phx-theme="dark"])'
SYSTEM_DARK = ":root:where(:not([data-phx-theme]))"


def _rules_at(css, root):
    """Each rule's declarations, in order, whose selector starts with
    ``root`` (a saved choice or the device's), the hiding rules left out."""
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    return [
        re.sub(r"\s+", " ", body).strip()
        for selector, body in rules
        if selector.strip().startswith(root) and "display:" not in body
    ]


def test_a_saved_dark_and_a_dark_device_under_system_set_the_same_values():
    css = MAIN.read_text()
    saved = _rules_at(css, SAVED_DARK)

    assert saved == _rules_at(css, SYSTEM_DARK)
    assert len(saved) == 4  # color-scheme, the UI colors, the surfaces, the controls


# Where the device's scheme is still asked, each for a reason the page's
# theme cannot answer.
ASKS_THE_DEVICE = {
    # The only place the page's theme is turned into colors.
    "core/static/phoxtail_core/css/main.css",
    # Tab icons: the browser's tab strip follows the device, not the page.
    "core/templates/phoxtail_core/favicon.html",
    "core/templates/wagtailadmin/admin_base.html",
    # The initials image: Wagtail's avatar hook knows whose avatar it draws,
    # not who looks at it, so it cannot take the viewer's theme.
    "users/avatars.py",
    # The new project's first blocks, converted with every other block.
    "project_template/__project_name__/migrations/0002_create_homepage.py",
}


def test_nothing_else_asks_the_device_for_its_scheme():
    asking = {
        str(path.relative_to(PACKAGE))
        for pattern in ("*/static/**/*.css", "*/static/**/*.js", "*/templates/**/*.html", "**/*.py")
        for path in PACKAGE.glob(pattern)
        if "/tests/" not in str(path) and "prefers-color-scheme" in path.read_text()
    }

    assert asking == ASKS_THE_DEVICE


def test_only_main_css_sets_the_pages_scheme():
    """A color-scheme set anywhere else would let that part follow the
    device again, past the page's theme."""
    setting = [
        str(path.relative_to(PACKAGE))
        for path in SHEETS
        if path != MAIN and re.search(r"(?<![\w-])color-scheme\s*:", path.read_text())
    ]

    assert setting == []


def test_every_ui_color_turns_for_a_dark_page():
    css = MAIN.read_text()
    dark = next(rule for rule in _rules_at(css, SAVED_DARK) if "--phx-text:" in rule)

    for color in UI_COLORS:
        assert len(re.findall(rf"--phx-{color}: (?!var\(--phx-)[^;]+;", css)) == 3
        assert f"--phx-{color}:" in dark


SAVED_MORE = ':root:where([data-phx-contrast="more"])'
SYSTEM_MORE = ":root:where(:not([data-phx-contrast]))"
MORE_CONTRAST = ("text-muted", "line", "line-faint", "brand-text", "danger", "warning")


def test_a_saved_more_contrast_and_a_device_asking_for_it_set_the_same_values():
    css = MAIN.read_text()
    saved = _rules_at(css, SAVED_MORE)

    assert saved == _rules_at(css, SYSTEM_MORE)
    shades = [f"--phx-{color}: var(--phx-{color}-more-contrast);" for color in MORE_CONTRAST]
    # What floats turns solid: nothing shows through behind its text.
    assert saved == [" ".join([*shades, "--phx-floating-glass: var(--phx-floating-background);"])]


def test_every_more_contrast_color_has_a_shade_in_each_scheme():
    css = MAIN.read_text()

    for color in MORE_CONTRAST:
        assert len(re.findall(rf"--phx-{color}-more-contrast: var\(--color-[^;]+;", css)) == 3


def test_more_contrast_comes_after_the_schemes_it_strengthens():
    css = MAIN.read_text()

    assert css.index(SAVED_MORE + " {") > css.index(SYSTEM_DARK + " {\n        --phx-text:")


def test_what_floats_takes_its_blur_from_one_place():
    # modal.css's drawer skin is a surface of its own.
    blurs = {
        value
        for path in SHEETS
        if path.name != "modal.css"
        for value in re.findall(r"^\s*(?:-webkit-)?backdrop-filter: ([^;!]+)", path.read_text(), re.M)
    }

    assert {value.strip() for value in blurs} == {
        "none",
        "var(--phx-floating-blur)",
        "var(--phx-scrim-blur)",
        "var(--phx-segmented-control-thumb-blur)",
    }


# Where the device's contrast is asked: main.css alone, which turns the page's
# contrast into colors.
ASKS_FOR_CONTRAST = {"core/static/phoxtail_core/css/main.css"}


def test_nothing_else_asks_the_device_for_its_contrast():
    asking = {
        str(path.relative_to(PACKAGE))
        for pattern in ("*/static/**/*.css", "*/static/**/*.js", "*/templates/**/*.html")
        for path in PACKAGE.glob(pattern)
        if "prefers-contrast" in path.read_text()
    }

    assert asking == ASKS_FOR_CONTRAST


def test_core_reads_its_own_mark_not_wagtails_contrast_class():
    reading = [str(path.relative_to(PACKAGE)) for path in SHEETS if "w-contrast-" in path.read_text()]

    assert reading == []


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
