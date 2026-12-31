from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from phoxtail.core.authorization import AuthorizationContext

    from ....models import Remote
    from ...base import RemoteService


class RemoteServiceAdminUpdate:
    """Admin operation: change a remote. The rules of the fields are the model's."""

    def __init__(self, service: "RemoteService") -> None:
        self.service = service

    def authorize(self, actor: "AuthorizationContext") -> None:
        self.service.require_permissions(actor, "phoxtail_remotes.view_remote", "phoxtail_remotes.change_remote")

    def validate(self, **data) -> None:
        remote = self._apply_and_check(self.service.read(), data)
        # A new address always comes with a token (_apply_and_check).
        if "token" in data:
            self.service.check_connection(remote.base_url, remote.token)

    def perform(self, **data) -> "Remote":
        try:
            with transaction.atomic():
                # Asked again on the locked row: its address may have changed
                # while the connection was tried.
                remote = self._apply_and_check(self.service.lock(), data)
                remote.save()
        except IntegrityError:
            # Its name or address taken meanwhile: refused as any taken one.
            self._apply_and_check(self.service.read(), data)
            raise
        return remote

    def execute(self, actor: "AuthorizationContext", **data) -> "Remote":
        self.authorize(actor)
        if "token" in data:
            # The address it is tried on is the address it is saved with.
            data = {"base_url": self.service.read().base_url, **data}
        self.validate(**data)
        return self.perform(**data)

    @staticmethod
    def _apply_and_check(remote: "Remote", data: dict) -> "Remote":
        """
        The remote with its new values, checked. The stored token goes only to
        the address it was given for: sent to a new one, it would be handed to
        whoever answers there.
        """
        address = remote.base_url
        for field, value in data.items():
            setattr(remote, field, value)
        remote.full_clean()
        if remote.base_url != address and "token" not in data:
            raise ValidationError(
                {"token": ValidationError(_("The address changed: enter the token again."), code="token_required")}
            )
        return remote
