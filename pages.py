"""Page-ordered PDF text. The PDF and reading view share the same word indices."""

import pymupdf as pdf
import re, collections, statistics, hashlib, unicodedata
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Word:
    text: str
    boxes: list


@dataclass
class Paragraph:
    start: int
    stop: int
    style: str


@dataclass
class Page:
    index: int
    width: float
    height: float
    words: list = field(default_factory=list)
    paras: list = field(default_factory=list)
    spans: list = field(default_factory=list)


def key(s):
    return " ".join(re.sub(r"\d+", "#", s.casefold()).split())


def boundary(w):
    return w.rstrip("”’\"')]").endswith((".", "!", "?", "…")) and not re.fullmatch(
        r"(?:mr|dr|no|prof|ms|mrs|jr|etc|vs|[a-z])\.", w, re.I
    )


def sentences(page):
    for p in page.paras:
        start = p.start
        while start < p.stop:
            length = 0
            end = start
            sep = None
            while end < p.stop:
                w = page.words[end].text
                length += len(w) + 1
                if length > 165 and end > start:
                    if sep and sep > start + 5:
                        end = sep
                    break
                end += 1
                if boundary(w):
                    break
                if w.endswith((",", ":", ";", "—")):
                    sep = end
            page.spans.append((start, end))
            start = end


