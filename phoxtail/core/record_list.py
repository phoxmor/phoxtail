"""A list of records on a page: which to show, how many there are, and what its requests carry.

The page's header is drawn once. A search, a filter, a page or a change to a
record asks the list's one address (phoxtail.core.views.RecordListView), and
the answer brings the results and the header's two numbers, not the search
box, which "Clear all" alone redraws: what is being typed stays. The newest
request replaces one on its way. The parts are drawn by the templates in
phoxtail_core/record_list/, each of which reads this object as
``record_list``.
"""

from functools import cached_property

from django.core.paginator import Paginator
from django.utils.html import format_html

from phoxtail.core.htmx import change_event

# The query key that asks for the Filters drawer (OPEN), or, sent by what
# changes in it, for its footer beside the results (REDRAW).
DRAWER_KEY = "filters-drawer"
OPEN = "open"
REDRAW = "redraw"


class RecordList:
    """
    filterset         a RecordListFilterSet
    url               the list's address
    id                its id on the page; its parts' ids begin with it, so two
                      lists can share a page
    records           the records, when they are not simply the filterset's: a
                      queryset or a list
    paginate_by       records per page; none for all of them
    results_template  draws the records (extends record_list/results.html)
    filters_template  the Filters drawer's fields; none for a list without filters
    changed_models    the models whose changes redraw the list
    hx_include        a CSS selector of controls outside the list whose values
                      every request sends too: say a currency menu in the header
                      of a list of orders, which every order's total follows

    Nothing is read from the database until it is asked for, so opening the
    Filters drawer counts the records and reads none.
    """

    def __init__(
        self,
        filterset,
        *,
        url,
        id="record-list",
        records=None,
        paginate_by=None,
        results_template="",
        filters_template="",
        changed_models=(),
        hx_include="",
    ):
        self.filterset = filterset
        self.url = url
        self.id = id
        self.paginate_by = paginate_by
        self.results_template = results_template
        self.filters_template = filters_template
        self.changed_models = changed_models
        self.hx_include = hx_include
        self._records = records

    # ── The records ──

    @cached_property
    def _all(self):
        return self.filterset.qs if self._records is None else self._records

    @cached_property
    def page(self):
        """The page on show; None for a list without pages. A page past the last is the last."""
        if not self.paginate_by:
            return None
        return Paginator(self._all, self.paginate_by).get_page(self.filterset.values.get("page"))

    @cached_property
    def records(self):
        """The records to draw: the page's, or all of them."""
        return self.page if self.page is not None else self._all

    # ── The two numbers ──

    @cached_property
    def results_count(self):
        if self.page is not None:
            return self.page.paginator.count
        return len(self._all) if isinstance(self._all, (list, tuple)) else self._all.count()

    @property
    def active_filters_count(self):
        return self.filterset.active_filters_count

    @property
    def is_narrowed(self):
        """Whether the search or a filter leaves records out: an empty list says which it is."""
        return self.filterset.is_narrowed

    # ── What its parts and requests are made of ──

    @property
    def has_search(self):
        return "search" in self.filterset.filters

    @property
    def filters_url(self):
        """Where the Filters drawer is asked for."""
        return f"{self.url}?{DRAWER_KEY}={OPEN}"

    @property
    def sync(self):
        """The hx-sync of whatever asks for the list: the newest request replaces one on its way."""
        return f"#{self.id}-results:replace"

    @property
    def indicator(self):
        """The hx-indicator of a search, a filter or a page: the records, whose cards wait for the answer.

        A redraw after a change to a record has none, as what is on show still holds.
        """
        return f"#{self.id}-records"

    @property
    def results_count_selector(self):
        """Where the search bar shows the number of results."""
        return f"#{self.id}-search .phx-search__count"

    @property
    def page_name(self):
        return self.filterset.form.add_prefix("page")

    @property
    def hidden_filters(self):
        """The filters as they were sent, as hidden boxes: the results carry them for the next request.

        Each carries what was sent, under the name it was sent with: a filter
        may take more than one (a range's two ends). They have no id: the
        drawer's own fields have it.
        """
        data, form = self.filterset.data, self.filterset.form
        others = {form.add_prefix("search"), form.add_prefix("page")}
        boxes = []
        for name in data:
            if name.startswith(f"{form.prefix}-") and name not in others:
                values = data.getlist(name) if hasattr(data, "getlist") else [data[name]]
                boxes += [format_html('<input type="hidden" name="{}" value="{}">', name, v) for v in values if v]
        return boxes

    @property
    def redraw_trigger(self):
        """The changes the list redraws itself on, as an hx-trigger."""
        return ", ".join(f"{change_event(model)} from:body" for model in self.changed_models)

    def _include(self, *parts):
        """The selector of these parts of the list, and of what the page adds."""
        shown = [part for part in parts if part != "search" or self.has_search]
        return ", ".join([*(f"#{self.id}-{part}" for part in shown), *filter(None, [self.hx_include])])

    @property
    def search_include(self):
        """A search keeps the filters and starts from the first page."""
        return self._include("filters")

    @property
    def page_include(self):
        """A page keeps the filters and the search; so does opening the drawer."""
        return self._include("filters", "search")

    @property
    def redraw_include(self):
        """A redraw keeps the page too."""
        return self._include("filters", "page", "search") if self.paginate_by else self.page_include

    @property
    def drawer_include(self):
        """A filter picked in the drawer goes with the drawer's others and the search."""
        return self._include("drawer-form", "search")
