"""A site installs as an app once it has an app icon.

Two addresses do it: the manifest a browser reads to install, and the start
address the installed app opens. The page head links the manifest, and only
once the site has a usable icon.
"""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.template import engines
from django.test import RequestFactory
from django.urls import reverse
from wagtail.models import Page, Site

from phoxtail.cms import pwa
from phoxtail.core.models import InternalLink

pytestmark = [pytest.mark.django_db, pytest.mark.urls("phoxtail.cms.tests.pwa_urls")]

MANIFEST = "/phoxtail-cms/pwa/manifest.webmanifest"
START = "/phoxtail-cms/pwa/start/"


def _child_page(parent, title="About", live=True):
    page = Page(title=title, slug=title.lower(), live=live)
    parent.add_child(instance=page)
    return page


def _link(url_name="dashboard:index"):
    return InternalLink.objects.create(label="Somewhere", url_name=url_name)


# ---------------------------------------------------------------------------
# What the settings accept
# ---------------------------------------------------------------------------


class TestTheChecks:
    def test_a_square_png_of_512_is_accepted(self, image):
        assert pwa.icon_problem(image()) is None

    @pytest.mark.parametrize(
        ("size", "extension", "says"),
        [((512, 400), "png", "square"), ((256, 256), "png", "512"), ((512, 512), "svg", "SVG")],
    )
    def test_an_unfit_icon_is_refused(self, setting, image, size, extension, says):
        setting.pwa_icon = image(*size, extension=extension)
        with pytest.raises(ValidationError) as exc:
            setting.clean()
        assert says in exc.value.message_dict["pwa_icon"][0]

    def test_the_maskable_icon_is_checked_too(self, setting, image):
        setting.pwa_icon_maskable = image(400, 400)
        with pytest.raises(ValidationError) as exc:
            setting.clean()
        assert "pwa_icon_maskable" in exc.value.message_dict

    def test_a_page_of_another_site_is_refused(self, setting):
        other_root = _child_page(Page.get_first_root_node(), title="Elsewhere")
        Site.objects.create(hostname="other.example.invalid", root_page=other_root)
        setting.pwa_start_page = _child_page(other_root, title="Theirs")
        with pytest.raises(ValidationError) as exc:
            setting.clean()
        assert "pwa_start_page" in exc.value.message_dict

    def test_the_home_page_and_its_descendants_are_the_sites(self, setting, site):
        """Even when another site shares the same home page."""
        Site.objects.create(hostname="alias.example.invalid", root_page=site.root_page)
        for page in (site.root_page, _child_page(site.root_page)):
            setting.pwa_start_page = page
            setting.clean()

    def test_a_translation_of_a_page_of_the_site_is_the_sites(self, setting, site, settings):
        """Each language's home is a sibling of the site's home, and Wagtail counts it as the site's."""
        from wagtail.models import Locale

        settings.WAGTAIL_I18N_ENABLED = True
        settings.WAGTAIL_CONTENT_LANGUAGES = settings.LANGUAGES = [("en", "English"), ("fr", "French")]
        page = _child_page(site.root_page)
        french = page.copy_for_translation(Locale.objects.create(language_code="fr"), copy_parents=True)
        setting.pwa_start_page = french
        setting.clean()

    def test_a_start_page_and_a_start_link_together_are_refused(self, setting, site):
        setting.pwa_start_page = _child_page(site.root_page)
        setting.pwa_start_internal_link = _link()
        with pytest.raises(ValidationError) as exc:
            setting.clean()
        assert "pwa_start_internal_link" in exc.value.message_dict

    def test_the_database_refuses_both_start_fields_too(self, setting, site):
        """For writes that skip the checks, such as a script or a migration."""
        setting.pwa_start_page = _child_page(site.root_page)
        setting.pwa_start_internal_link = _link()
        with pytest.raises(IntegrityError), transaction.atomic():
            setting.save()

    @pytest.mark.parametrize(("given", "missing"), [("role", "pwa_theme_shade"), ("shade", "pwa_theme_role")])
    def test_a_color_needs_its_role_and_its_shade(self, setting, themed, given, missing):
        if given == "role":
            setting.pwa_theme_role = themed()
        else:
            setting.pwa_theme_shade = 500
        with pytest.raises(ValidationError) as exc:
            setting.clean()
        assert list(exc.value.message_dict) == [missing]

    @pytest.mark.parametrize("prefix", ["pwa_theme", "pwa_background"])
    def test_the_database_refuses_half_a_color_too(self, setting, themed, prefix):
        setattr(setting, f"{prefix}_role", themed())
        with pytest.raises(IntegrityError), transaction.atomic():
            setting.save()

    def test_a_role_the_app_uses_cannot_be_deleted(self, setting, themed):
        """As on the Theme tab: the color is cleared first, then the role can go."""
        role = themed()
        setting.pwa_theme_role, setting.pwa_theme_shade = role, 500
        setting.save()
        setting.palettes.all().delete()
        with pytest.raises(ProtectedError):
            role.delete()


