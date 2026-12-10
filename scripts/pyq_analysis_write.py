#!/usr/bin/env python3
"""pyq_analysis_write.py - write a paper's analysis HTML from its question tags.

    python3 scripts/pyq_analysis_write.py            # every paper with a tags.txt
    python3 scripts/pyq_analysis_write.py <exam>     # one exam

A person (or Claude) reads the paper and writes one line per question in
content/previous-year-questions/_analysis/<exam>/<paper>/tags.txt. Every count
on the page is added up from those lines, so no number is ever typed by hand.
An exam with two or more tagged papers also gets its trend report. The site
pages are then built by build_content.py (scripts/pyq_analysis.py).

tags.txt
    name: PSSSB Veterinary Inspector 2023 | PSSSB ਵੈਟਰਨਰੀ ਇੰਸਪੈਕਟਰ 2023
    exam / exam_en / board / board_en / date / date_en / set / lead / lead_en
    key: official | first | none          source: scan | text
    neg / neg_en                          negative-marking sentence (leave out when the paper prints no rule)
    pdf: question|key ; file name ; link text          (repeatable)
    part: <first Q>-<last Q> ; name pa ; name en ; about pa ; about en
    find <part>: <pa> | <en>                           an extra finding
    <Q> <answer A-D, * = full marks, - = no key> <E|M|H> <chapter code>
    <a>-<b> | <chapter code> | <E|M|H> ...             a run of one chapter, no key
    Q<Q> | question | A | B | C | D                    a sample question
"""
import re
import sys
from collections import Counter, OrderedDict
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "content" / "previous-year-questions" / "_analysis"
PDF = "https://houseofaspirants.in/content/previous-year-questions/"
URL = "https://houseofaspirants.in/pyq/"
DATE = "2026-12-10"

