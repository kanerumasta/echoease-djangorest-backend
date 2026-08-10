from django.conf import settings


def set_auth_cookies(response, access_token, refresh_token):
    common = {
        "httponly": True,
        "secure": settings.AUTH_V2_COOKIE_SECURE,
        "samesite": settings.AUTH_V2_COOKIE_SAMESITE,
    }
    response.set_cookie(
        settings.AUTH_V2_ACCESS_COOKIE,
        access_token,
        max_age=settings.AUTH_V2_ACCESS_MINUTES * 60,
        path="/api/v2/",
        **common,
    )
    response.set_cookie(
        settings.AUTH_V2_REFRESH_COOKIE,
        refresh_token,
        max_age=settings.AUTH_V2_REFRESH_DAYS * 24 * 60 * 60,
        path="/api/v2/auth/",
        **common,
    )


def clear_auth_cookies(response):
    response.delete_cookie(
        settings.AUTH_V2_ACCESS_COOKIE,
        path="/api/v2/",
        samesite=settings.AUTH_V2_COOKIE_SAMESITE,
    )
    response.delete_cookie(
        settings.AUTH_V2_REFRESH_COOKIE,
        path="/api/v2/auth/",
        samesite=settings.AUTH_V2_COOKIE_SAMESITE,
    )

