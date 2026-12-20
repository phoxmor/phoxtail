from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from django import forms

    from ..base import UserService
    from .operations import UserServicePublicUpdate


class UserServicePublicGateway:
    """Gateway to all public domain operations for users: what a person
    does with their own account.

    The service's user is always the person acting, never one named by the
    request: each operation changes their own rows only. Each section of
    the account is its own operation with its own rule (Wagtail's
    preferences and notifications only for someone who may enter the
    admin), so a screen reaches only what the person may change there.
    """

    def __init__(self, service: "UserService") -> None:
        self.service = service

    def _update(self, section: str) -> "UserServicePublicUpdate":
        from . import operations

        return {
            "profile": operations.UserServicePublicUpdateProfile,
            "photo": operations.UserServicePublicUpdatePhoto,
            "preferences": operations.UserServicePublicUpdatePreferences,
            "notifications": operations.UserServicePublicUpdateNotifications,
        }[section](self.service)

    def get_update_forms(self, section: str, data=None, files=None) -> dict[str, "forms.ModelForm"]:
        """A section's forms that apply to the person, keyed by their prefix;
        bound when given data. Empty when none applies; PermissionDenied
        when the person may not change the section."""
        operation = self._update(section)
        operation.authorize()
        return operation.get_forms(data, files)

    def update(self, section: str, forms: dict[str, "forms.ModelForm"]) -> bool:
        """Save a section from its own forms, all or none: a form with errors
        refuses the whole save (ValidationError), its errors left on the
        form; forms of another section are refused (PermissionDenied).
        Whether anything was saved: forms that change nothing save nothing."""
        return self._update(section).execute(forms)
