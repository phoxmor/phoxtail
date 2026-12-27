from phoxtail.core.app_config import PhoxtailAppConfig


class PhoxtailCoreConfig(PhoxtailAppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "phoxtail.core"
    label = "phoxtail_core"
    verbose_name = "Phoxtail Core"

    # Every screen phoxtail draws reads its translations, and they must be
    # found before the packages they correct, so the wiring puts them first.
    depends_on = ["phoxtail.translations"]

    middleware = ["phoxtail.core.middleware.HtmxLoginRedirectMiddleware"]

    def ready(self) -> None:
        # Mount the HTTP face of every discoverable phoxtail app onto the
        # shared NinjaAPI instance. Running this from ready() guarantees
        # Django's app registry is fully populated before we iterate it,
        # and avoids the fragility of doing the walk at module-import
        # time (which broke test imports that touch phoxtail.api before
        # django.setup() completes).
        from phoxtail.api import mount_discovered_routers

        mount_discovered_routers()

        # Every {% field %} call is checked at startup, not when its page is drawn.
        from phoxtail.core import checks  # noqa: F401

        # Registered here, not in the translations app, so a project that
        # leaves that app out is told so.
        from phoxtail.translations import checks as translation_checks  # noqa: F401