# ---------------------------------------------------------------------------
# Where the app opens
# ---------------------------------------------------------------------------


class TestTheStart:
    def _target(self, client):
        response = client.get(START)
        assert response.status_code == 302
        assert "no-cache" in response["Cache-Control"]
        return response["Location"]

    def test_with_nothing_chosen_it_opens_the_home_page(self, client, setting, site):
        assert self._target(client) == site.root_page.relative_url(site)

    def test_it_opens_the_chosen_page(self, client, setting, site):
        page = _child_page(site.root_page)
        setting.pwa_start_page = page
        setting.save()
        assert self._target(client) == page.relative_url(site)

    def test_an_unpublished_page_falls_back_to_the_home_page(self, client, setting, site):
        page = _child_page(site.root_page)
        setting.pwa_start_page = page
        setting.save()
        page.unpublish()
        assert self._target(client) == site.root_page.relative_url(site)

    def test_a_deleted_page_falls_back_to_the_home_page(self, client, setting, site):
        page = _child_page(site.root_page)
        setting.pwa_start_page = page
        setting.save()
        page.delete()
        assert self._target(client) == site.root_page.relative_url(site)

    def test_a_page_moved_to_another_site_falls_back_to_the_home_page(self, client, setting, site):
        page = _child_page(site.root_page)
        setting.pwa_start_page = page
        setting.save()
        other_root = _child_page(Page.get_first_root_node(), title="Elsewhere")
        Site.objects.create(hostname="other.example.invalid", root_page=other_root)
        page.move(other_root, pos="last-child")
        assert self._target(client) == site.root_page.relative_url(site)

    def test_it_opens_the_chosen_link(self, client, setting):
        setting.pwa_start_internal_link = _link("dashboard:index")
        setting.save()
        assert self._target(client) == reverse("dashboard:index")

    @pytest.mark.parametrize("url_name", ["phoxtail_cms:pwa_start", "phoxtail_cms:pwa_manifest"])
    def test_a_link_to_the_apps_own_addresses_falls_back_to_the_home_page(self, client, setting, site, url_name):
        """The start address would redirect to itself forever; the manifest would open as JSON."""
        setting.pwa_start_internal_link = _link(url_name)
        setting.save()
        assert self._target(client) == site.root_page.relative_url(site)

    def test_a_broken_link_falls_back_to_the_home_page(self, client, setting, site):
        link = _link()
        InternalLink.objects.filter(pk=link.pk).update(url_name="nowhere")
        setting.pwa_start_internal_link = link
        setting.save()
        assert self._target(client) == site.root_page.relative_url(site)

    def test_the_page_opens_in_the_visitors_language(self, client, setting, site, settings):
        from wagtail.models import Locale

        settings.WAGTAIL_I18N_ENABLED = True
        settings.LANGUAGE_CODE = "en"
        settings.WAGTAIL_CONTENT_LANGUAGES = settings.LANGUAGES = [("en", "English"), ("fr", "French")]
        settings.MIDDLEWARE = [*settings.MIDDLEWARE, "django.middleware.locale.LocaleMiddleware"]
        page = _child_page(site.root_page)
        french = page.copy_for_translation(Locale.objects.create(language_code="fr"), copy_parents=True)
        french.save_revision().publish()
        setting.pwa_start_page = page
        setting.save()

        response = client.get(START, headers={"accept-language": "fr"})

        assert response["Location"] == french.relative_url(site) != page.relative_url(site)

    def test_a_translation_chosen_as_the_start_page_opens_in_the_visitors_language(
        self, client, setting, site, settings
    ):
        from wagtail.models import Locale

        settings.WAGTAIL_I18N_ENABLED = True
        settings.LANGUAGE_CODE = "en"
        settings.WAGTAIL_CONTENT_LANGUAGES = settings.LANGUAGES = [("en", "English"), ("fr", "French")]
        settings.MIDDLEWARE = [*settings.MIDDLEWARE, "django.middleware.locale.LocaleMiddleware"]
        page = _child_page(site.root_page)
        french = page.copy_for_translation(Locale.objects.create(language_code="fr"), copy_parents=True)
        french.save_revision().publish()
        setting.pwa_start_page = french
        setting.save()

        assert client.get(START, headers={"accept-language": "fr"})["Location"] == french.relative_url(site)
        assert client.get(START, headers={"accept-language": "en"})["Location"] == page.relative_url(site)


