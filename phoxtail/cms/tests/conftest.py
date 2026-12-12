"""Fixtures for the cms tests."""

from __future__ import annotations

import io

import pytest


@pytest.fixture
def image(db, settings, tmp_path):
    """An image of a given size and format; renditions land in a temp folder."""
    from django.core.files.base import ContentFile
    from PIL import Image as PILImage
    from wagtail.images import get_image_model

    settings.MEDIA_ROOT = str(tmp_path)

    def _image(width=512, height=512, extension="png"):
        buffer = io.BytesIO()
        if extension == "svg":
            buffer.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"/>'.encode())
        else:
            PILImage.new("RGBA", (width, height)).save(buffer, format="PNG")
        return get_image_model().objects.create(
            title="Icon",
            file=ContentFile(buffer.getvalue(), name=f"icon.{extension}"),
            width=width,
            height=height,
        )

    return _image


@pytest.fixture
def site(db):
    """The default Site, created by Wagtail's own migrations."""
    from wagtail.models import Site

    return Site.objects.get(is_default_site=True)


@pytest.fixture
def setting(site):
    from phoxtail.cms.models import SiteSetting

    return SiteSetting.for_site(site)


@pytest.fixture
def themed(setting):
    """A palette role the site gives a palette, whose shade N is ``#0000<N>`` in hex."""
    from phoxtail.cms.models import SiteSettingPalette
    from phoxtail.design.models import SHADES, Palette, PaletteRole, PaletteSet

    def _themed(identifier="surface"):
        shades = {f"shade_{shade}": f"#{shade:06d}" for shade in SHADES}
        palette_set, _ = PaletteSet.objects.get_or_create(name="Set", identifier="set")
        palette = Palette.objects.create(palette_set=palette_set, title=identifier.title(), **shades)
        role = PaletteRole.objects.create(name=identifier.title(), identifier=identifier)
        SiteSettingPalette.objects.create(config=setting, palette=palette, role=role)
        return role

    return _themed
