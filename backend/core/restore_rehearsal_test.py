"""A disposable backup and restore with real pg_dump and pg_restore. Synthetic records only.

Run by hand where the PostgreSQL client tools are installed; the application image does not contain them.
"""
import os
import subprocess

from django.core.files.base import ContentFile
from django.db import connection

from chat.models import Conversation, ConversationFolder
from knowledge import governance
from knowledge.models import KnowledgeChunk, KnowledgeDocument

from .check_restore_test import RestoreCase


class RestoreRehearsalTests(RestoreCase):
    def tool(self, *args):
        c = connection.settings_dict
        env = dict(os.environ, PGHOST=c["HOST"], PGPORT=str(c["PORT"] or 5432), PGUSER=c["USER"], PGPASSWORD=c["PASSWORD"])
        done = subprocess.run(args, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-500:])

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
