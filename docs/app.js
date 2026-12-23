(() => {
  const searchInput = document.getElementById("team-search");
  const filterButtons = Array.from(document.querySelectorAll(".filter-pill"));
  const modeButtons = Array.from(document.querySelectorAll(".mode-pill"));
  const rowCountEl = document.getElementById("row-count");
  const tbody = document.getElementById("lb-tbody");
  if (!tbody) return;

  let activeFilter = "all";
  let activeMode = "updates"; // "updates" | "submissions"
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
      return `<span class="rk-delta rk-up${extra}" title="${tip}">${UP_SVG}<span>${txt}</span></span>`;
    }
    if (delta.direction === "down") {
      const txt = delta.status === "dropped_out" ? "Out" : escapeHtml(delta.label);
      return `<span class="rk-delta rk-down" title="${tip}">${DOWN_SVG}<span>${txt}</span></span>`;
    }
    if (delta.direction === "same") {
      return `<span class="rk-delta rk-same" title="${tip}">–</span>`;
    }
    return "";
  }

  function renderHistoryCellHtml(slot) {
    if (!slot || slot.status === "placeholder") {
      return `<div class="hist-placeholder"><strong>—</strong><span>Slot ${slot ? slot.slot : ""} of 5</span></div>`;
    }
    if (slot.status === "unranked") {
      const deltaHtml = renderDeltaBadge(slot.delta);
      return [
        `<div class="hist-top"><span class="hist-unranked-pill">Unranked</span>${deltaHtml}</div>`,
        `<div class="hist-meta">`,
        `<span>Sub: No submission</span>`,
        `<span>Upd: <b>${escapeHtml(slot.updated_short)}</b></span>`,
        `</div>`,
      ].join("");
    }
    const deltaHtml = renderDeltaBadge(slot.delta);
    const scoreHtml = slot.score_display
      ? `<div class="hist-score">${escapeHtml(slot.score_display)}</div>`
      : "";
    return [
      `<div class="hist-top"><span class="hist-rank">#${escapeHtml(slot.rank)}</span>${deltaHtml}</div>`,
      scoreHtml,
      `<div class="hist-meta">`,
      `<span>Sub: <b>${escapeHtml(slot.submission_display || "—")}</b></span>`,
      `<span>Upd: <b>${escapeHtml(slot.updated_short)}</b></span>`,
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
    activeMode = mode;
    if (!latestData) return;

    const teamMap = new Map();
    for (const t of [...(latestData.teams || []), ...(latestData.dropped_teams || [])]) {
      teamMap.set(t.team_id, t);
    }

    // Update history column headers
    const headers = Array.from(document.querySelectorAll("th.lb-hist-h"));
    headers.forEach((th, idx) => {
      const nameEl = th.querySelector(".lb-hist-name");
      const metaEl = th.querySelector(".lb-hist-meta");
      if (!nameEl || !metaEl) return;
      if (mode === "submissions") {
        nameEl.textContent = `Prev Sub ${idx + 1}`;
        metaEl.textContent = "Per-team prior policy";
      } else {
        const col = (latestData.history_columns || [])[idx];
        if (col && col.status === "populated") {
          nameEl.textContent = col.updated_short;
          metaEl.textContent = `${col.team_count} ranked`;
        } else {
          nameEl.textContent = "Placeholder";
          metaEl.textContent = "Awaiting update";
        }
      }
    });

    // Update history cells for every team row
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

  // Load JSON viewmodel to enable instant mode switching
  fetch("./data/latest.json")
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data) latestData = data;
    })
    .catch(() => {});

  applyFilters();
})();
