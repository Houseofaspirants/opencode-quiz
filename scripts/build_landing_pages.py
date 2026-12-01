#!/usr/bin/env python3
"""
 ============================================================================
  HOUSE OF ASPIRANTS - PROGRAMMATIC SEO LANDING PAGE BUILDER
 ----------------------------------------------------------------------------
  Reads the manifest (data/index.json), the config files and the authored
  copy (data/seo_copy.json) and generates one independent, crawlable SEO
  landing page per entity:

      data-driven entity          file                        URL
      ------------------------------------------------------------------
      Subject      subject-<id>.html              /subject-<id>
      Category     category-<subject>-<cat>.html  /category-<subject>-<cat>
      Topic        topic-<subject>-<topic>.html   /topic-<subject>-<topic>
      Quiz         quiz-<subject>-<topic>.html     /quiz-<subject>-<topic>
      Exam         exam-<id>.html                 /exam-<id>

  Every page is emitted at the repository ROOT (never in a sub-folder) so the
  shared chrome, stylesheets, images and core.js fetches keep working with the
  site's existing RELATIVE paths - no <base> tag, no path rewriting.

  It also writes:
      data/landing-manifest.json   -> single source of truth for the sitemap
                                      (read by build_index.py / build-index.mjs)
                                      and by scripts/seo_check.py
      SEO-LANDING-REPORT.md        -> pages optimized / metadata / internal
                                      links / duplicate-content analysis

  DESIGN RULES
    • Questions are READ, never generated or invented. Quiz schema mirrors the
      same normalised records the screen renders (see assets/js/core.js
      normalizeQuestions).
    • No factual claims about vacancies, dates, marks or eligibility. Copy is
      either authored in data/seo_copy.json or derived from real site data
      (counts, categories, linked exams, site settings).
    • The interactive quiz is NOT rebuilt: quiz pages are a transformed copy
      of quiz.html plus a seed object that quiz.js reads at boot.
    • Idempotent + stale-aware: re-running deletes landing pages whose entity
      no longer exists.

  USAGE:  python3 scripts/build_landing_pages.py
  Then:   python3 scripts/seo_check.py          (enforced gate)
 ============================================================================
"""
import difflib
import html as html_mod
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://houseofaspirants.in"
DATA = os.path.join(ROOT, "data")

GENERATED_PREFIXES = ("subject-", "category-", "chapter-", "topic-", "quiz-", "exam-",
                      "cluster-")

WARNINGS = []
LINKS = []          # every internal link the generator emits (for the report)
PAGES = []          # manifest records


def warn(msg):
    WARNINGS.append(msg)
    print(f"  \u26A0 {msg}")


def info(msg):
    print(f"  \u2714 {msg}")


def read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def esc(text):
    """HTML-escape for attribute / text nodes."""
    return html_mod.escape(str(text), quote=True)


# Question layout - twin of questionBlocks() / questionHtml() in assets/js/core.js
# (same regexes, same markup), so the printed first question and the question
# bank read like the live quiz and the card does not jump when JS repaints it.
QS_HEAD = re.compile(r"^((?:List|ਸੂਚੀ|Column|ਕਾਲਮ)[\s-]*(?:II|I|2|1)(?:\s*\([^)]*\))?)\s*:?\s*(.*)$",
                     re.I)
QS_MARK = re.compile(r"^(\(?(?:\d{1,2}|[A-Za-z]|[ivxIVX]{2,4})[.)])\s+(\S.*)$")


def _qs_kind(mark):
    return "1" if re.search(r"\d", mark) else "A" if re.search(r"[A-Z]", mark) else "a"


