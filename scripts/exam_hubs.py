"""exam_hubs.py - every exam guide becomes ONE exam page.

    content/strategy/<guide>.md          one long guide per exam (source of truth)
                |
                v
    exams/<slug>.html                    the exam page: notification, past
                                         notifications, eligibility, pattern,
                                         syllabus, pay, physical test and
                                         preparation, each an anchored part
    pa/exams/<slug>.html                 the Punjabi edition

Until December 2026 each part also had a page of its own
(exams/<slug>/<part>.html). Those pages were thin - a few lines each, with the
same FAQ, related links and card grid repeated around them - so the owner
asked for one page per exam. The old part URLs 301 to the matching anchor on
the exam page (vercel.json), so nothing that was published stops answering.

The guide stays the single thing an editor writes: this module never invents a
fact, it only decides which part each of the guide's `##` sections belongs to:

  * a part appears only when the guide has a
    heading for it - never an empty "coming soon" part;
  * a heading can feed several parts ("Age, fee and pay"): it sits under the
    first, and the others get an anchor in front of it;
  * a heading nothing claims is notification news ("Will there be posts in
    2027?");
  * `recruitments:` in the front matter (year, posts, advt, note) renders the
    past notifications table; `glance:` (label, value) the at-a-glance strip.

The URL of every guide is decided by config/exam-hubs.json (slug, names,
board). A guide missing from that file fails the build, so an exam can never
publish under an accidental URL.
"""

import html
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "exam-hubs.json"
DOMAIN = "https://houseofaspirants.in"
HUB_DIR = "exams"

# Order of the cards on a hub and of the pills on every part page.
PARTS = ("notification", "eligibility", "exam-pattern", "syllabus",
         "prelims-syllabus", "mains-syllabus", "salary",
         "physical-standards", "preparation")

LABEL = {
    "overview": ("Overview", "ਸੰਖੇਪ", "🏠"),
    "notification": ("Notification", "ਨੋਟੀਫਿਕੇਸ਼ਨ", "🔔"),
    "history": ("Past Notifications", "ਪਿਛਲੀਆਂ ਭਰਤੀਆਂ", "🗂️"),
    "downloads": ("Official PDFs", "ਸਰਕਾਰੀ PDF", "📥"),
    "eligibility": ("Eligibility", "ਯੋਗਤਾ", "✅"),
    "exam-pattern": ("Exam Pattern", "ਪੇਪਰ ਪੈਟਰਨ", "🧾"),
    "syllabus": ("Syllabus", "ਸਿਲੇਬਸ", "📚"),
    "prelims-syllabus": ("Prelims Syllabus", "ਪ੍ਰੀਲਿਮਸ ਸਿਲੇਬਸ", "📗"),
    "mains-syllabus": ("Mains Syllabus", "ਮੇਨਜ਼ ਸਿਲੇਬਸ", "📘"),
    "salary": ("Salary & Pay", "ਤਨਖ਼ਾਹ", "💰"),
    "physical-standards": ("Physical Standards", "ਫਿਜ਼ੀਕਲ ਟੈਸਟ", "🏃"),
    "preparation": ("Preparation Strategy", "ਤਿਆਰੀ ਰਣਨੀਤੀ", "🎯"),
    "previous-papers": ("Previous Papers", "ਪਿਛਲੇ ਪੇਪਰ", "📄"),
    "mock-tests": ("Mock Tests", "ਮੌਕ ਟੈਸਟ", "📝"),
}
SUB = {
    "notification": ("Vacancies, dates, fee & how to apply",
                     "ਅਸਾਮੀਆਂ, ਤਾਰੀਖਾਂ, ਫੀਸ ਅਤੇ ਅਪਲਾਈ ਕਰਨ ਦਾ ਤਰੀਕਾ"),
    "eligibility": ("Age limit, qualification & relaxation",
                    "ਉਮਰ ਹੱਦ, ਵਿੱਦਿਅਕ ਯੋਗਤਾ ਅਤੇ ਛੋਟ"),
    "exam-pattern": ("Marks, time, negative marking & stages",
                     "ਅੰਕ, ਸਮਾਂ, ਨੈਗੇਟਿਵ ਮਾਰਕਿੰਗ ਅਤੇ ਚੋਣ ਦੇ ਪੜਾਅ"),
    "syllabus": ("Official topics, section by section",
                 "ਹਰ ਹਿੱਸੇ ਦੇ official ਟਾਪਿਕ"),
    "prelims-syllabus": ("Official topics of the preliminary exam",
                         "ਪ੍ਰੀਲਿਮਸ (ਮੁੱਢਲੀ ਪ੍ਰੀਖਿਆ) ਦੇ official ਟਾਪਿਕ"),
    "mains-syllabus": ("Official topics of every mains paper",
                       "ਮੇਨਜ਼ (ਮੁੱਖ ਪ੍ਰੀਖਿਆ) ਦੇ ਹਰ ਪੇਪਰ ਦੇ official ਟਾਪਿਕ"),
    "salary": ("Pay scale and starting pay", "ਪੇਅ ਸਕੇਲ ਅਤੇ ਸ਼ੁਰੂਆਤੀ ਤਨਖ਼ਾਹ"),
    "physical-standards": ("Height, race & physical test events",
                           "ਕੱਦ, ਦੌੜ ਅਤੇ ਫਿਜ਼ੀਕਲ ਟੈਸਟ"),
    "preparation": ("Study plan & what to do first",
                    "ਪੜ੍ਹਾਈ ਪਲਾਨ ਅਤੇ ਪਹਿਲਾ ਕਦਮ"),
    "previous-papers": ("Previous year question papers & analysis",
                        "ਪਿਛਲੇ ਸਾਲਾਂ ਦੇ ਪ੍ਰਸ਼ਨ ਪੱਤਰ ਅਤੇ ਵਿਸ਼ਲੇਸ਼ਣ"),
    "mock-tests": ("Timed full-length mock test on the exam pattern",
                   "ਪੇਪਰ ਪੈਟਰਨ ਉੱਤੇ ਸਮਾਂ-ਬੱਧ ਪੂਰਾ ਮੌਕ ਟੈਸਟ"),
}

