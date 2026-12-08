"""A search field in a prefixed form (a formset's row) keeps its row's names."""

import json
import re

import pytest
from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory

from phoxtail.core.fields import SingleSelectSearchField, render_field
from phoxtail.core.views import SingleSelectSearchView

pytestmark = pytest.mark.django_db


class AuthorForm(forms.Form):
    """A row picks a co-author; ticking "staff" narrows the choices to staff."""

    staff = forms.BooleanField(required=False)
    coauthor = SingleSelectSearchField(queryset=get_user_model().objects.all(), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound and self["staff"].value():
            self.fields["coauthor"].queryset = get_user_model().objects.filter(is_staff=True)
        # What the form saw of the pick while it was being built.
        self.pick_at_init = self["coauthor"].value() if self.is_bound else None


AuthorFormSet = forms.formset_factory(AuthorForm, extra=0)


class CoauthorSearch(SingleSelectSearchView):
    form_class = AuthorForm
    field_name = "coauthor"

    def get_search_url(self):
        return "/search/"


class PrefixDroppingSearch(CoauthorSearch):
    def get_form(self, data):
        return self.form_class(data)


@pytest.fixture
def maria():
    return get_user_model().objects.create_user(username="maria", email="maria@example.com", is_staff=True)


@pytest.fixture
def nikos():
    return get_user_model().objects.create_user(username="nikos", email="nikos@example.com")


def _get(params, view=CoauthorSearch):
    request = RequestFactory().get("/search/", params)
    request.user = None
    request.htmx = True
    return view.as_view()(request)


def _vals(html, marker):
    """The hx-vals of the first element carrying ``marker``."""
    return json.loads(re.search(rf"{marker}[^>]*?hx-vals='([^']*)'", html, re.S).group(1))


def test_a_pick_in_a_form_without_a_prefix_is_unchanged(maria):
    html = _get({"coauthor_select": str(maria.pk)}).content.decode()

    assert f'<input type="hidden" name="coauthor" value="{maria.pk}" id="id_coauthor">' in html
    assert 'id="coauthor-input"' in html
    assert "form-prefix" not in html


def test_a_pick_in_a_row_keeps_the_rows_names(maria):
    html = _get({"form-prefix": "rows-2", "rows-2-coauthor_select": str(maria.pk)}).content.decode()

    assert f'<input type="hidden" name="rows-2-coauthor" value="{maria.pk}" id="id_rows-2-coauthor">' in html
    assert 'id="rows-2-coauthor-input"' in html
    assert 'aria-labelledby="id_rows-2-coauthor_label id_rows-2-coauthor_pick"' in html
    assert _vals(html, "trigger-clear") == {"rows-2-coauthor_clear": "1", "form-prefix": "rows-2"}


def test_the_redrawn_row_clears_and_picks_again(maria, nikos):
    picked = _get({"form-prefix": "rows-2", "rows-2-coauthor_select": str(maria.pk)}).content.decode()

    # The clear button of the redraw, with the hidden box it includes.
    cleared = _get({**_vals(picked, "trigger-clear"), "rows-2-coauthor": str(maria.pk)}).content.decode()
    assert 'name="rows-2-coauthor"' not in cleared
    assert 'id="rows-2-coauthor-input"' in cleared
    assert 'single-select-search__placeholder">---------<' in cleared

    # An item of the redrawn list.
    vals = _vals(cleared, "phx-single-select-search__item")
    assert vals["form-prefix"] == "rows-2"
    repicked = _get(vals).content.decode()
    assert f'name="rows-2-coauthor" value="{vals["rows-2-coauthor_select"]}"' in repicked


def test_typing_in_a_row_sends_the_rows_prefix(maria):
    html = _get({"form-prefix": "rows-2", "rows-2-coauthor_search": ""}).content.decode()

    assert _vals(html, "phx-single-select-search__item") == {
        "rows-2-coauthor_select": str(maria.pk),
        "form-prefix": "rows-2",
    }


def test_the_search_box_of_a_row_sends_its_prefix():
    form = AuthorFormSet(prefix="rows", initial=[{}, {}, {}]).forms[2]
    html = render_field("single_select_search", form["coauthor"], search_url="/search/")

    assert _vals(html, 'name="rows-2-coauthor_search"') == {"form-prefix": "rows-2"}


def test_a_row_reads_its_own_other_fields(maria, nikos):
    html = _get({"form-prefix": "rows-2", "rows-2-staff": "on", "rows-2-coauthor_search": ""}).content.decode()

    assert re.findall(r'"rows-2-coauthor_select": "([^"]+)"', html) == [str(maria.pk)]


class RecordingSearch(CoauthorSearch):
    """Keeps the form it built, to show what the form saw while being built."""

    def get_form(self, data):
        RecordingSearch.form = super().get_form(data)
        return RecordingSearch.form


@pytest.mark.parametrize("prefix", [None, "rows-2"])
def test_the_form_sees_the_pick_while_it_is_built(maria, prefix):
    name = f"{prefix}-coauthor" if prefix else "coauthor"
    params = {f"{name}_select": str(maria.pk)} | ({"form-prefix": prefix} if prefix else {})

    _get(params, view=RecordingSearch)

    assert RecordingSearch.form.pick_at_init == str(maria.pk)


def test_every_name_of_an_empty_form_carries_one_prefix_placeholder():
    html = render_field("single_select_search", AuthorFormSet(prefix="rows").empty_form["coauthor"], search_url="/s/")

    assert 'id="rows-__prefix__-coauthor-input"' in html
    assert _vals(html, 'name="rows-__prefix__-coauthor_search"') == {"form-prefix": "rows-__prefix__"}
    # One text swap of __prefix__ reaches every id, key and value.
    assert not re.search(r'["\'#](coauthor|id_coauthor)', html)


@pytest.mark.parametrize("prefix", ["rows-__prefix__", "__prefix__", "2rows", 'rows"', "rows 2", "rows.2"])
def test_a_prefix_that_is_not_one_is_refused(prefix):
    response = _get({"form-prefix": prefix})

    assert response.status_code == 400


def test_a_field_called_prefix_is_not_read_as_the_forms_prefix(maria):
    html = _get({"prefix": "rows", "coauthor_select": str(maria.pk)}).content.decode()

    assert 'name="coauthor"' in html


def test_a_view_whose_form_drops_the_prefix_says_so(maria):
    with pytest.raises(ImproperlyConfigured, match=r"pass prefix=self.get_prefix\(\)"):
        _get({"form-prefix": "rows-2", "rows-2-coauthor_select": str(maria.pk)}, view=PrefixDroppingSearch)
