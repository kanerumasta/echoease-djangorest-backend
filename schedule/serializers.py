from .models import Availability, RecurringPattern, UnavailableDate
from rest_framework import serializers

class AvailabilitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Availability
        fields = '__all__'
        read_only_fields = ('artist', 'public_id', 'created_at', 'updated_at')

    def validate(self, data):
         artist = self.context['artist']
         instance = self.instance
         start_time = data.get('start_time', getattr(instance, 'start_time', None))
         end_time = data.get('end_time', getattr(instance, 'end_time', None))
         day_of_week = data.get('day_of_week', getattr(instance, 'day_of_week', None))
         if start_time >= end_time:
             raise serializers.ValidationError("The start time must be before the end time.")

         if day_of_week is not None:
            for recurring in RecurringPattern.objects.filter(artist=artist):
                recurring_days = (
                    recurring.days_of_week
                    if isinstance(recurring.days_of_week, list)
                    else []
                )
                if (
                    day_of_week in recurring_days
                    and recurring.start_time < end_time
                    and recurring.end_time > start_time
                ):
                    raise serializers.ValidationError(
                        "This availability slot overlaps an existing recurring pattern."
                    )

            overlap_count = Availability.objects.filter(
                artist=artist,
                day_of_week=day_of_week,
                start_time__lt=end_time,
                end_time__gt=start_time,
            ).exclude(pk=getattr(instance, 'pk', None)).count()
            if overlap_count > 0:
                raise serializers.ValidationError("This availability slot overlaps with an existing availability slot.")

         return data


class RecurringPatternSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecurringPattern
        fields = '__all__'
        read_only_fields = ('artist',)

    def validate(self, data):
         artist = self.context['artist']
         instance = self.instance
         start_time = data.get('start_time', getattr(instance, 'start_time', None))
         end_time = data.get('end_time', getattr(instance, 'end_time', None))
         days_of_week = data.get('days_of_week', getattr(instance, 'days_of_week', None))

         if not isinstance(days_of_week, list) or not days_of_week:
             raise serializers.ValidationError("Choose at least one day of the week.")
         if len(days_of_week) != len(set(days_of_week)) or any(
             not isinstance(day, int) or day not in range(7) for day in days_of_week
         ):
             raise serializers.ValidationError("Days must be unique integers from 0 through 6.")

         if start_time >= end_time:
             raise serializers.ValidationError("The start time must be before the end time.")

         if days_of_week is not None:
            overlap_count = Availability.objects.filter(
                artist=artist,
                day_of_week__in=days_of_week,
                start_time__lt=end_time,
                end_time__gt=start_time,
            ).count()
            if overlap_count > 0:
                raise serializers.ValidationError("This recurring pattern overlaps with an existing recurring pattern.")
            for recurring in RecurringPattern.objects.filter(artist=artist).exclude(
                pk=getattr(instance, 'pk', None)
            ):
                if (
                    set(days_of_week).intersection(recurring.days_of_week)
                    and recurring.start_time < end_time
                    and recurring.end_time > start_time
                ):
                    raise serializers.ValidationError(
                        "This recurring pattern overlaps an existing recurring pattern."
                    )
         return data


class UnavailableDateSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnavailableDate
        fields = '__all__'
        read_only_fields = ('artist', 'public_id', 'created_at')
