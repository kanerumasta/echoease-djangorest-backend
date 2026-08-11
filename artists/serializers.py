from django.db.models import Q
from rest_framework import serializers
from users.serializers import UserProfileSerializer
from .models import PortfolioItemMedia ,Portfolio, PortfolioItem, Portfolio, Artist, ArtistApplication, Genre, IDType, Rate, ConnectionRequest
from django.utils.dateformat import time_format
from datetime import datetime
from django.utils import timezone
from django.urls import reverse
from media_security.models import MediaScanStatus
from media_security.services import validate_and_scan
from media_security.validators import inspect_image, inspect_video


class SecurePortfolioFileField(serializers.FileField):
    def to_representation(self, value):
        instance = value.instance
        if instance.scan_status != MediaScanStatus.CLEAN:
            return None
        return reverse('artists_v2:portfolio-media-download', args=(instance.public_id,))


class PortfolioItemMediaSerializer(serializers.ModelSerializer):
    file = SecurePortfolioFileField()

    class Meta:
        model = PortfolioItemMedia
        fields = ('id', 'public_id', 'media_type', 'file', 'scan_status', 'created_at')
        read_only_fields = ('id', 'public_id', 'created_at')

    def validate(self, attrs):
        if attrs.get('file') and attrs.get('media_type'):
            inspector = inspect_image if attrs['media_type'] == 'image' else inspect_video
            validate_and_scan(attrs['file'], inspector)
        return attrs

    def create(self, validated_data):
        validated_data['scan_status'] = MediaScanStatus.CLEAN
        validated_data['scanned_at'] = timezone.now()
        return super().create(validated_data)

class PortfolioItemSerializer(serializers.ModelSerializer):
    medias = PortfolioItemMediaSerializer(many=True, read_only=True)
    class Meta:
        model = PortfolioItem
        fields = (
            'id',
            'public_id',
            'title',
            'description',
            'group',
            'medias',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'public_id', 'created_at', 'updated_at')



class PortfolioSerializer(serializers.ModelSerializer):
    items = serializers.SerializerMethodField()
    class Meta:
        model = Portfolio
        fields = ('id', 'items')
        read_only_fields = fields

    def get_items(self, obj):
        items = obj.items.exclude(
            moderation_status=PortfolioItem.ModerationStatus.REMOVED
        ).prefetch_related('medias')
        return PortfolioItemSerializer(items, many=True).data



class GenreSerializer(serializers.ModelSerializer):
    class Meta:
        model= Genre
        fields = '__all__'


class RateSerializer (serializers.ModelSerializer):
    class Meta:
        model =Rate
        fields = ["id","amount","name", "artist","description"]
        read_only_fields = ('id', 'artist')

class ArtistSerializer(serializers.ModelSerializer):
    user = UserProfileSerializer(read_only=True)
    is_available = serializers.SerializerMethodField()
    artist_rates = RateSerializer(read_only=True, many=True)
    genres = GenreSerializer(many=True)
    portfolio = serializers.PrimaryKeyRelatedField(read_only=True)
    is_new = serializers.SerializerMethodField()
    class Meta:
        model = Artist
        fields = '__all__'

    def get_is_new(self, obj):
        return obj.created_at >=  timezone.now() - timezone.timedelta(days=1)

    def get_is_available(self, obj):
        has_sched = obj.availabilities.exists() or obj.recurring_availabilities.exists()
        return has_sched

    def validate(self, attrs):
        for field_name in ('award_image1', 'award_image2', 'award_image3'):
            if attrs.get(field_name):
                validate_and_scan(attrs[field_name], inspect_image)
        return attrs


    def to_representation(self, instance):
        representation =  super().to_representation(instance)
        representation['rates'] = representation.pop('artist_rates')
        return representation


# class ArtistApplicationSerializer(serializers.ModelSerializer):

#     genres = serializers.PrimaryKeyRelatedField(
#         queryset=Genre.objects.all(),
#         many=True,
#     )
#     class Meta:
#         model = ArtistApplication
#         fields = '__all__'

#     def create(self, validated_data):

#         user = validated_data.pop('user')
#         genres = validated_data.pop('genres',[])
#         application = ArtistApplication.objects.create(user=user, **validated_data)
#         application.genres.set(genres)

#         return application


#  bio = models.TextField(null=True, blank=True)
#     slug = models.SlugField(max_length=255, blank=True, null=True)
#     genres = models.ManyToManyField(Genre, blank=True)
#     stage_name = models.CharField(max_length=255, null=True, blank=True)


