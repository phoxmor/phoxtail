"""
How an htmx action answers once it went through.

Usually 204 with three client events (changed): the change (what shows the
thing listens for it and redraws itself), closeModal (modal.js closes the
modal the request came from) and showToast (messages.js says what was done).
An action taken in place, from a modal that stays open (a row's button in a
list the change redraws), leaves closeModal out (close=False).
An action whose result is a modal of its own (a secret shown once) answers
with it in place of the modal it came from (replace_modal). Actions know no
page ids.

A change is announced under its model's name (change_event), the same for
the action that sends it and the page part that listens for it
({% changed_event %}): one rule, no names of an app's own.
"""

from urllib.parse import unquote, urlsplit

from django.apps import apps
from django.conf import settings
from django.db.models import Model
from django.http import HttpResponse, QueryDict
from django_htmx.http import reswap, retarget, trigger_client_event

# How long a modal's content takes to leave before what replaces it arrives:
# the drawers' --phx-drawer-duration (main.css), which its exit runs for.
MODAL_EXIT = "500ms"


def change_event(model):
    """
    The client event a change to *model* is announced under: its Django label,
    lower case, then ":changed" (phoxtail_tokens.accesstoken:changed). *model*
    is a model class or instance, its label ("phoxtail_tokens.AccessToken"),
    or "AUTH_USER_MODEL" for whichever user model the project uses. A label
    that names no installed model raises LookupError.
    """
    if isinstance(model, str):
        model = apps.get_model(settings.AUTH_USER_MODEL if model == "AUTH_USER_MODEL" else model)
    elif isinstance(model, Model):
        model = type(model)
    return f"{model._meta.label_lower}:changed"


def changed(model, message, toast_type="success", response=None, *, close=True):
    """
    Answer an action that went through: 204, a change to *model* announced
    (change_event), the modal the action came from closed, and *message* as a
    toast of *toast_type*. A *response* of the action's own carries the events
    instead of the 204. With *close* False the modal stays open: the change
    still redraws what shows the thing, the modal's own content with it.
    """
    if response is None:
        response = HttpResponse(status=204)
    trigger_client_event(response, change_event(model))
    if close:
        trigger_client_event(response, "closeModal")
    return trigger_client_event(response, "showToast", {"message": message, "type": toast_type})


def page_query(request):
    """
    The query of the page the person sees. A full load's is the request's
    own. An htmx request that redraws part of the page it came from (same
    path, not a boosted link or a history restore, which load a page of
    their own) has the page's in the address the browser shows (htmx's
    HX-Current-URL), which a script may have changed since the page was drawn
    (a tab opened in place). Every other request's is its own. The address
    comes from the browser: read it only against names the page knows.

    django-htmx's current_url_abs_path gives that address only when it is
    this site's (same scheme and host: behind a proxy, Django learns the
    browser's from the forwarded headers). Its path is percent-encoded and
    Django's decoded, so it is decoded to compare (a page under a Greek slug).
    """
    htmx = getattr(request, "htmx", None)
    redraw = htmx and not htmx.boosted and not htmx.history_restore_request
    address = htmx.current_url_abs_path if redraw else None
    current = urlsplit(address) if address else None
    if current is not None and unquote(current.path) == request.path:
        return QueryDict(current.query)
    return request.GET


def replace_modal(response):
    """
    Put *response* in place of the modal content the request came from, at
    whichever level: what was there leaves first with its own motion
    (modal.css, while htmx marks it htmx-swapping), then the response comes in
    with its own. The modal, and the dimmed page behind it, stay.
    """
    retarget(response, "closest [data-modal-content]")
    return reswap(response, f"innerHTML swap:{MODAL_EXIT}")
