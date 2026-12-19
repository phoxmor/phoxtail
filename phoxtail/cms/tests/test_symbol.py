"""A site's logo and its symbol: where each shows, and where the admin's own logo went."""

from __future__ import annotations

import pytest


@pytest.fixture
def render_brand(site, rf):
    """The brand tag for the default site, as its HTML."""
    from django.template import Context, Template

    def _render(field, admin=False, user=None, row=False, marked=False):
        from django.contrib.auth.models import AnonymousUser

        request = rf.get("/", HTTP_HOST=site.hostname)
        request.user = user or AnonymousUser()
        row_class = ' row_class="row"' if row else ""
        root = "{% theme_attributes %}" if marked else ""
        template = Template(
            f'{{% load phoxtail_core_tags phoxtail_cms_tags %}}{root}{{% brand "{field}" admin={admin}{row_class} %}}'
        )
        return template.render(Context({"request": request}))

    return _render


@pytest.fixture
def setting(site):
    from phoxtail.cms.models import SiteSetting

    return SiteSetting.for_site(site)


class TestTheBrand:
    """Each place shows its own field and each mode its own image; only the admin falls back, to phoxtail's."""

    def test_a_field_shows_its_own_images(self, setting, image, render_brand):
        setting.symbol, setting.symbol_dark = image(512, 512), image(512, 512)
        setting.logo = image(1024, 256)
        setting.save()

        html = render_brand("symbol")

        assert html.count("<img") == 2
        assert "phx-brand--light" in html and "phx-brand--dark" in html
        assert "1024/256" not in html

    def test_a_missing_field_never_borrows_the_other(self, setting, image, render_brand):
        setting.logo = image(1024, 256)
        setting.save()

        assert "<img" not in render_brand("symbol")

    def test_a_missing_mode_never_borrows_the_other(self, setting, image, render_brand):
        setting.logo = image(1024, 256)
        setting.save()

        html = render_brand("logo")

        assert html.count("<img") == 1
        assert "phx-brand--light" in html

    def test_the_admin_falls_back_to_phoxtail_mode_by_mode(self, setting, image, render_brand):
        setting.logo = image(1024, 256)
        setting.save()

        html = render_brand("logo", admin=True)

        assert html.count("<img") == 2
        assert "wordmark-on-dark.svg" in html
        assert "wordmark-on-light.svg" not in html

    def test_each_image_shows_only_in_its_own_theme(self, setting, render_brand):
        html = render_brand("symbol", admin=True)

        assert 'phx-brand--light phx-light-only"' in html and 'phx-brand--dark phx-dark-only"' in html

    @pytest.fixture
    def reader_in_dark(self, django_user_model):
        from wagtail.users.models import UserProfile

        user = django_user_model.objects.create_user(username="reader", email="reader@example.com", password="x")
        profile = UserProfile.get_for_user(user)
        profile.theme = "dark"
        profile.save()
        user.refresh_from_db()
        return user

    def test_a_page_marked_with_a_theme_gets_only_its_image(self, setting, render_brand, reader_in_dark):
        html = render_brand("symbol", admin=True, user=reader_in_dark, marked=True)

        assert html.count("<img") == 1
        assert "symbol-on-dark.svg" in html

    def test_an_unmarked_page_gets_both_whatever_was_saved(self, setting, render_brand, reader_in_dark):
        """The website's pages carry no mark yet: their theme is the device's."""
        assert render_brand("symbol", admin=True, user=reader_in_dark).count("<img") == 2

    def test_a_row_with_one_mode_shows_only_in_that_mode(self, setting, image, render_brand):
        setting.logo = image(1024, 256)
        setting.save()

        assert '<div class="row phx-light-only">' in render_brand("logo", row=True)

    def test_a_row_with_both_modes_always_shows(self, setting, render_brand):
        assert '<div class="row">' in render_brand("symbol", admin=True, row=True)

    def test_no_image_draws_no_row(self, setting, render_brand):
        assert render_brand("symbol", row=True).strip() == ""

    @pytest.mark.parametrize("field, name", [("logo", "wordmark"), ("symbol", "symbol")])
    def test_the_admin_without_either_shows_phoxtail(self, setting, render_brand, field, name):
        html = render_brand(field, admin=True)

        assert f"{name}-on-light.svg" in html and f"{name}-on-dark.svg" in html

    def test_an_unreadable_image_counts_as_unset(self, setting, image, render_brand):
        import os

        from django.core.cache import caches

        # Renditions are cached by image id, which an earlier test may share.
        for cache in caches.all():
            cache.clear()
        setting.logo = image(2048, 512)
        setting.save()
        os.remove(setting.logo.file.path)

        assert "<img" not in render_brand("logo")
        assert "wordmark-on-light.svg" in render_brand("logo", admin=True)

    def test_every_image_carries_the_site_name(self, setting, site, image, render_brand):
        setting.logo = image(1024, 256)
        setting.save()

        assert f'alt="{site.site_name or site.hostname}"' in render_brand("logo")

    def test_the_site_without_either_shows_nothing(self, setting, render_brand):
        assert render_brand("logo").strip() == ""


