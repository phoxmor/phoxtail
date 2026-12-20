from functools import cached_property, partial
from typing import TYPE_CHECKING

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils.translation import pgettext

if TYPE_CHECKING:
    from django import forms

    from ....services.base import UserService


class UserServicePublicUpdate:
    """Public domain operation: a person changes one section of their own
    account, through that section's forms and no others.

    Each section is its own operation with its own rule, so what a screen
    may change is the service's decision, not the screen's: a page that
    asks for a section the person may not change is refused, and forms of
    another section handed to a save are refused too. Saved as Wagtail's own
    account page saves: every form checked first, then all in one
    transaction, with Wagtail's history entry. Forms that change nothing
    save nothing and leave no history entry.
    """

    def __init__(self, service: "UserService") -> None:
        self.service = service

    def get_form_classes(self) -> dict[str, type["forms.ModelForm"]]:
        """The section's forms, by their prefix."""
        raise NotImplementedError

    def get_instance(self, prefix: str):
        """The row a form edits."""
        return self.service.user

    def get_forms(self, data=None, files=None) -> dict[str, "forms.ModelForm"]:
        """The section's forms that apply to the person, keyed by prefix:
        a form left with no fields (Wagtail drops what does not apply) is
        left out. Bound when given data."""
        bound = {"data": data, "files": files} if data is not None else {}
        section_forms = {
            prefix: form_class(instance=self.get_instance(prefix), prefix=prefix, **bound)
            for prefix, form_class in self.get_form_classes().items()
        }
        return {prefix: form for prefix, form in section_forms.items() if form.fields}

    def authorize(self) -> None:
        user = self.service.user
        if user is None or not user.is_authenticated:
            raise PermissionDenied

    def validate(self, forms: dict[str, "forms.ModelForm"]) -> None:
        # Only this section's own forms, on the person's own rows.
        form_classes = self.get_form_classes()
        for prefix, form in forms.items():
            if type(form) is not form_classes.get(prefix) or form.instance != self.get_instance(prefix):
                raise PermissionDenied
        # Every form is checked, so each shows its own errors.
        if not all([form.is_valid() for form in forms.values()]):
            raise ValidationError(pgettext("form", "Please correct the errors below."), code="invalid")

    def perform(self, forms: dict[str, "forms.ModelForm"]) -> None:
        from wagtail.log_actions import log

        with transaction.atomic():
            for form in forms.values():
                form.save()
        log(self.service.user, "wagtail.edit")

    def execute(self, forms: dict[str, "forms.ModelForm"]) -> bool:
        """Whether anything was saved."""
        self.authorize()
        self.validate(forms)
        if not any(form.has_changed() for form in forms.values()):
            return False
        self.perform(forms)
        return True


class _DeletesOldPhoto(UserServicePublicUpdate):
    """An operation whose forms may change the person's photo: the photo it
    replaces or removes is deleted with its thumbnails once the save has
    committed, so a save that fails keeps the photo it still shows."""

    def perform(self, forms: dict[str, "forms.ModelForm"]) -> None:
        user = self.service.user
        assert user is not None, "authorize() refuses a save without a person"
        # The form has already set its file on the user: the old one is the saved row's.
        old = user._meta.model._default_manager.filter(pk=user.pk).values_list("avatar", flat=True).first()
        super().perform(forms)
        if old and old != user.avatar.name:
            transaction.on_commit(partial(_delete_photo, user, old), robust=True)


def _delete_photo(user, name: str) -> None:
    """The file of a photo no longer shown, with sorl's thumbnails of it and
    its records of them."""
    from django.db.models.fields.files import FieldFile
    from sorl.thumbnail import delete

    field = user._meta.get_field("avatar")
    delete(FieldFile(user, field, name))


class UserServicePublicUpdateProfile(_DeletesOldPhoto):
    """The person's profile: their name, birth date, gender, country,
    phone number and photo (phoxtail's user)."""

    def get_form_classes(self):
        from ....forms import UserProfileForm

        return {"profile": UserProfileForm}


class UserServicePublicUpdatePhoto(_DeletesOldPhoto):
    """The person's photo alone: a new file, or a clear to remove it."""

    def get_form_classes(self):
        from ....forms import UserPhotoForm

        return {"photo": UserPhotoForm}


class UserServicePublicUpdateWagtailProfile(UserServicePublicUpdate):
    """A section kept on Wagtail's user profile, so that Wagtail's own
    screens follow it: only for a person who may enter the admin, as on
    Wagtail's own account page. Building its forms creates the profile, as
    that page does; set on the user too, so that what the request reads
    after a save (the language of its message) is the saved row."""

    def authorize(self) -> None:
        super().authorize()
        user = self.service.user
        if user is None or not user.has_perm("wagtailadmin.access_admin"):
            raise PermissionDenied

    def get_instance(self, prefix: str):
        return self.profile

    @cached_property
    def profile(self):
        """One row for the whole request: the section's forms, the check of
        the save and what is read after it share it. Each given its own copy,
        one form would save over another's changes, and the language read
        after a save would be the one before it."""
        from wagtail.users.models import UserProfile

        user = self.service.user
        profile = getattr(user, "wagtail_userprofile", None)
        if profile is None:
            profile = UserProfile.get_for_user(user)
            user.wagtail_userprofile = profile
        return profile


class UserServicePublicUpdatePreferences(UserServicePublicUpdateWagtailProfile):
    """Wagtail's preferences: theme, contrast, density and keyboard
    shortcuts; language and time zone where more than one is on offer."""

    def get_form_classes(self):
        from wagtail.admin.forms.account import LocalePreferencesForm

        from ....forms import ThemePreferencesAdminForm

        return {"theme": ThemePreferencesAdminForm, "locale": LocalePreferencesForm}


class UserServicePublicUpdateNotifications(UserServicePublicUpdateWagtailProfile):
    """Wagtail's notifications: only those the person may act on, none when
    they may act on none."""

    def get_form_classes(self):
        from ....forms import NotificationPreferencesAdminForm

        return {"notifications": NotificationPreferencesAdminForm}
