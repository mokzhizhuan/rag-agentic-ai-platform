"""Reads page layout, tables and scanned pages in a separate, limited process.

Started by document_layout.py with the file on standard input; writes JSON or a PNG to
standard output. It opens no other file, no network connection and runs one program:
the local tesseract. Recognised text is never logged.
"""
import csv
import io
import json
import re
import resource
import subprocess
import sys
from math import sqrt

MIN_NATIVE = 40          # Letters and digits; a page with fewer is treated as a scan.
MAX_PIXELS = 24_000_000
MAX_TABLES = 200
SCRIPTS = {"Latin": "eng", "Han": "chi_sim", "Japanese": "jpn", "Korean": "kor", "Hangul": "kor", "Hiragana": "jpn", "Katakana": "jpn"}
_CJK = "一-鿿ぁ-ヿ가-힣々〇"


class Unreadable(Exception):
    """A message that is safe to show to the person who uploaded the file."""


def tidy(text):
    return " ".join(str(text or "").replace("\x00", "").split())


def names_columns(row):
    filled = [c for c in row if c]
    return len(filled) >= 2 and not any(re.fullmatch(r"[\d.,%:/\- ]+", c) for c in filled)


def shape(rows):
    """Resolve merged cells and headers. A None cell is covered by the one to its left, or above."""
    grid = []
    for number, row in enumerate(rows):
        cells = []
        for column, cell in enumerate(row):
            if cell is None:
                left = cells[-1] if cells else ""
                above = grid[-1][column] if grid and column < len(grid[-1]) else ""
                cell = left if number == 0 and left else above or left
            cells.append(tidy(cell))
        grid.append(cells)
    headers, start = None, 0
    if grid and names_columns(grid[0]):
        headers, start = grid[0], 1
        merged = any(c is None for c in rows[0]) and len(grid) > 2 and names_columns(grid[1])
        if merged:
            headers = [a if a == b or not b else f"{a} {b}".strip() for a, b in zip(grid[0], grid[1])]
            start = 2
    return headers, grid[start:], start


# ---- scanned pages

def tesseract(image, *options):
    stream = io.BytesIO()
    image.save(stream, "PNG")
    done = subprocess.run(["tesseract", "stdin", "stdout", *options], input=stream.getvalue(), capture_output=True,
                          timeout=60, env={"PATH": "/usr/local/bin:/usr/bin:/bin", "OMP_THREAD_LIMIT": "1", "LC_ALL": "C.UTF-8"})
    if done.returncode:
        raise Unreadable("Text recognition failed for this page.")
    return done.stdout.decode("utf-8", "replace")


def installed():
    try:
        listed = subprocess.run(["tesseract", "--list-langs"], capture_output=True, timeout=10, text=True)
    except OSError:
        raise Unreadable("This page is a scan, and text recognition is not installed on this server. "
                         "An operator can add the tesseract-ocr package.") from None
    return set(listed.stdout.split("\n")[1:]) - {""}


def orient(image, packs, allowed):
    """Turn the page upright and choose its language pack."""
    languages = [l for l in allowed if l in packs]
    try:
        found = tesseract(image, "--psm", "0")
    except (Unreadable, subprocess.TimeoutExpired):
        found = ""
    turn = re.search(r"Rotate: (\d+)", found)
    sure = re.search(r"Orientation confidence: ([\d.]+)", found)
    if turn and int(turn.group(1)) and sure and float(sure.group(1)) >= 1:
        image = image.rotate(-int(turn.group(1)), expand=True, fillcolor=255)
    else:
        turn = None
    script = re.search(r"Script: (\w+)", found)
    wanted = SCRIPTS.get(script.group(1)) if script else None
    if wanted and wanted not in packs:
        raise Unreadable(f"This page needs the {wanted} text recognition language, which is not installed. "
                         f"An operator can add the tesseract-ocr-{wanted.replace('_', '-')} package.")
    if wanted and wanted in languages:
        # Han characters are used in Japanese too, so both are tried when both are allowed.
        languages = [wanted] + [l for l in ("jpn",) if wanted == "chi_sim" and l in languages] + (["eng"] if wanted != "eng" and "eng" in packs else [])
    if not languages:
        raise Unreadable("No text recognition language is installed. An operator can add the tesseract-ocr-eng package.")
    return image, languages, int(turn.group(1)) if turn else 0