# ---------------------------------------------------------------------------
# What a browser installs from
# ---------------------------------------------------------------------------


class TestTheManifest:
    def test_without_an_icon_there_is_nothing_to_install(self, client, setting):
        assert client.get(MANIFEST).status_code == 404

    def test_it_describes_the_app(self, client, setting, image):
        setting.pwa_icon = image()
        setting.save()

        response = client.get(MANIFEST)

        assert response["Content-Type"] == "application/manifest+json"
        data = response.json()
        assert data["id"] == data["scope"] == "/"
        assert data["start_url"] == START
        assert data["display"] == "standalone"
        assert [(i["sizes"], i["purpose"]) for i in data["icons"]] == [("192x192", "any"), ("512x512", "any")]

    def test_the_maskable_icon_is_listed_only_when_set(self, client, setting, image):
        setting.pwa_icon = image()
        setting.pwa_icon_maskable = image()
        setting.save()
        purposes = [i["purpose"] for i in client.get(MANIFEST).json()["icons"]]
        assert purposes == ["any", "any", "maskable", "maskable"]

    def test_the_name_falls_back_to_the_site_name_then_the_hostname(self, client, setting, site, image):
        setting.pwa_icon = image()
        setting.save()
        site.site_name = ""
        site.save()
        assert client.get(MANIFEST).json()["name"] == site.hostname

        site.site_name = "Studio"
        site.save()
        assert client.get(MANIFEST).json()["name"] == "Studio"

        setting.pwa_name = "Studio App"
        setting.save()
        assert client.get(MANIFEST).json()["name"] == "Studio App"

    def test_a_blank_short_name_is_left_out(self, client, setting, image):
        """So the phone shows the name, rather than an empty label."""
        setting.pwa_icon = image()
        setting.save()
        assert "short_name" not in client.get(MANIFEST).json()

        setting.pwa_short_name = "Studio"
        setting.save()
        assert client.get(MANIFEST).json()["short_name"] == "Studio"


