#!/usr/bin/env python3
"""pyq_analysis.py - the paper analyses of the Previous Year Questions section.

Source (hand-placed HTML, one folder per paper):

    content/previous-year-questions/_analysis/<exam slug>/<paper>/index.html
    content/previous-year-questions/_analysis/<exam slug>/<paper>/paper-1.html
    content/previous-year-questions/_analysis/<exam slug>/<paper>/paper-2.html
    content/previous-year-questions/_analysis/<exam slug>/trend-*/index.html

index.html carries the paper's name, its one-line summary and the name of each
part; paper-N.html carries the analysis itself. The sections are lifted out as
they are written; only the page around them is built here, so every analysis
gets the site header, the language button, the theme and the sitemap.

The page kind follows from what is on disk, never from a list:

    one paper                -> /pyq/<exam> IS that paper's analysis
    trend + papers           -> /pyq/<exam> opens with the trend, then a card
                                per paper at /pyq/<exam>/<paper>
    several papers, no trend -> /pyq/<exam> is the cards
    nothing                  -> the year-by-year PDF table (build_content.py)

Both parts of a paper share one page, and its question paper and answer key
PDFs close the page. A PDF no analysis uses is listed on the exam page, so
none is lost. sync_redirects() keeps the URLs these pages used to have
(/pyq/<exam>/<paper>/paper-1 ...) pointing at the page that replaced them.
"""
import json
import re
from html import escape, unescape
from pathlib import Path
from urllib.parse import unquote

import pyq_template as T

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "content" / "previous-year-questions" / "_analysis"
PDF_ROOT = "content/previous-year-questions/"
DOMAIN = "https://houseofaspirants.in"

SECTION_RE = re.compile(r"<section\b[^>]*>(.*?)</section>", re.S)
SPAN_RE = r'<span class="{0}">(.*?)</span>'


def bi(pa, en):
    return f'<span class="pa" lang="pa">{pa}</span><span class="en">{en}</span>'


def text(src):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", src or ""))).strip()


def _pair(src):
    """(pa, en) of the first bilingual pair in a fragment, tags stripped."""
    pa = re.search(SPAN_RE.format("pa"), src, re.S)
    en = re.search(SPAN_RE.format("en"), src, re.S)
    pa = text(pa.group(1)) if pa else ""
    en = text(en.group(1)) if en else ""
    plain = text(src) if not (pa or en) else ""
    return pa or plain, en or plain


def _read(path):
    raw = path.read_text(encoding="utf-8")
    body = raw[raw.find("<body"):]
    hero = body[body.find('<header class="hero"'):body.find("</header>")]
    title = text((re.search(r"<title>(.*?)</title>", raw, re.S) or [0, ""])[1])
    facts = []
    for val, label in re.findall(
            r'<div class="fact"><b>(.*?)</b><span>(.*?)</span></div>', hero, re.S):
        facts.append((val, _pair(label)))
    lead = re.search(r"<p>(.*?)</p>", hero, re.S)
    date = re.search(r'"datePublished": "(\d{4}-\d\d-\d\d)"', raw)
    test = re.search(r'<script type="application/json" data-pyq-test>(.*?)</script>',
                     body, re.S)
    clean = re.sub(r"<(script|style)\b.*?</\1>", "", body, flags=re.S)
    return {
        "title": title, "facts": facts,
        "h1": _pair((re.search(r"<h1>(.*?)</h1>", hero, re.S) or [0, ""])[1]),
        "lead": _pair(lead.group(1)) if lead else ("", ""),
        "date": date.group(1) if date else "",
        "test": test.group(1).strip() if test else "",
        "hub": re.findall(r"<a href=\"[^\"]*\"><span class=\"eyebrow\">(.*?)</span><b>(.*?)</b>",
                          clean, re.S),
        "sections": SECTION_RE.findall(clean),
    }


def _inner(section):
    """The section's own content: the `.wrap` box is the site's container."""
    s = section.strip()
    m = re.match(r'<div class="wrap">(.*)</div>$', s, re.S)
    return (m.group(1) if m else s).strip()


def _kind(inner):
    h2 = re.search(r"<h2[^>]*>(.*?)</h2>", inner, re.S)
    en = _pair(h2.group(1))[1] if h2 else ""
    for key, name in (("PDFs", "downloads"), ("How this analysis", "method"),
                      ("Frequently asked", "faq"), ("tells you", "findings"),
                      ("at a glance", "findings"), ("per chapter", "chapters"),
                      ("per subject", "subjects"), ("level changed", "level"),
                      ("heatmap", "heatmap"), ("Answer key", "key"),
                      ("real questions", "questions")):
        if key in en:
            return name
    return "section"


