from functools import cached_property, partial
from typing import TYPE_CHECKING

from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured, PermissionDenied, ValidationError
from django.db import transaction
from django.utils.translation import pgettext

if TYPE_CHECKING:
    from django import forms

    from ....services.base import UserService


FIELD_PERMISSIONS_HOOK = "phoxtail_account_field_permissions"

# The permission to enter the admin: the settings that change only its screens.
_ADMIN = ("wagtailadmin.access_admin",)


class UserServicePublicUpdate:
    """Public domain operation: a person changes one section of their own
    account, through that section's forms and no others.

    Each field names the Django permissions it needs, as a dashboard widget
    does (none: everyone), so what a screen may change is the service's
    decision, not the screen's: a form holds only the fields that apply to
    the person, and a save is refused when it carries forms of another
    section or fields the person may not change. A field named nowhere
    applies to no one, so one added later (ours, or Wagtail's in an
    upgrade) stays hidden until it is given its permissions.

    A field is named by the setting it edits, the model field, as Django
    names it (``wagtailusers.UserProfile.current_time_zone``), so the name
    holds whichever form shows it. An app widens a field, never narrows it,
    through the ``phoxtail_account_field_permissions`` hook: a function
    answering a dictionary of such names and their permissions, and the
    field shows to whoever holds the permissions any declaration names::

        @hooks.register("phoxtail_account_field_permissions")
        def account_field_permissions():
            return {"wagtailusers.UserProfile.current_time_zone": ()}

    Saved as Wagtail's own account page saves: every form checked first,
    then all in one transaction, with Wagtail's history entry. Forms that
    change nothing save nothing and leave no history entry.
    """

    section: str

    def __init__(self, service: "UserService") -> None:
        self.service = service

    def get_form_classes(self) -> dict[str, type["forms.ModelForm"]]:
        """The section's forms, by their prefix."""
        raise NotImplementedError

    def get_field_permissions(self) -> dict[str, tuple[str, ...]]:
        """The permissions each of the section's fields needs, by the model
        field it edits (field_name); an empty tuple for everyone."""
        raise NotImplementedError

    def allows(self, form_class: type["forms.ModelForm"], name: str) -> bool:
        """Whether a form's field applies to the person: they hold the
        permissions phoxtail names for it, or those an app names through the
        hook. A field named nowhere applies to no one."""
        user = self.service.user
        assert user is not None, "authorize() refuses anyone not signed in"
        field = field_name(form_class, name)
        found = [declared[field] for declared in self.declared if field in declared]
        return any(user.has_perms(permissions) for permissions in found)

    @cached_property
    def declared(self) -> list[dict[str, tuple[str, ...]]]:
        """phoxtail's declaration of the section's field permissions, then
        each app's, read once for the operation."""
        from wagtail import hooks

        return [
            self.get_field_permissions(),
            *(checked_hook_answer(hook) for hook in hooks.get_hooks(FIELD_PERMISSIONS_HOOK)),
        ]

    def get_instance(self, prefix: str):
        """The row a form edits."""
        return self.service.user

    def get_forms(self, data=None, files=None) -> dict[str, "forms.ModelForm"]:
        """The section's forms, keyed by prefix, holding only the fields that
        apply to the person; a form left with none (Wagtail also drops what
        does not apply) is left out. Bound when given data."""
        bound = {"data": data, "files": files} if data is not None else {}
        section_forms = {}
        for prefix, form_class in self.get_form_classes().items():
            form = form_class(instance=self.get_instance(prefix), prefix=prefix, **bound)
            for name in [name for name in form.fields if not self.allows(form_class, name)]:
                del form.fields[name]
            if form.fields:
                section_forms[prefix] = form
        return section_forms

    def authorize(self) -> None:
        user = self.service.user
        if user is None or not user.is_authenticated:
            raise PermissionDenied

    def validate(self, forms: dict[str, "forms.ModelForm"]) -> None:
        # Only this section's own forms, on the person's own rows, with only
        # the fields that apply to them: a form built by hand with every
        # field would otherwise save what get_forms() leaves out.
        form_classes = self.get_form_classes()
        for prefix, form in forms.items():
            if type(form) is not form_classes.get(prefix) or form.instance != self.get_instance(prefix):
                raise PermissionDenied
            if not all(self.allows(type(form), name) for name in form.fields):
                raise PermissionDenied
        # Every form is checked, so each shows its own errors.
        if not all([form.is_valid() for form in forms.values()]):
            raise ValidationError(pgettext("form", "Please correct the errors below."), code="invalid")

    def perform(self, forms: dict[str, "forms.ModelForm"]) -> None:
        from wagtail.log_actions import log

        with transaction.atomic():
            for form in forms.values():
                form.save()
        # The person named as who made the change: outside the admin no log
        # context names them (Wagtail's admin door sets one).
        log(self.service.user, "wagtail.edit", user=self.service.user)

    def execute(self, forms: dict[str, "forms.ModelForm"]) -> bool:
        """Whether anything was saved."""
        self.authorize()
        self.validate(forms)
        if not any(form.has_changed() for form in forms.values()):
            return False
        self.perform(forms)
        return True


class UserServicePublicUpdateWithPhoto(UserServicePublicUpdate):
    """An operation whose forms may change the person's photo: the photo it
    replaces or removes is deleted with its thumbnails once the save has
    committed, so a save that fails keeps the photo it still shows."""

    def get_field_permissions(self):
        return {_user_field("avatar"): ()}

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


