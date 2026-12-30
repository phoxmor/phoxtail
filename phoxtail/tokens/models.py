from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy
from wagtail.search import index

from phoxtail.core.mixins import AdminURLMixin, UUIDMixin

from .constants import TokenType

# Django registers a model only when its module is imported; loading it
# here keeps that from depending on when Wagtail reads wagtail_hooks.
from .permissions.models import AccessTokensAdminPermission  # noqa: F401
from .services import AccessTokenService


class AccessToken(UUIDMixin, AdminURLMixin, index.Indexed, models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="access_tokens", verbose_name=_("user")
    )
    name = models.CharField(max_length=100, verbose_name=_("name"))
    description = models.TextField(blank=True, verbose_name=_("description"))
    token_type = models.CharField(
        max_length=20, choices=TokenType.choices, default=TokenType.PERSONAL, verbose_name=_("token type")
    )

    # First 8 characters of the raw token ("phxt_" + 3 random). Stored
    # plaintext for display ("phxt_Xf9…wOo"). Not used to narrow the auth
    # lookup — `digest` has a unique index that already makes the lookup
    # O(log n). Prefix exists so users can identify a token in the admin
    # list without ever seeing the secret again.
    prefix = models.CharField(max_length=8, verbose_name=_("prefix"))

    # Last 4 characters of the raw token, stored plaintext for the same
    # display reason — lets users distinguish tokens that share a prefix.
    suffix = models.CharField(max_length=4, verbose_name=_("suffix"))

    # SHA-256 hex digest of the raw token. Fast hashing is correct here:
    # the token body carries 192 bits of entropy so brute force is
    # infeasible; slow KDFs (bcrypt/argon2) exist for low-entropy passwords.
    digest = models.CharField(max_length=64, unique=True, verbose_name=_("digest"))

    # A token is either unrestricted or carries an explicit ceiling; the
    # two are mutually exclusive and the service layer enforces that.
    # There is deliberately no wildcard scope: a "*" would keep granting
    # capabilities that did not exist when the token was issued, so every
    # app installed later would silently widen every old token. A ceiling
    # that rises on its own is not a ceiling.
    unrestricted = models.BooleanField(
        default=False,
        help_text=_(
            "Let this token do anything its owner can do, including "
            "capabilities added to this site in future. Convenient on your "
            "own machine; too broad for anything you hand to another "
            "system. Leave off and choose scopes instead."
        ),
        verbose_name=_("unrestricted"),
    )

    # Scope vocabulary is Django permission codenames
    # ("phoxtail_streams.change_blockvariant"), so there is one vocabulary
    # to learn and none to invent. Not enforced yet; the field exists so
    # tokens created today already carry the metadata enforcement needs.
    scopes = models.JSONField(
        default=list,
        help_text=_(
            "The permissions this token may use, as codenames such as "
            "phoxtail_streams.change_blockvariant. Scopes only ever narrow: "
            "a token can never do something its owner cannot. Required "
            "unless the token is unrestricted."
        ),
        verbose_name=_("scopes"),
    )

    expires_at = models.DateTimeField(null=True, blank=True, verbose_name=_("expires at"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=pgettext_lazy("timestamp", "created at"))
    last_used_at = models.DateTimeField(null=True, blank=True, verbose_name=_("last used at"))
    revoked_at = models.DateTimeField(null=True, blank=True, verbose_name=_("revoked at"))

    search_fields = [
        index.AutocompleteField("name", boost=10),
        index.AutocompleteField("prefix"),
        index.AutocompleteField("suffix"),
        index.SearchField("description"),
        index.AutocompleteField("user_email", boost=5),
        index.AutocompleteField("user_username"),
        index.AutocompleteField("user_first_name"),
        index.AutocompleteField("user_last_name"),
        index.FilterField("user"),
        index.FilterField("token_type"),
        index.FilterField("unrestricted"),
        index.FilterField("revoked_at"),
        index.FilterField("expires_at"),
        index.FilterField("created_at"),
    ]

    class Meta:
        verbose_name = _("API token")
        verbose_name_plural = _("API tokens")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix}…{self.suffix})"

    @property
    def service(self):
        return AccessTokenService(self)

    @property
    def token_fingerprint(self) -> str:
        return self.service.get_token_fingerprint()

    @property
    def is_expired(self) -> bool:
        """Whether its expiry has passed, revoked or not."""
        return self.service.is_expired()

    @property
    def is_active(self) -> bool:
        """Whether it still opens anything: neither revoked nor expired."""
        return self.service.is_active()

    # ── Proxy attributes for autocomplete indexing ──
    # Wagtail indexes attributes on the model itself, not joins. These
    # expose the related user's fields so a token's owner shows up in
    # autocomplete results without a runtime SQL join.
    @property
    def user_email(self) -> str:
        return self.service.get_user_email()

    @property
    def user_username(self) -> str:
        return self.service.get_user_username()

    @property
    def user_first_name(self) -> str:
        return self.service.get_user_first_name()

    @property
    def user_last_name(self) -> str:
        return self.service.get_user_last_name()
