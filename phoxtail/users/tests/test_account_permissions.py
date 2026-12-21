"""Each setting of the account names the permissions it needs: the users
service hands a screen only the fields that apply to the person, refuses a
save of any other, and a field named nowhere applies to no one."""

import pytest
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django_htmx.middleware import HtmxDetails
from wagtail import hooks
from wagtail.models import ModelLogEntry
from wagtail.users.models import UserProfile

from phoxtail.users.checks import account_field_permissions as account_field_permissions_check
from phoxtail.users.forms import ThemePreferencesPublicForm
from phoxtail.users.services import UserService
from phoxtail.users.services.public import operations
from phoxtail.users.services.public.operations.update import FIELD_PERMISSIONS_HOOK, field_name
from phoxtail.users.views import account_public_view

pytestmark = [pytest.mark.django_db, pytest.mark.urls("phoxtail.users.tests.urls")]

UPDATES = (
    operations.UserServicePublicUpdateProfile,
    operations.UserServicePublicUpdatePhoto,
    operations.UserServicePublicUpdatePreferences,
    operations.UserServicePublicUpdateNotifications,
)


@pytest.fixture
def member(django_user_model):
    """Signed in, with no way into the admin."""
    return django_user_model.objects.create_user(username="member", email="member@example.com", password="x")


@pytest.fixture
def editor(django_user_model):
    """Into the admin, and nothing more."""
    user = django_user_model.objects.create_user(username="editor", email="editor@example.com", password="x")
    group = Group.objects.create(name="Admin access")
    group.permissions.add(Permission.objects.get(codename="access_admin"))
    user.groups.add(group)
    return user


@pytest.fixture
def administrator(django_user_model):
    return django_user_model.objects.create_superuser(username="admin", email="admin@example.com", password="x")


def _fields(forms):
    return {prefix: list(form.fields) for prefix, form in forms.items()}


def _save(user, section, data):
    # As a screen does it: one request builds the forms, the save is a second call.
    service = UserService(user).public
    return service.update(section, service.get_update_forms(section, data))


def test_a_member_gets_their_profile_and_theme_and_contrast_only(member):
    sections = UserService(member).public.get_account_sections()

    assert list(sections) == ["profile", "preferences"]
    assert _fields(sections["preferences"]) == {"theme": ["theme", "contrast"]}


def test_a_member_with_page_permissions_but_no_way_into_the_admin_gets_no_notifications(member):
    group = Group.objects.create(name="Page publishers")
    group.permissions.add(*Permission.objects.filter(codename__in=["add_page", "change_page", "publish_page"]))
    member.groups.add(group)

    assert "notifications" not in UserService(member).public.get_account_sections()


def test_an_administrators_forms_are_wagtails_whole_forms(administrator):
    sections = UserService(administrator).public.get_account_sections()

    assert list(sections) == ["profile", "preferences", "notifications"]
    for section, forms in sections.items():
        operation = UserService(administrator).public._update(section)
        for prefix, form_class in operation.get_form_classes().items():
            whole = form_class(instance=operation.get_instance(prefix), prefix=prefix)
            assert list(forms[prefix].fields) == list(whole.fields)


def test_a_members_theme_saves_and_their_portal_follows_it(member, rf):
    assert _save(member, "preferences", {"theme-theme": "dark", "theme-contrast": "system"})

    assert UserProfile.objects.get(user=member).theme == "dark"
    request = rf.get("/account/")
    # A later request: the user read afresh, as authentication middleware does.
    request.user = type(member).objects.get(pk=member.pk)
    request.htmx = HtmxDetails(request)
    assert 'data-phx-theme="dark"' in account_public_view(request).content.decode()


def test_a_members_crafted_density_changes_nothing(member):
    _save(member, "preferences", {"theme-theme": "dark", "theme-contrast": "system", "theme-density": "snug"})

    assert UserProfile.objects.get(user=member).density == "default"


def test_a_form_built_by_hand_with_every_field_is_refused(member):
    service = UserService(member).public
    service.get_update_forms("preferences")  # the profile the save checks against
    data = {"theme-theme": "dark", "theme-contrast": "system", "theme-density": "snug"}
    whole = ThemePreferencesPublicForm(data, instance=member.wagtail_userprofile, prefix="theme")

    with pytest.raises(PermissionDenied):
        service.update("preferences", {"theme": whole})
    assert not UserProfile.objects.filter(user=member).exists()


