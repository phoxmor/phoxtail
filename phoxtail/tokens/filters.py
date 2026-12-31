"""The filters of the API Tokens list."""

from __future__ import annotations

from datetime import timedelta

import django_filters
from django import forms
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


class AccessTokenAccess:
    UNRESTRICTED = "unrestricted"
    LIMITED = "limited"

    choices = (
        (UNRESTRICTED, _("Unrestricted")),
        (LIMITED, pgettext_lazy("token access", "Limited")),
    )


# Ten years. Counting back much further reaches dates that do not exist.
MAX_UNUSED_DAYS = 3650


class AccessTokenFilterSet(RecordListFilterSet):
    """Status, Access, how long unused, and User for someone who may manage everyone's tokens."""

    status = django_filters.MultipleChoiceFilter(
        method="filter_status",
        choices=AccessTokenStatus.choices,
        label=_("Status"),
        widget=forms.CheckboxSelectMultiple,
    )

    access = django_filters.ChoiceFilter(
        method="filter_access",
        choices=AccessTokenAccess.choices,
        label=_("Access"),
        empty_label=_("All"),
        widget=forms.RadioSelect,
    )

    unused_days = django_filters.NumberFilter(
        method="filter_unused_days",
        label=_("Unused for at least (days)"),
        help_text=_("A token never used counts from the day it was created."),
        min_value=1,
        max_value=MAX_UNUSED_DAYS,
        decimal_places=0,
    )

    user = django_filters.ModelChoiceFilter(
        field_name="user",
        queryset=User.objects.filter(access_tokens__isnull=False).distinct().order_by("email"),
        label=_("User"),
        empty_label=_("All"),
    )

    class Meta:
        model = AccessToken
        fields = ["status", "access", "unused_days", "user"]

    def __init__(self, *args, can_manage_all: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        # Without it the list holds the caller's own tokens alone: the filter
        # is neither drawn, applied nor counted.
        if not can_manage_all:
            del self.filters["user"]

    def filter_status(self, queryset, name, values):
        """The tokens in any of the statuses picked."""
        now = timezone.now()
        in_status = {
            AccessTokenStatus.ACTIVE: Q(revoked_at__isnull=True)
            & (Q(expires_at__isnull=True) | Q(expires_at__gte=now)),
            AccessTokenStatus.EXPIRED: Q(revoked_at__isnull=True, expires_at__lt=now),
            AccessTokenStatus.REVOKED: Q(revoked_at__isnull=False),
        }
        picked = Q()
        for value in values:
            picked |= in_status[value]
        return queryset.filter(picked)

    def filter_access(self, queryset, name, value):
        return queryset.filter(unrestricted=value == AccessTokenAccess.UNRESTRICTED)

    def filter_unused_days(self, queryset, name, value):
        """A token never used counts from the day it was created."""
        since = timezone.now() - timedelta(days=int(value))
        return queryset.filter(Q(last_used_at__lte=since) | Q(last_used_at__isnull=True, created_at__lte=since))
