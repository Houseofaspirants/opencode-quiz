#!/usr/bin/env python3
"""pyq_template.py - the one layout every paper analysis is shown in.

The model is /pyq/psssb-excise-taxation-inspector: big-number cards, the
difficulty bar, the subject bars, a card of chapter bars per subject, advice
and solved questions; and, for an exam with several papers, a trend that never
mixes a qualifying paper with the paper that decides merit.

Everything here is worked out from one thing: the chapter table
(<table class="gt">) an analysis carries. No count is typed in this file, so a
new paper gets the layout, and its place in the trend, by having that table.

    parse(part)                  the table as a tree of counts
    role(exam, paper, part)      merit | qualifying | p1 | p2
    sections(part, ...)          the paper page's sections for one part
    trend(slug, papers, name)    the exam page's trend, or None
"""
import re
from collections import Counter, OrderedDict
from html import escape, unescape

SPAN = r'<span class="{0}"(?: lang="pa")?>(.*?)</span>'
DOT = {"pa": "।", "en": "."}

# Papers of one exam that test different subjects are not a trend.
NO_TREND = {"pstet", "psssb-senior-technical-assistant", "punjab-master-cadre"}

# Exams whose Punjabi paper comes first and is qualifying under that rule.
SPLIT = ("psssb-", "punjab-ett-teacher")

# The 28 October 2022 rule (notification G.S.R.72, matriculation-level Punjabi,
# 50% to qualify, marks outside the merit) is quoted from PSSSB's own
# advertisements and syllabi; Punjab Police says the same of its last paper.
QUALIFY_NOTE = (
    "ਇਹ ਪੇਪਰ ਸਿਰਫ਼ ਕੁਆਲੀਫਾਇੰਗ ਹੈ: ਪਾਸ ਹੋਣ ਲਈ 50% ਅੰਕ ਚਾਹੀਦੇ ਹਨ ਅਤੇ ਇਸਦੇ ਅੰਕ ਮੈਰਿਟ ਵਿੱਚ ਨਹੀਂ ਜੁੜਦੇ।",
    "This paper is only qualifying: 50% marks are needed to pass it, and its marks are not added to the merit.")
MERIT_NOTE = (
    "ਮੈਰਿਟ ਇਸੇ ਪੇਪਰ ਦੇ ਅੰਕਾਂ ਨਾਲ ਬਣਦੀ ਹੈ, ਇਸ ਲਈ ਤਿਆਰੀ ਦਾ ਵੱਡਾ ਹਿੱਸਾ ਇਸੇ ਨੂੰ ਦਿਓ।",
    "The merit is built on this paper's marks, so it deserves the larger share of your preparation.")

# Two names the older analyses used for one chapter.
ALIAS = {
    "Sikh Raj & Ranjit Singh": "Sikh Empire & Misls",
    "Networks & Protocols": "OSI / TCP-IP & Protocols",
    "Programming": "C Programming",
    "Data Structures & Algorithms": "Data Structures",
    "Punjabi→English": "Punjabi→English Translation",
}


def bi(pa, en):
    return f'<span class="pa" lang="pa">{pa}</span><span class="en">{en}</span>'


def x2(pair):
    return bi(escape(pair[0], quote=False), escape(pair[1], quote=False))


def text(src):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", src or ""))).strip()


def pair(src):
    pa = re.search(SPAN.format("pa"), src, re.S)
    en = re.search(SPAN.format("en"), src, re.S)
    pa, en = text(pa[1]) if pa else "", text(en[1]) if en else ""
    plain = "" if pa or en else text(src)
    return pa or en or plain, en or pa or plain


# ------------------------------------------------------- answer-key wording ---
# The pages name no answer key (the owner's rule). These take the wording out
# of the analyses as they were written; solved questions keep their answers.
KEY_EN = re.compile(r"answer.?key|final key|first key|revised key|proposed key|provisional key"
                    r"|\(key only\)|✕ in the key|the key itself|as a key\b|board['’]s key|Set [A-D] key", re.I)
KEY_PA = re.compile(r"answer.?key|ਆਂਸਰ ਕੀ|(?:ਸੋਧੀ|ਅੰਤਿਮ|ਪਹਿਲੀ|ਪ੍ਰਸਤਾਵਿਤ|ਸਰਕਾਰੀ|ਅਧਿਕਾਰਤ|ਇਹ)(?: ਹੋਈ)? ਕੀ(?=[\s,;।]|$)"
                    r"|\) ਕੀ |ਕੀ (?:ਜਾਰੀ|ਵਿੱਚ ਹੀ)|ਬੋਰਡ ਦੀ ਕੀ|ਕੀ ਨਹੀਂ ਮੰਨਿਆ|key ਅਨੁਸਾਰ", re.I)
METHOD_CUTS = [
    r" ਅਤੇ ਉਸ ਸੀਰੀਜ਼ ਦੀ ਅਧਿਕਾਰਤ(?: ਫ਼ਾਈਨਲ)? answer key",
    r" ਅਤੇ ਬੋਰਡ ਦੀ(?: ਸੋਧੀ ਹੋਈ \(revised\))? answer key(?:, ਸੈੱਟ [A-D])?",
    r" \([^()]*answer key[^()]*\)", r"\s*ਇਸ ਪੇਪਰ ਦੀ ਅਧਿਕਾਰਤ answer key ਸਾਡੇ ਕੋਲ ਨਹੀਂ।",
    r" and the (?:official (?:final )?|board['’]s (?:revised )?)answer key(?: for (?:that|Set) (?:series/set|booklet series|[A-D]))?",
    r"\s*We do not hold an official answer key for this paper\.", r" \(key only\)",
    r",? (?:ਅੰਤਿਮ|ਆਰਜ਼ੀ|final|provisional) key",
]


def unkey(s):
    """An HTML fragment without its answer-key clauses."""
    for cut in METHOD_CUTS:
        s = re.sub(cut, "", s)
    return s


def unkey_lead(p):
    """(pa, en) of a lead without the sentences that are about a key. The two
    languages say the same thing sentence by sentence, so they go together."""
    out = []
    for s, pat, end in ((p[0], KEY_PA, "।"), (p[1], KEY_EN, ".")):
        bits = re.split(rf"(?<={re.escape(end)})\s+", s)
        out.append(" ".join(b for b in bits if not pat.search(b)).strip())
    return out[0] or p[0], out[1] or p[1]


