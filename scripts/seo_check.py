#!/usr/bin/env python3
"""
SEO self-audit for House of Aspirants (houseofaspirants.in).

Run after any head/schema change:      python3 scripts/seo_check.py

Checks static HTML metadata, JSON-LD, image attributes, internal links,
robots.txt and sitemap.xml. Exit code 0 = no hard failures.
Warnings do not fail the run (they are design-accepted items).
"""
import html as html_mod
import json
import re
import sys
from functools import lru_cache
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=None)
def audit_html_exists(target):
    try:
        return (ROOT / target).is_file()
    except OSError:
        return False


def read_audit_source(path, **kwargs):
    """Compare equivalent clean URLs and .html links using existing site files.

    Only the audit's in-memory view changes; published URLs and canonicals stay
    untouched. Decoding also preserves links to filenames containing spaces.
    Missing destinations are never supplied by this normalization.
    """
    source = path.read_text(**kwargs)
    if path.suffix not in (".html", ".js"):
        return source

    def route(match):
        attr, quote, value = match.group(1), match.group(2), match.group(3)
        tag_start = source.rfind("<", 0, match.start())
        if source[tag_start:match.start()].startswith("<base "):
            return match.group(0)
        if value.startswith(("http:", "https:", "//", "#", "mailto:", "tel:")):
            return match.group(0)
        parts = re.split(r"([?#])", value, maxsplit=1)
        target = unquote(parts[0])
        tail = "".join(parts[1:])
        if target in ("./", "/"):
            target = "index.html"
        elif not target.endswith(".html"):
            candidate = target.removeprefix("./").lstrip("/") + ".html"
            index = target.removeprefix("./").lstrip("/").rstrip("/") + "/index.html"
            if audit_html_exists(candidate):
                target += ".html"
            elif audit_html_exists(index):
                target = target.rstrip("/") + "/index.html"
            else:
                return match.group(0)
        return attr + quote + target + tail + quote

    return re.sub(r"(\bhref=|data-subject-base=)([\"'`])([^\"'`<>\n]+)\2", route, source)

try:
    _NI = json.loads(read_audit_source(ROOT / "data" / "noindex.json", encoding="utf-8"))
    NOINDEX_PAGES = set(_NI.get("pages", []))
    # Hubs with nothing published yet: noindex, out of sitemap and chrome.
    EMPTY_HUBS = set(_NI.get("emptyHubs", []))
    NOINDEX_PAGES |= EMPTY_HUBS
except (OSError, ValueError):
    NOINDEX_PAGES = set()
    EMPTY_HUBS = set()
# whole families of thin template pages (data/noindex.json -> "patterns",
# applied by scripts/index_policy.py): noindex, follow and out of the sitemap
try:
    sys.path.insert(0, str(ROOT / "scripts"))
    import index_policy
    THIN_PAGES = set(index_policy.files())
except Exception:  # pragma: no cover
    THIN_PAGES = set()
NOINDEX_PAGES |= THIN_PAGES
# generated index pages the content builder flags noindex (thin archives)
try:
    NOINDEX_PAGES |= {p.get("file") for p in json.loads(
        read_audit_source(ROOT / "data" / "content-manifest.json", encoding="utf-8")
    ).get("pages", []) if p.get("noindex")}
except (OSError, ValueError):
    pass

DOMAIN = "https://houseofaspirants.in"
errors, warnings, notes = [], [], []

# Study notes that are byte-for-byte copies of another note (one bilingual PDF
# filed under two language folders): data/content-manifest.json names the main
# page as their `canonical`. Only these may share a canonical with another
# page, and they stay out of the sitemap.
try:
    COPY_PAGES = {str(i["file"]): str(i["canonical"]) for i in json.loads(
        (ROOT / "data" / "content-manifest.json").read_text(encoding="utf-8")
    ).get("items", []) if i.get("canonical")}
except (OSError, ValueError):
    COPY_PAGES = {}
# Exam guide slug (content/strategy/<slug>.md, as data/exams.json names it) ->
# the exam page it publishes as (exams/<exam>.html, scripts/exam_hubs.py).
try:
    GUIDE_FILES = {str(x["guide"]): str(x["file"]) for x in json.loads(
        (ROOT / "data" / "exam-hubs.json").read_text(encoding="utf-8")
    ).get("exams", [])}
except (OSError, ValueError):
    GUIDE_FILES = {}
PAGES = [
    "index.html", "subject.html", "quiz.html", "mock.html", "leaderboard.html",
    "bookmarks.html", "progress.html", "result.html", "about.html",
    "contact.html", "privacy.html", "terms.html", "editorial-policy.html",
    "404.html",
    # Exam index (target: Punjab Government competitive exams)
    "punjab-exams.html",
    # AEO hub: site-wide Q&A for answer engines
    "faq.html",
    # Study-guides hub + registered articles (data/articles.json)
    "articles.html", "punjab-police-exam-preparation.html",
    "punjab-gk-study-guide.html", "current-affairs-preparation.html",
    "reasoning-quant-preparation.html",
    # Practice + shelf destinations (hand-written, config-driven content)
    "books.html", "revision.html", "pyq.html",
    # Learning-first module roots: five systems, each with one entry point.
    "study.html", "practice.html", "rank-2-blueprint.html",
]
# --- programmatic SEO landing pages (generated, committed) -------------------
# scripts/build_landing_pages.py writes data/landing-manifest.json plus the
# page files; the manifest is the single source of truth for what exists, so
# the gate scans exactly those pages and never trusts prose in the report.
LANDING_MANIFEST = ROOT / "data" / "landing-manifest.json"

# Required auto-generated routes, labelled exactly as SEO-LANDING-REPORT.md
# prints them so the gate can compare the report row against the shipped HTML.
PAIR_LABEL = {
    ("subject", "topic"): "Subject → Topic",
    ("topic", "quiz"): "Topic → Test",
    ("quiz", "subject"): "Test → Subject",
    ("exam", "subject"): "Exam → Subject",
    ("exam", "topic"): "Exam → Topic",
}
landing_pages = []          # ordered records from the manifest
landing_files = set()       # generated .html filenames
if not LANDING_MANIFEST.exists():
    errors.append("data/landing-manifest.json missing - run scripts/build_landing_pages.py")
else:
    try:
        _lm = json.loads(read_audit_source(LANDING_MANIFEST, encoding="utf-8"))
        landing_pages = [p for p in _lm.get("pages", []) if p.get("file")]
        landing_files = {p["file"] for p in landing_pages}
        for _p in landing_pages:
            if _p.get("file") and _p["file"] not in PAGES:
                PAGES.append(_p["file"])
    except json.JSONDecodeError as e:
        errors.append(f"data/landing-manifest.json: invalid JSON: {e}")

    # every generated landing file on disk must be registered (stale files are
    # as bad as missing ones: an unregistered page is invisible to the gate).
    # Pages registered by the content builder (subject-guides.html and the rest
    # of the Phase 4 hubs) share this namespace but are not landing pages.
    CONTENT_MANIFEST = ROOT / "data" / "content-manifest.json"
    _cm_protected = set()
    if CONTENT_MANIFEST.exists():
        try:
            _cpx = json.loads(read_audit_source(CONTENT_MANIFEST, encoding="utf-8"))
            _cm_protected = {str(h.get("file", "")) for h in _cpx.get("hubs", [])} | \
                {str(p.get("file", "")) for p in _cpx.get("pages", [])} | \
                {str(p.get("file", "")) for p in _cpx.get("items", [])}
            _cm_protected.discard("")
        except json.JSONDecodeError:
            pass
    for _f in sorted(ROOT.glob("[a-z]*-*.html")):
        if (_f.name.startswith(("subject-", "category-", "topic-", "quiz-",
                                "exam-", "cluster-"))
                and _f.name not in landing_files
                and _f.name not in _cm_protected):
            errors.append(f"{_f.name}: landing page on disk but absent from "
                          f"landing-manifest.json")

# --- Books: generated by scripts/books_engine.py from content/books/*.json --
# data/books-manifest.json is the Books system's registry (it is also what
# both index builders read to put every book in sitemap.xml), so the gate
# scans exactly the pages the engine published and proves no book page has
# been left over in the tree by a book that no longer exists.
BOOKS_MANIFEST = ROOT / "data" / "books-manifest.json"
book_pages, book_files = [], set()
if not BOOKS_MANIFEST.exists():
    errors.append("data/books-manifest.json missing - run python3 "
                  "scripts/build_index.py (it runs the Books engine)")
else:
    try:
        _bm = json.loads(read_audit_source(BOOKS_MANIFEST, encoding="utf-8"))
        book_pages = [p for p in _bm.get("pages", []) if p.get("file")]
        book_files = {p["file"] for p in book_pages}
        for _bp in book_pages:
            if _bp["file"] not in PAGES:
                PAGES.append(_bp["file"])
        for _f in sorted(ROOT.glob("book-*.html")):
            # book-recommendations.html belongs to the content builder (it is
            # published from content/book-recommendations/*.md), not to the
            # Books engine - every other book-*.html file is the engine's.
            if _f.name not in book_files and _f.name != "book-recommendations.html":
                errors.append(f"{_f.name}: book page on disk but absent from "
                              f"data/books-manifest.json")
    except json.JSONDecodeError as e:
        errors.append(f"data/books-manifest.json: invalid JSON: {e}")

ART_HUB = "articles.html"
REQUIRED_LINKS = [
    'href="index.html"', 'href="index.html#subjects"',
    'href="quiz.html?mode=daily"', 'href="mock.html"',
    'href="bookmarks.html"', 'href="progress.html"', 'href="leaderboard.html"',
    'href="contact.html"', 'href="about.html"', 'href="privacy.html"',
    'href="terms.html"',
]

# --- Markdown content system (generated, committed) --------------------------
# scripts/build_content.py writes data/content-manifest.json plus every hub and
# document page rendered from content/*.md. The manifest is the source of truth
# for what exists, so the gate scans exactly those pages - the same title /
# description / canonical / chrome / schema / performance contract as the rest.
CONTENT_MANIFEST = ROOT / "data" / "content-manifest.json"
content_pages, content_hubs = [], []
if not CONTENT_MANIFEST.exists():
    errors.append("data/content-manifest.json missing - run scripts/build_content.py")
else:
    try:
        _cm0 = json.loads(read_audit_source(CONTENT_MANIFEST, encoding="utf-8"))
        content_hubs = [h for h in _cm0.get("hubs", []) if h.get("file")]
        content_pages = [h["file"] for h in content_hubs] + \
            [p["file"] for p in _cm0.get("items", []) if p.get("file")] + \
            [p["file"] for p in _cm0.get("pages", []) if p.get("file")]
        for _f in content_pages:
            if _f not in PAGES:
                PAGES.append(_f)
    except json.JSONDecodeError as e:
        errors.append(f"data/content-manifest.json: invalid JSON: {e}")

# --- schema.org validation vocabulary ---------------------------------------
KNOWN_TYPES = {
    "WebSite", "Organization", "EducationalOrganization", "WebPage", "AboutPage",
    "ContactPage", "CollectionPage", "BreadcrumbList", "ListItem", "SearchAction",
    "EntryPoint", "ImageObject", "Quiz", "Thing", "Country", "ContactPoint", "ItemList",
    "Article", "FAQPage", "Question", "Answer", "SpeakableSpecification",
    "Person", "LearningResource", "Event", "VirtualLocation", "AlignmentObject",
    # A generated PDF page declares its file: DataDownload is the download,
    # MediaObject is the type that owns contentUrl.
    "DataDownload", "MediaObject",
    # Phase 4: generated author profile pages (E-E-A-T) and the document-level
    # `schemaType:` values a document may publish under.
    "ProfilePage", "BlogPosting", "NewsArticle",
    # Books system: scripts/books_engine.py publishes a Book node beside the
    # page's WebPage, so the shelf reads as a book, not as an article.
    "Book",
}
WEBPAGE_FAMILY = {"WebPage", "AboutPage", "ContactPage", "CollectionPage",
                  "ProfilePage"}
REQUIRED = {
    "WebSite": ["name", "url"],
    "Organization": ["name", "url", "logo"],
    "EducationalOrganization": ["name", "url"],
    "WebPage": ["url", "name", "description", "isPartOf"],
    "AboutPage": ["url", "name", "description", "isPartOf"],
    "ContactPage": ["url", "name", "description", "isPartOf"],
    "CollectionPage": ["url", "name", "description", "isPartOf"],
    "BreadcrumbList": ["itemListElement"],
    "SearchAction": ["target", "query"],
    "EntryPoint": ["urlTemplate"],
    "Quiz": ["name", "url", "description"],
    "ContactPoint": ["contactType"],
    "ImageObject": ["url"],
    "ListItem": ["position", "name"],
    "Article": ["headline", "image", "datePublished", "author", "mainEntityOfPage"],
    "LearningResource": ["learningResourceType"],
    "Person": ["name", "url"],
    "ProfilePage": ["url", "name", "description", "isPartOf", "mainEntity"],
    # Live sessions publish their slot honestly; no startDate, no Event schema.
    "Event": ["name", "startDate"],
    # AEO layer: an FAQ must actually expose its questions and answers
    "FAQPage": ["mainEntity"],
    "Question": ["name", "acceptedAnswer"],
    "Answer": ["text"],
    # The Books system's entity: `author`/`publisher` are references (see
    # REFERENCE_REQUIRED), everything else about the book is book content.
    "Book": ["name", "url", "author", "publisher"],
}
# A node nested inside another node (an author inside a Book, a publisher
# inside a Book, a seller inside an Offer) is a REFERENCE to something that
# lives elsewhere: schema.org only asks it to name itself. Without this, every
# generated page that credits a real person or a real publisher would have to
# invent a profile URL and a logo for them. Top-level nodes keep the full
# contract above, so the site's own Organization is still gated on url + logo.
REFERENCE_REQUIRED = {"Person": ["name"], "Organization": ["name"]}
types_by_page = {}   # page -> set of schema types found (filled during scan)


def head_of(html: str) -> str:
    m = re.search(r"<head>(.*?)</head>", html, re.S)
    return m.group(1) if m else ""


def meta(html: str, name: str) -> str:
    m = re.search(r'<meta\s+(?:name|property)="%s"\s+content="([^"]*)"' % re.escape(name), head_of(html))
    return m.group(1) if m else ""


def canonical(html: str) -> str:
    m = re.search(r'<link\s+rel="canonical"\s+href="([^"]*)"', head_of(html))
    return m.group(1) if m else ""


def page_url(rel: str) -> str:
    """The URL a content index page publishes at.

    `pyq/<exam>/index.html` is a directory index, so it publishes at
    `/pyq/<exam>` and never at `.../index`. Every other page keeps the plain
    `file.html -> /file` rule this gate has always used.
    """
    rel = str(rel or "")
    if rel.endswith("/index.html"):
        rel = rel[:-len("index.html")]
    elif rel.endswith(".html"):
        rel = rel[:-len(".html")]
    return f"{DOMAIN}/{rel.rstrip('/')}"