# code = subject / sub-subject / chapter, each "pa|en". Names match the
# analyses already on the site, so a chapter is called the same everywhere.
S = {
    "pb": "ਪੰਜਾਬੀ ਭਾਸ਼ਾ|Punjabi Language", "ph": "ਪੰਜਾਬ ਇਤਿਹਾਸ ਤੇ ਸੱਭਿਆਚਾਰ|Punjab History & Culture",
    "en": "ਅੰਗਰੇਜ਼ੀ|English", "ga": "ਜਨਰਲ ਅਵੇਅਰਨੈਸ|General Awareness", "re": "ਰੀਜ਼ਨਿੰਗ|Reasoning",
    "qa": "ਕੁਆਂਟੀਟੇਟਿਵ ਐਪਟੀਚਿਊਡ|Quantitative Aptitude", "co": "ਕੰਪਿਊਟਰ / ਡਿਜੀਟਲ ਲਿਟਰੇਸੀ|Computer & Digital Literacy",
    "sc": "ਵਿਗਿਆਨ|Science", "ve": "ਪਸ਼ੂ ਪਾਲਣ ਤੇ ਵੈਟਰਨਰੀ ਵਿਗਿਆਨ|Veterinary Science & Animal Husbandry",
    "la": "ਕਾਨੂੰਨ|Law", "ma": "ਗਣਿਤ|Mathematics", "px": "ਭੌਤਿਕ ਵਿਗਿਆਨ|Physics", "cx": "ਰਸਾਇਣ ਵਿਗਿਆਨ|Chemistry",
    "bx": "ਬਨਸਪਤੀ ਵਿਗਿਆਨ|Botany", "zx": "ਜੀਵ-ਜੰਤੂ ਵਿਗਿਆਨ|Zoology",
    "cd": "ਬਾਲ ਵਿਕਾਸ ਤੇ ਸਿੱਖਿਆ ਸ਼ਾਸਤਰ|Child Development & Pedagogy", "ev": "ਵਾਤਾਵਰਨ ਅਧਿਐਨ (EVS)|Environmental Studies (EVS)",
    "ss": "ਸਮਾਜਿਕ ਵਿਗਿਆਨ|Social Science",
    "ac": "ਲੇਖਾਕਾਰੀ ਤੇ ਟੈਕਸ|Accounts & Taxation", "ag": "ਖੇਤੀਬਾੜੀ|Agriculture",
}
G = {
    "gram": "ਵਿਆਕਰਨ|Grammar", "voc": "ਸ਼ਬਦ-ਭੰਡਾਰ|Vocabulary", "lang": "ਭਾਸ਼ਾ ਤੇ ਉਪ-ਭਾਸ਼ਾਵਾਂ|Language & Dialects",
    "sikh": "ਸਿੱਖ ਇਤਿਹਾਸ ਤੇ ਬਾਣੀ|Sikh History & Gurbani", "cult": "ਸੱਭਿਆਚਾਰ ਤੇ ਸਾਹਿਤ|Culture & Literature",
    "ca": "ਕਰੰਟ ਅਫੇਅਰਜ਼|Current Affairs", "hist": "ਇਤਿਹਾਸ|History", "geo": "ਭੂਗੋਲ|Geography", "pol": "ਰਾਜਨੀਤੀ|Polity",
    "eco": "ਅਰਥ-ਸ਼ਾਸਤਰ|Economy", "stat": "ਸਟੈਟਿਕ ਜੀ.ਕੇ. / ਸੰਸਥਾਵਾਂ|Static GK & Institutions",
    "pgk": "ਪੰਜਾਬ ਜੀ.ਕੇ.|Punjab GK", "verb": "ਵਰਬਲ ਰੀਜ਼ਨਿੰਗ|Verbal Reasoning",
    "nume": "ਸੰਖਿਆਤਮਕ ਰੀਜ਼ਨਿੰਗ|Numerical Reasoning", "anal": "ਵਿਸ਼ਲੇਸ਼ਣੀ ਰੀਜ਼ਨਿੰਗ|Analytical Reasoning",
    "ari": "ਅੰਕ-ਗਣਿਤ|Arithmetic", "hard": "ਹਾਰਡਵੇਅਰ ਤੇ ਬੁਨਿਆਦ|Hardware & Basics", "off": "MS Office|MS Office",
    "net": "ਇੰਟਰਨੈੱਟ ਤੇ ਸੋਸ਼ਲ ਮੀਡੀਆ|Internet & Social Media", "secu": "ਨੈੱਟਵਰਕ ਤੇ ਸੁਰੱਖਿਆ|Networking & Security",
    "oper": "ਓਪਰੇਟਿੰਗ ਸਿਸਟਮ|Operating Systems", "bio": "ਜੀਵ ਵਿਗਿਆਨ|Biology", "gsci": "ਆਮ ਵਿਗਿਆਨ|General Science",
    "read": "ਪੜ੍ਹਨ ਤੇ ਅਨੁਵਾਦ|Reading & Translation", "numb": "ਸੰਖਿਆ ਪ੍ਰਣਾਲੀ ਤੇ ਸਰਲੀਕਰਨ|Number System & Simplification",
    "phyg": "ਭੌਤਿਕ ਵਿਗਿਆਨ|Physics", "cheg": "ਰਸਾਇਣ ਵਿਗਿਆਨ|Chemistry", "envg": "ਵਾਤਾਵਰਨ|Environment",
    "alg": "ਬੀਜ-ਗਣਿਤ|Algebra", "mens": "ਮੈਨਸੁਰੇਸ਼ਨ|Mensuration",
    "lcri": "ਫੌਜਦਾਰੀ ਕਾਨੂੰਨ|Criminal Law", "lciv": "ਦੀਵਾਨੀ ਕਾਨੂੰਨ|Civil Law", "lcom": "ਇਕਰਾਰ ਤੇ ਜਾਇਦਾਦ ਕਾਨੂੰਨ|Contract & Property Law",
    "lfam": "ਪਰਿਵਾਰਕ ਕਾਨੂੰਨ|Family Law", "lpub": "ਸੰਵਿਧਾਨ ਤੇ ਆਮ ਕਾਨੂੰਨ|Constitution & General Law",
    "mcal": "ਕੈਲਕੁਲਸ|Calculus", "mabs": "ਅਮੂਰਤ ਤੇ ਰੇਖੀ ਬੀਜ-ਗਣਿਤ|Abstract & Linear Algebra",
    "mgeo": "ਜਿਓਮੈਟਰੀ ਤੇ ਵੈਕਟਰ|Geometry & Vectors", "mapp": "ਵਿਹਾਰਕ ਗਣਿਤ|Applied Mathematics",
    "pcla": "ਕਲਾਸੀਕਲ ਭੌਤਿਕੀ|Classical Physics", "pmod": "ਆਧੁਨਿਕ ਭੌਤਿਕੀ|Modern Physics",
    "cphy": "ਭੌਤਿਕ ਰਸਾਇਣ|Physical Chemistry", "cino": "ਅਕਾਰਬਨਿਕ ਰਸਾਇਣ|Inorganic Chemistry", "corg": "ਕਾਰਬਨਿਕ ਰਸਾਇਣ|Organic Chemistry",
    "bplt": "ਪੌਦਾ ਬਣਤਰ ਤੇ ਕਿਸਮਾਂ|Plant Structure & Diversity", "blif": "ਪੌਦਾ ਕਿਰਿਆ ਤੇ ਜੈਨੇਟਿਕਸ|Plant Physiology & Genetics",
    "zani": "ਜੀਵ-ਜੰਤੂ ਬਣਤਰ ਤੇ ਕਿਰਿਆ|Animal Structure & Function", "zlif": "ਜੈਨੇਟਿਕਸ, ਵਾਤਾਵਰਨ ਤੇ ਵਿਹਾਰਕ|Genetics, Ecology & Applied",
    "dis": "ਪਸ਼ੂ ਰੋਗ|Animal Diseases", "rep": "ਪ੍ਰਜਨਨ ਤੇ ਬਨਾਵਟੀ ਗਰਭਦਾਨ|Reproduction & AI",
    "cli": "ਇਲਾਜ, ਲੈਬ ਤੇ ਸਰਜਰੀ|Treatment, Lab & Surgery", "hus": "ਪਸ਼ੂ ਪਾਲਣ ਤੇ ਪ੍ਰਬੰਧ|Livestock Management",
    "kdev": "ਬਾਲ ਵਿਕਾਸ|Child Development", "klrn": "ਸਿੱਖਣਾ ਤੇ ਸਿਖਾਉਣਾ|Learning & Teaching", "kind": "ਬੱਚਾ ਤੇ ਵਿਅਕਤਿਤਵ|The Individual Child",
    "ped": "ਅਧਿਆਪਨ ਵਿਧੀ|Pedagogy", "mhis": "ਗਣਿਤ ਦਾ ਇਤਿਹਾਸ|History of Mathematics",
    "evna": "ਕੁਦਰਤ ਤੇ ਸਰੋਤ|Nature & Resources", "evho": "ਘਰ ਤੇ ਸਮਾਜ|Home & Community", "civ": "ਸਮਾਜ ਤੇ ਰਾਜਨੀਤੀ|Civics & Society",
    "cgkg": "ਚੰਡੀਗੜ੍ਹ ਤੇ ਹਰਿਆਣਾ|Chandigarh & Haryana", "nonv": "ਨਾਨ-ਵਰਬਲ ਰੀਜ਼ਨਿੰਗ|Non-verbal Reasoning",
    "cs": "ਕੰਪਿਊਟਰ ਵਿਗਿਆਨ|Computer Science", "dint": "ਡਾਟਾ ਇੰਟਰਪ੍ਰਿਟੇਸ਼ਨ|Data Interpretation",
    "atax": "ਟੈਕਸ|Taxation", "aacc": "ਲੇਖਾਕਾਰੀ|Accounting", "afin": "ਵਿੱਤ ਤੇ ਕੰਪਨੀਆਂ|Finance & Companies",
    "agcr": "ਫ਼ਸਲਾਂ ਤੇ ਬਾਗ਼ਬਾਨੀ|Crops & Horticulture", "agso": "ਮਿੱਟੀ ਤੇ ਖੇਤੀ ਨੀਤੀ|Soil & Farm Policy",
}
CH = {
    "spell": ("pb", "gram", "ਸ਼ੁੱਧ ਸ਼ਬਦ-ਜੋੜ|Spelling"), "pos": ("pb", "gram", "ਸ਼ਬਦ ਸ਼੍ਰੇਣੀਆਂ|Parts of Speech"),
    "sent": ("pb", "gram", "ਵਾਕ ਬਣਤਰ|Sentence Structure"), "punct": ("pb", "gram", "ਵਿਸ਼ਰਾਮ ਚਿੰਨ੍ਹ|Punctuation"),
    "gend": ("pb", "gram", "ਲਿੰਗ ਤੇ ਵਚਨ|Gender & Number"), "lipi": ("pb", "gram", "ਲਿਪੀ ਤੇ ਵਰਨਮਾਲਾ|Script & Alphabet"),
    "affix": ("pb", "voc", "ਅਗੇਤਰ-ਪਿਛੇਤਰ|Prefix & Suffix"), "syn": ("pb", "voc", "ਸਮਾਨਾਰਥੀ/ਵਿਰੋਧੀ|Synonyms & Antonyms"),
    "idiom": ("pb", "voc", "ਮੁਹਾਵਰੇ|Idioms"), "akhan": ("pb", "voc", "ਅਖਾਣ|Proverbs"),
    "wform": ("pb", "voc", "ਸ਼ਬਦ ਬਣਤਰ|Word Formation"), "dial": ("pb", "lang", "ਉਪ-ਭਾਸ਼ਾਵਾਂ ਤੇ ਭਾਸ਼ਾ|Dialects & Language"),
    "gurus": ("ph", "sikh", "ਗੁਰੂ ਸਾਹਿਬਾਨ ਤੇ ਬਾਣੀ|Gurus & Gurbani"),
    "folk": ("ph", "cult", "ਲੋਕ ਸੱਭਿਆਚਾਰ ਤੇ ਤਿਉਹਾਰ|Folk Culture & Festivals"),
    "pers": ("ph", "cult", "ਸਾਹਿਤ, ਕਲਾ ਤੇ ਸ਼ਖ਼ਸੀਅਤਾਂ|Literature, Art & Personalities"),
    "ensyn": ("en", "voc", "ਸਮਾਨਾਰਥੀ/ਵਿਰੋਧੀ|Synonyms & Antonyms"), "enidi": ("en", "voc", "ਮੁਹਾਵਰੇ|Idioms"),
    "enfill": ("en", "gram", "ਖਾਲੀ ਥਾਂ|Fill in the Blanks"), "enprep": ("en", "gram", "ਆਰਟੀਕਲ ਤੇ ਪ੍ਰੀਪੋਜ਼ੀਸ਼ਨ|Articles & Prepositions"),
    "enerr": ("en", "gram", "ਗਲਤੀ ਖੋਜ|Error Spotting"), "ennar": ("en", "gram", "ਵਾਇਸ ਤੇ ਨੈਰੇਸ਼ਨ|Voice & Narration"),
    "caevt": ("ga", "ca", "ਸਮਾਗਮ ਤੇ ਦਿਵਸ|Events & Days"), "caenv": ("ga", "ca", "ਵਾਤਾਵਰਨ|Environment"),
    "caapp": ("ga", "ca", "ਨਿਯੁਕਤੀਆਂ ਤੇ ਪਹਿਲੀਆਂ|Appointments & Firsts"),
    "free": ("ga", "hist", "ਆਜ਼ਾਦੀ ਸੰਗਰਾਮ|Freedom Movement"), "medi": ("ga", "hist", "ਮੱਧਕਾਲੀ ਇਤਿਹਾਸ|Medieval History"),
    "modi": ("ga", "hist", "ਆਧੁਨਿਕ ਭਾਰਤ|Modern India"), "phys": ("ga", "geo", "ਭਾਰਤ: ਭੌਤਿਕ|India: Physical"),
    "parl": ("ga", "pol", "ਸੰਸਦ ਤੇ ਰਾਜ|Parliament & States"), "amen": ("ga", "pol", "ਸੋਧਾਂ|Amendments"),
    "inst": ("ga", "stat", "ਸੰਸਥਾਵਾਂ|Institutions"), "sport": ("ga", "stat", "ਖੇਡਾਂ|Sports"),
    "cine": ("ga", "stat", "ਸਿਨੇਮਾ ਤੇ ਪ੍ਰਤੀਕ|Cinema & Symbols"),
    "enspell": ("en", "voc", "ਸ਼ੁੱਧ ਸ਼ਬਦ-ਜੋੜ|Spelling"), "enone": ("en", "voc", "ਇੱਕ ਸ਼ਬਦ ਵਿੱਚ|One-word Substitution"),
    "enrc": ("en", "read", "ਪੈਰ੍ਹਾ ਸਮਝ|Reading Comprehension"), "enjum": ("en", "read", "ਪੈਰ੍ਹਾ ਕ੍ਰਮ|Para Jumbles"),
    "encloze": ("en", "read", "ਕਲੋਜ਼ ਟੈਸਟ|Cloze Test"), "enimp": ("en", "gram", "ਵਾਕ ਸੁਧਾਰ|Sentence Improvement"),
    "casport": ("ga", "ca", "ਖੇਡਾਂ|Sports"), "caint": ("ga", "ca", "ਕੌਮਾਂਤਰੀ|International"),
    "caawd": ("ga", "ca", "ਐਵਾਰਡ ਤੇ ਕਿਤਾਬਾਂ|Awards & Books"), "casch": ("ga", "ca", "ਯੋਜਨਾਵਾਂ ਤੇ ਮਿਸ਼ਨ|Schemes & Missions"),
    "cadef": ("ga", "ca", "ਰੱਖਿਆ ਤੇ ਵਿਗਿਆਨ|Defence & Science"), "caeco": ("ga", "ca", "ਅਰਥਚਾਰਾ ਤੇ ਕਾਰੋਬਾਰ|Economy & Business"),
    "catech": ("ga", "ca", "ਤਕਨੀਕ ਤੇ ਕੰਪਨੀਆਂ|Technology & Companies"), "calaw": ("ga", "ca", "ਕਾਨੂੰਨ ਤੇ ਬਿੱਲ|Laws & Bills"),
    "anci": ("ga", "hist", "ਪ੍ਰਾਚੀਨ ਇਤਿਹਾਸ|Ancient History"), "whist": ("ga", "hist", "ਵਿਸ਼ਵ ਇਤਿਹਾਸ|World History"),
    "world": ("ga", "geo", "ਵਿਸ਼ਵ ਭੂਗੋਲ|World"), "cons": ("ga", "pol", "ਸੰਵਿਧਾਨ ਸਭਾ ਤੇ ਸਰੋਤ|Constituent Assembly & Sources"),
    "rights": ("ga", "pol", "ਮੌਲਿਕ ਅਧਿਕਾਰ ਤੇ ਫਰਜ਼|Fundamental Rights & Duties"), "judi": ("ga", "pol", "ਨਿਆਂਪਾਲਿਕਾ|Judiciary"),
    "laws": ("ga", "pol", "ਕਾਨੂੰਨ ਤੇ ਫੈਸਲੇ|Laws & Judgments"), "bank": ("ga", "eco", "ਬੈਂਕਿੰਗ|Banking"),
    "epol": ("ga", "eco", "ਆਰਥਿਕ ਨੀਤੀ ਤੇ ਸੁਧਾਰ|Economic Policy & Reforms"), "book": ("ga", "stat", "ਕਿਤਾਬਾਂ ਤੇ ਲੇਖਕ|Books & Authors"),
    "sday": ("ga", "stat", "ਮਹੱਤਵਪੂਰਨ ਦਿਨ|Important Days"), "cultp": ("ga", "stat", "ਸੱਭਿਆਚਾਰ ਤੇ ਸਥਾਨ|Culture & Places"),
    "misc": ("ga", "stat", "ਪਹਿਲੇ, ਸਭ ਤੋਂ ਵੱਡੇ ਤੇ ਫੁਟਕਲ|Firsts, Superlatives & Misc."), "defe": ("ga", "stat", "ਰੱਖਿਆ|Defence"),
    "pgeo": ("ga", "pgk", "ਪੰਜਾਬ ਭੂਗੋਲ|Punjab Geography"), "phis": ("ga", "pgk", "ਪੰਜਾਬ ਇਤਿਹਾਸ|Punjab History"),
    "pcul": ("ga", "pgk", "ਸੱਭਿਆਚਾਰ ਤੇ ਸਾਹਿਤ|Culture & Literature"),
    "phy": ("sc", "phyg", "ਭੌਤਿਕ ਵਿਗਿਆਨ|Physics"), "chem": ("sc", "cheg", "ਰਸਾਇਣ ਵਿਗਿਆਨ|Chemistry"),
    "space": ("sc", "gsci", "ਪੁਲਾੜ ਤੇ ਖਗੋਲ|Space & Astronomy"), "agri": ("sc", "gsci", "ਖੇਤੀਬਾੜੀ|Agriculture"),
    "env": ("sc", "envg", "ਵਾਤਾਵਰਨ|Environment"), "roman": ("qa", "numb", "ਰੋਮਨ ਅੰਕ|Roman Numerals"),
    "wana": ("re", "verb", "ਸ਼ਬਦ ਸਮਾਨਤਾ|Word Analogy"), "wordf": ("re", "verb", "ਅੱਖਰਾਂ ਤੋਂ ਸ਼ਬਦ|Word from Letters"),
    "lana": ("re", "verb", "ਅੱਖਰ ਸਮਾਨਤਾ|Letter Analogy"),
    "order": ("re", "anal", "ਕ੍ਰਮ ਤੇ ਦਰਜਾਬੰਦੀ|Ranking & Order"),
    "seat": ("re", "anal", "ਬੈਠਣ ਦੀ ਵਿਵਸਥਾ|Seating Arrangement"),
    "cal": ("re", "anal", "ਕੈਲੰਡਰ|Calendar"),
    "dirn": ("re", "anal", "ਦਿਸ਼ਾ ਗਿਆਨ|Direction Sense"),
    "avg": ("qa", "ari", "ਔਸਤ|Average"),
    "speed": ("qa", "ari", "ਗਤੀ, ਸਮਾਂ ਤੇ ਦੂਰੀ|Speed, Time & Distance"),
    "ratio": ("qa", "ari", "ਅਨੁਪਾਤ ਤੇ ਸਾਂਝੇਦਾਰੀ|Ratio & Partnership"),
    "profit": ("qa", "ari", "ਲਾਭ-ਹਾਨੀ ਤੇ ਛੋਟ|Profit, Loss & Discount"),
    "numq": ("qa", "numb", "ਸੰਖਿਆਵਾਂ|Numbers & Divisibility"),
    "eqn": ("qa", "alg", "ਸਮੀਕਰਨ ਤੇ ਲੜੀਆਂ|Equations & Progressions"),
    "mensu": ("qa", "mens", "ਖੇਤਰਫਲ ਤੇ ਆਇਤਨ|Area & Volume"),
    "geomq": ("qa", "mens", "ਜਿਓਮੈਟਰੀ|Geometry"),
    "ipc": ("la", "lcri", "ਭਾਰਤੀ ਦੰਡ ਵਿਧਾਨ (IPC)|Indian Penal Code"),
    "crpc": ("la", "lcri", "ਫੌਜਦਾਰੀ ਜ਼ਾਬਤਾ (CrPC)|Code of Criminal Procedure"),
    "evid": ("la", "lcri", "ਸਬੂਤ ਐਕਟ|Evidence Act"),
    "cpc": ("la", "lciv", "ਦੀਵਾਨੀ ਜ਼ਾਬਤਾ (CPC)|Code of Civil Procedure"),
    "lim": ("la", "lciv", "ਮਿਆਦ ਐਕਟ|Limitation Act"),
    "sra": ("la", "lciv", "ਸਪੈਸਿਫਿਕ ਰਿਲੀਫ ਐਕਟ|Specific Relief Act"),
    "pcou": ("la", "lciv", "ਪੰਜਾਬ ਕੋਰਟਸ ਐਕਟ|Punjab Courts Act"),
    "contr": ("la", "lcom", "ਇਕਰਾਰ ਐਕਟ|Contract Act"),
    "sga": ("la", "lcom", "ਵਸਤੂ ਵਿਕਰੀ ਐਕਟ|Sale of Goods Act"),
    "partn": ("la", "lcom", "ਸਾਂਝੇਦਾਰੀ ਐਕਟ|Partnership Act"),
    "tpa": ("la", "lcom", "ਜਾਇਦਾਦ ਤਬਾਦਲਾ ਐਕਟ|Transfer of Property Act"),
    "regn": ("la", "lcom", "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਐਕਟ|Registration Act"),
    "hlaw": ("la", "lfam", "ਹਿੰਦੂ ਕਾਨੂੰਨ|Hindu Law"),
    "mlaw": ("la", "lfam", "ਮੁਸਲਿਮ ਕਾਨੂੰਨ|Muslim Law"),
    "conl": ("la", "lpub", "ਭਾਰਤ ਦਾ ਸੰਵਿਧਾਨ|Constitution of India"),
    "lterm": ("la", "lpub", "ਕਾਨੂੰਨੀ ਸ਼ਬਦ ਤੇ ਹੋਰ ਐਕਟ|Legal Terms & Other Acts"),
    "mcplx": ("ma", "alg", "ਕੰਪਲੈਕਸ ਸੰਖਿਆਵਾਂ|Complex Numbers"),
    "mquad": ("ma", "alg", "ਸਮੀਕਰਨ ਤੇ ਅਸਮਾਨਤਾਵਾਂ|Equations & Inequalities"),
    "mprog": ("ma", "alg", "ਲੜੀਆਂ (AP, GP)|Sequences & Progressions"),
    "mbin": ("ma", "alg", "ਬਾਇਨੋਮੀਅਲ ਥਿਊਰਮ|Binomial Theorem"),
    "mperm": ("ma", "alg", "ਕ੍ਰਮ-ਸੰਚੈ ਤੇ ਸੰਜੋਗ|Permutations & Combinations"),
    "mset": ("ma", "alg", "ਸੈੱਟ ਤੇ ਤਰਕ|Sets & Logic"),
    "mmat": ("ma", "alg", "ਮੈਟ੍ਰਿਕਸ ਤੇ ਡਿਟਰਮੀਨੈਂਟ|Matrices & Determinants"),
    "mnum": ("ma", "alg", "ਸੰਖਿਆ ਸਿਧਾਂਤ|Number Theory"),
    "mtrig": ("ma", "alg", "ਤਿਕੋਣਮਿਤੀ|Trigonometry"),
    "mgrp": ("ma", "mabs", "ਗਰੁੱਪ ਤੇ ਰਿੰਗ|Groups & Rings"),
    "mlin": ("ma", "mabs", "ਵੈਕਟਰ ਸਪੇਸ ਤੇ ਰੇਖੀ ਰੂਪਾਂਤਰਨ|Vector Spaces & Linear Maps"),
    "mreal": ("ma", "mabs", "ਲੜੀਆਂ ਦੀ ਕਨਵਰਜੈਂਸ ਤੇ ਰੀਅਲ ਐਨਾਲਿਸਿਸ|Convergence & Real Analysis"),
    "mlim": ("ma", "mcal", "ਲਿਮਿਟ ਤੇ ਨਿਰੰਤਰਤਾ|Limits & Continuity"),
    "mder": ("ma", "mcal", "ਡੈਰੀਵੇਟਿਵ|Differentiation"),
    "mapd": ("ma", "mcal", "ਡੈਰੀਵੇਟਿਵ ਦੇ ਉਪਯੋਗ|Applications of Derivatives"),
    "mint": ("ma", "mcal", "ਇੰਟੀਗ੍ਰੇਸ਼ਨ|Integration"),
    "mpde": ("ma", "mcal", "ਕਈ ਚੱਲਾਂ ਵਾਲੇ ਫੰਕਸ਼ਨ|Functions of Several Variables"),
    "mode": ("ma", "mcal", "ਡਿਫਰੈਂਸ਼ੀਅਲ ਸਮੀਕਰਨ|Differential Equations"),
    "mcoo": ("ma", "mgeo", "ਕੋਆਰਡੀਨੇਟ ਜਿਓਮੈਟਰੀ|Coordinate Geometry"),
    "mvec": ("ma", "mgeo", "ਵੈਕਟਰ ਤੇ 3D|Vectors & 3D Geometry"),
    "mlpp": ("ma", "mapp", "ਲੀਨੀਅਰ ਪ੍ਰੋਗ੍ਰਾਮਿੰਗ|Linear Programming"),
    "mnm": ("ma", "mapp", "ਸੰਖਿਆਤਮਕ ਵਿਧੀਆਂ|Numerical Methods"),
    "mpro": ("ma", "mapp", "ਸੰਭਾਵਨਾ|Probability"),
    "msta": ("ma", "mapp", "ਅੰਕੜਾ ਵਿਗਿਆਨ|Statistics"),
    "mmec": ("ma", "mapp", "ਮਕੈਨਿਕਸ|Mechanics"),
    "pmech": ("px", "pcla", "ਮਕੈਨਿਕਸ|Mechanics"),
    "pther": ("px", "pcla", "ਥਰਮੋ ਤੇ ਅੰਕੜਾ ਭੌਤਿਕੀ|Thermal & Statistical Physics"),
    "pem": ("px", "pcla", "ਬਿਜਲੀ ਤੇ ਚੁੰਬਕਤਾ|Electricity & Magnetism"),
    "popt": ("px", "pcla", "ਤਰੰਗਾਂ ਤੇ ਪ੍ਰਕਾਸ਼|Waves & Optics"),
    "pquan": ("px", "pmod", "ਕੁਆਂਟਮ ਤੇ ਪਰਮਾਣੂ|Quantum & Atomic Physics"),
    "pnucl": ("px", "pmod", "ਨਿਊਕਲੀਅਰ ਤੇ ਕਣ ਭੌਤਿਕੀ|Nuclear & Particle Physics"),
    "psol": ("px", "pmod", "ਠੋਸ ਅਵਸਥਾ|Solid State Physics"),
    "pspec": ("px", "pmod", "ਸਪੈਕਟ੍ਰੋਸਕੋਪੀ|Spectroscopy"),
    "prel": ("px", "pmod", "ਸਾਪੇਖਤਾ|Relativity"),
    "cstr": ("cx", "cphy", "ਪਰਮਾਣੂ ਬਣਤਰ|Atomic Structure"),
    "cspec": ("cx", "cphy", "ਸਪੈਕਟ੍ਰੋਸਕੋਪੀ|Spectroscopy"),
    "csto": ("cx", "cphy", "ਮੋਲ ਧਾਰਨਾ ਤੇ ਗੈਸਾਂ|Stoichiometry & Gases"),
    "celec": ("cx", "cphy", "ਬਿਜਲਈ ਰਸਾਇਣ ਤੇ ਘੋਲ|Electrochemistry & Solutions"),
    "cequi": ("cx", "cphy", "ਰਸਾਇਣਕ ਤੇ ਆਇਨਿਕ ਸੰਤੁਲਨ|Chemical & Ionic Equilibrium"),
    "cther": ("cx", "cphy", "ਥਰਮੋਡਾਇਨਾਮਿਕਸ|Thermodynamics"),
    "csurf": ("cx", "cphy", "ਸਤਹਿ ਤੇ ਠੋਸ ਅਵਸਥਾ|Surface & Solid State"),
    "ckin": ("cx", "cphy", "ਗਤੀ ਤੇ ਨਿਊਕਲੀਅਰ ਰਸਾਇਣ|Kinetics & Nuclear Chemistry"),
    "ccoor": ("cx", "cino", "ਕੋਆਰਡੀਨੇਸ਼ਨ ਤੇ d/f-ਬਲਾਕ|Coordination & d/f-Block"),
    "cper": ("cx", "cino", "ਆਵਰਤੀ ਸਾਰਣੀ ਤੇ ਤੱਤ|Periodicity & Elements"),
    "crea": ("cx", "corg", "ਰੀਏਜੈਂਟ ਤੇ ਨਾਮੀ ਕਿਰਿਆਵਾਂ|Reagents & Named Reactions"),
    "cstb": ("cx", "corg", "ਬਣਤਰ, ਸਥਿਰਤਾ ਤੇ ਕਿਰਿਆਸ਼ੀਲਤਾ|Structure, Stability & Reactivity"),
    "cbio": ("cx", "corg", "ਬਾਇਓਅਣੂ ਤੇ ਪੋਲੀਮਰ|Biomolecules & Polymers"),
    "bana": ("bx", "bplt", "ਪੌਦਾ ਅੰਦਰੂਨੀ ਬਣਤਰ|Plant Anatomy"),
    "btax": ("bx", "bplt", "ਫੈਮਿਲੀਆਂ, ਫੁੱਲ ਤੇ ਫਲ|Families, Flowers & Fruits"),
    "bcls": ("bx", "bplt", "ਵਰਗੀਕਰਨ ਤੇ ਇਤਿਹਾਸ|Classification & History"),
    "bdiv": ("bx", "bplt", "ਕਾਈ ਤੋਂ ਜਿਮਨੋਸਪਰਮ|Algae to Gymnosperms"),
    "bphys": ("bx", "blif", "ਪੌਦਾ ਕਿਰਿਆ ਤੇ ਹਾਰਮੋਨ|Plant Physiology & Hormones"),
    "bgen": ("bx", "blif", "ਸੈੱਲ ਤੇ ਜੈਨੇਟਿਕਸ|Cell Biology & Genetics"),
    "beco": ("bx", "blif", "ਪਰਿਆਵਰਨ|Ecology"),
    "becn": ("bx", "blif", "ਆਰਥਿਕ ਬਨਸਪਤੀ ਤੇ ਕਲਮਾਂ|Economic Botany & Propagation"),
    "bpath": ("bx", "blif", "ਪੌਦਾ ਰੋਗ|Plant Pathology"),
    "zphy": ("zx", "zani", "ਜੀਵ ਕਿਰਿਆ ਵਿਗਿਆਨ|Animal Physiology"),
    "zdiv": ("zx", "zani", "ਜੰਤੂ ਵਿਭਿੰਨਤਾ|Animal Diversity"),
    "zrep": ("zx", "zani", "ਪ੍ਰਜਨਨ ਤੇ ਭਰੂਣ ਵਿਗਿਆਨ|Reproduction & Embryology"),
    "zgen": ("zx", "zlif", "ਜੈਨੇਟਿਕਸ ਤੇ ਬਾਇਓਟੈਕਨਾਲੋਜੀ|Genetics & Biotechnology"),
    "zeco": ("zx", "zlif", "ਪਰਿਆਵਰਨ ਤੇ ਵਿਕਾਸ|Ecology & Evolution"),
    "zapp": ("zx", "zlif", "ਵਿਹਾਰਕ ਜੀਵ ਵਿਗਿਆਨ ਤੇ ਸਿਹਤ|Applied Zoology & Health"),
    "nser": ("re", "nume", "ਅੰਕ ਲੜੀ|Number Series"), "nana": ("re", "nume", "ਅੰਕ ਸਮਾਨਤਾ|Number Analogy"),
    "nops": ("re", "nume", "ਗਣਿਤਕ ਚਿੰਨ੍ਹ ਬਦਲੀ|Mathematical Operations"),
    "code": ("re", "verb", "ਕੋਡਿੰਗ-ਡੀਕੋਡਿੰਗ|Coding-Decoding"), "lser": ("re", "verb", "ਅੱਖਰ ਲੜੀ|Letter Series"),
    "odd": ("re", "verb", "ਵੱਖਰਾ ਚੁਣੋ|Odd One Out"), "blood": ("re", "verb", "ਖੂਨ ਦੇ ਰਿਸ਼ਤੇ|Blood Relations"),
    "venn": ("re", "anal", "ਵੈੱਨ ਚਿੱਤਰ|Venn Diagrams"), "age": ("qa", "ari", "ਉਮਰ|Ages"),
    "work": ("qa", "ari", "ਸਮਾਂ ਤੇ ਕੰਮ|Time & Work"),
    "hw": ("co", "hard", "ਹਾਰਡਵੇਅਰ / ਸਟੋਰੇਜ|Hardware & Storage"), "io": ("co", "hard", "ਇਨਪੁੱਟ-ਆਊਟਪੁੱਟ ਡਿਵਾਈਸ|Input / Output Devices"),
    "abbr": ("co", "hard", "ਸੰਖੇਪ ਰੂਪ ਤੇ ਇਕਾਈਆਂ|Abbreviations & Units"), "web": ("co", "net", "ਇੰਟਰਨੈੱਟ ਸੇਵਾਵਾਂ|Internet Services"),
    "lan": ("co", "secu", "ਨੈੱਟਵਰਕ ਤੇ VoIP|Networking & VoIP"), "oss": ("co", "oper", "OS ਦੀਆਂ ਕਿਸਮਾਂ|OS Types & Concepts"),
    "word": ("co", "off", "MS Word|MS Word"), "excel": ("co", "off", "MS Excel|MS Excel"), "ppt": ("co", "off", "MS PowerPoint|MS PowerPoint"),
    "biol": ("sc", "bio", "ਮਨੁੱਖੀ ਸਰੀਰ|Human Body"), "gsc": ("sc", "gsci", "ਪਦਾਰਥ ਤੇ ਗੁਣ|Matter & Properties"),
    "bact": ("ve", "dis", "ਬੈਕਟੀਰੀਆ ਦੇ ਰੋਗ|Bacterial Diseases"), "viral": ("ve", "dis", "ਵਾਇਰਲ ਰੋਗ|Viral Diseases"),
    "proto": ("ve", "dis", "ਪ੍ਰੋਟੋਜ਼ੋਆ ਦੇ ਰੋਗ|Protozoan Diseases"), "para": ("ve", "dis", "ਪਰਜੀਵੀ ਤੇ ਕੀੜੇ|Parasites & Vectors"),
    "metab": ("ve", "dis", "ਮੈਟਾਬੋਲਿਕ ਤੇ ਘਾਟ ਵਾਲੇ ਰੋਗ|Metabolic & Deficiency Diseases"),
    "zoon": ("ve", "dis", "ਪਸ਼ੂਆਂ ਤੋਂ ਮਨੁੱਖ ਨੂੰ ਰੋਗ|Zoonoses & Public Health"),
    "cycle": ("ve", "rep", "ਹੀਟ ਚੱਕਰ, ਗਰਭ ਤੇ ਸੂਣਾ|Estrous Cycle, Gestation & Calving"),
    "semen": ("ve", "rep", "ਵੀਰਜ ਤੇ ਬਨਾਵਟੀ ਗਰਭਦਾਨ|Semen & Artificial Insemination"),
    "rdis": ("ve", "rep", "ਪ੍ਰਜਨਨ ਰੋਗ|Reproductive Disorders"),
    "lab": ("ve", "cli", "ਲੈਬ ਟੈਸਟ ਤੇ ਨਿਦਾਨ|Lab Tests & Diagnosis"), "drug": ("ve", "cli", "ਦਵਾਈਆਂ ਤੇ ਜ਼ਹਿਰ ਦੇ ਤੋੜ|Drugs & Antidotes"),
    "surg": ("ve", "cli", "ਸਰਜਰੀ ਤੇ ਰੋਗਾਣੂ-ਮੁਕਤੀ|Surgery & Sterilisation"),
    "breed": ("ve", "hus", "ਨਸਲਾਂ ਤੇ ਅੰਕੜੇ|Breeds & Livestock Statistics"), "feed": ("ve", "hus", "ਖੁਰਾਕ ਤੇ ਚਾਰਾ|Feeding & Fodder"),
    "mgmt": ("ve", "hus", "ਸਾਂਭ-ਸੰਭਾਲ ਤੇ ਰਿਕਾਰਡ|Handling, Care & Records"), "anat": ("ve", "hus", "ਸਰੀਰ ਰਚਨਾ|Anatomy & Physiology"),
    "ext": ("ve", "hus", "ਪਸਾਰ ਸਿੱਖਿਆ|Extension Education"),
    "kgrow": ("cd", "kdev", "ਵਾਧਾ, ਪੜਾਅ ਤੇ ਵੰਸ਼|Growth, Stages & Heredity"),
    "ktheo": ("cd", "kdev", "ਪਿਆਜੇ, ਕੋਹਲਬਰਗ ਤੇ ਵਾਇਗੋਤਸਕੀ|Piaget, Kohlberg & Vygotsky"),
    "klang": ("cd", "kdev", "ਬੋਲੀ ਦਾ ਵਿਕਾਸ|Language Development"),
    "klaw": ("cd", "klrn", "ਸਿੱਖਣ ਦੇ ਸਿਧਾਂਤ|Learning Theories"),
    "kmeth": ("cd", "klrn", "ਅਧਿਆਪਨ ਵਿਧੀਆਂ ਤੇ NEP|Teaching Methods & NEP"),
    "kint": ("cd", "kind", "ਬੁੱਧੀ ਤੇ ਵਿਅਕਤੀਗਤ ਭਿੰਨਤਾ|Intelligence & Individual Differences"),
    "kspn": ("cd", "kind", "ਵਿਸ਼ੇਸ਼ ਲੋੜਾਂ ਵਾਲੇ ਬੱਚੇ|Children with Special Needs"),
    "kmot": ("cd", "kind", "ਪ੍ਰੇਰਨਾ, ਭਾਵਨਾ ਤੇ ਵਿਹਾਰ|Motivation, Emotion & Behaviour"),
    "pbped": ("pb", "ped", "ਪੰਜਾਬੀ ਅਧਿਆਪਨ|Teaching of Punjabi"),
    "pbrc": ("pb", "read", "ਪੈਰ੍ਹਾ ਤੇ ਕਵਿਤਾ ਸਮਝ|Passage & Poem Comprehension"),
    "pbmean": ("pb", "voc", "ਬਹੁ-ਅਰਥਕ ਸ਼ਬਦ|Words with Many Meanings"),
    "pbfolk": ("pb", "cult", "ਲੋਕ-ਗੀਤ|Folk Songs"),
    "enped": ("en", "ped", "ਅੰਗਰੇਜ਼ੀ ਅਧਿਆਪਨ|Teaching of English"),
    "enphon": ("en", "lang", "ਧੁਨੀ ਵਿਗਿਆਨ|Phonetics"),
    "enpos": ("en", "gram", "ਸ਼ਬਦ ਸ਼੍ਰੇਣੀਆਂ|Parts of Speech"),
    "pm1": ("ma", "ped", "ਵਿਧੀਆਂ ਤੇ ਗਤੀਵਿਧੀਆਂ|Methods & Activities"),
    "pm2": ("ma", "ped", "ਪਾਠਕ੍ਰਮ ਤੇ ਮੁਲਾਂਕਣ|Curriculum & Evaluation"),
    "ps1": ("sc", "ped", "ਵਿਧੀਆਂ ਤੇ ਸਰੋਤ|Methods & Resources"),
    "ps2": ("sc", "ped", "ਮੁਲਾਂਕਣ|Evaluation"),
    "pe1": ("ev", "ped", "ਵਿਧੀਆਂ ਤੇ ਗਤੀਵਿਧੀਆਂ|Methods & Activities"),
    "pe2": ("ev", "ped", "ਮੁਲਾਂਕਣ|Evaluation"),
    "po1": ("ss", "ped", "ਵਿਧੀਆਂ ਤੇ ਸਹਾਇਕ ਸਮੱਗਰੀ|Methods & Teaching Aids"),
    "po2": ("ss", "ped", "ਪਾਠਕ੍ਰਮ ਤੇ ਮੁਲਾਂਕਣ|Curriculum & Evaluation"),
    "tnum": ("ma", "ari", "ਸੰਖਿਆਵਾਂ ਤੇ ਭਿੰਨਾਂ|Numbers & Fractions"),
    "twork": ("ma", "ari", "ਸਮਾਂ, ਕੰਮ ਤੇ ਅਨੁਪਾਤ|Time, Work & Ratio"),
    "tgeo": ("ma", "mgeo", "ਆਕਾਰ, ਕੋਣ ਤੇ ਚੱਕਰ|Shapes, Angles & Circles"),
    "tmens": ("ma", "mens", "ਖੇਤਰਫਲ ਤੇ ਆਇਤਨ|Area & Volume"),
    "talg": ("ma", "alg", "ਬੀਜ-ਗਣਿਤਕ ਵਿਅੰਜਕ|Algebraic Expressions"),
    "thist": ("ma", "mhis", "ਗਣਿਤ-ਵਿਗਿਆਨੀ ਤੇ ਗ੍ਰੰਥ|Mathematicians & Texts"),
    "evliv": ("ev", "evna", "ਪੌਦੇ ਤੇ ਜਾਨਵਰ|Plants & Animals"),
    "evwat": ("ev", "evna", "ਪਾਣੀ|Water"),
    "evphy": ("ev", "evna", "ਰਗੜ ਬਲ|Friction"),
    "evfood": ("ev", "evho", "ਭੋਜਨ ਤੇ ਪੋਸ਼ਣ|Food & Nutrition"),
    "evhom": ("ev", "evho", "ਘਰ, ਪਰੰਪਰਾ ਤੇ ਆਵਾਜਾਈ|Shelter, Traditions & Travel"),
    "evgam": ("ev", "evho", "ਪਰਿਵਾਰ ਤੇ ਖੇਡਾਂ|Family & Games"),
    "sfood": ("sc", "bio", "ਭੋਜਨ ਤੇ ਰੋਗ|Food & Disease"),
    "sclas": ("sc", "bio", "ਜੀਵਾਂ ਦੇ ਲੱਛਣ ਤੇ ਵਰਗੀਕਰਨ|Living World & Classification"),
    "sele": ("sc", "phyg", "ਬਿਜਲੀ ਤੇ ਚੁੰਬਕਤਾ|Electricity & Magnetism"),
    "sgeo": ("ss", "geo", "ਵਾਯੂਮੰਡਲ ਤੇ ਜਲਵਾਯੂ|Atmosphere & Climate"),
    "slan": ("ss", "geo", "ਭੂ-ਆਕਾਰ, ਪਾਣੀ ਤੇ ਸਰੋਤ|Landforms, Water & Resources"),
    "shan": ("ss", "hist", "ਪ੍ਰਾਚੀਨ ਭਾਰਤ|Ancient India"),
    "smed": ("ss", "hist", "ਮੱਧਕਾਲ ਤੇ ਮੁਗ਼ਲ|Medieval & Mughal India"),
    "smod": ("ss", "hist", "ਅੰਗਰੇਜ਼ੀ ਰਾਜ ਤੇ ਆਜ਼ਾਦੀ ਲਹਿਰ|British Rule & Freedom Movement"),
    "scon": ("ss", "civ", "ਸੰਵਿਧਾਨ ਤੇ ਅਧਿਕਾਰ|Constitution & Rights"),
    "sgov": ("ss", "civ", "ਸੰਸਦ, ਸਰਕਾਰ ਤੇ ਨਿਆਂਪਾਲਿਕਾ|Parliament, Executive & Judiciary"),
    "spa": ("ss", "civ", "ਪੰਚਾਇਤੀ ਰਾਜ|Panchayati Raj"),
    "ssoc": ("ss", "civ", "ਸਮਾਜਿਕ ਨਿਆਂ ਤੇ ਮਨੁੱਖੀ ਸਰੋਤ|Social Justice & Human Resources"),
    "cgk": ("ga", "cgkg", "ਚੰਡੀਗੜ੍ਹ ਜੀ.ਕੇ.|Chandigarh GK"),
    "hgk": ("ga", "cgkg", "ਹਰਿਆਣਾ ਜੀ.ਕੇ.|Haryana GK"),
    "ecob": ("ga", "eco", "ਮੂਲ ਅਰਥ-ਸ਼ਾਸਤਰ|Basic Economics"),
    "dise": ("sc", "bio", "ਰੋਗ ਤੇ ਸਿਹਤ|Diseases & Health"),
    "sraj": ("ph", "sikh", "ਸਿੱਖ ਰਾਜ ਤੇ ਮਿਸਲਾਂ|Sikh Empire & Misls"),
    "pct": ("qa", "ari", "ਪ੍ਰਤੀਸ਼ਤ|Percentage"),
    "sint": ("qa", "ari", "ਵਿਆਜ|Interest"),
    "dint": ("qa", "dint", "ਸਾਰਣੀ ਤੇ ਪਾਈ ਚਾਰਟ|Tables & Pie Charts"),
    "syl": ("re", "anal", "ਸਿਲੋਜਿਜ਼ਮ|Syllogism"),
    "clock": ("re", "anal", "ਘੜੀ|Clocks"),
    "dict": ("re", "verb", "ਸ਼ਬਦਕੋਸ਼ ਕ੍ਰਮ|Dictionary Order"),
    "matr": ("re", "nume", "ਮੈਟ੍ਰਿਕਸ ਤੇ ਗੁੰਮ ਅੰਕ|Matrix & Missing Number"),
    "fig": ("re", "nonv", "ਚਿੱਤਰ, ਪਾਸਾ ਤੇ ਪਰਛਾਵਾਂ|Figures, Dice & Images"),
    "prog": ("co", "cs", "ਪ੍ਰੋਗਰਾਮਿੰਗ|Programming"),
    "dbms": ("co", "cs", "ਡਾਟਾਬੇਸ|Databases"),
    "dsa": ("co", "cs", "ਡਾਟਾ ਸਟ੍ਰਕਚਰ ਤੇ ਐਲਗੋਰਿਦਮ|Data Structures & Algorithms"),
    "dlog": ("co", "cs", "ਡਿਜੀਟਲ ਲਾਜਿਕ ਤੇ ਨੰਬਰ ਸਿਸਟਮ|Digital Logic & Number Systems"),
    "softw": ("co", "cs", "ਸਾਫਟਵੇਅਰ ਤੇ ਫਲੋਅ ਚਾਰਟ|Software & Flow Charts"),
    "netw": ("co", "secu", "ਨੈੱਟਵਰਕ ਤੇ ਪ੍ਰੋਟੋਕੋਲ|Networks & Protocols"),
    "virus": ("co", "secu", "ਵਾਇਰਸ ਤੇ ਸੁਰੱਖਿਆ|Viruses & Security"),
    "enphr": ("en", "voc", "ਫਰੇਜ਼ਲ ਵਰਬ|Phrasal Verbs"),
    "enplu": ("en", "gram", "ਵਚਨ ਤੇ ਡਿਗਰੀ|Number & Degrees"),
    "itax": ("ac", "atax", "ਆਮਦਨ ਕਰ|Income Tax"),
    "gst": ("ac", "atax", "ਜੀ.ਐੱਸ.ਟੀ.|GST"),
    "abas": ("ac", "aacc", "ਮੂਲ ਲੇਖਾਕਾਰੀ|Accounting Basics"),
    "astd": ("ac", "aacc", "ਲੇਖਾ ਤੇ ਆਡਿਟ ਸਟੈਂਡਰਡ|Accounting & Audit Standards"),
    "acos": ("ac", "aacc", "ਲਾਗਤ ਲੇਖਾ ਤੇ ਅਨੁਪਾਤ|Costing & Ratios"),
    "amkt": ("ac", "afin", "ਸ਼ੇਅਰ ਬਾਜ਼ਾਰ ਤੇ ਬੈਂਕਿੰਗ|Markets & Banking"),
    "acom": ("ac", "afin", "ਕਾਰੋਬਾਰ ਤੇ ਕੰਪਨੀ ਕਾਨੂੰਨ|Business & Company Law"),
    "acrop": ("ag", "agcr", "ਫ਼ਸਲਾਂ|Crops"),
    "ahort": ("ag", "agcr", "ਬਾਗ਼ਬਾਨੀ|Horticulture"),
    "asoil": ("ag", "agso", "ਮਿੱਟੀ, ਸਿੰਚਾਈ ਤੇ ਰੋਗ|Soil, Irrigation & Disorders"),
    "apol": ("ag", "agso", "ਖੇਤੀ ਨੀਤੀ ਤੇ ਅੰਕੜੇ|Farm Policy & Statistics"),
}
LV = {"E": ("ਆਸਾਨ", "Easy"), "M": ("ਦਰਮਿਆਨਾ", "Medium"), "H": ("ਔਖਾ", "Hard")}


