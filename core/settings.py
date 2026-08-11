
from pathlib import Path
from os import getenv, path
import json
import dotenv
from django.core.management.utils import get_random_secret_key
from datetime import timedelta


#Cloudinary imports
# import cloudinary
# import cloudinary.api
# import cloudinary.uploader

APPEND_SLASH = True

BASE_DIR = Path(__file__).resolve().parent.parent
LOGIN_URL = '/admin/login/'

dotenv_file = BASE_DIR / '.env.local'

TIME_ZONE = 'Asia/Manila'
USE_TZ = True

if path.isfile(dotenv_file):
    dotenv.load_dotenv(dotenv_file)


def env_bool(name, default=False):
    return getenv(name, str(default)).strip().lower() in {'1', 'true', 'yes', 'on'}


def env_list(name, default=''):
    return [value.strip() for value in getenv(name, default).split(',') if value.strip()]


def env_json_object(name, default='{}'):
    try:
        value = json.loads(getenv(name, default))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'{name} must contain valid JSON') from exc
    if not isinstance(value, dict):
        raise RuntimeError(f'{name} must contain a JSON object')
    return value


SECRET_KEY = getenv('DJANGO_SECRET_KEY', get_random_secret_key())

DEBUG = env_bool('DEBUG', False)
IS_PRODUCTION = env_bool('DJANGO_PRODUCTION', False)

if IS_PRODUCTION and not getenv('DJANGO_SECRET_KEY'):
    raise RuntimeError('DJANGO_SECRET_KEY must be configured in production')

# ALLOWED_HOSTS = getenv('DJANGO_ALLOWED_HOSTS','127.0.0.1,8e6d-143-44-165-29.ngrok-free.app,192.168.1.242').split(',')

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', '127.0.0.1,localhost')

if IS_PRODUCTION and not ALLOWED_HOSTS:
    raise RuntimeError('DJANGO_ALLOWED_HOSTS must be configured in production')


# Application definition
INSTALLED_APPS = [
    'daphne',
    'jazzmin',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django_celery_beat',

    # 'cloudinary',
    'corsheaders',
    'rest_framework',
    'drf_spectacular',
    'rest_framework_simplejwt.token_blacklist',
    'djoser',
    'social_django',
    'identity',
    'users',
    'artists',
    'chat',
    'booking',
    'payment',
    'dispute',
    'notification',
    'schedule',
    'transaction',
    'review',
    'logs',
    'custom_admin',
    'media_security.apps.MediaSecurityConfig',
    #  'background_task',



]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'media_security.middleware.MediaRequestSizeMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'custom_admin.middleware.BackofficeSecurityMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'
ASGI_APPLICATION = 'core.asgi.application'


#edit
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql_psycopg2',
        'NAME': getenv('DATABASE_NAME', 'echoease_db'),
        'USER': getenv('DATABASE_USER', 'postgres'),
        'PASSWORD': getenv('DATABASE_PASSWORD', ''),
        'HOST': getenv('HOST', '127.0.0.1'),
        'PORT': getenv('PORT', '5432'),
        'CONN_MAX_AGE': 60 if IS_PRODUCTION else 0,
        'CONN_HEALTH_CHECKS': IS_PRODUCTION,
    }
}



LANGUAGE_CODE = 'en-us'



USE_I18N = True

USE_TZ = True




STATIC_URL = '/static/'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
PRIVATE_MEDIA_ROOT = Path(getenv('PRIVATE_MEDIA_ROOT', 'private_media'))
if not PRIVATE_MEDIA_ROOT.is_absolute():
    PRIVATE_MEDIA_ROOT = BASE_DIR / PRIVATE_MEDIA_ROOT
PUBLIC_MEDIA_STORAGE_BACKEND = getenv(
    'PUBLIC_MEDIA_STORAGE_BACKEND',
    'django.core.files.storage.FileSystemStorage',
)
PRIVATE_MEDIA_STORAGE_BACKEND = getenv(
    'PRIVATE_MEDIA_STORAGE_BACKEND',
    'media_security.storage.PrivateFileSystemStorage',
)
PUBLIC_MEDIA_STORAGE_OPTIONS = env_json_object('PUBLIC_MEDIA_STORAGE_OPTIONS')
PRIVATE_MEDIA_STORAGE_OPTIONS = env_json_object('PRIVATE_MEDIA_STORAGE_OPTIONS')