# ---------------------------------------------------------------- parsing ----
def parse(part):
    """{"n", "emh", "rated", "tree": [(subject, n, emh, [(sub, n, emh,
    [(chapter, n, emh, questions)])])]} from the part's chapter table."""
    if "_parsed" in part:
        return part["_parsed"]
    got = None
    for sec in part["sections"]:
        m = re.search(r'<table class="gt">(.*?)</table>', sec, re.S)
        if not m:
            continue
        tree = []
        for cls, row in re.findall(r'<tr(?: class="(s|ss)")?>(.*?)</tr>', m[1], re.S):
            td = re.findall(r"<td([^>]*)>(.*?)</td>", row, re.S)
            if len(td) < 3:
                continue
            emh = [0, 0, 0]
            for k, v in re.findall(r'<i class="([emh])"[^>]*>(.*?)</i>', td[1][1], re.S):
                emh["emh".index(k)] = int(text(v) or 0)
            name, n = pair(td[0][1]), int(text(td[2][1]))
            qs = re.search(r'data-q="([^"]*)"', td[0][0])
            if cls == "s":
                tree.append((name, n, emh, []))
            elif cls == "ss":
                tree[-1][3].append((name, n, emh, []))
            else:
                tree[-1][3][-1][3].append((name, n, emh, qs[1] if qs else ""))
        tree, img = _images(tree)
        total = [sum(s[2][i] for s in tree) for i in range(3)]
        got = {"n": sum(s[1] for s in tree), "emh": total, "img": img,
               "rated": sum(total) + img == sum(s[1] for s in tree), "tree": tree}
        break
    part["_parsed"] = got
    return got


# Questions a police response sheet prints as a picture: their section is known,
# their chapter and level were never read. They count in the subject's total and
# nowhere else, so no subject seems to grow only because its text was readable.
IMG = ("ਤਸਵੀਰ ਵਾਲੇ ਸਵਾਲ (ਚੈਪਟਰ ਨਹੀਂ ਗਿਣਿਆ)", "Picture questions (chapter not counted)")
IMG_SUBJECT = {"GK": ("ਜਨਰਲ ਅਵੇਅਰਨੈਸ", "General Awareness"),
               "Punjabi": ("ਪੰਜਾਬੀ ਭਾਸ਼ਾ", "Punjabi Language"),
               "Quant": ("ਕੁਆਂਟੀਟੇਟਿਵ ਐਪਟੀਚਿਊਡ", "Quantitative Aptitude")}


def _images(tree):
    pics = [c for s in tree if s[0][1].startswith("Image-based") for g in s[3] for c in g[3]]
    tree = [s for s in tree if not s[0][1].startswith("Image-based")]
    for name, n, _, _ in pics:
        to = IMG_SUBJECT[name[1].split(" ")[0]]
        i = next((i for i, s in enumerate(tree) if s[0][1] == to[1]), None)
        if i is None:
            tree.append((to, 0, [0, 0, 0], []))
            i = len(tree) - 1
        s = tree[i]
        tree[i] = (s[0], s[1] + n, s[2], s[3] + [(IMG, n, [0, 0, 0], [(IMG, n, [0, 0, 0], "")])])
    return sorted(tree, key=lambda s: -s[1]), sum(p[1] for p in pics)


def img_note(k):
    return (f'<p class="lead">{bi(f"{k} ਸਵਾਲ ਪੇਪਰ ਦੀ PDF ਵਿੱਚ ਤਸਵੀਰ ਵਜੋਂ ਹਨ। ਉਹ ਆਪਣੇ ਵਿਸ਼ੇ ਦੀ ਗਿਣਤੀ ਵਿੱਚ ਹਨ, ਪਰ ਚੈਪਟਰ ਅਤੇ ਮੁਸ਼ਕਲ ਪੱਧਰ ਵਿੱਚ ਨਹੀਂ।", f"{k} questions are printed as pictures in the paper PDF. They count in their subject, but not in the chapters or the difficulty.")}</p>'
            if k else "")


def chapters(data):
    """[(subject, sub, chapter, n, emh, qs)], busiest first."""
    rows = [(s[0], g[0], c[0], c[1], c[2], c[3])
            for s in data["tree"] for g in s[3] for c in g[3] if c[0] != IMG]
    return sorted(rows, key=lambda r: -r[3])


PUNJABI = {"Punjabi Language", "Punjab History & Culture"}


def role(slug, paper, part):
    en = part["name"][1] + " " + part["lead"][1]
    if slug.startswith("punjab-police"):
        m = re.match(r"Paper[ -](III|II|I|1|2|3)\b", part["name"][1])
        num = {"I": 1, "II": 2, "III": 3}.get(m[1], m[1]) if m else 0
        if re.search(r"qualifying", part["name"][1], re.I):
            return "qualifying"
        return f"p{num}" if num and slug in TWO_MERIT else "merit"
    if re.search(r"qualifying", en, re.I):
        return "qualifying"
    data = parse(part)
    if (data and slug.startswith(SPLIT) and len(paper["parts"]) > 1
            and {s[0][1] for s in data["tree"]} <= PUNJABI):
        return "qualifying"
    return "merit"


# Both papers of these two count towards the merit (their notifications).
TWO_MERIT = {"punjab-police-sub-inspector", "punjab-police-head-constable"}

ROLE_NAME = {
    "merit": ("ਮੈਰਿਟ ਵਾਲਾ ਪੇਪਰ", "The merit paper"),
    "qualifying": ("ਪੰਜਾਬੀ ਕੁਆਲੀਫਾਇੰਗ ਪੇਪਰ", "The Punjabi qualifying paper"),
    "p1": ("ਪੇਪਰ 1 (ਮੈਰਿਟ)", "Paper 1 (merit)"),
    "p2": ("ਪੇਪਰ 2 (ਮੈਰਿਟ)", "Paper 2 (merit)"),
}
ROLE_ORDER = ["merit", "p1", "p2", "qualifying"]


def label(slug, paper, part):
    """The part's name on the page: which paper it is and whether it counts."""
    pa, en = part["name"]
    if len(paper["parts"]) < 2 or not slug.startswith(SPLIT) or "Paper 1 ·" in en:
        return pa, en
    q = re.search(r"Q\d+–\d+", en)
    tail = f", {q[0]}" if q else ""
    if role(slug, paper, part) == "qualifying":
        return f"ਪੇਪਰ 1 · ਪੰਜਾਬੀ (ਕੁਆਲੀਫਾਇੰਗ{tail})", f"Paper 1 · Punjabi (qualifying{tail})"
    if slug == "punjab-ett-teacher":
        return "ਪੇਪਰ 2 (ਮੈਰਿਟ)", "Paper 2 (merit)"
    bc = "Parts B and C" in en
    return (f"ਪੇਪਰ 2 · {'ਭਾਗ B ਤੇ C' if bc else 'ਭਾਗ B'} (ਮੈਰਿਟ{tail})",
            f"Paper 2 · {'Parts B and C' if bc else 'Part B'} (merit{tail})")