def bi(pa, en=None):
    if en is None:
        pa, en = pa.split("|", 1)
    return (f'<span class="pa">{escape(pa.strip(), quote=False)}</span>'
            f'<span class="en">{escape(en.strip(), quote=False)}</span>')


def names(code):
    s, g, c = CH[code]
    return S[s], G[g], c


def load(path):
    m = {"dir": path.parent.name, "slug": path.parent.parent.name,
         "pdf": [], "part": [], "find": {}, "q": OrderedDict(), "sample": []}
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        t = re.match(r"(\d+) ([A-DX*-]|[A-D](?:,[A-D])+) ([EMH]) (\w+)$", line)
        if t:
            q = int(t[1])
            if q in m["q"] or t[4] not in CH:
                sys.exit(f"{path}:{n}: repeated question or unknown chapter: {line}")
            m["q"][q] = (t[2], t[3], t[4])
        elif re.match(r"\d+-\d+ \|", line):
            rng, code, lv = [x.strip() for x in line.split("|")]
            a, b = map(int, rng.split("-"))
            if code not in CH or len(lv.split()) != b - a + 1:
                sys.exit(f"{path}:{n}: cannot read: {line}")
            for q, x in zip(range(a, b + 1), lv.split()):
                m["q"][q] = ("-", x, code)
        elif re.match(r"Q\d+ \|", line):
            f = [x.strip() for x in line.split("|")]
            if len(f) != 6:
                sys.exit(f"{path}:{n}: a sample needs a question and four options")
            m["sample"].append((int(f[0][1:]), f[1], f[2:]))
        elif line.startswith("find "):
            k, v = line[5:].split(":", 1)
            m["find"].setdefault(int(k), []).append(v.strip())
        else:
            k, sep, v = line.partition(":")
            if not sep:
                sys.exit(f"{path}:{n}: cannot read: {line}")
            if k in ("pdf", "part"):
                m[k].append([x.strip() for x in v.split(";")])
            else:
                m[k] = v.strip()
    want = []
    for p in m["part"]:
        a, b = map(int, p[0].split("-"))
        want += range(a, b + 1)
    if list(m["q"]) != want:
        sys.exit(f"{path}: the tagged questions are not exactly those of its parts: "
                 f"{sorted(set(want) ^ set(m['q']))[:10] or 'order'}")
    return m


