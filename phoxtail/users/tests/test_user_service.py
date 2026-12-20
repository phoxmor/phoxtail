"""The users service reads a person's preferences from Wagtail's user
profile, the one place Wagtail's own screens read them too: the saved
value, else Wagtail's default, and reading never creates the profile."""

from pathlib import Path

import pytest
from django.contrib.auth.models import AnonymousUser
from wagtail.users.models import UserProfile

import phoxtail
from phoxtail.users.services import UserService

PACKAGE = Path(phoxtail.__file__).parent


@pytest.fixture
def person(django_user_model):
    return django_user_model.objects.create_user(username="person", email="person@example.com", password="x")


def _save(user, **values):
    profile = UserProfile.get_for_user(user)
    for name, value in values.items():
        setattr(profile, name, value)
    profile.save()
    user.refresh_from_db()


@pytest.mark.django_db
class TestPreferences:
    @pytest.mark.parametrize("theme", ["system", "light", "dark"])
    def test_a_saved_theme_is_read(self, person, theme):
        _save(person, theme=theme)
        assert UserService(person).get_theme() == theme

    @pytest.mark.parametrize("contrast", ["system", "more_contrast"])
    def test_a_saved_contrast_is_read(self, person, contrast):
        _save(person, contrast=contrast)
        assert UserService(person).get_contrast() == contrast

    def test_nothing_saved_gives_wagtails_defaults_and_creates_nothing(self, person):
        service = UserService(person)

        assert (service.get_theme(), service.get_contrast()) == ("system", "system")
        assert not UserProfile.objects.filter(user=person).exists()

    @pytest.mark.parametrize("user", [AnonymousUser(), None])
    def test_no_one_signed_in_gets_wagtails_defaults(self, user):
        service = UserService(user)

        assert (service.get_theme(), service.get_contrast()) == ("system", "system")


def test_the_values_read_are_wagtails_own():
    # What callers compare with (core's page marks) are Wagtail's stored
    # values; a renamed choice fails here, not quietly on every page.
    assert set(UserProfile.AdminColorThemes.values) == {"system", "light", "dark"}
    assert set(UserProfile.AdminContrastThemes.values) == {"system", "more_contrast"}


# Where Wagtail's user profile is read or written: the users service, and
# the forms the person's account saves it through.
TOUCHES_WAGTAIL_PROFILE = {
    "users/services/base.py",
    "users/services/public/operations/update.py",
    "users/forms.py",
}
WAGTAIL_PROFILE_WORDS = ("wagtail_userprofile", "wagtail.users.models", "wagtail.admin.forms.account")


def test_nothing_else_touches_wagtails_user_profile():
    touching = {
        str(path.relative_to(PACKAGE))
        for path in PACKAGE.rglob("*.py")
        if "tests" not in path.relative_to(PACKAGE).parts
        and any(word in path.read_text() for word in WAGTAIL_PROFILE_WORDS)
    }

    assert touching == TOUCHES_WAGTAIL_PROFILE
