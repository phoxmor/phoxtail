from django.conf import settings
from django.db import models


class TestAdminPermission(models.Model):
    """
    ContentType anchor for test permissions. Never instantiated —
    exists only so Django creates Permission rows in auth_permission
    during migrate.
    """

    class Meta:
        default_permissions = ()
        permissions = [
            ("access_test_management", "Can access test management"),
            ("manage_test_items", "Can manage test items"),
        ]


class Occurrence(models.Model):
    """Something that happens at a place: a moment, and the zone of that place's clocks."""

    start_datetime = models.DateTimeField()
    zone = models.CharField(max_length=64)


# Delete refusals: a folder holds notes (PROTECT, not a snippet, so not in
# Wagtail's reference index) and pins (PROTECT, a snippet, so indexed).
# A label is a folder's child (CASCADE) that also points at a tag (RESTRICT):
# deleting the folder removes its labels too, deleting the tag alone is refused.


class Folder(models.Model):
    name = models.CharField(max_length=64)

    def __str__(self):
        return self.name


class Note(models.Model):
    folder = models.ForeignKey(Folder, on_delete=models.PROTECT, related_name="notes")


class Pin(models.Model):
    folder = models.ForeignKey(Folder, on_delete=models.PROTECT, related_name="pins")


class Tag(models.Model):
    name = models.CharField(max_length=64)

    def __str__(self):
        return self.name


class Label(models.Model):
    folder = models.ForeignKey(Folder, on_delete=models.CASCADE, related_name="labels")
    tag = models.ForeignKey(Tag, on_delete=models.RESTRICT, related_name="labels")


class Signature(models.Model):
    """Something a user signed: the user can't be deleted while it exists."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
