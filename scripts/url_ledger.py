#!/usr/bin/env python3
"""url_ledger.py - "a published URL never stops working" (run by ci.sh).

Every URL the site has ever published is listed, one per line, in
config/published-urls.txt. The list only grows: a URL is never taken out.

  --check   (ci.sh) fail if any URL in the ledger no longer answers - neither
            a page on disk (directly, through cleanUrls, or as
            <dir>/index.html) nor a vercel.json redirect whose destination
            answers. Pages on disk that are not in the ledger yet are listed
            as a reminder; they do not fail the build.
  --update  (publish.sh) add every page on disk and every redirect source to
            the ledger. Nothing is ever removed.

Why: Google ranks a URL, not a page. Every rename sends Google back to zero
for that page (944 redirects had piled up in vercel.json by December 2026).
So: never rename or delete a published page. If a page truly has to move, add
a 301 in vercel.json from the old URL to the new one in the same commit, and
this check stays green.

Usage: python3 scripts/url_ledger.py --check | --update
"""
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "config" / "published-urls.txt"
SKIP_DIRS = {".git", "node_modules", "templates", "Claude outputs", "content",
             "__pycache__", ".vercel", ".github", "dist", ".wrangler",
             "cloudflare", "scripts", "assets", "data", "questions", "config"}
SKIP_FILES = {"404.html"}
HEADER = (
    "# Every URL houseofaspirants.in has published. Append-only: never delete a\n"
    "# line. scripts/ci.sh fails if one of these stops answering. To move a page,\n"
    "# add a 301 in vercel.json from the old URL to the new one.\n"
    "# Maintained by scripts/url_ledger.py --update (run by publish.sh).\n"
)


def redirects():
    cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    return {r["source"]: r["destination"] for r in cfg.get("redirects", [])
            if not r.get("has") and ":" not in r["source"] and "(" not in r["source"]}


REDIRECTS = redirects()


def on_disk(path):
    rel = path.strip("/")
    if not rel:
        return (ROOT / "index.html").is_file()
    if rel.split("/")[0] in SKIP_DIRS:
        return False
    target = ROOT / rel
    return (target.is_file() or Path(str(target) + ".html").is_file()
            or (target / "index.html").is_file())


def answers(path, hops=0):
    """Does the live site answer `path` with a page (after redirects)?"""
    path = "/" + path.lstrip("/")
    if path in REDIRECTS and hops < 5:
        dest = REDIRECTS[path]
        if urlsplit(dest).netloc:
            return True
        return answers(urlsplit(dest).path, hops + 1)
    return on_disk(path)


def pages():
    """Clean URL of every HTML page the site serves."""
    out = set()
    for p in ROOT.rglob("*.html"):
        rel = p.relative_to(ROOT)
        if (rel.parts[0] in SKIP_DIRS or rel.name in SKIP_FILES
                or any(x.startswith(".") for x in rel.parts)):
            continue
        s = rel.as_posix()
        if s == "index.html":
            out.add("/")
        elif s.endswith("/index.html"):
            out.add("/" + s[: -len("/index.html")])
        else:
            out.add("/" + s[: -len(".html")])
    return out


def read_ledger():
    if not LEDGER.is_file():
        return []
    return [ln.strip() for ln in LEDGER.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")]


def update():
    old = read_ledger()
    urls = set(old) | pages() | set(REDIRECTS)
    LEDGER.parent.mkdir(exist_ok=True)
    LEDGER.write_text(HEADER + "".join(u + "\n" for u in sorted(urls)),
                      encoding="utf-8")
    print(f"  url ledger: {len(urls)} URLs ({len(urls) - len(set(old))} new)")
    return 0


def check():
    ledger = read_ledger()
    if not ledger:
        print("  FAIL config/published-urls.txt is missing or empty - run "
              "python3 scripts/url_ledger.py --update", file=sys.stderr)
        return 1
    broken = [u for u in ledger if not answers(u)]
    known = set(ledger)
    unrecorded = sorted(pages() - known)
    if unrecorded:
        print(f"  note: {len(unrecorded)} page(s) not in the URL ledger yet "
              f"(publish.sh adds them), e.g. {', '.join(unrecorded[:3])}")
    if broken:
        for u in broken:
            print(f"  FAIL published URL no longer answers: {u}", file=sys.stderr)
        print(f"url_ledger: {len(broken)} published URL(s) would now 404. Put the "
              "page back, or add a 301 in vercel.json from the old URL to its new "
              "home.", file=sys.stderr)
        return 1
    print(f"  url ledger OK ({len(ledger)} published URLs all still answer)")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--update"]:
        sys.exit(update())
    if sys.argv[1:] == ["--check"]:
        sys.exit(check())
    print(__doc__, file=sys.stderr)
    sys.exit(2)
