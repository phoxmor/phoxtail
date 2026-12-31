"""get_actor: who is asking, however they came in."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory

from phoxtail.core.authorization import AuthorizationContext, get_actor
from phoxtail.tokens.ninja import PhoxtailTokenAuth
from phoxtail.tokens.services import AccessTokenService


@pytest.fixture
def person(db):
    return get_user_model().objects.create_user(username="person", email="person@example.com", password="x")


def test_in_the_browser_it_is_the_person_signed_in(person):
    request = RequestFactory().get("/")
    request.user = person

    assert get_actor(request) == AuthorizationContext(user=person, token=None)


def test_in_the_api_it_is_the_caller_with_their_token(person):
    token, raw = AccessTokenService().admin.create(user_id=person.pk, name="Laptop", unrestricted=True)
    request = RequestFactory().get("/", headers={"Authorization": f"Bearer {raw}"})
    request.user = AnonymousUser()
    request.auth = PhoxtailTokenAuth()(request)

    actor = get_actor(request)

    assert actor.user == person
    assert actor.token.row == token


def test_with_nobody_signed_in_it_has_no_permissions():
    request = RequestFactory().get("/")
    request.user = AnonymousUser()

    assert not get_actor(request).user.has_perm("phoxtail_remotes.view_remote")
