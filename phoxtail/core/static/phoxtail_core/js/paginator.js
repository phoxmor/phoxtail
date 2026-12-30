/**
 * A paginator's page, asked for from below the list, brings the list's top
 * back into view: the page's column (.phx-list, its header included), or else
 * what the paginator sits in, scrolled to its start in whatever scrolls it
 * (the window, or Wagtail's <main>). It starts with the request, as the redraw
 * may replace the paginator before the answer is in; on the next frame, as
 * measuring the page amid a request that replaces another would restart what
 * the list shows while it waits (record_list.css).
 * A jump, not a smooth scroll: the cards are about to be replaced, and Safari
 * stops a smooth scroll where it is when they are.
 */

document.addEventListener('htmx:beforeRequest', function (event) {
    var paginator = event.target.closest && event.target.closest('.phx-paginator');
    if (!paginator) {
        return;
    }
    var list = paginator.closest('.phx-list') || paginator.parentElement;
    requestAnimationFrame(function () {
        if (list.getBoundingClientRect().top >= 0) {
            return;
        }
        list.scrollIntoView({ block: 'start', behavior: 'instant' });
    });
});
