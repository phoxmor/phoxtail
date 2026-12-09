"""A refused save: its errors live in the form, and one toast says so.

A form drawn with core's tags shows each error where it belongs: on its field
({% field %}), on its row ({% formset %}), counted on its tab and the form's
own above the tabs ({% form_tabs %}). So a refused save puts one toast, not one
per error: it still says so when the error is scrolled out of view. A refusal
the form can't show (a stale object, a server failure) gets a toast of its own
instead.
"""

from django.contrib import messages
from django.utils.translation import pgettext


def refused(request):
    """Say, in one toast, that the save was refused and the form shows why.

    It answers no request of its own, unlike ``changed()``
    (phoxtail.core.htmx): the view still draws the form with its errors, and
    its response must draw the messages too (core's drawer responses do, out
    of band), or the toast waits for the next page.
    """
    messages.error(request, pgettext("form", "Please correct the errors below."))


def add_errors(form, error):
    """Put a refusal raised past the form (a ValidationError) onto *form*.

    Each field's errors go on that field; errors for a field the form doesn't
    have go above the form, where Django's ``add_error`` would raise instead.
    Like ``add_error``, it takes each field it marks out of ``cleaned_data``.
    """
    if hasattr(error, "error_dict"):
        for field, errors in error.error_dict.items():
            form.add_error(field if field in form.fields else None, errors)
    else:
        form.add_error(None, error)