def test_reading_the_account_writes_no_row(member, administrator):
    for user in (member, administrator):
        UserService(user).public.get_account_sections()

    assert not UserProfile.objects.exists()


def test_a_save_names_who_made_it_outside_the_admin(member):
    _save(member, "preferences", {"theme-theme": "dark", "theme-contrast": "system"})

    entry = ModelLogEntry.objects.get(action="wagtail.edit")
    assert (entry.user_id, entry.object_id) == (member.pk, str(member.pk))


def test_a_field_named_nowhere_shows_to_no_one(administrator, monkeypatch):
    update = operations.UserServicePublicUpdatePreferences
    given = update.get_field_permissions

    def without_contrast(self):
        found = given(self)
        del found["wagtailusers.UserProfile.contrast"]
        return found

    monkeypatch.setattr(update, "get_field_permissions", without_contrast)

    assert "contrast" not in UserService(administrator).public.get_update_forms("preferences")["theme"].fields


@pytest.mark.parametrize("update", UPDATES)
def test_every_field_of_every_form_names_its_permissions(update):
    # A field Wagtail adds in an upgrade shows to no one until it is given
    # its permissions: this says which.
    operation = update(UserService())
    form_classes = operation.get_form_classes().values()
    fields = {field_name(form_class, name) for form_class in form_classes for name in form_class.base_fields}

    assert None not in fields  # each form field edits a model field
    assert set(operation.get_field_permissions()) == fields


def test_an_app_widens_a_field_through_the_hook(member):
    def account_field_permissions():
        return {"wagtailusers.UserProfile.density": ()}

    with hooks.register_temporarily(FIELD_PERMISSIONS_HOOK, account_field_permissions):
        forms = UserService(member).public.get_update_forms("preferences")
        assert _fields(forms) == {"theme": ["theme", "contrast", "density"]}
        assert _save(
            member, "preferences", {"theme-theme": "system", "theme-contrast": "system", "theme-density": "snug"}
        )

    assert UserProfile.objects.get(user=member).density == "snug"


def test_an_app_never_narrows_a_field(editor):
    def account_field_permissions():
        return {"wagtailusers.UserProfile.density": ("wagtailadmin.nothing",)}

    with hooks.register_temporarily(FIELD_PERMISSIONS_HOOK, account_field_permissions):
        forms = UserService(editor).public.get_update_forms("preferences")

    assert "density" in forms["theme"].fields


BAD_ANSWERS = [
    (None, "not a dictionary of fields"),
    ({"wagtailusers.UserProfile.density": "wagtailadmin.access_admin"}, "not a tuple"),
    ({"wagtailusers.UserProfile.density": ("access_admin",)}, "not a tuple"),
    ({"wagtailusers.UserProfile.density": None}, "not a tuple"),
    ({"wagtailusers.UserProfile.timezone": ()}, "no such field"),
    ({"preferences": {"theme": {"density": ()}}}, "no such field"),
]


@pytest.mark.parametrize(("answer", "refusal"), BAD_ANSWERS)
def test_a_hook_answer_that_widens_nothing_or_would_break_the_page_is_refused(member, answer, refusal):
    # A lone string would be checked letter by letter and take every account
    # page down; a misspelled name would widen nothing without a word.
    def account_field_permissions():
        return answer

    with hooks.register_temporarily(FIELD_PERMISSIONS_HOOK, account_field_permissions):
        with pytest.raises(ImproperlyConfigured, match=refusal):
            UserService(member).public.get_update_forms("preferences")


@pytest.mark.parametrize(("answer", "refusal"), BAD_ANSWERS)
def test_the_system_check_reports_a_bad_hook_answer_before_any_page_is_drawn(answer, refusal):
    def account_field_permissions():
        return answer

    assert account_field_permissions_check(None) == []
    with hooks.register_temporarily(FIELD_PERMISSIONS_HOOK, account_field_permissions):
        [error] = account_field_permissions_check(None)

    assert error.id == "phoxtail_users.E001" and refusal in error.msg
    assert "account_field_permissions" in error.msg  # names the hook
