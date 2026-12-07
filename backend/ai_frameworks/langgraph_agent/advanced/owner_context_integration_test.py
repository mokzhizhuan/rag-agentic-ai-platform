from django.test import TestCase
from django.contrib.auth.models import AnonymousUser

from core.authentication import TokenUser
from chat.models import Conversation
from .owner_context import create_authorized_state, require_state_owner, OwnerAccessDenied


class OwnerContextIntegrationTests(TestCase):
    def setUp(self):
        self.a = TokenUser({'sub': 'owner-a'})
        self.b = TokenUser({'sub': 'owner-b'})
        self.ca = Conversation.objects.create(owner_sub='owner-a', title='Synthetic A')
        self.cb = Conversation.objects.create(owner_sub='owner-b', title='Synthetic B')

    def test_own_conversation(self):
        state = create_authorized_state(self.a, 'Test question', conversation_id=self.ca.pk)
        self.assertEqual(state['owner_sub'], 'owner-a')
        self.assertEqual(require_state_owner(state, self.a, conversation_id=self.ca.pk).conversation_id, self.ca.pk)

    def test_cross_owner_and_missing_same_denial(self):
        for cid in (self.cb.pk, max(self.ca.pk, self.cb.pk)+100):
            with self.assertRaisesRegex(OwnerAccessDenied, '^Agent access denied[.]$'):
                create_authorized_state(self.a, 'Test question', conversation_id=cid)

    def test_anonymous(self):
        with self.assertRaises(OwnerAccessDenied):
            create_authorized_state(AnonymousUser(), 'Test question')

    def test_cross_owner_recheck(self):
        state = create_authorized_state(self.a, 'Test question', conversation_id=self.ca.pk)
        with self.assertRaises(OwnerAccessDenied):
            require_state_owner(state, self.b, conversation_id=self.ca.pk)

    def test_deleted_conversation_recheck(self):
        cid = self.ca.pk
        state = create_authorized_state(self.a, 'Test question', conversation_id=cid)
        self.ca.delete()
        with self.assertRaises(OwnerAccessDenied):
            require_state_owner(state, self.a, conversation_id=cid)
