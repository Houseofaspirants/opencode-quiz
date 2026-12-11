#!/usr/bin/env python3
"""pyq_search.py | House of Aspirants - find a chapter's questions in the real papers.

    python3 scripts/pyq_search.py "bios|compiler|booting"
    python3 scripts/pyq_search.py "kharif|rabi" --exam psssb --max 20

Used when a study chapter gets its "Asked in real papers" section ("Study
chapter pages" in CLAUDE.md). It reads every question paper PDF under
content/previous-year-questions/ and prints each question that matches, with
the exam, the file and the page. In an official response sheet the correct
option is printed in green: that option is marked [OFFICIAL]. Where no option
is marked, the paper carries no answer: check the key PDF, or work it out and
say on the page that the answer is ours.

Scanned papers have no text layer and are counted, never guessed at.
The text is cached in .venv-pdf/pyq-text.json (git-ignored).
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pdf_to_page  # noqa: E402  (its .venv-pdf has PyMuPDF)

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "content" / "previous-year-questions"
CACHE = ROOT / ".venv-pdf" / "pyq-text.json"
Q_MARK = re.compile(r"^Q\s*\.?\s*(?:No\.?)?\s*\d{1,3}\b|^Question Number\s*:", re.I)
Q_NUMBER = re.compile(r"^\d{1,3}\s*[.)](?:\s|$)")


def is_green(rgb):
    r, g, b = rgb >> 16 & 255, rgb >> 8 & 255, rgb & 255
    return g > 120 and g > r * 1.6 and g > b * 1.6


def read(pdf, pymupdf):
    """[[page, line, green], …]"""
    out = []
    with pymupdf.open(pdf) as doc:
        for n, page in enumerate(doc, 1):
            for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
                for line in block.get("lines", []):
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    text = "".join(s["text"] for s in line["spans"]).strip()
                    if text:
                        out.append([n, text, any(is_green(s["color"]) for s in spans)])
    return out


def corpus():
    if not pdf_to_page.ensure_pymupdf():
        sys.exit("PyMuPDF unavailable")
    import pymupdf
    try:
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    fresh = {}
    for pdf in sorted(BASE.rglob("*.pdf")):
        if re.search(r"answer-key|syllabus", pdf.name):
            continue
        name = pdf.relative_to(BASE).as_posix()
        stamp = f"{pdf.stat().st_size}:{int(pdf.stat().st_mtime)}"
        old = cache.get(name)
        if old and old["stamp"] == stamp:
            fresh[name] = old
            continue
        try:
            lines = read(pdf, pymupdf)
        except Exception as exc:            # one bad file never stops a search
            print(f"  ⚠ could not read {name}: {exc}", file=sys.stderr)
            lines = []
        fresh[name] = {"stamp": stamp, "lines": lines}
    CACHE.write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
    return fresh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pattern", help="regular expression, case ignored")
    ap.add_argument("--exam", default="", help="only folders whose name contains this")
    ap.add_argument("--max", type=int, default=60)
    args = ap.parse_args()
    rx = re.compile(args.pattern, re.I)
    found = scanned = read_ok = 0
    for name, doc in corpus().items():
        if args.exam not in name:
            continue
        lines = doc["lines"]
        if sum(len(t) for _, t, _ in lines) < 1500:
            scanned += 1
            continue
        read_ok += 1
        # "Q.12" papers number their options "1." - there only "Q" starts a question
        starts = [i for i, (_, t, _) in enumerate(lines) if Q_MARK.match(t)]
        if len(starts) < 20:
            starts = [i for i, (_, t, _) in enumerate(lines) if Q_NUMBER.match(t)] or [0]
        for a, b in zip(starts, starts[1:] + [len(lines)]):
            block = lines[a:min(b, a + 24)]
            if not any(rx.search(t) for _, t, _ in block):
                continue
            found += 1
            if found > args.max:
                continue
            print(f"\n## {name} p{block[0][0]}")
            for _, text, green in block:
                if not re.search(r"(?:Option|Question) ID|^Status|^Chosen", text):
                    print(f"   {'[OFFICIAL] ' if green else ''}{text[:200]}")
    print(f"\n{found} question(s) in {read_ok} readable papers; {scanned} scanned "
          f"paper(s) have no text and were not searched.")


if __name__ == "__main__":
    main()
