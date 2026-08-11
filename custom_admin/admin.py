from django.contrib import admin

from .models import BackofficeAuditEvent


@admin.register(BackofficeAuditEvent)
class BackofficeAuditEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "outcome", "actor_public_id", "target_type")
    list_filter = ("outcome", "action")
    search_fields = ("actor_public_id", "target_public_id", "request_id")
    readonly_fields = tuple(field.name for field in BackofficeAuditEvent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