# Heading -> part. Every specific rule that matches applies; the notification
# rule only applies when nothing specific did (so "Eligibility (2026
# notification)" stays an eligibility heading), except that a fee is always
# notification news as well.
_RULES = {
    "physical-standards": (r"physical|\bpmt\b|\bpet\b|\bpst\b",
                           r"ਫਿਜ਼ੀਕਲ|ਸਰੀਰਕ|\bpmt\b|\bpet\b"),
    "syllabus": (r"syllabus|\bunits\b|what the main paper covers",
                 r"ਸਿਲੇਬਸ|\bunits\b|ਮੁੱਖ ਪੇਪਰ ਵਿੱਚ ਕੀ"),
    "exam-pattern": (r"pattern|selection|stage \d|papers? work|paper (actually )?asked"
                     r"|paper looked|papers show",
                     r"ਪੈਟਰਨ|ਚੋਣ|ਪੜਾਅ|ਪੇਪਰ ਕਿਹੋ ਜਿਹਾ"),
    "eligibility": (r"eligib|who can appear|\bage\b|attempts",
                    r"ਯੋਗਤਾ|ਉਮਰ|ਕੌਣ ਪੇਪਰ|attempts"),
    "salary": (r"\bpay\b|salary", r"ਤਨਖ਼ਾਹ|ਤਨਖਾਹ"),
    "preparation": (r"how to prepare|how i prepared|preparation plan|week plan",
                    r"ਤਿਆਰੀ ਕਿਵੇਂ|ਤਿਆਰੀ ਕੀਤੀ|ਤਿਆਰੀ ਪਲਾਨ|ਹਫ਼ਤੇ ਦੀ ਯੋਜਨਾ"),
}
_FEE = (r"\bfee\b", r"ਫੀਸ|ਫ਼ੀਸ")
_PRACTICE = (r"practice (?:sets )?on house of aspirants",
             r"house of aspirants 'ਤੇ (?:ਅਭਿਆਸ|ਪ੍ਰੈਕਟਿਸ)")
# A syllabus heading that names one stage of a two-stage exam gets its own
# page, so "Prelims syllabus" and "Mains syllabus" never share a page.
# ("What the main paper covers" is a one-stage exam's main paper - no match.)
_PRELIMS = (r"prelim|screening", r"ਪ੍ਰੀਲਿਮ|ਮੁੱਢਲੀ ਪ੍ਰੀਖਿਆ|ਸਕਰੀਨਿੰਗ|prelim")
_MAINS = (r"\bmains\b|main exam", r"ਮੇਨਜ਼|ਮੇਨਸ|ਮੁੱਖ ਪ੍ਰੀਖਿਆ|mains")


def _nfd(s):
    return unicodedata.normalize("NFD", str(s)).lower()


_RX = {k: tuple(re.compile(_nfd(p)) for p in pair) for k, pair in _RULES.items()}
_RX_FEE = tuple(re.compile(_nfd(p)) for p in _FEE)
_RX_PRACTICE = tuple(re.compile(_nfd(p)) for p in _PRACTICE)
_RX_PRELIMS = tuple(re.compile(_nfd(p)) for p in _PRELIMS)
_RX_MAINS = tuple(re.compile(_nfd(p)) for p in _MAINS)


def classify(heading, lang):
    """-> ("practice",) | tuple of PARTS the heading belongs to."""
    i = 1 if lang == "pa" else 0
    # the heading arrives as HTML: "'ਤੇ" is "&#x27;ਤੇ" until unescaped
    h = _nfd(html.unescape(re.sub(r"<[^>]+>", "", heading)))
    if _RX_PRACTICE[i].search(h):
        return ("practice",)
    keys = [k for k in PARTS if k in _RX and _RX[k][i].search(h)]
    if "syllabus" in keys:
        if _RX_PRELIMS[i].search(h):
            keys[keys.index("syllabus")] = "prelims-syllabus"
        elif _RX_MAINS[i].search(h):
            keys[keys.index("syllabus")] = "mains-syllabus"
    if not keys or _RX_FEE[i].search(h):
        keys.append("notification")
    return tuple(k for k in PARTS if k in keys)


