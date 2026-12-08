"""csrf.js: Django's CSRF token on every htmx request that changes something,
so a button outside a form (a delete in a drawer) is not refused with 403."""

from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.middleware.csrf import CsrfViewMiddleware
from django.template.loader import render_to_string
from django.test import RequestFactory


def _script():
    return Path(finders.find("phoxtail_core/js/csrf.js")).read_text()


def test_every_page_with_core_sends_the_token():
    scripts = render_to_string("phoxtail_core/scripts.html")

    assert "phoxtail_core/js/csrf.js" in scripts
    # csrf.js speaks htmx 2's htmx:configRequest and its detail.
    assert "django_htmx/htmx-2" in scripts


def test_it_sets_the_header_before_htmx_sends():
    script = _script()

    assert "document.addEventListener('htmx:configRequest'" in script
    assert "detail.headers['X-CSRFToken']" in script


def test_it_reads_the_cookie_django_sets_and_falls_back_to_a_forms_token():
    script = _script()

    assert settings.CSRF_COOKIE_NAME == "csrftoken"
    assert "csrftoken=" in script
    assert 'input[name="csrfmiddlewaretoken"]' in script


def test_safe_methods_and_other_origins_never_get_it():
    script = _script()

    assert "['get', 'head', 'options', 'trace']" in script
    assert "new URL(detail.path, document.baseURI).origin !== window.location.origin" in script


def test_a_header_the_template_set_itself_stays_alone():
    """hx-headers in any case: a second header would arrive as "a, b"."""
    script = _script()

    assert "/^x-csrftoken$/i" in script
    assert "Object.keys(detail.headers).some(" in script


def test_django_takes_the_token_from_the_header_it_sends():
    """The header name in csrf.js is the one Django reads (CSRF_HEADER_NAME):
    a post with no form field passes on the header alone, and not without."""
    secret = "a" * 32

    def check(**headers):
        request = RequestFactory().post("/", **headers)
        request.COOKIES[settings.CSRF_COOKIE_NAME] = secret
        middleware = CsrfViewMiddleware(lambda r: None)
        return middleware.process_view(request, lambda r: None, (), {})

    assert settings.CSRF_HEADER_NAME == "HTTP_X_CSRFTOKEN"
    assert check(HTTP_X_CSRFTOKEN=secret) is None
    assert check().status_code == 403
