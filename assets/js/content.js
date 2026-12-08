/* ============================================================================
 * content.js | House of Aspirants - Competitive Exam Learning Platform
 * ----------------------------------------------------------------------------
 * Behaviour for the Markdown-generated pages (notes, magazine, strategy,
 * sessions, recruitment): copy-link sharing and a table-of-contents
 * scrollspy.
 *
 * Deliberately tiny and dependency-free:
 *   • Share buttons are plain <a> links, so WhatsApp / Telegram / X sharing
 *     already works without JavaScript - this file only adds "Copy link".
 *   • No third-party SDK is ever loaded; nothing here runs before paint.
 *
 * Loaded (defer) after core.js on every generated page.
 * ========================================================================== */
(() => {
  "use strict";

  const toast = (msg) => {
    if (window.HOA && typeof HOA.toast === "function") HOA.toast(msg);
  };

  const fallbackCopy = (text) => {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (e) {
      return false;
    }
  };

  /* ------------------------------------------------- copy the page link -- */
  document.addEventListener("click", (e) => {
    const btn = e.target.closest('[data-share="copy"]');
    if (!btn) return;
    e.preventDefault();
    const row = btn.closest("[data-share-url]");
    const url = (row && row.dataset.shareUrl) || location.href;
    const done = () => {
      toast("Link copied");
      const label = btn.textContent;
      btn.textContent = "✓ Copied";
      setTimeout(() => { btn.textContent = label; }, 1800);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(done).catch(() => {
        if (fallbackCopy(url)) done();
        else toast("Copy failed - select the address bar instead");
      });
    } else if (fallbackCopy(url)) {
      done();
    } else {
      toast("Copy failed - select the address bar instead");
    }
  });

  /* ------------------------------------------------- TOC scrollspy ------- */
  /* Highlights the section currently under the reading position. Pure
     enhancement: the anchors jump correctly with this file blocked. */
  const toc = document.querySelector(".doc-toc");
  if (!toc || !("IntersectionObserver" in window)) return;

  // English pages use fragment links (#section); the Punjabi edition publishes
  // under /pa/ with <base href="/">, so its anchors carry the full page URL.
  // Both spellings resolve through `a.hash`.
  const links = Array.from(toc.querySelectorAll("a[href]"));
  const targets = links
    .map((a) => document.getElementById(decodeURIComponent(a.hash.slice(1))))
    .filter(Boolean);
  if (!targets.length) return;

  const setActive = (id) => {
    links.forEach((a) => {
      a.classList.toggle("is-active", decodeURIComponent(a.hash.slice(1)) === id);
    });
  };

  const visible = new Set();
  const io = new IntersectionObserver(
    (entries) => {
      entries.forEach((en) => {
        if (en.isIntersecting) visible.add(en.target.id);
        else visible.delete(en.target.id);
      });
      const first = targets.find((t) => visible.has(t.id));
      if (first) setActive(first.id);
    },
    { rootMargin: "-15% 0px -70% 0px", threshold: 0 }
  );
  targets.forEach((t) => io.observe(t));
  setActive(targets[0].id);
})();

/* ============================================================================
 * Language folders (hub pages)
 * ----------------------------------------------------------------------------
 * A hub that holds the same guides in English and in Punjabi shows two folder
 * buttons. The list then shows one language at a time - the folder the reader
 * last opened, else the site language from the header toggle (Punjabi by
 * default). Cards carry data-lang; CSS hides the other language.
 * ========================================================================== */
(() => {
  "use strict";
  const box = document.querySelector("[data-lang-folders]");
  const list = document.querySelector("[data-filter-list]");
  if (!box || !list) return;
  const KEY = "hoa-folder-lang";
  let start = null;
  try { start = localStorage.getItem(KEY); } catch (e) { start = null; }
  if (start !== "en" && start !== "pa") {
    start = document.documentElement.getAttribute("data-lang") === "en" ? "en" : "pa";
  }
  const set = (lang, save) => {
    list.setAttribute("data-lang-view", lang);
    box.querySelectorAll("[data-lang-folder]").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.getAttribute("data-lang-folder") === lang)));
    if (save) { try { localStorage.setItem(KEY, lang); } catch (e) { /* private mode */ } }
    document.dispatchEvent(new CustomEvent("hoa:folder", { detail: { lang } }));
  };
  box.addEventListener("click", (e) => {
    const b = /** @type {Element} */ (e.target).closest("[data-lang-folder]");
    if (b) set(b.getAttribute("data-lang-folder") === "en" ? "en" : "pa", true);
  });
  set(start, false);
})();

