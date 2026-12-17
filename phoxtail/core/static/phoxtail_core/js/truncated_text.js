/* Text cut short by an ellipsis, shown whole in a card above it. A cell
   opts in with data-truncated-text; ="parts" joins its children with dots.
   The card opens on hover, keyboard focus or a tap (not on a link or
   button), and closes on leaving, blur, a tap elsewhere or Escape. Screen
   readers already read the whole text, so the card is aria-hidden. */
(function () {
    if (window.phxTruncatedText) {
        return;
    }
    window.phxTruncatedText = true;

    var CELL = '[data-truncated-text]';
    // How long the card waits once the pointer has left, to let it cross
    // onto the card.
    var LINGER = 250;
    var card = null;
    var current = null;
    var timer = null;

    function build() {
        if (!card) {
            card = document.createElement('div');
            card.className = 'phx-popover phx-truncated-text-card';
            card.setAttribute('popover', 'manual');
            card.setAttribute('data-popover-placement', 'top-start');
            card.setAttribute('aria-hidden', 'true');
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

    function truncated(cell) {
        var parts = [cell].concat(Array.prototype.slice.call(cell.children));
        return parts.some(function (part) {
            return part.scrollWidth > part.clientWidth;
        });
    }

    function text(cell) {
        var parts = cell.dataset.truncatedText === 'parts'
            ? Array.prototype.slice.call(cell.children)
            : [cell];
        return parts.map(function (part) {
            return part.textContent.replace(/\s+/g, ' ').trim();
        }).filter(Boolean).join(' · ');
    }

    function stay() {
        clearTimeout(timer);
    }

    function leave() {
        stay();
        timer = setTimeout(hide, LINGER);
    }

    function show(cell) {
        stay();
        if (cell === current || !window.phxPopover) {
            return;
        }
        if (!truncated(cell)) {
            hide();
            return;
        }
        current = cell;
        build().textContent = text(cell);
        window.phxPopover.showBeside(card, cell);
    }

    function hide() {
        stay();
        current = null;
        if (card && card.matches(':popover-open')) {
            card.hidePopover();
        }
    }

    function cellOf(node) {
        return node instanceof Element ? node.closest(CELL) : null;
    }

    document.addEventListener('pointerover', function (event) {
        var cell = cellOf(event.target);
        if (cell && event.pointerType === 'mouse') {
            show(cell);
        }
    });

    // A lifted finger leaves too: only the mouse closes it by leaving.
    document.addEventListener('pointerout', function (event) {
        var cell = cellOf(event.target);
        var mouse = event.pointerType === 'mouse';
        if (cell && cell === current && mouse && !cell.contains(event.relatedTarget)) {
            leave();
        }
    });

    document.addEventListener('pointerup', function (event) {
        var onCard = card && card.contains(event.target);
        if (event.pointerType === 'mouse' || onCard) {
            return;
        }
        var cell = cellOf(event.target);
        var control = cell && event.target.closest('a[href], button');
        if (cell && !control && cell !== current) {
            show(cell);
        } else {
            hide();
        }
    });

    document.addEventListener('focusin', function (event) {
        var cell = cellOf(event.target);
        if (cell && event.target.matches(':focus-visible')) {
            show(cell);
        }
    });

    document.addEventListener('focusout', function (event) {
        var cell = cellOf(event.target);
        if (cell && cell === current && !cell.matches(':hover')) {
            hide();
        }
    });

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            hide();
        }
    });
})();
