import hashlib
import hmac

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.urls import reverse


class BackofficeSecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        login_path = reverse("admin:login")
        is_login_attempt = request.method == "POST" and request.path == login_path
        throttle_key = self._throttle_key(request) if is_login_attempt else None
        if throttle_key and cache.get(throttle_key, 0) >= settings.BACKOFFICE_LOGIN_MAX_ATTEMPTS:
            response = HttpResponse("Too many sign-in attempts. Try again later.", status=429)
            response["Retry-After"] = str(settings.BACKOFFICE_LOGIN_WINDOW_SECONDS)
            return self._secure(response, request.path)

        response = self.get_response(request)
        if throttle_key:
            if response.status_code in (301, 302, 303):
                cache.delete(throttle_key)
            elif not cache.add(
                throttle_key,
                1,
                timeout=settings.BACKOFFICE_LOGIN_WINDOW_SECONDS,
            ):
                try:
                    cache.incr(throttle_key)
                except ValueError:
                    cache.set(
                        throttle_key,
                        1,
                        timeout=settings.BACKOFFICE_LOGIN_WINDOW_SECONDS,
                    )
        return self._secure(response, request.path)

    @staticmethod
    def _throttle_key(request):
        forwarded = (
            request.META.get("HTTP_X_FORWARDED_FOR", "")
            if settings.BACKOFFICE_TRUST_X_FORWARDED_FOR
            else ""
        )
        ip_address = (
            forwarded.split(",", 1)[0].strip()
            if forwarded
            else request.META.get("REMOTE_ADDR", "")
        )
        username = str(request.POST.get("username") or "").strip().lower()[:254]
        digest = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            f"{ip_address}|{username}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"backoffice-login:{digest}"

    @staticmethod
    def _secure(response, path):
        if path.startswith("/myadmin/") or path.startswith("/admin/"):
            response["Cache-Control"] = "no-store, private"
            response["Pragma"] = "no-cache"
            response["X-Robots-Tag"] = "noindex, nofollow"
        return response
