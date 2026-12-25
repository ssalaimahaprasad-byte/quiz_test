/* ==========================================================================
   Reusable UI Component Library (Vanilla JS)
   Provides consistent KPI cards, charts, empty states, skeletons, pagination,
   progress bars, quiz cards, dropdowns, and notification panels.
   ========================================================================== */

const Components = {
  /** Premium Dashboard KPI card with semantic icon container */
  kpiCard({ label, value, sub = "", ico = "chart", tone = "blue", valueColor = "" }) {
    return `
      <div class="kpi-card">
        <div class="kpi-top">
          <span class="kpi-label">${escapeHtml(label)}</span>
          <span class="kpi-icon tone-${escapeHtml(tone)}">${icon(ico, 19)}</span>
        </div>
        <div class="kpi-value" ${valueColor ? `style="color:${valueColor};"` : ""}>${escapeHtml(value)}</div>
        ${sub ? `<div class="kpi-sub">${escapeHtml(sub)}</div>` : ""}
      </div>
    `;
  },

  /** Polished Empty State */
  emptyState({ ico = "info", title = "No records found", subtitle = "", actionHtml = "" }) {
    return `
      <div class="empty-state">
        <div class="empty-icon">${icon(ico, 26)}</div>
        <strong>${escapeHtml(title)}</strong>
        ${subtitle ? `<p>${escapeHtml(subtitle)}</p>` : ""}
        ${actionHtml ? `<div style="margin-top:14px;">${actionHtml}</div>` : ""}
      </div>
    `;
  },

  /** Skeleton table rows while loading */
  skeletonRows(cols = 6, rows = 4) {
    return Array.from({ length: rows }, () =>
      `<tr class="skeleton-row">${Array.from({ length: cols }, () => `<td><div class="skeleton skeleton-line"></div></td>`).join("")}</tr>`
    ).join("");
  },

  /** Skeleton quiz cards while loading */
  skeletonCards(count = 3) {
    return Array.from({ length: count }, () => `
      <div class="quiz-card">
        <div class="skeleton skeleton-line" style="width:38%;height:20px;"></div>
        <div class="skeleton skeleton-line" style="width:82%;height:22px;margin-top:8px;"></div>
        <div class="skeleton skeleton-line" style="width:60%;height:14px;"></div>
        <div class="skeleton skeleton-line" style="width:100%;height:38px;margin-top:12px;"></div>
      </div>
    `).join("");
  },

  /** Interactive horizontal Bar Chart */
  barChart(containerId, items, colorClassFn) {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (!items || !items.length) {
      el.innerHTML = this.emptyState({ ico: "chart", title: "No chart data yet", subtitle: "Data will appear automatically as students complete quizzes." });
      return;
    }
    const maxVal = Math.max(1, ...items.map((i) => Number(i.value) || 0));
    el.innerHTML = items.map((i) => {
      const val = Number(i.value) || 0;
      const pct = Math.min(100, Math.round((val / maxVal) * 100));
      const cls = colorClassFn ? colorClassFn(i) : (i.cls || "");
      const tooltip = `${i.label}: ${i.display ?? val}`;
      return `
        <div class="bar-row" title="${escapeHtml(tooltip)}">
          <span class="bar-label">${escapeHtml(i.label)}</span>
          <div class="bar-track"><div class="bar-fill ${cls}" style="width:${pct}%;"></div></div>
          <strong class="bar-val">${escapeHtml(i.display ?? val)}</strong>
        </div>
      `;
    }).join("");
  },

  /** Interactive SVG Donut Chart (great for Difficulty Distribution / Pass vs Fail) */
  donutChart(containerId, segments, centerLabel = "Total") {
    const el = document.getElementById(containerId);
    if (!el) return;
    const total = segments.reduce((acc, s) => acc + (Number(s.value) || 0), 0);
    if (total === 0) {
      el.innerHTML = this.emptyState({ ico: "chart", title: "No questions yet", subtitle: "Add questions manually or generate them with AI." });
      return;
    }
    const r = 56;
    const c = 2 * Math.PI * r;
    let offset = 0;
    const arcs = segments.map((s) => {
      const val = Number(s.value) || 0;
      if (val <= 0) return "";
      const dash = (val / total) * c;
      const arc = `<circle cx="72" cy="72" r="${r}" fill="none" stroke="${s.color}" stroke-width="18" stroke-dasharray="${dash.toFixed(2)} ${c.toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" stroke-linecap="butt"><title>${escapeHtml(s.label)}: ${val} (${Math.round((val / total) * 100)}%)</title></circle>`;
      offset += dash;
      return arc;
    }).join("");

    const legend = segments.map((s) => {
      const val = Number(s.value) || 0;
      const pct = Math.round((val / total) * 100);
      return `
        <div class="donut-legend-row">
          <span class="legend-dot" style="background:${s.color};"></span>
          <span class="legend-label">${escapeHtml(s.label)}</span>
          <span class="legend-val"><strong>${val}</strong> <small>(${pct}%)</small></span>
        </div>
      `;
    }).join("");

    el.innerHTML = `
      <div class="donut-wrap">
        <div class="donut-svg-box">
          <svg viewBox="0 0 144 144" width="150" height="150" class="donut-svg">
            <circle cx="72" cy="72" r="${r}" fill="none" stroke="#e4e7ec" stroke-width="18"/>
            <g transform="rotate(-90 72 72)">${arcs}</g>
          </svg>
          <div class="donut-center">
            <strong>${total}</strong>
            <span>${escapeHtml(centerLabel)}</span>
          </div>
        </div>
        <div class="donut-legend">${legend}</div>
      </div>
    `;
  },

  /** SVG Score Ring for Results Hero */
  scoreRing(percentage, passed) {
    const pct = Math.max(0, Math.min(100, Number(percentage) || 0));
    const r = 52;
    const c = 2 * Math.PI * r;
    const dash = (pct / 100) * c;
    const stroke = passed ? "#16a34a" : "#dc2626";
    return `
      <div class="score-ring-box">
        <svg viewBox="0 0 128 128" width="128" height="128">
          <circle cx="64" cy="64" r="${r}" fill="none" stroke="#e4e7ec" stroke-width="11"/>
          <circle cx="64" cy="64" r="${r}" fill="none" stroke="${stroke}" stroke-width="11"
            stroke-dasharray="${dash.toFixed(2)} ${c.toFixed(2)}" stroke-linecap="round"
            transform="rotate(-90 64 64)" style="transition:stroke-dasharray 0.5s ease;"/>
        </svg>
        <div class="score-ring-center">
          <strong style="color:${stroke};">${pct}%</strong>
          <span>Score</span>
        </div>
      </div>
    `;
  },

  /** Stacked Easy / Medium / Hard visual distribution bar */
  difficultyStrip(easy, medium, hard) {
    const total = Math.max(1, easy + medium + hard);
    const ep = Math.round((easy / total) * 100);
    const mp = Math.round((medium / total) * 100);
    const hp = Math.max(0, 100 - ep - mp);
    return `
      <div class="dist-strip">
        ${easy > 0 ? `<div class="dist-seg easy" style="width:${ep}%" title="Easy: ${easy}"></div>` : ""}
        ${medium > 0 ? `<div class="dist-seg medium" style="width:${mp}%" title="Medium: ${medium}"></div>` : ""}
        ${hard > 0 ? `<div class="dist-seg hard" style="width:${hp}%" title="Hard: ${hard}"></div>` : ""}
      </div>
      <div class="dist-pills">
        <span class="badge badge-success">Easy: ${easy}</span>
        <span class="badge badge-warning">Medium: ${medium}</span>
        <span class="badge badge-danger">Hard: ${hard}</span>
      </div>
    `;
  },

  /** Reusable Pagination Controls */
  pagination(containerId, { page, pageSize, total, onPageChange }) {
    const el = document.getElementById(containerId);
    if (!el) return;
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    if (total <= pageSize) {
      el.innerHTML = total > 0 ? `<span class="page-info">Showing all ${total} record(s)</span>` : "";
      return;
    }
    const start = (page - 1) * pageSize + 1;
    const end = Math.min(total, page * pageSize);
    el.innerHTML = `
      <span class="page-info">Showing <strong>${start}–${end}</strong> of <strong>${total}</strong></span>
      <div class="page-btns">
        <button type="button" class="btn btn-outline btn-sm" ${page <= 1 ? "disabled" : ""} data-pg="${page - 1}">${icon("chevronLeft", 14)} Prev</button>
        <span class="page-current">Page ${page} / ${totalPages}</span>
        <button type="button" class="btn btn-outline btn-sm" ${page >= totalPages ? "disabled" : ""} data-pg="${page + 1}">Next ${icon("chevronRight", 14)}</button>
      </div>
    `;
    el.querySelectorAll("[data-pg]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const next = Number(btn.getAttribute("data-pg"));
        if (next >= 1 && next <= totalPages) onPageChange(next);
      });
    });
  },

  /** Close any open topbar dropdown menus on outside click */
  bindDropdownClosers() {
    document.addEventListener("click", (e) => {
      document.querySelectorAll(".dropdown-menu.open").forEach((menu) => {
        if (!menu.parentElement.contains(e.target)) menu.classList.remove("open");
      });
    });
  },

  /** Compute crisp 2-letter initials */
  initials(name) {
    const parts = String(name || "A").trim().split(/\s+/).filter(Boolean);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return parts[0].slice(0, 2).toUpperCase();
  },
};