/* ============================================================================
 * List filters (Phase 4)
 * ----------------------------------------------------------------------------
 * The chip bar above every listing that has something to filter. Each chip is
 * a plain <button> with aria-pressed, the rows carry their facet values as
 * data-f-* attributes, and everything runs locally on the DOM that already
 * shipped - no fetch, no layout thrash, no request.
 *
 * Selection is OR inside a facet (Punjab Police OR PSSSB) and AND across
 * facets (Punjab Police AND English), which is how an aspirant actually narrows
 * a list.
 * ========================================================================== */
(() => {
  "use strict";
  const bar = document.querySelector("[data-filter-bar]");
  const list = document.querySelector("[data-filter-list]");
  if (!bar || !list) return;

  const rows = Array.from(list.children).filter((el) =>
    Array.from(el.attributes).some((a) => a.name.startsWith("data-f-"))
  );
  if (!rows.length) return;

  const chips = Array.from(bar.querySelectorAll("[data-filter-facet]"));
  const reset = bar.querySelector("[data-filter-reset]");
  const count = bar.querySelector("[data-filter-count]");
  const active = Object.create(null);
  const total = rows.length;

  const apply = () => {
    let shown = 0;
    const view = list.getAttribute("data-lang-view");
    const inView = (row) => !view || (row.getAttribute("data-lang") || "en") === view;
    const visible = rows.filter(inView).length;
    for (const row of rows) {
      let ok = true;
      for (const facet of Object.keys(active)) {
        const chosen = active[facet];
        if (!chosen || !chosen.size) continue;
        const have = new Set(
          (row.getAttribute("data-f-" + facet) || "")
            .split(/\s+/)
            .filter(Boolean)
        );
        let hit = false;
        for (const v of chosen) if (have.has(v)) { hit = true; break; }
        if (!hit) { ok = false; break; }
      }
      row.classList.toggle("is-filtered-out", !ok);
      if (ok && inView(row)) shown += 1;
    }
    if (count) {
      count.textContent =
        shown === visible ? visible + " shown" : shown + " of " + visible + " shown";
      count.classList.toggle("is-muted", shown === visible);
    }
    if (reset) reset.hidden = !chips.some((c) => c.getAttribute("aria-pressed") === "true");
  };

  bar.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-filter-facet]");
    if (chip) {
      const facet = chip.getAttribute("data-filter-facet");
      const value = chip.getAttribute("data-filter-value");
      const chosen = active[facet] || (active[facet] = new Set());
      if (chosen.has(value)) chosen.delete(value);
      else chosen.add(value);
      chip.setAttribute("aria-pressed", chosen.has(value) ? "true" : "false");
      apply();
      return;
    }
    if (e.target.closest("[data-filter-reset]")) {
      for (const facet of Object.keys(active)) active[facet].clear();
      chips.forEach((c) => c.setAttribute("aria-pressed", "false"));
      apply();
    }
  });

  document.addEventListener("hoa:folder", apply);
  apply();
})();

/* ============================================================================
 * search.html - results over the same corpus as the Ctrl+K overlay
 * ----------------------------------------------------------------------------
 * The GET form works with JavaScript off (the query rides in ?q=). This only
 * fills the results box, after paint, with one lazy fetch - first paint never
 * waits for it.
 * ========================================================================== */
