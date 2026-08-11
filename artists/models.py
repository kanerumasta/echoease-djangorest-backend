
from django.db import models
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from cryptography.fernet import Fernet
from django.conf import settings
import uuid

from media_security.models import MediaScanStatus
from media_security.paths import (
    application_media_upload_to,
    artist_award_upload_to,
    portfolio_media_upload_to,
)
from media_security.storage import private_storage
from media_security.validators import (
    validate_identity_image,
    validate_portfolio_media,
    validate_public_image,
    validate_video,
)



User = get_user_model()

class IDType(models.Model):
    name = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.name

class Genre(models.Model):
    name = models.CharField(max_length=60, unique=True)

    def __str__(self):
        return self.name




class ArtistApplication(models.Model):
    class Status(models.TextChoices):
        UNDER_REVIEW = 'under_review', 'Under Review'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        WITHDRAWN = 'withdrawn', 'Withdrawn'

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    bio = models.TextField(null=True, blank=True)
    stage_name = models.CharField(max_length=255, null=True, blank=True)
    sample_video1 = models.FileField(upload_to=application_media_upload_to, storage=private_storage, validators=[validate_video], max_length=500, null=True, blank=True)
    sample_video2 = models.FileField(upload_to=application_media_upload_to, storage=private_storage, validators=[validate_video], max_length=500, null=True, blank=True)
    sample_video3 = models.FileField(upload_to=application_media_upload_to, storage=private_storage, validators=[validate_video], max_length=500, null=True, blank=True)
    genres = models.ManyToManyField(Genre, blank=True)
    fb_link = models.CharField(max_length=255, null=True, blank=True)
    instagram = models.CharField(max_length=255, null=True, blank=True)
    twitter = models.CharField(max_length=255, null=True, blank=True)

    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    status = models.CharField(
        max_length=50,
        choices=Status.choices,
        default=Status.UNDER_REVIEW,
    )
    user = models.ForeignKey(
        User,
        related_name='artist_applications',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        User,
        related_name='reviewed_artist_applications',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    rejection_reason = models.CharField(max_length=500, blank=True, default='')

    #new
    idol = models.CharField(max_length=255, null=True, blank=True)
    years_experience = models.IntegerField(null=True, blank=True)
    spotify =models.CharField(max_length=255, null=True, blank=True)
    youtube = models.CharField(max_length=255, null=True, blank=True)

    award_image1 = models.ImageField(upload_to=application_media_upload_to, storage=private_storage, validators=[validate_public_image], max_length=500, null=True, blank=True)
    award_image2 = models.ImageField(upload_to=application_media_upload_to, storage=private_storage, validators=[validate_public_image], max_length=500, null=True, blank=True)
    award_image3 = models.ImageField(upload_to=application_media_upload_to, storage=private_storage, validators=[validate_public_image], max_length=500, null=True, blank=True)

    id_type = models.ForeignKey(IDType, on_delete=models.SET_NULL, null=True, blank=True)
    front_id = models.ImageField(upload_to=application_media_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)
    back_id = models.ImageField(upload_to=application_media_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)
    media_scan_status = models.CharField(max_length=12, choices=MediaScanStatus.choices, default=MediaScanStatus.PENDING, db_index=True)
    media_scanned_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        if self.user:
            return f'Application {self.user}'
        return f'No user application {self.pk}'

    class Meta:
        ordering = ('-created', '-pk')
        constraints = [
            models.UniqueConstraint(
                fields=('user',),
                condition=models.Q(status='under_review'),
                name='unique_pending_artist_application_per_user',
            ),
        ]


class Artist(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        INACTIVE = 'inactive', 'Inactive'

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    bio = models.TextField(null=True, blank=True)
    slug = models.SlugField(max_length=255, blank=True, null=True, unique=True)
    genres = models.ManyToManyField(Genre, blank=True)
    stage_name = models.CharField(max_length=255, null=True, blank=True)


    # Socials
    fb_link = models.CharField(max_length=255, null=True, blank=True)
    instagram = models.CharField(max_length=255, null=True, blank=True)
    twitter = models.CharField(max_length=255, null=True, blank=True)



    status = models.CharField(
        max_length=10,
        default=Status.ACTIVE,
        choices=Status.choices,
        null=True,
        blank=True,
    )



    #Relationships
    user = models.OneToOneField(User,related_name="artist",on_delete=models.CASCADE, unique=True)
    followers = models.ManyToManyField(User, related_name="artists_followed", blank=True)


    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    #new fields
    spotify =models.CharField(max_length=255, null=True, blank=True)
    youtube = models.CharField(max_length=255, null=True, blank=True)
    idol = models.CharField(max_length=255, null=True, blank=True)
    years_experience = models.IntegerField(null=True, blank=True)
    award_image1 = models.ImageField(upload_to=artist_award_upload_to, validators=[validate_public_image], max_length=500, null=True, blank=True)
    award_image2 = models.ImageField(upload_to=artist_award_upload_to, validators=[validate_public_image], max_length=500, null=True, blank=True)
    award_image3 = models.ImageField(upload_to=artist_award_upload_to, validators=[validate_public_image], max_length=500, null=True, blank=True)

    connections= models.ManyToManyField('self', symmetrical=True, blank=True)

    def set_account_number(self, account_number):
        payout, _ = ArtistPayoutAccount.objects.get_or_create(user=self.user)
        payout.set_account_number(account_number)

    def get_account_number(self):
        payout = getattr(self.user, 'artist_payout_account', None)
        return payout.get_account_number() if payout else None

    @property
    def channel_code(self):
        payout = getattr(self.user, 'artist_payout_account', None)
        return payout.channel_code if payout else None

    @property
    def account_holder_name(self):
        payout = getattr(self.user, 'artist_payout_account', None)
        return payout.account_holder_name if payout else None



    def __str__(self):
        return f'{self.user.first_name} {self.user.last_name}'.title()


class ArtistPayoutAccount(models.Model):
    user = models.OneToOneField(
        User,
        related_name='artist_payout_account',
        on_delete=models.CASCADE,
    )
    channel_code = models.CharField(max_length=20)
    account_holder_name = models.CharField(max_length=255)
    encrypted_account_number = models.BinaryField(max_length=512)
    account_number_last_four = models.CharField(max_length=4)
    encryption_key_version = models.PositiveSmallIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    def set_account_number(self, account_number):
        if not account_number:
            raise ValidationError('Account number is required.')
        cipher = Fernet(settings.ENCRYPTION_KEY)
        self.encrypted_account_number = cipher.encrypt(account_number.encode())
        self.account_number_last_four = account_number[-4:]
        self.encryption_key_version = settings.DATA_ENCRYPTION_KEY_VERSION
        self.save()

    def get_account_number(self):
        if not self.encrypted_account_number:
            return None
        cipher = Fernet(settings.ENCRYPTION_KEY)
        return cipher.decrypt(bytes(self.encrypted_account_number)).decode()



class Portfolio(models.Model):
    artist = models.OneToOneField(Artist, on_delete=models.CASCADE, related_name="portfolio", null=True)

    def __str__(self):
        return f'Portfolio-{self.artist.user}' # type: ignore


class PortfolioItem(models.Model):
    class ModerationStatus(models.TextChoices):
        VISIBLE = "visible", "Visible"
        UNDER_REVIEW = "under_review", "Under review"
        REMOVED = "removed", "Removed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    GROUPS = [
        ('portfolio','Portfolio'),
        ('event','Event'),
    ]


    portfolio = models.ForeignKey(Portfolio, on_delete=models.CASCADE, related_name="items")
    title = models.CharField(max_length = 255)
    description = models.CharField(max_length = 255, null=True, blank=True)
    group = models.CharField(max_length=50,default="portfolio",choices=GROUPS,null=True, blank=True)
    reported = models.BooleanField(default=False)
    moderation_status = models.CharField(
        max_length=20,
        choices=ModerationStatus.choices,
        default=ModerationStatus.VISIBLE,
    )
    moderated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.title} {self.portfolio.artist}"


