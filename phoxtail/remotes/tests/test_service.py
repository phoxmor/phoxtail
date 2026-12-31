"""The remotes service: every write, and the connection it tries first."""

from unittest import mock

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from phoxtail.core.authorization import AuthorizationContext
from phoxtail.remotes.models import Remote
from phoxtail.remotes.services import RemoteService

pytestmark = pytest.mark.django_db

OLD = "https://registry.example.com"
NEW = "https://new.example.com"
TOKEN = "secret-token-1234"
# What a Phoxtail project answers when it takes the token.
TAKEN = httpx.Response(200, json={"ok": True})


@pytest.fixture
def ping():
    """The remote's answer to the connection test: it takes the token."""
    with mock.patch.object(httpx, "get", return_value=TAKEN) as get:
        yield get


@pytest.fixture
def actor():
    admin = get_user_model().objects.create_superuser(username="lab-admin", email="admin@example.com", password="x")
    return AuthorizationContext(user=admin)


@pytest.fixture
def remote():
    return Remote.objects.create(name="Registry", base_url=OLD, token=TOKEN)


def stored(remote):
    return Remote.objects.values_list("name", "base_url", "token").get(pk=remote.pk)


class TestCreate:
    def test_it_tries_the_connection_then_saves(self, actor, ping):
        remote = RemoteService().admin.create(actor, name="Peer", base_url=f"{NEW}/", token="abc")

        assert stored(remote) == ("Peer", NEW, "abc")
        assert ping.call_args.args == (f"{NEW}/api/ping/",)
        assert ping.call_args.kwargs["headers"] == {"Authorization": "Bearer abc"}

    @pytest.mark.parametrize(
        "answer, reason",
        [
            ({"return_value": httpx.Response(401)}, "Authentication failed. Check your token."),
            ({"return_value": httpx.Response(404)}, "Remote returned 404. Make sure the URL points to a"),
            ({"side_effect": httpx.ConnectTimeout("")}, "Connection timed out."),
            ({"side_effect": httpx.ConnectError("")}, f"Could not reach {NEW}."),
            ({"side_effect": httpx.InvalidURL("bad abc")}, "Connection failed. Check the remote URL and the token."),
            ({"return_value": httpx.Response(200, html="<p>A shop</p>")}, "This doesn't look like a Phoxtail project."),
            ({"return_value": httpx.Response(200, json=["ok"])}, "This doesn't look like a Phoxtail project."),
            ({"return_value": httpx.Response(200, json={"ok": False})}, "This doesn't look like a Phoxtail project."),
        ],
    )
    def test_a_remote_that_does_not_answer_well_is_not_saved(self, actor, answer, reason):
        with mock.patch.object(httpx, "get", **answer), pytest.raises(ValidationError) as refusal:
            RemoteService().admin.create(actor, name="Peer", base_url=NEW, token="abc")

        assert refusal.value.messages[0].startswith(reason)
        assert not Remote.objects.exists()

    def test_a_refused_field_sends_nothing(self, actor, ping, remote):
        with pytest.raises(ValidationError) as refusal:
            RemoteService().admin.create(actor, name=remote.name, base_url=NEW, token="abc")

        assert "name" in refusal.value.message_dict
        ping.assert_not_called()

    def test_an_address_taken_while_it_connects_is_refused(self, actor, ping):
        def taken(*args, **kwargs):
            Remote.objects.create(name="First", base_url=NEW, token="t")
            return TAKEN

        ping.side_effect = taken
        with pytest.raises(ValidationError) as refusal:
            RemoteService().admin.create(actor, name="Second", base_url=NEW, token="abc")

        assert "base_url" in refusal.value.message_dict


class TestUpdate:
    def test_a_new_name_alone_tries_no_connection(self, actor, ping, remote):
        remote.service.admin.update(actor, name="Staging", base_url=f"{OLD}/")

        assert stored(remote) == ("Staging", OLD, TOKEN)
        ping.assert_not_called()

    def test_a_new_token_is_tried_first(self, actor, ping, remote):
        remote.service.admin.update(actor, token="new-token")

        assert stored(remote).count("new-token") == 1
        assert ping.call_args.args == (f"{OLD}/api/ping/",)

    def test_a_refused_token_is_not_saved(self, actor, ping, remote):
        ping.return_value = httpx.Response(401)
        with pytest.raises(ValidationError):
            remote.service.admin.update(actor, token="wrong")

        assert stored(remote) == ("Registry", OLD, TOKEN)

    def test_a_new_address_never_gets_the_stored_token(self, actor, ping, remote):
        with pytest.raises(ValidationError) as refusal:
            remote.service.admin.update(actor, base_url=NEW)

        assert refusal.value.message_dict == {"token": ["The address changed: enter the token again."]}
        assert stored(remote) == ("Registry", OLD, TOKEN)
        ping.assert_not_called()

    def test_a_caller_that_already_changed_its_copy_is_refused_too(self, actor, ping, remote):
        # A model form writes on the object it is given before anyone asks.
        remote.base_url = NEW
        with pytest.raises(ValidationError):
            remote.service.admin.update(actor, base_url=NEW)

    def test_a_new_address_with_the_token_is_tried_then_saved(self, actor, ping, remote):
        remote.service.admin.update(actor, base_url=NEW, token=TOKEN)

        assert stored(remote) == ("Registry", NEW, TOKEN)
        assert ping.call_args.args == (f"{NEW}/api/ping/",)

    def test_an_address_changed_meanwhile_is_not_put_back_without_a_token(self, actor, remote):
        operation = remote.service.admin
        with mock.patch(
            "phoxtail.remotes.services.admin.gateway.RemoteServiceAdminUpdate.validate",
            side_effect=lambda **data: Remote.objects.filter(pk=remote.pk).update(base_url=NEW, token="theirs"),
        ):
            with pytest.raises(ValidationError):
                operation.update(actor, name="Staging", base_url=OLD)

        assert stored(remote) == ("Registry", NEW, "theirs")

    def test_a_token_is_saved_only_with_the_address_it_was_tried_on(self, actor, ping, remote):
        def moved(*args, **kwargs):
            Remote.objects.filter(pk=remote.pk).update(base_url=NEW, token="theirs")
            return TAKEN

        ping.side_effect = moved
        remote.service.admin.update(actor, token="mine")

        assert ping.call_args.args == (f"{OLD}/api/ping/",)
        assert stored(remote) == ("Registry", OLD, "mine")

    def test_a_remote_gone_meanwhile_is_refused(self, actor, ping, remote):
        Remote.objects.all().delete()
        with pytest.raises(ValidationError) as refusal:
            remote.service.admin.update(actor, name="Staging")

        assert refusal.value.code == "not_found"


class TestDelete:
    def test_it_removes_the_remote(self, actor, remote):
        remote.service.admin.delete(actor)

        assert not Remote.objects.exists()

    def test_a_remote_gone_meanwhile_is_refused(self, actor, remote):
        Remote.objects.all().delete()
        with pytest.raises(ValidationError) as refusal:
            remote.service.admin.delete(actor)

        assert refusal.value.code == "not_found"


@pytest.mark.parametrize("token, shown", [("", "—"), ("short", "sh…"), (TOKEN, "secret…1234")])
def test_the_fingerprint_never_shows_the_whole_token(token, shown):
    assert Remote(token=token).token_fingerprint == shown