def question_blocks(text):
    blocks, open_list = [], None
    for raw in str(text if text is not None else "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        head = QS_HEAD.match(line)
        if head:
            parts = [x for x in re.split(r"\s*;\s*|\s{2,}", head.group(2)) if x] \
                if head.group(2) else []
            found = [QS_MARK.match(x) for x in parts]
            if all(found):
                open_list = {"head": head.group(1),
                             "kind": _qs_kind(found[0].group(1)) if found else "",
                             "items": [(m.group(1), m.group(2)) for m in found]}
                blocks.append(open_list)
            else:
                blocks.append({"text": line})
                open_list = None
            continue
        m = QS_MARK.match(line)
        if not m:
            blocks.append({"text": line})
            open_list = None
            continue
        kind = _qs_kind(m.group(1))
        if open_list and not open_list["kind"]:
            open_list["kind"] = kind
        if not open_list or open_list["kind"] != kind:
            open_list = {"head": "", "kind": kind, "items": []}
            blocks.append(open_list)
        open_list["items"].append((m.group(1), m.group(2)))
    out = []
    for b in blocks:
        if "items" in b and len(b["items"]) < (1 if b["head"] else 2):
            b = {"text": b["head"] or " ".join(b["items"][0])}
        out.append(b)
    return out


def question_html(text):
    blocks = question_blocks(text)
    if len(blocks) < 2 and not (blocks and "items" in blocks[0]):
        return esc(str(text).strip())

    def as_list(b):
        head = f'<span class="qs-head">{esc(b["head"])}</span>' if b["head"] else ""
        items = "".join(f'<span class="qs-item"><span class="qs-mark">{esc(m)}</span>'
                        f'<span>{esc(t)}</span></span>' for m, t in b["items"])
        return f'<span class="qs-list">{head}{items}</span>'

    out, i = [], 0
    while i < len(blocks):
        b = blocks[i]
        if "items" not in b:
            out.append(f'<span class="qs-line">{esc(b["text"])}</span>')
        elif i + 1 < len(blocks) and "items" in blocks[i + 1]:
            out.append(f'<span class="qs-cols">{as_list(b)}{as_list(blocks[i + 1])}</span>')
            i += 1
        else:
            out.append(as_list(b))
        i += 1
    return f'<span class="qs">{"".join(out)}</span>'


def words(text):
    return len(re.findall(r"[A-Za-z0-9%&'-]+", text))


def para(text):
    return f"      <p>{esc(text)}</p>"


def join_paras(paras):
    return "\n".join(para(p) for p in paras)


# ---------------------------------------------------------------- metadata --
def first_fit(*candidates):
    """The first title candidate at or under 60 chars, else the last one
    (fit_title then trims it). Titles lead with the words students type:
    "<chapter> MCQs", "chapter wise", "with answers"."""
    for c in candidates:
        if len(" ".join(str(c).split())) <= 60:
            return c
    return candidates[-1]


def fit_title(base, fallback, trim_suffix=""):
    """Keep titles at or under 60 chars (Google truncation point)."""
    t = " ".join(str(base).split())
    if len(t) <= 60:
        return t
    t = " ".join(str(fallback).split())
    if len(t) <= 60:
        return t
    if len(t) > 60:  # last resort: trim, preserving the page's purpose
        t = t[:60 - len(trim_suffix)].rsplit(" ", 1)[0] + trim_suffix
    return t


DESC_TAILS = [
    " Start practising on House of Aspirants - no login needed.",
    " MCQ practice for Punjab exams.",
    " MCQ practice with answers.",
    " MCQ practice.",
    " Practise now.",
]


def fit_desc(base):
    """Pad / trim a meta description into the 140-160 character window."""
    d = " ".join(str(base).split())
    if len(d) > 160:
        # Prefer the longest COMPLETE unit that fits the window: a whole
        # sentence, else a whole clause, else a whole word - and always close
        # the sentence, because an open clause is the bug this replaced.
        head = d[:160]
        cut = max(head.rfind(". "), head.rfind("! "), head.rfind("? "),
                  head.rfind("। "))
        if cut >= 130:
            d = head[:cut + 1]
        else:
            cut = max(head.rfind(", "), head.rfind("; "), head.rfind(" - "))
            if cut >= 120:
                d = head[:cut].rstrip() + "."
            else:
                d = head[:159].rsplit(" ", 1)[0].rstrip(",;:- ") + "."
    # Top up with the LONGEST natural tail that still fits the 160 ceiling,
    # repeating with shorter tails until the 140 floor is cleared. (A single
    # `break` here is what once left 132-char descriptions below the window.)
    seen = set()
    while len(d) < 140:
        if not d.endswith((".", "!", "?", ":", "।")):
            d += "."
        room = 160 - len(d)
        cands = [t for t in DESC_TAILS if len(t) <= room and d + t not in seen]
        if not cands:
            break
        tail = max(cands, key=len)
        seen.add(d + tail)
        d += tail
    # Belt and braces: never ship a description that stops mid-sentence.
    if d and not d.endswith((".", "!", "?", ":", "।")):
        d = (d + "." if len(d) < 160 else d[:159].rsplit(" ", 1)[0] + ".")
    return d


def keywords(*parts):
    seen, out = set(), []
    for p in parts:
        for piece in str(p).split(","):
            k = piece.strip()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                out.append(k)
    return ", ".join(out[:12])


def ld_script(obj):
    body = json.dumps(obj, indent=2, ensure_ascii=False)
    return f'  <script type="application/ld+json">\n{body}\n  </script>'


# ------------------------------------------------------------- breadcrumbs --
def crumb_nav(crumbs):
    """Visible flat breadcrumb (matches the .breadcrumb markup on the site)."""
    parts = ['        <nav class="breadcrumb" aria-label="Breadcrumb">']
    for i, (label, href) in enumerate(crumbs):
        if href and i < len(crumbs) - 1:
            parts.append(f'          <a href="{esc(href)}">{esc(label)}</a>')
        else:
            parts.append(f"          <span>{esc(label)}</span>")
        if i < len(crumbs) - 1:
            parts.append("          <span>/</span>")
    parts.append("        </nav>")
    return "\n".join(parts)


def crumb_ld(url, crumbs):
    """crumbs: [(label, item_url_or_None)] - None means 'this page'."""
    items = []
    for i, (label, href) in enumerate(crumbs, 1):
        item = {"@type": "ListItem", "position": i, "name": label}
        if href:
            item["item"] = href if href.startswith("http") else f"{BASE}/{href}"
        else:
            item["item"] = url
        items.append(item)
    return {
        "@type": "BreadcrumbList",
        "@id": f"{url}#breadcrumb",
        "itemListElement": items,
    }


# ----------------------------------------------------------------- blocks ---
def section_head(eyebrow, title, hint="", button=""):
    out = ['        <div class="section-head">', "          <div>"]
    if eyebrow:
        out.append(f'            <span class="eyebrow">{esc(eyebrow)}</span>')
    out.append(f"            <h2>{esc(title)}</h2>")
    if hint:
        out.append(f"            <p>{esc(hint)}</p>")
    out.append("          </div>")
    if button:
        out.append(button)
    out.append("        </div>")
    return "\n".join(out)


def card_grid(items, cols=3):
    """items: [(title, blurb, href, meta)] -> card grid (h3 inside an h2 section).

    An empty href renders a plain <h3>: syllabus-area cards are labels for
    content that is not its own page, and a link that goes nowhere would be a
    soft 404 (and would be caught by seo_check's internal-link audit).
    """
    if not items:
        return ""
    out = [f'        <div class="grid grid-{cols}">']
    for title, blurb, href, meta in items:
        out.append('          <article class="card card-pad">')
        head = (f'<a class="ilink" href="{esc(href)}">{esc(title)}</a>' if href
                else esc(title))
        out.append(f"            <h3>{head}</h3>")
        if blurb:
            out.append(f'            <p class="muted">{esc(blurb)}</p>')
        if meta:
            out.append(f'            <p class="text-sm muted">{esc(meta)}</p>')
        out.append("          </article>")
    out.append("        </div>")
    return "\n".join(out)


def facts_grid(pairs):
    """Stat cards for a landing page.

    A count of 0 is not information about the page - it is an empty product
    shot ("0 Questions") on a page we just chose to publish. Drop zero-valued
    COUNTS; labels that carry a real value (a parent subject, an estimated
    time) always stay. The whole grid disappears when nothing is left."""
    cards = [(label, value) for label, value in pairs
             if str(value).strip() != "0"]
    if not cards:
        return ""
    out = ['        <div class="stats-grid mt-3" style="max-width:760px">']
    for label, value in cards:
        out.append('          <div class="stat-card">')
        out.append(f'            <div class="stat-num">{esc(value)}</div>')
        out.append(f'            <div class="stat-label">{esc(label)}</div>')
        out.append("          </div>")
    out.append("        </div>")
    return "\n".join(out)


def faq_section(eyebrow, title, hint, faqs, lang="en"):
    out = ['    <section class="section" style="padding-top:0">',
           '      <div class="container" style="max-width:860px">']
    out.append(section_head(
        eyebrow, title, hint,
        '          <a class="btn btn-soft" href="faq.html">'
        + ("ਸਾਰੇ ਸਵਾਲ" if lang == "pa" else "All questions") + ' \u2192</a>'))
    out.append('        <div class="faq-list">')
    for q, a in faqs:
        out.append('          <div class="faq-item">')
        out.append(f"            <h3>{esc(q)}</h3>")
        out.append(f"            <p>{esc(a)}</p>")
        out.append("          </div>")
    out.append("        </div>")
    out.append("      </div>")
    out.append("    </section>")
    return "\n".join(out)


def faq_ld(url, faqs, faq_id=None):
    return {
        "@type": "FAQPage",
        "@id": f"{url}#{faq_id or 'faq'}",
        "isPartOf": {"@id": f"{BASE}/#website"},
        "mainEntity": [
            {"@type": "Question", "name": q,
             "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in faqs
        ],
    }


_authors = read_json(os.path.join(ROOT, "data", "authors.json")).get("authors", [])
CURATOR = next((a for a in _authors if a.get("id") == "gurpreet-singh"), None)
CURATOR_URL = f"{BASE}/author-gurpreet-singh"


def curator_ld():
    """The person who curates the question sets and exam pages (E-E-A-T)."""
    if not CURATOR:
        return None
    node = {"@type": "Person", "name": CURATOR["name"], "url": CURATOR_URL,
            "jobTitle": CURATOR.get("role", "")}
    if CURATOR.get("award"):
        node["award"] = CURATOR["award"]
    return node


def curator_box(lang="en"):
    """A one-line trust strip: who curates this page and why to trust him."""
    if not CURATOR:
        return ""
    if lang == "pa":
        line = ("ਤਿਆਰ ਕਰਤਾ: <a class=\"ilink\" href=\"author-gurpreet-singh.html\">"
                f"{esc(CURATOR['name'])}</a> · Punjab Police SI, Rank 2 (713/800) · "
                "House of Aspirants ਦੇ ਸੰਸਥਾਪਕ")
        more = "ਕਹਾਣੀ ਪੜ੍ਹੋ"
    else:
        line = ("Curated by <a class=\"ilink\" href=\"author-gurpreet-singh.html\">"
                f"{esc(CURATOR['name'])}</a> · Punjab Police SI, Rank 2 (713/800) · "
                "Founder, House of Aspirants")
        more = "Read his story"
    return section_wrap(
        '        <div class="card card-pad curator-box" data-landing="curator">\n'
        f'          <p class="text-sm" style="margin:0">{line} · '
        f'<a class="ilink" href="about.html">{more} →</a></p>\n'
        '        </div>', pad_top=False)


def webpage_ld(url, name, description, crumb_id, has_part=None):
    node = {
        "@type": "WebPage",
        "@id": f"{url}#webpage",
        "url": url,
        "name": name,
        "description": description,
        "isPartOf": {"@id": f"{BASE}/#website"},
        "publisher": {"@id": f"{BASE}/#organization"},
        "breadcrumb": {"@id": crumb_id},
        "inLanguage": "en-IN",
    }
    if has_part:
        node["hasPart"] = has_part
    if curator_ld():
        node["editor"] = curator_ld()
    return node


# ----------------------------------------------------------- page skeleton --
HEAD_TMPL = """<!DOCTYPE html>
<html lang="{lang}" data-theme="light"{page_lang}>
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
{base_tag}  <title>{title}</title>
  <meta name="description" content="{description}">
  <meta name="keywords" content="{keywords}">
  <meta name="robots" content="index, follow">
  <meta name="theme-color" content="#4f46e5">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="House of Aspirants">
  <meta property="og:url" content="{url}">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:image" content="{og_image}">{og_extra}
  <meta property="og:locale" content="{locale}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title}">
  <meta name="twitter:description" content="{description}">
  <meta name="twitter:image" content="{og_image}">
  <link rel="canonical" href="{url}">{alternates}
{ld}
  <link rel="preconnect" href="https://t.me">
  <link rel="dns-prefetch" href="//t.me">
  <link rel="dns-prefetch" href="//instagram.com">
  <link rel="dns-prefetch" href="//youtube.com">
  <link rel="preload" href="assets/img/logo-sm.png" as="image" type="image/png">
  <link rel="icon" href="assets/img/favicon-32.png" type="image/png" sizes="32x32">
  <link rel="apple-touch-icon" sizes="180x180" href="assets/img/icon-180.png">
  <link rel="manifest" href="manifest.webmanifest">
  <link rel="preload" href="assets/css/style.css" as="style">
  <link rel="stylesheet" href="assets/css/style.css">
</head>

<body data-page="landing">
  <div data-site-header><noscript>
    <header class="site-header"><div class="container header-inner">
      <a class="brand" href="index.html"><span class="brand-name">House of Aspirants</span></a>
      <nav class="main-nav" aria-label="Primary"><ul class="nav-list">
        <li><a class="nav-link" href="index.html">Home</a></li>
        <li><a class="nav-link" href="index.html#subjects">Subjects</a></li>
        <li><a class="nav-link" href="punjab-exams.html">Exams</a></li>
        <li><a class="nav-link" href="faq.html">FAQ</a></li>
        <li><a class="nav-link" href="mock.html">Mock Tests</a></li>
      </ul></nav>
    </div></header>
  </noscript></div>

  <main id="main">
{hero}
{body}
{faq}
  </main>

  <div data-site-footer></div>

  <script src="assets/js/core.js" defer></script>
  <script src="assets/js/auth.js" defer></script>
</body>
</html>
"""

HERO_TMPL = """    <section class="page-hero">
      <div class="container">
{crumbs}
        <span class="eyebrow">{eyebrow}</span>
        <h1>{h1}</h1>
        <p class="muted" style="max-width:72ch">{lead}</p>
{facts}
        <div class="answer-box">
          <span class="ab-label">Quick answer</span>
          <p>{answer}</p>
        </div>
      </div>
    </section>"""


OG_DEFAULT = f"{BASE}/assets/img/og-cover.png"
OG_SIZE = ('\n  <meta property="og:image:width" content="1200">'
           '\n  <meta property="og:image:height" content="630">')


def og_image_for(url):
    """The page's own share card (scripts/build_og_images.py) when it has been
    drawn, else the site cover. A card is named after the page's path:
    pa/topic-x.html -> assets/img/og/pa-topic-x.jpg."""
    rel = url[len(BASE):].strip("/")
    name = rel.replace("/", "-") + ".jpg"
    if rel and os.path.exists(os.path.join(ROOT, "assets", "img", "og", name)):
        return f"{BASE}/assets/img/og/{name}"
    return OG_DEFAULT


def render_page(*, title, description, kw, url, ld_blocks, crumbs, eyebrow, h1,
                lead, answer, facts="", body="", faq="", lang="en", alternates=(),
                answer_label=""):
    """`lang` = "pa" renders a Punjabi page that lives under /pa/: <html
    lang="pa">, a pa_IN locale and <base href="/"> so the shared chrome's
    relative links resolve from the site root. `alternates` = [(hreflang,
    url)] for the language pair (both pages carry the same set)."""
    hero = HERO_TMPL.format(
        crumbs=crumb_nav(crumbs), eyebrow=esc(eyebrow), h1=esc(h1),
        lead=esc(lead), facts=facts, answer=esc(answer))
    if answer_label:
        hero = hero.replace('<span class="ab-label">Quick answer</span>',
                            f'<span class="ab-label">{esc(answer_label)}</span>')
    alt = "".join(f'\n  <link rel="alternate" hreflang="{h}" href="{esc(u_)}">'
                  for h, u_ in alternates)
    return HEAD_TMPL.format(
        title=esc(title), description=esc(description), keywords=esc(kw),
        url=url, ld="\n".join(ld_blocks), base=BASE,
        hero=hero, body=body, faq=faq, lang=lang,
        locale="pa_IN" if lang == "pa" else "en_IN",
        base_tag='  <base href="/">\n' if lang == "pa" else "",
        alternates=alt, og_image=og_image_for(url),
        # A page with a twin is pinned to its language: core.js shows the
        # chrome in it and the header switch opens the twin (same position).
        page_lang=f' data-page-lang="{lang}"' if alternates else "",
        og_extra=OG_SIZE if og_image_for(url) != OG_DEFAULT else "")


def register(filename, url, kind, entity, title, description, h1, intro_words,
             schema_types):
    PAGES.append({
        "file": filename, "url": url, "type": kind, "entity": entity,
        "title": title, "description": description, "h1": h1,
        "introWords": intro_words, "schema": sorted(schema_types),
    })


def track(src_file, src_type, dst_file, dst_type, anchor):
    LINKS.append({
        "from": src_file, "fromType": src_type,
        "to": dst_file, "toType": dst_type, "anchor": anchor,
    })


# ================================================================== LOAD =====
index = read_json(os.path.join(DATA, "index.json"))
site = index.get("site", {})
subjects = index.get("subjects", [])
stats = index.get("stats", {})
SITE_Q_SECONDS = int(site.get("questionSeconds") or 30)
SUBJECT_Q_SECONDS = {str(k): int(v) for k, v in
                     (site.get("subjectQuestionSeconds") or {}).items() if v}


def q_seconds(sid):
    """Seconds per question for a subject: its own value, else the site default."""
    return SUBJECT_Q_SECONDS.get(str(sid), SITE_Q_SECONDS)


SITE_DAILY = int(site.get("dailyQuizSize") or 20)
SITE_PASS = int(site.get("passPercent") or 40)

articles = read_json(os.path.join(DATA, "articles.json")).get("articles", [])
exams_cfg = read_json(os.path.join(DATA, "exams.json")).get("exams", [])
clusters_cfg = read_json(os.path.join(DATA, "clusters.json")).get("clusters", [])
copy_cfg = read_json(os.path.join(DATA, "seo_copy.json"))
copy_subjects = copy_cfg.get("subjects", {})
copy_categories = copy_cfg.get("categories", {})
copy_topics = copy_cfg.get("topics", {})

SUBJECTS_BY_ID = {s["id"]: s for s in subjects}
EXAMS_BY_ID = {e["id"]: e for e in exams_cfg}


def subject_file(sid):
    return f"subject-{sid}.html"


def category_file(sid, cid):
    return f"category-{sid}-{cid}.html"


_SLUG_LANG = re.compile(r"\s*-\s*mcq\s*-\s*(?:en|pa)\s*(?=-|$)", re.I)


def set_slug(tid):
    """The URL form of a set id. Ids that are already clean slugs are used as
    they are; an id taken from a spaced file name ("01 - Number System - MCQ -
    EN - Part 1") drops its language marker and becomes "01-number-system-
    part-1". Only the URL changes: the id - and every progress, bookmark and
    score key built from it - stays what it was."""
    tid = str(tid)
    if re.fullmatch(r"[a-z0-9-]+", tid):
        return tid
    return re.sub(r"[^a-z0-9]+", "-", _SLUG_LANG.sub("", tid).lower()).strip("-")


def topic_file(sid, tid):
    return f"topic-{sid}-{set_slug(tid)}.html"


def quiz_file(sid, tid):
    return f"quiz-{sid}-{set_slug(tid)}.html"


def exam_file(eid):
    return f"exam-{eid}.html"


def cluster_file(cid):
    return f"cluster-{cid}.html"


def rel_url(filename):
    return filename[:-5] if filename.endswith(".html") else filename


def u(filename):
    """Canonical URL for a generated (or root) html file."""
    return f"{BASE}/{rel_url(filename)}"


def link_record(src, src_type, dst, dst_type, anchor):
    """Record an emitted internal link (normalised to a root-level filename)."""
    dst = str(dst).split("#")[0].split("?")[0]
    if dst and not dst.endswith(".html"):
        dst += ".html"
    LINKS.append((src, src_type, dst, dst_type, anchor))


# ------------------------------------------------------- entity collection --
def all_topics(subject):
    """[(category_or_None, topic)] for a subject, manifest order preserved.

    A subject's `topics` list holds EVERY topic it owns — a categorized one is
    listed there AND again under its category — so this walks that one list and
    attaches the category each record declares. Walking both lists would visit
    every categorized quiz twice: two landing pages for one quiz, double-counted
    set totals, and the "landing pages share title" failure it produces.
    """
    by_cat = {c.get("id"): c for c in subject.get("categories", [])}
    return [(by_cat.get(t.get("category")), t) for t in subject.get("topics", [])]


def live_topics(subject):
    return [(c, t) for c, t in all_topics(subject) if t.get("available")]


def topic_question_file(topic):
    return os.path.join(ROOT, topic["file"])


def normalize_questions(raw_list):
    """Mirror of core.js normalizeQuestions() - same inputs, same results."""
    out = []
    for item in raw_list or []:
        q = dict(item or {})
        text = q.get("q", q.get("question", ""))
        options = [(o.get("text", o.get("label", "")) if isinstance(o, dict) else o)
                   for o in (q.get("options", q.get("opts", [])) or [])]
        correct = q.get("correct", q.get("answer", q.get("key")))
        if isinstance(correct, str):
            s = correct.strip()
            if len(s) == 1 and s.isalpha():
                idx = ord(s.upper()) - 65
                correct = idx if 0 <= idx < len(options) else None
            else:
                correct = next(
                    (i for i, o in enumerate(options)
                     if str(o).strip().lower() == s.lower()), None)
        data = q.get("data")
        out.append({"q": str(text), "options": list(options or []),
                    "correct": correct, "explanation": q.get("explanation", ""),
                    # DI displays (schema 1.1) - core.js keeps the same two fields.
                    "data": data if isinstance(data, list) and data else None,
                    "set_id": str(q.get("set_id", q.get("setId", "")) or "")})
    return out


def load_topic_questions(topic):
    try:
        data = read_json(topic_question_file(topic))
    except Exception as err:                     # unreadable / invalid JSON
        warn(f'{topic["file"]}: cannot read for Quiz schema ({err})')
        return []
    raw = data if isinstance(data, list) else (
        data.get("questions") or data.get("mcqs") or data.get("quiz") or [])
    return normalize_questions(raw)


def flashcards(questions):
    """Google Education Q&A nodes - same acceptance rules as assets/js/quiz.js."""
    cards = []
    for q in questions:
        text = str(q.get("q") or "").strip()
        opts = q.get("options") or []
        correct = q.get("correct")
        if not text or not isinstance(correct, int) or not (0 <= correct < len(opts)):
            continue                      # never guess an answer
        correct_text = str(opts[correct]).strip()
        expl = str(q.get("explanation") or "").strip()
        if expl and correct_text.lower() in expl.lower():
            answer = expl
        elif expl:
            answer = f"{correct_text}. {expl}"
        else:
            answer = correct_text
        cards.append({
            "@type": "Question",
            "name": text,
            "text": text,
            "eduQuestionType": "Flashcard",
            "acceptedAnswer": {"@type": "Answer", "text": answer},
        })
    return cards


def fmt_duration(total_seconds):
    if total_seconds < 60:
        return f"{int(total_seconds)} sec"
    mins = total_seconds / 60
    if mins == int(mins):
        return f"{int(mins)} min"
    return f"{mins:.1f} min"


def fmt_date(ms):
    if not ms:
        return ""
    try:
        return datetime.fromtimestamp(float(ms) / 1000, tz=timezone.utc).strftime("%d %b %Y")
    except (OverflowError, OSError, ValueError):
        return ""


def guides_for(subject_ids=(), category=None):
    """Study guides ranked by how well they match (same idea as related.js)."""
    best = []
    for a in articles:
        overlap = len(set(a.get("subjects", [])) & set(subject_ids))
        cat_hit = 1 if (category and category in (a.get("categories") or [])) else 0
        score = overlap * 10 + cat_hit
        if score:
            best.append((score, a))
    best.sort(key=lambda x: -x[0])
    return [a for _, a in best]


def exams_for(subject_id=None, category_id=None):
    out = []
    for e in exams_cfg:
        if subject_id and subject_id in (e.get("subjects") or []):
            out.append(e)
        elif category_id and category_id in (e.get("categories") or []):
            out.append(e)
    return out


# ------------------------------------------- exam -> strategy / PYQ / notes --
# An exam page is the hub that ranks for its exam, so it links DOWN to every
# kind of page that serves that exam: the official pattern (strategy guides),
# the papers (Previous Year Questions), the notes (Study) and the quizzes.
# Strategy and PYQ links are named in data/exams.json (`strategy`, `pyq`);
# notes are derived from the exam's subjects + categories through the Study
# hierarchy, so a chapter added under content/study-material links itself.
_content_items = read_json(os.path.join(DATA, "content-manifest.json")).get("items", [])
STRATEGY_BY_SLUG = {}
for _it in _content_items:
    _f = str(_it.get("file", ""))
    # Keyed by the guide's file name in content/strategy/ (the slug data/exams.json
    # names); the page itself lives at exams/<slug>.html (scripts/exam_hubs.py).
    _p = str(_it.get("path", ""))
    if _it.get("collection") == "strategy" and _p.endswith(".md") \
            and not _p.endswith(".pa.md") and _it.get("lang") == "en":
        STRATEGY_BY_SLUG[_p.rsplit("/", 1)[-1][:-3]] = _it
PYQ_BY_ID = {x["id"]: x for x in
             read_json(os.path.join(DATA, "pyq-manifest.json")).get("exams", [])}
_study = read_json(os.path.join(DATA, "study-manifest.json")).get("subjects", [])
STUDY_BY_ID = {x.get("id"): x for x in _study}
_meta = read_json(os.path.join(ROOT, "content", "study-material", "metadata.json"))
GK_FOLDERS_BY_CAT, GK_FOLDERS = {}, []
for _r in ((_meta.get("hierarchies") or {}).get("gk") or {}).get("regions", []):
    for _c in _r.get("categories", []):
        _fs = [f for f in (_c.get("folders") or []) if f in STUDY_BY_ID]
        GK_FOLDERS_BY_CAT[_c.get("id")] = _fs
        GK_FOLDERS_BY_CAT.setdefault(_r.get("id"), []).extend(_fs)
        GK_FOLDERS.extend(_fs)


def exam_strategy(e):
    return [STRATEGY_BY_SLUG[x] for x in (e.get("strategy") or []) if x in STRATEGY_BY_SLUG]


def exam_pyq(e):
    return [PYQ_BY_ID[x] for x in (e.get("pyq") or []) if x in PYQ_BY_ID]


def exam_notes(e, limit=6):
    """[(chapter name, first-part file, languages, pages)] for the exam's
    subjects, the exam's own categories first. One card per chapter."""
    folders = []
    for c in e.get("categories") or []:
        folders += GK_FOLDERS_BY_CAT.get(c, [])
    for sid in e.get("subjects") or []:
        folders += GK_FOLDERS if sid == "gk" else ([sid] if sid in STUDY_BY_ID else [])
    seen, out = set(), []
    for f in folders:
        if f in seen:
            continue
        seen.add(f)
        chapters = {}
        for lang in STUDY_BY_ID[f].get("languages", []):
            for ch in lang.get("chapters", []):
                key = re.sub(r"[^a-z0-9]+", "", str(ch.get("name", "")).lower())
                # the same chapter is filed per language, sometimes with a typo
                # or a plural in one of them ("Punajb Folk Dances") - merge
                # near-identical names so a chapter is one card, not two
                key = next((k for k in chapters
                            if difflib.SequenceMatcher(None, k, key).ratio() >= 0.85), key)
                parts = sorted(ch.get("parts") or [], key=lambda x: x.get("n", 0))
                if not parts:
                    continue
                row = chapters.setdefault(key, {"name": ch.get("name"), "file": "",
                                                "langs": [], "pages": 0, "parts": 0})
                if lang.get("id") == "en" or not row["file"]:
                    row["name"] = ch.get("name") or row["name"]
                    row["file"] = parts[0]["file"]
                    row["pages"] = int(ch.get("pages") or 0)
                    row["parts"] = len(parts)
                row["langs"].append(lang.get("name"))
        for row in chapters.values():
            if os.path.exists(os.path.join(ROOT, row["file"])):
                out.append(row)
    return out[:limit]


def related_subjects(subject, limit=6):
    """Subjects sharing at least one exam, else the manifest order."""
    mine = {e["id"] for e in exams_for(subject_id=subject["id"])}
    scored = []
    for s in subjects:
        if s["id"] == subject["id"]:
            continue
        shared = len(mine & {e["id"] for e in exams_for(subject_id=s["id"])})
        scored.append((shared, -s.get("order", 99), s))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [s for _, _, s in scored[:limit]]


def all_quizzes():
    """[(subject, category|None, topic)] for every live quiz, manifest order."""
    out = []
    for s in subjects:
        for c, t in live_topics(s):
            out.append((s, c, t))
    return out


# =========================================================== SECTION BLOCKS ==
def section_wrap(inner, pad_top=True):
    style = "" if pad_top else ' style="padding-top:0"'
    return (f'    <section class="section"{style}>\n'
            f'      <div class="container">\n{inner}\n      </div>\n    </section>')


def note_box(title, text, links=()):
    out = ['        <div class="card card-pad">', f"          <h3>{esc(title)}</h3>",
           f'          <p class="muted">{esc(text)}</p>']
    if links:
        out.append('          <div class="btn-row mt-2">')
        for label, href in links:
            out.append(f'            <a class="btn btn-sm btn-soft" href="{esc(href)}">{esc(label)}</a>')
        out.append("          </div>")
    out.append("        </div>")
    return "\n".join(out)


def cta_card(eyebrow, title, text, links):
    out = ['        <div class="card card-pad">',
           f'          <span class="eyebrow">{esc(eyebrow)}</span>',
           f"          <h2>{esc(title)}</h2>",
           f'          <p class="muted">{esc(text)}</p>',
           '          <div class="btn-row mt-3">']
    for label, href in links:
        out.append(f'            <a class="btn btn-sm btn-soft" href="{esc(href)}">{esc(label)}</a>')
    out.append("          </div>\n        </div>")
    return "\n".join(out)


def card_section(eyebrow, title, hint, items, empty_note=None, cols=3, button=None):
    """A linked card grid section, or an honest empty-state note."""
    if items:
        inner = section_head(eyebrow, title, hint, button or "") + "\n" + card_grid(items, cols)
    elif empty_note:
        inner = section_head(eyebrow, title, hint, button or "") + "\n" + empty_note
    else:
        return ""
    return section_wrap(inner)


def guide_cards(guides):
    """Guide cards keep the site-wide `.html` href convention (relative paths +
    shared chrome). Only the CANONICAL/og:url is extensionless."""
    return [(a["title"], a["description"], a["url"], "Study guide") for a in guides]


# Study-material folders that are their own quiz subject; every other folder
# (history-of-punjab, polity, economy ...) is General Knowledge.
STUDY_TO_QUIZ_SUBJECT = {"punjabi": "punjabi", "computer": "computer",
                         "reasoning": "reasoning", "english": "english",
                         "quant": "quant", "current-affairs": "current-affairs"}


def study_items_for(sid):
    """Study-material pages for one quiz subject, in folder (chapter) order."""
    try:
        man = read_json(os.path.join(DATA, "content-manifest.json"))
    except Exception:
        return []
    out = [r for r in man.get("items", [])
           if r.get("collection") == "study-material" and r.get("file")
           and STUDY_TO_QUIZ_SUBJECT.get(str(r.get("studySubject", "")), "gk") == sid]
    return sorted(out, key=lambda r: str(r.get("path", "")))


# ============================================================ SUBJECT PAGE ===
def build_subject(s):
    sid, name = s["id"], s["name"]
    filename = subject_file(sid)
    url = u(filename)
    cats = s.get("categories", [])
    topics = all_topics(s)
    live = live_topics(s)
    n_topics, n_live = len(topics), len(live)
    q_total = sum(t.get("count", 0) for _, t in topics)
    ex_list = exams_for(subject_id=sid)
    guides = guides_for([sid])
    authored = copy_subjects.get(sid, {})
    cfg_desc = s.get("description", "").strip()

    title = fit_title(first_fit(f"{name} MCQs Chapter Wise with Answers | Punjab Exams",
                                f"{name} MCQs Chapter Wise for Punjab Exams"),
                      f"{name} MCQs for Punjab Exams")
    if n_topics:
        description = fit_desc(
            f"{name} MCQs for Punjab Police, PSSSB and PPSC practice - "
            f"{n_topics} topic sets ({q_total} questions) with instant answers, "
            f"explanations and accuracy tracking.")
    else:
        description = fit_desc(
            f"{name} MCQs for Punjab Police, PSSSB and PPSC practice - "
            f"daily MCQ tests, instant answers, full explanations and accuracy tracking.")
    kw = keywords(f"{name} MCQs", f"{name} test", f"{name} questions",
                  "Punjab Police MCQ", "Online MCQ test", cfg_desc)
    h1 = f"{name} MCQs for Punjab Exams"
    lead = (f"{cfg_desc.rstrip('.')} - organised into short, untimed sets you can "
            f"finish between two study sessions.")
    answer = authored.get("answer") or (
        f"{name} is one of the subjects every Punjab recruitment tests. Practise it here "
        f"as short untimed MCQ sets with instant answers and a full explanation after every "
        f"question, then track which lane is costing you marks.")

    # ---- intro: authored paragraphs first, generated facts after ------------
    intro = list(authored.get("intro", []))
    lane = (f" across {len(cats)} category lanes - "
            + ", ".join(c["name"] for c in cats) + " -" if cats else "")
    intro.append(
        f"{name} on House of Aspirants publishes as separate, self-contained sets{lane} "
        f"rather than one endless paper. Each set is untimed, every question comes "
        f"with four options and a written explanation, so a wrong answer teaches the next "
        f"attempt instead of only scoring it.")
    intro.append(
        f"Work it in three moves: open the daily MCQ test ({SITE_DAILY} questions) to find the "
        f"lane that is costing you marks, run a topic set when you want depth, and keep a "
        f"full mock test for the weekend. A set is cleared at {SITE_PASS}% accuracy, and "
        f"your subject-wise accuracy is tracked on the progress page.")
    intro.append(
        "A wrong answer lands in your bookmarks together with its explanation, so revision "
        "becomes a second pass over the same set instead of a separate chapter of notes.")
    if ex_list:
        intro.append(
            f"These are the papers {name} shows up in most: "
            + ", ".join(e["name"] for e in ex_list[:5]) + ". "
            + (f"Written guides on the portal cover the same ground: "
               + "; ".join(a["title"] for a in guides[:2]) + "." if guides else ""))
    intro_html = f'        <div class="landing-intro" data-landing="intro">\n{join_paras(intro)}\n        </div>'

    # ---- facts ---------------------------------------------------------------
    if cats:
        facts = facts_grid([("Categories", str(len(cats))), ("Topic sets", str(n_topics)),
                            ("Questions", str(q_total)), ("Live MCQ sets", str(n_live))])
    else:
        facts = facts_grid([("Topic sets", str(n_topics)), ("Questions", str(q_total)),
                            ("Live MCQ sets", str(n_live)), ("Study guides", str(len(guides)))])

    # ---- sections ------------------------------------------------------------
    body = []
    # The MCQ tab's main view: chapters with their parts, first thing below
    # the hero. It replaces the old flat "Inside" grid and the long flat
    # "Related tests" list, which showed the same links without any order.
    browser = chapter_browser(s, "en", filename)
    if browser:
        body.append(browser)
    # Answer-first intro (the 250+ word block the gate measures on .landing-intro)
    body.append(section_wrap(
        section_head("About this subject", f"All about {name}",
                     "What this page holds and how to work through it.")
        + "\n" + intro_html))
    if not browser:
      body.append(section_wrap(
        section_head("Structure", f"Inside {name}",
                     "Every lane below is its own page - open one and practise.")
        + "\n" + (card_grid([
            (c["name"],
             (f"{len(c.get('topics', []))} topic sets, "
              f"{sum(t.get('count', 0) for t in c.get('topics', []))} questions"
              if c.get("topics") else "Category lane - topic sets publish as they are added"),
             category_file(sid, c["id"]), "") for c in cats], 3) if cats else
           card_grid([
               (t["name"], "", topic_file(sid, t["id"]),
                f"{t.get('count', 0)} MCQs" + ("" if t.get("available") else " - being written"))
               for _, t in topics], 3) if topics else
           note_box(f"{name} topic sets are being published",
                    "The first topic MCQ tests for this subject are still being written. "
                    "Meanwhile the daily MCQ test and the mock test keep the subject covered.",
                    [("Daily MCQs", "quiz.html?mode=daily"), ("Mock Tests", "mock.html"),
                     ("Open the subject view", f"subject.html?subject={sid}")]))))

    # Subject -> Chapter: the derived chapters of a flat subject (quant,
    # reasoning), each a page of its own in both languages.
    chapters = [] if browser else flat_chapters(s)
    if chapters:
        ch_items = [(ch["en"], f"{len(ch['topics'])} parts", chapter_file(sid, ch["id"]),
                     f"{sum(int(t.get('count') or 0) for t in ch['topics'])} MCQs")
                    for ch in chapters]
        body.append(card_section("Chapters", f"{name} chapter by chapter",
                                 "Every chapter lists its parts in order.", ch_items))
        for _n, _b, href, _m in ch_items:
            link_record(filename, "subject", href, "chapter", _n)
    paired = bool(subject_pa_sets(s))
    if paired:
        body.insert(0, section_wrap(lang_choice(filename, subject_pa_file(sid)), pad_top=False))

    # Subject -> Study material. A subject with few or no quizzes (Punjabi)
    # can still hold dozens of chapters of notes; without this section the
    # subject page never mentions them.
    notes = study_items_for(sid)
    if notes:
        body.append(card_section(
            "Study material", f"{name} notes, chapter by chapter",
            "Read online or download - every chapter in the language it was written in.",
            [(r["title"], "", r["file"],
              f"{r.get('readingMinutes') or 1} min read") for r in notes[:24]],
            button='          <a class="btn btn-soft" href="study-material.html">All study material</a>'))
        for r in notes[:24]:
            link_record(filename, "subject", r["file"], "study", r["title"])

    # Subject -> Quiz
    own_quizzes = [(t["name"], "", quiz_file(sid, t["id"]), f"{t.get('count', 0)} MCQs")
                   for _, t in live]
    other_quizzes = [(t["name"], f"From {sub['name']}", quiz_file(sub["id"], t["id"]),
                      f"{t.get('count', 0)} MCQs")
                     for sub, _c, t in all_quizzes() if sub["id"] != sid][:3]
    quiz_items = other_quizzes if (browser and own_quizzes) else (own_quizzes or other_quizzes)
    quiz_section = card_section(
        "Practice", f"Related tests",
        ("Sets from other subjects to mix into the same study session." if browser and own_quizzes
         else "Every published test in this subject, ready to start." if own_quizzes
         else "No topic MCQ test in this subject yet - these are the sets live on the portal right now."),
        quiz_items,
        empty_note=note_box("Try the daily MCQ test instead",
                            f"{SITE_DAILY} fresh questions every day, mixed from every subject.",
                            [("Daily MCQs", "quiz.html?mode=daily"), ("Mock Tests", "mock.html")]))
    if quiz_section:
        body.append(quiz_section)
    for _t, _b, href, _m in quiz_items:
        link_record(filename, "subject", href, "quiz", _t)

    # Subject -> Exam
    exam_section = card_section(
        "Exam relevance", f"Exams that lean on {name}",
        "Preparation papers where this subject carries real weight.",
        [(e["name"], e["summary"], exam_file(e["id"]), "") for e in ex_list],
        empty_note=note_box("How is this subject tested?",
                            "Every Punjab recruitment paper draws on general awareness. "
                            "Check the exam hub for the full list of papers this portal covers.",
                            [("All Punjab exams", "punjab-exams.html")]))
    if exam_section:
        body.append(exam_section)
    for e in ex_list:
        link_record(filename, "subject", exam_file(e["id"]), "exam", e["name"])

    # Subject -> Cluster. Without this the cluster pages would only ever link
    # to each other, leaving the whole lane subgraph unreachable from the hub.
    subj_clusters = [x for x in clusters_cfg if x.get("subject") == sid]
    if subj_clusters:
        body.append(card_section(
            "Study lanes", f"What {name} covers",
            "Each lane is its own page: the syllabus areas it covers and what to run first.",
            [(x["name"],
              "Covers " + ", ".join((x.get("topics") or ["the core syllabus"])[:3]),
              cluster_file(x["id"]), x.get("difficulty") or "")
             for x in subj_clusters[:12]]))
        for x in subj_clusters:
            link_record(filename, "subject", cluster_file(x["id"]), "cluster", x["name"])

    # Subject -> Subject
    body.append(card_section(
        "Keep going", "Related subjects",
        "Subjects that share exams, study guides or a lane of the same paper.",
        [(r["name"], r["description"], subject_file(r["id"]), "") for r in related_subjects(s)],
        cols=3))
    for r in related_subjects(s):
        link_record(filename, "subject", subject_file(r["id"]), "subject", r["name"])

    # Study guides
    if guides:
        body.append(card_section(
            "Read next", "Study guides for this subject",
            "Long-form study guides that pair with the tests above.",
            guide_cards(guides), cols=3))

    body.append(section_wrap(cta_card(
        "Start practising", f"Practise {name} now",
        f"Open the live subject view for the full topic grid, or jump straight into "
        f"today's mixed set.",
        [(f"Open {name} view", f"subject.html?subject={sid}"),
         ("Daily MCQs", "quiz.html?mode=daily"), ("Mock Tests", "mock.html"),
         ("Track progress", "progress.html")]), pad_top=False))

    # ---- FAQ -----------------------------------------------------------------
    if n_topics:
        q1a = (f"{n_topics} topic sets are published for {name} right now, carrying "
               f"{q_total} questions in total. Every set shows its own count and estimated "
               f"time before you start, and new sets are added as they are verified.")
    else:
        q1a = (f"Topic sets for {name} are still being written. Until the first one lands, "
               f"the daily MCQ test and the full mock test keep the subject covered - both pull "
               f"from every subject on the portal.")
    if ex_list:
        names = ", ".join(e["name"] for e in ex_list[:4])
        q2a = (f"{name} is the subject these papers lean on: {names}"
               + (f" and {len(ex_list) - 4} more" if len(ex_list) > 4 else "")
               + ". Each exam page on this portal lists the subjects to study and the sets to run.")
    else:
        q2a = ("Every Punjab recruitment paper draws on general awareness, so this subject "
               "sits under all of them. The exam hub lists every paper this portal covers.")
    q3a = (f"Topic sets are untimed, so work at your own pace - a {q_total}-question set "
           f"takes about {fmt_duration(q_total * q_seconds(s['id']))}. Sets are cleared at "
           f"{SITE_PASS}% accuracy, and you can retake them as often as you like.") \
        if n_topics else (f"Question sets are untimed. Once a "
                           f"set publishes for {name} its length and estimated time appear "
                           f"here before you start.")
    q4a = ("No. You can open any test and answer questions immediately. A Google sign-in is "
           "optional and is only needed to save scores, bookmarks, streaks and progress "
           "across devices.")
    faqs = [
        (f"How many {name} questions are in this library?", q1a),
        (f"Which exams test {name}?", q2a),
        (f"How long does a {name} test take?", q3a),
        ("Do I need an account to practise?", q4a),
    ]

    crumbs = [("Home", "index.html", f"{BASE}/"),
              ("Subjects", "subject.html", f"{BASE}/subject"),
              (name, None, None)]
    ld = [
        ld_script({"@context": "https://schema.org", "@graph": [
            webpage_ld(url, h1, description, f"{url}#breadcrumb",
                       has_part=[{"@id": f"{url}#faq"}]),
            crumb_ld(url, [(l, i) for l, _, i in crumbs]),
            faq_ld(url, faqs),
        ]})
    ]

    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="Subject", h1=h1, lead=lead,
        answer=answer, facts=facts,
        body="\n".join(b for b in body if b),
        faq=faq_section("Questions", f"{name} - common questions",
                        "Answered the way the portal actually behaves.", faqs),
        alternates=pa_alternates(filename, subject_pa_file(sid)) if paired else ())

    write_page(filename, html)
    register(filename, url, "subject", sid, title, description, h1, words(intro_html),
             {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"subject  {filename}  intro={words(intro_html)}w  faq={len(faqs)}")
    return filename


# =========================================================== CATEGORY PAGE ===
def chapter_topic_grid(sid, topics):
    """A category's topic cards. A folder that holds one chapter (Computer,
    Quant, a Current Affairs month) keeps its single grid; a folder holding
    several chapters (Modern History, Polity) lists each chapter's parts
    under that chapter's name, in syllabus order."""
    def item(t):
        return (t["name"], "", topic_file(sid, t["id"]),
                f"{t.get('count', 0)} MCQs" + ("" if t.get("available") else " - being written"))
    groups = topic_groups(topics, sid=sid)
    if len(groups) <= 1:
        return card_grid([item(t) for t in topics], 3)
    out, shown = [], set()
    for i, g in enumerate(groups, 1):
        ts = [t for _n, t in g["parts"]]
        shown.update(t["id"] for t in ts)
        out.append('        <div class="chx-chapter">\n'
                   f'          <h3 class="chx-chapter-head"><span class="chx-num">Chapter {i:02d}</span>'
                   f'{esc(g["title"])}</h3>\n' + card_grid([item(t) for t in ts], 3)
                   + "\n        </div>")
    rest = [t for t in topics if t["id"] not in shown]
    if rest:
        out.append(card_grid([item(t) for t in rest], 3))
    return "\n".join(out)


def build_category(s, c):
    sid, cid, name = s["id"], c["id"], c["name"]
    filename = category_file(sid, cid)
    url = u(filename)
    topics = c.get("topics", [])
    live = [t for t in topics if t.get("available")]
    q_total = sum(t.get("count", 0) for t in topics)
    ex_list = exams_for(category_id=cid)
    guides = guides_for([sid], category=cid)
    authored = copy_categories.get(cid, {})

    # A month folder (Current Affairs "August 2026") is not a chapter: it
    # leads with the subject so the title still says what the MCQs are about.
    monthly = bool(re.fullmatch(r"[A-Z][a-z]+ \d{4}", name))
    title = fit_title(first_fit(f"{s['name']} {name} MCQs for Punjab Exams") if monthly
                      else first_fit(f"{name} MCQs Chapter Wise for Punjab Exams",
                                     f"{name} MCQs Chapter Wise"),
                      f"{name} MCQs for Punjab Exams")
    description = fit_desc(
        f"{name} MCQs inside {s['name']} - {len(topics)} topic sets ({q_total} questions) "
        f"with instant answers, explanations and exam-relevant practice.") if topics else \
        fit_desc(f"{name} MCQs inside {s['name']} - topic sets publish as they are "
                 f"verified, with instant answers, explanations and exam-relevant practice.")
    kw = keywords(f"{name} MCQs", f"{name} questions", f"{s['name']} test",
                  "Punjab Police MCQ", "Online MCQ test")
    h1 = f"{name} MCQs for Punjab Exams"
    lead = (f"A focused lane inside {s['name']} - one folder, one set of facts, "
            f"and a short test to prove you know them.")
    answer = authored.get("answer") or (
        f"{name} is a lane inside {s['name']}. Practise it here as short untimed MCQ sets with "
        f"four options, an instant result and a full explanation after every question.")

    intro = list(authored.get("intro", []))
    intro.append(
        f"This lane sits inside {s['name']} ({len(s.get('categories', []))} lanes in total), "
        f"so it stays narrow on purpose: {len(topics)} topic sets and {q_total} questions "
        f"currently publish under {name}. Every set is untimed; each question "
        f"carries four options and explains why the right answer is right.")
    intro.append(
        f"Run a set once to find the gaps, then retake it a few days later. The "
        f"questions you miss twice are your revision list - keep them to one line each and "
        f"revise the file the night before the paper.")
    if not authored.get("intro"):
        # Authored copy is an enrichment, never a requirement: a lane that
        # appears the day somebody drops a question folder in has no writer
        # behind it, and a page with no copy fails the SEO gate. So the
        # generated intro carries its own weight - how to work the set and what
        # happens as the lane grows - and only a human who wants to say more
        # has to say anything at all.
        intro.append(
            f"Work each set twice. The first pass is open-book: read the material with the "
            f"explanations beside you, so the reasoning lands before the fact does. The "
            f"second is closed - answer cold, then read only the questions you missed. "
            f"Anything you miss twice goes into one column, one line each, the fact and "
            f"not the sentence.")
        intro.append(
            f"A lane this size also grows without being rewritten. When the next topic set "
            f"publishes it arrives here with its own page, its own questions and its own "
            f"explanation, so what you are reading stays true to what is inside the folder "
            f"without anybody coming back to edit this page by hand.")
    if ex_list:
        intro.append(
            f"Papers that ask for it: {', '.join(e['name'] for e in ex_list[:4])}.")
    intro_html = f'        <div class="landing-intro" data-landing="intro">\n{join_paras(intro)}\n        </div>'

    facts = facts_grid([("Topic sets", str(len(topics))), ("Questions", str(q_total)),
                        ("Parent subject", s["name"]),
                        ("Exams asking", str(len(ex_list)))])

    body = []
    # Answer-first intro (measured on .landing-intro by the gate)
    body.append(section_wrap(
        section_head("About this category", f"All about {name}",
                     f"Where this lane sits inside {s['name']}.")
        + "\n" + intro_html))
    ch_cards = cat_chapter_cards(s, c, "en", filename)
    if ch_cards:
        # First thing below the hero: one icon card per chapter.
        body.insert(0, section_wrap(
            section_head("Chapters", f"{name} chapter by chapter",
                         "Open a chapter for its notes parts and its MCQ parts."
                         ) + "\n" + ch_cards, pad_top=False))
    body.append(section_wrap(
        section_head("Structure", f"Topics in {name}",
                     "Each topic opens its own landing page, then the test itself.")
        + "\n" + (card_grid([(t["name"], "", topic_file(sid, t["id"]),
                               f"{t.get('count', 0)} MCQs"
                               + ("" if t.get("available") else " - being written"))
                              for t in topics], 3)
                   if ch_cards and topics else
                   chapter_topic_grid(sid, topics) if topics else
                   note_box(f"{name} topic sets are being published",
                            "No topic file lives in this folder yet. Add one and the build "
                            "detects it automatically - nothing else to touch.",
                            [("Back to " + s["name"], subject_file(sid)),
                             ("Daily MCQs", "quiz.html?mode=daily")]))))
    for t in topics:
        link_record(filename, "category", topic_file(sid, t["id"]), "topic", t["name"])

    own_quizzes = [(t["name"], "", quiz_file(sid, t["id"]), f"{t.get('count',0)} MCQs")
                   for t in live]
    other = [(t["name"], f"From {sub['name']}", quiz_file(sub["id"], t["id"]),
              f"{t.get('count',0)} MCQs") for sub, _c, t in all_quizzes()][:3]
    qs = own_quizzes or other
    body.append(card_section("Practice", f"Related tests - {name}",
                             "Start with the sets inside this lane, then the rest of the portal.",
                             qs,
                             empty_note=note_box("Nothing live in this lane yet",
                                                 "The daily MCQ test still mixes in this subject.",
                                                 [("Daily MCQs", "quiz.html?mode=daily"),
                                                  ("Open " + s["name"], subject_file(sid))])))
    for _t, _b, href, _m in qs:
        link_record(filename, "category", href, "quiz", _t)

    if ex_list:
        body.append(card_section(
            "Exam relevance", f"Exams that ask {name}",
            "Where this lane actually shows up on paper.",
            [(e["name"], e["summary"], exam_file(e["id"]), "") for e in ex_list]))
        for e in ex_list:
            link_record(filename, "category", exam_file(e["id"]), "exam", e["name"])

    # Category -> Cluster (guarantees every lane has an inbound link even when
    # the parent subject page caps how many lanes it shows)
    lane_clusters = [x for x in clusters_cfg
                     if x.get("subject") == sid and x.get("category") == cid]
    if lane_clusters:
        body.append(card_section(
            "Study lanes", f"Study lanes inside {name}",
            "The syllabus areas this lane splits into - each one is its own page.",
            [(x["name"],
              "Covers " + ", ".join((x.get("topics") or ["the core syllabus"])[:3]),
              cluster_file(x["id"]), x.get("difficulty") or "")
             for x in lane_clusters]))
        for x in lane_clusters:
            link_record(filename, "category", cluster_file(x["id"]), "cluster", x["name"])

    body.append(card_section(
        "Keep going", "Related subjects",
        "Other lanes of the same papers.",
        [(r["name"], r["description"], subject_file(r["id"]), "") for r in related_subjects(s)]))
    for r in related_subjects(s):
        link_record(filename, "category", subject_file(r["id"]), "subject", r["name"])

    if guides:
        body.append(card_section("Read next", "Study guides",
                                 "Guides that rank this lane highest.", guide_cards(guides)))

    body.append(section_wrap(cta_card(
        "Start practising", f"Practise {name} now",
        "Open the live subject view with this lane pre-selected, or take today's mixed set.",
        [(f"Open {s['name']} view", f"subject.html?subject={sid}&category={cid}"),
         ("Parent subject", subject_file(sid)), ("Daily MCQs", "quiz.html?mode=daily")]
        + ([("ਪੰਜਾਬੀ ਵਿੱਚ (Punjabi)", category_pa_file(sid, cid))]
           if category_pa_topics(c) else [])),
        pad_top=False))
    if category_pa_topics(c):
        link_record(filename, "category", category_pa_file(sid, cid), "category-pa",
                    f"{name} MCQ in Punjabi")

    if topics:
        q1a = (f"{len(topics)} topic sets publish under {name}, carrying {q_total} questions "
               f"in total. Each set lists its count and estimated time before you start.")
    else:
        q1a = (f"No topic set has been added to the {name} folder yet. The build scans that "
               f"folder on every deploy, so the first file dropped in appears here "
               f"automatically.")
    q2a = (f"{', '.join(e['name'] for e in ex_list[:4])} draw on {name}. Each exam page on "
           f"this portal links straight back to the lanes it needs." if ex_list else
           f"Every Punjab recruitment paper touches this lane, so it is worth a weekly set "
           f"regardless of which exam you are sitting.")
    q3a = (f"{name} is one of {len(s.get('categories', []))} lanes inside {s['name']}. Open "
           f"the subject page to see every lane, its exam links and the guides that cover it.")
    faqs = [
        (f"What is covered in {name}?", q1a),
        (f"Which exams ask {name} questions?", q2a),
        (f"Where do I find the rest of {s['name']}?", q3a),
    ]

    crumbs = [("Home", "index.html", f"{BASE}/"),
              ("Subjects", "subject.html", f"{BASE}/subject"),
              (s["name"], subject_file(sid), u(subject_file(sid))),
              (name, None, None)]
    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        webpage_ld(url, h1, description, f"{url}#breadcrumb",
                   has_part=[{"@id": f"{url}#faq"}]),
        crumb_ld(url, [(l, i) for l, _, i in crumbs]),
        faq_ld(url, faqs),
    ]})]

    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="Category", h1=h1, lead=lead,
        answer=answer, facts=facts, body="\n".join(b for b in body if b),
        faq=faq_section("Questions", f"{name} - common questions", "", faqs),
        alternates=category_alternates(sid, cid) if category_pa_topics(c) else ())

    write_page(filename, html)
    register(filename, url, "category", f"{sid}/{cid}", title, description, h1,
             words(intro_html), {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"category {filename}  intro={words(intro_html)}w  faq={len(faqs)}")
    return filename


# ============================================================= TOPIC PAGE ====
def difficulty_label(questions):
    """Per-question tags when the file has them, otherwise an honest 'Mixed'."""
    levels = [str(q.get("difficulty") or "").strip() for q in questions]
    levels = [l for l in levels if l]
    if not levels:
        return "Mixed"
    uniq = sorted({l.lower() for l in levels})
    if len(uniq) == 1:
        return levels[0].capitalize()
    return "Mixed"


def build_topic(s, c, t):
    sid, tid = s["id"], t["id"]
    filename = topic_file(sid, tid)
    url = u(filename)
    name = t["name"]
    count = int(t.get("count") or 0)
    available = bool(t.get("available"))
    qs = load_topic_questions(t) if available else []
    cards_nodes = flashcards(qs)
    est = fmt_duration(count * q_seconds(s['id']))
    updated = fmt_date(t.get("updatedAt"))
    diff = difficulty_label(qs)
    cat_name = c["name"] if c else ""
    key = f"{sid}/{tid}"
    authored = copy_topics.get(key, {})

    ex_list = exams_for(category_id=c["id"]) if c else []
    if not ex_list:
        ex_list = exams_for(subject_id=sid)

    # The topic page is the question bank (every MCQ with its answer on the
    # page); the quiz page owns "MCQs with Answers - Online Test". Distinct
    # wording keeps the two titles from competing for the same search.
    title = fit_title(first_fit(f"{name} MCQ Questions and Answers",
                                f"{name} Questions and Answers"),
                      f"{name} Q&A", trim_suffix=" Q&A")
    description = fit_desc(
        f"{name} ({s['name']}) - why it is asked, what to expect, and "
        f"{count} MCQs with instant answers and full explanations.")
    kw = keywords(name, f"{name} MCQs", f"{s['name']} test",
                  f"{cat_name} MCQs" if cat_name else "", "Punjab exam MCQs")
    h1 = f"{name} - MCQ Questions and Answers"
    lead = (f"Part of {s['name']}" + (f" > {cat_name}" if cat_name else "")
            + f" - {count} questions, about {est}, with an explanation after every answer.")
    answer = authored.get("answer") or (
        f"{name} is a topic inside {s['name']}"
        + (f" ({cat_name})" if cat_name else "")
        + f". It runs {count} untimed MCQs - roughly {est} - and the review "
          f"explains every answer once you submit.")

    intro = list(authored.get("intro", []))
    if not intro:
        intro.append(
            f"{name} sits inside {s['name']}"
            + (f", under the {cat_name} lane" if cat_name else "")
            + f", and the portal keeps it as one self-contained set: {count} questions, four "
              f"options each, no clock and a written explanation "
              f"behind every answer.")
        intro.append(
            "Attempt it once to find the gaps, read why each distractor is wrong, "
            "then retake the same set a few days later. The questions you miss twice are "
            "the ones worth writing down.")
    intro_html = f'        <div class="landing-intro" data-landing="intro">\n{join_paras(intro)}\n        </div>'

    facts = facts_grid([("Question count", str(count)), ("Estimated time", f"about {est}"),
                        ("Difficulty", diff),
                        ("Last updated", updated or "on next build")])

    topic_rel = [(c2, t2) for c2, t2 in all_topics(s) if t2["id"] != tid]
    other_quizzes = [(t2["name"], f"From {sub['name']}", quiz_file(sub["id"], t2["id"]),
                      f"{t2.get('count',0)} MCQs")
                     for sub, _c, t2 in all_quizzes() if not (sub["id"] == sid and t2["id"] == tid)]

    body = []
    body.append(section_wrap(
        section_head("Topic introduction", f"What {name} covers",
                     "The shape of the set before you start it.")
        + "\n" + intro_html))
    body.append(curator_box())
    if qs:
        body.append(section_wrap(
            section_head("Question bank", f"{name}: all {len(qs)} questions",
                         "Read the question, pick an option, then open the answer.")
            + "\n" + question_bank_html(qs, "en")))

    body.append(section_wrap(section_head(
        "Why it matters", f"Why {name} is worth the hours",
        "Where the marks actually come from.")
        + "\n" + join_paras([authored.get("why") or (
            f"{name} is factual rather than analytical: you either recall it in seconds or "
            f"you lose the mark to somebody who did. That makes it one of the cheapest "
            f"sections to convert - a handful of short sittings usually settles the whole "
            f"cluster.")])))

    if ex_list:
        body.append(card_section(
            "Exam relevance", f"Exams where {name} matters",
            "Derived from the subject and lane this topic belongs to.",
            [(e["name"], e["summary"], exam_file(e["id"]), "") for e in ex_list]))
        for e in ex_list:
            link_record(filename, "topic", exam_file(e["id"]), "exam", e["name"])

    body.append(section_wrap(section_head(
        "Expected questions", f"Expected questions from {name}",
        "What an examiner usually reaches for in this cluster.")
        + "\n" + join_paras([authored.get("expected") or (
            f"Expect one-line recall questions - definitions, stand-for expansions, "
            f"identifiers and the ordering of things. Practise the wording as well as the "
            f"concept: these papers test terminology, and the set above uses the same "
            f"four-option shape they do.")])
        + "\n" + cta_card("Daily habit", "Keep the Expected MCQs habit running",
                          f"{SITE_DAILY} fresh mixed questions a day, plus the current-affairs "
                          f"sets examiners keep reusing.",
                          [("Daily MCQs", "quiz.html?mode=daily"),
                           ("Expected MCQs", "expected-mcqs.html")]),
        pad_top=False))

    body.append(section_wrap(section_head(
        "Previous year questions", "Previous Year Questions",
        "How this topic behaves in real papers.")
        + "\n" + join_paras([authored.get("pyq") or (
            "Past papers reuse clusters like this almost verbatim across years and posts. "
            "Run the same set until every distractor is familiar - previous-year style "
            "questions stop being recall and start being easy marks.")])
        + "\n" + note_box("Where the previous-year sets live",
                          "Real past papers are collected on the Previous Year Questions "
                          "page; the daily mixed MCQ test keeps the same topics in rotation.",
                          [("Previous Year Questions", "previous-year-questions.html"),
                           ("Daily MCQs", "quiz.html?mode=daily")]),
        pad_top=False))

    if topic_rel:
        rel_items = [(t2["name"], "", topic_file(sid, t2["id"]),
                      f"{t2.get('count',0)} MCQs") for _c2, t2 in topic_rel]
        rel_items += other_quizzes[:2]
    else:
        rel_items = other_quizzes[:3]
    body.append(card_section(
        "Keep going", "Related topics",
        "Neighbouring sets in this subject, then the rest of the portal.",
        rel_items,
        empty_note=note_box("More topics are on the way",
                            "This is the first topic set published on the portal. The daily "
                            "test keeps the rest of the syllabus covered meanwhile.",
                            [("Daily MCQs", "quiz.html?mode=daily"),
                             ("Open " + s["name"], subject_file(sid))])))
    for _n, _b, href, _m in rel_items:
        link_record(filename, "topic", href, "topic", _n)

    body.append(section_wrap(cta_card(
        "Start practising", f"Take the {name} test",
        f"{count} questions, about {est}, instant scoring and a full review at the end.",
        [(f"Start {name} test", quiz_file(sid, tid)),
         (f"{s['name']} page", subject_file(sid)),
         ("Daily MCQs", "quiz.html?mode=daily"),
         ("Mock Tests", "mock.html")]), pad_top=False))
    link_record(filename, "topic", quiz_file(sid, tid), "quiz", f"Start {name} test")
    link_record(filename, "topic", subject_file(sid), "subject", s["name"])

    if count:
        q1a = (f"{name} runs {count} untimed questions - about {est} at a steady pace. "
               f"The set clears at {SITE_PASS}% and you can retake it as often as you like.")
    else:
        q1a = (f"The first file for this topic has not been added yet. The build scans the "
               f"questions folder on every deploy, so the set appears here - and in the test "
               f"below - as soon as it is published.")
    q2a = (f"The set answers that: each question carries four options and a full explanation, "
           f"so you learn the wording an examiner uses, not just the fact behind it.")
    q3a = (f"Open the test page above, or start from the {s['name']} subject page if you want "
           f"to drill neighbouring lanes in the same sitting.")
    q4a = (f"Scores, bookmarks and streaks need the optional Google sign-in. Opening the set "
           f"and answering questions does not.")
    faqs = [
        (f"How long is the {name} test?", q1a),
        (f"What kind of questions does {name} ask?", q2a),
        (f"Where else can I practise {s['name']}?", q3a),
        ("Do my scores save?", q4a),
    ]

    crumbs = [("Home", "index.html", f"{BASE}/"),
              ("Subjects", "subject.html", f"{BASE}/subject"),
              (s["name"], subject_file(sid), u(subject_file(sid)))]
    if c:
        crumbs.append((cat_name, category_file(sid, c["id"]), u(category_file(sid, c["id"]))))
    crumbs.append((name, None, None))

    graph = [
        webpage_ld(url, h1, description, f"{url}#breadcrumb",
                   has_part=([{"@id": f"{url}#quiz"}] if cards_nodes else [])
                   + [{"@id": f"{url}#faq"}]),
        crumb_ld(url, [(l, i) for l, _, i in crumbs]),
    ]
    if cards_nodes:
        # Education Q&A: every question below is printed on this page (the
        # question bank), so the flashcards mirror visible content exactly.
        quiz_node = {
            "@type": "Quiz",
            "@id": f"{url}#quiz",
            "name": f"{name} MCQs",
            "url": url,
            "description": description,
            "about": {"@type": "Thing", "name": cat_name or s["name"]},
            "inLanguage": "en-IN",
            "isAccessibleForFree": True,
            "provider": {"@id": f"{BASE}/#organization"},
            "hasPart": cards_nodes,
        }
        if ex_list:
            quiz_node["educationalAlignment"] = [
                {"@type": "AlignmentObject", "alignmentType": "educationalSubject",
                 "targetName": e["name"]} for e in ex_list[:6]]
        graph.append(quiz_node)
    graph.append(faq_ld(url, faqs))
    ld = [ld_script({"@context": "https://schema.org", "@graph": graph})]

    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="Topic", h1=h1, lead=lead,
        answer=answer, facts=facts, body="\n".join(b for b in body if b),
        faq=faq_section("Questions", f"{name} - common questions",
                        "Answered against the set as it is published today.", faqs),
        alternates=topic_alternates(sid, tid) if (available and topic_pa_variant(t)) else ())

    write_page(filename, html)
    register(filename, url, "topic", key, title, description, h1, words(intro_html),
             {"WebPage", "BreadcrumbList", "FAQPage"} | ({"Quiz"} if cards_nodes else set()))
    info(f"topic    {filename}  {count}q  intro={words(intro_html)}w  faq={len(faqs)}")
    return filename



