from urllib.parse import urlencode

from django.contrib.auth import REDIRECT_FIELD_NAME
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .account import AccountScreen, account_page, account_photo, account_update_form


def redirect_to_allauth_login(request):
    """Redirect the Django admin login URL to the allauth login page.

    For a logged-out visitor the ``next`` parameter travels with it, and
    allauth's login view decides whether it is safe to follow. The admin
    also sends a logged-in user here when it refuses them, and allauth sends
    a logged-in user straight on to ``next``; carrying it for them would
    bounce them between the admin and the login page, so it is dropped.
    """
    url = reverse("account_login")
    next_url = request.GET.get(REDIRECT_FIELD_NAME)
    if next_url and not request.user.is_authenticated:
        url += "?" + urlencode({REDIRECT_FIELD_NAME: next_url})
    return redirect(url)


SCREEN = AccountScreen(
    template="users/account/index.html",
    update_form_url="users:account_update_form",
    photo_url="users:account_photo",
)


@never_cache
@login_required
def account_public_view(request):
    """The person's own account in the public portal (phoxtail.users.account),
    the admin's Account page in the public portal's chrome. Never cached: it
    shows the person's own details, and a browser's back button or a shared
    machine must not serve an old copy."""
    return account_page(request, SCREEN)


@never_cache
@login_required
def account_update_form_public_view(request, section):
    """A section's Edit drawer and its save, in the public portal."""
    return account_update_form(request, section, SCREEN)


@never_cache
@login_required
@require_POST
def account_photo_public_view(request):
    """The person's photo, changed from the account card in the public portal."""
    return account_photo(request)