if PUBLIC_MEDIA_STORAGE_BACKEND == 'django.core.files.storage.FileSystemStorage':
    PUBLIC_MEDIA_STORAGE_OPTIONS = {
        'location': MEDIA_ROOT,
        'base_url': MEDIA_URL,
        **PUBLIC_MEDIA_STORAGE_OPTIONS,
    }

STORAGES = {
    'default': {
        'BACKEND': PUBLIC_MEDIA_STORAGE_BACKEND,
        **({'OPTIONS': PUBLIC_MEDIA_STORAGE_OPTIONS} if PUBLIC_MEDIA_STORAGE_OPTIONS else {}),
    },
    'private': {
        'BACKEND': PRIVATE_MEDIA_STORAGE_BACKEND,
        **({'OPTIONS': PRIVATE_MEDIA_STORAGE_OPTIONS} if PRIVATE_MEDIA_STORAGE_OPTIONS else {}),
    },
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}

MEDIA_MAX_IMAGE_BYTES = int(getenv('MEDIA_MAX_IMAGE_BYTES', str(10 * 1024 * 1024)))
MEDIA_MAX_IDENTITY_IMAGE_BYTES = int(
    getenv('MEDIA_MAX_IDENTITY_IMAGE_BYTES', str(10 * 1024 * 1024))
)
MEDIA_MAX_DOCUMENT_BYTES = int(
    getenv('MEDIA_MAX_DOCUMENT_BYTES', str(10 * 1024 * 1024))
)
MEDIA_MAX_EVIDENCE_BYTES = int(
    getenv('MEDIA_MAX_EVIDENCE_BYTES', str(10 * 1024 * 1024))
)
MEDIA_MAX_VIDEO_BYTES = int(getenv('MEDIA_MAX_VIDEO_BYTES', str(100 * 1024 * 1024)))
MEDIA_MAX_IMAGE_PIXELS = int(getenv('MEDIA_MAX_IMAGE_PIXELS', '40000000'))
MEDIA_MAX_REQUEST_BYTES = int(
    getenv('MEDIA_MAX_REQUEST_BYTES', str(MEDIA_MAX_VIDEO_BYTES + 1024 * 1024))
)
MEDIA_MALWARE_SCANNER = getenv(
    'MEDIA_MALWARE_SCANNER',
    'media_security.scanners.allow_validated_upload',
)

if any(
    value < 1
    for value in (
        MEDIA_MAX_IMAGE_BYTES,
        MEDIA_MAX_IDENTITY_IMAGE_BYTES,
        MEDIA_MAX_DOCUMENT_BYTES,
        MEDIA_MAX_EVIDENCE_BYTES,
        MEDIA_MAX_VIDEO_BYTES,
        MEDIA_MAX_IMAGE_PIXELS,
        MEDIA_MAX_REQUEST_BYTES,
    )
):
    raise RuntimeError('Media upload limits must be positive integers')
if MEDIA_MAX_REQUEST_BYTES <= MEDIA_MAX_VIDEO_BYTES:
    raise RuntimeError('MEDIA_MAX_REQUEST_BYTES must be larger than MEDIA_MAX_VIDEO_BYTES')
if IS_PRODUCTION and MEDIA_MALWARE_SCANNER == 'media_security.scanners.allow_validated_upload':
    raise RuntimeError('MEDIA_MALWARE_SCANNER must use a real malware scanner in production')
if (
    IS_PRODUCTION
    and PUBLIC_MEDIA_STORAGE_BACKEND == PRIVATE_MEDIA_STORAGE_BACKEND
    and PUBLIC_MEDIA_STORAGE_OPTIONS == PRIVATE_MEDIA_STORAGE_OPTIONS
):
    raise RuntimeError('Public and private media storage must use separate configurations')

STATICFILES_DIRS = [
    BASE_DIR / "static",  # Add this if your static folder is at the project level
]

STATIC_ROOT = BASE_DIR / "staticfiles"

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=int(getenv('JWT_ACCESS_MINUTES', '15'))),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=int(getenv('JWT_REFRESH_DAYS', '7'))),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,

}