class Book:
    def __init__(self, path, clean=True):
        self.path = Path(path).absolute()
        self.doc = pdf.open(str(path))
        if self.doc.needs_pass:
            raise ValueError("Open an unlocked copy of this PDF.")
        if self.doc.is_reflowable:
            self.doc.layout(width=530, height=750, fontsize=14)
        if not len(self.doc):
            raise ValueError("No readable pages. Check that the file is DRM-free.")
        self.n = len(self.doc)
        self.title = (
            self.doc.metadata.get("title") or self.path.stem.replace("_", " ")
        ).strip()
        with self.path.open("rb") as f:
            self.id = hashlib.sha256(
                f.read(65536) + str(self.path.stat().st_size).encode()
            ).hexdigest()[:24]
        self.outline = {
            row[2] - 1: row[1].strip()
            for row in reversed(self.doc.get_toc())
            if 0 < row[2] <= self.n
        }
        self.clean = clean
        self.pages = collections.OrderedDict()
        count = collections.Counter()
        for i in range(min(12, self.n)):
            pg = self.doc[i]
            h = pg.cropbox.height
            count.update(
                {
                    key(b[4])
                    for b in pg.get_text("blocks")
                    if (b[3] < h * 0.12 or b[1] > h * 0.88) and len(b[4]) < 120
                }
            )
        self.headers = {
            k for k, n in count.items() if n >= max(2, min(12, self.n) * 0.34)
        }

    def page(self, i):
        if i in self.pages:
            self.pages.move_to_end(i)
            return self.pages[i]
        pg = self.doc[i]
        page = Page(i, pg.rect.width, pg.rect.height)
        h = pg.cropbox.height
        tp = pg.get_textpage()
        raw = pg.get_text("words", sort=False, textpage=tp)
        if not raw:
            try:
                tp = pg.get_textpage_ocr(
                    language="eng",
                    dpi=185,
                    full=True,
                    tessdata=str(Path(__file__).with_name("tessdata")),
                )
                raw = pg.get_text("words", sort=False, textpage=tp)
            except Exception:
                pass
        bold = {
            (block.get("number", n), k)
            for n, block in enumerate(tp.extractDICT().get("blocks", []))
            for k, line in enumerate(block.get("lines", []))
            if line["spans"] and all(s["flags"] & 16 for s in line["spans"])
        }
        rows = {}
        for w in raw:
            if w[4].strip():
                rows.setdefault((w[5], w[6]), []).append(w)
        body = statistics.median(
            [w[3] - w[1] for w in raw if 0.1 * h < w[1] < 0.9 * h and len(w[4]) > 2]
            or [12]
        )
        blocks = collections.defaultdict(list)
        for rowid, ws in rows.items():
            blocks[rowid[0]].append(ws)
        width = pg.cropbox.width

        def region(group):
            x0 = min(row[0][0] for row in group)
            x1 = max(row[-1][2] for row in group)
            return (
                0
                if x1 <= width * 0.52 and x0 < width * 0.4
                else 1
                if x0 > width * 0.46 and x1 > width * 0.60
                else 2
            )

        sides = collections.Counter(region(g) for g in blocks.values())
        columns = (
            sides[0] >= 2
            and sides[1] >= 2
            and sides[2] <= max(3, len(blocks) * 0.25)
            and sum(len(g) > 2 for g in blocks.values()) > len(blocks) * 0.3
        )

        def position(g):
            y = g[0][0][1]
            if not columns:
                return (0, y, g[0][0][0])
            col = region(g)
            return ((-1 if y < h * 0.25 else 2) if col == 2 else col, y, g[0][0][0])

        rot = pg.rotation_matrix
        for group in sorted(blocks.values(), key=position):
            combined = " ".join(" ".join(w[4] for w in row) for row in group)
            y0 = group[0][0][1]
            y1 = group[-1][0][3]
            if (
                self.clean
                and (y1 < h * 0.12 or y0 > h * 0.88)
                and (
                    key(combined) in self.headers
                    or re.fullmatch(r"[\s\d—\-–/]+", combined)
                )
            ):
                continue
            start = len(page.words)
            style = None
            last = None
            for row in group:
                s = " ".join(w[4] for w in row).strip()
                size = statistics.median(w[3] - w[1] for w in row)
                if self.clean:
                    if (
                        (row[0][3] < h * 0.09 or row[0][1] > h * 0.92)
                        and len(s) < 110
                        and (
                            s.isupper()
                            and "/" in s
                            or key(s) in self.headers
                            or s.isdigit()
                        )
                    ):
                        continue
                    if (
                        size < body * 0.84
                        and len(s) < 80
                        and s.isupper()
                        and re.search(r"\b(READ|HTTP|WWW)\b", s)
                    ):
                        continue
                typ = (
                    "title"
                    if size >= max(body * 1.42, 17) or s == self.outline.get(i)
                    else ("head" if size >= body * 1.105 and len(s) < 100 else "body")
                )
                if (
                    typ == "body"
                    and row[0][5:7] in bold
                    and size >= body * 0.96
                    and len(s) < 90
                ):
                    typ = "head"
                if typ == "body" and len(s) < 75 and s.isupper() and size < body * 0.93:
                    typ = "small"
                if len(row) >= 6 and all(len(w[4]) == 1 for w in row) and s.isupper():
                    # Letterspaced print often appears as one PDF word per letter.
                    joined = []
                    for w in row:
                        if joined and w[0] - joined[-1][2] < size * 0.52:
                            prev = joined[-1]
                            joined[-1] = (*prev[:2], w[2], w[3], prev[4] + w[4], *w[5:])
                        else:
                            joined.append(w)
                    row = joined
                same = (
                    last
                    and abs(row[0][1] - last[0][1]) < size * 0.35
                    and row[0][0] > last[-1][2]
                )
                if (
                    last
                    and not same
                    and (typ != style or row[0][1] - last[0][3] > size * 0.8)
                    and start < len(page.words)
                ):
                    page.paras.append(Paragraph(start, len(page.words), style))
                    start = len(page.words)
                if (
                    same
                    and start < len(page.words)
                    and not page.words[-1].text.isdigit()
                    and not page.words[-1].text.endswith((",", ":", ";", "."))
                ):
                    page.words[-1].text += ","
                if not same:
                    style = typ
                for k, w in enumerate(row):
                    txt = (
                        unicodedata.normalize("NFKC", w[4])
                        .replace("\u00ad", "")
                        .strip()
                    )
                    if not txt:
                        continue
                    rect = tuple(pdf.Rect(w[:4]) * rot)
                    if (
                        not k
                        and start < len(page.words)
                        and page.words[-1].text.endswith("-")
                        and txt[0].islower()
                        and not same
                    ):
                        prev = page.words[-1]
                        prev.text = prev.text[:-1] + txt
                        prev.boxes.append(rect)
                    elif not any(c.isalnum() for c in txt) and start < len(page.words):
                        page.words[-1].text += txt
                        page.words[-1].boxes.append(rect)
                    elif any(c.isalnum() for c in txt):
                        page.words.append(Word(txt, [rect]))
                last = row
            if len(page.words) > start:
                page.paras.append(Paragraph(start, len(page.words), style))
        sentences(page)
        self.pages[i] = page
        if len(self.pages) > 16:
            self.pages.popitem(last=False)
        return page

    def segment(self, i, w):
        for start, end in self.page(i).spans:
            if start <= w < end:
                return start, end
        return (0, 0)

    def next(self, i, w):
        while i < self.n:
            if w < len(self.page(i).words):
                return i, w
            i += 1
            w = 0
        return None
