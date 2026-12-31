from django.conf import settings
from django.db import migrations


def grant_model_permissions(apps, schema_editor):
    """Whoever holds manage_remotes, a group or a person, gets Django's own permissions
    on remotes, which the Remotes screen asks for. manage_remotes stays with them: the
    Sync screen asks for it. On a new database nobody holds it, and nothing happens."""
    Permission = apps.get_model("auth", "Permission")
    ours = Permission.objects.filter(content_type__app_label="phoxtail_remotes")
    manage = ours.filter(codename="manage_remotes").first()
    if manage is None:
        return
    granted = list(ours.filter(content_type__model="remote"))
    Group = apps.get_model("auth", "Group")
    for group in Group.objects.filter(permissions=manage):
        group.permissions.add(*granted)
    User = apps.get_model(settings.AUTH_USER_MODEL)
    for user in User.objects.filter(user_permissions=manage):
        user.user_permissions.add(*granted)


class Migration(migrations.Migration):
    dependencies = [
        ("phoxtail_remotes", "0002_translatable_labels"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(grant_model_permissions, migrations.RunPython.noop),
    ]