def _tidy(html):
    """Small repairs that change how a fragment shows, never what it says."""
    html = html.replace("&#x964;", "।")
    html = re.sub(r'<span class="(pa)">', r'<span class="\1" lang="pa">', html)
    html = re.sub(r"<(ul|ol) class=\"(meth )?pa\">", r'<\1 class="\2pa" lang="pa">', html)
    # An answer key whose paper names no set reads "Answer key (-)" otherwise.
    html = html.replace("<h2>Answer key (-)</h2>",
                        "<h2>" + bi("ਆਂਸਰ ਕੀ", "Answer key") + "</h2>")
    html = re.sub(r"<h2>Answer key \((.*?)\)</h2>",
                  lambda m: "<h2>" + bi(f"ਆਂਸਰ ਕੀ ({m[1]})", f"Answer key ({m[1]})")
                  + "</h2>", html)
    html = re.sub(r"<li><b>(ਸੀਰੀਜ਼|Series / set):</b> -</li>", "", html)
    # Wide tables scroll inside their own box, never the page.
    html = re.sub(r'(?<!<div class="tw">)<table class="gt">(.*?)</table>',
                  r'<div class="tw"><table class="gt">\1</table></div>', html, flags=re.S)
    html = html.replace('href="https://houseofaspirants.in/', 'href="/')
    return html


def _demote(html):
    for n in (4, 3, 2):
        html = re.sub(rf"<(/?)h{n}\b", rf"<\1h{n + 1}", html)
    return html


def _num(facts, *names):
    for val, (_, en) in facts:
        if en in names:
            m = re.match(r"\d+", text(val))
            if m:
                return int(m.group(0))
    return None


def _papers(slug):
    """Every analysis on disk for one exam: (trend or None, [paper, ...])."""
    base = SRC / slug
    trend, papers = None, []
    if not base.is_dir():
        return trend, papers
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        idx = d / "index.html"
        if not idx.is_file():
            continue
        page = _read(idx)
        page["id"] = d.name
        if d.name.startswith("trend"):
            trend = page
            continue
        parts = []
        for n, f in enumerate(sorted(d.glob("paper-*.html"))):
            part = _read(f)
            name = page["hub"][n] if n < len(page["hub"]) else None
            part["name"] = _pair(name[0]) if name else part["h1"]
            part["about"] = _pair(name[1]) if name else ("", "")
            img = (T.parse(part) or {}).get("img", 0)
            if img:     # the old pages rated the pictures "medium" unread
                part["facts"] = [(str(_num([f], "Medium") - img), f[1]) if f[1][1] == "Medium" else f
                                 for f in part["facts"]]
            parts.append(part)
        page["parts"] = parts
        page["year"] = (re.search(r"20\d\d", d.name) or ["0"])[0]
        page["n"] = sum(_num(p["facts"], "Questions") or 0 for p in parts)
        page["emh"] = [sum(_num(p["facts"], k) or 0 for p in parts)
                       for k in ("Easy", "Medium", "Hard")]
        papers.append(page)
    papers.sort(key=lambda p: (-int(p["year"]), p["id"]))
    for page in [p for p in papers] + [x for p in papers for x in p["parts"]] + (
            [trend] if trend else []):
        page["lead"] = T.unkey_lead(page["lead"])
    for p in papers:
        for part in p["parts"]:
            part["name"] = T.label(slug, p, part)
    return trend, papers


def _trend(slug, trend, papers):
    """The exam's trend page: the hand-written one where the papers carry no
    chapter table of their own (Excise), else the one counted from them."""
    if trend:
        return trend
    got = T.trend(slug, papers, slug)
    if not got:
        return None
    y = got["years"]
    span = y[0] if len(y) == 1 else f"{y[0]}–{y[-1]}"
    return {**got, "computed": True, "span": span,
            "date": max(p["date"] for p in papers),
            "facts": [(str(got["papers"]), ("ਪੇਪਰ", "Papers")),
                      (str(got["n"]), ("ਸਵਾਲ ਗਿਣੇ", "Questions read")),
                      (span, ("ਸਾਲ", "Years"))]}


def summary(slug):
    """What pyq.html needs to label an exam's card, or None."""
    trend, papers = _papers(slug)
    if not papers and not trend:
        return None
    trend = _trend(slug, trend, papers)
    return {"kind": "paper" if len(papers) == 1 and not trend
            else "trend" if trend else "papers",
            "papers": len(papers),
            "questions": sum(p["n"] for p in papers),
            # the paper pages below the exam's own, for the SEO and search gates
            "pages": [f"pyq/{slug}/{p['id']}/index.html" for p in papers]
            if trend or len(papers) > 1 else []}


# ------------------------------------------------------------- downloads -----
def _files(exam):
    """path -> (cell, kind, year) for every PDF of the exam."""
    out = {}
    for row in exam["papers"]:
        for c in row["papers"]:
            out[c["path"]] = (c, "paper", row["year"])
        for c in row["keys"]:
            out[c["path"]] = (c, "key", row["year"])
    return out


