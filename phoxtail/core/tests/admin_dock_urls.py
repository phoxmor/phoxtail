"""URLConf for the admin dock's tests: Wagtail's admin and the dashboard
the dock's Portal row leads to."""

from django.urls import include, path
from wagtail.admin import urls as wagtailadmin_urls

urlpatterns = [
    path("admin/", include(wagtailadmin_urls)),
    path("dashboard/", include("phoxtail.dashboard.urls")),
]
