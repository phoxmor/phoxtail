"""Tabs (phoxtail.core.tabs, {% tabs %}): error counts from Django's forms and
formsets, which tab opens, what carries it (a form's hidden field, the page's
address), and the tab bar the tag draws."""

import re
from pathlib import Path

import pytest
from django import forms
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.forms import formset_factory
from django.http import QueryDict
from django.template import Context, Template
from django.template.loader import render_to_string

from phoxtail.core.formsets import error_count, refuse_removal
from phoxtail.core.tabs import Tab, Tabs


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
    return Tabs("author", [Tab("details", "Details", form), Tab("books", "Books", formset)], field="_tab", data=posted)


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
    result = Tabs("author", [Tab("details", "Details", form)])
    assert result["details"].error_count == 0
    assert [str(error) for error in result.top_errors] == ["(Hidden field stamp) This field is required."]

    single = Tabs("author", [Tab("name", "Name", form["name"]), Tab("stamp", "Stamp", form["stamp"])])
    assert single["stamp"].error_count == 0
    assert len(single.top_errors) == 1


def test_form_level_errors_belong_to_no_tab():
    form = AuthorForm({"name": "nobody", "email": "a@example.com"})
    result = Tabs("author", [Tab("name", "Name", form["name"]), Tab("email", "Email", form["email"])])
    assert [tab.error_count for tab in result] == [0, 0]
    assert list(result.top_errors) == ["Not a name."]


def test_a_bound_field_counts_one_and_an_unknown_posted_tab_is_ignored():
    form = AuthorForm({"name": "", "email": ""})
    result = Tabs(
        "author", [Tab("name", "Name", form["name"]), Tab("other", "Other")], field="_tab", data={"_tab": "nope"}
    )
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
        Tabs("author", [Tab("a", "A", *first), Tab("b", "B", *second)])


def test_fields_of_one_form_may_share_out_over_tabs():
    form = AuthorForm({"name": "", "email": ""})
    result = Tabs("author", [Tab("a", "A", form["name"]), Tab("b", "B", form["email"])])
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
    Tabs("author", [tab])
    with pytest.raises(ValueError):
        Tabs("book", [tab])


def test_tabs_need_a_tab():
    with pytest.raises(ValueError):
        Tabs("author", [])


def test_tab_names_must_be_unique():
    with pytest.raises(ValueError):
        Tabs("author", [Tab("a", "A"), Tab("a", "B")])


def draw(result):
    return Template("{% load phoxtail_core_tags %}{% tabs tabs %}").render(Context({"tabs": result}))


def test_the_tag_draws_aria_tabs_with_the_open_one_and_red_counts():
    form = AuthorForm({"name": "", "email": "a@example.com"})
    html = draw(tabs(form, BookFormSet(books(("Ok", False))), _tab="books"))

    assert 'role="tablist"' in html
    assert 'id="author-tabs"' in html  # the scroll row keeps its scroll by its id across a redraw
    assert '<input type="hidden" name="_tab" value="details" data-tabs-open>' in html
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


def test_the_tag_refuses_anything_but_tabs():
    with pytest.raises(TypeError):
        draw(None)


def test_every_page_with_core_loads_the_tabs():
    assert "phoxtail_core/js/tabs.js" in render_to_string("phoxtail_core/scripts.html")
    stylesheets = Path(__file__).parents[1] / "templates/phoxtail_core/stylesheets.html"
    assert "phoxtail_core/css/components/tabs.css" in stylesheets.read_text()
    assert finders.find("phoxtail_core/css/components/tabs.css")


def test_the_browser_never_validates_for_the_tabs():
    """The form needs novalidate: Django's errors show and count instead,
    so the script needs no invalid listener to open a closed panel."""
    script = Path(finders.find("phoxtail_core/js/tabs.js")).read_text()
    assert "'invalid'" not in re.sub(r"/\*.*?\*/|//[^\n]*", "", script, flags=re.S)


def sections(query="", **options):
    """A page's sections: tabs with no form parts, the open one in the address."""
    return Tabs(
        "account",
        [Tab("profile", "Profile", icon="person"), Tab("preferences", "Preferences"), Tab("security", "Security")],
        param="section",
        query=QueryDict(query),
        **options,
    )


def test_sections_count_nothing_and_have_no_errors_above():
    result = sections()
    assert [tab.error_count for tab in result] == [0, 0, 0]
    assert not result.top_errors
    assert result.selected == "profile"


@pytest.mark.parametrize(
    ("query", "selected"), [("section=security", "security"), ("section=nope", "profile"), ("", "profile")]
)
def test_the_address_names_the_open_section_and_an_unknown_name_is_ignored(query, selected):
    assert sections(query).selected == selected


def test_each_link_keeps_the_rest_of_the_address():
    result = sections("q=a+b&section=security&tag=1&tag=2")
    assert result["preferences"].href == "?q=a+b&section=preferences&tag=1&tag=2"
    assert result["profile"].href.count("section=") == 1


def test_a_set_with_no_address_has_no_links():
    assert tabs(AuthorForm(), BookFormSet())["details"].href == ""


def test_the_forms_field_names_the_tab_before_the_address():
    """A refused save brings back the tab that was open, whatever the address says."""
    form = AuthorForm({"name": "A", "email": "a@example.com"})
    result = Tabs(
        "author",
        [Tab("details", "Details", form), Tab("contact", "Contact")],
        field="_tab",
        data={"_tab": "contact"},
        param="tab",
        query=QueryDict("tab=details"),
    )
    assert result.selected == "contact"


