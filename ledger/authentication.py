from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from ledger.models import Tenant


class APIKeyAuthentication(BaseAuthentication):
    def authenticate(self, request):
        api_key = request.headers.get("X-API-Key")
        if not api_key:
            raise AuthenticationFailed("X-API-Key header is required.")

        try:
            tenant = Tenant.objects.get(api_key=api_key)
        except Tenant.DoesNotExist:
            raise AuthenticationFailed("Invalid API key.")

        return tenant, None

    def authenticate_header(self, request):
        return "X-API-Key"
