// @ts-check
/* ============================================================================
 * quiz.js | QUIZ ENGINE
 * ----------------------------------------------------------------------------
 * Modes (via query string):
 *   quiz.html?subject=gk&topic=polity   → one topic quiz
 *   quiz.html?mode=daily                → Daily Challenge (random, new daily)
 *   quiz.html?mode=mock&subject=all&count=50&minutes=60 → full-length mock
 *
 * Features: per-question timer, overall timer, auto-next, answer lock on
 * timeout, palette, progress bar, mark-for-review, skip, keyboard nav,
 * autosave/resume, bookmarking, submit.
 *
 * Contains ZERO questions - every item is loaded from /questions/**.json
 * ========================================================================== */
(async () => {
  "use strict";
  const { esc, toast, fmtTime, uid, bookmarks } = HOA;

  /* ------------------------------------------------------- 0. BOOT ------ */
  const params = new URLSearchParams(location.search);
  /* Programmatic SEO landing pages (quiz-<subject>-<topic>.html) carry their
     entity in a seed object instead of the query string. The seed is only
     honoured on a CLEAN landing URL - if the address already carries ?subject=
     or ?mode=, SEED stays null and every existing link behaves exactly as
     before. See scripts/build_landing_pages.py. */
  const seedRaw = window.__HOA_QUIZ_SEED || null;
  const SEED =
    seedRaw && !params.get("subject") && !params.get("mode") && !params.get("count")
      ? seedRaw
      : null;
  /* A landing page ships a STATIC JSON-LD graph that describes the clean
     canonical URL - it is only true while SEED is active. The moment the address
     carries ?subject= / ?mode= / ?count= this document is a RUNTIME page, so
     that static graph would either duplicate the runtime one (two Quiz nodes)
     or survive as schema on a noindex render - both contradict robots/canonical.
     Drop it here and the head behaves exactly like classic quiz.html afterwards.
     #ldDynamic is kept: the runtime writes its own graph into it below. */
  if (seedRaw && !SEED) {
    document.querySelectorAll('script[type="application/ld+json"]').forEach((el) => {
      if (el.id !== "ldDynamic") el.remove();
    });
  }
  if (SEED) {
    params.set("subject", SEED.subject);
    params.set("topic", SEED.topic);
    if (SEED.category) params.set("category", SEED.category);
  }
  const mode = params.get("mode") || "topic"; // topic | daily | mock
  // Only a mock test runs against the clock. Topic and daily practice are
  // untimed, and their Submit appears only once every question is answered.
  const timed = mode === "mock";
  /* Practice reveals each answer the moment it is chosen: the right option
     turns green, a wrong pick turns red, and the explanation is one tap away.
     A revealed answer is final (no changing it after seeing the key). */
  const instant = !timed;
  /** Has the current (or given) question already been answered and revealed? */
  const revealed = (i = S.i) =>
    instant && S.answers[i] !== null && S.answers[i] !== undefined;
  /** UI copy in the reader's language (Punjabi or English). */
  const say = (pa, en) => ((HOA.lang && HOA.lang.get()) === "pa" ? pa : en);
  /** Control labels that swap in place (their widths are locked to the widest). */
  const L = {
    mark: () => say("📌 ਰਿਵਿਊ ਲਈ ਨਿਸ਼ਾਨ", "📌 Mark for Review"),
    marked: () => say("✔ ਰਿਵਿਊ ਲਈ ਨਿਸ਼ਾਨ ਲੱਗਾ", "✔ Marked for Review"),
    bookmark: () => say("☆ ਬੁੱਕਮਾਰਕ", "☆ Bookmark"),
    bookmarked: () => say("★ ਬੁੱਕਮਾਰਕ ਹੋਇਆ", "★ Bookmarked"),
  };
  const idx = await HOA.loadIndex();
  const site = idx.site || {};

  /* ------------------------------------------------------- Dynamic SEO -
   * The canonical is set AFTER the quiz resolves (further down), built from
   * the topic's real category so it always matches the sitemap entry.
   * Daily / mock sessions are personal → kept out of the search index. */
  const siteBase = String(site.url || "").replace(/\/+$/, "");

  /* Writes (or with `null`, clears) the head's <script id="ldDynamic"> so
     structured data always mirrors the render — every noindex render clears
     it so schema can never contradict robots/canonical. */
  const setLd = (obj) => {
    const el = document.getElementById("ldDynamic");
    if (el) el.textContent = obj ? JSON.stringify(obj, null, 2) : "";
  };

  if (mode !== "topic") {
    HOA.seo({ robots: "noindex, nofollow" });
    document.querySelector('link[rel="canonical"]')?.remove();
    setLd(null); // daily / mock sessions are personal → no structured data
  }
  const SUBJECTS = idx.subjects || [];

  const els = {
    title: document.getElementById("quizTitle"),
    sub: document.getElementById("quizSub"),
    qCount: document.getElementById("qCount"),
    qNum: document.getElementById("qNum"),
    qDifficulty: document.getElementById("qDifficulty"),
    qTopicTag: document.getElementById("qTopic"),
    qText: document.getElementById("qText"),
    qData: document.getElementById("qData"),
    qBody: document.getElementById("qBody"),
    options: document.getElementById("options"),
    feedback: document.getElementById("qFeedback"),
    alt: document.getElementById("qAlt"),
    palette: document.getElementById("palette"),
    fill: document.getElementById("progressFill"),
    progressText: document.getElementById("progressText"),
    qTimer: document.getElementById("qTimer"),
    oTimer: document.getElementById("oTimer"),
    prev: /** @type {HTMLButtonElement} */ (document.getElementById("btnPrev")),
    next: /** @type {HTMLButtonElement} */ (document.getElementById("btnNext")),
    skip: /** @type {HTMLButtonElement} */ (document.getElementById("btnSkip")),
    mark: /** @type {HTMLButtonElement} */ (document.getElementById("btnMark")),
    bookmark: document.getElementById("btnBookmark"),
    submit: document.getElementById("btnSubmit"),
    remaining: document.getElementById("btnRemaining"),
    timers: document.getElementById("quizTimers"),
    quizLang: document.getElementById("quizLang"),
    main: document.getElementById("quizMain"),
    empty: document.getElementById("quizEmpty"),
    resumeBar: document.getElementById("resumeBar"),
  };

  let QUIZ = null; // { title, subject, topic, questions[], key, defaults }

  /* ======================================= 0b. SCROLL-STABILITY HELPERS ===
   * Hard rule: the page never moves on its own. Answer taps, next/prev/skip,
   * palette jumps, mark, bookmark and auto-save all keep the exact scroll
   * position the user left the page at (desktop and mobile).
   *
   * keepScroll() is the safety net: run a DOM mutation, then in the NEXT
   * animation frame restore the position — instantly — but only if something
   * (typically browser focus handling) nudged the page. */
  const SCROLL_KEY = "hoa:quiz:scrollY";

  function instantScrollTo(y) {
    // The global `scroll-behavior: smooth` would animate a programmatic
    // restore (that itself is a visible jump) → force an atomic scroll.
    const html = document.documentElement;
    const prev = html.style.scrollBehavior;
    html.style.scrollBehavior = "auto";
    window.scrollTo(0, y);
    html.style.scrollBehavior = prev;
  }

  function keepScroll(mutate) {
    const y = window.scrollY;
    mutate();
    requestAnimationFrame(() => {
      if (window.scrollY !== y) instantScrollTo(y);
    });
  }

  /* ============================================ 1. RESOLVE QUIZ CONTENT = */

  /* WHICH FILE to open for a topic. Language is UI state, never part of the
     topic id or the URL, so the same quiz always resolves to the same topic and
     only the FILE follows the reader: preferred language -> English -> whatever
     the set actually ships -> its primary file. A missing translation therefore
     falls back instead of erroring, and a new language (topic.hi.json) is
     picked up with no code change. Used by topic, daily and mock modes alike. */
  const pickVariantFile = (t) => {
    const v = (t && t.variants) || {};
    const want = (HOA.lang && HOA.lang.get()) || "pa";
    if (v[want]) return v[want];
    if (v.en) return v.en;
    const first = Object.values(v)[0];
    return first || (t && t.file) || "";
  };

  /* Where a question in a MIXED paper (mock) came from: its topic's language
     files and its 1-based number in them. The number is the same in every
     translation, so the mock can swap each question to the other language
     in place, exactly like a single-topic quiz does. */
  const srcOf = (t, n) => ({ _v: (t && t.variants) || null, _f: (t && t.file) || "", _n: n });

  async function resolveQuiz() {
    /* ----------------------------- DAILY: seeded random from ALL quizzes - */
    if (mode === "daily") {
      const today = new Date().toISOString().slice(0, 10);
      const pool = [];
      SUBJECTS.forEach((s) =>
        s.topics
          .filter((t) => t.available)
          .forEach((t) => pool.push({ s, t }))
      );
      if (!pool.length) return null;

      // Deterministic per day: same challenge for everyone all day.
      let seed = 0;
      for (const ch of today) seed = (seed * 31 + ch.charCodeAt(0)) >>> 0;
      const rand = mulberry32(seed);

      const picked = shuffleWith(pool, rand).slice(0, Math.min(pool.length, 6));
      const questions = [];
      for (const { s, t } of picked) {
        try {
          // The reader's language applies to the Daily Challenge too — same
          // fallback chain as a topic quiz (English when no translation exists).
          const data = await HOA.loadQuestions(pickVariantFile(t));
          shuffleWith(data.questions, rand).slice(0, 5).forEach((q) =>
            questions.push({ ...q, subject: q.subject || s.id, topic: q.topic || t.name })
          );
        } catch { /* file may have been deleted mid-session */ }
        if (questions.length >= (Number(site.dailyQuizSize) || 20)) break;
      }
      return {
        title: "Daily Challenge",
        subject: null, subjectName: "Mixed", topicName: today,
        key: `daily:${today}`,
        questions: shuffleWith(questions, rand).slice(0, Number(site.dailyQuizSize) || 20),
        defaultSeconds: Number(site.questionSeconds) || 30,
        overall: (Number(site.dailyQuizSize) || 20) * (Number(site.questionSeconds) || 30),
      };
    }

    /* ----------------------------------------- MOCK: pull across subjects */
    /* A mock is a MIX, the way a real paper is: every subject gets its share
       of the questions (the Punjab Police SI pattern unless the URL asks for
       an equal split), and inside a subject the questions are spread over as
       many chapters as possible instead of draining one chapter first. The
       paper is then laid out in sections, subject by subject, like the exam. */
    if (mode === "mock" && params.get("exam")) return resolveExamMock(params.get("exam") || "");
    if (mode === "mock") {
      const wantSubject = params.get("subject") || "all";
      const count = Math.max(5, Number(params.get("count")) || 100);
      const minutes = Math.max(1, Number(params.get("minutes")) || 120);
      const pattern = params.get("pattern") === "equal" ? "equal" : "exam";
      // Punjab Police SI: Paper 1 = GA 50 (GK + current affairs), Quant 30,
      // Punjabi 20; Paper 2 = Reasoning 50, Computer 30, English 20.
      const EXAM_WEIGHTS = {
        gk: 35, "current-affairs": 15, quant: 30, punjabi: 20,
        reasoning: 50, computer: 30, english: 20,
      };
      const src = (wantSubject === "all"
        ? SUBJECTS
        : SUBJECTS.filter((s) => s.id === wantSubject)
      ).map((s) => ({ s, topics: s.topics.filter((t) => t.available && t.count) }))
        .filter((x) => x.topics.length);
      if (!src.length) return null;

      const rand = mulberry32(Date.now() >>> 0); // fresh every attempt
      const cap = (x) => x.topics.reduce((n, t) => n + t.count, 0);
      const weight = (x) =>
        pattern === "exam" && wantSubject === "all" ? (EXAM_WEIGHTS[x.s.id] || 10) : 1;

      // Largest-remainder split of `count` by weight, never above what a
      // subject actually has; anything a small subject can't fill is passed on.
      const quota = new Map(src.map((x) => [x, 0]));
      let left = Math.min(count, src.reduce((n, x) => n + cap(x), 0));
      while (left > 0) {
        const open = src.filter((x) => quota.get(x) < cap(x));
        if (!open.length) break;
        const W = open.reduce((n, x) => n + weight(x), 0);
        const shares = open.map((x) => {
          const exact = (left * weight(x)) / W;
          return { x, n: Math.min(Math.floor(exact), cap(x) - quota.get(x)), r: exact % 1 };
        });
        let given = 0;
        shares.forEach(({ x, n }) => { quota.set(x, quota.get(x) + n); given += n; });
        if (!given) {
          shares.sort((a, b) => b.r - a.r);
          for (const { x } of shares) {
            if (given >= left) break;
            if (quota.get(x) < cap(x)) { quota.set(x, quota.get(x) + 1); given++; }
          }
        }
        left -= given;
      }

      // Inside a subject: as many different chapters as the quota allows,
      // chapters with the most unseen questions first.
      const seenRanks = HOA.seen.ranks();
      const freshIn = (sid, t) => {
        let n = 0;
        for (let k = 1; k <= t.count; k++) if (!seenRanks.has(HOA.seen.key(sid, t.id, k))) n++;
        return n / (t.count || 1);
      };
      const sections = await Promise.all(src.map(async (x) => {
        const want = quota.get(x);
        if (!want) return [];
        const topics = shuffleWith([...x.topics], rand)
          .sort((a, b) => freshIn(x.s.id, b) - freshIn(x.s.id, a));
        const used = topics.slice(0, Math.min(topics.length, want));
        const loaded = await Promise.all(used.map(async (t) => {
          try {
            // Mock pools honour the reader's language the same way a topic quiz
            // does; a set with no translation stays in English rather than failing.
            const data = await HOA.loadQuestions(pickVariantFile(t));
            // Never-served questions first, then the ones seen longest ago.
            const rk = (q) => {
              const r = seenRanks.get(HOA.seen.key(x.s.id, t.id, q.id));
              return r === undefined ? -1 : r;
            };
            return shuffleWith([...data.questions], rand)
              .sort((a, b) => rk(a) - rk(b))
              .map((q) => ({ ...q, subject: q.subject || x.s.id, topic: q.topic || t.name,
                _seen: HOA.seen.key(x.s.id, t.id, q.id), ...srcOf(t, q.id) }));
          } catch { return []; /* ignore missing file */ }
        }));
        const out = [];
        for (let round = 0; out.length < want; round++) {
          let added = false;
          for (const list of loaded) {
            if (out.length >= want) break;
            if (round < list.length) { out.push(list[round]); added = true; }
          }
          if (!added) break;
        }
        return shuffleWith(out, rand);
      }));
      const questions = sections.flat();
      HOA.seen.add(questions.map((q) => q._seen).filter(Boolean));

      const name = wantSubject === "all"
        ? "Full Length Mock Test"
        : `${(src[0] || {}).s.name || ""} Mock Test`;
      return {
        title: name, subject: wantSubject,
        subjectName: name, topicName: `${questions.length} Q · ${minutes} min`,
        key: `mock:${wantSubject}:${count}:${uid()}`,
        questions, defaultSeconds: Number(site.questionSeconds) || 30,
        overall: minutes * 60,
        // Like the real paper: one clock for the whole test, no per-question
        // cut-off that pushes you on to the next question.
        noQuestionTimer: true,
      };
    }

    /* ------------------------------------------------- TOPIC: single file - */
    const subjectId = params.get("subject") || "";
    const topicId = params.get("topic") || "";
    const subject = SUBJECTS.find((s) => s.id === subjectId);
    /* ONE topic per quiz, whatever the URL says. Topic ids carry no language
       (pairing stripped it at build time), but links and bookmarks saved before
       that may still end in a marker — `…-20-mcqs-punjabi`. Strip it and
       resolve the real topic instead of dropping the attempt on the floor. */
    const stripLangMarker = (id) =>
      String(id).replace(
        /[-_.](english|eng|punjabi-set|punjabi|panjabi|gurmukhi|en|pa|hi|ta|mr|gu)$/i, ""
      );
    let topic = subject?.topics.find((t) => t.id === topicId);
    if (!topic && topicId && stripLangMarker(topicId) !== topicId) {
      topic = subject?.topics.find((t) => t.id === stripLangMarker(topicId));
    }

    if (!subject || !topic) return null;

    /* PUNJABI FIRST. A set can exist in more than one language, so open the one
       that matches the reader's preference rather than always defaulting to the
       primary (English) file. The URL, the topic id and the session key below
       are all built from ids — switching language changes none of them. */
    const variants = topic.variants || {};
    const wantLang = (HOA.lang && HOA.lang.get()) || "pa";
    const startFile = pickVariantFile(topic);
    const startLang = startFile
      ? Object.keys(variants).find((k) => variants[k] === startFile) || ""
      : "";

    let questions = [];
    let meta = {};
    if (topic.available && startFile) {
      try {
        const data = await HOA.loadQuestions(startFile);
        questions = data.questions;
        meta = data.meta;
      } catch (e) {
        console.warn("[HOA] topic load failed", e.message);
        // The preferred translation failed to load — fall back to the primary
        // file rather than showing the reader an empty quiz.
        if (startFile !== topic.file) {
          try {
            const data2 = await HOA.loadQuestions(topic.file);
            questions = data2.questions;
            meta = data2.meta;
          } catch { /* the primary file is broken too; showEmpty() reports it */ }
        }
      }
    }
    // Per-question time: the file's own value wins, then the subject's
    // (site.json "subjectQuestionSeconds" - 60 s for reasoning and quant,
    // where every question needs working), then the site-wide default.
    const perQ = Number(meta.questionSeconds)
      || Number((site.subjectQuestionSeconds || {})[subject.id])
      || Number(site.questionSeconds) || 30;
    // Categorized topics carry their category id on the record (set by the
    // build). The category is read from the MANIFEST, never from the URL, so
    // session keys and canonicals stay stable with or without &category=.
    const cat = topic.category
      ? (subject.categories || []).find((c) => c.id === topic.category) || null
      : null;
    const qs =
      `subject=${encodeURIComponent(subject.id)}&topic=${encodeURIComponent(topic.id)}` +
      (cat ? `&category=${encodeURIComponent(cat.id)}` : "");
    // A page pinned to Punjabi names the set in Punjabi too: the file's own
    // chapter title + ਭਾਗ N when it carries one (the build names the Punjabi
    // pages the same way), else the index title with "Part" said in Punjabi.
    const ch = /** @type {any} */ (meta).chapter;
    const shownName = HOA.lang.page() !== "pa" ? topic.name
      : ch && ch.title && /** @type {any} */ (meta).part
        ? `${ch.title} - ਭਾਗ ${/** @type {any} */ (meta).part}`
        : String((topic.titles || {}).pa || topic.name).replace(/\bPart\s*(\d+)\s*$/, "ਭਾਗ $1");
    return {
      title: shownName,
      subject: subject.id,
      // The Punjabi edition's seed carries the subject's Gurmukhi name.
      subjectName: (SEED && SEED.subjectName) || subject.name,
      subjectIcon: subject.icon,
      topicName: shownName, topicId: topic.id,
      categoryFolder: cat ? cat.folder || cat.id : "",
      file: startFile,
      // Every language this set really ships in, plus the one now loaded. The
      // header renders its switch from THIS and nothing else, so a badge can
      // never promise a translation that is not on disk.
      variants,
      lang: startLang,
      // Flat subjects keep the original autosave key (existing sessions
      // resume unchanged); categorized topics get their own namespace.
      key: `topic:${subject.id}${cat ? ":" + cat.id : ""}:${topic.id}`,
      // A seeded landing page canonicalises to ITSELF. For the classic
      // ?subject=..&topic=.. URL the build's landing path wins when it exists
      // (topic.landing in data/index.json), so both views consolidate onto the
      // static page; without one the URL keeps its own canonical, as before.
      // ?lang=pa on the classic URL canonicalises onto the /pa/ edition, which
      // the build publishes for every set that ships a Punjabi file.
      canonical:
        (SEED && SEED.canonical) ||
        (topic.landing
          ? `${siteBase}${startLang === "pa" && variants.pa ? "/pa" : ""}${topic.landing}`
          : `${siteBase}/quiz?${qs}${startLang === "pa" ? "&lang=pa" : ""}`),
      questions,
      defaultSeconds: perQ,
      // Configurable overall timer: file "timeLimit" (sec) wins, else Q × per-Q.
      overall: Number(meta.timeLimit) || questions.length * perQ,
      href: `quiz.html?${qs}`,
      // Both editions' clean URLs (site-relative), when the build made them.
      editions: topic.landing
        ? { en: topic.landing.replace(/^\//, ""),
            pa: variants.pa ? `pa${topic.landing}` : "" }
        : null,
    };
  }

  /* ================================== 1b. EXAM-PATTERN MOCK (no repeats) = */
  /* quiz.html?mode=mock&exam=<id>&paper=<id>&t=<stamp>
     The paper copies the real exam from data/mock-patterns.json: the same
     sections in the same order with the same number of questions, the same
     time, marking and negative marking. Inside each section:
       1. questions this student has never been served come first
          (HOA.seen, shared by every mock), then the ones seen longest ago;
       2. the easy / medium / hard split follows the exam's mix, untagged
          questions filling any shortfall;
       3. picks are spread over as many chapters as possible;
       4. no question appears twice - by id, and by wording, so a question
          duplicated in two sets is still caught.
     The served paper is saved under "mockPaper" so a reload or a resume
     shows the SAME questions instead of drawing (and burning) a new set. */

  /** Difficulty tag → easy | medium | hard | "" (untagged). */
  const diffOf = (d) => {
    const s = String(d || "").toLowerCase();
    if (/easy|simple/.test(s)) return "easy";
    if (/hard|difficult|tough/.test(s)) return "hard";
    if (/medium|moderate|average/.test(s)) return "medium";
    return "";
  };

  /** Largest-remainder split of n by a {easy, medium, hard} percentage mix. */
  function splitMix(n, mix) {
    const keys = ["easy", "medium", "hard"];
    const W = keys.reduce((a, k) => a + (Number(mix[k]) || 0), 0) || 1;
    const exact = keys.map((k) => (n * (Number(mix[k]) || 0)) / W);
    const out = keys.map((k, i) => ({ k, n: Math.floor(exact[i]), r: exact[i] % 1 }));
    let left = n - out.reduce((a, x) => a + x.n, 0);
    [...out].sort((a, b) => b.r - a.r).forEach((x) => { if (left > 0) { x.n++; left--; } });
    return Object.fromEntries(out.map((x) => [x.k, x.n]));
  }

  async function resolveExamMock(examId) {
    /** @type {any} */
    let cfg;
    try {
      const res = await fetch("data/mock-patterns.json", { cache: "no-cache" });
      cfg = await res.json();
    } catch { return null; }
    const exam = (cfg.exams || []).find((e) => e.id === examId);
    if (!exam || !(exam.papers || []).length) return null;
    const paper = exam.papers.find((p) => p.id === params.get("paper")) || exam.papers[0];
    const stamp = params.get("t") || String(Date.now());
    const key = `mock:${exam.id}:${paper.id}:${stamp}`;
    const mix = { ...(cfg.difficulty || {}), ...(exam.difficulty || {}) };
    const expand = (list) =>
      (list || []).flatMap((x) => (String(x).startsWith("@") ? cfg[String(x).slice(1)] || [] : [x]));
    const findTopic = (sid, tid) => {
      const s = SUBJECTS.find((x) => x.id === sid);
      const t = s && s.topics.find((x) => x.id === tid);
      return s && t ? { s, t } : null;
    };
    const loaded = new Map();
    const load = (t) => {
      const f = pickVariantFile(t);
      if (!loaded.has(f)) loaded.set(f, HOA.loadQuestions(f).then((d) => d.questions).catch(() => []));
      return loaded.get(f);
    };
    const secMeta = (si) => {
      const sec = paper.sections[si] || {};
      return {
        section: sec.name || "",
        mk: Number(sec.marks ?? paper.marks ?? 1),
        neg: Number(sec.negative ?? paper.negative ?? 0),
        qual: !!sec.qualifying,
      };
    };
    const shape = (q, s, t, si, n) =>
      ({ ...q, subject: q.subject || s.id, topic: q.topic || t.name, ...secMeta(si), ...srcOf(t, n) });

    /* ---- Resume: the same paper, rebuilt from its saved question list. */
    const saved = HOA.db.get("mockPaper");
    if (saved && saved.key === key && Array.isArray(saved.items)) {
      const questions = [];
      for (const it of saved.items) {
        const hit = findTopic(it.s, it.t);
        if (!hit) continue;
        const list = await load(hit.t);
        const q = list[it.n - 1];
        if (q) questions.push(shape(q, hit.s, hit.t, it.si, it.n));
      }
      if (questions.length) return examQuiz(questions);
    }

    /* ---- Build a fresh paper. */
    const ranks = HOA.seen.ranks();
    const rand = mulberry32((Date.now() ^ Math.floor(Math.random() * 1e9)) >>> 0);
    const usedKeys = new Set();
    const usedText = new Set();
    const norm = (q) => String(q.q).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
    const items = [];      // saved paper: { s, t, n, si }
    const questions = [];

    /* Round-robin over chapters so one chapter never fills a section. */
    const takeSpread = (list, n) => {
      const groups = new Map();
      list.forEach((c) => {
        const g = groups.get(c.tk) || [];
        g.push(c);
        groups.set(c.tk, g);
      });
      const lists = shuffleWith([...groups.values()], rand);
      const out = [];
      for (let r = 0; out.length < n; r++) {
        let any = false;
        for (const g of lists) {
          if (out.length >= n) break;
          if (r < g.length) { out.push(g[r]); any = true; }
        }
        if (!any) break;
      }
      return out;
    };

    for (let si = 0; si < paper.sections.length; si++) {
      const sec = paper.sections[si];
      const want = Math.max(0, Number(sec.questions) || 0);
      if (!want) continue;
      const inc = new Set(expand(sec.from));
      const exc = new Set(expand(sec.exclude));
      const topics = [];
      for (const s of SUBJECTS) {
        for (const t of s.topics) {
          if (!t.available || !t.count) continue;
          const ids = [s.id, `${s.id}/${t.category || ""}`];
          if (!ids.some((x) => inc.has(x)) || ids.some((x) => exc.has(x))) continue;
          let fresh = 0;
          for (let n = 1; n <= t.count; n++) if (!ranks.has(HOA.seen.key(s.id, t.id, n))) fresh++;
          topics.push({ s, t, fresh });
        }
      }
      if (!topics.length) continue;

      // Chapters with the most unseen questions first; load enough of them
      // for a real choice (2x the section) without fetching every file.
      const ordered = shuffleWith(topics, rand)
        .sort((a, b) => b.fresh / b.t.count - a.fresh / a.t.count);
      const use = [];
      let freshSum = 0;
      for (const x of ordered) {
        use.push(x);
        freshSum += x.fresh;
        if (use.length >= Math.min(ordered.length, Math.ceil(want / 2)) && freshSum >= want * 2) break;
      }

      const cands = [];
      const lists = await Promise.all(use.map((x) => load(x.t)));
      use.forEach((x, k) => {
        lists[k].forEach((q, idx) => {
          const n = idx + 1;
          const h = HOA.seen.key(x.s.id, x.t.id, n);
          if (q.correct === null || !q.options.length) return;
          cands.push({
            q, x, n, h, tk: x.s.id + "/" + x.t.id,
            rank: ranks.has(h) ? Number(ranks.get(h)) : -1,
            d: diffOf(q.difficulty), txt: norm(q),
          });
        });
      });
      const fresh = shuffleWith(cands.filter((c) => c.rank < 0), rand);
      const old = cands.filter((c) => c.rank >= 0).sort((a, b) => a.rank - b.rank);

      const chosen = [];
      const need = splitMix(want, mix);
      const accept = (arr, bucket) => {
        for (const c of arr) {
          if (chosen.length >= want) break;
          if (bucket && need[bucket] <= 0) break;
          if (usedKeys.has(c.h) || (c.txt && usedText.has(c.txt))) continue;
          chosen.push(c);
          usedKeys.add(c.h);
          if (c.txt) usedText.add(c.txt);
          if (bucket) need[bucket]--;
        }
      };
      for (const pool of [fresh, old]) {
        const open = () => pool.filter((c) => !usedKeys.has(c.h));
        for (const b of ["easy", "medium", "hard"]) {
          if (need[b] > 0) accept(takeSpread(open().filter((c) => c.d === b), need[b] * 2), b);
        }
        if (chosen.length < want) accept(takeSpread(open().filter((c) => !c.d), (want - chosen.length) * 2));
        if (chosen.length < want) accept(takeSpread(open(), (want - chosen.length) * 2));
      }

      shuffleWith(chosen, rand).forEach((c) => {
        questions.push(shape(c.q, c.x.s, c.x.t, si, c.n));
        items.push({ s: c.x.s.id, t: c.x.t.id, n: c.n, si });
      });
    }
    if (!questions.length) return null;

    HOA.seen.add(items.map((it) => HOA.seen.key(it.s, it.t, it.n)));
    HOA.db.set("mockPaper", { key, items });
    return examQuiz(questions);

    function examQuiz(qs) {
      const title = `${exam.name} · ${paper.name}`;
      const neg = Number(paper.negative) || 0;
      return {
        title: `${title} Mock Test`,
        subject: "all",
        subjectName: title,
        topicName: `${qs.length} Q · ${paper.minutes} min` +
          (neg ? ` · −${neg} per wrong` : ""),
        key,
        exam: exam.id,
        marking: true,
        href: `mock.html?exam=${encodeURIComponent(exam.id)}&paper=${encodeURIComponent(paper.id)}`,
        questions: qs,
        defaultSeconds: Number(site.questionSeconds) || 30,
        overall: (Number(paper.minutes) || 120) * 60,
        noQuestionTimer: true,
      };
    }
  }

  /* --------------------------------------------- tiny seeded RNG helpers - */
  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function shuffleWith(arr, rand) {
    const a = [...arr];
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(rand() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  }

  /* ================================================ 2. SESSION STATE ==== */
  const S = {
    i: 0,                       // current question index
    answers: [],                // chosen option index | null
    marks: [],                  // mark for review flags
    visited: [],                // palette "seen" flags
    qLeft: 0,                   // per-question countdown (seconds)
    overallLeft: 0,             // overall countdown (seconds)
    startedAt: 0,
    locked: false,
    tick: null,
  };

  const save = () =>
    HOA.db.set("session:" + QUIZ.key, {
      i: S.i, answers: S.answers, marks: S.marks, visited: S.visited,
      qLeft: S.qLeft, overallLeft: S.overallLeft,
      startedAt: S.startedAt, locked: S.locked,
    });

  const attempted = () => S.answers.filter((a) => a !== null).length;
  const allAnswered = () => attempted() === QUIZ.questions.length;
  /** First unanswered question after the current one (wrapping), or -1. */
  const nextUnanswered = () => {
    const n = QUIZ.questions.length;
    for (let k = 1; k <= n; k++) {
      const i = (S.i + k) % n;
      if (S.answers[i] === null || S.answers[i] === undefined) return i;
    }
    return -1;
  };

  /* ==================================================== 3. RENDERING ====
   * PARTIAL UPDATES ONLY — the page is never rebuilt:
   *   renderQuestion() swaps ONLY #qBody (new question) and fades it in,
   *   paintOptions()   toggles classes on the existing option buttons,
   *   paintPalette()   toggles classes on the existing palette cells,
   *   paintMarkBtn()   swaps the label of the persistent mark button.
   * Nav buttons / timers / progress / palette are built ONCE and never
   * recreated → no focus loss, no scroll movement, no flicker, CLS = 0. */
  function renderQuestion() {
    const q = QUIZ.questions[S.i];
    if (!q) return;
    keepScroll(() => {
      S.visited[S.i] = true;

      // Releasing focus before replacing an option button stops mobile
      // browsers from re-anchoring (scrolling) the page.
      const act = /** @type {HTMLElement | null} */ (document.activeElement);
      if (act && els.options.contains(act) && act.blur) act.blur();

      els.qCount.textContent = say(`ਸਵਾਲ ${S.i + 1} / ${QUIZ.questions.length}`,
        `Question ${S.i + 1} of ${QUIZ.questions.length}`);
      els.qText.innerHTML = HOA.questionHtml(q.q);
      // DI table / chart above the question (hidden when the question has none).
      if (window.HOA_DI) window.HOA_DI.render(els.qData, q.data);
      else if (els.qData) els.qData.hidden = true;

      // Header badges: number, difficulty & topic tag (only if JSON provides them)
      if (els.qNum) els.qNum.textContent = `#${S.i + 1}`;
      if (els.qDifficulty) {
        els.qDifficulty.textContent = q.difficulty || "";
        els.qDifficulty.classList.toggle("hidden", !q.difficulty);
      }
      if (els.qTopicTag) {
        const tag = q.topic || QUIZ.title || "";
        els.qTopicTag.textContent = tag;
        els.qTopicTag.classList.toggle("hidden", !tag);
      }

      els.options.innerHTML = q.options
        .map((opt, i) => {
          const sel = S.answers[S.i] === i;
          return `<button class="option${sel ? " selected" : ""}" data-opt="${i}"
            ${S.locked || revealed() ? "disabled" : ""} aria-pressed="${sel}">
            <span class="opt-key">${String.fromCharCode(65 + i)}</span>
            <span>${esc(opt)}</span>
          </button>`;
        })
        .join("");
      paintOptions();
      paintFeedback(false);
      paintAlt(false);

      // Controls state — persistent nodes, updated in place (never replaced)
      els.prev.disabled = S.i === 0 || S.locked;
      els.next.disabled = S.i === QUIZ.questions.length - 1 || S.locked;
      els.skip.disabled = S.locked;
      els.mark.disabled = S.locked;
      paintMarkBtn();
      els.bookmark.innerHTML = bookmarks.has(bmKey()) ? L.bookmarked() : L.bookmark();

      // Per-question timer resets on navigation
      S.qLeft = QUIZ.defaultSeconds;
      updateTimers();

      paintPalette();
      updateProgress();
      save();

      // Smooth 170ms fade-in for the NEW question (GPU transform only → CLS 0)
      els.qBody.classList.remove("q-enter");
      void els.qBody.offsetWidth; // restart the CSS animation
      els.qBody.classList.add("q-enter");
    });
  }

  /* Bookmarks are addressed by TOPIC + QUESTION, never by language:
     `${topicKey}:${questionIndex}`. The question index is identical across
     translations — the build publishes a warning and refuses to line up a pair
     whose ids, counts or answers disagree — so a bookmark made while the screen
     was in Punjabi is still the same bookmark in English, and nothing here
     depends on which file happened to be open. Bookmarks saved before this rule
     also carried a snippet of the question text after the index;
     HOA.bookmarks still recognises those (see sameKey in core.js). */
  const bmKey = () => `${QUIZ.key}:${S.i}`;

  /** Mark-button label — in place, so the control row never re-flows. */
  function paintMarkBtn() {
    els.mark.className = `btn ${S.marks[S.i] ? "btn-soft" : ""}`;
    els.mark.innerHTML = S.marks[S.i] ? L.marked() : L.mark();
  }

  /* Why `file` cannot take over from what is on screen, as one sentence — or ""
     when the two line up. A translation must keep the SAME question count, the
     same option count and the same correct option in the same position, because
     S.answers stores INDICES: anything less would re-point every saved answer at
     a different choice and quietly change the score. */
  function translationMismatch(file, next) {
    const cur = (QUIZ && QUIZ.questions) || [];
    if (next.length !== cur.length) {
      return `${file} has ${next.length} questions, ${QUIZ.file || ""} has ${cur.length}`;
    }
    const i = next.findIndex((q, k) => {
      const c = cur[k];
      return !q || !c || q.correct !== c.correct || q.options.length !== c.options.length;
    });
    if (i < 0) return "";
    return `${file} Q${i + 1} marks a different option correct than ${QUIZ.file || ""}`;
  }

  /* =============================== IN-QUIZ LANGUAGE SWITCH (brief item 8) ==
     Replaces ONLY the question text and its options. S.i (question number),
     S.answers, S.marks, S.visited, the palette and both countdowns live in the
     session rather than in the file, so a swap leaves every one of them — and
     therefore the running score — exactly where it was.
     The switch itself is rendered only when data/index.json reports more than
     one variant for this topic: availability is read, never assumed. */
  async function swapQuizLang() {
    if (QUIZ && mode === "mock") return swapMixedLang();
    if (!QUIZ || !QUIZ.variants) return;
    const lang = (HOA.lang && HOA.lang.get()) || "pa";
    const file = pickVariantFile(QUIZ);
    if (!file || file === QUIZ.file || !QUIZ.questions.length) return;

    try {
      const data = await HOA.loadQuestions(file);
      const next = (data && data.questions) || [];
      const keepLeft = S.qLeft;     // renderQuestion() resets the per-question clock
      const mismatch = translationMismatch(file, next);
      if (mismatch) {
        console.warn(`[HOA] Translation mismatch: ${mismatch}. Keeping the current language.`);
        toast(say("ਇਹ ਅਨੁਵਾਦ ਇਸ ਸੈੱਟ ਨਾਲ ਮੇਲ ਨਹੀਂ ਖਾਂਦਾ — ਭਾਸ਼ਾ ਨਹੀਂ ਬਦਲੀ।",
          "That translation does not line up with this set — keeping the current language."));
        return;
      }
      QUIZ.questions = next;
      QUIZ.file = file;
      QUIZ.lang = lang;
      renderQuestion();             // re-reads QUIZ.questions[S.i]; S is untouched
      S.qLeft = keepLeft;
      updateTimers();
      save();
      toast(lang === "pa" ? "ਸਵਾਲ ਹੁਣ ਪੰਜਾਬੀ ਵਿੱਚ" : "Questions are now in English");
    } catch (e) {
      console.warn("[HOA] language swap failed", e.message);
      toast(say("ਅਨੁਵਾਦ ਲੋਡ ਨਹੀਂ ਹੋ ਸਕਿਆ।", "Could not load that translation."));
    }
  }

  /* A mock mixes many topics, so every question is swapped from its OWN
     topic's file (srcOf). A question whose topic has no file in the new
     language, or whose translation disagrees on the options or the answer,
     stays as it is - S.answers stores indices and must keep pointing at the
     same choice. Section, marking and topic metadata are kept as they were. */
  async function swapMixedLang() {
    const lang = (HOA.lang && HOA.lang.get()) || "pa";
    const qs = QUIZ.questions;
    const cache = new Map();
    const load = (f) => {
      if (!cache.has(f)) cache.set(f, HOA.loadQuestions(f).then((d) => d.questions).catch(() => null));
      return cache.get(f);
    };
    let changed = 0;
    const next = await Promise.all(qs.map(async (cur) => {
      if (!cur._v || !cur._n) return cur;
      const file = pickVariantFile({ variants: cur._v, file: cur._f });
      const list = file ? await load(file) : null;
      const q = list && list[cur._n - 1];
      if (!q || q.correct !== cur.correct || q.options.length !== cur.options.length) return cur;
      if (q.q === cur.q) return cur;
      changed++;
      // Keep everything that is not the wording: subject, section, marks, source.
      const keep = Object.fromEntries(Object.entries(cur).filter(([k]) =>
        !["q", "options", "explanation", "reference", "data", "topic"].includes(k)));
      return { ...q, ...keep, topic: q.topic || cur.topic };
    }));
    if (!changed) return;
    const keepLeft = S.qLeft;
    QUIZ.questions = next;
    QUIZ.lang = lang;
    renderQuestion();
    S.qLeft = keepLeft;
    updateTimers();
    save();
    toast(lang === "pa" ? "ਸਵਾਲ ਹੁਣ ਪੰਜਾਬੀ ਵਿੱਚ" : "Questions are now in English");
  }

  /* ================================ OTHER-LANGUAGE VIEW, PER QUESTION ===
     On a page pinned to one language the switch changes the URL, so a reader
     who only needs one unclear question in the other language gets a small
     link instead: it prints that question and its options underneath, in
     the other language, without touching the answer state. The other file
     is fetched once, on first use. */
  const ALT_LANG = HOA.lang.page() === "pa" ? "en" : HOA.lang.page() === "en" ? "pa" : "";
  let altQuestions = null;

  async function paintAlt(open) {
    const box = els.alt;
    if (!box) return;
    const file = ALT_LANG && QUIZ && QUIZ.variants ? QUIZ.variants[ALT_LANG] : "";
    if (!file || mode !== "topic") {
      box.hidden = true;
      return;
    }
    const label = ALT_LANG === "en"
      ? (open ? "Hide English" : "Show in English")
      : (open ? "ਪੰਜਾਬੀ ਲੁਕਾਓ" : "ਪੰਜਾਬੀ ਵਿੱਚ ਦੇਖੋ");
    const i = S.i;
    let body = "";
    if (open) {
      try {
        if (!altQuestions) altQuestions = (await HOA.loadQuestions(file)).questions;
      } catch (e) {
        console.warn("[HOA] other-language file failed", e.message);
      }
      if (i !== S.i) return; // the reader moved on while the file loaded
      const q = altQuestions && altQuestions[i];
      body = q
        ? `<div class="q-alt-body" lang="${ALT_LANG}">
            <p class="q-alt-text">${HOA.questionHtml(q.q)}</p>
            <ol class="q-alt-opts" type="A">${q.options.map((o) => `<li>${esc(o)}</li>`).join("")}</ol>
          </div>`
        : `<p class="q-alt-text muted">${ALT_LANG === "en" ? "Not available for this question." : "ਇਸ ਸਵਾਲ ਲਈ ਉਪਲਬਧ ਨਹੀਂ।"}</p>`;
    }
    box.innerHTML = `<button type="button" class="q-alt-btn" lang="${ALT_LANG}"
      aria-expanded="${open ? "true" : "false"}">${label}</button>${body}`;
    box.hidden = false;
  }

  /** Answer selection — class toggles ONLY (no innerHTML → no focus loss). */
  function paintOptions() {
    [...els.options.children].forEach((/** @type {HTMLButtonElement} */ btn) => {
      const i = Number(btn.dataset.opt);
      const sel = S.answers[S.i] === i;
      btn.classList.toggle("selected", sel);
      btn.setAttribute("aria-pressed", String(sel));
      const show = revealed();
      btn.classList.toggle("correct", show && i === QUIZ.questions[S.i].correct);
      btn.classList.toggle("wrong", show && sel && i !== QUIZ.questions[S.i].correct);
      if (S.locked || show) btn.disabled = true;
    });
  }

  /** Practice verdict under the options: right / wrong, the correct option
      when the pick was wrong, and an explanation toggle. */
  function paintFeedback(openExplanation) {
    if (!els.feedback) return;
    if (!revealed()) {
      els.feedback.classList.add("hidden");
      els.feedback.innerHTML = "";
      return;
    }
    const q = QUIZ.questions[S.i];
    const ok = S.answers[S.i] === q.correct;
    const key = String.fromCharCode(65 + q.correct);
    const why = q.explanation
      ? `<p>${esc(q.explanation)}</p>`
      : `<p class="muted">${say("ਇਸ ਸਵਾਲ ਦੀ ਵਿਆਖਿਆ ਹਾਲੇ ਨਹੀਂ ਜੋੜੀ ਗਈ।", "No explanation has been added for this question yet.")}</p>`;
    const ref = q.reference
      ? `<p class="qf-ref"><b>${say("ਹਵਾਲਾ", "Reference")}:</b> ${esc(q.reference)}</p>` : "";
    els.feedback.className = `q-feedback ${ok ? "is-correct" : "is-wrong"}`;
    els.feedback.innerHTML = `
      <div class="qf-verdict">
        <span class="qf-icon" aria-hidden="true">${ok ? "✅" : "❌"}</span>
        <div>
          <b>${ok ? say("ਸਹੀ ਜਵਾਬ!", "Correct!") : say("ਗਲਤ ਜਵਾਬ", "Wrong answer")}</b>
          ${ok ? "" : `<span class="qf-key">${say("ਸਹੀ ਜਵਾਬ", "Correct answer")}: <b>${key}. ${esc(q.options[q.correct] ?? "")}</b></span>`}
        </div>
        <button type="button" class="btn btn-soft qf-toggle" aria-expanded="${openExplanation ? "true" : "false"}">
          📖 ${say("ਵਿਆਖਿਆ", "Explanation")}
        </button>
      </div>
      <div class="qf-explain${openExplanation ? "" : " hidden"}">${why}${ref}</div>`;
  }

  /** One-time palette build — cells are never recreated afterwards. */
  function buildPalette() {
    els.palette.innerHTML = QUIZ.questions
      .map((_, i) =>
        `<button class="pal-btn" data-goto="${i}" aria-label="Question ${i + 1}">${i + 1}</button>`
      )
      .join("");
  }

  /** Palette state — class toggles on existing cells (keeps focus intact). */
  function paintPalette() {
    [...els.palette.children].forEach((cell, i) => {
      cell.className = [
        "pal-btn",
        S.answers[i] !== null ? "answered" : "",
        revealed(i) ? (S.answers[i] === QUIZ.questions[i].correct ? "right" : "wrong") : "",
        S.marks[i] ? "marked" : "",
        S.visited[i] ? "visited" : "",
        i === S.i ? "current" : "",
      ].filter(Boolean).join(" ");
    });
  }

  function updateProgress() {
    const done = attempted();
    const pct = QUIZ.questions.length
      ? Math.round((done / QUIZ.questions.length) * 100) : 0;
    els.fill.style.width = pct + "%";
    els.progressText.textContent = say(
      `${QUIZ.questions.length} ਵਿੱਚੋਂ ${done} ਹੱਲ ਕੀਤੇ (${pct}%)`,
      `${done} of ${QUIZ.questions.length} answered (${pct}%)`);
    paintSubmit();
  }

  /** Submit is always available, as in a real paper: a candidate may hand in
      with questions left unanswered (the confirm dialog says how many). Beside
      it, untimed practice keeps a "N left" button that jumps to the next
      unanswered question until none are left. */
  function paintSubmit() {
    if (!els.remaining) return;
    const left = QUIZ.questions.length - attempted();
    els.submit.classList.remove("hidden");
    els.remaining.classList.toggle("hidden", timed || left === 0 || S.locked);
    els.remaining.textContent = say(`⏳ ${left} ਬਾਕੀ`, `⏳ ${left} left`);
    els.remaining.title = say("ਅਗਲੇ ਬਿਨਾਂ ਹੱਲ ਕੀਤੇ ਸਵਾਲ ਉੱਤੇ ਜਾਓ", "Go to the next unanswered question");
  }

  function updateTimers() {
    els.qTimer.hidden = !!QUIZ.noQuestionTimer;
    els.qTimer.innerHTML = `⏱ ${fmtTime(S.qLeft)} <small>Q</small>`;
    els.oTimer.innerHTML = `⌛ ${fmtTime(S.overallLeft)} <small>Total</small>`;
    els.qTimer.className = "timer-pill" +
      (S.qLeft <= 5 ? " danger" : S.qLeft <= 10 ? " warn" : "");
    els.oTimer.className = "timer-pill" +
      (S.overallLeft <= 30 ? " danger" : S.overallLeft <= 60 ? " warn" : "");
  }

  /* ================================================== 4. NAVIGATION ===== */
  function go(i) {
    if (S.locked) return;
    if (i < 0 || i >= QUIZ.questions.length) return;
    if (i === S.i) return; // same question → nothing to render, nothing to move
    S.i = i;
    renderQuestion(); // swaps #qBody in place — NEVER scrolls the page
  }

  function choose(optIndex) {
    if (S.locked || revealed()) return;
    keepScroll(() => {
      const wasDone = allAnswered();
      S.answers[S.i] = optIndex;
      paintOptions();  // class-only: the tapped button stays put & focused
      paintFeedback(false);
      paintPalette();
      updateProgress();
      save();          // silent auto-save (localStorage only, no UI)
      if (!timed && !wasDone && allAnswered()) {
        toast(say("ਸਾਰੇ ਸਵਾਲ ਹੱਲ ✓ ਤਿਆਰ ਹੋ ਤਾਂ 📤 ਜਮ੍ਹਾਂ ਕਰੋ", "All questions answered ✓ Submit 📤 when you are ready"), 2200);
      }
    });
    // Mock: tap answer → next question (scroll untouched). Practice stays put
    // so the verdict and explanation can be read; Next moves on.
    if (!instant && S.i < QUIZ.questions.length - 1) {
      setTimeout(() => go(S.i + 1), 260);
    }
  }

  /* ===================================================== 5. TIMERS ======= */
  function startTimers() {
    clearInterval(S.tick);
    S.tick = setInterval(() => {
      if (S.locked) return;

      // Overall timer
      S.overallLeft--;
      // Per-question timer
      if (S.qLeft > 0) S.qLeft--;
      updateTimers();

      // Time over for this question → auto next (spec requirement)
      if (!QUIZ.noQuestionTimer && S.qLeft === 0 && S.i < QUIZ.questions.length - 1) {
        toast(say("ਸਮਾਂ ਖ਼ਤਮ! ਅਗਲਾ ਸਵਾਲ ⏭️", "Time up! Moving to the next question ⏭️"), 1500);
        go(S.i + 1);
      }

      // Overall time over → lock answers and submit
      if (S.overallLeft <= 0) {
        lockAndSubmit(say("⏰ ਸਮਾਂ ਖ਼ਤਮ! ਤੁਹਾਡੇ ਉੱਤਰ ਲੌਕ ਕਰਕੇ ਟੈਸਟ ਜਮ੍ਹਾਂ ਕਰ ਦਿੱਤਾ ਗਿਆ।",
          "⏰ Time over! Your answers were locked and the test was submitted."));
      }

      // Save once every 5 seconds (autosave)
      if (S.overallLeft % 5 === 0) save();
    }, 1000);
  }

  function lockAndSubmit(reason) {
    if (S.locked) return;
    S.locked = true;
    clearInterval(S.tick);
    save();
    showOverlay(reason);
  }

  function showOverlay(reason) {
    const ov = document.createElement("div");
    ov.className = "lock-overlay";
    ov.innerHTML = `
      <div class="lock-box">
        <div class="lk-icon">🔐</div>
        <h3>${say("ਉੱਤਰ ਲੌਕ ਹੋ ਗਏ", "Answers locked")}</h3>
        <p class="muted mt-1">${esc(reason)}</p>
        <p class="mt-2"><b>${attempted()}</b> ${say("ਹੱਲ ਕੀਤੇ", "attempted")} ·
           <b>${QUIZ.questions.length - attempted()}</b> ${say("ਛੱਡੇ", "skipped")}</p>
        <div class="btn-row mt-3" style="justify-content:center">
          <button class="btn btn-primary" id="goResult">${say("ਨਤੀਜਾ ਵੇਖੋ →", "See Result →")}</button>
        </div>
      </div>`;
    document.body.appendChild(ov);
    ov.querySelector("#goResult").addEventListener("click", finish);
    // Auto-continue shortly (but keep the button for control)
    setTimeout(finish, 2600);
  }

  /* ====================================================== 6. FINISH ====== */
  function finish() {
    if (S.finishing) return;          // Enter + button + auto-timer can race
    S.finishing = true;
    clearInterval(S.tick);
    document.querySelectorAll(".lock-overlay").forEach((n) => n.remove());
    const secs = Math.round((Date.now() - S.startedAt) / 1000);

    let correct = 0, wrong = 0, skipped = 0;
    const review = QUIZ.questions.map((q, i) => {
      const ans = S.answers[i];
      let status;
      if (ans === null || ans === undefined) { status = "skipped"; skipped++; }
      else if (ans === q.correct) { status = "correct"; correct++; }
      else { status = "wrong"; wrong++; }
      return {
        id: i + 1, q: q.q, options: q.options,
        correct: q.correct, answer: ans, status,
        explanation: q.explanation, reference: q.reference,
        topic: q.topic, subject: q.subject, difficulty: q.difficulty,
        ...(q.data ? { data: q.data } : {}),
      };
    });

    const attemptedN = correct + wrong;
    const total = QUIZ.questions.length;
    const accuracy = attemptedN ? Math.round((correct / attemptedN) * 100) : 0;
    const percent = total ? Math.round((correct / total) * 100) : 0;
    const passLine = Number(site.passPercent) || 40;
    const passed = percent >= passLine;
    /* Exam-pattern mocks score like the real paper: marks per question,
       negative marking per wrong answer, qualifying parts reported apart. */
    let marks = null;
    if (QUIZ.marking) {
      const m = { got: 0, max: 0, qualGot: 0, qualMax: 0, negative: 0 };
      QUIZ.questions.forEach((q, i) => {
        const mk = Number(q.mk) || 1;
        const neg = Number(q.neg) || 0;
        const st = review[i].status;
        const v = st === "correct" ? mk : st === "wrong" ? -neg : 0;
        if (q.qual) { m.qualGot += v; m.qualMax += mk; }
        else { m.got += v; m.max += mk; if (neg) m.negative = neg; }
      });
      const r2 = (x) => Math.round(x * 100) / 100;
      marks = { got: r2(m.got), max: m.max, qualGot: r2(m.qualGot), qualMax: m.qualMax, negative: m.negative };
    }

    const result = {
      id: uid(),
      title: QUIZ.title,
      mode,
      href: QUIZ.href || "quiz.html?mode=" + mode,   // used by "Retake"
      subjectName: QUIZ.subjectName || "",
      key: QUIZ.key || "",                   // leaderboard: "same set" identity
      subject: QUIZ.subject || "",
      /* Which set and edition this was. result.js rebuilds the title and the
         review text from these in the language of the results page being
         viewed, and Retake opens the edition the quiz was taken in. */
      topicId: QUIZ.topicId || "",
      lang: QUIZ.lang || "",
      editions: QUIZ.editions || null,
      total, attempted: attemptedN, correct, wrong, skipped,
      accuracy, percent,
      score: correct,
      ...(marks ? { marks, exam: QUIZ.exam || "" } : {}),
      passLine, passed,
      seconds: secs,
      at: Date.now(),
      review,
    };

    // ---- persist everywhere the other pages read from --------------------
    HOA.db.set("lastResult", result);
    HOA.db.remove("session:" + QUIZ.key);          // clear autosave
    if (QUIZ.marking) HOA.db.remove("mockPaper");  // next mock draws a new paper
    HOA.progress.record({
      correct, total, attempted: attemptedN,
      seconds: secs, subject: QUIZ.subject || "mixed",
    });
    HOA.analytics?.track?.("quiz_complete", {
      quiz_id: QUIZ.key || "", subject: QUIZ.subject || "", mode,
      questions: total, correct, percent, passed, seconds: secs,
      quiz_lang: QUIZ.lang || "",
    });
    // Score is submitted to the leaderboard exactly once, by result.js
    // (keeps a single write path and prevents duplicate entries).
    showCompletion(result);
  }

  /* ------------------------------------ Telegram completion screen -------- */
  /* Celebration + community offer shown once, right before result.html.
   * Never blocks the result: "Continue to Result", Enter or Esc all go. */
  function showCompletion(result) {
    const ov = document.createElement("div");
    ov.className = "completion-overlay";
    ov.innerHTML = `
      <div class="completion-box" role="dialog" aria-modal="true" aria-labelledby="ccTitle">
        <div class="cc-icon" aria-hidden="true">🎉</div>
        <h2 id="ccTitle">${say("ਵਧਾਈਆਂ!", "Congratulations!")}</h2>
        <p class="cc-sub">${result.mode === "daily"
          ? say("ਤੁਸੀਂ ਅੱਜ ਦਾ ਟੈਸਟ ਪੂਰਾ ਕਰ ਲਿਆ ਹੈ।", "You have completed today&#39;s test.")
          : say("ਤੁਸੀਂ ਇਹ ਟੈਸਟ ਪੂਰਾ ਕਰ ਲਿਆ ਹੈ।", "You have completed this test.")}</p>
        <p class="cc-live"><span class="ann-dot" aria-hidden="true"></span> ${say(
          "ਇਸ ਟੈਸਟ ਬਾਰੇ ਕੋਈ ਸ਼ੰਕਾ? ਹਰ <b>ਐਤਵਾਰ ਰਾਤ 8 ਵਜੇ LIVE</b> ਟੈਲੀਗ੍ਰਾਮ ਉੱਤੇ ਪੁੱਛੋ।",
          "Got a doubt from this quiz? Ask me <b>LIVE every Sunday at 8 PM</b> on Telegram.")}</p>
        <p class="cc-lead">${say("ਆਪਣੀ ਤਿਆਰੀ ਜਾਰੀ ਰੱਖੋ", "Continue your preparation with")}</p>
        <ul class="cc-list">
          <li>✅ ${say("ਨਿੱਜੀ ਨੋਟਸ", "Personal Notes")}</li>
          <li>✅ ${say("ਕਰੰਟ ਅਫੇਅਰਜ਼ ਮੈਗਜ਼ੀਨ", "Current Affairs Magazine")}</li>
          <li>✅ ${say("ਰੋਜ਼ਾਨਾ ਸੰਭਾਵਿਤ MCQs", "Daily Expected MCQs")}</li>
          <li>✅ ${say("ਐਤਵਾਰ ਰਾਤ 8 ਵਜੇ ਲਾਈਵ ਸ਼ੰਕਾ ਸੈਸ਼ਨ", "Sunday 8 PM Live Doubt Session")}</li>
          <li>✅ ${say("ਭਰਤੀ ਅਪਡੇਟ", "Recruitment Updates")}</li>
        </ul>
        <div class="cc-actions">
          <a class="btn btn-telegram btn-lg" href="${site.telegram || "https://t.me/HouseOfAspirant"}" target="_blank" rel="noopener">📲 ${say("ਟੈਲੀਗ੍ਰਾਮ ਵਿੱਚ ਸ਼ਾਮਲ ਹੋਵੋ", "Join Telegram")}</a>
          <button class="btn btn-lg" type="button" id="ccContinue">${say("ਨਤੀਜੇ ਵੱਲ ਜਾਓ", "Continue to Result")}</button>
        </div>
      </div>`;
    document.body.appendChild(ov);

    // The results page of the edition being read (pa/ for Punjabi).
    const go = () => { location.href = say("pa/result.html", "result.html"); };
    const onKey = (e) => {
      if (e.key === "Enter" || e.key === "Escape") {
        e.preventDefault();
        cleanup();
        go();
      }
    };
    const cleanup = () => document.removeEventListener("keydown", onKey);
    ov.querySelector("#ccContinue").addEventListener("click", () => { cleanup(); go(); });
    ov.addEventListener("click", (e) => { if (e.target === ov) { cleanup(); go(); } });
    document.addEventListener("keydown", onKey);
    /** @type {HTMLElement} */ (ov.querySelector("#ccContinue")).focus();
  }

  /* =============================================== 7. EVENT WIRING ======= */
  function wire() {
    els.options.addEventListener("click", (e) => {
      const btn = /** @type {HTMLElement | null} */ (
        /** @type {Element} */ (e.target).closest("[data-opt]")
      );
      if (btn) choose(Number(btn.dataset.opt));
    });
    els.palette.addEventListener("click", (e) => {
      const btn = /** @type {HTMLElement | null} */ (
        /** @type {Element} */ (e.target).closest("[data-goto]")
      );
      if (btn) go(Number(btn.dataset.goto));
    });
    els.alt?.addEventListener("click", (e) => {
      const btn = /** @type {Element} */ (e.target).closest(".q-alt-btn");
      if (btn) paintAlt(btn.getAttribute("aria-expanded") !== "true");
    });
    els.prev.addEventListener("click", () => go(S.i - 1));
    els.next.addEventListener("click", () => go(S.i + 1));
    els.skip.addEventListener("click", () => {
      if (S.i < QUIZ.questions.length - 1) go(S.i + 1);
      else toast(say("ਇਹ ਆਖ਼ਰੀ ਸਵਾਲ ਹੈ।", "This is the last question."));
    });
    els.mark.addEventListener("click", () => {
      keepScroll(() => {
        S.marks[S.i] = !S.marks[S.i];
        paintMarkBtn();  // label only — no question rebuild, no movement
        paintPalette();
        save();
      });
      toast(S.marks[S.i] ? say("ਰਿਵਿਊ ਲਈ ਨਿਸ਼ਾਨ ਲੱਗਾ 📌", "Marked for review 📌") : say("ਨਿਸ਼ਾਨ ਹਟਾਇਆ", "Unmarked"));
    });
    els.bookmark.addEventListener("click", () => {
      const q = QUIZ.questions[S.i];
      const subjectMeta = SUBJECTS.find((s) => s.id === (q.subject || QUIZ.subject));
      const added = bookmarks.toggle({
        key: bmKey(),
        id: S.i + 1,
        q: q.q,
        correctText: q.options[q.correct] ?? "",
        ...(q.data ? { data: q.data } : {}),
        explanation: q.explanation,
        reference: q.reference,
        subjectName: subjectMeta?.name || QUIZ.subjectName || "Quiz",
        topicName: q.topic || QUIZ.title,
        href: (QUIZ.editions && (QUIZ.lang === "pa" ? QUIZ.editions.pa : QUIZ.editions.en))
          || QUIZ.href || location.href,
      });
      els.bookmark.innerHTML = added ? L.bookmarked() : L.bookmark();
      toast(added ? say("ਬੁੱਕਮਾਰਕ ਵਿੱਚ ਸੇਵ ★", "Saved to bookmarks ★") : say("ਬੁੱਕਮਾਰਕ ਹਟਾਇਆ", "Bookmark removed"));
    });
    els.submit.addEventListener("click", confirmSubmit);
    els.feedback?.addEventListener("click", (e) => {
      const btn = /** @type {Element} */ (e.target).closest(".qf-toggle");
      if (!btn) return;
      const box = els.feedback.querySelector(".qf-explain");
      const open = box.classList.toggle("hidden") === false;
      btn.setAttribute("aria-expanded", String(open));
    });
    els.remaining?.addEventListener("click", () => {
      const i = nextUnanswered();
      if (i >= 0) go(i);
    });

    // Restart: wipe the autosaved session and reload a fresh attempt.
    // The scroll position is stored first and restored after the reload, so
    // restarting never throws the reader back to a different spot.
    document.getElementById("resumeReset")?.addEventListener("click", () => {
      if (!confirm(say("ਟੈਸਟ ਦੁਬਾਰਾ ਸ਼ੁਰੂ ਕਰੀਏ? ਇਸ ਦੇ ਸੇਵ ਕੀਤੇ ਉੱਤਰ ਮਿਟ ਜਾਣਗੇ।",
          "Restart this test? Your saved answers for it will be cleared."))) return;
      try { sessionStorage.setItem(SCROLL_KEY, String(window.scrollY)); } catch { /* ignore */ }
      HOA.db.remove("session:" + QUIZ.key);
      location.reload();
    });

    // ---- Keyboard navigation --------------------------------------------
    document.addEventListener("keydown", (e) => {
      if (/** @type {Element | null} */ (e.target).matches("input, textarea, select")) return;
      if (e.key === "ArrowRight") go(S.i + 1);
      else if (e.key === "ArrowLeft") go(S.i - 1);
      else if (["1", "2", "3", "4"].includes(e.key)) {
        const idxNum = Number(e.key) - 1;
        if (idxNum < QUIZ.questions[S.i].options.length) choose(idxNum);
      } else if (e.key.toLowerCase() === "m") els.mark.click();
      else if (e.key.toLowerCase() === "s") els.skip.click();
      // The Enter shortcut stays gated (timed mocks, or every question
      // answered) so a reader pressing Enter for "next" is never handed the
      // submit dialog; the always-visible Submit button covers the rest.
      else if (e.key === "Enter" && (timed || allAnswered()) &&
               !/** @type {Element} */ (e.target).closest("button, a")) confirmSubmit();
    });

    // Label swaps (Mark / Bookmark) must not resize their buttons — with
    // white-space:nowrap a longer label would push the control row. Lock each
    // button to its widest label (measured → exact on every device), twice:
    // immediately, and again once webfonts finished loading.
    const lockWidth = (btn, labels) => {
      const keep = btn.textContent;
      let max = 0;
      for (const t of labels) {
        btn.textContent = t;
        max = Math.max(max, btn.getBoundingClientRect().width);
      }
      btn.textContent = keep;
      if (max > 0) btn.style.minWidth = `${Math.ceil(max)}px`;
    };
    const lockWidths = () => {
      lockWidth(els.mark, [L.mark(), L.marked()]);
      lockWidth(els.bookmark, [L.bookmark(), L.bookmarked()]);
    };
    lockWidths();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(lockWidths);
  }

  function confirmSubmit() {
    if (S.locked) { finish(); return; }
    const un = QUIZ.questions.length - attempted();
    const ov = document.createElement("div");
    ov.className = "lock-overlay";
    ov.innerHTML = `
      <div class="lock-box">
        <div class="lk-icon">📤</div>
        <h3>${say("ਟੈਸਟ ਜਮ੍ਹਾਂ ਕਰੀਏ?", "Submit test?")}</h3>
        <p class="muted mt-1">${say(
          `${attempted()} ਹੱਲ ਕੀਤੇ${un ? `, <b>${un}</b> ਬਾਕੀ` : ""}। ਜਮ੍ਹਾਂ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ ਮੁੜ ਵੇਖ ਸਕਦੇ ਹੋ।`,
          `${attempted()} answered${un ? `, <b>${un}</b> not answered` : ""}. You can still review before submitting.`)}
        </p>
        <div class="btn-row mt-3" style="justify-content:center">
          <button class="btn" data-close>${say("ਜਾਰੀ ਰੱਖੋ", "Keep working")}</button>
          <button class="btn btn-primary" data-confirm>${say("ਹੁਣੇ ਜਮ੍ਹਾਂ ਕਰੋ", "Submit now")}</button>
        </div>
      </div>`;
    document.body.appendChild(ov);
    /** @type {HTMLElement} */ (ov.querySelector("[data-close]")).onclick = () => ov.remove();
    /** @type {HTMLElement} */ (ov.querySelector("[data-confirm]")).onclick = () => {
      ov.remove(); S.locked = true; finish();
    };
  }

  /* ============================================= 8. EMPTY / START ======= */
  function showEmpty(message, hint) {
    const top = document.getElementById("quizTop"); // no title / timers when empty
    if (top) top.classList.add("hidden");
    els.main.classList.add("hidden");
    els.empty.classList.remove("hidden");
    els.empty.innerHTML = `
      <div class="empty-state">
        <div class="es-icon">🗂️</div>
        <h3>${esc(message)}</h3>
        <p>${hint}</p>
        <div class="btn-row mt-3" style="justify-content:center">
          <a class="btn btn-primary" href="./">${say("ਵਿਸ਼ੇ ਵੇਖੋ", "Browse subjects")}</a>
          <a class="btn btn-telegram" href="${site.telegram || "https://t.me/HouseOfAspirant"}"
             target="_blank" rel="noopener">${say("ਟੈਲੀਗ੍ਰਾਮ ਵਿੱਚ ਸ਼ਾਮਲ ਹੋਵੋ", "Join Telegram")}</a>
        </div>
      </div>`;
  }

  QUIZ = await resolveQuiz();

  /* Canonical from the RESOLVED topic — includes &category= exactly as the
     sitemap lists it. A URL that resolves to nothing → noindex. */
  if (mode === "topic") {
    if (QUIZ && QUIZ.canonical) {
      HOA.seo({ canonical: QUIZ.canonical, robots: "index, follow" });
    } else {
      HOA.seo({ robots: "noindex, nofollow" });
      document.querySelector('link[rel="canonical"]')?.remove();
      setLd(null); // resolves to nothing → drop structured data too
    }
  }

  if (!QUIZ || !QUIZ.questions.length) {
    const hint =
      mode === "daily"
        ? `The Daily Challenge builds itself from your test files. Add questions under <code>questions/</code> to activate it.`
        : QUIZ && QUIZ.file
          ? `Open <code>${esc(QUIZ.file)}</code> and add questions to its <code>questions</code> array
             (start from <code>templates/topic-template.json</code>) — this page will load it instantly.`
          : (() => {
              // Best-effort exact path, category folder included when given.
              const sGuess = SUBJECTS.find((s) => s.id === params.get("subject"));
              const cGuess =
                sGuess && params.get("category")
                  ? (sGuess.categories || []).find((c) => c.id === params.get("category")) || null
                  : null;
              const sub = sGuess ? sGuess.id : params.get("subject") || "gk";
              const folder = cGuess ? cGuess.folder || cGuess.id : "";
              const top = params.get("topic") || "your-topic";
              return `Create a file like
                <code>questions/${esc(sub)}/${folder ? esc(folder) + "/" : ""}${esc(top)}.json</code>
                (start from <code>templates/topic-template.json</code>) and this page will load it instantly.`;
            })();
    showEmpty("No questions available yet.", hint);
    document.title = "No questions yet - House of Aspirants";
    setLd(null); // resolvable-but-empty topic → don't advertise a Quiz
    if (SEED) {
      // A seeded landing page must never keep serving the STATIC JSON-LD that
      // promises questions once its question file has emptied out.
      document
        .querySelectorAll('script[type="application/ld+json"]')
        .forEach((el) => el.remove());
      HOA.seo({ robots: "noindex, nofollow" });
    }
    return;
  }

  /* ---------------------------------------------------- Header contents - */
  /* The language switch is drawn ONLY when this set really ships in more than
     one language. One state drives the whole site: core.js fires `hoa:lang`
     whenever the header, drawer or this control is used, and swapQuizLang()
     reacts by loading the matching question file in place. */
  if (els.quizLang) {
    els.quizLang.hidden = mode === "mock"
      ? !QUIZ.questions.some((q) => Object.keys(q._v || {}).length > 1)
      : Object.keys(QUIZ.variants || {}).length < 2;
  }
  document.addEventListener("hoa:lang", swapQuizLang);
  // Re-word an open verdict in the new language, keeping the explanation state.
  document.addEventListener("hoa:lang", () => {
    const box = els.feedback && els.feedback.querySelector(".qf-explain");
    paintFeedback(!!box && !box.classList.contains("hidden"));
  });

  // A seeded landing page keeps its static h1 (the Punjabi edition says "MCQ ਪ੍ਰਸ਼ਨ ਉੱਤਰ").
  if (!SEED) els.title.textContent = QUIZ.title;
  els.sub.textContent = mode === "daily"
    ? "Daily Challenge"
    : `${QUIZ.subjectName || ""}${QUIZ.topicName && QUIZ.topicName !== QUIZ.title ? " · " + QUIZ.topicName : ""}`;
  const metaDescLd =
    `${QUIZ.subjectName ? QUIZ.subjectName + " - " : ""}${QUIZ.questions.length} MCQs, instant results and full answer review - MCQ practice for Punjab Police, PSSSB and competitive exam aspirants.`;
  /* A seeded landing page ships its OWN unique <title>/description/canonical
     in static HTML - never overwrite them with the shared template values. */
  if (!SEED) {
    HOA.seo({
      title: `${QUIZ.title} Test - House of Aspirants`,
      ogTitle: `${QUIZ.title} Test - House of Aspirants`,
      ogDescription: `${QUIZ.subjectName ? QUIZ.subjectName + " · " : ""}${QUIZ.questions.length} MCQs with instant results & answer review.`,
      description: metaDescLd,
    });
  }

  /* WebPage + Quiz schema mirrors the RESOLVED, indexable topic exactly.
     Personal sessions (daily/mock) and empty states were cleared earlier.
     Seeded landing pages carry the same graph as STATIC JSON-LD (built from
     the identical question file at build time), so runtime emission is
     skipped to keep exactly one copy on the page. */
  if (mode === "topic" && QUIZ.canonical && !SEED) {
    /* No flashcards (Quiz.hasPart) here: Google's Education Q&A requires the
       questions to be immediately visible on the page, and this screen shows
       one question at a time during an attempt. The topic page prints every
       question and carries the Quiz flashcards (scripts/build_landing_pages.py). */

    setLd({
      "@context": "https://schema.org",
      "@graph": [
        {
          "@type": "WebPage",
          "@id": `${QUIZ.canonical}#webpage`,
          url: QUIZ.canonical,
          name: `${QUIZ.title} Test - House of Aspirants`,
          description: metaDescLd,
          isPartOf: { "@id": `${siteBase}/#website` },
          publisher: { "@id": `${siteBase}/#organization` },
          hasPart: { "@id": `${QUIZ.canonical}#quiz` },
          inLanguage: QUIZ.lang === "pa" ? "pa-IN" : "en-IN",
        },
        {
          "@type": "Quiz",
          "@id": `${QUIZ.canonical}#quiz`,
          url: QUIZ.canonical,
          name: `${QUIZ.title} Test`,
          description: metaDescLd,
          about: { "@type": "Thing", name: QUIZ.title },
          isPartOf: { "@id": `${QUIZ.canonical}#webpage` },
          inLanguage: QUIZ.lang === "pa" ? "pa-IN" : "en-IN",
          isAccessibleForFree: true,
          timeRequired: `PT${Math.max(
            1,
            Math.ceil((QUIZ.questions.length * (QUIZ.defaultSeconds || 30)) / 60)
          )}M`,
          publisher: { "@id": `${siteBase}/#organization` },
        },
      ],
    });
  }

  /* ------------------------------------------------- Resume saved session */
  const saved = HOA.db.get("session:" + QUIZ.key);
  const n = QUIZ.questions.length;
  S.answers = Array(n).fill(null);
  S.marks = Array(n).fill(false);
  S.visited = Array(n).fill(false);
  S.startedAt = Date.now();
  S.overallLeft = QUIZ.overall || n * QUIZ.defaultSeconds;

  if (saved && !saved.locked && Array.isArray(saved.answers) && saved.answers.length === n) {
    S.i = saved.i || 0;
    S.answers = saved.answers;
    S.marks = saved.marks;
    S.visited = saved.visited;
    S.startedAt = saved.startedAt || S.startedAt;
    S.overallLeft = saved.overallLeft ?? S.overallLeft;
    toast(say("ਤੁਹਾਡੀ ਸੇਵ ਕੀਤੀ ਤਰੱਕੀ ਤੋਂ ਜਾਰੀ ✓", "Resumed your saved progress ✓"));
  }
  // #q=N (added when the language switch opens the twin page) opens question N.
  const hashQ = Number((/^#q=(\d+)$/.exec(location.hash) || [])[1]);
  if (hashQ >= 1 && hashQ <= n) S.i = hashQ - 1;
  document.addEventListener("hoa:lang-nav", (e) => {
    const url = /** @type {CustomEvent} */ (e).detail.url;
    if (mode === "topic" && n) url.hash = `q=${S.i + 1}`;
    save();
  });

  wire();
  buildPalette();
  renderQuestion();
  if (timed) document.getElementById("legendWrong")?.classList.add("hidden");
  if (timed) {
    els.timers?.classList.remove("hidden");
    startTimers();
  }
  HOA.analytics?.track?.("quiz_start", {
    quiz_id: QUIZ.key || "", subject: QUIZ.subject || "", mode,
    questions: n, quiz_lang: QUIZ.lang || "", resumed: !!(saved && !saved.locked),
  });

  // Restart / reloads land on the exact same scroll position. The restore
  // runs immediately AND again after `load` + 2 frames: the browser's own
  // scroll restoration may finish later and would otherwise win the race.
  let resumeTarget = NaN;
  const scheduleResume = () =>
    requestAnimationFrame(() =>
      requestAnimationFrame(() => instantScrollTo(resumeTarget)));
  try {
    resumeTarget = Number(sessionStorage.getItem(SCROLL_KEY));
    if (Number.isFinite(resumeTarget) && resumeTarget > 0) {
      sessionStorage.removeItem(SCROLL_KEY);
      scheduleResume();
      if (document.readyState !== "complete") {
        window.addEventListener("load", scheduleResume, { once: true });
      }
    }
  } catch { /* storage unavailable (private mode) */ }

  // Warn before losing an in-progress quiz.
  window.addEventListener("beforeunload", save);
})();
