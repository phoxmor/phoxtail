from datetime import timedelta

import pytest
from django.utils import timezone

from phoxtail.tokens.filters import AccessTokenFilterSet, AccessTokenStatus
from phoxtail.tokens.models import AccessToken

from .factories import AccessTokenFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def tokens(user, other_user):
    """A spread of tokens covering every status × ownership combination."""
    return {
        "active_self": AccessTokenFactory(user=user, name="Active Self"),
        "expired_self": AccessTokenFactory(
            user=user,
            name="Expired Self",
            expires_at=timezone.now() - timedelta(days=1),
        ),
        "revoked_self": AccessTokenFactory(user=user, name="Revoked Self", revoked_at=timezone.now()),
        "active_other": AccessTokenFactory(user=other_user, name="Active Other"),
    }


class TestStatusFilter:
    def test_active_only(self, tokens):
        qs = AccessToken.objects.all()
        f = AccessTokenFilterSet({"filter-status": AccessTokenStatus.ACTIVE}, queryset=qs)
        names = set(f.qs.values_list("name", flat=True))
        assert names == {"Active Self", "Active Other"}

    def test_expired_only(self, tokens):
        qs = AccessToken.objects.all()
        f = AccessTokenFilterSet({"filter-status": AccessTokenStatus.EXPIRED}, queryset=qs)
        assert set(f.qs.values_list("name", flat=True)) == {"Expired Self"}

    def test_revoked_only(self, tokens):
        qs = AccessToken.objects.all()
        f = AccessTokenFilterSet({"filter-status": AccessTokenStatus.REVOKED}, queryset=qs)
        assert set(f.qs.values_list("name", flat=True)) == {"Revoked Self"}

    def test_revoked_then_expired_classified_as_revoked(self, user):
        AccessTokenFactory(
            user=user,
            name="Both",
            expires_at=timezone.now() - timedelta(days=1),
            revoked_at=timezone.now(),
        )
        qs = AccessToken.objects.all()
        active = AccessTokenFilterSet({"filter-status": AccessTokenStatus.ACTIVE}, queryset=qs).qs
        expired = AccessTokenFilterSet({"filter-status": AccessTokenStatus.EXPIRED}, queryset=qs).qs
        revoked = AccessTokenFilterSet({"filter-status": AccessTokenStatus.REVOKED}, queryset=qs).qs
        assert "Both" not in {t.name for t in active}
        assert "Both" not in {t.name for t in expired}
        assert "Both" in {t.name for t in revoked}

    def test_no_status_returns_all(self, tokens):
        qs = AccessToken.objects.all()
        f = AccessTokenFilterSet({}, queryset=qs)
        assert f.qs.count() == qs.count()


class TestUserFilterVisibility:
    def test_user_filter_hidden_when_cannot_manage_all(self):
        f = AccessTokenFilterSet({}, queryset=AccessToken.objects.all(), can_manage_all=False)
        assert "user" not in f.filters
        assert "user" not in f.form.fields

    def test_user_filter_visible_when_can_manage_all(self):
        f = AccessTokenFilterSet({}, queryset=AccessToken.objects.all(), can_manage_all=True)
        assert "user" in f.filters
        assert "user" in f.form.fields

    def test_user_filter_filters_by_owner(self, tokens, user):
        qs = AccessToken.objects.all()
        f = AccessTokenFilterSet(
            {"filter-user": str(user.id)},
            queryset=qs,
            can_manage_all=True,
        )
        assert all(t.user_id == user.id for t in f.qs)