# ---------------------------------------------------------- question bank --
# The questions themselves, as crawlable HTML. Students search for the exact
# wording of a question; a page that only carries template prose (and the
# questions inside JavaScript) can never match that search. Each answer sits
# in a <details> so the page still works as practice: read, guess, open.
QB_LABELS = {
    "en": {"show": "Show answer", "answer": "Answer", "why": "Explanation"},
    "pa": {"show": "ਉੱਤਰ ਵੇਖੋ", "answer": "ਸਹੀ ਉੱਤਰ", "why": "ਵਿਆਖਿਆ"},
}


def _di_num(v):
    """A DI value as printed: whole numbers without .0, null as '?'."""
    if v is None:
        return "?"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        return f"{int(v):,}" if float(v).is_integer() else f"{v:,.2f}".rstrip("0").rstrip(".")
    return str(v)


def di_static_html(data):
    """Crawlable, no-JS copy of a DI question's data (schema 1.1): every
    display becomes a plain table. On the live quiz, assets/js/di-chart.js
    draws the same data as a chart."""
    blocks = []
    for d in data or []:
        if not isinstance(d, dict):
            continue
        kind = d.get("type")
        title = str(d.get("title") or "").strip()
        unit = str(d.get("unit") or "").strip()
        head, rows = [], []
        if kind == "table":
            head = [str(h) for h in d.get("headers") or []]
            rows = [[str(r[0]) if r else ""] + [_di_num(c) for c in (r[1:] if r else [])]
                    for r in (d.get("rows") or []) if isinstance(r, list)]
        elif kind in ("bar", "line"):
            labels = [str(x) for x in d.get("labels") or []]
            head = [""] + labels
            for se in d.get("series") or []:
                vals = list((se or {}).get("values") or [])
                vals += [None] * (len(labels) - len(vals))
                rows.append([str((se or {}).get("name") or unit or title)]
                            + [_di_num(v) for v in vals[:len(labels)]])
        elif kind == "pie":
            suffix = "°" if d.get("value_type") == "degree" else "%"
            head = ["", "°" if suffix == "°" else "%"]
            rows = [[str((sl or {}).get("label") or ""),
                     _di_num((sl or {}).get("value")) + ("" if (sl or {}).get("value") is None else suffix)]
                    for sl in d.get("slices") or []]
            if isinstance(d.get("total"), (int, float)):
                rows.append(["Total", (unit + " " if unit else "") + _di_num(d.get("total"))])
        else:
            continue
        cap = esc(title) + (f" ({esc(unit)})" if unit and kind != "pie" else "")
        thead = "".join(f"<th>{esc(h)}</th>" for h in head)
        tbody = "".join(
            "<tr>" + "".join((f"<th>{esc(c)}</th>" if i == 0 else f'<td class="num">{esc(c)}</td>')
                             for i, c in enumerate(r)) + "</tr>" for r in rows)
        blocks.append(
            f'            <figure class="di-block qb-data"><figcaption class="di-title">{cap}</figcaption>'
            f'<div class="di-scroll"><table class="di-table"><thead><tr>{thead}</tr></thead>'
            f"<tbody>{tbody}</tbody></table></div></figure>")
    return blocks


def question_bank_html(qs, lang="en"):
    lab = QB_LABELS[lang]
    out = ['        <ol class="qb-list" data-landing="question-bank">']
    last_set = None
    for q in qs:
        text = str(q.get("q") or "").strip()
        opts = [str(o).strip() for o in (q.get("options") or [])]
        if not text or not opts:
            continue
        correct = q.get("correct")
        out.append('          <li class="qb-item card card-pad">')
        # A DI set's data is printed once, above the first question that uses it.
        set_id = q.get("set_id") or None
        if q.get("data") and (set_id is None or set_id != last_set):
            out.extend(di_static_html(q.get("data")))
        last_set = set_id
        out.append(f'            <p class="qb-q">{question_html(text)}</p>')
        out.append('            <ol class="qb-opts" type="A">')
        for o in opts:
            out.append(f"              <li>{esc(o)}</li>")
        out.append("            </ol>")
        if isinstance(correct, int) and 0 <= correct < len(opts):
            expl = str(q.get("explanation") or "").strip()
            out.append(f'            <details class="qb-ans"><summary>{lab["show"]}</summary>')
            out.append(f'              <p><strong>{lab["answer"]}:</strong> '
                       f'({chr(65 + correct)}) {esc(opts[correct])}</p>')
            if expl:
                out.append(f'              <p><strong>{lab["why"]}:</strong> {esc(expl)}</p>')
            out.append("            </details>")
        out.append("          </li>")
    out.append("        </ol>")
    return "\n".join(out)


def topic_pa_variant(t):
    """Path of the topic's Punjabi question file, or ''."""
    v = (t.get("variants") or {}).get("pa") or ""
    return v if v and os.path.exists(os.path.join(ROOT, v)) else ""


def topic_pa_file(sid, tid):
    return f"pa/topic-{sid}-{set_slug(tid)}.html"


def load_variant_questions(path):
    try:
        data = read_json(os.path.join(ROOT, path))
    except Exception as err:
        warn(f"{path}: cannot read ({err})")
        return []
    raw = data if isinstance(data, list) else (
        data.get("questions") or data.get("mcqs") or data.get("quiz") or [])
    return normalize_questions(raw)


_QM = read_json(os.path.join(DATA, "quiz-manifest.json")).get("topics", [])
PA_TITLE = {(x.get("subject"), x.get("id")): (x.get("titles") or {}).get("pa", "")
            for x in _QM}
SUBJECT_PA = {"gk": "ਜਨਰਲ ਨਾਲੇਜ", "reasoning": "ਰੀਜ਼ਨਿੰਗ", "computer": "ਕੰਪਿਊਟਰ",
              "current-affairs": "ਕਰੰਟ ਅਫੇਅਰਜ਼", "quant": "ਗਣਿਤ", "english": "ਅੰਗਰੇਜ਼ੀ",
              "punjabi": "ਪੰਜਾਬੀ"}


def topic_alternates(sid, tid):
    en_url, pa_url = u(topic_file(sid, tid)), u(topic_pa_file(sid, tid))
    return [("en", en_url), ("pa", pa_url), ("x-default", en_url)]

