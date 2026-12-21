"""System checks for the account page.

An app's answer to the ``phoxtail_account_field_permissions`` hook is
checked when an account page is drawn, and refused there: every person's
account page would fail. Checked here too, so ``manage.py check``, a test
run and a deploy say so before anyone opens one.
"""

from django.core.checks import Error, register
from django.core.exceptions import ImproperlyConfigured


@register()
def account_field_permissions(app_configs, **kwargs):
    """Does every app's answer name real account fields, each with a tuple
    of permission names?"""
    from wagtail import hooks

    from phoxtail.users.services.public.operations.update import FIELD_PERMISSIONS_HOOK, checked_hook_answer

    errors = []
    for hook in hooks.get_hooks(FIELD_PERMISSIONS_HOOK):
        try:
            checked_hook_answer(hook)
        except ImproperlyConfigured as error:
            errors.append(Error(str(error), id="phoxtail_users.E001"))
    return errors
