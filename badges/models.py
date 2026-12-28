from typing import ClassVar

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models, router

from shared.records import Recorded


class ReportContent(Recorded):
    image = models.BinaryField()
    image_type = models.CharField(max_length=20)
    address = models.URLField(max_length=200)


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
    guide_url = models.URLField(max_length=2048, blank=True)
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
        max_length=12,
        validators=[RegexValidator(r"\A[A-Z]{1,3}_[A-Z0-9]{8}\Z")],
    )
    left = models.BooleanField(default=False)

    def __str__(self):
        return self.id

    def counting_completions(self):
        withdrawn = Event.objects.filter(
            member=self,
            type_id="WITHDRAWN",
            withdraws__type_id="COMPLETED",
            withdraws__member_id=models.F("member_id"),
            withdraws__item_id=models.F("item_id"),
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

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValueError("Events cannot be edited")

    def bulk_create(
        self,
        objs,
        batch_size=None,
        ignore_conflicts=False,
        update_conflicts=False,
        update_fields=None,
        unique_fields=None,
    ):
        if update_conflicts:
            raise ValueError("Events cannot be edited")
        objs = list(objs)
        self._for_write = True
        self.model.validate_withdrawals(objs, self.db)
        self.model.validate_presentations(objs, self.db)
        return super().bulk_create(
            objs,
            batch_size=batch_size,
            ignore_conflicts=ignore_conflicts,
            update_conflicts=update_conflicts,
            update_fields=update_fields,
            unique_fields=unique_fields,
        )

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

    @classmethod
    def validate_withdrawals(cls, events, using):
        withdrawals = [
            event
            for event in events
            if event.type_id == "WITHDRAWN" and event.withdraws_id is not None
        ]
        targets = cls.objects.using(using).in_bulk(
            {event.withdraws_id for event in withdrawals}
        )
        for event in withdrawals:
            target = targets.get(event.withdraws_id)
            if (
                target is None
                or target.type_id not in {"COMPLETED", "PRESENTED"}
                or target.member_id != event.member_id
                or target.item_id != event.item_id
            ):
                raise ValidationError(
                    {
                        "withdraws": "Must reference a completion or presentation for the same member and item."
                    }
                )

    @classmethod
    def validate_presentations(cls, events, using):
        presentations = [event for event in events if event.type_id == "PRESENTED"]
        if not presentations:
            return
        kinds = dict(
            Item.objects.using(using)
            .filter(pk__in={event.item_id for event in presentations})
            .values_list("pk", "kind_id")
        )
        for event in presentations:
            if kinds.get(event.item_id) not in {"IB", "SB"}:
                raise ValidationError(
                    {
                        "item": "A presentation must target an Interest Badge or Skills Builder."
                    }
                )

    def clean(self):
        super().clean()
        using = self._state.db or router.db_for_write(type(self), instance=self)
        self.validate_withdrawals([self], using)
        self.validate_presentations([self], using)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Events cannot be edited")
        using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        self.validate_withdrawals([self], using)
        self.validate_presentations([self], using)
        kwargs["force_insert"] = True
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Events cannot be deleted")
