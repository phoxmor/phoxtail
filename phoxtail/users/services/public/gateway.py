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
    the account is its own operation, and each of its fields names the
    permissions it needs, so a screen draws what the service returns and
    reaches only what the person may change.

    Public means a person acting on their own rows, as against admin, staff
    acting on anyone's: not a screen. The admin's Account page is a person
    changing their own account, so it saves through here as the public
    portal's does.
    """

    # The account's sections, in the order a screen shows them; the photo
    # is changed from the profile, in place.
    account_sections = ("profile", "preferences", "notifications")

    def __init__(self, service: "UserService") -> None:
        self.service = service

    def _update(self, section: str) -> "UserServicePublicUpdate":
        from .operations.update import UPDATES

        return {update.section: update for update in UPDATES}[section](self.service)

    def get_account_sections(self) -> dict[str, dict[str, "forms.ModelForm"]]:
        """The account's sections with something left for the person to
        change, in order, each with its unbound forms: a section none of
        whose fields applies to them is left out."""
        sections = {section: self.get_update_forms(section) for section in self.account_sections}
        return {section: forms for section, forms in sections.items() if forms}

    def get_update_forms(self, section: str, data=None, files=None) -> dict[str, "forms.ModelForm"]:
        """A section's forms, keyed by their prefix, holding only the fields
        that apply to the person; bound when given data. Empty when none
        applies; PermissionDenied with no one signed in."""
        operation = self._update(section)
        operation.authorize()
        return operation.get_forms(data, files)

    def update(self, section: str, forms: dict[str, "forms.ModelForm"]) -> bool:
        """Save a section from its own forms, all or none: a form with errors
        refuses the whole save (ValidationError), its errors left on the
        form; forms of another section, or holding a field that does not
        apply to the person, are refused (PermissionDenied).
        Whether anything was saved: forms that change nothing save nothing."""
        return self._update(section).execute(forms)
