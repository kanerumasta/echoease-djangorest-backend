from django.db import IntegrityError, transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from artists.models import PortfolioItem
from booking.models import Booking
from notification.models import Notification
from payment.models import Payment, Refund
from payment.services import FinancialDomainError, request_refund
from users.models import UserAccount

from .models import (
    AccountModerationAction,
    ContentReport,
    Dispute,
    DisputeEvidence,
    ReputationEvent,
)


class TrustDomainError(Exception):
    pass


class TrustIntegrityError(TrustDomainError):
    pass


def user_is_dispute_participant(dispute, user):
    return user.pk in {dispute.opened_by_id, dispute.subject_user_id}


def visible_disputes(user):
    if user.is_moderator:
        return Dispute.objects.all()
    return Dispute.objects.filter(Q(opened_by=user) | Q(subject_user=user))


@transaction.atomic
def create_dispute(*, booking, opened_by, reason, description):
    booking = Booking.objects.select_for_update().select_related("artist__user").get(
        pk=booking.pk
    )
    if booking.client_id is None:
        raise TrustIntegrityError("The booking has no client participant.")
    artist_user = booking.artist.user
    if opened_by.pk == booking.client_id:
        party = Dispute.Party.CLIENT
        subject = artist_user
    elif opened_by.pk == artist_user.pk:
        party = Dispute.Party.ARTIST
        subject = booking.client
    else:
        raise TrustDomainError("Only booking participants can open a dispute.")
    if booking.status not in {
        Booking.Status.APPROVED,
        Booking.Status.CANCELLED,
        Booking.Status.COMPLETED,
    }:
        raise TrustDomainError("This booking is not eligible for a dispute.")
    cleaned = " ".join((description or "").split())
    if len(cleaned) < 10 or len(cleaned) > 5000:
        raise TrustDomainError("Description must contain 10 to 5000 characters.")
    if reason not in Dispute.Reason.values:
        raise TrustDomainError("Invalid dispute reason.")
    try:
        dispute = Dispute.objects.create(
            dispute_type=party,
            booking=booking,
            opened_by=opened_by,
            subject_user=subject,
            artist=booking.artist,
            client=booking.client,
            reason=reason,
            description=cleaned,
        )
    except IntegrityError as exc:
        raise TrustDomainError("You already opened a dispute for this booking.") from exc
    Notification.objects.create(
        user=subject,
        notification_type="warning",
        title="A booking dispute was opened",
        description=f"A dispute was opened for booking {booking.booking_reference}.",
        booking=booking,
    )
    return dispute


@transaction.atomic
def cancel_dispute(*, dispute, actor):
    dispute = Dispute.objects.select_for_update().get(pk=dispute.pk)
    if dispute.opened_by_id != actor.pk:
        raise TrustDomainError("Only the dispute opener can cancel it.")
    if dispute.status != Dispute.Status.OPEN:
        raise TrustDomainError("Only an open, unreviewed dispute can be cancelled.")
    dispute.status = Dispute.Status.CANCELLED
    dispute.is_resolved = False
    dispute.save(update_fields=("status", "is_resolved", "updated_at"))
    return dispute


@transaction.atomic
def add_evidence(*, dispute, uploaded_by, media_type, file, description=""):
    dispute = Dispute.objects.select_for_update().get(pk=dispute.pk)
    if not uploaded_by.is_moderator and not user_is_dispute_participant(dispute, uploaded_by):
        raise TrustDomainError("Only dispute participants can add evidence.")
    if dispute.status not in {
        Dispute.Status.OPEN,
        Dispute.Status.UNDER_REVIEW,
        Dispute.Status.ESCALATED,
    }:
        raise TrustDomainError("Evidence cannot be added to a closed dispute.")
    content_type = getattr(file, "content_type", "").lower()
    safe_extension = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "application/pdf": ".pdf",
    }.get(content_type)
    if safe_extension is None:
        raise TrustDomainError("Unsupported evidence type.")
    file.name = f"evidence{safe_extension}"
    return DisputeEvidence.objects.create(
        dispute=dispute,
        uploaded_by=uploaded_by,
        media_type=media_type,
        file=file,
        description=(description or "").strip()[:1000],
    )


@transaction.atomic
def adjust_reputation(
    *, user, delta, source, reason, idempotency_key, created_by=None, dispute=None, booking=None
):
    existing = ReputationEvent.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        if existing.user_id != user.pk or existing.source != source:
            raise TrustIntegrityError("Reputation idempotency key was reused.")
        return existing
    user = UserAccount.objects.select_for_update().get(pk=user.pk)
    existing = ReputationEvent.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        if existing.user_id != user.pk or existing.source != source:
            raise TrustIntegrityError("Reputation idempotency key was reused.")
        return existing
    requested_delta = int(delta)
    resulting_score = max(0, min(100, user.reputation_score + requested_delta))
    applied_delta = resulting_score - user.reputation_score
    UserAccount.objects.filter(pk=user.pk).update(reputation_score=resulting_score)
    try:
        return ReputationEvent.objects.create(
            user=user,
            delta=applied_delta,
            resulting_score=resulting_score,
            source=source,
            reason=(reason or "")[:500],
            idempotency_key=idempotency_key,
            created_by=created_by,
            dispute=dispute,
            booking=booking,
        )
    except IntegrityError as exc:
        raise TrustIntegrityError("Duplicate reputation event.") from exc


