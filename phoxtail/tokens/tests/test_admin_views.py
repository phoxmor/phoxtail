"""The API Tokens admin: core's list, drawers and the action cycle."""

import json
from datetime import timedelta

import pytest
from django.contrib.messages.storage.cookie import CookieStorage
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from django_htmx.middleware import HtmxDetails

from phoxtail.tokens.admin import views
from phoxtail.tokens.models import AccessToken

from .conftest import grant_token_permissions
from .factories import AccessTokenFactory

# The name a change to a token goes out under (core's change_event): pinned,
# so a rename fails here.
TOKEN_CHANGED = "phoxtail_tokens.accesstoken:changed"

pytestmark = [pytest.mark.django_db, pytest.mark.urls("phoxtail.tokens.tests.admin_urls")]


def url(name, *args):
    return reverse(f"access_tokens_management:{name}", args=args)


def call(view, person, method="get", data=None, htmx=True, **kwargs):
    factory = RequestFactory()
    headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
    request = getattr(factory, method)("/", data or {}, **headers)
    request.user = person
    request.htmx = HtmxDetails(request)
    request._messages = CookieStorage(request)
    return getattr(views, view)(request, **kwargs)


def visit(person, htmx=True, **query):
    """The list's answer to a person: the page, or with htmx the results."""
    request = RequestFactory().get("/", query, **({"HTTP_HX_REQUEST": "true"} if htmx else {}))
    request.user = person
    request.htmx = HtmxDetails(request)
    request._messages = CookieStorage(request)
    return views.AccessTokenListView.as_view()(request)


def shown(person, htmx=True, **query):
    return visit(person, htmx, **query).content.decode()


@pytest.fixture
def viewer(user):
    return grant_token_permissions(user, "access_tokens_management")


@pytest.fixture
def manager(user):
    return grant_token_permissions(user, "access_tokens_management", "manage_all_tokens")


class TestList:
    def test_the_page_stands_on_the_ground_and_redraws_on_a_change(self, superuser):
        html = shown(superuser, htmx=False)

        assert "phx-ground" in html
        assert f'hx-trigger="{TOKEN_CHANGED} from:body"' in html

    def test_an_htmx_request_answers_the_results_without_the_search_box(self, superuser):
        AccessTokenFactory(user=superuser, name="Laptop")
        html = shown(superuser)

        assert "Laptop" in html
        assert "<html" not in html
        assert 'name="filter-search"' not in html

    def test_someone_without_the_permission_gets_no_list(self, user):
        AccessTokenFactory(user=user, name="Laptop")
        response = visit(user)

        assert response.status_code == 204
        assert not response.content

    def test_a_viewer_sees_their_own_tokens_alone(self, viewer, other_user):
        AccessTokenFactory(user=viewer, name="Mine")
        AccessTokenFactory(user=other_user, name="Theirs")
        html = shown(viewer)

        assert "Mine" in html
        assert "Theirs" not in html
        assert viewer.email not in html

    def test_a_manager_sees_everyones_and_whose_they_are(self, manager, other_user):
        AccessTokenFactory(user=manager, name="Mine")
        AccessTokenFactory(user=other_user, name="Theirs")
        html = shown(manager)

        assert "Mine" in html
        assert "Theirs" in html
        assert (other_user.get_full_name() or other_user.email) in html

    def test_the_newest_come_first_twelve_to_a_page(self, viewer):
        for number in range(13):
            AccessTokenFactory(user=viewer, name=f"Token {number:02}")

        first, second = shown(viewer), shown(viewer, **{"filter-page": "2"})
        assert first.index("Token 12") < first.index("Token 11")
        assert "Token 00" not in first
        assert "Token 00" in second
        assert "Token 01" not in second

    def test_only_someone_who_may_create_is_offered_it(self, viewer):
        create = url("admin_token_create_form")
        assert create not in shown(viewer, htmx=False)

        creator = grant_token_permissions(viewer, "create_access_tokens")
        assert create in shown(creator, htmx=False)

    def test_an_empty_list_says_why(self, viewer):
        assert "You don't have permission to create tokens." in shown(viewer)
        assert "Try something different." in shown(viewer, **{"filter-status": "revoked"})

        creator = grant_token_permissions(viewer, "create_access_tokens")
        assert "Click <strong>Create</strong>" in shown(creator)

    def test_every_card_says_its_status(self, viewer):
        day = timedelta(days=1)
        now = timezone.now()

        def card(**fields):
            AccessToken.objects.update(**fields)
            return " ".join(shown(viewer).split())

        AccessTokenFactory(user=viewer)
        active = card()
        assert ">Active<" in active
        assert "phx-color-dot--success" in active
        assert ">Active<" in card(expires_at=now + day)
        expired = card(expires_at=now - day)
        assert ">Expired<" in expired
        assert "phx-color-dot--warning" in expired

        # Revoked wins over expired.
        revoked = card(revoked_at=now)
        assert ">Revoked<" in revoked
        assert "phx-color-dot--destructive" in revoked
        assert ">Expired<" not in revoked


