"""The theme and contrast a person saved reach the page's root as marks,
on the admin and on core's pages alike; under System no mark, so the
device decides."""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.fallback import FallbackStorage
from django.template import Context, Template
from wagtail.admin.views.home import HomeView
from wagtail.users.models import UserProfile

from phoxtail.core.theme import saved_contrast, saved_theme


def _profile(user, theme="system", contrast="system"):
    profile = UserProfile.get_for_user(user)
    profile.theme = theme
    profile.contrast = contrast
    profile.save()
    user.refresh_from_db()


@pytest.fixture
def person(django_user_model):
    return django_user_model.objects.create_superuser(username="person", email="person@example.com", password="x")


@pytest.mark.django_db
class TestSavedTheme:
    @pytest.mark.parametrize("theme", ["light", "dark"])
    def test_a_saved_choice_is_read(self, person, theme):
        _profile(person, theme)
        assert saved_theme(person) == theme

    def test_system_is_no_choice(self, person):
        _profile(person, "system")
        assert saved_theme(person) is None

    def test_no_profile_is_no_choice_and_creates_none(self, person):
        assert saved_theme(person) is None
        assert not UserProfile.objects.filter(user=person).exists()

    def test_anyone_signed_out_has_no_choice(self):
        assert saved_theme(AnonymousUser()) is None
        assert saved_theme(None) is None


@pytest.mark.django_db
class TestSavedContrast:
    def test_more_contrast_is_read(self, person):
        _profile(person, contrast="more_contrast")
        assert saved_contrast(person) == "more"

    def test_system_is_no_choice(self, person):
        _profile(person)
        assert saved_contrast(person) is None

    def test_no_profile_is_no_choice_and_creates_none(self, person):
        assert saved_contrast(person) is None
        assert not UserProfile.objects.filter(user=person).exists()

    def test_anyone_signed_out_has_no_choice(self):
        assert saved_contrast(AnonymousUser()) is None
        assert saved_contrast(None) is None


@pytest.mark.django_db
class TestThemeAttribute:
    def _render(self, rf, user):
        request = rf.get("/")
        request.user = user
        return Template("{% load phoxtail_core_tags %}<html{% theme_attributes %}>").render(
            Context({"request": request})
        )

    def test_a_saved_choice_marks_the_root(self, rf, person):
        _profile(person, "dark")
        assert self._render(rf, person) == '<html data-phx-theme="dark">'

    def test_more_contrast_marks_the_root(self, rf, person):
        _profile(person, contrast="more_contrast")
        assert self._render(rf, person) == '<html data-phx-contrast="more">'

    def test_both_choices_mark_the_root(self, rf, person):
        _profile(person, "light", "more_contrast")
        assert self._render(rf, person) == '<html data-phx-theme="light" data-phx-contrast="more">'

    def test_system_leaves_the_root_unmarked(self, rf, person):
        assert self._render(rf, person) == "<html>"

    def test_a_page_without_a_request_is_unmarked(self):
        assert Template("{% load phoxtail_core_tags %}{% theme_attributes %}").render(Context()) == ""


@pytest.mark.django_db
def test_the_admin_carries_the_mark_beside_wagtails_theme(rf, person, settings):
    settings.WAGTAIL_SITE_NAME = "Test"
    settings.ROOT_URLCONF = "phoxtail.core.tests.admin_urls"
    _profile(person, "dark", "more_contrast")
    request = rf.get("/admin/")
    request.user = person
    request.session = {}
    request._messages = FallbackStorage(request)

    html = HomeView.as_view()(request).render().content.decode()

    assert (
        'class="w-theme-dark w-density-default w-contrast-more" data-phx-theme="dark" data-phx-contrast="more">' in html
    )


@pytest.mark.django_db
class TestThemedImage:
    def _render(self, rf, user, light="/l.png", dark="/d.png", extra="", marked=True):
        request = rf.get("/")
        request.user = user
        root = "{% theme_attributes %}" if marked else ""
        template = Template(
            "{% load phoxtail_core_tags %}" + root + "{% themed_image light dark alt='A' " + extra + "%}"
        )
        return template.render(Context({"request": request, "light": light, "dark": dark}))

    def test_under_system_both_come_each_shown_in_its_theme(self, rf):
        html = self._render(rf, AnonymousUser())

        assert '<img src="/l.png" alt="A" class="phx-light-only" loading="lazy">' in html
        assert '<img src="/d.png" alt="A" class="phx-dark-only" loading="lazy">' in html

    def test_a_page_marked_with_a_theme_gets_only_its_own(self, rf, person):
        _profile(person, "dark")

        assert self._render(rf, person) == ' data-phx-theme="dark"<img src="/d.png" alt="A" loading="lazy">'

    def test_an_unmarked_page_gets_both_whatever_was_saved(self, rf, person):
        """A partial, or a page without the mark: its theme is the device's."""
        _profile(person, "dark")

        assert self._render(rf, person, marked=False).count("<img") == 2

    @pytest.mark.parametrize("light, dark, src", [("/l.png", "", "/l.png"), ("", "/d.png", "/d.png")])
    def test_a_missing_version_leaves_the_other_alone(self, rf, person, light, dark, src):
        _profile(person, "dark")

        assert self._render(rf, person, light, dark).endswith(f'<img src="{src}" alt="A" loading="lazy">')

    def test_its_own_class_comes_first_and_values_are_escaped(self, rf):
        html = self._render(rf, AnonymousUser(), light='/l.png?a="b"', extra='class="cover" ')

        assert 'src="/l.png?a=&quot;b&quot;"' in html
        assert 'class="cover phx-light-only"' in html
