/**
 * Form tabs ({% form_tabs %}): a click on a tab, or the arrow keys, Home and
 * End on one, open its panel and hide the others, and the hidden _tab input
 * remembers it for the server. The strip is a scroll row (js/scroll_row.js
 * keeps the open tab in view); the open tab's bar is CSS only; the error
 * counts come from the server. Listeners on the document, installed once,
 * so tabs a redraw brings in work without a call.
 */
(function () {
    if (window.phxFormTabs) {
        return;
    }
    window.phxFormTabs = true;

    var TAB = '[data-form-tabs-tab]';

    function open(tab, focus) {
        var bar = tab.closest('[data-form-tabs]');
        bar.querySelectorAll('[data-form-tabs-tab]').forEach(function (other) {
            var selected = other === tab;
            other.setAttribute('aria-selected', selected ? 'true' : 'false');
            other.tabIndex = selected ? 0 : -1;
            var panel = document.getElementById(other.getAttribute('aria-controls'));
            if (panel) {
                panel.hidden = !selected;
            }
        });
        bar.querySelector('[data-form-tabs-open]').value = tab.dataset.formTabsTab;
        if (focus) {
            tab.focus({ preventScroll: true });
        }
    }

    document.addEventListener('click', function (event) {
        var tab = event.target.closest(TAB);
        if (tab) {
            open(tab, false);
        }
    });

    document.addEventListener('keydown', function (event) {
        var tab = event.target.closest(TAB);
        if (!tab || event.altKey || event.ctrlKey || event.metaKey) {
            return;  // Alt+Left and the like belong to the browser
        }
        var tabs = Array.prototype.slice.call(tab.closest('[data-form-tabs]').querySelectorAll('[data-form-tabs-tab]'));
        var index = tabs.indexOf(tab);
        var next = {
            ArrowRight: tabs[(index + 1) % tabs.length],
            ArrowLeft: tabs[(index - 1 + tabs.length) % tabs.length],
            Home: tabs[0],
            End: tabs[tabs.length - 1],
        }[event.key];
        if (next) {
            event.preventDefault();
            open(next, true);
        }
    });
})();