class TestFilters:
    OPEN = {"filters-drawer": "open"}

    def test_the_drawer_counts_the_viewers_own_matches(self, viewer, other_user):
        AccessTokenFactory(user=viewer)
        AccessTokenFactory.create_batch(3, user=other_user)

        assert "Show 1 result" in shown(viewer, **self.OPEN)

    def test_only_a_manager_filters_by_user(self, viewer):
        assert 'name="filter-status"' in shown(viewer, **self.OPEN)
        assert 'name="filter-user"' not in shown(viewer, **self.OPEN)

        manager = grant_token_permissions(viewer, "manage_all_tokens")
        assert 'name="filter-user"' in shown(manager, **self.OPEN)

    def test_a_user_filter_sent_by_a_viewer_does_nothing(self, viewer, other_user):
        AccessTokenFactory(user=viewer, name="Mine")
        AccessTokenFactory(user=other_user, name="Theirs")
        html = shown(viewer, **{"filter-user": other_user.pk})

        assert "Mine" in html
        assert "Theirs" not in html
        assert 'filters-count"></span>' in html


class TestCreate:
    def test_create_is_locked_without_permission(self, viewer):
        html = shown(viewer, htmx=False)

        assert url("admin_token_create_form") not in html
        assert "phx-button--locked" in html

    def test_create_is_not_locked_with_permission(self, superuser):
        html = shown(superuser, htmx=False)

        assert url("admin_token_create_form") in html
        assert "phx-button--locked" not in html

    def test_a_create_shows_the_token_once_in_place_of_the_drawer(self, superuser):
        response = call("admin_token_create_view", superuser, "post", {"name": "CLI", "unrestricted": "on"})
        html = response.content.decode()

        assert response.status_code == 200
        assert response["HX-Retarget"] == "closest [data-modal-content]"
        assert response["HX-Reswap"].startswith("innerHTML swap:")
        assert json.loads(response["HX-Trigger"]) == {TOKEN_CHANGED: {}}
        assert "no-store" in response["Cache-Control"]
        assert '<h2 class="phoxtail-drawer__title">CLI</h2>' in html
        assert 'value="phxt_' in html
        # Hidden until its eye shows it; copied either way.
        assert 'type="password"' in html
        assert "data-password-toggle" in html
        assert "data-copy" in html
        # Its one button copies and closes; nothing else in the footer.
        assert "Copy and close" in html
        assert "Close</span>" not in html
        # A dialog in the center that a stray click or Escape cannot close.
        assert 'data-modal-side="center"' in html
        assert 'data-modal-dismiss="button"' in html

    def test_a_refused_create_redraws_its_fields(self, superuser):
        response = call("admin_token_create_view", superuser, "post", {"name": ""})
        html = response.content.decode()

        assert response.status_code == 200
        assert "HX-Retarget" not in response
        assert 'hx-swap-oob="innerHTML:#create-token-form"' in html
        assert not AccessToken.objects.exists()


class TestDetail:
    def test_an_active_token_offers_revoke(self, superuser):
        token = AccessTokenFactory(user=superuser)
        html = call("admin_token_detail_form_view", superuser, token_id=token.uuid).content.decode()

        assert url("admin_token_revoke", token.uuid) in html
        # Revoke sits outside the form: core's csrf.js sends the token.
        assert "csrfmiddlewaretoken" not in html.split("Revoke token")[1]

    def test_revoke_is_locked_without_permission(self, viewer):
        token = AccessTokenFactory(user=viewer)
        html = call("admin_token_detail_form_view", viewer, token_id=token.uuid).content.decode()

        assert url("admin_token_revoke", token.uuid) not in html
        assert "phx-button--locked" in html

    def test_a_revoked_token_does_not(self, superuser):
        token = AccessTokenFactory(user=superuser)
        call("admin_token_revoke_view", superuser, "post", token_id=token.uuid)
        html = call("admin_token_detail_form_view", superuser, token_id=token.uuid).content.decode()

        assert url("admin_token_revoke", token.uuid) not in html
        assert "phx-button--locked" not in html
        assert "Revoked" in html

    def test_it_says_its_status_and_whether_its_expiry_has_passed(self, superuser):
        day = timedelta(days=1)

        def drawer(expires_at):
            token = AccessTokenFactory(user=superuser, expires_at=expires_at)
            return " ".join(
                call("admin_token_detail_form_view", superuser, token_id=token.uuid).content.decode().split()
            )

        ahead = drawer(timezone.now() + day)
        assert ">Active<" in ahead
        assert "Expires " in ahead
        past = drawer(timezone.now() - day)
        assert ">Expired<" in past
        assert "Expires " not in past


class TestRevoke:
    def test_a_revoke_closes_the_drawer_and_the_list_redraws(self, superuser):
        token = AccessTokenFactory(user=superuser, name="Old")
        response = call("admin_token_revoke_view", superuser, "post", token_id=token.uuid)

        assert response.status_code == 204
        assert json.loads(response["HX-Trigger"]) == {
            TOKEN_CHANGED: {},
            "closeModal": {},
            "showToast": {"message": "Token 'Old' revoked.", "type": "success"},
        }
        token.refresh_from_db()
        assert token.revoked_at is not None
