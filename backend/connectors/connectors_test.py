"""Folder and repository sources, with a real folder and a local HTTP server that replies like a Git host."""
import base64
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core.authentication import TokenUser
from knowledge import graph_store, ml_search
from knowledge.models import KnowledgeDocument, KnowledgeMention
from knowledge.research_integration_test import vector
from knowledge.retrieval_security import reauthorize_passages

from . import access, sync
from .models import Connection, SourceItem, SyncRun
from .providers import Denied, Entry, Folder, Repository, SourceError, Temporary
from core.test_people import people, shadow_only


class GitHost(BaseHTTPRequestHandler):
    files, replies, seen = {}, [], []
    truncated = False
    page_size = 0

    def do_GET(self):
        type(self).seen.append((self.path, self.headers.get("Authorization")))
        if self.replies:
            status, headers = self.replies.pop(0)
            return self.answer(status, headers, {})
        sha = lambda data: hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        if "/git/trees/" in self.path:
            tag = hashlib.sha256(repr(sorted(self.files.items())).encode()).hexdigest()
            if self.headers.get("If-None-Match") == tag:
                return self.answer(304, {}, None)
            tree = [dict(path=n, type="blob", mode="120000" if n.startswith("link") else "100644", sha=sha(d), size=len(d)) for n, d in self.files.items()]
            if self.page_size:  # Gitea: no ETag, a commit, and pages.
                page = int((re.findall(r"page=(\d+)", self.path) or [1])[0])
                part = tree[(page - 1) * self.page_size:page * self.page_size]
                return self.answer(200, {}, dict(sha=hashlib.sha1(tag.encode()).hexdigest(), tree=part, page=page, truncated=page * self.page_size < len(tree)))
            return self.answer(200, {"ETag": tag}, dict(tree=tree, truncated=self.truncated))
        data = next((d for d in self.files.values() if self.path.endswith(sha(d))), None)
        self.answer(200 if data is not None else 404, {}, dict(content=base64.encodebytes(data or b"").decode(), encoding="base64"))

    def answer(self, status, headers, body):
        self.send_response(status)
        payload = b"" if body is None else json.dumps(body).encode()
        for k, v in {**headers, "Content-Length": str(len(payload))}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


