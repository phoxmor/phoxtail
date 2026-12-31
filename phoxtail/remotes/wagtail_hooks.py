from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from wagtail import hooks

from .admin.remotes.viewsets import RemotesViewSet
from .models import Remote
from .permissions import RemotesAdminPermission


@hooks.register("register_permissions")
def register_remotes_permissions():
    content_types = ContentType.objects.get_for_models(Remote, RemotesAdminPermission)
    return Permission.objects.filter(content_type__in=content_types.values())


@hooks.register("register_admin_viewset")
def register_remotes_viewset():
    return RemotesViewSet()
