"""The locked button: shown when a person doesn't have permission for an action."""

from django.template.loader import render_to_string


def locked_button(**context):
    return " ".join(render_to_string("phoxtail_core/locked_button.html", context).split())


def test_it_says_why_and_sends_nothing():
    html = locked_button(label="Create")

    assert 'type="button"' in html
    assert 'aria-disabled="true"' in html
    assert 'data-locked-message="You do not have permission to perform this action."' in html
    assert "<span>Create</span>" in html
    assert " hx-" not in html


def test_it_can_be_clicked():
    # The disabled attribute would swallow the click that says why.
    assert " disabled" not in locked_button(label="Create")


def test_it_keeps_the_real_buttons_icon_beside_the_lock():
    assert locked_button(label="Revoke").count("<svg") == 1
    assert locked_button(label="Create", icon="plus").count("<svg") == 2


def test_it_keeps_the_real_buttons_size():
    html = locked_button(label="Revoke", modifier="phx-button--full")

    assert 'class="phx-button phx-button--locked phx-button--full"' in html
