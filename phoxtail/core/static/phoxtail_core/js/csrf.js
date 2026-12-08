/**
 * Django's CSRF token on every htmx request that changes something.
 *
 * A form carries the token as a hidden input; a button outside one (a delete
 * in a drawer's card or footer) sends none, and Django refuses it with 403.
 * Before htmx sends a request (htmx:configRequest) this adds the token as the
 * X-CSRFToken header, so no template repeats it by hand.
 *
 * The token comes from Django's csrftoken cookie, as Django's docs advise; a
 * site that hides the cookie from scripts (CSRF_COOKIE_HTTPONLY,
 * CSRF_USE_SESSIONS) falls back to a form's token on the page. Safe methods
 * (GET, HEAD, OPTIONS, TRACE) need none, a request to another origin never
 * gets it, and a header a template set itself (hx-headers, any case) stays:
 * a second one would join it into "a, b", which Django refuses.
 *
 * One listener on the document, so it needs no element when it loads.
 */
(function () {
    var SAFE = ['get', 'head', 'options', 'trace'];
    var HEADER = /^x-csrftoken$/i;

    function token() {
        var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        if (match) {
            return match[1];
        }
        var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return input ? input.value : '';
    }

    document.addEventListener('htmx:configRequest', function (event) {
        var detail = event.detail;
        if (SAFE.indexOf(String(detail.verb).toLowerCase()) !== -1) {
            return;
        }
        if (new URL(detail.path, document.baseURI).origin !== window.location.origin) {
            return;
        }
        if (Object.keys(detail.headers).some(function (name) { return HEADER.test(name); })) {
            return;
        }
        var value = token();
        if (value) {
            detail.headers['X-CSRFToken'] = value;
        }
    });
})();