def words(image, languages, mode):
    rows = csv.DictReader(io.StringIO(tesseract(image, "-l", "+".join(languages), "--psm", *mode.split(), "tsv")), delimiter="\t", quoting=csv.QUOTE_NONE)
    found = []
    for r in rows:
        text = (r.get("text") or "").strip()
        if r["level"] == "5" and text and float(r["conf"]) >= 0:
            x, y, w, h = (int(r[k]) for k in ("left", "top", "width", "height"))
            found.append(dict(text=text, conf=float(r["conf"]), box=(x, y, x + w, y + h), line=(int(r["block_num"]), int(r["par_num"]), int(r["line_num"]))))
    return found


def score(found):
    return sum(w["conf"] * len(w["text"]) for w in found) / max(1, sum(len(w["text"]) for w in found))


def recognise(image, languages, mode):
    """Chinese and Japanese share characters; keep the reading the recogniser is surer about."""
    if {"chi_sim", "jpn"} <= set(languages):
        rest = [l for l in languages if l == "eng"]
        options = [(words(image, [l, *rest], mode), l) for l in ("chi_sim", "jpn")]
        found, language = max(options, key=lambda o: score(o[0]))
        return found, language
    return words(image, languages, mode), languages[0]


def in_order(found):
    """Words of a cell line by line, left to right."""
    lines = []
    for w in sorted(found, key=lambda w: w["box"][1] + w["box"][3]):
        middle = (w["box"][1] + w["box"][3]) / 2
        if lines and abs(middle - lines[-1][0]) < (w["box"][3] - w["box"][1]) * .6:
            lines[-1][1].append(w)
        else:
            lines.append((middle, [w]))
    return [w for _, line in lines for w in sorted(line, key=lambda w: w["box"][0])]


def join(found):
    """Chinese and Japanese have no spaces; in Korean the recogniser adds some that the page does not have."""
    text = ""
    for before, w in zip([None, *found], found):
        gap = before is not None and " "
        if gap and re.search(rf"[{_CJK}]", before["text"] + w["text"]):
            tall = max(w["box"][3] - w["box"][1], before["box"][3] - before["box"][1])
            same_line = w["box"][1] < before["box"][3]
            korean = re.search(r"[가-힣]", before["text"] + w["text"])
            gap = " " if korean and (not same_line or w["box"][0] - before["box"][2] > tall * .22) else ""
        text += (gap or "") + w["text"]
    return tidy(text)


def codes_again(image, found, language):
    """Latin codes such as BX-41 are often misread by a Chinese, Japanese or Korean pack."""
    for w in found if language != "eng" else ():
        if re.search(r"\d", w["text"]) and "-" in w["text"] and not re.search(rf"[{_CJK}]", w["text"]):
            x0, y0, x1, y1 = w["box"]
            crop = image.crop((x0 - 8, y0 - 8, x1 + 8, y1 + 8))
            again = words(crop.resize((crop.width * 2, crop.height * 2)), ["eng"], "7")
            if len(again) == 1 and re.fullmatch(r"[A-Z]{1,6}-?\d+[.,。]?", again[0]["text"]) and again[0]["conf"] >= 60:
                w.update(text=again[0]["text"], conf=again[0]["conf"])
    return found


