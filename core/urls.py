
from django.conf import settings
from django.contrib import admin
from django.urls import path, include

from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path('api/v2/auth/', include('identity.urls')),
    path('api/v2/users/', include('users.v2_urls')),
    path('api/v2/artists/', include('artists.v2_urls')),
    path('api/v2/schedule/', include('schedule.v2_urls')),
    path('api/v2/bookings/', include('booking.v2_urls')),
    path('api/v2/payments/', include('payment.v2_urls')),
    path('api/v2/trust/', include('dispute.v2_urls')),
    path('api/v2/messaging/', include('chat.v2_urls')),
    path('api/v2/notifications/', include('notification.v2_urls')),
    path('myadmin/',include('custom_admin.urls')),
    path('admin/', admin.site.urls),
    path('api/', include('djoser.urls')),
    path('api/', include('users.urls')),
    path('api/artists/', include('artists.urls')),
    path('api/chat/', include('chat.urls')),
    path('api/bookings/', include('booking.urls')),
    path('api/payments/', include('payment.urls')),
    path('api/disputes/', include('dispute.urls')),
    path('api/notifications/', include('notification.urls')),
    path('api/schedule/', include('schedule.urls')),
    path('api/transactions/', include('transaction.urls')),
    path('api/reviews/', include('review.urls')),
]

if settings.API_DOCS_ENABLED:
    urlpatterns += [
        path(
            'api/schema/',
            SpectacularAPIView.as_view(urlconf='core.schema_urls'),
            name='api-schema',
        ),
        path(
            'api/docs/',
            SpectacularSwaggerView.as_view(url_name='api-schema'),
            name='api-docs',
        ),
    ]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL,
                          document_root=settings.MEDIA_ROOT)
