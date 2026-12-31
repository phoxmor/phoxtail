from typing import TYPE_CHECKING

from django.db import IntegrityError, transaction

if TYPE_CHECKING:
    from ....models import Remote
    from ...base import RemoteService


class RemoteServiceAdminCreate:
    """Admin operation: connect a remote. The rules of the fields are the model's."""

    def __init__(self, service: "RemoteService") -> None:
        self.service = service

    def authorize(self) -> None:
        pass

    def validate(self, **data) -> None:
        remote = self._build(data)
        self.service.check_connection(remote.base_url, remote.token)

    def perform(self, **data) -> "Remote":
        remote = self._build(data)
        try:
            with transaction.atomic():
                remote.save()
        except IntegrityError:
            # Its name or address taken meanwhile: refused as any taken one.
            self._build(data)
            raise
        return remote

    def execute(self, **data) -> "Remote":
        self.authorize()
        self.validate(**data)
        return self.perform(**data)

    @staticmethod
    def _build(data: dict) -> "Remote":
        from ....models import Remote

        remote = Remote(**data)
        remote.full_clean()
        return remote
