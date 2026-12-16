"""Local-only metadata recording; never receives user content."""
import logging
from datetime import datetime, timezone
from time import perf_counter
from .privacy import sanitize_metadata, sanitize_nodes
from .models import Execution

logger = logging.getLogger(__name__)

def record(owner, source, started, clock, metadata, nodes=()):
    try:
        ended = datetime.now(timezone.utc)
        safe = sanitize_metadata({**metadata, "duration_ms": (perf_counter()-clock)*1000})
        Execution.objects.create(owner_sub=owner, source=source, started_at=started,
                                 ended_at=ended, metadata=safe, nodes=sanitize_nodes(nodes))
    except Exception:
        logger.warning("Local observability recording failed")
