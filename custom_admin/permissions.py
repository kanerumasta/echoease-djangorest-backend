from enum import StrEnum

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse


class BackofficeCapability(StrEnum):
    DASHBOARD = "dashboard"
    MODERATION = "moderation"
    SUPPORT = "support"
    FINANCE = "finance"
    REFUNDS = "refunds"
    ADMIN_MANAGEMENT = "admin_management"
    AUDIT = "audit"


def has_backoffice_capability(user, capability):
    if not user or not user.is_authenticated or not user.is_active or not user.is_staff:
        return False
    if user.is_superuser:
        return True
    if capability == BackofficeCapability.DASHBOARD:
        return bool(
            user.is_moderator
            or user.is_chat_support
            or user.has_perm("custom_admin.view_financial_operations")
        )
    if capability == BackofficeCapability.MODERATION:
        return user.is_moderator
    if capability == BackofficeCapability.SUPPORT:
        return bool(
            user.is_chat_support
            or user.has_perm("custom_admin.access_support_console")
        )
    if capability == BackofficeCapability.FINANCE:
        return user.has_perm("custom_admin.view_financial_operations")
    if capability == BackofficeCapability.REFUNDS:
        return bool(user.is_moderator and user.has_perm("custom_admin.issue_refunds"))
    return False


def backoffice_required(capability):
    def decorate(view):
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                login_url = reverse("admin:login")
                return redirect(f"{login_url}?next={request.get_full_path()}")
            if not has_backoffice_capability(request.user, capability):
                from .services import record_backoffice_event

                record_backoffice_event(
                    request=request,
                    action=f"authorization.{capability}.denied",
                    outcome="denied",
                )
                raise PermissionDenied("You do not have access to this operation.")
            return view(request, *args, **kwargs)

        wrapped.__name__ = getattr(view, "__name__", "backoffice_view")
        wrapped.__doc__ = getattr(view, "__doc__")
        wrapped.__module__ = getattr(view, "__module__")
        return wrapped

    return decorate
