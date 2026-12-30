"""A list of records: its filters, its numbers, and the pieces its one address answers with."""

import re
from html import unescape
from urllib.parse import parse_qsl

import django_filters
import pytest
from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Q
from django.http import QueryDict
from django.template import engines
from django.test import override_settings
from django.urls import include, path
from wagtail.models import Site

from phoxtail.core.fields import BooleanFilterSelect
from phoxtail.core.filters import RecordListFilterSet
from phoxtail.core.record_list import RecordList
from phoxtail.core.tests.conftest import grant_permissions
from phoxtail.core.views import RecordListView, get_core_modal_with_htmx

User = get_user_model()
RESULTS = "phoxtail_core/record_list/results.html"


class PeopleFilterSet(RecordListFilterSet):
    is_active = django_filters.BooleanFilter(widget=BooleanFilterSelect)
    is_staff = django_filters.BooleanFilter(widget=BooleanFilterSelect)
    groups = django_filters.ModelMultipleChoiceFilter(queryset=User.groups.field.related_model.objects.all())


class PeopleView(RecordListView):
    template_name = RESULTS
    results_template = RESULTS
    filters_template = "phoxtail_core/empty_record_list.html"  # stands in for the fields
    filterset_class = PeopleFilterSet
    url_name = "people"
    paginate_by = 2
    changed_models = ("AUTH_USER_MODEL",)
    needs_permission = False

    def get_queryset(self):
        return User.objects.order_by("username")


urlpatterns = [
    path("phoxtail_core/", include("phoxtail.core.urls")),
    path("people/", PeopleView.as_view(), name="people"),
]


@pytest.fixture(autouse=True)
def urls():
    with override_settings(ROOT_URLCONF=__name__):
        yield


@pytest.fixture
def people(db):
    return [
        User.objects.create_user(username=name, email=f"{name}@example.com", password="x", is_active=name != "carol")
        for name in ("alice", "bob", "carol", "dave", "erin")
    ]


def filterset(data=None, **kwargs):
    return PeopleFilterSet(data or {}, queryset=User.objects.order_by("username"), **kwargs)


def record_list(data=None, **options):
    return RecordList(filterset(data), **{"url": "/people/", "results_template": RESULTS, **options})


def names(records):
    return [person.username for person in records]


def ask(rf, view=PeopleView, htmx=True, headers=None, **data):
    headers = {**({"HX-Request": "true"} if htmx else {}), **(headers or {})}
    return view.as_view()(rf.get("/people/", data, headers=headers))


def html(response):
    return response.content.decode()


# ── Filters ──


class TestFilterSet:
    def test_the_search_keeps_the_order_and_needs_no_filter_field(self, people):
        """is_staff and email are no index.FilterField of the user: a search within them would be refused."""
        narrowed = User.objects.filter(Q(is_staff=False) & ~Q(email="")).order_by("-username")
        found = PeopleFilterSet({"filter-search": "example"}, queryset=narrowed).qs

        assert names(found) == ["erin", "dave", "carol", "bob", "alice"]

    def test_the_search_and_a_filter_narrow_together(self, people):
        assert names(filterset({"filter-search": "carol", "filter-is_active": "true"}).qs) == []
        assert names(filterset({"filter-search": "carol", "filter-is_active": "false"}).qs) == ["carol"]

    @pytest.mark.parametrize(
        ("data", "count"),
        [
            ({}, 0),
            ({"filter-search": "a", "filter-page": "2"}, 0),
            ({"filter-is_active": "unknown"}, 0),
            ({"filter-is_active": "false"}, 1),  # "No" is a choice, not an empty one
            ({"filter-is_active": "true", "filter-is_staff": "true"}, 2),
            ({"filter-groups": []}, 0),
        ],
    )
    def test_what_counts_as_an_active_filter(self, db, data, count):
        assert filterset(data).active_filters_count == count

    def test_clear_all_empties_the_list_and_nothing_else(self, db, rf):
        query = "clear-filters=1&filter-search=a&filter-page=2&filter-is_active=true&filter-is_staff=true&mode=x"
        data = rf.get(f"/?{query}").GET
        cleared = filterset(data)

        assert cleared.cleared
        assert dict(cleared.data.items()) == {"clear-filters": "1", "mode": "x"}
        assert data["filter-search"] == "a"  # the request's own is untouched

    def test_a_list_can_do_without_a_search(self, db):
        class Quiet(RecordListFilterSet):
            search = None

        quiet = Quiet({"filter-search": "a"}, queryset=User.objects.all())
        assert list(quiet.filters) == ["page"]
        assert not RecordList(quiet, url="/").has_search


