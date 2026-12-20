"""Tabs: a set of named panels, one shown at a time, each tab counting what
needs attention. The same set splits a long form or a page of sections.

Declared like Django admin's fieldsets, counted from Django's own errors:

    tabs = Tabs(
        "author",
        [
            Tab("details", _("Details"), form["name"], form["bio"]),
            Tab("books", _("Books"), formset),
            Tab("contact", _("Contact"), form["email"], form["phone"]),
        ],
        field="_tab",
        data=request.POST,
    )

A tab holds a form's parts (whole forms, single fields, formsets) or none: a
page's section draws its own panel. Each tab counts its parts' fields that
have errors, Django's unit (as ``BaseFormSet.total_error_count()``): a form,
its fields with errors; a bound field, one if it has errors; a formset,
``formsets.error_count()``; no parts, none. A field sits on one tab only: a
form given whole claims all its fields, so it can't also give single fields
to another tab. Form-level errors (``non_field_errors``) and hidden fields'
errors belong to no tab: ``{% tabs %}`` shows them above the tab bar, as
Django draws them atop a form.

Which tab is open is carried by the request, in one of two places or both:

- *field*: a hidden input of that name, sent with the form it sits in
  (``_tab`` by convention, a name no form field takes, as Django admin's
  ``_save``); *data* is what the form sent. The tabs are buttons, since a
  link inside a form would leave it and lose what was typed.
- *param*: a parameter of the page's address (``?section=preferences``), so a
  reload or a shared link opens the same tab; *query* is the page's query
  (``htmx.page_query(request)``, which a redraw of the page reads from the
  address the browser shows). The tabs are links that keep the query's other
  parameters, so they work without JavaScript; js/tabs.js switches panels in
  place and writes the open tab into the address.

A set in a drawer takes a field or nothing, never a param: a drawer has no
address of its own, and its links would leave the page.

The open tab is the one the request names, the field's before the
address's; a name the set doesn't have is ignored. When parts have errors,
the named tab stays if it has errors, else the first with errors opens. Two
sets on one page take their own *key*, and their own *field* or *param*.

A form that holds tabs needs ``novalidate``, as Django admin's own forms
have: without it the browser stops a Save on a required field in a closed
panel, with a message nobody sees. Django's errors then show under each
field, translated, and count on its tab; ``required`` stays on the fields,
so a screen reader still announces them.
"""

from django.forms import BaseForm, BoundField
from django.forms.formsets import BaseFormSet
from django.forms.utils import ErrorList
from django.http import QueryDict
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from . import formsets


class Tab:
    """One tab: its name (unique in its Tabs), its label, its parts and an
    optional icon (a name for {% icon %})."""

    def __init__(self, name, label, *parts, icon=None):
        for part in parts:
            if not isinstance(part, BaseForm | BoundField | BaseFormSet):
                raise TypeError(f"A tab holds forms, bound fields or formsets, not {type(part).__name__}.")
        self.name = name
        self.label = label
        self.parts = parts
        self.icon = icon
        self._owner = None
        self.tab_id = self.panel_id = ""

    @property
    def selected(self) -> bool:
        """Whether it is the open tab of its Tabs."""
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
    def href(self):
        """Its link, when its Tabs carry the open tab in the address: the
        page's query with its own name in the param, the rest kept."""
        owner = self._owner
        if owner is None or not owner.param:
            return ""
        query = owner.query.copy()
        query[owner.param] = self.name
        return "?" + query.urlencode()

    @property
    def panel_attrs(self):
        """The attributes of its panel's element (an id, the ARIA role, hidden unless open)."""
        return format_html(
            'id="{}" role="tabpanel" aria-labelledby="{}" data-tabs-panel{}',
            self.panel_id,
            self.tab_id,
            "" if self.selected else mark_safe(" hidden"),
        )


class Tabs:
    """A set of tabs, with the one that opens; *key* scopes the ids (drawers
    stack, sets nest). *field* and *data*, *param* and *query* carry the open
    tab (module docstring)."""

    def __init__(self, key, tabs, *, field=None, data=None, param=None, query=None):
        self.key = key
        self.tabs = list(tabs)
        if not self.tabs:
            raise ValueError("Tabs need at least one tab.")
        names = [tab.name for tab in self.tabs]
        if len(set(names)) != len(names):
            raise ValueError("Each tab needs its own name.")
        if data is not None and not field:
            raise ValueError("Tabs read data only through a field.")
        if query is not None and not param:
            raise ValueError("Tabs read a query only through a param.")
        _refuse_shared_fields(self.tabs)
        for tab in self.tabs:
            if tab._owner is not None:
                raise ValueError(f"The tab {tab.name!r} already belongs to other tabs.")
        for tab in self.tabs:
            tab._owner = self
            tab.tab_id = f"{key}-tab-{tab.name}"
            tab.panel_id = f"{key}-panel-{tab.name}"
        self.field = field
        self.param = param
        self.query = query.copy() if query is not None else QueryDict(mutable=True)
        posted = (data or {}).get(field) if field else None
        addressed = self.query.get(param) if param else None
        self._requested = [name for name in (posted, addressed) if name in names]

    @property
    def selected(self):
        """The open tab's name: the requested tab if it has errors, else the
        first with errors, else the requested tab, else the first. Read from
        the errors as they are now, so errors added after the tabs were built
        (a refusal from the code that saves) open their tab too."""
        requested = self._requested[0] if self._requested else None
        with_errors = [tab.name for tab in self.tabs if tab.error_count]
        if with_errors:
            return requested if requested in with_errors else with_errors[0]
        return requested or self.tabs[0].name

    @property
    def links(self) -> bool:
        """Whether its tabs are links: it keeps the open tab in the address and
        sits in no form (a link inside a form would leave it)."""
        return bool(self.param) and not self.field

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
