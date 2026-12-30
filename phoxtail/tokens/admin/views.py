"""HTMX views for the access-tokens admin.

The list is a core record list. The drawers and actions are FBVs decorated
with a policy-aware ``permission_required`` helper, each drawer a core modal
drawer. An action that went through answers with events
(:func:`phoxtail.core.htmx.changed`): the list listens for a change to
:class:`AccessToken` and redraws itself. A refused create redraws its
fields out of band; a create answers with the token, once, in place of the
drawer.

Security-relevant details, inlined where they matter:

- The raw token is only ever returned in the direct HTTP response to the
  creating POST. It is never stored in Django messages, never cached by
  proxies (``Cache-Control: no-store``), and never indexed
  (``X-Robots-Tag: noindex``).
- Revoke authorization is enforced *per token* in :func:`can_user_revoke`
  — having ``revoke_access_tokens`` lets you revoke your own tokens;
  revoking someone else's additionally requires ``manage_all_tokens``.
"""

from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.functional import cached_property
from django_htmx.http import trigger_client_event

from phoxtail.core.htmx import change_event, changed, replace_modal
from phoxtail.core.views import RecordListView

from ..filters import AccessTokenFilterSet
from ..models import AccessToken
from ..permissions import (
    AccessTokensPermissionMixin,
    access_tokens_permission_policy,
    access_tokens_permission_required,
)
from ..services import AccessTokenService
from .forms import AccessTokenCreateForm, AccessTokenRevealForm
from .utils import can_user_revoke

_TEMPLATE_ROOT = "phoxtail_tokens/admin"


# ─────────────────────────────────────────────────────────────────
# List
# ─────────────────────────────────────────────────────────────────
class AccessTokenListView(AccessTokensPermissionMixin, RecordListView):
    """The API tokens: the caller's own, or everyone's with ``manage_all_tokens``."""

    required_permissions = ["access_tokens_management"]
    template_name = f"{_TEMPLATE_ROOT}/index.html"
    results_template = f"{_TEMPLATE_ROOT}/partials/results.html"
    filters_template = f"{_TEMPLATE_ROOT}/partials/filters.html"
    filterset_class = AccessTokenFilterSet
    url_name = "access_tokens_management:index"
    changed_models = (AccessToken,)

    @cached_property
    def can_manage_all(self):
        return self._may("manage_all_tokens")

    def _may(self, permission):
        return access_tokens_permission_policy.user_has_permission(self.request.user, permission)

    def get_queryset(self):
        tokens = AccessToken.objects.select_related("user").order_by("-created_at", "pk")
        return tokens if self.can_manage_all else tokens.filter(user=self.request.user)

    def get_filterset(self):
        return self.filterset_class(
            self.request.GET,
            queryset=self.get_queryset(),
            request=self.request,
            can_manage_all=self.can_manage_all,
        )

    def get_context_data(self, **context):
        return super().get_context_data(
            can_manage_all=self.can_manage_all,
            can_create=self._may("create_access_tokens"),
            **context,
        )


# ─────────────────────────────────────────────────────────────────
# Create
# ─────────────────────────────────────────────────────────────────
@access_tokens_permission_required("access_tokens_management", "create_access_tokens")
def admin_token_create_form_view(request):
    """Return the create-token drawer (GET only)."""
    form = AccessTokenCreateForm()
    return render(
        request,
        f"{_TEMPLATE_ROOT}/partials/forms/create/form.html",
        {"form": form},
    )


@access_tokens_permission_required("access_tokens_management", "create_access_tokens")
def admin_token_create_view(request):
    """Handle the create-token submission.

    On success: the drawer becomes the one that shows the raw token, once,
    and the list redraws itself. On failure: the fields are redrawn with
    their errors.
    """
    if request.method != "POST":
        return HttpResponse("Method not allowed", status=405)

    form = AccessTokenCreateForm(request.POST)
    if form.is_valid():
        try:
            token, raw_token = AccessTokenService().admin.create(
                user_id=request.user.id,
                name=form.cleaned_data["name"],
                description=form.cleaned_data["description"],
                scopes=form.cleaned_data["scopes"],
                unrestricted=form.cleaned_data["unrestricted"],
                expires_at=form.cleaned_data["expires_at"],
            )
        except ValidationError as exc:
            for msg in exc.messages:
                messages.error(request, msg)
        else:
            return _revealed(request, token, raw_token)
    else:
        for errs in form.errors.values():
            for err in errs:
                messages.error(request, err)

    return render(
        request,
        f"{_TEMPLATE_ROOT}/partials/forms/create/form_response.html",
        {"form": form},
    )


def _revealed(request, token, raw_token):
    """The dialog that shows a token just created, in place of the Create drawer."""
    response = render(
        request,
        f"{_TEMPLATE_ROOT}/partials/forms/create/revealed.html",
        {
            "token": token,
            "form": AccessTokenRevealForm(initial={"token": raw_token}),
        },
    )
    replace_modal(response)
    trigger_client_event(response, change_event(AccessToken))
    # The response body contains the *only* copy of the raw token that will
    # ever leave the server. Block every caching surface we can name —
    # intermediate proxies, browser back/forward cache, search indexers — so
    # that copy does not outlive the page view.
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response["Pragma"] = "no-cache"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


# ─────────────────────────────────────────────────────────────────
# Detail
# ─────────────────────────────────────────────────────────────────
@access_tokens_permission_required("access_tokens_management")
def admin_token_detail_form_view(request, token_id):
    """Return the token detail drawer (GET only)."""
    token = get_object_or_404(AccessToken, uuid=token_id)
    return render(
        request,
        f"{_TEMPLATE_ROOT}/partials/forms/detail/form.html",
        {
            "token": token,
            "can_revoke": can_user_revoke(request, token),
            "can_manage_all": access_tokens_permission_policy.user_has_permission(request.user, "manage_all_tokens"),
        },
    )


# ─────────────────────────────────────────────────────────────────
# Revoke
# ─────────────────────────────────────────────────────────────────
@access_tokens_permission_required("access_tokens_management", "revoke_access_tokens")
def admin_token_revoke_view(request, token_id):
    """Revoke the given token. POST only. Idempotent."""
    if request.method != "POST":
        return HttpResponse("Method not allowed", status=405)

    token = get_object_or_404(AccessToken, uuid=token_id)
    if not can_user_revoke(request, token):
        return HttpResponse("Forbidden", status=403)

    AccessTokenService(token=token).admin.revoke()
    return changed(AccessToken, f"Token '{token.name}' revoked.")
