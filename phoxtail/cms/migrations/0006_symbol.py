import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("phoxtail_cms", "0005_keep_admin_logo"),
        migrations.swappable_dependency(settings.WAGTAILIMAGES_IMAGE_MODEL),
    ]

    operations = [
        migrations.RemoveField(model_name="sitesetting", name="logo_admin"),
        migrations.RemoveField(model_name="sitesetting", name="logo_admin_dark"),
        migrations.RenameField(model_name="sitesetting", old_name="symbol_admin", new_name="symbol"),
        migrations.RenameField(model_name="sitesetting", old_name="symbol_admin_dark", new_name="symbol_dark"),
        migrations.AlterField(
            model_name="sitesetting",
            name="symbol",
            field=models.ForeignKey(
                blank=True,
                help_text="Site symbol for light mode.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.WAGTAILIMAGES_IMAGE_MODEL,
                verbose_name="Symbol",
            ),
        ),
        migrations.AlterField(
            model_name="sitesetting",
            name="symbol_dark",
            field=models.ForeignKey(
                blank=True,
                help_text="Site symbol for dark mode.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.WAGTAILIMAGES_IMAGE_MODEL,
                verbose_name="Symbol (Dark)",
            ),
        ),
    ]
