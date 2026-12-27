/**
 * An htmx request that fails says so, as a toast.
 *
 * htmx leaves the page as it is when a request gets no answer (the connection
 * dropped, or it took too long) or an error for one (400 and over), so a
 * click would seem to do nothing. This shows core's toast (showToast,
 * messages.js) instead. A request htmx gives up for a newer one (an abort) is
 * no failure, and neither is an error a listener of htmx:beforeSwap has dealt
 * with (detail.isError = false).
 *
 * It listens to the request, not to htmx's own error events: htmx sends those
 * to the element that asked, and one a redraw has taken off the page since is
 * heard by nobody. For the same reason an error answer that brings its own
 * toast (HX-Trigger) keeps it only while that element is still there to show
 * it: the server knows better what went wrong.
 *
 * The sentences come from this script's tag, translated. One listener on the
 * document, so it needs no element when it loads.
 */
(function () {
    var messages = document.currentScript.dataset;

    function toast(message) {
        document.body.dispatchEvent(new CustomEvent('showToast', {
            detail: {message: message, type: 'error'}
        }));
    }

    function showsItsOwn(detail) {
        var events = detail.xhr.getResponseHeader('HX-Trigger') || '';
        return events.indexOf('showToast') !== -1 && detail.elt.isConnected;
    }

    document.addEventListener('htmx:beforeRequest', function (event) {
        // htmx's own record of the request; htmx has read the answer, and set
        // "failed", by the time the listeners added here run.
        var detail = event.detail;

        detail.xhr.addEventListener('load', function () {
            if (detail.failed && !showsItsOwn(detail)) {
                toast(messages.messageFailed);
            }
        });
        ['error', 'timeout'].forEach(function (name) {
            detail.xhr.addEventListener(name, function () {
                toast(messages.messageConnection);
            });
        });
    });
})();
