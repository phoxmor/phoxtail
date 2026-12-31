"""Django's own permissions on remotes: what each opens, and what is locked without it."""

from importlib import import_module
from unittest import mock

import httpx
import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from phoxtail.core.authorization import AuthorizationContext
from phoxtail.remotes.models import Remote
from phoxtail.remotes.services import RemoteService
from phoxtail.remotes.wagtail_hooks import register_remotes_permissions

from .test_admin_views import call

pytestmark = [pytest.mark.django_db, pytest.mark.urls("phoxtail.remotes.tests.admin_urls")]

LOCKED = "phx-button--locked"
ALL = {"view_remote", "add_remote", "change_remote", "delete_remote"}


@pytest.fixture
def remote():
    return Remote.objects.create(name="Registry", base_url="https://registry.example.com", token="secret-token-1234")


def permissions(*codenames):
    found = Permission.objects.filter(content_type__app_label="phoxtail_remotes", codename__in=codenames)
    assert len(found) == len(codenames)
    return found


def person(*codenames):
    user = get_user_model().objects.create_user(username="lab", email="lab@example.com", password="x")
    user.user_permissions.set(permissions(*codenames))
    return user


def names(holder):
    return {permission.codename for permission in holder.all()}


class TestScreen:
    def test_connect_is_locked_without_permission(self, remote):
        html = call("admin_remotes_index", person("view_remote")).content.decode()

        assert "Registry" in html
        assert LOCKED in html
        assert reverse("remotes:add_form") not in html

    def test_connect_is_not_locked_with_permission(self, remote):
        html = call("admin_remotes_index", person("view_remote", "add_remote")).content.decode()

        assert LOCKED not in html
        assert reverse("remotes:add_form") in html

    def test_the_drawer_only_shows_the_remote_without_permission(self, remote):
        html = call("admin_remote_edit_form", person("view_remote"), remote_id=remote.pk).content.decode()

        assert html.count(LOCKED) == 2
        assert 'type="submit"' not in html
        assert reverse("remotes:delete", args=[remote.pk]) not in html
        assert 'name="token"' not in html
        assert "secret…1234" in html
        assert "secret-token-1234" not in html

    def test_save_and_disconnect_each_ask_for_their_own(self, remote):
        editor = person("view_remote", "change_remote")
        html = call("admin_remote_edit_form", editor, remote_id=remote.pk).content.decode()
        assert (html.count(LOCKED), 'type="submit"' in html) == (1, True)

        editor.user_permissions.set(permissions("view_remote", "delete_remote"))
        editor = get_user_model().objects.get(pk=editor.pk)
        html = call("admin_remote_edit_form", editor, remote_id=remote.pk).content.decode()
        assert (html.count(LOCKED), 'type="submit"' in html) == (1, False)
        assert reverse("remotes:delete", args=[remote.pk]) in html


@pytest.mark.parametrize(
    "view, method, missing",
    [
        ("admin_remotes_index", "get", "view_remote"),
        ("admin_remotes_search", "get", "view_remote"),
        ("admin_remote_edit_form", "get", "view_remote"),
        ("admin_remote_add_form", "get", "add_remote"),
        ("admin_remote_add", "post", "add_remote"),
        ("admin_remote_edit", "post", "change_remote"),
        ("admin_remote_delete", "post", "delete_remote"),
    ],
)
def test_the_server_refuses_without_the_permission(remote, view, method, missing):
    takes_a_remote = view.startswith(("admin_remote_edit", "admin_remote_delete"))
    # manage_remotes, the Sync screen's, opens nothing here.
    almost = person("manage_remotes", *(ALL - {missing}))
    response = call(view, almost, method, **({"remote_id": remote.pk} if takes_a_remote else {}))

    assert response.status_code == 204
    assert "You do not have permission" in response["HX-Trigger"]
    assert Remote.objects.filter(pk=remote.pk, name="Registry").exists()


@pytest.mark.parametrize("action", ["add", "change", "delete"])
@pytest.mark.parametrize("missing", ["view", "its own"])
def test_the_service_refuses_too_before_it_connects(remote, action, missing):
    almost = AuthorizationContext(user=person(*(ALL - {"view_remote" if missing == "view" else f"{action}_remote"})))
    changes = {"name": "Peer", "base_url": "https://peer.example.com", "token": "abc"}
    writes = {
        "add": lambda: RemoteService().admin.create(almost, **changes),
        "change": lambda: remote.service.admin.update(almost, **changes),
        "delete": lambda: remote.service.admin.delete(almost),
    }
    with mock.patch.object(httpx, "get") as ping, pytest.raises(PermissionDenied):
        writes[action]()

    ping.assert_not_called()
    assert list(Remote.objects.values_list("name", flat=True)) == ["Registry"]


def test_the_group_page_offers_every_permission():
    assert set(register_remotes_permissions().values_list("codename", flat=True)) == ALL | {"manage_remotes"}


def test_the_migration_gives_them_to_whoever_could_manage_remotes():
    grant = import_module("phoxtail.remotes.migrations.0003_model_permissions").grant_model_permissions
    operator = person("manage_remotes")
    managers, others = Group.objects.create(name="Managers"), Group.objects.create(name="Others")
    managers.permissions.set(permissions("manage_remotes"))
    for _ in range(2):
        grant(apps, None)

    assert names(operator.user_permissions) == ALL | {"manage_remotes"}
    assert names(managers.permissions) == ALL | {"manage_remotes"}
    assert names(others.permissions) == set()

    Permission.objects.filter(codename="manage_remotes").delete()
    grant(apps, None)
