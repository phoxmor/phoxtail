from uuid import uuid4

from django import template
from django.conf import settings
from django.template.base import token_kwargs
from django.template.loader import render_to_string
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from django.utils.translation import gettext

from phoxtail.core.fields import render_control, render_field
from phoxtail.core.formsets import render_formset
from phoxtail.core.htmx import change_event
from phoxtail.core.tabs import Tabs
from phoxtail.core.theme import mark_page, page_theme, saved_contrast, saved_theme

register = template.Library()


@register.simple_tag
def field(name, bound_field=None, **options):
    """Draw a bound form field with one of core's field templates.

    The field sees only what is passed here, never the page's values, so a
    value set higher up cannot change it. Without a template name, the one
    built around the field's widget draws it, or Django where none is: for a
    form drawn whole.

    Usage:
        {% field "input" form.email %}
        {% field "select" form.status show_label=False hx_get=url %}
        {% for bound_field in form %}{% field bound_field %}{% endfor %}
    """
    return render_field(name, bound_field, **options)


@register.simple_tag(name="formset")
def formset_tag(formset, **options):
    """Draw a formset as inline rows: one card, each row under its numbered
    label with Remove, then Add (js/fields.js; neither makes a request).

    The rows see only what is passed here, never the page's values. Options:
    row_template (required: draws a row's own fields, given the row as form;
    the hidden fields, delete box and row errors are drawn for it), title and
    icon (the card's), row_title (required: a row's label, numbered in page order) and
    add_label (Add's text). Add follows Django's max_num (max_num=0: nobody
    adds rows), Remove its min_num and each row's delete box (can_delete,
    can_delete_extra). A removal the app refuses
    comes back with its error (phoxtail.core.formsets.refuse_removal).
    Ordering (can_order) is refused: rows don't draw it yet.

    Usage:
        {% formset books row_template="books/row.html" title=_("Books") row_title=_("Book") add_label=_("Add book") %}
    """
    return render_formset(formset, **options)


@register.inclusion_tag("phoxtail_core/tabs.html")
def tabs(tabs):
    """Draw a set of tabs' bar: the errors that belong to no tab above it
    (form-level and hidden fields'), one tab per Tab with its icon and a red
    count of its fields that need attention, and what carries the open tab
    (phoxtail.core.tabs): a hidden input sent with the form, or links that
    keep it in the page's address. js/tabs.js switches the panels in place.
    Each panel is the page's own element, given its attributes; a form that
    holds tabs needs novalidate.

    Usage:
        <form method="post" novalidate>
            {% tabs tabs %}
            <section {{ tabs.details.panel_attrs }}>…</section>
            <section {{ tabs.books.panel_attrs }}>{% formset books … %}</section>
        </form>
    """
    if not isinstance(tabs, Tabs):
        raise TypeError(f"{{% tabs %}} needs a Tabs, got {tabs!r}; check the spelling of its name")
    return {"tabs": tabs}


@register.simple_tag(takes_context=True)
def languages(context):
    """The languages this page can be read in, each with its URL; empty for one.

    Usage:
        {% languages as options %}
    """
    from phoxtail.core.languages import languages as page_languages

    return page_languages(context.get("request"))


@register.simple_tag(takes_context=True)
def theme_attributes(context):
    """The page root's theme attributes, as Wagtail's contrast "themes"
    sit beside its color themes: ``data-phx-theme="light|dark"`` and
    ``data-phx-contrast="more"`` for a saved choice, nothing under System
    (the device decides).

    Usage:
        <html lang="…"{% theme_attributes %}>
    """
    request = context.get("request")
    user = getattr(request, "user", None)
    theme = saved_theme(user)
    contrast = saved_contrast(user)
    mark_page(request, theme)
    marks = ""
    if theme:
        marks += f' data-phx-theme="{theme}"'
    if contrast:
        marks += f' data-phx-contrast="{contrast}"'
    return mark_safe(marks)


