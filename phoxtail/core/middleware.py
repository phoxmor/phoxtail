"""What every htmx answer goes through on its way out."""

from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.http import QueryDict
from django.shortcuts import resolve_url
from django.urls import NoReverseMatch
from django.utils.cache import add_never_cache_headers
from django.utils.translation import get_language, get_language_from_path, override
from django_htmx.http import HttpResponseClientRedirect


class HtmxLoginRedirectMiddleware:
    """
    Send the browser to the login page when an htmx request is answered with
    a redirect to it: the session expired, say. The browser follows a
    redirect before htmx sees it, so the login page would otherwise arrive as
    the piece of page that was asked for.

    After login the person returns to the page they were on, not to the
    address of the piece. Any other redirect passes untouched.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        htmx = getattr(request, "htmx", None)
        # A history restore puts any answer in the page and reads no headers:
        # it needs the login page itself, which the redirect brings.
        if not htmx or htmx.history_restore_request:
            return response
        location = response.get("Location") if 300 <= response.status_code < 400 else None
        if not location or not _is_login(request, location):
            return response

        # A boosted link loads a page of its own: the redirect already names it.
        if not htmx.boosted:
            location = _with_next(location, _return_to(request, htmx))
        answer = HttpResponseClientRedirect(location)
        answer.cookies = response.cookies
        # Unlike the redirect it stands for, a cache may keep a 200.
        add_never_cache_headers(answer)
        return answer


def _is_login(request, location):
    """Whether *location* is one of this site's login pages, in any language."""
    parts = urlsplit(location)
    if parts.netloc and parts.netloc != request.get_host():
        return False
    # The language is the address's own: a modal's content may be in another
    # than the request's.
    with override(get_language_from_path(parts.path) or get_language()):
        return parts.path in _login_paths()


def _login_paths():
    """The site's login page and the Wagtail admin's, as each is set."""
    pages = (settings.LOGIN_URL, getattr(settings, "WAGTAILADMIN_LOGIN_URL", "wagtailadmin_login"))
    paths = set()
    for page in pages:
        try:
            paths.add(urlsplit(resolve_url(page)).path)
        except NoReverseMatch:  # a project without that page
            continue
    return paths


def _return_to(request, htmx):
    """
    The page the person was on, if it is this site's. None for a signed-in
    person, whom the site refused: the login page would send them straight
    back, to be refused again.
    """
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return None
    try:
        return htmx.current_url_abs_path
    except ValueError:  # the header holds no address
        return None


def _with_next(location, page):
    """*location* returning to *page* after login; to its default without one."""
    parts = urlsplit(location)
    query = QueryDict(parts.query, mutable=True)
    if REDIRECT_FIELD_NAME in query:
        del query[REDIRECT_FIELD_NAME]
        if page:
            query[REDIRECT_FIELD_NAME] = page
    return urlunsplit(parts._replace(query=query.urlencode(safe="/")))