AUTHENTICATION_BACKENDS=[
    'social_core.backends.google.GoogleOAuth2',
    'social_core.backends.facebook.FacebookOAuth2',
    'django.contrib.auth.backends.ModelBackend',
]

REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'users.authentication.CustomJWTAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated'
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': getenv('API_ANON_RATE', '100/hour'),
        'user': getenv('API_USER_RATE', '1000/hour'),
        'auth': getenv('API_AUTH_RATE', '10/minute'),
        'messaging_send': getenv('API_MESSAGING_SEND_RATE', '60/minute'),
        'websocket_ticket': getenv('API_WEBSOCKET_TICKET_RATE', '20/minute'),
    },

}

API_DOCS_ENABLED = env_bool('API_DOCS_ENABLED', not IS_PRODUCTION)
SPECTACULAR_SETTINGS = {
    'TITLE': 'EchoEase API',
    'DESCRIPTION': 'Versioned backend API contract for EchoEase clients.',
    'VERSION': '2.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SERVE_URLCONF': 'core.schema_urls',
    'SCHEMA_PATH_PREFIX': r'/api/v2',
    'ENUM_NAME_OVERRIDES': {
        'ArtistApplicationStatusEnum': 'artists.models.ArtistApplication.Status',
        'BookingStatusEnum': 'booking.models.Booking.Status',
        'PaymentStatusEnum': 'payment.models.Payment.Status',
        'RefundStatusEnum': 'payment.models.Refund.Status',
        'PaymentTypeEnum': 'payment.models.Payment.Type',
        'InvoicePaymentTypeEnum': 'payment.v2_serializers.INVOICE_PAYMENT_TYPE_CHOICES',
        'DisputePartyEnum': 'dispute.models.Dispute.Party',
        'DisputeStatusEnum': 'dispute.models.Dispute.Status',
        'DisputeReasonEnum': 'dispute.models.Dispute.Reason',
        'DisputeResolutionEnum': 'dispute.models.Dispute.Resolution',
        'EvidenceMediaTypeEnum': 'dispute.models.DisputeEvidence.MediaType',
        'PortfolioMediaTypeEnum': 'artists.models.PortfolioItemMedia.MEDIA_TYPES',
        'ContentReportReasonEnum': 'dispute.models.ContentReport.Reason',
        'ContentReportStatusEnum': 'dispute.models.ContentReport.Status',
        'AccountModerationActionEnum': 'dispute.models.AccountModerationAction.Action',
    },
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 10}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

DJOSER = {
    'PASSWORD_RESET_CONFIRM_URL' : 'password-reset/{uid}/{token}',
    'SEND_ACTIVATION_EMAIL':True,
    'RESEND_ACTIVATION_EMAIL':True,
    'ACTIVATION_URL' : 'activation/{uid}/{token}',
    'USER_CREATE_PASSWORD_RETYPE':True,
    'PASSWORD_RESET_CONFIRM_RETYPE' : True,
    'TOKEN_MODEL' : None,
    'SOCIAL_AUTH_ALLOWED_REDIRECT_URIS': env_list('REDIRECT_URLS'),
}

CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = env_list(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:3000,http://127.0.0.1:3000',
)
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = env_list('CSRF_TRUSTED_ORIGINS')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


AUTH_USER_MODEL = 'users.UserAccount'

AUTH_COOKIE = 'access'
AUTH_COOKIE_ACCESS_MAX_AGE = int(getenv('AUTH_COOKIE_ACCESS_MAX_AGE', str(15 * 60)))
AUTH_COOKIE_REFRESH_MAX_AGE = int(getenv('AUTH_COOKIE_REFRESH_MAX_AGE', str(7 * 24 * 60 * 60)))
AUTH_COOKIE_SECURE = env_bool('AUTH_COOKIE_SECURE', IS_PRODUCTION)
AUTH_COOKIE_HTTP_ONLY = True
AUTH_COOKIE_PATH = '/'
AUTH_COOKIE_SAMESITE = getenv('AUTH_COOKIE_SAMESITE', 'Lax')

