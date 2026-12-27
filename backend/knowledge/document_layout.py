"""Tables, scanned pages and pictures: runs layout_worker.py with strict limits and turns its answer into passages."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

_PREVIEWS = threading.BoundedSemaphore(2)
WORKER = Path(__file__).with_name("layout_worker.py")
PICTURES = (".png", ".jpg", ".jpeg")
LANGUAGES = ("eng", "chi_sim", "jpn", "kor")
MEMORY = 2_500_000_000
SURE = 60    # Recognised words below this are shown but never used as facts.


def enabled():
    return os.getenv("RAG_DOCUMENT_LAYOUT", "1") == "1"


def settings():
    allowed = [l for l in os.getenv("RAG_OCR_LANGUAGES", ",".join(LANGUAGES)).replace("+", ",").split(",") if l.strip() in LANGUAGES]
    seconds, scans = int(os.getenv("RAG_LAYOUT_SECONDS", "120")), int(os.getenv("RAG_OCR_PAGES", "20"))
    if not 5 <= seconds <= 600 or not 0 <= scans <= 100:
        raise ValueError("RAG_LAYOUT_SECONDS must be 5-600 and RAG_OCR_PAGES 0-100")
    return dict(memory=MEMORY, seconds=seconds, pages=100, scans=scans, languages=allowed or ["eng"])


def _run(binary, options):
    # A clean environment: no database password or key reaches the process that opens the file.
    try:
        done = subprocess.run([sys.executable, "-I", str(WORKER), json.dumps(options)], input=binary, capture_output=True,
                              timeout=options["seconds"] + 10, env={"PATH": os.environ.get("PATH", ""), "LC_ALL": "C.UTF-8"})
    except subprocess.TimeoutExpired:
        raise ValueError("Reading this file took too long. Split it into smaller files.") from None
    if done.returncode:
        raise ValueError("This file could not be read safely. It may be damaged or too complex.")
    return done.stdout


def read(filename, binary):
    """Blocks of a PDF or picture. Raises ValueError with a message for the person who uploaded it."""
    kind = "image" if Path(filename).suffix.lower() in PICTURES else "pdf"
    answer = json.loads(_run(binary, dict(settings(), kind=kind)))
    if "error" in answer:
        raise ValueError(answer["error"])
    return answer["blocks"]


def preview(filename, binary, page, box=None, turned=0):
    kind = "image" if Path(filename).suffix.lower() in PICTURES else "pdf"
    if not _PREVIEWS.acquire(timeout=10):
        raise ValueError("Too many pages are being shown right now.")
    try:
        result = _run(binary, dict(settings(), seconds=30, kind=kind, preview=dict(page=page, box=box, turned=turned)))
    finally:
        _PREVIEWS.release()
    if not result.startswith(b"PNG"):
        raise ValueError(json.loads(result)["error"])
    return result[3:]


def row_text(headers, cells):
    return "; ".join(f"{h}: {c}" for h, c in zip(headers, cells) if h and c)


def pages(filename, binary, native):
    """Merge layout with the ordinary page text: [(page, text, metadata)].

    native is [(page, text)] from the ordinary reader; pages without tables or scans keep it unchanged.
    """
    blocks = read(filename, binary)
    changed = {b["page"] for b in blocks}
    result = [(page, text, {}) for page, text in native if page not in changed]
    for b in blocks:
        where = {k: b[k] for k in ("method", "language", "turned", "box") if b.get(k)}
        if b["kind"] == "row":
            source = dict(kind="table_row", table=b["table"], row=b["row"], headers=[h[:200] for h in b["headers"]],
                          cells=[c[:200] for c in b["cells"]], **where)
            if b["continued"]:
                source["continued"] = True
            doubtful = [i for i, sure in enumerate(b["sure"]) if sure < SURE]
            if doubtful:
                source["doubtful_cells"] = doubtful
            result.append((b["page"], row_text(b["headers"], b["cells"]), {"source": source}))
        elif b["kind"] == "page":
            result.append((b["page"], b["text"], {}))
        elif b["text"].strip():
            source = dict(kind="scan", confidence=b["confidence"], **where)
            if b.get("doubtful"):
                source["doubtful"] = b["doubtful"]
            result.append((b["page"], b["text"], {"source": source}))
    # One sure word or longer text is enough; stray marks read out of a blurred picture are not.
    if Path(filename).suffix.lower() in PICTURES and not any(b["kind"] == "row" or b.get("confidence", 100) >= SURE or sum(c.isalnum() for c in b["text"]) >= 12 for b in blocks):
        raise ValueError("No text could be read in this picture. Try a sharper or larger one.")
    return sorted(result, key=lambda r: r[0] or 0)
