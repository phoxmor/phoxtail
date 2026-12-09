"""Form tabs (phoxtail.core.tabs, {% form_tabs %}): error counts from Django's
forms and formsets, which tab opens, and the tab bar the tag draws."""

import re
from pathlib import Path

import pytest
from django import forms
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.forms import formset_factory
from django.template import Context, Template
from django.template.loader import render_to_string

from phoxtail.core.formsets import error_count, refuse_removal
from phoxtail.core.tabs import FormTabs, Tab


class AuthorForm(forms.Form):
    name = forms.CharField()
    email = forms.EmailField()

    def clean(self):
        if self.cleaned_data.get("name") == "nobody":
            raise forms.ValidationError("Not a name.")
        return self.cleaned_data


class BookForm(forms.Form):
    title = forms.CharField()
    pages = forms.IntegerField(required=False)


BookFormSet = formset_factory(BookForm, can_delete=True)


def books(*rows):
    data = {"form-TOTAL_FORMS": str(len(rows)), "form-INITIAL_FORMS": "0"}
    for index, (title, delete) in enumerate(rows):
        data[f"form-{index}-title"] = title
        data[f"form-{index}-pages"] = "many" if not title else "100"
        if delete:
            data[f"form-{index}-DELETE"] = "on"
    return data


def tabs(form, formset, **posted):
    return FormTabs("author", [Tab("details", "Details", form), Tab("books", "Books", formset)], data=posted)


def test_unbound_forms_open_the_first_tab_with_no_counts():
    result = tabs(AuthorForm(), BookFormSet())
    assert result.selected == "details"
    assert [tab.error_count for tab in result] == [0, 0]


def test_counts_are_fields_with_errors_and_the_first_tab_with_errors_opens():
    form = AuthorForm({"name": "", "email": "not-an-email"})
    formset = BookFormSet(books(("", False), ("Ok", False)))  # a row with no title and a word for pages
    result = tabs(form, formset, _tab="books")
    assert [tab.error_count for tab in result] == [2, 2]
    assert result.selected == "books"  # the posted tab has errors: it stays


def test_a_posted_tab_without_errors_gives_way_to_one_with_errors():
    form = AuthorForm({"name": "", "email": "a@example.com"})
    formset = BookFormSet(books(("Ok", False)))
    assert tabs(form, formset, _tab="books").selected == "details"


def test_rows_marked_for_deletion_are_not_counted():
    formset = BookFormSet(books(("", True), ("Ok", False)))
    result = tabs(AuthorForm({"name": "A", "email": "a@example.com"}), formset)
    assert result["books"].error_count == 0


def test_a_refused_removal_counts_and_opens_its_tab():
    """Django leaves a removed row out of total_error_count(); a removal the
    app refused is back on the page, so its error counts."""
    formset = BookFormSet(books(("Dune", True), ("Emma", False)))
    assert formset.is_valid()
    refuse_removal(formset.forms[0], ValidationError("Dune is on loan."))

    assert formset.total_error_count() == 0
    assert error_count(formset) == 1
    assert tabs(AuthorForm({"name": "A", "email": "a@example.com"}), formset).selected == "books"


def test_an_error_added_to_a_kept_row_after_validation_counts_once():
    formset = BookFormSet(books(("Dune", False)))
    assert formset.is_valid()
    formset.forms[0].add_error("title", "Taken.")
    assert error_count(formset) == 1


def test_errors_added_after_the_tabs_are_built_open_their_tab():
    """The code that saves may refuse after the tabs exist: the open tab
    follows the counts as they are when the page is drawn."""
    form = AuthorForm({"name": "A", "email": "a@example.com"})
    formset = BookFormSet(books(("Dune", False)))
    result = tabs(form, formset)
    assert form.is_valid() and formset.is_valid()
    assert result.selected == "details"

    formset.forms[0].add_error("title", "Taken.")

    assert result.selected == "books"
    assert result["books"].selected and not result["details"].selected
    assert "hidden" not in result["books"].panel_attrs


class StampedForm(AuthorForm):
    stamp = forms.CharField(widget=forms.HiddenInput)


def test_a_hidden_fields_error_shows_above_the_tabs_and_counts_on_none():
    """Nothing in a panel draws a hidden field's error: it shows above the
    tabs, in Django's words, like Django atop a form."""
    form = StampedForm({"name": "A", "email": "a@example.com", "stamp": ""})
    result = FormTabs("author", [Tab("details", "Details", form)])
    assert result["details"].error_count == 0
    assert [str(error) for error in result.top_errors] == ["(Hidden field stamp) This field is required."]

    single = FormTabs("author", [Tab("name", "Name", form["name"]), Tab("stamp", "Stamp", form["stamp"])])
    assert single["stamp"].error_count == 0
    assert len(single.top_errors) == 1