(() => {
  "use strict";
  const box = document.querySelector("[data-search-results]");
  if (!box) return;
  const input = document.getElementById("search-q");
  const q = new URLSearchParams(location.search).get("q") || "";
  const term = q.trim();
  if (input) input.value = q;
  if (!term) return;

  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
    );
  const LABEL = {
    notes: "Study note", "current-affairs": "Current affairs",
    magazine: "Magazine issue", strategy: "Exam guide", sessions: "Live session",
    recruitment: "Recruitment", blogs: "Blog", news: "News",
    announcements: "Announcement", "personal-notes": "Personal note",
    "subject-guides": "Subject guide", "topic-guides": "Topic guide",
    "daily-practice": "Daily practice", "success-stories": "Success story",
    "book-recommendations": "Book recommendation", guide: "Study guide",
    exam: "Exam",
  };

  /* Structural destinations come from HOA.searchEntries(), the same builder
     the Ctrl+K overlay uses. Before this, search.html only ever searched the
     document corpus, so the platform's own subjects, chapters and sections
     were invisible here — typing "General Knowledge" or "Mock Tests" found
     nothing. `topic` reads as Expected MCQs because that is what a set is. */
  const KIND = {
    subject: "Subject", category: "Category", topic: "Expected MCQs",
    hub: "Section", book: "Book", "study-material": "Study Material",
  };

  box.innerHTML = '<p class="search-meta">Searching…</p>';
  const toks = term.toLowerCase().split(/\s+/).filter(Boolean);
  const every = (hay) => toks.every((t) => hay.includes(t));
  const corpusReq = fetch("data/search-index.json")
    .then((r) => (r.ok ? r.json() : { items: [] }))
    .catch(() => ({ items: [] }));
  const entriesReq =
    window.HOA && typeof window.HOA.searchEntries === "function"
      ? window.HOA.searchEntries()
      : Promise.resolve([]);

  Promise.all([corpusReq, entriesReq])
    .then(([data, entries]) => {
      /* Destinations rank first: when a student types the exact name of a
         subject or a section, that is what they meant, and a document that
         merely mentions it is a lesser answer. A row may carry its own
         `hay` (the books do, so an author or a publisher finds them) and
         falls back to its label exactly as it always has. */
      const dest = entries
        .filter((e) => every(String(e.hay || e.label || "").toLowerCase()))
        .map((e) => ({
          href: e.href,
          eyebrow:
            (KIND[e.type] || "Section") +
            (e.type === "topic" && e.count ? " · " + e.count + " Q" : ""),
          title: e.label,
          desc: e.sub || "",
        }));

      /* Weighted exactly as the overlay is: every word of the query must land
         somewhere, and a title hit outranks a word buried in a body
         paragraph — so both surfaces also agree on the order. */
      const docs = (data.items || [])
        .map((row) => {
          const hay = {
            title: String(row.t || "").toLowerCase(),
            fields: [(row.g || []).join(" "), (row.s || []).join(" "),
                     (row.e || []).join(" "), row.c || "",
                     (row.w || []).join(" "), row.a || "", row.f || ""]
              .join(" ").toLowerCase(),
            desc: (String(row.d || "") + " " + String(row.m || "")).toLowerCase(),
            body: String(row.b || "").toLowerCase(),
          };
          let s = 0;
          for (const tk of toks) {
            let t = 0;
            if (hay.title.includes(tk)) t = 6;
            else if (hay.fields.includes(tk)) t = 4;
            else if (hay.desc.includes(tk)) t = 2;
            else if (hay.body.includes(tk)) t = 1;
            if (!t) { s = 0; break; }
            s += t;
          }
          return s ? { row, s } : null;
        })
        .filter(Boolean)
        .sort((a, b) => b.s - a.s || String(a.row.t).localeCompare(String(b.row.t)))
        .map((x) => x.row);

      if (!dest.length && !docs.length) {
        box.innerHTML =
          '<div class="empty-state"><span class="es-icon" aria-hidden="true">🔎</span>' +
          "<h3>No match for &ldquo;" + esc(term) + "&rdquo;</h3>" +
          "<p>Try a subject (Punjab GK), an exam (Punjab Police) or a tag " +
          "(current affairs) - subjects, chapters, sections and the document " +
          "corpus are all searched by title, summary, keywords, subject, " +
          "category, author and body.</p></div>";
        return;
      }
      box.innerHTML =
        '<p class="search-meta">' + (dest.length + docs.length) +
        " result(s) for &ldquo;" + esc(term) + "&rdquo;</p>" +
        '<div class="grid grid-3">' +
        dest.map((r) =>
          '<a class="card card-pad" href="' + esc(r.href) + '">' +
          '<span class="eyebrow">' + esc(r.eyebrow) + "</span>" +
          "<h3>" + esc(r.title) + "</h3>" +
          '<p class="muted">' + esc(r.desc) + "</p>" +
          '<p class="ilink">Open →</p></a>'
        ).join("") +
        docs.slice(0, 60).map((row) => {
          const href = String(row.u || "").replace(/^\//, "");
          return (
            '<a class="card card-pad" href="' + esc(href) + '">' +
            '<span class="eyebrow">' + esc(LABEL[row.k] || "Document") +
            (row.a ? " · " + esc(row.a) : "") + "</span>" +
            "<h3>" + esc(row.t || "") + "</h3>" +
            '<p class="muted">' + esc(row.d || "") + "</p>" +
            '<p class="ilink">Read →</p></a>'
          );
        }).join("") +
        "</div>";
    })
    .catch(() => {
      box.innerHTML =
        '<p class="search-meta">The search index could not be loaded - ' +
        'use the archives to browse everything published.</p>';
    });
})();