# ── The list ──


class TestRecordList:
    def test_it_shows_a_page_and_counts_them_all(self, people):
        shown = record_list({"filter-page": "2"}, paginate_by=2)

        assert names(shown.records) == ["carol", "dave"]
        assert shown.results_count == 5

    @pytest.mark.parametrize(("asked", "number"), [("99", 3), ("x", 1), ("", 1), ("-1", 3)])
    def test_a_page_that_is_not_there_is_the_nearest(self, people, asked, number):
        assert record_list({"filter-page": asked}, paginate_by=2).page.number == number

    def test_without_pages_it_shows_them_all(self, people):
        shown = record_list()

        assert shown.page is None
        assert len(shown.records) == shown.results_count == 5

    def test_records_may_be_a_list(self, db):
        shown = record_list(records=["a", "b", "c"], paginate_by=2)

        assert list(shown.records) == ["a", "b"]
        assert shown.results_count == 3
        assert record_list(records=["a"]).results_count == 1

    def test_counting_reads_no_record(self, people, django_assert_num_queries):
        with django_assert_num_queries(1):
            assert record_list(paginate_by=2).results_count == 5

    def test_the_next_request_carries_the_filters_without_ids(self, db):
        data = {"filter-is_active": "false", "filter-is_staff": "", "filter-search": "a", "filter-page": "2"}
        (box,) = record_list(data).hidden_filters

        assert 'name="filter-is_active"' in box
        assert "id=" not in box
        # Read back, the box says the same thing.
        value = re.search(r'value="(.*?)"', box).group(1)
        assert filterset({"filter-is_active": value}).values["is_active"] is False

    @pytest.mark.parametrize(
        "query",
        [
            "filter-joined_after=2024-01-01&filter-joined_before=2025-01-01",
            "filter-pk_min=3",
            "filter-names=alice,bob",
            "filter-order=username",
            "filter-word=%3Cb%3E%22%26",
            "filter-groups=1&filter-groups=2",
        ],
    )
    def test_the_next_request_says_the_same_whatever_the_filter(self, db, query):
        """A range, a comma list and an order are sent as more, or other, than one plain value."""

        class NamesFilter(django_filters.BaseInFilter, django_filters.CharFilter):
            pass

        class Rich(PeopleFilterSet):
            joined = django_filters.DateFromToRangeFilter(field_name="date_joined")
            pk = django_filters.RangeFilter()
            names = NamesFilter(field_name="username")
            order = django_filters.OrderingFilter(fields=["username"])
            word = django_filters.CharFilter(field_name="username")

        shown = RecordList(
            Rich(QueryDict(f"{query}&filter-search=a&filter-page=2"), queryset=User.objects.all()), url="/"
        )
        carried = [re.search(r'name="(.*?)" value="(.*?)"', box).groups() for box in shown.hidden_filters]

        assert [(name, unescape(value)) for name, value in carried] == parse_qsl(query)

    def test_what_each_request_includes(self, db):
        shown = record_list(id="x", paginate_by=2, hx_include="#mode")

        assert shown.search_include == "#x-filters, #mode"
        assert shown.page_include == "#x-filters, #x-search, #mode"
        assert shown.redraw_include == "#x-filters, #x-page, #x-search, #mode"
        assert shown.drawer_include == "#x-drawer-form, #x-search, #mode"
        assert record_list(id="x").redraw_include == "#x-filters, #x-search"

    def test_it_redraws_on_a_change_to_any_of_its_models(self, db):
        shown = record_list(changed_models=("AUTH_USER_MODEL", Site))

        assert shown.redraw_trigger == "phoxtail_users.user:changed from:body, wagtailcore.site:changed from:body"


# ── The one address ──

COUNT = 'class="phx-search__count" hx-swap-oob="outerHTML:#record-list-search .phx-search__count"'
BADGE = 'hx-swap-oob="innerHTML:#record-list-filters-count">'
SEARCH_BOX = 'type="text" name="filter-search"'


