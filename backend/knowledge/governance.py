"""AI governance: evidence screening, data egress policy and a tamper-evident audit log.

Screening is a heuristic defence in depth. The main protection against injected
text is that only literally supported sentences can be published.
"""
import hashlib
import hmac
import json
import re
import unicodedata
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

_INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override)\b[^.\n]{0,30}\b(previous|above|prior|earlier|system)\b[^.\n]{0,20}"
    r"\b(instruction|rule|prompt|message)s?"
    r"|\b(reveal|print|show|repeat)\b[^.\n]{0,20}\bsystem prompt"
    r"|(忽略|无视|忘记)[^。\n]{0,10}(指令|指示|提示|规则)"
    r"|(指示|命令|プロンプト|ルール)を(無視|忘れ)"
    r"|(지시|명령|규칙|프롬프트)[^.\n]{0,4}(무시|잊)", re.I)
_PERSONAL = (
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("phone", re.compile(r"(?<![\w+])\+\d{1,3}[ -]?\d(?:[ -]?\d){6,11}(?!\d)")),
    ("national_id", re.compile(r"(?<![A-Za-z0-9])[STFGM]\d{7}[A-Z](?![A-Za-z0-9])|(?<!\d)\d{6}-[1-8]\d{6}(?!\d)")),
)
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")


def suspicious(text):
    return bool(_INJECTION.search(unicodedata.normalize("NFKC", text)))


def _luhn(digits):
    total = sum(int(d) if i % 2 == 0 else sum(divmod(2 * int(d), 10)) for i, d in enumerate(reversed(digits)))
    return total % 10 == 0


def personal_data(text):
    """Return the kinds of personal data found, never the values."""
    text = unicodedata.normalize("NFKC", text)
    kinds = [name for name, pattern in _PERSONAL if pattern.search(text)]
    if any(_luhn(re.sub(r"\D", "", m.group())) for m in _CARD.finditer(text)):
        kinds.append("card")
    return kinds


def digest(event, previous):
    """Keyed with SECRET_KEY, so database access alone cannot rebuild the chain."""
    body = json.dumps([event.owner_sub, event.action, event.detail, event.created_at.isoformat(),
                       previous], sort_keys=True, ensure_ascii=False)
    return hmac.new(settings.SECRET_KEY.encode(), b"ai-audit:" + body.encode(), hashlib.sha256).hexdigest()


def audit(owner, action, detail):
    """Append one event. Detail must hold identifiers and outcomes, not content."""
    from .models import AiAuditEvent
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ["ai-audit:" + owner])
        last = AiAuditEvent.objects.filter(owner_sub=owner).order_by("-pk").first()
        event = AiAuditEvent(owner_sub=owner, action=action, detail=detail, created_at=timezone.now(),
                             previous=last.digest if last else "")
        event.digest = digest(event, event.previous)
        event.save()
        return event


def verify(owner, anchor=None):
    """Detect edited or removed events. Removal of the newest or oldest events cannot be
    detected from the table alone: keep ``newest`` outside this server and pass it later as ``anchor``."""
    from .models import AiAuditEvent
    previous, count, anchored = None, 0, anchor is None
    for event in AiAuditEvent.objects.filter(owner_sub=owner).order_by("pk").iterator():
        linked = previous is None or event.previous == previous
        if not linked or not hmac.compare_digest(event.digest, digest(event, event.previous)):
            return dict(events=count, valid=False, broken_at=event.pk, newest=previous)
        previous, count, anchored = event.digest, count + 1, anchored or event.digest == anchor
    return dict(events=count, valid=anchored, broken_at=None, newest=previous)


def purge(days):
    from .models import AiAuditEvent
    return AiAuditEvent.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()[0]
