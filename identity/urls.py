from django.urls import path

from .views import (
    CSRFTokenView,
    CurrentAccountView,
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RefreshView,
    RegisterView,
    ResendVerificationView,
    RevokeAllSessionsView,
    SessionListView,
    SessionRevokeView,
    VerifyEmailView,
)


app_name = "identity"

urlpatterns = [
    path("csrf/", CSRFTokenView.as_view(), name="csrf"),
    path("register/", RegisterView.as_view(), name="register"),
    path("verify-email/", VerifyEmailView.as_view(), name="verify-email"),
    path(
        "verify-email/resend/",
        ResendVerificationView.as_view(),
        name="resend-verification",
    ),
    path("login/", LoginView.as_view(), name="login"),
    path("refresh/", RefreshView.as_view(), name="refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("me/", CurrentAccountView.as_view(), name="me"),
    path("sessions/", SessionListView.as_view(), name="sessions"),
    path(
        "sessions/revoke-all/",
        RevokeAllSessionsView.as_view(),
        name="revoke-all-sessions",
    ),
    path(
        "sessions/<uuid:session_id>/",
        SessionRevokeView.as_view(),
        name="revoke-session",
    ),
    path("password/change/", PasswordChangeView.as_view(), name="password-change"),
    path(
        "password/reset/",
        PasswordResetRequestView.as_view(),
        name="password-reset-request",
    ),
    path(
        "password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
]
