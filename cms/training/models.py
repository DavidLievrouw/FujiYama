from django.db import models


class TrainingGroup(models.Model):
    name = models.CharField("naam", max_length=60, unique=True)
    age_label = models.CharField("leeftijd", max_length=40, blank=True)
    note = models.CharField("opmerking", max_length=200, blank=True)
    order = models.PositiveSmallIntegerField("volgorde", default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "groep"
        verbose_name_plural = "groepen"

    def __str__(self):
        return self.name
