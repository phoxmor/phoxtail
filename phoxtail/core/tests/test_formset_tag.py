"""`{% formset %}` draws a formset as inline rows: one card, Remove per row, Add."""

import re
from pathlib import Path

import pytest
from django import forms
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory
from django.template import Context, Template
from django.utils import translation

from phoxtail.core.fields import PickInput
from phoxtail.core.formsets import refuse_removal
from phoxtail.core.tests.testapp.models import Folder, Label, Tag

ROW = "testapp/book_row.html"


class BookForm(forms.Form):
    title = forms.CharField(label="Title")


def books(data=None, initial=None, **factory):
    factory = {"extra": 0, "can_delete": True, **factory}
    return forms.formset_factory(BookForm, **factory)(data, initial=initial, prefix="books")


def posted(*rows, **management):
    """Posted data for the given rows, each a (title, removed) pair."""
    data = {
        "books-TOTAL_FORMS": str(len(rows)),
        "books-INITIAL_FORMS": str(management.get("initial", len(rows))),
        "books-MIN_NUM_FORMS": "0",
        "books-MAX_NUM_FORMS": "1000",
    }
    for index, (title, removed) in enumerate(rows):
        data[f"books-{index}-title"] = title
        if removed:
            data[f"books-{index}-DELETE"] = "on"
    return data


def render(source, **context):
    return Template("{% load phoxtail_core_tags %}" + source).render(Context(context))


def draw(formset, options=' row_template="testapp/book_row.html" row_title="Book"', **context):
    return render("{% formset formset" + options + " %}", formset=formset, **context)


def rows(html):
    """Each drawn row (the empty one in the template left out), by its opening tag."""
    shown = html.split("<template")[0]
    return re.findall(r"<div class=\"phx-formset__row\"[^>]*>", shown)


def test_rows_are_drawn_in_one_card_under_its_title():
    html = draw(
        books(initial=[{"title": "Dune"}, {"title": "Emma"}]),
        ' row_template="testapp/book_row.html" title="Books" icon="layers" row_title="Book" add_label="Add book"',
    )

    assert 'class="phx-card phx-formset" data-formset="books"' in html
    assert "<span>Books</span>" in html
    assert "icon-layers" in html
    assert 'name="books-TOTAL_FORMS"' in html
    assert len(rows(html)) == 2
    assert 'value="Dune"' in html and 'value="Emma"' in html
    assert html.count("Book <span data-formset-number>") == 3
    assert "<span>Add book</span>" in html


def test_the_empty_row_waits_in_a_template_with_its_prefix_to_replace():
    html = draw(books())

    template = html.split("<template data-formset-empty>")[1].split("</template>")[0]
    assert 'name="books-__prefix__-title"' in template
    assert 'name="books-__prefix__-DELETE"' in template


def test_rows_see_only_what_the_tag_is_given():
    html = draw(books(initial=[{"title": "Dune"}]), page_value="leaked")

    assert 'data-page-value=""' in html
    assert "leaked" not in html


def test_remove_ticks_a_hidden_delete_box_beside_a_named_bin():
    html = draw(books(initial=[{"title": "Dune"}]))

    assert re.search(r'<input type="checkbox"\s+name="books-0-DELETE"\s+id="id_books-0-DELETE"\s+hidden', html)
    assert 'class="phx-button phx-button--icon phx-button--danger"' in html
    assert 'aria-label="Remove:"' in html
    assert 'title="Remove"' in html
    assert "icon-delete" in html


def numbers(html):
    """The number in each drawn row's label, the empty row left out."""
    return re.findall(r"<span data-formset-number>([^<]*)</span>", html.split("<template")[0])


def test_each_row_is_numbered_in_its_label_and_names_its_remove():
    """The number is text, so a screen reader reads it, and Remove is named
    by its own label and the row's: "Remove: Book 2"."""
    html = draw(books(initial=[{"title": "Dune"}, {"title": "Emma"}]))

    assert numbers(html) == ["1", "2"]
    assert (
        '<span class="phx-formset__row-label" id="books-1-row-label">Book <span data-formset-number>2</span></span>'
        in html
    )
    assert re.search(
        r'id="books-1-row-remove"\s+aria-label="Remove:"\s+aria-labelledby="books-1-row-remove books-1-row-label"', html
    )
    template = html.split("<template data-formset-empty>")[1]
    assert 'id="books-__prefix__-row-label">Book <span data-formset-number></span>' in template
    assert 'aria-labelledby="books-__prefix__-row-remove books-__prefix__-row-label"' in template


def test_removed_rows_are_skipped_in_the_numbers_and_a_refused_one_counts():
    formset = books(posted(("Dune", True), ("Emma", False), ("Hild", True), ("Kim", False)))
    assert formset.is_valid()
    refuse_removal(formset.forms[2], ValidationError("Hild is on loan."))

    assert numbers(draw(formset)) == ["", "1", "2", "3"]


def test_rows_without_a_delete_box_have_no_remove():
    """can_delete off: rows that stay; can_delete_extra off: a new row has no box either."""
    assert "data-formset-remove" not in draw(books(initial=[{"title": "Dune"}], can_delete=False))

    html = draw(books(initial=[{"title": "Dune"}], extra=1, can_delete_extra=False))
    stored, new = re.split(r"data-formset-row(?!s)", html.split("<template")[0])[1:]
    assert "data-formset-remove" in stored
    assert "data-formset-remove" not in new


def test_add_shows_while_fewer_rows_than_max_num_are_shown():
    assert re.search(r"data-formset-add\s*>", draw(books(initial=[{"title": "Dune"}], max_num=2)))
    assert re.search(r"data-formset-add\s+hidden", draw(books(initial=[{"title": "Dune"}], max_num=1)))


