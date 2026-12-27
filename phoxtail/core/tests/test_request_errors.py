"""request_errors.js: an htmx request that fails says so, as a toast."""

from pathlib import Path

import pytest
from django.contrib.staticfiles import finders
from django.template.loader import get_template, render_to_string
from django.utils.translation import override


def _script():
    return Path(finders.find("phoxtail_core/js/request_errors.js")).read_text()


def test_every_page_with_core_has_it_and_its_two_sentences():
    scripts = render_to_string("phoxtail_core/scripts.html")

    assert "phoxtail_core/js/request_errors.js" in scripts
    assert 'data-message-connection="No connection.' in scripts
    assert 'data-message-failed="Something went wrong.' in scripts
    with override("el"):
        greek = render_to_string("phoxtail_core/scripts.html")
    assert "No connection." not in greek and "Something went wrong." not in greek


def test_it_hears_each_way_a_request_fails_and_not_one_given_up():
    """On the request itself: the element that asked may be gone by then."""
    script = _script()

    assert "document.addEventListener('htmx:beforeRequest'" in script
    assert "detail.xhr.addEventListener('load'" in script
    assert "['error', 'timeout'].forEach(" in script
    assert "'abort'" not in script


def test_an_answer_that_brings_its_own_toast_keeps_it():
    script = _script()

    assert "getResponseHeader('HX-Trigger')" in script
    assert "if (detail.failed && !showsItsOwn(detail))" in script


@pytest.mark.parametrize("name", ["phoxtail_cms/pages/base.html", "allauth/layouts/entrance.html"])
def test_a_public_page_has_the_place_a_toast_goes(name):
    assert '<div id="messages-container-wrapper">' in get_template(name).template.source
