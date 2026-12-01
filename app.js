(() => {
  "use strict";

  const PAGE_SIZE = 50;
  const MAX_TIMELINE_YEARS = 12;

  const RISK_ORDER = [
    "Low risk",
    "New Class",
    "Potential Risk",
    "Appears stopped",
  ];

  const RISK_INFO = {
    "Low risk": {
      cls: "low",
      explanation:
        "Reliable, recurring course with a strong history of being offered every year or most years.",
    },
    "New Class": {
      cls: "new-class",
      explanation:
        "Recently introduced course (first seen in the last 1–2 academic years) — too new to have an established offering pattern yet.",
    },
    "Potential Risk": {
      cls: "potential-risk",
      explanation:
        "Irregular, rare, or returning after a big gap — don't count on it being offered again soon.",
    },
    "Appears stopped": {
      cls: "stopped",
      explanation:
        "Not listed for Spring 2027 and has not been offered in 3+ academic years.",
    },
  };

  const state = {
    meta: null,
    courses: [],
    courseById: new Map(),
    backtest: null,
    backtestError: false,

    query: "",
    scope: "all", // "all" | "s27"
    risk: "",
    term: "",
    subject: "",

    filtered: [],
    visibleCount: PAGE_SIZE,
    selectedCourseId: null,
  };

  // DOM references
  const els = {
    subtitle: document.getElementById("site-subtitle"),
    searchInput: document.getElementById("search-input"),
    scopeAll: document.getElementById("scope-all"),
    scopeS27: document.getElementById("scope-s27"),
    countAll: document.getElementById("count-all"),
    countS27: document.getElementById("count-s27"),
    filterRisk: document.getElementById("filter-risk"),
    filterTerm: document.getElementById("filter-term"),
    filterSubject: document.getElementById("filter-subject"),
    clearFiltersBtn: document.getElementById("clear-filters-btn"),
    statusBanner: document.getElementById("status-banner"),
    emptyState: document.getElementById("empty-state"),
    backtestToggleBtn: document.getElementById("backtest-toggle-btn"),
    backtestContent: document.getElementById("backtest-content"),
    detailSection: document.getElementById("detail-section"),
    backToResultsBtn: document.getElementById("back-to-results-btn"),
    courseDetailCard: document.getElementById("course-detail-card"),
    resultsSection: document.getElementById("results-section"),
    resultsCount: document.getElementById("results-count"),
    resultsList: document.getElementById("results-list"),
    resultsEmpty: document.getElementById("results-empty"),
    emptyClearBtn: document.getElementById("empty-clear-btn"),
    loadMoreWrap: document.getElementById("load-more-wrap"),
    loadMoreBtn: document.getElementById("load-more-btn"),
    themeToggle: document.getElementById("theme-toggle"),
    themeToggleText: document.getElementById("theme-toggle-text"),
  };

  // ---------- Theme ----------

  function getPreferredTheme() {
    try {
      const saved = localStorage.getItem("theme");
      if (saved === "light" || saved === "dark") return saved;
    } catch {
      // Ignore storage errors (private mode, etc.)
    }
    return window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function applyTheme(theme) {
    const next = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    if (els.themeToggle) {
      const other = next === "dark" ? "light" : "dark";
      els.themeToggle.setAttribute("aria-label", `Switch to ${other} mode`);
    }
    if (els.themeToggleText) {
      els.themeToggleText.textContent =
        next === "dark" ? "Light mode" : "Dark mode";
    }
  }

  function toggleTheme() {
    const current =
      document.documentElement.getAttribute("data-theme") === "dark"
        ? "dark"
        : "light";
    const next = current === "dark" ? "light" : "dark";
    applyTheme(next);
    try {
      localStorage.setItem("theme", next);
    } catch {
      // Ignore storage errors
    }
  }

  // ---------- Helpers ----------

  function escapeHtml(str) {
    if (str == null) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatNumber(n) {
    return typeof n === "number" ? n.toLocaleString("en-US") : String(n ?? "");
  }

  function formatPct(rate) {
    if (typeof rate !== "number" || Number.isNaN(rate)) return "—";
    return `${Math.round(rate * 100)}%`;
  }

  function formatSeason(seasonCode) {
    if (!seasonCode || String(seasonCode).length !== 6) return String(seasonCode || "Unknown");
    const s = String(seasonCode);
    const year = s.slice(0, 4);
    const term = s.slice(4, 6);
    if (term === "01") return `Spring ${year}`;
    if (term === "02") return `Summer ${year}`;
    if (term === "03") return `Fall ${year}`;
    return s;
  }

  function shortYear(year) {
    return `'${String(year).slice(-2)}`;
  }

  function getRiskMeta(risk) {
    return (
      RISK_INFO[risk] || {
        cls: "stopped",
        explanation: "Historical offering risk classification based on past Yale College seasons.",
      }
    );
  }

  function normalizeCompact(str) {
    return String(str || "")
      .toLowerCase()
      .replace(/[^a-z0-9]/g, "");
  }

  function parseHashCourseId() {
    const hash = window.location.hash || "";
    const match = hash.match(/^#course=([^&]+)$/);
    return match ? decodeURIComponent(match[1]) : null;
  }

  function setHashCourseId(id) {
    const target = id != null ? `#course=${id}` : "";
    if (window.location.hash !== target) {
      if (target) {
        window.history.pushState(null, "", target);
      } else {
        window.history.pushState(null, "", window.location.pathname + window.location.search);
      }
    }
  }

  function isPreliminarySeason(seasonCode) {
    const latest = (state.meta && state.meta.latest_season) || "202701";
    return String(seasonCode) === String(latest);
  }

  // ---------- Indexing & Filtering ----------

  function indexCourses(rawCourses) {
    const subjectsSet = new Set();
    const termsSet = new Set();
    const byId = new Map();

    const indexed = rawCourses.map((c) => {
      const codes = Array.isArray(c.codes) ? c.codes : [];
      const histCodes = Array.isArray(c.hist_codes) ? c.hist_codes : [];
      const subjects = Array.isArray(c.subjects) ? c.subjects : [];
      const title = c.title || "";

      for (const subj of subjects) {
        if (subj) subjectsSet.add(subj);
      }
      if (c.term) termsSet.add(c.term);

      const codeLower = codes.map((x) => x.toLowerCase());
      const codeCompact = codes.map(normalizeCompact);
      const histLower = histCodes.map((x) => x.toLowerCase());
      const histCompact = histCodes.map(normalizeCompact);
      const subjectsLower = subjects.map((x) => x.toLowerCase());

      const item = {
        ...c,
        _search: {
          titleLower: title.toLowerCase(),
          titleCompact: normalizeCompact(title),
          codeLower,
          codeCompact,
          histLower,
          histCompact,
          subjectsLower,
        },
      };
      byId.set(String(c.id), item);
      return item;
    });

    state.courses = indexed;
    state.courseById = byId;

    populateSubjectFilter(Array.from(subjectsSet).sort());
    ensureTermOptions(termsSet);
  }

  function populateSubjectFilter(subjects) {
    const frag = document.createDocumentFragment();
    for (const subj of subjects) {
      const opt = document.createElement("option");
      opt.value = subj;
      opt.textContent = subj;
      frag.appendChild(opt);
    }
    els.filterSubject.appendChild(frag);
  }

  function ensureTermOptions(termsSet) {
    const existing = new Set(
      Array.from(els.filterTerm.options).map((o) => o.value)
    );
    const extras = Array.from(termsSet)
      .filter((t) => t && !existing.has(t))
      .sort();
    for (const t of extras) {
      const opt = document.createElement("option");
      opt.value = t;
      opt.textContent = t;
      els.filterTerm.appendChild(opt);
    }
  }

  function hasActiveBrowseState() {
    return Boolean(
      state.query.trim() ||
        state.scope === "s27" ||
        state.risk ||
        state.term ||
        state.subject
    );
  }

  function scoreCourseMatch(course, qLower, qCompact, tokens) {
    if (!qLower) return 1;
    const s = course._search;

    // Exact code match
    for (let i = 0; i < s.codeCompact.length; i++) {
      if (s.codeCompact[i] === qCompact || s.codeLower[i] === qLower) return 100;
    }
    // Exact historical code match
    for (let i = 0; i < s.histCompact.length; i++) {
      if (s.histCompact[i] === qCompact || s.histLower[i] === qLower) return 95;
    }
    // Prefix code match
    for (let i = 0; i < s.codeCompact.length; i++) {
      if (s.codeCompact[i].startsWith(qCompact) || s.codeLower[i].startsWith(qLower)) return 85;
    }
    // Prefix historical code match
    for (let i = 0; i < s.histCompact.length; i++) {
      if (s.histCompact[i].startsWith(qCompact) || s.histLower[i].startsWith(qLower)) return 80;
    }
    // Exact subject match
    if (s.subjectsLower.includes(qLower)) return 75;
    // Title starts with query
    if (s.titleLower.startsWith(qLower)) return 70;
    // Substring match on code or hist code
    for (let i = 0; i < s.codeCompact.length; i++) {
      if (qCompact && s.codeCompact[i].includes(qCompact)) return 65;
    }
    for (let i = 0; i < s.histCompact.length; i++) {
      if (qCompact && s.histCompact[i].includes(qCompact)) return 60;
    }
    // Title substring match
    if (s.titleLower.includes(qLower)) return 50;

    // Multi-token match across title + codes + hist codes + subjects
    if (tokens.length > 1) {
      const haystack =
        s.titleLower +
        " " +
        s.codeLower.join(" ") +
        " " +
        s.histLower.join(" ") +
        " " +
        s.subjectsLower.join(" ");
      const compactHaystack =
        s.titleCompact + s.codeCompact.join("") + s.histCompact.join("");
      const allMatch = tokens.every((tok) => {
        const tc = normalizeCompact(tok);
        return haystack.includes(tok) || (tc && compactHaystack.includes(tc));
      });
      if (allMatch) return 40;
    }

    return 0;
  }

  function applyFilters() {
    const qRaw = state.query.trim();
    const qLower = qRaw.toLowerCase();
    const qCompact = normalizeCompact(qRaw);
    const tokens = qLower ? qLower.split(/\s+/).filter(Boolean) : [];

    const scored = [];
    for (let i = 0; i < state.courses.length; i++) {
      const c = state.courses[i];

      if (state.scope === "s27" && !c.s27) continue;
      if (state.risk && c.risk !== state.risk) continue;
      if (state.term && c.term !== state.term) continue;
      if (state.subject && (!Array.isArray(c.subjects) || !c.subjects.includes(state.subject))) {
        continue;
      }

      const score = scoreCourseMatch(c, qLower, qCompact, tokens);
      if (score > 0) {
        scored.push({ course: c, score });
      }
    }

    scored.sort((a, b) => {
      if (b.score !== a.score) return b.score - a.score;
      if (Boolean(b.course.s27) !== Boolean(a.course.s27)) {
        return b.course.s27 ? 1 : -1;
      }
      const la = String(a.course.last_offered || "");
      const lb = String(b.course.last_offered || "");
      if (lb !== la) return lb.localeCompare(la);
      const ca = (a.course.codes && a.course.codes[0]) || "";
      const cb = (b.course.codes && b.course.codes[0]) || "";
      return ca.localeCompare(cb);
    });

    state.filtered = scored.map((x) => x.course);
    state.visibleCount = PAGE_SIZE;
  }

  // ---------- Rendering ----------

  function updateClearButton() {
    els.clearFiltersBtn.hidden = !hasActiveBrowseState();
  }

  function renderView() {
    updateClearButton();

    if (state.selectedCourseId != null) {
      const course = state.courseById.get(String(state.selectedCourseId));
      if (course) {
        els.emptyState.hidden = true;
        els.resultsSection.hidden = true;
        els.detailSection.hidden = false;
        els.backToResultsBtn.textContent = hasActiveBrowseState()
          ? "← Back to results"
          : "← Back to search";
        renderCourseCard(course);
        return;
      }
      state.selectedCourseId = null;
    }

    els.detailSection.hidden = true;

    if (!hasActiveBrowseState()) {
      els.resultsSection.hidden = true;
      els.emptyState.hidden = false;
      return;
    }

    els.emptyState.hidden = true;
    els.resultsSection.hidden = false;
    renderResultsList();
  }

  function renderResultsList() {
    const total = state.filtered.length;
    const showing = Math.min(total, state.visibleCount);

    if (total === 0) {
      els.resultsCount.textContent = "0 courses found";
      els.resultsList.innerHTML = "";
      els.resultsEmpty.hidden = false;
      els.loadMoreWrap.hidden = true;
      return;
    }

    els.resultsEmpty.hidden = true;
    els.resultsCount.textContent =
      total > showing
        ? `Showing ${formatNumber(showing)} of ${formatNumber(total)} matching courses`
        : `${formatNumber(total)} matching ${total === 1 ? "course" : "courses"}`;

    const parts = [];
    for (let i = 0; i < showing; i++) {
      const c = state.filtered[i];
      const riskMeta = getRiskMeta(c.risk);
      const codesText = (c.codes || []).join(" / ") || "Untitled code";
      const uniqueHist = getUniqueHistCodes(c);
      const lastLabel = formatSeason(c.last_offered);

      parts.push(`
        <button type="button" class="result-item" role="listitem" data-course-id="${c.id}">
          <div class="result-top">
            <div class="result-codes-wrap">
              <span class="result-codes">${escapeHtml(codesText)}</span>
              ${
                uniqueHist.length
                  ? `<span class="result-formerly">Formerly: ${escapeHtml(uniqueHist.join(", "))}</span>`
                  : ""
              }
            </div>
            <span class="risk-badge risk-badge--${riskMeta.cls}">${escapeHtml(c.risk || "Unknown")}</span>
          </div>
          <p class="result-title">${escapeHtml(c.title || "Untitled Course")}</p>
          <div class="result-meta">
            <span>Last offered: <strong>${escapeHtml(lastLabel)}</strong></span>
            ${c.term ? `<span>${escapeHtml(c.term)}</span>` : ""}
            ${c.freq ? `<span>${escapeHtml(c.freq)}</span>` : ""}
            ${c.s27 ? `<span class="result-s27-tag">Spring 2027 (prelim)</span>` : ""}
          </div>
        </button>
      `);
    }

    els.resultsList.innerHTML = parts.join("");

    if (showing < total) {
      els.loadMoreWrap.hidden = false;
      const remaining = total - showing;
      els.loadMoreBtn.textContent = `Show more (${formatNumber(
        Math.min(PAGE_SIZE, remaining)
      )} more of ${formatNumber(remaining)} remaining)`;
    } else {
      els.loadMoreWrap.hidden = true;
    }
  }

  function getUniqueHistCodes(course) {
    const currentSet = new Set((course.codes || []).map((x) => x.toUpperCase()));
    return (course.hist_codes || []).filter((x) => x && !currentSet.has(x.toUpperCase()));
  }

  function getTierBacktestLine(riskTier) {
    if (state.backtestError || !state.backtest) {
      return "Historical backtest summary unavailable for this snapshot.";
    }
    const rollingTier =
      state.backtest.rolling &&
      state.backtest.rolling.tiers &&
      state.backtest.rolling.tiers[riskTier];
    const s27Tier =
      state.backtest.spring_2027_check &&
      state.backtest.spring_2027_check.tiers &&
      state.backtest.spring_2027_check.tiers[riskTier];

    const bits = [];
    if (rollingTier && typeof rollingTier.return_rate === "number") {
      const horizon = (state.backtest.rolling && state.backtest.rolling.horizon_years) || 2;
      bits.push(
        `Historical backtest: ${formatPct(rollingTier.return_rate)} of "${riskTier}" courses returned within ${horizon} years (${formatNumber(
          rollingTier.returned_next_2y
        )}/${formatNumber(rollingTier.total)})`
      );
    }
    if (s27Tier && typeof s27Tier.spring_matching_rate === "number" && s27Tier.spring_matching_total > 0) {
      bits.push(
        `Spring 2027 check: ${formatPct(s27Tier.spring_matching_rate)} of Spring-matching returned (${formatNumber(
          s27Tier.spring_matching_appeared
        )}/${formatNumber(s27Tier.spring_matching_total)})`
      );
    }
    if (!bits.length) {
      return "Historical backtest metrics not available for this tier.";
    }
    return bits.join(" · ");
  }

  function buildTimelineHtml(course) {
    const seasonsSet = new Set((course.seasons || []).map(String));
    const summerSet = new Set((course.summer || []).map(String));
    const latestSeason = (state.meta && state.meta.latest_season) || "202701";
    const latestYear = Number(String(latestSeason).slice(0, 4)) || 2027;
    const latestTerm = String(latestSeason).slice(4, 6) || "01";
    // Latest academic year start: if latestSeason is 202701 (Spring 2027), AY is 2026-27 (start 2026).
    const latestAyStart = latestTerm === "03" ? latestYear : latestYear - 1;

    const firstSeasonStr = String(
      course.first_seen ||
        (course.seasons && course.seasons[0]) ||
        (course.summer && course.summer[0]) ||
        latestSeason
    );
    const firstYear = Number(firstSeasonStr.slice(0, 4)) || latestYear;
    const firstTerm = firstSeasonStr.slice(4, 6);
    const rawFirstAyStart = firstTerm === "03" ? firstYear : firstYear - 1;

    const minAllowedAyStart = latestAyStart - (MAX_TIMELINE_YEARS - 1);
    const startAy = Math.min(Math.max(rawFirstAyStart, minAllowedAyStart), latestAyStart);
    const truncated = rawFirstAyStart < minAllowedAyStart;

    const termPattern = course.term || "";
    const noteHtml = truncated
      ? `<p class="timeline-note">Showing last ${MAX_TIMELINE_YEARS} academic years (first seen ${escapeHtml(
          formatSeason(firstSeasonStr)
        )}).</p>`
      : "";

    let chipsHtml = "";

    if (termPattern === "Spring only") {
      const startSpringYear = Math.min(
        Math.max(
          firstTerm === "01" ? firstYear : firstYear + 1,
          latestYear - (MAX_TIMELINE_YEARS - 1)
        ),
        latestYear
      );
      const chips = [];
      for (let y = startSpringYear; y <= latestYear; y++) {
        const code = `${y}01`;
        const offered = seasonsSet.has(code);
        const prelim = isPreliminarySeason(code);
        const cls = offered
          ? prelim
            ? "term-chip--prelim"
            : "term-chip--offered"
          : "term-chip--missing";
        const statusText = offered
          ? prelim
            ? "Offered (Preliminary)"
            : "Offered"
          : "Not offered";
        chips.push(
          `<span class="term-chip ${cls}" title="Spring ${y} — ${statusText}">Sp ${shortYear(y)}</span>`
        );
      }
      chipsHtml = chips.join("");
    } else if (termPattern === "Fall only") {
      const latestFallYear = latestTerm === "03" ? latestYear : latestYear - 1;
      const startFallYear = Math.min(
        Math.max(firstYear, latestFallYear - (MAX_TIMELINE_YEARS - 1)),
        latestFallYear
      );
      const chips = [];
      for (let y = startFallYear; y <= latestFallYear; y++) {
        const code = `${y}03`;
        const offered = seasonsSet.has(code);
        const cls = offered ? "term-chip--offered" : "term-chip--missing";
        const statusText = offered ? "Offered" : "Not offered";
        chips.push(
          `<span class="term-chip ${cls}" title="Fall ${y} — ${statusText}">Fa ${shortYear(y)}</span>`
        );
      }
      chipsHtml = chips.join("");
    } else if (termPattern === "Summer-mainly" && summerSet.size > 0) {
      const summerYears = Array.from(summerSet)
        .map((s) => Number(s.slice(0, 4)))
        .filter((n) => !Number.isNaN(n));
      const latestSummerYear = Math.max(latestYear - 1, ...summerYears);
      const startSummerYear = Math.min(
        Math.max(Math.min(firstYear, ...summerYears), latestSummerYear - (MAX_TIMELINE_YEARS - 1)),
        latestSummerYear
      );
      const chips = [];
      for (let y = startSummerYear; y <= latestSummerYear; y++) {
        const code = `${y}02`;
        const offered = summerSet.has(code);
        const cls = offered ? "term-chip--offered" : "term-chip--missing";
        const statusText = offered ? "Offered" : "Not offered";
        chips.push(
          `<span class="term-chip ${cls}" title="Summer ${y} — ${statusText}">Su ${shortYear(y)}</span>`
        );
      }
      chipsHtml = chips.join("");
    } else {
      // Paired Fall + Spring chips per academic year
      const groups = [];
      for (let ay = startAy; ay <= latestAyStart; ay++) {
        const fallCode = `${ay}03`;
        const springCode = `${ay + 1}01`;
        const fallOffered = seasonsSet.has(fallCode);
        const springOffered = seasonsSet.has(springCode);
        const springPrelim = isPreliminarySeason(springCode);

        const fallCls = fallOffered ? "ay-mini-chip--offered" : "ay-mini-chip--missing";
        const springCls = springOffered
          ? springPrelim
            ? "ay-mini-chip--prelim"
            : "ay-mini-chip--offered"
          : "ay-mini-chip--missing";

        const fallTitle = `Fall ${ay} — ${fallOffered ? "Offered" : "Not offered"}`;
        const springTitle = `Spring ${ay + 1} — ${
          springOffered ? (springPrelim ? "Offered (Preliminary)" : "Offered") : "Not offered"
        }`;

        groups.push(`
          <div class="ay-group">
            <span class="ay-label">${shortYear(ay)}–${String(ay + 1).slice(-2)}</span>
            <div class="ay-terms">
              <span class="ay-mini-chip ${fallCls}" title="${fallTitle}">Fa</span>
              <span class="ay-mini-chip ${springCls}" title="${springTitle}">Sp</span>
            </div>
          </div>
        `);
      }
      chipsHtml = groups.join("");
    }

    return `
      <div class="timeline-section">
        <div class="timeline-header">
          <h3 class="timeline-title">Offering Timeline</h3>
          <div class="timeline-legend" aria-label="Timeline legend">
            <span class="legend-item"><span class="legend-swatch legend-swatch--offered"></span>Offered</span>
            <span class="legend-item"><span class="legend-swatch legend-swatch--missing"></span>Not offered</span>
            <span class="legend-item"><span class="legend-swatch legend-swatch--prelim"></span>Spring 2027 (prelim)</span>
          </div>
        </div>
        ${noteHtml}
        <div class="timeline-chips">${chipsHtml}</div>
      </div>
    `;
  }

  function renderCourseCard(course) {
    const riskMeta = getRiskMeta(course.risk);
    const codesText = (course.codes || []).join(" / ") || "Untitled code";
    const uniqueHist = getUniqueHistCodes(course);
    const lastIsPrelim = isPreliminarySeason(course.last_offered);
    const lastLabel = `${formatSeason(course.last_offered)}${lastIsPrelim ? " (Preliminary)" : ""}`;
    const backtestLine = getTierBacktestLine(course.risk);

    const similarItems = Array.isArray(course.similar) ? course.similar.slice(0, 5) : [];
    const similarHtml = similarItems.length
      ? `
        <div class="similar-section">
          <h3 class="section-heading">Similar Courses</h3>
          <div class="similar-list">
            ${similarItems
              .map((sim) => {
                const exists = state.courseById.has(String(sim.id));
                const pct = typeof sim.score === "number" ? `${Math.round(sim.score * 100)}%` : "";
                return `
                  <button
                    type="button"
                    class="similar-btn"
                    data-similar-id="${sim.id}"
                    ${exists ? "" : "disabled"}
                  >
                    <div class="similar-top">
                      <span class="similar-code">${escapeHtml(sim.code || "")}</span>
                      ${pct ? `<span class="similar-score">${escapeHtml(pct)} match</span>` : ""}
                    </div>
                    <span class="similar-title">${escapeHtml(sim.title || "")}</span>
                  </button>
                `;
              })
              .join("")}
          </div>
        </div>
      `
      : "";

    els.courseDetailCard.innerHTML = `
      <div class="card-header">
        <div class="card-codes-block">
          <div class="card-codes">${escapeHtml(codesText)}</div>
          ${
            uniqueHist.length
              ? `<div class="card-formerly">Formerly: ${escapeHtml(uniqueHist.join(", "))}</div>`
              : ""
          }
          <h2 class="card-title">${escapeHtml(course.title || "Untitled Course")}</h2>
        </div>
        <div class="last-offered-pill ${lastIsPrelim ? "is-prelim" : ""}">
          Last offered: ${escapeHtml(lastLabel)}
        </div>
      </div>

      <div class="risk-box risk-box--${riskMeta.cls}">
        <div class="risk-box-top">
          <span class="risk-badge risk-badge--${riskMeta.cls}">${escapeHtml(course.risk || "Unknown")}</span>
        </div>
        <p class="risk-explanation">${escapeHtml(riskMeta.explanation)}</p>
        <p class="risk-backtest-line">${escapeHtml(backtestLine)}</p>
      </div>

      <div class="pattern-row">
        ${
          course.term
            ? `<span class="meta-badge"><span class="meta-badge-label">Term pattern:</span> <span class="meta-badge-val">${escapeHtml(course.term)}</span></span>`
            : ""
        }
        ${
          course.freq
            ? `<span class="meta-badge"><span class="meta-badge-label">Frequency:</span> <span class="meta-badge-val">${escapeHtml(course.freq)}</span></span>`
            : ""
        }
        ${
          course.conf
            ? `<span class="meta-badge"><span class="meta-badge-label">Confidence:</span> <span class="meta-badge-val">${escapeHtml(course.conf)}</span></span>`
            : ""
        }
      </div>

      ${
        course.evidence || course.summer_note
          ? `
        <div class="evidence-block">
          ${course.evidence ? `<p class="evidence-line">${escapeHtml(course.evidence)}</p>` : ""}
          ${course.summer_note ? `<p class="summer-note">${escapeHtml(course.summer_note)}</p>` : ""}
        </div>
      `
          : ""
      }

      ${buildTimelineHtml(course)}

      ${
        course.desc
          ? `
        <div class="description-section">
          <h3 class="section-heading">Course Description</h3>
          <p class="course-desc">${escapeHtml(course.desc)}</p>
        </div>
      `
          : ""
      }

      ${similarHtml}
    `;
  }

  function renderBacktestSummaryPanel() {
    if (state.backtestError || !state.backtest) {
      els.backtestContent.innerHTML = `
        <p class="backtest-fallback">
          Backtest accuracy data is currently unavailable. Course offering patterns and risk tiers are still fully searchable above.
        </p>
      `;
      return;
    }

    const bt = state.backtest;
    const rolling = bt.rolling || {};
    const rollingTiers = rolling.tiers || {};
    const s27Tiers = (bt.spring_2027_check && bt.spring_2027_check.tiers) || {};
    const horizon = rolling.horizon_years || 2;

    const rows = RISK_ORDER.filter((t) => rollingTiers[t] || s27Tiers[t]).map((tier) => {
      const r = rollingTiers[tier] || {};
      const s = s27Tiers[tier] || {};
      const meta = getRiskMeta(tier);
      return `
        <tr>
          <td><span class="risk-badge risk-badge--${meta.cls}">${escapeHtml(tier)}</span></td>
          <td>${
            typeof r.return_rate === "number"
              ? `<strong>${formatPct(r.return_rate)}</strong> (${formatNumber(r.returned_next_2y)}/${formatNumber(r.total)})`
              : "—"
          }</td>
          <td>${
            typeof r.return_rate_1y === "number"
              ? `${formatPct(r.return_rate_1y)}`
              : "—"
          }</td>
          <td>${
            typeof s.spring_matching_rate === "number" && s.spring_matching_total > 0
              ? `<strong>${formatPct(s.spring_matching_rate)}</strong> (${formatNumber(s.spring_matching_appeared)}/${formatNumber(s.spring_matching_total)})`
              : "—"
          }</td>
        </tr>
      `;
    });

    els.backtestContent.innerHTML = `
      ${
        bt.methodology
          ? `<p class="backtest-methodology">${escapeHtml(bt.methodology)}</p>`
          : ""
      }
      <div class="backtest-table-wrap">
        <table class="backtest-table">
          <thead>
            <tr>
              <th>Risk Tier</th>
              <th>Returned within ${escapeHtml(horizon)} yrs</th>
              <th>Returned within 1 yr</th>
              <th>Spring 2027 check (Spring-matching)</th>
            </tr>
          </thead>
          <tbody>
            ${rows.join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  // ---------- Actions ----------

  function openCourse(id, { pushHash = true, scroll = true } = {}) {
    const key = String(id);
    if (!state.courseById.has(key)) return;
    state.selectedCourseId = key;
    if (pushHash) setHashCourseId(key);
    renderView();
    if (scroll) {
      els.detailSection.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function closeCourse({ pushHash = true } = {}) {
    state.selectedCourseId = null;
    if (pushHash) setHashCourseId(null);
    renderView();
  }

  function clearAllFilters() {
    state.query = "";
    state.scope = "all";
    state.risk = "";
    state.term = "";
    state.subject = "";
    state.selectedCourseId = null;

    els.searchInput.value = "";
    els.filterRisk.value = "";
    els.filterTerm.value = "";
    els.filterSubject.value = "";
    updateScopeButtons();
    setHashCourseId(null);
    applyFilters();
    renderView();
  }

  function updateScopeButtons() {
    const isAll = state.scope === "all";
    els.scopeAll.classList.toggle("is-active", isAll);
    els.scopeAll.setAttribute("aria-pressed", String(isAll));
    els.scopeS27.classList.toggle("is-active", !isAll);
    els.scopeS27.setAttribute("aria-pressed", String(!isAll));
  }

  function onControlChange() {
    if (state.selectedCourseId != null) {
      state.selectedCourseId = null;
      setHashCourseId(null);
    }
    applyFilters();
    renderView();
  }

  // ---------- Event Listeners ----------

  let searchDebounce = null;
  els.searchInput.addEventListener("input", (e) => {
    state.query = e.target.value;
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(onControlChange, 80);
  });

  els.scopeAll.addEventListener("click", () => {
    if (state.scope === "all") return;
    state.scope = "all";
    updateScopeButtons();
    onControlChange();
  });

  els.scopeS27.addEventListener("click", () => {
    if (state.scope === "s27") return;
    state.scope = "s27";
    updateScopeButtons();
    onControlChange();
  });

  els.filterRisk.addEventListener("change", (e) => {
    state.risk = e.target.value;
    onControlChange();
  });

  els.filterTerm.addEventListener("change", (e) => {
    state.term = e.target.value;
    onControlChange();
  });

  els.filterSubject.addEventListener("change", (e) => {
    state.subject = e.target.value;
    onControlChange();
  });

  els.clearFiltersBtn.addEventListener("click", clearAllFilters);
  els.emptyClearBtn.addEventListener("click", clearAllFilters);

  els.resultsList.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-course-id]");
    if (!btn) return;
    const id = btn.getAttribute("data-course-id");
    openCourse(id, { pushHash: true, scroll: true });
  });

  els.courseDetailCard.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-similar-id]");
    if (!btn || btn.disabled) return;
    const id = btn.getAttribute("data-similar-id");
    openCourse(id, { pushHash: true, scroll: true });
  });

  els.backToResultsBtn.addEventListener("click", () => {
    closeCourse({ pushHash: true });
  });

  els.loadMoreBtn.addEventListener("click", () => {
    state.visibleCount += PAGE_SIZE;
    renderResultsList();
  });

  els.backtestToggleBtn.addEventListener("click", () => {
    const expanded = els.backtestToggleBtn.getAttribute("aria-expanded") === "true";
    els.backtestToggleBtn.setAttribute("aria-expanded", String(!expanded));
    els.backtestContent.hidden = expanded;
  });

  if (els.themeToggle) {
    els.themeToggle.addEventListener("click", toggleTheme);
  }

  window.addEventListener("popstate", () => {
    const hashId = parseHashCourseId();
    if (hashId != null && state.courseById.has(hashId)) {
      openCourse(hashId, { pushHash: false, scroll: false });
    } else {
      closeCourse({ pushHash: false });
    }
  });

  // ---------- Bootstrap ----------

  async function init() {
    applyTheme(getPreferredTheme());

    try {
      const [coursesRes, backtestRes] = await Promise.all([
        fetch("./data/courses.json"),
        fetch("./data/backtest.json").catch(() => null),
      ]);

      if (!coursesRes || !coursesRes.ok) {
        throw new Error(`Failed to load courses.json (HTTP ${coursesRes ? coursesRes.status : "network"})`);
      }

      const coursesData = await coursesRes.json();
      state.meta = coursesData.meta || {};
      indexCourses(Array.isArray(coursesData.courses) ? coursesData.courses : []);

      if (backtestRes && backtestRes.ok) {
        try {
          state.backtest = await backtestRes.json();
        } catch {
          state.backtestError = true;
        }
      } else {
        state.backtestError = true;
      }

      // Populate header counts
      const totalCount = state.meta.total_courses ?? state.courses.length;
      const s27Count =
        state.meta.spring_2027_count ?? state.courses.filter((c) => c.s27).length;
      els.countAll.textContent = formatNumber(totalCount);
      els.countS27.textContent = formatNumber(s27Count);

      renderBacktestSummaryPanel();
      els.statusBanner.hidden = true;

      // Support deep-linking via #course=<id>, otherwise start in clean empty state
      const initialCourseId = parseHashCourseId();
      if (initialCourseId != null && state.courseById.has(initialCourseId)) {
        state.selectedCourseId = initialCourseId;
      }

      applyFilters();
      renderView();
    } catch (err) {
      els.statusBanner.classList.add("is-error");
      els.statusBanner.innerHTML = `
        <span>Unable to load the course catalog snapshot. Please ensure <code>./data/courses.json</code> is available and served over HTTP.</span>
      `;
      // eslint-disable-next-line no-console
      console.error("Failed to initialize Catalyst Sprint 4 demo:", err);
    }
  }

  init();
})();