# ------------------------------------------------------------- small parts ---
def sec(anchor, eyebrow, title, body, h=2, lead=None):
    idx = f' id="{anchor}"' if anchor else ""
    return (f'<section class="pya-sec"{idx}><div class="eyebrow">{x2(eyebrow)}</div>'
            f'<h{h}>{x2(title)}</h{h}>'
            + (f'<p class="lead">{x2(lead)}</p>' if lead else "") + body + "</section>")


def split(emh):
    t = sum(emh) or 1
    return '<div class="split">' + "".join(
        f'<i class="{k}" style="width:{v * 100 / t:.2f}%"><b>{v}</b></i>'
        for k, v in zip("emh", emh) if v) + "</div>"


def legend(emh):
    t = sum(emh) or 1
    bits = []
    for k, v, pa, en in zip("emh", emh, ("ਆਸਾਨ", "ਦਰਮਿਆਨੇ", "ਔਖੇ"), ("Easy", "Medium", "Hard")):
        var = {"e": "--pe", "m": "--pm", "h": "--ph"}[k]
        bits.append(f'<span><i style="background:var({var})"></i>{bi(pa, en)} {v} · {v * 100 / t:.0f}%</span>')
    return f'<div class="legend">{"".join(bits)}</div>'


def listing(rows, k, i):
    return ", ".join(f"{r[2][i]} ({r[3]})" for r in rows[:k])


def card(num, pa, en):
    """One big-number card. `pa` and `en` are "bold lead|rest"."""
    def one(s):
        b, _, rest = s.partition("|")
        return f"<b>{escape(b, quote=False)}</b> {escape(rest, quote=False)}"
    head = f'<span class="n">{escape(str(num))}</span>' if num else ""
    return f"<div>{head}{bi(one(pa), one(en))}</div>"


def pct(n, t):
    return f"{n * 100 / t:.0f}%"


# ---------------------------------------------------------- one paper part ---
def takeaways(data, who):
    n, rows = data["n"], chapters(data)
    tops = data["tree"] if len(data["tree"]) > 1 else data["tree"][0][3]
    tops = sorted(tops, key=lambda s: -s[1])
    out = [card(" · ".join(str(s[1]) for s in tops[:3]),
                "ਸਵਾਲਾਂ ਦੀ ਵੰਡ:|" + "; ".join(f"{s[0][0]} {s[1]} ({pct(s[1], n)})" for s in tops[:3]) + "।",
                "Where the questions came from:|" + "; ".join(f"{s[0][1]} {s[1]} ({pct(s[1], n)})" for s in tops[:3]) + ".")]
    k = sum(r[3] for r in rows[:4])
    out.append(card(f"{k} / {n}",
                    f"ਸਿਰਫ਼ ਚਾਰ ਚੈਪਟਰਾਂ ਤੋਂ {k} ਸਵਾਲ:|{listing(rows, 4, 0)}।",
                    f"{k} questions from just four chapters:|{listing(rows, 4, 1)}."))
    pj = sum(s[1] for s in data["tree"] if s[0][1] in PUNJABI) + sum(
        g[1] for s in data["tree"] for g in s[3] if g[0][1] == "Punjab GK")
    if who != "qualifying" and len(data["tree"]) > 2 and pj >= 10:
        out.append(card(pj, f"ਪੰਜਾਬ ਤੇ ਪੰਜਾਬੀ:|ਪੰਜਾਬੀ ਭਾਸ਼ਾ, ਪੰਜਾਬ ਇਤਿਹਾਸ, ਸੱਭਿਆਚਾਰ ਤੇ ਪੰਜਾਬ ਜੀ.ਕੇ. ਮਿਲਾ ਕੇ {pct(pj, n)} ਪੇਪਰ।",
                        f"Punjab and Punjabi:|language, history, culture and Punjab GK together made {pct(pj, n)} of the paper."))
    ca = sum(g[1] for s in data["tree"] for g in s[3] if g[0][1] == "Current Affairs")
    if ca >= 4:
        top = sorted((r for r in rows if r[1][1] == "Current Affairs"), key=lambda r: -r[3])
        out.append(card(ca, f"ਕਰੰਟ ਅਫੇਅਰਜ਼:|{listing(top, 3, 0)}।", f"Current affairs:|{listing(top, 3, 1)}."))
    if data["rated"]:
        big = [s for s in data["tree"] if s[1] >= 5 and s[2][2] > 1]
        if big and len(data["tree"]) > 1:
            s = max(big, key=lambda s: s[2][2] / s[1])
            out.append(card(f"{s[2][2]} / {s[1]}", f"ਸਭ ਤੋਂ ਔਖਾ ਹਿੱਸਾ {s[0][0]}:|{s[1]} ਵਿੱਚੋਂ {s[2][2]} ਸਵਾਲ ਔਖੇ ਸਨ।",
                            f"Hardest section, {s[0][1]}:|{s[2][2]} of its {s[1]} questions were hard."))
    one = sum(1 for r in rows if r[3] == 1)
    out.append(card(len(rows), f"ਵੱਖ-ਵੱਖ ਚੈਪਟਰ:|ਇਨ੍ਹਾਂ ਵਿੱਚੋਂ {one} ਤੋਂ ਸਿਰਫ਼ ਇੱਕ-ਇੱਕ ਸਵਾਲ ਆਇਆ।",
                    f"different chapters:|{one} of them gave just one question each."))
    return out


AUTO = re.compile(r"^(?:\d+\.\s*)?(Split of the|The busiest chapters|The three busiest|By our rating|Our rating"
                  r"|.* was the hardest section|We have not rated|The board gave|In the revised key)", re.I)


def own_findings(part):
    """What a person added beyond the counts: kept, as cards."""
    out = []
    for s in part["sections"]:
        if 'class="fnd2"' not in s or 'class="dl"' in s:
            continue
        for f in re.findall(r'<div class="fnd2">(.*?)</div>', s, re.S):
            p = pair(f)
            if not AUTO.match(p[1]) and not KEY_EN.search(p[1]):
                out.append(f"<div>{x2(p)}</div>")
    return out


def subject_bars(tree):
    top = max(s[1] for s in tree)
    total = sum(s[1] for s in tree)
    rows = ""
    for name, n, emh, _ in tree:
        bar = "".join(f'<i class="{k}" style="width:{v * 100 / sum(emh):.2f}%"><b>{v}</b></i>'
                      for k, v in zip("emh", emh) if v) if sum(emh) else (
            '<i style="width:100%;background:var(--brand)"></i>')
        rows += (f'<div class="sb"><div class="sbn">{x2(name)}</div><div class="split" style="width:'
                 f'{max(12, n * 100 / top):.1f}%">{bar}</div><div class="sbv">{n} <small>· {pct(n, total)}</small></div></div>')
    return rows


