from functools import cached_property
from typing import TYPE_CHECKING, Optional

from django.utils import timezone

if TYPE_CHECKING:
    from ..models import AccessToken
    from .admin.gateway import AccessTokenServiceAdminGateway


class AccessTokenService:
    """Service layer for AccessToken operations.

    Like the Users service, this one is orchestration-heavy and
    validation-light: the hashing and random-bytes generation are provided
    by the stdlib (`secrets`, `hashlib`), so the service focuses on
    assembling the parts and enforcing invariants the model alone cannot
    express (non-empty scopes, future-dated expiries, idempotent revoke).
    """

    def __init__(self, token: Optional["AccessToken"] = None) -> None:
        self.token = token

    @cached_property
    def admin(self) -> "AccessTokenServiceAdminGateway":
        from .admin.gateway import AccessTokenServiceAdminGateway

        return AccessTokenServiceAdminGateway(self)

    def get_token_fingerprint(self):
        """The two ends of the raw token, enough to recognize it by."""
        return f"{self.token.prefix}…{self.token.suffix}"

    def is_expired(self):
        """Whether the token's expiry has passed, revoked or not."""
        return self.token.expires_at is not None and self.token.expires_at < timezone.now()

    def is_active(self):
        """Whether the token still opens anything: neither revoked nor expired."""
        return self.token.revoked_at is None and not self.is_expired()

    def get_user_email(self):
        """The email of the token's owner."""
        return self.token.user.email

    def get_user_username(self):
        """The username of the token's owner."""
        return self.token.user.username

    def get_user_first_name(self):
        """The first name of the token's owner."""
        return self.token.user.first_name

    def get_user_last_name(self):
        """The last name of the token's owner."""
        return self.token.user.last_name