_H2 = re.compile(r'<h2 id="([^"]*)">(.*?)</h2>', re.S)


def split(body_html):
    """-> (preamble html, [(anchor, heading html, section html incl. <h2>)])"""
    marks = list(_H2.finditer(body_html))
    if not marks:
        return body_html, []
    pre = body_html[:marks[0].start()]
    out = []
    for n, m in enumerate(marks):
        end = marks[n + 1].start() if n + 1 < len(marks) else len(body_html)
        out.append((m.group(1), m.group(2), body_html[m.start():end]))
    return pre, out


def _plain(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html)).strip()


# --------------------------------------------------------------- titles -----
_TITLES = {
    "en": {
        "hub": ["{n} Exam{y}: Syllabus, Eligibility, Salary",
                "{n} Exam{y}: Syllabus & Eligibility", "{n} Exam{y}: Full Guide",
                "{n} Exam{y}"],
        "notification": ["{n} Notification{y}: Vacancies & Dates",
                         "{n} Notification{y}", "{n} Recruitment{y}"],
        "eligibility": ["{n} Eligibility{y}: Age Limit & Qualification",
                        "{n} Eligibility{y}: Age & Qualification", "{n} Eligibility{y}"],
        "exam-pattern": ["{n} Exam Pattern{y} & Selection Process",
                         "{n} Exam Pattern{y} & Selection", "{n} Exam Pattern{y}"],
        "syllabus": ["{n} Syllabus{y}: Subject-wise Topics", "{n} Syllabus{y}"],
        "prelims-syllabus": ["{n} Prelims Syllabus{y}: Paper-wise Topics",
                             "{n} Prelims Syllabus{y}", "{n} Prelims Syllabus"],
        "mains-syllabus": ["{n} Mains Syllabus{y}: Paper-wise Topics",
                           "{n} Mains Syllabus{y}", "{n} Mains Syllabus"],
        "salary": ["{n} Salary{y} & Pay Scale", "{n} Salary{y}"],
        "physical-standards": ["{n} Physical Standards{y}: Height & Tests",
                               "{n} Physical Test{y}: Height & Race",
                               "{n} Physical Standards{y}", "{n} Physical Test{y}"],
        "preparation": ["{n} Preparation Strategy{y}", "{n} Preparation Plan{y}",
                        "{n} Strategy{y}"],
    },
    "pa": {
        "hub": ["{n} ਪ੍ਰੀਖਿਆ{y}: ਸਿਲੇਬਸ, ਯੋਗਤਾ ਅਤੇ ਤਨਖ਼ਾਹ",
                "{n} ਪ੍ਰੀਖਿਆ{y}: ਸਿਲੇਬਸ ਅਤੇ ਯੋਗਤਾ", "{n} ਪ੍ਰੀਖਿਆ{y}"],
        "notification": ["{n} ਨੋਟੀਫਿਕੇਸ਼ਨ{y}: ਅਸਾਮੀਆਂ ਅਤੇ ਤਾਰੀਖਾਂ",
                         "{n} ਨੋਟੀਫਿਕੇਸ਼ਨ{y}", "{n} ਭਰਤੀ{y}"],
        "eligibility": ["{n} ਯੋਗਤਾ{y}: ਉਮਰ ਹੱਦ ਅਤੇ ਵਿੱਦਿਅਕ ਯੋਗਤਾ",
                        "{n} ਯੋਗਤਾ{y}: ਉਮਰ ਹੱਦ", "{n} ਯੋਗਤਾ{y}"],
        "exam-pattern": ["{n} ਪੇਪਰ ਪੈਟਰਨ{y} ਅਤੇ ਚੋਣ ਪ੍ਰਕਿਰਿਆ", "{n} ਪੇਪਰ ਪੈਟਰਨ{y}"],
        "syllabus": ["{n} ਸਿਲੇਬਸ{y}: ਹਿੱਸੇ ਅਨੁਸਾਰ ਟਾਪਿਕ", "{n} ਸਿਲੇਬਸ{y}"],
        "prelims-syllabus": ["{n} ਪ੍ਰੀਲਿਮਸ ਸਿਲੇਬਸ{y}", "{n} ਪ੍ਰੀਲਿਮਸ ਸਿਲੇਬਸ"],
        "mains-syllabus": ["{n} ਮੇਨਜ਼ ਸਿਲੇਬਸ{y}", "{n} ਮੇਨਜ਼ ਸਿਲੇਬਸ"],
        "salary": ["{n} ਤਨਖ਼ਾਹ{y} ਅਤੇ ਪੇਅ ਸਕੇਲ", "{n} ਤਨਖ਼ਾਹ{y}"],
        "physical-standards": ["{n} ਫਿਜ਼ੀਕਲ ਟੈਸਟ{y}: ਕੱਦ ਅਤੇ ਦੌੜ",
                               "{n} ਫਿਜ਼ੀਕਲ ਟੈਸਟ{y}"],
        "preparation": ["{n} ਤਿਆਰੀ ਰਣਨੀਤੀ{y}", "{n} ਤਿਆਰੀ{y}"],
    },
}
_DESCS = {
    "en": {
        "notification": "{n} notification{y}: vacancies, important dates, application fee, how to apply and the official notice, checked against the recruiting body's own documents.",
        "eligibility": "{n} eligibility{y}: age limit with category relaxation, educational qualification, the Punjabi requirement and every other condition in the official notification.",
        "exam-pattern": "{n} exam pattern{y}: number of questions, marks, time, negative marking, qualifying marks and every stage of selection, straight from the official notice.",
        "syllabus": "{n} syllabus{y}: the official topic-by-topic syllabus for every section of the paper, the marks each section carries and practice for each topic.",
        "prelims-syllabus": "{n} prelims syllabus{y}: the official topic list for every preliminary paper, kept separate from the mains, with the marks and practice.",
        "mains-syllabus": "{n} mains syllabus{y}: the official topic list for every paper of the main exam, kept separate from the prelims, with marks for each paper.",
        "salary": "{n} salary{y}: the pay scale and starting pay as the official notification gives them, with the related details. A guide in English and Punjabi.",
        "physical-standards": "{n} physical standards{y}: minimum height and the physical test events with qualifying marks for men and women, from the official notification.",
        "preparation": "{n} preparation strategy{y}: a step-by-step study plan, what to study first, how to revise and practise with mocks, and practice sets in both languages.",
    },
    "pa": {
        "notification": "{n} ਨੋਟੀਫਿਕੇਸ਼ਨ{y}: ਅਸਾਮੀਆਂ, ਜ਼ਰੂਰੀ ਤਾਰੀਖਾਂ, ਅਰਜ਼ੀ ਫੀਸ, ਅਪਲਾਈ ਕਰਨ ਦਾ ਤਰੀਕਾ ਅਤੇ official notice - ਭਰਤੀ ਕਰਨ ਵਾਲੀ ਸੰਸਥਾ ਦੇ ਆਪਣੇ ਦਸਤਾਵੇਜ਼ਾਂ ਤੋਂ।",
        "eligibility": "{n} ਯੋਗਤਾ{y}: ਉਮਰ ਹੱਦ ਅਤੇ ਵਰਗ ਅਨੁਸਾਰ ਛੋਟ, ਵਿੱਦਿਅਕ ਯੋਗਤਾ, ਪੰਜਾਬੀ ਦੀ ਸ਼ਰਤ ਅਤੇ ਬਾਕੀ ਸਾਰੀਆਂ ਸ਼ਰਤਾਂ - ਸਿੱਧਾ official notification ਤੋਂ।",
        "exam-pattern": "{n} ਪੇਪਰ ਪੈਟਰਨ{y}: ਸਵਾਲਾਂ ਦੀ ਗਿਣਤੀ, ਅੰਕ, ਸਮਾਂ, ਨੈਗੇਟਿਵ ਮਾਰਕਿੰਗ, ਪਾਸ ਅੰਕ ਅਤੇ ਚੋਣ ਦਾ ਹਰ ਪੜਾਅ - official notice ਅਨੁਸਾਰ, ਪੰਜਾਬੀ ਵਿੱਚ।",
        "syllabus": "{n} ਸਿਲੇਬਸ{y}: ਪੇਪਰ ਦੇ ਹਰ ਹਿੱਸੇ ਦਾ official ਸਿਲੇਬਸ, ਹਰ ਹਿੱਸੇ ਦੇ ਅੰਕ ਅਤੇ ਹਰ ਟਾਪਿਕ ਲਈ ਪ੍ਰੈਕਟਿਸ - ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ।",
        "prelims-syllabus": "{n} ਪ੍ਰੀਲਿਮਸ ਸਿਲੇਬਸ{y}: ਮੁੱਢਲੀ ਪ੍ਰੀਖਿਆ ਦੇ ਹਰ ਪੇਪਰ ਦੇ official ਟਾਪਿਕ, ਮੇਨਜ਼ ਤੋਂ ਵੱਖਰੇ, ਅੰਕਾਂ ਅਤੇ ਪ੍ਰੈਕਟਿਸ ਸਮੇਤ - ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ।",
        "mains-syllabus": "{n} ਮੇਨਜ਼ ਸਿਲੇਬਸ{y}: ਮੁੱਖ ਪ੍ਰੀਖਿਆ ਦੇ ਹਰ ਪੇਪਰ ਦੇ official ਟਾਪਿਕ, ਪ੍ਰੀਲਿਮਸ ਤੋਂ ਵੱਖਰੇ, ਹਰ ਪੇਪਰ ਦੇ ਅੰਕਾਂ ਸਮੇਤ - ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ।",
        "salary": "{n} ਤਨਖ਼ਾਹ{y}: official notification ਅਨੁਸਾਰ ਪੇਅ ਸਕੇਲ ਅਤੇ ਸ਼ੁਰੂਆਤੀ ਤਨਖ਼ਾਹ, ਨਾਲ ਜੁੜੀ ਹੋਰ ਜਾਣਕਾਰੀ ਸਮੇਤ। ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਗਾਈਡ।",
        "physical-standards": "{n} ਫਿਜ਼ੀਕਲ ਟੈਸਟ{y}: ਘੱਟੋ-ਘੱਟ ਕੱਦ ਅਤੇ ਫਿਜ਼ੀਕਲ ਟੈਸਟ ਦੇ ਈਵੈਂਟ, ਮਰਦਾਂ ਅਤੇ ਔਰਤਾਂ ਲਈ ਪਾਸ ਮਾਪਦੰਡਾਂ ਸਮੇਤ - official notification ਤੋਂ।",
        "preparation": "{n} ਤਿਆਰੀ ਰਣਨੀਤੀ{y}: ਕਦਮ-ਦਰ-ਕਦਮ ਪੜ੍ਹਾਈ ਪਲਾਨ, ਪਹਿਲਾਂ ਕੀ ਪੜ੍ਹਨਾ ਹੈ, ਰਿਵੀਜ਼ਨ ਅਤੇ ਮੌਕ ਟੈਸਟ ਦਾ ਤਰੀਕਾ, ਅਤੇ ਪ੍ਰੈਕਟਿਸ ਸੈੱਟ।",
    },
}
_FILL = {"en": [" In English and Punjabi.", " Updated regularly."],
         "pa": [" ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ।", " ਸਮੇਂ-ਸਮੇਂ ਅੱਪਡੇਟ।"]}
