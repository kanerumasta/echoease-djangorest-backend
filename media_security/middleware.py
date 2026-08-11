from django.conf import settings
from django.http import JsonResponse


class MediaRequestSizeMiddleware:
    """Reject declared oversized request bodies before parsers touch uploaded files."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            content_length = int(request.META.get("CONTENT_LENGTH", "0") or 0)
        except (TypeError, ValueError):
            content_length = 0
        if content_length > settings.MEDIA_MAX_REQUEST_BYTES:
            return JsonResponse(
                {"detail": "The request body is too large."},
                status=413,
            )
        return self.get_response(request)
