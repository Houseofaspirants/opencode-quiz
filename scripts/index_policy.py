"""index_policy.py - thin page families kept out of Google's index.

AdSense rejected the site for "low-value content" (Dec 2026) and Search Console
showed ~1k pages "Discovered/Crawled - currently not indexed". Most of them were
template pages with little text of their own: per-exam sub-pages, tag/category
archives, chapter part-lists, month lists and the interactive quiz shells
(the same questions are readable on the topic-* page).

These pages stay crawlable and keep every link (robots "noindex, follow"), but
they are not offered to Google: no index, no sitemap entry. The families live
in data/noindex.json -> "patterns" so the list is data, not code.

Pattern syntax: a path relative to the site root, where `*` matches any run of
characters except "/". The same matcher is implemented in build-index.mjs
(noindexPatternMatch) - change both together.

Used by:
  build_content.py, build_landing_pages.py  -> apply(): rewrite robots meta
  build_index.py (+ build-index.mjs)        -> sitemap filter
  seo_check.py                              -> NOINDEX_PAGES
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX_ROBOTS = '<meta name="robots" content="index, follow">'
NOINDEX_ROBOTS = '<meta name="robots" content="noindex, follow">'


def patterns() -> list[str]:
    try:
        cfg = json.loads((ROOT / "data" / "noindex.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(p["glob"] if isinstance(p, dict) else p) for p in cfg.get("patterns", [])]


def _rx(glob: str) -> re.Pattern:
    return re.compile("^" + "[^/]*".join(re.escape(part) for part in glob.split("*")) + "$")


_COMPILED: list[re.Pattern] | None = None


def matches(rel_file: str) -> bool:
    """True when a site file (e.g. 'exams/x/salary.html') is in a noindex family."""
    global _COMPILED
    if _COMPILED is None:
        _COMPILED = [_rx(g) for g in patterns()]
    rel_file = rel_file.lstrip("/")
    return any(r.match(rel_file) for r in _COMPILED)


def url_matches(loc: str, base: str) -> bool:
    """Sitemap URL -> its file(s) -> matches(). Extensionless URLs map to
    <path>.html or <path>/index.html."""
    if not loc.startswith(base):
        return False
    rel = loc[len(base):].split("?", 1)[0].strip("/")
    if not rel:
        return matches("index.html")
    if (ROOT / (rel + ".html")).exists():
        return matches(rel + ".html")
    return matches(rel + "/index.html")


def files() -> list[str]:
    """Every existing HTML file in a noindex family (sorted, relative)."""
    globs = patterns()
    out = set()
    for g in globs:
        for p in ROOT.glob(g):
            rel = p.relative_to(ROOT).as_posix()
            if p.is_file() and matches(rel):
                out.add(rel)
    return sorted(out)


def apply(verbose: bool = True) -> int:
    """Rewrite robots meta to 'noindex, follow' on every family page.
    hreflang links stay: the quiz shell's language switch reads them, and
    Google simply ignores them on a noindex page. Idempotent; returns how
    many files changed."""
    changed = 0
    for rel in files():
        p = ROOT / rel
        html = p.read_text(encoding="utf-8")
        new = html.replace(INDEX_ROBOTS, NOINDEX_ROBOTS, 1)
        if new != html:
            p.write_text(new, encoding="utf-8")
            changed += 1
    if verbose:
        print(f"  index policy: {len(files())} thin page(s) noindex, follow "
              f"({changed} rewritten) - data/noindex.json patterns")
    return changed


if __name__ == "__main__":
    apply()
