from typing import ClassVar

from django.core.validators import RegexValidator
from django.db import models

from shared.records import Recorded


class Theme(Recorded):
    code = models.CharField(max_length=2, primary_key=True)
    name = models.CharField(max_length=100)
    sort_order = models.PositiveIntegerField(default=0)
    colour = models.CharField(max_length=7, blank=True)

    def __str__(self):
        return self.name


class Kind(models.Model):
    code = models.CharField(max_length=3, primary_key=True)
    name = models.CharField(max_length=100)
    default_parts_needed = models.PositiveIntegerField(null=True, blank=True)

    def __str__(self):
        return self.name


class Item(Recorded):
    id = models.CharField(max_length=255, primary_key=True)
    name = models.CharField(max_length=255, blank=True)
    kind = models.ForeignKey(Kind, on_delete=models.PROTECT)
    theme = models.ForeignKey(Theme, null=True, blank=True, on_delete=models.PROTECT)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    minutes = models.PositiveIntegerField(null=True, blank=True)
    stage = models.PositiveIntegerField(null=True, blank=True)
    parts_needed = models.PositiveIntegerField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    def __str__(self):
        if not self.name and self.kind_id in {"SBP", "IBP"}:
            return f"Part {self.sort_order}"
        return self.name


class Rule(models.Model):
    code = models.CharField(max_length=50, primary_key=True)
    value = models.PositiveIntegerField()

    def __str__(self):
        return self.code


class Member(Recorded):
    id = models.CharField(
        primary_key=True,
        max_length=11,
        validators=[RegexValidator(r"\A[A-Z]{2}_[A-Z0-9]{8}\Z")],
    )
    left = models.BooleanField(default=False)

    def __str__(self):
        return self.id

    def counting_completions(self):
        withdrawn = Event.objects.filter(
            type_id="WITHDRAWN", withdraws__isnull=False
        ).values("withdraws_id")
        return Event.objects.filter(member=self, type_id="COMPLETED").exclude(
            pk__in=withdrawn
        )


class EventType(models.Model):
    code = models.CharField(max_length=50, primary_key=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class EventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError("Events cannot be edited")

    def delete(self):
        raise ValueError("Events cannot be deleted")


class Event(Recorded):
    member = models.ForeignKey(Member, on_delete=models.PROTECT)
    type = models.ForeignKey(EventType, on_delete=models.PROTECT)
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    date = models.DateField()
    withdraws = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="withdrawals",
    )

    objects = EventQuerySet.as_manager()

    class Meta:
        constraints: ClassVar[list] = [
            models.CheckConstraint(
                condition=models.Q(withdraws__isnull=True)
                | models.Q(type_id="WITHDRAWN"),
                name="event_withdraws_only_when_withdrawn",
            )
        ]

    @property
    def reference(self):
        return f"REC_{self.pk:06d}"

    def __str__(self):
        return self.reference

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Events cannot be edited")
        kwargs["force_insert"] = True
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Events cannot be deleted")
