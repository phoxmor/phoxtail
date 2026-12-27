"""A URLconf with both login pages: the site's under a language prefix, as
allauth's is in a project, and the Wagtail admin's without one."""

from django.conf.urls.i18n import i18n_patterns
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.urls import include, path


def page(request):
    return HttpResponse("page")


urlpatterns = [
    path("admin/login/", page, name="wagtailadmin_login"),
    path("phoxtail_core/", include("phoxtail.core.urls")),
    *i18n_patterns(
        path("accounts/login/", page, name="account_login"),
        path("piece/", login_required(page), name="piece"),
    ),
]