class TestTheColors:
    def test_without_a_role_the_colors_are_left_to_the_browser(self, setting):
        assert pwa.colors(setting) == {}

    def test_each_takes_the_shade_of_the_palette_the_site_gives_its_role(self, setting, themed):
        setting.pwa_theme_role, setting.pwa_theme_shade = themed("surface"), 900
        setting.pwa_background_role, setting.pwa_background_shade = themed("primary"), 50
        setting.save()

        assert pwa.colors(setting) == {"theme_color": "#000900", "background_color": "#000050"}

    def test_a_palette_swapped_in_for_the_role_reaches_the_app(self, setting, themed):
        from phoxtail.design.models import SHADES, Palette

        role = themed()
        setting.pwa_theme_role, setting.pwa_theme_shade = role, 900
        setting.save()
        link = setting.palettes.get(role=role)
        shades = {f"shade_{shade}": "#abcdef" for shade in SHADES}
        link.palette = Palette.objects.create(palette_set=link.palette.palette_set, title="Night", **shades)
        link.save()

        assert pwa.colors(setting) == {"theme_color": "#abcdef"}

    def test_a_role_the_site_gives_no_palette_is_left_to_the_browser(self, setting, themed):
        role = themed()
        setting.pwa_theme_role, setting.pwa_theme_shade = role, 900
        setting.save()
        setting.palettes.all().delete()

        assert pwa.colors(setting) == {}

    def test_they_reach_the_manifest(self, client, setting, image, themed):
        setting.pwa_icon = image()
        setting.pwa_theme_role, setting.pwa_theme_shade = themed(), 900
        setting.save()

        data = client.get(MANIFEST).json()

        assert data["theme_color"] == "#000900"
        assert "background_color" not in data


class TestAReplacedIconFile:
    """An image's file can be replaced after it was chosen; the checks are asked again."""

    def _replace_with_svg(self, image, icon):
        svg = image(extension="svg")
        icon.file.name = svg.file.name
        icon.save()

    def test_an_icon_that_no_longer_fits_makes_the_site_not_installable(self, client, setting, image):
        icon = image()
        setting.pwa_icon = icon
        setting.save()
        self._replace_with_svg(image, icon)

        assert client.get(MANIFEST).status_code == 404
        assert _head().strip() == ""

    def test_a_maskable_icon_that_no_longer_fits_is_left_out(self, client, setting, image):
        setting.pwa_icon = image()
        setting.pwa_icon_maskable = maskable = image()
        setting.save()
        self._replace_with_svg(image, maskable)

        purposes = [i["purpose"] for i in client.get(MANIFEST).json()["icons"]]
        assert purposes == ["any", "any"]


# ---------------------------------------------------------------------------
# The page head
# ---------------------------------------------------------------------------


def _head():
    request = RequestFactory().get("/")
    return engines["django"].from_string("{% load phoxtail_cms_tags %}{% pwa_head %}").render({}, request=request)


class TestTheHead:
    def test_without_an_icon_the_head_gets_nothing(self, setting):
        assert _head().strip() == ""

    def test_with_an_icon_the_head_links_everything(self, setting, image):
        setting.pwa_icon = image()
        setting.save()

        html = _head()

        assert f'<link rel="manifest" href="{MANIFEST}" />' in html
        assert 'rel="apple-touch-icon"' in html
        assert "theme-color" not in html

    @pytest.mark.urls("phoxtail.core.urls")
    def test_a_project_without_the_addresses_still_renders(self, setting, image):
        setting.pwa_icon = image()
        setting.save()
        assert _head().strip() == ""

    def test_the_theme_color_is_given_when_set(self, setting, image, themed):
        setting.pwa_icon = image()
        setting.pwa_theme_role, setting.pwa_theme_shade = themed(), 900
        setting.save()
        assert '<meta name="theme-color" content="#000900" />' in _head()


@pytest.mark.parametrize(
    "template",
    ["phoxtail_cms/pages/base.html", "allauth/layouts/base.html", "phoxtail_dashboard/base.html"],
)
def test_every_page_head_links_the_app(setting, site, image, rf, admin_user, template):
    """The site's pages, the auth pages and the dashboard: an app opens on any of them."""
    setting.pwa_icon = image()
    setting.save()
    request = rf.get("/")
    request.user = admin_user

    html = (
        engines["django"]
        .from_string(f'{{% extends "{template}" %}}')
        .render({"page": site.root_page.specific}, request=request)
    )

    assert html.count('<link rel="manifest"') == 1


# ---------------------------------------------------------------------------
# A misconfigured app never breaks a page
# ---------------------------------------------------------------------------


def _forget_renditions():
    """Wagtail caches renditions across tests, by image id; a cached one never reads the file."""
    from django.core.cache import caches

    for cache in caches.all():
        cache.clear()


