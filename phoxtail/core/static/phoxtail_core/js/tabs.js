/**
 * Tabs ({% tabs %}): a click on a tab, or the arrow keys, Home and End on
 * one, open its panel and hide the others. A set with a hidden input
 * (data-tabs-open) keeps the open tab there for the form; a set with a param
 * (data-tabs-param) writes it into the page's address, the rest of the
 * address kept, replacing the entry (Back leaves the page rather than
 * stepping through tabs). A tab that is a link opens in place; a click that
 * asks for a new tab or window is the browser's, its link first brought up
 * to date with the address (another set may have opened a tab in place).
 * Links come with no tabindex, so without the script each is in the Tab
 * order; the script gives each strip one stop, the open tab, as buttons
 * have from the server (htmx:load: the page's load and every swap). Each set acts on its own
 * strip only, so a set nested in another's panel is left alone. All four
 * arrows move along the strip, whether it stands as a row or a column. The
 * strip is a scroll row (js/scroll_row.js keeps the open tab in view); the
 * open tab's bar is CSS only; the error counts come from the server.
 * Listeners on the document, installed once, so tabs a redraw brings in
 * work without a call.
 */
(function () {
    if (window.phxTabs) {
        return;
    }
    window.phxTabs = true;

    var TAB = '[data-tabs-tab]';

    // The page's address with *tab* open in its set's param.
    function address(tab, param) {
        var url = new URL(window.location.href);
        url.searchParams.set(param, tab.dataset.tabsTab);
        return url;
    }

    function open(tab, focus) {
        var bar = tab.closest('[data-tabs]');
        bar.querySelectorAll(TAB).forEach(function (other) {
            var selected = other === tab;
            other.setAttribute('aria-selected', selected ? 'true' : 'false');
            other.tabIndex = selected ? 0 : -1;
            var panel = document.getElementById(other.getAttribute('aria-controls'));
            if (panel) {
                panel.hidden = !selected;
            }
        });
        var input = bar.querySelector('[data-tabs-open]');
        if (input) {
            input.value = tab.dataset.tabsTab;
        }
        var param = bar.dataset.tabsParam;
        if (param) {
            window.history.replaceState(window.history.state, '', address(tab, param));
        }
        if (focus) {
            tab.focus({ preventScroll: true });
        }
    }

    // A link's address as it is now: the page's, with its own tab.
    function refresh(tab) {
        var param = tab.closest('[data-tabs]').dataset.tabsParam;
        if (tab.tagName === 'A' && param) {
            tab.href = address(tab, param).href;
        }
    }

    document.addEventListener('click', function (event) {
        var tab = event.target.closest(TAB);
        if (!tab) {
            return;
        }
        if (tab.tagName === 'A' && (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)) {
            refresh(tab);
            return;  // a new tab or window, the browser's
        }
        event.preventDefault();
        open(tab, false);
    });

    // The middle button and the context menu's "open in new tab" follow the link.
    ['auxclick', 'contextmenu'].forEach(function (type) {
        document.addEventListener(type, function (event) {
            var tab = event.target.closest(TAB);
            if (tab) {
                refresh(tab);
            }
        });
    });

    // Links come with no stops of their own (without the script each is in
    // the Tab order): wherever a strip arrives, the page's first load or an
    // htmx swap, the open tab becomes its one stop, as buttons are from the
    // server. htmx announces both with htmx:load (htmx loads deferred, so
    // its event, not its global).
    document.addEventListener('htmx:load', function (event) {
        event.target.querySelectorAll('a' + TAB).forEach(function (tab) {
            tab.tabIndex = tab.getAttribute('aria-selected') === 'true' ? 0 : -1;
        });
    });

    document.addEventListener('keydown', function (event) {
        var tab = event.target.closest(TAB);
        if (!tab || event.altKey || event.ctrlKey || event.metaKey) {
            return;  // Alt+Left and the like belong to the browser
        }
        var tabs = Array.prototype.slice.call(tab.closest('[data-tabs]').querySelectorAll(TAB));
        var index = tabs.indexOf(tab);
        var next = {
            ArrowRight: tabs[(index + 1) % tabs.length],
            ArrowDown: tabs[(index + 1) % tabs.length],
            ArrowLeft: tabs[(index - 1 + tabs.length) % tabs.length],
            ArrowUp: tabs[(index - 1 + tabs.length) % tabs.length],
            Home: tabs[0],
            End: tabs[tabs.length - 1],
        }[event.key];
        if (next) {
            event.preventDefault();
            open(next, true);
        }
    });
})();