def tree(qs):
    """[(subject, n, emh, [(sub, n, emh, [(chapter, n, emh)])])], busiest first."""
    def grp(rows, level):
        by = OrderedDict()
        for r in rows:
            by.setdefault(names(r[2])[level], []).append(r)
        out = []
        for name, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
            c = Counter(r[1] for r in rs)
            out.append((name, len(rs), [c[k] for k in "EMH"],
                        grp(rs, level + 1) if level < 2 else []))
        return out
    return grp(list(qs), 0)


def split(emh):
    t = sum(emh)
    return '<div class="split">' + "".join(
        f'<i class="{k}" style="width:{v * 100 / t:.2f}%"><b>{v}</b></i>'
        for k, v in zip("emh", emh) if v) + "</div>"


def sec(eyebrow, h2, body, lead=""):
    lead = f'<p class="lead">{bi(lead)}</p>' if lead else ""
    h2 = h2 if "|" not in h2 else bi(h2)
    return (f'<section><div class="wrap"><div class="eyebrow">{bi(eyebrow)}</div>'
            f"<h2>{h2}</h2>{lead}{body}</div></section>")


def finds(items):
    return "".join(f'<div class="fnd2"><b>{i}.</b> {bi(x)}</div>' for i, x in enumerate(items, 1))


