from drf_spectacular.extensions import OpenApiAuthenticationExtension


class SessionJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "identity.authentication.SessionJWTAuthentication"
    name = "sessionJwtAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": (
                "Mobile clients send a bearer access token. Browser clients may "
                "use the secure access cookie and must also satisfy CSRF checks "
                "for unsafe methods."
            ),
        }