def chapter_cards(data, h):
    total = data["n"]
    top = max(r[3] for r in chapters(data))
    out = []
    for name, n, emh, subs in data["tree"]:
        body = ""
        for g in subs:
            if len(subs) > 1:
                body += f'<div class="sub chg">{x2(g[0])} <small>{g[1]}</small></div>'
            for c in g[3]:
                qs = (f'<div class="chq">{bi("ਸਵਾਲ", "Questions")} {escape(c[3])}</div>' if c[3] else "")
                body += (f'<div class="ch"><div>{x2(c[0])}</div><div class="chb"><div class="chf" style="width:'
                         f'{c[1] * 100 / top:.0f}%"></div></div><div class="chv">{c[1]}</div>{qs}</div>')
        out.append(f'<div class="card"><header><h{h}>{x2(name)}</h{h}><span class="big">{n} '
                   f'<small>{pct(n, total)}</small></span></header>'
                   f'{split(emh) if sum(emh) else ""}{body}</div>')
    return f'<div class="cards">{"".join(out)}</div>'


def advice(data, who, h):
    rows, n = chapters(data), data["n"]
    li = []
    run, first = 0, []
    for r in rows:
        if len(first) >= 8 or (run >= n * .4 and len(first) >= 4):
            break
        first.append(r)
        run += r[3]
    li.append((f"ਇੱਥੋਂ ਸ਼ੁਰੂ ਕਰੋ:|{listing(first, 8, 0)}। ਇਹ {len(first)} ਚੈਪਟਰ {n} ਵਿੱਚੋਂ {run} ਸਵਾਲ ਦਿੰਦੇ ਹਨ।",
               f"Start here:|{listing(first, 8, 1)}. These {len(first)} chapters gave {run} of the {n} questions."))
    if data["rated"]:
        easy = sorted((r for r in rows if r[4][0] >= 2), key=lambda r: -r[4][0])[:5]
        if easy:
            f = lambda i: ", ".join(f"{r[2][i]} ({r[4][0]})" for r in easy)
            li.append((f"ਪੱਕੇ ਅੰਕ:|ਆਸਾਨ ਸਵਾਲ ਸਭ ਤੋਂ ਵੱਧ ਇੱਥੋਂ ਆਏ: {f(0)}। ਇੱਥੇ ਕੋਈ ਅੰਕ ਨਾ ਛੱਡੋ।",
                       f"Sure marks:|most of the easy questions came from {f(1)}. Drop nothing here."))
        hard = sorted((r for r in rows if r[4][2]), key=lambda r: -r[4][2])[:5]
        if hard:
            f = lambda i: ", ".join(f"{r[2][i]} ({r[4][2]})" for r in hard)
            li.append((f"ਸਮਾਂ ਬਚਾ ਕੇ ਰੱਖੋ:|ਔਖੇ ਸਵਾਲ ਇੱਥੋਂ ਆਏ: {f(0)}। ਇਨ੍ਹਾਂ ਨੂੰ ਪੇਪਰ ਵਿੱਚ ਅਖੀਰ 'ਤੇ ਕਰੋ।",
                       f"Keep time for these:|the hard questions came from {f(1)}. Leave them for the end of the paper."))
    if who == "qualifying":
        need = (n + 1) // 2
        li.append((f"ਟੀਚਾ {need} ਅੰਕ:|{n} ਵਿੱਚੋਂ {need} ਸਹੀ ਚਾਹੀਦੇ ਹਨ। ਇਹ ਪੱਕੇ ਹੋ ਜਾਣ ਤਾਂ ਬਾਕੀ ਸਮਾਂ ਮੈਰਿਟ ਵਾਲੇ ਪੇਪਰ ਨੂੰ ਦਿਓ।",
                   f"Aim for {need}:|you need {need} of {n}. Once that is safe, give the rest of your time to the merit paper."))
    rows_ = "".join(f"<li>{bi(*(f'<b>{escape(b, quote=False)}</b> {escape(r, quote=False)}' for b, _, r in (s.partition('|') for s in one)))}</li>"
                    for one in li)
    return (f'<div class="take"><h{h}>{bi("ਤਿਆਰੀ ਲਈ ਸਲਾਹ", "Preparation advice")}</h{h}><ol>{rows_}</ol></div>')


def faqs(part, data, who, paper):
    """The analysis' own questions, less the one about the key, plus whether
    the marks count and how hard the paper was."""
    out = []
    if who == "qualifying":
        out.append((("ਕੀ ਇਸ ਪੇਪਰ ਦੇ ਅੰਕ ਮੈਰਿਟ ਵਿੱਚ ਜੁੜਦੇ ਹਨ?", "Do this paper's marks count towards merit?"),
                    ("ਨਹੀਂ। ਇਹ ਕੁਆਲੀਫਾਇੰਗ ਹੈ; 50% ਅੰਕ ਲੈ ਕੇ ਪਾਸ ਕਰਨਾ ਲਾਜ਼ਮੀ ਹੈ, ਨਹੀਂ ਤਾਂ ਮੈਰਿਟ ਵਾਲਾ ਪੇਪਰ ਨਹੀਂ ਗਿਣਿਆ ਜਾਂਦਾ।",
                     "No. It is qualifying; you must pass it with 50% marks, or the merit paper is not considered.")))
    if data["rated"]:
        e, m, h = data["emh"]
        out.append((("ਇਹ ਪੇਪਰ ਕਿੰਨਾ ਔਖਾ ਸੀ?", "How difficult was this paper?"),
                    (f"ਸਾਡੀ ਰੇਟਿੰਗ ਮੁਤਾਬਕ {e} ਸਵਾਲ ਆਸਾਨ, {m} ਦਰਮਿਆਨੇ ਤੇ {h} ਔਖੇ ਸਨ।",
                     f"By our rating, {e} questions were easy, {m} medium and {h} hard.")))
    html = "".join(f'<details class="faq"><summary>{x2(q)}</summary><p>{x2(a)}</p></details>' for q, a in out)
    for s in part["sections"]:
        for d in re.findall(r'<details class="faq">.*?</details>', s, re.S):
            if not KEY_EN.search(pair(d)[1]):
                html = unkey(re.sub(r'<span class="pa">', '<span class="pa" lang="pa">', d)) + html
    return html


