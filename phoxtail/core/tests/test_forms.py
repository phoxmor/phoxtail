import pytest
from django import forms
from django.contrib.messages import constants, get_messages
from django.contrib.messages.storage.cookie import CookieStorage
from django.core.exceptions import ValidationError
from django.test import RequestFactory

from phoxtail.core.forms import add_errors, refused


class BookForm(forms.Form):
    title = forms.CharField()
    pages = forms.IntegerField()


def _valid_form():
    form = BookForm({"title": "Book", "pages": "120"})
    assert form.is_valid()
    return form


def _request():
    request = RequestFactory().post("/")
    request._messages = CookieStorage(request)
    return request


def test_a_refused_save_puts_one_error_toast():
    request = _request()
    refused(request)

    toasts = list(get_messages(request))
    assert [(toast.level, str(toast)) for toast in toasts] == [(constants.ERROR, "Please correct the errors below.")]


def test_each_fields_errors_go_on_that_field():
    form = _valid_form()
    add_errors(form, ValidationError({"title": "Taken.", "pages": ["Too few.", "Odd."]}))

    assert form.errors["title"] == ["Taken."]
    assert form.errors["pages"] == ["Too few.", "Odd."]
    assert form.non_field_errors() == []
    assert "title" not in form.cleaned_data


def test_an_error_for_a_field_the_form_lacks_goes_above_the_form():
    form = _valid_form()
    add_errors(form, ValidationError({"title": "Taken.", "shelf": "Full."}))

    assert form.errors["title"] == ["Taken."]
    assert form.non_field_errors() == ["Full."]


def test_djangos_own_add_error_would_raise_for_that_field():
    with pytest.raises(ValueError):
        _valid_form().add_error(None, ValidationError({"shelf": "Full."}))


def test_an_error_with_no_field_goes_above_the_form():
    form = _valid_form()
    add_errors(form, ValidationError(["Closed.", "Try later."]))

    assert form.non_field_errors() == ["Closed.", "Try later."]
    assert form.cleaned_data == {"title": "Book", "pages": 120}


def test_djangos_name_for_the_forms_own_errors_goes_above_the_form():
    form = _valid_form()
    add_errors(form, ValidationError({"__all__": "Closed."}))

    assert form.non_field_errors() == ["Closed."]
