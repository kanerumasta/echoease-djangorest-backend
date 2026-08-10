from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from artists.models import Artist
from booking.models import Booking

from .models import Availability, RecurringPattern, SchedulePolicy, UnavailableDate


BLOCKING_BOOKING_STATUSES = (
    "pending",
    "awaiting_downpayment",
    "approved",
)


def policy_for(artist):
    try:
        return artist.schedule_policy
    except SchedulePolicy.DoesNotExist:
        return SchedulePolicy(artist=artist)


def day_number(value):
    return (value.weekday() + 1) % 7


def validate_weekly_window(*, artist, day_of_week, start_time, end_time, exclude_pk=None):
    if start_time >= end_time:
        raise ValidationError({"end_time": "End time must be after start time."})

    overlaps = Availability.objects.filter(
        artist=artist,
        day_of_week=day_of_week,
        start_time__lt=end_time,
        end_time__gt=start_time,
    )
    if exclude_pk is not None:
        overlaps = overlaps.exclude(pk=exclude_pk)
    if overlaps.exists():
        raise ValidationError("This weekly window overlaps an existing window.")

    for pattern in RecurringPattern.objects.filter(artist=artist):
        pattern_days = pattern.days_of_week if isinstance(pattern.days_of_week, list) else []
        if (
            day_of_week in pattern_days
            and pattern.start_time < end_time
            and pattern.end_time > start_time
        ):
            raise ValidationError("This weekly window overlaps a legacy recurring window.")


@transaction.atomic
def create_weekly_window(*, artist, validated_data):
    Artist.objects.select_for_update().get(pk=artist.pk)
    validate_weekly_window(
        artist=artist,
        day_of_week=validated_data["day_of_week"],
        start_time=validated_data["start_time"],
        end_time=validated_data["end_time"],
    )
    return Availability.objects.create(artist=artist, **validated_data)


@transaction.atomic
def update_weekly_window(*, window, validated_data):
    Artist.objects.select_for_update().get(pk=window.artist_id)
    day = validated_data.get("day_of_week", window.day_of_week)
    start = validated_data.get("start_time", window.start_time)
    end = validated_data.get("end_time", window.end_time)
    validate_weekly_window(
        artist=window.artist,
        day_of_week=day,
        start_time=start,
        end_time=end,
        exclude_pk=window.pk,
    )
    for field, value in validated_data.items():
        setattr(window, field, value)
    window.full_clean()
    window.save()
    return window


def _merge_ranges(ranges):
    merged = []
    for start, end in sorted(ranges):
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        elif end > merged[-1][1]:
            merged[-1][1] = end
    return merged


def _subtract_ranges(open_ranges, blocked_ranges):
    available = []
    for open_start, open_end in open_ranges:
        fragments = [(open_start, open_end)]
        for blocked_start, blocked_end in blocked_ranges:
            next_fragments = []
            for start, end in fragments:
                if blocked_end <= start or blocked_start >= end:
                    next_fragments.append((start, end))
                    continue
                if start < blocked_start:
                    next_fragments.append((start, blocked_start))
                if blocked_end < end:
                    next_fragments.append((blocked_end, end))
            fragments = next_fragments
        available.extend(fragments)
    return available


def resolved_windows_for_date(artist, target_date, *, now=None):
    policy = policy_for(artist)
    zone = ZoneInfo(policy.timezone)
    current = now or timezone.now()
    current = current.astimezone(zone)
    local_today = current.date()
    if target_date < local_today:
        return []
    if target_date > local_today + timedelta(days=policy.maximum_advance_days):
        return []
    if UnavailableDate.objects.filter(artist=artist, date=target_date).exists():
        return []

    day = day_number(target_date)
    ranges = [
        (rule.start_time, rule.end_time)
        for rule in Availability.objects.filter(
            artist=artist,
            day_of_week=day,
            is_enabled=True,
        )
    ]
    for pattern in RecurringPattern.objects.filter(artist=artist):
        pattern_days = pattern.days_of_week if isinstance(pattern.days_of_week, list) else []
        if day in pattern_days and pattern.start_time < pattern.end_time:
            ranges.append((pattern.start_time, pattern.end_time))

    open_ranges = [
        (
            datetime.combine(target_date, start, tzinfo=zone),
            datetime.combine(target_date, end, tzinfo=zone),
        )
        for start, end in ranges
    ]
    open_ranges = _merge_ranges(open_ranges)

    notice_cutoff = current + timedelta(hours=policy.minimum_notice_hours)
    if notice_cutoff.second or notice_cutoff.microsecond:
        notice_cutoff = notice_cutoff.replace(second=0, microsecond=0) + timedelta(minutes=1)
    trimmed_ranges = [
        (max(start, notice_cutoff), end)
        for start, end in open_ranges
        if end > notice_cutoff
    ]

    buffer = timedelta(minutes=policy.buffer_minutes)
    blocked_ranges = [
        (
            datetime.combine(target_date, booking.start_time, tzinfo=zone) - buffer,
            datetime.combine(target_date, booking.end_time, tzinfo=zone) + buffer,
        )
        for booking in Booking.objects.filter(
            artist=artist,
            event_date=target_date,
            status__in=BLOCKING_BOOKING_STATUSES,
        ).order_by("start_time", "pk")
    ]
    blocked_ranges = _merge_ranges(blocked_ranges)
    return [
        {"start_time": start.time(), "end_time": end.time()}
        for start, end in _subtract_ranges(trimmed_ranges, blocked_ranges)
        if start < end
    ]
