"""The admin's Account page: the person's own profile and Wagtail's
preferences in core's style, saved together, at Wagtail's own account
address; email and password stay allauth's."""

import io
import json

import pytest
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.contrib.messages.storage.cookie import CookieStorage
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.forms import FileField, MultiWidget
from django.http import Http404
from django.test import RequestFactory
from django.urls import resolve, reverse
from django.utils.functional import SimpleLazyObject
from django_htmx.middleware import HtmxDetails
from wagtail.admin.forms.account import LocalePreferencesForm, NotificationPreferencesForm, ThemePreferencesForm
from wagtail.users.models import UserProfile

from phoxtail.core.htmx import change_event
from phoxtail.users.admin.views import (
    account_admin_view,
    account_photo_admin_view,
    account_update_form_admin_view,
)
from phoxtail.users.services import UserService

pytestmark = [pytest.mark.django_db, pytest.mark.urls("phoxtail.users.tests.admin_urls")]

URL = "/admin/account/"


@pytest.fixture
def person(django_user_model):
    return django_user_model.objects.create_superuser(
        username="person", email="person@example.com", password="x", first_name="Ada", last_name="Byron"
    )


@pytest.fixture
def editor(django_user_model):
    """Into the admin, with no permission on pages."""
    user = django_user_model.objects.create_user(
        username="editor", email="editor@example.com", password="x", first_name="Ed", last_name="Itor"
    )
    group = Group.objects.create(name="Admin access")
    group.permissions.add(Permission.objects.get(codename="access_admin"))
    user.groups.add(group)
    return user


def call(view, person, method="get", data=None, htmx=True, **kwargs):
    headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
    request = getattr(RequestFactory(), method)(URL, data or {}, **headers)
    # As Django's authentication middleware hands it to a view.
    request.user = SimpleLazyObject(lambda: person)
    request.htmx = HtmxDetails(request)
    request._messages = CookieStorage(request)
    return view(request, **kwargs)


def _data(person, section, **changes):
    """What a section's drawer would send back untouched, with the given changes."""
    data = {}
    for form in UserService(person).public.get_update_forms(section).values():
        for bound_field in form:
            value = bound_field.value()
            if isinstance(bound_field.field, FileField):
                continue
            if isinstance(bound_field.field.widget, MultiWidget):
                for name in bound_field.field.widget.widgets_names:
                    data[bound_field.html_name + name] = ""
            elif isinstance(value, bool):
                if value:
                    data[bound_field.html_name] = "on"
            elif value is not None:
                data[bound_field.html_name] = value
    data.update(changes)
    return data


def test_wagtails_account_address_opens_this_page():
    assert reverse("wagtailadmin_account") == URL
    assert resolve(URL).func is account_admin_view


def test_each_drawer_sits_under_the_page_behind_the_admins_door():
    assert reverse("users_account:update_form", args=["profile"]) == URL + "profile/"
    request = RequestFactory().get(URL + "profile/")
    request.user = AnonymousUser()
    assert resolve(URL + "profile/").func(request, section="profile").status_code == 302


def _anonymous_request():
    request = RequestFactory().get(URL)
    request.user = AnonymousUser()
    return request


def test_no_one_signed_in_is_turned_away():
    assert account_admin_view(_anonymous_request()).status_code == 302


def test_the_page_shows_each_section_on_the_ground_with_its_edit(person):
    html = call(account_admin_view, person, htmx=False).content.decode()

    assert "phx-ground" in html and 'class="phx-list"' in html and "phx-description-list__row" in html
    assert ">Admin theme</dt>" in html and ">Submitted notifications</dt>" in html
    for section in ("profile", "preferences", "notifications"):
        assert reverse("users_account:update_form", args=[section]) in html
    assert reverse("account_email") in html and reverse("account_change_password") in html
    assert 'name="profile-first_name"' not in html


def test_an_htmx_request_answers_the_cards_alone(person):
    html = call(account_admin_view, person).content.decode()

    assert ">Admin theme</dt>" in html and "<html" not in html