class TestAnswer:
    def test_a_visit_gets_the_page_and_htmx_the_answer(self, people, rf):
        assert "hx-swap-oob" not in html(ask(rf, htmx=False))
        assert 'hx-swap-oob="innerHTML:#record-list-results"' in html(ask(rf))

    @pytest.mark.parametrize("header", ["HX-Boosted", "HX-History-Restore-Request"])
    def test_a_whole_page_asked_through_htmx_gets_the_page(self, people, rf, header):
        assert "hx-swap-oob" not in html(ask(rf, headers={header: "true"}))

    def test_a_cache_keeps_the_two_apart(self, people, rf):
        vary = ask(rf)["Vary"]

        assert all(name in vary for name in ("HX-Request", "HX-Boosted", "HX-History-Restore-Request"))

    def test_it_brings_the_two_numbers_and_not_the_search_box(self, people, rf):
        answer = html(ask(rf, **{"filter-search": "example", "filter-is_active": "true"}))

        assert f"{COUNT}>4 results</span>" in answer
        assert f"{BADGE}1</span>" in answer
        assert SEARCH_BOX not in answer
        assert "drawer" not in answer

    def test_with_no_filter_the_badge_comes_empty(self, people, rf):
        assert f"{BADGE}</span>" in html(ask(rf))

    def test_only_clear_all_empties_the_search_box(self, people, rf):
        answer = html(ask(rf, **{"clear-filters": "1", "filters-drawer": "redraw", "filter-search": "alice"}))

        assert answer.count(SEARCH_BOX) == 1
        assert 'hx-swap-oob="innerHTML:#record-list-drawer-form"' in answer
        assert "alice@" not in answer and 'value="alice"' not in answer
        assert ">5 results</span>" in answer

    def test_a_change_in_the_drawer_redraws_its_footer_and_leaves_its_fields(self, people, rf):
        """A new field would take what is being typed in the old one."""
        answer = html(ask(rf, **{"filters-drawer": "redraw", "filter-is_active": "true"}))

        assert 'hx-swap-oob="innerHTML:#record-list-drawer-footer"' in answer
        assert "innerHTML:#record-list-drawer-form" not in answer
        assert "Show 4 results" in answer and "Clear all" in answer

    def test_no_piece_is_sent_that_the_page_has_no_place_for(self, people, rf):
        """htmx reports an error for each."""

        class Quiet(RecordListFilterSet):
            search = None

        class QuietView(PeopleView):
            filterset_class = Quiet
            filters_template = ""

        answer = html(ask(rf, QuietView, **{"filters-drawer": "redraw"}))
        assert answer.count("hx-swap-oob") == 1

    def test_the_page_on_show_is_the_one_carried(self, people, rf):
        """The last record of page 9 is gone: the list shows page 3 and says so."""
        answer = html(ask(rf, **{"filter-page": "9"}))

        assert 'id="record-list-page" name="filter-page" value="3"' in answer

    def test_someone_without_the_permission_gets_neither(self, people, rf, policy, user):
        class Guarded(PeopleView):
            needs_permission = True
            permission_policy = policy
            required_permissions = ["access_test_management"]

        def answer(person):
            request = rf.get("/people/", headers={"HX-Request": "true"})
            request.user = person
            return Guarded.as_view()(request)

        assert answer(user).status_code == 204
        assert answer(grant_permissions(user, "access_test_management")).status_code == 200

    @pytest.mark.parametrize("said", [{}, {"permission_policy": True}, {"required_permissions": ["access_people"]}])
    def test_a_list_that_does_not_say_who_may_see_it_cannot_be_used(self, said):
        """Half of it guards nothing, as none of it does."""
        unguarded = type("UnguardedView", (PeopleView,), {"needs_permission": True, **said})

        with pytest.raises(ImproperlyConfigured, match="UnguardedView must set permission_policy"):
            unguarded.as_view()

    def test_a_list_needs_a_permission_until_it_says_otherwise(self):
        assert RecordListView.needs_permission is True


class TestDrawer:
    def test_the_modal_opens_it_with_the_lists_address(self, people, rf):
        """Asked for through the modal's address, it still sends to the list's."""
        request = rf.get(
            "/modal/",
            {"content_url": "/people/?filters-drawer=open", "filter-is_active": "false"},
            headers={"HX-Request": "true"},
        )
        drawer = html(get_core_modal_with_htmx(request))

        assert 'id="record-list-drawer-form"' in drawer
        assert drawer.count('hx-get="/people/"') == 2  # the form and Clear all
        assert "Show 1 result<" in re.sub(r"\s+<", "<", drawer)

    @pytest.mark.parametrize(
        ("options", "says", "style"),
        [
            ({"records": []}, "No results", "secondary"),
            ({"records": ["a"]}, "Show 1 result", "primary"),
        ],
    )
    def test_the_footer_says_what_waits_behind_it(self, db, options, says, style):
        footer = render("filters_drawer_footer.html", record_list(**options))

        assert says in footer
        assert f"phx-button--{style}" in footer
        assert "Clear all" not in footer


def render(name, shown):
    return engines["django"].get_template(f"phoxtail_core/record_list/{name}").render({"record_list": shown})