/* ============================================================================
 * PDF reader loader
 * ----------------------------------------------------------------------------
 * A page with an inline reader (.pdf-reader) or a "Read" button
 * ([data-pdf-preview]) gets assets/js/pdf-reader.js, fetched from the same
 * folder as this file. Pages without one never download it.
 * ========================================================================== */
(() => {
  "use strict";
  if (!document.querySelector(".pdf-reader[data-pdf-src], [data-pdf-preview]")) return;
  const me = document.querySelector('script[src*="assets/js/content.js"]');
  const s = document.createElement("script");
  s.src = me ? me.src.replace(/content\.js(\?.*)?$/, "pdf-reader.js") : "/assets/js/pdf-reader.js";
  s.defer = true;
  document.head.appendChild(s);
})();

/* ============================================================================
 * /exams - the exam directory
 * ----------------------------------------------------------------------------
 * One search box over every exam card (English and Punjabi names, the post's
 * board and its guide summary all ride in data-exam-search), board sections
 * that hide when nothing in them matches, and board chips that follow the
 * language folder. Pure DOM, no fetch.
 * ========================================================================== */
(() => {
  "use strict";
  const dir = document.querySelector("[data-exam-dir]");
  const input = /** @type {HTMLInputElement|null} */ (document.querySelector("[data-exam-search-input]"));
  if (!dir || !input) return;
  const finder = input.closest(".exam-finder");
  const host = finder ? finder.parentElement : null;
  const empty = document.querySelector("[data-exam-empty]");
  const boards = Array.from(dir.querySelectorAll("[data-exam-board]"));
  const fold = (s) => String(s || "").toLowerCase().normalize("NFC").replace(/\s+/g, " ").trim();

  const syncLang = () => {
    if (host) host.setAttribute("data-exam-lang", dir.getAttribute("data-lang-view") || "en");
  };

  const apply = () => {
    const toks = fold(input.value).split(" ").filter(Boolean);
    const view = dir.getAttribute("data-lang-view");
    let shown = 0;
    for (const board of boards) {
      let inBoard = 0;
      board.querySelectorAll("[data-exam-search]").forEach((card) => {
        const hay = card.getAttribute("data-exam-search") || "";
        const ok = toks.every((t) => hay.includes(t));
        card.classList.toggle("is-filtered-out", !ok);
        if (ok && (!view || card.getAttribute("data-lang") === view)) inBoard += 1;
      });
      board.classList.toggle("is-filtered-out", inBoard === 0);
      shown += inBoard;
    }
    if (empty) empty.hidden = shown > 0;
  };

  input.addEventListener("input", apply);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { input.value = ""; apply(); }
  });
  document.addEventListener("hoa:folder", () => { syncLang(); apply(); });
  syncLang();
  apply();
})();

/* "New" on a subject page's chapter cards: a chapter published in the last
 * 7 days. Worked out here, from each card's data-published date, so the
 * built HTML never changes just because a day has passed. */
(() => {
  const cards = document.querySelectorAll(".chapter-card[data-published]");
  if (!cards.length) return;
  const label = document.documentElement.lang === "pa" ? "ਨਵਾਂ" : "New";
  const week = 7 * 24 * 60 * 60 * 1000;
  const now = Date.now();
  cards.forEach((card) => {
    const iso = card.getAttribute("data-published") || "";
    const when = Date.parse(iso + "T00:00:00+05:30");
    if (Number.isNaN(when) || now - when > week || when > now + week) return;
    const slot = card.querySelector(".chapter-badges");
    if (!slot) return;
    const badge = document.createElement("span");
    badge.className = "badge badge-success";
    badge.textContent = label;
    slot.appendChild(badge);
  });
})();
