import pytest
from django.test import RequestFactory

from phoxtail.tokens.admin.utils import can_user_revoke

from .conftest import grant_token_permissions
from .factories import AccessTokenFactory

pytestmark = pytest.mark.django_db


class TestCanUserRevoke:
    def test_user_without_revoke_permission_cannot_revoke_own(self, user, access_token):
        req = RequestFactory().get("/")
        req.user = user
        assert can_user_revoke(req, access_token) is False

    def test_user_with_revoke_permission_can_revoke_own(self, user, access_token):
        u = grant_token_permissions(user, "revoke_access_tokens")
        req = RequestFactory().get("/")
        req.user = u
        assert can_user_revoke(req, access_token) is True

    def test_user_with_revoke_only_cannot_revoke_others(self, user, other_user):
        token = AccessTokenFactory(user=other_user)
        u = grant_token_permissions(user, "revoke_access_tokens")
        req = RequestFactory().get("/")
        req.user = u
        assert can_user_revoke(req, token) is False

    def test_user_with_manage_all_can_revoke_others(self, user, other_user):
        token = AccessTokenFactory(user=other_user)
        u = grant_token_permissions(user, "revoke_access_tokens", "manage_all_tokens")
        req = RequestFactory().get("/")
        req.user = u
        assert can_user_revoke(req, token) is True

    def test_manage_all_alone_is_insufficient(self, user, other_user):
        token = AccessTokenFactory(user=other_user)
        u = grant_token_permissions(user, "manage_all_tokens")
        req = RequestFactory().get("/")
        req.user = u
        assert can_user_revoke(req, token) is False

    def test_superuser_can_revoke_anything(self, superuser, other_user):
        token = AccessTokenFactory(user=other_user)
        req = RequestFactory().get("/")
        req.user = superuser
        assert can_user_revoke(req, token) is True
