from django.conf import settings
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .csrf import enforce_csrf
from .models import AuthenticationSession
from .services import account_can_authenticate


class SessionJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        header = self.get_header(request)
        used_cookie = header is None
        raw_token = (
            request.COOKIES.get(settings.AUTH_V2_ACCESS_COOKIE)
            if used_cookie
            else self.get_raw_token(header)
        )
        if raw_token is None:
            return None

        validated_token = self.get_validated_token(raw_token)
        user = self.get_user(validated_token)
        session_id = validated_token.get("sid")
        if not session_id or not account_can_authenticate(user):
            raise AuthenticationFailed("Authentication credentials are invalid.")

        session_exists = AuthenticationSession.objects.filter(
            id=session_id,
            user=user,
            revoked_at__isnull=True,
            expires_at__gt=self._now(),
        ).exists()
        if not session_exists:
            raise AuthenticationFailed("Authentication credentials are invalid.")

        if used_cookie and request.method not in ("GET", "HEAD", "OPTIONS", "TRACE"):
            enforce_csrf(request)
        return user, validated_token

    @staticmethod
    def _now():
        from django.utils import timezone

        return timezone.now()

