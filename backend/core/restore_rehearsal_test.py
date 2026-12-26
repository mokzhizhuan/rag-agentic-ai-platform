"""A disposable backup and restore with real pg_dump and pg_restore. Synthetic records only."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from io import StringIO
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TransactionTestCase, override_settings

from chat.models import Conversation, ConversationFolder
from knowledge import governance
from knowledge.models import KnowledgeChunk, KnowledgeDocument


@unittest.skipUnless(shutil.which("pg_dump") and shutil.which("pg_restore"), "PostgreSQL client tools are not installed")
class RestoreRehearsalTests(TransactionTestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.folder)
        media = override_settings(MEDIA_ROOT=str(self.folder / "media")); media.enable(); self.addCleanup(media.disable)

    def tool(self, *args):
        c = connection.settings_dict
        env = dict(os.environ, PGHOST=c["HOST"], PGPORT=str(c["PORT"] or 5432), PGUSER=c["USER"], PGPASSWORD=c["PASSWORD"])
        done = subprocess.run(args, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-500:])

    def check(self):
        out = StringIO()
        try:
            call_command("check_restore", stdout=out, stderr=StringIO())
            return json.loads(out.getvalue()), ""
        except CommandError as error:
            return json.loads(out.getvalue()), str(error)

    def test_backup_and_restore_keep_every_owner_apart(self):
        for owner in ("synthetic-a", "synthetic-b"):
            doc = KnowledgeDocument.objects.create(owner_sub=owner, filename="note.txt", byte_size=4, status="ready",
                                                   embedding_provider="ollama", embedding_model="test")
            doc.file.save("note.txt", ContentFile(owner.encode()))
            KnowledgeChunk.objects.create(document=doc, index=0, text=owner, embedding=[1.0] + [0.0] * 767)
            Conversation.objects.create(owner_sub=owner, title=owner, folder=ConversationFolder.objects.create(owner_sub=owner, name="f"))
            for _ in range(3):
                governance.audit(owner, "answer", {"status": "answered"})
        before, error = self.check()
        self.assertEqual((error, before["people"]), ("", 2))
        name, dump = connection.settings_dict["NAME"], str(self.folder / "app.dump")
        self.tool("pg_dump", "--format=custom", "--no-owner", "--no-acl", f"--file={dump}", name)
        os.rename(self.folder / "media", self.folder / "saved")
        # Restore into a new, empty database. The damaged one is never overwritten.
        fresh = name + "_restored"
        self.tool("createdb", fresh)
        self.addCleanup(self.tool, "dropdb", "--if-exists", fresh)
        self.tool("pg_restore", "--no-owner", "--no-acl", "--exit-on-error", "--single-transaction", f"--dbname={fresh}", dump)
        self.assertEqual(self.check()[0]["missing_files"], {"knowledge.KnowledgeDocument.file": 2})
        os.rename(self.folder / "saved", self.folder / "media")
        connection.close(); connection.settings_dict["NAME"] = fresh
        self.addCleanup(connection.settings_dict.__setitem__, "NAME", name); self.addCleanup(connection.close)
        after, error = self.check()
        self.assertEqual((error, after), ("", before))
        for owner in ("synthetic-a", "synthetic-b"):
            doc = KnowledgeDocument.objects.get(owner_sub=owner)
            self.assertEqual((doc.file.read().decode(), doc.chunks.get().text), (owner, owner))

    def test_damage_is_reported_without_private_text(self):
        folder = ConversationFolder.objects.create(owner_sub="synthetic-a", name="PRIVATE")
        Conversation.objects.create(owner_sub="synthetic-b", title="PRIVATE", folder=folder)
        KnowledgeDocument.objects.create(owner_sub="synthetic-a", filename="PRIVATE", file="gone.txt", byte_size=1, status="processing")
        event = governance.audit("synthetic-a", "answer", {})
        type(event).objects.filter(pk=event.pk).update(action="changed")
        result, error = self.check()
        self.assertEqual(result["mixed_owners"], {"chat.Conversation.folder": 1})
        self.assertEqual((result["missing_files"], result["broken_audit_chains"]), ({"knowledge.KnowledgeDocument.file": 1}, 1))
        self.assertEqual(result["unfinished_work"], {"knowledge.KnowledgeDocument": 1})
        self.assertIn("mixed_owners", error)
        self.assertNotIn("PRIVATE", json.dumps(result) + error)
        self.assertNotIn("synthetic-a", json.dumps(result) + error)