def sections(part, who, suffix="", h=2, noted=True, paper=None):
    """(html, anchors) of one part in the model layout."""
    data = parse(part)
    out, seen = [], []

    def add(anchor, *a, **k):
        seen.append(anchor)
        out.append(sec(anchor + suffix, *a, **k))

    note = QUALIFY_NOTE if who == "qualifying" else MERIT_NOTE if noted else None
    top = (f'<div class="note">{x2(note)}</div>' if note else "")
    top += f'<div class="tk">{"".join(takeaways(data, who) + own_findings(part))}</div>'
    add("findings", ("ਮੁੱਖ ਨਤੀਜੇ", "Key findings"),
        ("ਇੱਕ ਨਜ਼ਰ ਵਿੱਚ ਪੇਪਰ", "The paper at a glance"), top, h=h)
    bars = subject_bars(data["tree"]) + img_note(data["img"])
    if data["rated"]:
        body = split(data["emh"]) + legend(data["emh"])
        bars = body + f'<h{h + 1} class="sub">{bi("ਵਿਸ਼ਾ-ਵਾਰ ਸਵਾਲ", "Questions by subject")}</h{h + 1}>' + bars
        add("subjects", ("ਵਿਸ਼ੇ ਤੇ ਮੁਸ਼ਕਲ ਪੱਧਰ", "Subjects and difficulty"),
            ("ਪੇਪਰ ਕਿੰਨਾ ਔਖਾ ਸੀ", "How hard the paper was"), bars, h=h)
    else:
        add("subjects", ("ਵਿਸ਼ੇ", "Subjects"), ("ਵਿਸ਼ਾ-ਵਾਰ ਸਵਾਲ", "Questions by subject"), bars, h=h)
    add("chapters", ("ਵਿਸ਼ਾ → ਚੈਪਟਰ", "Subject → chapter"),
        ("ਕਿਸ ਚੈਪਟਰ ਤੋਂ ਕਿੰਨੇ ਸਵਾਲ ਆਏ", "How many questions each chapter gave"),
        chapter_cards(data, h + 1) + advice(data, who, h + 1), h=h)
    cards = []
    for s in part["sections"]:
        cards += re.findall(r'<div class="sq">.*?</ol>(?:<details>.*?</details>)?</div>', s, re.S)
    if cards:
        body = "".join(cards).replace('<span class="pa">', '<span class="pa" lang="pa">')
        add("questions", ("ਅਸਲੀ ਸਵਾਲ", "Real questions"),
            (f"ਇਸ ਪੇਪਰ ਦੇ {len(cards)} ਸਵਾਲ", f"{len(cards)} questions from this paper"),
            f'<div class="sqs">{body}</div>', h=h)
    q = faqs(part, data, who, paper)
    if q:
        out.append(sec("", ("ਸਵਾਲ-ਜਵਾਬ", "FAQ"), ("ਅਕਸਰ ਪੁੱਛੇ ਜਾਂਦੇ ਸਵਾਲ", "Frequently asked questions"), q, h=h))
    return "\n".join(out), seen


# ------------------------------------------------------------------ trend ----
def columns(slug, papers):
    """role -> [(column label pa/en, data, url)], oldest paper first."""
    by = OrderedDict((r, []) for r in ROLE_ORDER)
    for p in sorted(papers, key=lambda p: (p["year"], p["id"])):
        for part in p["parts"]:
            data = parse(part)
            if not data:
                continue
            who = role(slug, p, part)
            by[who].append({"year": p["year"], "paper": p, "part": part, "data": data,
                            "url": f"/pyq/{slug}/{p['id']}"})
    for cols in by.values():
        years = Counter(c["year"] for c in cols)
        for c in cols:
            tag = ""
            if years[c["year"]] > 1:
                rest = re.sub(r"^[a-z]*20\d\d-?", "", c["paper"]["id"]).replace("-", " ")
                if not rest:
                    rest = re.sub(r"^Paper (?:III|II|I|\d)\s*[·–-]\s*", "", c["part"]["name"][1])
                tag = rest
            c["label"] = f"{c['year']} {tag}".strip()
    return OrderedDict((k, v) for k, v in by.items() if v)


def _chap(col):
    out, names = Counter(), {}
    for s, g, c, n, _, _ in chapters(col["data"]):
        en = ALIAS.get(c[1], c[1])
        key = (s[1], en)
        out[key] += n
        names.setdefault(key, (s, g, c))
    return out, names


