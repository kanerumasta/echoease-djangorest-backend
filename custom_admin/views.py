from typing import Any
import uuid
from django.shortcuts import render, get_object_or_404, redirect
from django.shortcuts import render
from django.views.generic import TemplateView
from artists.models import Artist, PortfolioItem
from django.contrib import messages
from notification.models import Notification

from dispute.models import AccountModerationAction, Dispute
from users.models import UserAccount
from payment.models import Payment
from booking.models import Booking
from django.http import JsonResponse
from payment.services import FinancialDomainError, FinancialIntegrityError, request_refund
from dispute.services import (
    TrustDomainError,
    moderate_account,
    moderate_portfolio_item,
    resolve_dispute as resolve_dispute_service,
)
from django.utils import timezone
from django.db.models import Sum, Q
from datetime import datetime, timedelta
from transaction.models import Transaction
from .forms import AdminUserCreationForm
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from chat.models import Conversation, Message
from django.db.models import F
from django.utils.timezone import localtime
from django.views.decorators.http import require_POST


class DashboardView(LoginRequiredMixin,TemplateView):
    template_name = 'custom_admin/dashboard.html'

    def get_context_data(self, **kwargs: Any):
        context = super().get_context_data(**kwargs)

        # Calculating the counts
        context['reported_contents_count'] = PortfolioItem.objects.filter(reported=True).count()
        context['artist_users_count'] = UserAccount.objects.filter(role='artist').count()
        context['client_users_count'] = UserAccount.objects.filter(role='client').count()
        context['disputes_count'] = Dispute.objects.filter(is_resolved=False).count()
        context['total_users_count'] = context['artist_users_count'] + context['client_users_count']
        context['artist_users'] = UserAccount.objects.filter(role='artist')
        context['client_users'] = UserAccount.objects.filter(role='client')
        context['total_users'] = UserAccount.objects.all()
        revenue = Payment.objects.filter(payment_type="payout").aggregate(Sum("echoease_fee"))
        context['total_revenue'] = revenue['echoease_fee__sum']



        return context
class DisputesView(TemplateView):
    template_name = 'custom_admin/disputes.html'

    def get_context_data(self, **kwargs: Any):
        context =  super().get_context_data(**kwargs)
        context['disputes'] = Dispute.objects.order_by('is_resolved', '-created_at')
        return context

class DisputeDetailView(TemplateView):
    template_name = 'custom_admin/dispute_detail.html'

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs)
        dispute_id = kwargs.get('dispute_id')
        # Retrieve the specific dispute by its ID
        dispute = get_object_or_404(Dispute, id=dispute_id)
        print(dispute)

        downpayment = Payment.objects.filter(payment_type='downpayment',booking=dispute.booking, is_refunded=False).first()
        context['dispute'] = dispute
        context['downpayment'] = downpayment
        return context

@require_POST
def refund_payment_view(request, dispute_id):
    dispute = get_object_or_404(Dispute, id=dispute_id)

    if request.method == 'POST':
        amount = request.POST.get('amount')
        reason = request.POST.get('reason')
        payment_id = request.POST.get('payment_id')

        if not payment_id:
            # Handle invalid payment_id (empty or None)
            return render(request, 'custom_admin/dispute_detail.html', {'dispute': dispute, 'error': 'Invalid payment ID.'})

        payment = get_object_or_404(
            Payment,
            pk=payment_id,
            booking=dispute.booking,
            is_canonical=True,
        )

        try:
            request_refund(
                payment=payment,
                amount=amount,
                reason=reason or "Dispute resolution",
                requested_by=request.user,
                idempotency_key=f"dispute-{dispute.pk}-payment-{payment.pk}-refund",
            )
            dispute.resolution = 'Refund'
            dispute.save(update_fields=("resolution",))
            return redirect('dispute_detail', dispute_id=dispute.id)
        except (FinancialDomainError, FinancialIntegrityError) as exc:
            return render(
                request,
                'custom_admin/dispute_detail.html',
                {'dispute': dispute, 'error': str(exc)},
                status=409,
            )

    return render(request, 'custom_admin/dispute_detail.html', {'dispute': dispute})



@require_POST
def resolve_dispute(request, dispute_id):
    # Retrieve the dispute object
    dispute = get_object_or_404(Dispute, id=dispute_id)
    resolution = request.POST.get('resolution')

    try:
        resolve_dispute_service(
            dispute=dispute,
            moderator=request.user,
            resolution_code=Dispute.Resolution.NO_ACTION,
            resolution=resolution or "Reviewed with no further action.",
        )
    except TrustDomainError as exc:
        messages.error(request, str(exc))

    return redirect('dispute_detail', dispute_id=dispute.id)