def _resolve_refund(*, dispute, moderator, payment_public_id, refund_amount, full):
    if dispute.dispute_type != Dispute.Party.CLIENT:
        raise TrustDomainError("Automatic refunds are available only to the booking client.")
    payment = Payment.objects.filter(
        public_id=payment_public_id,
        booking=dispute.booking,
        user=dispute.booking.client,
        is_canonical=True,
        payment_type__in=(Payment.Type.DOWNPAYMENT, Payment.Type.FINAL_PAYMENT),
    ).first()
    if payment is None:
        raise TrustDomainError("The selected booking payment was not found.")
    amount = refund_amount
    if full:
        committed = payment.refunds.filter(
            status__in=(Refund.Status.PENDING, Refund.Status.SUCCEEDED)
        ).aggregate(total=Sum("amount"))["total"] or 0
        amount = payment.amount - committed
    if amount is None:
        raise TrustDomainError("A refund amount is required.")
    try:
        return request_refund(
            payment=payment,
            amount=amount,
            reason=f"Dispute {dispute.public_id}: {dispute.reason}",
            requested_by=moderator,
            idempotency_key=f"dispute-{dispute.public_id}-refund",
        )
    except FinancialDomainError as exc:
        raise TrustDomainError(str(exc)) from exc


@transaction.atomic
def resolve_dispute(
    *,
    dispute,
    moderator,
    resolution_code,
    resolution,
    penalty_points=None,
    payment_public_id=None,
    refund_amount=None,
):
    if not moderator.is_moderator:
        raise TrustDomainError("Moderator access is required.")
    booking = Booking.objects.select_for_update().get(pk=dispute.booking_id)
    dispute = Dispute.objects.select_for_update().select_related(
        "opened_by", "subject_user"
    ).get(pk=dispute.pk)
    if dispute.status in {Dispute.Status.RESOLVED, Dispute.Status.CANCELLED}:
        raise TrustDomainError("This dispute is already closed.")
    cleaned_resolution = " ".join((resolution or "").split())
    if len(cleaned_resolution) < 5 or len(cleaned_resolution) > 5000:
        raise TrustDomainError("Resolution must contain 5 to 5000 characters.")
    if resolution_code not in Dispute.Resolution.values:
        raise TrustDomainError("Invalid dispute resolution.")

    refund = None
    if resolution_code in {
        Dispute.Resolution.PARTIAL_REFUND,
        Dispute.Resolution.FULL_REFUND,
    }:
        refund = _resolve_refund(
            dispute=dispute,
            moderator=moderator,
            payment_public_id=payment_public_id,
            refund_amount=refund_amount,
            full=resolution_code == Dispute.Resolution.FULL_REFUND,
        )
    elif resolution_code == Dispute.Resolution.REPUTATION_PENALTY:
        points = int(penalty_points or 0)
        if points < 1 or points > 25:
            raise TrustDomainError("Penalty must be between 1 and 25 points.")
        adjust_reputation(
            user=dispute.subject_user,
            delta=-points,
            source=ReputationEvent.Source.DISPUTE_RESOLUTION,
            reason=cleaned_resolution,
            idempotency_key=f"dispute-{dispute.public_id}-reputation",
            created_by=moderator,
            dispute=dispute,
            booking=booking,
        )
    elif resolution_code == Dispute.Resolution.WARNING:
        UserAccount.objects.filter(pk=dispute.subject_user_id).update(
            warnings=F("warnings") + 1
        )
    elif resolution_code == Dispute.Resolution.SUSPENSION:
        UserAccount.objects.filter(pk=dispute.subject_user_id).update(
            is_suspended=True,
            is_active=False,
        )

    dispute.status = Dispute.Status.RESOLVED
    dispute.is_resolved = True
    dispute.date_resolved = timezone.now()
    dispute.resolution_code = resolution_code
    dispute.resolution = cleaned_resolution
    dispute.moderator = moderator
    dispute.refund = refund
    dispute.save(
        update_fields=(
            "status",
            "is_resolved",
            "date_resolved",
            "resolution_code",
            "resolution",
            "moderator",
            "refund",
            "updated_at",
        )
    )
    Notification.objects.create(
        user=dispute.opened_by,
        notification_type="admin",
        title="Dispute resolved",
        description=f"Your dispute for booking {booking.booking_reference} was resolved.",
        booking=booking,
    )
    Notification.objects.create(
        user=dispute.subject_user,
        notification_type="admin",
        title="Dispute resolved",
        description=f"The dispute for booking {booking.booking_reference} was resolved.",
        booking=booking,
    )
    return dispute


