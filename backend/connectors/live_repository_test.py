"""The repository adapter against a real, disposable Gitea server. Not part of CI, which has no network.

    docker run -d --rm --name ragtest-gitea -p 127.0.0.1:3300:3000 -e GITEA__security__INSTALL_LOCK=true gitea/gitea:1.24
    docker exec -u git ragtest-gitea gitea admin user create --username tester --password <any> --email tester@example.test --admin
    RAG_TEST_GITEA=http://127.0.0.1:3300 RAG_TEST_GITEA_PASSWORD=<the same> python manage.py test connectors.live_repository_test

Use an empty test server only: the test creates and deletes repositories.
"""
import base64
import os
from unittest import skipUnless
from unittest.mock import patch

import requests
from django.utils import timezone

from knowledge.models import KnowledgeChunk, KnowledgeDocument

from . import sync
from .connectors_test import SourceCase
from .models import Connection, SyncRun

SERVER, PASSWORD = os.getenv("RAG_TEST_GITEA", ""), os.getenv("RAG_TEST_GITEA_PASSWORD", "")


@skipUnless(SERVER and PASSWORD, "needs a disposable Gitea server")
class LiveRepositoryTests(SourceCase):
    def api(self, method, path, **data):
        with requests.Session() as session:
            session.trust_env = False
            reply = session.request(method, f"{SERVER}/api/v1/{path}", json=data or None, auth=("tester", PASSWORD), timeout=20)
        self.assertLess(reply.status_code, 300, reply.text[:200])
        return reply.json() if reply.content else {}

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: self.api("DELETE", "repos/tester/handbook"))
        self.api("POST", "user/repos", name="handbook", private=True, auto_init=True, default_branch="main")
        self.change(create={"travel.md": "The travel allowance is SGD 95.", "rules/parking.md": "Parking costs SGD 4.", "notes.txt": "The office closes at 18:00."})
        name = f"docs-{timezone.now().timestamp()}"
        self.token = self.api("POST", "users/tester/tokens", name=name, scopes=["read:repository"])["sha1"]
        self.addCleanup(lambda: requests.delete(f"{SERVER}/api/v1/users/tester/tokens/{name}", auth=("tester", PASSWORD), timeout=20, proxies={"http": None}))
        secret = patch("connectors.providers._read_secret", side_effect=lambda _: self.token); secret.start(); self.addCleanup(secret.stop)
        proxy = patch.dict(os.environ, NO_PROXY="127.0.0.1,localhost"); proxy.start(); self.addCleanup(proxy.stop)
        self.source = dict(id="docs", name="Docs", kind="repository", url=SERVER + "/api/v1", repository="tester/handbook", branch="main",
                           private_network=True, secret="docs_token", allow=["rag-user"])
        self.use(self.source)
        self.connection = Connection.objects.create(owner_sub="a", source="docs", selection=["travel.md", "notes.txt", "rules/"], owner_roles=["rag-user"])

    def change(self, create=None, update=None, delete=(), rename=None):
        shas = {r["path"]: r["sha"] for r in self.api("GET", "repos/tester/handbook/git/trees/main?recursive=1")["tree"]}
        encode = lambda text: base64.b64encode(text.encode()).decode()
        files = [dict(operation="create", path=p, content=encode(t)) for p, t in (create or {}).items()]
        files += [dict(operation="update", path=p, sha=shas[p], content=encode(t)) for p, t in (update or {}).items()]
        files += [dict(operation="delete", path=p, sha=shas[p]) for p in delete]
        files += [dict(operation="update", path=new, from_path=old, sha=shas[old], content=encode(text)) for old, (new, text) in (rename or {}).items()]
        self.api("POST", "repos/tester/handbook/contents", branch="main", message="change", files=files)

    def run_sync(self):
        SyncRun.objects.filter(connection=self.connection, status__in=("queued", "running")).delete()
        run = SyncRun.objects.create(connection=self.connection, next_attempt_at=timezone.now())
        sync.process_one()
        run.refresh_from_db()
        return run

    def names(self, **filters):
        return set(KnowledgeDocument.objects.filter(owner_sub="a", **filters).values_list("filename", flat=True))

    def test_from_the_first_copy_to_lost_access(self):
        self.assertEqual(self.run_sync().status, "completed")
        self.assertEqual(KnowledgeDocument.objects.filter(status="ready").count(), 3)
        kept = KnowledgeDocument.objects.get(chunks__text__contains="18:00").pk
        with patch("connectors.sync.ingest_document", side_effect=AssertionError("read again")):
            self.assertEqual((self.run_sync().status, self.run_sync().counts), ("completed", {}))      # Same commit, no work.

        self.change(update={"travel.md": "The travel allowance is SGD 120."}, delete=["rules/parking.md"], rename={"notes.txt": ("rules/hours.txt", "The office closes at 18:00.")})
        run = self.run_sync()
        self.assertEqual((run.status, run.counts), ("completed", dict(updated=1, renamed=1, removed=1)))
        self.assertEqual(KnowledgeDocument.objects.get(chunks__text__contains="18:00").pk, kept)
        self.assertFalse(KnowledgeChunk.objects.filter(text__contains="SGD 95").exists())

        self.use(dict(self.source, url="http://127.0.0.1:9/api/v1"))                                       # The server is away.
        run = self.run_sync()
        self.assertEqual((run.status, run.error_code, KnowledgeDocument.objects.filter(status="ready").count()), ("queued", "source_unavailable", 2))
        self.use(self.source)                                                                              # And back, with a change nobody saw.
        self.change(create={"rules/visitors.md": "Visitors sign in at the front desk."})
        self.assertEqual((self.run_sync().status, KnowledgeDocument.objects.count(), KnowledgeChunk.objects.count()), ("completed", 3, 3))

        self.token = "0" * 40                                                                              # The token was withdrawn.
        run = self.run_sync()
        self.assertEqual((run.status, run.error_code, self.names(status="ready")), ("failed", "access_denied", set()))

    def test_a_listing_in_pages(self):
        self.change(create={f"rules/rule-{n:03}.md": f"Rule number {n} applies." for n in range(40)})
        real = requests.get
        pages = []

        def small_pages(url, **options):
            if "/git/trees/" in url:
                pages.append(url); url += "&per_page=9"
            return real(url, **options)
        with patch("connectors.providers.requests.get", small_pages):
            run = self.run_sync()
        self.assertEqual((run.status, run.counts["added"]), ("completed", 43))
        self.assertEqual(len(pages), 5)
        self.assertNotIn("main", pages[1])
        with patch("connectors.providers.requests.get", small_pages), patch("connectors.providers.MAX_PAGES", 2):
            self.change(delete=["travel.md"])
            run = self.run_sync()
        self.assertEqual(KnowledgeDocument.objects.count(), 43)            # An incomplete listing never deletes.