class UserServicePublicUpdateProfile(UserServicePublicUpdateWithPhoto):
    """The person's profile: their name, birth date, gender, country,
    phone number and photo (phoxtail's user)."""

    section = "profile"

    def get_form_classes(self):
        from ....forms import UserProfileForm

        return {"profile": UserProfileForm}

    def get_field_permissions(self):
        names = ("first_name", "last_name", "born_at", "gender", "country", "phone_number")
        return {**super().get_field_permissions(), **{_user_field(name): () for name in names}}


class UserServicePublicUpdatePhoto(UserServicePublicUpdateWithPhoto):
    """The person's photo alone: a new file, or a clear to remove it."""

    section = "photo"

    def get_form_classes(self):
        from ....forms import UserPhotoForm

        return {"photo": UserPhotoForm}


class UserServicePublicUpdateWagtailProfile(UserServicePublicUpdate):
    """A section kept on Wagtail's user profile, so that Wagtail's own
    screens follow it. Reading never writes the row: a person who has
    saved nothing gets an unsaved one with Wagtail's defaults, and only a
    save that changes something creates it."""

    def get_instance(self, prefix: str):
        return self.profile

    @cached_property
    def profile(self):
        """One row for the whole request, kept on the user: the section's
        forms, the check of the save and what is read after it (the
        language of its message) share it, though the gateway builds an
        operation for each. Each given its own copy, one form would save
        over another's changes, and a save would be refused as forms on
        another row. An unsaved row is kept on the user by Django itself
        (a one-to-one sets both ends) and writes nothing."""
        from wagtail.users.models import UserProfile

        user = self.service.user
        return getattr(user, "wagtail_userprofile", None) or UserProfile(user=user)


class UserServicePublicUpdatePreferences(UserServicePublicUpdateWagtailProfile):
    """Wagtail's preferences: theme and contrast for everyone, as every
    page follows them; density, keyboard shortcuts, language and time zone
    for someone who may enter the admin, whose screens they change.
    Language and time zone only where more than one is on offer."""

    section = "preferences"

    def get_form_classes(self):
        from wagtail.admin.forms.account import LocalePreferencesForm

        from ....forms import ThemePreferencesPublicForm

        return {"theme": ThemePreferencesPublicForm, "locale": LocalePreferencesForm}

    def get_field_permissions(self):
        everyone = {f"wagtailusers.UserProfile.{name}": () for name in ("theme", "contrast")}
        admin = ("density", "keyboard_shortcuts", "preferred_language", "current_time_zone")
        return {**everyone, **{f"wagtailusers.UserProfile.{name}": _ADMIN for name in admin}}


class UserServicePublicUpdateNotifications(UserServicePublicUpdateWagtailProfile):
    """Wagtail's notifications, about pages in the admin: for someone who
    may enter it, and of those only the ones they may act on (Wagtail's
    own rule); none when they may act on none."""

    section = "notifications"

    def get_form_classes(self):
        from ....forms import NotificationPreferencesPublicForm

        return {"notifications": NotificationPreferencesPublicForm}

    def get_field_permissions(self):
        names = (
            "submitted_notifications",
            "approved_notifications",
            "rejected_notifications",
            "updated_comments_notifications",
        )
        return {f"wagtailusers.UserProfile.{name}": _ADMIN for name in names}


# Every section of the account, each its own operation.
UPDATES = (
    UserServicePublicUpdateProfile,
    UserServicePublicUpdatePhoto,
    UserServicePublicUpdatePreferences,
    UserServicePublicUpdateNotifications,
)


def field_name(form_class: type["forms.ModelForm"], name: str) -> str | None:
    """The setting a form's field edits: its model field, as Django names it
    (``app_label.Model.field``); None for a field the model lacks."""
    try:
        return str(form_class._meta.model._meta.get_field(name))
    except FieldDoesNotExist:
        return None


def _user_field(name: str) -> str:
    """A field of the user model, which a project may replace with its own."""
    from django.contrib.auth import get_user_model

    return str(get_user_model()._meta.get_field(name))


def checked_hook_answer(hook) -> dict[str, tuple[str, ...]]:
    """A hook's answer, refused whole when it names a field the account has
    none of, or permissions that are not a tuple of ``app_label.codename``
    names: a lone string would be checked letter by letter and take every
    account page down, and a misspelled name would widen nothing, without a
    word. The system check runs it at startup too."""
    from ....services.base import UserService

    answer = hook()
    where = f"The {FIELD_PERMISSIONS_HOOK} hook {hook.__module__}.{hook.__qualname__}"
    if not isinstance(answer, dict):
        raise ImproperlyConfigured(f"{where} answers {answer!r}, not a dictionary of fields.")
    fields = {
        field_name(form_class, name)
        for update in UPDATES
        for form_class in update(UserService()).get_form_classes().values()
        for name in form_class.base_fields
    }
    for field, permissions in answer.items():
        if field not in fields:
            raise ImproperlyConfigured(f"{where} names {field!r}: the account has no such field.")
        if not isinstance(permissions, tuple) or any(
            not isinstance(permission, str) or permission.count(".") != 1 for permission in permissions
        ):
            raise ImproperlyConfigured(
                f"{where} gives {field!r} the permissions {permissions!r}, not a tuple of 'app_label.codename' names."
            )
    return answer