@pytest.mark.parametrize(
    ("section", "names"),
    [
        ("profile", ['name="profile-first_name"']),
        ("preferences", ['name="theme-theme"', "phx-segmented-control", 'name="theme-keyboard_shortcuts"']),
        ("notifications", ['name="notifications-submitted_notifications"', "phx-toggle"]),
    ],
)
def test_each_drawer_holds_its_own_fields_in_cores_controls(person, section, names):
    html = call(account_update_form_admin_view, person, section=section).content.decode()

    assert all(name in html for name in names)
    prefixes = {"profile": ("profile-",), "preferences": ("theme-", "locale-"), "notifications": ("notifications-",)}
    assert all(prefix not in html for other, others in prefixes.items() if other != section for prefix in others)


def test_a_profile_save_closes_the_drawer_and_redraws_the_cards(person):
    response = call(
        account_update_form_admin_view,
        person,
        "post",
        _data(person, "profile", **{"profile-first_name": "Augusta"}),
        section="profile",
    )

    assert response.status_code == 204
    assert change_event("AUTH_USER_MODEL") in response.headers["HX-Trigger"]
    person.refresh_from_db()
    assert person.first_name == "Augusta"


def test_a_preferences_save_reloads_the_page_for_its_new_look(person):
    data = _data(person, "preferences", **{"theme-theme": "dark", "theme-contrast": "more_contrast"})

    response = call(account_update_form_admin_view, person, "post", data, section="preferences")

    assert response.headers["HX-Refresh"] == "true"
    profile = UserProfile.objects.get(user=person)
    assert (profile.theme, profile.contrast) == ("dark", "more_contrast")


def test_a_notifications_save_redraws_the_cards(person):
    data = _data(person, "notifications")
    data.pop("notifications-approved_notifications")

    response = call(account_update_form_admin_view, person, "post", data, section="notifications")

    assert change_event("wagtailusers.UserProfile") in response.headers["HX-Trigger"]
    assert UserProfile.objects.get(user=person).approved_notifications is False


def test_a_refused_save_changes_nothing_and_shows_why(person):
    data = _data(person, "preferences", **{"theme-theme": "sepia", "theme-density": "snug"})

    response = call(account_update_form_admin_view, person, "post", data, section="preferences")

    assert response.status_code == 200
    assert "phx-field--error" in response.content.decode()
    assert not UserProfile.objects.filter(user=person).exists()


def test_a_drawer_saves_only_its_own_section(person):
    data = _data(person, "profile", **{"profile-first_name": "Augusta", "theme-theme": "dark"})

    call(account_update_form_admin_view, person, "post", data, section="profile")

    assert not UserProfile.objects.filter(user=person, theme="dark").exists()


def test_a_section_that_does_not_apply_has_no_drawer(editor):
    assert UserService(editor).public.get_update_forms("notifications") == {}
    assert "notifications-" not in call(account_admin_view, editor).content.decode()
    with pytest.raises(Http404):
        call(account_update_form_admin_view, editor, section="notifications")
    with pytest.raises(Http404):
        call(account_update_form_admin_view, editor, section="avatar")


def test_email_and_password_are_not_wagtails_to_manage(settings):
    assert settings.WAGTAIL_EMAIL_MANAGEMENT_ENABLED is False
    assert settings.WAGTAIL_PASSWORD_MANAGEMENT_ENABLED is False


def test_wagtails_preference_forms_hold_the_fields_this_page_draws():
    # The page draws each of these fields by name, and only these: a field
    # Wagtail adds or drops in an upgrade fails here, not silently on the
    # page (a new one would show to no one: it has no rule).
    assert ThemePreferencesForm._meta.fields == ["theme", "contrast", "density", "keyboard_shortcuts"]
    assert list(LocalePreferencesForm.base_fields) == ["preferred_language", "current_time_zone"]
    assert NotificationPreferencesForm._meta.fields == [
        "submitted_notifications",
        "approved_notifications",
        "rejected_notifications",
        "updated_comments_notifications",
    ]


@pytest.fixture
def media(settings, tmp_path):
    from django.core.cache import caches
    from sorl.thumbnail.conf import settings as thumbnail_settings

    settings.MEDIA_ROOT = tmp_path
    # sorl's records of thumbnails outlive the test's rolled-back rows in its
    # cache: an empty folder must not inherit another test's thumbnails.
    caches[thumbnail_settings.THUMBNAIL_CACHE].clear()


