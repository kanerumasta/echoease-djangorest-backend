import logging
import secrets
from functools import wraps

from django.conf import settings
from django.http import JsonResponse


logger = logging.getLogger(__name__)


def require_xendit_webhook_token(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        configured_token = settings.XENDIT_WEBHOOK_TOKEN
        if not configured_token:
            logger.error("Xendit webhook rejected because verification is not configured")
            return JsonResponse({"error": "Webhook verification unavailable"}, status=503)

        supplied_token = request.headers.get("x-callback-token", "")
        if not supplied_token or not secrets.compare_digest(
            str(supplied_token),
            str(configured_token),
        ):
            logger.warning("Xendit webhook rejected due to invalid verification token")
            return JsonResponse({"error": "Invalid webhook verification"}, status=403)
        return view(request, *args, **kwargs)

    return wrapped