def compare(cols, h, suffix):
    """The trend of one role's papers: cards, subjects, level, chapters."""
    n = [c["data"]["n"] for c in cols]
    labels = [c["label"] for c in cols]
    subj = [Counter() for _ in cols]
    sname, chap, names = {}, [], {}
    for i, c in enumerate(cols):
        for s in c["data"]["tree"]:
            subj[i][s[0][1]] += s[1]
            sname.setdefault(s[0][1], s[0])
        k, m = _chap(c)
        chap.append(k)
        for key, v in m.items():
            names.setdefault(key, v)
    tot = sum(chap, Counter())
    share = lambda i, s: subj[i][s] * 100 / n[i]
    order = sorted(sname, key=lambda s: -sum(c[s] for c in subj))
    moves = sorted(order, key=lambda s: share(-1, s) - share(0, s))
    up, dn = moves[-1], moves[0]
    every = sorted((c for c in tot if all(x[c] for x in chap)), key=lambda c: -tot[c])
    once = sorted((c for c in tot if sum(1 for x in chap if x[c]) == 1), key=lambda c: -tot[c])
    lst = lambda cs, i, k: ", ".join(f"{names[c][2][i]} ({tot[c]})" for c in cs[:k])
    f, l = labels[0], labels[-1]
    out = []
    cards = []
    apart = len({c["year"] for c in cols}) > 1      # shifts of one year are no trend in time
    if apart and len(order) > 1 and share(-1, up) > share(0, up):
        cards.append(card(f"{share(0, up):.0f}% → {share(-1, up):.0f}%",
                          f"ਸਭ ਤੋਂ ਵੱਧ ਵਧਿਆ {sname[up][0]}:|{f} ਵਿੱਚ {subj[0][up]} ਸਵਾਲ, {l} ਵਿੱਚ {subj[-1][up]}।",
                          f"Biggest rise, {up}:|{subj[0][up]} questions in {f}, {subj[-1][up]} in {l}."))
    if apart and len(order) > 1 and share(-1, dn) < share(0, dn):
        cards.append(card(f"{share(0, dn):.0f}% → {share(-1, dn):.0f}%",
                          f"ਸਭ ਤੋਂ ਵੱਧ ਘਟਿਆ {sname[dn][0]}:|{f} ਵਿੱਚ {subj[0][dn]} ਸਵਾਲ, {l} ਵਿੱਚ {subj[-1][dn]}।",
                          f"Biggest fall, {dn}:|{subj[0][dn]} questions in {f}, {subj[-1][dn]} in {l}."))
    if every:
        cards.append(card(len(every), f"ਚੈਪਟਰ ਹਰ ਪੇਪਰ ਵਿੱਚ ਆਏ:|{lst(every, 0, 6)}।",
                          f"chapters came in every paper:|{lst(every, 1, 6)}."))
    top = tot.most_common(3)
    cards.append(card(sum(v for _, v in top), f"ਸਭ ਤੋਂ ਵੱਡੇ ਤਿੰਨ ਚੈਪਟਰ:|{lst([c for c, _ in top], 0, 3)}।",
                      f"The three biggest chapters overall:|{lst([c for c, _ in top], 1, 3)}."))
    rated = all(c["data"]["rated"] for c in cols)
    if rated:
        hd = [c["data"]["emh"][2] * 100 / (sum(c["data"]["emh"]) or 1) for c in cols]
        cards.append(card(" → ".join(f"{x:.0f}%" for x in hd),
                          "ਔਖੇ ਸਵਾਲਾਂ ਦਾ ਹਿੱਸਾ:|" + ", ".join(f"{a}: {c['data']['emh'][2]}" for a, c in zip(labels, cols)) + " (ਸਾਡੀ ਰੇਟਿੰਗ)।",
                          "Share of hard questions:|" + ", ".join(f"{a}: {c['data']['emh'][2]}" for a, c in zip(labels, cols)) + " (our rating)."))
    out.append(sec(f"findings{suffix}", ("ਮੁੱਖ ਨਤੀਜੇ", "Key findings"),
                   ("ਰੁਝਾਨ ਇੱਕ ਨਜ਼ਰ ਵਿੱਚ", "The trend at a glance") if apart else
                   ("ਸਾਰੇ ਪੇਪਰ ਇੱਕ ਨਜ਼ਰ ਵਿੱਚ", "All the papers at a glance"), f'<div class="tk">{"".join(cards)}</div>', h=h))

    head = "".join(f'<th>{escape(a)}<br><small>{k} {bi("ਸਵਾਲ", "Q")}</small></th>' for a, k in zip(labels, n))
    rows = "".join(f"<tr><td>{x2(sname[s])}</td>" + "".join(
        f"<td>{subj[i][s]} · {share(i, s):.0f}%</td>" if subj[i][s] else '<td class="z">–</td>'
        for i in range(len(cols))) + "</tr>" for s in order)
    out.append(sec(f"subjects{suffix}", ("ਵਿਸ਼ਾ-ਵਾਰ", "By subject"),
                   ("ਹਰ ਪੇਪਰ ਵਿੱਚ ਕਿਸ ਵਿਸ਼ੇ ਦੇ ਕਿੰਨੇ ਸਵਾਲ", "Questions per subject in each paper"),
                   f'<div class="tw"><table><tr><th>{bi("ਵਿਸ਼ਾ", "Subject")}</th>{head}</tr>{rows}</table></div>'
                   + img_note(sum(c["data"].get("img", 0) for c in cols)), h=h))
    if rated:
        lv = "".join(f'<div class="dgc"><h{h + 1}>{escape(a)}</h{h + 1}>{split(c["data"]["emh"])}{legend(c["data"]["emh"])}</div>'
                     for a, c in zip(labels, cols))
        out.append(sec(f"level{suffix}", ("ਮੁਸ਼ਕਲ ਪੱਧਰ", "Difficulty"),
                       ("ਪੇਪਰ ਦਾ ਪੱਧਰ ਕਿਵੇਂ ਬਦਲਿਆ", "How the level changed") if apart else
                       ("ਹਰ ਪੇਪਰ ਕਿੰਨਾ ਔਖਾ ਸੀ", "How hard each paper was"), f'<div class="dg">{lv}</div>', h=h))
    hm = (f'<tr><th>{bi("ਚੈਪਟਰ", "Chapter")}</th>' + "".join(f"<th>{escape(a)}</th>" for a in labels)
          + f'<th>{bi("ਵਾਰ", "Seen")}</th></tr>')
    big = max(tot.values())
    for s in order:
        keys = sorted((c for c in tot if c[0] == s), key=lambda c: (-sum(1 for x in chap if x[c]), -tot[c]))
        hm += f'<tr><td class="grp" colspan="{len(cols) + 2}">{x2(sname[s])}</td></tr>'
        for c in keys:
            seen = sum(1 for x in chap if x[c])
            rgb = "249,115,22" if seen == len(cols) else "99,102,241"
            hm += f"<tr><td>{x2(names[c][2])}</td>" + "".join(
                f'<td class="c" style="background:rgba({rgb},{0.16 + 0.5 * x[c] / big:.2f})">{x[c]}</td>' if x[c]
                else '<td class="c z">–</td>' for x in chap) + f'<td class="c">{seen}/{len(cols)}</td></tr>'
    out.append(sec(f"heatmap{suffix}", ("ਚੈਪਟਰ ਨਕਸ਼ਾ", "Chapter map"),
                   ("ਕਿਹੜਾ ਚੈਪਟਰ ਕਿਸ ਪੇਪਰ ਵਿੱਚ ਆਇਆ", "Which chapter came in which paper"),
                   f'<div class="tw"><table class="hm">{hm}</table></div>', h=h,
                   lead=("ਸੰਤਰੀ: ਹਰ ਪੇਪਰ ਵਿੱਚ ਆਇਆ। ਨੀਲਾ: ਕੁਝ ਪੇਪਰਾਂ ਵਿੱਚ। ਅੰਕ ਸਵਾਲਾਂ ਦੀ ਗਿਣਤੀ ਹੈ।",
                         "Orange: came in every paper. Blue: in some papers. The number is how many questions.")))
    tips = []
    if every:
        tips.append((f"ਪਹਿਲਾਂ ਇਹ ਪੱਕੇ ਕਰੋ:|{lst(every, 0, 8)}। ਇਹ ਹਰ ਵਾਰ ਆਏ ਹਨ।",
                     f"Lock these in first:|{lst(every, 1, 8)}. They came every time."))
    most = sorted((c for c in tot if c not in every and sum(1 for x in chap if x[c]) >= max(2, len(cols) - 1)),
                  key=lambda c: -tot[c])
    if most and len(cols) > 2:
        tips.append((f"ਫਿਰ ਇਹ:|{lst(most, 0, 8)}। ਇੱਕ ਪੇਪਰ ਛੱਡ ਕੇ ਹਰ ਵਾਰ ਆਏ।",
                     f"Then these:|{lst(most, 1, 8)}. They missed only one paper."))
    if apart:
        new = sorted((c for c in chap[-1] if tot[c] == chap[-1][c] and chap[-1][c] > 1), key=lambda c: -chap[-1][c])
        if new:
            g = lambda i: ", ".join(f"{names[c][2][i]} ({chap[-1][c]})" for c in new[:6])
            tips.append((f"{l} ਵਿੱਚ ਪਹਿਲੀ ਵਾਰ:|{g(0)}।", f"New in {l}:|{g(1)}."))
    if once:
        tips.append((f"ਅਖੀਰ 'ਤੇ ਰੱਖੋ:|{len(once)} ਚੈਪਟਰ ਸਿਰਫ਼ ਇੱਕ ਹੀ ਪੇਪਰ ਵਿੱਚ ਆਏ; ਇਨ੍ਹਾਂ ਦੀ ਸਿਰਫ਼ ਦੁਹਰਾਈ ਕਰੋ।",
                     f"Leave for last:|{len(once)} chapters came in only one paper; revise them, no more."))
    rows_ = "".join(f"<li>{bi(*(f'<b>{escape(b, quote=False)}</b> {escape(r, quote=False)}' for b, _, r in (s.partition('|') for s in one)))}</li>"
                    for one in tips)
    out.append(f'<div class="take pya-sec"><h{h}>{bi("ਇਸ ਰੁਝਾਨ ਮੁਤਾਬਕ ਤਿਆਰੀ", "Preparing by this trend")}</h{h}><ol>{rows_}</ol></div>')
    return "\n".join(out)


