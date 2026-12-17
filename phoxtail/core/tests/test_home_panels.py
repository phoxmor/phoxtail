"""The admin homepage's panels: core's copies of Wagtail's four panel
templates in one shell (phoxtail_core/admin/home_panel.html), their facts
in the columns home.css places, and the opt-in for cut text."""

import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from django.contrib.auth.models import Group, Permission
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.staticfiles import finders
from django.utils import timezone
from django.utils.html import format_html
from wagtail import hooks
from wagtail.admin.ui.components import Component
from wagtail.admin.views.home import HomeView
from wagtail.models import GroupApprovalTask, Page, PageViewRestriction, Workflow, WorkflowTask

SLOTS = {"locale", "state", "flags", "detail", "date"}
PANELS = ("objects-in-workflow", "awaiting-review", "recent-edits", "locked-pages")


@pytest.fixture(autouse=True)
def admin_site(settings):
    settings.WAGTAIL_SITE_NAME = "Test"
    settings.ROOT_URLCONF = "phoxtail.core.tests.admin_urls"


def _static(path):
    """The file's code, without its /* */ comments."""
    text = Path(finders.find(f"phoxtail_core/{path}")).read_text()
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


@pytest.fixture
def moderator(django_user_model):
    user = django_user_model.objects.create_superuser(username="moderator", email="moderator@example.com", password="x")
    user.first_name, user.last_name = "Morgan", "Reviewer"
    user.save()
    group = Group.objects.create(name="Reviewers")
    group.permissions.add(Permission.objects.get(codename="access_admin"))
    user.groups.add(group)
    return user


@pytest.fixture
def other(django_user_model):
    return django_user_model.objects.create_user(username="other", email="other@example.com", password="x")


def _page(title):
    root = Page.get_first_root_node()
    return root.add_child(instance=Page(title=title, slug=title.lower().replace(" ", "-")))


@pytest.fixture
def pages(moderator, other):
    """A page in every state a fact can show."""
    public = _page("Public page")
    private = _page("Private page")
    PageViewRestriction.objects.create(page=private, restriction_type="password", password="x")
    locked_by_other = _page("Locked by other")
    Page.objects.filter(pk=locked_by_other.pk).update(locked=True, locked_by=other, locked_at=timezone.now())
    locked_by_me = _page("Locked by me")
    Page.objects.filter(pk=locked_by_me.pk).update(locked=True, locked_by=moderator, locked_at=timezone.now())
    for page in (public, private, locked_by_other, locked_by_me):
        page.refresh_from_db()
        page.save_revision(user=moderator, log_action=True)

    workflow = Workflow.objects.create(name="Review")
    for order, name in enumerate(("First review", "Second review")):
        task = GroupApprovalTask.objects.create(name=name)
        task.groups.set(Group.objects.filter(name="Reviewers"))
        WorkflowTask.objects.create(workflow=workflow, task=task, sort_order=order)
    waiting = _page("Waiting page")
    waiting.save_revision(user=moderator)
    workflow.start(waiting, moderator)
    sent_back = _page("Sent back page")
    sent_back.save_revision(user=moderator)
    workflow.start(sent_back, moderator).current_task_state.reject(user=moderator)


def _homepage(rf, user):
    request = rf.get("/admin/")
    request.user = user
    request.session = {}
    request._messages = FallbackStorage(request)
    return BeautifulSoup(HomeView.as_view()(request).render().content.decode(), "html.parser")


@pytest.fixture
def homepage(rf, moderator, pages):
    """The homepage as the moderator sees it."""
    return _homepage(rf, moderator)


def _panel(soup, name):
    section = soup.find(id=f"{name}-section")
    assert section is not None, name
    return section


def _row(section, title):
    for row in section.select(".phx-home-list__item"):
        if row.select_one(".phx-home-list__title").get_text(strip=True) == title:
            return row
    raise AssertionError(title)


def _facts(row):
    return {
        slot: cell
        for cell in row.select(".phx-home-list__fact")
        for slot in SLOTS
        if f"phx-home-list__fact--{slot}" in cell["class"]
    }


@pytest.mark.django_db
class TestContentSection:
    """The user's own pages and snippets under one heading, other apps'
    panels after it."""

    def test_the_panels_sit_under_the_content_heading(self, homepage):
        section = homepage.find("section", attrs={"aria-labelledby": "content-heading"})
        heading = section.find("h2", id="content-heading")
        assert heading.get_text() == "Content"
        assert heading.find("svg")["aria-hidden"] == "true"
        assert [panel["id"] for panel in section.select(".phx-home-panel")] == [f"{name}-section" for name in PANELS]

    def test_the_panels_keep_wagtails_headings(self, homepage):
        """Wagtail's own sentences, so its translations still apply."""
        names = {name: _panel(homepage, name).select_one("h3").get_text(strip=True) for name in PANELS}
        assert names == {
            "objects-in-workflow": "Your pages and snippets in a workflow",
            "awaiting-review": "Awaiting your review",
            "recent-edits": "Your most recent edits",
            "locked-pages": "Your locked pages",
        }

    def test_no_heading_over_nothing(self, rf, other):
        assert _homepage(rf, other).find(id="content-heading") is None

    def test_another_apps_panel_comes_after_the_section(self, rf, moderator, pages):
        class Notice(Component):
            name = "notice"
            order = 50

            def render_html(self, parent_context=None):
                return format_html('<div id="notice-panel">{}</div>', "Notice")

        def add(request, panels):
            panels.insert(0, Notice())

        with hooks.register_temporarily("construct_homepage_panels", add):
            soup = _homepage(rf, moderator)
        section = soup.find("section", attrs={"aria-labelledby": "content-heading"})
        assert section.find(id="notice-panel") is None
        notice = soup.find(id="notice-panel")
        assert notice is not None, [p.get("id") for p in soup.select(".w-dashboard > *")]
        assert section in notice.find_all_previous("section")


