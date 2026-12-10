"""Local RSA-signed JWT regression; no Keycloak network or database required."""
import time
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIRequestFactory
from core.authentication import KeycloakJWTAuthentication

ISSUER = 'https://synthetic.example/realms/test'
AUDIENCE = 'synthetic-api'


@override_settings(KEYCLOAK_ISSUER=ISSUER, KEYCLOAK_AUDIENCE=AUDIENCE)
class JWTAuthenticationTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.auth = KeycloakJWTAuthentication()
        self.factory = APIRequestFactory()
        lookup = patch('core.authentication._jwks_client.get_signing_key_from_jwt',
                       return_value=SimpleNamespace(key=self.key.public_key()))
        self.lookup = lookup.start()
        self.addCleanup(lookup.stop)

    def token(self, updates=None, remove=(), key=None, algorithm='RS256'):
        payload = {'sub': 'synthetic-owner-a', 'iss': ISSUER,
                   'aud': AUDIENCE, 'exp': int(time.time()) + 300}
        payload.update(updates or {})
        for name in remove:
            del payload[name]
        return jwt.encode(payload, key if key is not None else self.key,
                          algorithm=algorithm)

    def authenticate(self, token):
        return self.auth.authenticate(self.factory.get('/', HTTP_AUTHORIZATION='Bearer ' + token))

    def reject(self, token):
        with self.assertRaises(AuthenticationFailed):
            self.authenticate(token)

    def test_valid_token(self):
        user, payload = self.authenticate(self.token({'preferred_username': 'tester',
            'email': 'test@example.invalid', 'realm_access': {'roles': ['reader']}}))
        self.assertEqual(user.sub, 'synthetic-owner-a')
        self.assertEqual(user.username, 'tester')
        self.assertEqual(user.roles, ['reader'])
        self.assertEqual(payload['sub'], user.sub)

    def test_optional_claims_absent(self):
        user, _ = self.authenticate(self.token())
        self.assertEqual(user.username, user.sub)
        self.assertEqual(user.email, '')
        self.assertEqual(user.roles, [])

    def test_missing_header(self):
        self.assertIsNone(self.auth.authenticate(self.factory.get('/')))
        self.lookup.assert_not_called()

    def test_malformed_header(self):
        for header in ('Basic abc', 'Bearer', 'Bearer a b'):
            with self.subTest(header=header), self.assertRaises(AuthenticationFailed):
                self.auth.authenticate(self.factory.get('/', HTTP_AUTHORIZATION=header))
        self.lookup.assert_not_called()

    def test_oversized_header_rejected_before_lookup(self):
        self.reject('x' * 16384)
        self.lookup.assert_not_called()

    def test_control_characters_in_subject_rejected(self):
        for subject in ('owner\nname', 'owner\x00name', 'owner\x7fname'):
            with self.subTest(subject=repr(subject)):
                self.reject(self.token({'sub': subject}))

    def test_wrong_signature(self):
        self.reject(self.token(key=self.other_key))

    def test_wrong_algorithm(self):
        self.reject(self.token(key='synthetic-secret-for-hmac-testing-12345', algorithm='HS256'))

    def test_expired(self):
        self.reject(self.token({'exp': int(time.time()) - 60}))

    def test_future_not_before(self):
        self.reject(self.token({'nbf': int(time.time()) + 600}))

    def test_wrong_issuer(self):
        self.reject(self.token({'iss': 'https://other.example'}))

    def test_wrong_audience(self):
        self.reject(self.token({'aud': 'other-api'}))

    def test_multiple_audiences(self):
        user, _ = self.authenticate(self.token({'aud': ['other-api', AUDIENCE]}))
        self.assertEqual(user.sub, 'synthetic-owner-a')

    def test_required_claims(self):
        for name in ('sub', 'exp', 'aud', 'iss'):
            with self.subTest(name=name):
                self.reject(self.token(remove=(name,)))

    def test_invalid_subject(self):
        for value in ('', ' ', ' x ', None, 123, 'x' * 121):
            with self.subTest(value=value):
                self.reject(self.token({'sub': value}))

    def test_invalid_optional_claims(self):
        for updates in ({'preferred_username': None}, {'email': []},
                        {'realm_access': None}, {'realm_access': []},
                        {'realm_access': {'roles': 'reader'}},
                        {'realm_access': {'roles': [123]}}):
            with self.subTest(updates=updates):
                self.reject(self.token(updates))

    def test_invalid_time_claims(self):
        for updates in ({'exp': None}, {'exp': '9999999999'},
                        {'exp': float('inf')}, {'exp': float('nan')},
                        {'iat': True}, {'nbf': []}):
            with self.subTest(updates=updates):
                self.reject(self.token(updates))

    def test_key_lookup_failure(self):
        self.lookup.side_effect = jwt.PyJWKClientError('synthetic confidential detail')
        self.reject(self.token())

    def test_invalid_claims_not_logged(self):
        token = self.token({'aud': 'synthetic-private-marker'})
        with self.assertLogs('core.authentication', level='WARNING') as logs:
            self.reject(token)
        output = '\n'.join(logs.output)
        self.assertNotIn('synthetic-private-marker', output)
        self.assertNotIn(token, output)
        self.assertNotIn('Received audience', output)

    def test_bearer_challenge(self):
        self.assertEqual(self.auth.authenticate_header(self.factory.get('/')),
                         'Bearer realm="rag-app"')
