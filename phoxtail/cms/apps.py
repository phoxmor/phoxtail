from phoxtail.core.app_config import PhoxtailAppConfig, UrlMount


class PhoxtailCmsConfig(PhoxtailAppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "phoxtail.cms"
    label = "phoxtail_cms"
    verbose_name = "Phoxtail CMS"

    depends_on = [
        "phoxtail.media",
        "phoxtail.design",
        "phoxtail.streams",
    ]

    url_mount = UrlMount(prefix="phoxtail-cms/", module="phoxtail.cms.urls")

    def ready(self):
        super().ready()
        from phoxtail.cms.signals import install_draft_redirect_guard

        install_draft_redirect_guard()