class PortfolioItemMedia(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    MEDIA_TYPES = [
        ('video', 'Video'),
        ('image', 'Image'),
    ]

    portfolio_item = models.ForeignKey(PortfolioItem, on_delete=models.CASCADE, related_name="medias")
    media_type = models.CharField(max_length=50, choices=MEDIA_TYPES)
    file = models.FileField(upload_to=portfolio_media_upload_to, storage=private_storage, validators=[validate_portfolio_media], max_length=500, null=False, blank=False)
    scan_status = models.CharField(max_length=12, choices=MediaScanStatus.choices, default=MediaScanStatus.PENDING, db_index=True)
    scanned_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.media_type.capitalize()} for {self.portfolio_item.title} - {self.portfolio_item.portfolio.artist}'

class Rate(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    artist = models.ForeignKey(Artist, on_delete=models.CASCADE, related_name='artist_rates', null=True, blank=True)
    artist_application = models.ForeignKey(ArtistApplication, on_delete=models.CASCADE, related_name='rates', null=True, blank=True)
    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f'{self.artist}-{self.name}-{self.amount}'

    class Meta:
        ordering = ('amount', 'pk')


class ConnectionRequest(models.Model):
    sender = models.ForeignKey(Artist,related_name='sent_requests', on_delete=models.CASCADE)
    receiver = models.ForeignKey(Artist,related_name='received_requests', on_delete=models.CASCADE)
    timestamp = models.DateTimeField(auto_now_add=True)

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected')
    ]
    status = models.CharField(max_length=20, default='pending', choices=STATUS_CHOICES)

    class Meta:
        unique_together = ('sender', 'receiver')

    def clean(self):
        if ConnectionRequest.objects.filter(sender = self.receiver , receiver = self.sender).exists():
            raise ValidationError("A connection request between these two artists already exists.")

    def save(self, *args, **kwargs):
        self.clean()
        super(ConnectionRequest,self).save(*args, **kwargs)

    def accept(self):
        self.sender.connections.add(self.receiver)
        self.status = 'accepted'
        self.save()

    def reject(self):
        self.status = 'rejected'
        self.save()


    def __str__(self):
        return f'{self.sender} to {self.receiver} - {self.status}'
