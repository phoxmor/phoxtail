from phoxtail.core.app_config import PhoxtailAppConfig

from .countries import countries_override


class PhoxtailUsersConfig(PhoxtailAppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "phoxtail.users"
    label = "phoxtail_users"
    verbose_name = "Phoxtail Users"

    # A user's avatar is drawn through sorl's thumbnail tag, so every project
    # that installs this app gets sorl's app with it.
    depends_on = ["sorl.thumbnail"]
    default_settings = {
        # Every country field names countries as the phone prefixes do.
        "COUNTRIES_OVERRIDE": countries_override(),
        # allauth finds a user by email or username, and lets an inactive one
        # through to its "Account Inactive" page; Django's own backend finds
        # one only by email (USERNAME_FIELD) and refuses an inactive one as a
        # wrong password.
        "AUTHENTICATION_BACKENDS": [
            "django.contrib.auth.backends.ModelBackend",
            "allauth.account.auth_backends.AuthenticationBackend",
        ],
        # Wagtail's admin fetches the avatar of a user without a photo from
        # gravatar.com, sending a hash of their email with every page view;
        # without a provider it draws its own default picture.
        "WAGTAIL_GRAVATAR_PROVIDER_URL": None,
        # A person's email and password are allauth's: changing an email goes
        # through its verification, a password through its own pages. Wagtail
        # offers neither, and its password reset pages are gone.
        "WAGTAIL_EMAIL_MANAGEMENT_ENABLED": False,
        "WAGTAIL_PASSWORD_MANAGEMENT_ENABLED": False,
    }

    def ready(self):
        # An app's widening of an account field is checked at startup too.
        from phoxtail.users import checks  # noqa: F401
