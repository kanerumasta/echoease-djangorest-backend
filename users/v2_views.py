from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from identity.authentication import SessionJWTAuthentication

from .models import Profile, UserAccount
from .policies import is_publicly_visible
from .v2_serializers import (
    AccountUpdateSerializer,
    PrivateAccountSerializer,
    PrivateProfileSerializer,
    PublicAccountSerializer,
)


class AuthenticatedUserAPIView(APIView):
    authentication_classes = [SessionJWTAuthentication]
    permission_classes = [IsAuthenticated]


class CurrentUserView(AuthenticatedUserAPIView):
    @extend_schema(responses=PrivateAccountSerializer)
    def get(self, request):
        return Response(PrivateAccountSerializer(request.user).data)

    @extend_schema(
        request=AccountUpdateSerializer,
        responses=PrivateAccountSerializer,
    )
    def patch(self, request):
        serializer = AccountUpdateSerializer(
            request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        profile, _ = Profile.objects.get_or_create(user=user)
        profile.refresh_completion()
        return Response(PrivateAccountSerializer(user).data)


class CurrentProfileView(AuthenticatedUserAPIView):
    def get_profile(self, user):
        profile, _ = Profile.objects.get_or_create(user=user)
        return profile

    @extend_schema(responses=PrivateProfileSerializer)
    def get(self, request):
        return Response(PrivateProfileSerializer(self.get_profile(request.user)).data)

    @extend_schema(
        request=PrivateProfileSerializer,
        responses=PrivateProfileSerializer,
    )
    def patch(self, request):
        serializer = PrivateProfileSerializer(
            self.get_profile(request.user),
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        profile = serializer.save()
        return Response(PrivateProfileSerializer(profile).data)


class PublicUserDetailView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: PublicAccountSerializer, 404: None})
    def get(self, request, public_id):
        user = UserAccount.objects.select_related("profile").filter(
            public_id=public_id
        ).first()
        if user is None or not is_publicly_visible(user):
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(PublicAccountSerializer(user).data)