TITLE_MAX = 60
DESC_MIN, DESC_MAX = 140, 160


def fit_title(variants, name, year):
    for y in ((f" {year}", "") if year else ("",)):
        for v in variants:
            t = v.format(n=name, y=y)
            if len(t) <= TITLE_MAX:
                return t
    return variants[-1].format(n=name, y="")[:TITLE_MAX].rstrip(" :-&")


def fit_desc(template, name, year, lang):
    for y in ((f" {year}", "") if year else ("",)):
        d = template.format(n=name, y=y)
        for f in _FILL[lang]:
            if len(d) >= DESC_MIN:
                break
            d += f
        if DESC_MIN <= len(d) <= DESC_MAX:
            return d
    # last resort: cut at a word boundary so the length contract still holds
    d = template.format(n=name, y="")
    while len(d) > DESC_MAX - 1:
        d = d.rsplit(" ", 1)[0]
    d = d.rstrip(" ,:-") + "."
    for f in _FILL[lang]:
        if len(d) >= DESC_MIN:
            break
        if len(d + f) <= DESC_MAX:
            d += f
    return d


def year_of(*texts):
    years = [int(y) for t in texts for y in re.findall(r"\b(20[2-3]\d)\b", str(t or ""))]
    return str(max(years)) if years else ""


