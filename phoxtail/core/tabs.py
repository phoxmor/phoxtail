"""Form tabs: one form's parts (whole forms, single fields, formsets) grouped
under tabs, one panel shown at a time, each tab counting what needs attention.

Declared like Django admin's fieldsets, counted from Django's own errors:

    tabs = FormTabs(
        "author",
        [
            Tab("details", _("Details"), form["name"], form["bio"]),
            Tab("books", _("Books"), formset),
            Tab("contact", _("Contact"), form["email"], form["phone"]),
        ],
        data=request.POST,
    )

Each tab counts its parts' fields that have errors, Django's unit (as
``BaseFormSet.total_error_count()``): a form, its fields with errors; a bound
field, one if it has errors; a formset, ``formsets.error_count()``. A field
sits on one tab only: a form given whole claims all its fields, so it can't
also give single fields to another tab. Form-level errors
(``non_field_errors``) and hidden fields' errors belong to no tab:
``{% form_tabs %}`` shows them above the tab bar, as Django draws them atop a
form.

The open tab travels with the form in a hidden ``_tab`` input (a name no form
field takes, as Django admin's ``_save``). After a refused save the open tab
stays if it has errors, else the first tab with errors opens.

The form that holds the tabs needs ``novalidate``, as Django admin's own forms
have: without it the browser stops a Save on a required field in a closed
panel, with a message nobody sees. Django's errors then show under each
field, translated, and count on its tab; ``required`` stays on the fields,
so a screen reader still announces them.
"""

from django.forms import BaseForm, BoundField
from django.forms.formsets import BaseFormSet
from django.forms.utils import ErrorList
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from . import formsets

TAB_FIELD = "_tab"


class Tab:
    """One tab: its name (unique in its FormTabs), its label and its parts."""

    def __init__(self, name, label, *parts):
        for part in parts:
            if not isinstance(part, BaseForm | BoundField | BaseFormSet):
                raise TypeError(f"A tab holds forms, bound fields or formsets, not {type(part).__name__}.")
        self.name = name
        self.label = label
        self.parts = parts
        self._owner = None
        self.tab_id = self.panel_id = ""

    @property
    def selected(self) -> bool:
        """Whether it is the open tab of its FormTabs."""
        return self._owner is not None and self._owner.selected == self.name

    @property
    def error_count(self) -> int:
        """How many of its fields need attention. A hidden field's error shows
        with the form's own errors, above the tabs, so it counts on no tab."""
        count = 0
        for part in self.parts:
            if isinstance(part, BaseFormSet):
                count += formsets.error_count(part)
            elif isinstance(part, BoundField):
                count += 1 if part.errors and not part.is_hidden else 0
            else:
                count += sum(1 for name in part.errors if name in part.fields and not part[name].is_hidden)
        return count

    @property
    def panel_attrs(self):
        """The attributes of its panel's element (an id, the ARIA role, hidden unless open)."""
        return format_html(
            'id="{}" role="tabpanel" aria-labelledby="{}" data-form-tabs-panel{}',
            self.panel_id,
            self.tab_id,
            "" if self.selected else mark_safe(" hidden"),
        )


class FormTabs:
    """A form's tabs, with the one that opens; *key* scopes the ids (drawers stack)."""

    field_name = TAB_FIELD

    def __init__(self, key, tabs, data=None):
        self.key = key
        self.tabs = list(tabs)
        if not self.tabs:
            raise ValueError("Form tabs need at least one tab.")
        names = [tab.name for tab in self.tabs]
        if len(set(names)) != len(names):
            raise ValueError("Each tab needs its own name.")
        _refuse_shared_fields(self.tabs)
        for tab in self.tabs:
            if tab._owner is not None:
                raise ValueError(f"The tab {tab.name!r} already belongs to other form tabs.")
        for tab in self.tabs:
            tab._owner = self
            tab.tab_id = f"{key}-tab-{tab.name}"
            tab.panel_id = f"{key}-panel-{tab.name}"
        self._posted = (data or {}).get(TAB_FIELD)

    @property
    def selected(self):
        """The open tab's name: the posted tab if it has errors, else the first
        with errors, else the posted tab, else the first. Read from the errors
        as they are now, so errors added after the tabs were built (a refusal
        from the code that saves) open their tab too."""
        names = [tab.name for tab in self.tabs]
        with_errors = [tab.name for tab in self.tabs if tab.error_count]
        if with_errors:
            return self._posted if self._posted in with_errors else with_errors[0]
        return self._posted if self._posted in names else names[0]

    def __iter__(self):
        return iter(self.tabs)

    def __getitem__(self, name):
        for tab in self.tabs:
            if tab.name == name:
                return tab
        raise KeyError(name)

    @property
    def top_errors(self):
        """The errors shown above the tabs, each form's once: its form-level
        errors and its hidden fields' errors, as Django draws them atop a form
        (``BaseForm.get_context()["errors"]``)."""
        errors, seen = ErrorList(), set()
        for tab in self.tabs:
            for part in tab.parts:
                form = part.form if isinstance(part, BoundField) else part
                if isinstance(form, BaseForm) and id(form) not in seen:
                    seen.add(id(form))
                    errors.extend(form.get_context()["errors"])
        return errors


def _refuse_shared_fields(tabs):
    """Raise if a field or formset sits in more than one place: its errors
    would count twice, and the wrong tab could open."""
    whole, single, formsets = set(), {}, set()
    for tab in tabs:
        for part in tab.parts:
            if isinstance(part, BaseFormSet):
                if id(part) in formsets:
                    raise ValueError("A formset sits on one tab only.")
                formsets.add(id(part))
            elif isinstance(part, BoundField):
                names = single.setdefault(id(part.form), set())
                if id(part.form) in whole or part.name in names:
                    raise ValueError(f"The field {part.name!r} sits on one tab only.")
                names.add(part.name)
            else:
                if id(part) in whole or id(part) in single:
                    raise ValueError("A form given whole sits on one tab only, with none of its fields elsewhere.")
                whole.add(id(part))
