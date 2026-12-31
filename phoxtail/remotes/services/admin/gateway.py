from typing import TYPE_CHECKING

from .operations import RemoteServiceAdminCreate, RemoteServiceAdminDelete, RemoteServiceAdminUpdate

if TYPE_CHECKING:
    from ...models import Remote
    from ..base import RemoteService


class RemoteServiceAdminGateway:
    """Every write to a remote."""

    def __init__(self, service: "RemoteService") -> None:
        self.service = service

    def create(self, **data) -> "Remote":
        """
        Connect a remote, once it answers and takes the token.

        Raises:
            ValidationError: If a field is refused, or the remote does not answer as it should
        """
        return RemoteServiceAdminCreate(self.service).execute(**data)

    def update(self, **data) -> "Remote":
        """
        Change the fields given; the others stay as they are. A new address
        needs the token given again, and a new address or token is tried on
        the remote first.

        Raises:
            ValidationError: If a field is refused, the remote does not answer
                as it should, or it is gone
        """
        return RemoteServiceAdminUpdate(self.service).execute(**data)

    def delete(self) -> None:
        """
        Disconnect the remote.

        Raises:
            ValidationError: If the remote is gone
        """
        return RemoteServiceAdminDelete(self.service).execute()
