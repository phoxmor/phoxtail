from typing import TYPE_CHECKING

from django.db import transaction

if TYPE_CHECKING:
    from ...base import RemoteService


class RemoteServiceAdminDelete:
    """Admin operation: disconnect a remote. What was installed from it stays."""

    def __init__(self, service: "RemoteService") -> None:
        self.service = service

    def authorize(self) -> None:
        pass

    def validate(self) -> None:
        pass

    def perform(self) -> None:
        with transaction.atomic():
            self.service.lock().delete()

    def execute(self) -> None:
        self.authorize()
        self.validate()
        return self.perform()
