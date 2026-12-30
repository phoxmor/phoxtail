"""Who may do what with an access token, beyond holding a permission."""

from __future__ import annotations

from django.http import HttpRequest

from ..models import AccessToken
from ..permissions import access_tokens_permission_policy


def can_user_revoke(request: HttpRequest, token: AccessToken) -> bool:
    """Does ``request.user`` have authority to revoke ``token``?

    Rule: revoking *your own* token needs ``revoke_access_tokens``;
    revoking *someone else's* additionally needs ``manage_all_tokens``.
    """
    has_revoke = access_tokens_permission_policy.user_has_permission(request.user, "revoke_access_tokens")
    if not has_revoke:
        return False
    if token.user_id == request.user.id:
        return True
    return access_tokens_permission_policy.user_has_permission(request.user, "manage_all_tokens")
