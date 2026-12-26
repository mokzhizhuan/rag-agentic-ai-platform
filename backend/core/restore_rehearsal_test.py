"""A disposable backup and restore with real pg_dump and pg_restore. Synthetic records only.

Run by hand where the PostgreSQL client tools and gpg are installed; the application image does not contain them.
"""
import hashlib
import os
import shutil
import subprocess
import tarfile
from pathlib import Path
from uuid import uuid4

from django.core.files.base import ContentFile
from django.db import connection

from chat.models import Conversation, ConversationFolder
from enterprise_workflows.models import Workflow, WorkflowRun, WorkflowVersion
from knowledge import governance
from knowledge.document_scope import DocumentScopeError, apply_document_scope
from knowledge.models import KnowledgeChunk, KnowledgeDocument

from .check_restore_test import RestoreCase


class RestoreRehearsalTests(RestoreCase):
    def crypt(self, passphrase, *args):
        """gpg with a throwaway home, as in docs/operations/STAGING-SERVER.md."""
        secret, home = self.folder / "passphrase", self.folder / "gpg"
        secret.write_text(passphrase); home.mkdir(mode=0o700, exist_ok=True)
        return subprocess.run(["gpg", "--homedir", str(home), "--batch", "--yes", "--pinentry-mode", "loopback", "--passphrase-file", str(secret), *args],
                              capture_output=True, timeout=60).returncode

    def seal(self, path):
        """Encrypt, prove that a wrong passphrase and a changed file are refused, then open it again."""
        plain = path.read_bytes(); locked = path.with_suffix(path.suffix + ".gpg")
        self.assertEqual(self.crypt("synthetic passphrase", "--symmetric", "--cipher-algo", "AES256", "--output", str(locked), str(path)), 0)
        path.unlink()
        self.assertNotIn(b"synthetic-a", locked.read_bytes())
        self.assertNotEqual(self.crypt("wrong", "--output", str(path), "--decrypt", str(locked)), 0)
        damaged = bytearray(locked.read_bytes()); damaged[len(damaged) // 2] ^= 1
        broken = path.with_suffix(".broken"); broken.write_bytes(damaged)
        self.assertNotEqual(self.crypt("synthetic passphrase", "--output", str(self.folder / "x"), "--decrypt", str(broken)), 0)
        path.unlink(missing_ok=True)
        self.assertEqual(self.crypt("synthetic passphrase", "--output", str(path), "--decrypt", str(locked)), 0)
        self.assertEqual(path.read_bytes(), plain)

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
            flow = WorkflowVersion.objects.create(workflow=Workflow.objects.create(owner_sub=owner, name=owner), number=1, definition={"schema": 1}, published=True)
            WorkflowRun.objects.create(owner_sub=owner, version=flow, request_id=uuid4(), definition={"schema": 1}, inputs={"question": owner}, status="completed", answer=owner)
            for _ in range(3):
                governance.audit(owner, "answer", {"status": "answered"})
        gone = KnowledgeDocument.objects.create(owner_sub="synthetic-a", filename="gone.txt", byte_size=4, status="ready")
        gone.file.save("gone.txt", ContentFile(b"deleted before the backup")); gone.file.delete(save=False); gone.delete()
        hashes = {d.pk: hashlib.sha256(d.file.read()).hexdigest() for d in KnowledgeDocument.objects.all()}
        before, error = self.check()
        self.assertEqual((error, before["people"]), ("", 2))
        name, dump = connection.settings_dict["NAME"], str(self.folder / "app.dump")
        self.tool("pg_dump", "--format=custom", "--no-owner", "--no-acl", f"--file={dump}", name)
        media = self.folder / "media.tar.gz"
        with tarfile.open(media, "w:gz") as archive:
            archive.add(self.folder / "media", arcname="media")
        for path in (Path(dump), media):
            self.seal(path)
        shutil.rmtree(self.folder / "media")
        # Restore into a new, empty database. The damaged one is never overwritten.
        fresh = name + "_restored"
        self.tool("createdb", fresh)
        self.addCleanup(self.tool, "dropdb", "--if-exists", fresh)
        self.tool("pg_restore", "--no-owner", "--no-acl", "--exit-on-error", "--single-transaction", f"--dbname={fresh}", dump)
        self.assertEqual(self.check()[0]["missing_files"], {"knowledge.KnowledgeDocument.file": 2})
        with tarfile.open(media) as archive:
            archive.extractall(self.folder, filter="data")
        connection.close(); connection.settings_dict["NAME"] = fresh
        self.addCleanup(connection.settings_dict.__setitem__, "NAME", name); self.addCleanup(connection.close)
        after, error = self.check()
        self.assertEqual((error, after), ("", before))
        self.assertEqual({d.pk: hashlib.sha256(d.file.read()).hexdigest() for d in KnowledgeDocument.objects.all()}, hashes)
        self.assertFalse(KnowledgeDocument.objects.filter(filename="gone.txt").exists())
        self.assertEqual({(r.owner_sub, r.answer) for r in WorkflowRun.objects.all()}, {(o, o) for o in ("synthetic-a", "synthetic-b")})
        for owner in ("synthetic-a", "synthetic-b"):
            doc = KnowledgeDocument.objects.get(owner_sub=owner)
            self.assertEqual((doc.file.read().decode(), doc.chunks.get().text), (owner, owner))
        # Access rules work on the restored rows: each person reaches only their own passages.
        for owner, other in (("synthetic-a", "synthetic-b"), ("synthetic-b", "synthetic-a")):
            theirs = KnowledgeDocument.objects.get(owner_sub=other).pk
            self.assertEqual({c.text for c in apply_document_scope(KnowledgeChunk.objects.all(), owner, None, "ollama", "test")}, {owner})
            with self.assertRaises(DocumentScopeError):
                apply_document_scope(KnowledgeChunk.objects.all(), owner, [theirs], "ollama", "test")