@register.simple_tag(takes_context=True)
def themed_image(context, light, dark, alt="", **attrs):
    """An image drawn in a light and a dark version: the one for the theme
    the page's root is marked with, or without a mark both, the page's theme showing one
    (phx-light-only, phx-dark-only: main.css). A missing version leaves
    the other alone. Both lazy, so the hidden one is not fetched.

    Usage:
        {% themed_image item.preview_light_url item.preview_dark_url alt=item.title %}
        {% themed_image light dark alt="" class="logo" %}
    """
    versions = {mode: url for mode, url in (("light", light), ("dark", dark)) if url}
    theme = page_theme(context.get("request"))
    if theme in versions:
        versions = {theme: versions[theme]}
    attrs.setdefault("loading", "lazy")
    images = []
    for mode, url in versions.items():
        classes = [attrs.get("class", "")]
        if len(versions) == 2:
            classes.append(f"phx-{mode}-only")
        image_attrs = {**attrs, "class": " ".join(filter(None, classes))}
        rest = format_html_join("", ' {}="{}"', sorted((k, v) for k, v in image_attrs.items() if v))
        images.append(format_html('<img src="{}" alt="{}"{}>', url, alt, rest))
    return mark_safe("".join(images))


@register.simple_tag
def widget(bound_field, **options):
    """Draw a field's control with Django's own widget, inside a field template.

    Usage:
        {% widget field class="phx-field__control" placeholder=" " htmx=htmx %}
    """
    return render_control(bound_field, **options)


@register.simple_tag
def get_proper_page_range(paginator, current_page, show_adjacent=1):
    """
    Returns a list of page numbers to display, including:
    - First page
    - Last page
    - Current page
    - show_adjacent pages before and after current page
    - Ellipsis where needed
    """
    total_pages = paginator.num_pages
    page_range = []

    # Always include first page
    page_range.append(1)

    # Calculate range of pages around current page
    start = max(2, current_page - show_adjacent)
    end = min(total_pages - 1, current_page + show_adjacent)

    # Add ellipsis after first page if needed
    if start > 2:
        page_range.append("...")

    # Add pages around current page
    page_range.extend(range(start, end + 1))

    # Add ellipsis before last page if needed
    if end < total_pages - 1:
        page_range.append("...")

    # Always include last page if it's not already included
    if total_pages > 1:
        page_range.append(total_pages)

    return page_range


@register.simple_tag
def changed_event(model):
    """The client event a change to *model* is announced under, for a page part
    that redraws itself on it (phoxtail.core.htmx.change_event).

    Usage:
        hx-trigger="{% changed_event 'phoxtail_tokens.AccessToken' %} from:body"
        hx-trigger="{% changed_event 'AUTH_USER_MODEL' %} from:body"
    """
    return change_event(model)


