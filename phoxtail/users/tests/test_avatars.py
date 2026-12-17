"""One avatar source: a person's phoxtail photo, else their initials, also
inside Wagtail's admin through its get_avatar_url hook."""

from types import SimpleNamespace
from urllib.parse import unquote

import pytest

from phoxtail.users.avatars import avatar_url, initials
from phoxtail.users.wagtail_hooks import phoxtail_avatar_url


def _person(first="", last="", username="someone", avatar=None):
    return SimpleNamespace(first_name=first, last_name=last, avatar=avatar, get_username=lambda: username)


@pytest.mark.parametrize(
    ("person", "expected"),
    [
        (_person("ada", "lovelace"), "AL"),
        (_person("Ada"), "A"),
        (_person(last="Lovelace"), "L"),
        (_person(username="zed"), "Z"),
    ],
)
def test_initials_are_capitals_from_the_names_else_the_username(person, expected):
    assert initials(person) == expected


def test_without_a_photo_the_initials_are_an_image_in_the_address():
    url = avatar_url(_person("ada", "lovelace"), 50)

    assert url.startswith("data:image/svg+xml,")
    assert ">AL</text>" in unquote(url)


def test_initials_are_escaped_inside_the_image():
    assert "&lt;" in unquote(avatar_url(_person("<b"), 50))


def test_the_hook_answers_for_a_person_and_leaves_others_to_wagtail():
    assert phoxtail_avatar_url(_person("ada"), 50).startswith("data:image/svg+xml,")
    assert phoxtail_avatar_url(SimpleNamespace(), 50) is None
