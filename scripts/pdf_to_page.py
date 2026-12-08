#!/usr/bin/env python3
"""pdf_to_page.py | House of Aspirants - write every chapter PDF out as a page.

A study chapter or a current-affairs issue is read *on the site*, as text,
never in a PDF preview. build_content.py does that whenever a `<stem>.page.md`
sits beside the PDF (see `hand_page()`): the page then is the chapter, and the
PDF is offered once, as a download at the foot.

This script makes sure that file exists. For every PDF under

    content/study-material/**
    content/current-affairs/**

that has no `.page.md` yet, it reads the text out of the PDF (PyMuPDF), puts
the headings, paragraphs, bullet lists and tables back together from where
the words sit on the page, drops the cover, the welcome page, the contents
page and the running header/footer, and writes the result as Markdown.

A `.page.md` that already exists is never touched: a page somebody wrote or
corrected by hand is always better than one read out of a file, so to
regenerate one, delete it first (or pass --force with a path).

    python3 scripts/pdf_to_page.py                 # every PDF missing a page
    python3 scripts/pdf_to_page.py --check         # list them, write nothing
    python3 scripts/pdf_to_page.py --force <pdf>   # rewrite this one

publish.sh runs it first, so dropping a PDF into one of those folders is the
whole workflow; the watcher (scripts/watch_content.mjs) runs publish.sh.

PyMuPDF is not needed by CI or by Cloudflare: the `.page.md` files are
committed sources. Locally it lives in `.venv-pdf/` (git-ignored), which this
script creates on first use when it is started with a Python that lacks it.
"""

import argparse
import os
import re
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "content"
COLLECTIONS = ("study-material", "current-affairs")
PAGE_SUFFIX = ".page.md"
VENV = ROOT / ".venv-pdf"

# ---------------------------------------------------------------------------
# PyMuPDF: use it if this Python has it, else re-run inside .venv-pdf
# ---------------------------------------------------------------------------