def _linked(paper):
    """The PDFs an analysis names itself, in order: (path, its own label)."""
    got, notes = [], []
    for part in paper["parts"]:
        for sec in part["sections"]:
            inner = _inner(sec)
            if _kind(inner) != "downloads":
                continue
            for href, label in re.findall(
                    r'<a class="dl" href="([^"]+)"[^>]*>.*?<b>(.*?)</b></a>', inner, re.S):
                path = unquote(unescape(href)).split("houseofaspirants.in/", 1)[-1].lstrip("/")
                if path not in [p for p, _ in got]:
                    got.append((path, _tidy(label)))
            for note in re.findall(r'<div class="fnd2">(.*?)</div>', inner, re.S):
                if note not in notes:
                    notes.append(note)
    return got, notes


def _owned(exam, papers):
    """Share the exam's PDFs out: paper id -> [(path, label)], plus the rest.

    A file goes to the analysis that names it; one no analysis names goes to
    the paper of its year when that year has exactly one, else to the exam."""
    files = _files(exam)
    owned, notes, used = {}, {}, set()
    for p in papers:
        owned[p["id"]], notes[p["id"]] = _linked(p)
        used.update(path for path, _ in owned[p["id"]])
    rest = []
    for path, (_, _, year) in files.items():
        if path in used:
            continue
        same = [p for p in papers if p["year"] == year]
        if len(same) == 1:
            owned[same[0]["id"]].append((path, ""))
        else:
            rest.append((path, ""))
    return files, owned, notes, rest


def _card(path, label, files, href_of):
    cell, kind, year = files.get(path, (None, None, ""))
    name = Path(path).name
    if kind is None:
        kind = "key" if "answer-key" in name else "paper"
    what = (bi("ਪ੍ਰਸ਼ਨ ਪੱਤਰ PDF", "Question paper PDF") if kind == "paper"
            else bi("ਸਹੀ ਜਵਾਬਾਂ ਦੀ PDF", "Correct answers PDF"))
    if not label:
        if cell:
            label = escape(str(cell.get("title") or name))
        else:
            label = escape(Path(name).stem.replace("-", " "))
    label = re.sub(r"(?:Official |Final |Provisional |Revised )*(?:answer[ -]?)?keys?\b", "Correct Answers",
                   label, flags=re.I)
    meta = []
    if cell and cell.get("pages"):
        meta.append(bi(f'{cell["pages"]} ਪੰਨੇ', f'{cell["pages"]} pages'))
    if cell and cell.get("sizeLabel"):
        meta.append(escape(cell["sizeLabel"]))
    href = escape(href_of(path))
    return (f'<div class="pya-dl"><span class="eyebrow">{what}</span><b>{label}</b>'
            + (f'<small>{" · ".join(meta)}</small>' if meta else "")
            + f'<span class="pya-dl-act"><button type="button" class="btn btn-soft btn-sm" '
              f'data-pdf-preview="{href}" data-pdf-title="{escape(text(label))}">'
              f'{bi("ਪੜ੍ਹੋ", "Read")}</button>'
              f'<a class="btn btn-primary btn-sm" href="{href}" download>'
              f'{bi("ਡਾਊਨਲੋਡ ↓", "Download ↓")}</a></span></div>')


def _downloads(items, notes, files, href_of, anchor="downloads", title=None, lead=None):
    order = {"paper": 0, "key": 1}
    items = sorted(items, key=lambda i: (
        -int((files.get(i[0]) or (0, 0, "0"))[2] or 0),
        order.get((files.get(i[0]) or (0, "key" if "answer-key" in i[0] else "paper"))[1], 1)))
    notes = [n for n in notes if not T.KEY_EN.search(n)]
    cards = "".join(_card(p, l, files, href_of) for p, l in items)
    title = title or bi("ਪ੍ਰਸ਼ਨ ਪੱਤਰ ਦੇ PDF", "Question paper PDFs")
    return (f'<section class="pya-sec" id="{anchor}"><div class="eyebrow">'
            f'{bi("ਡਾਊਨਲੋਡ", "Downloads")}</div><h2>{title}</h2>'
            + (f'<p class="lead">{lead}</p>' if lead else "")
            + f'<div class="pya-dls">{cards}</div>'
            + "".join(f'<div class="fnd2">{_tidy(n)}</div>' for n in notes)
            + "</section>")


# ------------------------------------------------------------- page parts ----
def _facts(facts):
    return ('<div class="facts">' + "".join(
        f'<div class="fact"><b>{_tidy(v)}</b><span>{bi(escape(pa), escape(en))}</span></div>'
        for v, (pa, en) in facts) + "</div>") if facts else ""


def _unkeyed(inner):
    """A hand-written section without its answer-key lines and columns."""
    inner = re.sub(r'<details class="faq">(?:(?!</details>).)*?</details>',
                   lambda m: "" if T.KEY_EN.search(re.sub(r"</summary>.*", "", m[0], flags=re.S))
                   else m[0], inner, flags=re.S)
    inner = re.sub(r'<p class="lead">(?:(?!</p>).)*?answer.key.*?</p>', "", inner, flags=re.S | re.I)
    # the tag sheet keeps question, subject, chapter and level
    def sheet(m):
        t = m[0]
        if '<span class="en">Key</span></th></tr>' not in t:
            return t
        return re.sub(r"<t([hd])[^>]*>(?:(?!<t[hd]).)*?</t\1></tr>", "</tr>", t, flags=re.S)
    return re.sub(r"<table>.*?</table>", sheet, inner, flags=re.S)


