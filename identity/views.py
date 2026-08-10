import logging

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.middleware.csrf import get_token
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from .authentication import SessionJWTAuthentication
from .cookies import clear_auth_cookies, set_auth_cookies
from .csrf import enforce_csrf
from .audit import record_authentication_event
from .delivery import queue_account_email
from .models import AuthenticationEvent, AuthenticationSession
from .serializers import (
    AccountSerializer,
    AuthenticationSessionSerializer,
    CredentialResponseSerializer,
    CSRFResponseSerializer,
    DetailSerializer,
    EmailActionSerializer,
    LoginSerializer,
    LogoutSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    RefreshSerializer,
    RegistrationSerializer,
    TokenActionSerializer,
)
from .services import (
    InvalidSession,
    account_can_authenticate,
    issue_credentials,
    revoke_refresh_token,
    revoke_user_sessions,
    rotate_credentials,
)
from .tokens import user_from_token
from users.throttles import AuthRateThrottle


logger = logging.getLogger(__name__)
User = get_user_model()
GENERIC_AUTH_ERROR = "Unable to authenticate with the supplied credentials."
AuthenticationEventType = AuthenticationEvent.EventType


def _authentication_failure():
    response = Response(
        {"detail": GENERIC_AUTH_ERROR},
        status=status.HTTP_401_UNAUTHORIZED,
    )
    response["WWW-Authenticate"] = "Bearer"
    response["Cache-Control"] = "no-store"
    return response


def _credential_response(credentials, client_type, response_status=status.HTTP_200_OK):
    data = {
        "account": AccountSerializer(credentials.session.user).data,
        "session_id": credentials.session.id,
        "access_expires_in": settings.AUTH_V2_ACCESS_MINUTES * 60,
    }
    response = Response(data, status=response_status)
    if client_type == "web":
        set_auth_cookies(response, credentials.access_token, credentials.refresh_token)
    else:
        response.data.update(
            {
                "access_token": credentials.access_token,
                "refresh_token": credentials.refresh_token,
                "token_type": "Bearer",
            }
        )
    response["Cache-Control"] = "no-store"
    response["Pragma"] = "no-cache"
    return response


class PublicAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]


class AuthenticatedAPIView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]


class CSRFTokenView(PublicAPIView):
    @extend_schema(responses=CSRFResponseSerializer)
    def get(self, request):
        response = Response({"csrf_token": get_token(request)})
        response["Cache-Control"] = "no-store"
        return response


class RegisterView(PublicAPIView):
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=RegistrationSerializer, responses={201: DetailSerializer})
    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("client_type", "web") == "web":
            enforce_csrf(request)
        user = serializer.save()
        queue_account_email(user, "activation")
        record_authentication_event(
            request,
            AuthenticationEventType.REGISTRATION_CREATED,
            user=user,
            subject=user.email,
        )
        logger.info("identity.registration_created", extra={"user_id": user.pk})
        return Response(
            {"detail": "Account created. Check your email to verify the account."},
            status=status.HTTP_201_CREATED,
        )


class VerifyEmailView(PublicAPIView):
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=TokenActionSerializer, responses={204: None})
    def post(self, request):
        serializer = TokenActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = user_from_token(
            serializer.validated_data["uid"],
            serializer.validated_data["token"],
        )
        if user is None:
            return Response(
                {"detail": "The verification link is invalid or expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.is_active = True
        user.is_verified = True
        user.save(update_fields=("is_active", "is_verified"))
        record_authentication_event(
            request,
            AuthenticationEventType.EMAIL_VERIFIED,
            user=user,
            subject=user.email,
        )
        logger.info("identity.email_verified", extra={"user_id": user.pk})
        return Response(status=status.HTTP_204_NO_CONTENT)


class ResendVerificationView(PublicAPIView):
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=EmailActionSerializer, responses={202: DetailSerializer})
    def post(self, request):
        serializer = EmailActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data["email"]).first()
        if user and not user.is_verified:
            queue_account_email(user, "activation")
        return Response(
            {"detail": "If verification is required, an email has been sent."},
            status=status.HTTP_202_ACCEPTED,
        )


class LoginView(PublicAPIView):
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=LoginSerializer, responses=CredentialResponseSerializer)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client_type = serializer.validated_data.get("client_type", "web")
        if client_type == "web":
            enforce_csrf(request)

        user = authenticate(
            request=request,
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        if not account_can_authenticate(user):
            record_authentication_event(
                request,
                AuthenticationEventType.LOGIN_FAILED,
                subject=serializer.validated_data["email"],
                success=False,
            )
            return _authentication_failure()

        credentials = issue_credentials(user, request)
        record_authentication_event(
            request,
            AuthenticationEventType.LOGIN_SUCCEEDED,
            user=user,
            session_id=credentials.session.id,
            subject=user.email,
        )
        logger.info(
            "identity.login_succeeded",
            extra={"user_id": user.pk, "session_id": str(credentials.session.id)},
        )
        return _credential_response(credentials, client_type)


class RefreshView(PublicAPIView):
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=RefreshSerializer, responses=CredentialResponseSerializer)
    def post(self, request):
        serializer = RefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client_type = serializer.validated_data.get("client_type", "web")
        if client_type == "web":
            enforce_csrf(request)
            refresh_token = request.COOKIES.get(settings.AUTH_V2_REFRESH_COOKIE)
        else:
            refresh_token = serializer.validated_data.get("refresh_token")
        if not refresh_token:
            return _authentication_failure()

        try:
            credentials = rotate_credentials(refresh_token, request)
        except InvalidSession as exc:
            event_type = (
                AuthenticationEventType.REFRESH_REUSE_DETECTED
                if exc.reason == "reuse_detected"
                else AuthenticationEventType.REFRESH_FAILED
            )
            record_authentication_event(
                request,
                event_type,
                success=False,
                metadata={"reason": exc.reason},
            )
            return _authentication_failure()
        record_authentication_event(
            request,
            AuthenticationEventType.SESSION_REFRESHED,
            user=credentials.session.user,
            session_id=credentials.session.id,
        )
        return _credential_response(credentials, client_type)


