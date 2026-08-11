from django.contrib import admin

from .models import Transaction


@admin.register(Transaction)
class GeneralAdmin(admin.ModelAdmin):
    actions = None
    list_display = (
        "transaction_reference",
        "transaction_type",
        "direction",
        "amount",
        "booking",
    )
    list_filter = ("transaction_type", "direction")
    search_fields = ("transaction_reference", "booking__booking_reference")

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
