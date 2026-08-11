from django.contrib import admin

from .models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    actions = None
    list_display = ("public_id", "booking", "client", "rating", "created_at")
    list_filter = ("rating", "is_canonical")
    search_fields = ("public_id", "booking__booking_reference")

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
