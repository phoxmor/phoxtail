from wagtail import hooks

from .avatars import avatar_url


@hooks.register("get_avatar_url")
def phoxtail_avatar_url(user, size):
    """Wagtail's avatars show the person's phoxtail photo or initials, always:
    an answer here keeps Wagtail's own upload and default picture out."""
    if hasattr(user, "avatar"):
        return avatar_url(user, size)
    return None