@require_POST
def decrease_reputation_score(request, dispute_id):
    dispute = get_object_or_404(Dispute, id=dispute_id)
    points = request.POST.get('points')

    # Validate points input
    try:
        points = int(points)
        if points <= 0:
            raise ValueError("Points must be greater than zero.")
    except (ValueError, TypeError):
        messages.error(request, "Invalid points value.")
        return redirect('dispute_detail', dispute_id=dispute.pk)

    try:
        dispute = resolve_dispute_service(
            dispute=dispute,
            moderator=request.user,
            resolution_code=Dispute.Resolution.REPUTATION_PENALTY,
            resolution=f"Reputation decreased by {points} points after moderator review.",
            penalty_points=points,
        )
    except TrustDomainError as exc:
        messages.error(request, str(exc))
        return redirect('dispute_detail', dispute_id=dispute.pk)
    messages.success(request, f"{points} reputation points were deducted.")
    return redirect('dispute_detail', dispute_id=dispute.pk)
def user_detail(request, user_id):
    # Fetch the user object
    user = get_object_or_404(UserAccount, id=user_id)

    if request.method == "POST":
        # Handle suspension
        if "suspend_user" in request.POST:
            try:
                moderate_account(
                    target_user=user,
                    moderator=request.user,
                    action=AccountModerationAction.Action.SUSPEND,
                    reason="Account suspended from the moderation dashboard.",
                    idempotency_key=f"admin-{uuid.uuid4().hex}",
                )
                messages.success(request, "User has been suspended successfully.")
            except TrustDomainError as exc:
                messages.error(request, str(exc))
            return redirect('user_detail', user_id=user.id)

        # Handle warning
        # elif "send_warning" in request.POST:
        #     warning_message = request.POST.get("warning_message")
        #     if warning_message:
        #         # Logic for sending the warning (e.g., email or saving it to the database)
        #         # You can store the warning message in a related model or send it via email
        #         # Example: save warning in a 'Warnings' model (implement this as per your needs)
        #         user.warnings.create(message=warning_message, sent_by=request.user)
        #         messages.success(request, "Warning has been sent to the user.")
        #         return redirect('user_detail', user_id=user.id)

    return render(request, 'custom_admin/user_detail.html', {'user': user})


from django.shortcuts import redirect

@require_POST
def suspend_user(request, user_id):
    # Fetch the user object
    user = get_object_or_404(UserAccount, id=user_id)

    # Check if the request method is POST (for safety)
    if request.method == "POST":
        try:
            moderate_account(
                target_user=user,
                moderator=request.user,
                action=AccountModerationAction.Action.SUSPEND,
                reason="Account suspended from the moderation dashboard.",
                idempotency_key=f"admin-{uuid.uuid4().hex}",
            )
        except TrustDomainError as exc:
            messages.error(request, str(exc))

        # Redirect back to the user detail page after suspension
        return redirect('user_detail', user_id=user.id)

    # If it's not a POST request, respond with an error
    return JsonResponse({'success': False, 'message': 'Invalid request method.'})

from django.shortcuts import redirect

@require_POST
def unsuspend_user(request, user_id):
    # Fetch the user object
    user = get_object_or_404(UserAccount, id=user_id)

    # Check if the user is suspended
    if user.is_suspended:
        try:
            moderate_account(
                target_user=user,
                moderator=request.user,
                action=AccountModerationAction.Action.UNSUSPEND,
                reason="Account restored from the moderation dashboard.",
                idempotency_key=f"admin-{uuid.uuid4().hex}",
            )
        except TrustDomainError as exc:
            messages.error(request, str(exc))

        # Redirect back to the user detail page after unsuspension
        return redirect('user_detail', user_id=user.id)

    return JsonResponse({'success': False, 'message': 'User is not suspended.'})
@require_POST
def warn_user(request, user_id):
    # Fetch the user object
    user = get_object_or_404(UserAccount, id=user_id)
    message = request.POST.get('message')

    try:
        moderate_account(
            target_user=user,
            moderator=request.user,
            action=AccountModerationAction.Action.WARNING,
            reason=message or "A warning was issued by the moderation team.",
            idempotency_key=f"admin-{uuid.uuid4().hex}",
        )
    except TrustDomainError as exc:
        messages.error(request, str(exc))

        # Redirect back to the user detail page after unsuspension
    return redirect('user_detail', user_id=user.id)


def reported_portfolio_items(request):
    reported_items = PortfolioItem.objects.filter(reported=True)
    return render(request, 'custom_admin/reported_portfolio_items.html', {'reported_items': reported_items})

def portfolio_item_detail(request, item_id):
    portfolio_item = get_object_or_404(PortfolioItem, id=item_id)
    return render(request, 'custom_admin/portfolio_item_detail.html', {'portfolio_item': portfolio_item})


@require_POST
def delete_portfolio_item(request, item_id):
    """Soft-removes reported content through the audited moderation service."""
    portfolio_item = get_object_or_404(PortfolioItem, id=item_id)
    try:
        moderate_portfolio_item(
            portfolio_item=portfolio_item,
            moderator=request.user,
            decision="remove",
            note="Content violated EchoEase moderation guidelines.",
        )
    except TrustDomainError as exc:
        messages.error(request, str(exc))
    return redirect('reported_portfolio_items')

