from django.urls import path

from .permissions import BackofficeCapability, backoffice_required
from .views import (
    BackofficeAuditListView,
    DashboardView,
    DisputeDetailView,
    DisputesView,
    admin_users_management,
    chat_support_list,
    conversation_detail,
    create_admin_view,
    deactivate_admin_view,
    decrease_reputation_score,
    delete_portfolio_item,
    dispute_evidence_download,
    edit_admin_view,
    ignore_portfolio_item,
    portfolio_item_detail,
    portfolio_media_download,
    refund_payment_view,
    reported_portfolio_items,
    resolve_dispute,
    revenue_details,
    suspend_user,
    unsuspend_user,
    user_detail,
    warn_user,
)


protect = backoffice_required

urlpatterns = [
    path("admin-dashboard", protect(BackofficeCapability.DASHBOARD)(DashboardView.as_view()), name="admin-dashboard"),
    path("disputes", protect(BackofficeCapability.MODERATION)(DisputesView.as_view()), name="disputes"),
    path("disputes/<uuid:dispute_id>/", protect(BackofficeCapability.MODERATION)(DisputeDetailView.as_view()), name="dispute_detail"),
    path("disputes/<uuid:dispute_id>/evidence/<uuid:evidence_id>/", protect(BackofficeCapability.MODERATION)(dispute_evidence_download), name="admin_evidence_download"),
    path("disputes/<uuid:dispute_id>/refund/", protect(BackofficeCapability.REFUNDS)(refund_payment_view), name="refund_payment"),
    path("disputes/<uuid:dispute_id>/resolve/", protect(BackofficeCapability.MODERATION)(resolve_dispute), name="resolve_dispute"),
    path("disputes/<uuid:dispute_id>/reputation-decrease/", protect(BackofficeCapability.MODERATION)(decrease_reputation_score), name="decrease_reputation"),
    path("users/<uuid:user_id>/", protect(BackofficeCapability.MODERATION)(user_detail), name="user_detail"),
    path("users/<uuid:user_id>/suspend/", protect(BackofficeCapability.MODERATION)(suspend_user), name="suspend_user"),
    path("users/<uuid:user_id>/unsuspend/", protect(BackofficeCapability.MODERATION)(unsuspend_user), name="unsuspend_user"),
    path("users/<uuid:user_id>/warn/", protect(BackofficeCapability.MODERATION)(warn_user), name="warn_user"),
    path("reported-items/", protect(BackofficeCapability.MODERATION)(reported_portfolio_items), name="reported_portfolio_items"),
    path("reported-items/<uuid:item_id>/", protect(BackofficeCapability.MODERATION)(portfolio_item_detail), name="reported_portfolio_item_detail"),
    path("reported-items/<uuid:item_id>/media/<uuid:media_id>/", protect(BackofficeCapability.MODERATION)(portfolio_media_download), name="admin_portfolio_media_download"),
    path("reported-items/<uuid:item_id>/remove/", protect(BackofficeCapability.MODERATION)(delete_portfolio_item), name="delete_portfolio_item"),
    path("reported-items/<uuid:item_id>/dismiss/", protect(BackofficeCapability.MODERATION)(ignore_portfolio_item), name="ignore_portfolio_item"),
    path("revenue/", protect(BackofficeCapability.FINANCE)(revenue_details), name="revenue-details"),
    path("admin-users/", protect(BackofficeCapability.ADMIN_MANAGEMENT)(admin_users_management), name="admin_users"),
    path("admin-users/create/", protect(BackofficeCapability.ADMIN_MANAGEMENT)(create_admin_view), name="create_admin"),
    path("admin-users/<uuid:user_id>/edit/", protect(BackofficeCapability.ADMIN_MANAGEMENT)(edit_admin_view), name="edit_admin"),
    path("admin-users/<uuid:user_id>/deactivate/", protect(BackofficeCapability.ADMIN_MANAGEMENT)(deactivate_admin_view), name="delete_admin"),
    path("audit/", protect(BackofficeCapability.AUDIT)(BackofficeAuditListView.as_view()), name="backoffice_audit"),
    path("chats/", protect(BackofficeCapability.SUPPORT)(chat_support_list), name="chat_list"),
    path("chats/<uuid:conversation_code>/", protect(BackofficeCapability.SUPPORT)(conversation_detail), name="chat_detail"),
]