def ensure_pymupdf():
    try:
        import pymupdf  # noqa: F401
        return True
    except ImportError:
        pass
    if os.environ.get("HOA_PDF_VENV") == "1":
        return False                    # already inside the venv: give up
    py = VENV / "bin" / "python"
    if not py.exists():
        print("  · creating .venv-pdf (one time) for PyMuPDF")
        r = subprocess.run([sys.executable, "-m", "venv", str(VENV)])
        if r.returncode != 0:
            return False
    r = subprocess.run([str(py), "-c", "import pymupdf"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode != 0:
        print("  · installing PyMuPDF into .venv-pdf")
        r = subprocess.run([str(py), "-m", "pip", "install", "-q",
                            "--disable-pip-version-check", "pymupdf"])
        if r.returncode != 0:
            return False
    env = dict(os.environ, HOA_PDF_VENV="1")
    sys.exit(subprocess.run([str(py), __file__, *sys.argv[1:]],
                            env=env).returncode)


# ---------------------------------------------------------------------------
# Text clean-up
# ---------------------------------------------------------------------------

# Gurmukhi vowel signs and marks. Shaped PDF text sometimes repeats them
# ("ਸਿੱੱਖ", "ਉਨ੍ਹਾਂਾਂ"); a sign never legitimately follows itself.
_GURMUKHI_MARKS = "ਁਂਃ਼ਾ-੍ੑੰੱੵ"
_DOUBLED = re.compile(f"([{_GURMUKHI_MARKS}]{{1,3}})\\1+")
_ZW = re.compile("[​‌‍﻿­]")
_BULLET = re.compile(r"^\s*([•●▪◦■□▸►➤➢✓✔✗✘❖◆◇○·∙\-–—]|\(?[a-z]\)|[ivx]+\))\s+")


_LIGATURES = str.maketrans({"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl",
                            "\ufb03": "ffi", "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st"})


def clean(text):
    text = _ZW.sub("", text).translate(_LIGATURES)
    text = _DOUBLED.sub(r"\1", text)
    text = text.replace(" ", " ")
    return re.sub(r"[ \t]+", " ", text).strip()


def join_wrapped(a, b):
    """Two lines of one sentence: 'Anglo-' + 'Sikh' and '1839–' + '1840'
    close up, everything else gets one space."""
    if re.search(r"\w[-–]$", a):
        return a + b
    return a + " " + b


def join_all(parts):
    out = ""
    for part in parts:
        out = join_wrapped(out, part) if out else part
    return out


def md_escape(text):
    """Keep a sentence a sentence: no accidental bold, italics or headings."""
    text = text.replace("*", "∗").replace("|", "│")
    text = re.sub(r"(?<!\w)_(?=\w)|(?<=\w)_(?!\w)", " ", text)
    if re.match(r"^(#|>|\d+\.\s|[-+]\s)", text):
        text = " " + text if not re.match(r"^\d+\.\s", text) else text
    return text


# ---------------------------------------------------------------------------
# Reading one page into lines
# ---------------------------------------------------------------------------


def span_text(span):
    """Text of a rawdict span; letter-spaced labels ("C H A P T E R 8") are
    closed up, with the wider gaps kept as the word breaks."""
    chars = [c for c in span["chars"]]
    raw = "".join(c["c"] for c in chars)
    tokens = raw.split()
    if len(tokens) < 5 or sum(len(t) == 1 for t in tokens) < len(tokens) * 0.7:
        return raw
    solid = [c for c in chars if c["c"].strip()]
    gaps = [b["bbox"][0] - a["bbox"][2] for a, b in zip(solid, solid[1:])]
    if not gaps:
        return raw
    med = statistics.median(gaps)
    out = solid[0]["c"]
    for g, c in zip(gaps, solid[1:]):
        out += (" " if g > max(med * 1.7, med + 2.0) else "") + c["c"]
    return out


def page_lines(page):
    out = []
    for block in page.get_text("rawdict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            spans = [s for s in line["spans"] if s["size"] >= 3.0]
            if not spans:
                continue
            parts = [(s["font"], span_text(s)) for s in spans]
            text = clean("".join(t for _, t in parts))
            if not text:
                continue
            vis = [s for s in spans if "".join(c["c"] for c in s["chars"]).strip()]
            size = max(s["size"] for s in vis or spans)
            bold = all((s["flags"] & 16) or "bold" in s["font"].lower()
                       or "black" in s["font"].lower() or "semibold" in s["font"].lower()
                       for s in vis or spans)
            x0, y0, x1, y1 = line["bbox"]
            out.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "size": round(size, 1),
                        "bold": bold, "font": (vis or spans)[0]["font"],
                        "color": (vis or spans)[0]["color"], "text": text,
                        "parts": parts})
    return out


# Some PDF writers store the sihari (ਿ) in visual order, before the letter it
# is written after: "ਿਵੱਚ" for "ਵਿੱਚ". In proper text a sihari never starts a
# word, so a font whose text often does is a visual-order font, and every
# sihari in it moves back behind its consonant (with nukta / subjoined letter).
_G_CONS = "\u0a15-\u0a39\u0a59-\u0a5e"
_SIHARI_FIRST = re.compile(f"\u0a3f([{_G_CONS}]\u0a3c?(?:\u0a4d[{_G_CONS}])?)")
_SIHARI_WORD_START = re.compile(r"(?:^|[\s(\"'“‘-])\u0a3f")


def visual_order_fonts(pages):
    total, initial = Counter(), Counter()
    for p in pages:
        for l in p["lines"]:
            for font, text in l["parts"]:
                n = text.count("\u0a3f")
                if n:
                    total[font] += n
                    initial[font] += len(_SIHARI_WORD_START.findall(text))
    return {f for f, n in total.items() if n >= 5 and initial[f] >= n * 0.08}


def fix_sihari(text):
    return _SIHARI_FIRST.sub(lambda m: m.group(1) + "\u0a3f", text)


def bullet_marks(page):
    """Little filled shapes drawn as list bullets: (x, y) centres."""
    marks = []
    try:
        drawings = page.get_drawings()
    except Exception:
        return marks
    for d in drawings:
        r = d.get("rect")
        if r is None:
            continue
        if 1.5 <= r.width <= 9 and 1.5 <= r.height <= 9 and d.get("fill") is not None:
            marks.append(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))
    return marks


# ---------------------------------------------------------------------------
# Which pages are the document
# ---------------------------------------------------------------------------

_PROMO = re.compile(r"t\.me/HouseOfAspirant", re.I)
_TELEGRAM = re.compile(r"t\.me/|telegram|ਟੈਲੀਗ੍ਰਾਮ|ਟੈਲੀਗਰਾਮ", re.I)
_WELCOME = re.compile(r"welcome to|thank you for|ਜੀ ਆਇਆਂ|ਸਵਾਗਤ|ਧੰਨਵਾਦ|scan to|ਸਕੈਨ ਕਰ", re.I)
_COPYRIGHT = re.compile(r"all rights reserved|copyright notice|ਸਾਰੇ ਅਧਿਕਾਰ ਰਾਖਵੇਂ|ਕਾਪੀਰਾਈਟ", re.I)
_CONTENTS = re.compile(r"^(contents|table of contents|index|ਵਿਸ਼ਾ[- ]?ਸੂਚੀ|ਸੂਚੀ|ਤਤਕਰਾ)$", re.I)


