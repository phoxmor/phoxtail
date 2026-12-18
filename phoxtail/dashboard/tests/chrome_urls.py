"""A URLconf for the dashboard's chrome: the account pages its menu links
to, the language switch, the profile, Wagtail's admin and the dashboard."""

from django.urls import include, path
from wagtail.admin import urls as wagtailadmin_urls

urlpatterns = [
    path("", include("phoxtail.users.urls")),
    path("accounts/", include("allauth.urls")),
    path("i18n/", include("django.conf.urls.i18n")),
    path("admin/", include(wagtailadmin_urls)),
    path("dashboard/", include("phoxtail.dashboard.urls")),
]
