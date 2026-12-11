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

A long PDF is never copied out in full. A study chapter over CHAPTER_LIMIT
characters becomes a summary (chapter_summary(): the idea, the tables, the
quickest method per question type, the common mistakes), a current-affairs
issue becomes its highlights; the book itself is the PDF at the foot.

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
    sys.exit(subprocess.run([str(py), sys.argv[0], *sys.argv[1:]],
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


# A raised "2" is a square, not a digit: without this "2³×3" is published as
# "23×3" and "n²" as "n2". PyMuPDF marks a superscript span (flag 1); a
# subscript is a small span sitting below the line.
_SUP = str.maketrans("0123456789+-−=()nabcdeghijkmoprstuvxyz",
                     "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿᵃᵇᶜᵈᵉᵍʰⁱʲᵏᵐᵒᵖʳˢᵗᵘᵛˣʸᶻ")
_SUB = str.maketrans("0123456789nix", "₀₁₂₃₄₅₆₇₈₉ₙᵢₓ")


def script_text(span, spans, text):
    """`text` of a span, raised or lowered when the page shows it so."""
    t = text.strip()
    if not t or len(t) > 6 or len(spans) < 2 or t.lower() in ("st", "nd", "rd", "th"):
        return text
    if span["flags"] & 1 and all(ord(c) in _SUP for c in t):
        return text.translate(_SUP)
    main = max(spans, key=lambda s: s["size"])
    base = statistics.median(s["origin"][1] for s in spans if s["size"] == main["size"])
    if span["size"] < main["size"] * 0.92 and span["origin"][1] > base + 1 \
            and all(ord(c) in _SUB for c in t):
        return text.translate(_SUB)
    return text


def span_origin(span):
    span["origin"] = span.get("origin") or span["chars"][0]["origin"]
    return span


def page_lines(page):
    out = []
    for block in page.get_text("rawdict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            spans = [span_origin(s) for s in line["spans"]
                     if s["size"] >= 3.0 and s["chars"]]
            if not spans:
                continue
            parts = [(s["font"], script_text(s, spans, span_text(s))) for s in spans]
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


# ---------------------------------------------------------------------------
# Chapter summary: a study chapter's page is a short summary, never the book.
# ---------------------------------------------------------------------------

CHAPTER_LIMIT = 9000        # characters; a chapter longer than this is
                            # summarised - about the length of a hand-written
                            # page (1,000-1,500 words)
_GUR = re.compile(r"[਀-੿]")
_S_SKIP = re.compile(r"practice|exercise|\bmcqs?\b|answer|solved|example|mixed|questions?\b|"
                     r"grammar words notes|quick revision|at a glance|in this chapter|"
                     r"ਅਭਿਆਸ|ਉੱਤਰ|ਜਵਾਬ|ਸਵਾਲ|ਪ੍ਰਸ਼ਨ|ਇਸ ਅਧਿਆਇ|ਇੱਕ ਨਜ਼ਰ", re.I)
_S_TYPE = re.compile(r"^(?:- )?\*\*TYPE\s*(\d+)\s*:?\*\*:?\s*(.*)$", re.I)
_S_HEAD = re.compile(r"^(#{2,6})\s+(.*)$")
_S_NOISE = re.compile(r"^(why it works|limits?\b|when it does not|route:|scale:|examples?:|chapter \d|"
                      r"here,|correct:|incorrect:|ਇੱਥੇ|ਸਹੀ:|ਗਲਤ:|ਉਦਾਹਰਨ|ਮਿਸਾਲ)", re.I)


_S_REF = re.compile(r"\b(?:examples?|ex|figure|fig|page|lesson)\.?\s*\d|in the figure|"
                    r"(?:ਮਿਸਾਲ|ਉਦਾਹਰਨ|ਪੰਨਾ)\s*\d", re.I)


def _gurmukhi(text):
    """Is this line Punjabi? (bilingual books set each idea in both)"""
    letters = re.findall(r"[A-Za-z਀-੿]", text)
    return bool(letters) and len(_GUR.findall(text)) > len(letters) * 0.35


def _s_title(text):
    """"5. Short cuts 5. ਛੋਟੇ ਤਰੀਕੇ" -> "Short cuts · ਛੋਟੇ ਤਰੀਕੇ"."""
    text = text.replace("*", "").strip().rstrip(":")
    text = re.sub(r"^\d{1,2}\.\s*", "", text)
    m = re.match(r"^([^਀-੿]*[A-Za-z)][^਀-੿]*?)[\s·/]*(?:\d{1,2}\.\s*)?"
                 r"([਀-੿].*)$", text)
    if m and len(m.group(1).split()) >= 2:
        return f"{m.group(1).strip(' ·,(')} · {m.group(2).strip()}"
    return text


def _s_clip(text, limit):
    """Whole sentences up to `limit` characters; "" when not even the first
    one fits or the text never finishes a sentence."""
    out = ""
    for part in re.split(r"(?<=[.।?!])\s+(?=[^a-z])", text.strip()):
        if _S_REF.search(part):
            continue                    # "see Example 10" means nothing here
        if len(out) + len(part) + 1 > limit:
            break
        out = (out + " " + part).strip()
    return out if re.search(r"[.।?!)]$", out) else ""


def _s_parse(md):
    """The written-out book as (kind, text) with tables and lines kept whole."""
    out = []
    for raw in md.split("\n\n"):
        raw = raw.strip()
        if not raw:
            continue
        if raw.startswith("|"):
            out.append(("table", raw))
            continue
        for line in raw.split("\n"):
            line = line.strip()
            m = _S_TYPE.match(line)
            if m:
                out.append(("type", m.group(2).strip()))
                continue
            m = _S_HEAD.match(line)
            if m:
                out.append((f"h{min(len(m.group(1)), 4)}", m.group(2).strip()))
                continue
            m = re.match(r"^\*\*([^*]+)\*\*$", line)
            if m:
                out.append(("label", m.group(1).strip()))
                continue
            line = re.sub(r"^(?:[-•]|[✅✔☑])\s*", "", line).strip()
            if line:
                out.append(("text", line))
    return out


def _s_points(blocks, pa, limit, count):
    """Up to `count` complete statements in one language. A statement broken
    over several lines by the PDF is joined back before it is cut."""
    lines = [t for k, t in blocks if k == "text" and _gurmukhi(t) == pa]
    out, held = [], ""
    for line in lines:
        letters = re.sub(r"[^A-Za-z]", "", line.split("·")[0])
        if not held and (len(line) < 25 or _S_NOISE.match(line)
                         or (letters and letters.isupper())):
            continue
        held = join_wrapped(held, line) if held else line
        if not re.search(r"[.।?!)]$", held) and len(held) < limit:
            continue
        point = _s_clip(re.sub(r"^\d{1,2}\.\s+", "", held), limit)
        held = ""
        if point:
            out.append(point)
        if len(out) == count:
            break
    return out


def _s_table(raw, rows=14, chars=1300, cut=False):
    """A table worth showing in a summary: small, and complete. With `cut`,
    the first rows of a long numbered list (100 idioms) stand for it."""
    lines = raw.split("\n")
    if cut and len(lines) > rows + 2 and re.match(r"^\|\s*1\s*\|", lines[2]):
        lines = lines[:rows + 2]
        raw = "\n".join(lines)
    cells = [c.strip() for c in lines[0].strip("|").split("|")]
    if not 5 <= len(lines) <= rows + 2 or len(raw) > chars or len(cells) < 2 \
            or not all(cells):
        return ""
    return raw


def _s_tables(blocks, count):
    out, head = [], ""
    for kind, text in blocks:
        if kind.startswith("h"):
            head = text
        elif kind == "table" and len(out) < count and not _S_SKIP.search(head):
            table = _s_table(text)
            title = _s_title(head)
            if table and title and title not in [t for t, _ in out]:
                out.append((title, table))
    return out


def _s_split(blocks, starts):
    """[(title, blocks)] cut at every block whose kind is in `starts`."""
    parts = []
    for kind, text in blocks:
        if kind in starts:
            parts.append((text, []))
        elif parts:
            parts[-1][1].append((kind, text))
    return parts


def _s_under(blocks, pattern):
    """What stands below the sub-heading (or the box label) matching
    `pattern`, up to the next one or the first worked example."""
    out, on = [], False
    for kind, text in blocks:
        if kind.startswith("h"):
            on = bool(pattern.search(text))
        elif kind == "label" and (pattern.search(text) or text.split("·")[0].isupper()):
            on = on or bool(pattern.search(text))
        elif re.match(r"^(ex|q|example)\.?\s*\d", text, re.I):
            on = False
        elif on:
            out.append((kind, text))
    return out


def _types_summary(blocks, budget):
    """A question-type book (Maths, Reasoning): the idea, the tables to
    remember, the quickest method for every type, the usual mistakes."""
    first = next(i for i, b in enumerate(blocks) if b[0] == "type")
    basics, rest = blocks[:first], blocks[first:]
    # "## Consecutive numbers" + "**TYPE 2**": the name stands above the label
    parts, above = [], ""
    for kind, text in basics + rest:
        if kind == "type":
            parts.append((text or above, []))
        elif parts:
            parts[-1][1].append((kind, text))
        if kind in ("h2", "h3"):
            above = text
    start = next((i for i, (k, t) in enumerate(basics)
                  if k.startswith("h") and re.search(r"basics", t, re.I)), 0)
    basics = basics[start:]
    intro = [p for pa in (False, True) for p in _s_points(basics, pa, 420, 1)]
    short = re.compile(r"shortcut|ਸ਼ਾਰਟਕੱਟ|fastest", re.I)
    idea = re.compile(r"key idea|basic concept|ਮੁੱਖ ਗੱਲ|core (idea|rule)", re.I)
    what = re.compile(r"what is this type", re.I)
    wrong = re.compile(r"mistake|ਗਲਤੀ", re.I)

    def method(body, pa, size):
        """The shortcut; else the key idea; else what the question asks."""
        for pattern in (short, idea, what):
            got = _s_points(_s_under(body, pattern), pa, size, 1)
            if got:
                return got
        return []

    def build(tables, both, size, traps):
        out = ["## Chapter at a glance · ਇੱਕ ਨਜ਼ਰ ਵਿੱਚ", *intro]
        for title, table in _s_tables(basics, tables):
            out += [f"## {title}", table]
        rows = []
        for name, body in parts:
            name = _s_title(name)
            en = method(body, False, size)
            pa = method(body, True, size) if both else []
            text = " ".join(en + pa)
            rows.append(f"- **{name}:** {text}" if text else f"- **{name}**")
        out += ["## Question types and the quickest method · ਸਵਾਲਾਂ ਦੀਆਂ ਕਿਸਮਾਂ ਅਤੇ ਸੌਖਾ ਤਰੀਕਾ",
                "\n".join(rows)]
        errs = [p for _, body in parts
                for p in _s_points(_s_under(body, wrong), False, 190, 1)][:traps]
        if errs:
            out += ["## Common mistakes · ਆਮ ਗਲਤੀਆਂ", "\n".join(f"- {e}" for e in errs)]
        out.append("The full method, the solved examples of every type and the practice "
                   "MCQs with answers are in the PDF below. ਹਰ ਕਿਸਮ ਦਾ ਪੂਰਾ ਤਰੀਕਾ, ਹੱਲ "
                   "ਕੀਤੀਆਂ ਮਿਸਾਲਾਂ ਅਤੇ ਅਭਿਆਸ ਪ੍ਰਸ਼ਨ ਹੇਠਾਂ PDF ਵਿੱਚ ਹਨ।")
        return "\n\n".join(out)

    md = ""
    for plan in ((4, True, 300, 10), (4, False, 300, 10), (3, False, 260, 8),
                 (2, False, 220, 8), (2, False, 170, 6), (1, False, 130, 5)):
        md = build(*plan)
        if len(md) <= budget:
            break
    return md


def _sections_summary(blocks, md, budget):
    """Any other chapter: each section's first points and its small table."""
    pa_book = len(_GUR.findall(md)) > len(re.findall(r"[A-Za-z]", md))
    parts = [(t, b) for t, b in _s_split(blocks, ("h2", "h3")) if not _S_SKIP.search(t)]
    # "## Subject" + "### ਕਰਤਾ": one section titled in both languages
    joined = []
    for title, body in parts:
        if joined and not joined[-1][1] and not _gurmukhi(joined[-1][0]) and _gurmukhi(title):
            joined[-1] = (f"{joined[-1][0]} · {title}", body)
        else:
            joined.append((title, body))
    parts = [(t, b) for t, b in joined if b]
    langs = (True,) if pa_book else (False, True)

    def build(count, size, with_tables, cut=False):
        out = []
        for title, body in parts:
            got = [p for pa in langs for p in _s_points(body, pa, size, count)]
            table = next((t for t in (_s_table(x, 25 if cut else 14, 2400 if cut else 1300, cut)
                           for k, x in body if k == "table") if t), "") \
                if with_tables else ""
            if not got and not table:
                continue
            out.append(f"## {_s_title(title)}")
            if got:
                out.append(got[0] if len(got) == 1 else "\n".join(f"- {p}" for p in got))
            if table:
                out.append(table)
        return out

    note = ("ਪੂਰੀ ਵਿਆਖਿਆ, ਉਦਾਹਰਨਾਂ ਅਤੇ ਅਭਿਆਸ ਪ੍ਰਸ਼ਨ ਹੇਠਾਂ ਦਿੱਤੀ PDF ਵਿੱਚ ਹਨ।" if pa_book else
            "The full explanation, examples and practice questions are in the PDF below.")
    out = []
    for plan in ((4, 320, True), (3, 280, True), (2, 240, True), (2, 220, False),
                 (1, 200, False)):
        out = build(*plan)
        if sum(map(len, out)) <= budget:
            break
    if sum(map(len, out)) < 2500:       # a list chapter: its list is the point
        out = build(5, 400, True, True)
    while out and sum(map(len, out)) > budget:
        out.pop()
    while out and out[-1].startswith("## "):
        out.pop()
    return "\n\n".join(out + [note]) if out else ""


_O_JUNK = re.compile(r"[│├└─┌┐┘┬┴┼]|^[\s|↓↑→←✓✔]*$|^[\s\u0a3c-\u0a51ੰੱ,]*\S?$")
_O_LABEL = re.compile(r"^(examples?|functions?|features?|types?|uses?|advantages?|disadvantages?|"
                      r"characteristics|controls|stored in|location|note|removes|important terms|also called|"
                      r"ਸਥਾਨ|ਨੋਟ|ਹਟਾਉਂਦਾ ਹੈ|ਇੱਥੇ ਸਟੋਰ ਹੁੰਦਾ ਹੈ|ਮਹੱਤਵਪੂਰਨ ਸ਼ਬਦ|ਉਦਾਹਰਨ(?:ਾਂ)?|checks|definition|ਪਰਿਭਾਸ਼ਾ|ਕੰਮ|ਕਾਰਜ|ਵਿਸ਼ੇਸ਼ਤਾਵਾਂ|ਲਾਭ|ਫਾਇਦੇ|"
                      r"ਨੁਕਸਾਨ|ਕਿਸਮਾਂ|ਵਰਤੋਂ)\s*:?$", re.I)
_O_FACTS = re.compile(r"important (facts|points)|key (facts|points)|one[- ]line|revision|"
                      r"ਮਹੱਤਵਪੂਰਨ ਤੱਥ|ਮੁੱਖ ਤੱਥ|ਇੱਕ[- ]ਲਾਈਨ|ਇਕ[- ]ਲਾਈਨ|ਦੁਹਰਾਈ", re.I)
_O_ACRONYM = re.compile(r"^(?:[A-Z]{2,3}|BIOS|ASCII|MICR|NTFS|LASER|[A-Z]*\d[A-Z0-9]*)$")


def _o_title(text):
    """A heading as a person would type it: no number, no ALL CAPS."""
    text = _s_title(re.sub(r"^[✓✔•\s]+", "", text))
    letters = re.sub(r"[^A-Za-z]", "", text)
    if len(letters) > 4 and letters.isupper():
        small = {"OF", "THE", "AND", "FOR", "IN", "TO", "ON", "BY", "IS", "AS", "AT", "OR", "VS"}
        words = [w if _O_ACRONYM.match(w.strip("()")) and w not in small else w.lower()
                 for w in text.split()]
        text = " ".join(words)
        text = text[:1].upper() + text[1:]
        text = re.sub(r"\(([a-z])", lambda m: "(" + m.group(1).upper(), text)
    return text


def _o_blocks(blocks):
    """Some books set their sub-headings as bold or ALL-CAPS lines: read them
    as `####`, but keep "Examples" and a numbered item as what they are."""
    out = []
    for kind, text in blocks:
        plain = re.sub(r"^[✓✔•]\s*", "", text).strip()
        latin = re.sub(r"[^A-Za-z]", "", plain)
        caps = len(latin) > 5 and latin.isupper() and " " in plain and len(plain) <= 70
        if kind == "label" and not _O_LABEL.match(plain) \
                and (caps or not re.match(r"^\d{1,2}\.", plain)) and not _O_JUNK.match(plain):
            out.append(("h4", plain))
        elif kind == "text" and (caps or re.search(r" vs\.? ", plain)) \
                and not re.search(r"[.।?!:]$", plain) and len(plain) <= 70:
            out.append(("h4", plain))
        else:
            out.append(("text" if kind == "label" else kind, plain if kind != "table" else text))
    return out


def _o_lines(body, deep):
    """One section's statements, each whole: a definition stays a sentence, a
    numbered mini-heading takes the line under it, a list of examples becomes
    one line. `deep` is how many of them to keep."""
    texts = [(k, re.sub(r"\s*[✓✔]\s*", " ", t).strip()) for k, t in body
             if k in ("text", "label") and not _O_JUNK.match(t)]
    out, i = [], 0
    while i < len(texts) and len(texts[i][1]) <= 42 and not _O_LABEL.match(texts[i][1]) \
            and not re.search(r"[.।:=→]|^\d", texts[i][1]):
        i += 1
    if i >= 3:                              # the heading's own list
        names = [t for _, t in texts[:min(i, 8)]]
        out.append(", ".join(names) + ("।" if _gurmukhi(" ".join(names)) else "."))
    else:
        i = 0
    while i < len(texts):
        line = texts[i][1]
        nxt = texts[i + 1][1] if i + 1 < len(texts) else ""
        num = re.match(r"^\d{1,2}\.\s+(.{3,48})$", line)
        if _O_LABEL.match(line):
            items, j = [], i + 1
            while j < len(texts) and len(texts[j][1]) <= 42 and not _O_LABEL.match(texts[j][1]) \
                    and not re.match(r"^\d{1,2}\.\s", texts[j][1]) and "=" not in texts[j][1]:
                items.append(texts[j][1].rstrip(" .।"))
                j += 1
            if len(items) >= 2:
                end = "।" if _gurmukhi(" ".join(items)) else "."
                out.append(f"**{line.rstrip(': ').capitalize()}:** {', '.join(items[:7])}{end}")
            i = max(j, i + 1)
            continue
        if num and re.search(r"[.।]$", nxt) and not re.match(r"^\d", nxt) and len(nxt) <= 260:
            out.append(f"**{_o_title(num.group(1))}:** {nxt}")
            i += 2
            continue
        if re.search(r"[.।?!]$", line) and 25 <= len(line) <= 330 \
                and not _S_NOISE.match(line) and not _S_REF.search(line):
            out.append(line)
        i += 1
    seen, keep = set(), []
    for line in out:
        key = norm(line)
        if key not in seen:
            seen.add(key)
            keep.append(line)
    return keep[:deep]


def _outline_summary(blocks, md, budget):
    """A chapter whose ideas sit under small sub-headings (`####`): every
    sub-heading stays on the page as `###`, with its definition, its list in
    one line and its table. This follows "Study chapter pages" in CLAUDE.md;
    the questions, the real papers and the FAQ are added by hand."""
    pa_book = len(_GUR.findall(md)) > len(re.findall(r"[A-Za-z]", md))
    tree, facts = [], []
    blocks = _o_blocks(blocks)
    for kind, text in blocks:
        if kind in ("h2", "h3", "h4"):
            if any(k == "facts" and len(b) > 3 for k, _, b in tree) and kind == "h4":
                tree.append(("skip", "", []))   # diagrams repeated at the end
            elif _S_SKIP.search(text) and not _O_FACTS.search(text):
                tree.append(("skip", "", []))
            elif _O_FACTS.search(text):
                tree.append(("facts", "", []))
            else:
                tree.append(("sub" if kind == "h4" else "top", _o_title(text), []))
        elif tree:
            tree[-1][2].append((kind, text))
    for kind, _, body in tree:
        if kind == "facts" and not facts:       # two fact lists say one thing
            facts = [t for t in (re.sub(r"\s*[✓✔]\s*", " ", t).strip() for k, t in body if k == "text")
                     if 15 <= len(t) <= 160 and re.search(r"[.।]$", t)][:8]

    def build(deep, with_tables):
        out, last = [], ""
        for kind, title, body in tree:
            if kind not in ("top", "sub"):
                continue
            lines = _o_lines(body, deep)
            table = next((t for t in (_s_table(x) for k, x in body if k == "table") if t), "") \
                if with_tables else ""
            if kind == "sub" and not lines and not table:
                continue
            if norm(title) == last:
                title = ""
            if title:
                out.append(f"{'##' if kind == 'top' else '###'} {title}")
                last = norm(title)
            prose = [x for x in lines if not x.startswith("**")]
            marked = [x for x in lines if x.startswith("**")]
            if prose:
                out.append(" ".join(prose))
            if marked:
                out.append("\n".join(f"- {x}" for x in marked) if len(marked) > 1 else marked[0])
            if table:
                out.append(table)
        done = []
        tip = "ਪ੍ਰੀਖਿਆ ਨੁਕਤਾ" if pa_book else "Exam tip"
        for i, x in enumerate(out):             # a heading with nothing under it
            after = out[i + 1] if i + 1 < len(out) else "## "
            if x.startswith("### ") and after.startswith("#") \
                    or x.startswith("## ") and after.startswith("## "):
                continue
            if re.match(r"### (exam (point|tip)|ਪ੍ਰੀਖਿਆ (ਨੁਕਤਾ|ਲਈ))", x, re.I):
                continue
            if i and re.match(r"### (exam (point|tip)|ਪ੍ਰੀਖਿਆ (ਨੁਕਤਾ|ਲਈ))", out[i - 1], re.I):
                x = f"> **{tip}:** {x}"
            done.append(x)
        return done

    out = []
    for plan in ((8, True), (6, True), (4, True), (3, True), (2, True), (2, False), (1, False)):
        out = build(*plan)
        if sum(map(len, out)) <= budget - 900:
            break
    if sum(x.startswith("#") for x in out) < 6 or sum(map(len, out)) > budget:
        return ""
    if facts:
        out += ["## ਝਟਪਟ ਦੁਹਰਾਈ" if pa_book else "## Quick revision",
                "\n".join(f"- {f}" for f in facts)]
    return "\n\n".join(out)


def chapter_summary(md, budget=CHAPTER_LIMIT):
    """The page of a long chapter: its idea, its tables, its methods and its
    traps in about a thousand words, taken from the book's own sentences.
    "" when the book has no readable structure."""
    blocks = _s_parse(md)
    if sum(k == "type" for k, _ in blocks) >= 3:
        page = _types_summary(blocks, budget)
    else:
        page = ""
        if sum(k == "h4" for k, _ in _o_blocks(blocks)) >= 4:
            # never the whole book: at most three quarters
            page = _outline_summary(blocks, md, min(budget, len(md) * 3 // 4))
        if len(page) < 4000:
            page = max(page, _sections_summary(blocks, md, budget), key=len)
    return page.strip() + "\n" if page else ""


def page_text(pdf, md):
    """What goes on the site for this PDF. The full text of a long PDF is
    never published: a chapter gets its summary, a magazine its highlights,
    and a file neither can read keeps its PDF preview ("")."""
    study = COLLECTIONS[0] in rel(pdf).split("/")
    if len(md) <= (CHAPTER_LIMIT if study else FULL_LIMIT):
        return md
    return ("" if study else highlights(md)) or chapter_summary(md)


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
            full = convert(pdf)
            md = page_text(pdf, full)
        except Exception as exc:          # one bad file never stops a publish
            print(f"  ⚠ could not read {pdf.relative_to(ROOT)}: {exc}")
            continue
        broken = garbled(full)
        if broken or len(md) < 400:
            skipped[rel(pdf)] = fingerprint(pdf)
            save_skipped(skipped)
        if broken:
            print(f"  ⚠ {pdf.relative_to(ROOT)}: the PDF's text layer is damaged "
                  f"({broken}) - left as a PDF preview. Export it again from the "
                  f"source file (not \"Print to PDF\") and it will be written out.")
            continue
        if len(md) < 400:
            why = ("no headings to summarise it by" if len(full) > 2000
                   else "too little text in the PDF (scanned?)")
            print(f"  ⚠ {pdf.relative_to(ROOT)}: {why} - left as a PDF preview")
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
