from django.contrib import admin

from .models import Payment, Refund


class ReadOnlyFinancialAdmin(admin.ModelAdmin):
    actions = None

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(ReadOnlyFinancialAdmin):
    list_display = ("payment_reference", "payment_type", "payment_status", "booking_id")
    list_filter = ("payment_type", "payment_status", "is_canonical")
    search_fields = ("payment_reference", "booking__booking_reference")

    def booking_id(self, obj):
        return obj.booking.pk


@admin.register(Refund)
class RefundAdmin(ReadOnlyFinancialAdmin):
    list_display = ("public_id", "payment", "amount", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("public_id", "refund_id", "payment__payment_reference")