class LogoutView(PublicAPIView):
    @extend_schema(request=LogoutSerializer, responses={204: None})
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client_type = serializer.validated_data.get("client_type", "web")
        if client_type == "web":
            enforce_csrf(request)
            refresh_token = request.COOKIES.get(settings.AUTH_V2_REFRESH_COOKIE)
        else:
            refresh_token = serializer.validated_data.get("refresh_token")
        revoked_session = revoke_refresh_token(
            refresh_token,
            AuthenticationSession.RevokeReason.LOGOUT,
        )
        record_authentication_event(
            request,
            AuthenticationEventType.LOGOUT,
            user=revoked_session.user if revoked_session else None,
            session_id=revoked_session.id if revoked_session else None,
            success=revoked_session is not None,
        )
        response = Response(status=status.HTTP_204_NO_CONTENT)
        if client_type == "web":
            clear_auth_cookies(response)
        return response


class CurrentAccountView(AuthenticatedAPIView):
    @extend_schema(responses=AccountSerializer)
    def get(self, request):
        return Response(AccountSerializer(request.user).data)


class SessionListView(AuthenticatedAPIView):
    @extend_schema(responses=AuthenticationSessionSerializer(many=True))
    def get(self, request):
        sessions = AuthenticationSession.objects.filter(
            user=request.user,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        serializer = AuthenticationSessionSerializer(
            sessions,
            many=True,
            context={"current_session_id": request.auth.get("sid")},
        )
        return Response(serializer.data)


class SessionRevokeView(AuthenticatedAPIView):
    @extend_schema(responses={204: None})
    def delete(self, request, session_id):
        session = AuthenticationSession.objects.filter(
            id=session_id,
            user=request.user,
            revoked_at__isnull=True,
        ).first()
        if session is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        session.revoked_at = timezone.now()
        session.revoke_reason = AuthenticationSession.RevokeReason.USER_REVOKED
        session.save(update_fields=("revoked_at", "revoke_reason"))
        record_authentication_event(
            request,
            AuthenticationEventType.SESSION_REVOKED,
            user=request.user,
            session_id=session.id,
        )
        response = Response(status=status.HTTP_204_NO_CONTENT)
        if str(session.id) == str(request.auth.get("sid")):
            clear_auth_cookies(response)
        return response


class RevokeAllSessionsView(AuthenticatedAPIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        revoke_user_sessions(
            request.user,
            AuthenticationSession.RevokeReason.LOGOUT_ALL,
        )
        record_authentication_event(
            request,
            AuthenticationEventType.ALL_SESSIONS_REVOKED,
            user=request.user,
            session_id=request.auth.get("sid"),
        )
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookies(response)
        return response


class PasswordChangeView(AuthenticatedAPIView):
    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=("password",))
        revoke_user_sessions(
            request.user,
            AuthenticationSession.RevokeReason.PASSWORD_CHANGED,
        )
        record_authentication_event(
            request,
            AuthenticationEventType.PASSWORD_CHANGED,
            user=request.user,
            session_id=request.auth.get("sid"),
        )
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_auth_cookies(response)
        return response


class PasswordResetRequestView(PublicAPIView):
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=EmailActionSerializer, responses={202: DetailSerializer})
    def post(self, request):
        serializer = EmailActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(
            email__iexact=serializer.validated_data["email"],
            is_active=True,
            is_verified=True,
        ).first()
        if user:
            queue_account_email(user, "password_reset")
        record_authentication_event(
            request,
            AuthenticationEventType.PASSWORD_RESET_REQUESTED,
            user=user,
            subject=serializer.validated_data["email"],
        )
        return Response(
            {"detail": "If the account exists, a password reset email has been sent."},
            status=status.HTTP_202_ACCEPTED,
        )


class PasswordResetConfirmView(PublicAPIView):
    throttle_classes = [AuthRateThrottle]

    @extend_schema(request=PasswordResetConfirmSerializer, responses={204: None})
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = user_from_token(
            serializer.validated_data["uid"],
            serializer.validated_data["token"],
        )
        if user is None or not user.is_active or not user.is_verified:
            return Response(
                {"detail": "The password reset link is invalid or expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            validate_password(serializer.validated_data["new_password"], user=user)
        except ValidationError as exc:
            return Response(
                {"new_password": list(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=("password",))
        revoke_user_sessions(
            user,
            AuthenticationSession.RevokeReason.PASSWORD_CHANGED,
        )
        record_authentication_event(
            request,
            AuthenticationEventType.PASSWORD_RESET_COMPLETED,
            user=user,
            subject=user.email,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
