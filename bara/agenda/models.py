from django.conf import settings
from django.db import models


class Event(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="events",
    )
    title = models.CharField(max_length=120)
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    description = models.TextField()

    class Meta:
        ordering = ["date", "start_time", "end_time"]
        indexes = [models.Index(fields=["user", "date"])]

    def __str__(self):
        return (
            f"{self.title} ({self.date} "
            f"{self.start_time:%H:%M}-{self.end_time:%H:%M})"
        )