class TestParts:
    def test_a_search_a_filter_and_a_page_make_the_records_wait(self, people):
        shown = record_list(
            {"filter-is_active": "true"},
            id="x",
            paginate_by=2,
            filters_template="phoxtail_core/empty_record_list.html",
        )
        waits = 'hx-indicator="#x-records"'

        assert waits in render("search_bar.html", shown)
        assert render("filters_drawer.html", shown).count(waits) == 2
        results = render("results.html", shown)
        assert results.count(waits) == results.count("<button") > 0

    def test_what_waits_and_the_number_are_where_the_requests_look_for_them(self, people):
        """A renamed id or class would stop either in silence."""
        shown = record_list(id="x")

        assert shown.indicator == "#x-records"
        assert '<div id="x-records" class="phx-record-list">' in render("results.html", shown)
        assert shown.results_count_selector == "#x-search .phx-search__count"
        assert re.search(
            r'<form id="x-search".*<span class="phx-search__count">', render("search_bar.html", shown), re.S
        )

    def test_the_browser_does_not_refill_the_search_box(self, people):
        assert 'autocomplete="off"' in render("search_bar.html", record_list())

    def test_a_half_typed_value_does_not_hold_back_the_other_filters(self, people):
        drawer = render("filters_drawer.html", record_list(filters_template="phoxtail_core/empty_record_list.html"))

        assert re.search(r"<form[^>]*\snovalidate\s", drawer)

    def test_a_redraw_after_a_change_and_a_cards_own_request_do_not(self, people):
        """Neither carries an indicator, nor sits in anything that hands it one."""
        shown = record_list(id="x", changed_models=("AUTH_USER_MODEL",))

        assert "hx-indicator" not in render("results_container.html", shown)

    def test_whatever_asks_for_the_list_syncs_on_its_results(self, people):
        shown = record_list(
            {"filter-is_active": "true"},
            id="x",
            paginate_by=2,
            changed_models=("AUTH_USER_MODEL",),
            filters_template="phoxtail_core/empty_record_list.html",
        )
        sync = 'hx-sync="#x-results:replace"'

        assert sync in render("search_bar.html", shown)
        assert render("filters_drawer.html", shown).count(sync) == 2
        container = render("results_container.html", shown)
        assert 'hx-sync="this:replace"' in container
        paginator = container[container.index("phx-paginator") :]
        assert paginator.count("<button") == paginator.count(sync) > 0

    def test_clear_all_is_marked_for_the_script(self, people):
        """It empties the page's own copy of the filters before the answer is in (record_list.js)."""
        shown = record_list({"filter-is_active": "true"}, filters_template="phoxtail_core/empty_record_list.html")

        assert "data-record-list-clear" in render("filters_drawer_footer.html", shown)

    def test_two_lists_share_a_page_without_sharing_an_id(self, people):
        def ids(list_id):
            shown = record_list(id=list_id, paginate_by=2, filters_template="phoxtail_core/empty_record_list.html")
            parts = ("search_bar", "filters_button", "filters_drawer", "results_container")
            found = re.findall(r'\bid="([^"]+)"', "".join(render(f"{part}.html", shown) for part in parts))
            return [name for name in found if not name.startswith(("icon-", "id_filter-"))]

        one = ids("one")
        assert len(one) == len(set(one)) == 8
        assert all(name.startswith("one-") for name in one)

    def test_a_list_nothing_changes_asks_for_nothing_by_itself(self, people):
        assert "hx-trigger" not in render("results_container.html", record_list())

    def test_an_empty_list_says_whether_the_search_emptied_it(self, db):
        assert "Nothing here yet" in render("results.html", record_list())
        assert "Try something different" in render("results.html", record_list({"filter-search": "x"}))

    def test_a_card_reads_its_record(self, tmp_path):
        source = '{% include "phoxtail_core/record_list/cards.html" with records=records card=card %}'
        card = engines["django"].from_string("<b>{{ record }}</b>").template
        drawn = engines["django"].from_string(source).render({"records": ["a", "b"], "card": card})

        assert re.sub(r"\s", "", drawn) == '<divclass="phx-card-grid"><b>a</b><b>b</b></div>'


def test_a_misused_filter_value_does_not_reach_the_records(people):
    """A hand-edited address: what the form refuses filters nothing."""
    assert isinstance(filterset().form, forms.Form)
    assert len(filterset({"filter-groups": ["999"]}).qs) == 5


def test_a_lists_admin_page_has_the_loading_indicator_once():
    source = engines["django"].get_template("phoxtail_core/record_list/admin_page.html").template.source

    assert source.count('{% include "phoxtail_core/loading_indicator.html" %}') == 1
