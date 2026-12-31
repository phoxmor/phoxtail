from functools import cached_property
from typing import TYPE_CHECKING, Optional

import httpx
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from phoxtail.core.authorization import AuthorizationContext

    from ..models import Remote
    from .admin.gateway import RemoteServiceAdminGateway


class RemoteService:
    """
    The business logic of remotes: connections to other Phoxtail projects.

    Usage:
        RemoteService().admin.create(actor, name="Registry", base_url="https://…", token="…")
        remote.service.admin.update(actor, name="Staging")
    """

    def __init__(self, remote: Optional["Remote"] = None) -> None:
        self.remote = remote

    @cached_property
    def admin(self) -> "RemoteServiceAdminGateway":
        from .admin.gateway import RemoteServiceAdminGateway

        return RemoteServiceAdminGateway(self)

    def get_token_fingerprint(self) -> str:
        """The two ends of the token, enough to recognize it by."""
        assert self.remote is not None, "requires a service bound to a remote"
        token = self.remote.token
        if not token:
            return "—"
        if len(token) <= 8:
            return token[:2] + "…"
        return token[:6] + "…" + token[-4:]

    def lock(self) -> "Remote":
        """
        The remote as the database has it, its row locked until the
        transaction ends (call it inside one).

        Raises:
            ValidationError: If the remote is gone (not_found)
        """
        from ..models import Remote

        return self._read(Remote.objects.select_for_update())

    def read(self) -> "Remote":
        """The remote as the database has it. Raises as lock() does."""
        from ..models import Remote

        return self._read(Remote.objects.all())

    def _read(self, queryset) -> "Remote":
        assert self.remote is not None, "requires a service bound to a remote"
        remote = queryset.filter(pk=self.remote.pk).first()
        if remote is None:
            raise ValidationError(_("This remote no longer exists."), code="not_found")
        return remote

    @staticmethod
    def require_permissions(actor: "AuthorizationContext", *permissions: str) -> None:
        """
        Refuse the actor unless they have all of these permissions.

        Raises:
            PermissionDenied: If one is missing
        """
        if not actor.user.has_perms(permissions):
            raise PermissionDenied

    @staticmethod
    def check_connection(base_url: str, token: str) -> None:
        """
        Ask the project at base_url whether it takes the token. The answer is
        read too: many websites answer any address with a page.

        Raises:
            ValidationError: If it can't be reached, or refuses
        """
        try:
            response = httpx.get(
                f"{base_url}/api/ping/",
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
                follow_redirects=True,
            )
        except httpx.TimeoutException:
            raise ValidationError(_("Connection timed out. Check the remote URL."))
        except httpx.ConnectError:
            raise ValidationError(_("Could not reach %(url)s. Check the remote URL."), params={"url": base_url})
        except Exception:
            # Without httpx's own words: they can quote the token.
            raise ValidationError(_("Connection failed. Check the remote URL and the token."))
        if response.status_code in (401, 403):
            raise ValidationError(_("Authentication failed. Check your token."))
        if not response.is_success:
            raise ValidationError(
                _("Remote returned %(status)s. Make sure the URL points to a Phoxtail project."),
                params={"status": response.status_code},
            )
        try:
            answer = response.json()
        except ValueError:
            answer = None
        if not isinstance(answer, dict) or answer.get("ok") is not True:
            raise ValidationError(_("This doesn't look like a Phoxtail project. Check the remote URL."))