# --------------------------------------------------------------- config -----
def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"boards": {}, "guides": {}}


def guide_key(path):
    name = Path(str(path)).name
    for suf in (".pa.md", ".md"):
        if name.endswith(suf):
            return name[:-len(suf)]
    return name


def hub_file(path, lang, err):
    """content/strategy/<guide>.md -> exams/<slug>.html (pa/... for Punjabi)."""
    cfg = load_config()
    key = guide_key(path)
    g = (cfg.get("guides") or {}).get(key)
    if not g or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(g.get("slug") or "")):
        err(f"{path}: exam guide not registered in config/exam-hubs.json "
            f"(add \"{key}\" with slug, name, namePa and board)")
        return ""
    f = f"{HUB_DIR}/{g['slug']}.html"
    return f"pa/{f}" if lang == "pa" else f


def part_anchor(hub, part):
    """Where a part lives now: an anchor on the exam's one page."""
    return f"{hub}#{part}"


def url_of(file):
    return f"{DOMAIN}/{file[:-5]}"


# --------------------------------------------------------------- render -----
def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _label(key, lang):
    en, pa, icon = LABEL[key]
    return (pa if lang == "pa" else en), icon


def glance_html(rows, lang):
    """The "at a glance" strip: label/value facts the guide itself states
    (front matter `glance:`). No glance in the guide, no strip."""
    cells = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        lab, val = str(r.get("label") or "").strip(), str(r.get("value") or "").strip()
        if lab and val:
            cells.append(f'<div class="xh-g"><small>{_esc(lab)}</small>'
                         f'<b>{_esc(val)}</b></div>')
    if not cells:
        return ""
    aria = "ਇੱਕ ਨਜ਼ਰ ਵਿੱਚ" if lang == "pa" else "At a glance"
    return f'<div class="xh-glance" role="list" aria-label="{aria}">{"".join(cells)}</div>\n'


def _num(v):
    try:
        return int(str(v).replace(",", "").strip())
    except ValueError:
        return None


def _fmt(n):
    return f"{n:,}"


def _years_phrase(years, lang):
    ys = [str(y) for y in years]
    if len(ys) == 1:
        return ys[0]
    joiner = " ਅਤੇ " if lang == "pa" else " and "
    return ", ".join(ys[:-1]) + joiner + ys[-1]


# A notification for this year or later is "the next cycle" - the year the
# site prepares students for (the guides' titles say 2027).
NEXT_CYCLE_FLOOR = 2027


