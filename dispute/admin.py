from django.contrib import admin

from .models import (
    AccountModerationAction,
    ContentReport,
    Dispute,
    DisputeEvidence,
    ReputationEvent,
)


class ReadOnlyTrustAdmin(admin.ModelAdmin):
    actions = None

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Dispute)
class DisputeAdmin(ReadOnlyTrustAdmin):
    list_display = ("public_id", "booking", "dispute_type", "status", "created_at")
    list_filter = ("status", "dispute_type", "reason")
    search_fields = ("public_id", "booking__booking_reference")


@admin.register(DisputeEvidence)
class DisputeEvidenceAdmin(ReadOnlyTrustAdmin):
    list_display = ("public_id", "dispute", "uploaded_by", "media_type", "created_at")
    exclude = ("file",)


@admin.register(ContentReport)
class ContentReportAdmin(ReadOnlyTrustAdmin):
    list_display = ("public_id", "portfolio_item", "reason", "status", "created_at")
    list_filter = ("status", "reason")


@admin.register(ReputationEvent)
class ReputationEventAdmin(ReadOnlyTrustAdmin):
    list_display = ("public_id", "user", "source", "delta", "resulting_score", "created_at")
    list_filter = ("source",)


@admin.register(AccountModerationAction)
class AccountModerationActionAdmin(ReadOnlyTrustAdmin):
    list_display = ("public_id", "target_user", "moderator", "action", "created_at")
    list_filter = ("action",)
