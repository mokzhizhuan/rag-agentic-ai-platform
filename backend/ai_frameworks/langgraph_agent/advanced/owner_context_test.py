from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from .owner_context import (
    OwnerAccessDenied, resolve_owner_context, create_authorized_state,
    require_state_owner,
)


def user(sub='owner-a', authenticated=True):
    return SimpleNamespace(sub=sub, is_authenticated=authenticated)


class OwnerContextTests(TestCase):
    def setUp(self):
        self.lookup = Mock(return_value=True)

    def resolve(self, principal, cid=None):
        return resolve_owner_context(principal, cid, owns_conversation=self.lookup)

    def test_new_conversation(self):
        ctx = self.resolve(user())
        self.assertEqual((ctx.owner_sub, ctx.conversation_id), ('owner-a', None))
        self.lookup.assert_not_called()

    def test_authenticated_owner_lookup(self):
        self.assertEqual(self.resolve(user(), 7).conversation_id, 7)
        self.lookup.assert_called_once_with('owner-a', 7)

    def test_unauthenticated(self):
        for principal in (None, user(authenticated=False), user(authenticated=1)):
            with self.subTest(principal=principal), self.assertRaises(OwnerAccessDenied):
                self.resolve(principal, 7)
        self.lookup.assert_not_called()

    def test_invalid_subject(self):
        for sub in (None, '', ' ', ' a', 'a ', 12, 'a'*121):
            with self.subTest(sub=sub), self.assertRaises(OwnerAccessDenied):
                self.resolve(user(sub), 7)
        self.lookup.assert_not_called()

    def test_invalid_conversation_id(self):
        for cid in (True, False, 0, -1, '7', 7.0, []):
            with self.subTest(cid=cid), self.assertRaises(OwnerAccessDenied):
                self.resolve(user(), cid)
        self.lookup.assert_not_called()

    def test_denied_lookup(self):
        for result in (False, None, 1):
            self.lookup.return_value = result
            with self.assertRaisesRegex(OwnerAccessDenied, '^Agent access denied[.]$'):
                self.resolve(user(), 7)

    def test_lookup_failure_propagates(self):
        self.lookup.side_effect = RuntimeError('database unavailable')
        with self.assertRaises(RuntimeError):
            self.resolve(user(), 7)

    @patch('ai_frameworks.langgraph_agent.advanced.owner_context._django_owns_conversation')
    def test_factory_binds_server_identity(self, lookup):
        lookup.return_value = True
        s = create_authorized_state(user(), 'Test question', conversation_id=7)
        self.assertEqual((s['owner_sub'], s['conversation_id']), ('owner-a', 7))
        lookup.assert_called_once_with('owner-a', 7)

    def test_factory_rejects_owner_override(self):
        with self.assertRaises(TypeError):
            create_authorized_state(user(), 'Test question', owner_sub='owner-b')

    def test_recheck_rejects_scope_mutation(self):
        s = create_authorized_state(user(), 'Test question')
        for field, value in (('owner_sub', 'owner-b'), ('conversation_id', 7)):
            altered = {**s, field: value}
            with self.assertRaises(OwnerAccessDenied):
                require_state_owner(altered, user(), owns_conversation=self.lookup)
        self.assertEqual(require_state_owner(s, user(), owns_conversation=self.lookup).owner_sub, 'owner-a')

    def test_recheck_rejects_deleted_or_revoked_conversation(self):
        s = {**create_authorized_state(user(), 'Test question'), 'conversation_id': 7}
        self.lookup.return_value = False
        with self.assertRaises(OwnerAccessDenied):
            require_state_owner(s, user(), conversation_id=7, owns_conversation=self.lookup)

    def test_recheck_rejects_boolean_id(self):
        s = {**create_authorized_state(user(), 'Test question'), 'conversation_id': True}
        with self.assertRaises(OwnerAccessDenied):
            require_state_owner(s, user(), conversation_id=1, owns_conversation=self.lookup)
