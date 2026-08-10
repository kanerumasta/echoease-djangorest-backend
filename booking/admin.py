from django.contrib import admin
from .models import Booking
    # artist = models.ForeignKey(Artist, on_delete=models.CASCADE)
    # client = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    # event_name = models.CharField(max_length=100)
    # event_date = models.DateField()
    # event_time = models.TimeField()
    # created_at = models.DateField(auto_now_add=True)
    # updated_at = models.DateField(auto_now=True)
    # is_completed = models.BooleanField(default=False)
    # rate = models.ForeignKey(Rate, on_delete=models.CASCADE, null=True, blank=True)
    # province = models.CharField(max_length=255, null=True, blank=True)
    # municipality = models.CharField(max_length=255, null=True, blank=True)
    # barangay = models.CharField(max_length=255, null=True, blank=True)
    # street = models.CharField(max_length=255, null=True, blank=True)
    # landmark = models.CharField(max_length=255, null=True, blank=True)

class BookingAdmin(admin.ModelAdmin):
    list_display = [
        'booking_reference',
        'artist',
        'client',
        'event_name',
        'event_date',
        'status',
    ]
    list_display_links = ['booking_reference', 'artist', 'client', 'event_name']
    list_filter = ['status', 'event_date']
    search_fields = ['booking_reference', 'event_name']
    readonly_fields = [
        'public_id',
        'booking_reference',
        'amount',
        'currency',
        'rate_name_snapshot',
        'rate_description_snapshot',
        'status',
        'cancelled_by',
        'created_at',
        'updated_at',
        'state_changed_at',
        'accepted_at',
        'rejected_at',
        'cancelled_at',
        'completed_at',
        'expires_at',
    ]

admin.site.register(Booking, BookingAdmin)