def is_front_matter(pno, total, lines, width):
    text = " ".join(l["text"] for l in lines)
    if not text.strip():
        return True
    if pno == 0 and total > 2 and len(text) < 1500:
        return True                                     # the cover
    if _TELEGRAM.search(text) and _WELCOME.search(text) and len(text) < 3500:
        return True                                     # welcome / back cover
    if _COPYRIGHT.search(text) and len(text) < 3500:
        return True                                     # copyright page
    leaders = sum(1 for l in lines if re.search(r"(\.\s?){5,}\s*\d+$", l["text"]))
    if leaders >= max(3, len(lines) * 0.25):
        return True                                     # contents (dot leaders)
    heads = [l for l in sorted(lines, key=lambda l: l["y0"])[:4]]
    if any(_CONTENTS.match(l["text"].strip()) for l in heads):
        return True                                     # contents page
    numbered = sum(1 for l in lines if l["x0"] > width * 0.82 and re.fullmatch(r"\d{1,3}", l["text"]))
    return len(lines) > 8 and numbered >= len(lines) * 0.3


def norm(text):
    return re.sub(r"\d+", "#", text.lower()).strip()


# ---------------------------------------------------------------------------
# Lines -> Markdown blocks
# ---------------------------------------------------------------------------


def rows_of(lines):
    rows = []
    for l in sorted(lines, key=lambda l: (round(l["y0"], 1), l["x0"])):
        if rows and abs(l["y0"] - rows[-1]["y0"]) <= max(2.5, 0.45 * l["size"]):
            rows[-1]["segs"].append(l)
        else:
            rows.append({"y0": l["y0"], "segs": [l]})
    for r in rows:
        r["segs"].sort(key=lambda l: l["x0"])
        merged = []
        for s in r["segs"]:                 # pieces of one line split by the PDF
            if merged and s["x0"] - merged[-1]["x1"] < 6 and abs(s["size"] - merged[-1]["size"]) < 1:
                m = merged[-1]
                m["text"] = clean(m["text"] + " " + s["text"])
                m["x1"] = s["x1"]
                m["bold"] = m["bold"] and s["bold"]
            else:
                merged.append(dict(s))
        glued = []
        for s in merged:                    # a bullet drawn as its own glyph
            if glued and _LONE_BULLET.match(glued[-1]["text"]) and s["x0"] - glued[-1]["x1"] < 40:
                b = glued.pop()
                s = dict(s, text="• " + s["text"])
            glued.append(s)
        r["segs"] = glued
        r["size"] = max(s["size"] for s in glued)
    return rows


_LONE_BULLET = re.compile(r"^[•●▪◦■□▸►➤➢✓✔❖◆◇○·∙]$")
_CHAPTER_NO = re.compile(r"^(chapter|ਅਧਿਆਇ|ਪਾਠ|unit)\s*\d+$", re.I)
_ARROW = re.compile(r"^(→|->|⟶|➜|⇒|➔|↓|=>)$")


