"""The filters of the API Tokens list."""

from __future__ import annotations

import django_filters
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from phoxtail.core.filters import RecordListFilterSet

from .models import AccessToken

User = get_user_model()


class AccessTokenStatus:
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"

    choices = (
        (ACTIVE, pgettext_lazy("token status", "Active")),
        (EXPIRED, _("Expired")),
        (REVOKED, _("Revoked")),
    )


class AccessTokenFilterSet(RecordListFilterSet):
    """Status, and User for someone who may manage everyone's tokens."""

    status = django_filters.ChoiceFilter(
        method="filter_status",
        choices=AccessTokenStatus.choices,
        label=_("Status"),
        empty_label=_("All"),
    )

    user = django_filters.ModelChoiceFilter(
        field_name="user",
        queryset=User.objects.filter(access_tokens__isnull=False).distinct().order_by("email"),
        label=_("User"),
        empty_label=_("All"),
    )

    class Meta:
        model = AccessToken
        fields = ["status", "user"]

    def __init__(self, *args, can_manage_all: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        # Without it the list holds the caller's own tokens alone: the filter
        # is neither drawn, applied nor counted.
        if not can_manage_all:
            del self.filters["user"]

    def filter_status(self, queryset, name, value):
        now = timezone.now()
        if value == AccessTokenStatus.REVOKED:
            return queryset.filter(revoked_at__isnull=False)
        if value == AccessTokenStatus.EXPIRED:
            return queryset.filter(revoked_at__isnull=True, expires_at__lt=now)
        if value == AccessTokenStatus.ACTIVE:
            return queryset.filter(revoked_at__isnull=True).filter(Q(expires_at__isnull=True) | Q(expires_at__gte=now))
        return queryset
