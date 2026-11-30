from wagtail.snippets.models import register_snippet

from .models import Folder, Pin, Tag

register_snippet(Folder)
register_snippet(Pin)
register_snippet(Tag)