def runs(flags, least):
    """Middle of every stretch of True values, joining gaps of a few pixels."""
    found, start, last = [], None, None
    for i, on in enumerate(flags):
        if on:
            start = i if start is None else start
            last = i
        elif start is not None and i - last > least:
            found.append((start + last) // 2)
            start = None
    if start is not None:
        found.append((start + last) // 2)
    return found


def grid_of(image):
    """Ruling lines of the largest table on a page: (xs, ys, dark pixels), or None."""
    import numpy as np
    dark = np.asarray(image) < 140
    height, width = dark.shape

    def longest(lines):
        """Longest dark run in each row, allowing one-pixel breaks."""
        best = np.zeros(lines.shape[0], dtype=np.int32)
        current = np.zeros(lines.shape[0], dtype=np.int32)
        for column in lines.T:
            current = (current + 1) * column
            np.maximum(best, current, out=best)
        return best
    ys = runs(longest(dark) > width * .25, 3)
    if len(ys) < 3:
        return None
    xs = runs(longest(dark[ys[0]:ys[-1] + 1].T) > (ys[-1] - ys[0]) * .3, 3)
    return (xs, ys, dark) if len(xs) >= 3 else None


def scanned_table(image, grid, languages):
    """Cells of a ruled table on a scan, with a confidence for each."""
    from PIL import ImageDraw
    xs, ys, dark = grid
    clean = image.copy()
    pen = ImageDraw.Draw(clean)
    for y in ys:
        pen.rectangle((xs[0] - 4, y - 4, xs[-1] + 4, y + 4), fill=255)
    for x in xs:
        pen.rectangle((x - 4, ys[0] - 4, x + 4, ys[-1] + 4), fill=255)
    region = clean.crop((xs[0], ys[0], xs[-1], ys[-1]))
    # One reading per cell column keeps neighbouring columns apart.
    rows = [[None] * (len(xs) - 1) for _ in ys[1:]]
    certain = [[None] * (len(xs) - 1) for _ in ys[1:]]
    found, language = recognise(region, languages, "11")
    placed = {}
    for w in found:
        cx, cy = (w["box"][0] + w["box"][2]) / 2 + xs[0], (w["box"][1] + w["box"][3]) / 2 + ys[0]
        column = next((i for i in range(len(xs) - 1) if xs[i] <= cx < xs[i + 1]), None)
        row = next((i for i in range(len(ys) - 1) if ys[i] <= cy < ys[i + 1]), None)
        if row is not None and column is not None:
            placed.setdefault((row, column), []).append(w)
    for r in range(len(ys) - 1):
        for c in range(len(xs) - 1):
            top, bottom = ys[r] + 6, ys[r + 1] - 6
            side = dark[top:bottom, max(0, xs[c] - 3):xs[c] + 4].any(axis=1).mean() if bottom > top else 1
            roof = dark[max(0, ys[r] - 3):ys[r] + 4, xs[c] + 6:xs[c + 1] - 6].any(axis=0).mean()
            here = in_order(placed.get((r, c), []))
            if not here and (c and side < .5 or r and roof < .5):
                continue  # Merged with a neighbour.
            text = join(here)
            if not text or min((w["conf"] for w in here), default=0) < 80:
                # Read a doubtful cell again on its own, enlarged.
                cell = clean.crop((xs[c] + 5, ys[r] + 5, xs[c + 1] - 5, ys[r + 1] - 5))
                if cell.width > 8 and cell.height > 8 and (dark[ys[r] + 6:ys[r + 1] - 6, xs[c] + 6:xs[c + 1] - 6]).any():
                    cell = cell.resize((cell.width * 2, cell.height * 2))
                    again = words(cell, [language, *(["eng"] if "eng" in languages and language != "eng" else [])], "7")
                    if again and (not here or score(again) > score(here)):
                        here, text = again, join(again)
            rows[r][c], certain[r][c] = text, round(min((w["conf"] for w in here), default=0 if text else 100))
    for c in range(len(xs) - 1):
        # A single odd value in a column of numbers is usually a misread digit, never trusted as it is.
        filled = [r for r in range(1, len(rows)) if rows[r][c]]
        odd = [r for r in filled if not re.fullmatch(r"[\d.,%\- ]+", rows[r][c])]
        if len(filled) >= 3 and len(odd) * 3 <= len(filled):
            for r in odd:
                cell = clean.crop((xs[c] + 5, ys[r] + 5, xs[c + 1] - 5, ys[r + 1] - 5))
                again = words(cell.resize((cell.width * 2, cell.height * 2)), ["eng"], "7 -c tessedit_char_whitelist=0123456789.,-%")
                rows[r][c], certain[r][c] = (join(again), min(59, round(score(again)))) if again else (rows[r][c], 0)
    return rows, certain, language, (xs[0], ys[0], xs[-1], ys[-1])


def scan(image, number, packs, allowed):
    from PIL import ImageDraw
    image = image.convert("L")
    image, languages, turned = orient(image, packs, allowed)
    width, height = image.size
    relative = lambda box: [round(box[0] / width, 4), round(box[1] / height, 4), round(box[2] / width, 4), round(box[3] / height, 4)]
    blocks, grid, language = [], grid_of(image), languages[0]
    if grid:
        rows, certain, language, box = scanned_table(image, grid, languages)
        blocks.append(dict(kind="table", page=number, rows=rows, certain=certain, box=relative(box), method="ocr", language=language,
                           edges=[round(x / width, 3) for x in grid[0]], ys=[round(y / height, 4) for y in grid[1]]))
        image = image.copy()
        ImageDraw.Draw(image).rectangle((box[0] - 6, box[1] - 6, box[2] + 6, box[3] + 6), fill=255)
    found, language = recognise(image, languages, "3")
    codes_again(image, found, language)
    lines = {}
    for w in found:
        lines.setdefault(w["line"], []).append(w)
    paragraphs = {}
    for key, line in lines.items():
        paragraphs.setdefault(key[:2], []).append(line)
    for group in paragraphs.values():
        flat = [w for line in group for w in line]
        joiner = "" if re.search(r"[一-鿿ぁ-ヿ]", flat[0]["text"]) else " "
        text = joiner.join(join(line) for line in group)
        if len(re.findall(r"\w", text)) >= 2:
            box = (min(w["box"][0] for w in flat), min(w["box"][1] for w in flat), max(w["box"][2] for w in flat), max(w["box"][3] for w in flat))
            blocks.append(dict(kind="text", page=number, text=text, box=relative(box), method="ocr", language=language, confidence=round(score(flat)),
                               doubtful=[w["text"] for w in flat if (w["conf"] < 60 or "×" in w["text"]) and re.search(r"[^\W_]", w["text"])][:20]))
    for block in blocks:
        block["turned"] = turned
    return sorted(blocks, key=lambda b: b["box"][1])


# ---- whole documents

def read_pdf(binary, options):
    import pdfplumber
    blocks, scans, packs = [], 0, None
    with pdfplumber.open(io.BytesIO(binary)) as pdf:
        for number, page in enumerate(pdf.pages[:options["pages"]], 1):
            native = page.extract_text() or ""
            if len(re.findall(r"\w", native)) < MIN_NATIVE and page.images:
                scans += 1
                if scans > options["scans"]:
                    raise Unreadable(f"This file has more than {options['scans']} scanned pages. Split it into smaller files.")
                packs = packs or installed()
                dots = min(200, sqrt(MAX_PIXELS / max(1, float(page.width) * float(page.height))) * 72)
                blocks += scan(page.to_image(resolution=dots).original, number, packs, options["languages"])
            else:
                tables = [t for t in page.find_tables()[:MAX_TABLES] if len(t.columns) >= 2]
                boxes = [t.bbox for t in tables]
                width, height = float(page.width), float(page.height)
                for t in tables:
                    x0, top, x1, bottom = t.bbox
                    edges = sorted({round(c[0] / width, 3) for c in t.cells} | {round(x1 / width, 3)})
                    ys = sorted({round(c[1] / height, 4) for c in t.cells} | {round(bottom / height, 4)})
                    blocks.append(dict(kind="table", page=number, rows=t.extract(), certain=None, method="native", language="",
                                       box=[round(x0 / width, 4), round(top / height, 4), round(x1 / width, 4), round(bottom / height, 4)],
                                       edges=edges, ys=ys, turned=0))
                if tables:
                    inside = lambda o: any(b[0] <= (o["x0"] + o["x1"]) / 2 <= b[2] and b[1] <= (o["top"] + o["bottom"]) / 2 <= b[3] for b in boxes)
                    rest = page.filter(lambda o: o["object_type"] != "char" or not inside(o)).extract_text() or ""
                    blocks.append(dict(kind="page", page=number, text=rest, method="native"))
            page.close()
    return blocks


def read_image(binary, options):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        image = Image.open(io.BytesIO(binary), formats=("PNG", "JPEG"))
        if image.width * image.height > MAX_PIXELS:
            raise Unreadable("This picture is too large. Use one with at most 24 million pixels.")
        image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Unreadable("This picture is damaged or not a PNG or JPEG file.") from None
    if max(image.size) < 1200:  # Small text is recognised far better when enlarged.
        image = image.convert("L").resize((image.width * 2, image.height * 2))
    return scan(image, 1, installed(), options["languages"])


def tables(blocks):
    """Turn table blocks into rows, joining a table that continues on the next page."""
    result, previous, number = [], None, 0
    for position, block in enumerate(blocks):
        if block["kind"] != "table":
            result.append(block)
            continue
        headers, body, start = shape(block["rows"])
        certain = (block["certain"] or [[100] * len(r) for r in block["rows"]])[start:]
        same = (previous is not None and previous["page"] == block["page"] - 1 and previous["columns"] == len(block["edges"])
                and all(abs(a - b) < .02 for a, b in zip(previous["edges"], block["edges"])) and previous["box"][3] > .6 and block["box"][1] < .35)
        if same and headers and [h.casefold() for h in headers] != [h.casefold() for h in previous["headers"] or []]:
            # The first row of a continued table is data unless it repeats the header.
            headers = None
        if same and headers is None:
            headers, body, start = previous["headers"], shape([[]] + block["rows"])[1], 0
            certain = block["certain"] or [[100] * len(r) for r in block["rows"]]
        if not same:
            number += 1
        first = previous["row"] if same else 0
        loose = [" | ".join(c for c in row if c) for row in ([headers] if headers and not body and not same else body if not headers else [])]
        if any(loose):  # Without column names the content is kept as ordinary text.
            result.append(dict(kind="page", page=block["page"], text="\n".join(loose), method=block["method"]))
        for index, cells in enumerate(body):
            if headers and any(cells) and [c.casefold() for c in cells] != [h.casefold() for h in headers]:
                ys = block["ys"]
                span = [ys[index + start], ys[index + start + 1]] if index + start + 1 < len(ys) else [block["box"][1], block["box"][3]]
                first += 1
                result.append(dict(kind="row", page=block["page"], table=number, row=first, headers=headers, cells=cells,
                                   sure=[100 if c is None else c for c in certain[index]] if index < len(certain) else [], method=block["method"],
                                   language=block["language"], turned=block["turned"], continued=bool(same),
                                   box=[block["box"][0], span[0], block["box"][2], span[1]]))
        previous = dict(page=block["page"], columns=len(block["edges"]), edges=block["edges"], box=block["box"], headers=headers, row=first)
    return result


def preview(binary, kind, page, box, turned):
    """One page as a picture, with the cited area outlined."""
    from PIL import Image, ImageDraw
    if kind == "pdf":
        import pdfplumber
        with pdfplumber.open(io.BytesIO(binary)) as pdf:
            if not 1 <= page <= len(pdf.pages):
                raise Unreadable("This page does not exist.")
            image = pdf.pages[page - 1].to_image(width=1000).original.convert("RGB")
    else:
        Image.MAX_IMAGE_PIXELS = MAX_PIXELS
        image = Image.open(io.BytesIO(binary), formats=("PNG", "JPEG")).convert("RGB")
        image.thumbnail((1000, 1600))
    if turned:
        image = image.rotate(-turned, expand=True, fillcolor="white")
    if box:
        w, h = image.size
        ImageDraw.Draw(image).rectangle((box[0] * w - 5, box[1] * h - 5, box[2] * w + 5, box[3] * h + 5), outline=(200, 30, 30), width=4)
    stream = io.BytesIO()
    image.save(stream, "PNG", optimize=True)
    return stream.getvalue()


def main():
    options = json.loads(sys.argv[1])
    resource.setrlimit(resource.RLIMIT_AS, (options["memory"], options["memory"]))
    resource.setrlimit(resource.RLIMIT_CPU, (options["seconds"], options["seconds"]))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # It may not write files.
    binary = sys.stdin.buffer.read()
    try:
        if options.get("preview"):
            sys.stdout.buffer.write(b"PNG" + preview(binary, options["kind"], **options["preview"]))
            return
        blocks = read_pdf(binary, options) if options["kind"] == "pdf" else read_image(binary, options)
        answer = dict(blocks=tables(blocks))
    except Unreadable as error:
        answer = dict(error=str(error))
    sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