class TestTheFieldsReachTheTools:
    """The admin's own logo fields are gone, and the symbol is the site's."""

    def test_the_api_offers_the_symbol_and_not_the_admin_logo(self):
        from phoxtail.cms.api.v1.site_settings import SiteSettingDetail, SiteSettingPatch

        for schema in (SiteSettingDetail, SiteSettingPatch):
            assert {"symbol_id", "symbol_dark_id"} <= set(schema.model_fields)
            assert not {"logo_admin_id", "symbol_admin_id"} & set(schema.model_fields)

    def test_the_mcp_tools_offer_the_symbol(self):
        from phoxtail.cms.mcp.site_settings import CLEARABLE

        assert {"symbol_id", "symbol_dark_id"} <= CLEARABLE
        assert not {"logo_admin_id", "symbol_admin_id"} & CLEARABLE


def test_every_admin_page_sizes_the_sidebar_logo():
    """The sidebar is on every admin page, so core's logo rule loads with the admin's base, not only on the homepage."""
    from django.template.loader import get_template

    source = get_template("wagtailadmin/base.html").template.source

    assert "phoxtail_core/css/components/logo.css" in source


@pytest.mark.django_db(transaction=True)
class TestTheAdminLogoMigration:
    """The one step that rewrites data: the admin logo becomes the logo only where a site had none."""

    def _migrate(self, target):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate([("phoxtail_cms", target)])
        return executor.loader.project_state([("phoxtail_cms", target)]).apps

    def _image(self, title):
        from wagtail.images import get_image_model

        model = get_image_model()
        return model.objects.create(title=title, file=f"original_images/{title}.png", width=10, height=10).pk

    def test_the_admin_pair_moves_only_where_no_logo_was_set(self, site):
        from wagtail.models import Site

        old = self._migrate("0004_pwa")
        SiteSetting = old.get_model("phoxtail_cms", "SiteSetting")
        a, b, b_dark = (self._image(t) for t in ("a", "b", "b-dark"))
        other = Site.objects.create(hostname="other.example.invalid", root_page_id=site.root_page_id)

        SiteSetting.objects.create(site_id=site.pk, logo_admin_id=b, logo_admin_dark_id=b_dark)
        SiteSetting.objects.create(site_id=other.pk, logo_id=a, logo_admin_id=b, logo_admin_dark_id=b_dark)

        new = self._migrate("0006_symbol")
        SiteSetting = new.get_model("phoxtail_cms", "SiteSetting")
        bare, own = SiteSetting.objects.get(site_id=site.pk), SiteSetting.objects.get(site_id=other.pk)

        assert (bare.logo_id, bare.logo_dark_id) == (b, b_dark)
        assert (own.logo_id, own.logo_dark_id) == (a, None)


@pytest.mark.parametrize(
    "template, admin",
    [
        ("phoxtail_core/admin/sidebar.html", True),
        ("wagtailadmin/home.html", True),
        ("phoxtail_dashboard/navigation/sidebar.html", False),
        ("phoxtail_dashboard/navigation/topbar.html", False),
        ("allauth/layouts/entrance.html", False),
    ],
)
def test_only_the_admin_falls_back_to_phoxtail(template, admin):
    """The fallback is the caller's to ask for: a place that forgets it would silently show nothing."""
    from django.template.loader import get_template

    source = get_template(template).template.source

    assert "{% brand " in source
    assert ("admin=True" in source) is admin