def page_window(page, size=5, near=3):
    """The page numbers a paginator shows: *size* of them around the current
    page, sliding rather than shrinking at either end, so every page draws as
    many. Each comes with whether it is among the *near* ones a phone keeps.
    """
    total = page.paginator.num_pages

    def window(count):
        start = min(max(1, page.number - count // 2), max(1, total - count + 1))
        return range(start, min(total, start + count - 1) + 1)

    kept = window(near)
    return [(number, number in kept) for number in window(size)]


def page_steps(page):
    """A paginator's ends, as (icon, label, number): First and Previous, then
    Next and Last. The number is None where there is nowhere to go.
    """
    back, forward = page.has_previous(), page.has_next()
    return (
        [
            ("first_page", gettext("First page"), 1 if back else None),
            ("chevron_left", gettext("Previous"), page.number - 1 if back else None),
        ],
        [
            ("chevron_right", gettext("Next"), page.number + 1 if forward else None),
            ("last_page", gettext("Last page"), page.paginator.num_pages if forward else None),
        ],
    )


@register.inclusion_tag("phoxtail_core/paginator.html")
def paginator(page, url, include, param, sync=None, indicator=None):
    """Draw a list's paginator: First, Previous, the page numbers, Next, Last.

    Usage:
        {% paginator tokens url=filters_url include="#tokens-filters-form-placeholder" param="filter-page" %}

    page: the Page; url: the view that answers a page (its answer redraws the
    list, so the buttons swap nothing); include: what the request carries
    besides the page (the list's filters and search); param: the page's query
    name; sync: the buttons' hx-sync, when the newest request for the list is to
    replace one on its way ("#my-list:replace"); indicator: their hx-indicator,
    what shows that a page is on its way. The template sees only these, never
    the page around it.
    """
    before, after = page_steps(page)
    return {
        "page": page,
        "page_window": page_window(page),
        "before": before,
        "after": after,
        "url": url,
        "include": include,
        "param": param,
        "sync": sync,
        "indicator": indicator,
    }


@register.simple_tag
def app_installed(dotted_name):
    """Return True if the given app is in INSTALLED_APPS.

    Example:
        {% app_installed 'phoxtail.dashboard' as is_dashboard_enabled %}
        {% if is_dashboard_enabled %}...{% endif %}
    """
    from django.apps import apps

    return apps.is_installed(dotted_name)


@register.simple_tag
def setting_enabled(name):
    """Return True if the named setting is truthy.

    Example:
        {% setting_enabled 'PHOXTAIL_ALLOW_SIGNUP' as signup_allowed %}
    """
    return bool(getattr(settings, name, False))


# Where an overflow menu may open beside its ⋮ (popover.js): the side, then
# the button edge it lines up with.
POPOVER_PLACEMENTS = frozenset(
    f"{side}-{align}" for side in ("top", "bottom", "left", "right") for align in ("start", "end")
)


class OverflowMenuNode(template.Node):
    def __init__(self, nodelist, options):
        self.nodelist = nodelist
        self.options = options

    def render(self, context):
        items = self.nodelist.render(context)
        if not items.strip():
            return ""
        options = {name: value.resolve(context) for name, value in self.options.items()}
        placement = options.get("placement") or "bottom-end"
        if placement not in POPOVER_PLACEMENTS:
            raise template.TemplateSyntaxError(
                f"overflow_menu placement {placement!r} is not one of {sorted(POPOVER_PLACEMENTS)}"
            )
        return render_to_string(
            "phoxtail_core/overflow_menu.html",
            {
                "id": options.get("id") or f"phx-overflow-menu-{uuid4().hex[:12]}",
                "label": options.get("label") or gettext("More actions"),
                "placement": placement,
                "items": mark_safe(items),
            },
        )


@register.tag
def overflow_menu(parser, token):
    """The actions that have no room of their own, behind a round ⋮ button: a
    popover beside it (popover.js), one row per action. The rows are the
    tag's content, each a link or button with class phx-overflow-menu__item,
    an icon before its name; choosing one closes the menu. Content that
    renders nothing (every row left out) renders no ⋮ either.

    Options: label (the button's name for assistive technology; "More
    actions" by default, better naming what the actions act on), placement
    (where it opens: "bottom-end" by default, see POPOVER_PLACEMENTS) and id
    (the menu's, unique by default).

    Usage:
        {% overflow_menu label=_("More actions") %}
            <button type="button" class="phx-overflow-menu__item" hx-get="...">
                {% icon "edit" %}<span>{% translate "Edit" %}</span>
            </button>
        {% endoverflow_menu %}
    """
    bits = token.split_contents()[1:]
    options = token_kwargs(bits, parser)
    if bits:
        raise template.TemplateSyntaxError(f"overflow_menu takes only named options, not {bits[0]!r}")
    unknown = set(options) - {"label", "placement", "id"}
    if unknown:
        raise template.TemplateSyntaxError(f"overflow_menu has no option {sorted(unknown)[0]!r}")
    nodelist = parser.parse(("endoverflow_menu",))
    parser.delete_first_token()
    return OverflowMenuNode(nodelist, options)