def test_max_num_zero_shows_every_stored_row_and_no_add():
    """Fixed rows, as Django admin's inline rows read max_num."""
    html = draw(books(initial=[{"title": "Dune"}, {"title": "Emma"}], max_num=0, can_delete=False))

    assert len(rows(html)) == 2
    assert "data-formset-add" not in html
    assert "<template" not in html


def test_remove_hides_when_the_rows_shown_reach_min_num():
    html = draw(books(initial=[{"title": "Dune"}], min_num=1))

    assert re.search(r"data-formset-remove\s+hidden", html)
    assert re.search(r"data-formset-remove\s*>", draw(books(initial=[{"title": "Dune"}, {"title": "Emma"}], min_num=1)))


def test_a_removed_row_is_drawn_hidden_with_its_box_ticked():
    formset = books(posted(("Dune", True), ("Emma", False)))
    formset.is_valid()

    html = draw(formset)
    first, second = rows(html)
    assert "hidden" in first and "hidden" not in second
    assert re.search(r'name="books-0-DELETE"[^>]*\bchecked', html)
    assert not re.search(r'name="books-1-DELETE"[^>]*\bchecked', html)


def test_a_refused_removal_comes_back_with_its_error_and_a_clear_box():
    formset = books(posted(("Dune", True), ("Emma", False)))
    assert formset.is_valid()

    refuse_removal(formset.forms[0], ValidationError("Dune is on loan; it can't be removed."))

    html = draw(formset)
    first, _ = rows(html)
    assert "hidden" not in first
    assert not re.search(r'name="books-0-DELETE"[^>]*\bchecked', html)
    assert "Dune is on loan; it can&#x27;t be removed." in html


def test_a_blank_removed_row_stays_hidden_while_another_row_is_refused():
    """Ticking DELETE makes a row changed, so Django validates it in full: a
    new row left blank and removed carries "This field is required." on its
    own errors. Only refuse_removal brings a removed row back."""
    formset = books(posted(("Dune", False), ("", True), initial=1))
    formset.is_valid()
    assert formset.forms[1].errors

    refuse_removal(formset.forms[0], ValidationError("Refused."))

    _, blank = rows(draw(formset))
    assert "hidden" in blank


def test_errors_of_the_formset_and_of_each_row_are_drawn():
    formset = books(posted(("Dune", False)), max_num=0, validate_max=True)
    formset.is_valid()
    formset.forms[0].add_error(None, "Row refused.")

    html = draw(formset)
    assert "Please submit at most 0 forms." in html
    assert re.search(r'<div class="phx-formset__errors">\s*<p>Row refused.</p>', html)


def test_a_page_value_that_is_no_formset_is_refused():
    """A misspelled name resolves to "" in a template and would draw nothing."""
    with pytest.raises(TypeError, match="needs a formset"):
        draw("")


def test_unknown_options_are_refused():
    with pytest.raises(TypeError, match="got row_titel"):
        draw(books(), ' row_template="testapp/book_row.html" row_title="Book" row_titel="Book"')


def test_the_row_template_is_required():
    with pytest.raises(TypeError, match="needs row_template"):
        draw(books(), ' row_title="Book"')


def test_the_row_title_is_required():
    """Without it each row's label would be a bare number."""
    with pytest.raises(TypeError, match="needs row_title"):
        draw(books(), ' row_template="testapp/book_row.html"')


def test_ordering_is_refused_until_rows_draw_it():
    """Rows don't draw Django's ORDER box, so every row would post no order:
    refused rather than lost."""
    with pytest.raises(TypeError, match="does not draw ordering"):
        draw(books(can_order=True))


def test_the_sheet_is_linked_and_the_script_ships():
    stylesheets = Path(__file__).parents[1] / "templates/phoxtail_core/stylesheets.html"
    assert "css/forms/formset.css" in stylesheets.read_text()
    script = Path(finders.find("phoxtail_core/js/fields.js")).read_text()
    assert "[data-formset-add]" in script
    assert "/__prefix__/g" in script


@pytest.mark.django_db
def test_an_inline_formset_draws_each_rows_keys_once():
    """A model row's id and its parent key are hidden fields core draws, once
    per row, and in the blank row under __prefix__."""
    folder = Folder.objects.create(name="Archive")
    tag = Tag.objects.create(name="Old")
    label = Label.objects.create(folder=folder, tag=tag)
    labels = inlineformset_factory(Folder, Label, fields=["tag"], extra=0)(instance=folder)

    html = draw(labels, ' row_template="testapp/label_row.html" row_title="Label"')

    assert html.count('name="labels-0-id"') == 1
    assert html.count('name="labels-0-folder"') == 1
    assert f'name="labels-0-id" value="{label.pk}"' in html
    assert 'name="labels-__prefix__-id"' in html
    assert 'name="labels-__prefix__-folder"' in html


class PickedBookForm(forms.Form):
    title = forms.CharField(label="Title")
    author = forms.CharField(required=False, widget=PickInput)


def test_a_search_fields_box_is_left_to_its_field():
    """Core draws a row's hidden fields; a search field's box (PickInput) is
    not one of them, or a second, stale copy of the pick would be posted."""
    formset = forms.formset_factory(PickedBookForm, extra=0)(initial=[{"title": "Dune", "author": "7"}], prefix="books")

    html = draw(formset)

    assert 'name="books-0-author"' not in html


def test_add_and_remove_are_translated():
    with translation.override("el"):
        html = draw(books(initial=[{"title": "Dune"}]))

    assert 'aria-label="Αφαίρεση:"' in html
    assert 'title="Αφαίρεση"' in html
    assert "<span>Προσθήκη</span>" in html
