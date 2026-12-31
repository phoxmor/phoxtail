"""HTMX views for the Remotes settings admin.

Manages connection objects (Remote) — add, edit, disconnect, search. No
browse or install here; those live in phoxtail.streams (sync). Each drawer is
a core modal drawer. An action that went through answers with events
(:func:`phoxtail.core.htmx.changed`): the list listens for a change to
:class:`Remote` and redraws itself. A refused save redraws its fields out of
band.
"""

from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _
from wagtail.search.backends import get_search_backend

from phoxtail.core.authorization import get_actor
from phoxtail.core.htmx import changed
from phoxtail.remotes.models import Remote
from phoxtail.remotes.permissions import remotes_permission_required
from phoxtail.remotes.services import RemoteService

from .forms import RemoteAddForm, RemoteEditForm, RemoteSearchForm

_T = "phoxtail_remotes/admin/remotes"

PAGE_SIZE = 12


def _list_context(request):
    """The list: the search, and the page of remotes it matches."""
    form = RemoteSearchForm(request.GET)
    form.is_valid()
    q = form.cleaned_data.get("search", "").strip()
    qs = Remote.objects.all()
    if q:
        qs = get_search_backend().autocomplete(q, qs)
    page = Paginator(qs, PAGE_SIZE).get_page(form.cleaned_data.get("page"))
    return {"search_form": form, "remotes": page, "q": q}


# ─────────────────────────────────────────────────────────────────
# List
# ─────────────────────────────────────────────────────────────────


@remotes_permission_required("view_remote")
def admin_remotes_index(request):
    context = _list_context(request)
    if request.htmx:
        return render(request, f"{_T}/partials/remotes.html", context)
    return render(request, f"{_T}/index.html", context)


@remotes_permission_required("view_remote")
def admin_remotes_search(request):
    """A search or a page: the list redrawn out of band."""
    return render(request, f"{_T}/partials/forms/search/form_response.html", _list_context(request))


# ─────────────────────────────────────────────────────────────────
# Add
# ─────────────────────────────────────────────────────────────────


@remotes_permission_required("view_remote", "add_remote")
def admin_remote_add_form(request):
    return render(request, f"{_T}/partials/forms/add/form.html", {"form": RemoteAddForm()})


@remotes_permission_required("view_remote", "add_remote")
def admin_remote_add(request):
    if request.method != "POST":
        return HttpResponse(status=405)

    form = RemoteAddForm(request.POST)
    if form.is_valid():
        try:
            remote = RemoteService().admin.create(get_actor(request), **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            return changed(Remote, _("Remote '%(name)s' connected.") % {"name": remote.name})
    return _refused(request, "add", form)


def _refused(request, folder, form, **context):
    """The drawer's fields redrawn with their errors; what is no field's own is a toast."""
    for error in form.non_field_errors():
        messages.error(request, error)
    return render(request, f"{_T}/partials/forms/{folder}/form_response.html", {"form": form, **context})


# ─────────────────────────────────────────────────────────────────
# Edit
# ─────────────────────────────────────────────────────────────────


@remotes_permission_required("view_remote")
def admin_remote_edit_form(request, remote_id):
    """The remote's drawer: to edit, or only to read without the permission to change it."""
    remote = get_object_or_404(Remote, pk=remote_id)
    form = RemoteEditForm(instance=remote)
    read_only = not request.user.has_perm("phoxtail_remotes.change_remote")
    if read_only:
        for field in form.fields.values():
            field.disabled = True
    context = {"form": form, "remote": remote, "read_only": read_only}
    return render(request, f"{_T}/partials/forms/edit/form.html", context)


@remotes_permission_required("view_remote", "change_remote")
def admin_remote_edit(request, remote_id):
    if request.method != "POST":
        return HttpResponse(status=405)

    remote = get_object_or_404(Remote, pk=remote_id)
    form = RemoteEditForm(request.POST, instance=remote)
    if form.is_valid():
        try:
            remote = remote.service.admin.update(get_actor(request), **form.get_changes())
        except ValidationError as error:
            form.add_error(None, error)
        else:
            return changed(Remote, _("Remote '%(name)s' updated.") % {"name": remote.name})
    return _refused(request, "edit", form, remote=remote)


# ─────────────────────────────────────────────────────────────────
# Disconnect
# ─────────────────────────────────────────────────────────────────


@remotes_permission_required("view_remote", "delete_remote")
def admin_remote_delete(request, remote_id):
    if request.method != "POST":
        return HttpResponse(status=405)
    remote = get_object_or_404(Remote, pk=remote_id)
    try:
        remote.service.admin.delete(get_actor(request))
    except ValidationError as error:
        # Gone meanwhile: the list redraws without it.
        return changed(Remote, " ".join(error.messages), "error")
    return changed(Remote, _("Remote '%(name)s' disconnected.") % {"name": remote.name})