@require_POST
def ignore_portfolio_item(request, item_id):
    """Handles ignoring a reported portfolio item."""
    portfolio_item = get_object_or_404(PortfolioItem, id=item_id)
    try:
        moderate_portfolio_item(
            portfolio_item=portfolio_item,
            moderator=request.user,
            decision="dismiss",
            note="The report was reviewed and no policy violation was found.",
        )
    except TrustDomainError as exc:
        messages.error(request, str(exc))
    return redirect('reported_portfolio_items')


def revenue_details(request):
    today = datetime.today()
    start_of_week = today - timedelta(days=today.weekday())  # Monday
    start_of_month = today.replace(day=1)
    start_of_year = today.replace(month=1, day=1)

    # Revenue calculations
    revenue_today = Payment.objects.filter(
       payment_date__date=today.date(),
        payment_type = "payout"
    ).aggregate(total=Sum('echoease_fee'))['total'] or 0

    revenue_week = Payment.objects.filter(
       payment_date__date__gte=start_of_week.date(),
         payment_type = "payout"
    ).aggregate(total=Sum('echoease_fee'))['total'] or 0

    revenue_month = Payment.objects.filter(
       payment_date__date__gte=start_of_month,
        payment_type = "payout"
    ).aggregate(total=Sum('echoease_fee'))['total'] or 0

    revenue_year = Payment.objects.filter(
       payment_date__date__gte=start_of_year,
        payment_type = "payout"
    ).aggregate(total=Sum('echoease_fee'))['total'] or 0

    # Get all transactions
    transactions = Transaction.objects.filter(payment__payment_type="payout").order_by('-created_at')

    context = {
        'revenue_today': revenue_today,
        'revenue_week': revenue_week,
        'revenue_month': revenue_month,
        'revenue_year': revenue_year,
        'transactions': transactions,
    }
    return render(request, 'custom_admin/revenue_details.html', context)


# View to display and manage admin users
def admin_users_management(request):
    admin_users = UserAccount.objects.filter(is_superuser=True)  # Fetch all superusers (admin users)
    return render(request, 'custom_admin/admin_users_management.html', {
        'admin_users': admin_users,
    })

# View to create a new admin user
def create_admin_view(request):
    if request.method == "POST":
        form = AdminUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            user.is_superuser = True  # Set the user as an admin
            user.is_staff = True  # Admins should also be staff
            user.role = UserAccount.Role.ADMIN
            user.save()
            messages.success(request, 'Admin user created successfully!')
            return redirect('admin_users')
    else:
        form = AdminUserCreationForm()

    return render(request, 'custom_admin/create_admin.html', {'form': form})

# View to edit an admin user
def edit_admin_view(request, user_id):
    user = get_object_or_404(UserAccount, id=user_id)
    if request.method == "POST":
        user.first_name = request.POST['first_name']
        user.last_name = request.POST['last_name']
        user.email = request.POST['email']
        user.save()
        messages.success(request, 'Admin user updated successfully!')
        return redirect('admin_users')

    return render(request, 'custom_admin/edit_admin.html', {'user': user})

# View to delete an admin user
@require_POST
def delete_admin_view(request, user_id):
    user = get_object_or_404(UserAccount, id=user_id)
    if user.pk == request.user.pk:
        return JsonResponse(
            {'success': False, 'message': 'You cannot delete your own admin account.'},
            status=400,
        )
    if user.is_superuser and UserAccount.objects.filter(is_superuser=True).count() <= 1:
        return JsonResponse(
            {'success': False, 'message': 'The final superuser cannot be deleted.'},
            status=400,
        )
    user.delete()
    messages.success(request, 'Admin user deleted successfully!')
    return redirect('admin_users')
@login_required
def chat_support_list(request):
    conversations = Conversation.objects.filter(participants=request.user)  # Adjust filter based on your model
    for conversation in conversations:
        # Find the partner in the conversation
        partner = conversation.participants.exclude(id=request.user.id).first()
        # Add the partner to the conversation object or to a list
        conversation.partner = partner
    context = {
        'conversations': conversations,

    }
    return render(request, 'custom_admin/chat_list.html', context)

@login_required
def conversation_detail(request, conversation_code):
    conversation = get_object_or_404(Conversation, code=conversation_code)
    # Find the partner (exclude the current user)
    partner = conversation.participants.exclude(id=request.user.id).first()
    messages = Message.objects.filter(conversation=conversation).order_by('created_at')
    print(partner)

    if request.method == 'POST':
        message_content = request.POST.get('message')
        if message_content:
            # Create a new message for the conversation
            new_message = Message.objects.create(
                conversation=conversation,
                content=message_content,
                author=request.user
            )
            new_message.save()

            return redirect('chat_detail', conversation_code=conversation.code)

    context = {
        'conversation': conversation,
        'messages': messages,
        'partner':partner
    }
    return render(request, 'custom_admin/chat_detail.html', context)
