from datetime import timedelta

import pytest
from django.utils import timezone
from django.utils.datastructures import MultiValueDict

from phoxtail.tokens.filters import MAX_UNUSED_DAYS, AccessTokenAccess, AccessTokenFilterSet, AccessTokenStatus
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
        f = AccessTokenFilterSet({"filter-status": [AccessTokenStatus.ACTIVE]}, queryset=qs)
        names = set(f.qs.values_list("name", flat=True))
        assert names == {"Active Self", "Active Other"}

    def test_expired_only(self, tokens):
        qs = AccessToken.objects.all()
        f = AccessTokenFilterSet({"filter-status": [AccessTokenStatus.EXPIRED]}, queryset=qs)
        assert set(f.qs.values_list("name", flat=True)) == {"Expired Self"}

    def test_revoked_only(self, tokens):
        qs = AccessToken.objects.all()
        f = AccessTokenFilterSet({"filter-status": [AccessTokenStatus.REVOKED]}, queryset=qs)
        assert set(f.qs.values_list("name", flat=True)) == {"Revoked Self"}

    def test_several_at_once(self, tokens):
        assert names(status=[AccessTokenStatus.EXPIRED, AccessTokenStatus.REVOKED]) == {"Expired Self", "Revoked Self"}
        assert len(names(status=[AccessTokenStatus.ACTIVE, AccessTokenStatus.EXPIRED, AccessTokenStatus.REVOKED])) == 4

    def test_revoked_then_expired_classified_as_revoked(self, user):
        AccessTokenFactory(
            user=user,
            name="Both",
            expires_at=timezone.now() - timedelta(days=1),
            revoked_at=timezone.now(),
        )
        qs = AccessToken.objects.all()
        active = AccessTokenFilterSet({"filter-status": [AccessTokenStatus.ACTIVE]}, queryset=qs).qs
        expired = AccessTokenFilterSet({"filter-status": [AccessTokenStatus.EXPIRED]}, queryset=qs).qs
        revoked = AccessTokenFilterSet({"filter-status": [AccessTokenStatus.REVOKED]}, queryset=qs).qs
        assert "Both" not in {t.name for t in active}
        assert "Both" not in {t.name for t in expired}
        assert "Both" in {t.name for t in revoked}

    def test_no_status_returns_all(self, tokens):
        qs = AccessToken.objects.all()
        f = AccessTokenFilterSet({}, queryset=qs)
        assert f.qs.count() == qs.count()


def names(**query):
    data = MultiValueDict(
        {f"filter-{name}": value if isinstance(value, list) else [value] for name, value in query.items()}
    )
    return {token.name for token in AccessTokenFilterSet(data, queryset=AccessToken.objects.all()).qs}


class TestAccessFilter:
    def test_it_tells_the_unrestricted_from_the_limited(self, user):
        AccessTokenFactory(user=user, name="All", unrestricted=True, scopes=[])
        AccessTokenFactory(user=user, name="Some", unrestricted=False, scopes=["cms:read"])

        assert names(access=AccessTokenAccess.UNRESTRICTED) == {"All"}
        assert names(access=AccessTokenAccess.LIMITED) == {"Some"}
        assert names() == {"All", "Some"}


class TestUnusedDaysFilter:
    @pytest.fixture(autouse=True)
    def aged(self, user):
        now = timezone.now()

        def token(name, created, used=None):
            pk = AccessTokenFactory(user=user, name=name).pk
            last_used_at = None if used is None else now - timedelta(days=used)
            AccessToken.objects.filter(pk=pk).update(
                created_at=now - timedelta(days=created), last_used_at=last_used_at
            )

        token("Used today", created=200, used=0)
        token("Used long ago", created=200, used=100)
        token("Never used, old", created=200)
        token("Never used, new", created=0)

    def test_a_token_never_used_counts_from_its_creation(self):
        assert names(unused_days="90") == {"Used long ago", "Never used, old"}
        assert names(unused_days="150") == {"Never used, old"}

    def test_the_longest_it_takes_is_ten_years(self):
        assert names(unused_days=str(MAX_UNUSED_DAYS)) == set()

    @pytest.mark.parametrize("days", ["", "0", "-5", "1.5", "abc", "nan", str(MAX_UNUSED_DAYS + 1), "800000", "9e99"])
    def test_a_number_it_refuses_filters_nothing(self, days):
        assert len(names(unused_days=days)) == 4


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
