from django.conf import settings
from django.db import migrations


def keep_admin_logo(apps, schema_editor):
    """A site that set only the admin logo keeps it, as its logo; light and dark
    move as a pair, so a site with its own logo is left as it is."""
    SiteSetting = apps.get_model("phoxtail_cms", "SiteSetting")
    for setting in SiteSetting.objects.filter(logo__isnull=True, logo_admin__isnull=False):
        setting.logo_id = setting.logo_admin_id
        if setting.logo_dark_id is None:
            setting.logo_dark_id = setting.logo_admin_dark_id
        setting.save(update_fields=["logo", "logo_dark"])

class Migration(migrations.Migration):
    dependencies = [
        ("phoxtail_cms", "0004_pwa"),
        migrations.swappable_dependency(settings.WAGTAILIMAGES_IMAGE_MODEL),
    ]

    operations = [
        migrations.RunPython(keep_admin_logo, migrations.RunPython.noop),
    ]
