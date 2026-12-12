"""The addresses that make a site installable as an app (``phoxtail.cms.pwa``)."""

from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from wagtail.models import Site

from . import pwa
from .models import SiteSetting


def _setting(request):
    site = Site.find_for_request(request)
    if site is None:
        raise Http404
    return SiteSetting.for_site(site)


@require_safe
def pwa_manifest(request):
    setting = _setting(request)
    data = pwa.manifest(setting) if pwa.installable(setting) else None
    if data is None:
        raise Http404
    return JsonResponse(data, content_type="application/manifest+json")


@require_safe
@never_cache
def pwa_start(request):
    return HttpResponseRedirect(pwa.start(_setting(request), request))