# Versioned authentication uses separate cookies so it can coexist with the
# legacy API while clients migrate to /api/v2/auth/.
AUTH_V2_ACCESS_COOKIE = getenv('AUTH_V2_ACCESS_COOKIE', 'ee_v2_access')
AUTH_V2_REFRESH_COOKIE = getenv('AUTH_V2_REFRESH_COOKIE', 'ee_v2_refresh')
AUTH_V2_ACCESS_MINUTES = int(getenv('AUTH_V2_ACCESS_MINUTES', '15'))
AUTH_V2_REFRESH_DAYS = int(getenv('AUTH_V2_REFRESH_DAYS', '7'))
AUTH_V2_COOKIE_SECURE = env_bool('AUTH_V2_COOKIE_SECURE', IS_PRODUCTION)
AUTH_V2_COOKIE_SAMESITE = getenv('AUTH_V2_COOKIE_SAMESITE', 'Lax')
AUTH_V2_FRONTEND_URL = getenv('AUTH_V2_FRONTEND_URL', 'http://localhost:3000')
PAYMENT_REDIRECT_ALLOWED_ORIGINS = env_list(
    'PAYMENT_REDIRECT_ALLOWED_ORIGINS',
    AUTH_V2_FRONTEND_URL,
)
if IS_PRODUCTION:
    from urllib.parse import urlparse

    if not PAYMENT_REDIRECT_ALLOWED_ORIGINS or any(
        urlparse(origin).scheme != 'https' or not urlparse(origin).netloc
        for origin in PAYMENT_REDIRECT_ALLOWED_ORIGINS
    ):
        raise RuntimeError(
            'PAYMENT_REDIRECT_ALLOWED_ORIGINS must contain only HTTPS origins in production'
        )
AUTH_V2_SESSION_RETENTION_DAYS = int(getenv('AUTH_V2_SESSION_RETENTION_DAYS', '30'))
AUTH_EMAIL_DELIVERY_SYNC = env_bool('AUTH_EMAIL_DELIVERY_SYNC', DEBUG)
AUTH_EMAIL_MAX_ATTEMPTS = int(getenv('AUTH_EMAIL_MAX_ATTEMPTS', '5'))

SESSION_COOKIE_SECURE = IS_PRODUCTION
CSRF_COOKIE_SECURE = IS_PRODUCTION
SECURE_SSL_REDIRECT = IS_PRODUCTION
SECURE_HSTS_SECONDS = int(getenv('SECURE_HSTS_SECONDS', '31536000')) if IS_PRODUCTION else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = IS_PRODUCTION
SECURE_HSTS_PRELOAD = IS_PRODUCTION
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'
if IS_PRODUCTION:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

SOCIAL_AUTH_GOOGLE_OAUTH2_KEY = getenv('GOOGLE_AUTH_KEY')
SOCIAL_AUTH_GOOGLE_OAUTH2_SECRET = getenv('GOOGLE_AUTH_SECRET')
SOCIAL_AUTH_GOOGLE_OAUTH2_SCOPE = [
    'https://www.googleapis.com/auth/userinfo.email',
    'https://www.googleapis.com/auth/userinfo.profile',
    'openid'
]
SOCIAL_AUTH_GOOGLE_OAUTH2_EXTRA_DATA = ['first_name','last_name']

SOCIAL_AUTH_FACEBOOK_KEY = getenv('FACEBOOK_AUTH_KEY')
SOCIAL_AUTH_FACEBOOK_SECRET = getenv('FACEBOOK_AUTH_SECRET')
SOCIAL_AUTH_FACEBOOK_SCOPE = ['email']
SOCIAL_AUTH_FACEBOOK_PROFILE_EXTRA_PARAMS = {
    'fields': 'email, first_name, last_name'
}

EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_USE_TLS = True
EMAIL_PORT = 587
EMAIL_HOST_USER = getenv('DEFAULT_FROM_EMAIL')
EMAIL_HOST_PASSWORD = getenv('EMAIL_HOST_PASSWORD')

SITE_NAME = 'Echoease'
DOMAIN = getenv('DOMAIN')

DISTANCE_MATRIX_API_URL = getenv('DISTANCE_MATRIX_API_URL')
DISTANCE_MATRIX_API_KEY = getenv('DISTANCE_MATRIX_API_KEY')
DISTANCE_MATRIX_ENABLED = env_bool('DISTANCE_MATRIX_ENABLED', IS_PRODUCTION)


