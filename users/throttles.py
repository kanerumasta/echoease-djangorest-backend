from rest_framework.throttling import SimpleRateThrottle


class AuthRateThrottle(SimpleRateThrottle):
    scope = 'auth'

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        email = str(request.data.get('email', '')).strip().lower()
        return self.cache_format % {
            'scope': self.scope,
            'ident': f'{ident}:{email}',
        }
