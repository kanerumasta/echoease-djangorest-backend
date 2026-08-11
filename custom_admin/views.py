import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db.models import Sum
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.views.generic import TemplateView

from artists.models import PortfolioItem, PortfolioItemMedia
from chat.models import Conversation, Message
from chat.services import MessagingError, MessagingForbidden, send_message
from dispute.models import AccountModerationAction, Dispute, DisputeEvidence
from dispute.services import (
    TrustDomainError,
    moderate_account,
    moderate_portfolio_item,
    resolve_dispute as resolve_dispute_service,
)
from payment.models import Payment, Refund
from transaction.models import Transaction
from users.models import UserAccount

from .forms import AdminUserCreationForm, AdminUserUpdateForm
from .models import BackofficeAuditEvent
from .permissions import BackofficeCapability, has_backoffice_capability
from .services import deactivate_backoffice_admin, record_backoffice_event
from media_security.delivery import secure_file_response
from media_security.models import MediaScanStatus
from media_security.services import safe_download_name


def _target_user(actor, public_id):
    user = get_object_or_404(UserAccount, public_id=public_id)
    if (user.is_staff or user.is_superuser) and not actor.is_superuser:
        raise Http404
    return user


def _audit(request, action, outcome, target=None, metadata=None):
    return record_backoffice_event(
        request=request,
        action=action,
        outcome=outcome,
        target=target,
        metadata=metadata,
    )


class DashboardView(TemplateView):
    template_name = "custom_admin/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        can_moderate = has_backoffice_capability(user, BackofficeCapability.MODERATION)
        can_view_finance = has_backoffice_capability(user, BackofficeCapability.FINANCE)
        context.update(
            {
                "can_moderate": can_moderate,
                "can_view_finance": can_view_finance,
                "can_manage_admins": has_backoffice_capability(user, BackofficeCapability.ADMIN_MANAGEMENT),
                "can_audit": has_backoffice_capability(user, BackofficeCapability.AUDIT),
                "can_support": has_backoffice_capability(user, BackofficeCapability.SUPPORT),
                "reported_contents_count": 0,
                "artist_users_count": 0,
                "client_users_count": 0,
                "total_users_count": 0,
                "disputes_count": 0,
                "artist_users": UserAccount.objects.none(),
                "client_users": UserAccount.objects.none(),
                "total_users": UserAccount.objects.none(),
                "total_revenue": Decimal("0"),
            }
        )
        if can_moderate:
            artist_users = UserAccount.objects.filter(role=UserAccount.Role.ARTIST).order_by("first_name")
            client_users = UserAccount.objects.filter(role=UserAccount.Role.CLIENT).order_by("first_name")
            context.update(
                {
                    "reported_contents_count": PortfolioItem.objects.filter(reported=True).count(),
                    "artist_users_count": artist_users.count(),
                    "client_users_count": client_users.count(),
                    "total_users_count": UserAccount.objects.count(),
                    "disputes_count": Dispute.objects.filter(is_canonical=True, is_resolved=False).count(),
                    "artist_users": artist_users[:100],
                    "client_users": client_users[:100],
                    "total_users": UserAccount.objects.order_by("first_name")[:100],
                }
            )
        if can_view_finance:
            context["total_revenue"] = Payment.objects.filter(
                payment_type=Payment.Type.PAYOUT,
                is_canonical=True,
            ).aggregate(total=Sum("echoease_fee"))["total"] or Decimal("0")
        return context


class DisputesView(TemplateView):
    template_name = "custom_admin/disputes.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["disputes"] = Dispute.objects.filter(is_canonical=True).select_related(
            "booking", "opened_by", "subject_user"
        ).order_by("is_resolved", "-created_at")[:200]
        return context


class DisputeDetailView(TemplateView):
    template_name = "custom_admin/dispute_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        dispute = get_object_or_404(
            Dispute.objects.filter(is_canonical=True).select_related("booking").prefetch_related("evidences"),
            public_id=kwargs["dispute_id"],
        )
        context["dispute"] = dispute
        context["downpayment"] = Payment.objects.filter(
            payment_type=Payment.Type.DOWNPAYMENT,
            booking=dispute.booking,
            is_canonical=True,
            payment_status__in=(Payment.Status.PAID, Payment.Status.PARTIALLY_REFUNDED),
        ).first()
        context["can_refund"] = has_backoffice_capability(
            self.request.user,
            BackofficeCapability.REFUNDS,
        )
        return context