class Writer:
    def __init__(self, body, heading_levels, body_font, body_color):
        self.body = body
        self.levels = heading_levels
        self.body_font = body_font
        self.body_color = body_color
        self.blocks = []          # rendered markdown blocks
        self.para = None          # open paragraph / bullet
        self.table = None         # open table
        self.heading = None       # open (multi-line) heading

    # -- flushing -----------------------------------------------------------
    def flush_para(self):
        if self.para and _PROMO.search(self.para["text"]):
            self.para = None
        if self.para:
            p = self.para
            text = md_escape(p["text"])
            if p["kind"] == "bullet":
                self.blocks.append(("bullet", f"- {text}"))
            elif p["kind"] == "label":
                self.blocks.append(("para", f"**{p['text']}**"))
            else:
                self.blocks.append(("para", text))
        self.para = None

    def flush_heading(self):
        if self.heading:
            h = self.heading
            self.blocks.append(("head", f"{'#' * h['level']} {h['text'].replace('*', '')}"))
        self.heading = None

    def flush_table(self):
        t = self.table
        self.table = None
        if not t:
            return
        keep = [i for i, r in enumerate(t["rows"]) if any(r)]
        rows = [[clean(join_all(c)) for c in t["rows"][i]] for i in keep]
        styles = [t["styles"][i] for i in keep]
        ncol = len(t["cols"])
        used = [i for i in range(ncol) if any(r[i] for r in rows)]
        rows = [[r[i] for i in used] for r in rows]
        styles = [[r[i] for i in used] for r in styles]
        if not rows:
            return

        def style(cells):
            return {c for c in cells if c is not None}

        first, rest = style(styles[0]), style(c for r in styles[1:] for c in r)
        has_header = len(rows) >= 2 and len(used) >= 2 and (
            all(c and c[0] for c in styles[0]) or (first and rest and not first & rest))
        if has_header:
            head = "| " + " | ".join(md_escape(c) for c in rows[0]) + " |"
            sep = "|" + "|".join("---" for _ in rows[0]) + "|"
            body = ["| " + " | ".join(md_escape(c) or "–" for c in r) + " |" for r in rows[1:]]
            self.blocks.append(("table", "\n".join([head, sep, *body])))
            return
        left = style(r[0] for r in styles)
        right = style(c for r in styles for c in r[1:])
        listy = t.get("marked", 0) >= max(1, t.get("cells", 0)) * 0.5
        if len(used) == 2 and ((left and right and not left & right) or not listy):
            # A key / value box ("Punjab formation | 1 Nov 1966").
            for k, v in rows:
                if k and v:
                    self.blocks.append(("bullet", f"- **{k.replace('*', '')}:** {md_escape(v)}"))
                elif k or v:
                    self.blocks.append(("bullet", f"- {md_escape(k or v)}"))
            return
        # A box laid out in columns ("In this chapter"): read it column by
        # column, as a list.
        for i in range(len(used)):
            for r in rows:
                if r[i]:
                    self.blocks.append(("bullet", f"- {md_escape(r[i])}"))

    def flush_all(self):
        self.flush_para()
        self.flush_heading()
        self.flush_table()

    # -- feeding --------------------------------------------------------------
    def heading_level(self, line):
        size = line["size"]
        for lvl, threshold in self.levels:
            if size >= threshold - 0.05:
                return lvl
        return 0

    def feed_row(self, row, prev, base_x, marks):
        segs = row["segs"]
        gap = row["y0"] - prev["y0"] if prev else 999
        size = row["size"]
        near = gap <= 1.8 * size

        # An arrow chain (A → B → C) is one line, however it was laid out.
        if len(segs) > 2 and any(_ARROW.match(s["text"]) for s in segs):
            self.flush_all()
            self.blocks.append(("para", md_escape(" ".join(s["text"] for s in segs))))
            return

        multi = len(segs) >= 2 and all(b["x0"] - a["x1"] > 8 for a, b in zip(segs, segs[1:]))
        if multi:
            self.flush_para()
            self.flush_heading()
            t = self.table
            if t and (near or (abs(len(segs) - len(t["cols"])) <= 1 and gap <= 3.2 * size)):
                self.add_to_table(segs, near, marks)
            else:
                self.flush_table()
                self.table = {"cols": [s["x0"] for s in segs], "rows": [], "styles": []}
                self.add_to_table(segs, False, marks)
            return

        line = segs[0]
        # A single line inside a table: a wrapped cell of the row above.
        if self.table and near and line["x0"] > self.table["cols"][0] + 15:
            self.add_to_table(segs, True, marks)
            return
        self.flush_table()

        text = line["text"]
        level = 0 if _BULLET.match(text) else self.heading_level(line)
        short = len(text) <= 90 and not text.endswith((".", ",", ";", "।"))
        if level == -1 or _CHAPTER_NO.match(text):
            return                          # the page title / "Chapter 8" label
        if not level and line["bold"] and short and size >= self.body * 0.97 \
                and not _BULLET.match(text):
            level = self.levels[-1][0] if self.levels else 3
        if level:
            p = self.para
            if (p and p["kind"] == "para" and near and p["text"].isupper()
                    and len(p["text"]) <= 120 and not self.heading):
                # An all-caps heading whose first line was set letter-spaced.
                text = p["text"] + " " + text
                self.para = None
            self.flush_para()
            h = self.heading
            if h and h["level"] == level and gap <= 1.6 * size and abs(h["size"] - size) < 0.6:
                h["text"] = (h["text"] + ("" if h["text"].endswith("-") else " ") + text)
                return
            self.flush_heading()
            self.heading = {"level": level, "size": size, "text": text}
            return
        self.flush_heading()

        # A wrapped line of the paragraph or bullet above.
        p = self.para
        if (p and p["kind"] in ("para", "bullet") and near and not _BULLET.match(text)
                and abs(p["x0"] - line["x0"]) <= 4 and abs(p["size"] - size) <= 0.8
                and not any(line["x0"] - 22 <= mx <= line["x0"] - 1
                            and line["y0"] - 2 <= my <= line["y1"] + 2 for mx, my in marks)):
            p["text"] = join_wrapped(p["text"], text)
            return

        label = (short and len(text) <= 48 and not _BULLET.match(text) and self.body * 0.8 <= size <= self.body * 1.12
                 and (line["bold"] or line["color"] != self.body_color)
                 and not any(line["x0"] - 22 <= mx <= line["x0"] - 1
                             and line["y0"] - 2 <= my <= line["y1"] + 2 for mx, my in marks))
        if label:
            self.flush_para()
            self.para = {"kind": "label", "text": text, "x0": line["x0"], "size": size}
            self.flush_para()
            return

        marked = any(line["x0"] - 22 <= mx <= line["x0"] - 1 and line["y0"] - 2 <= my <= line["y1"] + 2
                     for mx, my in marks)
        bm = _BULLET.match(text)
        if bm:
            text = text[bm.end():]
            marked = True
        p = self.para
        same_col = p and abs(p["x0"] - line["x0"]) <= 4 and abs(p["size"] - size) <= 0.8
        if p and same_col and near and not marked and p["kind"] in ("para", "bullet"):
            p["text"] = join_wrapped(p["text"], text)
            return
        self.flush_para()
        indent = line["x0"] - base_x
        kind = "bullet" if marked or indent >= 8 else "para"
        self.para = {"kind": kind, "text": text, "x0": line["x0"], "size": size}

    def add_to_table(self, segs, continuation, marks=()):
        t = self.table
        t.setdefault("marked", 0)
        t.setdefault("cells", 0)
        cols = t["cols"]
        if not continuation or not t["rows"]:
            t["rows"].append([[] for _ in cols])
            t["styles"].append([None for _ in cols])
        row, sty = t["rows"][-1], t["styles"][-1]
        for s in segs:
            idx = 0
            for i, cx in enumerate(cols):
                if s["x0"] >= cx - 12:
                    idx = i
            row[idx].append(s["text"])
            if sty[idx] is None:
                sty[idx] = (s["bold"], s["color"])
                t["cells"] += 1
                t["marked"] += any(s["x0"] - 22 <= mx <= s["x0"] - 1
                                   and s["y0"] - 2 <= my <= s["y1"] + 2 for mx, my in marks)


