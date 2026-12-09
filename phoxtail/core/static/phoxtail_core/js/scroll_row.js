/* Scroll row (.phx-scroll-row, css/components/scroll_row.css): keeps its
   picked item (aria-current, aria-selected="true", or the label of a
   checked radio) in view, clear of the fade. A row seen for the first time has it in the middle; after that
   the row keeps the scroll it had (remembered by its id, since a redraw
   brings a new one), and moves only to bring the item out from under a
   fade, by as little as it can, and only when there is a reason to: another
   item picked, or a change of width. A scroll by hand is left where it is.
   The row scrolls itself, never the drawer or page around it, as
   scrollIntoView would (only some browsers let it name the row alone). An
   item the browser scrolls to, as the focus moves, is kept clear of the
   fade by the row's scroll-padding.

   Each row is met wherever it comes from (the page, an htmx swap, any
   script): the browser reports every node added to the page, and the row
   is set in the next frame, before it is painted and after any script
   that lays it out has done so. A row taken off the page is no longer
   watched. */
(function () {
    var ROW = '.phx-scroll-row';
    var PICKED = '[aria-current]:not([aria-current="false"]), [aria-selected="true"], [type="radio"]:checked + label';
    // Each row's scroll, by its id.
    var scrolls = {};
    // Each row's picked item and width when last set, and the rows watched.
    var picked = new WeakMap();
    var widths = new WeakMap();
    var watched = new WeakSet();

    function remember(row) {
        if (row.id) {
            scrolls[row.id] = row.scrollLeft;
        }
    }

    function reveal(row, item, first) {
        if (row.scrollWidth <= row.clientWidth) {
            return;
        }
        var box = row.getBoundingClientRect();
        var rect = item.getBoundingClientRect();
        var start = rect.left - box.left - row.clientLeft + row.scrollLeft;
        var end = start + rect.width;
        if (first) {
            row.scrollLeft = (start + end - row.clientWidth) / 2;
        } else {
            var clear = parseFloat(getComputedStyle(row).getPropertyValue('--phx-scroll-row-fade')) || 0;
            if (row.scrollLeft > start - clear) {
                row.scrollLeft = start - clear;
            } else if (row.scrollLeft < end + clear - row.clientWidth) {
                row.scrollLeft = end + clear - row.clientWidth;
            }
        }
        remember(row);
    }

    // resized: the row's width changed, so its picked item may be hidden.
    function set(row, resized) {
        // A row not shown (in a closed drawer, a hidden panel) is first
        // seen when it is.
        if (!row.clientWidth) {
            return;
        }
        var item = row.querySelector(PICKED);
        var last = picked.get(row);
        picked.set(row, item);
        if (!item) {
            return;
        }
        if (!last) {
            var kept = row.id ? scrolls[row.id] : undefined;
            if (kept !== undefined) {
                row.scrollLeft = kept;
            }
            reveal(row, item, kept === undefined);
        } else if (resized || item !== last) {
            reveal(row, item, false);
        }
    }

    var due = new Set();
    var frame = 0;

    function soon(row) {
        due.add(row);
        if (!frame) {
            frame = requestAnimationFrame(function () {
                frame = 0;
                var rows = due;
                due = new Set();
                rows.forEach(function (each) {
                    if (each.isConnected) {
                        set(each, false);
                    }
                });
            });
        }
    }

    var resized = new ResizeObserver(function (entries) {
        entries.forEach(function (entry) {
            var width = entry.contentRect.width;
            if (widths.get(entry.target) !== width) {
                widths.set(entry.target, width);
                set(entry.target, true);
            }
        });
    });

    var repicked = new MutationObserver(function (records) {
        records.forEach(function (record) {
            soon(record.target.closest(ROW));
        });
    });

    function meet(row) {
        if (!watched.has(row)) {
            watched.add(row);
            resized.observe(row);
            repicked.observe(row, {
                attributes: true,
                attributeFilter: ['aria-current', 'aria-selected'],
                subtree: true,
            });
        }
        soon(row);
    }

    function leave(row) {
        resized.unobserve(row);
        watched.delete(row);
    }

    // A row added, or an item added to one (a page still being read adds
    // a row before its items).
    function arrived(node) {
        if (node.nodeType !== Node.ELEMENT_NODE || !node.isConnected) {
            return;
        }
        var row = node.closest(ROW);
        if (row) {
            meet(row);
        }
        node.querySelectorAll(ROW).forEach(meet);
    }

    function left(node) {
        if (node.nodeType !== Node.ELEMENT_NODE) {
            return;
        }
        if (node.matches(ROW)) {
            leave(node);
        }
        node.querySelectorAll(ROW).forEach(leave);
    }

    new MutationObserver(function (records) {
        records.forEach(function (record) {
            record.removedNodes.forEach(left);
            record.addedNodes.forEach(arrived);
        });
    }).observe(document.documentElement, {childList: true, subtree: true});

    // A radio checked by a click or an arrow key changes no attribute, so
    // its change is listened for instead.
    document.addEventListener('change', function (event) {
        var row = event.target.closest && event.target.closest(ROW);
        if (row) {
            soon(row);
        }
    });

    // A scroll does not bubble, so it is caught on its way down.
    document.addEventListener('scroll', function (event) {
        if (event.target.matches && event.target.matches(ROW)) {
            remember(event.target);
        }
    }, true);

    document.querySelectorAll(ROW).forEach(meet);
})();