def history_html(rows, lang, name, slug, has_next_section):
    """Past notifications of one exam, from the guide's `recruitments:` front
    matter: a year-by-year table, one line of what the record shows (worked
    out from those rows, so no two exams read alike), and - unless the guide
    already has its own section on the next recruitment - a short note on
    what to prepare from until the next notification comes."""
    good = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        y = _num(r.get("year"))
        if not y:
            continue
        good.append({"year": y, "posts": _num(r.get("posts")),
                     "posts_txt": str(r.get("posts") or "").strip(),
                     "advt": str(r.get("advt") or "").strip(),
                     "note": str(r.get("note") or "").strip()})
    if not good:
        return ""
    good.sort(key=lambda r: r["year"], reverse=True)
    pa = lang == "pa"
    head = (("ਸਾਲ", "ਅਸਾਮੀਆਂ", "ਨੋਟੀਫਿਕੇਸ਼ਨ", "ਵੇਰਵਾ") if pa
            else ("Year", "Posts", "Notification", "Details"))
    trs = []
    for r in good:
        posts = _fmt(r["posts"]) if r["posts"] is not None else (r["posts_txt"] or "-")
        trs.append(f'<tr><td><b>{r["year"]}</b></td><td>{_esc(posts)}</td>'
                   f'<td>{_esc(r["advt"] or "-")}</td><td>{_esc(r["note"] or "-")}</td></tr>')
    table = ('<div class="table-wrap"><table><thead><tr>'
             + "".join(f"<th>{h}</th>" for h in head)
             + "</tr></thead><tbody>" + "".join(trs) + "</tbody></table></div>\n")

    years = sorted(r["year"] for r in good)
    counted = [r for r in good if r["posts"] is not None]
    total = sum(r["posts"] for r in counted)
    big = max(counted, key=lambda r: r["posts"]) if counted else None
    gaps = [b - a for a, b in zip(years, years[1:])]
    if pa:
        line = f"{name} ਦੀ ਭਰਤੀ {_years_phrase(years, lang)} ਵਿੱਚ ਨਿੱਕਲੀ।"
        if len(counted) > 1:
            line += f" ਇਹਨਾਂ {len(counted)} ਨੋਟੀਫਿਕੇਸ਼ਨਾਂ ਵਿੱਚ ਕੁੱਲ {_fmt(total)} ਅਸਾਮੀਆਂ ਆਈਆਂ;"
            line += f" ਸਭ ਤੋਂ ਵੱਡੀ ਭਰਤੀ {big['year']} ਦੀ ਸੀ ({_fmt(big['posts'])} ਅਸਾਮੀਆਂ)।"
        if gaps:
            if max(gaps) == 1:
                line += f" {years[0]} ਤੋਂ ਹਰ ਸਾਲ ਨੋਟੀਫਿਕੇਸ਼ਨ ਆਇਆ ਹੈ।"
            elif min(gaps) == max(gaps):
                line += f" ਦੋ ਭਰਤੀਆਂ ਵਿਚਕਾਰ {gaps[0]} ਸਾਲ ਦਾ ਫ਼ਰਕ ਰਿਹਾ ਹੈ।"
            else:
                line += f" ਦੋ ਭਰਤੀਆਂ ਵਿਚਕਾਰ {min(gaps)} ਤੋਂ {max(gaps)} ਸਾਲ ਦਾ ਫ਼ਰਕ ਰਿਹਾ ਹੈ।"
    else:
        line = f"{name} posts were advertised in {_years_phrase(years, lang)}."
        if len(counted) > 1:
            line += (f" Those {len(counted)} notifications brought {_fmt(total)} posts in all;"
                     f" the biggest intake was {big['year']} ({_fmt(big['posts'])} posts).")
        if gaps:
            if max(gaps) == 1:
                line += f" A notification has come every year since {years[0]}."
            elif min(gaps) == max(gaps):
                line += f" The recruitments came {gaps[0]} years apart."
            else:
                line += f" The gap between recruitments has been {min(gaps)} to {max(gaps)} years."
    out = table + f"<p>{_esc(line)}</p>\n"

    latest = good[0]
    nxt = max(latest["year"] + 1, NEXT_CYCLE_FLOOR)
    if not has_next_section and latest["year"] < nxt:
        src = latest["advt"] or str(latest["year"])
        if pa:
            note = (f"<strong>{nxt} ਬਾਰੇ:</strong> {name} ਦਾ {nxt} ਦਾ ਨੋਟੀਫਿਕੇਸ਼ਨ ਅਜੇ ਨਹੀਂ ਆਇਆ। "
                    f"ਇਸ ਪੰਨੇ ਦੀ ਯੋਗਤਾ, ਪੇਪਰ ਪੈਟਰਨ ਅਤੇ ਸਿਲੇਬਸ {latest['year']} ਦੇ ਨੋਟੀਫਿਕੇਸ਼ਨ ({_esc(src)}) ਤੋਂ ਹਨ। "
                    f"ਜਦੋਂ ਤੱਕ ਨਵਾਂ ਨੋਟੀਫਿਕੇਸ਼ਨ ਕੁਝ ਹੋਰ ਨਹੀਂ ਕਹਿੰਦਾ, ਤਿਆਰੀ ਇਸੇ ਅਨੁਸਾਰ ਕਰੋ - "
                    f"ਨਵੀਂ ਭਰਤੀ ਵਿੱਚ ਜੋ ਵੀ ਬਦਲੇਗਾ, ਅਸੀਂ ਇਸ ਪੰਨੇ 'ਤੇ ਦੱਸਾਂਗੇ।")
        else:
            note = (f"<strong>{nxt}:</strong> no {_esc(name)} notification for {nxt} yet. "
                    f"The eligibility, pattern and syllabus on this page come from the "
                    f"{latest['year']} notification ({_esc(src)}). Prepare on them until a new "
                    f"notice says otherwise - anything the next recruitment changes will be "
                    f"marked on this page.")
        out += f'<div class="xh-next"><p>{note}</p></div>\n'
    title = "ਪਿਛਲੀਆਂ ਭਰਤੀਆਂ" if pa else "Previous notifications"
    return f'<h2 id="history-h">{title}</h2>\n' + out


