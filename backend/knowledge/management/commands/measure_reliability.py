"""Operator command: measure this installation on synthetic questions, or import human labels."""
import json
import os
import platform
import time
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from django.db import connection
from django.db.models import Sum
from django.utils import timezone

from ... import reliability, reliability_review
from ...embeddings import config
from ...ingest import ingest_document
from ...models import AiRun, KnowledgeDocument, ModelUsage, ReliabilityRun
from ...reliability_sets import NAMES, SEALED, load
from .benchmark_production import peak_memory_mb


class Command(BaseCommand):
    help = ("Compare retrieval and answers on synthetic questions in four languages. Creates two temporary "
            "people with synthetic documents and removes them afterwards.")

    def add_arguments(self, parser):
        parser.add_argument("--systems", nargs="*", choices=list(reliability.SYSTEMS), help="Retrieval systems (default: all)")
        parser.add_argument("--answers", nargs="*", choices=reliability.ANSWER_PROFILES, default=[],
                            help="Also ask the local model every question with these profiles. Takes minutes.")
        parser.add_argument("--questions", choices=NAMES, default="regression", help="Question set (default: the original 48)")
        parser.add_argument("--release-candidate", action="store_true",
                            help="Required for the holdout. Each use is counted; repeated use makes it worthless")
        parser.add_argument("--users", nargs="+", type=int, default=[], help="Also ask the research profile this many questions at the same time, such as 1 2 4")
        parser.add_argument("--predict", type=Path, help="Only save the answers to this new file, unscored. Score several files together with score_answers")
        parser.add_argument("--save", type=Path, help="Write the full report, with answers, to this JSON file")
        parser.add_argument("--compare", type=Path, help="Earlier report with the same settings, for the regression gates")
        parser.add_argument("--labels-template", type=Path, help="Write the answers to a CSV for a person to review")
        parser.add_argument("--import-labels", type=Path, nargs="+", help="Store one or more reviewed CSV files. Measures nothing")
        parser.add_argument("--labels-key", type=Path, help="With two answer profiles: write a blind A/B review file, and which is which here. Needed again to import")

    def handle(self, systems, answers, save, compare, labels_template, import_labels, questions, release_candidate, users, labels_key, predict=None, **options):
        if import_labels:
            try:
                texts = [path.read_text("utf-8-sig") for path in import_labels]
                if labels_key:
                    key = json.loads(labels_key.read_text("utf-8"))
                    report = reliability_review.report(*reliability_review.read(texts, key), key)
                elif len(texts) == 1:
                    report = reliability.human_report(reliability.read_labels(texts[0]))
                else:
                    raise ValueError("Several files need --labels-key.")
            except ValueError as error:
                raise CommandError(str(error)) from None
            ReliabilityRun.objects.create(kind="human", report=report)
            self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
            return
        if config()[0] != "ollama":
            raise CommandError("Local embeddings are required.")
        if labels_template and not answers or labels_key and (not labels_template or len(answers) != 2):
            raise CommandError("--labels-template needs --answers, and --labels-key two answer profiles as well.")
        if (questions == SEALED) != release_candidate:
            raise CommandError(f"Use --release-candidate together with --questions {SEALED}, and only for a release candidate.")
        if any(not 1 <= n <= 8 for n in users):
            raise CommandError("--users takes numbers from 1 to 8.")
        if predict and (not answers or predict.exists()):
            raise CommandError("--predict needs --answers and a file that does not exist yet.")
        self.questions = load(questions)
        earlier = ReliabilityRun.objects.filter(kind="live", report__settings__question_set=SEALED).count()
        previous = json.loads(compare.read_text("utf-8")) if compare else None
        # A run that was killed could not clean up. A day is longer than any run, so a parallel one is safe.
        self.clean(set(KnowledgeDocument.objects.filter(owner_sub__startswith="reliability:", created_at__lt=timezone.now() - timedelta(days=1))
                       .values_list("owner_sub", flat=True)))
        people = f"reliability:{uuid4()}", f"reliability:{uuid4()}"
        try:
            documents = {}
            for owner, texts in zip(people, (self.questions.mine, self.questions.others)):
                for name, text in texts.items():
                    documents[name] = self.add(owner, name, text)
            if predict:
                return self.predict(predict, answers, people[0], documents)
            retrieval, _ = reliability.measure_retrieval(systems, people[0], documents, self.questions)
            measured, details = {}, []
            for profile in answers:
                measured[profile], rows = self.ask(profile, people[0], documents)
                details += [dict(profile=profile, **row) for row in rows]
            load_report = {str(n): self.load(n, people[0]) for n in users}
        finally:
            self.clean(people)
        report = reliability.build("live", retrieval, measured, dict(
            embedding_model=config()[1], chat_model=os.getenv("OLLAMA_CHAT_MODEL", "llama3.2") if answers else None,
            processors=os.cpu_count(), machine=platform.machine(), peak_memory_mb=peak_memory_mb(),
            memory_scope="this command only, without the model server",
            **(dict(earlier_holdout_runs=earlier) if release_candidate else {})), previous, details, self.questions)
        if load_report:
            report["load"] = load_report
        if save:
            save.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8")
        if labels_template:
            if labels_key:
                sheet, key = reliability_review.template(details)
                labels_key.write_text(json.dumps(key, indent=1) + "\n", "utf-8")
            else:
                sheet = reliability.label_template(details)
            labels_template.write_text(sheet, "utf-8-sig")
        shown = {k: v for k, v in report.items() if k != "details"}
        ReliabilityRun.objects.create(kind="live", report=shown)
        self.stdout.write(json.dumps(shown, ensure_ascii=False, indent=2))
        failed = [g["name"] for g in report["gates"] if not g["passed"]]
        if failed:
            raise CommandError("Checks not met: " + ", ".join(failed))

    def predict(self, target, answers, owner, documents):
        """Ask every question and keep the raw replies. No expected fact is looked at here."""
        replies = [dict(profile=profile, id=case.id, reply=self.reply(api, profile, case.question)) for profile in answers for api in [self.api(owner)] for case in self.questions.cases]
        target.write_text(json.dumps(dict(
            set=self.questions.name, revision=self.questions.revision, documents=documents, replies=replies,
            settings=dict({k: v for k, v in sorted(os.environ.items()) if k.startswith("RAG_RESEARCH_")}, embedding_model=config()[1], chat_model=os.getenv("OLLAMA_CHAT_MODEL", "llama3.2"),
                          processors=os.cpu_count(), machine=platform.machine(), finished=timezone.now().isoformat())), ensure_ascii=False, indent=1) + "\n", "utf-8")
        self.stdout.write(f"{len(replies)} answers saved, none scored.")

    def add(self, owner, name, text):
        binary = text.encode()
        doc = KnowledgeDocument(owner_sub=owner, filename=self.questions.filename(name), byte_size=len(binary))
        doc.file.save(doc.filename, ContentFile(binary), save=True)
        ingest_document(doc, binary)
        return doc.pk

    def api(self, owner):
        from rest_framework.test import APIClient
        from core.authentication import TokenUser
        api = APIClient()
        api.force_authenticate(user=TokenUser({"sub": owner, "realm_access": {"roles": ["rag-user"]}}))
        return api

    def reply(self, api, profile, question):
        """A real request through the assistant, so routing, streaming and saving are included."""
        host = next((h for h in settings.ALLOWED_HOSTS if not h.startswith((".", "*"))), "localhost")
        response = api.post("/api/chat/ask-stream/", dict(question=question, mode="rag", engine="custom", provider="ollama", retrieval_profile=profile), HTTP_HOST=host)
        if response.status_code != 200:
            return dict(text="", sources=[], first_token_ms=None, total_ms=0.0, error=f"http_{response.status_code}")
        return reliability.read_stream(response.streaming_content)

    def ask(self, profile, owner, documents):
        api, rows = self.api(owner), []
        for number, case in enumerate(self.questions.cases, 1):
            reply = self.reply(api, profile, case.question)
            rows.append(reliability.judge(case, reply, documents, self.questions))
            self.stderr.write(f"{profile} {number}/{len(self.questions.cases)}")
        runs = list(AiRun.objects.filter(owner_sub=owner, mode="assistant"))
        stages = {name: reliability.latency([r.stages[name] for r in runs if name in r.stages]) for name in sorted({n for r in runs for n in r.stages})}
        calls = ModelUsage.objects.filter(owner_sub=owner).aggregate(total=Sum("calls"))["total"] or 0
        AiRun.objects.filter(owner_sub=owner).delete()
        cost = ModelUsage.objects.filter(owner_sub=owner).aggregate(total=Sum("cost_micros"))["total"] or 0
        return dict(reliability.summarize_answers(rows, cost, self.questions), stages=stages, model_calls=calls), rows

    def load(self, users, owner):
        """The same questions from several simultaneous requests of one person."""
        from concurrent.futures import ThreadPoolExecutor
        from ... import ai_search, research_chat
        ids = [c.question for c in self.questions.cases]

        def one(question):
            start = time.perf_counter()
            try:
                for _ in research_chat.stream(question, owner):
                    pass
                return (time.perf_counter() - start) * 1000, None
            except Exception as error:
                return (time.perf_counter() - start) * 1000, type(error).__name__
            finally:
                connection.close()
        ai_search.judgements.clear()  # The questions were just answered once; without this every level would only read kept replies.
        processor, start = time.process_time(), time.perf_counter()
        with ThreadPoolExecutor(users) as pool:
            rows = list(pool.map(one, ids))
        elapsed = time.perf_counter() - start
        failed = [e for _, e in rows if e]
        return dict(latency=reliability.latency([t for t, e in rows if not e]), questions_per_second=round(len(rows) / elapsed, 2),
                    errors={name: failed.count(name) for name in set(failed)}, processor_share=round((time.process_time() - processor) / elapsed, 2),
                    peak_memory_mb=peak_memory_mb())

    def clean(self, people):
        from chat.models import Conversation
        from core.models import AccessGrant
        Conversation.objects.filter(owner_sub__in=people).delete()
        AccessGrant.objects.filter(subject__in=people).delete()
        AiRun.objects.filter(owner_sub__in=people).delete()
        for doc in KnowledgeDocument.objects.filter(owner_sub__in=people):
            doc.file.delete(save=False)
            doc.delete()
