"""URLConf for the admin Account tests: the page at Wagtail's own account
address, ahead of Wagtail's admin, as a project mounts it; allauth for its
links and core for the page's parts, which the shared test ROOT_URLCONF
does not mount."""

from django.urls import include, path
from wagtail.admin import urls as wagtailadmin_urls

from phoxtail.users.admin.views import account_admin_view

urlpatterns = [
    path("admin/account/", account_admin_view),
    path("admin/", include(wagtailadmin_urls)),
    path("", include("phoxtail.users.urls")),
    path("accounts/", include("allauth.urls")),
    path("core/", include("phoxtail.core.urls")),
]