def _sections(page, suffix="", demote=False, drop=("downloads", "method", "key")):
    html, seen = [], set()
    for sec in page["sections"]:
        inner = _inner(sec)
        kind = _kind(inner)
        if kind in drop:
            continue
        inner = _unkeyed(_tidy(inner))
        if demote:
            inner = _demote(inner)
        anchor = f"{kind}{suffix}"
        attr = f' id="{anchor}"' if anchor not in seen and kind != "section" else ""
        seen.add(anchor)
        html.append(f'<section class="pya-sec"{attr}>{inner}</section>')
    if page.get("test"):
        html.append('<script type="application/json" data-pyq-test>'
                    + page["test"] + "</script>")
    return "\n".join(html), seen


def _method(pages):
    """One transparency block per page: each language's points, once."""
    out = {}
    for lang in ("pa", "en"):
        points = []
        for page in pages:
            for sec in page["sections"]:
                inner = _inner(sec)
                if _kind(inner) != "method":
                    continue
                m = re.search(rf'<ul class="meth {lang}">(.*?)</ul>', inner, re.S)
                for li in re.findall(r"<li>.*?</li>", _tidy(m.group(1)) if m else "", re.S):
                    li = T.unkey(li)
                    if li not in points:
                        points.append(li)
        out[lang] = "".join(points)
    if not any(out.values()):
        return ""
    return (f'<section class="pya-sec" id="method"><div class="eyebrow">'
            f'{bi("ਪਾਰਦਰਸ਼ਤਾ", "Transparency")}</div>'
            f'<h2>{bi("ਇਹ ਵਿਸ਼ਲੇਸ਼ਣ ਕਿਵੇਂ ਬਣਿਆ", "How this analysis was made")}</h2>'
            f'<ul class="meth pa" lang="pa">{out["pa"]}</ul>'
            f'<ul class="meth en">{out["en"]}</ul>'
            f'<p class="lead">{bi("ਵਿਸ਼ਲੇਸ਼ਣ:", "Analysis by")} '
            f'<a href="/author-gurpreet-singh">{bi("ਗੁਰਪ੍ਰੀਤ ਸਿੰਘ", "Gurpreet Singh")}</a>, '
            f'{bi("ਪੰਜਾਬ ਪੁਲਿਸ SI ਇਮਤਿਹਾਨ ਵਿੱਚ ਰੈਂਕ 2", "Rank 2 in the Punjab Police SI exam")}</p>'
            f'</section>')


NAV = {
    "findings": ("ਮੁੱਖ ਨਤੀਜੇ", "Key findings"), "subjects": ("ਵਿਸ਼ੇ", "Subjects"),
    "chapters": ("ਚੈਪਟਰ", "Chapters"), "level": ("ਮੁਸ਼ਕਲ ਪੱਧਰ", "Difficulty"),
    "heatmap": ("ਚੈਪਟਰ ਨਕਸ਼ਾ", "Chapter map"), "questions": ("ਅਸਲੀ ਸਵਾਲ", "Real questions"),
    "papers": ("ਸਾਰੇ ਪੇਪਰ", "All papers"),
    "downloads": ("PDF ਡਾਊਨਲੋਡ", "PDF downloads"),
}


def _nav(path, links):
    """In-page buttons. The page sets <base href="/">, so each names its page."""
    return ('<nav class="pya-nav" aria-label="On this page">' + "".join(
        f'<a href="{path}#{a}">{bi(escape(pa), escape(en))}</a>'
        for a, (pa, en) in links) + "</nav>")


def _part_sections(slug, paper, part, suffix=""):
    """A part in the model layout; the hand-written model keeps its own."""
    many = len(paper["parts"]) > 1
    if not T.parse(part):
        return _sections(part, suffix, demote=many)
    who = T.role(slug, paper, part)
    split_paper = any(T.role(slug, paper, p) == "qualifying" for p in paper["parts"])
    html, seen = T.sections(part, who, suffix, 3 if many else 2, split_paper, paper)
    if part.get("test"):
        html += ('<script type="application/json" data-pyq-test>' + part["test"] + "</script>")
    return html, seen


