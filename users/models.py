from django.db import models
from cloudinary.models import CloudinaryField
from django.contrib.auth.models import BaseUserManager, AbstractBaseUser, PermissionsMixin
from cryptography.fernet import Fernet
from django.conf import settings
import uuid

from media_security.paths import (
    business_image_upload_to,
    identity_document_upload_to,
    profile_image_upload_to,
)
from media_security.storage import private_storage
from media_security.validators import validate_identity_image, validate_public_image
from .validators import date_not_future

class UserAccountManager(BaseUserManager):
    def create_user(self, email, password=None, **kwargs):

        if not email:
            raise ValueError('Users must have an email address')

        email = self.normalize_email(email)
        email = email.lower()
        user = self.model(
            email=email,
            **kwargs
        )

        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **kwargs):

        user = self.create_user(
            email,
            password=password,
            **kwargs
        )

        user.is_staff = True
        user.is_superuser = True
        user.role = "admin"
        user.save(using=self._db)
        return user




class UserAccount(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        CLIENT = 'client', 'Client'
        ARTIST = 'artist', 'Artist'
        MODERATOR = 'moderator', 'Moderator'
        ADMIN = 'admin', 'Administrator'

    class Category(models.TextChoices):
        BAR_OWNER = 'bar_owner', 'Bar Owner'
        REGULAR = 'regular', 'Regular'
        EVENT_ORGANIZER = 'event_organizer', 'Event Organizer'

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    first_name = models.CharField(max_length=255)
    last_name = models.CharField(max_length=255, null=True, blank=True)
    email = models.EmailField(
        max_length=255,
        unique=True,
    )
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_chat_support = models.BooleanField(default=False)
    is_deactivated = models.BooleanField(default = False)
    is_suspended = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)
    business_boost_opted = models.BooleanField(default=False)


    # Roles
    role = models.CharField(choices=Role.choices, default=Role.CLIENT,
                            max_length=20, null=True, blank=True)
    joined = models.DateField(auto_now_add=True)
    modified = models.DateField(auto_now=True)
    category = models.CharField(max_length=50, choices=Category.choices, default=Category.REGULAR)
    is_roled = models.BooleanField(default=False)
    business_name = models.CharField(max_length=255, null=True, blank=True)
    business_image = models.ImageField(upload_to=business_image_upload_to, validators=[validate_public_image], max_length=500, null=True, blank=True)
    production_page = models.CharField(max_length=255, null=True, blank=True)

    doc_image1 = models.ImageField(upload_to=identity_document_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)
    doc_image2 = models.ImageField(upload_to=identity_document_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)
    doc_image3 = models.ImageField(upload_to=identity_document_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)
    doc_image4 = models.ImageField(upload_to=identity_document_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)
    doc_image5 = models.ImageField(upload_to=identity_document_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)

    warnings = models.PositiveIntegerField(default = 0)

    #for bar owners
    business_permit = models.ImageField(upload_to=identity_document_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)

    #for individual // all
    government_id = models.ImageField(upload_to=identity_document_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)
    government_id_back = models.ImageField(upload_to=identity_document_upload_to, storage=private_storage, validators=[validate_identity_image], max_length=500, null=True, blank=True)
    government_id_type = models.CharField(max_length=255, null=True, blank=True)

    reputation_score = models.IntegerField(default = 100)


    @property
    def is_artist(self):
        return self.role == 'artist'

    @property
    def is_client(self):
        return self.role == self.Role.CLIENT

    @property
    def is_moderator(self):
        return self.is_superuser or (
            self.is_staff and self.role in {self.Role.MODERATOR, self.Role.ADMIN}
        )

    @property
    def full_name(self):
        return ' '.join(part for part in (self.first_name, self.last_name) if part).strip()

    def decrease_reputation(self, points=5):
        """Compatibility wrapper that still creates an immutable audit event."""
        from dispute.models import ReputationEvent
        from dispute.services import adjust_reputation

        event = adjust_reputation(
            user=self,
            delta=-int(points),
            source=ReputationEvent.Source.MODERATION,
            reason="Legacy reputation decrease",
            idempotency_key=f"legacy-reputation-{uuid.uuid4().hex}",
        )
        self.reputation_score = event.resulting_score

    def increase_reputation(self, points=1):
        """Compatibility wrapper that still creates an immutable audit event."""
        from dispute.models import ReputationEvent
        from dispute.services import adjust_reputation

        event = adjust_reputation(
            user=self,
            delta=int(points),
            source=ReputationEvent.Source.MODERATION,
            reason="Legacy reputation increase",
            idempotency_key=f"legacy-reputation-{uuid.uuid4().hex}",
        )
        self.reputation_score = event.resulting_score

    def suspend(self):
        """Set the user's account as suspended."""
        self.is_suspended = True
        self.save()

    objects = UserAccountManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    def __str__(self):
        return f'{self.first_name} {self.last_name}'.title()

    class Meta:
        ordering = ['first_name','last_name']


