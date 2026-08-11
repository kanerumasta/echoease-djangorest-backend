
import logging

from django.conf import settings
import requests
from users.models import BusinessBoost
from djoser.social.views import ProviderAuthView
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView
)
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .serializers import  ProfileSerializer, UserAccountSerializer, ChangeNameSerializer
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from .models import UserAccount, Profile
from django.shortcuts import get_object_or_404
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
import pytz
from rest_framework.authentication import authenticate
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.tokens import RefreshToken, TokenError
from logs.models import UserLogs
from .throttles import AuthRateThrottle


logger = logging.getLogger(__name__)


def set_auth_cookie(response, name, value, max_age):
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=settings.AUTH_COOKIE_HTTP_ONLY,
        secure=settings.AUTH_COOKIE_SECURE,
        path=settings.AUTH_COOKIE_PATH,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )




class CustomProviderAuthView(ProviderAuthView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)

        if response.status_code == 201:
            access_token = response.data.get('access') # type: ignore
            refresh_token = response.data.get('refresh') # type: ignore

            response.set_cookie(
                'access', access_token,
                max_age =settings.AUTH_COOKIE_ACCESS_MAX_AGE,
                httponly=settings.AUTH_COOKIE_HTTP_ONLY,
                secure=settings.AUTH_COOKIE_SECURE,
                path=settings.AUTH_COOKIE_PATH,
                samesite=settings.AUTH_COOKIE_SAMESITE

                )

            response.set_cookie(
                'refresh', refresh_token,
                max_age =settings.AUTH_COOKIE_REFRESH_MAX_AGE,
                httponly=settings.AUTH_COOKIE_HTTP_ONLY,
                secure=settings.AUTH_COOKIE_SECURE,
                path=settings.AUTH_COOKIE_PATH,
                samesite=settings.AUTH_COOKIE_SAMESITE

                )

        return response
