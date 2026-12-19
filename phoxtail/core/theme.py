"""The theme a person chose: light, dark, or none (the device decides).

The choice is Wagtail's own preference, kept on its user profile, so the
admin, the portal and every core page follow the same setting. The server
writes it on the page's root as ``data-phx-theme``; ``main.css`` alone
turns it into colors.
"""

THEMES = ("light", "dark")


def saved_theme(user) -> str | None:
    """The person's saved theme, or None under System or with no profile.

    Reads the profile without creating it, as Wagtail's own admin does: a
    page view never writes a row.
    """
    profile = getattr(user, "wagtail_userprofile", None) if user is not None else None
    theme = getattr(profile, "theme", None)
    return theme if theme in THEMES else None


def mark_page(request, theme: str | None) -> None:
    """Record the theme a page's root was marked with, for what the page
    draws below it (theme_attribute)."""
    if request is not None:
        request.phx_page_theme = theme


def page_theme(request) -> str | None:
    """The theme the page's root was marked with, or None when it carries
    no mark (System, or no root on this response, such as a partial): then
    a part drawn in two versions draws both, the page's theme showing one."""
    return getattr(request, "phx_page_theme", None)