def _missing_file(setting, image, themed):
    setting.pwa_icon.file.storage.delete(setting.pwa_icon.file.name)
    _forget_renditions()


def _corrupt_file(setting, image, themed):
    with setting.pwa_icon.file.storage.open(setting.pwa_icon.file.name, "wb") as f:
        f.write(b"not an image")
    _forget_renditions()


def _svg_file(setting, image, themed):
    setting.pwa_icon.file.name = image(extension="svg").file.name
    setting.pwa_icon.save()


def _shade_outside_the_palette(setting, image, themed):
    """Written past the checks, as a script or a data load can."""
    setting.pwa_theme_role = themed()
    setting.pwa_theme_shade = 500
    setting.save()
    type(setting).objects.filter(pk=setting.pk).update(pwa_theme_shade=123)


def _palette_value_not_a_color(setting, image, themed):
    from phoxtail.design.models import Palette

    setting.pwa_theme_role = themed()
    setting.pwa_theme_shade = 500
    setting.save()
    Palette.objects.update(shade_500="</meta>")


def _palette_value_with_a_newline(setting, image, themed):
    from phoxtail.design.models import Palette

    setting.pwa_theme_role = themed()
    setting.pwa_theme_shade = 500
    setting.save()
    Palette.objects.update(shade_500="#123456\n")


@pytest.mark.parametrize(
    "template",
    ["phoxtail_cms/pages/base.html", "allauth/layouts/base.html", "phoxtail_dashboard/base.html"],
)
@pytest.mark.parametrize(
    ("misconfigure", "installable"),
    [
        (_missing_file, False),
        (_corrupt_file, False),
        (_svg_file, False),
        (_shade_outside_the_palette, True),
        (_palette_value_not_a_color, True),
        (_palette_value_with_a_newline, True),
    ],
)
def test_a_misconfigured_app_never_breaks_a_page(
    setting, site, image, themed, rf, admin_user, client, template, misconfigure, installable
):
    """Each page still renders: without the app when its icon cannot be used, without the color when it is not one."""
    from phoxtail.cms.models import SiteSetting

    setting.pwa_icon = image()
    setting.save()
    misconfigure(setting, image, themed)
    request = rf.get("/")
    request.user = admin_user

    html = (
        engines["django"]
        .from_string(f'{{% extends "{template}" %}}')
        .render({"page": site.root_page.specific}, request=request)
    )

    assert html.count('<link rel="manifest"') == int(installable)
    assert "theme-color" not in html
    assert client.get(MANIFEST).status_code == (200 if installable else 404)
    assert "theme_color" not in pwa.colors(SiteSetting.objects.get(pk=setting.pk))


@pytest.mark.urls("phoxtail.core.urls")
def test_a_project_without_the_addresses_still_renders_every_page(setting, site, image, rf, admin_user):
    setting.pwa_icon = image()
    setting.save()
    request = rf.get("/")
    request.user = admin_user

    # The dashboard's own links need its mounted addresses, so it cannot
    # render under these URLs whatever the app's settings.
    for template in ("phoxtail_cms/pages/base.html", "allauth/layouts/base.html"):
        html = (
            engines["django"]
            .from_string(f'{{% extends "{template}" %}}')
            .render({"page": site.root_page.specific}, request=request)
        )
        assert '<link rel="manifest"' not in html


@pytest.mark.parametrize("template", ["allauth/layouts/base.html", "phoxtail_dashboard/base.html"])
def test_a_host_no_site_answers_still_renders(setting, image, rf, admin_user, settings, template):
    """With no default site, a host that names none has no settings: the head is left without the app."""
    setting.pwa_icon = image()
    setting.save()
    Site.objects.update(is_default_site=False)
    settings.ALLOWED_HOSTS = ["*"]
    request = rf.get("/", HTTP_HOST="nowhere.invalid")
    request.user = admin_user

    html = engines["django"].from_string(f'{{% extends "{template}" %}}').render({}, request=request)

    assert '<link rel="manifest"' not in html
