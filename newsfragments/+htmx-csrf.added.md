Every htmx request that changes something now carries Django's CSRF token in
the `X-CSRFToken` header, read from the `csrftoken` cookie (or a form's token on
the page), so a button outside a form no longer needs a hidden token of its
own. Requests to other origins never get it.
