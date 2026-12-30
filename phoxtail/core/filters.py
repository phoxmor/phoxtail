"""What the filters of a list of records share.

A list's FilterSet extends RecordListFilterSet and declares only its own filters.
"""

import django_filters
from django import forms
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from wagtail.search.backends import get_search_backend

# The query key "Clear all" sends beside what the drawer holds.
CLEAR_KEY = "clear-filters"


def has_value(value):
    """Whether a filter's value filters anything: False ("No") does, an empty choice does not."""
    if value is None or value == "":
        return False
    return bool(value) if isinstance(value, (list, tuple, QuerySet)) else True


class RecordListFilterSet(django_filters.FilterSet):
    """
    A list's search, its page and its filters, read from one query.

    Every name carries the prefix "filter" ("filter-status"), so a list's
    fields are unlikely to share a name or an id with another form's on the
    page, such as the one that edits a record in a drawer. Two lists on one
    page need a prefix each.

    The search is Wagtail's, over the model's search_fields; a list that is not
    searched sets ``search = None``. It keeps the order of the records it is
    given, as every filter does: the list's order is its queryset's.

    "Clear all" empties the filters, the search and the page.
    """

    # Back loads the list afresh, unsearched: with autocomplete off the browser
    # does not put the old text back in the box above it.
    search = django_filters.CharFilter(
        method="filter_search", label=_("Search"), widget=forms.TextInput(attrs={"autocomplete": "off"})
    )
    page = django_filters.NumberFilter(method="filter_page", label=_("Page"))

    def __init__(self, data=None, queryset=None, *, request=None, prefix="filter"):
        data = data if data is not None else {}
        self.cleared = CLEAR_KEY in data
        super().__init__(data, queryset, request=request, prefix=prefix)
        if self.cleared:
            self.data = data.copy()
            for key in data:
                if key.startswith(f"{prefix}-"):
                    del self.data[key]

    @property
    def filter_names(self):
        """The filters themselves: neither the search nor the page."""
        return [name for name in self.filters if name not in ("search", "page")]

    @property
    def values(self):
        """What was asked, as the form reads it; a value it refuses is left out."""
        self.form.is_valid()
        return self.form.cleaned_data

    @property
    def active_filters_count(self):
        """How many filters are set."""
        return sum(has_value(self.values.get(name)) for name in self.filter_names)

    @property
    def is_narrowed(self):
        """Whether the search or a filter leaves records out."""
        return bool(self.values.get("search") or self.active_filters_count)

    def filter_search(self, queryset, name, value):
        # The search runs over the whole model, and the records keep only its
        # matches: a search within them would need every column they were
        # filtered on declared an index.FilterField.
        everything = queryset.model._default_manager.all()
        matches = get_search_backend().autocomplete(value, everything).get_queryset()
        return queryset.filter(pk__in=matches.order_by().values("pk"))

    def filter_page(self, queryset, name, value):
        """Filters nothing: the list turns to the page (RecordList)."""
        return queryset
