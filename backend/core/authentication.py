
import logging
import math
import jwt

from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .request_roles import current_roles


logger = logging.getLogger(__name__)

_jwks_client = jwt.PyJWKClient(
    settings.KEYCLOAK_JWKS_URL,
    cache_jwk_set=True,
    lifespan=300
)


def validate_identity_claims(payload):
    subject = payload.get('sub')
    if (not isinstance(subject, str) or not subject.strip()
            or len(subject) > 120 or subject != subject.strip()
            or any(ord(c) < 32 or ord(c) == 127 for c in subject)):
        raise ValueError('Invalid subject')

    for name in ('preferred_username', 'email'):
        if name in payload and not isinstance(payload[name], str):
            raise ValueError('Invalid identity claim')

    realm_access = payload.get('realm_access', {})
    if not isinstance(realm_access, dict):
        raise ValueError('Invalid realm access')
    roles = realm_access.get('roles', [])
    if not isinstance(roles, list) or any(
        not isinstance(role, str) for role in roles
    ):
        raise ValueError('Invalid roles')

    for name in ('exp', 'iat', 'nbf'):
        if name in payload:
            value = payload[name]
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('Invalid time claim')


class TokenUser:
    is_authenticated = True
    is_active = True

    def __init__(self, payload):
        self.sub = payload['sub']
        self.username = payload.get(
            'preferred_username',
            self.sub
        )
        self.email = payload.get('email', '')
        self.roles = payload.get(
            'realm_access', {}
        ).get('roles', [])

        self.issued_at = int(payload.get('iat') or 0)
        # A program signed in as itself is no person, so it owns nothing here and may use nothing.
        self.is_service = self.username.startswith('service-account-') or 'client_id' in payload

    def __str__(self):
        return self.username


class KeycloakJWTAuthentication(BaseAuthentication):

    def authenticate(self, request):
        header = request.headers.get('Authorization', '')

        if not header:
            return None

        if len(header) > 16384:
            raise AuthenticationFailed('Invalid or expired access token')
        parts = header.split()

        if len(parts) != 2 or parts[0].lower() != 'bearer':
            raise AuthenticationFailed('Expected Bearer token')

        try:
            key = _jwks_client.get_signing_key_from_jwt(
                parts[1]
            ).key

            payload = jwt.decode(
                parts[1],
                key,
                algorithms=['RS256'],
                audience=settings.KEYCLOAK_AUDIENCE,
                issuer=settings.KEYCLOAK_ISSUER,
                options={
                    'require': ['exp', 'iss', 'sub', 'aud']
                },
            )

            validate_identity_claims(payload)
            user = TokenUser(payload)

        except (jwt.PyJWTError, ValueError, TypeError, OverflowError) as exc:
            # Never inspect or log unverified token claims or token contents.
            logger.warning("JWT validation failed: %s", type(exc).__name__)
            raise AuthenticationFailed(
                'Invalid or expired access token'
            ) from None

        # Reading documents that were copied from a connected source checks these roles, not older ones.
        current_roles.set((user.sub, tuple(user.roles)))
        return (user, payload)

    def authenticate_header(self, request):
        return 'Bearer realm="rag-app"'