def test_an_edit_page_keeps_its_tab_in_the_address_and_errors_still_open_theirs():
    """The open tab in the address and the counts after a refused save, one set."""
    form = AuthorForm({"name": "", "email": "a@example.com"})
    result = Tabs(
        "author",
        [Tab("details", "Details", form), Tab("books", "Books", BookFormSet())],
        field="_tab",
        data={"_tab": "books"},
        param="tab",
        query=QueryDict("tab=books"),
    )
    assert result.selected == "details"
    html = draw(result)
    assert 'data-tabs-param="tab"' in html
    assert '<input type="hidden" name="_tab" value="details" data-tabs-open>' in html
    assert "<a " not in html  # a link inside the form would leave it


def test_two_sets_on_one_page_read_their_own_param():
    """A set nested in another's panel: own key, own param, one address."""
    query = "section=permissions&permissions=images"
    outer = sections(query)
    inner = Tabs(
        "permissions", [Tab("pages", "Pages"), Tab("images", "Images")], param="permissions", query=QueryDict(query)
    )
    assert inner.selected == "images" and outer.selected == "profile"
    assert inner["pages"].href == "?section=permissions&permissions=pages"
    assert inner["pages"].tab_id != outer["profile"].tab_id


def test_data_needs_a_field_and_a_query_needs_a_param():
    with pytest.raises(ValueError):
        Tabs("author", [Tab("a", "A")], data={"_tab": "a"})
    with pytest.raises(ValueError):
        Tabs("author", [Tab("a", "A")], query=QueryDict("tab=a"))


def test_the_tag_draws_links_that_keep_the_tab_in_the_address():
    html = draw(sections("section=preferences"))
    profile, preferences, security = re.findall(r"<a .*?</a>", html, flags=re.S)
    assert 'href="?section=profile"' in profile and "<svg" in profile
    assert 'aria-selected="true"' in preferences
    assert "tabindex" not in html  # without the script, each link is in the Tab order
    assert 'data-tabs-param="section"' in html
    assert "data-tabs-open" not in html and "<button" not in html
    assert "<svg" not in security


def test_a_set_that_carries_its_tab_nowhere_draws_buttons():
    html = draw(Tabs("author", [Tab("a", "A"), Tab("b", "B")]))
    assert html.count('<button type="button"') == 2
    assert "data-tabs-open" not in html and "data-tabs-param" not in html


def _script():
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", Path(finders.find("phoxtail_core/js/tabs.js")).read_text(), flags=re.S)


def test_the_script_writes_the_open_tab_into_the_address_without_a_new_entry():
    """Back leaves the page rather than stepping through its tabs."""
    script = _script()
    assert "replaceState" in script and "pushState" not in script
    assert "searchParams.set(param" in script  # the rest of the address kept


def test_the_script_acts_on_its_own_strip_only():
    """Panels sit outside the strip, so a nested set's tabs are never another set's."""
    script = _script()
    assert "closest('[data-tabs]')" in script
    assert "document.querySelectorAll" not in script


def test_the_script_gives_each_strip_of_links_one_stop():
    """Buttons come with their stops from the server; links get theirs from the script."""
    script = _script()
    assert "'htmx:load'" in script  # the page's load and every swap
    assert "htmx." not in script  # htmx loads deferred: no global when this runs
    assert "tab.tabIndex = tab.getAttribute('aria-selected') === 'true' ? 0 : -1" in script


def test_a_link_opened_in_a_new_tab_carries_the_address_as_it_is_now():
    """Another set may have opened a tab in place since the links were drawn."""
    script = _script()
    assert "'auxclick'" in script and "'contextmenu'" in script
    assert "tab.href = address(tab, param).href" in script


def test_side_tabs_stand_as_a_column_only_where_their_frame_is_wide():
    """One markup: the frame's own width (not the screen's) turns the strip
    into a column beside the panels; narrower, it stays the row of tabs."""
    css = Path(finders.find("phoxtail_core/css/components/tabs.css")).read_text()
    side = css[css.index("── Side tabs ──") :]
    assert ".phx-side-tabs {\n    container: phx-side-tabs / inline-size;" in side
    wide = side[side.index("@container phx-side-tabs (min-width: 48rem)") :]
    assert "grid-template-columns: 16rem minmax(0, 1fr);" in wide
    assert "flex-direction: column;" in wide[wide.index(".phx-side-tabs__menu > .phx-tabs > .phx-tabs__list") :]
    assert "@media" not in side


def test_only_the_menus_own_strip_turns_into_a_column():
    """A set of tabs inside a panel stays a row with its bar."""
    css = Path(finders.find("phoxtail_core/css/components/tabs.css")).read_text()
    wide = re.sub(r"/\*.*?\*/", "", css[css.index("@container phx-side-tabs") :], flags=re.S)
    selectors = re.findall(r"^\s*([^{}@/*][^{}]*?)\s*\{", wide, flags=re.M)
    tab_rules = [s for s in selectors if ".phx-tabs" in s]
    assert tab_rules
    for rule in tab_rules:
        for selector in rule.split(","):
            assert selector.strip().startswith(".phx-side-tabs__menu > .phx-tabs"), selector