def _paper_body(slug, paper, path, own, notes, files, href_of):
    """(nav, html) of one paper: every part stacked, then method, then PDFs."""
    parts = paper["parts"]
    if len(parts) == 1:
        html, seen = _part_sections(slug, paper, parts[0])
        links = [(k, NAV[k]) for k in ("findings", "subjects", "chapters", "questions")
                 if k in seen]
    else:
        blocks, links = [], []
        for n, part in enumerate(parts, 1):
            inner, _ = _part_sections(slug, paper, part, f"-{n}")
            blocks.append(
                f'<div class="pya-part" id="part-{n}"><div class="pya-part-head">'
                f'<h2>{bi(escape(part["name"][0]), escape(part["name"][1]))}</h2>'
                f'<p>{bi(escape(part["lead"][0]), escape(part["lead"][1]))}</p>'
                f'{_facts(part["facts"])}</div>\n{inner}</div>')
            links.append((f"part-{n}", part["name"]))
        html = "\n".join(blocks)
    links.append(("downloads", NAV["downloads"]))
    html += "\n" + _method(parts)
    tail = _downloads(own, notes, files, href_of)
    return _nav(path, links), html, tail


def _bar(emh):
    total = sum(emh)
    if not total:
        return ""
    bits = "".join(
        f'<i class="{c}" style="width:{100 * v / total:.2f}%"></i>'
        for c, v in zip("emh", emh) if v)
    e, m, h = emh
    return (f'<span class="split" aria-hidden="true">{bits}</span>'
            f'<small>{bi(f"ਆਸਾਨ {e} · ਦਰਮਿਆਨੇ {m} · ਔਖੇ {h}", f"Easy {e} · Medium {m} · Hard {h}")}</small>')


def _name(paper):
    strip = lambda s, w: re.sub(rf"\s*·?\s*{w}$", "", s).strip()
    return (strip(paper["h1"][0], "ਪੇਪਰ ਵਿਸ਼ਲੇਸ਼ਣ"),
            strip(paper["h1"][1], "paper analysis"))


def _cards(slug, papers, skip=None, heading=None):
    rows = []
    for p in papers:
        if p["id"] == skip:
            continue
        pa, en = _name(p)
        q = p["n"]
        rows.append(
            f'<a class="pya-card" href="/pyq/{slug}/{p["id"]}">'
            f'<span class="eyebrow">{p["year"]} · {bi(f"{q} ਸਵਾਲ", f"{q} questions")}</span>'
            f'<b>{bi(escape(pa), escape(en))}</b>{_bar(p["emh"])}'
            f'<span class="pya-go">{bi("ਪੂਰਾ ਵਿਸ਼ਲੇਸ਼ਣ ਵੇਖੋ →", "See the full analysis →")}</span></a>')
    if not rows:
        return ""
    heading = heading or bi("ਹਰ ਪੇਪਰ ਦਾ ਵੱਖਰਾ ਵਿਸ਼ਲੇਸ਼ਣ", "Each paper, analysed on its own")
    return (f'<section class="pya-sec" id="papers"><div class="eyebrow">'
            f'{bi("ਸਾਲ-ਵਾਰ ਪੇਪਰ", "Papers by year")}</div><h2>{heading}</h2>'
            f'<div class="pya-cards">{"".join(rows)}</div></section>')


def _others(exam, doc_href):
    """Documents of the folder that are neither a paper nor a key."""
    rows = [f'<li><a href="{escape(doc_href(o))}">{escape(o["title"])}</a> '
            f'<small>{escape(str(o.get("sizeLabel") or ""))}</small></li>'
            for o in exam["others"]]
    if not rows:
        return ""
    return (f'<section class="pya-sec" id="documents"><h2>'
            f'{bi("ਇਸ ਇਮਤਿਹਾਨ ਦੇ ਹੋਰ ਦਸਤਾਵੇਜ਼", "Other documents for this exam")}</h2>'
            f'<ul class="pya-docs">{"".join(rows)}</ul></section>')


def _title(raw, limit=60):
    """The analysis' own title, shortened only when a search result would cut
    it: the bracketed detail goes first, then the long joint names."""
    t = re.sub(r"(?: –)? Paper Analysis$", "", raw)
    t = f"{t} Question Paper & Analysis" if not t.endswith("Paper") else f"{t} & Analysis"
    for step in (lambda s: s,
                 lambda s: s.replace("Senior Technical Assistant (", "STA ("),
                 lambda s: re.sub(r"\s*\((?!20\d\d)[^()]*\)", "", s),
                 lambda s: s.replace(" Intelligence Assistant & Constable",
                                     " Intelligence Constable"),
                 lambda s: re.sub(r" / .*?(?= 20\d\d)", "", s)):
        t = step(t)
        if len(t) <= limit:
            return t
    return t[:limit].rsplit(" ", 1)[0]


def _desc(lead, extras):
    """A 140-160 character description: the lead plus the clauses that fit."""
    best = lead
    for mask in range(1 << len(extras)):
        s = lead + "".join(x for i, x in enumerate(extras) if mask >> i & 1)
        if 140 <= len(s) <= 160:
            return s
        if len(s) <= 160 and len(s) > len(best):
            best = s
    return best


EXTRAS = [" Every question counted.", " Question paper PDF included.",
          " Easy, medium and hard split.", " In Punjabi and English.",
          " Real sample questions.", " Free to read.", " With PDFs."]


_QUALIFY = None


