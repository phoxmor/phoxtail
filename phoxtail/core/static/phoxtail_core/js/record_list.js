/**
 * A list's answer lands though the drawer that asked for it is gone: a filter
 * picked, and the drawer closed before the answer was in. htmx looks for the
 * places an answer names from the element that asked, so for one that has left
 * the page it finds none; here the same answer is placed from the page. The
 * event reaches the page because the drawer's requests name the results
 * (record_list/results_container.html) as their hx-target.
 */

document.addEventListener('htmx:beforeSwap', function (event) {
    var detail = event.detail;
    var asker = detail.requestConfig && detail.requestConfig.elt;
    if (!asker || asker.isConnected || !detail.shouldSwap || !event.target.matches('[data-record-list-results]')) {
        return;
    }
    detail.shouldSwap = false;
    window.htmx.swap(event.target, detail.serverResponse, { swapStyle: 'none', swapDelay: 0, settleDelay: 0 }, {
        // What the page's listeners read of an answer (its target, its request).
        eventInfo: detail
    });
});

/**
 * What the drawer asks for is the list's from the moment it is asked, not once
 * it is answered: a search or a page asked for meanwhile replaces that request,
 * and must carry the same filters. So the results' hidden boxes, which every
 * request includes, take the drawer's filters as its request leaves. "Clear
 * all" empties them, and the search box too, without an event: that would send
 * a search in its place.
 */
document.addEventListener('htmx:beforeRequest', function (event) {
    var results = event.detail.target;
    var asker = event.detail.elt;
    if (!results || asker === results || !results.matches('[data-record-list-results]')) {
        return;
    }
    var id = results.id.replace(/-results$/, '');
    var form = document.getElementById(id + '-drawer-form');
    var boxes = document.getElementById(id + '-filters');
    if (!form || !boxes) {
        return;
    }
    var clear = asker.closest('[data-record-list-clear]');
    boxes.replaceChildren();
    if (!clear) {
        new FormData(form).forEach(function (value, name) {
            var box = document.createElement('input');
            box.type = 'hidden';
            box.name = name;
            box.value = value;
            boxes.append(box);
        });
    }
    var bar = clear && document.querySelector('#' + id + '-search .phx-search');
    if (bar) {
        bar.querySelector('.phx-search__input').value = '';
        bar.querySelector('[data-search-icon]').classList.remove('phx-hidden');
        bar.querySelector('[data-search-clear]').classList.add('phx-hidden');
    }
});