def trend(slug, papers, name):
    """{"html", "links", "roles", "years", "n", "papers"} or None."""
    if slug in NO_TREND or len(papers) < 2:
        return None
    cols = columns(slug, papers)
    many = {k: v for k, v in cols.items() if len(v) > 1}
    if not many:
        return None
    blocks, links = [], []
    multi = len(cols) > 1
    if multi:
        blocks.append(f'<div class="note">{bi("<b>ਪਹਿਲਾਂ ਇਹ ਪੜ੍ਹੋ:</b> ਹਰ ਪੇਪਰ ਦਾ ਰੁਝਾਨ ਵੱਖਰਾ ਗਿਣਿਆ ਗਿਆ ਹੈ। ਕੁਆਲੀਫਾਇੰਗ ਪੇਪਰ ਦੇ ਸਵਾਲ ਮੈਰਿਟ ਵਾਲੇ ਪੇਪਰ ਨਾਲ ਕਦੇ ਨਹੀਂ ਰਲਾਏ ਗਏ।", "<b>Read this first:</b> each paper’s trend is counted on its own. Questions of a qualifying paper are never mixed with those of a merit paper.")}</div>')
    for n, (who, cs) in enumerate(cols.items(), 1):
        nm = ROLE_NAME[who]
        links.append((f"trend-{who}", nm) if multi else ("findings", ("ਰੁਝਾਨ", "Trend")))
        if len(cs) > 1:
            inner = compare(cs, 3 if multi else 2, f"-{who}" if multi else "")
        else:
            c = cs[0]
            inner = (f'<p class="lead">{bi(f"ਇਸ ਤਰ੍ਹਾਂ ਦਾ ਇੱਕੋ ਪੇਪਰ ({c["label"]}) ਸਾਡੇ ਕੋਲ ਹੈ, ਇਸ ਲਈ ਤੁਲਨਾ ਹਾਲੇ ਨਹੀਂ ਹੋ ਸਕਦੀ।", f"We hold only one paper of this kind ({c["label"]}), so there is nothing to compare yet.")} '
                     f'<a class="ilink" href="{c["url"]}">{bi("ਉਸ ਪੇਪਰ ਦਾ ਵਿਸ਼ਲੇਸ਼ਣ ਵੇਖੋ →", "See that paper’s analysis →")}</a></p>')
        if multi:
            note = QUALIFY_NOTE if who == "qualifying" else None
            yrs = ", ".join(c["label"] for c in cs)
            inner = (f'<div class="pya-part" id="trend-{who}"><div class="pya-part-head"><h2>{x2(nm)}</h2>'
                     f'<p>{bi(f"{len(cs)} ਪੇਪਰ: {yrs}", f"{len(cs)} paper{chr(115) if len(cs) > 1 else str()}: {yrs}")}</p></div>'
                     + (f'<div class="note">{x2(note)}</div>' if note else "") + inner + "</div>")
        blocks.append(inner)
    used = [c for cs in cols.values() for c in cs]
    years = sorted({c["year"] for c in used})
    return {"html": "\n".join(blocks), "links": links, "years": years,
            "n": sum(c["data"]["n"] for c in used), "papers": len({c["paper"]["id"] for c in used})}


# -------------------------------------------- the qualifying papers together --
def merge(datas):
    """Several parsed papers counted as one."""
    def add(nodes, level):
        by = OrderedDict()
        for node in nodes:
            key = ALIAS.get(node[0][1], node[0][1]) if level == 2 else node[0][1]
            by.setdefault(key, []).append(node)
        out = []
        for same in by.values():
            name = same[0][0]
            emh = [sum(x[2][i] for x in same) for i in range(3)]
            kids = add([k for x in same for k in x[3]], level + 1) if level < 2 else ""
            out.append((name, sum(x[1] for x in same), emh, kids))
        return sorted(out, key=lambda x: -x[1])
    tree = add([s for d in datas for s in d["tree"]], 0)
    emh = [sum(s[2][i] for s in tree) for i in range(3)]
    n = sum(s[1] for s in tree)
    return {"n": n, "emh": emh, "rated": sum(emh) == n, "tree": tree}


def _by_year(html):
    """compare() speaks of papers; here each column is a year of papers."""
    for a, b in (("ਚੈਪਟਰ ਹਰ ਪੇਪਰ ਵਿੱਚ ਆਏ", "ਚੈਪਟਰ ਹਰ ਸਾਲ ਆਏ"), ("chapters came in every paper", "chapters came every year"),
                 ("ਹਰ ਪੇਪਰ ਵਿੱਚ ਕਿਸ ਵਿਸ਼ੇ", "ਹਰ ਸਾਲ ਕਿਸ ਵਿਸ਼ੇ"), ("subject in each paper", "subject in each year"),
                 ("ਕਿਹੜਾ ਚੈਪਟਰ ਕਿਸ ਪੇਪਰ ਵਿੱਚ ਆਇਆ", "ਕਿਹੜਾ ਚੈਪਟਰ ਕਿਸ ਸਾਲ ਆਇਆ"), ("came in which paper", "came in which year"),
                 ("ਸੰਤਰੀ: ਹਰ ਪੇਪਰ ਵਿੱਚ ਆਇਆ। ਨੀਲਾ: ਕੁਝ ਪੇਪਰਾਂ ਵਿੱਚ", "ਸੰਤਰੀ: ਹਰ ਸਾਲ ਆਇਆ। ਨੀਲਾ: ਕੁਝ ਸਾਲਾਂ ਵਿੱਚ"),
                 ("came in every paper. Blue: in some papers", "came every year. Blue: in some years"),
                 ("ਇੱਕ ਪੇਪਰ ਛੱਡ ਕੇ ਹਰ ਵਾਰ ਆਏ", "ਇੱਕ ਸਾਲ ਛੱਡ ਕੇ ਹਰ ਸਾਲ ਆਏ"), ("missed only one paper", "missed only one year"),
                 ("ਇੱਕ ਹੀ ਪੇਪਰ ਵਿੱਚ ਆਏ", "ਇੱਕ ਹੀ ਸਾਲ ਆਏ"), ("came in only one paper", "came in only one year")):
        html = html.replace(a, b)
    return html


