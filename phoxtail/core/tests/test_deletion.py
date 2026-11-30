"""Asking whether Django would refuse a delete, and refusing snippet deletes it would refuse."""

import pytest
from django.contrib.messages.storage.cookie import CookieStorage
from django.urls import resolve, reverse

from phoxtail.core.deletion import count_by_model, protected_objects
from phoxtail.core.tests.testapp.models import Folder, Label, Note, Pin, Signature, Tag
from phoxtail.core.wagtail_hooks import refuse_protected_snippet_delete

pytestmark = pytest.mark.django_db


class TestProtectedObjects:
    def test_an_unused_row_has_none(self):
        assert protected_objects([Folder.objects.create(name="a")]) == []

    def test_a_protect_link_names_its_rows(self):
        folder = Folder.objects.create(name="a")
        note = Note.objects.create(folder=folder)

        assert protected_objects([folder]) == [note]

    def test_a_restrict_link_names_its_rows(self):
        tag = Tag.objects.create(name="t")
        label = Label.objects.create(folder=Folder.objects.create(name="a"), tag=tag)

        assert protected_objects([tag]) == [label]

    def test_a_restrict_link_lets_through_a_delete_that_removes_its_rows(self):
        folder = Folder.objects.create(name="a")
        Label.objects.create(folder=folder, tag=Tag.objects.create(name="t"))

        assert protected_objects([folder]) == []

    def test_nothing_is_deleted(self):
        folder = Folder.objects.create(name="a")
        Note.objects.create(folder=folder)
        Label.objects.create(folder=folder, tag=Tag.objects.create(name="t"))

        protected_objects([folder])

        assert Folder.objects.count() == 1
        assert Label.objects.count() == 1

    def test_no_objects_have_none(self):
        assert protected_objects([]) == []


class TestCountByModel:
    def test_counts_each_model_with_its_singular_or_plural_name(self):
        folder = Folder.objects.create(name="a")
        notes = [Note.objects.create(folder=folder) for _ in range(2)]
        pin = Pin.objects.create(folder=folder)

        assert count_by_model([*notes, pin]) == [(2, "notes"), (1, "pin")]

    @pytest.mark.parametrize(
        "name, in_sentence",
        [
            ("Reservations", "reservations"),
            ("Credit Balances", "credit balances"),
            ("API tokens", "API tokens"),
            ("Κρατήσεις", "κρατήσεις"),
            ("A", "a"),
        ],
    )
    def test_names_sit_inside_a_sentence_and_acronyms_keep_their_capitals(self, name, in_sentence):
        from phoxtail.core.deletion import _in_sentence

        assert _in_sentence(name) == in_sentence


def _call(rf, user, method, url, data=None):
    """Run the admin view behind ``url`` as ``user``, with messages kept on the request."""
    request = getattr(rf, method)(url, data or {})
    request.user = user
    request._messages = CookieStorage(request)
    match = resolve(request.path_info)
    return request, match.func(request, *match.args, **match.kwargs)


def _messages(request):
    return [str(message) for message in request._messages._queued_messages]


