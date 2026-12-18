from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import BasePermission

from ledger.models import Tenant

import hashlib

def hash_api_key(api_key):
    return hashlib.sha256(
        api_key.encode("utf-8")
    ).hexdigest()


class APIKeyAuthentication(BaseAuthentication):
    def authenticate(self, request):
        api_key = request.headers.get("X-API-Key")
        if not api_key:
            raise AuthenticationFailed("X-API-Key header is required.")

        try:
            tenant = Tenant.objects.get(
                api_key=hash_api_key(api_key)
            )
        except Tenant.DoesNotExist:
            raise AuthenticationFailed("Invalid API key.")

        return tenant, None

    def authenticate_header(self, request):
        return "X-API-Key"


class TenantAuthenticated(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.user, Tenant)


class APIKeyAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "ledger.authentication.APIKeyAuthentication"
    name = "ApiKeyAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key",
        }
