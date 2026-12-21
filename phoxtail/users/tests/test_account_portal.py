"""The public portal's Account page: the admin's Account page in the public
portal's chrome, each section the users service returns for the person,
saved through it."""

import io
import json

import pytest
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.cookie import CookieStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.forms import FileField, MultiWidget
from django.http import Http404
from django.test import RequestFactory
from django.urls import get_resolver, reverse
from django.utils.functional import SimpleLazyObject
from django_htmx.middleware import HtmxDetails
from wagtail.users.models import UserProfile

from phoxtail.core.htmx import change_event
from phoxtail.users.services import UserService
from phoxtail.users.views import account_photo_public_view, account_public_view, account_update_form_public_view

pytestmark = [pytest.mark.django_db, pytest.mark.urls("phoxtail.users.tests.urls")]

URL = "/account/"


@pytest.fixture
def member(django_user_model):
    """Signed in, with no way into the admin."""
    return django_user_model.objects.create_user(
        username="member", email="member@example.com", password="x", first_name="Mia", last_name="Rossi"
    )


@pytest.fixture
def administrator(django_user_model):
    return django_user_model.objects.create_superuser(
        username="admin", email="admin@example.com", password="x", first_name="Ada", last_name="Byron"
    )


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


def _tabs(html):
    return [
        section for section in ("profile", "preferences", "notifications", "security") if f"section={section}" in html
    ]


def test_no_one_signed_in_is_turned_away():
    request = RequestFactory().get(URL)
    request.user = AnonymousUser()
    assert account_public_view(request).status_code == 302


def test_a_member_sees_their_profile_theme_and_security(member):
    html = call(account_public_view, member, htmx=False).content.decode()

    assert "dash-layout" in html  # the public portal's chrome
    assert _tabs(html) == ["profile", "preferences", "security"]
    assert ">Theme</dt>" in html and ">Density</dt>" not in html
    assert reverse("users:account_update_form", args=["preferences"]) in html
    assert reverse("account_email") in html and reverse("account_change_password") in html
    assert not UserProfile.objects.filter(user=member).exists()


@pytest.mark.urls("phoxtail.users.tests.admin_urls")  # their menu links to the admin
def test_an_administrator_sees_the_admins_sections(administrator):
    html = call(account_public_view, administrator, htmx=False).content.decode()

    assert _tabs(html) == ["profile", "preferences", "notifications", "security"]
    assert ">Density</dt>" in html


def test_the_drawers_hold_the_services_fields_with_their_prefix(member):
    profile = call(account_update_form_public_view, member, section="profile").content.decode()
    preferences = call(account_update_form_public_view, member, section="preferences").content.decode()

    assert 'name="profile-first_name"' in profile and 'name="profile-avatar"' not in profile
    assert 'name="theme-theme"' in preferences and 'name="theme-contrast"' in preferences
    assert 'name="theme-density"' not in preferences and "locale-" not in preferences
    assert reverse("users:account_update_form", args=["preferences"]) in preferences
    # Core's drawer, its footer held while a save runs.
    assert "phoxtail-drawer__title" in preferences and 'onclick="closeModal(this)"' in preferences
    assert 'hx-disabled-elt="#base-modal .phoxtail-drawer__footer button"' in preferences


@pytest.mark.parametrize("section", ["notifications", "photo", "security", "avatar"])
def test_a_section_with_no_drawer_for_the_person_is_not_found(member, section):
    with pytest.raises(Http404):
        call(account_update_form_public_view, member, section=section)


def test_a_members_theme_saves_and_reloads_the_page(member):
    data = _data(member, "preferences", **{"theme-theme": "dark"})

    response = call(account_update_form_public_view, member, "post", data, section="preferences")

    assert response.headers["HX-Refresh"] == "true"
    assert UserProfile.objects.get(user=member).theme == "dark"


def test_a_profile_save_redraws_the_cards(member):
    data = _data(member, "profile", **{"profile-first_name": "Maria"})

    response = call(account_update_form_public_view, member, "post", data, section="profile")

    assert response.status_code == 204
    assert change_event("AUTH_USER_MODEL") in response.headers["HX-Trigger"]
    member.refresh_from_db()
    assert member.first_name == "Maria"


def test_a_save_that_changes_nothing_saves_nothing(member):
    response = call(
        account_update_form_public_view, member, "post", _data(member, "preferences"), section="preferences"
    )

    assert response.status_code == 204
    assert json.loads(response.headers["HX-Trigger"])["showToast"]["type"] == "info"
    assert not UserProfile.objects.filter(user=member).exists()


def test_a_refused_save_changes_nothing_and_shows_why(member):
    data = _data(member, "profile", **{"profile-phone_number_0": "GR", "profile-phone_number_1": "123"})

    response = call(account_update_form_public_view, member, "post", data, section="profile")

    assert response.status_code == 200
    assert "phx-field--error" in response.content.decode()
    assert 'hx-swap-oob="innerHTML:#account-update-form"' in response.content.decode()


def test_a_members_crafted_density_changes_nothing(member):
    data = _data(member, "preferences", **{"theme-theme": "dark", "theme-density": "snug"})

    call(account_update_form_public_view, member, "post", data, section="preferences")

    assert UserProfile.objects.get(user=member).density == "default"


def test_no_address_names_a_person():
    # The account is always the signed-in person's own: no URL can name another's.
    routes = [str(pattern.pattern) for pattern in get_resolver("phoxtail.users.urls").url_patterns]

    assert routes == ["account/", "account/photo/", "account/<slug:section>/", "profile/"]


def test_the_old_address_leads_to_the_account_for_good(client):
    # Members' bookmarks and installed apps still open the page.
    response = client.get("/profile/?section=preferences")

    assert response.status_code == 301
    assert response.headers["Location"] == "/account/?section=preferences"


@pytest.mark.parametrize(
    ("view", "method", "kwargs"),
    [
        (account_public_view, "get", {}),
        (account_update_form_public_view, "get", {"section": "profile"}),
        (account_photo_public_view, "post", {}),
    ],
)
def test_the_page_its_drawers_and_its_photo_are_never_cached(member, media, view, method, kwargs):
    response = call(view, member, method, **kwargs)

    assert "no-cache" in response.headers["Cache-Control"]


def test_the_photo_is_changed_by_post_only(member):
    assert call(account_photo_public_view, member, "get").status_code == 405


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


def test_a_file_that_is_no_image_says_why_and_saves_nothing(member, media):
    bad = SimpleUploadedFile("photo.png", b"not an image", content_type="image/png")

    response = call(account_photo_public_view, member, "post", {"photo-avatar": bad})

    assert json.loads(response.headers["HX-Trigger"])["showToast"]["type"] == "error"
    member.refresh_from_db()
    assert not member.avatar


@pytest.mark.parametrize("change", ["replace", "remove"])
def test_a_replaced_or_removed_photo_is_deleted_with_its_thumbnails(
    member, media, change, django_capture_on_commit_callbacks
):
    from sorl.thumbnail import get_thumbnail

    member.avatar = _photo()
    member.save()
    thumbnail = get_thumbnail(member.avatar, "4x4").name
    storage, original = member.avatar.storage, member.avatar.name
    data = {"photo-avatar": _photo("new.png")} if change == "replace" else {"photo-avatar-clear": "on"}

    with django_capture_on_commit_callbacks(execute=True):
        response = call(account_photo_public_view, member, "post", data)

    assert change_event("AUTH_USER_MODEL") in response.headers["HX-Trigger"]
    assert not storage.exists(original) and not storage.exists(thumbnail)
    member.refresh_from_db()
    assert bool(member.avatar) is (change == "replace")