@transaction.atomic
def create_content_report(*, portfolio_item, reporter, reason, description=""):
    item = PortfolioItem.objects.select_for_update().get(pk=portfolio_item.pk)
    if item.portfolio.artist_id is None:
        raise TrustIntegrityError("The portfolio item has no artist owner.")
    if item.portfolio.artist.user_id == reporter.pk:
        raise TrustDomainError("You cannot report your own content.")
    if item.moderation_status == PortfolioItem.ModerationStatus.REMOVED:
        raise TrustDomainError("This content is no longer public.")
    try:
        report, created = ContentReport.objects.get_or_create(
            portfolio_item=item,
            reporter=reporter,
            defaults={
                "reason": reason,
                "description": (description or "").strip()[:2000],
            },
        )
    except IntegrityError as exc:
        raise TrustDomainError("You already reported this content.") from exc
    if not created:
        raise TrustDomainError("You already reported this content.")
    item.reported = True
    item.moderation_status = PortfolioItem.ModerationStatus.UNDER_REVIEW
    item.save(update_fields=("reported", "moderation_status", "updated_at"))
    return report


@transaction.atomic
def moderate_portfolio_item(*, portfolio_item, moderator, decision, note):
    if not moderator.is_moderator:
        raise TrustDomainError("Moderator access is required.")
    item = PortfolioItem.objects.select_for_update().get(pk=portfolio_item.pk)
    if item.portfolio.artist_id is None:
        raise TrustIntegrityError("The portfolio item has no artist owner.")
    if decision not in {"remove", "dismiss"}:
        raise TrustDomainError("Invalid moderation decision.")
    cleaned_note = " ".join((note or "").split())
    if len(cleaned_note) < 5 or len(cleaned_note) > 2000:
        raise TrustDomainError("Decision note must contain 5 to 2000 characters.")
    report_status = (
        ContentReport.Status.ACTIONED if decision == "remove" else ContentReport.Status.DISMISSED
    )
    ContentReport.objects.filter(
        portfolio_item=item,
        status=ContentReport.Status.OPEN,
    ).update(
        status=report_status,
        moderator=moderator,
        decision_note=cleaned_note,
        resolved_at=timezone.now(),
    )
    item.reported = False
    item.moderation_status = (
        PortfolioItem.ModerationStatus.REMOVED
        if decision == "remove"
        else PortfolioItem.ModerationStatus.VISIBLE
    )
    item.moderated_at = timezone.now()
    item.save(
        update_fields=("reported", "moderation_status", "moderated_at", "updated_at")
    )
    Notification.objects.create(
        user=item.portfolio.artist.user,
        notification_type="reports",
        title="Content moderation decision",
        description=cleaned_note,
    )
    return item


@transaction.atomic
def moderate_account(*, target_user, moderator, action, reason, idempotency_key):
    if not moderator.is_moderator:
        raise TrustDomainError("Moderator access is required.")
    if target_user.pk == moderator.pk:
        raise TrustDomainError("Moderators cannot act on their own account.")
    target = UserAccount.objects.select_for_update().get(pk=target_user.pk)
    if (target.is_staff or target.is_superuser) and not moderator.is_superuser:
        raise TrustDomainError("Only a superuser can moderate a staff account.")
    cleaned_reason = " ".join((reason or "").split())
    cleaned_key = (idempotency_key or "").strip()
    if len(cleaned_reason) < 5 or len(cleaned_reason) > 1000:
        raise TrustDomainError("Reason must contain 5 to 1000 characters.")
    if not cleaned_key or len(cleaned_key) > 100:
        raise TrustDomainError("A valid idempotency key is required.")
    existing = AccountModerationAction.objects.filter(
        idempotency_key=cleaned_key
    ).first()
    if existing:
        if existing.target_user_id != target.pk or existing.action != action:
            raise TrustIntegrityError("Moderation idempotency key was reused.")
        return existing
    if action == AccountModerationAction.Action.WARNING:
        UserAccount.objects.filter(pk=target.pk).update(warnings=F("warnings") + 1)
    elif action == AccountModerationAction.Action.SUSPEND:
        if target.is_suspended:
            raise TrustDomainError("The account is already suspended.")
        UserAccount.objects.filter(pk=target.pk).update(is_suspended=True, is_active=False)
    elif action == AccountModerationAction.Action.UNSUSPEND:
        if not target.is_suspended:
            raise TrustDomainError("The account is not suspended.")
        UserAccount.objects.filter(pk=target.pk).update(is_suspended=False, is_active=True)
    else:
        raise TrustDomainError("Invalid moderation action.")
    try:
        moderation_action = AccountModerationAction.objects.create(
            target_user=target,
            moderator=moderator,
            action=action,
            reason=cleaned_reason,
            idempotency_key=cleaned_key,
        )
    except IntegrityError as exc:
        raise TrustIntegrityError("Duplicate moderation action.") from exc
    Notification.objects.create(
        user=target,
        notification_type=(
            "warning"
            if action == AccountModerationAction.Action.WARNING
            else "admin"
        ),
        title="Account moderation update",
        description=cleaned_reason,
    )
    return moderation_action
