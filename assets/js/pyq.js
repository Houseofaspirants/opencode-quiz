// @ts-check
/* ============================================================================
 * pyq.js | House of Aspirants - Competitive Exam Learning Platform
 * ----------------------------------------------------------------------------
 * pyq.html - every previous year paper, arranged by who conducts the exam.
 *
 * One source: data/pyq-manifest.json (written by scripts/pyq_collection.py).
 * Each exam folder under content/previous-year-questions/<exam>/ is one card,
 * filed under its organisation (Punjab Police, PSSSB, PPSC), with the years on
 * record and one button to pyq/<slug>/index.html, named after what that page
 * is: the paper's analysis, the trend with every paper, or the PDF table.
 * A new folder or a new PDF shows up here on the next publish - nothing on
 * this page is written by hand.
 * ========================================================================== */
(() => {
  "use strict";
  const grid = document.getElementById("pyqPapers");
  if (!grid) return;
  const search = /** @type {HTMLInputElement|null} */ (document.getElementById("pyqSearch"));
  const chipsBox = document.getElementById("pyqOrgs");
  const stats = document.getElementById("pyqStats");

  /** @param {unknown} s */
  const esc = (s) =>
    String(s).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] || c));

  const ORDER = ["Punjab Police", "PSSSB", "PPSC"];
  /** @type {Record<string, string>} */
  const ORG_NAME = {
    "Punjab Police": "Punjab Police",
    PSSSB: "PSSSB · Subordinate Services Selection Board, Punjab",
    PPSC: "PPSC · Punjab Public Service Commission",
  };
  /** @type {Record<string, string>} */
  const ORG_PA = {
    "Punjab Police": "ਪੰਜਾਬ ਪੁਲਿਸ",
    PSSSB: "ਅਧੀਨ ਸੇਵਾਵਾਂ ਚੋਣ ਬੋਰਡ",
    PPSC: "ਪੰਜਾਬ ਲੋਕ ਸੇਵਾ ਕਮਿਸ਼ਨ",
  };

  // One language per heading: the site language picks English or Punjabi
  // instead of printing both names side by side.
  let pa = document.documentElement.getAttribute("data-lang") !== "en";

  /** @type {any[]} */
  let exams = [];
  let org = "all";
  let query = "";

  const orgRank = (/** @type {string} */ o) => {
    const i = ORDER.indexOf(o);
    return i < 0 ? ORDER.length : i;
  };

  /** What the card opens, in one button: the paper's analysis, the trend with
   *  every paper, the paper cards, or the PDF table. @param {any} e */
  function action(e) {
    const a = e.analysis;
    if (!a) return pa ? "PDF ਡਾਊਨਲੋਡ" : "Download PDFs";
    if (a.kind === "trend") return pa ? "ਟਰੈਂਡ ਤੇ ਸਾਰੇ ਪੇਪਰ" : "Trend and all papers";
    if (a.kind === "papers") return pa ? "ਸਾਰੇ ਪੇਪਰਾਂ ਦਾ ਵਿਸ਼ਲੇਸ਼ਣ" : "Analysis of every paper";
    return pa ? "ਪੇਪਰ ਵਿਸ਼ਲੇਸ਼ਣ" : "Paper analysis";
  }

  /** @param {any} e */
  function card(e) {
    const years = (e.papers || [])
      .filter((/** @type {any} */ p) => p.papers && p.papers.length)
      .map((/** @type {any} */ p) => p.year);
    const keys = e.keyFiles != null ? e.keyFiles : e.keys;
    const chips = years.length
      ? years.map((/** @type {string} */ y) => `<span class="pyq-year">${esc(y)}</span>`).join("")
      : `<span class="pyq-year pyq-year-none">${pa ? "ਸਿਰਫ਼ ਸਿਲੇਬਸ" : "Syllabus only"}</span>`;
    const facts = e.analysis
      ? pa
        ? `${e.analysis.questions} ਸਵਾਲਾਂ ਦਾ ਵਿਸ਼ਲੇਸ਼ਣ · ${e.count + keys} PDF`
        : `${e.analysis.questions} questions analysed · ${e.count + keys} PDFs`
      : pa
        ? `${e.count} ਪੇਪਰ · ${keys} ਆਂਸਰ ਕੀ`
        : `${e.count} paper${e.count === 1 ? "" : "s"} · ${keys} answer key${keys === 1 ? "" : "s"}`;
    return `<article class="card card-pad pyq-exam">
      <h3><a href="${esc(e.file)}">${esc(e.title.replace(/ (Previous Year Papers|Papers & Syllabus|Papers)$/, ""))}</a></h3>
      <div class="pyq-years" aria-label="Years on record">${chips}</div>
      <p class="text-sm muted"${pa ? ' lang="pa"' : ""}>${facts}</p>
      <p class="btn-row" style="margin-bottom:0">
        <a class="btn ${e.analysis ? "btn-primary" : "btn-soft"}" href="${esc(e.file)}"${pa ? ' lang="pa"' : ""}>${action(e)} &rarr;</a>
      </p>
    </article>`;
  }

  /** @param {any} e */
  const matches = (e) => {
    if (org !== "all" && e.organization !== org) return false;
    if (!query) return true;
    const hay = `${e.title} ${e.organization} ${(e.papers || []).map((/** @type {any} */ p) => p.year).join(" ")}`.toLowerCase();
    return query.split(/\s+/).every((w) => hay.includes(w));
  };

  function render() {
    const shown = exams.filter(matches);
    if (!exams.length) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">
        <div class="es-icon">📄</div>
        <h3>No previous year paper published yet</h3>
        <p>Papers appear here on the next publish, filed under their exam and their year.</p></div>`;
      return;
    }
    if (!shown.length) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">
        <div class="es-icon">🔎</div>
        <h3>No exam matches “${esc(query)}”</h3>
        <p>Try a shorter word, such as <em>clerk</em>, <em>patwari</em> or <em>2023</em>.</p></div>`;
      return;
    }
    /** @type {Map<string, any[]>} */
    const groups = new Map();
    shown
      .slice()
      .sort((a, b) => orgRank(a.organization) - orgRank(b.organization) || a.title.localeCompare(b.title))
      .forEach((e) => {
        if (!groups.has(e.organization)) groups.set(e.organization, []);
        /** @type {any[]} */ (groups.get(e.organization)).push(e);
      });
    grid.innerHTML = [...groups.entries()]
      .map(([o, list]) => {
        const n = list.reduce((s, e) => s + e.count, 0);
        return `<section class="pyq-group" style="grid-column:1/-1" aria-label="${esc(o)}">
          <h2 class="pyq-group-title"${pa && ORG_PA[o] ? ' lang="pa"' : ""}>${esc((pa && ORG_PA[o]) || ORG_NAME[o] || o)}
            <span class="pyq-group-count">${list.length} exam${list.length === 1 ? "" : "s"} · ${n} paper${n === 1 ? "" : "s"}</span></h2>
          <div class="grid grid-3">${list.map(card).join("")}</div>
        </section>`;
      })
      .join("");
  }

  function renderChips() {
    if (!chipsBox) return;
    const orgs = [...new Set(exams.map((e) => e.organization))].sort((a, b) => orgRank(a) - orgRank(b));
    const btn = (/** @type {string} */ id, /** @type {string} */ label) =>
      `<button type="button" class="filter-chip" data-org="${esc(id)}" aria-pressed="${org === id}">${esc(label)}</button>`;
    chipsBox.innerHTML =
      btn("all", "All exams") +
      orgs.map((o) => btn(o, `${o} (${exams.filter((e) => e.organization === o).length})`)).join("");
  }

  chipsBox?.addEventListener("click", (ev) => {
    const b = /** @type {HTMLElement} */ (ev.target).closest("[data-org]");
    if (!b) return;
    org = b.getAttribute("data-org") || "all";
    renderChips();
    render();
  });
  document.addEventListener("hoa:lang", (ev) => {
    pa = /** @type {CustomEvent} */ (ev).detail?.lang !== "en";
    if (exams.length) render();
  });
  search?.addEventListener("input", () => {
    query = search.value.trim().toLowerCase();
    render();
  });

  fetch("data/pyq-manifest.json", { cache: "no-cache" })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null)
    .then((m) => {
      exams = (m && m.exams) || [];
      if (stats && m) {
        const keys = exams.reduce((s, e) => s + (e.keyFiles != null ? e.keyFiles : e.keys), 0);
        const done = exams.reduce((s, e) => s + (e.analysis ? e.analysis.papers : 0), 0);
        const paint = () => {
          stats.textContent = pa
            ? `${exams.length} ਇਮਤਿਹਾਨ · ${done} ਪੇਪਰਾਂ ਦਾ ਪੂਰਾ ਵਿਸ਼ਲੇਸ਼ਣ · ${m.papers} ਪ੍ਰਸ਼ਨ ਪੱਤਰ ਤੇ ${keys} ਆਂਸਰ ਕੀ ਡਾਊਨਲੋਡ ਲਈ`
            : `${exams.length} exams · ${done} papers fully analysed · ${m.papers} question papers and ${keys} answer keys to download`;
        };
        paint();
        document.addEventListener("hoa:lang", paint);
      }
      renderChips();
      render();
    });
})();
