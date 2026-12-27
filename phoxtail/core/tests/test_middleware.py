"""An htmx request answered with a redirect to login sends the browser there."""

from urllib.parse import parse_qs, urlsplit

import pytest
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import override

from phoxtail.core.middleware import HtmxLoginRedirectMiddleware
from phoxtail.core.views import get_core_modal_with_htmx

PAGE = "http://testserver/admin/tokens/?search=a&p=2"
PIECE = "/admin/tokens/piece/"
ADMIN_LOGIN = "/admin/login/"


@pytest.fixture(autouse=True)
def login_urls(settings):
    settings.ROOT_URLCONF = "phoxtail.core.tests.login_urls"
    settings.LOGIN_URL = "account_login"


def _answer(rf, response, *, user=None, current=PAGE, **headers):
    headers = {"hx-request": "true", "hx-current-url": current, **headers}
    request = rf.get(PIECE, headers={name: value for name, value in headers.items() if value is not None})
    request.user = user or AnonymousUser()
    return HtmxLoginRedirectMiddleware(lambda _: response)(request)


def _next(url):
    return parse_qs(urlsplit(url).query).get("next")


def _untouched(answer, response):
    return answer is response and "HX-Redirect" not in answer


@pytest.mark.parametrize("login", [ADMIN_LOGIN, "/en/accounts/login/", "/el/accounts/login/"])
def test_the_browser_goes_to_login_and_returns_to_the_page_the_person_was_on(rf, login):
    """Whatever the language of the address: a modal's content may be in another than the request's."""
    answer = _answer(rf, redirect_to_login(PIECE, login))

    assert answer.status_code == 200
    assert "Location" not in answer
    assert urlsplit(answer["HX-Redirect"]).path == login
    assert _next(answer["HX-Redirect"]) == ["/admin/tokens/?search=a&p=2"]


@pytest.mark.parametrize("current", [None, "https://elsewhere.example/admin/", "http://[broken"])
def test_a_page_not_known_to_be_this_sites_is_never_returned_to(rf, current):
    """Nor is the address of the piece: it is no page."""
    answer = _answer(rf, redirect_to_login(PIECE, ADMIN_LOGIN), current=current)

    assert answer["HX-Redirect"] == ADMIN_LOGIN


def test_a_signed_in_person_the_site_refused_is_not_sent_back(rf, django_user_model):
    """The login page would return them at once, to be refused again."""
    answer = _answer(rf, redirect_to_login(PIECE, ADMIN_LOGIN), user=django_user_model())

    assert answer["HX-Redirect"] == ADMIN_LOGIN


def test_a_redirect_that_returns_nowhere_stays_so(rf):
    assert _answer(rf, HttpResponseRedirect(ADMIN_LOGIN))["HX-Redirect"] == ADMIN_LOGIN


def test_a_boosted_link_returns_to_the_page_it_was_going_to(rf):
    answer = _answer(rf, redirect_to_login("/admin/other/", ADMIN_LOGIN), **{"hx-boosted": "true"})

    assert _next(answer["HX-Redirect"]) == ["/admin/other/"]


def test_what_the_answer_set_in_cookies_travels_with_it(rf):
    response = redirect_to_login(PIECE, ADMIN_LOGIN)
    response.set_cookie("kept", "yes")

    assert _answer(rf, response).cookies["kept"].value == "yes"


def test_no_cache_keeps_the_answer(rf):
    """It says who asked and from where, and holds no page: a cache would show it to someone else, empty."""
    assert "no-store" in _answer(rf, redirect_to_login(PIECE, ADMIN_LOGIN))["Cache-Control"]


@pytest.mark.parametrize(
    "headers",
    [{"hx-request": None}, {"hx-history-restore-request": "true"}],
    ids=["a full page load", "a history restore, which reads no headers"],
)
def test_a_request_that_loads_a_page_follows_the_redirect(rf, headers):
    response = redirect_to_login(PIECE, ADMIN_LOGIN)

    assert _untouched(_answer(rf, response, **headers), response)


@pytest.mark.parametrize(
    "response",
    [
        HttpResponse("piece"),
        HttpResponse(status=204),
        HttpResponse(status=500),
        HttpResponseRedirect("/admin/"),
        HttpResponseRedirect("/admin/login/help/"),
        HttpResponseRedirect("https://elsewhere.example/admin/login/"),
    ],
    ids=["content", "204", "500", "another page", "below login", "another site"],
)
def test_any_other_answer_passes_untouched(rf, response):
    assert _untouched(_answer(rf, response), response)


def test_a_login_page_set_as_an_address_is_known(rf, settings):
    settings.WAGTAILADMIN_LOGIN_URL = "/sign-in/"

    assert _next(_answer(rf, redirect_to_login(PIECE, "/sign-in/"))["HX-Redirect"])


def test_a_project_without_login_pages_is_left_alone(rf, settings):
    settings.ROOT_URLCONF = "phoxtail.core.tests.modal_urls_flat"
    response = HttpResponseRedirect("/admin/")

    assert _untouched(_answer(rf, response), response)


@pytest.mark.parametrize("active", ["en", "el"])
def test_a_modal_whose_content_needs_login_sends_the_browser_there(rf, active):
    """The modal draws no empty shell around the redirect, whatever the languages."""
    with override("el"):
        content = reverse("piece")
    request = rf.get(
        "/phoxtail_core/htmx-partials/core-modal/",
        {"content_url": content},
        headers={"hx-request": "true", "hx-current-url": PAGE},
    )
    request.user = AnonymousUser()
    with override(active):
        answer = HtmxLoginRedirectMiddleware(get_core_modal_with_htmx)(request)

    assert urlsplit(answer["HX-Redirect"]).path == "/el/accounts/login/"
    assert _next(answer["HX-Redirect"]) == ["/admin/tokens/?search=a&p=2"]
    assert not answer.content


def test_every_project_gets_it(settings):
    assert "phoxtail.core.middleware.HtmxLoginRedirectMiddleware" in settings.MIDDLEWARE
