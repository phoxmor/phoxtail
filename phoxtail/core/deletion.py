"""Whether Django would refuse a delete, asked before deleting.

Django refuses a delete while a ``PROTECT`` link points at a row
(``ProtectedError``), or a ``RESTRICT`` link does and the same delete
doesn't remove those rows too (``RestrictedError``). Django's admin asks
the same question with ``NestedObjects`` before its delete confirmation;
this module reuses it.
"""

from collections import Counter

from django.contrib.admin.utils import NestedObjects
from django.db import router


def protected_objects(objs) -> list:
    """The rows that would make Django refuse deleting ``objs``; empty when the delete would go through.

    ``objs`` are instances of one model. Nothing is deleted.
    """
    objs = list(objs)
    if not objs:
        return []
    collector = NestedObjects(using=router.db_for_write(type(objs[0])))
    collector.collect(objs)
    return list(collector.protected)


def count_by_model(objs) -> list[tuple[int, str]]:
    """``(count, verbose name)`` per model of ``objs``, most first.

    The name is singular or plural to match the count, and lower case to sit
    inside a sentence; a word written all in capitals (an acronym) keeps them.
    """
    counts = Counter(type(obj) for obj in objs)
    return [
        (count, _in_sentence(model._meta.verbose_name if count == 1 else model._meta.verbose_name_plural))
        for model, count in counts.most_common()
    ]


def _in_sentence(name) -> str:
    return " ".join(word if word.isupper() and len(word) > 1 else word.lower() for word in str(name).split())
