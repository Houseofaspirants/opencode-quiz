#!/usr/bin/env python3
"""chapter_page_check.py | House of Aspirants - which study pages are weak?

    python3 scripts/chapter_page_check.py          # weak pages and why
    python3 scripts/chapter_page_check.py --all    # every page with its grade
    python3 scripts/chapter_page_check.py --todo   # good pages still to finish by hand

It holds each study chapter's `.page.md` against "Study chapter pages" in
CLAUDE.md. Grades:

    WEAK      a visitor gets too little, or raw PDF text: rewrite it
    GOOD      explains the chapter, but has no FAQ or no real-paper questions
    COMPLETE  also has a FAQ (metadata.json) and an "Asked in real papers" part

A weak page never stops a publish: a PDF dropped in today must go live today.
Only a page marked finished (it has a FAQ) fails the check when it is weak.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "content" / "study-material"
MIN_WORDS = 350


def faults(md):
    out = []
    words = len(re.findall(r"[\w਀-੿]+", md))
    heads = re.findall(r"^#{2,4} (.+)$", md, re.M)
    if words < MIN_WORDS:
        out.append(f"only {words} words")
    if len(heads) < 4:
        out.append(f"only {len(heads)} headings")
    caps = [h for h in (re.sub(r"\([^)]*\)", "", h) for h in heads) if len(h.split()) > 1
            and re.search(r"[A-Z]{7,}", h)
            and re.sub(r"[^A-Za-z]", "", h).isupper()]
    if caps:
        out.append(f"{len(caps)} ALL-CAPS heading(s)")
    if re.search(r"^\s*[-*]?\s*[├└│✓✔]", md, re.M):
        out.append("raw PDF marks (✓ ├ │)")
    if re.search(r"(?:full|solved|complete)[^.\n]{0,90}\bin the PDF below", md, re.I) \
            or "ਹੇਠਾਂ ਦਿੱਤੀ PDF ਵਿੱਚ ਹਨ" in md:
        out.append("sends the reader to the PDF instead of explaining")
    facts = [h for h in heads if re.search(
        r"important facts|one[- ]line|ਇੱਕ-ਲਾਈਨ|ਮਹੱਤਵਪੂਰਨ ਤੱਥ", h, re.I)]
    if len(facts) > 1:
        out.append("two fact lists that say the same thing")
    return out


def sidecar(pdf):
    """This PDF's own entry: the nearest metadata.json that names it."""
    folder = pdf.parent
    while folder != BASE.parent:
        try:
            entry = json.loads((folder / "metadata.json").read_text(encoding="utf-8")).get(pdf.name)
        except (OSError, ValueError):
            entry = None
        if isinstance(entry, dict):
            return entry
        folder = folder.parent
    return {}


def main():
    grades = {"WEAK": [], "GOOD": [], "COMPLETE": []}
    broken = 0
    for pdf in sorted(BASE.rglob("*.pdf")):
        page = pdf.with_name(pdf.stem + ".page.md")
        name = pdf.relative_to(BASE).as_posix()
        if not page.exists():
            grades["WEAK"].append((name, ["no page text: the PDF is only previewed"]))
            continue
        md = page.read_text(encoding="utf-8")
        bad = faults(md)
        faq = bool(sidecar(pdf).get("faq"))
        missing = ([] if faq else ["no FAQ"])
        if not re.search(r"^## .*(?:real papers|ਅਸਲੀ ਪੇਪਰ)", md, re.M | re.I):
            missing.append("no real-paper questions")
        if not re.search(r"\]\(/", md):
            missing.append("no link to the MCQs or the next chapter")
        if bad:
            grades["WEAK"].append((name, bad))
            broken += faq
        else:
            grades["GOOD" if missing else "COMPLETE"].append((name, missing))
    show = (("WEAK", "GOOD", "COMPLETE") if "--all" in sys.argv else
            ("WEAK", "GOOD") if "--todo" in sys.argv else ("WEAK",))
    for grade in show:
        for name, why in grades[grade]:
            print(f"  {'⚠ ' if grade == 'WEAK' else ''}{grade:8} {name}"
                  f"{': ' + ', '.join(why) if why else ''}")
    print("study pages: " + ", ".join(f"{len(v)} {k.lower()}" for k, v in grades.items()))
    if broken:
        print(f"❌ {broken} page(s) with a FAQ are weak - fix them (CLAUDE.md, Study chapter pages)")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