@pytest.mark.django_db
class TestPanels:
    def test_each_panel_is_a_section_headed_by_the_row_that_folds_it(self, homepage):
        for name in PANELS:
            section = _panel(homepage, name)
            assert section["aria-labelledby"] == f"{name}-heading"
            details = section.find("details", recursive=False)
            assert details["class"] == ["phx-disclosure"]
            assert details.has_attr("open")
            heading = details.find("summary", recursive=False).find("h3")
            assert heading["id"] == f"{name}-heading"

    def test_every_fact_names_one_column(self, homepage):
        for cell in homepage.select(".phx-home-list__fact"):
            slots = [slot for slot in SLOTS if f"phx-home-list__fact--{slot}" in cell["class"]]
            assert len(slots) == 1, cell

    def test_facts_sit_in_column_order(self, homepage):
        """The order a screen reader reads them in, and a narrow line shows."""
        order = ["locale", "state", "flags", "detail", "date"]
        for row in homepage.select(".phx-home-list__item"):
            slots = [
                slot
                for cell in row.select(".phx-home-list__fact")
                for slot in order
                if f"phx-home-list__fact--{slot}" in cell["class"]
            ]
            assert slots == sorted(slots, key=order.index), row

    def test_privacy_and_lock_share_the_flags_column(self, homepage):
        recent = _panel(homepage, "recent-edits")

        def flags(title):
            return [part.get_text() for part in _facts(_row(recent, title))["flags"].find_all(recursive=False)]

        assert flags("Public page") == []
        assert flags("Private page") == ["Private"]
        assert flags("Locked by other") == ["Locked"]
        assert flags("Locked by me") == ["Locked by you"]

    def test_parts_keep_a_space_between_them_for_screen_readers(self, homepage):
        detail = _facts(_row(_panel(homepage, "awaiting-review"), "Waiting page"))["detail"]
        assert detail.get_text(" ", strip=True) == "Step 1 of 2 Submitted by Morgan Reviewer"
        assert re.search(r"</span>\s+<span>", str(detail))

    def test_a_workflow_row_tells_its_task_and_step(self, homepage):
        mine = _panel(homepage, "objects-in-workflow")
        assert _facts(_row(mine, "Waiting page"))["state"].get_text() == "Awaiting First review"
        assert _facts(_row(mine, "Sent back page"))["state"].get_text() == "Changes requested at First review"
        assert _facts(_row(mine, "Waiting page"))["detail"].get_text(strip=True) == "Step 1 of 2"

    def test_the_cells_that_may_be_cut_opt_in_and_the_date_does_not(self, homepage):
        for row in homepage.select(".phx-home-list__item"):
            assert row.select_one(".phx-home-list__title").has_attr("data-truncated-text")
            for slot, cell in _facts(row).items():
                if slot == "date":
                    assert not cell.has_attr("data-truncated-text"), "the date has Wagtail's own"
                elif slot in ("flags", "detail"):
                    assert cell["data-truncated-text"] == "parts"
                else:
                    assert cell["data-truncated-text"] == ""

    def test_a_title_the_user_may_not_edit_is_text_and_still_opts_in(self, rf, other, pages):
        """Someone who sent a page to review, and may not edit it."""
        sent = _page("Sent by other")
        sent.save_revision(user=other)
        Workflow.objects.get(name="Review").start(sent, other)
        panel = _panel(_homepage(rf, other), "objects-in-workflow")
        title = _row(panel, "Sent by other").select_one(".phx-home-list__title")
        assert title.name == "span"
        assert title.has_attr("data-truncated-text")

    def test_titles_carry_no_native_tooltip(self, homepage):
        """It would cover the card that shows a cut title whole."""
        for title in homepage.select(".phx-home-list__title"):
            assert not title.has_attr("title")

    def test_the_homepage_loads_the_card_and_its_script(self, homepage):
        sources = [tag.get("src") or tag.get("href") for tag in homepage.select("script[src], link[rel=stylesheet]")]
        assert any(s.endswith("phoxtail_core/js/truncated_text.js") for s in sources)
        assert any(s.endswith("phoxtail_core/css/components/truncated_text.css") for s in sources)
        assert any(s.endswith("phoxtail_core/css/components/disclosure.css") for s in sources)


def test_every_column_a_template_names_is_placed():
    """A slot misspelled in a template would fall into the grid's next free
    cell instead of its column."""
    css = _static("css/wagtailadmin/home.css")
    templates = Path(__file__).parents[1] / "templates/wagtailadmin/home"
    named = set()
    for template in templates.glob("*.html"):
        named |= set(re.findall(r"phx-home-list__fact--(\w+)", template.read_text()))
    named.discard("parts")
    assert named == SLOTS
    for slot in SLOTS:
        assert re.search(rf"\.phx-home-list__fact--{slot}\s*\{{\s*grid-column:\s*{slot};", css), slot
        assert f"[{slot}]" in css, slot


def test_the_card_script_is_guarded_and_opt_in():
    """Loaded twice it would listen twice; a cell shows its card only when
    it asks to."""
    script = _static("js/truncated_text.js")
    assert "if (window.phxTruncatedText)" in script
    assert "'[data-truncated-text]'" in script
