from django.contrib import admin

from .models import TransactionLogs, UserLogs


class ReadOnlyLogAdmin(admin.ModelAdmin):
    readonly_fields = ()

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(UserLogs)
class UserLogAdmin(ReadOnlyLogAdmin):
    list_display = ("timestamp", "action", "public_id", "user_id")


@admin.register(TransactionLogs)
class TransactionLogAdmin(ReadOnlyLogAdmin):
    list_display = ("timestamp", "transaction_type", "public_id", "booking_id", "payment_id")