def _photo(name="photo.png"):
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 80, 60)).save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def _toast(response):
    return json.loads(response.headers["HX-Trigger"])["showToast"]


def test_a_chosen_photo_saves_at_once_and_redraws_the_cards(person, media):
    response = call(account_photo_admin_view, person, "post", {"photo-avatar": _photo()})

    assert response.status_code == 204
    assert change_event("AUTH_USER_MODEL") in response.headers["HX-Trigger"]
    assert "closeModal" not in response.headers["HX-Trigger"]  # no drawer to close
    person.refresh_from_db()
    assert person.avatar


def test_a_file_that_is_no_image_says_why_and_saves_nothing(person, media):
    bad = SimpleUploadedFile("photo.png", b"not an image", content_type="image/png")
    response = call(account_photo_admin_view, person, "post", {"photo-avatar": bad})

    assert _toast(response)["type"] == "error"
    assert change_event("AUTH_USER_MODEL") not in response.headers["HX-Trigger"]
    person.refresh_from_db()
    assert not person.avatar


def test_remove_clears_the_photo(person, media):
    person.avatar = _photo()
    person.save()

    response = call(account_photo_admin_view, person, "post", {"photo-avatar-clear": "on"})

    assert change_event("AUTH_USER_MODEL") in response.headers["HX-Trigger"]
    person.refresh_from_db()
    assert not person.avatar


def _photo_with_thumbnail(person):
    """The person's saved photo and a thumbnail of it, as their avatar draws one."""
    from sorl.thumbnail import get_thumbnail

    person.avatar = _photo()
    person.save()
    thumbnail = get_thumbnail(person.avatar, "4x4")
    storage = person.avatar.storage
    assert storage.exists(person.avatar.name) and storage.exists(thumbnail.name)
    return storage, person.avatar.name, thumbnail.name


@pytest.mark.parametrize("change", ["replace", "remove"])
def test_a_replaced_or_removed_photo_is_deleted_with_its_thumbnails_once_saved(
    person, media, change, django_capture_on_commit_callbacks
):
    storage, original, thumbnail = _photo_with_thumbnail(person)
    data = {"photo-avatar": _photo("new.png")} if change == "replace" else {"photo-avatar-clear": "on"}

    with django_capture_on_commit_callbacks() as callbacks:
        call(account_photo_admin_view, person, "post", data)
        # Not before the save commits: a failed save still shows it.
        assert storage.exists(original) and storage.exists(thumbnail)
    for callback in callbacks:
        callback()

    assert not storage.exists(original) and not storage.exists(thumbnail)
    person.refresh_from_db()
    assert not person.avatar or storage.exists(person.avatar.name)


def test_a_photo_cleared_with_the_profile_is_deleted_too(person, media, django_capture_on_commit_callbacks):
    storage, original, thumbnail = _photo_with_thumbnail(person)
    data = _data(person, "profile", **{"profile-avatar-clear": "on"})

    with django_capture_on_commit_callbacks(execute=True):
        call(account_update_form_admin_view, person, "post", data, section="profile")

    assert not storage.exists(original) and not storage.exists(thumbnail)


def test_a_profile_saved_without_its_photo_keeps_it(person, media, django_capture_on_commit_callbacks):
    storage, original, thumbnail = _photo_with_thumbnail(person)
    data = _data(person, "profile", **{"profile-first_name": "Augusta"})

    with django_capture_on_commit_callbacks(execute=True):
        call(account_update_form_admin_view, person, "post", data, section="profile")

    person.refresh_from_db()
    assert person.first_name == "Augusta" and person.avatar.name == original
    assert storage.exists(original) and storage.exists(thumbnail)


@pytest.mark.parametrize("post", ["nothing", "no image"])
def test_a_photo_kept_is_never_deleted(person, media, post, django_capture_on_commit_callbacks):
    storage, original, thumbnail = _photo_with_thumbnail(person)
    data = {} if post == "nothing" else {"photo-avatar": SimpleUploadedFile("x.png", b"no image")}

    with django_capture_on_commit_callbacks(execute=True):
        call(account_photo_admin_view, person, "post", data)

    assert storage.exists(original) and storage.exists(thumbnail)


