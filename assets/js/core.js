// @ts-check
/* ============================================================================
 * core.js | House of Aspirants — Competitive Exam Learning Platform
 * ----------------------------------------------------------------------------
 * Shared, dependency-free core:
 *   1.  Storage layer        (namespaced localStorage + safe fallback)
 *   2.  Data layer           (auto-detected index + JSON question loader)
 *   3.  Theme                (dark / light toggle, persisted)
 *   4.  Navigation           (dropdown, mobile drawer, active state)
 *   5.  Instant search       (subjects + topics, Ctrl+K)
 *   6.  UI helpers           (toast, count-up, reveal, back-to-top)
 *   7.  Student features     (bookmarks, progress, achievements, leaderboard)
 *   8.  Offline              (service-worker registration)
 *   9.  Analytics            (Google Analytics 4 — one Measurement ID, async)
 *
 * Every student feature talks to `HOA.db` only, so a future backend
 * (Firebase / Supabase / Node+Express) can replace one file without
 * touching the UI code.
 * ========================================================================== */

const HOA = (() => {
  "use strict";

  /* ===================================================== 0. FILE HOST ====
     Where the hosted PDFs live. Empty = this site (content/…, assets/pdfs/…).
     Set from data/site.json → files.pdfBase by scripts/build_content.py —
     do not edit by hand. With a base (Cloudflare R2), every local PDF path
     is turned into base + "/" + path, so PDF bytes never touch Vercel. */
  const FILES_BASE = "https://files.houseofaspirants.in";
  const LOCAL_PDF_RX = /^(?:\.?\/)?((?:content|assets\/(?:pdfs|proof))\/[^?#]*\.pdf)([?#].*)?$/i;
  /** @param {string} path a PDF path as a page or manifest carries it */
  function fileUrl(path) {
    const v = String(path || "");
    if (!FILES_BASE) return v;
    const m = LOCAL_PDF_RX.exec(v);
    return m ? `${FILES_BASE}/${m[1]}${m[2] || ""}` : v;
  }
  /** Points one link at the file host (static links and links rendered later). */
  function hostLink(a) {
    const href = a.getAttribute("href") || "";
    const to = fileUrl(href);
    if (to !== href) a.setAttribute("href", to);
  }
  function initFileHost() {
    if (!FILES_BASE) return;
    const fix = (ev) => {
      const t = /** @type {Element | null} */ (ev.target);
      const a = t && t.closest ? t.closest("a[href]") : null;
      if (a) hostLink(a);
    };
    // capture phase: rewrite before the browser follows the link
    ["click", "auxclick", "contextmenu", "pointerdown"].forEach((t) =>
      document.addEventListener(t, fix, true));
    document.querySelectorAll('a[href*=".pdf"], a[href*=".PDF"]').forEach(hostLink);
  }

  /* ======================================================== 1. STORAGE ==== */
  const PREFIX = "hoa:";
  const memory = new Map(); // fallback when localStorage is blocked

  const db = {
    get(key, fallback = null) {
      try {
        const raw = localStorage.getItem(PREFIX + key);
        return raw === null ? fallback : JSON.parse(raw);
      } catch {
        return memory.has(key) ? memory.get(key) : fallback;
      }
    },
    set(key, value) {
      memory.set(key, value);
      try {
        localStorage.setItem(PREFIX + key, JSON.stringify(value));
      } catch {
        /* private mode: keep in-memory for this session */
      }
    },
    remove(key) {
      memory.delete(key);
      try {
        localStorage.removeItem(PREFIX + key);
      } catch { /* ignore */ }
    },
  };

  /* ====================================================== 2. DATA LAYER === */
  let indexPromise = null;

  /** Loads data/index.json once and caches it for the whole session. */
  function loadIndex() {
    if (!indexPromise) {
      indexPromise = fetch("data/index.json", { cache: "no-cache" })
        .then((r) => {
          if (!r.ok) throw new Error("index " + r.status);
          return r.json();
        })
        .then((idx) => {
          // Keep a copy for instant offline boot.
          db.set("indexCache", idx);
          return idx;
        })
        .catch((err) => {
          console.warn("[HOA] index.json unavailable, using cache:", err.message);
          const cached = db.get("indexCache");
          if (cached) return cached;
          return { stats: {}, subjects: [], site: {} };
        });
    }
    return indexPromise;
  }

  /* Study's subject list: data/study-manifest.json, written by the content
   * build from the folders under content/study-material/. It is a separate
   * fetch from data/index.json because the two describe different things -
   * index.json is the question tree, study-manifest.json is the shelf - and a
   * subject can exist in one and not the other. Missing or unreadable is not an
   * error: the menu simply keeps the subjects it already renders. */
  let studySubjectsPromise = null;
  function loadStudySubjects() {
    if (!studySubjectsPromise) {
      studySubjectsPromise = fetch("data/study-manifest.json", { cache: "no-cache" })
        .then((r) => (r.ok ? r.json() : { subjects: [] }))
        .then((d) => (Array.isArray(d && d.subjects) ? d.subjects : []))
        .catch(() => []);
    }
    return studySubjectsPromise;
  }

  /** A study subject's static page in the reader's language:
      `Punjab GK` -> study-punjab-gk (or pa/study-punjab-gk). Same slug rule
      as page_slug() in scripts/study_material.py. */
  function studyHref(id) {
    const slug = String(id).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
    return `${getLang() === "pa" ? "pa/" : ""}study-${slug}`;
  }

  /** Fetches one topic JSON file (one quiz) and normalises its questions. */
  async function loadQuestions(file) {
    const res = await fetch(file, { cache: "no-cache" });
    if (!res.ok) throw new Error("Cannot load " + file);
    const data = await res.json();
    const raw = Array.isArray(data) ? data : data.questions || data.mcqs || data.quiz || [];
    const meta = Array.isArray(data) ? {} : data;
    return { meta, questions: normalizeQuestions(raw) };
  }

  /**
   * Accepts many authoring styles so adding MCQs stays beginner friendly:
   *   correct: 0 | "A" | "a" | exact option text
   *   keys: q/question, options/opts, correct/answer/key
   *   options: plain strings, or {label, text} objects (the text is kept)
   */
  function normalizeQuestions(list) {
    if (!Array.isArray(list)) return [];
    return list.map((item, i) => {
      const q = { ...(item || {}) };
      const text = q.q ?? q.question ?? "";
      const options = (q.options ?? q.opts ?? []).map((o) =>
        o && typeof o === "object" ? o.text ?? o.label ?? "" : o
      );
      let correct = q.correct ?? q.answer ?? q.key ?? null;

      if (typeof correct === "string") {
        const letter = correct.trim().toUpperCase().charCodeAt(0) - 65;
        if (/^[A-Z]$/i.test(correct.trim()) && letter < options.length) {
          correct = letter;                       // "B" -> 1
        } else {
          const idx = options.findIndex(
            (o) => String(o).trim().toLowerCase() === correct.trim().toLowerCase()
          );
          correct = idx;                          // exact text -> index
        }
      }
      return {
        id: i + 1,
        q: String(text),
        options: options.map(String),
        correct: Number.isInteger(correct) && correct >= 0 ? correct : null,
        explanation: q.explanation || q.solution || "",   // only shown if present
        reference: q.reference || q.ref || "",            // only shown if present
        difficulty: q.difficulty || "",
        topic: q.topic || "",
        subject: q.subject || "",
        // Data-interpretation displays (schema 1.1): tables / bar, line and
        // pie charts drawn above the question by assets/js/di-chart.js.
        data: Array.isArray(q.data) && q.data.length ? q.data : null,
        setId: String(q.set_id ?? q.setId ?? ""),
      };
    });
  }

  /* ========================================================== 3. THEME ==== */
  const THEME_KEY = "theme";
  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    const meta = /** @type {HTMLMetaElement | null} */ (
      document.querySelector('meta[name="theme-color"]')
    );
    if (meta) meta.content = t === "dark" ? "#0b1020" : "#4f46e5";
    document.querySelectorAll("[data-theme-icon]").forEach((el) => {
      el.textContent = t === "dark" ? "☀️" : "🌙";
    });
  }
  function initTheme() {
    const saved = db.get(THEME_KEY);
    const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(saved || (prefersDark ? "dark" : "light"));
    document.addEventListener("click", (e) => {
      if (/** @type {Element} */ (e.target).closest("[data-action='toggle-theme']")) {
        const next =
          document.documentElement.getAttribute("data-theme") === "dark"
            ? "light"
            : "dark";
        db.set(THEME_KEY, next);
        applyTheme(next);
        toast(next === "dark" ? "Dark mode on 🌙" : "Light mode on ☀️");
      }
    });
  }

  /* ========================================================== 3c. LANGUAGE ==
   * PUNJABI FIRST. ENGLISH ALWAYS AVAILABLE.
   *
   * The interface defaults to Punjabi; one tap flips every label back to
   * English. The rule that keeps this safe for SEO, for the audit gate and for
   * screen readers:
   *
   *   templates stay ENGLISH  ->  the source Google reads, the keyword-bearing
   *                               copy and the seo_check markers are untouched
   *   [data-i18n] holds the ENGLISH source string as its VALUE, and the
   *   dictionary below maps that string to Punjabi
   *
   * So a node is translated by swapping its text after render, and the English
   * original is never lost - it is the key. Nodes with element children are
   * skipped (swapping text would destroy nested markup), and every node we do
   * translate is marked lang="pa" so assistive tech speaks it correctly while
   * <html lang="en"> stays honest about the page's primary content.
   * ========================================================================= */
  const LANG_KEY = "lang";

  const I18N = {
    /* --- home page: top section ------------------------------------------ */
    "Punjab exam preparation in Punjabi & English": "ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਪੰਜਾਬ ਪ੍ਰੀਖਿਆਵਾਂ ਦੀ ਤਿਆਰੀ",
    "Learn from Punjab Police SI Rank 2": "ਪੰਜਾਬ ਪੁਲਿਸ SI ਰੈਂਕ 2 ਤੋਂ ਸਿੱਖੋ",
    "713/800 Marks": "713/800 ਅੰਕ",
    "Preparation strategy, expected MCQs, study notes, current affairs and mock tests in Punjabi and English. Prepare Smarter from your very first day.": "ਤਿਆਰੀ ਦੀ ਰਣਨੀਤੀ, ਸੰਭਾਵਿਤ MCQs, ਸਟੱਡੀ ਨੋਟਸ, ਕਰੰਟ ਅਫੇਅਰਜ਼ ਅਤੇ ਮੌਕ ਟੈਸਟ, ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ। ਪਹਿਲੇ ਦਿਨ ਤੋਂ ਹੀ ਸਹੀ ਤਰੀਕੇ ਨਾਲ ਤਿਆਰੀ ਕਰੋ।",
    "Start Learning": "ਪੜ੍ਹਾਈ ਸ਼ੁਰੂ ਕਰੋ",
    "Explore Exams": "ਪ੍ਰੀਖਿਆਵਾਂ ਦੇਖੋ",
    "Read and practise in either": "ਕਿਸੇ ਵੀ ਭਾਸ਼ਾ ਵਿੱਚ ਪੜ੍ਹੋ ਤੇ ਅਭਿਆਸ ਕਰੋ",
    "Want the daily drill instead?": "ਰੋਜ਼ਾਨਾ ਅਭਿਆਸ ਕਰਨਾ ਹੈ?",
    "Founder & Mentor": "ਸੰਸਥਾਪਕ ਅਤੇ ਮੈਂਟਰ",
    "🏆 Rank 2": "🏆 ਰੈਂਕ 2",
    "Marks": "ਅੰਕ",
    "Both languages": "ਦੋਵੇਂ ਭਾਸ਼ਾਵਾਂ",
    "Live guidance": "ਲਾਈਵ ਗਾਈਡੈਂਸ",
    "every Sunday 8 PM": "ਹਰ ਐਤਵਾਰ ਰਾਤ 8 ਵਜੇ",
    "Join Now": "ਹੁਣੇ ਜੁੜੋ",
    /* --- header / drawer navigation ------------------------------------- */
    "Home": "ਹੋਮ",
    "Subjects": "ਵਿਸ਼ੇ",
    "Mock Tests": "ਮੌਕ ਟੈਸਟ",
    "Revision Tests": "ਰੀਵਿਜ਼ਨ ਟੈਸਟ",
    "Bookmarks": "ਬੁੱਕਮਾਰਕ",
    "About": "ਬਾਰੇ",
    "Contact": "ਸੰਪਰਕ",
    "Practice": "ਅਭਿਆਸ",
    "MCQs & Tests": "MCQs ਅਤੇ ਟੈਸਟ",
    "More": "ਹੋਰ",
    "Updates": "ਅਪਡੇਟਸ",
    "Notifications": "ਸੂਚਨਾਵਾਂ",
    "Meet Your Mentor": "ਆਪਣੇ ਮੈਂਟਰ ਨਾਲ ਮਿਲੋ",
    "Instagram": "ਇੰਸਟਾਗ੍ਰਾਮ",
    "Punjab Exams": "ਪੰਜਾਬ ਪ੍ਰੀਖਿਆਵਾਂ",
    "Punjab GK": "ਪੰਜਾਬ ਜੀਕੇ",
    "My Progress": "ਮੇਰੀ ਪ੍ਰਗਤੀ",
    "Leaderboard": "ਲੀਡਰਬੋਰਡ",
    "Study Guides": "ਅਧਿਐਨ ਗਾਈਡ",
    "FAQ & Help": "ਸਵਾਲ-ਜਵਾਬ ਅਤੇ ਮਦਦ",
    "Toggle theme": "ਥੀਮ ਬਦਲੋ",
    "Join Telegram": "ਟੈਲੀਗ੍ਰਾਮ ਵਿੱਚ ਸ਼ਾਮਲ ਹੋਵੋ",
    "Start Expected MCQs": "ਸੰਭਾਵਿਤ MCQs ਸ਼ੁਰੂ ਕਰੋ",
    "Study Notes": "ਅਧਿਐਨ ਨੋਟਾਂ",
    /* mobile bottom bar */
    "MCQs": "MCQs",
    "Notes": "ਨੋਟਸ",
    /* Study menu + footer column (content hub navigation) */
    "Study": "ਅਧਿਐਨ",
    "Current Affairs": "ਕਰੰਟ ਅਫੇਅਰਜ਼",
    "Monthly Magazine": "ਮਹੀਨਾਵਾਰੀ ਮੈਗਜ਼ੀਨ",
    "Monthly Current Affairs": "ਮਹੀਨਾਵਾਰ ਕਰੰਟ ਅਫੇਅਰਜ਼",
    "Exam Pattern & Syllabus": "ਪ੍ਰੀਖਿਆ ਪੈਟਰਨ ਤੇ ਸਿਲੇਬਸ",
    "Exams": "ਪ੍ਰੀਖਿਆਵਾਂ",
    "Live Sessions": "ਲਾਈਵ ਸੈਸ਼ਨ",
    "Recruitment": "ਭਰਤੀ",
    "By level": "ਪੱਧਰ ਮੁਤਾਬਕ",
    "Latest recruitments": "ਨਵੀਆਂ ਭਰਤੀਆਂ",
    "All recruitments": "ਸਾਰੀਆਂ ਭਰਤੀਆਂ",
    "Central Government Jobs": "ਕੇਂਦਰ ਸਰਕਾਰ ਦੀਆਂ ਨੌਕਰੀਆਂ",
    "Punjab Government Jobs": "ਪੰਜਾਬ ਸਰਕਾਰ ਦੀਆਂ ਨੌਕਰੀਆਂ",
    "Other States Government Jobs": "ਹੋਰ ਰਾਜਾਂ ਦੀਆਂ ਸਰਕਾਰੀ ਨੌਕਰੀਆਂ",
    "Admit cards, answer keys, results": "ਐਡਮਿਟ ਕਾਰਡ, ਆਂਸਰ ਕੀ, ਨਤੀਜੇ",
    "PDFs": "PDFs",
    "Blog": "ਬਲੌਗ",
    "Topper's Diary": "ਟੌਪਰ ਦੀ ਡਾਇਰੀ",
    "How I got Rank 2 in Punjab Police SI": "ਪੰਜਾਬ ਪੁਲਿਸ SI ਵਿੱਚ ਮੇਰਾ ਰੈਂਕ 2 ਕਿਵੇਂ ਆਇਆ",
    "Real routine, real mistakes, real marks: 613 in the first attempt, 713 in the next.": "ਅਸਲੀ ਰੁਟੀਨ, ਅਸਲੀ ਗਲਤੀਆਂ, ਅਸਲੀ ਨੰਬਰ: ਪਹਿਲੀ ਵਾਰ 613, ਅਗਲੀ ਵਾਰ 713।",
    "Read the full diary": "ਪੂਰੀ ਡਾਇਰੀ ਪੜ੍ਹੋ",
    "From 613 to 713: my full SI plan": "613 ਤੋਂ 713: ਮੇਰੀ ਪੂਰੀ SI ਸਟ੍ਰੈਟਜੀ",
    "Routine, revision, PYQs and mocks in one place.": "ਰੁਟੀਨ, ਰਿਵੀਜ਼ਨ, PYQ ਅਤੇ ਮੌਕ, ਸਭ ਇੱਕ ਥਾਂ।",
    "How many hours I studied daily": "ਮੈਂ ਰੋਜ਼ ਕਿੰਨੇ ਘੰਟੇ ਪੜ੍ਹਦਾ ਸੀ",
    "My exact timetable: six 1.5-hour shifts a day.": "ਮੇਰਾ ਪੂਰਾ ਟਾਈਮ-ਟੇਬਲ: ਰੋਜ਼ 1.5 ਘੰਟੇ ਦੀਆਂ 6 ਸ਼ਿਫਟਾਂ।",
    "Previous papers added 100 marks": "ਪੁਰਾਣੇ ਪੇਪਰਾਂ ਨੇ 100 ਨੰਬਰ ਵਧਾਏ",
    "What I did in the last 3 months before the exam.": "ਪੇਪਰ ਤੋਂ ਪਹਿਲਾਂ ਆਖਰੀ 3 ਮਹੀਨਿਆਂ ਵਿੱਚ ਮੈਂ ਕੀ ਕੀਤਾ।",
    "Forget what you study? Try 1-7-30": "ਪੜ੍ਹਿਆ ਭੁੱਲ ਜਾਂਦਾ ਹੈ? 1-7-30 ਅਪਣਾਓ",
    "The revision rule behind my Rank 2.": "ਉਹ ਰਿਵੀਜ਼ਨ ਨਿਯਮ ਜਿਸ ਨਾਲ ਰੈਂਕ 2 ਆਇਆ।",
    "Stop reading daily current affairs": "ਡੇਲੀ ਕਰੰਟ ਅਫੇਅਰਜ਼ ਪੜ੍ਹਨਾ ਬੰਦ ਕਰੋ",
    "The monthly magazine method, revised 4-5 times.": "ਮੰਥਲੀ ਮੈਗਜ਼ੀਨ ਵਾਲਾ ਤਰੀਕਾ, 4-5 ਵਾਰ ਰਿਵੀਜ਼ਨ।",
    "9 mistakes that cost you marks": "9 ਗਲਤੀਆਂ ਜੋ ਨੰਬਰ ਕੱਟਦੀਆਂ ਨੇ",
    "And what to do instead of each one.": "ਅਤੇ ਹਰ ਇੱਕ ਦੀ ਥਾਂ ਕੀ ਕਰੀਏ।",
    "Read →": "ਪੜ੍ਹੋ →",
    "News": "ਖ਼ਬਰਾਂ",
    "Announcements": "ਘੋਸ਼ਣਾਵਾਂ",
    /* Phase 4 collections */
    "Subject Guides": "ਵਿਸ਼ਾ ਗਾਈਡਾਂ",
    "Topic Guides": "ਟਾਪਿਕ ਗਾਈਡਾਂ",
    "Daily Practice": "ਰੋਜ਼ਾਨਾ ਅਭਿਆਸ",
    "Success Stories": "ਕਾਮਯਾਬੀ ਦੀਆਂ ਕਹਾਣੀਆਂ",
    "Books": "ਕਿਤਾਬਾਂ",
    "Archives": "ਆਰਕਾਈਵ",
    "Search notes, expected MCQs, subjects…": "ਨੋਟ, ਸੰਭਾਵਿਤ MCQs, ਵਿਸ਼ੇ ਖੋਜੋ…",
    "Search": "ਖੋਜੋ",

    /* --- the ten-item top nav -------------------------------------------- */
    "Rank 2 Blueprint": "ਰੈਂਕ 2 ਬਲੂਪ੍ਰਿੰਟ",
    "Previous Year Papers": "ਪਿਛਲੇ ਸਾਲਾਂ ਦੇ ਪੇਪਰ",
    "Live Guidance": "ਲਾਈਵ ਗਾਈਡੈਂਸ",
    "Full Tests": "ਫੁਲ ਟੈਸਟ",
    "By subject": "ਵਿਸ਼ੇ ਅਨੁਸਾਰ",
    "Study material": "ਅਧਿਐਨ ਸਮੱਗਰੀ",
    "Test types": "ਟੈਸਟ ਦੀਆਂ ਕਿਸਮਾਂ",
    "Tests": "ਟੈਸਟ",

    /* --- footer ---------------------------------------------------------- */
    "Company": "ਕੰਪਨੀ",
    "All Subjects": "ਸਾਰੇ ਵਿਸ਼ੇ",
    "Previous Year Questions": "ਪਿਛਲੇ ਸਾਲਾਂ ਦੇ ਸਵਾਲ",
    "Expected MCQs": "ਸੰਭਾਵਿਤ MCQs",
    "Privacy Policy": "ਪਰਾਈਵੇਸੀ ਨੀਤੀ",
    "Terms of Use": "ਵਰਤੋਂ ਦੀਆਂ ਸ਼ਰਤਾਂ",
    "Disclaimer": "ਬੇਦਾਅਵਾ",
    "Editorial Policy": "ਸੰਪਾਦਕੀ ਨੀਤੀ",
    "Telegram": "ਟੈਲੀਗ੍ਰਾਮ",
    "WhatsApp": "ਵਟਸਐਪ",
    "Join thousands of aspirants preparing together.":
      "ਇੱਕੋਜਿਹੇ ਹਜ਼ਾਰਾਂ ਅਸਪਿਰੈਂਟਾਂ ਨਾਲ ਮਿਲ ਕੇ ਤਿਆਰੀ ਕਰੋ।",
    "House of Aspirants Telegram Community":
      "House of Aspirants ਟੈਲੀਗ੍ਰਾਮ ਕਮਿਊਨਿਟੀ",
    "Study Material": "ਅਧਿਐਨ ਸਮੱਗਰੀ",
    "Current Affairs Magazine": "ਕਰੰਟ ਅਫੇਅਰਜ਼ ਮੈਗਜ਼ੀਨ",
    "Personal Notes": "ਨਿੱਜੀ ਨੋਟਾਂ",
    "Weekly Live Guidance": "ਹਫ਼ਤਾਵਾਰੀ ਲਾਈਵ ਮਾਰਗਦਰਸ਼ਨ",
    "Recruitment Updates": "ਭਰਤੀ ਅਪਡੇਟ",
    "Daily Expected MCQs": "ਰੋਜ਼ਾਨਾ ਸੰਭਾਵਿਤ MCQs",
    "Book Recommendations": "ਕਿਤਾਬਾਂ ਦੀਆਂ ਸਿਫਾਰਸ਼ਾਂ",
    "House of Aspirants is dedicated to helping Punjab aspirants prepare confidently with high-quality bilingual learning resources in Punjabi and English.":
      "House of Aspirants ਪੰਜਾਬ ਦੇ ਅਸਪਿਰੈਂਟਾਂ ਨੂੰ ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਗੁਣਵੱਤਾ ਵਾਲੀ ਅਧਿਐਨ ਸਮੱਗਰੀ ਨਾਲ ਭਰੋਸੇ ਨਾਲ ਤਿਆਰੀ ਕਰਨ ਵਿੱਚ ਮਦਦ ਕਰਨ ਲਈ ਸਮਰਪਿਤ ਹੈ।",

    /* --- homepage -------------------------------------------------------- */
    "Quick Start": "ਤੁਰੰਤ ਸ਼ੁਰੂਆਤ",
    "What do you want to do?": "ਤੁਸੀਂ ਕੀ ਕਰਨਾ ਚਾਹੁੰਦੇ ਹੋ?",
    "In short": "ਸੰਖੇਪ ਵਿੱਚ",
    "Exam Coverage": "ਪ੍ਰੀਖਿਆ ਕਵਰੇਜ",
    "Built for Punjab's competitive exams":
      "ਪੰਜਾਬ ਦੀਆਂ ਮੁਕਾਬਲਾ ਪ੍ਰੀਖਿਆਵਾਂ ਲਈ ਬਣਾਇਆ ਗਿਆ",
    "Choose a subject, master a topic": "ਵਿਸ਼ਾ ਚੁਣੋ, ਟੌਪਿਕ ਮਾਸਟਰ ਕਰੋ",
    "Freshly published practice sets": "ਨਵੇਂ ਪ੍ਰਕਾਸ਼ਿਤ ਅਭਿਆਸ ਸੈੱਟ",
    "Chapter notes by subject": "ਵਿਸ਼ੇ ਅਨੁਸਾਰ ਅਧਿਆਇ ਦੇ ਨੋਟਸ",
    "Learn from Someone Who Cleared the Exam":
      "ਉਸ ਵਿਅਕਤੀ ਤੋਂ ਸਿੱਖੋ ਜਿਸਨੇ ਪ੍ਰੀਖਿਆ ਪਾਸ ਕੀਤੀ",
    "Everything you get after joining": "ਸ਼ਾਮਲ ਹੋਣ ਉੱਤੇ ਕੀ ਕੁਝ ਮਿਲਦਾ ਹੈ",
    "The engine, by the numbers": "ਅੰਕੜਿਆਂ ਵਿੱਚ ਇੰਜਣ",
    "Frequently asked questions": "ਅਕਸਰ ਪੁੱਛੇ ਜਾਣ ਵਾਲੇ ਸਵਾਲ",
    "Pick a subject, choose a topic, start practising.":
      "ਵਿਸ਼ਾ ਚੁਣੋ, ਟੌਪਿਕ ਚੁਣੋ, ਅਭਿਆਸ ਸ਼ੁਰੂ ਕਰੋ।",
    "A fresh mixed challenge every single day.":
      "ਹਰ ਰੋਜ਼ ਨਵੀਂ ਮਿਕਸਡ ਚੁਣੌਤੀ।",
    "Chapter-wise notes in Punjabi and English.":
      "ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਅਧਿਆਇ-ਵਾਰ ਨੋਟਸ।",
    "See how your scores rank against other aspirants.":
      "ਵੇਖੋ ਤੁਹਾਡੇ ਸਕੋਰ ਹੋਰ ਅਸਪਿਰੈਂਟਾਂ ਨਾਲ ਕਿੱਥੇ ਹਨ।",
    "Daily MCQs, PDFs, current affairs and recruitment alerts.":
      "ਰੋਜ਼ਾਨਾ MCQs, PDF, ਕਰੰਟ ਅਫੇਅਰਜ਼ ਅਤੇ ਭਰਤੀ ਅਪਡੇਟ।",
    "Choose a topic →": "ਟੌਪਿਕ ਚੁਣੋ →",
    "Play today's →": "ਅੱਜ ਦਾ ਖੇਡੋ →",
    "Read notes →": "ਨੋਟ ਪੜ੍ਹੋ →",
    "View ranks →": "ਰੈਂਕ ਵੇਖੋ →",
    "Join the community →": "ਕਮਿਊਨਿਟੀ ਵਿੱਚ ਸ਼ਾਮਲ ਹੋਵੋ →",
    "All Punjab exams →": "ਸਾਰੀਆਂ ਪੰਜਾਬ ਪ੍ਰੀਖਿਆਵਾਂ →",
    "MCQ practice written for the posts these papers actually recruit.":
      "ਉਹਨਾਂ ਅਸਾਮਲਿਆਂ ਲਈ ਲਿਖੀ MCQ ਅਭਿਆਸ, ਜਿਨ੍ਹਾਂ ਲਈ ਇਹ ਪੇਪਰ ਭਰਤੀ ਕਰਦੇ ਹਨ।",
    "Start Learning in Punjabi Today": "ਅੱਜ ਹੀ ਪੰਜਾਬੀ ਵਿੱਚ ਸਿੱਖਣਾ ਸ਼ੁਰੂ ਕਰੋ",
    "Study Smart. Learn in Punjabi.": "ਹੋਸ਼ਿਆਰੀ ਨਾਲ ਪੜ੍ਹੋ। ਪੰਜਾਬੀ ਵਿੱਚ ਸਿੱਖੋ।",
    "Practice Exam-Level MCQs in Punjabi & English":
      "ਪ੍ਰੀਖਿਆ ਪੱਧਰ ਦੇ MCQ ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਕਰੋ",

    /* --- homepage: philosophy, feature cards, trust --------------------- */
    "Learn in Punjabi. Compete Everywhere.":
      "ਪੰਜਾਬੀ ਵਿੱਚ ਸਿੱਖੋ। ਹਰ ਜਗ੍ਹਾ ਮੁਕਾਬਲਾ ਕਰੋ।",
    "Every translated set sits beside its English twin — same questions, same order.":
      "ਹਰ ਅਨੁਵਾਦ ਕੀਤਾ ਸੈੱਟ ਆਪਣੇ ਅੰਗਰੇਜ਼ੀ ਜੋੜੀ ਦੇ ਨਾਲ ਹੁੰਦਾ ਹੈ — ਉਹੀ ਸਵਾਲ, ਉਹੀ ਕ੍ਰਮ।",
    "Switch mid-set: question number, answers, marks and score all stay put.":
      "ਸੈੱਟ ਵਿੱਚ ਹੀ ਭਾਸ਼ਾ ਬਦਲੋ: ਸਵਾਲ ਨੰਬਰ, ਜਵਾਬ, ਨਿਸ਼ਾਨ ਅਤੇ ਸਕੋਰ ਠੀਕ ਉਸੇ ਥਾਂ ਰਹਿੰਦੇ ਹਨ।",
    "A badge tells you what is genuinely in Punjabi before you open a set.":
      "ਬੈਜ ਤੁਹਾਨੂੰ ਖੋਲ੍ਹਣ ਤੋਂ ਪਹਿਲਾਂ ਦੱਸਦਾ ਹੈ ਕਿ ਪੰਜਾਬੀ ਵਿੱਚ ਕੀ ਅਸਲ ਵਿੱਚ ਮੌਜੂਦ ਹੈ।",
    "Start in Punjabi →": "ਪੰਜਾਬੀ ਵਿੱਚ ਸ਼ੁਰੂ ਕਰੋ →",
    "Practice in English →": "ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਅਭਿਆਸ ਕਰੋ →",
    "Start Daily Expected MCQs": "ਰੋਜ਼ਾਨਾ ਸੰਭਾਵਿਤ MCQs ਸ਼ੁਰੂ ਕਰੋ",
    "Learning Features": "ਅਧਿਐਨ ਵਿਸ਼ੇਸ਼ਤਾਵਾਂ",
    "Premium MCQs in Punjabi and English":
      "ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਪ੍ਰੀਮੀਅਮ MCQs",
    "MCQs in Punjabi & English": "ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ MCQs",
    "Study Notes in Punjabi & English": "ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਅਧਿਐਨ ਨੋਟਾਂ",
    "Current Affairs in Punjabi & English": "ਪੰਜਾਬੀ ਅਤੇ ਅੰਗਰੇਜ਼ੀ ਵਿੱਚ ਕਰੰਟ ਅਫੇਅਰਜ਼",
    "Daily Expected MCQ Practice": "ਰੋਜ਼ਾਨਾ ਸੰਭਾਵਿਤ MCQs ਅਭਿਆਸ",
    "Punjab Police Exam Preparation": "ਪੰਜਾਬ ਪੁਲਿਸ ਪ੍ਰੀਖਿਆ ਦੀ ਤਿਆਰੀ",
    "PSSSB & PPSC Preparation": "PSSSB ਅਤੇ PPSC ਦੀ ਤਿਆਰੀ",
    "Why Punjabi": "ਪੰਜਾਬੀ ਕਿਉਂ",
    "Why Punjab aspirants prefer learning concepts in Punjabi":
      "ਪੰਜਾਬ ਦੇ ਅਸਪਿਰੈਂਟ ਪੰਜਾਬੀ ਵਿੱਚ ਸਿੱਖਣ ਨੂੰ ਕਿਉਂ ਤਰਜੀਹ ਦਿੰਦੇ ਹਨ",
    "No sign-up, and no advertising": "ਬਿਨਾਂ ਸਾਈਨ-ਅੱਪ, ਅਤੇ ਬਿਨਾਂ ਵਿਗਿਆਪਨ",
    "Both languages, honestly labelled": "ਦੋਵਾਂ ਭਾਸ਼ਾਵਾਂ, ਇਮਾਨਦਾਰ ਲੇਬਲ",
    "Written by someone who cleared it": "ਉਸ ਵਿਅਕਤੀ ਵੱਲੋਂ ਲਿਖਿਆ ਜਿਸਨੇ ਪਾਸ ਕੀਤਾ",
    "Built for the phone in your pocket": "ਤੁਹਾਡੀ ਜੇਬ ਦੇ ਫ਼ੋਨ ਲਈ ਬਣਾਇਆ ਗਿਆ",
    /* --- header mega menus ---------------------------------------------- */
    "Read by topic": "ਵਿਸ਼ੇ ਅਨੁਸਾਰ ਪੜ੍ਹੋ",
    "Start here": "ਇੱਥੋਂ ਸ਼ੁਰੂ ਕਰੋ",
    "My journey to SI Rank 2": "SI ਰੈਂਕ 2 ਤੱਕ ਮੇਰਾ ਸਫ਼ਰ",
    "How I prepared, what worked, and what I would change.":
      "ਮੈਂ ਕਿਵੇਂ ਤਿਆਰੀ ਕੀਤੀ, ਕੀ ਕੰਮ ਆਇਆ ਅਤੇ ਅੱਜ ਕੀ ਬਦਲਾਂਗਾ।",
    "Exam strategy, PYQs and mock tests": "ਪ੍ਰੀਖਿਆ ਰਣਨੀਤੀ, PYQs ਅਤੇ ਮੌਕ ਟੈਸਟ",
    "Current affairs": "ਕਰੰਟ ਅਫੇਅਰਜ਼",
    "Study routine, timetable and revision": "ਪੜ੍ਹਾਈ ਦੀ ਰੁਟੀਨ, ਟਾਈਮ-ਟੇਬਲ ਅਤੇ ਦੁਹਰਾਈ",
    "Fitness, diet and sleep": "ਫਿਟਨੈੱਸ, ਖੁਰਾਕ ਅਤੇ ਨੀਂਦ",
    "Motivation and mindset": "ਪ੍ਰੇਰਨਾ ਅਤੇ ਸੋਚ",
    "Family, career choices and Plan B": "ਪਰਿਵਾਰ, ਕਰੀਅਰ ਦੀ ਚੋਣ ਅਤੇ ਪਲੈਨ B",
    "Books and money": "ਕਿਤਾਬਾਂ ਅਤੇ ਪੈਸਾ",
    "All diary posts": "ਡਾਇਰੀ ਦੀਆਂ ਸਾਰੀਆਂ ਪੋਸਟਾਂ",
    "General Knowledge topics": "ਜਨਰਲ ਨਾਲੇਜ ਦੇ ਵਿਸ਼ੇ",
    "All exams": "ਸਾਰੀਆਂ ਪ੍ਰੀਖਿਆਵਾਂ",
    "View all": "ਸਾਰੇ ਵੇਖੋ",
    "All previous year papers": "ਪਿਛਲੇ ਸਾਲਾਂ ਦੇ ਸਾਰੇ ਪੇਪਰ",
    "Punjab Police": "ਪੰਜਾਬ ਪੁਲਿਸ",
    "Teaching": "ਅਧਿਆਪਨ",
    "Other exams": "ਹੋਰ ਪ੍ਰੀਖਿਆਵਾਂ",
    "Punjabi qualifying paper": "ਪੰਜਾਬੀ ਯੋਗਤਾ ਪੇਪਰ",
    "papers": "ਪੇਪਰ",
    "Polity": "ਰਾਜਨੀਤੀ",
    "History": "ਇਤਿਹਾਸ",
    "Economy": "ਅਰਥਸ਼ਾਸਤਰ",
    "Indian Polity": "ਭਾਰਤੀ ਰਾਜਨੀਤੀ",
    "Indian Economy": "ਭਾਰਤੀ ਅਰਥਸ਼ਾਸਤਰ",
    "Modern History": "ਆਧੁਨਿਕ ਇਤਿਹਾਸ",
    "History of Punjab": "ਪੰਜਾਬ ਦਾ ਇਤਿਹਾਸ",
    "Culture of Punjab": "ਪੰਜਾਬ ਦਾ ਸੱਭਿਆਚਾਰ",
    "Geography of Punjab": "ਪੰਜਾਬ ਦਾ ਭੂਗੋਲ",
    "Economy of Punjab": "ਪੰਜਾਬ ਦੀ ਅਰਥਵਿਵਸਥਾ",
  };

  /** The language a page is pinned to by its URL, or "". Topic quizzes carry
      it as <html data-page-lang> (written by the build on /quiz-* and
      /pa/quiz-*, or by quiz.html's head script from ?lang=); everywhere else
      the reader's saved choice decides. */
  function pageLang() {
    const v = document.documentElement.getAttribute("data-page-lang");
    return v === "en" || v === "pa" ? v : "";
  }

  function getLang() {
    return pageLang() || (db.get(LANG_KEY) === "en" ? "en" : "pa"); // Punjabi is the default
  }

  /** Open this page in `lang`: its hreflang twin when it has one (or the
      twin named by <meta name="hoa-twin-xx"> - a study page whose other
      language has no notes yet, so no hreflang), else the same URL with
      ?lang=. Every other query parameter (utm_* included) is kept;
      listeners of `hoa:lang-nav` may set url.hash (quiz.js adds #q=N). */
  function gotoLang(lang) {
    const sp = new URLSearchParams(location.search);
    const alt = /** @type {HTMLLinkElement | null} */ (
      document.querySelector(`link[rel="alternate"][hreflang="${lang}"]`)
    );
    const twin = /** @type {HTMLMetaElement | null} */ (
      document.querySelector(`meta[name="hoa-twin-${lang}"]`)
    );
    const url = new URL(location.href);
    if (alt || twin) {
      sp.delete("lang");
      // same origin, also on localhost
      url.pathname = alt ? new URL(alt.href).pathname : twin.content;
    } else {
      sp.set("lang", lang);
    }
    url.search = sp.toString();
    url.hash = "";
    document.dispatchEvent(new CustomEvent("hoa:lang-nav", { detail: { url, lang } }));
    location.assign(url.href);
  }

  /** Swap every [data-i18n] node between English and Punjabi. */
  function applyLang() {
    const lang = getLang();

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      if (el.children.length) return; // nested markup - never wipe it
      const src = el.getAttribute("data-i18n");
      const punjabi = lang === "pa" ? I18N[src] : "";
      const out = punjabi || src;
      if (el.textContent !== out) el.textContent = out;
      if (punjabi) el.setAttribute("lang", "pa");
      else el.removeAttribute("lang");
    });

    document.querySelectorAll("[data-i18n-ph]").forEach((el) => {
      const src = el.getAttribute("data-i18n-ph");
      const punjabi = lang === "pa" ? I18N[src] : "";
      const out = punjabi || src;
      if (el.getAttribute("placeholder") !== out) el.setAttribute("placeholder", out);
      if (punjabi) el.setAttribute("lang", "pa");
      else el.removeAttribute("lang");
    });

    document.querySelectorAll("[data-lang-btn]").forEach((b) => {
      const on = b.getAttribute("data-lang-btn") === lang;
      b.setAttribute("aria-pressed", String(on));
      b.classList.toggle("is-on", on);
    });

    document.documentElement.setAttribute("data-lang", lang);
    // Pages that render their own copy listen for this (quiz.js, home.js).
    document.dispatchEvent(new CustomEvent("hoa:lang", { detail: { lang } }));
  }

  /* The MCQ hub's "English | ਪੰਜਾਬੀ" choice ([data-lang-pick] links to the
     two editions). Picking one remembers it (db wraps storage in try/catch);
     on the next visit the remembered edition is highlighted. It only ever
     highlights: the page never redirects on it, so both editions stay
     crawlable at their own URLs. */
  function initLangPick() {
    const picks = document.querySelectorAll("[data-lang-pick]");
    if (!picks.length) return;
    const saved = db.get(LANG_KEY);
    const here = pageLang();
    picks.forEach((a) => {
      const l = a.getAttribute("data-lang-pick");
      a.classList.toggle("is-preferred", l === saved);
      if (l === here) a.setAttribute("aria-current", "page");
      a.addEventListener("click", () => db.set(LANG_KEY, l));
    });
  }

  function initLang() {
    initLangPick();
    applyLang();
    document.addEventListener("click", (e) => {
      const btn = /** @type {Element | null} */ (e.target).closest("[data-lang-btn]");
      if (!btn) return;
      const next = btn.getAttribute("data-lang-btn") === "en" ? "en" : "pa";
      if (next === getLang()) return;
      db.set(LANG_KEY, next);
      // A page pinned to a language switches by URL, so each language keeps
      // its own address to share, bookmark and rank.
      if (pageLang()) return gotoLang(next);
      applyLang();
    });
    // Restored from the back/forward cache: the DOM is ours again.
    window.addEventListener("pageshow", applyLang);
  }

  /* ============================================ 3b. SHARED PAGE CHROME ====
   * One source of truth for <header>, mobile drawer, search modal and footer.
   * Pages just render <div data-site-header></div> / <div data-site-footer></div>,
   * so navigation edits happen in exactly one file.
   * ======================================================================= */
  /** Clean, indexable URL of a subject or category hub: its generated landing
   *  page (subject.landing / category.landing in data/index.json, written by
   *  scripts/build_landing_pages.py). Internal links go there rather than to
   *  a query-string view, so every link Google follows lands on the URL it
   *  indexes. No landing page yet → the MCQs page.
   *  @param {{id: string, landing?: string}} subj
   *  @param {{id: string, landing?: string}} [cat] */
  function hubHref(subj, cat) {
    const landing = cat ? cat.landing : subj.landing;
    if (landing) return landing.replace(/^\//, "");
    // An empty category has no page: its subject's page stands in.
    return cat ? hubHref(subj) : "practice";
  }

  /** Where a link to one MCQ set goes: its static quiz page (quiz-<s>-<t>,
   *  the canonical URL, same quiz engine) when the build made one, in the
   *  reader's language when that edition exists; otherwise the quiz app view.
   *  @param {{id: string}} subj
   *  @param {{id: string, landing?: string, category?: string, variants?: any}} t */
  function quizHref(subj, t) {
    const usePa = getLang() === "pa" && !!(t.variants || {}).pa;
    if (t.landing && /^\/quiz-/.test(t.landing)) {
      return `${usePa ? "pa/" : ""}${t.landing.replace(/^\//, "")}`;
    }
    return `quiz.html?subject=${encodeURIComponent(subj.id)}&topic=${encodeURIComponent(t.id)}` +
      (t.category ? `&category=${encodeURIComponent(t.category)}` : "") +
      (usePa ? "&lang=pa" : "");
  }

  const SUBJECT_LINKS = [
    ["gk", "🏛️", "General Knowledge"],
    ["quant", "➗", "Quantitative Aptitude"],
    ["reasoning", "🧠", "Reasoning"],
    ["punjabi", "ਸ", "Punjabi"],
    ["english", "Aa", "English"],
    ["computer", "💻", "Computer"],
    ["current-affairs", "📰", "Current Affairs"],
  ];

  /* ONE HOME FOR CURRENT AFFAIRS ------------------------------------------
    * Study is the academic shelf: General Knowledge, Quantitative Aptitude,
    * Reasoning, Punjabi, English, Computer and nothing else. Current Affairs
    * has exactly one home — the Current Affairs door in the top navigation —
    * so it is filtered out of the two places that are specifically STUDY's
    * subject trees (the header's Study column and the drawer's Study group).
    * The Practice dropdown and the footer's Subjects column are the quiz
    * system, not the shelf, so they keep the full SUBJECT_LINKS list, and the
    * footer's Study column keeps its index link to current-affairs.html. */
  /* Current Affairs now lives in Study's "By subject" column (last row),
   * labelled "Monthly Current Affairs" and opening its hub, which carries the
   * month-by-month editions. It no longer has a separate top-level door. */
  /* Topper's Diary menu: the topic sections of blogs.html, in its order.
     Each id is a section anchor there (id="topic-<id>"). The first one is
     the menu's "Start here" card, so the list itself starts at the second. */
  const DIARY_TOPICS = [
    ["story", "🏁", "My journey to SI Rank 2"],
    ["strategy", "🎯", "Exam strategy, PYQs and mock tests"],
    ["current-affairs", "📰", "Current affairs"],
    ["routine", "⏰", "Study routine, timetable and revision"],
    ["health", "💪", "Fitness, diet and sleep"],
    ["mindset", "🔥", "Motivation and mindset"],
    ["family-career", "🧭", "Family, career choices and Plan B"],
    ["books-money", "📚", "Books and money"],
  ];

  const STUDY_SUBJECT_LINKS = SUBJECT_LINKS.map(([id, icon, name]) =>
    id === "current-affairs" ? [id, icon, "Monthly Current Affairs"] : [id, icon, name]);
  const studySubjectHref = (id) =>
    id === "current-affairs" ? "current-affairs" : studyHref(id);

  /* NAVIGATION DE-DUPLICATION ---------------------------------------------
   * The Study shelf (header), the drawer's Study group and the footer's Study
   * column are rewritten from the content pipeline on every build, so they
   * carry every published collection — including the practice and books hubs.
   * Those now have exactly one home: Practice for Expected MCQs, Mock Tests,
   * Previous Year Questions and Revision Tests, and the Books link for the
   * book shelf. Drop them from the shelf so no destination appears twice in
   * the navigation. Only the generated blocks are touched; the hand-authored
   * Practice menu is marked and left alone. */
  const SHELF_DEMOTED = [
    "practice.html",
    "pyq.html",
  ];
  /* SYSTEM SEPARATION -------------------------------------------------------
   * The five systems each own a door now — Study, Practice, Previous Year
   * Papers, Books, Current Affairs — so the generated STUDY menu must not also
   * carry links belonging to those systems. Left in place, one destination
   * would sit in two places in the same header and two systems would be mixed
   * into one list. Dropped from the STUDY menu only: the footer keeps every one
   * of them, so nothing becomes unreachable and no link is orphaned. */
  const STUDY_MENU_DEMOTED = [
    "current-affairs.html", "recruitment.html", "blogs.html",
  ];
  const MENU_DEMOTED = SHELF_DEMOTED.concat(STUDY_MENU_DEMOTED);

  function demoteShelfLinks(root) {
    if (!root) return;
    const drop = (scope, list) => {
      if (!scope) return;
      scope.querySelectorAll("a").forEach((a) => {
        if (a.classList.contains("mm-practice")) return;
        // Subject rows (By subject) are never demoted: Monthly Current
        // Affairs lives there on purpose.
        if (a.hasAttribute("data-nav-study")) return;
        const href = (a.getAttribute("href") || "").split("?")[0]
          .replace(/^\.?\//, "").replace(/\.html$/, "");
        if (list.some((f) => f.replace(/\.html$/, "") === href)) a.remove();
      });
    };
    /* Menus get the full list. */
    drop(root.querySelector(".main-nav .nav-cols"), MENU_DEMOTED);
    drop(root.querySelector("[data-mm-study]"), MENU_DEMOTED);
    // The footer's Study column is the site's complete index rather than a
    // menu, so it only loses the three shelf duplicates. Match the column on
    // its data-i18n key, never on its rendered text: the i18n pass may already
    // have re-labelled it by the time this runs.
    root.querySelectorAll('.footer-col h2[data-i18n="Study"]').forEach((h2) => {
      drop(h2.parentElement, SHELF_DEMOTED);
    });
    /* ONE DESTINATION PER MENU, enforced rather than hoped for. The header
       nav and the drawer are each assembled from several independent sources —
       hand-written entries, the pipeline's HOA-NAV blocks and the dynamic
       subject appender — so a link can legitimately arrive twice. Fold each
       menu down to its first occurrence, keyed on the resolved destination,
       and the "every feature exists exactly once" rule holds even if a future
       build adds a hub to a block that already carries it. The footer is left
       alone: it is an index, not a menu, and repeats none of these anyway. */
    [".main-nav", ".mobile-menu"].forEach((sel) => {
      const scope = root.querySelector(sel);
      if (!scope) return;
      const seen = Object.create(null);
      scope.querySelectorAll("a[href]").forEach((a) => {
        // "More" repeats the last three items on purpose: only one of the two
        // is ever shown (fitNav).
        if (a.closest(".nav-overflow")) return;
        // Local pages fold to their bare filename so a query string cannot
        // smuggle a second copy past the key; external URLs key on themselves.
        const raw = a.getAttribute("href") || "";
        const key = /^(?:\.\/|[a-z][a-z0-9.-]*)(?:\.html)?(?=[?#]|$)/.test(raw)
          ? raw.split("?")[0]
          : raw;
        if (seen[key]) a.remove();
        else seen[key] = 1;
      });
    });
  }

  function renderChrome() {
    const head = document.querySelector("[data-site-header]");
    if (head) {
      head.innerHTML = HEADER_HTML();
      /* Punjabi pages under /pa/ carry <base href="/"> so this shared chrome
         resolves from the site root; an in-page anchor must name its page. */
      const skip = head.querySelector(".skip-link");
      if (skip && document.querySelector("base")) {
        skip.setAttribute("href", `${location.pathname}#main`);
      }
    }
    const foot = document.querySelector("[data-site-footer]");
    if (foot) foot.innerHTML = FOOTER_HTML();
    demoteShelfLinks(head);
    demoteShelfLinks(foot);
    if (head) fillMegaMenus(head);
  }

  /* HEADER MEGA MENUS ---------------------------------------------------------
   * Exams, Previous Year Papers and the two General Knowledge columns are
   * read from the data the builds already write, so a new exam page, paper or
   * GK chapter appears in the menu on its own. Each column is painted again
   * when the reader switches language in place (hoa:lang). A failed fetch
   * leaves the panel with its static "all" link, which still works. */
  function fillMegaMenus(/** @type {Element} */ head) {
    const tr = (/** @type {string} */ en) =>
      (getLang() === "pa" && /** @type {Record<string,string>} */ (I18N)[en]) || en;
    const noHtml = (/** @type {string} */ f) => String(f || "").replace(/\.html$/, "").replace(/\/index$/, "");
    const getJson = (/** @type {string} */ url) =>
      fetch(url, { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    /** @param {string} title @param {Array<{href:string,label:string,cnt?:any}>} items
        @param {{href:string,label:string}|null} more */
    const column = (title, items, more) =>
      `<div class="nav-col"><span class="nav-col-head">${esc(title)}</span>` +
      items.map((it) =>
        `<a href="${esc(it.href)}"><span class="nav-item-label">${esc(it.label)}</span>` +
        (it.cnt ? `<span class="cnt">${esc(String(it.cnt))}</span>` : "") + `</a>`).join("") +
      (more ? `<a class="nav-more" href="${esc(more.href)}">${esc(more.label)} →</a>` : "") +
      `</div>`;
    /** Replace a panel's columns, keeping its static foot link. */
    const paintPanel = (/** @type {Element} */ panel, /** @type {string} */ html) => {
      panel.querySelectorAll(":scope > .nav-col").forEach((c) => c.remove());
      panel.insertAdjacentHTML("afterbegin", html);
    };

    const BOARDS = [
      ["punjab-police", "Punjab Police"],
      ["psssb", "PSSSB"],
      ["ppsc", "PPSC"],
      ["teaching", "Teaching"],
      ["other", "Other exams"],
    ];
    /* The PSSSB list runs to forty-odd posts: the menu shows the ones most
       aspirants sit, and a link to the full board list on exams.html. */
    const PSSSB_FIRST = [
      "psssb-clerk", "punjab-patwari", "psssb-excise-inspector", "psssb-senior-assistant",
      "psssb-jail-warder", "psssb-forest-guard", "psssb-clerk-it", "psssb-vdo",
    ];
    const LIMIT = 8;
    const boardOf = (/** @type {string} */ slug) =>
      /^(punjab-police|chandigarh-police)/.test(slug) ? "punjab-police"
        : /^psssb-|^punjab-(patwari|panchayat)/.test(slug) ? "psssb"
        : /^ppsc-|^punjab-(pcs|naib)/.test(slug) ? "ppsc"
        : /^(pstet|punjab-ett|punjab-master)/.test(slug) ? "teaching"
        : "other";
    const firstOrder = (/** @type {string} */ slug) => {
      const i = PSSSB_FIRST.indexOf(slug);
      return i < 0 ? 99 : i;
    };

    const examPanel = head.querySelector("[data-exam-menu]");
    const pyqPanel = head.querySelector("[data-pyq-menu]");
    const hubsP = getJson("data/exam-hubs.json");

    if (examPanel) hubsP.then((d) => {
      const exams = (d && Array.isArray(d.exams)) ? d.exams : [];
      if (!exams.length) return;
      const paint = () => {
        const pa = getLang() === "pa";
        const cols = BOARDS.map(([board, title]) => {
          let rows = exams.filter((e) => (board === "other" ? !["punjab-police", "psssb", "ppsc", "teaching"].includes(e.board) : e.board === board));
          if (board === "psssb") rows = rows.slice().sort((x, y) => firstOrder(x.slug) - firstOrder(y.slug));
          const shown = rows.slice(0, LIMIT).map((e) => ({
            href: noHtml(pa && e.filePa ? e.filePa : e.file),
            label: pa && e.namePa ? e.namePa : e.name,
          }));
          const more = rows.length > LIMIT
            ? { href: `exams#board-${board}`, label: `${tr("View all")} (${rows.length})` } : null;
          return { title: tr(title), shown, more };
        }).filter((c) => c.shown.length);
        // Teaching and Other are short: they share the fourth column.
        const html = cols.map((c) => column(c.title, c.shown, c.more));
        const tail = cols.length > 4 ? html.splice(3).join("").replace(/<\/div><div class="nav-col">/g, "") : "";
        paintPanel(examPanel, html.join("") + tail);
      };
      paint();
      document.addEventListener("hoa:lang", paint);
    });

    if (pyqPanel) Promise.all([getJson("data/pyq-manifest.json"), hubsP]).then(([d, h]) => {
      const exams = (d && Array.isArray(d.exams)) ? d.exams.filter((e) => Number(e.count) > 0) : [];
      if (!exams.length) return;
      const hubName = new Map(((h && h.exams) || []).map((e) => [e.slug, e]));
      const paint = () => {
        const pa = getLang() === "pa";
        const label = (/** @type {any} */ e) => {
          const hub = hubName.get(e.slug) || hubName.get(e.exam);
          if (hub) return pa && hub.namePa ? hub.namePa : hub.name;
          return String(e.title || e.slug).replace(/\s*(Previous Year Papers?|Papers?)(\s*&\s*Syllabus)?$/i, "");
        };
        const cols = BOARDS.map(([board, title]) => {
          const rows = exams.filter((e) => boardOf(e.slug) === board)
            .sort((x, y) => Number(y.count) - Number(x.count));
          const shown = rows.slice(0, LIMIT).map((e) => ({
            href: `pyq/${e.slug}`, label: label(e), cnt: e.count,
          }));
          if (board === "psssb") shown.push({ href: "pyq/psssb-punjabi-qualifying-paper", label: tr("Punjabi qualifying paper"), cnt: "" });
          const more = rows.length > LIMIT ? { href: "pyq", label: `${tr("View all")} (${rows.length})` } : null;
          return { title: tr(title), shown, more };
        }).filter((c) => c.shown.length);
        const html = cols.map((c) => column(c.title, c.shown, c.more));
        const tail = cols.length > 4 ? html.splice(3).join("").replace(/<\/div><div class="nav-col">/g, "") : "";
        paintPanel(pyqPanel, html.join("") + tail);
      };
      paint();
      document.addEventListener("hoa:lang", paint);
    });

    /* GK FLYOUT. The GK topics are not a standing column: they open beside
       the "General Knowledge" row of By subject while the pointer (or
       keyboard focus) is on that row or on the flyout itself, and close as
       soon as it rests on another subject or leaves the panel. */
    const wireGkFlyout = (/** @type {Element} */ flyEl) => {
      const fly = /** @type {HTMLElement} */ (flyEl);
      const panel = /** @type {HTMLElement | null} */ (fly.parentElement);
      const list = panel && /** @type {HTMLElement | null} */ (panel.querySelector("[data-subject-list]"));
      const row = list && /** @type {HTMLElement | null} */ (list.querySelector('a[data-nav-study="gk"], a[data-nav="gk"]'));
      if (!panel || !list || !row) return;
      row.classList.add("nav-has-sub");
      row.setAttribute("aria-haspopup", "true");
      if (!row.querySelector(".nav-sub-caret")) {
        row.insertAdjacentHTML("beforeend", '<span class="nav-sub-caret" aria-hidden="true">›</span>');
      }
      if (panel.dataset.gkWired) return;
      panel.dataset.gkWired = "1";
      const show = (/** @type {boolean} */ open) => {
        if (open) {
          fly.style.left = `${list.offsetLeft + list.offsetWidth}px`;
          fly.style.top = `${Math.max(0, row.offsetTop - 14)}px`;
        }
        fly.classList.toggle("is-open", open);
        row.classList.toggle("is-active", open);
        row.setAttribute("aria-expanded", String(open));
      };
      const track = (/** @type {Event} */ e) => {
        const t = /** @type {Element} */ (e.target);
        if (row.contains(t)) show(true);
        else if (!fly.contains(t) && t.closest("a")) show(false);
      };
      panel.addEventListener("mouseover", track);
      panel.addEventListener("focusin", track);
      panel.addEventListener("mouseleave", () => show(false));
      panel.closest("[data-nav-drop]")?.addEventListener("mouseleave", () => show(false));
    };

    /* General Knowledge, one level deeper. Study: the GK chapters' own
       shelves (rows the GK hierarchy claims in study-manifest.json). MCQs: the
       GK categories that hold at least one quiz (data/index.json). */
    const studyGk = head.querySelector('[data-gk-menu="study"]');
    if (studyGk) loadStudySubjects().then((rows) => {
      const subs = (rows || []).filter((r) => r && r.hidden && Number(r.count) > 0 && r.pages);
      if (!subs.length) return;
      const paint = () => {
        const lang = getLang() === "pa" ? "pa" : "en";
        studyGk.querySelectorAll("a").forEach((a) => a.remove());
        studyGk.insertAdjacentHTML("beforeend", subs.map((r) =>
          `<a href="${esc(noHtml(r.pages[lang] || r.pages.en))}"><span class="nav-ico" aria-hidden="true">${esc(r.icon || "📚")}</span> <span class="nav-item-label">${esc(tr(r.name))}</span><span class="cnt">${esc(String(r.count))}</span></a>`).join(""));
        studyGk.removeAttribute("hidden");
        wireGkFlyout(studyGk);
      };
      paint();
      document.addEventListener("hoa:lang", paint);
    });
    const mcqGk = head.querySelector('[data-gk-menu="mcq"]');
    if (mcqGk) loadIndex().then((idx) => {
      const gk = (idx.subjects || []).find((x) => x.id === "gk");
      const cats = ((gk && gk.categories) || [])
        .map((c) => ({ c, n: (c.topics || []).filter((t) => t.available !== false && Number(t.count) > 0).length }))
        .filter((x) => x.n > 0);
      if (!gk || !cats.length) return;
      const paint = () => {
        mcqGk.querySelectorAll("a").forEach((a) => a.remove());
        mcqGk.insertAdjacentHTML("beforeend", cats.map(({ c, n }) =>
          `<a href="${esc(hubHref(gk, c))}"><span class="nav-item-label">${esc(tr(c.name))}</span><span class="cnt">${n}</span></a>`).join(""));
        mcqGk.removeAttribute("hidden");
        wireGkFlyout(mcqGk);
      };
      paint();
      document.addEventListener("hoa:lang", paint);
    });
  }

  /* THIN ANNOUNCEMENT RAIL — the credibility line sits above the sticky header
     on every page. It scrolls away with the page, so --header-h (and every
     scroll-padding / sticky offset derived from it) stays exactly what it was. */
  const HEADER_HTML = () => `
  <a class="skip-link" href="#main">Skip to content</a>
  <div class="ann-bar">
    <div class="container ann-inner">
      <span class="ann-item"><span class="ann-ico" aria-hidden="true">🏆</span><span class="ann-full">Prepared by </span>Punjab Police SI Rank 2 (713/800 Marks)</span>
      <span class="ann-item"><span class="ann-ico" aria-hidden="true">📚</span> Study Material in Punjabi &amp; English</span>
      <a class="ann-item ann-live" data-live-headline href="https://t.me/HouseOfAspirant" target="_blank" rel="noopener"><span class="ann-dot" aria-hidden="true"></span><span data-live-text>LIVE doubt session every Sunday 8 PM</span><span class="ann-cta" data-live-cta>Join on Telegram →</span></a>
    </div>
  </div>
  <header class="site-header">
    <div class="container header-inner">
      <a class="brand" href="./" aria-label="House of Aspirants - go to home">
        <img class="brand-logo" src="assets/img/logo-sm.png" width="38" height="38" alt="House of Aspirants logo" title="House of Aspirants" decoding="async">
        <span class="brand-name"><span class="brand-top">House of</span> <span class="brand-main">Aspirants</span></span>
      </a>

      <!-- ONE ROW ON DESKTOP (owner's request, 26 Dec 2026): logo, menu,
           then the buttons on the right. When the full menu does not fit,
           fitNav() folds the last three items (.nav-tail) into "More".
           Below 1200px the drawer carries the whole menu. -->
      <nav class="main-nav" aria-label="Primary">
        <ul class="nav-list">
          <li><a class="nav-link" data-nav="home" href="./"><span data-i18n="Home">Home</span></a></li>

          <!-- STUDY — learning only. Column 1 is the subject tree opening the
               Study renderer; column 2 is the material the content build
               publishes. No question paper is reachable from this menu: that
               is what the Practice door next to it is for. -->
          <li class="nav-drop" data-nav-drop>
            <button class="nav-link nav-drop-btn" data-nav="notes" aria-haspopup="true" aria-expanded="false">
              <span data-i18n="Study">Study</span>
              <svg class="nav-caret" width="12" height="12" viewBox="0 0 24 24" fill="none"
                   stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
            </button>
            <div class="nav-drop-menu nav-cols nav-mega nav-mega-1 nav-has-flyout">
              <div class="nav-col" data-subject-list data-subject-base="study-">
                <span class="nav-col-head" data-i18n="By subject">By subject</span>
                ${STUDY_SUBJECT_LINKS.map(
                  ([id, icon, name]) =>
                    `<a data-nav-study="${id}" href="${studySubjectHref(id)}"><span class="nav-ico" aria-hidden="true">${icon}</span> <span data-i18n="${name}">${name}</span></a>`
                ).join("")}
              </div>
              <div class="nav-col nav-col-gk" data-gk-menu="study" hidden>
                <span class="nav-col-head" data-i18n="General Knowledge topics">General Knowledge topics</span>
              </div>
              <!-- The pipeline still writes its Study links between these
                   markers, but the owner keeps them out of the Study menu
                   (Topper's Diary has its own door; the footer indexes the
                   rest). A <template> is inert: its links never render and
                   the de-duplication below never sees them. -->
              <template data-study-material-col>
                <!-- HOA-NAV:menu -->
                <a data-nav="ca" href="current-affairs"><span data-i18n="Monthly Current Affairs">Monthly Current Affairs</span></a>
                <a data-nav="blogs" href="blogs"><span data-i18n="Topper's Diary">Topper's Diary</span></a>
                <!-- /HOA-NAV:menu -->
              </template>
            </div>
          </li>

          <!-- PRACTICE — the four things a student does AFTER studying, plus
               the three instruments that read the result. Sits immediately
               after Study so the header reads learning first, practice second.
               Hand-authored, so it is deliberately outside the HOA-NAV markers
               the content build rewrites. -->
          <li class="nav-drop" data-nav-drop>
            <button class="nav-link nav-drop-btn" data-nav="practice" aria-haspopup="true" aria-expanded="false">
              <span data-i18n="MCQs">MCQs</span>
              <svg class="nav-caret" width="12" height="12" viewBox="0 0 24 24" fill="none"
                   stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
            </button>
            <div class="nav-drop-menu nav-cols nav-practice nav-mega nav-mega-2 nav-has-flyout">
              <div class="nav-col" data-subject-list>
                <span class="nav-col-head" data-i18n="By subject">By subject</span>
                ${SUBJECT_LINKS.map(
                  ([id, icon, name]) =>
                    `<a data-nav="${id}" href="subject-${id}"><span class="nav-ico" aria-hidden="true">${icon}</span> <span data-i18n="${name}">${name}</span></a>`
                ).join("")}
              </div>
              <div class="nav-col nav-col-gk" data-gk-menu="mcq" hidden>
                <span class="nav-col-head" data-i18n="General Knowledge topics">General Knowledge topics</span>
              </div>
              <div class="nav-col">
                <span class="nav-col-head" data-i18n="Tests">Tests</span>
                <a href="quiz?mode=daily"><span class="nav-ico" aria-hidden="true">⚡</span> <span data-i18n="Daily Expected MCQs">Daily Expected MCQs</span></a>
                <a href="bookmarks"><span class="nav-ico" aria-hidden="true">🔖</span> <span data-i18n="Bookmarks">Bookmarks</span></a>
                <a data-nav="progress" href="progress"><span class="nav-ico" aria-hidden="true">📈</span> <span data-i18n="My Progress">My Progress</span></a>
                <a href="leaderboard"><span class="nav-ico" aria-hidden="true">🏆</span> <span data-i18n="Leaderboard">Leaderboard</span></a>
              </div>
            </div>
          </li>

          <!-- THE REMAINING SYSTEMS. Each gets exactly one entry at the top
               level — no destination appears in this list twice, and none of
               them is nested under Study or Practice. Mock Tests and
               Exam Pattern & Syllabus sit here at the top level (not in the
               Practice / Study dropdowns) so they are one click away. -->
          <li><a class="nav-link" data-nav="mock" href="mock"><span data-i18n="Mock Tests">Mock Tests</span></a></li>
          <li class="nav-drop" data-nav-drop>
            <button class="nav-link nav-drop-btn" data-nav="pyq" aria-haspopup="true" aria-expanded="false">
              <span data-i18n="Previous Year Papers">Previous Year Papers</span>
              <svg class="nav-caret" width="12" height="12" viewBox="0 0 24 24" fill="none"
                   stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
            </button>
            <div class="nav-drop-menu nav-mega nav-mega-4" data-pyq-menu>
              <a class="nav-mega-foot" data-nav="pyq" href="pyq"><span data-i18n="All previous year papers">All previous year papers</span> →</a>
            </div>
          </li>
          <!-- EXAMS and PREVIOUS YEAR PAPERS open a board-by-board panel.
               The columns are filled from data/exam-hubs.json and
               data/pyq-manifest.json (fillExamMenus), so a new exam page or
               paper shows up here without touching this file. The "all"
               link at the foot is static and works before the fetch lands. -->
          <li class="nav-drop" data-nav-drop>
            <button class="nav-link nav-drop-btn" data-nav="strategy" aria-haspopup="true" aria-expanded="false">
              <span data-i18n="Exams">Exams</span>
              <svg class="nav-caret" width="12" height="12" viewBox="0 0 24 24" fill="none"
                   stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
            </button>
            <div class="nav-drop-menu nav-mega nav-mega-4" data-exam-menu>
              <a class="nav-mega-foot" data-nav="strategy" href="exams"><span data-i18n="All exams">All exams</span> →</a>
            </div>
          </li>
          <!-- RECRUITMENT is a top level item of its own (owner's request,
               21 Dec 2026), so the content build leaves it out of the Study
               dropdown and the drawer list (TOP_LEVEL_HUBS). -->
          <li class="nav-drop" data-nav-drop>
            <button class="nav-link nav-drop-btn" data-nav="recruitment" aria-haspopup="true" aria-expanded="false">
              <span data-i18n="Recruitment">Recruitment</span>
              <svg class="nav-caret" width="12" height="12" viewBox="0 0 24 24" fill="none"
                   stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
            </button>
            <!-- HOA-NAV:recruit -->
            <div class="nav-drop-menu nav-mega nav-mega-2">
            <div class="nav-col"><span class="nav-col-head" data-i18n="By level">By level</span><a href="recruitment/central/"><span class="nav-ico" aria-hidden="true">🏛️</span> <span data-i18n="Central Government Jobs">Central Government Jobs</span></a><a href="recruitment/punjab/"><span class="nav-ico" aria-hidden="true">🌾</span> <span data-i18n="Punjab Government Jobs">Punjab Government Jobs</span></a><a href="recruitment/other-states/"><span class="nav-ico" aria-hidden="true">🗺️</span> <span data-i18n="Other States Government Jobs">Other States Government Jobs</span></a></div>
            <div class="nav-col"><span class="nav-col-head" data-i18n="Latest recruitments">Latest recruitments</span><a href="recruit-jkssb-sub-inspector-2026">JKSSB Sub Inspector 2026: 274 Posts in J&amp;K Police</a><a href="recruit-indian-navy-ssc-officer-jan-2028">Indian Navy SSC Officer Jan 2028: 270 Posts, Apply Online</a><a href="recruit-sebi-grade-a-officer-2026">SEBI Grade A 2026: 184 Officer Posts, Eligibility, Date</a><a href="recruit-crpf-paramedical-staff-2027">CRPF Paramedical Staff 2027: 502 Posts, Age, Apply Dates</a><a href="recruit-pspcl-clerk-2026">PSPCL Clerk Recruitment 2026: 450 Posts, Apply Online</a></div>
            <a class="nav-mega-foot" data-nav="recruitment" href="recruitment"><span data-i18n="All recruitments">All recruitments</span> →</a>
            </div>
            <!-- /HOA-NAV:recruit -->
          </li>
          <!-- Topper's Diary: first-hand SI Rank 2 preparation posts (content/blogs),
               promoted out of the Study menu to its own top-level door. -->
          <li class="nav-drop nav-tail" data-nav-drop>
            <button class="nav-link nav-drop-btn" data-nav="blogs" aria-haspopup="true" aria-expanded="false">
              <span data-i18n="Topper's Diary">Topper's Diary</span>
              <svg class="nav-caret" width="12" height="12" viewBox="0 0 24 24" fill="none"
                   stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
            </button>
            <div class="nav-drop-menu nav-mega nav-mega-2">
              <div class="nav-col">
                <span class="nav-col-head" data-i18n="Read by topic">Read by topic</span>
                ${DIARY_TOPICS.slice(1).map(
                  ([id, icon, name]) =>
                    `<a href="blogs#topic-${id}"><span class="nav-ico" aria-hidden="true">${icon}</span> <span data-i18n="${name}">${name}</span></a>`
                ).join("")}
              </div>
              <div class="nav-col">
                <span class="nav-col-head" data-i18n="Start here">Start here</span>
                <a class="nav-feature" href="blogs#topic-story">
                  <span class="nav-feature-ico" aria-hidden="true">🏁</span>
                  <span class="nav-feature-title" data-i18n="My journey to SI Rank 2">My journey to SI Rank 2</span>
                  <span class="nav-feature-text" data-i18n="How I prepared, what worked, and what I would change.">How I prepared, what worked, and what I would change.</span>
                </a>
              </div>
              <a class="nav-mega-foot" data-nav="blogs" href="blogs"><span data-i18n="All diary posts">All diary posts</span> →</a>
            </div>
          </li>
          <li class="nav-tail"><a class="nav-link" data-nav="rank-2-blueprint" href="rank-2-blueprint"><span data-i18n="Rank 2 Blueprint">Rank 2 Blueprint</span></a></li>
          <li class="nav-tail"><a class="nav-link" data-nav="about" href="about"><span data-i18n="About">About</span></a></li>
          <li class="nav-drop nav-overflow" data-nav-drop>
            <button class="nav-link nav-drop-btn" aria-haspopup="true" aria-expanded="false">
              <span data-i18n="More">More</span>
              <svg class="nav-caret" width="12" height="12" viewBox="0 0 24 24" fill="none"
                   stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
            </button>
            <div class="nav-drop-menu">
              <a data-nav="blogs" href="blogs"><span class="nav-ico" aria-hidden="true">📔</span> <span data-i18n="Topper's Diary">Topper's Diary</span></a>
              <a data-nav="rank-2-blueprint" href="rank-2-blueprint"><span class="nav-ico" aria-hidden="true">🏅</span> <span data-i18n="Rank 2 Blueprint">Rank 2 Blueprint</span></a>
              <a data-nav="about" href="about"><span class="nav-ico" aria-hidden="true">ℹ️</span> <span data-i18n="About">About</span></a>
            </div>
          </li>
        </ul>
      </nav>

      <div class="header-actions">
        <button class="icon-btn" data-action="open-search" aria-label="Search (Ctrl+K)"><svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20.5 20.5 16 16"/></svg></button>
        <button class="icon-btn" data-action="toggle-theme" aria-label="Toggle dark mode">
          <svg class="ico ico-moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/></svg>
          <svg class="ico ico-sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.800 1.800M17.300 17.300l1.800 1.800M4.9 19.100l1.800-1.800M17.300 6.700l1.800-1.800"/></svg>
        </button>
        <!-- PUNJABI FIRST. ENGLISH ALWAYS AVAILABLE. Both languages are always
             one tap away and neither is ever presented as the fallback. -->
        <div class="lang-switch" role="group" aria-label="Interface language / ਇੰਟਰਫੇਸ ਭਾਸ਼ਾ">
          <button type="button" class="lang-btn" data-lang-btn="pa" lang="pa"
                  aria-pressed="true" title="ਪੰਜਾਬੀ ਵਿੱਚ ਪੜ੍ਹੋ">
            <span class="lang-full">ਪੰਜਾਬੀ</span><span class="lang-short" aria-hidden="true">ਪੰ</span>
          </button>
          <button type="button" class="lang-btn" data-lang-btn="en" lang="en"
                  aria-pressed="false" title="Read in English">
            <span class="lang-full">English</span><span class="lang-short" aria-hidden="true">EN</span>
          </button>
        </div>
        <!-- Phones carry Telegram in the bottom bar + drawer instead. -->
        <a class="btn btn-sm btn-telegram hide-sm" href="https://t.me/HouseOfAspirant" target="_blank" rel="noopener" aria-label="Telegram"><span aria-hidden="true">✈</span> <span class="tg-word">Telegram</span></a>
        <a class="icon-btn auth-chip hidden" id="authChip" href="progress" title="Your account" aria-label="Your account">
          <span class="auth-chip-face" id="authChipFace">?</span>
        </a>
        <button class="icon-btn menu-toggle" data-action="open-menu" aria-label="Open menu" aria-expanded="false"><svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
      </div>
    </div>
  </header>

  <div class="mobile-menu" id="mobileMenu">
    <div class="mm-head">
      <span class="mm-title"><img class="mm-logo" src="assets/img/logo-sm.png" width="26" height="26" alt="" decoding="async"> House of Aspirants</span>
      <div class="mm-head-actions">
        <div class="lang-switch" role="group" aria-label="Interface language / ਇੰਟਰਫੇਸ ਭਾਸ਼ਾ">
          <button type="button" class="lang-btn" data-lang-btn="pa" lang="pa"
                  aria-pressed="true" title="ਪੰਜਾਬੀ ਵਿੱਚ ਪੜ੍ਹੋ">
            <span class="lang-full">ਪੰਜਾਬੀ</span><span class="lang-short" aria-hidden="true">ਪੰ</span>
          </button>
          <button type="button" class="lang-btn" data-lang-btn="en" lang="en"
                  aria-pressed="false" title="Read in English">
            <span class="lang-full">English</span><span class="lang-short" aria-hidden="true">EN</span>
          </button>
        </div>
        <button class="icon-btn" data-action="close-menu" aria-label="Close menu">✕</button>
      </div>
    </div>
    <a class="mm-link" data-nav="home" href="./"><span aria-hidden="true">🏠</span> <span data-i18n="Home">Home</span></a>
    <a class="mm-link" data-nav="mock" href="mock"><span aria-hidden="true">🧪</span> <span data-i18n="Mock Tests">Mock Tests</span></a>
    <a class="mm-link" data-nav="strategy" href="exams"><span aria-hidden="true">🎯</span> <span data-i18n="Exams">Exams</span></a>
    <a class="mm-link" data-nav="recruitment" href="recruitment"><span aria-hidden="true">📋</span> <span data-i18n="Recruitment">Recruitment</span></a>
    <a class="mm-link" data-nav="blogs" href="blogs"><span aria-hidden="true">📔</span> <span data-i18n="Topper's Diary">Topper's Diary</span></a>
    <a class="mm-link" data-nav="rank-2-blueprint" href="rank-2-blueprint"><span aria-hidden="true">🏅</span> <span data-i18n="Rank 2 Blueprint">Rank 2 Blueprint</span></a>

    <!-- The drawer mirrors the header exactly: same ten items, same order,
         same two subject trees. Study's tree opens the Study renderer and
         Practice's opens the question tree, so the two doors stay separate
         here too. Subjects are inline rather than one tap deeper because the
         whole point of this menu is reaching content in three taps. -->
    <p class="mm-group" data-i18n="Study">Study</p>
    <div data-subject-list data-subject-base="study-">
      ${STUDY_SUBJECT_LINKS.map(
        ([id, icon, name]) =>
          `<a class="mm-link" data-nav-study="${id}" href="${studySubjectHref(id)}"><span class="mm-emoji">${icon}</span> <span data-i18n="${name}">${name}</span></a>`
      ).join("")}
    </div>
    <div data-mm-study>
      <!-- HOA-NAV:drawer -->
      <a class="mm-link" data-nav="ca" href="current-affairs"><span class="mm-emoji">🗞️</span> <span data-i18n="Monthly Current Affairs">Monthly Current Affairs</span></a>
      <!-- /HOA-NAV:drawer -->
    </div>

    <p class="mm-group" data-i18n="MCQs">MCQs</p>
    <div data-subject-list>
      ${SUBJECT_LINKS.map(
        ([id, icon, name]) =>
          `<a class="mm-link" data-nav="${id}" href="subject-${id}"><span class="mm-emoji">${icon}</span> ${name}</a>`
      ).join("")}
    </div>
    <a class="mm-link mm-practice" href="progress"><span class="mm-emoji">📈</span> <span data-i18n="My Progress">My Progress</span></a>

    <!-- The other three systems, each once. -->
    <p class="mm-group" data-i18n="More">More</p>
    <a class="mm-link" data-nav="pyq" href="pyq"><span class="mm-emoji">📜</span> <span data-i18n="Previous Year Papers">Previous Year Papers</span></a>
    <a class="mm-link" data-nav="ca" href="current-affairs"><span class="mm-emoji">🗞️</span> <span data-i18n="Current Affairs">Current Affairs</span></a>
    <a class="mm-link" data-nav="about" href="about"><span class="mm-emoji">🧑‍🏫</span> <span data-i18n="Meet Your Mentor">Meet Your Mentor</span></a>

    <p class="mm-group" data-i18n="Updates">Updates</p>
    <a class="mm-link" href="https://instagram.com/si.gurpreetsingh.pp" target="_blank" rel="noopener"><span class="mm-emoji">📸</span> <span data-i18n="Instagram">Instagram</span></a>
    <button class="mm-link" data-action="toggle-theme"><span data-theme-icon>🌙</span> <span data-i18n="Toggle theme">Toggle theme</span></button>
    <a class="mm-link mm-tg" href="https://t.me/HouseOfAspirant" target="_blank" rel="noopener"><span aria-hidden="true">✈</span> <span data-i18n="Join Telegram">Join Telegram</span></a>
  </div>

  <div class="search-overlay hidden" id="searchOverlay" role="dialog" aria-label="Search">
    <div class="search-panel">
      <div class="search-box">
        <span aria-hidden="true">🔍</span>
        <input id="searchInput" type="search" placeholder="Search notes, expected MCQs, subjects…"
               data-i18n-ph="Search notes, expected MCQs, subjects…"
               autocomplete="off" aria-label="Search notes, expected MCQs and subjects">
        <span class="kbd">Ctrl K</span>
        <button class="icon-btn" data-action="close-search" aria-label="Close search">✕</button>
      </div>
      <div class="search-results" id="searchResults"></div>
    </div>
  </div>`;

  const FOOTER_HTML = () => `
  <footer class="site-footer">
    <div class="container">
      <div class="footer-tg">
        <div class="footer-tg-copy">
          <h2 data-i18n="Join thousands of aspirants preparing together.">Join thousands of aspirants preparing together.</h2>
          <p data-i18n="House of Aspirants Telegram Community">House of Aspirants Telegram Community</p>
        </div>
        <ul class="footer-tg-list">
          <li data-i18n="Study Material">Study Material</li>
          <li data-i18n="Current Affairs Magazine">Current Affairs Magazine</li>
          <li data-i18n="Personal Notes">Personal Notes</li>
          <li data-i18n="Weekly Live Guidance">Weekly Live Guidance</li>
          <li data-i18n="Recruitment Updates">Recruitment Updates</li>
          <li data-i18n="Daily Expected MCQs">Daily Expected MCQs</li>
          <li data-i18n="Book Recommendations">Book Recommendations</li>
        </ul>
        <a class="btn btn-telegram" href="https://t.me/HouseOfAspirant" target="_blank" rel="noopener"><span aria-hidden="true">📲</span> <span data-i18n="Join Telegram">Join Telegram</span></a>
      </div>

      <div class="footer-grid">
        <div class="footer-brand">
          <a class="brand" href="./">
            <img class="brand-logo" src="assets/img/logo-sm.png" width="38" height="38" alt="" title="House of Aspirants" loading="lazy" decoding="async">
            <span class="brand-name"><span class="brand-top">House of</span> <span class="brand-main">Aspirants</span></span>
          </a>
          <!-- Brief item 9: the standing brand statement, in both languages. -->
          <p class="footer-stand"
             data-i18n="House of Aspirants is dedicated to helping Punjab aspirants prepare confidently with high-quality bilingual learning resources in Punjabi and English.">House of Aspirants is dedicated to helping Punjab aspirants prepare confidently with high-quality bilingual learning resources in Punjabi and English.</p>
          <p>Free study notes, expected MCQs,
             mock tests and current affairs for Punjab Police, PSSSB and Punjab
             Government aspirants, in Punjabi and English.</p>
          <div class="social-row">
            <a class="social-link" href="https://t.me/HouseOfAspirant" target="_blank" rel="noopener"><span aria-hidden="true">✈</span> <span data-i18n="Telegram">Telegram</span></a>
            <a class="social-link" href="https://instagram.com/si.gurpreetsingh.pp" target="_blank" rel="noopener">📸 Instagram</a>
            <a class="social-link" href="https://www.youtube.com/@SIGurpreetSingh" target="_blank" rel="noopener">▶ YouTube</a>
            <a class="social-link" href="https://whatsapp.com/channel/0029Vb8qSi76GcGHeywAS63Q" target="_blank" rel="noopener"><span aria-hidden="true">💬</span> <span data-i18n="WhatsApp">WhatsApp</span></a>
          </div>
        </div>

        <div class="footer-col">
          <h2 data-i18n="MCQs &amp; Tests">MCQs &amp; Tests</h2>
          <a href="quiz?mode=daily" data-i18n="Daily Expected MCQs">Daily Expected MCQs</a>
          <a href="practice" data-i18n="Expected MCQs">Expected MCQs</a>
          <a href="mock" data-i18n="Mock Tests">Mock Tests</a>
          <a href="pyq" data-i18n="Previous Year Questions">Previous Year Questions</a>
          <a href="bookmarks" data-i18n="Bookmarks">Bookmarks</a>
          <a href="progress" data-i18n="My Progress">My Progress</a>
          <a href="leaderboard" data-i18n="Leaderboard">Leaderboard</a>
        </div>

        <div class="footer-col">
          <h2 data-i18n="Subjects">Subjects</h2>
          <a data-i18n="All Subjects" href="./#subjects">All Subjects</a>
          ${SUBJECT_LINKS.map(
            ([id, , name]) => `<a href="subject-${id}">${name}</a>`
          ).join("")}
        </div>

        <div class="footer-col">
          <h2 data-i18n="Study">Study</h2>
          <a href="study" data-i18n="Study Notes">Study Notes</a>
          <!-- HOA-NAV:footer -->
          <a href="current-affairs" data-i18n="Monthly Current Affairs">Monthly Current Affairs</a>
          <a href="exams" data-i18n="Exams">Exams</a>
          <a href="recruitment" data-i18n="Recruitment">Recruitment</a>
          <a href="blogs" data-i18n="Topper's Diary">Topper's Diary</a>
          <a href="search" data-i18n="Search">Search</a>
          <a href="author-gurpreet-singh" data-i18n="Gurpreet Singh">Gurpreet Singh</a>
          <!-- /HOA-NAV:footer -->
          <a href="rank-2-blueprint" data-i18n="Rank 2 Blueprint">Rank 2 Blueprint</a>
        </div>

        <div class="footer-col">
          <h2 data-i18n="Company">Company</h2>
          <a href="about" data-i18n="About">About</a>
          <a href="faq" data-i18n="FAQ &amp; Help">FAQ &amp; Help</a>
          <a href="contact" data-i18n="Contact">Contact</a>
          <a href="https://t.me/HouseOfAspirant" target="_blank" rel="noopener" data-i18n="Join Telegram">Join Telegram</a>
          <a href="privacy" data-i18n="Privacy Policy">Privacy Policy</a>
          <a href="terms" data-i18n="Terms of Use">Terms of Use</a>
          <a href="disclaimer" data-i18n="Disclaimer">Disclaimer</a>
          <a href="editorial-policy" data-i18n="Editorial Policy">Editorial Policy</a>
        </div>
      </div>

      <div class="footer-bottom">
        <span>© <span data-year>2026</span> House of Aspirants. All rights reserved.</span>
        <nav aria-label="Legal">
          <a href="privacy">Privacy</a>
          <a href="terms">Terms</a>
          <a href="disclaimer">Disclaimer</a>
          <a href="contact">Contact</a>
        </nav>
      </div>
    </div>
  </footer>

  <button class="icon-btn to-top" id="toTop" aria-label="Back to top">⬆</button>

  <!-- THUMB-HEIGHT NAVIGATION — the five actions students actually take.
       Rendered only below 900px (.mobile-nav); the desktop nav takes over. -->
  <nav class="mobile-nav" aria-label="Quick navigation">
    <ul>
      <li><a class="mn-link" data-nav="home" href="./">
        <span class="mn-ico" aria-hidden="true">🏠</span><span data-i18n="Home">Home</span></a></li>
      <li><a class="mn-link" data-mn="mcq" href="practice#subjects">
        <span class="mn-ico" aria-hidden="true">🧠</span><span data-i18n="MCQs">MCQs</span></a></li>
      <li><a class="mn-link" data-mn="notes" href="study">
        <span class="mn-ico" aria-hidden="true">📖</span><span data-i18n="Notes">Notes</span></a></li>
      <li><a class="mn-link" data-nav="leaderboard" href="leaderboard">
        <span class="mn-ico" aria-hidden="true">🏆</span><span data-i18n="Leaderboard">Leaderboard</span></a></li>
      <li><a class="mn-link mn-tg" href="https://t.me/HouseOfAspirant" target="_blank" rel="noopener">
        <span class="mn-ico" aria-hidden="true">✈</span><span data-i18n="Telegram">Telegram</span></a></li>
    </ul>
  </nav>

  <div class="toast-wrap"></div>`;

  /* ==================================================== 4. NAVIGATION ===== */
  function initNav() {
    const body = document.body;
    const page = body.dataset.page || "";

    // --- Desktop dropdowns (Study, MCQs) ----------------------------------
    // Every [data-nav-drop] is wired the same way. With a mouse, resting the
    // pointer on the menu opens it and moving away closes it after a short
    // grace period (so the diagonal trip into the panel never drops it).
    // Click still opens it for touch and keyboard; a click outside closes,
    // Escape closes - one handler each, so every dropdown behaves the same.
    const canHover = window.matchMedia("(hover: hover) and (pointer: fine)");
    // Keep a wide panel inside the window: shift it left by its overflow. The
    // closed panels are fitted too, because an invisible box past the edge still
    // makes the page wider than the screen. offsetWidth ignores the closed
    // state's scale(), so both states give the same answer.
    const fitPanel = (/** @type {Element} */ drop) => {
      const panel = /** @type {HTMLElement | null} */ (drop.querySelector(".nav-drop-menu"));
      if (!panel) return;
      const over = drop.getBoundingClientRect().left + panel.offsetWidth
        - (document.documentElement.clientWidth - 12);
      panel.style.left = over > 0 ? `${-Math.ceil(over)}px` : "";
    };
    const fitPanels = () => document.querySelectorAll("[data-nav-drop]").forEach(fitPanel);
    // One row only: when the full menu runs past its space, its last three
    // items fold into "More". Measured, because the widths change with the
    // language, the web font and the account button.
    const nav = /** @type {HTMLElement | null} */ (document.querySelector(".main-nav"));
    const list = /** @type {HTMLElement | null} */ (document.querySelector(".nav-list"));
    const fitNav = () => {
      if (nav && list && nav.offsetWidth) {
        nav.classList.remove("is-folded");
        nav.classList.toggle("is-folded", list.offsetWidth > nav.clientWidth);
      }
      fitPanels();
    };
    fitNav();
    window.addEventListener("resize", fitNav, { passive: true });
    // The buttons also move when the web font arrives or the language changes.
    const navList = document.querySelector(".nav-list");
    if (navList && "ResizeObserver" in window) {
      const ro = new ResizeObserver(fitNav);
      ro.observe(navList);
      const actions = document.querySelector(".header-actions");
      if (actions) ro.observe(actions);
    }
    document.querySelectorAll("[data-nav-drop]").forEach((drop) => {
      const btn = drop.querySelector(".nav-drop-btn");
      if (!btn) return;
      /** @type {number | undefined} */
      let closeTimer;
      let byHover = false;
      const setOpen = (/** @type {boolean} */ open) => {
        drop.classList.toggle("open", open);
        btn.setAttribute("aria-expanded", String(open));
        if (!open) return;
        fitPanel(drop);
        // never leave a sibling menu open behind this one
        document.querySelectorAll("[data-nav-drop]").forEach((other) => {
          if (other !== drop) {
            other.classList.remove("open");
            other.querySelector(".nav-drop-btn")?.setAttribute("aria-expanded", "false");
          }
        });
      };
      drop.addEventListener("mouseenter", () => {
        if (!canHover.matches) return;
        clearTimeout(closeTimer);
        if (!drop.classList.contains("open")) { byHover = true; setOpen(true); }
      });
      drop.addEventListener("mouseleave", () => {
        if (!canHover.matches) return;
        clearTimeout(closeTimer);
        closeTimer = window.setTimeout(() => { byHover = false; setOpen(false); }, 180);
      });
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        // A click on a menu the pointer just opened keeps it open instead of
        // snapping it shut under the reader's cursor.
        if (byHover) { byHover = false; setOpen(true); return; }
        setOpen(!drop.classList.contains("open"));
      });
      document.addEventListener("click", (e) => {
        if (!drop.contains(/** @type {Node} */ (e.target))) {
          drop.classList.remove("open");
          btn.setAttribute("aria-expanded", "false");
        }
      });
      drop.addEventListener("keydown", (e) => {
        if (/** @type {KeyboardEvent} */ (e).key === "Escape") {
          drop.classList.remove("open");
          btn.setAttribute("aria-expanded", "false");
        }
      });
    });

    // --- Mobile drawer -----------------------------------------------------
    const drawer = document.getElementById("mobileMenu");
    const openBtn = document.querySelector("[data-action='open-menu']");
    const closeBtn = document.querySelector("[data-action='close-menu']");
    const setDrawer = (open) => {
      if (!drawer) return;
      drawer.classList.toggle("open", open);
      document.body.style.overflow = open ? "hidden" : "";
      openBtn?.setAttribute("aria-expanded", String(open));
    };
    openBtn?.addEventListener("click", () => setDrawer(true));
    closeBtn?.addEventListener("click", () => setDrawer(false));
    drawer?.addEventListener("click", (e) => {
      if (/** @type {Element} */ (e.target).closest("a")) setDrawer(false);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") setDrawer(false);
    });

    // --- Active state ------------------------------------------------------
    // Subject pages read ?subject=… so the right menu item highlights.
    const subjectId = page === "subject"
      ? new URLSearchParams(location.search).get("subject") || ""
      : "";
    if (subjectId) body.dataset.subject = subjectId;

    const mark = (el) => el && el.classList.add("is-active");
    // Highlight by page key (home, daily, mock…) and by subject key
    // (static subject links carry data-nav="gk" etc.).
    const keys = [page, subjectId].filter(Boolean);
    keys.forEach((k) =>
      document.querySelectorAll(`[data-nav="${k}"], [data-nav-subject="${k}"]`).forEach(mark)
    );
    // Bottom tab bar: "Subjects" is the MCQ side (practice.html → a subject
    // page → quiz), "Notes" is the reading side (study.html → notes and PDFs).
    const tab = ["practice", "quiz", "mock"].includes(page)
      ? "mcq"
      : ["study", "notes"].includes(page) || page.startsWith("material-")
        ? "notes" : "";
    if (tab) document.querySelectorAll(`.mobile-nav [data-mn="${tab}"]`).forEach(mark);

    // Append dynamically detected subjects (new folders in /questions) to every
    // subject tree. Study's tree and Practice's tree are the same subjects
    // under two different renderers, so the destination lives on the container
    // as data-subject-base instead of being assumed here. Static entries from
    // SUBJECT_LINKS are deduped by their href.
    //
    // Study's OWN tree is deliberately not filled in here: a subject exists in
    // Study because a folder holds material for it, and the number beside it is
    // how many files are in that folder. That list comes from
    // data/study-manifest.json in the block below, so the column can never
    // promise a subject the shelf does not have.
    loadIndex().then((idx) => {
      document.querySelectorAll("[data-subject-list]").forEach((list) => {
        const base = list.getAttribute("data-subject-base");
        // Study's tree is the shelf's (below), never the question tree's.
        if (base && /^study/.test(base)) return;
        const isMobile = !!list.closest(".mobile-menu");
        (idx.subjects || []).forEach((s) => {
          const href = base ? base + encodeURIComponent(s.id) : hubHref(s);
          if (list.querySelector(`a[href="${href}"]`)) return; // already static
          if (list.querySelector(`a[data-nav="${s.id}"]`)) return;
          const a = document.createElement("a");
          a.href = href;
          if (!isMobile) a.className = "nav-link";
          else a.className = "mm-link";
          a.dataset.navSubject = s.id;
          a.innerHTML = isMobile
            ? `<span class="mm-emoji">${s.icon}</span> ${esc(s.name)}`
            : `${s.icon} ${esc(s.name)} <span class="cnt">${
                s.topics.filter((t) => t.available).length || ""
              }</span>`;
          if (body.dataset.subject === s.id) a.classList.add("is-active");
          list.appendChild(a);
        });
      });
    });

    /* Study's subject tree: content/study-material/<subject>/ read back to the
     * menu, in the shelf's own order, with each folder's material count. Adding
     * a file adds a number; adding a folder adds a row. The seven subjects the
     * question tree also knows about are already in the column, so they are
     * re-ordered rather than duplicated, and nothing here is written by hand. */
    loadStudySubjects().then((allRows) => {
      /* A folder a hierarchy has claimed keeps its row in the manifest — a
       * folder keeps its own /study-<folder> page — but it
       * is not listed here: the group is the row the reader picks. Nothing
       * else about it changes, so an ungrouped subject is untouched. */
      const rows = (allRows || []).filter((r) => r && !r.hidden);
      if (!rows.length) return;
      const pos = new Map(rows.map((r, i) => [String(r.id), i]));
      /* One set of links, for the page's language: each opens that
       * edition (or the other one, when only it has notes - the build folds
       * the empty edition into it) and counts that edition's notes. Painted
       * again when the reader switches language in place (hoa:lang). */
      const paint = () => {
        const lang = getLang() === "pa" ? "pa" : "en";
        /** @param {any} r */
        const target = (r) => {
          const page = String((r.pages && r.pages[lang]) || "");
          const href = page ? page.replace(/\.html$/, "") : studyHref(String(r.id));
          const edition = href.startsWith("pa/") ? "pa" : "en";
          const count = r.counts ? Number(r.counts[edition]) : Number(r.count);
          return { href, count };
        };
        document
          .querySelectorAll('[data-subject-list][data-subject-base="study-"]')
          .forEach((list) => {
            const isMobile = !!list.closest(".mobile-menu");
            const inMenu = !!list.closest(".nav-drop-menu");
            rows.forEach((r) => {
              const { href, count } = target(r);
              let a = /** @type {HTMLAnchorElement | null} */ (
                list.querySelector(`a[data-nav-study="${CSS.escape(String(r.id))}"]`));
              if (a) a.setAttribute("href", href);
              if (!a) {
                a = document.createElement("a");
                a.href = href;
                if (isMobile) a.className = "mm-link";
                a.dataset.navStudy = String(r.id);
                a.innerHTML = isMobile
                  ? `<span class="mm-emoji">${esc(r.icon || "📚")}</span> ${esc(r.name)}`
                  : `${esc(r.icon || "📚")} ${esc(r.name)}`;
                list.appendChild(a);
              }
              // Only the desktop column has room for a count: `.cnt` is styled
              // to sit at the far right there, and a bare number in the mobile
              // drawer would just be noise between two tap targets.
              const cnt = a.querySelector(".cnt");
              if (cnt) cnt.remove();
              if (inMenu && count > 0) {
                a.insertAdjacentHTML(
                  "beforeend", ` <span class="cnt">${count}</span>`);
              }
            });
            // The column reads the way the shelf reads: manifest order, so the
            // menu and study.html agree on which subject comes first.
            (/** @type {HTMLAnchorElement[]} */ (
              [...list.querySelectorAll(":scope > a")]))
              .sort((x, y) => (pos.get(x.dataset.navStudy || "") ?? 999) -
                              (pos.get(y.dataset.navStudy || "") ?? 999))
              .forEach((a) => list.appendChild(a));
          });
      };
      paint();
      document.addEventListener("hoa:lang", paint);
    });

    // --- Footer / drawer year ---------------------------------------------
    document.querySelectorAll("[data-year]").forEach((el) => {
      el.textContent = String(new Date().getFullYear());
    });
  }

  /* ============================================== 5. INSTANT SEARCH ======= */

  /* ------------------------------------------------- search destinations -
   * Subjects, categories and question sets are derived from data/index.json,
   * and documents come from data/search-index.json — but nothing derives the
   * site's own sections. There is no subject called "Mock Tests" and no
   * topic called "Previous Year Questions", so a student searching for them
   * used to find nothing at all, and the search box pointed at four of the
   * platform's main destinations.
   *
   * One list, used by BOTH the Ctrl+K overlay and search.html, so the two
   * surfaces can never drift apart in what they call a section or where they
   * send you. An entry is skipped when a real subject, category or set
   * already owns the same name, so a hub can never shadow live content. */
  const SEARCH_DESTINATIONS = [
    { type: "hub", label: "Study Material",
      sub: "Chapter notes and PDFs, in Punjabi and English",
      href: "study.html", icon: "📝" },
    { type: "hub", label: "Expected MCQs",
      sub: "Topic-wise expected question sets",
      href: "practice.html", icon: "🎯" },
    { type: "hub", label: "Mock Tests",
      sub: "Full-length timed practice papers",
      href: "mock.html", icon: "⏱️" },
    { type: "hub", label: "Previous Year Questions",
      sub: "Solved papers by exam — Punjab Police, PSSSB, SSC",
      href: "pyq.html", icon: "📚" },
  ];

  /**
   * The Books shelf, as search rows.
   *
   * Read from data/books.json — the payload scripts/books_engine.py publishes
   * from content/books/*.json — which already carries `search`, the
   * pre-lowercased string the shelf matches on: title, author, publisher,
   * subject, keywords, topics, exams, language, difficulty and edition. It is
   * sw.js-precached, so the first search pays no extra request, and it is
   * fetched lazily: page load never waits for it.
   *
   * Resolves to `[]` on any failure so a missing shelf is simply "fewer
   * results" and the rest of the corpus still searches.
   *
   * @returns {Promise<Array<{type: string, label: string, sub: string,
   *                          href: string, icon: string, hay: string}>>}
   */
  function searchBooks() {
    return fetch("data/books.json")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => ((d && d.books) || []).map((b) => ({
        type: "book",
        label: String(b.title || ""),
        sub: [b.author, b.subjectLabel].filter(Boolean).join(" · "),
        href: String(b.file || `book-${b.id}.html`),
        icon: "📕",
        hay: String(b.search || b.title || ""),
      })))
      .catch(() => []);
  }

  /**
   * Everything structural search can reach — subjects, their categories,
   * their question sets, the books on the shelf and the hub destinations
   * above — as one flat list.
   *
   * Built in exactly one place so the overlay and search.html return the same
   * rows for the same query. Resolves rather than rejects: a missing or
   * malformed index must degrade to "fewer results", never to a broken page.
   *
   * @returns {Promise<Array<{type: string, label: string, sub: string,
   *                          href: string, icon?: string, count?: number,
   *                          hay?: string, inLang?: boolean}>>}
   */
  function searchEntries() {
    return loadIndex()
      .then((idx) => {
        const flat = [];
        (idx.subjects || []).forEach((s) => {
          flat.push({ type: "subject", label: s.name, sub: `${s.topics.length} topics`,
                      href: hubHref(s), icon: s.icon });
          const catNames = {};
          (s.categories || []).forEach((c) => {
            catNames[c.id] = c.name;
            flat.push({ type: "category", label: c.name, sub: s.name,
                        href: hubHref(s, c),
                        icon: c.icon || s.icon });
          });
          /* One row per set, never one per language: the row speaks the
             reader's current language, links to that edition when the set
             has it, and matches either title (Gurmukhi queries included). */
          const lang = getLang();
          s.topics.forEach((t) => {
            const v = t.variants || {};
            const pa = String((t.titles || {}).pa || "");
            const inPa = !!v.pa;
            const inEn = !!v.en || !inPa;
            const usePa = lang === "pa" && inPa;
            flat.push({
              type: "topic",
              label: usePa && pa ? pa.replace(/\bPart\s*(\d+)\s*$/, "ਭਾਗ $1") : t.name,
              sub: (t.category ? `${catNames[t.category] || t.category} · ${s.name}` : s.name) +
                ` · ${[inPa ? "ਪੰਜਾਬੀ" : "", inEn ? "English" : ""].filter(Boolean).join(" + ")}`,
              href: t.available
                ? quizHref(s, t)
                : hubHref(s, t.category ? (s.categories || []).find((c) => c.id === t.category) : undefined),
              icon: s.icon, count: t.count,
              hay: `${t.name} ${pa} ${s.name}`,
              // 1 = the set exists in the reader's language (listed first)
              inLang: lang === "pa" ? inPa : inEn,
            });
          });
        });
        const seen = new Set(flat.map((f) => String(f.label).toLowerCase()));
        SEARCH_DESTINATIONS.forEach((d) => {
          const key = d.label.toLowerCase();
          if (seen.has(key)) return;
          seen.add(key);
          flat.push(d);
        });
        /* Books last: they are content, so a subject or a section that shares
           their name still wins the slot *at that href*. Deduping on the
           destination rather than on the label is what keeps them findable -
           "Indian Polity" and "Quantitative Aptitude" are both book titles
           AND study topics, and a student searching an author must still reach
           the book. Each row carries its own `hay`, so an author, a publisher
           or an exam name finds the book too. */
        const seenHrefs = new Set(flat.map((f) => f.href));
        return searchBooks().then((rows) => {
          rows.forEach((r) => {
            if (!r.label || seenHrefs.has(r.href)) return;
            seenHrefs.add(r.href);
            flat.push(r);
          });
          return flat;
        });
      })
      .catch((err) => {
        console.warn("[HOA] search index unavailable:", err.message);
        return [];
      });
  }

  function initSearch() {
    const triggers = document.querySelectorAll("[data-action='open-search']");
    const overlay = document.getElementById("searchOverlay");
    if (!overlay) return;
    const input = /** @type {HTMLInputElement} */ (overlay.querySelector("#searchInput"));
    const results = overlay.querySelector("#searchResults");
    const close = () => {
      overlay.classList.add("hidden");
      document.body.style.overflow = "";
    };
    const open = () => {
      overlay.classList.remove("hidden");
      document.body.style.overflow = "hidden";
      setTimeout(() => input.focus(), 30);
    };
    triggers.forEach((t) => t.addEventListener("click", open));
    overlay.querySelector("[data-action='close-search']")?.addEventListener("click", close);
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) close();
    });
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        overlay.classList.contains("hidden") ? open() : close();
      }
      if (e.key === "/" && document.activeElement?.tagName !== "INPUT" &&
          document.activeElement?.tagName !== "TEXTAREA") {
        e.preventDefault();
        open();
      }
    });

    /* Subjects, categories, question sets and the hub destinations — shared
       with search.html so both surfaces return the same rows. */
    searchEntries().then((flat) => {
      /* Full-site corpus: every published document and study guide with its
         title, description, body, tags, subjects, exams and category. Fetched
         once, lazily, the first time search opens - page load never waits for
         it (Lighthouse stays untouched). */
      let corpus = null;
      const TYPE_LABEL = {
        notes: "Study note", "current-affairs": "Current affairs",
        magazine: "Magazine issue", strategy: "Exam guide",
        sessions: "Live session", recruitment: "Recruitment", blogs: "Topper's Diary",
        news: "News", announcements: "Announcement", guide: "Study guide",
        exam: "Exam", "personal-notes": "Personal note",
        "subject-guides": "Subject guide", "topic-guides": "Topic guide",
        "daily-practice": "Daily practice", "success-stories": "Success story",
        "book-recommendations": "Book recommendation",
      };
      const TYPE_ICON = {
        notes: "📝", "current-affairs": "🗞️", magazine: "📖", strategy: "🎯",
        sessions: "🎥", recruitment: "📋", blogs: "📔", news: "📰",
        announcements: "📣", guide: "📚", exam: "🎓",
        "personal-notes": "📓", "subject-guides": "📚", "topic-guides": "📑",
        "daily-practice": "✅", "success-stories": "🏆",
        "book-recommendations": "📕",
      };
      const loadDocs = () => (corpus ||= fetch("data/search-index.json")
        .then((r) => (r.ok ? r.json() : { items: [] }))
        .then((d) => (d.items || []).map((row) => {
          const subs = (row.s || []).join(" · ");
          /* Title, summary, keywords, exam tags, subject, category, author
             and body are all searchable (the Phase 4 search contract); the
             weight below decides which field a hit counts from. */
          const tags = [(row.g || []).join(" "), subs,
                        (row.e || []).join(" "), row.c || "",
                        (row.w || []).join(" "), row.a || "",
                        row.f || ""].join(" ");
          return {
            href: String(row.u || "").replace(/^\//, ""),
            label: row.t || "",
            lang: row.l || "en",
            icon: TYPE_ICON[row.k] || "📄",
            sub: [TYPE_LABEL[row.k] || "Document", subs, row.a || ""]
              .filter(Boolean).join(" · "),
            hay: { title: String(row.t || "").toLowerCase(),
                   fields: tags.toLowerCase(),
                   desc: (String(row.d || "") + " " +
                          String(row.m || "")).toLowerCase(),
                   body: String(row.b || "").toLowerCase() },
          };
        }))
        .catch(() => []));

      let seq = 0;
      const render = async (q) => {
        const id = ++seq;
        const term = q.trim().toLowerCase();
        if (!term) {
          results.innerHTML = `<p class="muted text-sm center">Type a subject, topic or article name…</p>`;
          return;
        }
        const docs = await loadDocs();
        if (id !== seq) return;                 // a newer keystroke won
        const toks = term.split(/\s+/).filter(Boolean);
        /* Every word must appear somewhere in the document - title, tags,
           subjects, exams, category, description or body - and each field is
           weighted, so a title hit outranks a hit buried in the body. */
        const docHits = docs
          .map((d) => {
            let s = 0;
            for (const tk of toks) {
              let t = 0;
              if (d.hay.title.includes(tk)) t = 6;
              else if (d.hay.fields.includes(tk)) t = 4;
              else if (d.hay.desc.includes(tk)) t = 2;
              else if (d.hay.body.includes(tk)) t = 1;
              if (!t) return null;
              s += t;
            }
            return { d, s };
          })
          .filter(Boolean)
          .sort((a, b) => b.s - a.s || (a.d.label < b.d.label ? -1 : 1))
          .slice(0, 8).map((x) => x.d);
        /* A row may carry its own haystack (`hay`) - the books do, so that
           "Laxmikanth" or "Punjab Police" finds a book that never says either
           word in its title. Rows without one match on their label exactly as
           they always have. */
        const flatHits = flat.filter((f) => {
          const hay = String(f.hay || f.label).toLowerCase();
          return toks.every((tk) => hay.includes(tk));
        })
          // Sets in the reader's language first; the order is stable otherwise.
          .map((f, i) => ({ f, i }))
          .sort((a, b) => (b.f.inLang === false ? 0 : 1) - (a.f.inLang === false ? 0 : 1) || a.i - b.i)
          .map((x) => x.f)
          .slice(0, 6);
        const rows = flatHits.map((h) => `
            <a class="quiz-card card" href="${h.href}">
              <span class="qc-icon">${h.icon}</span>
              <span><h3>${esc(h.label)}</h3>
              <span class="qc-sub">${esc(h.sub)}${h.type === "topic" ? ` · ${h.count ?? 0} Q` : ""}</span></span>
              <span class="qc-go">→</span>
            </a>`).join("") + docHits.map((h) => `
            <a class="quiz-card card" href="${esc(h.href)}" lang="${esc(h.lang)}">
              <span class="qc-icon" aria-hidden="true">${h.icon}</span>
              <span><h3>${esc(h.label)}</h3>
              <span class="qc-sub">${esc(h.sub)}</span></span>
              <span class="qc-go">→</span>
            </a>`).join("");
        results.innerHTML = rows || `<div class="empty-state"><div class="es-icon">🔎</div>
             <h3>No match</h3><p>Nothing found for “${esc(q)}”. Try another keyword.</p></div>`;
      };
      render("");
      input.addEventListener("input", () => render(input.value));
      results.addEventListener("click", (e) => {
        if (/** @type {Element} */ (e.target).closest("a")) close();
      });
    });
  }

  /* ==================================================== 6. UI HELPERS ===== */
  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /* Question layout. Statement, match, order and assertion questions carry
     their structure in the text itself: line breaks, "1." / "A." markers and
     "List I: A. x; B. y". Plain HTML collapses all of that into one paragraph,
     so this turns it into lines, numbered lists and List I / List II side by
     side. Spans only: the text sits inside an <h2>, a <p> or a <span>.
     A one-line question comes back exactly as esc() would give it.
     Twin: question_html() in scripts/build_landing_pages.py - change both. */
  const QS_HEAD = /^((?:List|ਸੂਚੀ|Column|ਕਾਲਮ)[\s-]*(?:II|I|2|1)(?:\s*\([^)]*\))?)\s*:?\s*(.*)$/i;
  const QS_MARK = /^(\(?(?:\d{1,2}|[A-Za-z]|[ivxIVX]{2,4})[.)])\s+(\S.*)$/;
  const qsKind = (mark) => (/\d/.test(mark) ? "1" : /[A-Z]/.test(mark) ? "A" : "a");

  function questionBlocks(text) {
    /** @type {{text?: string, head?: string, kind?: string, items?: {mark: string, text: string}[]}[]} */
    const blocks = [];
    let open = null;
    const para = (t) => {
      blocks.push({ text: t });
      open = null;
    };
    for (const raw of String(text ?? "").split("\n")) {
      const line = raw.trim();
      if (!line) continue;
      const head = QS_HEAD.exec(line);
      if (head) {
        const found = (head[2] ? head[2].split(/\s*;\s*|\s{2,}/) : [])
          .filter(Boolean).map((part) => QS_MARK.exec(part));
        if (found.every(Boolean)) {
          open = {
            head: head[1], kind: found.length ? qsKind(found[0][1]) : "",
            items: found.map((m) => ({ mark: m[1], text: m[2] })),
          };
          blocks.push(open);
        } else {
          para(line);               // "List I ko List II naal milao" is a sentence
        }
        continue;
      }
      const m = QS_MARK.exec(line);
      if (!m) {
        para(line);
        continue;
      }
      const kind = qsKind(m[1]);
      if (open && !open.kind) open.kind = kind;
      if (!open || open.kind !== kind) {
        open = { head: "", kind, items: [] };
        blocks.push(open);
      }
      open.items.push({ mark: m[1], text: m[2] });
    }
    // A heading with no items, or one lone marker ("A. P. J. Abdul Kalam ..."),
    // is a sentence that only looks like a list.
    return blocks.map((b) => {
      if (!b.items || b.items.length >= (b.head ? 1 : 2)) return b;
      return { text: b.head || `${b.items[0].mark} ${b.items[0].text}` };
    });
  }

  function questionHtml(text) {
    const blocks = questionBlocks(text);
    if (blocks.length < 2 && !(blocks[0] && blocks[0].items)) return esc(text);
    const list = (b) =>
      `<span class="qs-list">${b.head ? `<span class="qs-head">${esc(b.head)}</span>` : ""}${
        b.items.map((it) => `<span class="qs-item"><span class="qs-mark">${esc(it.mark)}</span>` +
          `<span>${esc(it.text)}</span></span>`).join("")}</span>`;
    let out = "";
    for (let i = 0; i < blocks.length; i++) {
      const b = blocks[i];
      if (!b.items) {
        out += `<span class="qs-line">${esc(b.text)}</span>`;
      } else if (blocks[i + 1] && blocks[i + 1].items) {
        out += `<span class="qs-cols">${list(b)}${list(blocks[++i])}</span>`;
      } else {
        out += list(b);
      }
    }
    return `<span class="qs">${out}</span>`;
  }

  /**
   * Dynamic SEO helpers — pages addressed by query params (?subject=, ?topic=,
   * ?mode=) refresh their own canonical / robots / social tags so every topic
   * has a unique, indexable identity. Safe to call more than once.
   *
   * @param {{title?: string, canonical?: string, robots?: string,
   *          ogTitle?: string, ogDescription?: string,
   *          description?: string}} [opts] every field optional
   */
  function seo({ title, canonical, robots, ogTitle, ogDescription, description } = {}) {
    if (title) document.title = title;

    /* Unique meta description per topic/category (ogDescription doubles as it
       when no explicit description is passed). */
    const desc = description || ogDescription;
    if (desc) {
      let d = /** @type {HTMLMetaElement | null} */ (
        document.querySelector('meta[name="description"]')
      );
      if (!d) {
        d = document.createElement("meta");
        d.name = "description";
        document.head.appendChild(d);
      }
      d.content = desc;
    }

    if (robots) {
      let m = /** @type {HTMLMetaElement | null} */ (
        document.querySelector('meta[name="robots"]')
      );
      if (!m) {
        m = document.createElement("meta");
        m.name = "robots";
        document.head.appendChild(m);
      }
      m.content = robots;
    }

    if (canonical) {
      let l = /** @type {HTMLLinkElement | null} */ (
        document.querySelector('link[rel="canonical"]')
      );
      if (!l) {
        l = document.createElement("link");
        l.rel = "canonical";
        document.head.appendChild(l);
      }
      l.href = canonical;
    }

    const setPair = (key, val) => {
      if (!val) return;
      let og = /** @type {HTMLMetaElement | null} */ (
        document.querySelector(`meta[property="og:${key}"]`)
      );
      if (!og) {
        og = document.createElement("meta");
        og.setAttribute("property", `og:${key}`);
        document.head.appendChild(og);
      }
      og.content = val;
      const tw = /** @type {HTMLMetaElement | null} */ (
        document.querySelector(`meta[name="twitter:${key}"]`)
      );
      if (tw) tw.content = val;
    };
    setPair("title", ogTitle || title);
    setPair("description", desc);
    /* og:url must mirror the canonical — otherwise every ?subject= variant
       shares one og:url and social scrapers see duplicate metadata. */
    if (canonical) setPair("url", canonical);
  }

  let toastTimer = null;
  function toast(msg, ms = 2200) {
    let wrap = document.querySelector(".toast-wrap");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "toast-wrap";
      document.body.appendChild(wrap);
    }
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = msg;
    wrap.appendChild(el);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.remove(), ms);
  }

  /** Animates a number from 0 to `target` when it scrolls into view. */
  function countUp(el, target, suffix = "") {
    const dur = 1100;
    const start = performance.now();
    const step = (now) => {
      const p = Math.min((now - start) / dur, 1);
      const eased = 1 - Math.pow(1 - p, 3);
      const val = Math.round(target * eased);
      el.textContent = val.toLocaleString("en-IN") + suffix;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function initReveal() {
    const els = document.querySelectorAll(".reveal");
    if (!("IntersectionObserver" in window) || !els.length) {
      els.forEach((e) => e.classList.add("in"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) =>
        entries.forEach((en) => {
          if (en.isIntersecting) {
            en.target.classList.add("in");
            io.unobserve(en.target);
          }
        }),
      { threshold: 0.12 }
    );
    els.forEach((e) => io.observe(e));
  }

  function initBackToTop() {
    const btn = document.getElementById("toTop");
    if (!btn) return;
    window.addEventListener(
      "scroll",
      () => btn.classList.toggle("show", window.scrollY > 520),
      { passive: true }
    );
    btn.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  }

  /** Formats seconds as HH:MM:SS (or MM:SS under an hour). */
  function fmtTime(sec) {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    const p = (n) => String(n).padStart(2, "0");
    return h ? `${p(h)}:${p(m)}:${p(s)}` : `${p(m)}:${p(s)}`;
  }

  /* ============================ 7a. BOOKMARKS ============================ */
  /* A bookmark is identified by TOPIC + QUESTION and never by language, so the
     same saved question still matches after the screen changes language.
     Keys written before that rule also carried a question-text snippet after
     the index (text that depended on which file was open); `sameKey` accepts
     those too, so old saves keep working and can still be removed. */
  const sameKey = (stored, key) => stored === key || String(stored).startsWith(`${key}:`);
  const bookmarks = {
    all: () => db.get("bookmarks", []),
    has: (key) => db.get("bookmarks", []).some((b) => sameKey(b.key, key)),
    toggle(entry) {
      const list = db.get("bookmarks", []);
      const i = list.findIndex((b) => sameKey(b.key, entry.key));
      if (i >= 0) {
        list.splice(i, 1);
        db.set("bookmarks", list);
        return false;
      }
      list.unshift({ ...entry, savedAt: Date.now() });
      db.set("bookmarks", list.slice(0, 500)); // cap for storage safety
      return true;
    },
    remove: (key) => {
      const list = db.get("bookmarks", []).filter((b) => !sameKey(b.key, key));
      db.set("bookmarks", list);
    },
    clear: () => db.set("bookmarks", []),
  };

  /* ====================== 7b. PROGRESS + ACHIEVEMENTS ==================== */
  const progress = {
    get: () =>
      db.get("progress", {
        quizzes: 0, correct: 0, answered: 0,
        studySeconds: 0, days: [], best: 0, history: [],
      }),
    /** Called once per submitted quiz. */
    record({ correct, total, attempted, seconds, subject }) {
      const p = progress.get();
      p.quizzes += 1;
      p.correct += correct;
      p.answered += Math.max(attempted, 0);
      p.studySeconds += Math.max(0, Math.round(seconds || 0));
      const today = new Date().toISOString().slice(0, 10);
      if (!p.days.includes(today)) p.days.push(today);
      p.days = p.days.slice(-120); // keep 120 days of history
      const pct = total ? Math.round((correct / total) * 100) : 0;
      if (pct > p.best) p.best = pct;
      // Per-quiz percentages → used for the "average score" card.
      p.history = [...(p.history || []), pct].slice(-100);
      p.lastSubject = subject || p.lastSubject || "";
      db.set("progress", p);
      return p;
    },
    /** Consecutive active days ending today (or yesterday). */
    streak() {
      const days = new Set(progress.get().days);
      if (!days.size) return 0;
      const d = new Date();
      if (!days.has(iso(d))) d.setDate(d.getDate() - 1); // allow grace day
      let n = 0;
      while (days.has(iso(d))) {
        n++;
        d.setDate(d.getDate() - 1);
      }
      return n;
    },
    weeklyStreak() {
      // consecutive ISO weeks with at least one quiz
      const weeks = new Set(
        progress.get().days.map((day) => {
          const d = new Date(day + "T00:00:00");
          d.setDate(d.getDate() + 4 - ((d.getDay() + 6) % 7)); // week Thu anchor
          return new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()))
            .toISOString()
            .slice(0, 10);
        })
      );
      if (!weeks.size) return 0;
      const d = new Date();
      d.setDate(d.getDate() + 4 - ((d.getDay() + 6) % 7));
      let key = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()))
        .toISOString().slice(0, 10);
      if (!weeks.has(key)) {
        d.setDate(d.getDate() - 7);
        key = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()))
          .toISOString().slice(0, 10);
      }
      let n = 0;
      while (weeks.has(key)) {
        n++;
        const t = new Date(key + "T00:00:00");
        t.setDate(t.getDate() - 7);
        key = t.toISOString().slice(0, 10);
      }
      return n;
    },
  };
  const iso = (d) => d.toISOString().slice(0, 10);

  /** Milestone badges - purely derived from progress, never seeded. */
  function achievements() {
    const p = progress.get();
    const acc = p.answered ? Math.round((p.correct / p.answered) * 100) : 0;
    return [
      { id: "first",  icon: "🎯", name: "First Step",   desc: "Complete 1 test",        got: p.quizzes >= 1 },
      { id: "ten",    icon: "🔟", name: "Warm Up",      desc: "Complete 10 tests",     got: p.quizzes >= 10 },
      { id: "fifty",  icon: "🚀", name: "Relentless",   desc: "Complete 50 tests",     got: p.quizzes >= 50 },
      { id: "streak3",icon: "🔥", name: "On Fire",      desc: "3 day streak",            got: progress.streak() >= 3 },
      { id: "streak7",icon: "⚡", name: "Unstoppable",  desc: "7 day streak",            got: progress.streak() >= 7 },
      { id: "acc80",  icon: "🏆", name: "Sharpshooter", desc: "80% lifetime accuracy",   got: acc >= 80 },
      { id: "best90", icon: "🌟", name: "High Roller",  desc: "Score 90%+ in a test",    got: p.best >= 90 },
      { id: "time5h", icon: "⏱️", name: "Marathon",     desc: "5 hours of practice",     got: p.studySeconds >= 5 * 3600 },
    ];
  }

  /* ========================= 7c. LEADERBOARD =============================
   * Storage-first today, API-ready tomorrow.
   * To move to a backend later, only these 3 methods change:
   *   submit() -> POST /api/scores      get() -> GET  /api/scores
   * ======================================================================= */
  const leaderboard = {
    submit(entry) {
      const rows = db.get("scores", []);
      // Keep the caller's timestamp when given so ranks can match the attempt.
      rows.push({ id: uid(), at: Date.now(), ...entry });
      rows.sort((a, b) => b.percent - a.percent || b.correct - a.correct);
      db.set("scores", rows.slice(0, 300));
    },
    get(period = "today") {
      const now = Date.now();
      const day = 864e5;
      return db.get("scores", []).filter((r) => {
        if (period === "today") return now - r.at < day;
        if (period === "week") return now - r.at < 7 * day;
        return true; // all-time
      });
    },
    rankOf(id, period = "all") {
      return leaderboard.get(period).findIndex((r) => r.id === id) + 1;
    },
  };

  const uid = () =>
    Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

  /* ==================================================== 8. OFFLINE ========
   * Service-worker registration only. The site deliberately offers no install
   * UI of any kind — the browser's own menu is where that decision belongs,
   * and it is the visitor's to make, not the site's.
   * ======================================================================= */
  function initServiceWorker() {
    if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).catch((e) =>
          console.warn("[HOA] SW registration failed:", e.message)
        );
      });
    }
  }

  /* ========================================== 9. TELEGRAM GROWTH ========= */
  /* Rotating banners + exit-intent popup. The floating "Study Material"
   * button lives in FOOTER_HTML. System rules: never force a join, never
   * block a quiz or a result, never interrupt an attempt, remember
   * dismissals. No rotation on quiz pages (they have no rotator slots). */

  const TG_URL = "https://t.me/HouseOfAspirant";

  // Shared campaign rotation — each [data-tg-rotator] banner shows its own
  // page-specific message first, then cycles through these six.
  const TG_BANNERS = [
    {
      title: "📥 Monthly Current Affairs Magazine",
      sub: "The complete magazine is available on Telegram.",
      cta: "Join Now",
    },
    {
      title: "🎯 Daily Expected MCQs",
      sub: "Fresh practice questions every single day.",
      cta: "Join Telegram",
    },
    {
      title: "🎥 Weekly Live Guidance Session",
      sub: "Open to everyone in the community.",
      cta: "Join",
    },
    {
      title: "📚 Personal Study Notes",
      sub: "Prepared during real exam preparation.",
      cta: "Join",
    },
    {
      title: "📢 Never Miss a Recruitment Update",
      sub: "Punjab Police · PSSSB · PSPCL · High Court & more.",
      cta: "Join Now",
    },
    {
      title: "📖 Preparation Resources",
      sub: "Everything organised in one place.",
      cta: "Join",
    },
  ];

  function initTgRotators() {
    const rotators = document.querySelectorAll("[data-tg-rotator]");
    if (!rotators.length) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");

    rotators.forEach((el) => {
      const titleEl = el.querySelector(".bt-title");
      const subEl = el.querySelector(".bt-sub");
      const ctaEl = el.querySelector("[data-tg-cta]");
      const pauseBtn = el.querySelector("[data-tg-pause]");
      if (!titleEl || !subEl) return;

      // The banner's existing page-specific copy becomes slide 1.
      const slides = [
        {
          title: titleEl.textContent.trim(),
          sub: subEl.textContent.trim(),
          cta: ctaEl ? ctaEl.textContent.trim() : "",
        },
        ...TG_BANNERS,
      ];
      let idx = 0;
      let timer = null;
      let paused = false;

      const render = (n) => {
        idx = (n + slides.length) % slides.length;
        const s = slides[idx];
        el.classList.add("tg-rot-fade");
        window.setTimeout(() => {
          titleEl.textContent = s.title;
          subEl.textContent = s.sub;
          if (ctaEl && s.cta) ctaEl.textContent = s.cta;
          el.classList.remove("tg-rot-fade");
        }, 230);
      };
      const stop = () => {
        if (timer) { window.clearInterval(timer); timer = null; }
      };
      const start = () => {
        if (timer || paused || reduce.matches || document.hidden) return;
        timer = window.setInterval(() => {
          if (!document.hidden) render(idx + 1);
        }, 6000);
      };

      // Rotation only runs for motion-friendly users; the pause control is
      // revealed via .tg-rot-on so it never appears as a dead button.
      if (!reduce.matches && slides.length > 1) {
        el.classList.add("tg-rot-on");
        start();
      }
      el.addEventListener("mouseenter", stop);
      el.addEventListener("mouseleave", start);
      el.addEventListener("focusin", stop);
      el.addEventListener("focusout", start);
      document.addEventListener("visibilitychange", () => {
        document.hidden ? stop() : start();
      });
      if (reduce.addEventListener) {
        reduce.addEventListener("change", () => {
          if (reduce.matches) {
            stop();
            el.classList.remove("tg-rot-on");
          } else {
            el.classList.add("tg-rot-on");
            start();
          }
        });
      }

      if (pauseBtn) {
        pauseBtn.addEventListener("click", () => {
          paused = !paused;
          pauseBtn.textContent = paused ? "▶" : "⏸";
          pauseBtn.setAttribute(
            "aria-label",
            paused ? "Resume banner rotation" : "Pause banner rotation"
          );
          if (paused) stop(); else start();
        });
      }
    });
  }

  /* ------------------------------------------------ exit-intent popup ----- */
  function initExitIntent() {
    const page = document.body.dataset.page || "";
    // Never on the quiz attempt or its result; desktop only (mouseleave has
    // no mobile equivalent); one impression per 7 days (set on show).
    if (page === "quiz" || page === "result") return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;

    const KEY = "hoa_exit_intent";
    const WEEK = 7 * 24 * 60 * 60 * 1000;
    try {
      if (Date.now() - Number(localStorage.getItem(KEY) || 0) < WEEK) return;
    } catch (e) {
      return; // storage unavailable (private mode) → stay silent
    }

    let shown = false;
    const born = Date.now();
    const onLeave = (e) => {
      if (shown || e.clientY > 0 || e.relatedTarget) return;
      if (Date.now() - born < 5000) return; // ignore load-time edge flickers
      if (
        document.querySelector(
          ".auth-overlay:not(.hidden), .search-overlay:not(.hidden), .mobile-menu.open, .tg-exit-overlay"
        )
      ) return;
      shown = true;
      try { localStorage.setItem(KEY, String(Date.now())); } catch (e) {}
      document.removeEventListener("mouseout", onLeave);
      showExitPopup();
    };
    document.addEventListener("mouseout", onLeave);
  }

  function showExitPopup() {
    const prevFocus = /** @type {HTMLElement | null} */ (document.activeElement);
    const ov = document.createElement("div");
    ov.className = "tg-exit-overlay";
    ov.innerHTML = `
      <div class="tg-exit" role="dialog" aria-modal="true" aria-labelledby="tgExitTitle">
        <div class="tg-exit-icon" aria-hidden="true">🎁</div>
        <h2 id="tgExitTitle">Before You Leave…</h2>
        <p class="tg-exit-sub">Don't miss study resources. Join the House of Aspirants Telegram community and get</p>
        <ul class="tg-exit-list">
          <li>Personal Notes</li>
          <li>Monthly Current Affairs Magazine</li>
          <li>Daily Expected MCQs</li>
          <li>Weekly Live Guidance Sessions</li>
          <li>Recruitment Updates</li>
        </ul>
        <div class="tg-exit-actions">
          <a class="btn btn-telegram btn-lg" href="${TG_URL}" target="_blank" rel="noopener">📲 Join Telegram</a>
          <button class="btn btn-lg" type="button" data-exit-close>Maybe Later</button>
        </div>
      </div>`;
    document.body.appendChild(ov);

    const onKey = (e) => { if (e.key === "Escape") close(); };
    const close = () => {
      ov.remove();
      document.removeEventListener("keydown", onKey);
      if (prevFocus && prevFocus.focus) prevFocus.focus();
    };
    ov.addEventListener("click", (e) => { if (e.target === ov) close(); });
    ov.querySelector("[data-exit-close]").addEventListener("click", close);
    ov.querySelector("a").addEventListener("click", close);
    document.addEventListener("keydown", onKey);
    const join = ov.querySelector("a");
    if (join) join.focus();
  }

  /* ================================================== ANALYTICS (GA4) ====
     Google Analytics 4 lives in this one file so the Measurement ID exists in
     exactly one place across all 19 pages instead of 19 <head> blocks.

     Why here rather than an inline <head> snippet:
       • core.js is already `defer`, so this runs right after the document is
         parsed, before DOMContentLoaded — it never blocks rendering, the hero
         or the quiz, and adds no render-blocking request.
       • gtag.js is injected with `async`, so even that single third-party
         fetch happens off the main thread.
       • A try/catch wraps the whole thing: analytics failure can never break
         the portal.

     Localhost is excluded so development and testing traffic never lands in
     the production property. `startAnalytics()` applies that policy;
     `initAnalytics()` is the pure loader and stays callable on its own. */
  const GA_ID = "G-WHSFW3ZYZL";
  /** Where consent is needed first: EEA, UK, Switzerland (ISO 3166-2 codes). */
  const CONSENT_REGIONS = ["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE",
    "GR", "HU", "IS", "IE", "IT", "LV", "LI", "LT", "LU", "MT", "NL", "NO", "PL", "PT", "RO",
    "SK", "SI", "ES", "SE", "GB", "CH"];
  let gaStatus = "idle"; // idle | active | skipped-local | blocked

  function isLocalHost() {
    const host = location.hostname;
    return (
      host === "localhost" ||
      host === "127.0.0.1" ||
      host === "::1" ||
      host === "[::1]" ||
      host.endsWith(".local")
    );
  }

  /** Injects gtag.js and queues the page_view. Idempotent. */
  function initAnalytics(id = GA_ID) {
    if (gaStatus === "active") return false;
    try {
      window.dataLayer = window.dataLayer || [];
      window.gtag = window.gtag || function () {
        window.dataLayer.push(arguments);
      };
      // The page_view is queued in dataLayer right now; only the ~150 KB
      // gtag.js download waits until the page has loaded, so it never
      // competes with the hero for bandwidth (PageSpeed LCP).
      const inject = () => {
        if (document.querySelector('script[src*="googletagmanager.com/gtag/js"]')) return;
        const s = document.createElement("script");
        s.async = true;
        s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(id);
        document.head.appendChild(s);
      };
      const idle = () => (window.requestIdleCallback
        ? window.requestIdleCallback(inject, { timeout: 3000 })
        : setTimeout(inject, 1500));
      if (document.readyState === "complete") idle();
      else window.addEventListener("load", idle, { once: true });
      // Google Consent Mode v2. In the EEA, the UK and Switzerland, analytics
      // and ad storage start denied; the consent message set up in AdSense
      // (Privacy & messaging) updates them when the visitor chooses. Elsewhere
      // nothing changes. Must come before "config".
      window.gtag("consent", "default", {
        ad_storage: "denied", ad_user_data: "denied",
        ad_personalization: "denied", analytics_storage: "denied",
        region: CONSENT_REGIONS, wait_for_update: 500,
      });
      window.gtag("js", new Date());
      // The language the page is shown in (en / pa), as an event parameter and
      // as the GA4 content group, so reports split by edition.
      window.gtag("config", id, {
        send_page_view: true, content_language: getLang(), content_group: getLang(),
      });
      gaStatus = "active";
      return true;
    } catch {
      gaStatus = "blocked";
      return false;
    }
  }

  /** Production entry point: never reports from a local dev host. */
  function startAnalytics() {
    if (isLocalHost()) {
      gaStatus = "skipped-local";
      return false;
    }
    return initAnalytics(GA_ID);
  }

  /** One GA4 event, never throws. Pages call HOA.analytics.track(). */
  function track(name, params) {
    try {
      if (typeof window.gtag === "function") window.gtag("event", name, params || {});
    } catch {
      /* analytics failure must never break the action that caused it */
    }
  }

  /* --------------------------------------------- GROWTH EVENTS (GA4) -----
     The few actions that say whether the site is working, measured where
     they happen. Delegated on the document, like the affiliate listener:
       telegram_click  any link into the Telegram channel (not share links)
       share           t.me/share, wa.me, twitter intent, copy-link button
       pdf_download    a link to a .pdf (notes, papers, magazines)
       live_join       the live-session headline, pill and cards
       lang_switch     the interface language toggle
     quiz_start / quiz_complete are sent by quiz.js. */
  function initGrowthTracking() {
    document.addEventListener("click", (ev) => {
      try {
        const hit = /** @type {HTMLElement | null} */ (ev.target);
        if (!hit || !hit.closest) return;
        const copy = hit.closest("[data-copy-url]");
        if (copy) { track("share", { method: "copy_link", page: location.pathname }); return; }
        const a = /** @type {HTMLAnchorElement | null} */ (hit.closest("a[href]"));
        if (!a) return;
        const href = a.getAttribute("href") || "";
        const where = location.pathname;
        if (a.closest("[data-live-headline], .live-float, .live-card, .cc-live")) {
          track("live_join", { page: where });
        }
        if (/t\.me\/share|wa\.me|whatsapp\.com\/send|twitter\.com\/intent|x\.com\/intent/i.test(href)) {
          const method = /t\.me/i.test(href) ? "telegram" : /wa\.me|whatsapp/i.test(href) ? "whatsapp" : "x";
          track("share", { method, page: where });
        } else if (/(^|\/\/)(t\.me|telegram\.me)\//i.test(href)) {
          track("telegram_click", { page: where, link_url: href });
        } else if (/\.pdf($|[?#])/i.test(href)) {
          track("pdf_download", { page: where, file_name: href.split("/").pop() || href });
        }
      } catch {
        /* never break the click */
      }
    }, true);
    // hoa:lang also fires when the page first applies the stored language,
    // so only a real change between two languages counts as a switch.
    let lastLang = getLang();
    document.addEventListener("hoa:lang", () => {
      const now = getLang();
      if (now !== lastLang) track("lang_switch", { lang: now });
      lastLang = now;
    });
  }

  /* ----------------------------------------------- AFFILIATE (Books) -----
     Every outbound buy button the Books system renders carries `data-affiliate`
     plus the book and the provider it was built for. Its href points straight
     at the store - one click, no popup, no intermediate page - so this is the
     reporting half: one GA4 event per click, fired at click time so the
     navigation that follows can never cancel it. GA4 already attaches country,
     device, browser and referrer to every event, so the payload only carries
     the two facts nobody else knows.

     Delegated on the document, so a shelf that re-renders its cards on every
     keystroke never loses the listener, and nothing has to be re-bound. */
  function initAffiliateTracking() {
    document.addEventListener("click", (ev) => {
      try {
        const hit = /** @type {HTMLElement | null} */ (ev.target);
        const el = hit && hit.closest ? hit.closest("[data-affiliate]") : null;
        if (!el || typeof window.gtag !== "function") return;
        window.gtag("event", "affiliate_click", {
          book_id: el.getAttribute("data-book") || "",
          provider: el.getAttribute("data-provider") || "",
          link_url: el.getAttribute("href") || "",
        });
      } catch {
        /* analytics failure must never break the click that caused it */
      }
    });
  }

  /* ============================================= CLARITY (Microsoft) =====
     Microsoft Clarity (heatmaps + session replay) is injected from this one
     file, exactly like GA4 above, so the project id exists in one place
     instead of one copy-pasted snippet per page. One `defer`red file also
     guarantees it is present on every page of the site, including 404.

     Performance — Clarity must cost nothing at load time:
       • The loader is the OFFICIAL Microsoft snippet, unchanged: it sets
         `t.async = 1`, so the single third-party request is fetched off the
         main thread and never blocks rendering, LCP or input handling. No
         render-blocking <head> snippet was added to any page.
       • The only synchronous work is ~10 lines of JS inside the already
         deferred core.js — it runs after parsing, before DOMContentLoaded.
       • A try/catch wraps it: an ad-blocker, CSP or offline third party can
         never break the portal.

     Production only — stricter than GA4's localhost exemption. Clarity
     records what people actually do, so dev, preview and staging URLs would
     pollute the heatmaps and session list. This is therefore an ALLOWLIST:
     only the live domain loads it; localhost, 127.0.0.1, *.local, Vercel
     previews and file:// never do. */
  const CLARITY_ID = "yodrakwmyn";
  const CLARITY_PRODUCTION_HOSTS = ["houseofaspirants.in", "www.houseofaspirants.in"];
  let clarityStatus = "idle"; // idle | active | skipped-non-prod | waiting-consent | blocked

  /** True only on the live domain — the Clarity gate. */
  function isProductionHost() {
    return CLARITY_PRODUCTION_HOSTS.indexOf(location.hostname) !== -1;
  }

  /** Injects the official Clarity snippet. Idempotent. */
  function initClarity(projectId = CLARITY_ID) {
    if (clarityStatus === "active") return false;
    try {
      (function (c, l, a, r, i, t, y) {
        c[a] = c[a] || function () { (c[a].q = c[a].q || []).push(arguments); };
        t = l.createElement(r); t.async = 1;
        t.src = "https://www.clarity.ms/tag/" + i;
        y = l.getElementsByTagName(r)[0];
        y.parentNode.insertBefore(t, y);
      })(window, document, "clarity", "script", projectId);
      clarityStatus = "active";
      return true;
    } catch {
      clarityStatus = "blocked";
      return false;
    }
  }

  /** Visitors who probably sit in the EEA, UK or Switzerland (from their time
   *  zone, no network call). Clarity waits for their consent; everyone else
   *  loads it as before. Over-inclusive on purpose: a visitor wrongly treated
   *  as European only loses heatmaps, never gets tracked without consent. */
  function likelyNeedsConsent() {
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
      return /^Europe\//.test(tz) || /^Atlantic\/(Reykjavik|Canary|Madeira|Azores|Faroe)$/.test(tz);
    } catch {
      return false;
    }
  }

  /** Runs `fn` once Google's consent message grants analytics_storage. */
  function whenAnalyticsConsented(fn) {
    try {
      window.dataLayer = window.dataLayer || [];
      const dl = window.dataLayer;
      const seen = (e) => e && e[0] === "consent" && e[1] === "update" && e[2] &&
        e[2].analytics_storage === "granted";
      if (Array.prototype.some.call(dl, seen)) { fn(); return; }
      const push = dl.push;
      dl.push = function () {
        const r = push.apply(dl, arguments);
        for (let i = 0; i < arguments.length; i++) {
          if (seen(arguments[i])) { dl.push = push; fn(); break; }
        }
        return r;
      };
    } catch {
      /* no consent signal: Clarity simply stays off */
    }
  }

  /** Production entry point: Clarity never runs outside the live domain, and
   *  for visitors who need to consent first, never before they agree. */
  function startClarity() {
    if (!isProductionHost()) {
      clarityStatus = "skipped-non-prod";
      return false;
    }
    if (likelyNeedsConsent()) {
      clarityStatus = "waiting-consent";
      whenAnalyticsConsented(() => initClarity(CLARITY_ID));
      return false;
    }
    return initClarity(CLARITY_ID);
  }

  /* ================================================== INITIALISE ========= */
  /* LIVE HEADLINE — the Sunday 8 PM Telegram live, announced on every page
     from the shared header rail. The wording follows the clock in India
     (IST, whatever the visitor's own time zone): "LIVE NOW" from 8 to 10 PM
     on Sunday, "today" earlier on Sunday, "tomorrow" on Saturday, and the
     weekly line the rest of the week. It re-checks every minute and on a
     language switch, so an open tab flips to LIVE NOW on its own. */
  const LIVE_SLOT = { day: 0, startMin: 20 * 60, endMin: 22 * 60 }; // Sun 20:00-22:00 IST
  /** @type {Record<string, Record<string, string[]>>} */
  const LIVE_COPY = {
    now: { en: ["LIVE NOW: doubt session with the Rank 2 topper", "Join on Telegram →"],
           pa: ["ਹੁਣ LIVE ਹਾਂ: ਰੈਂਕ 2 ਟਾਪਰ ਨਾਲ doubt session", "Telegram 'ਤੇ ਜੁੜੋ →"] },
    today: { en: ["Today 8 PM: LIVE doubt session", "Join on Telegram →"],
             pa: ["ਅੱਜ ਰਾਤ 8 ਵਜੇ: LIVE doubt session", "Telegram 'ਤੇ ਜੁੜੋ →"] },
    tomorrow: { en: ["Tomorrow 8 PM: LIVE doubt session", "Send your doubt →"],
                pa: ["ਕੱਲ੍ਹ ਰਾਤ 8 ਵਜੇ: LIVE doubt session", "doubt ਭੇਜੋ →"] },
    week: { en: ["LIVE doubt session every Sunday 8 PM", "Join on Telegram →"],
            pa: ["ਹਰ ਐਤਵਾਰ ਰਾਤ 8 ਵਜੇ LIVE doubt session", "Telegram 'ਤੇ ਜੁੜੋ →"] },
  };

  /** Where the week stands in IST: "now" | "today" | "tomorrow" | "week". */
  function liveState(date = new Date()) {
    const ist = new Date(date.getTime() + (date.getTimezoneOffset() + 330) * 60000);
    const day = ist.getDay();
    const min = ist.getHours() * 60 + ist.getMinutes();
    if (day === LIVE_SLOT.day) {
      if (min >= LIVE_SLOT.startMin && min < LIVE_SLOT.endMin) return "now";
      if (min < LIVE_SLOT.startMin) return "today";
      return "week";
    }
    if (day === (LIVE_SLOT.day + 6) % 7) return "tomorrow";
    return "week";
  }

  function initLiveHeadline() {
    const link = document.querySelector("[data-live-headline]");
    if (!link) return;
    const text = link.querySelector("[data-live-text]");
    const cta = link.querySelector("[data-live-cta]");
    const paint = () => {
      const state = liveState();
      const lang = getLang() === "pa" ? "pa" : "en";
      const [line, action] = LIVE_COPY[state][lang];
      if (text && text.textContent !== line) text.textContent = line;
      if (cta && cta.textContent !== action) cta.textContent = action;
      link.setAttribute("lang", lang);
      link.classList.toggle("is-live", state === "now");
      link.classList.toggle("is-soon", state === "today" || state === "tomorrow");
      link.setAttribute("aria-label", `${line} - ${action.replace(" →", "")}`);
    };
    paint();
    document.addEventListener("hoa:lang", paint);
    setInterval(paint, 60000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) paint();
    });
  }

  /* LIVE CARD + DOWNLOAD NUDGE — the Sunday live, offered where a student
     has just done something: below a quiz result, at the end of every notes,
     MCQ, leaderboard or paper page, and right after a PDF download starts.
     Rules kept from the rest of this file: never during a quiz attempt,
     never blocking, the copy follows liveState(), and a download nudge
     appears at most once a minute and closes itself. */
  const LIVE_CARD_COPY = {
    en: {
      eyebrow: "Sunday LIVE · 8 PM",
      title: {
        now: "We are LIVE right now on Telegram",
        today: "Today 8 PM: ask your doubts LIVE",
        tomorrow: "Tomorrow 8 PM: ask your doubts LIVE",
        week: "Stuck somewhere? Ask me LIVE every Sunday",
      },
      sub: "Doubt session with Gurpreet Singh, Punjab Police SI Rank 2 (713/800). Exam doubts, strategy, how to use this site - send your question in the channel.",
      join: "Join on Telegram",
      dlTitle: "Download started ✓",
      dlSub: "Doubt in this paper or topic? Ask it LIVE on Sunday 8 PM.",
      close: "Close",
    },
    pa: {
      eyebrow: "ਐਤਵਾਰ LIVE · ਰਾਤ 8 ਵਜੇ",
      title: {
        now: "ਅਸੀਂ ਹੁਣ Telegram 'ਤੇ LIVE ਹਾਂ",
        today: "ਅੱਜ ਰਾਤ 8 ਵਜੇ: ਆਪਣੇ doubts LIVE ਪੁੱਛੋ",
        tomorrow: "ਕੱਲ੍ਹ ਰਾਤ 8 ਵਜੇ: ਆਪਣੇ doubts LIVE ਪੁੱਛੋ",
        week: "ਕਿਤੇ ਫਸ ਗਏ ਹੋ? ਹਰ ਐਤਵਾਰ ਮੈਨੂੰ LIVE ਪੁੱਛੋ",
      },
      sub: "ਗੁਰਪ੍ਰੀਤ ਸਿੰਘ (ਪੰਜਾਬ ਪੁਲਿਸ SI ਰੈਂਕ 2, 713/800) ਨਾਲ doubt session। ਪੇਪਰ ਦੇ doubts, ਰਣਨੀਤੀ, ਵੈੱਬਸਾਈਟ ਕਿਵੇਂ ਵਰਤਣੀ ਹੈ - ਆਪਣਾ ਸਵਾਲ channel ਵਿੱਚ ਭੇਜੋ।",
      join: "Telegram 'ਤੇ ਜੁੜੋ",
      dlTitle: "Download ਸ਼ੁਰੂ ✓",
      dlSub: "ਇਸ ਪੇਪਰ ਜਾਂ ਵਿਸ਼ੇ ਵਿੱਚ doubt ਹੈ? ਐਤਵਾਰ ਰਾਤ 8 ਵਜੇ LIVE ਪੁੱਛੋ।",
      close: "ਬੰਦ ਕਰੋ",
    },
  };

  function liveLang() { return getLang() === "pa" ? "pa" : "en"; }

  function initLiveCard() {
    const page = document.body.dataset.page || "";
    // Home has its own ribbon, the sessions pages ARE the offer, and a quiz
    // attempt is never interrupted.
    if (page !== "result") return;
    const main = document.querySelector("main");
    if (!main || main.querySelector(".live-card")) return;

    const card = document.createElement("aside");
    card.className = "live-card";
    card.setAttribute("aria-label", "Sunday live doubt session");
    card.innerHTML = `
      <div class="lc-body">
        <span class="lc-eyebrow"><span class="ann-dot" aria-hidden="true"></span><span data-lc="eyebrow"></span></span>
        <h2 class="lc-title" data-lc="title"></h2>
        <p class="lc-sub" data-lc="sub"></p>
      </div>
      <div class="lc-actions">
        <a class="btn btn-telegram" href="${TG_URL}" target="_blank" rel="noopener" data-telegram data-lc="join"></a>
      </div>`;

    const paint = () => {
      const c = LIVE_CARD_COPY[liveLang()];
      const state = liveState();
      /** @type {Record<string, string>} */
      const map = { eyebrow: c.eyebrow, title: c.title[state], sub: c.sub, join: c.join + " →" };
      card.querySelectorAll("[data-lc]").forEach((el) => {
        const v = map[el.getAttribute("data-lc") || ""];
        if (v && el.textContent !== v) el.textContent = v;
      });
      card.setAttribute("lang", liveLang());
      card.classList.toggle("is-live", state === "now");
      card.classList.toggle("is-soon", state === "today" || state === "tomorrow");
    };
    paint();
    document.addEventListener("hoa:lang", paint);
    setInterval(paint, 60000);

    // Students rarely scroll to the end, so on a result page the offer is
    // the first thing under the score.
    const resultBody = document.getElementById("resultBody");
    if (page === "result" && resultBody) {
      resultBody.insertBefore(card, resultBody.firstChild);
      card.classList.add("lc-top");
      return;
    }
    // Every other page gets the floating pill (initLiveFloat) instead: it is
    // on screen from the first second, whatever the student scrolls to.
  }

  /* Floating live pill — the Sunday live, kept on screen on every page from
     the first second (students often never scroll). The × hides it for the
     rest of the visit. Home has its own ribbon; a quiz attempt is never
     interrupted. */
  /* --------------------------------------------------- MY EXAM ---------
     One question - which exam are you preparing for? - stored in this
     browser (hoa:myExam). The home page then opens on that exam's syllabus,
     previous papers and quizzes; every exam page offers "Make this my exam".
     Exam ids, names, strategy guides and PYQ folders come from
     data/exams.json, so a new exam needs no code. */
  const MY_EXAM_PICKS = [
    "punjab-police-constable", "punjab-police-head-constable",
    "punjab-police-sub-inspector", "punjab-police-asi", "patwari",
    "clerk", "psssb", "excise-inspector", "naib-tehsildar", "punjab-pcs",
  ];
  let examsCache = null;
  async function loadExams() {
    if (examsCache) return examsCache;
    try {
      const res = await fetch("data/exams.json", { cache: "no-cache" });
      examsCache = (await res.json()).exams || [];
    } catch {
      examsCache = [];
    }
    return examsCache;
  }

  async function initMyExam() {
    const home = document.querySelector("[data-my-exam]");
    const examPage = /\/exams\/([a-z0-9-]+)(\.html)?$/.exec(location.pathname);
    if (!home && !examPage) return;
    const [exams, hubs] = await Promise.all([
      loadExams(),
      fetch("data/exam-hubs.json", { cache: "no-cache" }).then((r) => r.json()).catch(() => ({ exams: [] })),
    ]);
    if (!exams.length) return;
    const byId = Object.fromEntries(exams.map((e) => [e.id, e]));
    /** guide slug (content/strategy) -> its exam page, e.g. exams/punjab-patwari.html */
    const hubByGuide = Object.fromEntries((hubs.exams || []).map(
      (/** @type {{guide: string, file: string}} */ x) => [x.guide, x.file]));
    const pa = getLang() === "pa";
    const T = pa
      ? { ask: "ਤੁਸੀਂ ਕਿਹੜੇ exam ਦੀ ਤਿਆਰੀ ਕਰ ਰਹੇ ਹੋ?", hint: "ਇੱਕ ਚੁਣੋ, ਫਿਰ ਇਹ ਪੰਨਾ ਸਿੱਧਾ ਤੁਹਾਡੇ exam ਦੀ ਤਿਆਰੀ ਵਿਖਾਵੇਗਾ।",
          mine: "ਤੁਹਾਡਾ exam", syl: "ਸਿਲੇਬਸ ਅਤੇ ਪੈਟਰਨ", pyq: "ਪਿਛਲੇ ਪੇਪਰ", quiz: "ਪ੍ਰੈਕਟਿਸ ਟੈਸਟ ਅਤੇ ਨੋਟਸ",
          change: "ਬਦਲੋ", other: "ਹੋਰ exams →", set: "⭐ ਇਸਨੂੰ ਮੇਰਾ exam ਬਣਾਓ", isSet: "✓ ਇਹ ਤੁਹਾਡਾ exam ਹੈ" }
      : { ask: "Which exam are you preparing for?", hint: "Pick one and this page opens on your exam's preparation every time.",
          mine: "Your exam", syl: "Syllabus & pattern", pyq: "Previous papers", quiz: "Practice tests & notes",
          change: "Change", other: "Other exams →", set: "⭐ Make this my exam", isSet: "✓ This is your exam" };

    const choose = (id) => {
      db.set("myExam", id);
      track("exam_select", { exam_id: id, page: location.pathname });
    };

    if (home) {
      const body = home.querySelector("[data-my-exam-body]");
      const render = () => {
        const e = byId[db.get("myExam") || ""];
        if (e) {
          const links = [];
          const st = (e.strategy || [])[0];
          if (st && hubByGuide[st]) links.push([hubByGuide[st], "📘 " + T.syl]);
          const pq = (e.pyq || [])[0];
          if (pq) links.push([`pyq/${pq}/index.html`, "📄 " + T.pyq]);
          links.push(["practice.html", "🧠 " + T.quiz]);
          body.innerHTML = `
            <span class="eyebrow">${esc(T.mine)}</span>
            <h2 id="myExamTitle" style="margin:4px 0 12px">${esc(e.name)}</h2>
            <div class="btn-row">
              ${links.map(([h, l], i) => `<a class="btn ${i === 0 ? "btn-primary" : "btn-soft"}" href="${esc(h)}">${esc(l)}</a>`).join("")}
              <button type="button" data-my-exam-change>${esc(T.change)}</button>
            </div>`;
          body.querySelector("[data-my-exam-change]").addEventListener("click", () => {
            db.remove("myExam");
            render();
          });
        } else {
          const picks = MY_EXAM_PICKS.map((id) => byId[id]).filter(Boolean);
          body.innerHTML = `
            <h2 id="myExamTitle" style="margin:0 0 6px">${esc(T.ask)}</h2>
            <p class="muted" style="margin:0 0 12px">${esc(T.hint)}</p>
            <div class="chip-wrap">
              ${picks.map((x) => `<button type="button" class="chip-filter" data-pick="${esc(x.id)}">${esc(x.name)}</button>`).join("")}
              <a class="chip-filter" href="exams">${esc(T.other)}</a>
            </div>`;
          body.querySelectorAll("[data-pick]").forEach((b) =>
            b.addEventListener("click", () => { choose(b.getAttribute("data-pick") || ""); render(); }));
        }
        if (home instanceof HTMLElement) home.hidden = false;
      };
      render();
    }

    // data/exams.json: `guide` is the slug of the exam's page (exams/<slug>).
    const pageExam = examPage && (exams.find((e) => e.id === examPage[1] && e.guide)
      || exams.find((e) => e.guide === examPage[1]));
    if (pageExam) {
      const id = pageExam.id;
      const hero = document.querySelector(".page-hero .container");
      if (!hero) return;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-soft btn-sm mt-2";
      const paint = () => {
        const mine = db.get("myExam") === id;
        btn.textContent = mine ? T.isSet : T.set;
        btn.disabled = mine;
      };
      btn.addEventListener("click", () => { choose(id); paint(); toast(T.isSet); });
      paint();
      hero.appendChild(btn);
    }
  }

  function initLiveFloat() {
    const page = document.body.dataset.page || "";
    // Result pages carry the full card right under the score instead.
    if (page === "home" || page === "result" || isQuizAttempt()) return;
    if (document.querySelector(".live-ribbon")) return;
    try { if (sessionStorage.getItem("hoa-live-float-off") === "1") return; } catch (e) {}

    const pill = document.createElement("aside");
    pill.className = "live-ribbon live-float";
    pill.setAttribute("aria-label", "Sunday live doubt session");
    pill.innerHTML = `
      <span class="ann-dot" aria-hidden="true"></span>
      <span class="lr-text" data-lf="text"></span>
      <a class="btn btn-sm btn-telegram" href="${TG_URL}" target="_blank" rel="noopener" data-telegram data-lf="join"></a>
      <button type="button" class="lf-x" data-lf-close>×</button>`;
    document.body.appendChild(pill);

    /** @type {Record<string, Record<string, string>>} */
    const TEXT = {
      en: { now: "We are LIVE now - ask your doubt", today: "Today 8 PM: LIVE doubt session",
            tomorrow: "Tomorrow 8 PM: LIVE doubt session", week: "LIVE doubts every Sunday 8 PM",
            join: "Join", close: "Hide" },
      pa: { now: "ਹੁਣ LIVE ਹਾਂ - doubt ਪੁੱਛੋ", today: "ਅੱਜ ਰਾਤ 8 ਵਜੇ LIVE doubt session",
            tomorrow: "ਕੱਲ੍ਹ ਰਾਤ 8 ਵਜੇ LIVE doubt session", week: "ਹਰ ਐਤਵਾਰ ਰਾਤ 8 ਵਜੇ LIVE doubts",
            join: "ਜੁੜੋ", close: "ਲੁਕਾਓ" },
    };
    const paint = () => {
      const t = TEXT[liveLang()];
      const state = liveState();
      const txt = pill.querySelector('[data-lf="text"]');
      const join = pill.querySelector('[data-lf="join"]');
      const x = pill.querySelector("[data-lf-close]");
      if (txt) txt.textContent = t[state];
      if (join) join.textContent = t.join + " →";
      if (x) x.setAttribute("aria-label", t.close);
      pill.setAttribute("lang", liveLang());
      pill.classList.toggle("is-live", state === "now");
      pill.classList.toggle("is-soon", state === "today" || state === "tomorrow");
    };
    paint();
    document.addEventListener("hoa:lang", paint);
    setInterval(paint, 60000);

    // On screen from the start - a student who never scrolls still sees it.
    requestAnimationFrame(() => pill.classList.add("is-on"));

    const close = pill.querySelector("[data-lf-close]");
    if (close) close.addEventListener("click", () => {
      pill.remove();
      try { sessionStorage.setItem("hoa-live-float-off", "1"); } catch (e) {}
    });
  }

  /** A quiz in progress: quiz.html and every quiz-*.html set page run the
   *  attempt in place (body data-page="quiz"), with the question palette on screen. */
  function isQuizAttempt() {
    return (document.body.dataset.page || "") === "quiz";
  }

  function initDownloadNudge() {
    if (isQuizAttempt()) return;
    let lastShown = 0;
    /** @type {HTMLElement | null} */
    let box = null;
    /** @type {number | undefined} */
    let hideTimer;

    const hide = () => {
      if (box) box.classList.remove("is-on");
    };
    const show = () => {
      const c = LIVE_CARD_COPY[liveLang()];
      if (!box) {
        box = document.createElement("div");
        box.className = "dl-nudge";
        box.setAttribute("role", "status");
        document.body.appendChild(box);
      }
      box.setAttribute("lang", liveLang());
      box.innerHTML = `
        <button type="button" class="dl-x" aria-label="${esc(c.close)}">×</button>
        <div class="dl-title">${esc(c.dlTitle)}</div>
        <div class="dl-sub">${esc(c.dlSub)}</div>
        <a class="btn btn-sm btn-telegram" href="${TG_URL}" target="_blank" rel="noopener" data-telegram>${esc(c.join)} →</a>`;
      const x = box.querySelector(".dl-x");
      if (x) x.addEventListener("click", hide);
      // next frame, so the slide-in transition runs
      requestAnimationFrame(() => box && box.classList.add("is-on"));
      window.clearTimeout(hideTimer);
      hideTimer = window.setTimeout(hide, 12000);
    };

    document.addEventListener("click", (e) => {
      const target = /** @type {Element | null} */ (e.target);
      const a = target && target.closest ? target.closest("a[href]") : null;
      if (!a) return;
      const href = (a.getAttribute("href") || "").split(/[?#]/)[0].toLowerCase();
      if (!a.hasAttribute("download") && !href.endsWith(".pdf")) return;
      const now = Date.now();
      if (now - lastShown < 60000) return;
      lastShown = now;
      show();
    });
  }

  /** An old study.html?subject=…&language=…&chapter=… link is 301'd by
      vercel.json to a study section page or a note, and Vercel carries the
      old query across. Those keys mean nothing on the new page (its
      canonical has none), so they are dropped from the address bar; any
      other parameter (utm_* included) is kept. */
  function tidyStudyUrl() {
    const onStudy = document.body.hasAttribute("data-study-page") ||
      /^\/(?:pa\/)?material-/.test(location.pathname);
    if (!onStudy || !location.search) return;
    const sp = new URLSearchParams(location.search);
    const old = ["subject", "language", "chapter", "region", "cat", "sub", "view"];
    if (!old.some((k) => sp.has(k))) return;
    old.forEach((k) => sp.delete(k));
    const q = sp.toString();
    history.replaceState(history.state, "",
      location.pathname + (q ? `?${q}` : "") + location.hash);
  }

  function init() {
    tidyStudyUrl();   // before analytics, so the page_view records the clean URL
    startAnalytics(); // first: gets the page_view queued before any UI work
    initAffiliateTracking(); // Books buy buttons, before any of them can render
    initFileHost();          // PDFs from the file host (R2), when one is set
    initGrowthTracking();    // Telegram, share, PDF, live, language (GA4)
    startClarity(); // Clarity is a no-op off the live domain (skips non-prod)
    renderChrome();
    initTheme();
    initLang();
    initLiveHeadline();
    initMyExam();          // home: which exam? / exam pages: make it mine
    initLiveCard();
    initLiveFloat();
    initDownloadNudge();
    initNav();
    initSearch();
    initReveal();
    initBackToTop();
    initTgRotators();
    initExitIntent();
    initServiceWorker();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  /* Names of the languages the data layer can carry. Latin names keep the
     `title=` text and single-language cards readable in either UI language;
     unknown codes fall back to their upper-case form, so a future
     `topic.ta.json` needs no edit here to show up. */
  const LANG_NAMES = {
    pa: "Punjabi", en: "English", hi: "Hindi", ta: "Tamil",
    mr: "Marathi", gu: "Gujarati",
  };
  /* The compact form used when a set ships in more than one language — the
     Punjabi-first pair the cards have always shown. */
  const LANG_SHORT = { pa: "ਪੰ", en: "EN" };

  /** Punjabi leads (the site's own language), everything else in code order. */
  const byDisplayOrder = (a, b) =>
    (a === "pa" ? 0 : 1) - (b === "pa" ? 0 : 1) || (a < b ? -1 : a > b ? 1 : 0);

  const langName = (code) =>
    LANG_NAMES[String(code || "").toLowerCase()] || String(code || "").toUpperCase();

  /**
   * Availability pill for a question set. Markup is returned ONLY from what
   * data/index.json reports the set really ships in (`topic.variants`), so the
   * interface never advertises a translation that is not actually on disk:
   *
   *   two languages  ->  `ਪੰ · EN` plus a title naming both (unchanged)
   *   one language   ->  nothing, unless the caller passes `{single: true}`,
   *                      which makes a subject card say which language it is in
   *
   * Colours come from `.badge`, which already resolves correctly in light and
   * dark themes.
   */
  function langBadge(variants, opts) {
    const langs = Object.keys(variants || {}).sort(byDisplayOrder);
    if (!langs.length) return "";
    if (langs.length === 1) {
      if (!opts || !opts.single) return "";
      return `<span class="badge badge-lang">${langName(langs[0])}</span>`;
    }
    const names = langs.map(langName);
    const title = `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
    const short = langs
      .map((c) => LANG_SHORT[String(c).toLowerCase()] || String(c).toUpperCase())
      .join(" · ");
    return (
      `<span class="badge badge-lang" ` +
      `title="Published in ${title} — switch inside the test">` +
      `${short}</span>`
    );
  }

  /* ============================================ MOCK: SEEN QUESTIONS ==== */
  /* Every question a mock test has served, so the next mock serves fresh
     ones. A question is identified by subject/topic/position - the same in
     every language edition (variants must agree on order), so switching to
     Punjabi never makes an English-seen question look new. Stored as short
     FNV-1a hashes in recency order (oldest first); when a pool runs dry the
     oldest-seen questions come back first. Read by mock.js and quiz.js. */
  const SEEN_KEY = "mockSeen";
  const SEEN_MAX = 20000;
  const seenHash = (s) => {
    let h = 0x811c9dc5;
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return h.toString(36);
  };
  const seen = {
    /** Hash for question #n (1-based) of a topic. */
    key: (subject, topicId, n) => seenHash(`${subject}/${topicId}#${n}`),
    /** Map hash -> recency rank (0 = seen longest ago). */
    ranks() {
      const raw = String(db.get(SEEN_KEY, "") || "");
      const m = new Map();
      raw.split(",").forEach((h, i) => { if (h) m.set(h, i); });
      return m;
    },
    /** Mark hashes as just seen (moved to the most-recent end). */
    add(hashes) {
      const m = seen.ranks();
      hashes.forEach((h) => m.delete(h));
      const list = [...m.keys(), ...hashes];
      db.set(SEEN_KEY, list.slice(-SEEN_MAX).join(","));
    },
    count: () => seen.ranks().size,
    clear: () => db.remove(SEEN_KEY),
  };

  return {
    seen,
    db, loadIndex, loadQuestions, normalizeQuestions, loadStudySubjects, questionHtml,
    toast, esc, seo, countUp, fmtTime, uid, langBadge, hubHref, quizHref,
    fileUrl,
    /* The one search index builder, and the sections it folds in. search.html
       reads both so the full-page search and the Ctrl+K overlay agree on what
       exists and where it lives. */
    searchEntries, SEARCH_DESTINATIONS,
    /* Punjabi-first interface language. quiz.js reads `lang.get()` so the
       QUESTION file it opens matches the language the chrome is showing. */
    lang: { get: getLang, apply: applyLang, page: pageLang, go: gotoLang },
    bookmarks, progress, achievements, leaderboard,
    analytics: {
      id: GA_ID,
      init: initAnalytics,
      start: startAnalytics,
      track,
      get status() { return gaStatus; },
    },
    clarity: {
      id: CLARITY_ID,
      productionHosts: CLARITY_PRODUCTION_HOSTS.slice(),
      init: initClarity,
      start: startClarity,
      get status() { return clarityStatus; },
    },
  };
})();

window.HOA = HOA;
