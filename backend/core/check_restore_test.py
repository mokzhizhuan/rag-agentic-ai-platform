"""check_restore finds damage without printing private text."""
import json
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from chat.models import Conversation, ConversationFolder
from connectors.models import Connection, SourceItem, SyncRun
from knowledge import governance
from knowledge.models import KnowledgeDocument


class RestoreCase(TransactionTestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.folder)
        media = override_settings(MEDIA_ROOT=str(self.folder / "media")); media.enable(); self.addCleanup(media.disable)

    def check(self):
        out = StringIO()
        try:
            call_command("check_restore", stdout=out, stderr=StringIO())
            return json.loads(out.getvalue()), ""
        except CommandError as error:
            return json.loads(out.getvalue()), str(error)


class CheckRestoreTests(RestoreCase):
    def test_damage_is_reported_without_private_text(self):
        folder = ConversationFolder.objects.create(owner_sub="synthetic-a", name="PRIVATE")
        Conversation.objects.create(owner_sub="synthetic-b", title="PRIVATE", folder=folder)
        lost = KnowledgeDocument.objects.create(owner_sub="synthetic-a", filename="PRIVATE", file="gone.txt", byte_size=1, status="processing")
        link = Connection.objects.create(owner_sub="synthetic-b", source="handbook")
        SourceItem.objects.create(connection=link, external_id="PRIVATE", version="1", document=lost)
        SyncRun.objects.create(connection=link, next_attempt_at=timezone.now())
        event = governance.audit("synthetic-a", "answer", {})
        type(event).objects.filter(pk=event.pk).update(action="changed")
        result, error = self.check()
        self.assertEqual(result["mixed_owners"], {"chat.Conversation.folder": 1, "connectors.SourceItem.document": 1})
        self.assertEqual((result["missing_files"], result["broken_audit_chains"]), ({"knowledge.KnowledgeDocument.file": 1}, 1))
        self.assertEqual(result["unfinished_work"], {"knowledge.KnowledgeDocument": 1, "connectors.SyncRun": 1})
        self.assertIn("mixed_owners", error)
        self.assertNotIn("PRIVATE", json.dumps(result) + error)
        self.assertNotIn("synthetic-a", json.dumps(result) + error)