#     # Socials
#     fb_link = models.CharField(max_length=255, null=True, blank=True)
#     instagram = models.CharField(max_length=255, null=True, blank=True)
#     twitter = models.CharField(max_length=255, null=True, blank=True)
#     status = models.CharField(max_length=10,default='active', choices=STATUS, null=True, blank=True)
#     #Relationships
#     user = models.OneToOneField(User,related_name="artist",on_delete=models.CASCADE, unique=True)
#     followers = models.ManyToManyField(User, related_name="artists_followed", blank=True)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#     #new fields
#     spotify =models.CharField(max_length=255, null=True, blank=True)
#     youtube = models.CharField(max_length=255, null=True, blank=True)
#     idol = models.CharField(max_length=255, null=True, blank=True)
#     years_experience = models.IntegerField(null=True, blank=True)
#     award_image1 = models.ImageField(upload_to="images/awards", null=True, blank=True)
#     award_image2 = models.ImageField(upload_to="images/awards", null=True, blank=True)
#     award_image3 = models.ImageField(upload_to="images/awards", null=True, blank=True)

#     connections= models.ManyToManyField('self', symmetrical=True, blank=True)

#     #BANK DETAIL
#     channel_code = models.CharField(max_length=20, null=True, blank=True)
#     account_holder_name = models.CharField(max_length=255, null=True, blank=True)
#     encrypted_account_number = models.BinaryField(max_length=255,null=True, blank=True)

class ArtistApplicationSerializer(serializers.ModelSerializer):
    genres = serializers.PrimaryKeyRelatedField(
        queryset=Genre.objects.all(),
        many=True,
    )

    class Meta:
        model = ArtistApplication
        fields = [
            'id', 'status', 'bio', 'stage_name', 'genres',
            'sample_video1', 'sample_video2', 'sample_video3',
            'fb_link', 'instagram', 'twitter', 'spotify', 'youtube',
            'idol', 'years_experience',
            'award_image1', 'award_image2', 'award_image3',
            'id_type', 'front_id', 'back_id', 'created', 'updated',
        ]
        read_only_fields = ('id', 'status', 'created', 'updated')
        extra_kwargs = {
            field: {'write_only': True}
            for field in (
                'sample_video1', 'sample_video2', 'sample_video3',
                'award_image1', 'award_image2', 'award_image3',
                'front_id', 'back_id',
            )
        }

    def validate(self, attrs):
        for field_name in ('award_image1', 'award_image2', 'award_image3', 'front_id', 'back_id'):
            if attrs.get(field_name):
                validate_and_scan(attrs[field_name], inspect_image)
        for field_name in ('sample_video1', 'sample_video2', 'sample_video3'):
            if attrs.get(field_name):
                validate_and_scan(attrs[field_name], inspect_video)
        return attrs

    def create(self, validated_data):
        validated_data['media_scan_status'] = MediaScanStatus.CLEAN
        validated_data['media_scanned_at'] = timezone.now()
        return super().create(validated_data)

class IDTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = IDType
        fields = '__all__'

class ConnectionRequestSerializer(serializers.ModelSerializer):
    sender = serializers.PrimaryKeyRelatedField(
        queryset=Artist.objects.all(),
        write_only=True
    )
    receiver = serializers.PrimaryKeyRelatedField(
        queryset=Artist.objects.all(),
        write_only=True
    )
    sender_details = ArtistSerializer(source='sender', read_only=True)
    receiver_details = ArtistSerializer(source='receiver', read_only=True)


    class Meta:
        model = ConnectionRequest
        fields = '__all__'


    def to_representation(self, instance):
        rep =  super().to_representation(instance)
        rep['sender'] = rep.pop('sender_details')
        rep['receiver'] = rep.pop('receiver_details')
        return rep

class ArtistConnectionsSerializer(serializers.ModelSerializer):
    connections = ArtistSerializer(many=True, read_only=True)
    class Meta:
        model = Artist
        fields =['connections']

class RecommendedArtistSerializer(serializers.ModelSerializer):
    user = UserProfileSerializer(read_only=True)
    genres = GenreSerializer(many=True)
    mutual = serializers.SerializerMethodField()
    class Meta:
        model = Artist
        fields = ['id','user','genres','mutual','slug']

    def get_mutual(self, obj):
        current_artist = self.context['current_artist']
        mutual_connections = current_artist.connections.filter(
            id__in = obj.connections.all()
        )
        return ArtistSerializer(mutual_connections, many=True).data