def _qualifying():
    """Every PSSSB Punjabi qualifying paper we have counted, newest first."""
    global _QUALIFY
    if _QUALIFY is None:
        _QUALIFY = []
        for d in sorted(SRC.glob("psssb-*")):
            papers = _papers(d.name)[1]
            many = len(papers) > 1 or any(d.glob("trend-*"))
            for p in papers:
                for n, part in enumerate(p["parts"], 1):
                    if T.parse(part) and T.role(d.name, p, part) == "qualifying":
                        url = f"/pyq/{d.name}" + (f"/{p['id']}" if many else "")
                        _QUALIFY.append((_name(p)[1], p["year"],
                                         url + (f"#part-{n}" if len(p["parts"]) > 1 else ""),
                                         T.parse(part), p["date"]))
        _QUALIFY.sort(key=lambda r: (-int(r[1]), r[0]))
    return _QUALIFY


def _pointer(slug, papers):
    """The note about the qualifying paper, for the PSSSB exams whose analysed
    papers were set before the rule."""
    if not slug.startswith("psssb-") or not papers or max(int(p["year"]) for p in papers) > 2022:
        return ""
    got = _qualifying()
    return T.qualifying_pointer(len(got), sum(r[3]["n"] for r in got)) if got else ""


def qualifying():
    """(page, exam) of /pyq/psssb-punjabi-qualifying-paper, or None."""
    got = _qualifying()
    if len(got) < 2:
        return None
    html, data = T.qualifying_page([r[:4] for r in got])
    years = sorted({r[1] for r in got})
    span = f"{years[0]}–{years[-1]}"
    path, k, n = T.QUALIFY_URL, len(got), data["n"]
    title = "PSSSB Punjabi Qualifying Paper: Previous Year Questions"
    exam = {"title": "PSSSB Punjabi Qualifying Paper", "organization": "PSSSB",
            "slug": path.rsplit("/", 1)[1]}
    links = [("findings", NAV["findings"]), ("subjects", NAV["subjects"]),
             ("chapters", NAV["chapters"]), ("papers", NAV["papers"])]
    return {
        "path": path, "file": path.strip("/") + "/index.html", "title": title,
        "crumbs": [("Punjabi Qualifying Paper", path)],
        "h1": ("PSSSB ਪੰਜਾਬੀ ਕੁਆਲੀਫਾਇੰਗ ਪੇਪਰ: ਪਿਛਲੇ ਸਾਲਾਂ ਦੇ ਸਵਾਲਾਂ ਦਾ ਵਿਸ਼ਲੇਸ਼ਣ",
               "PSSSB Punjabi qualifying paper: previous year questions analysed"),
        "lead": (f"{span} ਦੇ {k} ਪੇਪਰਾਂ ਦਾ ਭਾਗ A (ਪੰਜਾਬੀ) ਇੱਕੋ ਥਾਂ: {n} ਸਵਾਲ ਕਿਹੜੇ ਚੈਪਟਰਾਂ ਤੋਂ ਆਏ ਅਤੇ ਕਿਹੜੇ ਚੈਪਟਰ ਹਰ ਵਾਰ ਆਉਂਦੇ ਹਨ।",
                 f"Part A (Punjabi) of {k} papers from {span} in one place: which chapters the {n} questions came from, and which chapters come every time."),
        "facts": [(str(k), ("ਪੇਪਰ", "Papers")), (str(n), ("ਸਵਾਲ", "Questions")),
                  ("50%", ("ਪਾਸ ਹੋਣ ਲਈ", "To qualify")), (span, ("ਸਾਲ", "Years"))],
        "date": max(r[4] for r in got), "nav": _nav(path, links), "html": html,
        "tail": "", "test": False,
        "description": _desc(
            f"PSSSB Punjabi qualifying paper (Part A): {n} previous year questions from {k} papers, "
            f"counted chapter by chapter.", EXTRAS),
    }, exam


