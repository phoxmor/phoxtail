"""The theme a person chose: light, dark, or none (the device decides),
and their contrast: more, or none (the device decides).

Both are Wagtail's own preferences, kept on its user profile, so the
admin, the portal and every core page follow the same setting. The server
writes them on the page's root as ``data-phx-theme`` and
``data-phx-contrast``; ``main.css`` alone turns them into colors.
"""

from wagtail.users.models import UserProfile

THEMES = ("light", "dark")


def _profile(user):
    """The person's Wagtail profile, read without creating it, as Wagtail's
    own admin does: a page view never writes a row."""
    return getattr(user, "wagtail_userprofile", None) if user is not None else None


def saved_theme(user) -> str | None:
    """The person's saved theme, or None under System or with no profile."""
    theme = getattr(_profile(user), "theme", None)
    return theme if theme in THEMES else None


def saved_contrast(user) -> str | None:
    """ "more" when the person chose More contrast, else None: System, or
    no profile."""
    contrast = getattr(_profile(user), "contrast", None)
    return "more" if contrast == UserProfile.AdminContrastThemes.MORE_CONTRAST else None


def mark_page(request, theme: str | None) -> None:
    """Record the theme a page's root was marked with, for what the page
    draws below it (theme_attributes)."""
    if request is not None:
        request.phx_page_theme = theme


def page_theme(request) -> str | None:
    """The theme the page's root was marked with, or None when it carries
    no mark (System, or no root on this response, such as a partial): then
    a part drawn in two versions draws both, the page's theme showing one."""
    return getattr(request, "phx_page_theme", None)
