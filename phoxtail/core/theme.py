"""The theme a person chose: light, dark, or none (the device decides),
and their contrast: more, or none (the device decides).

Both are the person's preferences, read through the users service, so the
admin, the portal and every core page follow the same setting. The server
writes them on the page's root as ``data-phx-theme`` and
``data-phx-contrast``; ``main.css`` alone turns them into colors.
"""

from phoxtail.users.services import UserService

THEMES = ("light", "dark")


def saved_theme(user) -> str | None:
    """The person's saved theme, or None under System, with nothing saved
    or no one signed in."""
    theme = UserService(user).get_theme()
    return theme if theme in THEMES else None


def saved_contrast(user) -> str | None:
    """ "more" when the person chose More contrast, else None: System,
    nothing saved, or no one signed in."""
    return "more" if UserService(user).get_contrast() == "more_contrast" else None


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
