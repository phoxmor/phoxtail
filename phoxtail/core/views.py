import re
from contextlib import contextmanager
from functools import wraps
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from django import forms
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.http import HttpResponse, HttpResponseBadRequest, QueryDict
from django.shortcuts import render
from django.urls import Resolver404, resolve, reverse
from django.utils.cache import patch_vary_headers
from django.utils.translation import get_language, get_language_from_path, override
from django.views import View
from wagtail.search.backends import get_search_backend

from phoxtail.core.permissions import PermissionMixin
from phoxtail.core.record_list import DRAWER_KEY, OPEN, REDRAW, RecordList


def require_htmx(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.htmx:
            return HttpResponseBadRequest("This endpoint only accepts HTMX requests")
        return view_func(request, *args, **kwargs)

    return wrapper


def _build_content_url(request):
    """
    Extract content_url from request params and merge extra params into it.

    Returns (content_url, error_response). On success error_response is None.
    """
    params = {key: request.GET.getlist(key) for key in request.GET.keys()}
    content_url_list = params.pop("content_url", [None])
    content_url = content_url_list[0] if content_url_list else None

    if not content_url:
        return None, HttpResponseBadRequest("Missing required parameter: content_url")

    if params:
        parsed = urlparse(content_url)
        existing_params = parse_qs(parsed.query)
        for key, values in params.items():
            existing_params[key] = values
        new_query = urlencode(existing_params, doseq=True)
        content_url = urlunparse(
            (
                parsed.scheme,
                parsed.netloc,
                parsed.path,
                parsed.params,
                new_query,
                parsed.fragment,
            )
        )

    return content_url, None


def _fetch_modal_content(request, content_url):
    """
    Resolve content_url, call the view server-side, and return its response.

    This eliminates the two-request pattern — the modal shell and its content
    are fetched in a single client request.
    """
    parsed = urlparse(content_url)

    try:
        match = resolve(parsed.path)
    except Resolver404:
        return HttpResponseBadRequest("Invalid content URL")

    # Temporarily set request.GET to the content URL's query params
    # so the content view reads the correct parameters.
    original_get = request.GET
    request.GET = QueryDict(parsed.query)

    try:
        response = match.func(request, *match.args, **match.kwargs)
    except PermissionDenied:
        response = HttpResponse(status=403)
    finally:
        request.GET = original_get

    return response


@contextmanager
def _language_of(content_url):
    """Read a modal in the language its content URL names.

    The modal endpoint carries no language prefix of its own, so the active
    language arrives from the cookie — a guess. When it disagrees with a
    prefixed content URL, ``resolve()`` cannot match the prefix and the modal
    fails; when it happens to agree, the modal renders in the guessed
    language rather than the page's. Taking the language from the URL
    settles both.

    A content URL with no prefix names no language, and the active one
    stands: ``override(None)`` would deactivate translation entirely.
    """
    language = get_language_from_path(urlparse(content_url).path) or get_language()
    with override(language):
        yield


def _render_modal(request, template_name):
    content_url, error = _build_content_url(request)
    if error:
        return error

    with _language_of(content_url):
        content_response = _fetch_modal_content(request, content_url)

        # What is not content is passed on as it is: a 204 (e.g. permission
        # denied with a showToast event), a redirect (to the login page, once
        # the session expired), an error.
        if content_response.status_code >= 300 or content_response.status_code == 204:
            return content_response

        # Render TemplateResponse if needed
        if hasattr(content_response, "render") and callable(content_response.render):
            content_response = content_response.render()

        context = {"content_html": content_response.content.decode()}
        return render(request, template_name, context)


@require_htmx
def get_core_modal_with_htmx(request):
    return _render_modal(request, "phoxtail_core/modal.html")


@require_htmx
def get_core_modal_level_1_with_htmx(request):
    return _render_modal(request, "phoxtail_core/modal_level_1.html")


def _search_within(queryset, query, limit):
    """The best matches for ``query`` among the rows of ``queryset``, best first.

    The search backend refuses to filter on a column the model has not
    declared an ``index.FilterField``, and a form narrows its choices on any
    column it likes. So the search sees only "these ids" (the model declares
    ``index.FilterField`` on its primary key), and the matches are read back through
    ``queryset``, which keeps its select_related and prefetch_related.
    """
    model = queryset.model
    allowed = model._default_manager.filter(pk__in=queryset.values("pk"))
    pks = [hit.pk for hit in get_search_backend().autocomplete(query, allowed)[:limit]]
    rows = queryset.in_bulk(pks)
    return [rows[pk] for pk in pks if pk in rows]


# The query key a search field sends its form's prefix under, and what a
# prefix may be: an id and a CSS selector are built from it.
FORM_PREFIX_KEY = "form-prefix"
FORM_PREFIX = re.compile(r"[A-Za-z_][\w-]*")


class SingleSelectSearchView(PermissionMixin, View):
    """
    Generic CBV for the single-select search widget endpoint.

    Handles search, select, and clear actions. Subclasses must set:
      - form_class: The form class to instantiate
      - field_name: Name of the SingleSelectSearchField on the form
      - search_url_name: URL name for reverse() (e.g. "studio:search_collection")

    Optional attributes:
      - item_template: Path to rich item display template
      - hx_include: CSS selector for extra fields to include in HTMX requests
      - oob_response_template: Template for selection-change responses with OOB updates

    Override hooks:
      - get_form(data): Build form from mutated QueryDict, passing
        prefix=self.get_prefix()
      - get_extra_context(form): Return dict of additional context for OOB template

    A field in a prefixed form (a formset's row, one of two forms on a page)
    sends its form's prefix as ``form-prefix``: a declared field's name is a
    Python name, with no hyphen, so no declared field of a form without a
    prefix sends that key. The view builds that
    one form, never the formset: what a formset would hand its forms
    (``form_kwargs``, an inline formset's parent) is get_form's to pass.
    """

    http_method_names = ["get"]

    form_class: type[forms.Form]
    field_name: str
    search_url_name: str
    item_template: str | None = None
    hx_include: str | None = None
    oob_response_template: str | None = None
    max_results = 20

    def get_form(self, data):
        return self.form_class(data, prefix=self.get_prefix())

    def get_prefix(self):
        """The prefix of the form the field is drawn in, as Django's FormMixin names it."""
        return self.request.GET.get(FORM_PREFIX_KEY) or None

    def get_extra_context(self, form):
        return {}

    def get_search_url(self):
        return reverse(self.search_url_name)

    def get(self, request, *args, **kwargs):
        prefix = self.get_prefix()
        # A row copied from a formset's empty form, with __prefix__ left in
        # place, would otherwise lose its picks unseen.
        if prefix is not None and (not FORM_PREFIX.fullmatch(prefix) or "__prefix__" in prefix):
            return HttpResponseBadRequest(f"{FORM_PREFIX_KEY} {prefix!r} is not a form prefix")
        # The form's own name for the field. The pick must be in the data
        # before the form is built (a form may read it in __init__), so the
        # name is joined here as Form.add_prefix joins it, and checked below.
        widget_id = f"{prefix}-{self.field_name}" if prefix else self.field_name

        # Read current value and handle select/clear mutations
        current_value = request.GET.get(widget_id, "")
        selection_changed = False

        select_pk = request.GET.get(f"{widget_id}_select")
        if select_pk:
            current_value = select_pk
            selection_changed = True

        clear_flag = request.GET.get(f"{widget_id}_clear")
        if clear_flag:
            current_value = ""
            selection_changed = True

        # Build form with updated value
        mutable_get = request.GET.copy()
        mutable_get[widget_id] = current_value
        form = self.get_form(mutable_get)
        if form.add_prefix(self.field_name) != widget_id:
            raise ImproperlyConfigured(
                f"{type(self).__name__}.get_form() built a form that names "
                f"{self.field_name!r} {form.add_prefix(self.field_name)!r}, not "
                f"{widget_id!r}: pass prefix=self.get_prefix() to the form"
            )

        # Derive selected item and available items from field
        search_value = request.GET.get(f"{widget_id}_search", "").strip()
        field = form[self.field_name]

        selected_item = field.selected_item
        available_items = field.available_items

        # Only apply search filter for search-only requests (not select/clear).
        # The search input lives inside #context-parent-fields, so its value
        # leaks into select/clear requests via hx-include — skip it there.
        if search_value and not selection_changed:
            available_items = _search_within(available_items, search_value, self.max_results)
        else:
            available_items = available_items[: self.max_results]

        # Base context for widget
        context = {
            "field": field,
            "selected_item": selected_item,
            "available_items": available_items,
            "search_url": self.get_search_url(),
            "search_value": search_value,
            "widget_id": widget_id,
            # A pick is not a save, so the line under the field shows no error.
            "supporting": "help" if field.help_text else "",
            "item_template": self.item_template,
            "hx_include": self.hx_include,
        }

        # Search-only: return just dropdown content (preserves input focus)
        if not selection_changed:
            return render(
                request,
                "phoxtail_core/forms/fields/single_select_search/results_content.html",
                context,
            )

        # Selection changed: return full widget + optional OOB updates
        context.update(self.get_extra_context(form))

        template = self.oob_response_template or "phoxtail_core/forms/fields/single_select_search/input.html"
        return render(request, template, context)


class RecordListView(PermissionMixin, View):
    """
    The one address of a list of records (phoxtail.core.record_list).

    A visit gets the page. A search, a filter, a page or a redraw (an htmx
    request) gets the answer: the results and the header's numbers, each put
    in its place. The same address gives the Filters drawer.

    Subclasses must set:
      - template_name: The page (extends phoxtail_core/record_list/admin_page.html)
      - results_template: The records (extends phoxtail_core/record_list/results.html)
      - filterset_class: The list's RecordListFilterSet
      - url_name: URL name for reverse(); the view's own URL arguments are passed on
      - get_queryset(): The records before any filter, in the list's order

    Subclasses must also say who may see it: permission_policy and
    required_permissions (PermissionMixin), or needs_permission = False for a
    list that checks no permission. One that says neither cannot be used.

    Optional attributes:
      - filters_template: The Filters drawer's fields; none for a list without filters
      - paginate_by: Records per page; None for all of them
      - changed_models: Models (or labels) whose changes redraw the list
      - hx_include: CSS selector of controls outside the list whose values every request sends too
      - list_id: The list's id on the page, for a page with two
      - response_template: The answer, for a view that adds a piece to it

    Override hooks:
      - get_filterset(): Build the filterset, for one that takes more
      - get_record_list(filterset, **options): Change what the RecordList is
        given, such as records that are not a queryset
      - get_context_data(**context): Add to what the templates see
    """

    http_method_names = ["get"]

    template_name: str
    results_template: str
    filterset_class: type
    url_name: str
    filters_template: str = ""
    response_template: str = "phoxtail_core/record_list/results_response.html"
    paginate_by: int | None = 12
    changed_models: tuple = ()
    hx_include: str = ""
    list_id: str = "record-list"
    needs_permission: bool = True

    @classmethod
    def as_view(cls, **initkwargs):
        # Refused as the URLs load, before anyone can visit an unguarded list.
        def option(name):
            return initkwargs.get(name, getattr(cls, name))

        if option("needs_permission") and not (option("permission_policy") and option("required_permissions")):
            raise ImproperlyConfigured(
                f"{cls.__name__} must set permission_policy and required_permissions, or needs_permission = False."
            )
        return super().as_view(**initkwargs)

    def get_queryset(self):
        raise NotImplementedError(f"{type(self).__name__} needs a get_queryset()")

    def get_filterset(self):
        return self.filterset_class(self.request.GET, queryset=self.get_queryset(), request=self.request)

    def get_url(self):
        # Never the request's own path: the Filters drawer is asked for
        # through the modal's address.
        return reverse(self.url_name, args=self.args, kwargs=self.kwargs)

    def get_record_list(self, filterset, **options):
        return RecordList(
            filterset,
            **{
                "url": self.get_url(),
                "id": self.list_id,
                "paginate_by": self.paginate_by,
                "results_template": self.results_template,
                "filters_template": self.filters_template,
                "changed_models": self.changed_models,
                "hx_include": self.hx_include,
                **options,
            },
        )

    def get_context_data(self, **context):
        return context

    def get(self, request, *args, **kwargs):
        htmx = getattr(request, "htmx", None)
        drawer = request.GET.get(DRAWER_KEY) if self.filters_template else None
        if htmx and drawer == OPEN:
            template = "phoxtail_core/record_list/filters_drawer.html"
        elif htmx and not htmx.boosted and not htmx.history_restore_request:
            template = self.response_template
        else:
            template = self.template_name

        context = self.get_context_data(
            record_list=self.get_record_list(self.get_filterset()), redraw_drawer=drawer == REDRAW
        )
        response = render(request, template, context)
        # One address, two answers, told apart by these headers: a cache must
        # not give one for the other.
        patch_vary_headers(response, ["HX-Request", "HX-Boosted", "HX-History-Restore-Request"])
        return response