def convert(pdf_path):
    import pymupdf
    doc = pymupdf.open(str(pdf_path))
    pages = []
    for pno in range(doc.page_count):
        page = doc[pno]
        lines = page_lines(page)
        pages.append({"pno": pno, "page": page, "lines": lines,
                      "w": page.rect.width, "h": page.rect.height})
    visual = visual_order_fonts(pages)
    if visual:
        for p in pages:
            for l in p["lines"]:
                if any(f in visual for f, _ in l["parts"]):
                    l["text"] = clean("".join(fix_sihari(t) if f in visual else t
                                              for f, t in l["parts"]))
    content = [p for p in pages
               if not is_front_matter(p["pno"], doc.page_count, p["lines"], p["w"])]
    if not content:
        return ""

    # Running header / footer: the same text (numbers aside) in the top or
    # bottom band of several pages.
    band = Counter()
    for p in content:
        seen = set()
        for l in p["lines"]:
            if l["y1"] < p["h"] * 0.08 or l["y0"] > p["h"] * 0.92:
                seen.add(norm(l["text"]))
        band.update(seen)
    repeat = {t for t, n in band.items() if n >= max(2, len(content) * 0.3)}
    for p in content:
        p["lines"] = [l for l in p["lines"]
                      if not ((l["y1"] < p["h"] * 0.08 or l["y0"] > p["h"] * 0.92)
                              and (norm(l["text"]) in repeat
                                   or re.search(r"page\s*\d+|houseofaspirants\.in|^\d+$", l["text"], re.I)))]

    # Leftovers that are never content: a contents line with dot leaders
    # ("Punjab Corner ........ 6") and a bullet glyph that sat on its own line.
    for p in content:
        p["lines"] = [l for l in p["lines"]
                      if not re.search(r"(\.\s?){8,}\s*\d+\s*$", l["text"])
                      and not _LONE_BULLET.match(l["text"])]

    # The body text: the size, font and colour most characters are set in.
    sizes, fonts, colors = Counter(), Counter(), Counter()
    for p in content:
        for l in p["lines"]:
            n = len(l["text"])
            sizes[l["size"]] += n
            fonts[l["font"]] += n
            colors[l["color"]] += n
    if not sizes:
        return ""
    body = sizes.most_common(1)[0][0]
    body_font = fonts.most_common(1)[0][0]
    body_color = colors.most_common(1)[0][0]

    # Heading sizes, largest first: the very largest (the cover-style title,
    # already the page's <h1>) is dropped, the next become ## / ### / ####.
    big = sorted({s for s in sizes if s >= body * 1.12}, reverse=True)
    levels = []
    title_sizes = [s for s in big if s >= body * 2.1]
    for s in title_sizes:
        levels.append((-1, s))
    rest = [s for s in big if s < body * 2.1]
    # Merge sizes within 6% into one level.
    groups = []
    for s in rest:
        if groups and groups[-1][-1] - s <= groups[-1][-1] * 0.06:
            groups[-1].append(s)
        else:
            groups.append([s])
    for i, g in enumerate(groups[:3]):
        levels.append((2 + i, min(g)))
    for g in groups[3:]:
        levels.append((4, min(g)))
    if not groups:
        levels.append((3, body * 99))   # bold body lines still become ###

    w = Writer(body, levels, body_font, body_color)
    for p in content:
        lines = p["lines"]
        if not lines:
            continue
        xs = Counter(round(l["x0"]) for l in lines if abs(l["size"] - body) < 0.6)
        base_x = min((x for x, n in xs.items() if n >= max(2, xs.most_common(1)[0][1] * 0.25)),
                     default=min(round(l["x0"]) for l in lines))
        marks = bullet_marks(p["page"])
        prev = None
        for row in rows_of(lines):
            w.feed_row(row, prev, base_x, marks)
            prev = row
        w.flush_all()
    w.flush_all()

    out = []
    prev_kind = None
    for kind, text in w.blocks:
        if out and not (kind == "bullet" and prev_kind == "bullet"):
            out.append("")
        out.append(text)
        prev_kind = kind
    md = "\n".join(out).strip()
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md + "\n"


# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Highlights: a long PDF (a 60-page magazine) is not copied onto the page.
# ---------------------------------------------------------------------------

FULL_LIMIT = 15000          # characters; a written-out page longer than this
                            # becomes a highlights page instead

_L_WHY = re.compile(r"why in (the )?news|ਚਰਚਾ ਵਿੱਚ ਕਿਉਂ|ਖ਼?ਖਬਰਾਂ ਵਿੱਚ ਕਿਉਂ|ਖ਼ਬਰਾਂ ਵਿੱਚ ਕਿਉਂ", re.I)
_L_EXAM = re.compile(r"exam (point|highlight)|one[- ]liner|ਪ੍ਰੀਖਿਆ ਲਈ|ਪ੍ਰੀਖਿਆ ਦ੍ਰਿਸ਼ਟੀ", re.I)
_L_FACTS = re.compile(r"key facts|ਮੁੱਖ ਤੱਥ", re.I)
_L_STOP = re.compile(r"mcq|^q\.?\s*\d|^answer|ਅਭਿਆਸ|ਪ੍ਰਸ਼ਨ\s*\d|^ਉੱਤਰ|at a glance|ਇੱਕ ਨਜ਼ਰ|"
                     r"revision|ਦੁਹਰਾਈ|^objective|^ਉਦੇਸ਼|^location|^ਸਥਾਨ", re.I)


def _blocks(md):
    out = []
    for raw in md.split("\n\n"):
        raw = raw.strip()
        if not raw:
            continue
        m = re.match(r"^(#{2,6})\s+(.*)$", raw)
        if m and "\n" not in raw:
            out.append(("head", m.group(2).strip(), len(m.group(1))))
            continue
        m = re.match(r"^\*\*(.+)\*\*$", raw)
        if m and "\n" not in raw:
            out.append(("bold", m.group(1).strip(), 9))
            continue
        if raw.startswith("|"):
            out.append(("table", raw, 0))
            continue
        for line in raw.split("\n"):
            line = line.strip()
            if line.startswith("- "):
                out.append(("bullet", line[2:].strip(), 0))
            elif line:
                out.append(("para", line, 0))
    return out


def _is_label(text):
    t = re.sub(r"^[^\w\u0a00-\u0a7f]+", "", text).strip().rstrip(":")
    return bool(_L_WHY.search(t) or _L_EXAM.search(t) or _L_FACTS.search(t)
                or _L_STOP.search(t)) or len(t) < 3


def _point(text, limit=230):
    text = re.sub(r"^[✅✔☑•\-–\s]+", "", text).replace("->", "→").strip()
    if len(text) > limit:
        cut = re.split(r"(?<=[.।;])\s", text)
        text = cut[0] if len(cut[0]) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"
    return text


def _is_section(text):
    t = text.strip()
    if re.match(r"^\d{1,2}\.\s", t):
        return True
    if len(t.split()) > 5 or ":" in t or "→" in t or re.search(r"\d|\(", t):
        return False
    latin = re.sub(r"[^A-Za-z]", "", t)
    return not latin or t.isupper() or len(latin) < len(t) * 0.3


def _headline(text):
    t = text.strip()
    return 10 <= len(t) <= 160 and not t.endswith(":") and ":" not in t


def _topic(cands):
    """The headline among the headings since the last item: an all-caps
    headline split over two lines is joined back."""
    texts = [t for _, t, _ in cands]
    good = [i for i, t in enumerate(texts) if _headline(t)]
    if not good:
        return ""                       # no real headline: the summary stands alone
    i = good[-1]
    t = texts[i]
    if i + 1 < len(texts) and t.isupper() and texts[i + 1].isupper() and ":" not in texts[i + 1]:
        t = t + " " + texts[i + 1]
    elif i > 0 and t.isupper() and texts[i - 1].isupper() and _headline(texts[i - 1]) is False \
            and ":" not in texts[i - 1]:
        t = texts[i - 1] + " " + t
    return t


