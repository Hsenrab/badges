from django.db import models
from django.utils import timezone


class Recorded(models.Model):
    created_at = models.DateTimeField(null=True, editable=False)
    created_by = models.ForeignKey(
        "access.Person",
        null=True,
        editable=False,
        on_delete=models.PROTECT,
        related_name="+",
    )
    changed_at = models.DateTimeField(null=True, editable=False)
    changed_by = models.ForeignKey(
        "access.Person",
        null=True,
        editable=False,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        abstract = True


def stamp(record, person):
    """Set changed by / when (and created by / when for a new record). Call before save()."""
    now = timezone.now()
    if record.pk is None:
        record.created_by = person
        record.created_at = now
    record.changed_by = person
    record.changed_at = now
