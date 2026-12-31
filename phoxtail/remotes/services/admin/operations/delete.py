from typing import TYPE_CHECKING

from django.db import transaction

if TYPE_CHECKING:
    from phoxtail.core.authorization import AuthorizationContext

    from ...base import RemoteService


class RemoteServiceAdminDelete:
    """Admin operation: disconnect a remote. What was installed from it stays."""

    def __init__(self, service: "RemoteService") -> None:
        self.service = service

    def authorize(self, actor: "AuthorizationContext") -> None:
        self.service.require_permissions(actor, "phoxtail_remotes.view_remote", "phoxtail_remotes.delete_remote")

    def validate(self) -> None:
        pass

    def perform(self) -> None:
        with transaction.atomic():
            self.service.lock().delete()

    def execute(self, actor: "AuthorizationContext") -> None:
        self.authorize(actor)
        self.validate()
        return self.perform()
