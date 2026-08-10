import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from artists.models import Artist


class SchedulePolicy(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    artist = models.OneToOneField(
        Artist,
        on_delete=models.CASCADE,
        related_name="schedule_policy",
    )
    timezone = models.CharField(max_length=64, default="Asia/Manila")
    minimum_notice_hours = models.PositiveSmallIntegerField(
        default=24,
        validators=(MaxValueValidator(8760),),
    )
    maximum_advance_days = models.PositiveSmallIntegerField(
        default=365,
        validators=(MinValueValidator(1), MaxValueValidator(730),),
    )
    buffer_minutes = models.PositiveSmallIntegerField(
        default=0,
        validators=(MaxValueValidator(720),),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValidationError({"timezone": "Use a valid IANA timezone."}) from exc

    def __str__(self):
        return f"Schedule policy for {self.artist}"

class Availability(models.Model):
    class DaysOfWeek(models.IntegerChoices):
        SUNDAY = 0, 'Sunday'
        MONDAY = 1, 'Monday'
        TUESDAY = 2, 'Tuesday'
        WEDNESDAY = 3, 'Wednesday'
        THURSDAY = 4, 'Thursday'
        FRIDAY = 5, 'Friday'
        SATURDAY = 6, 'Saturday'

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    artist = models.ForeignKey(Artist, on_delete=models.CASCADE, related_name='availabilities')
    day_of_week = models.IntegerField(choices=DaysOfWeek.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        if self.start_time >= self.end_time:
            raise ValidationError({"end_time": "End time must be after start time."})
        overlaps = Availability.objects.filter(
            artist=self.artist,
            day_of_week=self.day_of_week,
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
        ).exclude(pk=self.pk)
        if overlaps.exists():
            raise ValidationError("This weekly window overlaps an existing window.")
        for pattern in RecurringPattern.objects.filter(artist=self.artist):
            days = pattern.days_of_week if isinstance(pattern.days_of_week, list) else []
            if (
                self.day_of_week in days
                and pattern.start_time < self.end_time
                and pattern.end_time > self.start_time
            ):
                raise ValidationError("This weekly window overlaps a recurring window.")

    class Meta:
        ordering = ("day_of_week", "start_time", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(start_time__lt=F("end_time")),
                name="schedule_availability_start_before_end",
            ),
            models.UniqueConstraint(
                fields=("artist", "day_of_week", "start_time", "end_time"),
                name="schedule_unique_exact_availability",
            ),
        ]


class RecurringPattern(models.Model):
    artist = models.ForeignKey(Artist, on_delete=models.CASCADE, related_name='recurring_availabilities')
    days_of_week = models.JSONField()
    start_time = models.TimeField()
    end_time = models.TimeField()

    def clean(self):
        super().clean()
        if not isinstance(self.days_of_week, list) or not self.days_of_week:
            raise ValidationError({"days_of_week": "Choose at least one day."})
        if len(self.days_of_week) != len(set(self.days_of_week)) or any(
            not isinstance(day, int) or day not in range(7) for day in self.days_of_week
        ):
            raise ValidationError({"days_of_week": "Use unique integers from 0 through 6."})
        if self.start_time >= self.end_time:
            raise ValidationError({"end_time": "End time must be after start time."})
        if Availability.objects.filter(
            artist=self.artist,
            day_of_week__in=self.days_of_week,
            start_time__lt=self.end_time,
            end_time__gt=self.start_time,
        ).exists():
            raise ValidationError("This recurring window overlaps a weekly window.")
        for pattern in RecurringPattern.objects.filter(artist=self.artist).exclude(pk=self.pk):
            days = pattern.days_of_week if isinstance(pattern.days_of_week, list) else []
            if (
                set(self.days_of_week).intersection(days)
                and pattern.start_time < self.end_time
                and pattern.end_time > self.start_time
            ):
                raise ValidationError("This recurring window overlaps another recurring window.")



class UnavailableDate(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    artist = models.ForeignKey(
        Artist,
        on_delete=models.CASCADE,
        related_name="unavailable_dates",
    )
    date = models.DateField()
    reason = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f'{self.artist} - {self.date}'

    class Meta:
        ordering = ("date", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("artist", "date"),
                name="schedule_unique_unavailable_date",
            ),
        ]