def test_form_level_errors_belong_to_no_tab():
    form = AuthorForm({"name": "nobody", "email": "a@example.com"})
    result = FormTabs("author", [Tab("name", "Name", form["name"]), Tab("email", "Email", form["email"])])
    assert [tab.error_count for tab in result] == [0, 0]
    assert list(result.top_errors) == ["Not a name."]


def test_a_bound_field_counts_one_and_an_unknown_posted_tab_is_ignored():
    form = AuthorForm({"name": "", "email": ""})
    result = FormTabs("author", [Tab("name", "Name", form["name"]), Tab("other", "Other")], data={"_tab": "nope"})
    assert result["name"].error_count == 1
    assert result.selected == "name"


@pytest.mark.parametrize(
    "parts",
    [
        lambda form, formset: ([form], [form["email"]]),
        lambda form, formset: ([form["email"]], [form]),
        lambda form, formset: ([form["email"]], [form["email"]]),
        lambda form, formset: ([form], [form]),
        lambda form, formset: ([formset], [formset]),
    ],
    ids=["form-then-field", "field-then-form", "field-twice", "form-twice", "formset-twice"],
)
def test_a_field_sits_on_one_tab_only(parts):
    """Else its errors count on two tabs, and the wrong one can open."""
    first, second = parts(AuthorForm({"name": "A", "email": ""}), BookFormSet())
    with pytest.raises(ValueError):
        FormTabs("author", [Tab("a", "A", *first), Tab("b", "B", *second)])


def test_fields_of_one_form_may_share_out_over_tabs():
    form = AuthorForm({"name": "", "email": ""})
    result = FormTabs("author", [Tab("a", "A", form["name"]), Tab("b", "B", form["email"])])
    assert [tab.error_count for tab in result] == [1, 1]


def test_a_tab_refuses_anything_but_forms_fields_and_formsets():
    with pytest.raises(TypeError):
        Tab("a", "A", "name")


def test_panel_attrs_hide_every_panel_but_the_open_one():
    result = tabs(AuthorForm(), BookFormSet())
    assert "hidden" not in result["details"].panel_attrs
    assert 'id="author-panel-books"' in result["books"].panel_attrs
    assert 'aria-labelledby="author-tab-books"' in result["books"].panel_attrs
    assert "hidden" in result["books"].panel_attrs


def test_a_tab_belongs_to_one_set_of_tabs():
    tab = Tab("a", "A")
    FormTabs("author", [tab])
    with pytest.raises(ValueError):
        FormTabs("book", [tab])


def test_form_tabs_need_a_tab():
    with pytest.raises(ValueError):
        FormTabs("author", [])


def test_tab_names_must_be_unique():
    with pytest.raises(ValueError):
        FormTabs("author", [Tab("a", "A"), Tab("a", "B")])


def draw(result):
    return Template("{% load phoxtail_core_tags %}{% form_tabs tabs %}").render(Context({"tabs": result}))


def test_the_tag_draws_aria_tabs_with_the_open_one_and_red_counts():
    form = AuthorForm({"name": "", "email": "a@example.com"})
    html = draw(tabs(form, BookFormSet(books(("Ok", False))), _tab="books"))

    assert 'role="tablist"' in html
    assert 'id="author-tabs"' in html  # the scroll row keeps its scroll by its id across a redraw
    assert '<input type="hidden" name="_tab" value="details" data-form-tabs-open>' in html
    details, books_tab = re.findall(r"<button.*?</button>", html, flags=re.S)
    assert 'aria-selected="true"' in details and 'tabindex="0"' in details
    assert 'aria-controls="author-panel-details"' in details
    assert '<span class="phx-badge phx-badge--destructive">1</span>' in details
    assert 'aria-selected="false"' in books_tab and 'tabindex="-1"' in books_tab
    assert "phx-badge" not in books_tab
    assert 'type="button"' in books_tab


def test_the_tag_shows_form_level_errors_above_the_bar():
    html = draw(tabs(AuthorForm({"name": "nobody", "email": "a@example.com"}), BookFormSet()))
    assert html.index("Not a name.") < html.index('role="tablist"')
    assert "phx-notice--destructive" in html


def test_the_tag_refuses_anything_but_form_tabs():
    with pytest.raises(TypeError):
        draw(None)


def test_every_page_with_core_loads_the_tabs():
    assert "phoxtail_core/js/form_tabs.js" in render_to_string("phoxtail_core/scripts.html")
    stylesheets = Path(__file__).parents[1] / "templates/phoxtail_core/stylesheets.html"
    assert "phoxtail_core/css/components/form_tabs.css" in stylesheets.read_text()
    assert finders.find("phoxtail_core/css/components/form_tabs.css")


def test_the_browser_never_validates_for_the_tabs():
    """The form needs novalidate: Django's errors show and count instead,
    so the script needs no invalid listener to open a closed panel."""
    script = Path(finders.find("phoxtail_core/js/form_tabs.js")).read_text()
    assert "'invalid'" not in re.sub(r"/\*.*?\*/|//[^\n]*", "", script, flags=re.S)