def highlights(md):
    """The issue's topics, section by section, each with the one fact an exam
    is most likely to ask. Built on the issue's own "Why in News / Key Facts /
    Exam Point" pattern, so it works for every month's layout."""
    blocks = _blocks(md)
    pa = len(re.findall(r"[\u0a00-\u0a7f]", md)) > len(md) * 0.2
    sections = []                      # [(title, [(topic, point)])]
    pending = []                       # non-label headings since the last topic
    current = None                     # the topic being read
    mode = ""

    def section_for(title):
        if not sections or sections[-1][0] != title:
            sections.append((title, []))
        return sections[-1][1]

    for kind, text, level in blocks:
        if kind in ("head", "bold"):
            if _L_WHY.search(text):
                if pending:
                    secs = [i for i, (k, t, lv) in enumerate(pending)
                            if k == "head" and lv == 2 and _is_section(t)]
                    if secs and secs[-1] < len(pending) - 1:
                        section_for(pending[secs[-1]][1])
                        rest = pending[secs[-1] + 1:]
                    else:
                        if not sections:
                            section_for("")
                        rest = pending
                    topic = _topic(rest)
                    current = {"topic": topic, "why": "", "exam": "", "fact": ""}
                    sections[-1][1].append(current)
                    pending = []
                mode = "why"
                continue
            if _L_EXAM.search(text):
                mode = "exam"
                continue
            if _L_FACTS.search(text):
                mode = "fact"
                continue
            if _is_label(text):
                mode = "stop"
                continue
            if current is not None and kind == "bold" and mode in ("fact", "exam"):
                continue                # a sub-label inside the facts
            pending.append((kind, text, level))
            mode = ""
            continue
        if kind == "para" and text.isupper() and len(text.split()) >= 3 and _headline(text) \
                and mode in ("", "stop", "exam"):
            pending.append(("bold", text, 9))   # an all-caps headline set as plain text
            mode = ""
            continue
        if current is None or kind == "table" or mode in ("", "stop"):
            continue
        if not current[mode]:
            current[mode] = text

    # The magazine's real parts share one style: numbered ("1. Punjab
    # Corner") or all capitals ("DEFENCE & SECURITY"). A heading in another
    # style is a sub-heading inside an item and its items join the part
    # before. With no such style at all the parts can't be told apart, so
    # the summary is one list.
    _num = lambda t: bool(re.match(r"^\d{1,2}\.\s", t))
    _cap = lambda t: bool(re.sub(r"[^A-Za-z]", "", t)) and t.isupper() and not _num(t)
    titles = [t for t, _ in sections if t]
    if sum(map(_num, titles)) >= 3:
        real = _num
    elif sum(map(_cap, titles)) >= 3:
        real = _cap
    else:
        real = lambda t: False
    styled = []
    for title, items in sections:
        if title and real(title):
            styled.append((title, list(items)))
        elif styled:
            styled[-1][1].extend(items)
        else:
            styled.append(("", list(items)))
    sections = styled
    # A "section" holding one or two items is a stray heading inside an
    # item, not a part of the magazine: its items join the section before.
    merged = []
    for title, items in sections:
        if merged and len(items) < 3 and not re.match(r"^\d{1,2}\.\s", title):
            merged[-1][1].extend(items)
        else:
            merged.append((title, list(items)))
    sections = merged
    topics = sum(len(t) for _, t in sections)
    if topics < 5:
        return ""
    lines = []
    if pa:
        lines.append(f"ਇਸ ਅੰਕ ਦੀਆਂ {topics} ਮੁੱਖ ਖ਼ਬਰਾਂ ਦਾ ਛੋਟਾ ਸਾਰ, ਵਿਸ਼ੇ ਅਨੁਸਾਰ: ਹਰ ਖ਼ਬਰ ਵਿੱਚ "
                     "ਕੀ ਹੋਇਆ, ਅਤੇ ਪ੍ਰੀਖਿਆ ਲਈ ਯਾਦ ਰੱਖਣ ਵਾਲਾ ਤੱਥ। ਹਰ ਖ਼ਬਰ ਦੇ ਪੂਰੇ ਤੱਥ, ਟੇਬਲ "
                     "ਅਤੇ ਅਭਿਆਸ ਪ੍ਰਸ਼ਨ ਹੇਠਾਂ ਦਿੱਤੀ PDF ਵਿੱਚ ਹਨ।")
    else:
        lines.append(f"A short summary of the {topics} key news items of this issue, section "
                     "by section: what happened, and the fact to remember for the exam. Every "
                     "item's full facts, tables and practice questions are in the PDF below.")
    for title, items in sections:
        if not items:
            continue
        lines.append("")
        lines.append(f"## {title or ('ਮੁੱਖ ਖ਼ਬਰਾਂ' if pa else 'Key news')}")
        lines.append("")
        for it in items:
            # One short summary per item: what happened (the first sentence
            # of "Why in News"), then the fact to remember for the exam.
            what = _point(it["why"] or it["fact"], 200) if (it["why"] or it["fact"]) else ""
            exam = _point(it["exam"], 160) if len(it["exam"]) >= 25 else ""
            if exam and what and exam.lower()[:40] in what.lower():
                exam = ""
            body = what
            if exam:
                body = (body + " " if body else "") + ("**ਯਾਦ ਰੱਖੋ:** " if pa else "**Remember:** ") + exam
            topic = it["topic"].replace("*", "").rstrip(":").strip()
            if topic and body:
                lines.append(f"- **{topic}:** {body}")
            elif topic:
                lines.append(f"- **{topic}**")
            elif body:
                lines.append(f"- {body}")
    return "\n".join(lines).strip() + "\n"