def build(exam, href_of, doc_href):
    """-> [page, ...] for an exam that has an analysis, [] for one that does
    not. The first page is the exam's own (/pyq/<slug>)."""
    slug = exam["slug"]
    trend, papers = _papers(slug)
    if not trend and not papers:
        return []
    trend = _trend(slug, trend, papers)
    files, owned, notes, rest = _owned(exam, papers)
    short = re.sub(r" (Previous Year Papers|Papers & Syllabus|Papers)$", "", exam["title"])
    path = f"/pyq/{slug}"
    pages = []

    def paper_page(p, url_path, title, crumbs, extra=""):
        nav, html, tail = _paper_body(slug, p, url_path, owned[p["id"]], notes[p["id"]],
                                      files, href_of)
        single = p["parts"][0] if len(p["parts"]) == 1 else None
        total = p["n"]
        parts = f" in {len(p['parts'])} parts" if len(p["parts"]) > 1 else ""
        base = re.sub(r" (Question )?(Paper )?& Analysis$", "", _title(p["title"]))
        year = p["year"]
        subject = base if year in base else f"{base} {year}"
        return {
            "path": url_path, "file": url_path.strip("/") + "/index.html",
            "title": title, "crumbs": crumbs, "h1": p["h1"], "lead": p["lead"],
            "facts": single["facts"] if single else p["facts"],
            "date": p["date"], "nav": nav, "html": html + extra, "tail": tail,
            "test": any(x.get("test") for x in p["parts"]),
            "description": _desc(
                f"{subject} previous year question paper: {total} questions{parts}, "
                f"counted by chapter and difficulty.", EXTRAS),
        }

    if len(papers) == 1 and not trend:
        p = papers[0]
        extra = _pointer(slug, papers) + _others(exam, doc_href)
        page = paper_page(p, path, "", [(short, path)], extra)
        page["title"] = next((x for x in (
            f"{short} {p['year']} Previous Year Question Paper (PYQ)",
            f"{short} {p['year']} Previous Year Question Paper",
            f"{short} {p['year']} Question Paper & Analysis",
            f"{short} {p['year']} Question Paper",
            f"{short} Question Paper {p['year']}") if len(x) <= 60), exam["title"])
        if rest:
            page["tail"] += _downloads(rest, [], files, href_of, "more-pdfs",
                                       bi("ਇਸ ਇਮਤਿਹਾਨ ਦੇ ਹੋਰ PDF", "More question paper PDFs of this exam"))
        pages.append(page)
        return pages

    main_title = next((x for x in (
        f"{short} Previous Year Question Papers (PYQ)",
        f"{short} Previous Year Question Papers",
        f"{short} Previous Year Papers (PYQ)") if len(x) <= 60), exam["title"])
    years = sorted({p["year"] for p in papers})
    span = years[0] if len(years) == 1 else f"{years[0]}–{years[-1]}"
    total = sum(p["n"] for p in papers)
    if trend and trend.get("computed"):
        cards = _cards(slug, papers)
        links = [("papers", NAV["papers"])] + trend["links"]
        html = cards + "\n" + trend["html"] + "\n" + _method([x for p in papers for x in p["parts"]])
        n = trend["papers"]
        h1 = (f"{short}: ਪਿਛਲੇ ਸਾਲਾਂ ਦੇ ਪੇਪਰ ਤੇ ਰੁਝਾਨ", f"{short}: previous year question papers (PYQ) and trend")
        lead = (f"{trend['span']} ਦੇ {n} ਪੇਪਰ, {trend['n']} ਸਵਾਲ ਪੜ੍ਹ ਕੇ ਗਿਣੇ: ਕਿਹੜੇ ਚੈਪਟਰ ਵਾਰ-ਵਾਰ ਆਏ, ਕਿਹੜਾ ਵਿਸ਼ਾ ਵਧਿਆ "
                f"ਤੇ ਪੇਪਰ ਕਿੰਨਾ ਔਖਾ ਹੋਇਆ।",
                f"{n} papers from {trend['span']}, {trend['n']} questions read and counted: which chapters keep "
                f"coming, which subject grew and how hard the paper became.")
        facts, date, total = trend["facts"], trend["date"], trend["n"]
    elif trend:
        body, seen = _sections(trend, drop=("method", "downloads"))
        links = [("papers", NAV["papers"])] + [
            (k, NAV[k]) for k in ("findings", "subjects", "level", "heatmap") if k in seen]
        # The cards are how a reader moves on to one paper, so they follow the
        # trend's key findings rather than its last table.
        cards = _cards(slug, papers)
        first, sep, more = body.partition("</section>")
        html = (f"{first}{sep}\n{cards}{more}" if 'id="findings"' in first
                else f"{body}\n{cards}") + "\n" + _method([trend])
        h1, lead, facts = trend["h1"], trend["lead"], trend["facts"]
        total = _num(facts, "Questions read", "Questions tagged") or total
        date = trend["date"]
    else:
        links = [("papers", NAV["papers"])]
        html = _cards(slug, papers) + "\n" + _method(
            [x for p in papers for x in p["parts"]])
        n = len(papers)
        yr = span
        h1 = (f"{short}: ਪਿਛਲੇ ਸਾਲਾਂ ਦੇ ਪੇਪਰਾਂ ਦਾ ਵਿਸ਼ਲੇਸ਼ਣ", f"{short}: previous year question papers (PYQ) and analysis")
        lead = (f"{yr} ਦੇ {n} ਪੇਪਰ, {total} ਸਵਾਲ। ਹਰ ਪੇਪਰ ਵੱਖਰੇ ਪੰਨੇ 'ਤੇ ਹੈ: ਕਿਸ ਚੈਪਟਰ ਤੋਂ ਕਿੰਨੇ "
                f"ਸਵਾਲ ਆਏ, ਕਿੰਨੇ ਔਖੇ ਸਨ, ਅਤੇ ਅਸਲੀ ਸਵਾਲ।",
                f"{n} papers from {yr}, {total} questions. Each paper has its own page: how many "
                f"questions each chapter gave, how hard they were, and real questions from it.")
        facts = [(str(n), ("ਪੇਪਰ", "Papers")), (str(total), ("ਸਵਾਲ", "Questions")),
                 (span, ("ਸਾਲ", "Years"))]
        date = max(p["date"] for p in papers)
    html += _pointer(slug, papers) + _others(exam, doc_href)
    tail = ""
    if rest:
        links.append(("downloads", NAV["downloads"]))
        tail = _downloads(
            rest, [], files, href_of, "downloads",
            bi("ਇਸ ਇਮਤਿਹਾਨ ਦੇ ਹੋਰ PDF", "More question paper PDFs of this exam"),
            bi("ਹਰ ਪੇਪਰ ਦਾ ਆਪਣਾ PDF ਉਸ ਦੇ ਵਿਸ਼ਲੇਸ਼ਣ ਵਾਲੇ ਪੰਨੇ ਦੇ ਥੱਲੇ ਹੈ। ਬਾਕੀ ਫ਼ਾਈਲਾਂ ਇੱਥੇ ਹਨ।",
               "Each analysed paper has its own PDF at the foot of its page. The remaining files are here."))
    pages.append({
        "path": path, "file": f"pyq/{slug}/index.html", "title": main_title,
        "crumbs": [(short, path)], "h1": h1, "lead": lead, "facts": facts, "date": date,
        "nav": _nav(path, links), "html": html, "tail": tail, "test": False,
        "description": _desc(
            f"{short} previous year question papers, {span.replace('–', ' to ')}: {total} questions"
            + (" compared by subject and chapter." if trend else " counted by chapter."),
            EXTRAS)})
    titles = {main_title}
    for p in papers:
        url = f"{path}/{p['id']}"
        title = _title(p["title"])
        if title in titles:
            title = p["title"][:60].rsplit(" ", 1)[0]
        titles.add(title)
        more = _cards(slug, papers, skip=p["id"],
                      heading=bi("ਇਸੇ ਇਮਤਿਹਾਨ ਦੇ ਹੋਰ ਪੇਪਰ", "Other papers of this exam"))
        pages.append(paper_page(p, url, title,
                                [(short, path), (_name(p)[1], url)], more))
    return pages