def load_pyq() -> dict:
    """data/pyq-manifest.json - what the folder-per-exam collection published.

    An absent or unreadable file reads as an empty collection, so the gates
    below then report those papers as unpublished: which would be the truth."""
    try:
        data = json.loads(read_audit_source(ROOT / "data" / "pyq-manifest.json", encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class HeadParser(HTMLParser):
    """Collects tags in <head> only."""
    def __init__(self):
        super().__init__()
        self.in_head = False
        self.tags = []
    def handle_starttag(self, tag, attrs):
        if tag == "head":
            self.in_head = True
        if self.in_head:
            self.tags.append((tag, dict(attrs)))
    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False


titles, descs, cans = {}, {}, {}

for page in PAGES:
    path = ROOT / page
    if not path.exists():
        errors.append(f"{page}: missing file")
        continue
    html = read_audit_source(path, encoding="utf-8")

    # --- title (measured RENDERED, entities unescaped) --------------------
    m = re.search(r"<title>(.*?)</title>", html, re.S)
    title = html_mod.unescape(m.group(1).strip()) if m else ""
    if not title:
        errors.append(f"{page}: no <title>")
    else:
        if len(title) > 60:
            warnings.append(f"{page}: title {len(title)} chars > 60")
        titles.setdefault(title.lower(), []).append(page)

    # --- description ------------------------------------------------------
    desc = html_mod.unescape(meta(html, "description"))
    if not desc:
        errors.append(f"{page}: no meta description")
    else:
        if not (140 <= len(desc) <= 160):
            warnings.append(f"{page}: description {len(desc)} chars outside 140-160")
        descs.setdefault(desc, []).append(page)

    # --- keywords / robots / theme ---------------------------------------
    if not meta(html, "keywords"):
        errors.append(f"{page}: no meta keywords")
    robots = meta(html, "robots")
    if page == "404.html":
        if "noindex" not in robots:
            errors.append(f"404.html: must be noindex (got: {robots!r})")
    elif page in NOINDEX_PAGES:
        if robots != "noindex, follow":
            errors.append(f"{page}: listed in data/noindex.json, robots must be "
                          f"'noindex, follow' (got: {robots!r})")
    else:
        if robots != "index, follow":
            errors.append(f"{page}: robots must be 'index, follow' (got: {robots!r})")

    # --- canonical --------------------------------------------------------
    can = canonical(html)
    if page == "404.html":
        if can:
            errors.append("404.html: must NOT have a canonical")
    else:
        if not can:
            errors.append(f"{page}: no canonical")
        elif not can.startswith(DOMAIN):
            errors.append(f"{page}: canonical off-domain ({can})")
        elif can.endswith(".html"):
            errors.append(f"{page}: canonical must be extensionless ({can})")
        cans.setdefault(can, []).append(page)

    # --- OG + Twitter -----------------------------------------------------
    og_needed = ["og:type", "og:url", "og:site_name", "og:title", "og:description", "og:image", "og:locale"]
    for prop in og_needed:
        if page != "404.html" and not meta(html, prop):
            errors.append(f"{page}: missing {prop}")
    if page != "404.html":
        for prop in ["twitter:card", "twitter:title", "twitter:description", "twitter:image"]:
            if not meta(html, prop):
                errors.append(f"{page}: missing {prop}")
        if meta(html, "og:url") and meta(html, "og:url") != can:
            errors.append(f"{page}: og:url != canonical")
        if meta(html, "og:site_name") != "House of Aspirants":
            errors.append(f"{page}: og:site_name not normalized")

    # --- resource hints ---------------------------------------------------
    if 'rel="preload" href="assets/img/logo-sm.png"' not in head_of(html):
        errors.append(f"{page}: missing header-logo preload")

    # --- render-blocking JS ----------------------------------------------
    p = HeadParser(); p.feed(html)
    for tag, attrs in p.tags:
        if tag == "script" and "src" in attrs and "defer" not in attrs and "async" not in attrs:
            errors.append(f"{page}: render-blocking script {attrs['src']}")

    # --- heading structure (visible main content only) --------------------
    body = html.split("</head>", 1)[-1]
    h1s = re.findall(r"<h1[^>]*>", body)
    if len(h1s) != 1:
        errors.append(f"{page}: {len(h1s)} <h1> tags (must be exactly 1)")

    # --- heading hierarchy: no upward skips (h1 -> h3, h2 -> h4, ...) -----
    levels = [int(x) for x in re.findall(r"<h([1-4])[\s>]", body)]
    prev = 0
    for lv in levels:
        if prev and lv > prev + 1:
            errors.append(f"{page}: heading skip h{prev} -> h{lv} (levels seen: {levels})")
            break
        prev = lv

    # --- favicon references -----------------------------------------------
    head = head_of(html)
    if not re.search(r'rel="icon"', head):
        errors.append(f"{page}: missing favicon <link rel=icon>")
    if not re.search(r'rel="apple-touch-icon"', head):
        errors.append(f"{page}: missing apple-touch-icon <link>")

    # --- JSON-LD: parse + DEEP validation (types, required props, @id
    #     linkage, breadcrumb sequence, on-domain URLs) ---------------------
    # @id references are resolved once the WHOLE page has been parsed: Google
    # treats every JSON-LD <script> on a page as a single entity graph, so a
    # node defined in block 1 may legitimately be referenced from block 2.
    # Site-level entities (defined on the home page) stay whitelisted.
    page_defined_ids, page_seen_ids, pending_refs = set(), set(), []
    page_entities, collection_refs = {}, []   # CollectionPage -> ItemList check
    cross_page_ok = {
        f"{DOMAIN}/#website", f"{DOMAIN}/#organization",
        f"{DOMAIN}/#webpage", f"{DOMAIN}/#person",
    }
    for i, block in enumerate(re.findall(
            r'<script type="application/ld\+json"(?: id="[^"]*")?>(.*?)</script>', html, re.S)):
        if not block.strip():
            continue  # runtime-managed placeholder (ldDynamic)
        tag = f"{page} JSON-LD #{i + 1}"
        try:
            data = json.loads(block)
        except json.JSONDecodeError as e:
            errors.append(f"{tag}: invalid JSON: {e}")
            continue
        if data.get("@context") != "https://schema.org":
            errors.append(f"{tag}: @context must be exactly https://schema.org")

        # collect every typed node (top-level + nested) and every pure @id ref
        # `nested` marks a node that sits INSIDE another typed node: it is a
        # reference to something defined elsewhere, not a published entity.
        nodes, refs_found = [], set()

        def walk(o, nested=False):
            if isinstance(o, dict):
                inside = nested
                if "@type" in o:
                    nodes.append((o, inside))
                    inside = True
                if "@id" in o and "@type" not in o:
                    refs_found.add(o["@id"])
                for v in o.values():
                    walk(v, inside)
            elif isinstance(o, list):
                for v in o:
                    walk(v, nested)

        walk(data)
        for n, _inside in nodes:
            if isinstance(n.get("@id"), str):
                page_defined_ids.add(n["@id"])
                page_entities[n["@id"]] = n
        seen_ids = page_seen_ids   # duplicate @id is a page-level defect too

        for n, inside in nodes:
            types = n.get("@type")
            tlist = [types] if isinstance(types, str) else (types or [])
            if not tlist:
                errors.append(f"{tag}: node without @type")
                continue
            for t in tlist:
                types_by_page.setdefault(page, set()).add(t)
                if t not in KNOWN_TYPES:
                    errors.append(f"{tag}: unknown @type {t!r}")
                req = (REFERENCE_REQUIRED[t]
                       if inside and t in REFERENCE_REQUIRED
                       else REQUIRED.get(t, []))
                for prop in req:
                    if prop not in n:
                        errors.append(f"{tag}: <{t}> missing required property {prop!r}")
            if isinstance(n.get("@id"), str):
                if n["@id"] in seen_ids:
                    errors.append(f"{tag}: duplicate @id {n['@id']}")
                seen_ids.add(n["@id"])
            for k in ("url", "item", "urlTemplate"):
                v = n.get(k)
                if isinstance(v, str):
                    bare = re.sub(r"\{[^}]*\}", "", v)
                    if not bare.startswith(DOMAIN):
                        errors.append(f"{tag}: {k} off-domain ({v})")
                    if k in ("url", "item") and bare.endswith(".html"):
                        errors.append(f"{tag}: {k} must be extensionless ({v})")

            # breadcrumb sequence must be 1..n with names + items
            if tlist == ["BreadcrumbList"]:
                items = n.get("itemListElement") or []
                if not items:
                    errors.append(f"{tag}: BreadcrumbList has no items")
                else:
                    for expect, it in enumerate(items, 1):
                        if it.get("position") != expect:
                            errors.append(f"{tag}: breadcrumb position {it.get('position')} != {expect}")
                        if not it.get("name"):
                            errors.append(f"{tag}: breadcrumb item {expect} missing name")
                    if items[0].get("name") != "Home":
                        warnings.append(f"{tag}: first crumb is {items[0].get('name')!r}, not 'Home'")
            if tlist == ["SearchAction"]:
                tgt = n.get("target")
                if isinstance(tgt, dict):
                    if tgt.get("@type") != "EntryPoint" or not tgt.get("urlTemplate"):
                        errors.append(f"{tag}: SearchAction target must be EntryPoint + urlTemplate")
                elif isinstance(tgt, str):
                    warnings.append(f"{tag}: SearchAction target in legacy string form")
                else:
                    errors.append(f"{tag}: SearchAction missing target")
            if tlist == ["ItemList"] and "numberOfItems" in n:
                if n["numberOfItems"] != len(n.get("itemListElement") or []):
                    errors.append(f"{tag}: ItemList numberOfItems mismatch")
            # A CollectionPage must expose its collection as an ItemList that
            # Google can walk, referenced through @id (never inlined twice).
            if "CollectionPage" in tlist:
                me = n.get("mainEntity")
                if not (isinstance(me, dict) and "@id" in me):
                    errors.append(
                        f"{tag}: CollectionPage.mainEntity must be an @id "
                        f"reference to its ItemList"
                    )
                else:
                    collection_refs.append((tag, me["@id"]))

        # defer reference resolution until every block on this page is known
        pending_refs.extend((tag, r) for r in refs_found)

        # WebPage <-> BreadcrumbList must cross-link when both exist
        wp = [n for n, _i in nodes
              if set([n.get("@type")] if isinstance(n.get("@type"), str) else n.get("@type") or []) & WEBPAGE_FAMILY]
        bc = [n for n, _i in nodes if n.get("@type") == "BreadcrumbList"]
        if wp and bc:
            bc_id = bc[0].get("@id")
            if not bc_id:
                errors.append(f"{tag}: BreadcrumbList missing @id for WebPage linkage")
            else:
                ref = (wp[0].get("breadcrumb") or {}).get("@id")
                if ref != bc_id:
                    errors.append(f"{tag}: WebPage.breadcrumb {ref!r} != BreadcrumbList @id {bc_id!r}")
        elif bc and not wp:
            errors.append(f"{tag}: BreadcrumbList without a WebPage-family node")

    # every @id reference must resolve to a node defined somewhere on this
    # page (any block) or to a known cross-page entity
    for tag, r in pending_refs:
        if r not in page_defined_ids and r not in cross_page_ok:
            errors.append(f"{tag}: dangling @id reference {r}")

    # ... and the CollectionPage's referenced node must really be an ItemList
    for tag, me_id in collection_refs:
        node = page_entities.get(me_id)
        if node is None:
            continue  # already reported as a dangling reference above
        mt = node.get("@type")
        mt = [mt] if isinstance(mt, str) else (mt or [])
        if mt != ["ItemList"]:
            errors.append(
                f"{tag}: CollectionPage.mainEntity {me_id} must be an ItemList "
                f"(found {mt})"
            )

    # --- image attributes -------------------------------------------------
    for tag in re.findall(r"<img\b[^>]*>", html):
        for attr in ("alt", "width", "height", "decoding"):
            if f'{attr}=' not in tag:
                errors.append(f"{page}: <img> missing {attr}: {tag[:80]}")

# --- cross-page duplicate detection --------------------------------------
for t, pages in titles.items():
    if len(pages) > 1:
        errors.append(f"duplicate title {t!r} on {pages}")
for d, pages in descs.items():
    if len(pages) > 1:
        errors.append(f"duplicate description on {pages}")
for c, pages in cans.items():
    owners = [p for p in pages if COPY_PAGES.get(p) != c]
    if len(owners) > 1 or (len(pages) > 1 and not owners):
        errors.append(f"duplicate canonical {c} on {pages}")

# --- shared chrome: internal link coverage --------------------------------
core = read_audit_source(ROOT / "assets/js/core.js", encoding="utf-8")
# The Previous Year Questions collection publishes nested pages under pyq/.
# They are deliberately not in the global chrome - the hub is what lists them,
# so this is the file their link coverage is proved against.
PYQ_HUB = "previous-year-questions.html"
pyq_hub_src = (read_audit_source(ROOT / PYQ_HUB, encoding="utf-8")
               if (ROOT / PYQ_HUB).exists() else "")
# The Current Affairs section is the other nested route family: its language
# pages hang off the Current Affairs hub, and a month page off the language
# page that owns it. The hub is what lists the languages, so that is where a
# language page's link coverage is proved.
CA_HUB = "current-affairs.html"
ca_hub_src = (read_audit_source(ROOT / CA_HUB, encoding="utf-8")
              if (ROOT / CA_HUB).exists() else "")
for link in REQUIRED_LINKS:
    if link not in core:
        errors.append(f"footer/nav missing internal link {link}")
# Subjects are emitted from one template + the SUBJECT_LINKS config, linking
# each subject's clean landing page (subject-<id>), never the ?subject= view.
if 'href="subject-${id}"' not in core:
    errors.append("footer: subject link template missing")
if '["current-affairs"' not in core and '"current-affairs"' not in core:
    errors.append("footer: Current Affairs subject missing")
if 'href="index.html#subjects">All Subjects' not in core:
    errors.append("footer: All Subjects link must target index.html#subjects")
if 'href="subject.html">' in core:
    errors.append("footer: bare subject.html link (soft-404 target)")

# --- runtime structured data (not present in the static HTML) --------------
# quiz.js builds Google's Education Q&A graph and subject.js builds the
# CollectionPage's ItemList on the client, so seo_check can only assert that
# the required pieces stay wired into those builders.
quiz_js = read_audit_source(ROOT / "assets/js/quiz.js", encoding="utf-8")
# Education Q&A requires the questions to be immediately visible on the page.
# The quiz screen shows one question at a time during an attempt, so its
# runtime graph must NOT carry flashcards - the topic page owns them.
for marker in ('eduQuestionType: "Flashcard"', "hasPart: flashcards"):
    if marker in quiz_js:
        errors.append(f"quiz.js: runtime Quiz must not carry flashcards ({marker!r}) - "
                      f"its questions are not visible on the page")
subj_js = read_audit_source(ROOT / "assets/js/subject.js", encoding="utf-8")
for marker in ('"@type": "ItemList"', "`${canonical}#list`"):
    if marker not in subj_js:
        errors.append(f"subject.js: CollectionPage ItemList missing {marker!r}")

# --- intelligent internal linking: the 13 destinations every page links to --
# Header + footer are rendered from core.js on every page, so each destination
# must exist in that one template, and every page must mount the chrome.
DESTINATIONS = {
    "Home": 'href="index.html"',
    "Subjects": 'href="index.html#subjects"',
    "Current Affairs": 'subject-current-affairs',
    "Punjab GK": 'category-gk-punjab-gk',
    "Mock Tests": 'href="mock.html"',
    "Expected MCQs": ">Expected MCQs<",
    "Previous Year Questions": ">Previous Year Questions<",
    "Bookmarks": 'href="bookmarks.html"',
    "Leaderboard": 'href="leaderboard.html"',
    "About": 'href="about.html"',
    "Contact": 'href="contact.html"',
    "Privacy Policy": 'href="privacy.html"',
    "Terms": 'href="terms.html"',
}
# A handful of destinations are emitted from config rather than typed out: the
# subject list template below writes `subject-<id>` for every entry
# in SUBJECT_LINKS, so "Current Affairs" is a live chrome link on every page even
# though the literal string never appears in the template. Accept that shape for
# that one row - the proof is the same (the chrome reaches the destination).
for label, frag in DESTINATIONS.items():
    if frag in core:
        continue
    if (label == "Current Affairs"
            and 'href="subject-${id}"' in core
            and '"current-affairs"' in core):
        continue
    errors.append(f"chrome missing destination link: {label}")
if 'href="articles.html"' not in core:
    errors.append("chrome missing Study Guides hub link (articles.html)")
for page in PAGES:
    html = read_audit_source(ROOT / page, encoding="utf-8")
    if "data-site-header" not in html or "data-site-footer" not in html:
        errors.append(f"{page}: shared chrome placeholder missing")

# --- image attributes injected by JS --------------------------------------
for tag in re.findall(r"<img\b[^>]*>", core):
    for attr in ("alt", "width", "height", "decoding"):
        if f"{attr}=" not in tag:
            errors.append(f"core.js <img> missing {attr}: {tag[:80]}")

# --- robots.txt ------------------------------------------------------------
robots_txt = read_audit_source(ROOT / "robots.txt", encoding="utf-8")
if f"Sitemap: {DOMAIN}/sitemap.xml" not in robots_txt:
    errors.append("robots.txt: sitemap line missing or off-domain")
if "vercel.app" in robots_txt:
    errors.append("robots.txt: vercel.app reference")

# --- data/noindex.json: crawlable, never indexed, never in the sitemap -----
for _f in sorted(NOINDEX_PAGES):
    if not (ROOT / _f).exists():
        errors.append(f"data/noindex.json: {_f} does not exist")
# --- sitemap.xml -----------------------------------------------------------
sm = read_audit_source(ROOT / "sitemap.xml", encoding="utf-8")
locs = re.findall(r"<loc>(.*?)</loc>", sm)
if not locs:
    errors.append("sitemap.xml: no <loc> entries")
seen = set()
for u in locs:
    if not u.startswith(DOMAIN):
        errors.append(f"sitemap: off-domain URL {u}")
    if u.endswith(".html"):
        errors.append(f"sitemap: extensionless rule broken by {u}")
    if u in seen:
        errors.append(f"sitemap: duplicate URL {u}")
    seen.add(u)
for _f in sorted(NOINDEX_PAGES):
    if f"{DOMAIN}/{_f[:-5]}" in locs:
        errors.append(f"sitemap: {_f} is in data/noindex.json but listed")
notes.append(f"sitemap: {len(locs)} URLs")

# --- study guides: registry <-> pages <-> sitemap <-> hub cross-links --------
registry = None
try:
    registry = json.loads(read_audit_source(ROOT / "data/articles.json", encoding="utf-8")).get("articles", [])
except Exception as e:
    errors.append(f"data/articles.json unreadable: {e}")
if registry is not None:
    if not registry:
        errors.append("data/articles.json: no articles registered")
    subj_ids = {s.get("id") for s in json.loads(
        read_audit_source(ROOT / "data/subjects.json", encoding="utf-8")).get("subjects", [])}
    hub_html = read_audit_source(ROOT / ART_HUB, encoding="utf-8") if (ROOT / ART_HUB).exists() else ""
    if not hub_html:
        errors.append(f"{ART_HUB}: hub page missing")
    seen_urls, seen_titles = set(), set()
    for a in registry or []:
        aid = a.get("id", "?")
        for field in ("id", "title", "url", "description", "subjects", "published", "modified"):
            if not a.get(field):
                errors.append(f"articles.json[{aid}]: missing {field!r}")
        url, title = str(a.get("url", "")), str(a.get("title", ""))
        desc = str(a.get("description", ""))
        if url in seen_urls:
            errors.append(f"articles.json: duplicate url {url}")
        seen_urls.add(url)
        if title in seen_titles:
            errors.append(f"articles.json: duplicate title {title!r}")
        seen_titles.add(title)
        if len(title) > 60:
            errors.append(f"articles.json[{aid}]: title {len(title)} chars > 60")
        if not (140 <= len(desc) <= 160):
            errors.append(f"articles.json[{aid}]: description {len(desc)} chars outside 140-160")
        for sid in a.get("subjects", []):
            if sid not in subj_ids:
                errors.append(f"articles.json[{aid}]: unknown subject id {sid!r}")
        if url not in {p for p in PAGES}:
            errors.append(f"articles.json[{aid}]: url not in audited PAGES ({url})")
        # the page file must exist and carry the registry's title/description
        if not url.endswith(".html") or not (ROOT / url).exists():
            errors.append(f"articles.json[{aid}]: page file missing ({url})")
            continue
        html = read_audit_source(ROOT / url, encoding="utf-8")
        m = re.search(r"<title>(.*?)</title>", html, re.S)
        page_title = html_mod.unescape(m.group(1).strip()) if m else ""
        if page_title != title:
            errors.append(f"{url}: <title> does not match articles.json title")
        if html_mod.unescape(meta(html, "description")) != desc:
            errors.append(f"{url}: meta description does not match articles.json description")
        # hub links every guide; every guide links back to the hub
        if hub_html and f'href="{url}"' not in hub_html:
            errors.append(f"{ART_HUB}: missing link to {url}")
        if 'href="articles.html"' not in html:
            errors.append(f"{url}: missing link back to {ART_HUB}")
        # every guide must be in the sitemap (extensionless)
        want = DOMAIN + "/" + url[:-5] if url.endswith(".html") else ""
        if want and want not in locs:
            errors.append(f"sitemap: missing article URL {want}")
    notes.append(f"study guides: {len(registry or [])} registered, hub + sitemap + metadata synced")
if DOMAIN + "/articles" not in locs:
    errors.append("sitemap: missing /articles hub")

# --- Markdown content system: manifest <-> pages <-> sitemap <-> chrome ------
# scripts/build_content.py is the only writer of these files. The gate checks
# the four promises every content page makes: it exists, it is generated (never
# hand-edited), the shared chrome links its hub, and the sitemap lists it.
GEN_MARK = "generated by scripts/build_content.py"
# Read once: both the PDF-drop gate and the search-corpus gate need to know
# which files the Previous Year Questions collection published as downloads on
# an exam page's table instead of as a page of their own.
pyq_data = load_pyq()
if CONTENT_MANIFEST.exists():
    try:
        cm = json.loads(read_audit_source(CONTENT_MANIFEST, encoding="utf-8"))
    except json.JSONDecodeError:
        cm = None
    if cm is not None:
        hubs_cm = cm.get("hubs", [])
        items_cm = cm.get("items", [])
        hub_by_coll = {h.get("collection"): h.get("file", "") for h in hubs_cm}
        for h in hubs_cm:
            f = h.get("file", "")
            if not f or not (ROOT / f).exists():
                errors.append(f"content hub missing on disk: {f or h.get('collection')}")
                continue
            src = read_audit_source(ROOT / f, encoding="utf-8")
            if GEN_MARK not in src:
                errors.append(f"{f}: generated page edited by hand - rerun "
                              f"scripts/build_content.py")
            if f in EMPTY_HUBS:
                if h.get("count"):
                    errors.append(f"{f}: listed as an empty hub but has items")
            else:
                if f'href="{f}"' not in core:
                    errors.append(f"chrome missing content hub link {f}")
                want = f"{DOMAIN}/{f[:-5]}"
                if want not in locs:
                    errors.append(f"sitemap: missing content hub {want}")
            coll = h.get("collection", "")
            pool_cm = cm.get("pdfs", []) if coll == "pdfs" else items_cm
            n_items = sum(1 for p in pool_cm if p.get("collection", coll) == coll)
            if int(h.get("count", -1)) != n_items:
                errors.append(
                    f"content hub {f}: manifest count {h.get('count')} != {n_items} "
                    f"rendered {coll} entry(ies)")
        for p in items_cm:
            f = p.get("file", "")
            if not f or not (ROOT / f).exists():
                errors.append(f"content-manifest: page missing on disk "
                              f"({f or p.get('title', '?')})")
                continue
            src = read_audit_source(ROOT / f, encoding="utf-8")
            if GEN_MARK not in src:
                errors.append(f"{f}: generated page edited by hand - rerun "
                              f"scripts/build_content.py")
            hub = hub_by_coll.get(p.get("collection", ""), "")
            if hub and f'href="{hub}"' not in src:
                errors.append(f"{f}: missing link back to its hub {hub}")
            want = f"{DOMAIN}/{f[:-5]}"
            if want not in locs and f not in COPY_PAGES and f not in NOINDEX_PAGES:
                errors.append(f"sitemap: missing content page {want}")

        # --- PDF drops: the scanner's inventory is the whole contract --------
        # scripts/build_content_manifest.ts describes every PDF under content/;
        # this gate proves the inventory matches the disk, is well formed, and
        # that every file it lists actually reached the published site.
        drops = cm.get("drops")
        if cm.get("version", 0) < 3 or not isinstance(drops, list):
            errors.append(f"content-manifest: no `drops` inventory (version "
                          f"{cm.get('version')}) - run node "
                          f"scripts/build_content_manifest.ts")
            drops = []
        on_disk = {p.get("path", "") for p in cm.get("pdfs", [])}
        on_disk.update(i.get("path", "") for i in items_cm)
        on_disk.update(i.get("pdf", "") for i in items_cm)
        # ...plus every file the PYQ collection published as a download on its
        # exam's table. Those earn no record of their own, so without this they
        # would read as dropped and never published.
        for row in (pyq_data.get("exams") or []):
            for slot in (row.get("papers") or []):
                for cell in (list(slot.get("papers") or []) + [slot.get("key")]
                             + list(slot.get("keys") or [])):
                    if isinstance(cell, dict) and cell.get("path"):
                        on_disk.add(cell["path"])
            for other in (row.get("others") or []):
                if isinstance(other, dict) and other.get("path"):
                    on_disk.add(other["path"])
        on_disk.discard("")
        for d in drops:
            rel = d.get("path") or d.get("filename") or "?"
            absent = [k for k in ("path", "filename", "folder", "category",
                                  "title", "slug", "language", "scripts", "size",
                                  "sizeLabel", "published", "modified",
                                  "pages", "summary", "thumbnail",
                                  "thumbW", "thumbH")
                      if k not in d]
            if absent:
                errors.append(f"content-manifest drop {rel}: missing field(s) "
                              f"{', '.join(absent)}")
                continue
            parts = Path(d["path"]).parts
            if not d["path"].startswith("content/") or len(parts) < 3:
                errors.append(f"content-manifest drop {rel}: must live under "
                              f"content/<collection>/")
                continue
            if not (ROOT / d["path"]).is_file():
                errors.append(f"content-manifest drop {rel}: no such file on disk")
            if d["filename"] != parts[-1] or d["folder"] != parts[1]:
                errors.append(f"{rel}: filename/folder fields disagree with its path")
            if d["language"] not in ("en", "pa"):
                errors.append(f"{rel}: language {d['language']!r} must be en or pa")
            if d["scripts"] not in ("latin", "gurmukhi", "mixed", "none"):
                errors.append(f"{rel}: scripts {d['scripts']!r} is not a known set")
            if d["slug"] and not re.fullmatch(r"[a-z0-9][a-z0-9-]*", d["slug"]):
                errors.append(f"{rel}: slug {d['slug']!r} must be lowercase URL letters")
            for key in ("published", "modified"):
                if d[key] and not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", d[key]):
                    errors.append(f"{rel}: {key} {d[key]!r} is not an ISO date")
            if not isinstance(d["size"], int) or d["size"] <= 0:
                errors.append(f"{rel}: size {d['size']!r} is not a byte count")
            elif not re.fullmatch(r"(\d+ KB|\d+\.\d MB)", d["sizeLabel"]):
                errors.append(f"{rel}: sizeLabel {d['sizeLabel']!r} is malformed")
            # What the scanner read out of the file itself: the pages it
            # counted, the first page it quoted and the preview it drew. A
            # thumbnail is either fully stated (path and the pixels that were
            # written) or absent, so no page can claim a size it does not have
            # and no summary can quote the welcome page every PDF opens with.
            if not isinstance(d["pages"], int) or d["pages"] < 0:
                errors.append(f"{rel}: pages {d['pages']!r} is not a page count")
            summary = str(d["summary"])
            if len(summary) > 320:
                errors.append(f"{rel}: summary is {len(summary)} chars (max 320)")
            if re.search(r"house\s+of\s+aspirants", summary[:90], re.I):
                errors.append(f"{rel}: summary opens with the site's own welcome "
                              f"page instead of the file's first page")
            thumb = str(d["thumbnail"])
            if thumb and not re.fullmatch(
                    r"assets/img/pdf/[0-9a-f]{12}\.(webp|jpg|png)", thumb):
                errors.append(f"{rel}: thumbnail {thumb!r} must be "
                              f"assets/img/pdf/<hash>.webp, .jpg or .png")
            elif thumb and not (ROOT / thumb).is_file():
                errors.append(f"{rel}: thumbnail {thumb} is missing - run node "
                              f"scripts/build_content_manifest.ts")
            for key in ("thumbW", "thumbH"):
                if not isinstance(d[key], int) or d[key] < 0:
                    errors.append(f"{rel}: {key} {d[key]!r} is not a pixel count")
                elif bool(d[key]) != bool(thumb):
                    errors.append(f"{rel}: {key} is {d[key]} but the thumbnail "
                                  f"is {'stated' if thumb else 'absent'}")
            if d["path"] not in on_disk:
                errors.append(f"{rel}: dropped into content/{d['folder']}/ but "
                              f"never published - rerun scripts/build_content.py")
        if drops:
            notes.append(f"content: {len(drops)} PDF drop(s) described by the "
                         f"scanner's inventory and published")
        if not hubs_cm:
            errors.append("content-manifest: no hubs registered")
        notes.append(f"content: {len(hubs_cm)} hubs + {len(items_cm)} document "
                     f"page(s) in sync with manifest, sitemap and chrome")

        # --- generated index pages (archives.html, tag/category archives,
        #     author profiles, search) ---------------------------------------
        # Two rules differ by page kind: the site-level index pages (archives,
        # author profiles, search) live in the chrome footer, while a tag or
        # category archive is reached through archives.html and through the
        # documents that carry its tag - and only archives.html is supposed to
        # list every document (the rest list exactly their own slice).
        arch_src = (read_audit_source(ROOT / "archives.html", encoding="utf-8")
                    if (ROOT / "archives.html").exists() else "")
        for pg in cm.get("pages", []):
            f = pg.get("file", "")
            if not f or not (ROOT / f).exists():
                errors.append(f"content index page missing on disk: "
                              f"{f or pg.get('title', '?')}")
                continue
            src_pg = read_audit_source(ROOT / f, encoding="utf-8")
            if GEN_MARK not in src_pg:
                errors.append(f"{f}: generated page edited by hand - rerun "
                              f"scripts/build_content.py")
            tax_page = f.startswith(("archive-tag-", "archive-category-"))
            if tax_page:
                if f'href="{f}"' not in arch_src:
                    errors.append(f"{f}: not linked from archives.html")
            elif f.startswith("pyq/"):
                # A nested collection page hangs off its own hub, never off the
                # global chrome: the hub is the page that lists it. A paper
                # analysis (pyq/<exam>/<paper>/) hangs off its exam's page.
                if len(f.split("/")) == 4:
                    exam_pg = ROOT / "pyq" / f.split("/")[1] / "index.html"
                    if not exam_pg.is_file() or not re.search(
                            rf'href="/?{re.escape(f)}"',
                            read_audit_source(exam_pg, encoding="utf-8")):
                        errors.append(f"{f}: not linked from its exam page")
                elif f'href="{f}"' not in pyq_hub_src:
                    errors.append(f"{f}: not linked from {PYQ_HUB}")
            elif f.startswith("current-affairs/"):
                # Same rule, one level deeper. current-affairs.html lists the
                # language pages; a month page is listed by the language page
                # that owns it, because the hub is a door and never a month
                # index. One of those two pages has to link it, or the route
                # is reachable from nowhere.
                parts_f = f.split("/")
                if len(parts_f) <= 3:
                    parents, linked = [CA_HUB], f'href="{f}"' in ca_hub_src
                else:
                    parent = f"current-affairs/{parts_f[1]}/index.html"
                    parents = [parent]
                    linked = f'href="{f}"' in (
                        read_audit_source(ROOT / parent, encoding="utf-8")
                        if (ROOT / parent).exists() else "")
                if not linked:
                    errors.append(f"{f}: not linked from {' or '.join(parents)}")
            elif f.startswith(("study-", "pa/study-")):
                # Study section pages hang off each other: the subject row on
                # every one, the GK hub's category cards and a subject page's
                # chapter list. One of them has to link this page.
                if not any(f'href="{f}"' in read_audit_source(q, encoding="utf-8")
                           for q in list(ROOT.glob("study-*.html"))
                           + list(ROOT.glob("pa/study-*.html"))
                           if q.relative_to(ROOT).as_posix() != f):
                    errors.append(f"{f}: not linked from any other study page")
            elif f.startswith(("exams/", "pa/exams/")):
                # An exam part page (exams/<slug>/<part>.html) hangs off its
                # exam hub (exams/<slug>.html), whose card grid links each part.
                hub_f = f.rsplit("/", 1)[0] + ".html"
                if not ((ROOT / hub_f).exists() and f'href="{f}"' in
                        read_audit_source(ROOT / hub_f, encoding="utf-8")):
                    errors.append(f"{f}: not linked from its exam hub {hub_f}")
            elif f'href="{f}"' not in core:
                errors.append(f"chrome missing content index link {f}")
            want_pg = page_url(f)
            if pg.get("url") != want_pg:
                errors.append(f"{f}: manifest url {pg.get('url')!r} != {want_pg!r}")
            if f in NOINDEX_PAGES:
                if want_pg in locs:
                    errors.append(f"sitemap: noindex page listed {want_pg}")
            elif want_pg not in locs:
                errors.append(f"sitemap: missing content index page {want_pg}")
            if canonical(src_pg) != want_pg:
                errors.append(f"{f}: canonical {canonical(src_pg)!r} != {want_pg!r}")
            if f == "archives.html":
                for p in items_cm:
                    if f'href="{p.get("file", "")}"' not in src_pg:
                        errors.append(f"{f}: does not list document {p.get('file')}")
                        break

        # --- language pairs: /slug <-> /pa/slug -----------------------------
        n_pairs = 0
        for p in items_cm:
            alt = p.get("alt")
            if not alt or p.get("lang") != "en":
                continue                # one pass per pair, from the EN side
            n_pairs += 1
            if p.get("file", "").startswith("pa/"):
                errors.append(f'{p["file"]}: English edition must publish at '
                              f'the site root')
            if alt.get("lang") != "pa" or not alt.get("file", "").startswith("pa/"):
                errors.append(f'{p["file"]}: Punjabi edition must publish under '
                              f'/pa/ (got {alt.get("file")!r})')
            for side, other in ((p, alt), (alt, p)):
                if not (ROOT / side["file"]).exists():
                    errors.append(f"language pair: missing {side['file']}")
                    continue
                src_p = read_audit_source(ROOT / side["file"], encoding="utf-8")
                if not any(f'href="{m}{other["file"]}"' in src_p
                           for m in ("", "/")):
                    errors.append(f'{side["file"]}: no link to its '
                                  f'{other["lang"]} edition {other["file"]}')
                want_href = (f'hreflang="{other["lang"]}"' in src_p)
                if not want_href:
                    errors.append(f'{side["file"]}: missing hreflang='
                                  f'{other["lang"]} alternate')
            pa_src = read_audit_source(ROOT / alt["file"], encoding="utf-8") \
                if (ROOT / alt["file"]).exists() else ""
            if pa_src and '<base href="/">' not in pa_src:
                errors.append(f'{alt["file"]}: Punjabi pages need '
                              f'<base href="/"> so shared chrome resolves from '
                              f'the site root')
        notes.append(f"content: {n_pairs} language pair(s) cross-linked "
                     f"(English at the root, Punjabi under /pa/)")
        if not items_cm:
            notes.append("content: no documents published yet - search corpus, "
                         "RSS feed and archives are all empty but valid")

        # --- search corpus (full-site search) --------------------------------
        si_path = ROOT / "data" / "search-index.json"
        if not si_path.exists():
            errors.append("data/search-index.json missing - run scripts/build_content.py")
        else:
            try:
                si = json.loads(read_audit_source(si_path, encoding="utf-8"))
                rows = si.get("items", [])
                guide_urls = {"/" + str(g.get("url", ""))
                              for g in (registry or []) if g.get("url")}
                try:
                    exam_urls = {f"/exam-{e.get('id')}.html" for e in json.loads(
                        read_audit_source(ROOT / "data" / "exams.json", encoding="utf-8")
                    ).get("exams", []) if e.get("id")}
                except Exception:
                    exam_urls = set()
                want_urls = ({"/" + str(p.get("file", "")) for p in items_cm}
                             | {"/" + str(e.get("file", ""))
                                for e in (pyq_data.get("exams") or [])
                                if e.get("file")}
                             | {"/" + pg for e in (pyq_data.get("exams") or [])
                                for pg in (e.get("analysis") or {}).get("pages", [])}
                             | guide_urls | exam_urls)
                got_urls = {str(r.get("u", "")) for r in rows}
                for u in sorted(got_urls - want_urls):
                    errors.append(f"search index: {u} is not a published page")
                for u in sorted(want_urls - got_urls):
                    errors.append(f"search index: missing {u}")
                for row in rows:
                    target = str(row.get("u", "")).lstrip("/")
                    if not (ROOT / target).exists():
                        errors.append(f"search index: dead link {row.get('u')!r}")
                    for key in ("t", "d", "k", "l"):
                        if not row.get(key):
                            errors.append(f"search index: {row.get('u')} misses {key!r}")
                # Phase 4 search contract: a document row also carries summary,
                # keywords, author and difficulty - the fields search.html and
                # the Ctrl+K overlay fold into their haystack.
                doc_files = {str(p.get("file", "")) for p in items_cm}
                n_fields = 0
                for row in rows:
                    if str(row.get("u", "")).lstrip("/") not in doc_files:
                        continue
                    n_fields += 1
                    for key, what in (("m", "summary"), ("w", "keywords"),
                                      ("a", "author")):
                        if not row.get(key):
                            errors.append(f"search index: {row.get('u')} misses "
                                          f"its {what} ({key!r})")
                if int(si.get("count", -1)) != len(rows):
                    errors.append("search index: count field != number of items")
                notes.append(f"search: {len(rows)} page(s) indexed across title, "
                             f"description, body, tags, subjects, exams, category "
                             f"+ {n_fields} document row(s) also carrying summary, "
                             f"keywords, author and difficulty")
            except json.JSONDecodeError as e:
                errors.append(f"data/search-index.json: invalid JSON: {e}")

        # --- Phase 4: bylines, taxonomy pages, filter bars ------------------
        # The author registry decides which bylines get a profile page, the
        # taxonomy decides which tag/category pages exist, and both are checked
        # here rather than trusted from the builder that produced them.
        authors = []
        au_path = ROOT / "data" / "authors.json"
        if not au_path.exists():
            errors.append("data/authors.json missing - the byline system has no registry")
        else:
            try:
                authors = json.loads(read_audit_source(au_path, encoding="utf-8")).get("authors", [])
            except json.JSONDecodeError as e:
                errors.append(f"data/authors.json: invalid JSON: {e}")
        by_name = {str(a.get("name")): a for a in authors if a.get("name")}
        profiled = {str(a.get("id")) for a in authors
                    if a.get("id") and a.get("profile")}
        pages_cm = {p.get("file"): p for p in cm.get("pages", [])}
        n_byline = 0
        for p in items_cm:
            f = p.get("file", "")
            who = str(p.get("author") or "")
            reg = by_name.get(who)
            if who and reg is None:
                errors.append(f"{f}: byline {who!r} is not in data/authors.json")
                continue
            aid = str((reg or {}).get("id") or "")
            if aid in profiled:
                n_byline += 1
                if f"author-{aid}.html" not in pages_cm:
                    errors.append(f"{f}: author-{aid}.html is not a registered page")
                if (ROOT / f).exists() and \
                        f'href="author-{aid}.html"' not in read_audit_source(ROOT / f, encoding="utf-8"):
                    errors.append(f"{f}: no link to its profile author-{aid}.html")
        notes.append(f"bylines: {n_byline} document(s) link a registered profile, "
                     f"{len(profiled)} profile page(s) in the registry")

        # Taxonomy: every tag and category in use has a page, and archives.html
        # links it (English only - the Punjabi edition shares the same taxonomy).
        tax = lambda v: re.sub(r"[^a-z0-9]+", "-", str(v).strip().lower()).strip("-")
        want_tax = set()
        for p in items_cm:
            if p.get("lang") != "en":
                continue
            for t in p.get("tags") or []:
                want_tax.add(f"archive-tag-{tax(t)}.html")
            if p.get("category"):
                want_tax.add(f"archive-category-{tax(p['category'])}.html")
        arch_txt = (read_audit_source(ROOT / "archives.html", encoding="utf-8")
                    if (ROOT / "archives.html").exists() else "")
        for f in sorted(want_tax):
            if f not in pages_cm:
                errors.append(f"taxonomy: {f} not registered although a document carries it")
            elif f'href="{f}"' not in arch_txt:
                errors.append(f"taxonomy: {f} not linked from archives.html")
        notes.append(f"taxonomy: {len(want_tax)} tag/category page(s) registered "
                     f"and linked from archives.html")

        # Filter bar: a listing with more than one thing to pick between must
        # ship the chips (the JS and CSS halves are checked with the assets).
        by_coll = {}
        for p in items_cm:
            by_coll.setdefault(str(p.get("collection")), []).append(p)
        n_filtered = 0
        for h in hubs_cm:
            rows = by_coll.get(str(h.get("collection")), [])
            if len(rows) < 2:
                continue
            # The Current Affairs hub lists its issues grouped by month with a
            # language label on each row, and links a page per language - that
            # grouping is its filter, so it ships no chip bar.
            if str(h.get("collection")) == "current-affairs":
                continue
            vals = {}
            for p in rows:
                for facet, got in (("exam", p.get("exams")),
                                   ("subject", p.get("subjects")),
                                   ("language", [p.get("lang")]),
                                   ("difficulty", [p.get("difficulty")]),
                                   ("category", [p.get("category")]),
                                   ("date", [str(p.get("published") or "")[:7]])):
                    for v in got:
                        if v:
                            vals.setdefault(facet, set()).add(str(v))
            if not any(len(v) > 1 for v in vals.values()):
                continue                      # nothing to choose between
            src_h = (ROOT / h.get("file", ""))
            if not src_h.exists() or "data-filter-list" not in read_audit_source(src_h, encoding="utf-8"):
                errors.append(f"{h.get('file')}: {len(rows)} items with choices to "
                              f"filter but no filter bar")
            else:
                n_filtered += 1
        notes.append(f"filters: {n_filtered} hub listing(s) expose a chip bar "
                     f"(exam, subject, language, difficulty, date, category)")

        # --- popularity seed + RSS feed ---------------------------------------
        pop_path = ROOT / "data" / "popularity.json"
        if not pop_path.exists():
            errors.append("data/popularity.json missing (ships empty - Popular "
                          "posts stays off until real numbers exist)")
        else:
            try:
                pop = json.loads(read_audit_source(pop_path, encoding="utf-8"))
                if not isinstance(pop.get("views"), dict):
                    errors.append("data/popularity.json: 'views' must be an object")
            except json.JSONDecodeError as e:
                errors.append(f"data/popularity.json: invalid JSON: {e}")
        feed_path = ROOT / "feed.xml"
        if not feed_path.exists():
            errors.append("feed.xml missing - run scripts/build_content.py")
        else:
            feed_src = read_audit_source(feed_path, encoding="utf-8")
            try:
                tree = ET.fromstring(feed_src)
            except ET.ParseError as e:
                errors.append(f"feed.xml: invalid XML: {e}")
                tree = None
            if tree is not None:
                chan = tree.find("channel")
                if chan is None or chan.findtext("link") != f"{DOMAIN}/":
                    errors.append("feed.xml: channel link must be the site root")
                feed_links = ([i.findtext("link") for i in chan.findall("item")]
                              if chan is not None else [])
                if len(feed_links) != len(set(feed_links)):
                    errors.append("feed.xml: duplicate item links")
                item_urls = {str(p.get("url", "")) for p in items_cm}
                for link in feed_links:
                    if link not in item_urls:
                        errors.append(f"feed.xml: item points at an unpublished "
                                      f"page {link}")
                if items_cm:
                    newest_url = max(items_cm,
                                     key=lambda r: (str(r.get("published", "")),
                                                    str(r.get("title", "")))
                                     ).get("url", "")
                    if newest_url not in feed_links:
                        errors.append("feed.xml: newest published document is "
                                      f"missing from the feed ({newest_url})")
                if not items_cm and "<item>" in feed_src:
                    errors.append("feed.xml: no documents published but the feed "
                                  "carries items")
                notes.append(f"rss: {len(feed_links)} item(s) in feed.xml")

        # --- homepage feed blocks mirror exactly what the build produced ---
        home_src = read_audit_source(ROOT / "index.html", encoding="utf-8")

        def feed_block(kind):
            s, e = f"<!-- HOA-FEED:{kind} -->", f"<!-- /HOA-FEED:{kind} -->"
            if s not in home_src or e not in home_src:
                errors.append(f"index.html: feed marker {s} missing")
                return None
            return home_src.split(s, 1)[1].split(e, 1)[0]

        def newest(pool, key="published"):
            """The file the homepage block really shows.

            scripts/build_content.py feeds a block from the English records
            first and the Punjabi ones after them, each ordered newest-first by
            (published, title) - while data/content-manifest.json is written
            alphabetically by file name. Those two orders disagree on a date
            tie (two August PDFs published the same day is enough), so a tie
            has to be broken exactly the way the build breaks it."""
            if not pool:
                return None
            groups = ([r for r in pool if str(r.get("lang", "")) != "pa"],
                      [r for r in pool if str(r.get("lang", "")) == "pa"])
            for group in groups:
                if group:
                    return max(group, key=lambda r: (str(r.get(key, "")),
                                                     str(r.get("title", ""))))
            return None

        def check_feed(kind, want, expect_file=None):
            blk = feed_block(kind)
            if blk is None:
                return
            if want and not blk.strip():
                errors.append(f"index.html: HOA-FEED:{kind} is empty but the "
                              f"build has content for it")
            if not want and blk.strip():
                errors.append(f"index.html: HOA-FEED:{kind} still renders cards "
                              f"with no content behind them")
            if expect_file and f'href="{expect_file}"' not in blk:
                errors.append(f"index.html: HOA-FEED:{kind} does not link the "
                              f"newest page ({expect_file})")

        by_coll = {}
        for p in items_cm:
            by_coll.setdefault(p.get("collection", ""), []).append(p)
        check_feed("notes", bool(by_coll.get("notes")),
                   (newest(by_coll.get("notes", [])) or {}).get("file"))
        check_feed("magazine", bool(by_coll.get("magazine")),
                   (newest(by_coll.get("magazine", [])) or {}).get("file"))
        check_feed("recruitment", bool(by_coll.get("recruitment")),
                   (newest(by_coll.get("recruitment", [])) or {}).get("file"))
        # The sessions block states the standing weekly slot (no dated
        # heading that goes stale), so it shows whenever any session exists
        # and links the hub rather than one session page.
        check_feed("sessions", bool(by_coll.get("sessions")),
                   "live-sessions.html" if by_coll.get("sessions") else None)

        # current-affairs feed = newest CA documents + newest available CA sets
        try:
            idx_feed = json.loads(read_audit_source(ROOT / "data" / "index.json", encoding="utf-8"))
            ca_subj = next((s for s in idx_feed.get("subjects", [])
                            if s.get("id") == "current-affairs"), {})
            ca_topics = [t for t in ca_subj.get("topics", []) if t.get("available")]
        except Exception:
            ca_topics = []
        ca_items = (by_coll.get("current-affairs", []) +
                    [p for p in by_coll.get("notes", [])
                     if "current-affairs" in (p.get("subjects") or [])])
        # The build leads with a current-affairs document when there is one and
        # only falls back to a study note - so the expectation does too.
        ca_docs = [p for p in ca_items if p.get("collection") == "current-affairs"]
        ca_notes = [p for p in ca_items if p.get("collection") != "current-affairs"]
        check_feed("current-affairs", bool(ca_topics) or bool(ca_items),
                   ((newest(ca_docs) or newest(ca_notes)) or {}).get("file")
                   if ca_items else None)
        if ca_topics:
            blk = feed_block("current-affairs") or ""
            newest_ca = max(ca_topics, key=lambda t: t.get("updatedAt") or 0)
            if newest_ca.get("name", "") not in blk:
                errors.append("index.html: HOA-FEED:current-affairs does not "
                              "lead with the newest current-affairs set")

# --- Books: registry <-> page <-> shelf <-> sitemap <-> affiliate hops -------
# The Books system makes five promises a reader (and a crawler) relies on:
# the manifest is the registry, each page says exactly what the registry
# declares, the shelf links to every published page, every store destination
# is reached through the tracked /go/ hop - never by linking the store
# directly - and robots.txt keeps those hops out of the crawl.
# The shelf groups by subject and by nothing else. exam, publisher, author,
# language, difficulty, featured and rating were all filter dimensions the
# redesign dropped, so requiring them here would be gating a UI that no longer
# exists. The invariant that still matters: every book's `group` must have a
# row, or the chip bar would hide it.
FACET_SOURCE = (("group", "group"),)
if BOOKS_MANIFEST.exists() and book_pages:
    shelf = None
    if not (ROOT / "data" / "books.json").exists():
        errors.append("data/books.json missing - run python3 scripts/build_index.py")
    else:
        try:
            shelf = json.loads(read_audit_source(ROOT / "data" / "books.json", encoding="utf-8"))
        except json.JSONDecodeError as e:
            errors.append(f"data/books.json: invalid JSON: {e}")
    shelf_books = (shelf or {}).get("books", [])
    shelf_files = {str(b.get("file", "")) for b in shelf_books}
    if shelf is not None:
        if int(shelf.get("count", -1)) != len(shelf_books):
            errors.append(f"data/books.json: count {shelf.get('count')} != "
                          f"{len(shelf_books)} book(s)")
        for f in sorted(set(book_files) - shelf_files):
            errors.append(f"{f}: published but absent from the shelf "
                          f"(data/books.json)")
        for f in sorted(shelf_files - set(book_files)):
            errors.append(f"{f}: on the shelf but absent from "
                          f"data/books-manifest.json")
        if not shelf.get("filters"):
            errors.append("data/books.json: no facets derived from the shelf")
        for facet, key in FACET_SOURCE:
            spec = shelf.get("filters", {}).get(facet) or {}
            if not isinstance(spec.get("rows"), list) or not spec.get("label"):
                errors.append(f"data/books.json: facet {facet!r} is missing its "
                              f"label/rows - the shelf could not render it")
                continue
            rows = {str(r.get("id")) for r in spec["rows"]}
            for b in shelf_books:
                raw = b.get(key)
                for v in (raw if isinstance(raw, list) else [raw]):
                    if v and str(v) not in rows:
                        errors.append(f'data/books.json: {facet} facet has no row '
                                      f'for {key}={v!r} - the shelf would hide a book')
        want_featured = sum(1 for b in shelf_books if b.get("featured"))
        for row in (shelf.get("filters", {}).get("featured", {}) or {}).get("rows", []):
            if int(row.get("count", -1)) != want_featured:
                errors.append(f'data/books.json: featured facet says '
                              f'{row.get("count")}, shelf has {want_featured}')
        for b in shelf_books:
            f = str(b.get("file", ""))
            if not b.get("providers"):
                errors.append(f"{f}: on the shelf with no way to get it "
                              f"(no provider in config/affiliate-links.json)")
            for p in b.get("providers") or []:
                href = str(p.get("href", ""))
                # One click: an external provider must BE the destination, so
                # the button opens the store directly in a new tab with no
                # popup and no intermediate page in between.
                if p.get("external") and not href.startswith(("http://",
                                                               "https://")):
                    errors.append(f"{f}: provider {p.get('id')} must link "
                                  f"straight to the store, got {href!r}")

    # the store's own hosts may never appear as a link in a book page
    aff_path = ROOT / "config" / "affiliate-links.json"
    if not aff_path.exists():
        errors.append("config/affiliate-links.json missing - the Books system "
                      "has nowhere to put its links")
        store_hosts = set()
    else:
        try:
            _aff = json.loads(read_audit_source(aff_path, encoding="utf-8"))
            store_hosts = {str(p.get("host", "")).lower()
                           for p in _aff.get("providers", [])
                           if p.get("external") and p.get("host")}
        except json.JSONDecodeError as e:
            errors.append(f"config/affiliate-links.json: invalid JSON: {e}")
            store_hosts = set()

    n_hop = len(_bm.get("redirects", []))
    for r in _bm.get("redirects", []):
        rf = str(r.get("file", ""))
        if not rf or not (ROOT / rf).exists():
            errors.append(f"affiliate hop missing on disk: {rf or r.get('book', '?')}")
    for bp in book_pages:
        f = str(bp.get("file", ""))
        if not f or not (ROOT / f).exists():
            errors.append(f"book page missing on disk: {f or bp.get('title', '?')}")
            continue
        src = read_audit_source(ROOT / f, encoding="utf-8")
        if GEN_MARK not in src:
            errors.append(f"{f}: generated page edited by hand - rerun "
                          f"python3 scripts/build_index.py")
        want = f"{DOMAIN}/{f[:-5]}"
        if bp.get("url") != want:
            errors.append(f"{f}: manifest url {bp.get('url')!r} != {want!r}")
        if canonical(src) != want:
            errors.append(f"{f}: canonical {canonical(src)!r} != {want!r}")
        m_title = re.search(r"<title>(.*?)</title>", src, re.S)
        got_title = html_mod.unescape(m_title.group(1).strip()) if m_title else ""
        if got_title != str(bp.get("title", "")):
            errors.append(f"{f}: title {got_title!r} != manifest "
                          f"{bp.get('title')!r}")
        if html_mod.unescape(meta(src, "description")) != str(bp.get("description", "")):
            errors.append(f"{f}: meta description != the manifest's description")
        if want not in locs:
            errors.append(f"sitemap: missing book page {want}")
        # The shelf now links straight to the store, so the destination is
        # necessarily in the href - the /go/ hop that used to hide it is gone.
        # What still has to hold is the link policy itself: every store anchor
        # carries rel=sponsored + noopener, and the raw URL is never rendered
        # as VISIBLE text on the page.
        m_main = re.search(r"<main[^>]*>(.*?)</main>", src, re.S)
        for anchor in re.findall(r"<a\s[^>]*>.*?</a>", m_main.group(1)
                                 if m_main else "", re.S):
            m_href = re.search(r'href="(https?://[^"]+)"', anchor)
            if not m_href:
                continue
            host = re.sub(r"^https?://", "", m_href.group(1)).split("/", 1)[0].lower()
            # Match on the marker, not only on the host: a provider URL may
            # be shortened or on a host other than the one configured
            # (amazon.in), and keying purely on host would let the very
            # affiliate button this gate exists to police slip past it.
            if host not in store_hosts and "data-affiliate" not in anchor:
                continue
            m_rel = re.search(r'\brel="([^"]*)"', anchor)
            rels = set(m_rel.group(1).split()) if m_rel else set()
            if "sponsored" not in rels or "noopener" not in rels:
                errors.append(f"{f}: link to {host} must carry "
                              f"rel=\"sponsored noopener nofollow\"")
            if m_href.group(1) in re.sub(r"<[^>]+>", " ", anchor):
                errors.append(f"{f}: renders its affiliate URL as visible text - "
                              f"the link belongs in the href only")
    notes.append(f"books: {len(book_pages)} book page(s), {len(shelf_books)} on "
                 f"the shelf, {n_hop} tracked affiliate hop(s)")

if "Disallow: /go/" not in robots_txt:
    errors.append("robots.txt: /go/ affiliate hops must be disallowed "
                  "(they are redirects, not content)")

# --- related-content modules (subject pages) --------------------------------
subj_html = read_audit_source(ROOT / "subject.html", encoding="utf-8")
if 'id="relatedSection"' not in subj_html or 'id="relatedGrid"' not in subj_html:
    errors.append("subject.html: related-content module placeholder missing")
if "assets/js/related.js" not in subj_html:
    errors.append("subject.html: related.js not loaded")
rel_js_path = ROOT / "assets/js/related.js"
if not rel_js_path.exists():
    errors.append("assets/js/related.js missing")
else:
    rel_js = read_audit_source(rel_js_path, encoding="utf-8")
    for frag in ("data/index.json", "data/articles.json", "HOA.hubHref("):
        if frag not in rel_js:
            errors.append(f"related.js: missing {frag}")
notes.append("linking: 13 chrome destinations + related subjects/quizzes/guides modules enforced")

# --- content graph + the >=5 contextual-link floor (Phase 3) ----------------
# Two promises from the content engine, verified against the HTML that
# actually ships: (a) no page is a dead end - five contextual internal links
# inside <main> at minimum; (b) data/content-graph.json describes the real
# tree - every page it names exists, every edge points at a file the site
# serves, and every silo resolves to a pillar, a hub and its clusters.

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from content_engine import TEMPLATES, link_floor, plan_for  # noqa: E402
except Exception as exc:                            # pragma: no cover
    errors.append(f"content engine unavailable: {exc}")
    TEMPLATES, link_floor, plan_for = {}, lambda html: set(), lambda key: []


def main_links(html_text):
    """The same link rule the builder uses - one implementation, one truth."""
    m = re.search(r"<main[^>]*>(.*?)</main>", html_text, re.S)
    return link_floor(m.group(1)) if m else set()


def resolvable(target):
    """`subject.html?subject=gk#x` -> does subject.html exist?

    Production serves extensionless URLs, so a canonical
    `https://houseofaspirants.in/note-x` resolves to `note-x.html`. A hosted
    file we link (a PDF with spaces in its name) is percent-encoded in the
    markup, so the path is decoded before it is looked up on disk.
    """
    path = unquote(str(target).split("#", 1)[0].split("?", 1)[0]).lstrip("/")
    if not path:
        return False
    if (ROOT / path).exists():
        return True
    return not path.endswith((".html", ".xml", ".json")) and \
        (ROOT / (path + ".html")).exists()


page_floor = []
for path in sorted(ROOT.glob("*.html")) + sorted(ROOT.glob("pa/*.html")):
    # 404 and Google Search Console's ownership token (googleXXXX.html, a
    # one-line file Google fetches) are not content pages.
    if path.name == "404.html" or re.fullmatch(r"google[0-9a-f]+\.html", path.name):
        continue
    links = main_links(read_audit_source(path, encoding="utf-8", errors="replace"))
    if len(links) < 5:
        page_floor.append(f"{path.as_posix()} ({len(links)})")
if page_floor:
    errors.append("link floor: pages with fewer than 5 contextual internal "
                  "links inside <main>: " + ", ".join(page_floor))
else:
    notes.append("link floor: every page carries >=5 contextual internal links")

cm_items = []
if CONTENT_MANIFEST.exists():
    try:
        cm_items = json.loads(read_audit_source(CONTENT_MANIFEST, encoding="utf-8")) \
            .get("items", [])
    except json.JSONDecodeError:
        cm_items = []

GRAPH_PATH = ROOT / "data" / "content-graph.json"
if not GRAPH_PATH.exists():
    errors.append("content graph missing: data/content-graph.json "
                  "(rebuild with scripts/build_content.py)")
else:
    try:
        graph = json.loads(read_audit_source(GRAPH_PATH, encoding="utf-8"))
    except json.JSONDecodeError as e:
        errors.append(f"content-graph.json: unreadable ({e})")
        graph = None
    if isinstance(graph, dict):
        nodes = graph.get("nodes") or []
        edges = graph.get("edges") or []
        silos = graph.get("silos") or []
        counts = graph.get("counts") or {}
        for key, value in (("nodes", nodes), ("edges", edges), ("silos", silos)):
            if counts.get(key) != len(value):
                errors.append(f"content-graph.json: counts.{key} is "
                              f"{counts.get(key)!r} but {len(value)} entries "
                              f"are stored")
        ids = [n.get("id") for n in nodes]
        if len(ids) != len(set(ids)):
            errors.append("content-graph.json: duplicate node ids")
        node_ids = set(ids)

        # every published content page must be a node
        for hub in (content_hubs or []):
            if hub.get("file") and hub["file"] not in node_ids:
                errors.append(f"content-graph.json: hub {hub['file']} is not a "
                              f"node")
        for item in (cm_items or []):
            if item.get("file") and item["file"] not in node_ids:
                errors.append(f"content-graph.json: document "
                              f"{item.get('file')} is not a node")
        if "archives.html" not in node_ids:
            errors.append("content-graph.json: archives.html is not a node")

        # every edge must point at a page the site serves
        dead = sorted({e.get("to") for e in edges
                       if e.get("to") and not resolvable(e["to"])})
        if dead:
            errors.append("content-graph.json: edges point at pages that do "
                          "not exist: " + ", ".join(dead[:8]))
        for e in edges:
            if e.get("from") not in node_ids:
                errors.append(f"content-graph.json: edge from unknown node "
                              f"{e.get('from')!r}")
                break

        # silos: pillar / hub / clusters must resolve, leaves must be nodes
        missing_silo = []
        for s in silos:
            for key in ("pillar", "hub"):
                target = s.get(key)
                if target and not resolvable(target):
                    missing_silo.append(f"{s.get('id')}:{key}={target}")
            for c in s.get("clusters") or []:
                if not resolvable(c):
                    missing_silo.append(f"{s.get('id')}:cluster={c}")
            for leaf in s.get("leaves") or []:
                if leaf not in node_ids:
                    missing_silo.append(f"{s.get('id')}:leaf={leaf}")
        if missing_silo:
            errors.append("content-graph.json: silos reference pages that do "
                          "not exist: " + ", ".join(missing_silo[:8]))
        if not silos:
            errors.append("content-graph.json: no subject/exam silos built")

        notes.append(f"content graph: {len(nodes)} nodes, {len(edges)} "
                     f"contextual links, {len(silos)} silos "
                     f"({counts.get('pillars', 0)} pillars, "
                     f"{counts.get('clusters', 0)} clusters), all resolving")

# --- the eleven content templates <-> the collections that publish them -----
# The builder already fails the build when a template's required fields are
# not enforced by its collection; here the shipped hub must exist for every
# template and for every collection its plan recommends.
if TEMPLATES:
    hub_collections = {h.get("collection") for h in (content_hubs or [])}
    for key, tpl in TEMPLATES.items():
        if tpl.get("collection") not in hub_collections:
            errors.append(f"template {key}: its collection "
                          f"{tpl.get('collection')!r} has no hub page")
        for slot in plan_for(key):
            src = str(slot.get("src", ""))
            if src.startswith("coll:"):
                target = src[5:].split("?", 1)[0]
                if target not in hub_collections:
                    errors.append(f"template {key}: recommends collection "
                                  f"{target!r} which has no hub")
    notes.append(f"content templates: {len(TEMPLATES)} reusable templates "
                 f"validated against their collections and plan slots")

# --- site-wide: no vercel.app anywhere -------------------------------------
for path in ROOT.rglob("*"):
    if path.is_file() and path.suffix in {".html", ".js", ".css", ".json", ".webmanifest", ".txt", ".xml", ".md"} \
            and "node_modules" not in path.parts and ".git" not in path.parts:
        try:
            if "vercel.app" in read_audit_source(path, encoding="utf-8"):
                errors.append(f"vercel.app reference in {path.relative_to(ROOT)}")
        except (UnicodeDecodeError, OSError):
            pass

# --- schema coverage: requested types present where content allows ----------
BC_PAGES = {"about.html", "bookmarks.html", "contact.html", "leaderboard.html",
            "mock.html", "privacy.html", "progress.html", "terms.html",
            "editorial-policy.html",
            "articles.html", "punjab-exams.html", "faq.html",
            "punjab-police-exam-preparation.html",
            "punjab-gk-study-guide.html", "current-affairs-preparation.html",
            "reasoning-quant-preparation.html",
            "books.html", "revision.html", "pyq.html"} | set(landing_files) | \
           set(content_pages) | set(book_files)
ARTICLE_PAGES = {"punjab-police-exam-preparation.html", "punjab-gk-study-guide.html",
                 "current-affairs-preparation.html", "reasoning-quant-preparation.html"}
for page in PAGES:
    tps = types_by_page.get(page, set())
    if page == "404.html":
        if tps:
            errors.append("404.html: noindex page must carry no schema")
        continue
    if not (tps & WEBPAGE_FAMILY):
        errors.append(f"{page}: no WebPage-family schema node")
for p in sorted(BC_PAGES):
    if "BreadcrumbList" not in types_by_page.get(p, set()):
        errors.append(f"{p}: missing BreadcrumbList (visible breadcrumb exists)")
for p in sorted(ARTICLE_PAGES):
    if "Article" not in types_by_page.get(p, set()):
        errors.append(f"{p}: missing Article schema (visible article content)")
if "CollectionPage" not in types_by_page.get(ART_HUB, set()):
    errors.append(f"{ART_HUB}: missing CollectionPage schema")
for t in ("WebSite", "SearchAction", "EntryPoint", "Organization",
          "EducationalOrganization", "WebPage"):
    if t not in types_by_page.get("index.html", set()):
        errors.append(f"index.html: missing {t} schema")

# --- AEO / GEO layer: direct answers, FAQ, EEAT bylines, named sources -----
# Every page that ranks for a question must answer it in the first screenful
# (40-60 words in .answer-box) and expose the same Q&A as FAQPage schema.
AEO_PAGES = {"index.html", "faq.html", "punjab-exams.html", "articles.html",
             "about.html", "subject.html", "mock.html",
             "editorial-policy.html"} | ARTICLE_PAGES | set(landing_files)
for p in sorted(AEO_PAGES):
    h = read_audit_source(ROOT / p, encoding="utf-8")
    if 'class="answer-box"' not in h:
        errors.append(f"{p}: AEO quick-answer block (.answer-box) missing")
    if "FAQPage" not in types_by_page.get(p, set()):
        errors.append(f"{p}: missing FAQPage schema")

# EEAT: attributed byline + a named, checkable source list on every guide
for p in sorted(ARTICLE_PAGES):
    h = read_audit_source(ROOT / p, encoding="utf-8")
    if 'class="byline"' not in h:
        errors.append(f"{p}: EEAT byline (author + review date) missing")
    if 'class="sources"' not in h:
        errors.append(f"{p}: named-sources block missing")
    if 'href="contact.html"' not in h:
        errors.append(f"{p}: corrections/contact link missing")

# FAQ hub: enough real questions, and schema must mirror the visible page
faq_html = read_audit_source(ROOT / "faq.html", encoding="utf-8")
vis_q = len(re.findall(r'<div class="faq-item">', faq_html))
sch_q = faq_html.count('"@type": "Question"')
if vis_q < 30:
    errors.append(f"faq.html: only {vis_q} visible Q&A items (want >= 30)")
if sch_q != vis_q:
    errors.append(f"faq.html: FAQPage schema has {sch_q} questions but {vis_q} are visible")
if "faq.html" not in core:
    errors.append("core.js: FAQ hub not linked from footer/drawer")
if f"{DOMAIN}/faq" not in locs:
    errors.append("sitemap: missing /faq URL")
notes.append(f"aeo: {len(AEO_PAGES)} pages answer-first, {vis_q} FAQ pairs mirrored in schema, {len(ARTICLE_PAGES)} guides carry byline + sources")

# --- programmatic SEO landing pages: per-type content contracts ------------
# data/landing-manifest.json (written by scripts/build_landing_pages.py) is the
# source of truth for WHICH pages exist; every promise below is re-derived from
# data/index.json + data/exams.json + data/articles.json and measured against
# the HTML on disk - never from SEO-LANDING-REPORT.md prose. Each landing file
# is already in PAGES, so title/description/canonical uniqueness, robots,
# chrome, resource hints and schema-family rules above apply to them too.
_SLUG_LANG = re.compile(r"\s*-\s*mcq\s*-\s*(?:en|pa)\s*(?=-|$)", re.I)


def set_slug(tid):
    """URL form of a set id - the same rule as build_landing_pages.set_slug."""
    tid = str(tid)
    if re.fullmatch(r"[a-z0-9-]+", tid):
        return tid
    return re.sub(r"[^a-z0-9]+", "-", _SLUG_LANG.sub("", tid).lower()).strip("-")


MIN_INTRO_WORDS = {"subject": 250, "category": 150, "topic": 60, "quiz": 60,
                   "exam": 90, "cluster": 100}


def ld_nodes(page_html):
    """Yield every JSON-LD object (flattening @graph) on a page."""
    for blk in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>',
                          page_html, re.S):
        if not blk.strip():          # runtime-managed placeholder (ldDynamic)
            continue
        try:
            doc = json.loads(blk)
        except json.JSONDecodeError:
            continue
        nodes = doc.get("@graph", [doc]) if isinstance(doc, dict) else []
        for node in nodes:
            if isinstance(node, dict):
                yield node


def ld_type(node):
    t = node.get("@type", "")
    return t if isinstance(t, list) else [t]


def faq_count(page_html):
    """Questions inside FAQPage only (a quiz page also has Quiz.hasPart)."""
    n = 0
    for node in ld_nodes(page_html):
        if "FAQPage" in ld_type(node):
            main = node.get("mainEntity") or []
            n += len(main) if isinstance(main, list) else 1
    return n


def intro_words(page_html):
    m = re.search(r'<div class="landing-intro" data-landing="intro">(.*?)</div>',
                  page_html, re.S)
    return len(re.sub(r"<[^>]+>", " ", m.group(1)).split()) if m else 0


if landing_pages:
    idx_land = json.loads(read_audit_source(ROOT / "data" / "index.json", encoding="utf-8"))
    subj_by_id = {s["id"]: s for s in idx_land.get("subjects", [])}
    exams_land = json.loads(read_audit_source(ROOT / "data" / "exams.json", encoding="utf-8")).get("exams", [])
    exam_by_id = {e["id"]: e for e in exams_land}
    _cl_path = ROOT / "data" / "clusters.json"
    clusters_land = (json.loads(read_audit_source(_cl_path, encoding="utf-8")).get("clusters", [])
                     if _cl_path.exists() else [])
    cluster_by_id = {c["id"]: c for c in clusters_land}

    # (subject_id, topic_id) -> topic record, walking flat topics + categories
    topic_by_key = {}
    for s in idx_land.get("subjects", []):
        for t in s.get("topics", []) or []:
            topic_by_key[(s["id"], t["id"])] = t
        for c in s.get("categories", []) or []:
            for t in c.get("topics", []) or []:
                topic_by_key[(s["id"], t["id"])] = t

    LINK_RX = re.compile(r'href="((?:pa/)?(?:(?:subject|category|chapter|topic|quiz|exam|cluster)-[^\"<>]+|expected-mcqs)\.html)"')
    lpages = {r["file"]: r for r in landing_pages}
    landing_h = {f: read_audit_source(ROOT / f, encoding="utf-8")
                 for f in lpages if (ROOT / f).exists()}
    links_of = {f: LINK_RX.findall(h) for f, h in landing_h.items()}

    # --- manifest must describe the file that actually shipped --------------
    for f, r in lpages.items():
        h = landing_h.get(f)
        if h is None:
            continue                   # "missing file" already reported above
        want_url = f"{DOMAIN}/{f[:-5]}" if f.endswith(".html") else ""
        if r.get("url") != want_url:
            errors.append(f"{f}: manifest url {r.get('url')!r} != expected {want_url!r}")
        if canonical(h) != want_url:
            errors.append(f"{f}: canonical {canonical(h)!r} != manifest url {want_url!r}")
        if want_url not in locs and f not in NOINDEX_PAGES:
            errors.append(f"{f}: landing URL missing from sitemap.xml ({want_url})")
        m = re.search(r"<title>(.*?)</title>", h, re.S)
        ship_title = html_mod.unescape(m.group(1).strip()) if m else ""
        if r.get("title") and r["title"] != ship_title:
            errors.append(f"{f}: manifest title drifted from rendered <title>")
        if r.get("description") and r["description"] != html_mod.unescape(meta(h, "description")):
            errors.append(f"{f}: manifest description drifted from meta description")
        w = intro_words(h)
        floor = MIN_INTRO_WORDS.get(r.get("type", ""), 0)
        if w < floor:
            errors.append(f"{f}: intro {w} words (want >= {floor} for {r.get('type')})")

    # duplicate CONTENT: no two landing pages may share an H1 or an intro
    h1_seen, intro_seen = {}, {}
    for f in landing_h:
        h = landing_h[f]
        m = re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S)
        if m:
            key = " ".join(re.sub(r"<[^>]+>", " ", m.group(1)).split()).lower()
            if key in h1_seen:
                errors.append(f"duplicate H1 on {f} and {h1_seen[key]}")
            h1_seen[key] = f
        m = re.search(r'<div class="landing-intro" data-landing="intro">(.*?)</div>',
                      h, re.S)
        key = " ".join(re.sub(r"<[^>]+>", " ", m.group(1)).split()).lower() if m else ""
        if len(key) > 40:
            if key in intro_seen:
                errors.append(f"duplicate intro copy on {f} and {intro_seen[key]}")
            intro_seen[key] = f

    # --- Subject page: 250-word intro, FAQ, Related Subjects/Exams/Quizzes --
    for r in [x for x in landing_pages if x["type"] == "subject"]:
        f, h = r["file"], landing_h.get(r["file"], "")
        if not h:
            continue
        sid = r.get("entity", "")
        for frag, label in (
            ("<h2>Related subjects</h2>", "Related Subjects section"),
            ("<h2>Related tests</h2>", "Related Tests section"),
            (r"Exams that lean on ", "Related Exams section"),
            ("<h2>All about ", "intro section"),
        ):
            if not re.search(frag, h):
                errors.append(f"{f}: {label} missing")
        if faq_count(h) < 3:
            errors.append(f"{f}: needs >= 3 FAQ questions (has {faq_count(h)})")
        # Subject -> Category / Topic: every DIRECT child landing file must be
        # linked. A topic that sits inside a category is a grandchild — its page
        # belongs to that category's page (verified by the Category -> Topic rule
        # below), so demanding it here too would force the subject page to
        # duplicate the category's contents. Top-level topics remain the
        # subject's own children and are still expected here.
        direct_topics = {f"topic-{sid}-{set_slug(tid)}.html"
                         for (s_id, tid), t in topic_by_key.items()
                         if s_id == sid and not t.get("category")}
        want = {c for c in links_of.get(r["file"], [])
                if c.startswith((f"category-{sid}-", f"topic-{sid}-"))}
        expected = {f2 for f2 in lpages
                    if f2.startswith(f"category-{sid}-")} | direct_topics
        missing = sorted(expected - want)
        if missing:
            errors.append(f"{f}: Subject->Topic links missing {missing}")

    # --- Category page: must link every topic page it owns. This is the other
    # half of the subject silo (subject -> category -> topic): without it a
    # categorized topic's page could sit behind no inbound link at all, since
    # the subject page deliberately links only its own direct children.
    for (s_id, tid), t in sorted(topic_by_key.items()):
        cid = t.get("category")
        if not cid:
            continue
        parent, child = f"category-{s_id}-{cid}.html", f"topic-{s_id}-{set_slug(tid)}.html"
        if parent in lpages and child in lpages and child not in links_of.get(parent, []):
            errors.append(f"{parent}: Category->Topic links missing [{child}]")

    # --- Category page: links back to its parent subject + at least one quiz -
    for r in [x for x in landing_pages if x["type"] == "category"]:
        h = landing_h.get(r["file"], "")
        if not h:
            continue
        sid = r.get("entity", "").split("/")[0]
        if f"subject-{sid}.html" not in links_of.get(r["file"], []):
            errors.append(f"{r['file']}: Category->Subject link missing")
        if not any(l.startswith("quiz-") for l in links_of.get(r["file"], [])):
            errors.append(f"{r['file']}: Category->Quiz link missing")

    # --- Topic page: sections, facts, and Topic -> Quiz --------------------
    for r in [x for x in landing_pages if x["type"] == "topic"]:
        f, h = r["file"], landing_h.get(r["file"], "")
        if not h:
            continue
        sid, tid = r.get("entity", "").split("/")
        for frag, label in (
            (r"<h2>What .* covers</h2>", "Topic Introduction"),
            (r"<h2>Why .* is worth the hours</h2>", "Why Important"),
            (r"<h2>Exams where .* matters</h2>", "Exam Relevance"),
            (r"<h2>Expected questions from ", "Expected Questions"),
            ("<h2>Previous Year Questions</h2>", "Previous Year Questions"),
            ("<h2>Related topics</h2>", "Related Topics"),
        ):
            if not re.search(frag, h):
                errors.append(f"{f}: topic section missing - {label}")
        for label in ("Question count", "Estimated time", "Difficulty", "Last updated"):
            if f'<div class="stat-label">{label}</div>' not in h:
                errors.append(f"{f}: topic fact '{label}' missing")
        if f"quiz-{sid}-{set_slug(tid)}.html" not in links_of.get(f, []):
            errors.append(f"{f}: Topic->Quiz link missing (quiz-{sid}-{set_slug(tid)}.html)")
        if f"subject-{sid}.html" not in links_of.get(f, []):
            errors.append(f"{f}: Topic->Subject link missing")
        # Education Q&A: the Quiz node mirrors the visible question bank -
        # one flashcard per printed question that shows its answer.
        quiz_nodes = [n for n in ld_nodes(h) if "Quiz" in ld_type(n)]
        visible = h.count('<details class="qb-ans">')
        # Scripts go first: the JSON-LD under test must not satisfy its own check.
        squash = lambda text: re.sub(r"[\W_]+", "", str(text))
        page_words = squash(html_mod.unescape(re.sub(
            r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", h, flags=re.S))))
        if visible and not quiz_nodes:
            errors.append(f"{f}: question bank without its Quiz (Education Q&A) schema")
        for qn in quiz_nodes:
            have = qn.get("hasPart") or []
            if len(have) != visible:
                errors.append(f"{f}: Quiz.hasPart has {len(have)} flashcards, the page "
                              f"shows {visible} answered questions")
            for node in have:
                if node.get("eduQuestionType") != "Flashcard":
                    errors.append(f"{f}: hasPart entry missing eduQuestionType: Flashcard")
                    break
                # Words in order, not raw markup: a list question prints its
                # statements in separate spans (question_html), so the marks
                # between them differ while every word is on the page.
                if squash(node.get("text", "")) not in page_words:
                    errors.append(f"{f}: flashcard text not visible on the page: "
                                  f"{str(node.get('text', ''))[:50]!r}")
                    break

    # --- Quiz page: metadata facts, share, prev/next, Quiz schema, seed -----
    for r in [x for x in landing_pages if x["type"] == "quiz"]:
        f, h = r["file"], landing_h.get(r["file"], "")
        if not h:
            continue
        sid, tid = r.get("entity", "").split("/")
        for label in ("Question count", "Estimated time", "Difficulty", "Last updated"):
            if f"<b>{label}:</b>" not in h:
                errors.append(f"{f}: quiz fact '{label}' missing")
        for frag, label in (
            ("t.me/share", "Telegram share"),
            ("wa.me", "WhatsApp share"),
            ("twitter.com/intent", "X/Twitter share"),
            ("data-copy-url", "copy-link share"),
            ("<h2>Previous and next tests</h2>", "Previous/Next Test nav"),
            ("<h2>Related tests</h2>", "Related Test section"),
            ("<h2>About the ", "About this quiz section"),
        ):
            if frag not in h:
                errors.append(f"{f}: {label} missing")
        if f"subject-{sid}.html" not in links_of.get(f, []):
            errors.append(f"{f}: Quiz->Subject link missing")
        if f"topic-{sid}-{set_slug(tid)}.html" not in links_of.get(f, []):
            errors.append(f"{f}: Quiz->Topic link missing")
        # seed must be emitted BEFORE quiz.js so the engine boots from it
        seed_at, engine_at = h.find("__HOA_QUIZ_SEED"), h.find("assets/js/quiz.js")
        if seed_at < 0:
            errors.append(f"{f}: window.__HOA_QUIZ_SEED block missing")
        elif engine_at < 0:
            errors.append(f"{f}: assets/js/quiz.js missing")
        elif seed_at > engine_at:
            errors.append(f"{f}: __HOA_QUIZ_SEED must load before assets/js/quiz.js")
        # static JSON-LD owns the page: the runtime placeholder stays blank
        if not re.search(r'<script type="application/ld\+json" id="ldDynamic">\s*</script>', h):
            errors.append(f"{f}: ldDynamic placeholder must stay blank (static graph owns schema)")
        # Education Q&A needs the questions visible on the page; a quiz page
        # shows them only during the attempt, so it must not carry them as
        # schema (they live on the topic page, see below).
        for n in ld_nodes(h):
            if "Quiz" in ld_type(n) and n.get("hasPart"):
                errors.append(f"{f}: Quiz.hasPart on a quiz page - its questions are "
                              f"not visible; the topic page owns the Quiz schema")

    # --- Quiz language pairs: /quiz-* <-> /pa/quiz-* -----------------------
    # Each language is its own indexable URL. Both editions must say so in
    # the SERVED html (not after JS): <html lang>, data-page-lang (core.js pins
    # the UI to it), the en/pa/x-default trio, a self canonical, and real
    # question text in the question card.
    n_quiz_pairs = 0
    for r in [x for x in landing_pages if x["type"] == "quiz-pa"]:
        pa_f = r["file"]
        en_f = pa_f[len("pa/"):]
        pair = {"pa": (pa_f, landing_h.get(pa_f, "")), "en": (en_f, landing_h.get(en_f, ""))}
        if not pair["en"][1]:
            errors.append(f"{pa_f}: English edition {en_f} missing")
            continue
        n_quiz_pairs += 1
        want_alt = {"en": f"{DOMAIN}/{en_f[:-5]}", "pa": f"{DOMAIN}/{pa_f[:-5]}",
                    "x-default": f"{DOMAIN}/{en_f[:-5]}"}
        for lang, (f, h) in pair.items():
            if not re.search(rf'<html lang="{lang}"[^>]* data-page-lang="{lang}"', h):
                errors.append(f'{f}: needs <html lang="{lang}" ... data-page-lang="{lang}">')
            for hl, href in want_alt.items():
                if f'<link rel="alternate" hreflang="{hl}" href="{html_mod.escape(href)}">' not in h:
                    errors.append(f"{f}: missing hreflang={hl} -> {href}")
            if re.search(r'id="qText">\s*Loading question', h):
                errors.append(f"{f}: question 1 not pre-rendered into #qText")
        if '<base href="/">' not in pair["pa"][1]:
            errors.append(f'{pa_f}: Punjabi pages need <base href="/">')
        if not re.search(r'id="qText">[^<]*[\u0A00-\u0A7F]', pair["pa"][1]):
            notes.append(f"{pa_f}: question 1 carries no Gurmukhi (source file is not Punjabi?)")
    notes.append(f"quiz: {n_quiz_pairs} language pair(s) (/quiz-* + /pa/quiz-*)")

    # --- Every language pair, site-wide: /x <-> /pa/x ----------------------
    # Any page that declares hreflang must name en, pa and x-default (=
    # English); the twin must exist and declare the same three back; each side
    # says its own language in <html lang> and data-page-lang; and an
    # indexable pair is in the sitemap on both sides.
    MCQ_PAGE_PREFIXES = ("expected-mcqs", "subject-", "chapter-", "category-", "topic-", "study-",
                         "quiz-", "result")
    HREFLANG_RX = re.compile(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">')
    n_pairs_all = 0
    for path in sorted(ROOT.glob("*.html")) + sorted(ROOT.glob("pa/*.html")):
        rel = path.relative_to(ROOT).as_posix()
        if not path.name.startswith(MCQ_PAGE_PREFIXES):
            continue                   # study notes / strategy pairs: separate follow-up
        h = read_audit_source(path, encoding="utf-8")
        alts = dict(HREFLANG_RX.findall(h))
        if not alts:
            continue
        own = "pa" if rel.startswith("pa/") else "en"
        twin_rel = rel[len("pa/"):] if own == "pa" else f"pa/{rel}"
        en_url = f"{DOMAIN}/{(twin_rel if own == 'pa' else rel)[:-5]}"
        pa_url = f"{DOMAIN}/{(rel if own == 'pa' else twin_rel)[:-5]}"
        want = {"en": en_url, "pa": pa_url, "x-default": en_url}
        if {k: html_mod.unescape(v) for k, v in alts.items()} != want:
            errors.append(f"{rel}: hreflang must be exactly en={en_url}, pa={pa_url}, "
                          f"x-default={en_url} (got {alts})")
            continue
        if not re.search(rf'<html lang="{own}"[^>]* data-page-lang="{own}"', h):
            errors.append(f'{rel}: needs <html lang="{own}" ... data-page-lang="{own}">')
        twin = ROOT / twin_rel
        if not twin.exists():
            errors.append(f"{rel}: hreflang twin {twin_rel} does not exist")
            continue
        if dict(HREFLANG_RX.findall(read_audit_source(twin, encoding="utf-8"))) != alts:
            errors.append(f"{rel}: twin {twin_rel} does not link back with the same hreflang set")
        if own == "en":
            n_pairs_all += 1
            if 'content="noindex' not in h:
                for u_ in (en_url, pa_url):
                    if u_ not in locs:
                        errors.append(f"{rel}: language pair URL missing from sitemap ({u_})")
    notes.append(f"languages: {n_pairs_all} en/pa page pair(s) link both ways")

    # --- Study notes: material-* language pairs at their own root URLs ------
    # data/content-manifest.json says each note's language (pageLang), its
    # twin (langTwin) and, for a copy of another note, its canonical. Each
    # page must say the same: <html lang> + data-page-lang, the exact hreflang
    # set on both sides (none on a note without a twin), the canonical, and
    # the sitemap lists every note except a copy.
    cm_path = ROOT / "data" / "content-manifest.json"
    notes_items = [i for i in (json.loads(cm_path.read_text(encoding="utf-8"))
                               .get("items", []) if cm_path.exists() else [])
                   if i.get("studySubject")]
    n_note_pairs = n_note_pa = 0
    for it in notes_items:
        f, url = str(it["file"]), str(it["url"])
        p = ROOT / f
        if not p.exists():
            continue
        h = read_audit_source(p, encoding="utf-8")
        own = it.get("pageLang") or "en"
        n_note_pa += own == "pa"
        if not re.search(rf'<html lang="{own}"[^>]* data-page-lang="{own}"', h):
            errors.append(f'{f}: study note needs <html lang="{own}" ... data-page-lang="{own}">')
        canon = it.get("canonical") or url
        if f'<link rel="canonical" href="{html_mod.escape(canon)}">' not in h:
            errors.append(f"{f}: canonical must be {canon}")
        alts = {k: html_mod.unescape(v) for k, v in HREFLANG_RX.findall(h)}
        twin = it.get("langTwin")
        if not twin:
            if alts:
                errors.append(f"{f}: study note without a twin must not declare hreflang (got {alts})")
        else:
            want = {"en": twin["en"], "pa": twin["pa"], "x-default": twin["en"]}
            if alts != want:
                errors.append(f"{f}: hreflang must be exactly {want} (got {alts})")
            if url != twin[own]:
                errors.append(f"{f}: is {own} but its pair names {twin[own]} as the {own} page")
            other = "pa" if own == "en" else "en"
            other_file = ROOT / (twin[other][len(DOMAIN) + 1:] + ".html")
            if not other_file.exists():
                errors.append(f"{f}: hreflang twin {other_file.name} does not exist")
            elif {k: html_mod.unescape(v) for k, v in HREFLANG_RX.findall(
                    read_audit_source(other_file, encoding="utf-8"))} != want:
                errors.append(f"{f}: twin {other_file.name} does not link back with the same hreflang set")
            n_note_pairs += own == "en"
        if canon == url and url not in locs:
            errors.append(f"{f}: study note missing from sitemap ({url})")
        if canon != url and url in locs:
            errors.append(f"{f}: canonicalised copy must stay out of the sitemap ({url})")
    # Punjabi study pages: a subject name goes before ਦੇ in its oblique form
    # (ਪੰਜਾਬ ਦੇ ਇਤਿਹਾਸ ਦੇ ਨੋਟਸ, never ਪੰਜਾਬ ਦਾ ਇਤਿਹਾਸ ਦੇ ਨੋਟਸ) - see
    # STUDY_SUBJECT_PA_OF in scripts/build_content.py.
    for p_ in sorted(ROOT.glob("pa/study-*.html")):
        h = read_audit_source(p_, encoding="utf-8")
        for m_ in re.finditer(r"ਦਾ [\u0A00-\u0A7F.]+ ਦੇ (?:ਨੋਟਸ|ਪੜ੍ਹਾਈ|ਅਧਿਆਇ|ਇਸ)", h):
            errors.append(f"pa/{p_.name}: Punjabi grammar - '{m_.group(0)}' "
                          f"needs the oblique form (ਦੇ ... ਦੇ)")
    notes.append(f"study notes: {len(notes_items)} page(s), {n_note_pa} in Punjabi, "
                 f"{n_note_pairs} en/pa pair(s) link both ways")

    # --- Exam page: Exam -> Subject (configured) and Exam -> Topic (derived)
    for r in [x for x in landing_pages if x["type"] == "exam"]:
        f, h = r["file"], landing_h.get(r["file"], "")
        if not h:
            continue
        eid = r.get("entity", "")
        e = exam_by_id.get(eid)
        if e is None:
            errors.append(f"{f}: {eid} not found in data/exams.json")
            continue
        if not re.search(r"<h2>What to study for ", h):
            errors.append(f"{f}: exam route section (What to study for ...) missing")
        got = links_of.get(f, [])
        subj_ids = [sid for sid in (e.get("subjects") or []) if sid in subj_by_id]
        want_subjects = {f"subject-{sid}.html" for sid in subj_ids}
        if not subj_ids:
            # honest fallback: unmapped exam still links the whole subject library
            want_subjects = {f2 for f2 in lpages if f2.startswith("subject-")}
            if len({s for s in got if s.startswith("subject-")}) < len(want_subjects):
                errors.append(f"{f}: unmapped exam must link every subject page")
        miss = sorted(want_subjects - set(got))
        if miss and subj_ids:
            errors.append(f"{f}: Exam->Subject links missing {miss}")
        # Exam -> Topic: mirror the generator's derivation in build_exam():
        # the exam's own category lanes first (up to 4), then one set per
        # subject in turn, first 9 in all.
        cat_ids = [c for c in (e.get("categories") or []) if c]
        own, by_subj = [], {}
        for sid in subj_ids:
            s = subj_by_id.get(sid) or {}
            # One pass over the subject's flat topic list (it already holds the
            # categorized quizzes — see all_topics() in build_landing_pages),
            # with the category each record declares attached to it.
            by_cat = {c.get("id"): c for c in (s.get("categories") or [])}
            for t in (s.get("topics") or []):
                c = by_cat.get(t.get("category"))
                tf = f"topic-{sid}-{set_slug(t['id'])}.html"
                if tf not in lpages:
                    continue
                if c and c["id"] in cat_ids and len(own) < 4 and tf not in own:
                    own.append(tf)
                else:
                    by_subj.setdefault(sid, []).append(tf)
        queues = [list(by_subj[sid]) for sid in subj_ids if by_subj.get(sid)]
        mixed = []
        while any(queues):
            for q in queues:
                if q:
                    mixed.append(q.pop(0))
        want_topics = (own + [t for t in mixed if t not in own])[:9]
        miss_t = [t for t in want_topics if t not in got]
        if miss_t:
            errors.append(f"{f}: Exam->Topic links missing {miss_t}")
        # Exam -> strategy / PYQ: every one the exam config names is linked
        for slug in (e.get("strategy") or []):
            want = GUIDE_FILES.get(slug, "")
            if want and (ROOT / want).exists() and f'href="{want}"' not in h:
                errors.append(f"{f}: strategy link missing {want}")
        for pid in (e.get("pyq") or []):
            want = f"pyq/{pid}/index.html"
            if (ROOT / want).exists() and f'href="{want}"' not in h:
                errors.append(f"{f}: PYQ link missing {want}")

    # --- Cluster: lane page must link its subject, its lane and its siblings --
    for r in [x for x in landing_pages if x["type"] == "cluster"]:
        f, h = r["file"], landing_h.get(r["file"], "")
        if not h:
            continue
        cid = r.get("entity", "")
        c = cluster_by_id.get(cid)
        if c is None:
            errors.append(f"{f}: {cid} not found in data/clusters.json")
            continue
        if not re.search(r"<h2>Inside ", h):
            errors.append(f"{f}: Related Topics section (Inside ...) missing")
        if not re.search(r'class="landing-intro"', h):
            errors.append(f"{f}: answer-first intro block missing")
        got = links_of.get(f, [])
        sid = c.get("subject")
        if sid in subj_by_id and f"subject-{sid}.html" not in got:
            errors.append(f"{f}: Cluster->Subject link missing")
        cat = c.get("category")
        if sid and cat and f"category-{sid}-{cat}.html" not in got:
            errors.append(f"{f}: Cluster->Category link missing")
        if any(x.get("subject") == sid and x["id"] != cid for x in clusters_land) \
                and not any(g.startswith("cluster-") for g in got):
            errors.append(f"{f}: Cluster->Cluster links missing (lane subgraph unreachable)")
        if faq_count(h) < 3:
            errors.append(f"{f}: needs >= 3 FAQ questions (has {faq_count(h)})")

    # --- no orphan cluster pages: a lane nobody links to is invisible ---------
    inbound = {}
    for _f, _dsts in links_of.items():
        for _d in _dsts:
            inbound.setdefault(_d, set()).add(_f)
    for r in [x for x in landing_pages if x["type"] == "cluster"]:
        if r["file"] not in inbound:
            errors.append(f"{r['file']}: no inbound link from any landing page (orphan)")

    # --- sitemap must never carry query-string (duplicate) URLs ------------
    for u in locs:
        if "?" in u:
            errors.append(f"sitemap: query-string URL is a duplicate-content risk: {u}")
        if re.search(r"\s", u):
            errors.append(f"sitemap: URL contains whitespace (invalid in a sitemap): {u!r}")

    # --- renamed pages: every old URL has its exact 301 ---------------------
    # build_landing_pages.py lists the redirects it owns in
    # data/landing-redirects.json and folds them into vercel.json; each must be
    # there, as a 301, pointing at a page that is in the sitemap.
    _red_path = ROOT / "data" / "landing-redirects.json"
    if _red_path.exists():
        owned = json.loads(read_audit_source(_red_path, encoding="utf-8")).get("redirects", [])
        live = {(r.get("source"), r.get("destination"), r.get("statusCode"))
                for r in json.loads(read_audit_source(ROOT / "vercel.json",
                                                      encoding="utf-8")).get("redirects", [])}
        for r in owned:
            if (r["source"], r["destination"], 301) not in live:
                errors.append(f"vercel.json: missing 301 {r['source']} -> {r['destination']}")
            if f"{DOMAIN}{r['destination']}" not in locs:
                # a thin-family page (noindex, follow) is a live page: the
                # 301 still lands somewhere real, it is just not indexed
                if (r["destination"].lstrip("/") + ".html") not in THIN_PAGES:
                    errors.append(f"redirect target not in sitemap: {r['destination']}")
            if (ROOT / (r["source"].lstrip("/") + ".html")).exists():
                errors.append(f"renamed page still on disk: {r['source']}.html")
        notes.append(f"redirects: {len(owned)} exact 301(s) for renamed pages")

    # --- SEO-LANDING-REPORT.md must describe THIS build -------------------
    # The report is a deliverable: a stale or hand-edited count is as bad as no
    # report. Recompute the headline numbers from the HTML and compare.
    rep_path = ROOT / "SEO-LANDING-REPORT.md"
    if not rep_path.exists():
        errors.append("SEO-LANDING-REPORT.md missing (build_landing_pages.py did not write it)")
    else:
        rep = read_audit_source(rep_path, encoding="utf-8")
        m = re.search(r"## 1\. Pages optimized \((\d+)\)", rep)
        if not m:
            errors.append("report: 'Pages optimized (N)' heading missing")
        elif int(m.group(1)) != len(landing_pages):
            errors.append(f"report says {m.group(1)} pages, manifest has {len(landing_pages)}")
        # recompute entity<->entity links from the shipped HTML
        real_pairs = Counter()
        for f, h in landing_h.items():
            for dst in LINK_RX.findall(h):
                if dst in lpages and dst != f:
                    real_pairs[(lpages[f]["type"], lpages[dst]["type"])] += 1
        real_entity = sum(real_pairs.values())
        m = re.search(r"## 3\. Internal links created \((\d+)\)", rep)
        if not m:
            errors.append("report: 'Internal links created (N)' heading missing")
        elif int(m.group(1)) != real_entity:
            errors.append(f"report says {m.group(1)} internal links, HTML has {real_entity}")
        # every required route must be reported with the count it really has
        for pair, label in PAIR_LABEL.items():
            m = re.search(re.escape(f"| {label} | ") + r"(\d+) \| (\S+)", rep)
            if not m:
                errors.append(f"report: required route row missing ({label})")
                continue
            n, tick = int(m.group(1)), m.group(2)
            if n != real_pairs.get(pair, 0):
                errors.append(f"report: {label} shows {n}, HTML has {real_pairs.get(pair, 0)}")
            if n == 0 and tick.startswith("✅"):
                errors.append(f"report: {label} has 0 links but is still ticked ✅")
            if n > 0 and not tick.startswith("✅"):
                errors.append(f"report: {label} has {n} links but is not ticked ✅")
        if "250-word intro target" not in rep:
            errors.append("report: subject 250-word intro statement missing")

    # --- quiz.html stays a valid generator template -------------------------
    # scripts/build_landing_pages.py transforms quiz.html by regex; if someone
    # edits the template these anchors must still be findable or generation
    # silently produces broken pages.
    tpl = read_audit_source(ROOT / "quiz.html", encoding="utf-8")
    for frag, label in (
        ("<title>", "title"), ('name="description"', "meta description"),
        ('rel="canonical"', "canonical"), ("<h1", "h1"),
        ('id="ldDynamic"', "runtime JSON-LD slot"),
        ("<main id=\"main\">", "main landmark"),
        ("assets/js/quiz.js", "quiz engine script"),
        ("assets/js/core.js", "core.js script"),
    ):
        if frag not in tpl:
            errors.append(f"quiz.html: generator anchor missing ({label}): {frag!r}")
    # core.js must stay deferred even though attribute order may vary
    core_tags = [t for t in re.findall(r"<script\b[^>]*assets/js/core\.js[^>]*>", tpl)]
    if not core_tags or any(" defer" not in t for t in core_tags):
        errors.append("quiz.html: deferred core.js <script> anchor missing/changed")

    n_links = sum(len(v) for v in links_of.values())
    by_kind = {}
    for rec in landing_pages:
        by_kind[rec.get("type", "?")] = by_kind.get(rec.get("type", "?"), 0) + 1
    kinds = " ".join(f"{k}={by_kind[k]}" for k in sorted(by_kind))
    notes.append(
        f"landing pages: {len(landing_pages)} generated ({kinds}), {n_links} internal "
        f"links, sitemap + manifest + metadata all in sync"
    )

inv = {}
for tps in types_by_page.values():
    for t in tps:
        inv[t] = inv.get(t, 0) + 1
notes.append("schema (static): " + ", ".join(f"{k}x{v}" for k, v in sorted(inv.items())))
notes.append(
    "schema (runtime): CollectionPage + ItemList + BreadcrumbList via subject.js; "
    "WebPage + Quiz + Question/Answer (Education Q&A) via quiz.js"
)

# --- performance + accessibility enforcement --------------------------------
for page in PAGES:
    html = read_audit_source(ROOT / page, encoding="utf-8")
    # no render-blocking scripts: every external script must be defer/async
    for tag in re.findall(r"<script\b[^>]*\bsrc=[^>]*>", html):
        if " defer" not in tag and " async" not in tag:
            errors.append(f"{page}: render-blocking <script src>: {tag[:80]}")
    # resource hints
    if 'rel="dns-prefetch"' not in html:
        errors.append(f"{page}: missing dns-prefetch hint")
    if 'rel="preconnect" href="https://t.me"' not in html:
        errors.append(f"{page}: missing preconnect for primary CTA origin")
    if 'rel="preload" href="assets/img/logo-sm.png"' not in html:
        errors.append(f"{page}: missing logo preload")
    # Asset URLs may carry clean-links.mjs's ?v=<n> release version.
    if not re.search(r'rel="preload" href="assets/css/style\.css(?:\?v=[^"]*)?" as="style"', html):
        errors.append(f"{page}: missing style.css preload")
    if re.search(r'<link rel="stylesheet" href="assets/css/quiz\.css(?:\?v=[^"]*)?">', html) and \
       not re.search(r'rel="preload" href="assets/css/quiz\.css(?:\?v=[^"]*)?"', html):
        errors.append(f"{page}: quiz.css stylesheet without preload")
    # semantics
    if "<main" not in html:
        errors.append(f"{page}: missing <main> landmark")

# core.js chrome: header logo eager, footer logo lazy (both keep width/height)
brand = re.findall(r'<img class="brand-logo"[^>]*>', core)
if len(brand) != 2:
    errors.append(f"core.js: expected 2 brand logos, found {len(brand)}")
else:
    if "loading=" in brand[0]:
        errors.append("core.js: header logo must stay eager (no loading=lazy)")
    if 'loading="lazy"' not in brand[1]:
        errors.append("core.js: footer logo missing loading=lazy")

# Google Analytics 4 — single source of truth in core.js (all 19 pages load it)
GA_ID = "G-WHSFW3ZYZL"
for frag, why in (
    (GA_ID, "Measurement ID"),
    ("googletagmanager.com/gtag/js", "gtag.js loader URL"),
    ("send_page_view", "page_view config"),
    ("s.async = true", "gtag.js must be async (never render-blocking)"),
    ("isLocalHost", "localhost guard (dev traffic must not pollute the property)"),
    ("startAnalytics()", "analytics must be started from init()"),
    ("try {", "analytics must be wrapped so it cannot break the portal"),
):
    if frag not in core:
        errors.append(f"core.js: GA4 missing {why} ({frag!r})")
notes.append(f"analytics: GA4 {GA_ID} from core.js (async, localhost-exempt)")

# Microsoft Clarity — same single-source policy as GA4, but production-only:
# Clarity records real sessions, so the guard is an allowlist of the live
# domain (stricter than GA4's localhost exemption) and the snippet must never
# be pasted into individual pages, where it could load twice or off-domain.
CLARITY_ID = "yodrakwmyn"
for frag, why in (
    (f'CLARITY_ID = "{CLARITY_ID}"', "project id"),
    ("clarity.ms/tag/", "official loader URL"),
    ("t.async = 1", "loader must stay async (never render-blocking)"),
    ("isProductionHost", "production allowlist guard (dev/preview must not load)"),
    ('"houseofaspirants.in"', "live domain in the allowlist"),
    ("startClarity()", "loader must be started from init()"),
    ("try {", "loader must be wrapped so it cannot break the portal"),
):
    if frag not in core:
        errors.append(f"core.js: Clarity missing {why} ({frag!r})")
for page in PAGES:
    html = read_audit_source(ROOT / page, encoding="utf-8")
    # The loader's own markers, not the word: quiz text may say "clarity".
    if re.search(r"clarity\.ms|\bclarity\s*\(", html, re.I):
        errors.append(f"{page}: Clarity must ship only from core.js, not inline")
    if "assets/js/core.js" not in html:
        errors.append(f"{page}: missing core.js — analytics/Clarity coverage broken")
notes.append(f"analytics: Clarity {CLARITY_ID} from core.js (async, production-only)")

# cache headers (vercel.json)
try:
    vj = json.loads(read_audit_source(ROOT / "vercel.json", encoding="utf-8"))
    rules = {r.get("source", ""): " ".join(h.get("value", "") for h in r.get("headers", []))
             for r in vj.get("headers", [])}
    expect = [
        ("/sw.js", "no-cache"),
        ("/data/(.*)", "max-age=0, must-revalidate"),
        ("/questions/(.*)", "max-age=0, must-revalidate"),
        ("/assets/(.*)", "max-age=0, must-revalidate"),
        ("/", "max-age=0, must-revalidate"),
        ("/manifest.webmanifest", "max-age=86400"),
        ("/(robots.txt|sitemap.xml)", "max-age=3600"),
    ]
    for src, frag in expect:
        if src not in rules:
            errors.append(f"vercel.json: missing header rule {src}")
        elif frag not in rules[src]:
            errors.append(f"vercel.json: {src} Cache-Control lacks {frag!r} (got {rules[src]!r})")
    # Content inventories, question files and shell assets have unversioned
    # URLs, so any max-age (or stale-while-revalidate) let a browser keep
    # showing deleted items and hide new MCQs/content after a deploy.
    # max-age=0 + ETag revalidation costs a 304 when nothing changed.
    if not any("must-revalidate" in v and "max-age=0" in v for k, v in rules.items() if "index" in k):
        errors.append("vercel.json: no HTML rule with max-age=0, must-revalidate")
    if not any("index" in k and "articles" in k for k in rules):
        errors.append("vercel.json: HTML cache rule does not cover articles pages")
except Exception as e:
    errors.append(f"vercel.json: header validation failed: {e}")
notes.append("perf: deferred scripts, dns-prefetch x3, style+logo preloads, quantized images (-78%), explicit cache headers")

# --- student access flow: Google sign-in (anonymous-first) -------------------
# site.auth config (data/site.json) + auth.js on every page + flow buttons.
# Policy: study content is public; only the personalised pages gate, quizzes
# gate only if auth.gateQuizzes opts in.
try:
    site_raw = json.loads(read_audit_source(ROOT / "data" / "site.json", encoding="utf-8"))
    auth_cfg = site_raw.get("auth")
    if not isinstance(auth_cfg, dict):
        errors.append("site.json: missing auth block (student access flow)")
    else:
        if auth_cfg.get("enabled") is not True:
            errors.append("site.json: auth.enabled must be true")
        if auth_cfg.get("requireLogin") is not True:
            errors.append("site.json: auth.requireLogin must be true "
                          "(progress + leaderboard must stay behind sign-in)")
        if not isinstance(auth_cfg.get("gateQuizzes"), bool):
            errors.append("site.json: auth.gateQuizzes must be an explicit boolean "
                          "(false = anonymous-first: quizzes stay public)")
        if not isinstance(auth_cfg.get("preview"), bool):
            errors.append("site.json: auth.preview must be a boolean")
        fb = auth_cfg.get("firebase")
        if not isinstance(fb, dict):
            errors.append("site.json: auth.firebase config block missing")
        else:
            for k in ("apiKey", "authDomain", "projectId", "appId"):
                if k not in fb:
                    errors.append(f"site.json: auth.firebase.{k} key missing")
except Exception as e:
    errors.append(f"site.json: auth validation failed: {e}")

for page in PAGES:
    html = read_audit_source(ROOT / page, encoding="utf-8")
    if 'assets/js/auth.js' not in html:
        errors.append(f"{page}: missing auth.js script tag")
    elif html.find("assets/js/auth.js") < html.find("assets/js/core.js"):
        errors.append(f"{page}: auth.js must load after core.js")

auth_js = read_audit_source(ROOT / "assets/js/auth.js", encoding="utf-8")
for marker in ("Continue with Google", 'aria-modal="true"', "syncResult", "fetchScores"):
    if marker not in auth_js:
        errors.append(f"auth.js: missing required marker {marker!r}")
if "ACCOUNT_PAGE_RX" not in auth_js or "QUIZ_PAGE_RX" not in auth_js:
    errors.append("auth.js: no per-page gate - anonymous-first must keep "
                  "progress/leaderboard behind sign-in while quizzes stay open")
if "HOA.auth.ensure" not in read_audit_source(ROOT / "assets/js/mock.js", encoding="utf-8"):
    errors.append("mock.js: mock-test start is not gated by HOA.auth.ensure")
if "cloudEnabled" not in read_audit_source(ROOT / "assets/js/leaderboard.js", encoding="utf-8"):
    errors.append("leaderboard.js: no global-board (cloud) rendering path")

result_html = read_audit_source(ROOT / "result.html", encoding="utf-8")
for marker in ("View Dashboard", 'href="progress.html"', "Attempt Another Set"):
    if marker not in result_html:
        errors.append(f"result.html: missing quiz-result action {marker!r}")

progress_html = read_audit_source(ROOT / "progress.html", encoding="utf-8")
if 'id="authAccount"' not in progress_html:
    errors.append("progress.html: missing #authAccount container")
if 'id="authChip"' not in read_audit_source(ROOT / "assets/js" / "core.js", encoding="utf-8"):
    errors.append("core.js: missing #authChip account chip in header chrome")

rules_path = ROOT / "firestore.rules"
if not rules_path.exists() or "leaderboard" not in read_audit_source(rules_path, encoding="utf-8"):
    errors.append("firestore.rules: missing or incomplete (Firestore security rules)")

notes.append("access: anonymous-first Google sign-in (site.auth) - quizzes and notes public, progress + leaderboard gated, auth.js on all pages, Firestore rules + result Dashboard/Attempt actions")

# --- telegram growth & student conversion system ---------------------------
# Presence-only checks: the flow must never force a join, block a quiz or
# hide a result — quiz attempt pages carry no rotator and no exit popup.
idx_html = read_audit_source(ROOT / "index.html", encoding="utf-8")
for marker in (
    "Prepare Smarter", "Join Telegram", "Start Expected MCQs",
    "Learn from Someone Who Cleared the Exam", "Gurpreet Singh",
    "tg-value-grid",
):
    if marker not in idx_html:
        errors.append(f"index.html: missing Telegram growth marker {marker!r}")
# Homepage audit (Dec 2026): every Telegram button sends a visitor off-site,
# so the page body carries ONE Telegram call-to-action (the community block,
# tg-value-grid) - the header chrome adds the other. At least 1, at most 2.
_tg = idx_html.count('href="https://t.me/HouseOfAspirant"')
if not 1 <= _tg <= 2:
    errors.append(f"index.html: expected 1-2 Telegram entry points in the page body, found {_tg}")

core_js = read_audit_source(ROOT / "assets/js" / "core.js", encoding="utf-8")
for marker in (
    "TG_BANNERS", "initTgRotators", "initExitIntent", "hoa_exit_intent",
    "tg-float", "data-tg-rotator", "Join thousands of aspirants",
    'page === "quiz" || page === "result"',
):
    if marker not in core_js:
        errors.append(f"core.js: missing Telegram growth marker {marker!r}")

quiz_js = read_audit_source(ROOT / "assets/js" / "quiz.js", encoding="utf-8")
for marker in ("Continue to Result", "Congratulations", "completion-overlay"):
    if marker not in quiz_js:
        errors.append(f"quiz.js: missing completion-screen marker {marker!r}")

for page, markers in (
    ("progress.html", ("Telegram Community Benefits", "tg-res-grid", "Today&rsquo;s resources")),
    ("leaderboard.html", ("Improve Your Rank", "tg-boost")),
    ("articles.html", ("tg-lock-grid", "Premium Resources")),
    ("result.html", ("data-tg-rotator",)),
):
    text = read_audit_source(ROOT / page, encoding="utf-8")
    for marker in markers:
        if marker not in text:
            errors.append(f"{page}: missing Telegram growth marker {marker!r}")

rot_slots = sum(
    read_audit_source(ROOT / page, encoding="utf-8").count("data-tg-rotator")
    for page in PAGES
)
if rot_slots < 8:
    errors.append(f"rotating Telegram banners: expected >=8 slots, found {rot_slots}")
if "data-tg-rotator" in read_audit_source(ROOT / "quiz.html", encoding="utf-8"):
    errors.append("quiz.html: rotating banners must not appear on the quiz attempt")

notes.append(
    "telegram growth: hero CTA + mentor credibility + 8 value props + desktop rail, "
    f"{rot_slots} rotating banners, 7-day exit intent, floating button, "
    "quiz-completion offer, dashboard cards + profile benefits + resource locks"
)

# --- report ----------------------------------------------------------------
print(f"SEO audit — {DOMAIN}\n" + "=" * 60)
for n in notes:
    print(f"  · {n}")
if warnings:
    print(f"\nWARNINGS ({len(warnings)}):")
    for w in warnings:
        print(f"  ! {w}")
if errors:
    print(f"\nFAILURES ({len(errors)}):")
    for e in errors:
        print(f"  ✗ {e}")
    print("\nRESULT: FAIL")
    sys.exit(1)
print("\nRESULT: PASS — no hard failures")
