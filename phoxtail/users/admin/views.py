from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from wagtail.admin.auth import require_admin_access

from phoxtail.users.account import AccountScreen, account_page, account_photo, account_update_form

SCREEN = AccountScreen(
    template="users/admin/account/index.html",
    update_form_url="users_account:update_form",
    photo_url="users_account:photo",
)


@never_cache
@require_admin_access
def account_admin_view(request):
    """The person's own account in the admin (phoxtail.users.account).
    Served at Wagtail's own account address, so every link to Wagtail's
    page (its menus, emails and shortcuts dialog) opens it. Never cached,
    as Wagtail's own admin pages: it shows the person's own details, and a
    browser's back button or a shared machine must not serve an old copy."""
    return account_page(request, SCREEN)


def account_update_form_admin_view(request, section):
    """A section's Edit drawer and its save, in the admin; Wagtail's admin
    URLs add its door and never cache it."""
    return account_update_form(request, section, SCREEN)


@require_POST
def account_photo_admin_view(request):
    """The person's photo, changed from the account card in the admin."""
    return account_photo(request)