@require_GET
def dispute_evidence_download(request, dispute_id, evidence_id):
    evidence = get_object_or_404(
        DisputeEvidence.objects.select_related("dispute"),
        public_id=evidence_id,
        dispute__public_id=dispute_id,
        dispute__is_canonical=True,
        scan_status=MediaScanStatus.CLEAN,
    )
    _audit(request, "dispute.evidence_downloaded", "succeeded", evidence)
    return secure_file_response(
        evidence.file,
        filename=safe_download_name(f"evidence-{evidence.public_id}", evidence.file),
    )


@require_POST
def refund_payment_view(request, dispute_id):
    dispute = get_object_or_404(Dispute, public_id=dispute_id, is_canonical=True)
    try:
        payment_id = uuid.UUID(request.POST.get("payment_id", ""))
    except (ValueError, AttributeError):
        _audit(request, "dispute.refund_failed", "failed", dispute)
        messages.error(request, "The selected payment is invalid.")
        return redirect("dispute_detail", dispute_id=dispute.public_id)
    payment = get_object_or_404(
        Payment,
        public_id=payment_id,
        booking=dispute.booking,
        is_canonical=True,
        payment_type__in=(Payment.Type.DOWNPAYMENT, Payment.Type.FINAL_PAYMENT),
    )
    try:
        amount = Decimal(request.POST.get("amount", ""))
        committed = payment.refunds.filter(
            status__in=(Refund.Status.PENDING, Refund.Status.SUCCEEDED)
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0")
        remaining = payment.amount - committed
        resolution_code = (
            Dispute.Resolution.FULL_REFUND
            if amount == remaining
            else Dispute.Resolution.PARTIAL_REFUND
        )
        dispute = resolve_dispute_service(
            dispute=dispute,
            moderator=request.user,
            resolution_code=resolution_code,
            resolution=request.POST.get("reason") or "Refund approved after dispute review.",
            payment_public_id=payment.public_id,
            refund_amount=amount,
        )
    except (InvalidOperation, TrustDomainError) as exc:
        _audit(request, "dispute.refund_failed", "failed", dispute)
        messages.error(request, str(exc) if isinstance(exc, TrustDomainError) else "Invalid refund amount.")
    else:
        _audit(
            request,
            "dispute.refund_approved",
            "succeeded",
            dispute,
            {"resolution_code": resolution_code},
        )
        messages.success(request, "The refund was recorded for processing.")
    return redirect("dispute_detail", dispute_id=dispute.public_id)


@require_POST
def resolve_dispute(request, dispute_id):
    dispute = get_object_or_404(Dispute, public_id=dispute_id, is_canonical=True)
    try:
        dispute = resolve_dispute_service(
            dispute=dispute,
            moderator=request.user,
            resolution_code=Dispute.Resolution.NO_ACTION,
            resolution=request.POST.get("resolution") or "Reviewed with no further action.",
        )
    except TrustDomainError as exc:
        _audit(request, "dispute.resolution_failed", "failed", dispute)
        messages.error(request, str(exc))
    else:
        _audit(request, "dispute.resolved", "succeeded", dispute, {"resolution_code": dispute.resolution_code})
        messages.success(request, "The dispute was resolved.")
    return redirect("dispute_detail", dispute_id=dispute.public_id)


@require_POST
def decrease_reputation_score(request, dispute_id):
    dispute = get_object_or_404(Dispute, public_id=dispute_id, is_canonical=True)
    try:
        points = int(request.POST.get("points", ""))
        dispute = resolve_dispute_service(
            dispute=dispute,
            moderator=request.user,
            resolution_code=Dispute.Resolution.REPUTATION_PENALTY,
            resolution=f"Reputation decreased by {points} points after moderator review.",
            penalty_points=points,
        )
    except (ValueError, TypeError, TrustDomainError) as exc:
        _audit(request, "dispute.reputation_penalty_failed", "failed", dispute)
        messages.error(request, str(exc) if isinstance(exc, TrustDomainError) else "Invalid points value.")
    else:
        _audit(request, "dispute.reputation_penalty", "succeeded", dispute, {"points": points})
        messages.success(request, f"{points} reputation points were deducted.")
    return redirect("dispute_detail", dispute_id=dispute.public_id)


@require_GET
def user_detail(request, user_id):
    return render(
        request,
        "custom_admin/user_detail.html",
        {"user": _target_user(request.user, user_id)},
    )


def _moderate_user(request, user_id, action, default_reason, audit_action):
    user = _target_user(request.user, user_id)
    reason = request.POST.get("message") or request.POST.get("reason") or default_reason
    try:
        moderate_account(
            target_user=user,
            moderator=request.user,
            action=action,
            reason=reason,
            idempotency_key=request.POST.get("idempotency_key") or f"admin-{uuid.uuid4().hex}",
        )
    except TrustDomainError as exc:
        _audit(request, f"{audit_action}_failed", "failed", user)
        messages.error(request, str(exc))
    else:
        _audit(request, audit_action, "succeeded", user)
        messages.success(request, "The account moderation action was recorded.")
    return redirect("user_detail", user_id=user.public_id)


@require_POST
def suspend_user(request, user_id):
    return _moderate_user(
        request,
        user_id,
        AccountModerationAction.Action.SUSPEND,
        "Account suspended from the moderation dashboard.",
        "account.suspended",
    )


@require_POST
def unsuspend_user(request, user_id):
    return _moderate_user(
        request,
        user_id,
        AccountModerationAction.Action.UNSUSPEND,
        "Account restored from the moderation dashboard.",
        "account.unsuspended",
    )


@require_POST
def warn_user(request, user_id):
    return _moderate_user(
        request,
        user_id,
        AccountModerationAction.Action.WARNING,
        "A warning was issued by the moderation team.",
        "account.warned",
    )


@require_GET
def reported_portfolio_items(request):
    reported_items = PortfolioItem.objects.filter(reported=True).select_related(
        "portfolio__artist__user"
    )[:200]
    return render(
        request,
        "custom_admin/reported_portfolio_items.html",
        {"reported_items": reported_items},
    )


@require_GET
def portfolio_item_detail(request, item_id):
    item = get_object_or_404(
        PortfolioItem.objects.select_related("portfolio__artist__user").prefetch_related("medias"),
        public_id=item_id,
        reported=True,
    )
    return render(request, "custom_admin/portfolio_item_detail.html", {"portfolio_item": item})


@require_GET
def portfolio_media_download(request, item_id, media_id):
    media = get_object_or_404(
        PortfolioItemMedia.objects.select_related("portfolio_item"),
        public_id=media_id,
        portfolio_item__public_id=item_id,
        portfolio_item__reported=True,
        scan_status=MediaScanStatus.CLEAN,
    )
    _audit(request, "content.media_downloaded", "succeeded", media)
    return secure_file_response(
        media.file,
        filename=safe_download_name(f"portfolio-media-{media.public_id}", media.file),
    )


def _moderate_content(request, item_id, decision):
    item = get_object_or_404(PortfolioItem, public_id=item_id, reported=True)
    try:
        moderate_portfolio_item(
            portfolio_item=item,
            moderator=request.user,
            decision=decision,
            note=(
                "Content violated EchoEase moderation guidelines."
                if decision == "remove"
                else "The report was reviewed and no policy violation was found."
            ),
        )
    except TrustDomainError as exc:
        _audit(request, f"content.{decision}_failed", "failed", item)
        messages.error(request, str(exc))
    else:
        _audit(request, f"content.{decision}d", "succeeded", item)
        messages.success(request, "The content moderation decision was recorded.")
    return redirect("reported_portfolio_items")


@require_POST
def delete_portfolio_item(request, item_id):
    return _moderate_content(request, item_id, "remove")


@require_POST
def ignore_portfolio_item(request, item_id):
    return _moderate_content(request, item_id, "dismiss")


@require_GET
def revenue_details(request):
    now = timezone.now()
    periods = {
        "revenue_today": now.replace(hour=0, minute=0, second=0, microsecond=0),
        "revenue_week": now - timedelta(days=now.weekday()),
        "revenue_month": now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
        "revenue_year": now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0),
    }
    context = {
        name: Payment.objects.filter(
            payment_date__gte=start,
            payment_type=Payment.Type.PAYOUT,
            is_canonical=True,
        ).aggregate(total=Sum("echoease_fee"))["total"] or Decimal("0")
        for name, start in periods.items()
    }
    context["transactions"] = Transaction.objects.filter(
        payment__payment_type=Payment.Type.PAYOUT,
        payment__is_canonical=True,
    ).select_related("payment__booking__artist__user", "payment__booking__client").order_by("-created_at")[:200]
    return render(request, "custom_admin/revenue_details.html", context)


