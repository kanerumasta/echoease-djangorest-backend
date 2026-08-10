from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def encode_user_id(user):
    return urlsafe_base64_encode(force_bytes(user.pk))


def send_account_email_now(user, purpose):
    uid = encode_user_id(user)
    token = default_token_generator.make_token(user)
    query = urlencode({"uid": uid, "token": token})
    if purpose == "activation":
        subject = "Verify your EchoEase account"
        url = f"{settings.AUTH_V2_FRONTEND_URL.rstrip('/')}/verify-email?{query}"
        message = f"Verify your EchoEase account using this link: {url}"
    elif purpose == "password_reset":
        subject = "Reset your EchoEase password"
        url = f"{settings.AUTH_V2_FRONTEND_URL.rstrip('/')}/password-reset?{query}"
        message = f"Reset your EchoEase password using this link: {url}"
    else:
        raise ValueError("Unsupported account email purpose")

    send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )
