from allauth.account.forms import LoginForm as AllauthLoginForm
from allauth.account.forms import SignupForm as AllauthSignupForm
from django import forms
from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _
from django_countries.fields import CountryField
from phonenumber_field.formfields import REGION_CODE_TO_COUNTRY_CODE, PrefixChoiceField, SplitPhoneNumberField
from wagtail.admin.forms.account import NotificationPreferencesForm, ThemePreferencesForm

from phoxtail.core.dates import active_locale
from phoxtail.users.countries import alphabetical, in_dictionary_order
from phoxtail.users.models import Gender

User = get_user_model()


def prefix_choices():
    """Country prefixes in the active language, leading with the code: "+30 Greece".

    The prefix sits in a narrow box beside the number, and a native <select>
    cuts its text off rather than shortening it, so the code comes first to
    stay in view; the choices stay in the order of the country names. The
    blank choice is a single dash: the box's label already says what it asks,
    and Django's long dashes would be cut off.
    """
    locale = active_locale()
    countries = sorted(
        (alphabetical(name), name, region, code)
        for region, code in REGION_CODE_TO_COUNTRY_CODE.items()
        if (name := locale.territories.get(region))
    )
    return [("", "—")] + [(region, f"+{code} {name}") for _key, name, region, code in countries]


class CustomPrefixChoiceField(PrefixChoiceField):
    """Country prefix whose choices follow the page's language.

    Django calls a choices function each time the list is used, so the names
    are those of the request's language, not of the language the form class
    was loaded in.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("choices", prefix_choices)
        super().__init__(*args, **kwargs)


class CustomSplitPhoneNumberField(SplitPhoneNumberField):
    """Phone number field with placeholder."""

    prefix_field = CustomPrefixChoiceField

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Add placeholder to phone number input
        if len(self.widget.widgets) >= 2:
            self.widget.widgets[1].attrs["placeholder"] = _("Enter phone number")


class LoginForm(AllauthLoginForm):
    def login(self, *args, **kwargs):
        return super().login(*args, **kwargs)


class SignupForm(AllauthSignupForm):
    first_name = forms.CharField(
        max_length=30,
        label=_("First Name"),
        widget=forms.TextInput(attrs={"placeholder": _("Enter your first name")}),
    )
    last_name = forms.CharField(
        max_length=30,
        label=_("Last Name"),
        widget=forms.TextInput(attrs={"placeholder": _("Enter your last name")}),
    )

    gender = forms.ModelChoiceField(
        queryset=Gender.objects.all(),
        label=_("Gender"),
        required=False,
        empty_label=_("Select your gender"),
    )
    born_at = forms.DateField(
        label=_("Date of Birth"),
        widget=forms.DateInput(attrs={"type": "date"}),
        required=False,
    )
    country = CountryField(blank_label=_("Select your country")).formfield(label=_("Country"), required=False)
    phone_number = CustomSplitPhoneNumberField(label=_("Phone Number"))

    # Who they are, then how to reach them, then the password; allauth draws
    # the fields in this order.
    field_order = [
        "first_name",
        "last_name",
        "email",
        "born_at",
        "gender",
        "country",
        "phone_number",
        "password1",
        "password2",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = in_dictionary_order(self.fields["country"].choices)

    def save(self, request):
        user = super().save(request)
        user.gender = self.cleaned_data["gender"]
        user.born_at = self.cleaned_data["born_at"]
        user.country = self.cleaned_data["country"]
        user.phone_number = self.cleaned_data["phone_number"]
        user.save()

        return user


class UserProfileForm(forms.ModelForm):
    first_name = forms.CharField(
        max_length=30,
        label=_("First Name"),
        widget=forms.TextInput(attrs={"placeholder": _("Enter your first name")}),
    )
    last_name = forms.CharField(
        max_length=30,
        label=_("Last Name"),
        widget=forms.TextInput(attrs={"placeholder": _("Enter your last name")}),
    )
    # Optional here, unlike signup: the model allows a blank number, so an
    # edit form that cannot clear one would trap whatever is stored.
    phone_number = CustomSplitPhoneNumberField(label=_("Phone Number"), required=False)

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "born_at",
            "gender",
            "country",
            "phone_number",
            "avatar",
        ]
        widgets = {
            "born_at": forms.DateInput(attrs={"type": "date"}),
            "avatar": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = in_dictionary_order(self.fields["country"].choices)


class UserPhotoForm(forms.ModelForm):
    """A person's photo alone, chosen or cleared by itself (Django's
    clearable file input: a new file, or ``<name>-clear`` to remove it)."""

    class Meta:
        model = User
        fields = ["avatar"]
        widgets = {"avatar": forms.ClearableFileInput(attrs={"accept": "image/*"})}


class ThemePreferencesPublicForm(ThemePreferencesForm):
    """Wagtail's theme preferences, each choice a segment of a segmented
    control: only the widgets and one label change, so the fields, their
    choices and their checks stay Wagtail's. The theme is "Theme", not
    Wagtail's "Admin theme": every page follows it, not the admin alone."""

    class Meta(ThemePreferencesForm.Meta):
        labels = {"theme": _("Theme")}
        widgets = {
            "theme": forms.RadioSelect,
            "contrast": forms.RadioSelect,
            "density": forms.RadioSelect,
        }


class NotificationPreferencesPublicForm(NotificationPreferencesForm):
    """Wagtail's notification preferences, each a plain checkbox drawn as
    core's toggle (Wagtail's own switch brings its own markup); Wagtail still
    leaves out the ones the person may not act on."""

    class Meta(NotificationPreferencesForm.Meta):
        widgets = {name: forms.CheckboxInput for name in NotificationPreferencesForm.Meta.fields}