def main_html(page, exam):
    trail = ('<a href="index.html">Home</a><span>/</span>'
             '<a href="pyq.html">Previous Year Questions</a>')
    for n, (name, url) in enumerate(page["crumbs"], 1):
        trail += ("<span>/</span>" + (f"<span>{escape(name)}</span>" if n == len(page["crumbs"])
                                      else f'<a href="{url}">{escape(name)}</a>'))
    return f"""  <main id="main" class="pya">
    <section class="page-hero">
      <div class="container">
        <nav class="breadcrumb" aria-label="Breadcrumb">{trail}</nav>
        <span class="eyebrow">{escape(exam["organization"])} · {bi("ਪੇਪਰ ਵਿਸ਼ਲੇਸ਼ਣ", "Paper analysis")}</span>
        <h1>{bi(escape(page["h1"][0]), escape(page["h1"][1]))}</h1>
        <p class="muted">{bi(escape(page["lead"][0]), escape(page["lead"][1]))}</p>
        {_facts(page["facts"])}
        {page["nav"]}
      </div>
    </section>
    <div class="container pya-body">
{page["html"]}
{page["tail"]}
    </div>
  </main>
"""


# ------------------------------------------------------------- redirects -----
OLD_RE = re.compile(r"^/pyq/([^/]+)/([^/]+)(?:/paper-\d+)?$")


def sync_redirects(exams, live):
    """vercel.json: every old address under /pyq/<exam>/ answers with a 301 to
    the page that replaced it, and none shadows a page that exists.

    The old addresses are the ones in config/published-urls.txt, so an exam
    that gains a second paper moves its own redirects on the next build."""
    cfg_path, ledger = ROOT / "vercel.json", ROOT / "config" / "published-urls.txt"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    slugs = {e["slug"] for e in exams}
    want = {}
    for url in ledger.read_text(encoding="utf-8").splitlines():
        m = OLD_RE.match(url.strip())
        if not m or m[1] not in slugs or url.strip() in live:
            continue
        paper = f"/pyq/{m[1]}/{m[2]}"
        want[url.strip()] = paper if paper in live else f"/pyq/{m[1]}"
    rows, changed = [], False
    for r in cfg["redirects"]:
        src = r["source"]
        m = OLD_RE.match(src)
        if m and m[1] in slugs:
            if src in live:                      # the page is back
                changed = True
                continue
            if src in want:
                if r["destination"] != want[src]:
                    r = {**r, "destination": want[src]}
                    changed = True
                want.pop(src)
        rows.append(r)
    for src in sorted(want):
        rows.append({"source": src, "destination": want[src], "statusCode": 301})
        changed = True
    if changed:
        cfg["redirects"] = rows
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
    return changed