def faq(items):
    return sec("FAQ|FAQ", "ਅਕਸਰ ਪੁੱਛੇ ਸਵਾਲ|Frequently asked", "".join(
        f'<details class="faq"><summary>{bi(q)}</summary><p>{bi(a)}</p></details>' for q, a in items))


def method(m, trend=False):
    scan = m.get("source") == "scan"
    src_pa = ("ਪੇਪਰ ਪੜ੍ਹ ਕੇ ਹਰ ਸਵਾਲ ਗਿਣਿਆ ਗਿਆ; ਤੁਲਨਾ ਸਿਰਫ਼ ਉਨ੍ਹਾਂ ਪੇਪਰਾਂ ਵਿਚਕਾਰ ਹੈ ਜੋ ਅਸੀਂ ਪੜ੍ਹੇ।" if trend else
              "ਇਹ ਪੇਪਰ ਫੋਟੋ-ਸਕੈਨ ਸੀ; ਸਵਾਲ ਪੰਨੇ ਪੜ੍ਹ ਕੇ ਗਿਣੇ ਗਏ।" if scan else "ਸਵਾਲ ਅਸਲੀ ਪੇਪਰ ਦੇ PDF ਵਿੱਚੋਂ ਪੜ੍ਹ ਕੇ ਗਿਣੇ ਗਏ।")
    src_en = ("Every question in each paper we read was counted; the comparison covers only the papers we read." if trend else
              "This paper is a photo scan; the questions were read from the pages." if scan else
              "The questions were read and counted from the paper's PDF.")
    st = m.get("set")
    li_pa = f"<li><b>ਸੀਰੀਜ਼:</b> Set {st}</li>" if st and not trend else ""
    li_en = f"<li><b>Series / set:</b> Set {st}</li>" if st and not trend else ""
    return sec("ਪਾਰਦਰਸ਼ਤਾ|Transparency", "ਇਹ ਵਿਸ਼ਲੇਸ਼ਣ ਕਿਵੇਂ ਬਣਿਆ|How this analysis was made",
               f'<ul class="meth pa"><li><b>ਸਰੋਤ:</b> {src_pa}</li><li><b>ਚੈਪਟਰ ਦੀ ਵੰਡ:</b> ਹਰ ਸਵਾਲ ਸਿਰਫ਼ ਇੱਕ ਚੈਪਟਰ ਵਿੱਚ ਗਿਣਿਆ ਗਿਆ ਹੈ।</li>'
               "<li><b>ਆਸਾਨ / ਦਰਮਿਆਨਾ / ਔਖਾ:</b> ਇਹ ਸਾਡੀ ਆਪਣੀ ਰੇਟਿੰਗ ਹੈ (ਸਿੱਧਾ ਤੇ ਆਮ ਪੜ੍ਹਿਆ ਸਵਾਲ = ਆਸਾਨ; ਕਈ ਕਦਮਾਂ ਜਾਂ ਘੱਟ ਪੜ੍ਹੇ ਤੱਥ = ਔਖਾ)।</li>"
               f'{li_pa}</ul>\n<ul class="meth en"><li><b>Source:</b> {src_en}</li><li><b>Chapter split:</b> each question is counted in exactly one chapter.</li>'
               "<li><b>Easy / Medium / Hard:</b> our own rating (direct, widely studied = easy; several steps or rarely studied fact = hard).</li>"
               f"{li_en}</ul>")


