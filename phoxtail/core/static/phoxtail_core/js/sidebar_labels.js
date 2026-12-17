/* The collapsed sidebar's name cards (.phx-sidebar--collapsed): hovering a
   row, or reaching it from the keyboard, opens a small card beside it that
   names it, as a row with a submenu opens its card headed by its name. So
   every row answers alike: a card beside it.

   The card holds one item, the row's name, that does what the row does: a
   link to the same place for a link row (so it opens in a new tab as a
   link does), a button that clicks the row for a button row (Collapse;
   Sign out sends its own form). Collapsed, a row shows only its
   icon; its label stays in the row, hidden from sight but not from screen
   readers, so the row keeps its name and the card is only for the eye
   (aria-hidden, its item out of the tab order). One card for all rows,
   placed by core's popover.js, which also closes it when a scroll moves
   its row; it floats in the top layer, so nothing clips it and the menu
   can scroll. An auto popover, as a submenu's card is: the browser keeps
   one open at a time, so opening either closes the other at once. With a mouse it closes a moment after the pointer
   has left both the row and the card (long enough to cross the gap), as a
   submenu's card does. A click quiets the row until the pointer leaves it,
   so a row just used (Collapse) does not answer with its name. One listener
   each on the document, for every sidebar drawn with these classes (the
   dashboard's and the admin's). */
(function () {
    var ROW = '.phx-sidebar--collapsed .phx-nav-item:not(.phx-flyout-trigger)';
    var card = null;
    var current = null;
    var quiet = null;
    var timer = null;
    // Expanded again (a click elsewhere, Wagtail's "[" shortcut), the row
    // shows its own label: the card goes. Each sidebar is watched from the
    // first card shown beside one of its rows.
    var watched = new WeakSet();
    var expanded = new MutationObserver(function () {
        if (current && !current.matches(ROW)) {
            hide();
        }
    });

    function stay() {
        clearTimeout(timer);
    }

    function leave() {
        stay();
        timer = setTimeout(hide, 250);
    }

    function build() {
        if (!card) {
            card = document.createElement('div');
            card.className = 'phx-flyout phx-nav-tip phx-popover';
            card.setAttribute('popover', 'auto');
            card.setAttribute('data-popover-placement', 'right-start');
            card.setAttribute('aria-hidden', 'true');
            // Closed by popover.js too (a scroll moved its row): the row
            // under the pointer may open it again.
            card.addEventListener('toggle', function (event) {
                if (event.newState === 'closed') {
                    current = null;
                }
            });
            card.addEventListener('pointerenter', stay);
            card.addEventListener('pointerleave', leave);
            document.body.appendChild(card);
        }
        return card;
    }

    function fill(row, name) {
        var item;
        if (row.matches('a[href]')) {
            item = document.createElement('a');
            item.href = row.href;
        } else {
            item = document.createElement('button');
            item.type = 'button';
            item.addEventListener('click', function () {
                row.click();
            });
        }
        item.tabIndex = -1;
        item.className = 'phx-flyout__link';
        if (row.classList.contains('phx-nav-item--active')) {
            item.classList.add('phx-flyout__link--current');
        }
        item.textContent = name;
        build().replaceChildren(item);
    }

    function show(row) {
        var name = row.querySelector('.phx-nav-label');
        if (!name || !window.phxPopover || row === quiet) {
            return;
        }
        stay();
        var sidebar = row.closest('.phx-sidebar');
        if (sidebar && !watched.has(sidebar)) {
            watched.add(sidebar);
            expanded.observe(sidebar, {attributes: true, attributeFilter: ['class']});
        }
        if (row !== current) {
            current = row;
            fill(row, name.textContent.trim());
        }
        window.phxPopover.showBeside(card, row);
    }

    function hide() {
        stay();
        current = null;
        if (card && card.matches(':popover-open')) {
            card.hidePopover();
        }
    }

    document.addEventListener('pointerover', function (event) {
        var row = event.target instanceof Element ? event.target.closest(ROW) : null;
        if (row && event.pointerType === 'mouse') {
            show(row);
        }
    });

    document.addEventListener('pointerout', function (event) {
        var row = event.target instanceof Element ? event.target.closest(ROW) : null;
        if (row && !row.contains(event.relatedTarget)) {
            if (row === quiet) {
                quiet = null;
            }
            if (row === current && !row.matches(':focus-visible')) {
                leave();
            }
        }
    });

    // Keyboard focus only: a click focuses the row too, and a click keeps
    // it quiet.
    document.addEventListener('focusin', function (event) {
        var row = event.target instanceof Element ? event.target.closest(ROW) : null;
        if (row && row.matches(':focus-visible')) {
            show(row);
        }
    });

    document.addEventListener('focusout', function (event) {
        var row = event.target instanceof Element ? event.target.closest(ROW) : null;
        if (row && row === current && !row.matches(':hover')) {
            hide();
        }
    });

    document.addEventListener('click', function (event) {
        var row = event.target instanceof Element ? event.target.closest('.phx-nav-item') : null;
        if (row) {
            quiet = row;
            hide();
        }
    }, true);

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            hide();
        }
    });
})();
