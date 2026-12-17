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