def shell(title, desc, h1, lead, facts, body):
    fx = "".join(f'<div class="fact"><b>{v}</b><span>{bi(l)}</span></div>' for v, l in facts)
    return ("<!DOCTYPE html><html lang=\"pa\"><head><meta charset=\"utf-8\">\n"
            "<!-- written by scripts/pyq_analysis_write.py from tags.txt - edit tags.txt, not this file -->\n"
            f"<title>{escape(title)}</title><meta name=\"description\" content=\"{escape(desc)}\">\n"
            f'<script type="application/ld+json">{{"datePublished": "{DATE}"}}</script></head><body class="l-pa">\n'
            f'<header class="hero"><div class="wrap"><h1>{bi(h1)}</h1><p>{bi(lead)}</p>'
            f'<div class="facts">{fx}</div></div></header>{body}</body></html>\n').replace("।", "&#x964;")


KEYS = {
    "printed": ("ਇਹ ਜਵਾਬ ਉਹੀ ਹਨ ਜੋ ਪ੍ਰਸ਼ਨ ਪੱਤਰ ਦੀ ਇਸੇ PDF ਵਿੱਚ ਛਪੇ ਹਨ; ਵੱਖਰੀ ਸਰਕਾਰੀ ਆਂਸਰ ਕੀ ਸਾਡੇ ਕੋਲ ਨਹੀਂ ਹੈ",
                "These are the answers printed in the question paper PDF itself; we do not have a separate official key"),
    "official": ("ਇਹ ਬੋਰਡ ਦੀ ਅੰਤਿਮ (final) ਆਂਸਰ ਕੀ ਹੈ", "This is the board's final answer key"),
    "revised": ("ਇਹ ਵਿਭਾਗ ਦੀ ਸੋਧੀ ਹੋਈ (revised) ਆਂਸਰ ਕੀ ਹੈ", "This is the department's revised answer key"),
    "proposed": ("ਇਹ ਹਾਈ ਕੋਰਟ ਦੀ ਪ੍ਰਸਤਾਵਿਤ (proposed) ਆਂਸਰ ਕੀ ਹੈ; ਇਤਰਾਜ਼ਾਂ ਤੋਂ ਬਾਅਦ ਕੁਝ ਜਵਾਬ ਬਦਲੇ ਹੋ ਸਕਦੇ ਹਨ",
                 "This is the High Court's proposed answer key; a few answers may have changed after objections"),
    "first": ("ਇਹ ਬੋਰਡ ਦੀ ਜਾਰੀ ਕੀਤੀ ਪਹਿਲੀ ਆਂਸਰ ਕੀ ਹੈ; ਅੰਤਿਮ ਕੀ ਵਿੱਚ ਕੁਝ ਜਵਾਬ ਬਦਲੇ ਹੋ ਸਕਦੇ ਹਨ",
              "This is the first key the board issued; a few answers may have changed in the final key"),
}


def listing(nodes, k, lang):
    i = 0 if lang == "pa" else 1
    return ", ".join(f"{n.split('|')[i]} ({c})" for n, c in nodes[:k])


def mark(ans):
    return {"*": "★", "X": "✕"}.get(ans, ans.replace(",", "/"))