class CustomTokenObtainPairView(TokenObtainPairView):
    throttle_classes = [AuthRateThrottle]

    def post(self, request, *args, **kwargs):
        email = request.data.get('email')
        password = request.data.get('password')
        user = authenticate(email=email, password=password)

        if user and user.is_suspended:
            return Response(
                {'detail': 'Unable to log in with the provided credentials.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            access_token = response.data.get('access') # type: ignore
            refresh_token = response.data.get('refresh') # type: ignore

            set_auth_cookie(response, 'access', access_token, settings.AUTH_COOKIE_ACCESS_MAX_AGE)
            set_auth_cookie(response, 'refresh', refresh_token, settings.AUTH_COOKIE_REFRESH_MAX_AGE)
    #             action = models.CharField(max_length=60)
    # ip_address = models.GenericIPAddressField(null=True, blank=True)
    # timestamp = models.DateTimeField(auto_now_add=True)
    # message = models.TextField(null=True, blank=True)

        ip = request.META.get('REMOTE_ADDR')


        #log user
        try:
            UserLogs.objects.create(
                user = user,
                action='LOGIN',
                ip_address = ip,
                message = "User Logged in"
            )
        except Exception:
            logger.exception("Legacy login audit event could not be recorded")



        return response
class CustomTokenRefreshView(TokenRefreshView):
    throttle_classes = [AuthRateThrottle]

    def post(self, request, *args,**kwargs ):
        refresh_token = request.COOKIES.get('refresh')

        if refresh_token:
            request.data['refresh'] = refresh_token # type: ignore
        response = super().post(request,*args, **kwargs)
        if response.status_code == 200:
            access_token = response.data.get('access') # type: ignore
            rotated_refresh_token = response.data.get('refresh') # type: ignore
            set_auth_cookie(response, 'access', access_token, settings.AUTH_COOKIE_ACCESS_MAX_AGE)
            if rotated_refresh_token:
                set_auth_cookie(
                    response,
                    'refresh',
                    rotated_refresh_token,
                    settings.AUTH_COOKIE_REFRESH_MAX_AGE,
                )
        return response
class CustomTokenVerifyView(TokenVerifyView):
    def post(self, request, *args, **kwargs):
        access_token = request.COOKIES.get('access')

        if access_token:
            request.data['token'] = access_token # type: ignore

        return super().post(request, *args, **kwargs)
class LogoutView(APIView):
    def post(self, request):
        response = Response(status=status.HTTP_204_NO_CONTENT)
        refresh_token = request.COOKIES.get('refresh')
        if refresh_token:
            try:
                RefreshToken(refresh_token).blacklist()
            except TokenError:
                pass
        response.delete_cookie(
            'access',
            path=settings.AUTH_COOKIE_PATH,
            samesite=settings.AUTH_COOKIE_SAMESITE,
        )
        response.delete_cookie(
            'refresh',
            path=settings.AUTH_COOKIE_PATH,
            samesite=settings.AUTH_COOKIE_SAMESITE,
        )

        # Log the user activity
        user = request.user  # Assuming the user is authenticated and part of the request
        ip_address = request.META.get('REMOTE_ADDR')  # Capture the user's IP address
        log_message = "User logged out"

        # Create a new log entry

        log = UserLogs.objects.create(
            user=user,
            action='LOGOUT',
            ip_address=ip_address,
            message=log_message
        )





        return response

class ProfileView(APIView):
    def get(self,request, pk = None):
        if pk:
            user = get_object_or_404(UserAccount, pk = pk)
            profile = get_object_or_404(Profile,user = user)
            serializer = ProfileSerializer(profile, context={'request': request})
            return Response(serializer.data, status=status.HTTP_200_OK)
        profile = get_object_or_404(Profile,user = request.user)
        serializer = ProfileSerializer(profile, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)



    def put(self, request):
        try:
            profile = get_object_or_404(Profile, user = request.user)
            serializer = ProfileSerializer(
                profile,
                data=request.data,
                partial=True,
                context={'request': request},
            )
            if serializer.is_valid():
                serializer.save()
                profile.is_complete = True
                profile.save()
                return Response(status = status.HTTP_204_NO_CONTENT)
            print(serializer.errors)
            return Response(serializer.errors,status = status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            print(e)
            return Response(status = status.HTTP_500_INTERNAL_SERVER_ERROR)

    def patch(self, request):
        print(request.data)
        try:
            user = request.user
            profile = get_object_or_404(Profile, user = user)
            data = request.data
            serializer = ProfileSerializer(
                profile,
                data=data,
                partial=True,
                context={'request': request},
            )
            if serializer.is_valid():
                serializer.save()
                return Response(status = status.HTTP_200_OK)
            print(serializer.errors)
            return Response(serializer.errors, status = status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'message':'error occured'}, status = status.HTTP_500_INTERNAL_SERVER_ERROR)

class UserView(APIView):
    def get(self, request, id = None):
        if id:
            user = get_object_or_404(UserAccount, id=id)
            if user.is_staff or user.is_superuser or not user.is_active:
                return Response(status=status.HTTP_404_NOT_FOUND)
            serializer = UserAccountSerializer(user, context={'request':request})
            return Response(serializer.data, status=status.HTTP_200_OK)

        try:
            user = UserAccount.objects.get(pk = request.user.id)
            print('User',user)
            serializer = UserAccountSerializer(user,context={'request':request})
            return Response(serializer.data, status = status.HTTP_200_OK)
        except Exception as e:
            print(e)
            return Response({'message':'unexpected error'}, status = status.HTTP_400_BAD_REQUEST)


    #picking role before booking | organizer | regular | bar owner
    def patch(self, request):
        serializer = UserAccountSerializer(request.user,data = request.data, partial = True, context={'request':request})
        if serializer.is_valid():
            serializer.save()
            request.user.is_roled = True
            request.user.save()
            return Response(status=status.HTTP_204_NO_CONTENT)
        print(serializer.errors)

        return Response(status=status.HTTP_400_BAD_REQUEST)


class UpdateUserView(APIView):
    def patch(self, request):
        user = request.user
        serializer = ChangeNameSerializer(user,data = request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        print(serializer.errors)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)



class PasswordResetView(APIView):
    def post(self, request):
        try:
            old_password = request.data.get('old_password')
            new_password = request.data.get('new_password')

            user = request.user

            if new_password and old_password:

                if not user.check_password(old_password):
                    return Response({'message':'password is incorrect'}, status=status.HTTP_400_BAD_REQUEST)

                try:
                    validate_password(new_password, user=user)
                except ValidationError as exc:
                    return Response(
                        {'new_password': list(exc.messages)},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                user.set_password(new_password)
                user.save()
                return Response(status=status.HTTP_204_NO_CONTENT)
            else:
                print('old and new password')
                return Response({'message':'old password and new password is required'}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            print(e)
            return Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class DeactivateAccountView(APIView):
    def post(self, request):
        user = request.user
        user.is_deactivated = True
        user.save()
        return Response(status=status.HTTP_204_NO_CONTENT)

class ActivateAccountView(APIView):
    def post(self, request):
        user = request.user
        user.is_deactivated = False
        user.save()
        return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET'])
def is_artist(request):
    user = request.user
    if user.is_artist:
        return Response(status=status.HTTP_200_OK)
    return Response(status = status.HTTP_400_BAD_REQUEST)

@api_view(['POST'])
def initiate_boost_auth(request):
    redirect_uri = request.data.get('redirect_uri')
    if not redirect_uri:
        return Response({'error':'redirect_uri is required'},status = status.HTTP_400_BAD_REQUEST)

    url = f'https://www.facebook.com/v13.0/dialog/oauth?client_id={settings.FACEBOOK_CLIENT_ID}&redirect_uri={redirect_uri}&scope=pages_manage_posts,publish_pages,pages_show_list,pages_read_engagement'

    return Response({'url':url}, status = status.HTTP_200_OK)


@api_view(['POST'])
def authorize_business_boost(request):
    user = request.user
    code = request.data.get('code')
    redirect_uri = request.data.get('redirect_uri')

    if not code or not redirect_uri:
        return Response({'error':'code and redirect_uri are required'},status = status.HTTP_400_BAD_REQUEST)

    #exchange code with app access token
    exchange_url = f"https://graph.facebook.com/v13.0/oauth/access_token?client_id={settings.FACEBOOK_CLIENT_ID}&redirect_uri={redirect_uri}&client_secret={settings.FACEBOOK_CLIENT_SECRET}&code={code}"

    response = requests.get(exchange_url)
    response_data = response.json()
    access_token = response_data.get('access_token')
    if not access_token:
        return Response({'error':'Failed to exchange code for access token'},status = status.HTTP_400_BAD_REQUEST)

    #fetch facebook page details (page_id, page_name, etc. weewww)
    page_url = f"https://graph.facebook.com/v13.0/me/accounts?access_token={access_token}"
    page_response = requests.get(page_url)
    page_data = page_response.json()
    if not page_data or 'data' not in page_data:
        return Response({'error':'Failed to fetch page details'},status = status.HTTP_400_BAD_REQUEST)
    #extract page details from returned data
    page_id = page_data['data'][0]['id']
    page_name = page_data['data'][0]['name']
    page_access_token = page_data['data'][0]['access_token']

    try:
        #create business boost record if it doesn't exist
        business_boost, created = BusinessBoost.objects.get_or_create(
            user = user,
            defaults={
                'page_id': page_id,
                'page_name': page_name,
                'is_active': True,
            }
        )
        if not created:
            business_boost.page_id = page_id
            business_boost.page_name = page_name
            business_boost.is_active = True
        business_boost.set_access_token(page_access_token)
        user.business_boost_opted = True
        business_boost.save()
        user.save()
        return Response({'message':'Success'}, status = status.HTTP_200_OK)
    except Exception as e:
        return Response({'error':'Failed to create business boost record'},status = status.HTTP_500_INTERNAL_SERVER_ERROR)