def _mock_ids():
    """guide key -> mock exam id, from data/mock-patterns.json (`guide`)."""
    try:
        cfg = json.loads((ROOT / "data" / "mock-patterns.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(e.get("guide")): str(e.get("id")) for e in cfg.get("exams") or []
            if e.get("guide") and e.get("id") and e.get("papers")}


# --------------------------------------------------------------- build ------
_RESERVED = set(PARTS) | {"overview", "history", "practice", "downloads"}
# A section that only offers the official PDF ("Download the official
# notification", "Official notification ਡਾਊਨਲੋਡ ਕਰੋ") moves to the foot of
# the page, where every PDF the guide links is offered in one list.
_DL_HEAD = re.compile(_nfd(r"download|ਡਾਊਨਲੋਡ|\bpdf\b"))
_PDF_A = re.compile(r'<a href="([^"]*assets/pdfs/[^"]+?\.pdf(?:\?[^"]*)?)">(.*?)</a>', re.S)


def downloads_html(body_html, lang):
    """Every official PDF the guide links (notification, syllabus), once each,
    as the last section of the page - read the page, then download."""
    seen, items = set(), []
    for href, text in _PDF_A.findall(body_html):
        key = href.split("?")[0]
        if key in seen:
            continue
        seen.add(key)
        label = re.sub(r"<[^>]+>", "", text).strip() or key.rsplit("/", 1)[-1]
        items.append(f'<li><a href="{href}" download>📥 {label}</a></li>')
    if not items:
        return ""
    title = "ਸਰਕਾਰੀ PDF ਡਾਊਨਲੋਡ ਕਰੋ" if lang == "pa" else "Download the official PDFs"
    return (f'<section class="xh-part" id="downloads"><h2 id="downloads-h">{title}</h2>\n'
            f'<ul class="xh-dl">{"".join(items)}</ul></section>\n')


def _assemble(rec, lang, name, slug, history_rows, glance_rows, pyq, mock):
    """One exam page body: every section of the guide, grouped under the part
    it belongs to (in PARTS order), the past notifications after the
    notification part, practice sets last. -> (body html, toc, parts present)"""
    pre, secs = split(rec["bodyHtml"])
    groups = {k: [] for k in PARTS}
    practice, extra_anchor = [], {}
    nxt_rx = re.compile(r"\b20(2[7-9]|3\d)\b")
    has_next = False
    for a, h, body in secs:
        if a in _RESERVED:                       # keep part anchors unique
            body = body.replace(f'<h2 id="{a}">', f'<h2 id="{a}-h">', 1)
        labels = classify(h, lang)
        if _DL_HEAD.search(_nfd(html.unescape(_plain(h)))) and _PDF_A.search(body):
            continue                             # offered again at the foot
        if labels == ("practice",):
            practice.append(body)
            continue
        if nxt_rx.search(_plain(h)):
            has_next = True
        groups[labels[0]].append(body)
        for k in labels[1:]:
            extra_anchor.setdefault(k, (labels[0], len(groups[labels[0]]) - 1))

    hist = history_html(history_rows, lang, name, slug, has_next)
    present, parts_html = [], []
    for k in PARTS:
        items = list(groups[k])
        if not items:
            if k == "notification" and hist:
                parts_html.append(f'<section class="xh-part" id="history">{hist}</section>\n')
                present.append("history")
            continue
        # a part that is only a second label of another part's section gets
        # an anchor in front of that section, so its pill still lands there
        for k2, (home, idx) in extra_anchor.items():
            if home == k and not groups[k2]:
                items[idx] = f'<span class="xh-anchor" id="{k2}"></span>' + items[idx]
        inner = "".join(items)
        if k == "preparation":
            inner += "".join(practice)
            practice = []
        parts_html.append(f'<section class="xh-part" id="{k}">{inner}</section>\n')
        present.append(k)
        if k == "notification" and hist:
            parts_html.append(f'<section class="xh-part" id="history">{hist}</section>\n')
            present.append("history")
    for k2, (home, _i) in extra_anchor.items():
        if not groups[k2] and home in present:
            present.append(k2)
    order = ("notification", "history") + PARTS[1:]
    present = [k for k in order if k in present]
    if practice:
        parts_html.append(f'<section class="xh-part" id="practice">{"".join(practice)}</section>\n')
    dl = downloads_html(rec["bodyHtml"], lang)
    if dl:
        parts_html.append(dl)
        present.append("downloads")

    body = ('<span class="xh-anchor" id="overview"></span>'
            + glance_html(glance_rows, lang)
            + pre + "".join(parts_html))
    toc = [(k, _label(k, lang)[0]) for k in present]
    return body, toc, present


def prepare(records, err, warn, info, landing_files=frozenset()):
    """Turn every strategy record (both languages) into one exam page:
    exams/<slug>.html holds the whole guide - notification, past
    notifications, eligibility, pattern, syllabus, pay, physical test and
    preparation - one page instead of separate part pages.
    Rewrites each record's body in place and returns (exams, []); the second
    value used to be the part pages, which now 301 to anchors on this page."""
    cfg = load_config()
    guides = cfg.get("guides") or {}
    boards = cfg.get("boards") or {}
    exams = {}
    for rec in records:
        key = guide_key(rec["path"])
        g = guides.get(key)
        if not g:
            continue                     # hub_file() already failed the build
        if str(g.get("board") or "") not in boards:
            err(f"config/exam-hubs.json: {key}: unknown board {g.get('board')!r}")
            continue
        ex = exams.setdefault(key, {
            "key": key, "slug": g["slug"], "board": g["board"],
            "name": {"en": str(g.get("name") or ""), "pa": str(g.get("namePa") or g.get("name") or "")},
            "hubTitle": {"en": str(g.get("hubTitle") or ""), "pa": str(g.get("hubTitlePa") or "")},
            "file": {}, "title": {}, "records": {}, "parts": {},
        })
        ex["records"][rec["lang"]] = rec
        ex["file"][rec["lang"]] = rec["file"]
        pid = str(g.get("pyq") or "")
        if pid and (ROOT / "pyq" / pid / "index.html").exists():
            ex["pyqFile"] = f"pyq/{pid}/index.html"
        mid = _mock_ids().get(key, "")
        ex["mockFile"] = f"mock.html?exam={mid}" if mid else "mock.html"
        pr = str(g.get("practice") or "")
        if pr and f"exam-{pr}.html" in landing_files:
            ex["practiceFile"] = f"exam-{pr}.html"

    slugs = {}
    for ex in exams.values():
        if ex["slug"] in slugs:
            err(f"config/exam-hubs.json: slug {ex['slug']!r} used by both "
                f"{slugs[ex['slug']]} and {ex['key']}")
        slugs[ex["slug"]] = ex["key"]
        en = ex["records"].get("en")
        ex["year"] = year_of(en["title"] if en else "", (en or {}).get("seoTitle", ""))

    for ex in sorted(exams.values(), key=lambda e: e["slug"]):
        en = ex["records"].get("en") or {}
        for lang, rec in ex["records"].items():
            name = ex["name"][lang]
            hub_title = fit_title(([ex["hubTitle"][lang]] if ex["hubTitle"][lang] else [])
                                  + _TITLES[lang]["hub"], name, ex["year"])
            ex["title"][lang] = hub_title
            # past notifications are facts, so the Punjabi page may borrow the
            # English rows (years, counts); glance values are words, so not.
            hist = rec.get("recruitments") or en.get("recruitments")
            if hist and not rec.get("recruitments") and lang == "pa":
                hist = [{k: v for k, v in r.items() if k != "note"} if isinstance(r, dict) else r
                        for r in hist]
            body, toc, present = _assemble(rec, lang, name, ex["slug"], hist,
                                           rec.get("glance"), ex.get("pyqFile", ""),
                                           ex.get("mockFile", ""))
            for k in present:
                ex["parts"].setdefault(k, {"file": {}})["file"][lang] = \
                    part_anchor(rec["file"], k)
            rec["guideTitle"] = rec["title"]
            rec["title"] = hub_title
            rec["seoTitle"] = hub_title
            rec["bodyHtml"] = body
            rec["toc"] = toc
            _reading(rec)
            rec["examHub"] = {"slug": ex["slug"], "name": name,
                              "board": ex["board"]}
    info(f"exam pages: {len(exams)} exam(s), one page each")
    return exams, []


def _reading(rec):
    words = len(_plain(rec["bodyHtml"]).split())
    rec["wordCount"] = words
    rec["readingMinutes"] = max(1, -(-words // 200))



def manifest_entries(parts):
    return [{"file": p["file"], "url": p["url"], "title": p["title"],
             "description": p["description"]} for p in parts]


def write_index(exams):
    """data/exam-hubs.json: what core.js and the landing builder read to link
    an exam's hub without knowing the URL scheme."""
    rows = []
    for ex in sorted(exams.values(), key=lambda e: e["slug"]):
        rows.append({
            "slug": ex["slug"], "guide": ex["key"], "board": ex["board"],
            "name": ex["name"]["en"], "namePa": ex["name"]["pa"],
            "file": ex["file"].get("en", ""), "filePa": ex["file"].get("pa", ""),
            "parts": {k: v["file"] for k, v in sorted(ex["parts"].items())},
            **({"pyq": ex["pyqFile"]} if ex.get("pyqFile") else {}),
            **({"practice": ex["practiceFile"]} if ex.get("practiceFile") else {}),
        })
    path = ROOT / "data" / "exam-hubs.json"
    text = json.dumps({"version": 1, "exams": rows}, ensure_ascii=False, indent=2) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
    return rows