def part_page(m, n):
    rng, pa, en, about_pa, about_en = m["part"][n - 1]
    a, b = map(int, rng.split("-"))
    num = (lambda q: q - a + 1) if m.get("restart") else (lambda q: q)   # "restart: yes": each part starts at Q1
    qs = {q: v for q, v in m["q"].items() if a <= q <= b}
    tr, total = tree(qs.values()), len(qs)
    emh = [sum(1 for v in qs.values() if v[1] == k) for k in "EMH"]
    chap = Counter(names(v[2])[2] for v in qs.values()).most_common()
    hard = max((s for s in tr if s[1] >= 5), key=lambda s: s[2][2] / s[1], default=None)
    items = [
        f"{total} ਸਵਾਲਾਂ ਦੀ ਵੰਡ: " + "; ".join(f"{s[0].split('|')[0]} {s[1]}" for s in tr) + "।|"
        f"Split of the {total} questions: " + "; ".join(f"{s[0].split('|')[1]} {s[1]}" for s in tr) + ".",
        f"ਸਭ ਤੋਂ ਵੱਧ ਸਵਾਲ ਇਨ੍ਹਾਂ ਚੈਪਟਰਾਂ ਤੋਂ ਆਏ: {listing(chap, 4, 'pa')}।|"
        f"The busiest chapters were {listing(chap, 4, 'en')}.",
        f"ਸਾਡੀ ਰੇਟਿੰਗ ਮੁਤਾਬਕ {emh[0]} ਸਵਾਲ ਆਸਾਨ, {emh[1]} ਦਰਮਿਆਨੇ ਅਤੇ {emh[2]} ਔਖੇ ਹਨ।|"
        f"By our rating, {emh[0]} questions are easy, {emh[1]} medium and {emh[2]} hard."]
    if hard and hard[2][2] > 1 and len(tr) > 1:
        hp, he = hard[0].split("|")
        items.append(f"{hp} ਸਭ ਤੋਂ ਔਖਾ ਰਿਹਾ: {hard[1]} ਵਿੱਚੋਂ {hard[2][2]} ਸਵਾਲ ਔਖੇ।|"
                     f"{he} was the hardest section: {hard[2][2]} of {hard[1]} questions rated hard.")
    items += m["find"].get(n, [])
    rows = (f'<tr><th>{bi("ਵਿਸ਼ਾ / ਉਪ-ਵਿਸ਼ਾ / ਚੈਪਟਰ|Subject / sub-subject / chapter")}</th>'
            f'<th>{bi("ਆਸਾਨ–ਔਖਾ|Easy–Hard")}</th><th class="n">#</th></tr>')
    for s in tr:
        rows += f'<tr class="s"><td>{bi(s[0])}</td><td class="sp">{split(s[2])}</td><td class="n">{s[1]}</td></tr>'
        for g in s[3]:
            rows += f'<tr class="ss"><td>{bi(g[0])}</td><td class="sp">{split(g[2])}</td><td class="n">{g[1]}</td></tr>'
            for c in g[3]:
                rows += (f'<tr><td style="padding-left:28px">{bi(c[0])}</td><td class="sp">{split(c[2])}</td>'
                         f'<td class="n">{c[1]}</td></tr>')
    body = sec("ਮੁੱਖ ਨਤੀਜੇ|Key findings", "ਇਸ ਭਾਗ ਤੋਂ ਕੀ ਸਿੱਖੀਏ|What this part tells you", finds(items))
    body += sec("ਵਿਸ਼ਾ → ਉਪ-ਵਿਸ਼ਾ → ਚੈਪਟਰ|Subject → sub-subject → chapter",
                "ਕਿਸ ਚੈਪਟਰ ਤੋਂ ਕਿੰਨੇ ਸਵਾਲ|Questions per chapter", f'<table class="gt">{rows}</table>',
                "ਹਰੇ = ਆਸਾਨ, ਪੀਲੇ = ਦਰਮਿਆਨੇ, ਲਾਲ = ਔਖੇ।|Green = easy, amber = medium, red = hard.")
    keyed = m.get("key", "none") != "none"
    if keyed:
        kg = "".join(f'<div class=""><span>Q{num(q)}</span><b>{mark(v[0])}</b></div>'
                     for q, v in qs.items())
        star = (f'<p class="lead" style="margin-top:12px">{bi(m.get("star", "★ = ਬੋਰਡ ਨੇ ਸਾਰਿਆਂ ਨੂੰ ਪੂਰੇ ਅੰਕ ਦਿੱਤੇ।|★ = board gave full marks to everyone."))}</p>'
                if any(v[0] == "*" for v in qs.values()) else "")
        if any(v[0] == "X" for v in qs.values()):
            star += (f'<p class="lead" style="margin-top:12px">{bi("✕ = ਸੋਧੀ ਕੀ ਵਿੱਚ ਇਹ ਸਵਾਲ ਰੱਦ (Dropped) ਕੀਤਾ ਗਿਆ।|✕ = the revised key drops this question.")}</p>')
        st = f" (Set {m['set']})" if m.get("set") else " (-)"
        body += sec("ਕੀ|Key", f"Answer key{st}", f'<div class="kg">{kg}</div>{star}')
    cards = ""
    for q, txt, opts in m["sample"]:
        if not a <= q <= b:
            continue
        ans, lv, code = qs[q]
        ol = "".join(f"<li><b>{l}.</b> {escape(o, quote=False)}</li>" for l, o in zip("ABCD", opts))
        show = ""
        if keyed and len(ans) == 1 and ans in "ABCD":
            show = (f'<details><summary>{bi("ਜਵਾਬ ਵੇਖੋ|Show answer")}</summary><p><b>{ans}</b> · '
                    f'{escape(opts["ABCD".index(ans)], quote=False)}</p></details>')
        cards += (f'<div class="sq"><div class="sqh"><span>Q{num(q)}</span><em>{bi(names(code)[2])}</em>'
                  f'<i class="d{lv}">{bi(*LV[lv])}</i></div><p class="sqt">{escape(txt, quote=False)}</p>'
                  f'<ol class="sqo">{ol}</ol>{show}</div>')
    if cards:
        body += sec("ਸੈਂਪਲ ਸਵਾਲ|Sample questions", "ਇਸ ਪੇਪਰ ਦੇ ਕੁਝ ਅਸਲੀ ਸਵਾਲ|A few real questions from this paper", cards,
                    "ਵੱਖ-ਵੱਖ ਚੈਪਟਰਾਂ ਵਿੱਚੋਂ ਚੋਣਵੇਂ ਸਵਾਲ, ਜਵਾਬ ਛੁਪੇ ਹਨ।|Selected from different chapters; answers are hidden until you click."
                    if keyed else "ਵੱਖ-ਵੱਖ ਚੈਪਟਰਾਂ ਵਿੱਚੋਂ ਚੋਣਵੇਂ ਸਵਾਲ।|Selected from different chapters.")
    dl = ""
    for kind, name, label in m["pdf"]:
        e = "ਪ੍ਰਸ਼ਨ ਪੱਤਰ PDF|Question paper PDF" if kind == "question" else "ਆਂਸਰ ਕੀ PDF|Answer key PDF"
        dl += (f'<a class="dl" href="{PDF}{m["slug"]}/{name}" rel="noopener"><span class="eyebrow">{bi(e)}</span>'
               f"<b>{escape(label)}</b></a>")
    body += sec("ਡਾਊਨਲੋਡ|Downloads", "ਪੇਪਰ ਤੇ ਆਂਸਰ ਕੀ ਦੇ PDF|Paper and answer-key PDFs", f'<div class="hub">{dl}</div>')
    neg = (f" {m['neg']}|", f" {m['neg_en']}") if m.get("neg") else ("|", "")
    items = [("ਇਸ ਭਾਗ ਵਿੱਚ ਕਿੰਨੇ ਸਵਾਲ ਸਨ?|How many questions were there?",
              f"{total} ਸਵਾਲ।{neg[0]}{total} questions.{neg[1]}")]
    if keyed:
        kp, ke = KEYS[m["key"]]
        sp, se = ((f"; ਪੇਪਰ ਸੈੱਟ {m['set']} ਦਾ ਹੈ, ਇਸ ਲਈ ਕੀ ਵੀ ਸੈੱਟ {m['set']} ਦੀ ਵਰਤੀ ਹੈ", f". The paper is Set {m['set']}, so the Set {m['set']} key is used")
                  if m.get("set") else ("", ""))
        items.append(("ਕੀ ਇਹ ਅਧਿਕਾਰਤ answer key ਹੈ?|Is this the official answer key?", f"{kp}{sp}।|{ke}{se}."))
    else:
        items.append(("ਕੀ ਇਸ ਪੇਪਰ ਦੀ ਅਧਿਕਾਰਤ answer key ਹੈ?|Is there an official answer key?",
                      "ਇਸ ਪੇਪਰ ਦੀ ਅਧਿਕਾਰਤ ਕੀ ਸਾਡੇ ਕੋਲ ਨਹੀਂ ਹੈ, ਇਸ ਲਈ ਅਸੀਂ ਕੋਈ ਜਵਾਬ ਨਹੀਂ ਦਿਖਾਇਆ।|"
                      "We do not have the official key for this paper, so no answers are shown."))
    body += faq(items) + method(m)
    ep, ee = m["exam"], m["exam_en"]
    yp, ye = m.get("label", m["dir"][:4]), m.get("label_en", m["dir"][:4])
    return shell(f"{ee} {ye} {en} Analysis", f"Chapter-wise and difficulty-wise analysis of {ee} {ye} {en}: {total} questions.",
                 f"{ep} {yp} · {pa} ਦਾ ਵਿਸ਼ਲੇਸ਼ਣ|{ee} {ye} · {en} analysis",
                 f"{m['date']}। ਹਰ ਸਵਾਲ ਪੜ੍ਹ ਕੇ ਵਿਸ਼ੇ, ਉਪ-ਵਿਸ਼ੇ ਤੇ ਚੈਪਟਰ ਮੁਤਾਬਕ ਗਿਣਿਆ ਗਿਆ ਹੈ।|{m['date_en']}. Every question read and counted by subject, sub-subject and chapter.",
                 [(total, "ਸਵਾਲ|Questions"), (emh[0], "ਆਸਾਨ|Easy"), (emh[1], "ਦਰਮਿਆਨੇ|Medium"), (emh[2], "ਔਖੇ|Hard")], body)


def index_page(m):
    hub = "".join(
        f'<a href="/pyq/{m["slug"]}/{m["dir"]}/paper-{i}"><span class="eyebrow">{bi(p[1], p[2])}</span><b>{bi(p[3], p[4])}</b></a>'
        for i, p in enumerate(m["part"], 1))
    y, yp = m.get("label_en", m["dir"][:4]), m.get("label", m["dir"][:4])
    return shell(f"{m['exam_en']} {y} Paper Analysis", f"Paper-wise analysis of {m['exam_en']} {y}.",
                 f"{m['exam']} {yp} · ਪੇਪਰ ਵਿਸ਼ਲੇਸ਼ਣ|{m['exam_en']} {y} · paper analysis", f"{m['lead']}|{m['lead_en']}",
                 [(len(m["part"]), "ਭਾਗ / ਪੇਪਰ|Parts / papers"), (len(m["q"]), "ਸਵਾਲ ਟੈਗ ਕੀਤੇ|Questions tagged")],
                 f'<section><div class="wrap"><div class="hub">{hub}</div></div></section>' + method(m))


