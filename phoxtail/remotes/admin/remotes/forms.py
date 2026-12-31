from django import forms
from django.utils.translation import gettext_lazy as _

from phoxtail.remotes.models import Remote


class RemoteSearchForm(forms.Form):
    """The list's search and page, prefixed so neither meets the Wagtail admin's own names."""

    search = forms.CharField(label=_("Search"), required=False)
    page = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("prefix", "filter")
        super().__init__(*args, **kwargs)


class RemoteAddForm(forms.ModelForm):
    token = forms.CharField(
        label=_("Token"),
        widget=forms.PasswordInput(render_value=False),
        help_text=_("Bearer token issued by the remote. Write-only — never shown after save."),
    )

    class Meta:
        model = Remote
        fields = ["name", "base_url", "token"]
        labels = {"base_url": _("Base URL")}


class RemoteEditForm(forms.ModelForm):
    token = forms.CharField(
        label=_("New token"),
        required=False,
        widget=forms.PasswordInput(render_value=False),
    )

    class Meta:
        model = Remote
        fields = ["name", "base_url", "token"]
        labels = {"base_url": _("Base URL")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["token"].help_text = _("Leave blank to keep %(token)s.") % {
            "token": self.instance.token_fingerprint
        }

    def get_changes(self):
        """What to save. A token left blank is not in it: the stored one stays."""
        return {name: value for name, value in self.cleaned_data.items() if name != "token" or value}
