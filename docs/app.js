(() => {
  const searchInput = document.getElementById("team-search");
  const filterButtons = Array.from(document.querySelectorAll(".filter-pill"));
  const modeButtons = Array.from(document.querySelectorAll(".mode-pill"));
  const rowCountEl = document.getElementById("row-count");
  const tbody = document.getElementById("lb-tbody");
  if (!tbody) return;

  let activeFilter = "all";
  let latestData = null;

  const UP_SVG =
    '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1.5L11 9.5H1L6 1.5Z" fill="currentColor"/></svg>';
  const DOWN_SVG =
    '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 10.5L1 2.5H11L6 10.5Z" fill="currentColor"/></svg>';

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderDeltaBadge(delta) {
    if (!delta || delta.direction === "none") return "";
    const tip = escapeHtml(delta.tooltip || "");
    if (delta.direction === "up") {
      const extra = delta.status === "new" ? " rk-new" : "";
      const txt = delta.status === "new" ? "New" : escapeHtml(delta.label);
      return `<span class="rk-delta rk-up${extra}" title="${tip}">(${UP_SVG}<span>${txt}</span>)</span>`;
    }
    if (delta.direction === "down") {
      const txt = delta.status === "dropped_out" ? "Out" : escapeHtml(delta.label);
      return `<span class="rk-delta rk-down" title="${tip}">(${DOWN_SVG}<span>${txt}</span>)</span>`;
    }
    if (delta.direction === "same") {
      return `<span class="rk-delta rk-same" title="${tip}">(–)</span>`;
    }
    return "";
  }

  function renderHistoryCellHtml(slot) {
    if (!slot || slot.status === "placeholder") {
      return '<div class="hist-placeholder"><strong>—</strong></div>';
    }
    if (slot.status === "unranked") {
      const deltaHtml = renderDeltaBadge(slot.delta);
      return [
        `<div class="hist-top"><span class="hist-unranked-pill">Unranked</span>${deltaHtml}</div>`,
        `<div class="hist-meta">`,
        `<span>Submitted on: None</span>`,
        `<span>Updated on: <b>${escapeHtml(slot.updated_short)}</b></span>`,
        `</div>`,
      ].join("");
    }
    const deltaHtml = renderDeltaBadge(slot.delta);
    const scoreLine = slot.score_display
      ? `<span>Score: <b>${escapeHtml(slot.score_display)}</b></span>`
      : "";
    return [
      `<div class="hist-top"><span class="hist-rank">#${escapeHtml(slot.rank)}</span>${deltaHtml}</div>`,
      `<div class="hist-meta">`,
      scoreLine,
      `<span>Submitted on: <b>${escapeHtml(slot.submission_display || "—")}</b></span>`,
      `<span>Updated on: <b>${escapeHtml(slot.updated_short)}</b></span>`,
      `</div>`,
    ].join("");
  }

  function applyFilters() {
    const query = (searchInput ? searchInput.value : "").trim().toLowerCase();
    const rows = Array.from(tbody.querySelectorAll("tr[data-team-id]"));
    const splitRows = Array.from(tbody.querySelectorAll("tr.lb-split-row"));

    let visible = 0;
    let visibleRest = 0;
    for (const row of rows) {
      const hay = (row.dataset.search || "").toLowerCase();
      const matchesQuery = !query || hay.includes(query);

      let matchesFilter = true;
      if (activeFilter === "top10") {
        matchesFilter = row.dataset.topTier === "1";
      } else if (activeFilter === "up") {
        matchesFilter = row.dataset.deltaDir === "up";
      } else if (activeFilter === "down") {
        matchesFilter = row.dataset.deltaDir === "down";
      } else if (activeFilter === "new") {
        matchesFilter = row.dataset.deltaStatus === "new";
      } else if (activeFilter === "new-sub") {
        matchesFilter = row.dataset.subChanged === "1";
      }

      const show = matchesQuery && matchesFilter;
      row.classList.toggle("hidden-row", !show);
      if (show) {
        visible += 1;
        if (row.dataset.topTier !== "1") visibleRest += 1;
      }
    }

    for (const sr of splitRows) {
      const showSplit = !query && activeFilter === "all" && visibleRest > 0;
      sr.classList.toggle("hidden-row", !showSplit);
    }

    if (rowCountEl) {
      rowCountEl.textContent = `Showing ${visible} of ${rows.length} teams`;
    }
  }

  function applyHistoryMode(mode) {
    if (!latestData) return;

    const teamMap = new Map();
    for (const t of [...(latestData.teams || []), ...(latestData.dropped_teams || [])]) {
      teamMap.set(t.team_id, t);
    }

    const rows = Array.from(tbody.querySelectorAll("tr[data-team-id]"));
    for (const row of rows) {
      const team = teamMap.get(row.dataset.teamId);
      if (!team) continue;
      const slots = mode === "submissions" ? team.submission_slots : team.history_slots;
      const cells = Array.from(row.querySelectorAll("td.lb-hist"));
      cells.forEach((td, idx) => {
        td.innerHTML = renderHistoryCellHtml(slots[idx]);
      });
    }
  }

  if (searchInput) {
    searchInput.addEventListener("input", applyFilters);
  }

  filterButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      filterButtons.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeFilter = btn.dataset.filter || "all";
      applyFilters();
    });
  });

  modeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      modeButtons.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      applyHistoryMode(btn.dataset.mode || "updates");
    });
  });

  fetch("./data/latest.json")
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data) latestData = data;
    })
    .catch(() => {});

  applyFilters();
})();
