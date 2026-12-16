from django.db import models


class Person(models.Model):
    class Level(models.TextChoices):
        OWNER = "owner", "Owner"
        VIEW_ONLY = "view_only", "View only"

    email = models.EmailField(unique=True)
    provider_account_id = models.CharField(max_length=255, blank=True)
    level = models.CharField(max_length=9, choices=Level.choices)
    active = models.BooleanField(default=True)
