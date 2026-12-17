from urllib.parse import quote

from django.utils.html import escape
from sorl.thumbnail import get_thumbnail

# The initials' colors, core's neutral tone (main.css) on its default surface
# palette: an image cannot read the page's UI colors, so it carries its own,
# light and dark following the device's scheme. The circle is solid (the tint
# mixed into the card color beforehand): the page may follow another scheme
# than the device, and a see-through circle would then put the letters on a
# background they were not made for.
INITIALS_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    "<style>"
    "circle{{fill:rgb(238 238 238)}}"
    "text{{fill:rgb(64 64 64);font:600 40px system-ui,-apple-system,sans-serif}}"
    "@media(prefers-color-scheme:dark){{"
    "circle{{fill:rgb(44 44 44)}}"
    "text{{fill:rgb(212 212 212)}}"
    "}}"
    "</style>"
    '<circle cx="50" cy="50" r="50"/>'
    # Capitals sit on the baseline, centered by half their height: cap
    # height is about 0.71 of the font size in every system font, so the
    # letters' middle meets the circle's (font size 40: 50 + 40 * 0.71 / 2).
    '<text x="50" y="64.2" text-anchor="middle">{initials}</text>'
    "</svg>"
)


def initials(user) -> str:
    """First and last name's first letters, else the username's first, as
    capitals: no letter reaches below the baseline, so they center."""
    if user.first_name or user.last_name:
        return (user.first_name[:1] + user.last_name[:1]).upper()
    return user.get_username()[:1].upper()


def avatar_url(user, size: int) -> str:
    """A person's picture shown at ``size`` pixels: their photo, cropped
    square at three times the size so it stays sharp on dense screens, or
    their initials drawn as an image carried in the address itself."""
    if user.avatar:
        image_format = "PNG" if user.avatar.name.lower().endswith(".png") else "JPEG"
        pixels = size * 3
        return get_thumbnail(user.avatar, f"{pixels}x{pixels}", crop="center", format=image_format).url
    svg = INITIALS_SVG.format(initials=escape(initials(user)))
    return "data:image/svg+xml," + quote(svg)