def trend_page(ms):
    ep, ee = ms[0]["exam"], ms[0]["exam_en"]
    ys = [m["dir"][:4] for m in ms]
    n = [len(m["q"]) for m in ms]
    subj = [Counter(names(v[2])[0] for v in m["q"].values()) for m in ms]
    chap = [Counter((names(v[2])[0], names(v[2])[1], names(v[2])[2]) for v in m["q"].values()) for m in ms]
    emh = [[sum(1 for v in m["q"].values() if v[1] == k) for k in "EMH"] for m in ms]
    pct = lambda i, s: round(subj[i][s] * 100 / n[i])
    allsub = sorted(set().union(*subj), key=lambda s: -sum(c[s] for c in subj))
    moves = sorted(allsub, key=lambda s: subj[-1][s] / n[-1] - subj[-2][s] / n[-2])
    up, dn = moves[-1], moves[0]
    tot = sum(chap, Counter())
    every = sorted((c for c in tot if all(x[c] for x in chap)), key=lambda c: -tot[c])
    lst = lambda cs, i: ", ".join(c[2].split("|")[i] for c in cs)
    top = tot.most_common(4)
    once = sum(1 for c in tot if tot[c] == 1)
    items = [
        f"{ys[-2]} ਤੋਂ {ys[-1]} ਤੱਕ ਸਭ ਤੋਂ ਵੱਧ ਵਧਿਆ: {up.split('|')[0]} ({pct(-2, up)}% → {pct(-1, up)}%)। ਸਭ ਤੋਂ ਵੱਧ ਘਟਿਆ: {dn.split('|')[0]} ({pct(-2, dn)}% → {pct(-1, dn)}%)।|"
        f"From {ys[-2]} to {ys[-1]}, biggest rise: {up.split('|')[1]} ({pct(-2, up)}% → {pct(-1, up)}%). Biggest fall: {dn.split('|')[1]} ({pct(-2, dn)}% → {pct(-1, dn)}%).",
        f"ਇਹ ਚੈਪਟਰ ਹਰ ਵਾਰ ਆਏ: {lst(every[:8], 0)}। ਇਨ੍ਹਾਂ ਨੂੰ ਪਹਿਲਾਂ ਪੱਕਾ ਕਰੋ।|Chapters that appeared every time: {lst(every[:8], 1)}. Lock these in first.",
        "ਕੁੱਲ ਮਿਲਾ ਕੇ ਸਭ ਤੋਂ ਵੱਧ ਸਵਾਲ ਇਨ੍ਹਾਂ ਤੋਂ: " + ", ".join(f"{c[2].split('|')[0]} ({k})" for c, k in top) + "।|"
        "Most questions overall came from: " + ", ".join(f"{c[2].split('|')[1]} ({k})" for c, k in top) + ".",
        "ਔਖੇ ਸਵਾਲਾਂ ਦੀ ਗਿਣਤੀ (ਸਾਡੀ ਰੇਟਿੰਗ): " + " → ".join(str(e[2]) for e in emh) + "।|Hard questions by our rating: " + " → ".join(str(e[2]) for e in emh) + ".",
        f"ਸਿਰਫ਼ ਇੱਕ ਵਾਰ ਆਏ ਚੈਪਟਰ: {once} (ਇਹ ਘੱਟ ਤਰਜੀਹ ਵਾਲੇ ਹਨ)।|Chapters seen only once: {once} (lower priority)."]
    for m in ms:
        items += m["find"].get(0, [])
    body = sec("ਮੁੱਖ ਨਤੀਜੇ|Key findings", "ਰੁਝਾਨ ਇੱਕ ਨਜ਼ਰ ਵਿੱਚ|The trend at a glance", finds(items))
    head = "".join(f'<th>{y}<br><small style="text-transform:none;letter-spacing:0">{k} {bi("ਸਵਾਲ|Q")}</small></th>' for y, k in zip(ys, n))
    rows = "".join(f"<tr><td>{bi(s)}</td>" + "".join(
        f"<td>{subj[i][s]} · {pct(i, s)}%</td>" if subj[i][s] else '<td class="z">–</td>' for i in range(len(ms))) + "</tr>" for s in allsub)
    body += sec("ਵਿਸ਼ਾ-ਵਾਰ|By subject", "ਹਰ ਪੇਪਰ ਵਿੱਚ ਕਿਸ ਵਿਸ਼ੇ ਦੇ ਕਿੰਨੇ ਸਵਾਲ|Questions per subject in each paper",
                f'<div class="tw"><table><tr><th>{bi("ਵਿਸ਼ਾ|Subject")}</th>{head}</tr>{rows}</table></div>')
    lv = ""
    for y, e, k in zip(ys, emh, n):
        p = [round(x * 100 / k) for x in e]
        lv += (f'<div style="margin:14px 0"><b>{y}</b>{split(e)}<div class="legend">{bi("ਆਸਾਨ|Easy")} {p[0]}% · '
               f'{bi("ਦਰਮਿਆਨੇ|Medium")} {p[1]}% · {bi("ਔਖੇ|Hard")} {p[2]}%</div></div>')
    body += sec("ਮੁਸ਼ਕਲ ਪੱਧਰ|Difficulty", "ਪੇਪਰ ਦਾ ਪੱਧਰ ਕਿਵੇਂ ਬਦਲਿਆ|How the level changed", lv)
    hm = f'<tr><th>{bi("ਚੈਪਟਰ|Chapter")}</th>' + "".join(f"<th>{y}</th>" for y in ys) + f'<th>{bi("ਵਾਰ|Seen")}</th></tr>'
    groups = OrderedDict()
    for c in sorted(tot, key=lambda c: (-sum(v for k, v in tot.items() if k[:2] == c[:2]), c[:2], -tot[c])):
        groups.setdefault(c[:2], []).append(c)
    big = max(tot.values())
    for g, cs in groups.items():
        hm += f'<tr><td class="grp" colspan="{len(ms) + 2}">{bi(g[1])}</td></tr>'
        for c in cs:
            seen = sum(1 for x in chap if x[c])
            rgb = "249,115,22" if seen == len(ms) else "99,102,241"
            hm += f"<tr><td>{bi(c[2])}</td>" + "".join(
                f'<td class="c" style="background:rgba({rgb},{0.2 + 0.6 * x[c] / big:.2f})">{x[c]}</td>' if x[c]
                else '<td class="c z">–</td>' for x in chap) + f'<td class="c">{seen}/{len(ms)}</td></tr>'
    body += sec("ਹੀਟਮੈਪ|Heatmap", "ਚੈਪਟਰ-ਵਾਰ ਨਕਸ਼ਾ|Chapter heatmap", f'<div class="tw"><table>{hm}</table></div>',
                "ਸੰਤਰੀ: ਹਰ ਪੇਪਰ ਵਿੱਚ ਆਇਆ; ਨੀਲਾ: ਕੁਝ ਪੇਪਰਾਂ ਵਿੱਚ।|Orange: came in every paper; blue: in some papers.")
    body += faq([("ਕਿਹੜੇ ਚੈਪਟਰ ਪਹਿਲਾਂ ਕਰੀਏ?|Which chapters should I start with?",
                  f"ਜੋ ਹਰ ਪੇਪਰ ਵਿੱਚ ਆਏ: {lst(every[:5], 0)}।|The ones that came in every paper: {lst(every[:5], 1)}."),
                 ("ਕੀ ਇਹ ਅਗਲੇ ਪੇਪਰ ਦੀ ਭਵਿੱਖਬਾਣੀ ਹੈ?|Is this a prediction?",
                  "ਨਹੀਂ। ਇਹ ਸਿਰਫ਼ ਪਿਛਲੇ ਪੇਪਰਾਂ ਦਾ ਰੁਝਾਨ ਦਿਖਾਉਂਦਾ ਹੈ; ਸਿਲੇਬਸ ਹਮੇਸ਼ਾ ਪਹਿਲਾਂ ਆਉਂਦਾ ਹੈ।|No. It only shows past patterns; the official syllabus always comes first.")])
    body += method(ms[0], trend=True)
    yl = ", ".join(ys[:-1])
    return shell(f"{ee} Trend {ys[0]}-{ys[-1]}", f"{ee} papers compared.", f"{ep} · ਰੁਝਾਨ ਤੇ ਵਿਸ਼ਲੇਸ਼ਣ|{ee} · trend and analysis",
                 f"{yl} ਤੇ {ys[-1]} ਦੇ ਪੇਪਰਾਂ ਦੀ ਤੁਲਨਾ: ਕਿਹੜੇ ਵਿਸ਼ੇ ਵਧੇ-ਘਟੇ ਤੇ ਕਿਹੜੇ ਚੈਪਟਰ ਹਰ ਵਾਰ ਆਏ।|"
                 f"The {yl} and {ys[-1]} papers compared: which subjects grew or shrank and which chapters came every time.",
                 [(len(ms), "ਪੇਪਰ|Papers"), (sum(n), "ਸਵਾਲ ਪੜ੍ਹੇ|Questions read"), (f"{ys[0]}–{ys[-1]}", "ਸਾਲ|Years")], body)


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else "*"
    exams = OrderedDict()
    for f in sorted(SRC.glob(f"{only}/*/tags.txt")):
        exams.setdefault(f.parent.parent.name, []).append(load(f))
    for slug, ms in exams.items():
        for m in ms:
            d = SRC / slug / m["dir"]
            (d / "index.html").write_text(index_page(m), encoding="utf-8")
            for i in range(1, len(m["part"]) + 1):
                (d / f"paper-{i}.html").write_text(part_page(m, i), encoding="utf-8")
            print(f"  {slug}/{m['dir']}: {len(m['q'])} questions, {len(m['part'])} part(s)")
        # no trend where an older paper of the exam was analysed by hand: it would be left out of the counts
        every = all((d / "tags.txt").exists() for d in (SRC / slug).iterdir() if d.is_dir() and not d.name.startswith("trend"))
        if every and len(ms) > 1 and len({m["dir"][:4] for m in ms}) > 1:
            d = SRC / slug / f"trend-{ms[0]['dir'][:4]}-{ms[-1]['dir'][:4]}"
            d.mkdir(exist_ok=True)
            (d / "index.html").write_text(trend_page(ms), encoding="utf-8")
            print(f"  {slug}/{d.name}: trend")


if __name__ == "__main__":
    main()
