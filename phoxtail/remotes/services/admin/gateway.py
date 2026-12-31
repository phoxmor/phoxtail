from typing import TYPE_CHECKING

from .operations import RemoteServiceAdminCreate, RemoteServiceAdminDelete, RemoteServiceAdminUpdate

if TYPE_CHECKING:
    from phoxtail.core.authorization import AuthorizationContext

    from ...models import Remote
    from ..base import RemoteService


class RemoteServiceAdminGateway:
    """Every write to a remote. actor is who does it, and how they came in."""

    def __init__(self, service: "RemoteService") -> None:
        self.service = service

    def create(self, actor: "AuthorizationContext", **data) -> "Remote":
        """
        Connect a remote, once it answers and takes the token.

        Raises:
            PermissionDenied: If the person doesn't have permission
            ValidationError: If a field is refused, or the remote does not answer as it should
        """
        return RemoteServiceAdminCreate(self.service).execute(actor, **data)

    def update(self, actor: "AuthorizationContext", **data) -> "Remote":
        """
        Change the fields given; the others stay as they are. A new address
        needs the token given again, and a new address or token is tried on
        the remote first.

        Raises:
            PermissionDenied: If the person doesn't have permission
            ValidationError: If a field is refused, the remote does not answer
                as it should, or it is gone
        """
        return RemoteServiceAdminUpdate(self.service).execute(actor, **data)

    def delete(self, actor: "AuthorizationContext") -> None:
        """
        Disconnect the remote.

        Raises:
            PermissionDenied: If the person doesn't have permission
            ValidationError: If the remote is gone
        """
        return RemoteServiceAdminDelete(self.service).execute(actor)