QUALIFY_URL = "/pyq/psssb-punjabi-qualifying-paper"


def qualifying_page(found):
    """`found`: [(exam short name, year, url, data)] -> the body of the page
    that reads every PSSSB Punjabi qualifying paper as one."""
    datas = [f[3] for f in found]
    data = merge(datas)
    k = len(found)
    rows = chapters(data)
    seen = Counter()
    for d in datas:
        seen.update({ALIAS.get(r[2][1], r[2][1]) for r in chapters(d)})
    often = sorted(rows, key=lambda r: (-seen[r[2][1]], -r[3]))
    often = [r for r in often if seen[ALIAS.get(r[2][1], r[2][1])] >= k * .75]
    f = lambda i: ", ".join(f"{r[2][i]} ({seen[ALIAS.get(r[2][1], r[2][1])]}/{k})" for r in often[:8])
    extra = [card(len(often), f"ਚੈਪਟਰ ਲਗਭਗ ਹਰ ਪੇਪਰ ਵਿੱਚ ਆਏ:|{f(0)}।",
                  f"chapters came in almost every paper:|{f(1)}.")] if often else []
    cards = "".join(
        f'<a class="pya-card" href="{u}"><span class="eyebrow">{y} · {bi(f"{d['n']} ਸਵਾਲ", f"{d['n']} questions")}</span>'
        f'<b>{escape(nm)}</b>{split(d["emh"]) if d["rated"] else ""}'
        f'<span class="pya-go">{bi("ਇਸ ਪੇਪਰ ਦਾ ਵਿਸ਼ਲੇਸ਼ਣ →", "This paper’s analysis →")}</span></a>'
        for nm, y, u, d in found)
    out = [sec("findings", ("ਮੁੱਖ ਨਤੀਜੇ", "Key findings"),
               (f"{k} ਪੇਪਰ ਇਕੱਠੇ ਪੜ੍ਹ ਕੇ ਕੀ ਦਿਸਿਆ", f"What {k} papers show together"),
               f'<div class="note">{x2(QUALIFY_NOTE)}</div><div class="tk">{"".join(takeaways(data, "qualifying") + extra)}</div>'),
           sec("subjects", ("ਵਿਸ਼ੇ", "Subjects"), ("ਭਾਸ਼ਾ ਕਿੰਨੀ, ਇਤਿਹਾਸ ਤੇ ਸੱਭਿਆਚਾਰ ਕਿੰਨਾ", "How much language, how much history and culture"),
               subject_bars(data["tree"])),
           sec("chapters", ("ਵਿਸ਼ਾ → ਚੈਪਟਰ", "Subject → chapter"),
               (f"{data['n']} ਸਵਾਲ ਕਿਸ ਚੈਪਟਰ ਤੋਂ ਆਏ", f"Where the {data['n']} questions came from"),
               chapter_cards(data, 3) + advice({**data, "n": data["n"]}, "", 3))]
    years = OrderedDict()
    for _, y, _, d in sorted(found, key=lambda x: x[1]):
        years.setdefault(y, []).append(d)
    if len(years) > 1:
        cols = [{"year": y, "label": y, "data": merge(ds)} for y, ds in years.items()]
        out.append(f'<div class="pya-part"><div class="pya-part-head"><h2>{bi("ਸਾਲ-ਵਾਰ ਰੁਝਾਨ", "The trend by year")}</h2>'
                   f'<p>{bi(", ".join(f"{y}: {len(ds)} ਪੇਪਰ" for y, ds in years.items()), ", ".join(f"{y}: {len(ds)} paper{chr(115) if len(ds) > 1 else str()}" for y, ds in years.items()))}</p></div>'
                   + _by_year(compare(cols, 3, "-year")) + "</div>")
    out.append(sec("papers", ("ਸਾਰੇ ਪੇਪਰ", "All papers"),
                   ("ਹਰ ਇਮਤਿਹਾਨ ਦਾ ਕੁਆਲੀਫਾਇੰਗ ਪੇਪਰ", "Each exam’s qualifying paper"), f'<div class="pya-cards">{cards}</div>'))
    return "\n".join(out), data


def qualifying_pointer(k, n):
    """For a PSSSB exam whose papers are older than the rule."""
    return sec("qualifying", ("ਪੇਪਰ 1 · ਪੰਜਾਬੀ", "Paper 1 · Punjabi"),
               ("ਹੁਣ ਪੰਜਾਬੀ ਕੁਆਲੀਫਾਇੰਗ ਪੇਪਰ ਵੀ ਦੇਣਾ ਪੈਂਦਾ ਹੈ", "There is now a Punjabi qualifying paper too"),
               f'<p class="lead">{bi(f"ਉੱਪਰਲਾ ਵਿਸ਼ਲੇਸ਼ਣ ਪੁਰਾਣੇ ਪੈਟਰਨ ਦਾ ਹੈ, ਜਿਸ ਵਿੱਚ ਇੱਕੋ ਪੇਪਰ ਸੀ। 28 ਅਕਤੂਬਰ 2022 ਦੇ ਨਿਯਮ ਤੋਂ ਬਾਅਦ ਦੀਆਂ PSSSB ਭਰਤੀਆਂ ਵਿੱਚ 50 ਸਵਾਲਾਂ ਦਾ ਪੰਜਾਬੀ ਪੇਪਰ ਵੱਖਰਾ ਹੁੰਦਾ ਹੈ: 50% ਅੰਕਾਂ ਨਾਲ ਪਾਸ ਕਰਨਾ ਲਾਜ਼ਮੀ ਹੈ, ਪਰ ਅੰਕ ਮੈਰਿਟ ਵਿੱਚ ਨਹੀਂ ਜੁੜਦੇ।", f"The analysis here is of the older pattern, which had a single paper. PSSSB recruitments after the rule of 28 October 2022 add a separate Punjabi paper of 50 questions: passing it with 50% is compulsory, but its marks do not count in the merit.")}</p>'
               f'<p><a class="btn btn-soft" href="{QUALIFY_URL}">{bi(f"{k} ਕੁਆਲੀਫਾਇੰਗ ਪੇਪਰਾਂ ਦੇ {n} ਸਵਾਲਾਂ ਦਾ ਵਿਸ਼ਲੇਸ਼ਣ →", f"See {n} questions from {k} qualifying papers, analysed →")}</a></p>')