DEFAULT_FROM_EMAIL = getenv('DEFAULT_FROM_EMAIL')

#Django - Cloudinary Configuration
# cloudinary.config (

#     cloud_name = getenv('CLOUDINARY_CLOUD_NAME'),
#     api_secret = getenv('CLOUDINARY_SECRET'),
#     api_key = getenv('CLOUDINARY_KEY')

# )


# CHANNEL_LAYERS = {
#     "default": {
#         "BACKEND": "channels_redis.core.RedisChannelLayer",
#         "CONFIG": {
#             "hosts": [("127.0.0.1", 6379)],
#         },
#     },
# }

REDIS_URL = getenv('REDIS_URL', 'redis://127.0.0.1:6379/0')
CACHES = {
    'default': {
        'BACKEND': (
            'django.core.cache.backends.redis.RedisCache'
            if IS_PRODUCTION
            else 'django.core.cache.backends.locmem.LocMemCache'
        ),
        **({'LOCATION': REDIS_URL} if IS_PRODUCTION else {}),
        'KEY_PREFIX': 'echoease',
    }
}
BACKOFFICE_LOGIN_MAX_ATTEMPTS = int(getenv('BACKOFFICE_LOGIN_MAX_ATTEMPTS', '5'))
BACKOFFICE_LOGIN_WINDOW_SECONDS = int(
    getenv('BACKOFFICE_LOGIN_WINDOW_SECONDS', '300')
)
BACKOFFICE_TRUST_X_FORWARDED_FOR = env_bool(
    'BACKOFFICE_TRUST_X_FORWARDED_FOR',
    False,
)
if BACKOFFICE_LOGIN_MAX_ATTEMPTS < 1 or BACKOFFICE_LOGIN_WINDOW_SECONDS < 1:
    raise RuntimeError('Back-office login throttle settings must be positive integers')
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': (
            'channels_redis.core.RedisChannelLayer'
            if IS_PRODUCTION
            else 'channels.layers.InMemoryChannelLayer'
        ),
        **({'CONFIG': {'hosts': [REDIS_URL]}} if IS_PRODUCTION else {}),
    },
}

CELERY_BROKER_URL = REDIS_URL
CELERY_BEAT_SCHEDULE = {

    'dispatch_due_account_emails': {
        'task': 'identity.tasks.dispatch_due_account_emails',
        'schedule': 60.0,
    },
    'cleanup_authentication_sessions': {
        'task': 'identity.tasks.cleanup_authentication_sessions',
        'schedule': 24 * 60 * 60.0,
    },
    'cleanup_websocket_tickets': {
        'task': 'chat.tasks.cleanup_websocket_tickets',
        'schedule': 24 * 60 * 60.0,
    },

    'send_payment_reminder':{
        'task':'booking.tasks.send_payment_reminders',
        'schedule':60.0
    },
    'expire_bookings':{
        'task':'booking.tasks.expire_bookings',
        'schedule':60.0
    }
}

JAZZMIN_SETTINGS = {
    'site_title':'Echoease Admin',
    'site_header':'Echoease ',
    'site_brand':'Echoease Admin',

}

PAYMONGO_SECRET_KEY = getenv('PAYMONGO_SECRET_KEY')
XENDIT_BASE_URL = "https://api.xendit.co"

ENCRYPTION_KEY = getenv('ENCRYPTION_KEY')
DATA_ENCRYPTION_KEY_VERSION = int(getenv('DATA_ENCRYPTION_KEY_VERSION', '1'))
XENDIT_SECRET_KEY = getenv('XENDIT_SECRET_KEY')
XENDIT_WEBHOOK_TOKEN = getenv('XENDIT_WEBHOOK_TOKEN')

if IS_PRODUCTION:
    if not ENCRYPTION_KEY:
        raise RuntimeError('ENCRYPTION_KEY must be configured in production')
    try:
        from cryptography.fernet import Fernet

        Fernet(ENCRYPTION_KEY)
    except (TypeError, ValueError) as exc:
        raise RuntimeError('ENCRYPTION_KEY must be a valid Fernet key') from exc

FACEBOOK_CLIENT_ID = getenv('FACEBOOK_CLIENT_ID')
FACEBOOK_CLIENT_SECRET = getenv('FACEBOOK_CLIENT_SECRET')
