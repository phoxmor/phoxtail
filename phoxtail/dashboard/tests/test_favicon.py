"""The dashboard shows the site's favicons, as the site's other pages do."""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from pytest_django.asserts import assertTemplateUsed


@pytest.mark.django_db
def test_the_dashboard_uses_the_shared_favicon(rf):
    request = rf.get("/en/dashboard/")
    request.user = AnonymousUser()

    with assertTemplateUsed(template_name="phoxtail_core/favicon.html"):
        render_to_string("phoxtail_dashboard/base.html", request=request)