@pytest.mark.urls("phoxtail.core.tests.admin_urls")
class TestSnippetDelete:
    def _delete_url(self, obj):
        return reverse(obj.snippet_viewset.get_url_name("delete"), args=[obj.pk])

    def _bulk_url(self, objs):
        meta = objs[0]._meta
        url = reverse("wagtail_bulk_action", args=[meta.app_label, meta.model_name, "delete"])
        return url + "?" + "&".join(f"id={obj.pk}" for obj in objs)

    def test_refuses_a_single_delete_django_would_refuse(self, rf, superuser):
        folder = Folder.objects.create(name="Reports")
        Note.objects.create(folder=folder)

        request, response = _call(rf, superuser, "post", self._delete_url(folder))

        assert response.status_code == 302
        assert response["Location"] == reverse(Folder.snippet_viewset.get_url_name("list"))
        assert Folder.objects.filter(pk=folder.pk).exists()
        assert _messages(request) == ["“Reports” can't be deleted while other items use it: 1 note."]

    def test_refuses_on_the_confirm_screen_too(self, rf, superuser):
        folder = Folder.objects.create(name="Reports")
        Note.objects.create(folder=folder)

        _request, response = _call(rf, superuser, "get", self._delete_url(folder))

        assert response.status_code == 302

    def test_refuses_a_restrict_link(self, rf, superuser):
        tag = Tag.objects.create(name="Urgent")
        Label.objects.create(folder=Folder.objects.create(name="a"), tag=tag)

        request, response = _call(rf, superuser, "post", self._delete_url(tag))

        assert response.status_code == 302
        assert Tag.objects.filter(pk=tag.pk).exists()
        assert _messages(request) == ["“Urgent” can't be deleted while other items use it: 1 label."]

    def test_goes_back_to_a_safe_next(self, rf, superuser):
        folder = Folder.objects.create(name="Reports")
        Note.objects.create(folder=folder)
        edit_url = reverse(Folder.snippet_viewset.get_url_name("edit"), args=[folder.pk])

        _request, response = _call(rf, superuser, "post", self._delete_url(folder), {"next": edit_url})

        assert response["Location"] == edit_url

    def test_ignores_an_unsafe_next(self, rf, superuser):
        folder = Folder.objects.create(name="Reports")
        Note.objects.create(folder=folder)

        _request, response = _call(rf, superuser, "post", self._delete_url(folder), {"next": "https://evil.example/"})

        assert response["Location"] == reverse(Folder.snippet_viewset.get_url_name("list"))

    def test_a_user_who_may_not_delete_learns_nothing_of_its_uses(self, rf, django_user_model):
        """Permission comes first: someone who may not delete sees no list of what uses the item."""
        from django.contrib.auth.models import Permission

        editor = django_user_model.objects.create_user(username="editor", email="editor@example.com", password="x")
        editor.user_permissions.add(Permission.objects.get(codename="access_admin"))
        folder = Folder.objects.create(name="Reports")
        Note.objects.create(folder=folder)

        for method, url in (("get", self._delete_url(folder)), ("post", self._bulk_url([folder]))):
            request, _response = _call(rf, editor, method, url)
            assert not any("can't be deleted" in message for message in _messages(request))
        assert Folder.objects.filter(pk=folder.pk).exists()

    def test_lets_a_delete_through(self, rf, superuser):
        folder = Folder.objects.create(name="Reports")
        Label.objects.create(folder=folder, tag=Tag.objects.create(name="t"))

        _request, response = _call(rf, superuser, "post", self._delete_url(folder))

        assert response.status_code == 302
        assert not Folder.objects.filter(pk=folder.pk).exists()
        assert not Label.objects.exists()

    def test_refuses_a_bulk_delete_naming_each_blocked_item(self, rf, superuser):
        used = [Folder.objects.create(name=name) for name in ("Reports", "Drafts")]
        for folder in used:
            Note.objects.create(folder=folder)
        unused = Folder.objects.create(name="Empty")

        request, response = _call(rf, superuser, "post", self._bulk_url([*used, unused]))

        assert response.status_code == 302
        assert Folder.objects.count() == 3
        assert _messages(request) == [
            "2 of the selected items can't be deleted while other items use them: “Reports”, “Drafts”."
        ]

    def test_lets_a_bulk_delete_through(self, rf, superuser):
        folders = [Folder.objects.create(name=name) for name in ("a", "b")]

        _request, response = _call(rf, superuser, "post", self._bulk_url(folders))

        assert response.status_code == 302
        assert not Folder.objects.exists()


@pytest.mark.urls("phoxtail.core.tests.admin_urls")
class TestUserDelete:
    """Wagtail's Users screens refuse a user delete Django would refuse, with a message, single and bulk."""

    def test_refuses_a_single_delete(self, rf, superuser, django_user_model):
        signer = django_user_model.objects.create_user(username="signer", email="signer@example.com", password="x")
        Signature.objects.create(user=signer)

        request, response = _call(rf, superuser, "post", reverse("wagtailusers_users:delete", args=[signer.pk]))

        assert response.status_code == 302
        assert response["Location"] == reverse("wagtailusers_users:index")
        assert django_user_model.objects.filter(pk=signer.pk).exists()
        assert _messages(request) == [f"“{signer}” can't be deleted while other items use it: 1 signature."]

    def test_refuses_a_bulk_delete(self, rf, superuser, django_user_model):
        signer = django_user_model.objects.create_user(username="signer", email="signer@example.com", password="x")
        Signature.objects.create(user=signer)
        other = django_user_model.objects.create_user(username="other", email="other@example.com", password="x")
        meta = django_user_model._meta
        url = reverse("wagtail_bulk_action", args=[meta.app_label, meta.model_name, "delete"])

        request, response = _call(rf, superuser, "post", f"{url}?id={signer.pk}&id={other.pk}")

        assert response.status_code == 302
        assert django_user_model.objects.filter(pk__in=[signer.pk, other.pk]).count() == 2
        assert _messages(request) == [f"“{signer}” can't be deleted while other items use it: 1 signature."]

    def test_lets_a_user_delete_through(self, rf, superuser, django_user_model):
        plain = django_user_model.objects.create_user(username="plain", email="plain@example.com", password="x")

        _request, response = _call(rf, superuser, "post", reverse("wagtailusers_users:delete", args=[plain.pk]))

        assert response.status_code == 302
        assert not django_user_model.objects.filter(pk=plain.pk).exists()


class TestIndexedProtection:
    """Where Wagtail's reference index already shows a PROTECT link, Wagtail's own screen refuses."""

    def test_the_hook_steps_aside(self, rf, superuser):
        folder = Folder.objects.create(name="Reports")
        Pin.objects.create(folder=folder)
        Note.objects.create(folder=folder)
        request = rf.post("/")
        request.user = superuser
        request._messages = CookieStorage(request)

        assert refuse_protected_snippet_delete(request, [folder]) is None
        assert _messages(request) == []
