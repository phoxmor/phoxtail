"""URLconf for the app tests, shaped like a hatched project's.

The shared test settings point ``ROOT_URLCONF`` at ``phoxtail.core.urls``,
which serves neither the app's addresses nor pages. Here they arrive the way
a project gets them, through ``collect_url_patterns()``, ahead of Wagtail's
catch-all under a language prefix.
"""

from django.conf.urls.i18n import i18n_patterns
from django.urls import include, path
from wagtail import urls as wagtail_urls

from phoxtail.core.wiring import collect_url_patterns

urlpatterns = [*collect_url_patterns(), *i18n_patterns(path("", include(wagtail_urls)))]
