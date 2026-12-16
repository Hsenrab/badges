from django.db import models

from shared.records import Recorded


class Note(Recorded):
    text = models.CharField(max_length=200)