@require_GET
def admin_users_management(request):
    return render(
        request,
        "custom_admin/admin_users_management.html",
        {"admin_users": UserAccount.objects.filter(is_superuser=True).order_by("email")},
    )


@require_http_methods(["GET", "POST"])
def create_admin_view(request):
    form = AdminUserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.is_superuser = True
        user.is_staff = True
        user.is_active = True
        user.is_verified = True
        user.role = UserAccount.Role.ADMIN
        user.save()
        _audit(request, "administrator.created", "succeeded", user, {"role": user.role})
        messages.success(request, "Administrator created successfully.")
        return redirect("admin_users")
    return render(request, "custom_admin/create_admin.html", {"form": form})


@require_http_methods(["GET", "POST"])
def edit_admin_view(request, user_id):
    user = get_object_or_404(UserAccount, public_id=user_id, is_superuser=True)
    form = AdminUserUpdateForm(request.POST or None, instance=user)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        _audit(request, "administrator.updated", "succeeded", user, {"role": user.role})
        messages.success(request, "Administrator updated successfully.")
        return redirect("admin_users")
    return render(request, "custom_admin/edit_admin.html", {"user": user, "form": form})


@require_POST
def deactivate_admin_view(request, user_id):
    user = get_object_or_404(UserAccount, public_id=user_id, is_superuser=True)
    try:
        user = deactivate_backoffice_admin(actor=request.user, target=user)
    except ValueError as exc:
        _audit(request, "administrator.deactivation_failed", "failed", user)
        return JsonResponse({"success": False, "message": str(exc)}, status=400)
    _audit(request, "administrator.deactivated", "succeeded", user)
    messages.success(request, "Administrator deactivated successfully.")
    return redirect("admin_users")


