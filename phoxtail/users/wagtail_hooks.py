from django.urls import include, path
from wagtail import hooks

from .avatars import avatar_url


@hooks.register("get_avatar_url")
def phoxtail_avatar_url(user, size):
    """Wagtail's avatars show the person's phoxtail photo or initials, always:
    an answer here keeps Wagtail's own upload and default picture out."""
    if hasattr(user, "avatar"):
        return avatar_url(user, size)
    return None


@hooks.register("register_admin_urls")
def register_account_admin_urls():
    """The account page's drawers, under its address: the page itself takes
    Wagtail's own account address in the project's URLs, ahead of Wagtail's."""
    return [path("account/", include("phoxtail.users.admin.urls"))]
