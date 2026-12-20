from functools import cached_property
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

    from .admin.gateway import UserServiceAdminGateway
    from .public.gateway import UserServicePublicGateway


class UserService:
    """Service layer for User operations.

    Unlike domain-heavy service layers (subscriptions, events, reservations),
    the User service delegates validation to Django and allauth — they are
    the domain experts for authentication. This service focuses on orchestration:
    atomic user creation + allauth EmailAddress setup + adapter calls.
    """

    def __init__(self, user: Optional["AbstractUser"] = None) -> None:
        self.user = user

    @cached_property
    def admin(self) -> "UserServiceAdminGateway":
        from .admin.gateway import UserServiceAdminGateway

        return UserServiceAdminGateway(self)

    @cached_property
    def public(self) -> "UserServicePublicGateway":
        from .public.gateway import UserServicePublicGateway

        return UserServicePublicGateway(self)

    def get_preferred_language(self) -> str:
        """The language the admin speaks to the person, by Wagtail's own
        rule: their choice, else the active language when the admin offers
        it, else the site's."""
        from wagtail.users.models import UserProfile

        profile = getattr(self.user, "wagtail_userprofile", None) or UserProfile()
        return profile.get_preferred_language()

    def get_theme(self) -> str:
        """The person's theme, in Wagtail's values: "system", "light" or
        "dark"."""
        return self._get_wagtail_preference("theme")

    def get_contrast(self) -> str:
        """The person's contrast, in Wagtail's values: "system" or
        "more_contrast"."""
        return self._get_wagtail_preference("contrast")

    def _get_wagtail_preference(self, name: str) -> str:
        """One of the person's preferences, kept on Wagtail's user profile so
        that Wagtail's own screens follow it too: the saved value, else
        Wagtail's default, with no profile or no one signed in. Read as
        Wagtail's admin reads it, without creating the profile: showing a
        page never writes a row."""
        from wagtail.users.models import UserProfile

        profile = getattr(self.user, "wagtail_userprofile", None)
        if profile is not None:
            return getattr(profile, name)
        return str(UserProfile._meta.get_field(name).default)
