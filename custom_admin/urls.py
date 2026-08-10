from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import user_passes_test
from django.urls import path

from .views import (
    DashboardView,
    DisputeDetailView,
    DisputesView,
    admin_users_management,
    chat_support_list,
    conversation_detail,
    create_admin_view,
    decrease_reputation_score,
    delete_admin_view,
    delete_portfolio_item,
    edit_admin_view,
    ignore_portfolio_item,
    portfolio_item_detail,
    refund_payment_view,
    reported_portfolio_items,
    resolve_dispute,
    revenue_details,
    suspend_user,
    unsuspend_user,
    user_detail,
    warn_user,
)


staff = staff_member_required
superuser = user_passes_test(
    lambda user: user.is_active and user.is_superuser,
    login_url='/admin/login/',
)

urlpatterns = [
    path("admin-dashboard", staff(DashboardView.as_view()), name="admin-dashboard"),
    path("disputes", staff(DisputesView.as_view()), name="disputes"),
    path(
        "detail/<int:dispute_id>",
        staff(DisputeDetailView.as_view()),
        name="dispute_detail",
    ),
    path(
        "disputes/<int:dispute_id>/refund/",
        superuser(refund_payment_view),
        name="refund_payment",
    ),
    path(
        "dispute/<int:dispute_id>/resolve/",
        staff(resolve_dispute),
        name="resolve_dispute",
    ),
    path(
        "dispute/<int:dispute_id>/reputation_decrease/",
        staff(decrease_reputation_score),
        name="decrease_reputation",
    ),
    path("user/<int:user_id>/", staff(user_detail), name="user_detail"),
    path(
        "users/<int:user_id>/suspend/",
        staff(suspend_user),
        name="suspend_user",
    ),
    path(
        "users/<int:user_id>/unsuspend/",
        staff(unsuspend_user),
        name="unsuspend_user",
    ),
    path("users/<int:user_id>/warn/", staff(warn_user), name="warn_user"),
    path(
        "reported-items/",
        staff(reported_portfolio_items),
        name="reported_portfolio_items",
    ),
    path(
        "reported-items/<int:item_id>/",
        staff(portfolio_item_detail),
        name="reported_portfolio_item_detail",
    ),
    path(
        "portfolio-item/<int:item_id>/delete/",
        staff(delete_portfolio_item),
        name="delete_portfolio_item",
    ),
    path(
        "portfolio-item/<int:item_id>/ignore/",
        staff(ignore_portfolio_item),
        name="ignore_portfolio_item",
    ),
    path("revenue/", superuser(revenue_details), name="revenue-details"),
    path("admin_users/", superuser(admin_users_management), name="admin_users"),
    path("create_admin/", superuser(create_admin_view), name="create_admin"),
    path(
        "edit_admin/<int:user_id>/",
        superuser(edit_admin_view),
        name="edit_admin",
    ),
    path(
        "delete_admin/<int:user_id>/",
        superuser(delete_admin_view),
        name="delete_admin",
    ),
    path("chats/", staff(chat_support_list), name="chat_list"),
    path(
        "chats/<str:conversation_code>/",
        staff(conversation_detail),
        name="chat_detail",
    ),
]
