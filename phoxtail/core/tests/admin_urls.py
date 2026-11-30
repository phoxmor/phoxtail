"""URLConf for the delete tests: Wagtail's admin, which the shared test ROOT_URLCONF does not mount."""

from django.urls import include, path
from wagtail.admin import urls as wagtailadmin_urls

urlpatterns = [
    path("admin/", include(wagtailadmin_urls)),
]