@people("a", "b")
class SourceCase(TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.folder, media = self.root / "library", self.root / "media"
        self.folder.mkdir()
        self.use(dict(id="handbook", name="Staff handbook", kind="folder", path=str(self.folder), allow=["rag-user"]))
        fake = lambda texts: [vector(t) for t in texts]
        patches = [override_settings(MEDIA_ROOT=str(media)), patch("knowledge.ingest.embed", side_effect=fake), patch("knowledge.ml_search.embed", side_effect=fake)]
        patches += [patch(f"knowledge.{m}.config", return_value=("ollama", "test")) for m in ("ingest", "ml_search", "graph_store", "hybrid", "views")] + [patch("knowledge.views.embed", side_effect=fake)]
        for p in patches:
            p.enable() if hasattr(p, "enable") else p.start()
            self.addCleanup(p.disable if hasattr(p, "enable") else p.stop)
        ml_search.reset()
        self.client = APIClient(); self.login("a")

    def use(self, *rows):
        p = patch.dict(os.environ, RAG_SOURCES=json.dumps(rows)); p.start(); self.addCleanup(p.stop)

    def login(self, owner, roles=("rag-user",)):
        self.client.force_authenticate(TokenUser({"sub": owner, "realm_access": {"roles": list(roles)}}))

    def write(self, name, text):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def connect(self, *selection, owner="a", source="handbook"):
        return Connection.objects.create(owner_sub=owner, source=source, selection=list(selection), owner_roles=["rag-user"])

    def sync(self, connection):
        run = sync.enqueue(connection)
        SyncRun.objects.filter(pk=run.pk).update(next_attempt_at=timezone.now())
        with self.captureOnCommitCallbacks(execute=True):
            sync.process_one()
        run.refresh_from_db()
        return run

    def names(self, owner="a", **filters):
        return sorted(KnowledgeDocument.objects.filter(owner_sub=owner, **filters).values_list("filename", flat=True))


class SyncTests(SourceCase):
    def test_only_chosen_files_are_copied_and_only_changes_again(self):
        self.write("safety.txt", "SKU-42 opens at 6 bar."); self.write("hr/leave.txt", "Leave is 20 days."); self.write("other.txt", "Not chosen.")
        link = self.connect("safety.txt", "hr/")
        self.assertEqual((self.sync(link).counts, self.names()), ({"added": 2}, ["leave.txt", "safety.txt"]))
        with patch("connectors.providers.Folder.read", side_effect=AssertionError("unchanged files are not read")):
            self.assertEqual(self.sync(link).counts, {"unchanged": 2})
        before = KnowledgeDocument.objects.get(filename="safety.txt")
        self.write("safety.txt", "SKU-42 opens at 7 bar now.")
        self.assertEqual(self.sync(link).counts, {"updated": 1, "unchanged": 1})
        after = KnowledgeDocument.objects.get(pk=before.pk)
        self.assertEqual((after.chunks.get().text, after.status), ("SKU-42 opens at 7 bar now.", "ready"))
        self.assertFalse(before.file.storage.exists(before.file.name))

    def test_rename_keeps_the_document_and_deletion_leaves_a_record(self):
        self.write("a.txt", "SKU-42 opens at 6 bar."); self.write("b.txt", "Leave is 20 days.")
        link = self.connect("a.txt", "b.txt", "new/")
        self.sync(link)
        kept = KnowledgeDocument.objects.get(filename="a.txt")
        (self.folder / "new").mkdir(); (self.folder / "a.txt").rename(self.folder / "new/renamed.txt")
        self.assertEqual(self.sync(link).counts, {"renamed": 1, "unchanged": 1})
        self.assertEqual(KnowledgeDocument.objects.get(pk=kept.pk).filename, "renamed.txt")
        (self.folder / "b.txt").unlink()
        self.assertEqual(self.sync(link).counts, {"removed": 1, "unchanged": 1})
        self.assertEqual((self.names(), SourceItem.objects.get(external_id="b.txt").state), (["renamed.txt"], "deleted"))

    def test_a_partial_or_empty_listing_deletes_nothing(self):
        self.write("a.txt", "SKU-42 opens at 6 bar.")
        link = self.connect("a.txt"); self.sync(link)
        (self.folder / "a.txt").unlink()
        self.assertEqual((self.sync(link).status, self.names()), ("partial", ["a.txt"]))   # Looks like a missing mount.
        self.write("b.txt", "x y z")
        with patch("connectors.providers.MAX_ENTRIES", 0):
            self.assertEqual((self.sync(link).error_code, self.names()), ("listing_incomplete", ["a.txt"]))
        shutil.rmtree(self.folder)
        run = self.sync(link)
        self.assertEqual((run.status, run.error_code, self.names(status="ready")), ("queued", "source_unavailable", ["a.txt"]))

    def test_a_document_deleted_here_does_not_come_back(self):
        self.write("a.txt", "SKU-42 opens at 6 bar."); link = self.connect("a.txt"); self.sync(link)
        self.client.delete(f"/api/knowledge/documents/{KnowledgeDocument.objects.get().pk}/")
        self.sync(link); self.write("a.txt", "SKU-42 opens at 9 bar."); self.sync(link)
        self.assertEqual((self.names(), SourceItem.objects.get().state), ([], "excluded"))

    def test_a_failed_update_keeps_the_previous_version(self):
        self.write("a.txt", "SKU-42 opens at 6 bar."); link = self.connect("a.txt"); self.sync(link)
        self.write("a.txt", "SKU-42 opens at 7 bar.")
        with patch("connectors.sync.ingest_document", side_effect=RuntimeError("model gone")):
            run = self.sync(link)
        self.assertEqual((run.status, KnowledgeDocument.objects.get().chunks.get().text), ("partial", "SKU-42 opens at 6 bar."))
        self.assertEqual(SourceItem.objects.get().error_code, "file_not_indexed")
        self.assertEqual(self.sync(link).counts, {"updated": 1})

    def test_same_file_uploaded_by_hand_is_not_copied_twice(self):
        self.write("a.txt", "SKU-42 opens at 6 bar.")
        self.client.post("/api/knowledge/documents/", {"file": (self.folder / "a.txt").open("rb")})
        self.assertEqual(self.sync(self.connect("a.txt")).counts, {"duplicate": 1})

    def test_lost_worker_continues_and_the_old_one_stops(self):
        self.write("a.txt", "SKU-42 opens at 6 bar."); self.write("b.txt", "Leave is 20 days.")
        link = self.connect("a.txt", "b.txt"); sync.enqueue(link)
        real, calls = sync.store, []

        def dies(*args):
            calls.append(1)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return real(*args)
        with patch("connectors.sync.store", side_effect=dies), self.assertRaises(KeyboardInterrupt):
            sync.process_one()
        lost = SyncRun.objects.get()
        self.assertEqual((lost.status, self.names()), ("running", ["a.txt"]))
        self.assertEqual(sync.enqueue(link).pk, lost.pk)       # Overlapping requests share the run.
        self.assertFalse(sync.process_one())                   # Its lease is still valid.
        SyncRun.objects.update(lease_until=timezone.now() - timedelta(seconds=1))
        sync.process_one()
        run = SyncRun.objects.get()
        self.assertEqual((run.status, run.attempts, self.names()), ("completed", 2, ["a.txt", "b.txt"]))
        with self.assertRaises(sync.Lost):
            sync.alive(lost)
        self.assertEqual(KnowledgeDocument.objects.count(), 2)

    def test_stop_and_turns(self):
        self.write("a.txt", "SKU-42 opens at 6 bar."); self.write("b.txt", "Leave is 20 days.")
        link = self.connect("a.txt", "b.txt"); real = sync.store

        def stop(*args):
            sync.cancel(link)
            return real(*args)
        with patch("connectors.sync.store", side_effect=stop):
            self.assertEqual((self.sync(link).status, self.names()), ("cancelled", ["a.txt"]))
        with patch("connectors.sync.TURN", -1):
            run = self.sync(link)
        self.assertEqual((run.status, run.attempts), ("queued", 0))
        self.assertEqual(self.sync(link).status, "completed")

    def test_regular_sync_is_queued_once_per_interval(self):
        self.write("a.txt", "SKU-42 opens at 6 bar."); self.connect("a.txt")
        self.assertTrue(sync.process_one()); self.assertFalse(sync.process_one())
        SyncRun.objects.update(created_at=timezone.now() - timedelta(hours=2))
        self.assertTrue(sync.process_one())


class AccessTests(SourceCase):
    def setUp(self):
        super().setUp()
        self.write("a.txt", "SKU-42 opens at 6 bar. Tanaka Industrial made SKU-42.")
        self.link = self.connect("a.txt"); self.sync(self.link)
        self.doc = KnowledgeDocument.objects.get()

    def search(self):
        return ml_search.search("When does SKU-42 open?", "a")["evidence"]

    @shadow_only
    def test_a_removed_role_ends_access_everywhere_at_once(self):
        from core.request_roles import current_roles
        current_roles.set(None)  # The requests of the setup are over.
        rows = self.search(); self.assertTrue(rows)
        graph_store.retrieve("SKU-42", "a"); self.assertTrue(KnowledgeMention.objects.exists())
        access.enforce("a", ["something-else"])
        self.assertEqual((self.search(), graph_store.retrieve("SKU-42", "a")["evidence"]), ([], []))
        with self.assertRaises(ValueError):   # An answer that was being written is refused at the last check.
            reauthorize_passages([dict(r, similarity=.5) for r in rows], "a", [self.doc.pk], expected=("ollama", "test"))
        self.assertEqual(self.client.get(f"/api/knowledge/documents/{self.doc.pk}/passages/{rows[0]['chunk_id']}/").status_code, 404)
        self.assertEqual(self.sync(self.link).error_code, "not_allowed")
        access.enforce("a", ["rag-user"]); self.assertEqual(self.search(), [])   # A sync has to confirm it first.
        self.assertEqual(self.sync(self.link).status, "completed"); self.assertTrue(self.search())

    @shadow_only
    def test_the_roles_of_the_current_request_count_at_once(self):
        from core.request_roles import current_roles
        for asking, visible in ((("someone-else", ()), 1), (("a", ("rag-user",)), 1), (("a", ()), 0)):
            token = current_roles.set(asking)
            try:
                self.assertEqual(len(self.client.post("/api/knowledge/search/", {"query": "SKU-42"}, format="json").data["results"]), visible, asking)
            finally:
                current_roles.reset(token)

    def test_unclear_permission_means_no(self):
        for change in (dict(RAG_SOURCES="[]"), dict(RAG_SOURCES="not json"), dict(RAG_SOURCE_MAX_AGE_HOURS="0")):
            KnowledgeDocument.objects.update(status="ready")
            with patch.dict(os.environ, change):
                self.assertEqual(self.search(), [], change)
        KnowledgeDocument.objects.update(status="ready")
        Connection.objects.update(confirmed_at=timezone.now() - timedelta(hours=100))
        self.assertEqual(self.search(), [])

    def test_a_denied_source_withdraws_its_documents(self):
        with patch("connectors.providers.Folder.list", side_effect=Denied("access_denied")):
            self.assertEqual(self.sync(self.link).error_code, "access_denied")
        self.assertEqual((self.search(), self.names()), ([], ["a.txt"]))   # Hidden, not destroyed.

    @shadow_only
    def test_two_people_never_share_a_connection_or_its_documents(self):
        self.login("b")
        self.assertEqual(self.client.get("/api/connectors/").data["connections"], [])
        for method, path in (("get", ""), ("delete", "?documents=delete"), ("get", "files/"), ("post", "sync/"), ("post", "stop/")):
            self.assertEqual(getattr(self.client, method)(f"/api/connectors/{self.link.pk}/{path}").status_code, 404)
        self.login("c", roles=())
        self.assertEqual(self.client.get("/api/connectors/").data["available"], [])
        self.assertEqual(self.client.post("/api/connectors/", {"source": "handbook"}, format="json").status_code, 400)


class ApiTests(SourceCase):
    def test_choose_preview_sync_and_disconnect(self):
        self.write("a.txt", "SKU-42 opens at 6 bar."); self.write(".hidden.txt", "x"); self.write("tool.exe", "x")
        self.assertEqual(self.client.get("/api/connectors/").data["available"], [dict(id="handbook", name="Staff handbook", kind="folder")])
        link = self.client.post("/api/connectors/", {"source": "handbook"}, format="json").data
        path = f"/api/connectors/{link['id']}/"
        listed = self.client.get(path + "files/").data
        self.assertEqual((listed["files"], listed["complete"], KnowledgeDocument.objects.count()), ([dict(name="a.txt", size=22)], True, 0))
        self.assertEqual(self.client.post(path + "sync/").status_code, 400)
        for bad in (["../a.txt"], ["/etc/passwd"], ["a/../../b"], "a.txt", [1]):
            self.assertEqual(self.client.put(path, {"selection": bad}, format="json").status_code, 400)
        self.assertEqual(self.client.put(path, {"selection": ["a.txt"]}, format="json").status_code, 200)
        sync.process_one()
        shown = self.client.get("/api/connectors/")
        self.assertNotIn(str(self.root), json.dumps(shown.data))
        self.assertEqual(shown.data["connections"][0]["items"][0]["state"], "current")
        self.assertEqual(self.client.delete(path).status_code, 400)
        self.assertEqual(self.client.delete(path + "?documents=delete").status_code, 204)
        self.assertEqual((KnowledgeDocument.objects.count(), Connection.objects.count()), (0, 0))

    @shadow_only
    def test_keeping_documents_needs_current_access(self):
        self.write("a.txt", "SKU-42 opens at 6 bar."); link = self.connect("a.txt"); self.sync(link)
        self.login("a", roles=())
        self.client.delete(f"/api/connectors/{link.pk}/?documents=keep")
        self.assertEqual(KnowledgeDocument.objects.count(), 0)


class FolderTests(SourceCase):
    def test_nothing_outside_the_folder_can_be_read(self):
        (self.root / "secret.txt").write_text("outside")
        (self.folder / "link.txt").symlink_to(self.root / "secret.txt")
        (self.folder / "up").symlink_to(self.root, target_is_directory=True)
        self.write("ok.txt", "inside"); os.mkfifo(self.folder / "pipe.txt")
        provider = Folder(dict(path=str(self.folder)))
        self.assertEqual([e.id for e in provider.list({}).entries], ["ok.txt"])
        for name in ("link.txt", "up/secret.txt", "../secret.txt", "a/../../secret.txt", "/etc/passwd", "pipe.txt", "ok.txt\0", ""):
            with self.assertRaises(SourceError, msg=name):
                provider.read(Entry(name, "1", 1))
        self.assertEqual(provider.read(Entry("ok.txt", "1", 1)), b"inside")


class RepositoryTests(SourceCase):
    def setUp(self):
        super().setUp()
        GitHost.files, GitHost.replies, GitHost.seen, GitHost.truncated = {"docs/a.md": b"SKU-42 opens at 6 bar.", "link.md": b"docs/a.md", "x.sh": b"x"}, [], [], False
        server = ThreadingHTTPServer(("127.0.0.1", 0), GitHost)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        self.source = dict(id="docs", name="Docs", kind="repository", url=f"http://127.0.0.1:{server.server_port}", repository="acme/docs",
                           branch="main", allow=["*"], private_network=True, secret="docs_token")
        p = patch("connectors.providers._read_secret", return_value="hidden-token"); p.start(); self.addCleanup(p.stop)
        self.use(self.source)

    def test_incremental_sync_with_a_cursor(self):
        link = self.connect("docs/", source="docs")
        self.assertEqual((self.sync(link).counts, self.names()), ({"added": 1}, ["a.md"]))
        GitHost.seen.clear()
        self.assertEqual((self.sync(link).status, len(GitHost.seen)), ("completed", 1))   # One request, answered "not modified".
        GitHost.files = {"docs/b.md": GitHost.files["docs/a.md"], "docs/c.md": b"Leave is 20 days."}
        self.assertEqual(self.sync(link).counts, {"renamed": 1, "added": 1})
        GitHost.truncated, GitHost.files = True, {"docs/c.md": b"Leave is 20 days."}
        self.assertEqual((self.sync(link).error_code, self.names()), ("listing_incomplete", ["b.md", "c.md"]))
        self.assertNotIn("hidden-token", json.dumps(self.client.get("/api/connectors/").data) + str(list(SyncRun.objects.values())) + str(list(Connection.objects.values())))

    def test_a_listing_in_pages_without_an_etag(self):
        GitHost.page_size = 2; self.addCleanup(setattr, GitHost, "page_size", 0)
        GitHost.files = {f"docs/{n}.md": f"Rule {n} applies.".encode() for n in range(5)}
        link = self.connect("docs/", source="docs")
        self.assertEqual(self.sync(link).counts, {"added": 5})
        lists = [path for path, _ in GitHost.seen if "/git/trees/" in path]
        self.assertEqual((len(lists), "/main?" in lists[0], any("/main?" in p for p in lists[1:])), (3, True, False))   # Later pages ask for the same commit.
        GitHost.seen.clear()
        self.assertEqual((self.sync(link).counts, len(GitHost.seen)), ({}, 1))
        GitHost.files.pop("docs/0.md")
        with patch("connectors.providers.MAX_PAGES", 1):
            self.assertEqual(self.sync(link).error_code, "listing_incomplete")
        self.assertEqual(len(self.names()), 5)

    def test_busy_server_is_asked_again_later(self):
        link = self.connect("docs/", source="docs")
        GitHost.replies = [(429, {"Retry-After": "120"})]
        run = self.sync(link)
        self.assertEqual((run.status, run.error_code), ("queued", "source_busy"))
        self.assertGreater(run.next_attempt_at, timezone.now() + timedelta(seconds=100))
        self.assertFalse(sync.process_one())
        self.assertEqual(self.sync(link).status, "completed")

    def test_redirects_and_unexpected_addresses_are_refused(self):
        provider = Repository(self.source)
        GitHost.replies = [(302, {"Location": "http://169.254.169.254/"})]
        with self.assertRaisesRegex(SourceError, "redirect_refused"):
            provider.list({})
        GitHost.seen.clear()
        for change in (dict(url="http://git.example.com", private_network=False), dict(url="https://user:pw@git.example.com"), dict(url="file:///etc"), dict(repository="../../x")):
            with self.assertRaisesRegex(SourceError, "source_misconfigured"):
                Repository({**self.source, **change})
        with self.assertRaisesRegex(SourceError, "address_not_allowed"):
            Repository({**self.source, "url": "https://127.0.0.1", "private_network": False}).list({})
        with self.assertRaisesRegex(SourceError, "address_not_allowed"):
            Repository({**self.source, "url": "http://169.254.169.254"}).list({})
        self.assertEqual(GitHost.seen, [])

    def test_revoked_token_hides_documents_and_wrong_content_is_not_stored(self):
        link = self.connect("docs/", source="docs"); self.sync(link)
        GitHost.replies = [(401, {})]
        self.assertEqual((self.sync(link).error_code, self.names(status="withdrawn")), ("access_denied", ["a.md"]))
        with self.assertRaises(Temporary):
            with patch.object(Repository, "_get", return_value=({"content": base64.b64encode(b"other").decode()}, "")):
                Repository(self.source).read(Entry("docs/a.md", "0" * 40, 1))
