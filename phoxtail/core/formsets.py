"""Inline rows: a formset drawn as one card of rows, each removable, and Add.

``{% formset %}`` (phoxtail_core_tags) draws it; js/fields.js adds and removes
rows in the page, so neither needs a request. One Save posts the form and
every row, and Django's formset reads them back.
"""

from django.forms.formsets import DELETION_FIELD_NAME, BaseFormSet

FORMSET_TEMPLATE = "phoxtail_core/forms/formset.html"

# What {% formset %} takes besides the formset: the template that draws a
# row's own fields (given the row as form; required), the card's title and
# icon, a row's label (numbered in page order; required) and Add's text.
FORMSET_OPTIONS = ("row_template", "title", "icon", "row_title", "add_label")


def refuse_removal(row, error):
    """Keep a row the user removed: the code that removes it said no.

    Django leaves a row marked for deletion out of ``formset.errors``, and its
    row is drawn hidden, so an error added to it would never be seen. A row
    refused here is drawn again, its delete box clear, with ``error`` above
    its fields. A removed row's own validation errors (a blank new row's
    "This field is required.") keep it hidden: only this call brings it back.

    Usage, where the app deletes the rows Django marked:
        try:
            delete(row.instance)
        except ValidationError as error:
            refuse_removal(row, error)
    """
    row.add_error(None, error)
    row.removal_refused = True


def removed(row):
    """Whether the user removed this row and nothing refused it."""
    if DELETION_FIELD_NAME not in row.fields or getattr(row, "removal_refused", False):
        return False
    return bool(row[DELETION_FIELD_NAME].value())


def error_count(formset):
    """How many of the formset's fields need attention, refused removals included.

    Django's ``total_error_count()`` leaves out every row marked for
    deletion, so a row brought back by ``refuse_removal`` would count none
    of its errors; those are added here, in the same unit (a row's fields
    with errors, its form-level errors as one).
    """
    count = formset.total_error_count()
    for row in formset:
        refused = getattr(row, "removal_refused", False)
        if refused and DELETION_FIELD_NAME in row.fields and row[DELETION_FIELD_NAME].value():
            count += len(row.errors)
    return count


def refuse_formset_options(options):
    """Raise if {% formset %} is given an option it does not take, or lacks a required one.

    ``options`` maps each option to its value; the system check passes what it
    reads in the template, where a value held in a variable counts as given.
    """
    unknown = sorted(set(options) - set(FORMSET_OPTIONS))
    if unknown:
        raise TypeError(f"{{% formset %}} takes {', '.join(FORMSET_OPTIONS)}; got {', '.join(unknown)}")
    for required, what in (
        ("row_template", "the template that draws a row's fields"),
        ("row_title", "a row's label, numbered on the page"),
    ):
        if not options.get(required):
            raise TypeError(f"{{% formset %}} needs {required}: {what}")


def render_formset(formset, /, **options):
    """Draw a formset as inline rows, through the formset's own renderer.

    Django's ``BaseFormSet.render`` draws it, as ``render_field`` draws a
    field, so the template sees the formset and the options passed here,
    nothing else. ``row_template`` is loaded the same way: a site template
    outside the apps' folders needs ``FORM_RENDERER = TemplatesSetting``.
    """
    if not isinstance(formset, BaseFormSet):
        raise TypeError(f"{{% formset %}} needs a formset, got {formset!r}; check the spelling of the formset's name")
    refuse_formset_options(options)
    if formset.can_order:
        # Rows never draw Django's ORDER box yet, so every row would post no
        # order and ordered_forms would read None for each: refused, not lost.
        raise TypeError("{% formset %} does not draw ordering yet; build the formset without can_order")
    rows = []
    shown = 0
    for row in formset:
        hidden = removed(row)
        shown += not hidden
        # A row's number is its place among the rows shown, written as text
        # so a screen reader reads it; js/fields.js renumbers after Add and
        # Remove. It is not the row's number in the posted names.
        rows.append({"form": row, "removed": hidden, "number": "" if hidden else shown})
    return formset.render(
        FORMSET_TEMPLATE,
        {
            **options,
            "formset": formset,
            "rows": rows,
            # Add and Remove follow Django's max_num and min_num, as its
            # admin's inline rows do; max_num=0 makes rows nobody adds to.
            "addable": formset.max_num > 0,
            "full": shown >= formset.max_num,
            "least": shown <= formset.min_num,
        },
    )