def garbled(md):
    """Why this text cannot go on a page, or "" when it can.

    A PDF whose fonts lost their Unicode map gives Gurmukhi with Latin letters
    inside words ("ਗoੀਨ" for "ਗ੍ਰੀਨ") or vowel signs with no letter under them
    ("ਾਇਓਜੈਨਿਕ"). Publishing that would put misspelt Punjabi on the site, so
    such a file keeps its PDF preview instead."""
    latin = len(re.findall(r"[\u0a00-\u0a7f][a-z][\u0a00-\u0a7f]", md))
    orphan = len(re.findall(r"(?:^|\s)[\u0a3e-\u0a4c\u0a70\u0a71]", md, re.M))
    gurmukhi = len(re.findall(r"[\u0a00-\u0a7f]", md))
    if gurmukhi < 200:
        return ""
    if latin >= 10:
        return f"{latin} Latin letters inside Gurmukhi words"
    if orphan >= 10 and orphan * 2000 > gurmukhi:
        return f"{orphan} vowel signs without a letter"
    return ""


SKIPPED = VENV / "skipped.json"      # local memory: PDFs found unreadable


def rel(pdf):
    return pdf.resolve().relative_to(ROOT).as_posix()


def fingerprint(pdf):
    st = pdf.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def load_skipped():
    try:
        import json
        return json.loads(SKIPPED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_skipped(data):
    try:
        import json
        SKIPPED.parent.mkdir(exist_ok=True)
        SKIPPED.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def targets():
    for coll in COLLECTIONS:
        base = CONTENT / coll
        if not base.is_dir():
            continue
        for pdf in sorted(base.rglob("*")):
            if pdf.is_file() and pdf.suffix.lower() == ".pdf" and not any(
                    part.startswith((".", "_")) for part in pdf.relative_to(base).parts):
                yield pdf


def page_for(pdf):
    return pdf.with_name(pdf.stem + PAGE_SUFFIX)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="list PDFs without a page")
    ap.add_argument("--force", nargs="*", default=None, help="rewrite these PDFs' pages")
    ap.add_argument("--stdout", action="store_true", help="print instead of writing")
    args = ap.parse_args()

    skipped = load_skipped()
    if args.force:
        todo = [Path(p).resolve() for p in args.force]
    else:
        # A PDF already found unreadable is not read again until the file
        # itself changes (a fresh export replaces it).
        todo = [p for p in targets() if not page_for(p).exists()
                and skipped.get(rel(p)) != fingerprint(p)]
    if args.check:
        for p in todo:
            print(p.relative_to(ROOT))
        return 0
    if not todo:
        return 0
    if not ensure_pymupdf():
        print("  ⚠ PyMuPDF unavailable - these PDFs keep their preview until it is:")
        for p in todo:
            print(f"    {p.relative_to(ROOT)}")
        return 0
    written = 0
    for pdf in todo:
        try:
            md = convert(pdf)
            if len(md) > FULL_LIMIT:
                md = highlights(md) or md
        except Exception as exc:          # one bad file never stops a publish
            print(f"  ⚠ could not read {pdf.relative_to(ROOT)}: {exc}")
            continue
        broken = garbled(md)
        if broken or len(md) < 400:
            skipped[rel(pdf)] = fingerprint(pdf)
            save_skipped(skipped)
        if broken:
            print(f"  ⚠ {pdf.relative_to(ROOT)}: the PDF's text layer is damaged "
                  f"({broken}) - left as a PDF preview. Export it again from the "
                  f"source file (not \"Print to PDF\") and it will be written out.")
            continue
        if len(md) < 400:
            print(f"  ⚠ {pdf.relative_to(ROOT)}: too little text in the PDF "
                  f"(scanned?) - left as a PDF preview")
            continue
        if args.stdout:
            print(md)
            continue
        page_for(pdf).write_text(md, encoding="utf-8")
        written += 1
        print(f"  ✓ {page_for(pdf).relative_to(ROOT)} ({len(md.splitlines())} lines)")
    if written:
        print(f"  {written} PDF(s) written out as pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