def test_nothing_chosen_saves_nothing(person, media):
    response = call(account_photo_admin_view, person, "post", {})

    assert response.status_code == 204
    assert "HX-Trigger" not in response.headers


def test_the_photo_is_changed_by_post_only(person):
    assert call(account_photo_admin_view, person, "get").status_code == 405


def test_a_save_that_changes_nothing_saves_and_logs_nothing(person):
    from wagtail.models import ModelLogEntry

    response = call(
        account_update_form_admin_view, person, "post", _data(person, "notifications"), section="notifications"
    )

    assert response.status_code == 204
    assert _toast(response) == {"message": "No changes were made.", "type": "info"}
    assert not ModelLogEntry.objects.filter(action="wagtail.edit").exists()


@pytest.mark.parametrize(
    ("path", "method", "kwargs"),
    [(URL, "get", {}), (URL + "profile/", "get", {"section": "profile"}), (URL + "photo/", "post", {})],
)
def test_the_page_its_drawers_and_its_photo_are_never_cached(person, media, path, method, kwargs):
    # The person's own details: a back button or a shared machine must not
    # serve an old copy. The drawers and the photo get it from Wagtail's
    # admin URLs, the page from its own decorator.
    response = call(resolve(path).func, person, method, **kwargs)

    assert "no-cache" in response.headers["Cache-Control"]


def test_remove_sends_no_file_along(person, media):
    # A file refused a moment ago stays in the picker; sent with the clear,
    # Django would refuse both ("submit a file or check the clear checkbox").
    person.avatar = _photo()
    person.save()

    html = call(account_admin_view, person).content.decode()

    assert 'hx-params="not photo-avatar"' in html


@pytest.fixture
def member(django_user_model):
    """Signed in, with no way into the admin."""
    return django_user_model.objects.create_user(username="member", email="member@example.com", password="x")


def test_wagtails_admin_settings_stay_out_of_reach_of_anyone_who_may_not_enter_the_admin(person, member):
    # The rule sits in the service, not in a screen: a page for members
    # cannot reach the admin's own settings, by mistake or by a forged request.
    service = UserService(member).public
    theirs = {
        section: UserService(person).public.get_update_forms(section) for section in ("preferences", "notifications")
    }

    assert list(service.get_update_forms("preferences")) == ["theme"]
    assert service.get_update_forms("notifications") == {}
    for section, forms in theirs.items():
        with pytest.raises(PermissionDenied):
            service.update(section, forms)
    assert not UserProfile.objects.filter(user=member).exists()


def test_a_member_changes_their_profile_without_a_wagtail_profile(member):
    service = UserService(member)
    data = _data(member, "profile", **{"profile-first_name": "Mia", "profile-last_name": "Rossi"})

    assert service.public.update("profile", service.public.get_update_forms("profile", data))
    member.refresh_from_db()
    assert member.first_name == "Mia"
    assert not UserProfile.objects.filter(user=member).exists()


def test_a_save_refuses_forms_of_another_section(person):
    service = UserService(person)
    notifications = service.public.get_update_forms("notifications", _data(person, "notifications"))

    with pytest.raises(PermissionDenied):
        service.public.update("profile", notifications)


def test_a_save_refuses_forms_on_someone_elses_rows(person, editor):
    theirs = UserService(editor).public.get_update_forms("profile", _data(editor, "profile"))

    with pytest.raises(PermissionDenied):
        UserService(person).public.update("profile", theirs)


def test_a_new_language_says_its_message_in_that_language(person):
    data = _data(person, "preferences", **{"locale-preferred_language": "el"})
    request = RequestFactory().post(URL + "preferences/", data, HTTP_HX_REQUEST="true")
    # As Django's authentication middleware hands it to a view.
    request.user = SimpleLazyObject(lambda: person)
    request.htmx = HtmxDetails(request)
    request._messages = CookieStorage(request)

    account_update_form_admin_view(request, section="preferences")

    assert [str(message) for message in request._messages._queued_messages] == [
        "Οι ρυθμίσεις του λογαριασμού σας άλλαξαν."
    ]
