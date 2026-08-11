from rest_framework.serializers import ModelSerializer, SerializerMethodField, DateField
from .models import Profile, UserAccount
from datetime import datetime
from artists.models import ArtistApplication
from media_security.services import validate_and_scan
from media_security.validators import inspect_image


ACCOUNT_IMAGE_FIELDS = (
    'business_image', 'business_permit', 'doc_image1', 'doc_image2', 'doc_image3',
    'doc_image4', 'doc_image5', 'government_id', 'government_id_back',
)


def _scan_images(attrs, field_names):
    for field_name in field_names:
        if attrs.get(field_name):
            validate_and_scan(attrs[field_name], inspect_image)
    return attrs


def _request_user(serializer):
    request = serializer.context.get('request')
    user = getattr(request, 'user', None)
    return user if getattr(user, 'is_authenticated', False) else None


def _is_profile_owner(serializer, profile):
    user = _request_user(serializer)
    return bool(user and profile.user_id == user.id)


def _is_account_owner(serializer, account):
    user = _request_user(serializer)
    return bool(user and account.id == user.id)


class ProfileSerializer(ModelSerializer):
    dob = DateField(input_formats=["%Y-%m-%d"])
    class Meta:
        model = Profile
        fields = '__all__'

    def validate(self, attrs):
        return _scan_images(attrs, ('profile_image',))

    def to_representation(self, instance):
        representation =  super().to_representation(instance)
        if _is_profile_owner(self, instance):
            representation['complete_address'] = ', '.join(
                value for value in (
                    instance.street,
                    instance.brgy,
                    instance.municipality,
                    instance.province,
                    instance.country,
                ) if value
            )
            if instance.dob:
                representation['formatted_dob'] = instance.dob.strftime('%B, %d, %Y')
            return representation

        public_fields = {'id', 'profile_image', 'bio', 'language'}
        if instance.show_location:
            public_fields.update({'country', 'province', 'municipality'})
        if instance.show_social_links:
            public_fields.add('fb_page')
        return {
            field: value
            for field, value in representation.items()
            if field in public_fields
        }

class UserAccountSerializer (ModelSerializer):
    profile = ProfileSerializer()
    has_echoee_application = SerializerMethodField()
    class Meta:
        model = UserAccount
        fields =  ['id', 'is_deactivated','email','first_name','last_name', 'is_verified', 'is_staff', 'is_active', 'role', 'profile','category','is_roled',
                   'business_permit','doc_image1','doc_image2','doc_image3','doc_image4', 'doc_image5','government_id',
                   'government_id_type','production_page','business_name','business_boost_opted','business_image','has_echoee_application','reputation_score'
                   ]
        read_only_fields = [
            'id',
            'email',
            'first_name',
            'last_name',
            'is_deactivated',
            'is_verified',
            'is_staff',
            'is_active',
            'role',
            'is_roled',
            'business_boost_opted',
            'has_echoee_application',
            'reputation_score',
        ]
        extra_kwargs = {
            field: {'write_only': True}
            for field in (
                'business_permit', 'doc_image1', 'doc_image2', 'doc_image3',
                'doc_image4', 'doc_image5', 'government_id',
            )
        }

    def get_has_echoee_application(self, obj):
        request = self.context.get('request', None)
        if request is None:
            return False

        user = request.user
        has_echoee_application = ArtistApplication.objects.filter(user=user).exists()
        return has_echoee_application

    def validate(self, attrs):
        return _scan_images(attrs, ACCOUNT_IMAGE_FIELDS)

    def to_representation(self, instance):
        representation =  super().to_representation(instance)
        representation['fullname'] = f'{instance.first_name} {instance.last_name}'
        if _is_account_owner(self, instance):
            return representation
        public_fields = {
            'id',
            'first_name',
            'last_name',
            'fullname',
            'role',
            'profile',
            'production_page',
            'business_name',
            'business_image',
            'reputation_score',
        }
        return {
            field: value
            for field, value in representation.items()
            if field in public_fields
        }


class UserProfileSerializer(ModelSerializer):
    profile = ProfileSerializer()
    class Meta:
        model = UserAccount
        fields =  ['id', 'email','first_name','last_name', 'is_verified', 'is_staff', 'is_active', 'role', 'profile',
                   'business_permit','doc_image1','doc_image2','doc_image3','doc_image4', 'doc_image5','government_id',
                   'government_id_type','production_page','business_name','business_image','reputation_score'
                   ]
        extra_kwargs = {
            field: {'write_only': True}
            for field in (
                'business_permit', 'doc_image1', 'doc_image2', 'doc_image3',
                'doc_image4', 'doc_image5', 'government_id',
            )
        }

    def validate(self, attrs):
        return _scan_images(attrs, ACCOUNT_IMAGE_FIELDS)

    def to_representation(self, instance):
        representation =  super().to_representation(instance)
        representation['fullname'] = f'{instance.first_name} {instance.last_name}'
        if _is_account_owner(self, instance):
            return representation
        public_fields = {
            'id',
            'first_name',
            'last_name',
            'fullname',
            'role',
            'profile',
            'production_page',
            'business_name',
            'business_image',
            'reputation_score',
        }
        return {
            field: value
            for field, value in representation.items()
            if field in public_fields
        }

class ChangeNameSerializer(ModelSerializer):
    class Meta:
        model = UserAccount
        fields = ['first_name','last_name']