class BackofficeAuditListView(TemplateView):
    template_name = "custom_admin/audit_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["audit_events"] = BackofficeAuditEvent.objects.select_related("actor")[:250]
        return context


def _support_conversations(user):
    conversations = Conversation.objects.filter(kind=Conversation.Kind.SUPPORT)
    if not user.is_superuser:
        conversations = conversations.filter(participants=user)
    return conversations.prefetch_related("participants").distinct()


@require_GET
def chat_support_list(request):
    conversations = list(_support_conversations(request.user))
    for conversation in conversations:
        conversation.partner = conversation.participants.exclude(is_chat_support=True).first()
    return render(request, "custom_admin/chat_list.html", {"conversations": conversations})


@require_http_methods(["GET", "POST"])
def conversation_detail(request, conversation_code):
    conversation = get_object_or_404(_support_conversations(request.user), code=conversation_code)
    if request.method == "POST":
        if not conversation.participants.filter(pk=request.user.pk).exists():
            raise Http404
        try:
            message, _ = send_message(
                conversation=conversation,
                author=request.user,
                content=request.POST.get("message", ""),
                idempotency_key=request.POST.get("idempotency_key") or uuid.uuid4().hex,
            )
        except (MessagingError, MessagingForbidden) as exc:
            _audit(request, "support.message_failed", "failed", conversation)
            messages.error(request, str(exc))
        else:
            _audit(
                request,
                "support.message_sent",
                "succeeded",
                conversation,
                {"message_id": str(message.public_id), "conversation_id": str(conversation.code)},
            )
        return redirect("chat_detail", conversation_code=conversation.code)
    partner = conversation.participants.exclude(is_chat_support=True).first()
    chat_messages = Message.objects.filter(
        conversation=conversation,
        mark_deleted=False,
    ).select_related("author").order_by("created_at", "pk")[:500]
    return render(
        request,
        "custom_admin/chat_detail.html",
        {"conversation": conversation, "messages": chat_messages, "partner": partner},
    )
