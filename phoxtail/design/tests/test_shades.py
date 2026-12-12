"""``SHADES`` names the palette's shade fields, so code can reach them by number."""

from phoxtail.design.models import SHADES, Palette


def test_the_shades_are_the_palettes_shade_fields():
    fields = [f.name for f in Palette._meta.get_fields() if f.name.startswith("shade_")]
    assert fields == [f"shade_{shade}" for shade in SHADES]