class Profile(models.Model):
    class Visibility(models.TextChoices):
        PUBLIC = 'public', 'Public'
        PRIVATE = 'private', 'Private'

    profile_image = models.ImageField(upload_to=profile_image_upload_to, validators=[validate_public_image], max_length=500, null=True, blank=True)
    dob = models.DateField(blank=True, null=True, validators=[date_not_future])
    gender = models.CharField(max_length=20, null=True, blank=True)
    # Contacts
    phone = models.CharField(max_length=20, blank=True, null=True)
    # Address
    country = models.CharField(max_length=255, default="philippines", null=True, blank=True)
    province = models.CharField(max_length=255, null=True, blank=True)
    municipality = models.CharField(max_length=255, null=True, blank=True)
    brgy = models.CharField(max_length=60, null=True, blank=True)
    street = models.CharField(max_length=255, null=True, blank=True)
    zipcode = models.CharField(max_length=10, null=True, blank=True)
    is_complete = models.BooleanField(default=False)

    # Socials
    fb_page = models.CharField(max_length=255, null=True, blank=True)
    # Relationships
    user = models.OneToOneField(
        UserAccount, related_name='profile', on_delete=models.CASCADE, null=True, blank=True)
    #new fields
    nationality = models.CharField(max_length=50, default="filipino")
    language = models.CharField(max_length=255, null=True, blank=True)
    bio = models.CharField(max_length=500, blank=True, default='')
    visibility = models.CharField(
        max_length=20,
        choices=Visibility.choices,
        default=Visibility.PUBLIC,
    )
    show_location = models.BooleanField(default=False)
    show_social_links = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)





    def __str__(self):
        return f'P-{self.user}' if self.user_id else f'P-{self.pk}'

    def calculate_completion(self):
        required_values = (
            self.user.first_name if self.user_id else None,
            self.user.last_name if self.user_id else None,
            self.dob,
            self.phone,
            self.country,
            self.province,
            self.municipality,
        )
        return all(bool(value) for value in required_values)

    def refresh_completion(self, *, save=True):
        complete = self.calculate_completion()
        changed = self.is_complete != complete
        self.is_complete = complete
        if save and changed:
            self.save(update_fields=('is_complete', 'updated_at'))
        return complete

    class Meta:
        ordering = ['user']


class BusinessBoost(models.Model):
    user = models.OneToOneField(UserAccount, on_delete=models.CASCADE, related_name='business_boost')

    page_name = models.CharField(max_length=255)
    page_id = models.CharField(max_length=255, null=True, blank=True)  # Store Facebook Page ID
    access_token = models.TextField()  # Store access token securely

    is_active = models.BooleanField(default=False)  # To track if Business Boost is enabled
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def set_access_token(self, token):
        # Encrypt the token before saving
        fernet = Fernet(settings.ENCRYPTION_KEY)
        self.access_token = fernet.encrypt(token.encode()).decode()

    def get_access_token(self):
        # Decrypt the token when retrieving
        fernet = Fernet(settings.ENCRYPTION_KEY)
        return fernet.decrypt(self.access_token.encode()).decode()