def build_topic_pa(s, c, t):
    """pa/topic-<subject>-<topic>.html - the Punjabi twin of a topic page:
    the same set's Punjabi questions as crawlable HTML, Punjabi head and
    copy, hreflang to the English page and back."""
    sid, tid = s["id"], t["id"]
    filename = topic_pa_file(sid, tid)
    url = u(filename)
    qs = load_variant_questions(topic_pa_variant(t))
    count = len(qs)
    en_name = t["name"]
    name = pa_set_name(sid, t)
    subj_pa = SUBJECT_PA.get(sid, s["name"])
    est = fmt_duration(count * q_seconds(sid))
    mins = est.replace(" min", " ਮਿੰਟ").replace(" sec", " ਸਕਿੰਟ")

    title = fit_title(f"{name} | MCQ ਪੰਜਾਬੀ ਵਿੱਚ",
                      f"{name} MCQ")
    _d1 = f"{name}: {count} MCQ ਸਵਾਲ ਪੰਜਾਬੀ ਵਿੱਚ, ਹਰ ਸਵਾਲ ਦਾ ਸਹੀ ਉੱਤਰ ਅਤੇ ਵਿਆਖਿਆ। "
    _tails = ["Punjab Police, PSSSB ਅਤੇ ਹੋਰ ਪੰਜਾਬ ਪ੍ਰੀਖਿਆਵਾਂ ਲਈ ਅਭਿਆਸ।",
              "Punjab Police ਅਤੇ PSSSB ਲਈ ਅਭਿਆਸ।", "ਅਭਿਆਸ ਕਰੋ।"]
    description = fit_desc(next((_d1 + x for x in _tails if len(_d1 + x) <= 160),
                                _d1 + _tails[-1]))
    kw = keywords(name, f"{name} MCQ", f"{subj_pa} ਸਵਾਲ", f"{en_name} MCQ in Punjabi",
                  "ਪੰਜਾਬੀ ਵਿੱਚ MCQ", "Punjab exam MCQs Punjabi")
    h1 = f"{name} - MCQ ਸਵਾਲ ਅਤੇ ਉੱਤਰ"
    lead = (f"{subj_pa} ਦੇ {count} ਸਵਾਲ ਪੰਜਾਬੀ ਵਿੱਚ। ਹਰ ਸਵਾਲ ਹੇਠਾਂ \"ਉੱਤਰ ਵੇਖੋ\" "
            f"ਦਬਾ ਕੇ ਸਹੀ ਉੱਤਰ ਅਤੇ ਵਿਆਖਿਆ ਪੜ੍ਹੋ।")
    answer = (f"ਇਸ ਸੈੱਟ ਵਿੱਚ {count} ਸਵਾਲ ਹਨ, ਲਗਭਗ {mins} ਦਾ ਅਭਿਆਸ। ਪਹਿਲਾਂ ਇੱਥੇ "
              f"ਸਵਾਲ ਪੜ੍ਹ ਕੇ ਆਪ ਉੱਤਰ ਸੋਚੋ, ਫਿਰ ਟਾਈਮਡ ਟੈਸਟ ਵਿੱਚ ਆਪਣਾ ਸਕੋਰ ਵੇਖੋ।")
    intro = [
        f"ਇਹ ਸਵਾਲ ਪੰਜਾਬ ਦੀਆਂ ਸਰਕਾਰੀ ਪ੍ਰੀਖਿਆਵਾਂ ਦੇ ਪੈਟਰਨ ਉੱਤੇ ਬਣਾਏ ਗਏ ਹਨ: ਚਾਰ ਵਿਕਲਪ, "
        f"ਇੱਕ ਸਹੀ ਉੱਤਰ ਅਤੇ ਹਰ ਉੱਤਰ ਦੀ ਵਿਆਖਿਆ। ਇਹੀ ਸੈੱਟ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਵੀ ਮੌਜੂਦ ਹੈ।",
        "ਜਿਹੜਾ ਸਵਾਲ ਦੋ ਵਾਰ ਗਲਤ ਹੋਵੇ, ਉਹਨੂੰ ਆਪਣੀ ਕਾਪੀ ਵਿੱਚ ਲਿਖ ਲਓ - ਪ੍ਰੀਖਿਆ ਤੋਂ "
        "ਪਹਿਲਾਂ ਦੁਹਰਾਈ ਲਈ ਇਹੀ ਸਭ ਤੋਂ ਕੰਮ ਦੀ ਸੂਚੀ ਹੈ।",
    ]
    intro_html = (f'        <div class="landing-intro" data-landing="intro" lang="pa">\n'
                  f'{join_paras(intro)}\n        </div>')
    facts = facts_grid([("ਸਵਾਲ", str(count)), ("ਸਮਾਂ", f"ਲਗਭਗ {mins}"),
                        ("ਭਾਸ਼ਾ", "ਪੰਜਾਬੀ"), ("ਵਿਸ਼ਾ", subj_pa)])

    body = [section_wrap(section_head("ਜਾਣ-ਪਛਾਣ", f"{name} ਬਾਰੇ",
                                      "ਸੈੱਟ ਸ਼ੁਰੂ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ।") + "\n" + intro_html)]
    body.append(curator_box("pa"))
    body.append(section_wrap(
        section_head("ਸਵਾਲ ਬੈਂਕ", f"{name}: ਸਾਰੇ {count} ਸਵਾਲ",
                     "ਹਰ ਸਵਾਲ ਦਾ ਉੱਤਰ ਅਤੇ ਵਿਆਖਿਆ ਉਸਦੇ ਹੇਠਾਂ ਹੈ।")
        + "\n" + question_bank_html(qs, "pa")))

    ex_list = (exams_for(category_id=c["id"]) if c else []) or exams_for(subject_id=sid)
    if ex_list:
        body.append(card_section(
            "ਪ੍ਰੀਖਿਆਵਾਂ", "ਇਹ ਸਵਾਲ ਕਿਹੜੀਆਂ ਪ੍ਰੀਖਿਆਵਾਂ ਵਿੱਚ ਆਉਂਦੇ ਹਨ",
            "ਪ੍ਰੀਖਿਆ ਦਾ ਪੰਨਾ ਖੋਲ੍ਹੋ: ਸਿਲੇਬਸ, ਪਿਛਲੇ ਪੇਪਰ ਅਤੇ ਨੋਟਸ।",
            [(e["name"], "", exam_file(e["id"]), "") for e in ex_list[:6]]))
        for e in ex_list[:6]:
            link_record(filename, "topic-pa", exam_file(e["id"]), "exam", e["name"])

    siblings = [(c2, t2) for c2, t2 in all_topics(s)
                if t2["id"] != tid and topic_pa_variant(t2)]
    if siblings:
        items = [(pa_set_name(sid, t2), "",
                  topic_pa_file(sid, t2["id"]), f"{t2.get('count', 0)} MCQ")
                 for _c2, t2 in siblings[:6]]
        body.append(card_section("ਅੱਗੇ ਪੜ੍ਹੋ", "ਹੋਰ ਪੰਜਾਬੀ ਸੈੱਟ",
                                 f"{subj_pa} ਦੇ ਹੋਰ ਸਵਾਲ, ਪੰਜਾਬੀ ਵਿੱਚ।", items))
        for _n, _b, href, _m in items:
            link_record(filename, "topic-pa", href, "topic-pa", _n)

    body.append(section_wrap(cta_card(
        "ਟਾਈਮਡ ਅਭਿਆਸ", "ਹੁਣ ਘੜੀ ਨਾਲ ਟੈਸਟ ਦਿਓ",
        f"{count} ਸਵਾਲ, ਤੁਰੰਤ ਸਕੋਰ ਅਤੇ ਅੰਤ ਵਿੱਚ ਪੂਰਾ ਰਿਵਿਊ।",
        [("ਟੈਸਟ ਸ਼ੁਰੂ ਕਰੋ", quiz_file(sid, tid)),
         ("English version", topic_file(sid, tid))]
        + ([(f"ਪੂਰਾ ਅਧਿਆਇ: {CATEGORY_PA.get(c['id'], c['name'])}",
             category_pa_file(sid, c["id"]))] if c else [])
        + [("ਰੋਜ਼ਾਨਾ ਟੈਸਟ", "quiz.html?mode=daily")]), pad_top=False))
    if c:
        link_record(filename, "topic-pa", category_pa_file(sid, c["id"]), "category-pa",
                    CATEGORY_PA.get(c["id"], c["name"]))
    link_record(filename, "topic-pa", quiz_file(sid, tid), "quiz", "ਟੈਸਟ ਸ਼ੁਰੂ ਕਰੋ")
    link_record(filename, "topic-pa", topic_file(sid, tid), "topic", en_name)

    faqs = [
        (f"{name} ਵਿੱਚ ਕਿੰਨੇ ਸਵਾਲ ਹਨ?",
         f"ਇਸ ਸੈੱਟ ਵਿੱਚ {count} ਸਵਾਲ ਹਨ। ਹਰ ਸਵਾਲ ਦੇ ਚਾਰ ਵਿਕਲਪ ਹਨ ਅਤੇ ਹਰ ਉੱਤਰ ਦੀ ਵਿਆਖਿਆ ਦਿੱਤੀ ਗਈ ਹੈ।"),
        ("ਕੀ ਇਹ ਸਵਾਲ ਖੋਲ੍ਹਣ ਲਈ ਲੌਗਇਨ ਚਾਹੀਦਾ ਹੈ?",
         "ਨਹੀਂ। House of Aspirants ਦੇ ਸਾਰੇ ਸਵਾਲ, ਟੈਸਟ ਅਤੇ ਨੋਟਸ ਬਿਨਾਂ ਲੌਗਇਨ ਖੁੱਲ੍ਹਦੇ ਹਨ।"),
        ("ਕੀ ਇਹੀ ਸਵਾਲ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਵੀ ਹਨ?",
         "ਹਾਂ। ਉੱਪਰ \"English version\" ਬਟਨ ਨਾਲ ਇਹੀ ਸੈੱਟ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਖੁੱਲ੍ਹਦਾ ਹੈ।"),
    ]
    crumbs = pa_trail(s, c, chapter_of(s, t)) + [(name, None, None)]
    page_ld = webpage_ld(url, h1, description, f"{url}#breadcrumb",
                         has_part=[{"@id": f"{url}#faq"}])
    page_ld["inLanguage"] = "pa-IN"
    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        page_ld, crumb_ld(url, [(l, i) for l, _, i in crumbs]), faq_ld(url, faqs)]})]

    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="ਪੰਜਾਬੀ MCQ", h1=h1, lead=lead,
        answer=answer, facts=facts, body="\n".join(b for b in body if b),
        faq=faq_section("ਸਵਾਲ", "ਆਮ ਸਵਾਲ", "ਇਸ ਸੈੱਟ ਬਾਰੇ।", faqs, lang="pa"),
        lang="pa", alternates=topic_alternates(sid, tid), answer_label="ਛੋਟਾ ਜਵਾਬ")
    write_page(filename, html)
    register(filename, url, "topic-pa", f"{sid}/{tid}", title, description, h1,
             words(intro_html), {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"topic-pa {filename}  {count}q")
    return filename


# ======================================================= PUNJABI CHAPTER ====
# One Punjabi page per chapter (category) - "Punjab History MCQ in Punjabi" -
# so a search for the whole chapter lands on a page that lists every Punjabi
# set inside it, instead of on one set or on the English lane page.
# Gurmukhi chapter names; a chapter missing here falls back to its English name.
CATEGORY_PA = {
    "history-of-punjab": "ਪੰਜਾਬ ਦਾ ਇਤਿਹਾਸ", "modern-history": "ਆਧੁਨਿਕ ਭਾਰਤ ਦਾ ਇਤਿਹਾਸ",
    "polity": "ਭਾਰਤੀ ਰਾਜਨੀਤੀ ਅਤੇ ਸੰਵਿਧਾਨ", "economy": "ਭਾਰਤੀ ਅਰਥਵਿਵਸਥਾ",
    "economy-of-punjab": "ਪੰਜਾਬ ਦੀ ਅਰਥਵਿਵਸਥਾ", "geography-of-punjab": "ਪੰਜਾਬ ਦਾ ਭੂਗੋਲ",
    "culture-of-punjab": "ਪੰਜਾਬ ਦਾ ਸੱਭਿਆਚਾਰ", "punjab-gk": "ਪੰਜਾਬ ਜੀ.ਕੇ.",
    "punjab-literature": "ਪੰਜਾਬੀ ਸਾਹਿਤ", "ancient-history": "ਪ੍ਰਾਚੀਨ ਭਾਰਤ ਦਾ ਇਤਿਹਾਸ",
    "medieval-history": "ਮੱਧਕਾਲੀ ਭਾਰਤ ਦਾ ਇਤਿਹਾਸ", "science-technology": "ਵਿਗਿਆਨ ਅਤੇ ਤਕਨੀਕ",
    "analogy": "ਸਮਾਨਤਾ (Analogy)", "number-series": "ਨੰਬਰ ਲੜੀ (Number Series)",
    "july": "ਜੁਲਾਈ ਕਰੰਟ ਅਫੇਅਰਜ਼", "september": "ਸਤੰਬਰ ਕਰੰਟ ਅਫੇਅਰਜ਼",
    "01-fundamentals-of-computers": "ਕੰਪਿਊਟਰ ਦੀ ਮੁੱਢਲੀ ਜਾਣਕਾਰੀ",
    "02-evolution-of-computers": "ਕੰਪਿਊਟਰ ਦਾ ਵਿਕਾਸ",
    "03-generations-of-computers": "ਕੰਪਿਊਟਰ ਦੀਆਂ ਪੀੜ੍ਹੀਆਂ",
    "04-input-devices": "ਇਨਪੁੱਟ ਡਿਵਾਈਸਾਂ", "05-output-devices": "ਆਉਟਪੁੱਟ ਡਿਵਾਈਸਾਂ",
    "06-central-processing-unit": "ਸੈਂਟਰਲ ਪ੍ਰੋਸੈਸਿੰਗ ਯੂਨਿਟ (CPU)",
    # Punjabi grammar chapters (questions/punjabi/<id>/)
    "01-punjabi-bhasha-language": "ਭਾਸ਼ਾ ਅਤੇ ਪੰਜਾਬੀ ਭਾਸ਼ਾ",
    "02-gurmukhi-lipi-bodh": "ਲਿਪੀ ਬੋਧ",
    "03-shabad-bodh": "ਸ਼ਬਦ ਬੋਧ",
    "04-naanv-noun": "ਨਾਂਵ",
    "05-ling-gender": "ਲਿੰਗ",
    "06-vachan-number": "ਵਚਨ",
    "07-karak-case": "ਕਾਰਕ",
    "08-parnaanv-pronoun": "ਪੜਨਾਂਵ",
    "09-visheshan-adjective": "ਵਿਸ਼ੇਸ਼ਣ",
    "10-kiriya-visheshan-adverb": "ਕਿਰਿਆ ਵਿਸ਼ੇਸ਼ਣ",
    "11-sambandhak-postposition": "ਸੰਬੰਧਕ",
    "12-yojak-conjunction": "ਯੋਜਕ",
    "13-vismik-interjection": "ਵਿਸਮਿਕ",
    "14-samas-compound-words": "ਸਮਾਸ ਰਚਨਾ",
    "15-vaak-bodh-sentence": "ਵਾਕ ਬੋਧ",
    "16-shudh-ashudh-spelling": "ਸ਼ੁੱਧ-ਅਸ਼ੁੱਧ",
    "17-muhavare-idioms": "ਮੁਹਾਵਰੇ",
    "18-samanarthak-virodhi-shabad": "ਸਮਾਨਾਰਥਕ ਅਤੇ ਵਿਰੋਧੀ ਸ਼ਬਦ",
    "19-akhaan-proverbs": "ਅਖਾਣ",
    "20-english-to-punjabi-translation": "ਅੰਗਰੇਜ਼ੀ ਤੋਂ ਪੰਜਾਬੀ ਅਨੁਵਾਦ",
    "21-shabad-badal-one-word-substitution": "ਸ਼ਬਦ ਬਦਲ",
}
# The English phrase aspirants actually type, where it differs from the folder name.
CATEGORY_SEARCH_EN = {"history-of-punjab": "Punjab History",
                      "economy-of-punjab": "Punjab Economy",
                      "geography-of-punjab": "Punjab Geography",
                      "culture-of-punjab": "Punjab Culture",
                      "01-fundamentals-of-computers": "Computer Fundamentals",
                      "02-evolution-of-computers": "Evolution of Computers",
                      "03-generations-of-computers": "Generations of Computers",
                      "04-input-devices": "Computer Input Devices",
                      "05-output-devices": "Computer Output Devices",
                      "06-central-processing-unit": "CPU (Central Processing Unit)",
                      "july": "Current Affairs July", "september": "Current Affairs September",
                      "01-punjabi-bhasha-language": "Punjabi Bhasha (Language)",
                      "02-gurmukhi-lipi-bodh": "Gurmukhi Lipi (Script)",
                      "03-shabad-bodh": "Shabad Bodh (Word Knowledge)",
                      "04-naanv-noun": "Punjabi Noun (Naanv)",
                      "05-ling-gender": "Punjabi Gender (Ling)",
                      "06-vachan-number": "Punjabi Number (Vachan)",
                      "07-karak-case": "Punjabi Case (Karak)",
                      "08-parnaanv-pronoun": "Punjabi Pronoun (Parnaanv)",
                      "09-visheshan-adjective": "Punjabi Adjective (Visheshan)",
                      "10-kiriya-visheshan-adverb": "Punjabi Adverb (Kiriya Visheshan)",
                      "11-sambandhak-postposition": "Punjabi Postposition (Sambandhak)",
                      "12-yojak-conjunction": "Punjabi Conjunction (Yojak)",
                      "13-vismik-interjection": "Punjabi Interjection (Vismik)",
                      "14-samas-compound-words": "Punjabi Compound Words (Samas)",
                      "15-vaak-bodh-sentence": "Punjabi Sentence (Vaak Bodh)",
                      "16-shudh-ashudh-spelling": "Punjabi Correct Spelling (Shudh Ashudh)",
                      "17-muhavare-idioms": "Punjabi Idioms (Muhavare)",
                      "18-samanarthak-virodhi-shabad": "Punjabi Synonyms & Antonyms",
                      "19-akhaan-proverbs": "Punjabi Proverbs (Akhaan)",
                      "20-english-to-punjabi-translation": "English to Punjabi Translation",
                      "21-shabad-badal-one-word-substitution": "Punjabi One Word Substitution (Shabad Badal)"}


def category_pa_file(sid, cid):
    return f"pa/category-{sid}-{cid}.html"


def category_pa_topics(c):
    """Live topics of a chapter that have a Punjabi question file."""
    return [t for t in c.get("topics", []) if t.get("available") and topic_pa_variant(t)]


def category_alternates(sid, cid):
    en_url, pa_url = u(category_file(sid, cid)), u(category_pa_file(sid, cid))
    return [("en", en_url), ("pa", pa_url), ("x-default", en_url)]


def build_category_pa(s, c):
    """pa/category-<subject>-<chapter>.html - every Punjabi set of one chapter
    on one page, with sample questions as crawlable Gurmukhi text."""
    sid, cid = s["id"], c["id"]
    filename = category_pa_file(sid, cid)
    url = u(filename)
    sets = category_pa_topics(c)
    en_name = CATEGORY_SEARCH_EN.get(cid, c["name"])
    name = CATEGORY_PA.get(cid, c["name"])
    subj_pa = SUBJECT_PA.get(sid, s["name"])
    q_total = sum(int(t.get("count") or 0) for t in sets)

    title = fit_title(f"{name} MCQ ਪੰਜਾਬੀ ਵਿੱਚ | {en_name} MCQ in Punjabi",
                      f"{en_name} MCQ in Punjabi | {name}")
    _d1 = (f"{en_name} MCQ in Punjabi: {name} ਦੇ {len(sets)} ਸੈੱਟ, {q_total} ਸਵਾਲ, "
           f"ਹਰ ਉੱਤਰ ਦੀ ਵਿਆਖਿਆ ਨਾਲ। ")
    _tails = ["Punjab Police ਅਤੇ PSSSB ਪ੍ਰੀਖਿਆਵਾਂ ਲਈ ਅਭਿਆਸ।", "ਅਭਿਆਸ ਕਰੋ।", ""]
    description = fit_desc(next((_d1 + x for x in _tails if len(_d1 + x) <= 160),
                                _d1.strip()))
    kw = keywords(f"{en_name} MCQ in Punjabi", f"{name} MCQ", f"{name} ਸਵਾਲ",
                  f"{subj_pa} MCQ ਪੰਜਾਬੀ")
    h1 = f"{name} MCQ ਪੰਜਾਬੀ ਵਿੱਚ"
    lead = f"{en_name} MCQ in Punjabi - {len(sets)} ਸੈੱਟ ਅਤੇ {q_total} ਸਵਾਲ, ਇੱਕੋ ਥਾਂ।"
    answer = (f"{name} ਦੇ ਸਾਰੇ ਪੰਜਾਬੀ ਸੈੱਟ ਹੇਠਾਂ ਹਨ। ਹਰ ਸੈੱਟ ਵਿੱਚ ਚਾਰ ਵਿਕਲਪ, ਸਹੀ ਉੱਤਰ "
              f"ਅਤੇ ਵਿਆਖਿਆ ਹੈ, ਅਤੇ ਹਰ ਸੈੱਟ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਵੀ ਮੌਜੂਦ ਹੈ।")
    set_names = [pa_set_name(sid, t) for t in sets]
    intro = [
        f"ਇਸ ਪੰਨੇ ਉੱਤੇ {subj_pa} ਦੇ ਅਧਿਆਇ \"{name}\" ਦੇ {len(sets)} ਪੰਜਾਬੀ ਸੈੱਟ ਹਨ, ਕੁੱਲ "
        f"{q_total} ਸਵਾਲ। ਸੈੱਟ: {', '.join(set_names[:6])}"
        + (" ਅਤੇ ਹੋਰ।" if len(set_names) > 6 else "।"),
        "ਪਹਿਲਾਂ ਹਰ ਸੈੱਟ ਦੇ ਸਵਾਲ ਪੜ੍ਹ ਕੇ ਆਪ ਉੱਤਰ ਸੋਚੋ, ਫਿਰ ਟਾਈਮਡ ਟੈਸਟ ਦਿਓ। ਜਿਹੜਾ ਸਵਾਲ "
        "ਦੋ ਵਾਰ ਗਲਤ ਹੋਵੇ, ਉਹ ਦੁਹਰਾਈ ਦੀ ਸੂਚੀ ਵਿੱਚ ਲਿਖ ਲਓ।",
    ]
    intro_html = (f'        <div class="landing-intro" data-landing="intro" lang="pa">\n'
                  f'{join_paras(intro)}\n        </div>')
    facts = facts_grid([("ਸੈੱਟ", str(len(sets))), ("ਸਵਾਲ", str(q_total)),
                        ("ਭਾਸ਼ਾ", "ਪੰਜਾਬੀ + English"), ("ਵਿਸ਼ਾ", subj_pa)])

    body = [section_wrap(section_head("ਜਾਣ-ਪਛਾਣ", f"{name} ਬਾਰੇ",
                                      "ਸੈੱਟ ਸ਼ੁਰੂ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ।") + "\n" + intro_html)]
    ch_cards = cat_chapter_cards(s, c, "pa", filename)
    if ch_cards:
        body.insert(0, section_wrap(section_head(
            "ਅਧਿਆਇ", f"{name}: ਅਧਿਆਇ ਅਨੁਸਾਰ", "ਅਧਿਆਇ ਖੋਲ੍ਹੋ - ਨੋਟਸ ਦੇ ਭਾਗ ਅਤੇ MCQ ਭਾਗ ਇੱਕ ਥਾਂ।")
            + "\n" + ch_cards, pad_top=False))
    items = [(n, "", topic_pa_file(sid, t["id"]), f"{t.get('count', 0)} MCQ")
             for n, t in zip(set_names, sets)]
    pa_groups = topic_groups(sets, lang="pa", sid=sid)
    if len(pa_groups) > 1:
        # Several chapters in one folder: each chapter's parts under its name.
        by_id = {t["id"]: it for t, it in zip(sets, items)}
        blocks = []
        for i, g in enumerate(pa_groups, 1):
            blocks.append('        <div class="chx-chapter">\n'
                          f'          <h3 class="chx-chapter-head"><span class="chx-num">ਅਧਿਆਇ {i:02d}</span>'
                          f'{esc(g["title"])}</h3>\n'
                          + card_grid([by_id[t["id"]] for _n, t in g["parts"] if t["id"] in by_id], 3)
                          + "\n        </div>")
        grouped_ids = {t["id"] for g in pa_groups for _n, t in g["parts"]}
        rest = [it for t, it in zip(sets, items) if t["id"] not in grouped_ids]
        if rest:
            blocks.append(card_grid(rest, 3))
        body.append(section_wrap(section_head("ਸੈੱਟ", f"{name}: ਸਾਰੇ ਪੰਜਾਬੀ ਸੈੱਟ",
                                              "ਹਰ ਸੈੱਟ ਦੇ ਸਾਰੇ ਸਵਾਲ ਅਤੇ ਉੱਤਰ ਉਸਦੇ ਪੰਨੇ ਉੱਤੇ ਹਨ।")
                                 + "\n" + "\n".join(blocks)))
    else:
        body.append(card_section("ਸੈੱਟ", f"{name}: ਸਾਰੇ ਪੰਜਾਬੀ ਸੈੱਟ",
                                 "ਹਰ ਸੈੱਟ ਦੇ ਸਾਰੇ ਸਵਾਲ ਅਤੇ ਉੱਤਰ ਉਸਦੇ ਪੰਨੇ ਉੱਤੇ ਹਨ।", items))
    for _n, _b, href, _m in items:
        link_record(filename, "category-pa", href, "topic-pa", _n)

    # Two questions from each set: real Gurmukhi text for the chapter query,
    # without copying every set's full bank onto this page.
    sample = []
    for t in sets:
        sample.extend(load_variant_questions(topic_pa_variant(t))[:2])
    if sample:
        body.append(section_wrap(
            section_head("ਨਮੂਨਾ ਸਵਾਲ", f"{name}: ਨਮੂਨੇ ਦੇ ਸਵਾਲ",
                         "ਹਰ ਸੈੱਟ ਵਿੱਚੋਂ ਦੋ ਸਵਾਲ - ਉੱਤਰ ਵੇਖਣ ਲਈ ਦਬਾਓ।")
            + "\n" + question_bank_html(sample[:20], "pa")))

    body.append(section_wrap(cta_card(
        "ਅਭਿਆਸ", f"{name} ਦਾ ਅਭਿਆਸ ਸ਼ੁਰੂ ਕਰੋ",
        "ਪਹਿਲਾ ਸੈੱਟ ਖੋਲ੍ਹੋ, ਜਾਂ ਇਹੀ ਅਧਿਆਇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਵੇਖੋ।",
        [("ਪਹਿਲਾ ਸੈੱਟ", topic_pa_file(sid, sets[0]["id"])),
         ("English version", category_file(sid, cid)),
         ("ਰੋਜ਼ਾਨਾ ਟੈਸਟ", "quiz.html?mode=daily")]), pad_top=False))
    link_record(filename, "category-pa", category_file(sid, cid), "category", c["name"])

    faqs = [
        (f"{name} ਵਿੱਚ ਕਿੰਨੇ ਪੰਜਾਬੀ ਸਵਾਲ ਹਨ?",
         f"ਇਸ ਵੇਲੇ {len(sets)} ਸੈੱਟ ਅਤੇ ਕੁੱਲ {q_total} ਸਵਾਲ ਪੰਜਾਬੀ ਵਿੱਚ ਹਨ। ਨਵਾਂ ਸੈੱਟ "
         f"ਛਪਦੇ ਹੀ ਇਸ ਪੰਨੇ ਉੱਤੇ ਜੁੜ ਜਾਂਦਾ ਹੈ।"),
        ("ਕੀ ਇਹ ਸਵਾਲ ਖੋਲ੍ਹਣ ਲਈ ਲੌਗਇਨ ਚਾਹੀਦਾ ਹੈ?",
         "ਨਹੀਂ। ਸਾਰੇ ਸਵਾਲ, ਟੈਸਟ ਅਤੇ ਨੋਟਸ ਬਿਨਾਂ ਲੌਗਇਨ ਖੁੱਲ੍ਹਦੇ ਹਨ।"),
        (f"ਕੀ {name} ਦੇ ਸਵਾਲ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਵੀ ਹਨ?",
         "ਹਾਂ। ਹਰ ਪੰਜਾਬੀ ਸੈੱਟ ਦਾ ਅੰਗਰੇਜ਼ੀ ਰੂਪ ਹੈ - ਉਹੀ ਸਵਾਲ, ਉਹੀ ਕ੍ਰਮ। \"English "
         "version\" ਬਟਨ ਨਾਲ ਖੋਲ੍ਹੋ।"),
    ]
    crumbs = pa_trail(s) + [(name, None, None)]
    page_ld = webpage_ld(url, h1, description, f"{url}#breadcrumb",
                         has_part=[{"@id": f"{url}#faq"}])
    page_ld["inLanguage"] = "pa-IN"
    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        page_ld, crumb_ld(url, [(l, i) for l, _, i in crumbs]), faq_ld(url, faqs)]})]

    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="ਪੰਜਾਬੀ MCQ", h1=h1, lead=lead,
        answer=answer, facts=facts, body="\n".join(b for b in body if b),
        faq=faq_section("ਸਵਾਲ", "ਆਮ ਸਵਾਲ", f"{name} ਬਾਰੇ।", faqs, lang="pa"),
        lang="pa", alternates=category_alternates(sid, cid), answer_label="ਛੋਟਾ ਜਵਾਬ")
    write_page(filename, html)
    register(filename, url, "category-pa", f"{sid}/{cid}", title, description, h1,
             words(intro_html), {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"category-pa {filename}  {len(sets)} sets, {q_total}q")
    return filename


# =============================================================== QUIZ PAGE ===
def build_quiz(s, c, t):
    """quiz-<subject>-<topic>.html = quiz.html + unique head + static schema
    + landing sections + a seed object. The engine itself is untouched."""
    sid, tid = s["id"], t["id"]
    filename = quiz_file(sid, tid)
    key = f"{sid}/{tid}"
    url = u(filename)
    name = t["name"]
    count = int(t.get("count") or 0)
    available = bool(t.get("available"))
    qs = load_topic_questions(t) if available else []
    cards_nodes = flashcards(qs)
    est = fmt_duration(count * q_seconds(s['id']))
    updated = fmt_date(t.get("updatedAt"))
    diff = difficulty_label(qs)

    title = fit_title(f"{name} MCQs with Answers - Online Test",
                      first_fit(f"{name} MCQs with Answers", f"{name} MCQs"),
                      trim_suffix=" MCQs")
    description = fit_desc(
        f"Practise {name} online: {count} MCQs in about {est}, instant scoring, question "
        f"palette and a full answer review. Topic test for Punjab exam preparation.")
    kw = keywords(f"{name} test", f"{name} MCQs", f"{s['name']} MCQs",
                  "MCQ practice test", "Online MCQ test")
    h1 = name
    lead = (f"{count} questions from {s['name']}"
            + (f" > {c['name']}" if c else "")
            + f" - untimed, about {est} at a steady pace.")
    answer = (f"{name} is an untimed topic MCQ test: {count} questions, about {est} at a "
              f"steady pace. You get a question palette, instant scoring, a "
              f"{SITE_PASS}% pass mark and a full answer review - and no sign-in is "
              f"needed to start.")

    faqs = [
        (f"How many questions are in the {name} test?",
         f"{count} questions with no timer, about {est} at a steady pace. Every question "
         f"has four options, and the review screen shows the explanation behind each answer."),
        ("What counts as a pass?",
         f"A set is cleared at {SITE_PASS}% - that is {max(1, round(count * SITE_PASS / 100))} "
         f"of {count} questions. You can retake it immediately, as many times as you like."),
        ("Can I pause, bookmark or retake the test?",
         "Yes. Answers autosave, any question can be bookmarked or marked for review, and "
         "Restart test clears the session so you can run the set again from zero."),
        ("Do I need an account to start a test?",
         "No. You can open any test and answer questions immediately. A Google sign-in is "
         "optional and is only needed to save scores, bookmarks, streaks and progress across "
         "devices."),
    ]

    crumbs = [("Home", "index.html", f"{BASE}/"),
              ("Subjects", "subject.html", f"{BASE}/subject"),
              (s["name"], subject_file(sid), u(subject_file(sid)))]
    if c:
        crumbs.append((c["name"], category_file(sid, c["id"]), u(category_file(sid, c["id"]))))
    crumbs.append((name, None, None))

    # ---- sections inserted AFTER the engine, before the ad slot -------------
    share_enc_url = quote(url, safe="")
    share_enc_title = quote(f"{name} Test - House of Aspirants", safe="")
    share_enc_both = quote(f"{name} Test {url}", safe="")

    quiz_list = all_quizzes()
    pos = next((i for i, (qsub, _qc, qt) in enumerate(quiz_list)
                if qsub["id"] == sid and qt["id"] == tid), -1)
    neighbours = []
    if pos > 0:
        qsub, _qc, qt = quiz_list[pos - 1]
        neighbours.append((f"\\u2190 Previous: {qt['name']}",
                           f"From {qsub['name']}", quiz_file(qsub["id"], qt["id"]),
                           f"{qt.get('count',0)} MCQs"))
    if 0 <= pos < len(quiz_list) - 1:
        qsub, _qc, qt = quiz_list[pos + 1]
        neighbours.append((f"Next: {qt['name']} \\u2192",
                           f"From {qsub['name']}", quiz_file(qsub["id"], qt["id"]),
                           f"{qt.get('count',0)} MCQs"))
    related = [(qt["name"], f"From {qsub['name']}", quiz_file(qsub["id"], qt["id"]),
                f"{qt.get('count',0)} MCQs")
               for qsub, _qc, qt in quiz_list
               if not (qsub["id"] == sid and qt["id"] == tid)][:3]

    bottom = []
    bottom.append(section_wrap(
        section_head("About this test", f"About the {name} test",
                     "What you are about to attempt, in one screen.")
        + "\n" + '        <div class="answer-box">\n'
        + '          <span class="ab-label">Quick answer</span>\n'
        + f"          <p>{esc(answer)}</p>\n        </div>\n"
        + '        <div class="landing-intro" data-landing="intro">\n'
        + join_paras([
            f"{name} draws {count} questions from {s['name']}"
            + (f" > {c['name']}" if c else "")
            + f", with no timer. A question palette in the sidebar "
              f"tracks answered, skipped and marked questions, Submit is available at any time, progress autosaves if you "
              f"leave mid-test, and the final screen replays every answer with its "
              f"explanation.",
            (f"Difficulty is reported as {diff} because "
             + ("the file already tags its questions by level."
                if diff != "Mixed" else
                "this set does not carry per-question difficulty tags yet - treat your first "
                "attempt as the baseline and let the score decide.")
             + f" The last build refreshed this page on {updated or 'the next deploy'}."),
        ]) + "\n        </div>",
        pad_top=False))

    bottom.append(section_wrap(
        section_head("Share", f"Share the {name} test",
                     "Send it to somebody preparing for the same paper.")
        + "\n" + '        <div class="btn-row mt-3">'
        + f'\n          <a class="btn btn-sm btn-soft" href="https://t.me/share/url?url={share_enc_url}&amp;text={share_enc_title}" target="_blank" rel="noopener">✈ Telegram</a>'
        + f'\n          <a class="btn btn-sm btn-soft" href="https://wa.me/?text={share_enc_both}" target="_blank" rel="noopener">📱 WhatsApp</a>'
        + f'\n          <a class="btn btn-sm btn-soft" href="https://twitter.com/intent/tweet?url={share_enc_url}&amp;text={share_enc_title}" target="_blank" rel="noopener">𝕏 Twitter</a>'
        + f'\n          <a class="btn btn-sm btn-soft" href="mailto:?subject={share_enc_title}&amp;body={share_enc_both}">✉ Email</a>'
        + f'\n          <button class="btn btn-sm btn-soft" type="button" data-copy-url="{esc(url)}">🔗 Copy link</button>'
        + "\n        </div>", pad_top=False))

    nav_section = card_section(
        "Test navigation", "Previous and next tests",
        "Ordered by subject across every published set.",
        neighbours,
        empty_note=note_box("This is the first published test",
                            "New sets are added as their question files are verified - the "
                            "test above stays at the front of the queue.",
                            [("All tests start here", subject_file(sid)),
                             ("Daily MCQs", "quiz.html?mode=daily")]))
    if nav_section:
        bottom.append(nav_section)
    for _n, _b, href, _m in neighbours:
        link_record(filename, "quiz", href, "quiz", _n)

    related_section = card_section(
        "Keep going", "Related tests",
        "Other sets on the portal, then the subject they belong to.",
        related,
        empty_note=note_box("More tests are on the way",
                            "The daily MCQ test and the full mock test cover the rest of the "
                            "syllabus in the meantime.",
                            [("Daily MCQs", "quiz.html?mode=daily"), ("Mock Tests", "mock.html")]))
    if related_section:
        bottom.append(related_section)
    for _n, _b, href, _m in related:
        link_record(filename, "quiz", href, "quiz", _n)

    bottom.append(section_wrap(cta_card(
        "Study path", f"Study {s['name']} next",
        f"The test above sits inside {s['name']}"
        + (f" > {c['name']}" if c else "")
        + ". The subject page lists every lane, exam link and guide that goes with it.",
        [(f"{s['name']} page", subject_file(sid)),
         ("Questions with answers", topic_file(sid, tid)),
         ("Daily MCQs", "quiz.html?mode=daily"), ("Mock Tests", "mock.html")]),
        pad_top=False))
    link_record(filename, "quiz", subject_file(sid), "subject", s["name"])
    link_record(filename, "quiz", topic_file(sid, tid), "topic", f"{name} guide")

    bottom.append(curator_box())
    bottom.append(faq_section("Questions", f"{name} test - common questions",
                              "How the portal runs this set.", faqs))

    # ---- static JSON-LD ---------------------------------------------------
    # No Quiz / Education Q&A node here: Google requires the questions to be
    # "immediately visible" on the page, and this page shows them one at a
    # time only after the attempt starts. The Quiz node lives on the topic
    # page, which prints every question (build_topic -> question_bank_html).
    graph = [
        webpage_ld(url, h1, description, f"{url}#breadcrumb",
                   has_part=[{"@id": f"{url}#faq"}]),
        crumb_ld(url, [(l, i) for l, _, i in crumbs]),
        faq_ld(url, faqs),
    ]

    top_block = (
        '    <div class="container" style="padding-top:18px">\n'
        + crumb_nav([(l, h) for l, h, _ in crumbs])
        + f'\n      <p class="text-sm muted mt-2"><b>Question count:</b> {count}'
        + f' · <b>Estimated time:</b> about {est} · <b>Difficulty:</b> {diff}'
        + f' · <b>Last updated:</b> {esc(updated or "next build")}</p>\n    </div>\n\n')
    paired = bool(topic_pa_variant(t))
    en_file = (t.get("variants") or {}).get("en") or ""
    q1_qs = (load_variant_questions(en_file) if en_file
             and os.path.exists(os.path.join(ROOT, en_file)) else qs)
    page = quiz_shell(
        lang="en", title=title, description=description, kw=kw, url=url, h1=name,
        graph=graph, top_block=top_block, bottom=bottom,
        seed={"subject": sid, "topic": tid,
              "category": (c["id"] if c else None), "canonical": url},
        alternates=quiz_alternates(sid, tid) if paired else (),
        questions=q1_qs)
    write_page(filename, page)
    register(filename, url, "quiz", key, title, description, h1, 0,
             {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"test     {filename}  {count}q  flashcards={len(cards_nodes)}  faq={len(faqs)}")
    return filename


def quiz_pa_file(sid, tid):
    return f"pa/quiz-{sid}-{set_slug(tid)}.html"


def quiz_alternates(sid, tid):
    en_url, pa_url = u(quiz_file(sid, tid)), u(quiz_pa_file(sid, tid))
    return [("en", en_url), ("pa", pa_url), ("x-default", en_url)]


def build_quiz_pa(s, c, t):
    """pa/quiz-<subject>-<topic>.html - the Punjabi edition of a quiz page:
    the same engine and seed, a Punjabi head and copy, question 1 printed in
    Gurmukhi, hreflang to the English page and back. The full question bank
    stays on pa/topic-*, which this page links, so the two never compete."""
    sid, tid = s["id"], t["id"]
    filename = quiz_pa_file(sid, tid)
    url = u(filename)
    qs = load_variant_questions(topic_pa_variant(t))
    count = len(qs)
    en_name = t["name"]
    name = pa_set_name(sid, t)
    subj_pa = SUBJECT_PA.get(sid, s["name"])
    mins = (fmt_duration(count * q_seconds(sid))
            .replace(" min", " ਮਿੰਟ").replace(" sec", " ਸਕਿੰਟ"))
    updated = fmt_date(t.get("updatedAt"))

    # A long name is trimmed from the middle, never from its "Part N" tail:
    # that tail is all that tells one part's title from the next.
    _part = re.search(r"\s*-?\s*(?:Part|ਭਾਗ)\s*\d+\s*$", name)
    title = next((" ".join(x.split()) for x in (
        f"{name} MCQ ਪ੍ਰਸ਼ਨ ਉੱਤਰ | ਪੰਜਾਬੀ ਵਿੱਚ ਟੈਸਟ", f"{name} MCQ ਪ੍ਰਸ਼ਨ ਉੱਤਰ",
        f"{name} MCQ ਟੈਸਟ") if len(" ".join(x.split())) <= 60), "")
    if not title:
        _tail = (f" - {' '.join(_part.group().strip(' -').split())} MCQ"
                 if _part else " MCQ ਟੈਸਟ")
        _head = " ".join((name[:_part.start()] if _part else name).split())
        title = _head[:60 - len(_tail)].rsplit(" ", 1)[0].rstrip(" ,-") + _tail
    _d1 = (f"{name} MCQ ਪ੍ਰਸ਼ਨ ਉੱਤਰ: {count} ਸਵਾਲ ਪੰਜਾਬੀ ਵਿੱਚ, ਆਨਲਾਈਨ ਟੈਸਟ, ਤੁਰੰਤ ਸਕੋਰ ਅਤੇ ਹਰ ਉੱਤਰ "
           f"ਦੀ ਵਿਆਖਿਆ। ")
    _tails = ["Punjab Police, PSSSB ਅਤੇ ਹੋਰ ਪੰਜਾਬ ਪ੍ਰੀਖਿਆਵਾਂ ਲਈ ਅਭਿਆਸ।",
              "Punjab Police ਅਤੇ PSSSB ਲਈ ਅਭਿਆਸ।", "ਅਭਿਆਸ ਕਰੋ।"]
    description = fit_desc(next((_d1 + x for x in _tails if len(_d1 + x) <= 160),
                                _d1 + _tails[-1]))
    kw = keywords(f"{name} MCQ", f"{name} ਪ੍ਰਸ਼ਨ ਉੱਤਰ", f"{en_name} MCQ in Punjabi",
                  f"{subj_pa} MCQ", "ਪੰਜਾਬੀ ਵਿੱਚ MCQ ਟੈਸਟ")
    h1 = f"{name} MCQ ਪ੍ਰਸ਼ਨ ਉੱਤਰ"
    answer = (f"ਇਹ {count} ਸਵਾਲਾਂ ਦਾ ਪੰਜਾਬੀ ਟੈਸਟ ਹੈ, ਲਗਭਗ {mins} ਦਾ ਅਭਿਆਸ। ਹਰ ਉੱਤਰ "
              f"ਚੁਣਦੇ ਹੀ ਸਹੀ/ਗਲਤ ਦਿਸਦਾ ਹੈ, ਅੰਤ ਵਿੱਚ ਪੂਰਾ ਰਿਵਿਊ ਮਿਲਦਾ ਹੈ ਅਤੇ "
              f"{SITE_PASS}% ਉੱਤੇ ਸੈੱਟ ਪਾਸ ਹੁੰਦਾ ਹੈ। ਲੌਗਇਨ ਦੀ ਲੋੜ ਨਹੀਂ।")
    intro = [
        f"{name} ਵਿੱਚ {subj_pa} ਦੇ {count} ਸਵਾਲ ਹਨ, ਬਿਨਾਂ ਟਾਈਮਰ। ਸਾਈਡ ਵਿੱਚ ਸਵਾਲਾਂ ਦੀ "
        f"ਪੈਲੇਟ ਦੱਸਦੀ ਹੈ ਕਿਹੜੇ ਹੱਲ ਹੋਏ, ਕਿਹੜੇ ਛੱਡੇ ਅਤੇ ਕਿਹੜੇ ਰਿਵਿਊ ਲਈ ਨਿਸ਼ਾਨ ਲਾਏ।",
        "ਤੁਹਾਡੇ ਉੱਤਰ ਆਪਣੇ ਆਪ ਸੇਵ ਹੁੰਦੇ ਹਨ, ਇਸ ਲਈ ਅੱਧ ਵਿਚਾਲੇ ਛੱਡ ਕੇ ਬਾਅਦ ਵਿੱਚ ਉੱਥੋਂ "
        "ਹੀ ਸ਼ੁਰੂ ਕਰ ਸਕਦੇ ਹੋ। ਉੱਪਰ English ਬਟਨ ਨਾਲ ਇਹੀ ਸੈੱਟ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਖੁੱਲ੍ਹਦਾ ਹੈ - "
        "ਉਹੀ ਸਵਾਲ, ਉਹੀ ਕ੍ਰਮ, ਤੁਹਾਡੇ ਉੱਤਰ ਵੀ ਉਹੀ।",
    ]
    faqs = [
        (f"{name} ਟੈਸਟ ਵਿੱਚ ਕਿੰਨੇ ਸਵਾਲ ਹਨ?",
         f"{count} ਸਵਾਲ, ਲਗਭਗ {mins}। ਹਰ ਸਵਾਲ ਦੇ ਚਾਰ ਵਿਕਲਪ ਹਨ ਅਤੇ ਰਿਵਿਊ ਵਿੱਚ ਹਰ "
         f"ਉੱਤਰ ਦੀ ਵਿਆਖਿਆ ਹੈ।"),
        ("ਪਾਸ ਹੋਣ ਲਈ ਕਿੰਨੇ ਸਹੀ ਚਾਹੀਦੇ ਹਨ?",
         f"{SITE_PASS}% - ਭਾਵ {count} ਵਿੱਚੋਂ {max(1, round(count * SITE_PASS / 100))}। "
         f"ਸੈੱਟ ਜਿੰਨੀ ਵਾਰ ਚਾਹੋ ਦੁਬਾਰਾ ਦੇ ਸਕਦੇ ਹੋ।"),
        ("ਕੀ ਇਹੀ ਟੈਸਟ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਹੈ?",
         "ਹਾਂ। ਉੱਪਰ English ਬਟਨ ਦਬਾਓ - ਤੁਸੀਂ ਉਸੇ ਸਵਾਲ ਉੱਤੇ ਅੰਗਰੇਜ਼ੀ ਪੰਨੇ ਉੱਤੇ ਪਹੁੰਚੋਗੇ "
         "ਅਤੇ ਤੁਹਾਡੇ ਉੱਤਰ ਸੁਰੱਖਿਅਤ ਰਹਿਣਗੇ। ਹਰ ਸਵਾਲ ਹੇਠਾਂ ਉਸਦਾ ਅੰਗਰੇਜ਼ੀ ਰੂਪ ਵੀ ਵੇਖ ਸਕਦੇ ਹੋ।"),
        ("ਕੀ ਲੌਗਇਨ ਜ਼ਰੂਰੀ ਹੈ?",
         "ਨਹੀਂ। ਟੈਸਟ ਤੁਰੰਤ ਸ਼ੁਰੂ ਕਰੋ। Google ਸਾਈਨ-ਇਨ ਸਿਰਫ਼ ਸਕੋਰ, ਬੁੱਕਮਾਰਕ ਅਤੇ ਸਟ੍ਰੀਕ "
         "ਦੂਜੇ ਫ਼ੋਨ/ਕੰਪਿਊਟਰ ਉੱਤੇ ਲਿਜਾਣ ਲਈ ਹੈ।"),
    ]
    crumbs = pa_trail(s, c, chapter_of(s, t)) + [(name, None, None)]

    share_enc_url = quote(url, safe="")
    share_enc_title = quote(f"{name} ਟੈਸਟ - House of Aspirants", safe="")
    share_enc_both = quote(f"{name} ਟੈਸਟ {url}", safe="")
    bottom = [section_wrap(
        section_head("ਇਸ ਟੈਸਟ ਬਾਰੇ", f"{name} ਟੈਸਟ ਬਾਰੇ",
                     "ਸ਼ੁਰੂ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ ਇੱਕ ਨਜ਼ਰ।")
        + "\n" + '        <div class="answer-box">\n'
        + '          <span class="ab-label">ਛੋਟਾ ਜਵਾਬ</span>\n'
        + f"          <p>{esc(answer)}</p>\n        </div>\n"
        + '        <div class="landing-intro" data-landing="intro" lang="pa">\n'
        + join_paras(intro) + "\n        </div>", pad_top=False)]
    bottom.append(section_wrap(
        section_head("ਸਾਂਝਾ ਕਰੋ", f"{name} ਟੈਸਟ ਭੇਜੋ",
                     "ਉਸੇ ਪੇਪਰ ਦੀ ਤਿਆਰੀ ਕਰ ਰਹੇ ਦੋਸਤ ਨੂੰ ਭੇਜੋ।")
        + "\n" + '        <div class="btn-row mt-3">'
        + f'\n          <a class="btn btn-sm btn-soft" href="https://t.me/share/url?url={share_enc_url}&amp;text={share_enc_title}" target="_blank" rel="noopener">✈ Telegram</a>'
        + f'\n          <a class="btn btn-sm btn-soft" href="https://wa.me/?text={share_enc_both}" target="_blank" rel="noopener">📱 WhatsApp</a>'
        + f'\n          <button class="btn btn-sm btn-soft" type="button" data-copy-url="{esc(url)}">🔗 ਲਿੰਕ ਕਾਪੀ ਕਰੋ</button>'
        + "\n        </div>", pad_top=False))
    bottom.append(section_wrap(cta_card(
        "ਸਵਾਲ ਬੈਂਕ", "ਸਾਰੇ ਸਵਾਲ ਉੱਤਰਾਂ ਸਮੇਤ ਪੜ੍ਹੋ",
        f"{name} ਦੇ ਸਾਰੇ {count} ਸਵਾਲ, ਸਹੀ ਉੱਤਰ ਅਤੇ ਵਿਆਖਿਆ ਇੱਕੋ ਪੰਨੇ ਉੱਤੇ।",
        [("ਸਵਾਲ ਬੈਂਕ ਖੋਲ੍ਹੋ", topic_pa_file(sid, tid)),
         ("English MCQs", quiz_file(sid, tid))]
        + ([(f"ਪੂਰਾ ਅਧਿਆਇ: {CATEGORY_PA.get(c['id'], c['name'])}",
             category_pa_file(sid, c["id"]))]
           if c and category_pa_topics(c) else [])
        + [("ਰੋਜ਼ਾਨਾ ਟੈਸਟ", "quiz.html?mode=daily")]), pad_top=False))
    link_record(filename, "quiz-pa", topic_pa_file(sid, tid), "topic-pa", "ਸਵਾਲ ਬੈਂਕ")
    link_record(filename, "quiz-pa", quiz_file(sid, tid), "quiz", en_name)
    bottom.append(curator_box("pa"))
    bottom.append(faq_section("ਸਵਾਲ", f"{name} ਟੈਸਟ - ਆਮ ਸਵਾਲ", "ਇਹ ਸੈੱਟ ਕਿਵੇਂ ਚੱਲਦਾ ਹੈ।",
                              faqs, lang="pa"))

    page_ld = webpage_ld(url, h1, description, f"{url}#breadcrumb",
                         has_part=[{"@id": f"{url}#faq"}])
    page_ld["inLanguage"] = "pa-IN"
    graph = [page_ld, crumb_ld(url, [(l, i) for l, _, i in crumbs]), faq_ld(url, faqs)]
    top_block = (
        '    <div class="container" style="padding-top:18px">\n'
        + crumb_nav([(l, h) for l, h, _ in crumbs])
        + f'\n      <p class="text-sm muted mt-2" lang="pa"><b>ਸਵਾਲ:</b> {count}'
        + f' · <b>ਸਮਾਂ:</b> ਲਗਭਗ {mins} · <b>ਭਾਸ਼ਾ:</b> ਪੰਜਾਬੀ'
        + f' · <b>ਅੱਪਡੇਟ:</b> {esc(updated or "ਅਗਲੀ ਬਿਲਡ")}</p>\n    </div>\n\n')
    page = quiz_shell(
        lang="pa", title=title, description=description, kw=kw, url=url, h1=h1,
        graph=graph, top_block=top_block, bottom=bottom,
        seed={"subject": sid, "topic": tid,
              "category": (c["id"] if c else None), "canonical": url,
              "subjectName": subj_pa},
        alternates=quiz_alternates(sid, tid), questions=qs)
    write_page(filename, page)
    register(filename, url, "quiz-pa", f"{sid}/{tid}", title, description, h1,
             words(" ".join(intro)), {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"quiz-pa  {filename}  {count}q")
    return filename


# ------------------------------------------------- RENAMED PAGES (301) ----
# A set whose id is not already a clean slug used to publish at a URL built
# from the raw id ("quiz-quant-01 - Number System - MCQ - EN - Part 1"). Each
# of those old URLs gets one exact 301 to its clean page in vercel.json - no
# general rule. The builder owns only the entries it lists in
# data/landing-redirects.json; every hand-written redirect stays untouched.
REDIRECTS_FILE = os.path.join(DATA, "landing-redirects.json")
VERCEL_FILE = os.path.join(ROOT, "vercel.json")


def renamed_pairs():
    """[(old_path, new_path)] for every published page whose URL moved."""
    pairs = []
    for s in subjects:
        sid = s["id"]
        for _c, t in live_topics(s):
            tid = str(t["id"])
            if set_slug(tid) == tid:
                continue
            pages = [("quiz", quiz_file), ("topic", topic_file)]
            if topic_pa_variant(t):
                pages += [("pa/quiz", quiz_pa_file), ("pa/topic", topic_pa_file)]
            for old_prefix, new_file in pages:
                pairs.append((f"/{old_prefix}-{sid}-{tid}", "/" + new_file(sid, tid)[:-5]))
    return sorted(pairs)


def write_redirects():
    """Fold the exact old->new 301s into vercel.json. Each old path is listed
    twice - as typed (spaces) and percent-encoded (%20) - so it matches however
    the request spells it."""
    pairs = renamed_pairs()
    entries = []
    for old, new in pairs:
        for src in dict.fromkeys([old, quote(old, safe="/-_.~")]):
            entries.append({"source": src, "destination": new, "statusCode": 301})
    try:
        owned = {e["source"] for e in read_json(REDIRECTS_FILE).get("redirects", [])}
    except (OSError, ValueError):
        owned = set()
    owned |= {e["source"] for e in entries}
    with open(VERCEL_FILE, encoding="utf-8") as fh:
        cfg = json.load(fh)
    kept = [r for r in cfg.get("redirects", []) if r.get("source") not in owned]
    cfg["redirects"] = kept + entries
    with open(VERCEL_FILE, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
    with open(REDIRECTS_FILE, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "$note": "GENERATED by scripts/build_landing_pages.py: the exact 301s it owns in "
                     "vercel.json (old page URL -> clean URL). Do not edit by hand.",
            "redirects": entries}, indent=2, ensure_ascii=False) + "\n")
    info(f"redirects {len(pairs)} renamed page(s) -> {len(entries)} vercel.json 301s")
    return pairs


def first_question(qs):
    """The set's first printable question, or None."""
    return next((q for q in qs if str(q.get("q") or "").strip() and q.get("options")), None)


def quiz_shell(*, lang, title, description, kw, url, h1, graph, top_block, bottom,
               seed, alternates, questions):
    """quiz.html + this page's head, landing sections and seed. The engine is
    untouched; the first question is printed into the question card so the
    served HTML carries real question text in the page's language (quiz.js
    repaints the same card on boot). `lang` = "pa" also adds <base href="/">,
    because the page lives under /pa/ and the template links relatively."""
    src_path = os.path.join(ROOT, "quiz.html")
    with open(src_path, "r", encoding="utf-8") as fh:
        page = fh.read()

    def rep(pattern, replacement, label):
        nonlocal page
        page, n = re.subn(pattern, (lambda _m: replacement), page, count=1, flags=re.S)
        if n != 1:
            raise RuntimeError(f"quiz.html template marker missing: {label}")

    # data-page-lang pins the page to its URL's language (core.js getLang);
    # only a set with both editions has a twin to switch to.
    page_lang = f' data-page-lang="{lang}"' if alternates else ""
    rep(r'<html lang="en" data-theme="light">',
        f'<html lang="{lang}" data-theme="light"{page_lang}>', "html")
    if lang == "pa":
        rep(r'<meta name="viewport" content="[^"]*">',
            '<meta name="viewport" content="width=device-width, initial-scale=1, '
            'viewport-fit=cover">\n  <base href="/">', "viewport")
    rep(r"<title>.*?</title>", f"<title>{esc(title)}</title>", "title")
    rep(r'<meta name="description" content="[^"]*">',
        f'<meta name="description" content="{esc(description)}">', "description")
    rep(r'<meta name="keywords" content="[^"]*">',
        f'<meta name="keywords" content="{esc(kw)}">', "keywords")
    rep(r'<meta property="og:url" content="[^"]*">',
        f'<meta property="og:url" content="{url}">', "og:url")
    rep(r'<meta property="og:title" content="[^"]*">',
        f'<meta property="og:title" content="{esc(title)}">', "og:title")
    rep(r'<meta property="og:description" content="[^"]*">',
        f'<meta property="og:description" content="{esc(description)}">', "og:description")
    rep(r'<meta name="twitter:title" content="[^"]*">',
        f'<meta name="twitter:title" content="{esc(title)}">', "twitter:title")
    rep(r'<meta name="twitter:description" content="[^"]*">',
        f'<meta name="twitter:description" content="{esc(description)}">',
        "twitter:description")
    alt = "".join(f'\n  <link rel="alternate" hreflang="{h}" href="{esc(u_)}">'
                  for h, u_ in alternates)
    rep(r'<link rel="canonical" href="[^"]*">',
        f'<link rel="canonical" href="{url}">{alt}', "canonical")
    if lang == "pa":
        rep(r'<meta property="og:locale" content="en_IN">',
            '<meta property="og:locale" content="pa_IN">', "og:locale")
    og_img = og_image_for(url)
    rep(r'<meta property="og:image" content="[^"]*">',
        f'<meta property="og:image" content="{og_img}">'
        + (OG_SIZE if og_img != OG_DEFAULT else ""), "og:image")
    rep(r'<meta name="twitter:image" content="[^"]*">',
        f'<meta name="twitter:image" content="{og_img}">', "twitter:image")
    rep(r'<h1 class="quiz-title" id="quizTitle">.*?</h1>',
        f'<h1 class="quiz-title" id="quizTitle">{esc(h1)}</h1>', "h1")

    # Question 1, printed in the same markup quiz.js renders, so the crawler
    # reads real question text and the card does not jump when JS repaints it.
    q1 = first_question(questions)
    if q1:
        rep(r'<span id="qCount">.*?</span>',
            f'<span id="qCount">'
            + (f"ਸਵਾਲ 1 / {len(questions)}" if lang == "pa" else f"Question 1 of {len(questions)}")
            + "</span>", "qCount")
        rep(r'<h2 class="q-text" id="qText">.*?</h2>',
            f'<h2 class="q-text" id="qText">{question_html(q1["q"])}</h2>', "qText")
        opts = "".join(
            f'\n              <button class="option" data-opt="{i}" aria-pressed="false">'
            f'<span class="opt-key">{chr(65 + i)}</span><span>{esc(str(o))}</span></button>'
            for i, o in enumerate(q1["options"]))
        rep(r'<div class="options" id="options">.*?</div>',
            f'<div class="options" id="options">{opts}\n            </div>', "options")

    # runtime placeholder stays empty: the static graph above owns the schema
    ld_static = ld_script({"@context": "https://schema.org", "@graph": graph})
    rep(r'<script type="application/ld\+json" id="ldDynamic">.*?</script>',
        ld_static + '\n  <script type="application/ld+json" id="ldDynamic">\n  </script>',
        "ldDynamic")

    rep(r'<main id="main">\n', '<main id="main">\n' + top_block, "main")

    ad_anchor = ('\n    <section class="section" style="padding-top:0">\n'
                 '      <div class="container">\n        <div class="ad-slot">')
    if ad_anchor not in page:
        raise RuntimeError("quiz.html template marker missing: ad slot")
    page = page.replace(ad_anchor, "\n" + "\n".join(bottom) + ad_anchor, 1)

    # Only the four fields quiz.js actually reads (see "0. BOOT" in quiz.js);
    # title/description live in this page's static <head> instead.
    seed_json = json.dumps(seed, ensure_ascii=False)
    seed_block = (
        '  <script>\n'
        '    /* Programmatic SEO landing-page seed, written by '
        'scripts/build_landing_pages.py. quiz.js reads it at boot (see "0. BOOT") so this\n'
        '       page runs as a topic MCQ test with no query string, keeps this page\'s static\n'
        '       metadata, and never re-emits schema over the static graph in the head. */\n'
        f'    window.__HOA_QUIZ_SEED = {seed_json};\n  </script>\n')
    # The tag may carry clean-links.mjs's ?v=<n> asset version.
    m = re.search(r'  <script src="assets/js/quiz\.js(?:\?v=[^"]*)?" defer></script>', page)
    if not m:
        raise RuntimeError("quiz.html template marker missing: quiz.js script tag")
    page = page[:m.start()] + seed_block + page[m.start():]

    if lang == "pa":
        page = localise(page, QUIZ_UI_PA, "quiz.html")
    copy_label = "ਕਾਪੀ ਹੋ ਗਿਆ \\u2713" if lang == "pa" else "Copied \\u2713"
    copy_block = (
        '  <script>\n'
        '    document.querySelectorAll("[data-copy-url]").forEach(function (btn) {\n'
        '      btn.addEventListener("click", function () {\n'
        '        var link = btn.getAttribute("data-copy-url");\n'
        '        if (navigator.clipboard && navigator.clipboard.writeText) {\n'
        '          navigator.clipboard.writeText(link).then(function () {\n'
        f'            btn.textContent = "{copy_label}";\n'
        '          });\n'
        '        }\n'
        '      });\n'
        '    });\n'
        '  </script>\n')
    return page.replace("</body>", copy_block + "</body>", 1)


# ========================================================= MCQ EDITIONS ====
# Every MCQ hub, subject, chapter, set and quiz page exists once per language:
# English at the site root, Punjabi under /pa/ with the same file name. A pair
# links both ways with hreflang en / pa / x-default (x-default = English), each
# page is canonical to itself, and each speaks one language only. A subject or
# set with no Punjabi file is listed in the Punjabi section with an "English
# only" badge that links to its English page - never an empty Punjabi page.
HUB_FILE, HUB_PA_FILE = "expected-mcqs.html", "pa/expected-mcqs.html"
RESULT_PA_FILE = "pa/result.html"
EN_ONLY = '<span class="badge-en-only" lang="pa">English only / ਸਿਰਫ਼ ਅੰਗਰੇਜ਼ੀ</span>'
PA_TAILS = [" Punjab Police, PSSSB ਅਤੇ PPSC ਪ੍ਰੀਖਿਆਵਾਂ ਲਈ ਅਭਿਆਸ, ਲੌਗਇਨ ਦੀ ਲੋੜ ਨਹੀਂ।",
            " Punjab Police, PSSSB ਅਤੇ PPSC ਲਈ ਅਭਿਆਸ।",
            " ਅਭਿਆਸ, ਲੌਗਇਨ ਦੀ ਲੋੜ ਨਹੀਂ।", " ਅਭਿਆਸ ਕਰੋ।"]


def pa_alternates(en_file, pa_file):
    en_url, pa_url = u(en_file), u(pa_file)
    return [("en", en_url), ("pa", pa_url), ("x-default", en_url)]


def pa_desc(base):
    """A Punjabi meta description in the 140-160 window, padded with Punjabi
    tails (fit_desc's own tails are English)."""
    d = " ".join(str(base).split())
    for tail in PA_TAILS:
        if 140 <= len(d + tail) <= 160:
            return d + tail
    fitting = [t for t in PA_TAILS if len(d + t) <= 160]
    return fit_desc(d + (fitting[0] if fitting else ""))


def subject_pa_file(sid):
    return f"pa/subject-{sid}.html"


def chapter_file(sid, chid):
    return f"chapter-{sid}-{chid}.html"


def chapter_pa_file(sid, chid):
    return f"pa/chapter-{sid}-{chid}.html"


def subject_pa_sets(s):
    """Live sets of a subject that ship a Punjabi file."""
    return [(c, t) for c, t in live_topics(s) if topic_pa_variant(t)]


_META = {}


def set_meta(path):
    """Chapter title / number and part from a question file that carries them
    (the {chapter, part, questions} format), else {}."""
    if not path:
        return {}
    if path not in _META:
        try:
            d = read_json(os.path.join(ROOT, path))
        except Exception:
            d = None
        ch = (d.get("chapter") or {}) if isinstance(d, dict) else {}
        _META[path] = ({"chapter": str(ch.get("title") or "").strip(),
                        "num": ch.get("number"), "part": d.get("part")}
                       if isinstance(d, dict) else {})
    return _META[path]


def pa_set_name(sid, t):
    """A set's Gurmukhi name: '<chapter> - ਭਾਗ N' from its Punjabi file when
    the file names its chapter, else the index's Punjabi title."""
    m = set_meta(topic_pa_variant(t))
    if m.get("chapter") and m.get("part"):
        return f'{m["chapter"]} - ਭਾਗ {m["part"]}'
    # Index titles keep an English "Part N" tail; the Punjabi edition says ਭਾਗ.
    return re.sub(r"\bPart\s*(\d+)\s*$", r"ਭਾਗ \1",
                  PA_TITLE.get((sid, t["id"])) or t["name"])


_CH_PART = re.compile(r"[\s_-]*part[\s_-]*\d+\s*$", re.I)
_CH_LANG = re.compile(r"[\s_-]+mcq[\s_-]+(en|pa)\s*$", re.I)
_FLAT = {}


def flat_chapters(s):
    """Chapters of a subject with no category level whose sets have a Punjabi
    edition (quant, reasoning): [{id, en, pa, num, topics}] in syllabus order.
    A chapter is a set's id without its part number and language marker."""
    sid = s["id"]
    if sid in _FLAT:
        return _FLAT[sid]
    out = {}
    if not s.get("categories"):
        for _c, t in live_topics(s):
            if not topic_pa_variant(t):
                continue
            chid = re.sub(r"[^a-z0-9]+", "-",
                          _CH_LANG.sub("", _CH_PART.sub("", str(t["id"]))).lower()).strip("-")
            en = set_meta((t.get("variants") or {}).get("en") or t.get("file", ""))
            pa = set_meta(topic_pa_variant(t))
            fallback = re.sub(r"^\d+\s*", "", chid.replace("-", " ")).title()
            rec = out.setdefault(chid, {
                "id": chid, "en": en.get("chapter") or fallback,
                "pa": pa.get("chapter") or en.get("chapter") or fallback,
                "num": en.get("num"), "topics": []})
            rec["topics"].append(t)
    for rec in out.values():
        rec["topics"].sort(key=lambda t: (set_meta((t.get("variants") or {}).get("en")
                                                  or t.get("file", "")).get("part") or 0,
                                          t["id"]))
    _FLAT[sid] = sorted(out.values(), key=lambda r: (r["num"] or 999, r["en"]))
    return _FLAT[sid]


def chapter_of(s, t):
    return next((ch for ch in flat_chapters(s)
                 if any(x["id"] == t["id"] for x in ch["topics"])), None)


def pa_trail(s, c=None, chapter=None):
    """Breadcrumbs [(label, href, url)] for a Punjabi page: every label in
    Gurmukhi, every link to a Punjabi edition."""
    sid = s["id"]
    out = [("ਹੋਮ", "index.html", f"{BASE}/"),
           ("ਸੰਭਾਵਿਤ MCQs", HUB_PA_FILE, u(HUB_PA_FILE)),
           (SUBJECT_PA.get(sid, s["name"]), subject_pa_file(sid), u(subject_pa_file(sid)))]
    if c and category_pa_topics(c):
        out.append((CATEGORY_PA.get(c["id"], c["name"]), category_pa_file(sid, c["id"]),
                    u(category_pa_file(sid, c["id"]))))
    elif chapter:
        out.append((chapter["pa"], chapter_pa_file(sid, chapter["id"]),
                    u(chapter_pa_file(sid, chapter["id"]))))
    return out


def lang_choice(en_href, pa_href):
    """The "English | ਪੰਜਾਬੀ" choice: links to the two editions. core.js
    remembers a pick and highlights it; nothing ever redirects on it."""
    return ('        <div class="mcq-lang-choice" role="group" aria-label="Language / ਭਾਸ਼ਾ">\n'
            f'          <a href="{esc(en_href)}" hreflang="en" lang="en" data-lang-pick="en">English</a>\n'
            f'          <a href="{esc(pa_href)}" hreflang="pa" lang="pa" data-lang-pick="pa">ਪੰਜਾਬੀ</a>\n'
            '        </div>')


def edition_cards(items):
    """Card grid for the Punjabi section: (title, meta, href, en_only). An
    English-only entry carries the badge and links to the English page."""
    if not items:
        return ""
    out = ['        <div class="grid grid-3">']
    for title, meta, href, en_only in items:
        hl = ' hreflang="en"' if en_only else ""
        badge = EN_ONLY if en_only else ""
        out.append('          <article class="card card-pad">')
        out.append(f'            <h3><a class="ilink" href="{esc(href)}"{hl}>{esc(title)}</a>{badge}</h3>')
        if meta:
            out.append(f'            <p class="text-sm muted">{esc(meta)}</p>')
        out.append("          </article>")
    out.append("        </div>")
    return "\n".join(out)


def pa_set_items(s, sets):
    """Punjabi-section cards for sets: the Punjabi quiz when the set has one,
    else the English quiz with the English-only badge."""
    sid = s["id"]
    items = []
    for t in sets:
        if topic_pa_variant(t):
            items.append((pa_set_name(sid, t), f"{t.get('count', 0)} ਸਵਾਲ",
                          quiz_pa_file(sid, t["id"]), False))
        else:
            items.append((t["name"], f"{t.get('count', 0)} ਸਵਾਲ",
                          quiz_file(sid, t["id"]), True))
    return items


# ------------------------------------------------- CHAPTER BROWSER -----
# The MCQ tab's main view: one card per chapter (a category folder, or a
# derived chapter of a flat subject) in syllabus order, each with its own
# icon and its parts as numbered chips that open the quiz directly. Chapters
# with no published set collapse into one "coming soon" strip at the end.
_ICON_RULES = []
try:
    _ICON_RULES = [(r["icon"], [w.lower() for w in r.get("match", [])])
                   for r in read_json(os.path.join(DATA, "chapter-icons.json")).get("rules", [])]
except Exception as exc:  # optional file: no rules -> subject icon everywhere
    warn(f"chapter-icons.json not read: {exc}")


def chapter_icon(*texts, fallback="📘", explicit=""):
    """Icon for a chapter: an explicit (non-default) icon, else the first rule
    in data/chapter-icons.json with a word matching one of `texts` as a word
    prefix, else `fallback`."""
    if explicit and explicit not in ("📁", "📂"):
        return explicit
    hay = " " + " ".join(re.sub(r"[^a-z0-9]+", " ", str(t).lower()) for t in texts if t) + " "
    for icon, words_ in _ICON_RULES:
        if any(" " + w in hay for w in words_):
            return icon
    return fallback


_SMALL_WORDS = {"and", "of", "the", "in", "to", "a", "an", "for", "on", "its"}


def clean_chapter_name(name):
    """'01   HCF And LCM Of Numbers' -> 'HCF and LCM of Numbers'."""
    n = re.sub(r"^\s*\d{1,3}(?!\d)\s*[-_.:]?\s*(?=\D)", "", str(name)).strip()
    n = re.sub(r"\s{2,}", " ", n)
    out = []
    for i, w in enumerate(n.split(" ")):
        out.append(w.lower() if i and w.lower() in _SMALL_WORDS and not w.isupper() else w)
    return " ".join(out) or str(name)


def lead_num(*texts):
    for t in texts:
        m = re.match(r"\s*(\d{1,3})(?:\s|[-_.:])", str(t or ""))
        if m:
            return int(m.group(1))
    return 0


_PART_NAME = re.compile(r"[\s,–—:-]*(?:MCQs?\b)?[\s–—:-]*(?:Part|ਭਾਗ)\s*(\d+)\s*$", re.I)
_PART_ID = re.compile(r"[\s_-]*part[\s_-]*(\d+)(?:[\s_-].*)?$", re.I)


def part_no(t):
    m = _PART_NAME.search(str(t.get("name", ""))) or _PART_ID.search(str(t.get("id", "")))
    return int(m.group(1)) if m else 0


def base_title(name):
    """A set's name without its part tail: 'Average MCQ – Part 3' -> 'Average'."""
    b = _PART_NAME.sub("", str(name)).strip(" -–—:,")
    b = re.sub(r"\s+MCQs?$", "", b, flags=re.I)
    return clean_chapter_name(b) if b else str(name)


_STUDY_NUMS = None


def study_chapter_num(text):
    """Syllabus number of the Study chapter whose title matches `text`
    (same token rule as subject.js), so unnumbered quiz files follow the
    order the notes already use. 0 when nothing matches well."""
    global _STUDY_NUMS
    stop = {"ji", "and", "the", "of", "in", "a", "an", "to", "mcq", "mcqs"}

    def toks(x):
        x = re.sub(r"^.*/", "", str(x).lower())
        x = re.sub(r"^\s*(chapter|ਅਧਿਆਇ)?\s*\d{1,3}\s*[:.\-–_ ]\s*", "", x)
        return {w for w in re.split(r"[^a-z0-9]+", x) if w and w not in stop}

    if _STUDY_NUMS is None:
        _STUDY_NUMS = []

        def walk(o):
            if isinstance(o, list):
                for x in o:
                    walk(x)
            elif isinstance(o, dict):
                chs = o.get("chapters")
                for c in chs if isinstance(chs, list) else []:
                    if not isinstance(c, dict):
                        continue
                    m = (re.search(r"(?:^|/)\s*(?:chapter|ਅਧਿਆਇ)?\s*(\d{1,3})\b", str(c.get("id")), re.I)
                         or re.match(r"\s*(?:chapter|ਅਧਿਆਇ)?\s*(\d{1,3})\b", str(c.get("name")), re.I))
                    if m:
                        _STUDY_NUMS.append((toks(c.get("id")), int(m.group(1))))
                        _STUDY_NUMS.append((toks(c.get("name")), int(m.group(1))))
                for k, v in o.items():
                    if k != "parts":
                        walk(v)
        try:
            walk(read_json(os.path.join(DATA, "study-manifest.json")))
        except Exception:
            pass
    mine = toks(text)
    best, num = 0.0, 0
    for known, n in _STUDY_NUMS:
        both = len(mine & known)
        if both >= 2:
            score = both / len(mine | known)
            if score > best:
                best, num = score, n
    return num if best >= 0.6 else 0


def topic_groups(topics, lang="en", sid=""):
    """Sets of one chapter grouped by title, parts in order:
    [{"title", "num", "parts": [(n, t)]}] in syllabus order."""
    groups = {}
    for i, t in enumerate(topics):
        if not t.get("available"):
            continue
        key = re.sub(r"[^a-z0-9]+", "-", base_title(t.get("name", "")).lower()).strip("-")
        g = groups.get(key)
        if g is None:
            title = base_title(t.get("name", ""))
            if lang == "pa" and topic_pa_variant(t):
                title = base_title(PA_TITLE.get((sid, t["id"])) or (t.get("titles") or {}).get("pa")
                                   or t.get("name", ""))
            num = lead_num(t.get("id")) or study_chapter_num(_PART_ID.sub("", str(t.get("id"))))
            g = groups[key] = {"title": title, "num": num, "order": i, "parts": []}
        g["parts"].append((part_no(t), t))
    out = list(groups.values())
    for g in out:
        g["parts"].sort(key=lambda p: (p[0] or 999, p[1]["id"]))
    out.sort(key=lambda g: (0 if g["num"] else 1, g["num"], g["order"]))
    return out


def _chip_href(sid, t, lang, to_topic=False):
    if to_topic:
        return topic_file(sid, t["id"])
    if lang == "pa" and topic_pa_variant(t):
        return quiz_pa_file(sid, t["id"])
    return quiz_file(sid, t["id"])


def _chip_list(sid, parts, lang, to_topic=False):
    chips = []
    for n, t in parts:
        pa_ok = lang == "pa" and topic_pa_variant(t)
        href = _chip_href(sid, t, lang, to_topic)
        if n:
            label = f"ਭਾਗ {n}" if lang == "pa" else f"Part {n}"
        else:
            label = "ਸ਼ੁਰੂ ਕਰੋ" if lang == "pa" else "Start"
        q = int(t.get("count") or 0)
        tip = f"{q} ਸਵਾਲ" if lang == "pa" else f"{q} questions"
        hl = ' hreflang="en"' if lang == "pa" and not pa_ok else ""
        chips.append(f'<li><a class="chx-part" href="{esc(href)}"{hl} title="{esc(tip)}">'
                     f'{esc(label)}</a></li>')
    return '<ol class="chx-parts">' + "".join(chips) + "</ol>"


def subject_chapters(s):
    """Chapters of a subject for the browser: [{id, name, name_pa, num, icon,
    href, href_pa, topics}] - category folders, or a flat subject's sets
    grouped by title."""
    sid = s["id"]
    out = []
    cats = s.get("categories", [])
    for i, c in enumerate(cats):
        name = clean_chapter_name(c["name"])
        out.append({
            "id": c["id"], "name": name,
            "name_pa": CATEGORY_PA.get(c["id"], c["name"]),
            "num": lead_num(c["id"], c["name"]), "order": i,
            "icon": chapter_icon(c["id"], c["name"], fallback=s.get("icon") or "📘",
                                 explicit=c.get("icon", "")),
            "href": category_file(sid, c["id"]),
            "href_pa": category_pa_file(sid, c["id"]) if category_pa_topics(c) else "",
            "topics": c.get("topics", [])})
    if not cats:
        fc = {ch["id"]: ch for ch in flat_chapters(s)}
        for i, g in enumerate(topic_groups(s.get("topics", []), sid=sid)):
            ids = {t["id"] for _n, t in g["parts"]}
            ch = next((x for x in fc.values() if ids & {t["id"] for t in x["topics"]}), None)
            out.append({
                "id": g["title"], "name": g["title"], "name_pa": ch["pa"] if ch else g["title"],
                "num": g["num"], "order": i,
                "icon": chapter_icon(g["title"], *[t["id"] for _n, t in g["parts"][:1]],
                                     fallback=s.get("icon") or "📘"),
                "href": chapter_file(sid, ch["id"]) if ch else "",
                "href_pa": chapter_pa_file(sid, ch["id"]) if ch else "",
                "topics": [t for _n, t in g["parts"]]})
    # Numbered chapters in syllabus order; unnumbered keep their config order.
    if out and all(c["num"] for c in out):
        out.sort(key=lambda c: (c["num"], c["order"]))
    return out


def chapter_browser(s, lang="en", src=""):
    """The chapter-wise MCQ browser section for a subject page."""
    sid = s["id"]
    pa = lang == "pa"
    chapters = subject_chapters(s)
    if not chapters:
        return ""
    live, soon = [], []
    for ch in chapters:
        (live if any(t.get("available") for t in ch["topics"]) else soon).append(ch)
    color = s.get("color") or "#4f46e5"
    cards = []
    for ch in live:
        sets = [t for t in ch["topics"] if t.get("available")]
        q = sum(int(t.get("count") or 0) for t in sets)
        title = ch["name_pa"] if pa else ch["name"]
        href = (ch["href_pa"] or ch["href"]) if pa else ch["href"]
        num = ch["num"]
        label = (f"ਅਧਿਆਇ {num:02d}" if pa else f"Chapter {num:02d}") if num else ""
        # Same wording the chapter cards always carried; the parts live on
        # the chapter's own page, not on this card.
        meta = f"{len(sets)} ਸੈੱਟ" if pa else f"{len(sets)} topic sets, {q} questions"
        hl = ' hreflang="en"' if pa and not ch["href_pa"] else ""
        head = f'<a href="{esc(href)}"{hl}>{esc(title)}</a>' if href else esc(title)
        num_html = f'<span class="chx-num">{esc(label)}</span>' if label else ""
        cards.append(
            f'          <article class="chx-card{" chx-link" if href else ""}">\n'
            f'            <header class="chx-head">\n'
            f'              <span class="chx-icon" aria-hidden="true">{esc(ch["icon"])}</span>\n'
            f'              <div class="chx-title">{num_html}'
            f'<h3>{head}</h3><p class="chx-meta">{esc(meta)}</p></div>\n'
            f'              <span class="chx-go" aria-hidden="true">&rarr;</span>\n'
            f'            </header>\n'
            f'          </article>')
        if src and href:
            link_record(src, "subject-pa" if pa else "subject", href,
                        "category-pa" if pa and ch["href_pa"] else "category", title)
    soon_html = ""
    if soon:
        items = []
        for ch in soon:
            title = ch["name_pa"] if pa else ch["name"]
            inner = f'<span aria-hidden="true">{esc(ch["icon"])}</span> {esc(title)}'
            items.append(f'<li><a href="{esc(ch["href"])}">{inner}</a></li>' if ch["href"]
                         else f"<li>{inner}</li>")
            if src and ch["href"]:
                link_record(src, "subject-pa" if pa else "subject", ch["href"], "category", title)
        soon_html = ('        <div class="chx-soon">\n'
                     f'          <span class="chx-soon-head">{"ਜਲਦੀ ਆ ਰਹੇ ਅਧਿਆਇ" if pa else "Coming soon"}'
                     f' <span class="chx-count">{len(soon)}</span></span>\n'
                     f'          <ul>{"".join(items)}</ul>\n'
                     '        </div>')
    n_q = sum(int(t.get("count") or 0) for ch in live for t in ch["topics"] if t.get("available"))
    if pa:
        head = section_head("ਅਧਿਆਇ", f"{SUBJECT_PA.get(sid, s['name'])}: ਅਧਿਆਇ ਅਨੁਸਾਰ",
                            "ਅਧਿਆਇ ਖੋਲ੍ਹੋ ਅਤੇ ਉਸਦੇ ਭਾਗ ਹੱਲ ਕਰੋ।")
    else:
        head = section_head("Structure", f"Inside {s['name']}",
                            "Every lane below is its own page - open one and practise.")
    grid = ('        <div class="chx-grid" style="--chx:' + esc(color) + '">\n'
            + "\n".join(cards) + "\n        </div>") if cards else ""
    return section_wrap(head + "\n" + grid + ("\n" + soon_html if soon_html else ""), pad_top=False)


# ------------------------------------------------- CATEGORY CHAPTERS -----
# A category folder (GK "Culture of Punjab") holds several chapters. Each
# chapter gets one icon card on the category page and a page of its own
# (chapter-<subject>-<category>-<chapter>.html + pa/ twin) that lists the
# chapter's notes parts and its MCQ parts together.
# Study folder -> GK category id, where the two names differ.
STUDY_TO_CATEGORY = {}
_CAT_ICON_POOL = ["📘", "📗", "📙", "📕", "📒", "📓", "📔", "📚", "🗂️", "🧾", "🔖", "🪶",
                  "🏵️", "🎯", "🧭", "🗝️", "💡", "🪔", "🏺", "🗺️"]
_CH_NUM = re.compile(r"(?:^|/)\s*(?:chapter|ਅਧਿਆਇ)?\s*(\d{1,3})(?!\d)", re.I)
_CAT_CH = {}


def _notes_for_category(cid):
    """Study-material items whose folder is this category: {lang: [items]}."""
    try:
        man = read_json(os.path.join(DATA, "content-manifest.json"))
    except Exception:
        return []
    out = []
    for r in man.get("items", []):
        if r.get("collection") != "study-material" or not r.get("file"):
            continue
        folder = str(r.get("studySubcategory") or "") or str(r.get("studySubject") or "")
        folder = STUDY_TO_CATEGORY.get(folder, folder)
        if folder == cid:
            out.append(r)
    return out


def _ch_toks(text):
    text = re.sub(r"^.*/", "", str(text).lower())
    text = re.sub(r"^\s*(chapter|ਅਧਿਆਇ)?\s*\d{1,3}\s*[:.\-–_ ]\s*", "", text)
    stop = {"ji", "and", "the", "of", "in", "a", "an", "to", "notes", "english", "punjabi"}
    return {w for w in re.split(r"[^a-z0-9]+", text) if w and w not in stop}


def _notes_chapter_title(name):
    """'Chapter 3: Literary Awards and Gharanas of Punjab Notes' -> 'Literary
    Awards and Gharanas of Punjab'; same for 'ਅਧਿਆਇ 3: ...'."""
    n = re.sub(r"^\s*(?:chapter|ਅਧਿਆਇ)\s*\d{1,3}\s*[:.\-–]?\s*", "", str(name), flags=re.I)
    n = re.sub(r"\s+notes?(?:\s+(?:english|punjabi))?\s*$", "", n, flags=re.I).strip()
    return clean_chapter_name(n) if n else str(name)


def category_chapters(s, c):
    """Chapters of one category folder: [{id, num, en, pa, icon, topics,
    notes: {"en": [...], "pa": [...]}}] in syllabus order. MCQ sets are grouped
    by title; notes join the chapter with the same number (else the closest
    title)."""
    key = (s["id"], c["id"])
    if key in _CAT_CH:
        return _CAT_CH[key]
    chs = []
    for i, g in enumerate(topic_groups(c.get("topics", []), sid=s["id"])):
        ts = [t for _n, t in g["parts"]]
        pa_g = topic_groups(ts, lang="pa", sid=s["id"])
        chs.append({"num": g["num"], "order": i, "en": g["title"],
                    "pa": pa_g[0]["title"] if pa_g else g["title"],
                    "pa_named": bool(pa_g and re.search(r"[\u0A00-\u0A7F]", pa_g[0]["title"])),
                    "toks": _ch_toks(g["title"]), "topics": ts,
                    "notes": {"en": [], "pa": []}})
    for r in sorted(_notes_for_category(c["id"]), key=lambda r: str(r.get("path", ""))):
        lang = "pa" if str(r.get("studyLanguage") or r.get("language")) == "pa" else "en"
        m = _CH_NUM.search(str(r.get("studyChapter") or "")) or \
            _CH_NUM.search(str(r.get("studyChapterName") or ""))
        num = int(m.group(1)) if m else 0
        toks = _ch_toks(r.get("studyChapter") or r.get("studyChapterName") or "")
        hit = next((ch for ch in chs if num and ch["num"] == num), None)
        if hit is None and toks:
            best = max(chs, key=lambda ch: len(ch["toks"] & toks), default=None)
            if best and len(best["toks"] & toks) >= 2:
                hit = best
        if hit is None:
            title = _notes_chapter_title(r.get("studyChapterName") or "")
            hit = {"num": num, "order": 1000 + len(chs), "en": title, "pa": title,
                   "pa_named": False, "toks": toks, "topics": [],
                   "notes": {"en": [], "pa": []}}
            chs.append(hit)
        if not hit["num"] and num:
            hit["num"] = num
        title = _notes_chapter_title(r.get("studyChapterName") or "")
        if lang == "en" and not hit["topics"] and not hit["notes"]["en"]:
            hit["en"] = title
            hit["toks"] = toks or hit["toks"]
        if lang == "pa" and re.search(r"[਀-੿]", title) and not hit["pa_named"]:
            hit["pa"] = title
            hit["pa_named"] = True
        hit["notes"][lang].append(r)
    chs.sort(key=lambda ch: (0 if ch["num"] else 1, ch["num"], ch["order"]))
    # A folder that is itself one chapter (Quant "Average", a CA month) and
    # carries no notes already is the chapter page - nothing to split.
    if len(chs) < 2 and not any(ch["notes"]["en"] or ch["notes"]["pa"] for ch in chs):
        chs = []
    used, seen = set(), set()
    for i, ch in enumerate(chs, 1):
        base = re.sub(r"[^a-z0-9]+", "-", ch["en"].lower()).strip("-")[:60].strip("-") \
            or f"chapter-{ch['num'] or i:02d}"
        slug = base
        while slug in seen:
            slug = f"{base}-{i}"
        seen.add(slug)
        ch["id"] = f"{c['id']}-{slug}"
        ch["n"] = ch["num"] or i
        icon = chapter_icon(ch["en"], fallback="")
        if not icon or icon in used:
            icon = next((x for x in _CAT_ICON_POOL if x not in used), "📘")
        used.add(icon)
        ch["icon"] = icon
    _CAT_CH[key] = chs
    return chs


def cat_chapter_cards(s, c, lang="en", src=""):
    """Icon card grid of a category's chapters, each linking its chapter page."""
    sid = s["id"]
    pa = lang == "pa"
    cards = []
    for ch in category_chapters(s, c):
        sets = [t for t in ch["topics"] if t.get("available")]
        n_notes = len(ch["notes"]["pa" if pa else "en"]) or \
            len(ch["notes"]["en" if pa else "pa"])
        href = chapter_pa_file(sid, ch["id"]) if pa else chapter_file(sid, ch["id"])
        title = ch["pa"] if pa else ch["en"]
        label = f"ਅਧਿਆਇ {ch['n']:02d}" if pa else f"Chapter {ch['n']:02d}"
        bits = []
        if n_notes:
            bits.append(f"{n_notes} ਨੋਟਸ ਭਾਗ" if pa else
                        f"{n_notes} notes part{'s' if n_notes != 1 else ''}")
        if sets:
            bits.append(f"{len(sets)} MCQ ਭਾਗ" if pa else
                        f"{len(sets)} MCQ part{'s' if len(sets) != 1 else ''}")
        meta = " · ".join(bits)
        cards.append(
            '          <article class="chx-card chx-link">\n'
            '            <header class="chx-head">\n'
            f'              <span class="chx-icon" aria-hidden="true">{esc(ch["icon"])}</span>\n'
            f'              <div class="chx-title"><span class="chx-num">{esc(label)}</span>'
            f'<h3><a href="{esc(href)}">{esc(title)}</a></h3>'
            f'<p class="chx-meta">{esc(meta)}</p></div>\n'
            '              <span class="chx-go" aria-hidden="true">&rarr;</span>\n'
            '            </header>\n'
            '          </article>')
        if src:
            link_record(src, "category-pa" if pa else "category", href,
                        "chapter-pa" if pa else "chapter", title)
    if not cards:
        return ""
    color = s.get("color") or "#4f46e5"
    return ('        <div class="chx-grid" style="--chx:' + esc(color) + '">\n'
            + "\n".join(cards) + "\n        </div>")


def _notes_cards(items, lang_of_page):
    """Notes parts as cards: (title, meta, href, en_only)."""
    out = []
    pa = lang_of_page == "pa"
    order = ["pa", "en"] if pa else ["en", "pa"]
    for lang in order:
        rs = items.get(lang, [])
        for k, r in enumerate(rs, 1):
            part = (f"ਭਾਗ {k}" if pa else f"Part {k}") if len(rs) > 1 else ""
            if lang == "pa":
                title = "ਨੋਟਸ (ਪੰਜਾਬੀ)" if not part else f"ਨੋਟਸ {part} (ਪੰਜਾਬੀ)"
                if not pa:
                    title = f"Notes{(' ' + part) if part else ''} - ਪੰਜਾਬੀ"
            else:
                title = f"Notes{(' ' + part) if part else ''} (English)"
                if pa:
                    title = f"ਨੋਟਸ{(' ' + part) if part else ''} (English)"
            mins = r.get("readingMinutes") or 1
            meta = (f"{mins} ਮਿੰਟ ਪੜ੍ਹਾਈ" if pa else f"{mins} min read")
            if r.get("sizeLabel"):
                meta += f" · PDF {r['sizeLabel']}"
            out.append((title, meta, r["file"], False))
    return out


def build_cat_chapter(s, c, ch, lang):
    """chapter-<subject>-<category>-<chapter>.html and its pa/ twin: one
    chapter of a category folder - its notes parts and its MCQ parts."""
    sid = s["id"]
    pa = lang == "pa"
    filename = chapter_pa_file(sid, ch["id"]) if pa else chapter_file(sid, ch["id"])
    url = u(filename)
    sets = [t for t in ch["topics"] if t.get("available")]
    q_total = sum(int(t.get("count") or 0) for t in sets)
    n_notes = len(ch["notes"]["en"]) + len(ch["notes"]["pa"])
    notes_items = _notes_cards(ch["notes"], lang)
    cat_en = c["name"]
    cat_pa = CATEGORY_PA.get(c["id"], c["name"])
    if pa:
        name = ch["pa"]
        title = fit_title(f"{name} ਨੋਟਸ ਅਤੇ MCQ | {ch['en']} Notes in Punjabi",
                          f"{name} ਨੋਟਸ ਅਤੇ MCQ")
        description = pa_desc(f"{name} ({cat_pa}): ਅਧਿਆਇ {ch['n']} ਦੇ {n_notes} ਨੋਟਸ ਭਾਗ ਅਤੇ "
                              f"{len(sets)} MCQ ਭਾਗ ({q_total} ਸਵਾਲ), ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ।")
        kw = keywords(f"{name} ਨੋਟਸ", f"{ch['en']} notes in Punjabi", f"{name} MCQ",
                      f"{cat_pa} ਨੋਟਸ")
        h1 = f"{name}: ਨੋਟਸ ਅਤੇ MCQ"
        lead = f"{cat_pa} ਦਾ ਅਧਿਆਇ {ch['n']} - ਪਹਿਲਾਂ ਨੋਟਸ ਪੜ੍ਹੋ, ਫਿਰ MCQ ਭਾਗ ਹੱਲ ਕਰੋ।"
        answer = (f"ਇਸ ਪੰਨੇ ਉੱਤੇ {name} ਦੇ ਸਾਰੇ ਨੋਟਸ ਭਾਗ ਅਤੇ MCQ ਭਾਗ ਕ੍ਰਮ ਅਨੁਸਾਰ ਹਨ। "
                  f"ਨੋਟਸ ਆਨਲਾਈਨ ਪੜ੍ਹੋ ਜਾਂ PDF ਡਾਊਨਲੋਡ ਕਰੋ।")
        intro = [f"{name} {cat_pa} ਦਾ ਅਧਿਆਇ {ch['n']} ਹੈ। ਇੱਥੇ ਇਸ ਦੇ {n_notes} ਨੋਟਸ ਭਾਗ"
                 + (f" ਅਤੇ {len(sets)} MCQ ਭਾਗ ({q_total} ਸਵਾਲ)" if sets else "") + " ਹਨ।",
                 "ਪਹਿਲਾਂ ਨੋਟਸ ਪੜ੍ਹੋ, ਫਿਰ ਹਰ MCQ ਭਾਗ ਬਿਨਾਂ ਟਾਈਮਰ ਹੱਲ ਕਰੋ ਅਤੇ ਗਲਤ ਸਵਾਲਾਂ ਦੀ "
                 "ਵਿਆਖਿਆ ਪੜ੍ਹੋ।"]
        notes_head = section_head("ਨੋਟਸ", f"{name}: ਨੋਟਸ ਦੇ ਭਾਗ",
                                  "ਆਨਲਾਈਨ ਪੜ੍ਹੋ ਜਾਂ PDF ਡਾਊਨਲੋਡ ਕਰੋ।")
        mcq_head = section_head("MCQ", f"{name}: MCQ ਭਾਗ", "ਭਾਗ ਖੋਲ੍ਹੋ ਅਤੇ ਤੁਰੰਤ ਸ਼ੁਰੂ ਕਰੋ।")
        mcq_items = pa_set_items(s, sets)
        bank = [((pa_set_name(sid, t) if topic_pa_variant(t) else t["name"]) + " - ਸਵਾਲ ਬੈਂਕ",
                 "", topic_pa_file(sid, t["id"]) if topic_pa_variant(t)
                 else topic_file(sid, t["id"]), not topic_pa_variant(t)) for t in sets]
        bank_head = section_head("ਸਵਾਲ ਬੈਂਕ", "ਉੱਤਰਾਂ ਸਮੇਤ ਸਾਰੇ ਸਵਾਲ",
                                 "ਹਰ ਭਾਗ ਦੇ ਸਾਰੇ ਸਵਾਲ, ਸਹੀ ਉੱਤਰ ਅਤੇ ਵਿਆਖਿਆ।")
        back = section_wrap(cta_card(
            "ਅਧਿਆਇ", f"{cat_pa} ਦੇ ਹੋਰ ਅਧਿਆਇ", "ਸਾਰੇ ਅਧਿਆਇ ਇੱਕ ਥਾਂ ਵੇਖੋ।",
            [(cat_pa, category_pa_file(sid, c["id"]) if category_pa_topics(c)
              else category_file(sid, c["id"])),
             ("English version", chapter_file(sid, ch["id"]))]), pad_top=False)
        faqs = [(f"{name} ਦੇ ਨੋਟਸ ਕਿੱਥੇ ਹਨ?",
                 f"ਇਸੇ ਪੰਨੇ ਉੱਤੇ - {n_notes} ਨੋਟਸ ਭਾਗ, ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ।"),
                (f"{name} ਵਿੱਚ ਕਿੰਨੇ MCQ ਹਨ?",
                 f"{len(sets)} ਭਾਗਾਂ ਵਿੱਚ ਕੁੱਲ {q_total} ਸਵਾਲ ਹਨ।" if sets else
                 "ਇਸ ਅਧਿਆਇ ਦੇ MCQ ਭਾਗ ਜਲਦੀ ਆ ਰਹੇ ਹਨ।")]
        crumbs = pa_trail(s, c) + [(name, None, None)]
        kind, eyebrow = "chapter-pa", f"ਅਧਿਆਇ {ch['n']:02d}"
        faq_t = ("ਸਵਾਲ", "ਆਮ ਸਵਾਲ", f"{name} ਬਾਰੇ।")
    else:
        name = ch["en"]
        title = fit_title(f"{name} Notes and MCQs | {cat_en}", f"{name} Notes and MCQs")
        description = fit_desc(
            f"{name} notes and MCQs ({cat_en}, chapter {ch['n']}): {n_notes} notes parts and "
            f"{len(sets)} MCQ parts with {q_total} questions, in English and Punjabi.")
        kw = keywords(f"{name} notes", f"{name} MCQs", f"{cat_en} notes", f"{s['name']} notes")
        h1 = f"{name}: Notes and MCQs"
        lead = (f"Chapter {ch['n']} of {cat_en} - read the notes first, "
                f"then work through the MCQ parts.")
        answer = (f"Every notes part and every MCQ part of {name} is on this page, in order. "
                  f"Read the notes online or download the PDF, then take the parts.")
        intro = [f"{name} is chapter {ch['n']} of {cat_en} in {s['name']}. It has {n_notes} "
                 f"notes part{'s' if n_notes != 1 else ''}"
                 + (f" and {len(sets)} MCQ parts with {q_total} questions" if sets else "")
                 + ", each in English and Punjabi where the edition exists.",
                 "Read the notes once, run each MCQ part untimed, read the explanation behind "
                 "every miss, then move to the next part."]
        notes_head = section_head("Notes", f"{name}: notes parts",
                                  "Read online or download the PDF.")
        mcq_head = section_head("MCQs", f"{name}: MCQ parts", "Open a part and start straight away.")
        mcq_items = [(t["name"], f"{t.get('count', 0)} MCQs", quiz_file(sid, t["id"]), False)
                     for t in sets]
        bank = [(f"{t['name']} - question bank", "", topic_file(sid, t["id"]), False)
                for t in sets]
        bank_head = section_head("Question bank", "Every question with its answer",
                                 "All questions of each part, with the answer and explanation.")
        back = section_wrap(cta_card(
            "Chapters", f"More chapters in {cat_en}", "See every chapter of this lane.",
            [(cat_en, category_file(sid, c["id"])), ("ਪੰਜਾਬੀ ਵਿੱਚ", chapter_pa_file(sid, ch["id"]))]),
            pad_top=False)
        faqs = [(f"Where are the {name} notes?",
                 f"On this page - {n_notes} notes part{'s' if n_notes != 1 else ''} in English "
                 f"and Punjabi." if n_notes else "The notes for this chapter are being written."),
                (f"How many MCQs are in {name}?",
                 f"{q_total} questions across {len(sets)} parts." if sets else
                 "The MCQ parts of this chapter are being written.")]
        crumbs = [("Home", "index.html", f"{BASE}/"),
                  ("Subjects", "subject.html", f"{BASE}/subject"),
                  (s["name"], subject_file(sid), u(subject_file(sid))),
                  (cat_en, category_file(sid, c["id"]), u(category_file(sid, c["id"]))),
                  (name, None, None)]
        kind, eyebrow = "chapter", f"Chapter {ch['n']:02d}"
        faq_t = ("Questions", "Common questions", f"About {name}.")
    intro_attr = ' lang="pa"' if pa else ""
    intro_html = (f'        <div class="landing-intro" data-landing="intro"{intro_attr}>\n'
                  f'{join_paras(intro)}\n        </div>')
    body = []
    if notes_items:
        body.append(section_wrap(notes_head + "\n" + edition_cards(notes_items)))
    if mcq_items:
        body.append(section_wrap(mcq_head + "\n" + edition_cards(mcq_items),
                                 pad_top=not notes_items))
    body.append(section_wrap(intro_html, pad_top=False))
    if bank:
        body.append(section_wrap(bank_head + "\n" + edition_cards(bank), pad_top=False))
    body.append(back)
    for _n, _m, href, _e in notes_items:
        link_record(filename, kind, href, "study", _n)
    for _n, _m, href, _e in mcq_items + bank:
        link_record(filename, kind, href, "quiz", _n)
    page_ld = webpage_ld(url, h1, description, f"{url}#breadcrumb",
                         has_part=[{"@id": f"{url}#faq"}])
    if pa:
        page_ld["inLanguage"] = "pa-IN"
    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        page_ld, crumb_ld(url, [(l, i) for l, _, i in crumbs]), faq_ld(url, faqs)]})]
    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow=eyebrow, h1=h1, lead=lead,
        answer=answer, body="\n".join(body),
        faq=faq_section(*faq_t, faqs, lang=lang), lang=lang,
        alternates=pa_alternates(chapter_file(sid, ch["id"]), chapter_pa_file(sid, ch["id"])),
        answer_label="ਛੋਟਾ ਜਵਾਬ" if pa else "")
    write_page(filename, html)
    register(filename, url, kind, f"{sid}/{ch['id']}", title, description, h1,
             words(" ".join(intro)), {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"{kind:<8} {filename}  notes={n_notes} parts={len(sets)}")
    return filename


# ------------------------------------------------------ PUNJABI SUBJECT ----
def build_subject_pa(s):
    """pa/subject-<id>.html - the Punjabi edition of a subject page."""
    sid = s["id"]
    filename = subject_pa_file(sid)
    url = u(filename)
    subj_pa = SUBJECT_PA.get(sid, s["name"])
    live = [t for _c, t in live_topics(s)]
    pa_sets = subject_pa_sets(s)
    q_total = sum(int(t.get("count") or 0) for _c, t in pa_sets)

    title = fit_title(f"{subj_pa} MCQ ਪੰਜਾਬੀ ਵਿੱਚ | {s['name']} MCQ in Punjabi",
                      f"{subj_pa} MCQ ਪੰਜਾਬੀ ਵਿੱਚ")
    description = pa_desc(f"{subj_pa} ਦੇ {len(pa_sets)} MCQ ਸੈੱਟ ਪੰਜਾਬੀ ਵਿੱਚ, ਕੁੱਲ {q_total} "
                          f"ਸਵਾਲ, ਹਰ ਉੱਤਰ ਦੀ ਵਿਆਖਿਆ ਨਾਲ।")
    kw = keywords(f"{subj_pa} MCQ", f"{s['name']} MCQ in Punjabi", f"{subj_pa} ਸਵਾਲ",
                  "ਪੰਜਾਬੀ ਵਿੱਚ MCQ")
    h1 = f"{subj_pa} MCQ ਪੰਜਾਬੀ ਵਿੱਚ"
    lead = f"{subj_pa} ਦੇ ਸਾਰੇ ਪੰਜਾਬੀ ਸੈੱਟ ਇੱਕੋ ਥਾਂ - {len(pa_sets)} ਸੈੱਟ, {q_total} ਸਵਾਲ।"
    answer = (f"ਹੇਠਾਂ {subj_pa} ਦੇ ਅਧਿਆਇ ਅਤੇ ਸੈੱਟ ਹਨ। ਹਰ ਸੈੱਟ ਬਿਨਾਂ ਟਾਈਮਰ ਹੈ, ਹਰ ਸਵਾਲ "
              f"ਦੇ ਚਾਰ ਵਿਕਲਪ ਹਨ ਅਤੇ ਉੱਤਰ ਚੁਣਦੇ ਹੀ ਵਿਆਖਿਆ ਦਿਸਦੀ ਹੈ।")
    intro = [f"ਇਸ ਪੰਨੇ ਉੱਤੇ {subj_pa} ਦੇ ਸਾਰੇ ਪ੍ਰਕਾਸ਼ਿਤ MCQ ਸੈੱਟ ਪੰਜਾਬੀ ਵਿੱਚ ਹਨ। ਹਰ ਸੈੱਟ "
             f"ਦਾ ਅੰਗਰੇਜ਼ੀ ਰੂਪ ਵੀ ਹੈ - ਉਹੀ ਸਵਾਲ, ਉਹੀ ਕ੍ਰਮ - ਅਤੇ ਹਰ ਸਵਾਲ ਹੇਠਾਂ \"Show in "
             f"English\" ਨਾਲ ਉਸਦਾ ਅੰਗਰੇਜ਼ੀ ਰੂਪ ਵੇਖ ਸਕਦੇ ਹੋ।",
             f"ਸ਼ੁਰੂ ਕਰਨ ਲਈ ਕੋਈ ਅਧਿਆਇ ਖੋਲ੍ਹੋ, ਪਹਿਲਾ ਭਾਗ ਹੱਲ ਕਰੋ ਅਤੇ {SITE_PASS}% ਤੋਂ ਘੱਟ "
             f"ਅੰਕ ਆਉਣ ਉੱਤੇ ਵਿਆਖਿਆਵਾਂ ਪੜ੍ਹ ਕੇ ਸੈੱਟ ਦੁਬਾਰਾ ਕਰੋ।"]
    intro_html = (f'        <div class="landing-intro" data-landing="intro" lang="pa">\n'
                  f'{join_paras(intro)}\n        </div>')
    facts = facts_grid([("ਸੈੱਟ", str(len(pa_sets))), ("ਸਵਾਲ", str(q_total)),
                        ("ਭਾਸ਼ਾ", "ਪੰਜਾਬੀ + English")])

    intro_sec = section_wrap(section_head("ਜਾਣ-ਪਛਾਣ", f"{subj_pa} ਬਾਰੇ", "ਸ਼ੁਰੂ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ।")
                             + "\n" + intro_html)
    browser = chapter_browser(s, "pa", filename)
    body = [section_wrap(lang_choice(subject_file(sid), filename), pad_top=False)]
    if browser:
        body.append(browser)
    body.append(intro_sec)
    # Chapters: the category lanes, or the derived chapters of a flat subject.
    ch_items = []
    for c in s.get("categories", []):
        sets = [t for t in c.get("topics", []) if t.get("available")]
        if not sets:
            continue
        if category_pa_topics(c):
            ch_items.append((CATEGORY_PA.get(c["id"], c["name"]), f"{len(sets)} ਸੈੱਟ",
                             category_pa_file(sid, c["id"]), False))
        else:
            ch_items.append((CATEGORY_PA.get(c["id"], c["name"]), f"{len(sets)} ਸੈੱਟ",
                             category_file(sid, c["id"]), True))
    for ch in flat_chapters(s):
        ch_items.append((ch["pa"], f"{len(ch['topics'])} ਭਾਗ",
                         chapter_pa_file(sid, ch["id"]), False))
    if ch_items and not browser:
        body.append(section_wrap(section_head("ਅਧਿਆਇ", f"{subj_pa}: ਅਧਿਆਇ ਅਨੁਸਾਰ",
                                              "ਅਧਿਆਇ ਖੋਲ੍ਹੋ ਅਤੇ ਉਸਦੇ ਭਾਗ ਹੱਲ ਕਰੋ।")
                                 + "\n" + edition_cards(ch_items)))
        for _n, _m, href, _e in ch_items:
            link_record(filename, "subject-pa", href, "category-pa", _n)
    set_items = [] if browser else pa_set_items(s, live)
    if set_items:
      body.append(section_wrap(section_head("ਸੈੱਟ", f"{subj_pa}: ਸਾਰੇ ਸੈੱਟ",
                                          "ਸੈੱਟ ਖੋਲ੍ਹੋ ਅਤੇ ਤੁਰੰਤ ਸ਼ੁਰੂ ਕਰੋ।")
                             + "\n" + edition_cards(set_items)))
    for _n, _m, href, _e in set_items:
        link_record(filename, "subject-pa", href, "quiz", _n)
    body.append(curator_box("pa"))

    faqs = [(f"{subj_pa} ਦੇ ਕਿੰਨੇ ਪੰਜਾਬੀ ਸੈੱਟ ਹਨ?",
             f"ਇਸ ਵੇਲੇ {len(pa_sets)} ਸੈੱਟ ਅਤੇ ਕੁੱਲ {q_total} ਸਵਾਲ ਪੰਜਾਬੀ ਵਿੱਚ ਹਨ। ਨਵਾਂ ਸੈੱਟ "
             f"ਛਪਦੇ ਹੀ ਇੱਥੇ ਜੁੜ ਜਾਂਦਾ ਹੈ।"),
            ("ਕੀ ਇਹ ਸੈੱਟ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਵੀ ਹਨ?",
             "ਹਾਂ। ਉੱਪਰ English ਚੁਣੋ, ਜਾਂ ਕਿਸੇ ਵੀ ਸਵਾਲ ਹੇਠਾਂ \"Show in English\" ਦਬਾਓ।"),
            ("ਕੀ ਲੌਗਇਨ ਜ਼ਰੂਰੀ ਹੈ?",
             "ਨਹੀਂ। ਹਰ ਸੈੱਟ ਤੁਰੰਤ ਸ਼ੁਰੂ ਹੁੰਦਾ ਹੈ।")]
    crumbs = pa_trail(s)
    page_ld = webpage_ld(url, h1, description, f"{url}#breadcrumb",
                         has_part=[{"@id": f"{url}#faq"}])
    page_ld["inLanguage"] = "pa-IN"
    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        page_ld, crumb_ld(url, [(l, i) for l, _, i in crumbs]), faq_ld(url, faqs)]})]
    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="ਪੰਜਾਬੀ MCQ", h1=h1, lead=lead,
        answer=answer, facts=facts, body="\n".join(b for b in body if b),
        faq=faq_section("ਸਵਾਲ", "ਆਮ ਸਵਾਲ", f"{subj_pa} ਬਾਰੇ।", faqs, lang="pa"),
        lang="pa", alternates=pa_alternates(subject_file(sid), filename),
        answer_label="ਛੋਟਾ ਜਵਾਬ")
    write_page(filename, html)
    register(filename, url, "subject-pa", sid, title, description, h1,
             words(" ".join(intro)), {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"subject-pa {filename}  {len(pa_sets)} sets")
    return filename


# ------------------------------------------------------- CHAPTER PAGES -----
def build_chapter(s, ch, lang):
    """chapter-<subject>-<chapter>.html and its pa/ twin: one chapter of a flat
    subject (quant, reasoning), its parts in order, in one language."""
    sid = s["id"]
    pa = lang == "pa"
    filename = chapter_pa_file(sid, ch["id"]) if pa else chapter_file(sid, ch["id"])
    url = u(filename)
    sets = ch["topics"]
    q_total = sum(int(t.get("count") or 0) for t in sets)
    if pa:
        subj = SUBJECT_PA.get(sid, s["name"])
        name = ch["pa"]
        title = fit_title(f"{name} MCQ ਪੰਜਾਬੀ ਵਿੱਚ | {ch['en']} MCQ in Punjabi",
                          f"{name} MCQ ਪੰਜਾਬੀ ਵਿੱਚ")
        description = pa_desc(f"{name} ({subj}) ਦੇ {len(sets)} ਭਾਗ, ਕੁੱਲ {q_total} MCQ "
                              f"ਪੰਜਾਬੀ ਵਿੱਚ, ਹਰ ਉੱਤਰ ਦੀ ਵਿਆਖਿਆ ਨਾਲ।")
        kw = keywords(f"{name} MCQ", f"{ch['en']} MCQ in Punjabi", f"{subj} MCQ ਪੰਜਾਬੀ")
        h1 = f"{name} MCQ ਪੰਜਾਬੀ ਵਿੱਚ"
        lead = f"{subj} ਦਾ ਅਧਿਆਇ - {len(sets)} ਭਾਗ, {q_total} ਸਵਾਲ।"
        answer = (f"{name} ਦੇ ਭਾਗ ਹੇਠਾਂ ਕ੍ਰਮ ਅਨੁਸਾਰ ਹਨ। ਭਾਗ 1 ਤੋਂ ਸ਼ੁਰੂ ਕਰੋ; ਹਰ ਭਾਗ ਦਾ "
                  f"ਅੰਗਰੇਜ਼ੀ ਰੂਪ ਵੀ ਹੈ।")
        intro = [f"{name} {subj} ਦਾ ਅਧਿਆਇ ਹੈ। ਇਸ ਦੇ {len(sets)} ਭਾਗਾਂ ਵਿੱਚ ਕੁੱਲ {q_total} "
                 f"ਸਵਾਲ ਹਨ, ਹਰ ਇੱਕ ਦੀ ਵਿਆਖਿਆ ਨਾਲ।",
                 "ਹਰ ਭਾਗ ਪਹਿਲਾਂ ਬਿਨਾਂ ਟਾਈਮਰ ਹੱਲ ਕਰੋ, ਗਲਤ ਸਵਾਲਾਂ ਦੀ ਵਿਆਖਿਆ ਪੜ੍ਹੋ ਅਤੇ ਫਿਰ "
                 "ਅਗਲਾ ਭਾਗ ਖੋਲ੍ਹੋ।"]
        items = [(pa_set_name(sid, t), f"{t.get('count', 0)} ਸਵਾਲ",
                  quiz_pa_file(sid, t["id"]), False) for t in sets]
        crumbs = pa_trail(s) + [(name, None, None)]
        sec = section_head("ਭਾਗ", f"{name}: ਸਾਰੇ ਭਾਗ", "ਭਾਗ ਖੋਲ੍ਹੋ ਅਤੇ ਤੁਰੰਤ ਸ਼ੁਰੂ ਕਰੋ।")
        bank = [(f"{pa_set_name(sid, t)} - ਸਵਾਲ ਬੈਂਕ", "", topic_pa_file(sid, t["id"]), False)
                for t in sets]
        bank_head = section_head("ਸਵਾਲ ਬੈਂਕ", "ਉੱਤਰਾਂ ਸਮੇਤ ਸਾਰੇ ਸਵਾਲ",
                                 "ਹਰ ਭਾਗ ਦੇ ਸਾਰੇ ਸਵਾਲ, ਸਹੀ ਉੱਤਰ ਅਤੇ ਵਿਆਖਿਆ।")
        faqs = [(f"{name} ਵਿੱਚ ਕਿੰਨੇ ਸਵਾਲ ਹਨ?",
                 f"{len(sets)} ਭਾਗਾਂ ਵਿੱਚ ਕੁੱਲ {q_total} ਸਵਾਲ ਹਨ।"),
                ("ਕੀ ਇਹ ਅਧਿਆਇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਵੀ ਹੈ?",
                 "ਹਾਂ - ਉੱਪਰ ਮੀਨੂ ਵਿੱਚ English ਚੁਣੋ, ਉਹੀ ਭਾਗ ਅਤੇ ਉਹੀ ਸਵਾਲ ਖੁੱਲ੍ਹਣਗੇ।")]
        kind, eyebrow, faq_t = "chapter-pa", "ਪੰਜਾਬੀ MCQ", ("ਸਵਾਲ", "ਆਮ ਸਵਾਲ", f"{name} ਬਾਰੇ।")
    else:
        name = ch["en"]
        title = fit_title(f"{name} MCQs: {s['name']} Chapter Practice",
                          f"{name} MCQs - {s['name']}")
        description = fit_desc(
            f"{name} MCQs from {s['name']}: {len(sets)} parts, {q_total} questions with an "
            f"explanation for every answer. Chapter practice for Punjab exams.")
        kw = keywords(f"{name} MCQs", f"{name} questions", f"{s['name']} MCQs")
        h1 = f"{name} MCQs"
        lead = f"A {s['name']} chapter - {len(sets)} parts, {q_total} questions."
        answer = (f"The parts of {name} are listed below in order. Start with Part 1; "
                  f"every part also has a Punjabi edition.")
        intro = [f"{name} is a {s['name']} chapter split into {len(sets)} parts with "
                 f"{q_total} questions in all, each with a written explanation.",
                 "Run each part untimed, read the explanation behind every miss, then move "
                 "to the next part."]
        items = [(t["name"], f"{t.get('count', 0)} MCQs", quiz_file(sid, t["id"]), False)
                 for t in sets]
        crumbs = [("Home", "index.html", f"{BASE}/"),
                  ("Expected MCQs", HUB_FILE, u(HUB_FILE)),
                  (s["name"], subject_file(sid), u(subject_file(sid))), (name, None, None)]
        sec = section_head("Parts", f"{name}: every part", "Open a part and start straight away.")
        bank = [(f"{t['name']} - question bank", "", topic_file(sid, t["id"]), False)
                for t in sets]
        bank_head = section_head("Question bank", "Every question with its answer",
                                 "All questions of each part, with the answer and explanation.")
        faqs = [(f"How many questions are in {name}?",
                 f"{q_total} questions across {len(sets)} parts."),
                (f"Is {name} available in Punjabi?",
                 "Yes - pick ਪੰਜਾਬੀ in the menu above for the same parts and questions.")]
        kind, eyebrow, faq_t = "chapter", "Chapter", ("Questions", "Common questions",
                                                      f"About {name}.")
    intro_attr = ' lang="pa"' if pa else ""
    intro_html = (f'        <div class="landing-intro" data-landing="intro"{intro_attr}>\n'
                  f'{join_paras(intro)}\n        </div>')
    body = [section_wrap(sec + "\n" + edition_cards(items)),
            section_wrap(intro_html, pad_top=False),
            section_wrap(bank_head + "\n" + edition_cards(bank), pad_top=False)]
    for _n, _m, href, _e in items + bank:
        link_record(filename, kind, href, "quiz", _n)
    page_ld = webpage_ld(url, h1, description, f"{url}#breadcrumb",
                         has_part=[{"@id": f"{url}#faq"}])
    if pa:
        page_ld["inLanguage"] = "pa-IN"
    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        page_ld, crumb_ld(url, [(l, i) for l, _, i in crumbs]), faq_ld(url, faqs)]})]
    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow=eyebrow, h1=h1, lead=lead,
        answer=answer, body="\n".join(body),
        faq=faq_section(*faq_t, faqs, lang=lang), lang=lang,
        alternates=pa_alternates(chapter_file(sid, ch["id"]), chapter_pa_file(sid, ch["id"])),
        answer_label="ਛੋਟਾ ਜਵਾਬ" if pa else "")
    write_page(filename, html)
    register(filename, url, kind, f"{sid}/{ch['id']}", title, description, h1,
             words(" ".join(intro)), {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"{kind:<8} {filename}  {len(sets)} parts")
    return filename


# ------------------------------------------------------------ PUNJABI HUB --
def build_hub_pa():
    """pa/expected-mcqs.html - the Punjabi MCQ hub. English-only subjects are
    listed with a badge and link to their English page."""
    filename = HUB_PA_FILE
    url = u(filename)
    subj_items, set_pool = [], []
    for s in subjects:
        live = [t for _c, t in live_topics(s)]
        if not live:
            continue
        pa_sets = subject_pa_sets(s)
        if pa_sets:
            subj_items.append((SUBJECT_PA.get(s["id"], s["name"]), f"{len(pa_sets)} ਸੈੱਟ",
                               subject_pa_file(s["id"]), False))
            set_pool += [(s, t) for _c, t in pa_sets]
        else:
            subj_items.append((SUBJECT_PA.get(s["id"], s["name"]), f"{len(live)} ਸੈੱਟ",
                               subject_file(s["id"]), True))
    set_pool.sort(key=lambda st: st[1].get("updatedAt") or 0, reverse=True)
    n_sets = len(set_pool)
    q_total = sum(int(t.get("count") or 0) for _s, t in set_pool)
    title = "ਸੰਭਾਵਿਤ MCQs ਪੰਜਾਬੀ ਵਿੱਚ | Expected MCQs in Punjabi"
    description = pa_desc(f"ਪੰਜਾਬ ਦੀਆਂ ਪ੍ਰੀਖਿਆਵਾਂ ਲਈ ਸੰਭਾਵਿਤ MCQs ਪੰਜਾਬੀ ਵਿੱਚ: {n_sets} ਸੈੱਟ, "
                          f"{q_total} ਸਵਾਲ, ਹਰ ਉੱਤਰ ਦੀ ਵਿਆਖਿਆ ਨਾਲ।")
    kw = keywords("ਸੰਭਾਵਿਤ MCQs", "Expected MCQs in Punjabi", "ਪੰਜਾਬੀ ਵਿੱਚ MCQ",
                  "Punjab exam MCQs Punjabi")
    h1 = "ਸੰਭਾਵਿਤ MCQs ਪੰਜਾਬੀ ਵਿੱਚ"
    lead = f"ਵਿਸ਼ਾ ਚੁਣੋ, ਅਧਿਆਇ ਖੋਲ੍ਹੋ, ਅਭਿਆਸ ਸ਼ੁਰੂ ਕਰੋ - {n_sets} ਸੈੱਟ, {q_total} ਸਵਾਲ।"
    answer = ("ਹਰ ਸੈੱਟ ਪੰਜਾਬ ਦੀਆਂ ਸਰਕਾਰੀ ਪ੍ਰੀਖਿਆਵਾਂ ਦੇ ਪੈਟਰਨ ਉੱਤੇ ਹੈ: ਚਾਰ ਵਿਕਲਪ, ਇੱਕ ਸਹੀ "
              "ਉੱਤਰ ਅਤੇ ਹਰ ਉੱਤਰ ਦੀ ਵਿਆਖਿਆ। ਹਰ ਸੈੱਟ ਦਾ ਅੰਗਰੇਜ਼ੀ ਰੂਪ ਵੀ ਹੈ।")
    body = [section_wrap(lang_choice(HUB_FILE, filename) + "\n"
                         + section_head("ਵਿਸ਼ੇ", "ਵਿਸ਼ਾ ਚੁਣੋ",
                                        "ਜਿਨ੍ਹਾਂ ਵਿਸ਼ਿਆਂ ਦੇ ਸੈੱਟ ਹਾਲੇ ਸਿਰਫ਼ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਹਨ, "
                                        "ਉਹ ਅੰਗਰੇਜ਼ੀ ਪੰਨੇ ਉੱਤੇ ਖੁੱਲ੍ਹਦੇ ਹਨ।")
                         + "\n" + edition_cards(subj_items))]
    newest = [(pa_set_name(s["id"], t), f"{SUBJECT_PA.get(s['id'], s['name'])} · "
               f"{t.get('count', 0)} ਸਵਾਲ", quiz_pa_file(s["id"], t["id"]), False)
              for s, t in set_pool[:24]]
    body.append(section_wrap(section_head("ਨਵੇਂ ਸੈੱਟ", "ਨਵੇਂ ਪ੍ਰਕਾਸ਼ਿਤ ਸੈੱਟ",
                                          "ਸਭ ਤੋਂ ਨਵੇਂ ਪਹਿਲਾਂ।")
                             + "\n" + edition_cards(newest), pad_top=False))
    for _n, _m, href, _e in subj_items + newest:
        link_record(filename, "hub-pa", href, "subject-pa", _n)
    faqs = [("ਕੀ ਇਹ MCQs ਲਈ ਲੌਗਇਨ ਜ਼ਰੂਰੀ ਹੈ?",
             "ਨਹੀਂ। ਹਰ ਸੈੱਟ ਲੌਗਇਨ ਤੋਂ ਬਿਨਾਂ ਤੁਰੰਤ ਸ਼ੁਰੂ ਹੁੰਦਾ ਹੈ।"),
            ("ਕੀ ਹਰ ਸੈੱਟ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਵੀ ਹੈ?",
             "ਹਾਂ। ਉੱਪਰ English ਚੁਣੋ; ਹਰ ਸਵਾਲ ਹੇਠਾਂ \"Show in English\" ਨਾਲ ਉਸਦਾ ਅੰਗਰੇਜ਼ੀ "
             "ਰੂਪ ਵੀ ਵੇਖ ਸਕਦੇ ਹੋ।"),
            ("ਮੇਰੀ ਤਰੱਕੀ ਭਾਸ਼ਾ ਬਦਲਣ ਨਾਲ ਮਿਟ ਤਾਂ ਨਹੀਂ ਜਾਵੇਗੀ?",
             "ਨਹੀਂ। ਉੱਤਰ, ਬੁੱਕਮਾਰਕ ਅਤੇ ਸਕੋਰ ਸੈੱਟ ਨਾਲ ਜੁੜੇ ਹਨ, ਭਾਸ਼ਾ ਨਾਲ ਨਹੀਂ - ਦੋਵਾਂ ਭਾਸ਼ਾਵਾਂ "
             "ਵਿੱਚ ਉਹੀ ਰਹਿੰਦੇ ਹਨ।")]
    crumbs = [("ਹੋਮ", "index.html", f"{BASE}/"), ("ਸੰਭਾਵਿਤ MCQs", None, None)]
    page_ld = webpage_ld(url, h1, description, f"{url}#breadcrumb",
                         has_part=[{"@id": f"{url}#faq"}])
    page_ld["inLanguage"] = "pa-IN"
    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        page_ld, crumb_ld(url, [(l, i) for l, _, i in crumbs]), faq_ld(url, faqs)]})]
    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="ਅਭਿਆਸ", h1=h1, lead=lead,
        answer=answer, body="\n".join(body),
        faq=faq_section("ਸਵਾਲ", "ਆਮ ਸਵਾਲ", "ਪੰਜਾਬੀ MCQs ਬਾਰੇ।", faqs, lang="pa"),
        lang="pa", alternates=pa_alternates(HUB_FILE, filename), answer_label="ਛੋਟਾ ਜਵਾਬ")
    write_page(filename, html)
    register(filename, url, "hub-pa", "expected-mcqs", title, description, h1, 0,
             {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"hub-pa   {filename}  {n_sets} sets")
    return filename


# ------------------------------------------------------- PUNJABI RESULTS ---
# quiz.html's static copy, in Punjabi (the controls quiz.js does not redraw).
QUIZ_UI_PA = [
    ('aria-label="Question timer"', 'aria-label="ਸਵਾਲ ਦਾ ਸਮਾਂ"'),
    ('aria-label="Overall timer"', 'aria-label="ਕੁੱਲ ਸਮਾਂ"'),
    ('id="btnRemaining" type="button">⏳ 0 left</button>',
     'id="btnRemaining" type="button">⏳ 0 ਬਾਕੀ</button>'),
    ('id="btnSubmit">📤 Submit</button>', 'id="btnSubmit">📤 ਜਮ੍ਹਾਂ ਕਰੋ</button>'),
    ('<span id="progressText">0 of 0 answered (0%)</span>',
     '<span id="progressText">0 ਵਿੱਚੋਂ 0 ਹੱਲ ਕੀਤੇ (0%)</span>'),
    ('id="btnPrev">← Previous</button>', 'id="btnPrev">← ਪਿਛਲਾ</button>'),
    ('id="btnSkip">Skip ⏭</button>', 'id="btnSkip">ਛੱਡੋ ⏭</button>'),
    ('id="btnMark">📌 Mark for Review</button>', 'id="btnMark">📌 ਰਿਵਿਊ ਲਈ ਨਿਸ਼ਾਨ</button>'),
    ('id="btnBookmark">☆ Bookmark</button>', 'id="btnBookmark">☆ ਬੁੱਕਮਾਰਕ</button>'),
    ('id="btnNext">Next →</button>', 'id="btnNext">ਅਗਲਾ →</button>'),
    ("Keyboard: <b>←</b>/<b>→</b> navigate · <b>1–4</b> answer · <b>M</b> mark ·\n"
     "            <b>S</b> skip · <b>Enter</b> submit (once all are answered) · answers auto-save.",
     "ਕੀਬੋਰਡ: <b>←</b>/<b>→</b> ਅੱਗੇ-ਪਿੱਛੇ · <b>1–4</b> ਉੱਤਰ · <b>M</b> ਨਿਸ਼ਾਨ ·\n"
     "            <b>S</b> ਛੱਡੋ · <b>Enter</b> ਜਮ੍ਹਾਂ (ਸਾਰੇ ਹੱਲ ਹੋਣ ਉੱਤੇ) · ਉੱਤਰ ਆਪਣੇ ਆਪ ਸੇਵ ਹੁੰਦੇ ਹਨ।"),
    ("<h3>Question Palette</h3>", "<h3>ਸਵਾਲਾਂ ਦੀ ਪੈਲੇਟ</h3>"),
    ('<span class="sw ok"></span> Answered</li>', '<span class="sw ok"></span> ਹੱਲ ਕੀਤਾ</li>'),
    ('<span class="sw bad"></span> Wrong answer</li>', '<span class="sw bad"></span> ਗਲਤ ਉੱਤਰ</li>'),
    ('<span class="sw no"></span> Not answered</li>', '<span class="sw no"></span> ਹੱਲ ਨਹੀਂ ਕੀਤਾ</li>'),
    ('<span class="sw mk"></span> Marked for review</li>',
     '<span class="sw mk"></span> ਰਿਵਿਊ ਲਈ ਨਿਸ਼ਾਨ</li>'),
    ('<span class="sw vs"></span> Visited / skipped</li>',
     '<span class="sw vs"></span> ਵੇਖਿਆ / ਛੱਡਿਆ</li>'),
    ('id="resumeReset">↺ Restart set</button>', 'id="resumeReset">↺ ਸੈੱਟ ਦੁਬਾਰਾ ਸ਼ੁਰੂ ਕਰੋ</button>'),
    ("<p>Daily PDFs, current affairs & exam updates.</p>",
     "<p>ਰੋਜ਼ਾਨਾ PDF, ਕਰੰਟ ਅਫੇਅਰਜ਼ ਅਤੇ ਪ੍ਰੀਖਿਆ ਅਪਡੇਟ।</p>"),
    ('rel="noopener">Join Telegram</a>', 'rel="noopener">ਟੈਲੀਗ੍ਰਾਮ ਵਿੱਚ ਸ਼ਾਮਲ ਹੋਵੋ</a>'),
    ('<div class="ad-label">Advertisement</div>', '<div class="ad-label">ਇਸ਼ਤਿਹਾਰ</div>'),
    ("Non-intrusive banner space below the set area.", "ਸਪਾਂਸਰ ਥਾਂ।"),
    ('<span class="eyebrow">Keep Practising</span>', '<span class="eyebrow">ਅਭਿਆਸ ਜਾਰੀ ਰੱਖੋ</span>'),
    (">More ways to practise</h2>", ">ਅਭਿਆਸ ਦੇ ਹੋਰ ਤਰੀਕੇ</h2>"),
    (">📅 Daily Expected MCQs</a>", ">📅 ਰੋਜ਼ਾਨਾ ਸੰਭਾਵਿਤ MCQs</a>"),
    (">🧪 Mock Tests</a>", ">🧪 ਮੌਕ ਟੈਸਟ</a>"),
    (">Previous Year Questions</a>", ">ਪਿਛਲੇ ਸਾਲਾਂ ਦੇ ਸਵਾਲ</a>"),
    ('href="expected-mcqs">Expected MCQs</a>',
     'href="pa/expected-mcqs">ਸੰਭਾਵਿਤ MCQs</a>'),
    (">📌 Punjab GK</a>", ">📌 ਪੰਜਾਬ ਜੀਕੇ</a>"),
    (">📚 Study Guides</a>", ">📚 ਅਧਿਐਨ ਗਾਈਡ</a>"),
    (">🏆 Leaderboard</a>", ">🏆 ਲੀਡਰਬੋਰਡ</a>"),
    (">★ Bookmarks</a>", ">★ ਬੁੱਕਮਾਰਕ</a>"),
]


# result.html's static copy, in Punjabi. result.js writes the rest (score,
# stats, review) in the language of the edition being viewed.
RESULT_UI_PA = [
    ("<title>MCQ Result, Score Card &amp; Answer Review | House of Aspirants</title>",
     "<title>MCQ ਨਤੀਜਾ, ਸਕੋਰ ਕਾਰਡ ਅਤੇ ਉੱਤਰ ਰਿਵਿਊ | House of Aspirants</title>"),
    ('<span class="eyebrow" style="justify-content:center">Result</span>',
     '<span class="eyebrow" style="justify-content:center">ਨਤੀਜਾ</span>'),
    ('<h1 id="resTitle">MCQ Result</h1>', '<h1 id="resTitle">MCQ ਨਤੀਜਾ</h1>'),
    ('<div class="sr-lab">Score</div>', '<div class="sr-lab">ਸਕੋਰ</div>'),
    ('<div class="verdict" id="verdict">Result</div>', '<div class="verdict" id="verdict">ਨਤੀਜਾ</div>'),
    ("📤 Share my score", "📤 ਆਪਣਾ ਸਕੋਰ ਸਾਂਝਾ ਕਰੋ"),
    ('<div class="rs-lab" id="rankLab">Rank</div>', '<div class="rs-lab" id="rankLab">ਰੈਂਕ</div>'),
    (">View my progress</a>", ">ਮੇਰੀ ਪ੍ਰਗਤੀ ਵੇਖੋ</a>"),
    (">See leaderboard</a>", ">ਲੀਡਰਬੋਰਡ ਵੇਖੋ</a>"),
    ("📊 View Dashboard", "📊 ਡੈਸ਼ਬੋਰਡ ਵੇਖੋ"),
    ("🎯 Attempt Another Set", "🎯 ਹੋਰ ਸੈੱਟ ਹੱਲ ਕਰੋ"),
    ("🔄 Retake this set", "🔄 ਇਹ ਸੈੱਟ ਦੁਬਾਰਾ ਕਰੋ"),
    ("✈ Well played! Join House of Aspirants on Telegram",
     "✈ ਵਧੀਆ ਖੇਡਿਆ! ਟੈਲੀਗ੍ਰਾਮ ਉੱਤੇ House of Aspirants ਨਾਲ ਜੁੜੋ"),
    ("Get the answer-key PDFs, daily current affairs & exam alerts.",
     "ਉੱਤਰ-ਕੁੰਜੀ PDF, ਰੋਜ਼ਾਨਾ ਕਰੰਟ ਅਫੇਅਰਜ਼ ਅਤੇ ਪ੍ਰੀਖਿਆ ਅਲਰਟ ਲਓ।"),
    ("Join Now →", "ਹੁਣੇ ਜੁੜੋ →"),
    ('<span class="eyebrow">Analysis</span>', '<span class="eyebrow">ਵਿਸ਼ਲੇਸ਼ਣ</span>'),
    (">Subject-wise Performance</h2>", ">ਵਿਸ਼ੇ ਅਨੁਸਾਰ ਪ੍ਰਦਰਸ਼ਨ</h2>"),
    ('<span class="eyebrow">Insights</span>', '<span class="eyebrow">ਸੂਝ</span>'),
    (">Weak & Strong Areas</h2>", ">ਕਮਜ਼ੋਰ ਅਤੇ ਮਜ਼ਬੂਤ ਹਿੱਸੇ</h2>"),
    ("Based on topic tags inside your JSON.", "ਸਵਾਲਾਂ ਦੇ ਟੌਪਿਕ ਟੈਗਾਂ ਦੇ ਆਧਾਰ ਉੱਤੇ।"),
    ('<span class="eyebrow">Answer Review</span>', '<span class="eyebrow">ਉੱਤਰ ਰਿਵਿਊ</span>'),
    ("<h2>Question-by-question breakdown</h2>", "<h2>ਹਰ ਸਵਾਲ ਦਾ ਵੇਰਵਾ</h2>"),
    ("<p>Explanation & reference appear only when present in the JSON.</p>",
     "<p>ਵਿਆਖਿਆ ਅਤੇ ਹਵਾਲਾ ਉਦੋਂ ਹੀ ਦਿਸਦੇ ਹਨ ਜਦੋਂ ਸਵਾਲ ਵਿੱਚ ਦਿੱਤੇ ਹੋਣ।</p>"),
    ('data-filter="all">All</button>', 'data-filter="all">ਸਾਰੇ</button>'),
    ('data-filter="correct">✅ Correct</button>', 'data-filter="correct">✅ ਸਹੀ</button>'),
    ('data-filter="wrong">❌ Wrong</button>', 'data-filter="wrong">❌ ਗਲਤ</button>'),
    ('data-filter="skipped">⏭ Skipped</button>', 'data-filter="skipped">⏭ ਛੱਡੇ</button>'),
    ('<div class="ad-label">Advertisement</div>', '<div class="ad-label">ਇਸ਼ਤਿਹਾਰ</div>'),
    ("Sponsored space — clean and non-intrusive.", "ਸਪਾਂਸਰ ਥਾਂ।"),
    ('<span class="eyebrow">Keep going</span>', '<span class="eyebrow">ਅੱਗੇ ਵਧੋ</span>'),
    ("<h2>Where to go next</h2>", "<h2>ਅੱਗੇ ਕਿੱਥੇ ਜਾਈਏ</h2>"),
    ("<p>The parts of House of Aspirants that connect to this page.</p>",
     "<p>House of Aspirants ਦੇ ਉਹ ਹਿੱਸੇ ਜੋ ਇਸ ਪੰਨੇ ਨਾਲ ਜੁੜੇ ਹਨ।</p>"),
    ("<h3>See where this score lands</h3>", "<h3>ਵੇਖੋ ਇਹ ਸਕੋਰ ਕਿੱਥੇ ਖੜ੍ਹਾ ਹੈ</h3>"),
    ("<h3>Save the ones you got wrong</h3>", "<h3>ਗਲਤ ਸਵਾਲ ਸੇਵ ਕਰੋ</h3>"),
    ("<h3>Drill the topic this paper covered</h3>", "<h3>ਇਸ ਪੇਪਰ ਦਾ ਟੌਪਿਕ ਹੋਰ ਪੱਕਾ ਕਰੋ</h3>"),
    ("<h3>Take a full mock test</h3>", "<h3>ਪੂਰਾ ਮੌਕ ਟੈਸਟ ਦਿਓ</h3>"),
    ("<h3>Syllabus and pattern for every exam</h3>", "<h3>ਹਰ ਪ੍ਰੀਖਿਆ ਦਾ ਸਿਲੇਬਸ ਅਤੇ ਪੈਟਰਨ</h3>"),
    ("<h3>Four long-form preparation guides</h3>", "<h3>ਤਿਆਰੀ ਲਈ ਚਾਰ ਵਿਸਥਾਰਤ ਗਾਈਡਾਂ</h3>"),
]


def localise(page, pairs, label):
    """Swap each English string for its Punjabi one; every string must be
    present, so a template edit can never silently leave English behind."""
    for old, new in pairs:
        if old not in page:
            raise RuntimeError(f"{label}: template string missing: {old!r}")
        page = page.replace(old, new)
    return page


def build_result_pa():
    """pa/result.html - the Punjabi results page (noindex, like result.html;
    it is not a landing page, so it is not registered in the manifest)."""
    with open(os.path.join(ROOT, "result.html"), "r", encoding="utf-8") as fh:
        page = fh.read()
    page = localise(page, [
        ('<html lang="en" data-theme="light" data-page-lang="en">',
         '<html lang="pa" data-theme="light" data-page-lang="pa">'),
        ('<link rel="canonical" href="https://houseofaspirants.in/result">',
         '<link rel="canonical" href="https://houseofaspirants.in/pa/result">'),
    ] + RESULT_UI_PA, "result.html")
    page = re.sub(r'(<meta name="viewport"[^>]*>)', lambda m: m.group(1) + '\n  <base href="/">',
                  page, count=1)
    write_page(RESULT_PA_FILE, page)
    info(f"result-pa {RESULT_PA_FILE}")
    return RESULT_PA_FILE


# =============================================================== EXAM PAGE ===
def build_exam(e):
    eid, name = e["id"], e["name"]
    filename = exam_file(eid)
    url = u(filename)
    summary = e.get("summary", "").strip()
    subj_ids = [sid for sid in (e.get("subjects") or []) if sid in SUBJECTS_BY_ID]
    cat_ids = [cid for cid in (e.get("categories") or []) if cid]
    exam_subjects = [SUBJECTS_BY_ID[sid] for sid in subj_ids]
    ex_guides = guides_for(subj_ids)

    derived = []
    for s in exam_subjects:
        for c, t in live_topics(s):
            derived.append((s, c, t))
    # the exam's own lanes first (up to 4), then one set per subject in
    # turn, so a hub shows the spread of the paper rather than one subject
    own = [x for x in derived if x[1] and x[1]["id"] in cat_ids][:4]
    rest = [x for x in derived if x not in own]
    by_subj = defaultdict(list)
    for x in rest:
        by_subj[x[0]["id"]].append(x)
    queues = [by_subj[sid] for sid in subj_ids if by_subj.get(sid)]
    mixed = []
    while any(queues):
        for q in queues:
            if q:
                mixed.append(q.pop(0))
    derived = (own + mixed)[:9]
    ex_strategy = exam_strategy(e)
    ex_pyq = exam_pyq(e)
    ex_notes = exam_notes(e)
    related = [x for x in exams_cfg
               if x["id"] != eid
               and (set(x.get("subjects") or []) & set(subj_ids)
                    or set(x.get("categories") or []) & set(cat_ids))][:4]

    title = fit_title(f"{name}: Preparation, Subjects and MCQs",
                      f"{name}: Preparation and MCQs")
    description = fit_desc(
        f"Prepare for {name} - which subjects to study, which topic MCQ tests to run and the "
        f"MCQ sets that cover them on House of Aspirants.")
    kw = keywords(f"{name} preparation", f"{name} syllabus", f"{name} MCQs",
                  "Punjab government exam", "Online MCQ test")
    h1 = f"{name} - Preparation and MCQs"
    lead = (f"What to study for {name}, in the order that scores: subjects first, topic "
            f"tests second, mock tests last.")
    answer = (f"To prepare for {name}, study the subjects it leans on"
              + (f" - {', '.join(s['name'] for s in exam_subjects[:3])}" if exam_subjects else "")
              + f", run their topic MCQ tests at your own pace, then finish with a full mock test. "
                f"Every part of that route links out from this page.")

    intro = [summary] if summary else []
    if exam_subjects:
        intro.append(
            f"{name} preparation on this portal starts from the subjects it actually tests: "
            + ", ".join(f"{s['name']}" for s in exam_subjects)
            + (f" (with {len(cat_ids)} lanes called out specifically)"
               if cat_ids else "")
            + ". Each subject page below lays out its categories, the MCQ sets inside them "
              "and the other exams that lean on the same material, so the route from exam to "
              "question set takes two clicks.")
        intro.append(
            "Practise in the order the marks come: untimed topic sets until the pattern is "
            f"familiar, then a timed full mock test at {SITE_PASS}% to clear. Wrong answers save themselves to "
            "bookmarks, so revision stays inside the tool you practise in.")
    else:
        intro.append(
            f"{name} papers are syllabus-heavy, so this portal does not guess at a subject "
            "list for them. The route below still works: pick the study guide that matches "
            "your timeline, run the subject library as short untimed sets, and finish with a "
            "full mock test to find the lane costing you marks.")
        intro.append(
            f"Every topic set is untimed and opens Submit once all questions are answered; it clears at "
            f"{SITE_PASS}% and explains each answer the moment you submit it.")
    intro_html = f'        <div class="landing-intro" data-landing="intro">\n{join_paras(intro)}\n        </div>'

    facts = facts_grid([("Subjects mapped", str(len(exam_subjects))),
                        ("Topic tests", str(len(derived))),
                        ("PYQ exams", str(len(ex_pyq))),
                        ("Notes chapters", str(len(ex_notes)))])

    body = []
    # Answer-first intro (measured on .landing-intro by the gate)
    body.append(section_wrap(
        section_head("About this exam", f"Preparing for {name}",
                     "Why this paper is on the portal and what to run for it.")
        + "\n" + intro_html))
    body.append(curator_box())
    body.append(section_wrap(
        section_head("Start here", f"What to study for {name}",
                     ("Subjects first - every one opens its own landing page."
                      if exam_subjects else
                      "This paper has no subject list in the exam config yet, so every "
                      "subject the portal covers is offered below - nothing is guessed."))
        + "\n" + card_grid([(s["name"], s["description"], subject_file(s["id"]),
                             "" if exam_subjects else "all subjects")
                            for s in (exam_subjects or subjects)], 3)))
    for s in (exam_subjects or subjects):
        link_record(filename, "exam", subject_file(s["id"]), "subject", s["name"])

    if ex_strategy:
        body.append(card_section(
            "Official pattern", f"{name} syllabus and exam pattern",
            "Read from the official notification - marks, sections and how to plan.",
            [(x["title"], x.get("description", ""), x["file"],
              f"{x.get('readingMinutes', 0)} min read" if x.get("readingMinutes") else "")
             for x in ex_strategy]))
        for x in ex_strategy:
            link_record(filename, "exam", x["file"], "strategy", x["title"])

    if ex_pyq:
        body.append(card_section(
            "Previous year papers", f"{name} previous year question papers",
            "Real papers and official answer keys, ready to open.",
            [(x["title"], "Papers from "
              + ", ".join(sorted({str(g.get("year")) for g in (x.get("papers") or [])
                                  if g.get("year")}, reverse=True)[:4]),
              x["file"],
              f"{x.get('count', 0)} file{'s' if x.get('count', 0) != 1 else ''}")
             for x in ex_pyq]))
        for x in ex_pyq:
            link_record(filename, "exam", x["file"], "pyq", x["title"])

    if derived:
        body.append(card_section(
            "Question sets", f"Topic tests for {name}",
            "Derived from the subjects and lanes this paper leans on.",
            [(f"{t['name']}", f"{sub['name']}" + (f" > {c['name']}" if c else ""),
              topic_file(sub["id"], t["id"]), f"{t.get('count',0)} MCQs")
             for sub, c, t in derived]))
        for sub, c, t in derived:
            link_record(filename, "exam", topic_file(sub["id"], t["id"]), "topic", t["name"])
    else:
        body.append(section_wrap(note_box(
            "No topic file matches this paper yet",
            "Topic sets are added as question files are verified. Until then the daily MCQ test "
            "and the mock test still cover the general sections.",
            [("Daily MCQs", "quiz.html?mode=daily"), ("Mock Tests", "mock.html")])))

    if ex_notes:
        body.append(card_section(
            "Notes", f"Notes for {name}",
            "Chapter notes for the subjects this paper tests - read online or download the PDF.",
            [(x["name"], f"{x['parts']} part{'s' if x['parts'] != 1 else ''}"
              + (f" \u00b7 {x['pages']} pages" if x["pages"] else ""),
              x["file"], " + ".join(dict.fromkeys(x["langs"])))
             for x in ex_notes]))
        for x in ex_notes:
            link_record(filename, "exam", x["file"], "material", x["name"])

    if ex_guides:
        body.append(card_section("Read next", f"Study guides for {name}",
                                 "Written strategy that pairs with the sets above.",
                                 guide_cards(ex_guides)))

    if related:
        body.append(card_section(
            "Related exams", "Papers that share the same syllabus",
            "Same subjects, different interview board.",
            [(x["name"], x["summary"], exam_file(x["id"]), "") for x in related]))
        for x in related:
            link_record(filename, "exam", exam_file(x["id"]), "exam", x["name"])

    # Exam -> Cluster: the syllabus lanes this paper draws on, so an exam page
    # reaches the cluster subgraph instead of stopping at its subjects.
    ex_clusters = [x for x in clusters_cfg
                   if x.get("subject") in subj_ids
                   or (cat_ids and x.get("category") in cat_ids)][:6]
    if ex_clusters:
        body.append(card_section(
            "Study lanes", f"Lanes to revise for {name}",
            "The syllabus areas this paper draws on - open one and start there.",
            [(x["name"],
              "Covers " + ", ".join((x.get("topics") or ["the core syllabus"])[:3]),
              cluster_file(x["id"]), x.get("difficulty") or "")
             for x in ex_clusters]))
        for x in ex_clusters:
            link_record(filename, "exam", cluster_file(x["id"]), "cluster", x["name"])

    body.append(section_wrap(cta_card(
        "Keep practising", f"Start preparing for {name}",
        "Open the exam hub for the full list, or take today's mixed set right now.",
        [("All Punjab exams", "punjab-exams.html"), ("Daily MCQs", "quiz.html?mode=daily"),
         ("Mock Tests", "mock.html"), ("Track progress", "progress.html")]),
        pad_top=False))

    if exam_subjects:
        q1a = ("Start with "
               + ", ".join(s["name"] for s in exam_subjects[:3])
               + (" and the rest of the subject library" if len(exam_subjects) > 3 else "")
               + ". Each subject page above lists its categories, its tests and the exams "
                 "that rely on it, so you never have to guess what to open next.")
    else:
        q1a = ("This portal does not publish a subject list for this paper. The study guide "
               "above covers the planning side, and the subject library covers the questions.")
    q2a = ("No. Every test, mock test and study guide on House of Aspirants opens without an "
           "account - no sign-in is needed to open a set - Google sign-in is optional and only saves "
           "scores, bookmarks and progress.")
    q3a = ("No, and that is deliberate. Vacancies, dates, marks and admit cards change and "
           "this portal does not track them - always read the official notification on the "
           "recruiting body's own website before acting on a date.")
    faqs = [
        (f"Where should I start for {name}?", q1a),
        ("Do I need an account to use this portal?", q2a),
        ("Do you publish dates, marks or admit cards?", q3a),
    ]

    crumbs = [("Home", "index.html", f"{BASE}/"),
              ("Punjab Exams", "punjab-exams.html", f"{BASE}/punjab-exams"),
              (name, None, None)]
    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        webpage_ld(url, h1, description, f"{url}#breadcrumb",
                   has_part=[{"@id": f"{url}#faq"}]),
        crumb_ld(url, [(l, i) for l, _, i in crumbs]),
        faq_ld(url, faqs),
    ]})]

    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="Exam", h1=h1, lead=lead,
        answer=answer, facts=facts, body="\n".join(b for b in body if b),
        faq=faq_section("Questions", f"{name} - common questions",
                        "Answered the way this portal actually behaves.", faqs))

    write_page(filename, html)
    register(filename, url, "exam", eid, title, description, h1, words(intro_html),
             {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"exam     {filename}  subjects={len(exam_subjects)} topics={len(derived)}")
    return filename


# =========================================================== CLUSTER PAGE ===
def build_cluster(c):
    """Subject-cluster landing page (data/clusters.json).

    A cluster is a syllabus lane, not a question folder, so its Related Topics
    are the areas an exam draws from rather than links to pages of their own.
    Every anchor this emits is derived from something that really exists on
    disk; where no verified question file covers the lane the page says so
    instead of pointing at a quiz that is not there.
    """
    cid, name = c["id"], c["name"]
    filename = cluster_file(cid)
    url = u(filename)
    subj = SUBJECTS_BY_ID.get(c.get("subject"))
    cat_id = c.get("category")
    cat = None
    if subj and cat_id:
        for cc in subj.get("categories", []):
            if isinstance(cc, dict) and cc.get("id") == cat_id:
                cat = cc
    subj_name = subj["name"] if subj else ""
    difficulty = (c.get("difficulty") or "Foundation").strip()
    topics = [str(t).strip() for t in (c.get("topics") or []) if str(t).strip()]
    intro_text = (c.get("intro") or "").strip()

    # --- links that are real: sibling lanes, live question sets, exams --------
    siblings = [x for x in clusters_cfg
                if x["id"] != cid and x.get("subject") == c.get("subject")]
    if cat_id:
        same_lane = [x for x in siblings if x.get("category") == cat_id]
        siblings = same_lane + [x for x in siblings if x not in same_lane]
    siblings = siblings[:6]

    live = []
    if subj:
        for cc, t in live_topics(subj):
            if cat_id and (not cc or cc.get("id") != cat_id):
                continue
            live.append((subj, cc, t))

    related_exams = [x for x in exams_cfg
                     if c.get("subject") in (x.get("subjects") or [])
                     or (cat_id and cat_id in (x.get("categories") or []))][:4]
    guides = guides_for([subj["id"]] if subj else [], cat_id)

    # --- metadata -------------------------------------------------------------
    title = fit_title(f"{name}: Syllabus, Topics and MCQs",
                      f"{name}: Topics and MCQs")
    description = fit_desc(
        f"Study {name} for Punjab competitive exams - what the syllabus covers, which "
        f"areas to revise first and the MCQ practice behind them.")
    kw = keywords(f"{name} syllabus", f"{name} topics", f"{name} questions",
                  f"{name} MCQs", "Punjab exam preparation")
    h1 = f"{name} - Study Guide and MCQs"
    lead = f"What {name} covers, which areas to revise first, and where to practise them."
    answer = (f"{name} is a study lane under {subj_name or 'this portal'}"
              + (f", inside {cat['name']}, " if cat else " ")
              + f"split into {len(topics)} syllabus areas so you can revise one at a "
                f"time instead of reading the whole subject. Each area links back to "
                f"the page that hosts it, and question sets for this lane appear here "
                f"as they are verified.")

    intro_html = (f'        <div class="landing-intro" data-landing="intro">\n'
                  + join_paras([intro_text]) + "\n        </div>")

    facts = facts_grid([("Syllabus areas", str(len(topics))),
                        ("Study lane", subj_name or "-"),
                        ("Preparation level", difficulty),
                        ("Live question sets", str(len(live)))])

    body = []
    # Answer-first intro (measured on .landing-intro by the gate)
    body.append(section_wrap(
        section_head("About this cluster", f"What {name} covers",
                     "Why the lane is split this way and the order to work through it.")
        + "\n" + intro_html))

    # Related topics are syllabus areas, not pages: plain <h3>, never a dead link.
    if topics:
        body.append(section_wrap(
            section_head("Related topics", f"Inside {name}",
                         "Syllabus areas this lane is built from - revise them one at a time.")
            + "\n" + card_grid([(t, "", "", "") for t in topics], 3)))

    where = []
    if subj:
        where.append((subj_name, subj.get("description", ""),
                      subject_file(subj["id"]), "Subject"))
        link_record(filename, "cluster", subject_file(subj["id"]), "subject", subj_name)
    if subj and cat:
        where.append((cat["name"], f"Every lane inside {subj_name}",
                      category_file(subj["id"], cat["id"]), "Lane"))
        link_record(filename, "cluster", category_file(subj["id"], cat["id"]),
                    "category", cat["name"])
    if where:
        body.append(card_section(
            "Start here", f"Where {name} sits",
            "Open the subject library, or the lane this cluster belongs to.",
            where, cols=2))

    if live:
        body.append(card_section(
            "Question sets", f"MCQ sets for {name}",
            "Verified question files that sit inside this lane.",
            [(t["name"], sub["name"] + (f" > {cc['name']}" if cc else ""),
              quiz_file(sub["id"], t["id"]), f"{t.get('count', 0)} MCQs")
             for sub, cc, t in live]))
        for sub, cc, t in live:
            link_record(filename, "cluster", quiz_file(sub["id"], t["id"]), "quiz", t["name"])
    else:
        body.append(section_wrap(note_box(
            "No question file covers this lane yet",
            "Topic sets are published as they are verified, so this page does not link to "
            "a test that does not exist. The subject page lists what is live now.",
            [(subj_name, subject_file(subj["id"])) if subj
             else ("All subjects", "index.html#subjects")])))
        if subj:
            link_record(filename, "cluster", subject_file(subj["id"]), "subject", subj_name)

    if siblings:
        body.append(card_section(
            "More study lanes", f"Lanes alongside {name}",
            "Same subject, different area - jump across without going back to the hub.",
            [(x["name"],
              "Covers " + ", ".join((x.get("topics") or ["the core syllabus"])[:3]),
              cluster_file(x["id"]), x.get("difficulty") or "")
             for x in siblings]))
        for x in siblings:
            link_record(filename, "cluster", cluster_file(x["id"]), "cluster", x["name"])

    if related_exams:
        body.append(card_section(
            "Related exams", f"Papers that draw on {name}",
            "Same subject or lane, different recruitment.",
            [(x["name"], x["summary"], exam_file(x["id"]), "") for x in related_exams]))
        for x in related_exams:
            link_record(filename, "cluster", exam_file(x["id"]), "exam", x["name"])

    if guides:
        body.append(card_section("Read next", f"Study guides for {name}",
                                 "Written strategy that pairs with the lanes above.",
                                 guide_cards(guides)))

    body.append(section_wrap(cta_card(
        "Keep practising", f"Practise {name} now",
        "Open the subject hub for the full library, or take today's mixed set.",
        [(subj_name or "All subjects",
          subject_file(subj["id"]) if subj else "index.html#subjects"),
         ("Daily MCQs", "quiz.html?mode=daily"),
         ("Mock Tests", "mock.html"),
         ("Study guides", "articles.html")]),
        pad_top=False))

    # ---- FAQ -----------------------------------------------------------------
    area_list = ", ".join(topics[:4]) + (" and the rest" if len(topics) > 4 else "")
    q1a = (f"{name} covers {area_list}. The lane sits under "
           f"{subj_name or 'the subject library'}"
           + (f", inside {cat['name']}. " if cat else ". ")
           + "Every area listed above links back to the page that hosts it.")
    q2a = (f"Revise one area at a time and test it before moving on - the topics above are "
           f"ordered so each rests on the one before it. Once they are familiar, switch to "
           f"a timed mock test, which clears at "
           f"{SITE_PASS}% accuracy.")
    q3a = ("No. Every test, mock test and study guide on House of Aspirants opens without an "
           "account - no sign-in is needed to open a set - Google sign-in is optional and only saves "
           "scores, bookmarks and progress.")
    faqs = [
        (f"What does {name} cover?", q1a),
        (f"How should I study {name}?", q2a),
        ("Do I need an account to use this portal?", q3a),
    ]

    crumbs = [("Home", "index.html", f"{BASE}/")]
    # A lane can share its subject's name (Computer, English, Punjabi ...); two
    # identical crumbs in a row read as a bug, so the subject level is dropped
    # when it adds nothing to the trail.
    if subj and subj_name != name:
        crumbs.append((subj_name, subject_file(subj["id"]), u(subject_file(subj["id"]))))
        # Same rule one level down: the Economy lane sits inside the Economy
        # category, and a level that repeats the next one adds no orientation.
        if cat and cat["name"] != name:
            crumbs.append((cat["name"], category_file(subj["id"], cat["id"]),
                           u(category_file(subj["id"], cat["id"]))))
    crumbs.append((name, None, None))

    ld = [ld_script({"@context": "https://schema.org", "@graph": [
        webpage_ld(url, h1, description, f"{url}#breadcrumb",
                   has_part=[{"@id": f"{url}#faq"}]),
        crumb_ld(url, [(l, i) for l, _, i in crumbs]),
        faq_ld(url, faqs),
    ]})]

    html = render_page(
        title=title, description=description, kw=kw, url=url, ld_blocks=ld,
        crumbs=[(l, h) for l, h, _ in crumbs], eyebrow="Study lane", h1=h1, lead=lead,
        answer=answer, facts=facts, body="\n".join(b for b in body if b),
        faq=faq_section("Questions", f"{name} - common questions",
                        "Answered the way this portal actually behaves.", faqs))

    write_page(filename, html)
    register(filename, url, "cluster", cid, title, description, h1, words(intro_html),
             {"WebPage", "BreadcrumbList", "FAQPage"})
    info(f"cluster  {filename}  topics={len(topics)} live={len(live)} "
         f"siblings={len(siblings)} exams={len(related_exams)}")
    return filename


# ================================================================ WRITING ====
def write_page(filename, html):
    with open(os.path.join(ROOT, filename), "w", encoding="utf-8") as fh:
        fh.write(html)


def root_html_pages():
    """{filename: (title, description)} for every non-generated root page."""
    out = {}
    for fn in sorted(os.listdir(ROOT)):
        if not fn.endswith(".html") or fn.startswith(GENERATED_PREFIXES):
            continue
        try:
            with open(os.path.join(ROOT, fn), "r", encoding="utf-8") as fh:
                src = fh.read()
        except OSError:
            continue
        t = re.search(r"<title>(.*?)</title>", src, re.S)
        d = re.search(r'<meta\s+(?:name|property)="description"\s+content="([^"]*)"', src)
        out[fn] = (html_mod.unescape(t.group(1).strip()) if t else "",
                   html_mod.unescape(d.group(1)) if d else "")
    return out


def check_unique(records):
    """Requirement 6: no two landing pages may share title/description/canonical."""
    dupes = []
    for field in ("title", "description", "url"):
        seen = {}
        for r in records:
            k = r[field].lower()
            if k in seen:
                dupes.append(f"landing pages share {field}: "
                             f"{seen[k]} / {r['file']} ({r[field]!r})")
            seen[k] = r["file"]
    existing = root_html_pages()
    for r in records:
        for fn, (t, d) in existing.items():
            if r["title"].lower() == t.lower():
                dupes.append(f"{r['file']}: title identical to {fn}")
            if r["description"] and r["description"].lower() == d.lower():
                dupes.append(f"{r['file']}: description identical to {fn}")
    return dupes


def check_descriptions(records):
    """Every generated meta description must be a complete sentence inside the
    140-160 window. fit_desc() used to hard-trim at 159 chars and only close
    the sentence below 140 chars, which shipped 13 mid-sentence fragments -
    this check makes that regression impossible to miss."""
    bad = []
    for r in records:
        d = (r.get("description") or "").strip()
        if not d:
            continue
        if not d.endswith((".", "!", "?", "\u0964")):  # \u0964 = Punjabi full stop
            bad.append(f"{r['file']}: description stops mid-sentence: ...{d[-48:]!r}")
        elif len(d) > 160:
            bad.append(f"{r['file']}: description is {len(d)} chars (max 160)")
        elif len(d) < 140:
            bad.append(f"{r['file']}: description is {len(d)} chars (min 140)")
    return bad


def write_manifest(records):
    path = os.path.join(DATA, "landing-manifest.json")
    payload = {
        "$note": "GENERATED by scripts/build_landing_pages.py. Single source of truth for "
                 "the landing-page URLs: build_index.py / build-index.mjs append these to "
                 "sitemap.xml, and scripts/seo_check.py enforces that every entry exists, "
                 "is unique and is correctly linked. Do not edit by hand.",
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(records),
        "pages": records,
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return path


PAIR_LABEL = {
    ("subject", "topic"): "Subject → Topic",
    ("topic", "quiz"): "Topic → Test",
    ("quiz", "subject"): "Test → Subject",
    ("exam", "subject"): "Exam → Subject",
    ("exam", "topic"): "Exam → Topic",
}
REQUIRED_PAIRS = [("subject", "topic"), ("topic", "quiz"), ("quiz", "subject"),
                  ("exam", "subject"), ("exam", "topic")]


def scan_links(records):
    """Re-read every internal anchor back out of the SHIPPED html.

    The report must never disagree with the pages it describes. Counting the
    generator's own link_log drifts (a card grid that emits an href without
    recording it under-counts, and a required route then reads "0" while still
    being ticked), so the numbers below are measured from the generated files -
    the same source seo_check.py audits.
    """
    from collections import Counter, defaultdict
    ftype = {r["file"]: r["type"] for r in records}
    a_rx = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)
    href_rx = re.compile(r'href="([^"]+)"')
    tag_rx = re.compile(r"<[^>]+>")
    pairs, examples = Counter(), defaultdict(list)
    anchors = entity_links = 0
    for rec in records:
        path = os.path.join(ROOT, rec["file"])
        if not os.path.exists(path):
            continue
        html = open(path, encoding="utf-8").read()
        for m in a_rx.finditer(html):
            hm = href_rx.search(m.group(1) or "")
            if not hm:
                continue
            href = hm.group(1).strip()
            # off-site, in-page and non-document targets are not internal links
            if href.startswith(("http://", "https://", "//", "#",
                                "mailto:", "tel:", "javascript:")):
                continue
            anchors += 1
            dst = href.split("#", 1)[0].split("?", 1)[0].strip()
            if not dst:
                continue
            if not dst.endswith(".html"):
                dst += ".html"
            if dst == rec["file"] or dst not in ftype:
                continue
            entity_links += 1
            key = (rec["type"], ftype[dst])
            pairs[key] += 1
            if len(examples[key]) < 3:
                text = " ".join(tag_rx.sub(" ", m.group(2)).split())
                examples[key].append(f"`{text or href}`: {rec['file']} → {dst}")
    return pairs, examples, anchors, entity_links


def write_report(records):
    from collections import Counter, defaultdict
    pairs, examples, anchors, entity_links = scan_links(records)
    total_links = entity_links
    by_type = Counter(r["type"] for r in records)
    titles = [r["title"] for r in records]
    descs = [r["description"] for r in records]
    urls = [r["url"] for r in records]
    dupes = check_unique(records)

    lines = []
    add = lines.append
    add("# Programmatic SEO - Landing Page Report")
    add("")
    add(f"Generated by `scripts/build_landing_pages.py` on "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC.")
    add("")
    add("```bash")
    add("python3 scripts/build_index.py          # manifest + sitemap")
    add("python3 scripts/build_landing_pages.py  # these pages + this report")
    add("python3 scripts/seo_check.py            # gate (must exit 0)")
    add("```")
    add("")
    add("---")
    add("")

    # ---- 1. pages optimized -------------------------------------------------
    add(f"## 1. Pages optimized ({len(records)})")
    add("")
    add("| Type | Pages | URL pattern |")
    add("| --- | ---: | --- |")
    patterns = {
        "subject": ("/subject-\<id\>", "`subject-<id>.html`"),
        "category": ("/category-\<subject\>-\<category\>", "`category-<subject>-<category>.html`"),
        "topic": ("/topic-\<subject\>-\<topic\>", "`topic-<subject>-<topic>.html`"),
        "quiz": ("/quiz-\<subject\>-\<topic\>", "`quiz-<subject>-<topic>.html`"),
        "exam": ("/exam-\<id\>", "`exam-<id>.html`"),
        "cluster": ("/cluster-\<id\>", "`cluster-<id>.html`"),
    }
    for kind in ("subject", "category", "topic", "quiz", "exam", "cluster"):
        if by_type.get(kind):
            add(f"| {kind.capitalize()} | {by_type[kind]} | {patterns[kind][1]} |")
    add(f"| **Total** | **{len(records)}** | emitted at repo root (relative assets, "
        f"shared chrome) |")
    add("")
    add("| # | URL | Type | Title (chars) | Meta description (chars) | H1 | Intro words | Schema |")
    add("| ---: | --- | --- | --- | --- | --- | ---: | --- |")
    for i, r in enumerate(records, 1):
        add(f"| {i} | `{r['url'].replace(BASE, '')}` | {r['type']} | "
            f"{r['title']} ({len(r['title'])}) | {len(r['description'])} | "
            f"{r['h1']} | {r.get('introWords') or '-'} | {', '.join(r['schema'])} |")
    add("")
    intro_rows = [r for r in records if r.get("introWords")]
    if intro_rows:
        short = [r for r in intro_rows if r["introWords"] < 250 and r["type"] == "subject"]
        add(f"Intro word counts: min {min(r['introWords'] for r in intro_rows)}, "
            f"max {max(r['introWords'] for r in intro_rows)}. "
            + (f"Subject pages below the 250-word target: "
               f"{', '.join(r['file'] for r in short)}." if short
               else "Every subject page clears the 250-word intro target."))
        add("")

    # ---- 2. metadata --------------------------------------------------------
    add("## 2. Metadata generated")
    add("")
    add(f"- **Unique titles:** {len(set(t.lower() for t in titles))}/{len(titles)}"
        + (" ✅" if len(set(t.lower() for t in titles)) == len(titles) else " ❌"))
    add(f"- **Unique meta descriptions:** "
        f"{len(set(d.lower() for d in descs))}/{len(descs)}"
        + (" ✅" if len(set(d.lower() for d in descs)) == len(descs) else " ❌"))
    add(f"- **Unique canonical URLs:** {len(set(urls))}/{len(urls)}"
        + (" ✅" if len(set(urls)) == len(urls) else " ❌"))
    add(f"- **Title length:** {min(len(t) for t in titles)}-"
        f"{max(len(t) for t in titles)} chars (Google truncates at ~60)")
    add(f"- **Description length:** {min(len(d) for d in descs)}-"
        f"{max(len(d) for d in descs)} chars (target window 140-160)")
    add(f"- **Robots:** `index, follow` on every landing page; canonical is the page's own "
        f"extensionless URL (`{BASE}/<slug>`).")
    add("")
    add("Title templates (entity name + real site data only, no invented facts):")
    add("")
    add("| Type | Title template |")
    add("| --- | --- |")
    add("| Subject | `<Subject> MCQs Chapter Wise for Punjab Exams` |")
    add("| Category | `<Category> MCQs Chapter Wise for Punjab Exams` |")
    add("| Topic | `<Topic> MCQ Questions and Answers` |")
    add("| Test | `<Topic> MCQs with Answers - Online Test` |")
    add("| Exam | `<Exam>: Preparation, Subjects and MCQs` |")
    add("| Cluster | `<Cluster>: Syllabus, Topics and MCQs` |")
    add("")
    add("All landing metadata is **static HTML** - it is present before JavaScript runs, so "
        "crawlers never have to render the page to see the title, description, canonical or "
        "JSON-LD.")
    add("")

    # ---- 3. internal links --------------------------------------------------
    add(f"## 3. Internal links created ({total_links})")
    add("")
    add(f"- Links between generated entities: **{total_links}**")
    add(f"- Every internal anchor on the {len(records)} generated pages: "
        f"**{anchors}** (includes links to site guides, `/faq`, `/mock` and the app views)")
    add("- Counts are re-read from the shipped HTML, not from the generator's log, "
        "so this table cannot drift from the pages themselves.")
    add("- Every link is a plain `<a href>` in static HTML (no JS-dependent navigation).")
    add("")
    add("| Route | Count | Required by spec | Examples |")
    add("| --- | ---: | --- | --- |")
    for pair in REQUIRED_PAIRS:
        n = pairs.get(pair, 0)
        exs = examples.get(pair, [])
        add(f"| {PAIR_LABEL[pair]} | {n} | {'✅' if n else '❌ MISSING'} | "
            + ("; ".join(exs) if exs else "—") + " |")
    add("")
    other = [(k, v) for k, v in sorted(pairs.items(), key=lambda kv: -kv[1])
             if k not in REQUIRED_PAIRS]
    if other:
        add("Additional routes generated automatically:")
        add("")
        add("| Route | Count |")
        add("| --- | ---: |")
        for (a, b), v in other:
            add(f"| {a.capitalize()} → {b.capitalize()} | {v} |")
        add("")

    # ---- 4. duplicate content ------------------------------------------------
    add("## 4. Potential duplicate content")
    add("")
    if dupes:
        add("⚠️ **Collisions found (fix before publishing):**")
        add("")
        for d in dupes:
            add(f"- {d}")
    else:
        add("- **Metadata collisions: none.** Every landing title, description and canonical "
            "is unique, and none matches an existing root page.")
    add("")
    add("Parameter URLs are canonicalised onto their landing page at runtime "
        "(`assets/js/subject.js`, `assets/js/quiz.js`), so the app views never compete with "
        "the landing pages:")
    add("")
    add("| Parameter URL | Canonical target | Set by |")
    add("| --- | --- | --- |")
    add("| `/subject?subject=<id>` | `/subject-<id>` | `subject.js` |")
    add("| `/subject?subject=<id>&category=<c>` | `/category-<id>-<c>` | `subject.js` |")
    add("| `/quiz?subject=<s>&topic=<t>` | `/quiz-<s>-<t>` | `quiz.js` (seeded page) |")
    add("| `/quiz?mode=daily` / `?mode=mock` | *(self, `noindex`)* | `quiz.js` (unchanged) |")
    add("| `/quiz?subject=<s>&topic=<t>` (no landing page yet) | `/quiz?...` self | `quiz.js` |")
    add("")
    add("Residual risk notes:")
    add("")
    add("- The generated test page and `/quiz?subject=...&topic=...` run the **same engine on "
        "the same questions**. They are intentionally canonicalised to the generated page, "
        "which carries the static Quiz/FAQ schema; the parameter URL keeps only its runtime "
        "UI.")
    add("- Landing pages share site chrome (header, footer, related cards) by design; body "
        "copy, H1, FAQ answers and link sets are entity-specific, so pages stay "
        "distinguishable even where sections rhyme.")
    add("- Lanes with no question file yet publish an explicit 'being published' state rather "
        "than padded content - no doorway pages, no invented counts.")
    add("- `sitemap.xml` is built from `data/landing-manifest.json`, so a landing URL can "
        "never enter the sitemap without its file existing on disk.")
    if WARNINGS:
        add("")
        add("### Generator warnings")
        add("")
        for w in WARNINGS:
            add(f"- {w}")
    add("")

    path = os.path.join(ROOT, "SEO-LANDING-REPORT.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    # hand main() the same numbers the report printed, so console and report
    # can never disagree about how many links were emitted
    return path, dupes, {"entity": entity_links, "anchors": anchors, "pairs": pairs}


def main():
    print("PROGRAMMATIC SEO - building landing pages")
    print("=" * 60)
    # 1) fresh entity list (scans questions/), 2) build the pages, 3) fold the
    # landing paths back into data/index.json + sitemap.xml. One command is
    # therefore enough:  python3 scripts/build_landing_pages.py
    builder = os.path.join(ROOT, "scripts", "build_index.py")
    run_builder = lambda: subprocess.run(  # noqa: E731 - tiny local helper
        [sys.executable, builder], cwd=ROOT, check=True)
    run_builder()

    built = []
    for s in subjects:
        built.append(build_subject(s))
    for s in subjects:
        for c in s.get("categories", []):
            built.append(build_category(s, c))
    for s in subjects:
        for c, t in all_topics(s):
            built.append(build_topic(s, c, t))
    for s in subjects:
        for c, t in live_topics(s):
            built.append(build_quiz(s, c, t))
    os.makedirs(os.path.join(ROOT, "pa"), exist_ok=True)
    for s in subjects:
        for c, t in live_topics(s):
            if topic_pa_variant(t):
                built.append(build_topic_pa(s, c, t))
                built.append(build_quiz_pa(s, c, t))
    for s in subjects:
        for c in s.get("categories", []):
            if category_pa_topics(c):
                built.append(build_category_pa(s, c))
    # The rest of the Punjabi section: subjects, flat-subject chapters (in
    # both languages), the hub and the results page.
    for s in subjects:
        if subject_pa_sets(s):
            built.append(build_subject_pa(s))
        for ch in flat_chapters(s):
            built.append(build_chapter(s, ch, "en"))
            built.append(build_chapter(s, ch, "pa"))
        for c in s.get("categories", []):
            for ch in category_chapters(s, c):
                built.append(build_cat_chapter(s, c, ch, "en"))
                built.append(build_cat_chapter(s, c, ch, "pa"))
    built.append(build_hub_pa())
    built.append(build_result_pa())
    for e in exams_cfg:
        built.append(build_exam(e))
    for c in clusters_cfg:
        built.append(build_cluster(c))

    expected = set(built)
    # Pages another builder owns. build_content.py renders the content hubs
    # (subject-guides.html, topic-guides.html ...) into the same root and its
    # own prefixes deliberately avoid this builder's namespace - so a page
    # registered in data/content-manifest.json is never "stale" here, even when
    # its name starts with subject- or topic-.
    protected = set()
    _cm_path = os.path.join(DATA, "content-manifest.json")
    if os.path.exists(_cm_path):
        try:
            _cm = json.loads(open(_cm_path, encoding="utf-8").read())
            protected = {str(h.get("file", "")) for h in _cm.get("hubs", [])} | \
                        {str(p.get("file", "")) for p in _cm.get("pages", [])} | \
                        {str(p.get("file", "")) for p in _cm.get("items", [])}
            protected.discard("")
        except Exception as e:
            warn(f"content-manifest.json unreadable, not protecting its pages: {e}")
    removed = []
    for fn in sorted(os.listdir(ROOT)):
        if (fn.endswith(".html") and fn.startswith(GENERATED_PREFIXES)
                and fn not in expected and fn not in protected):
            os.remove(os.path.join(ROOT, fn))
            removed.append(fn)
    for fn in sorted(os.listdir(os.path.join(ROOT, "pa"))):
        rel = f"pa/{fn}"
        if fn.startswith(("topic-", "category-", "quiz-", "subject-", "chapter-")) \
                and fn.endswith(".html") \
                and rel not in expected:
            os.remove(os.path.join(ROOT, rel))
            removed.append(rel)
    if removed:
        warn("stale landing pages removed: " + ", ".join(removed))

    write_redirects()

    dupes = check_unique(PAGES)
    for d in dupes:
        warn(d)

    desc_problems = check_descriptions(PAGES)
    for d in desc_problems:
        warn(d)

    manifest_path = write_manifest(PAGES)
    run_builder()          # fold landing paths into index.json + sitemap.xml
    report_path, _dupes, link_stats = write_report(PAGES)

    print("=" * 60)
    print(f"  pages written : {len(PAGES)}  "
          f"({', '.join(f'{k}={v}' for k, v in sorted(Counter(r['type'] for r in PAGES).items()))})")
    print(f"  internal links: {link_stats['entity']} between generated entities "
          f"({link_stats['anchors']} internal anchors in total)")
    print(f"  manifest      : data/landing-manifest.json")
    print(f"  report        : SEO-LANDING-REPORT.md")
    if dupes:
        print(f"  !! {len(dupes)} metadata collision(s) - seo_check.py will fail")
        return 1
    if desc_problems:
        print(f"  !! {len(desc_problems)} malformed meta description(s) - see above")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())




