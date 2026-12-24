(() => {
  const searchInput = document.getElementById("team-search");
  const filterButtons = Array.from(document.querySelectorAll(".filter-pill[data-filter]"));
  const rangeButtons = Array.from(document.querySelectorAll(".range-pill"));
  const clearPinBtn = document.getElementById("chart-clear-pin");
  const rowCountEl = document.getElementById("row-count");
  const tbody = document.getElementById("lb-tbody");
  const chartWrap = document.getElementById("bump-chart-wrap");
  const tooltipEl = document.getElementById("chart-tooltip");

  let activeFilter = "all";
  let activeRange = 20; // number or null ("all")
  let pinnedTeamId = null;
  let hoveredTeamId = null;
  let latestData = null;

  const BG = "#0b1426";
  const GRID = "#1e293b";
  const TEXT_PRIMARY = "#f8fafc";
  const TEXT_SECONDARY = "#94a3b8";
  const TEXT_MUTED = "#64748b";
  const FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";
  const TIER_FINALISTS = ["#fb7185", "#f43f5e", "#fda4af", "#e11d48", "#fb7185", "#f43f5e"];
  const TIER_STANDBY = ["#fbbf24", "#f59e0b", "#fcd34d", "#d97706"];
  const TIER_CONTENDERS = ["#38bdf8", "#0ea5e9", "#22d3ee", "#06b6d4", "#60a5fa"];
  const TIER_FIELD = ["#818cf8", "#a78bfa", "#6366f1", "#94a3b8", "#64748b"];

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function teamColor(latestRank, latestSlot, fallbackIdx) {
    const rank = latestRank ?? 999;
    const slot = latestSlot != null ? latestSlot - 1 : fallbackIdx;
    if (rank <= 6) return TIER_FINALISTS[slot % TIER_FINALISTS.length];
    if (rank <= 10) return TIER_STANDBY[slot % TIER_STANDBY.length];
    if (rank <= 20) return TIER_CONTENDERS[slot % TIER_CONTENDERS.length];
    return TIER_FIELD[slot % TIER_FIELD.length];
  }

  function deltaTag(delta) {
    if (!delta || delta.direction === "none") return ["", TEXT_MUTED];
    if (delta.direction === "up") {
      return [delta.status === "new" ? "▲ New" : `▲${delta.label}`, "#4ade80"];
    }
    if (delta.direction === "down") {
      return [delta.status === "dropped_out" ? "▼ Out" : `▼${delta.label}`, "#f87171"];
    }
    return ["–", TEXT_MUTED];
  }

  function applyHighlight() {
    if (!chartWrap) return;
    const targetId = hoveredTeamId || pinnedTeamId;
    const groups = chartWrap.querySelectorAll(".bc-team");
    groups.forEach((g) => {
      const tid = g.getAttribute("data-team-id");
      if (!targetId) {
        g.classList.remove("is-dim", "is-active");
      } else if (tid === targetId) {
        g.classList.add("is-active");
        g.classList.remove("is-dim");
      } else {
        g.classList.add("is-dim");
        g.classList.remove("is-active");
      }
    });
    if (clearPinBtn) {
      clearPinBtn.classList.toggle("hidden-row", !pinnedTeamId);
    }
  }

  function showTooltip(e, htmlContent) {
    if (!tooltipEl) return;
    tooltipEl.innerHTML = htmlContent;
    tooltipEl.classList.remove("hidden-row");
    positionTooltip(e);
  }

  function positionTooltip(e) {
    if (!tooltipEl || tooltipEl.classList.contains("hidden-row")) return;
    const pad = 14;
    const rect = tooltipEl.getBoundingClientRect();
    let x = e.clientX + pad;
    let y = e.clientY + pad;
    if (x + rect.width > window.innerWidth - 12) {
      x = e.clientX - rect.width - pad;
    }
    if (y + rect.height > window.innerHeight - 12) {
      y = e.clientY - rect.height - pad;
    }
    tooltipEl.style.left = `${Math.max(8, x)}px`;
    tooltipEl.style.top = `${Math.max(8, y)}px`;
  }

  function hideTooltip() {
    if (tooltipEl) tooltipEl.classList.add("hidden-row");
  }

  function renderInteractiveBumpChart() {
    if (!chartWrap || !latestData || !latestData.bump_chart) return;
    const bc = latestData.bump_chart;
    const snapshots = bc.snapshots || [];
    const teams = bc.teams || [];
    const totalMax = bc.max_rank || 1;
    if (!snapshots.length || !teams.length) return;

    const visibleRows = activeRange ? Math.min(activeRange, totalMax) : totalMax;
    const isCompact = visibleRows > 25;
    const nSnaps = snapshots.length;

    const leftMargin = 218;
    const rightMargin = 258;
    const colSpacing = nSnaps > 1 ? Math.max(145, Math.min(230, Math.floor(560 / (nSnaps - 1)))) : 260;
    let plotWidth = colSpacing * Math.max(nSnaps - 1, 1);
    const width = Math.max(1040, leftMargin + plotWidth + rightMargin);
    if (width > leftMargin + plotWidth + rightMargin) {
      plotWidth = width - leftMargin - rightMargin;
    }

    const headerH = 128;
    const colHeaderH = 38;
    const topPad = headerH + colHeaderH;
    const rowH = isCompact ? 23 : 35;
    const bottomPad = 42;
    const plotHeight = (visibleRows - 1) * rowH;
    const height = topPad + plotHeight + bottomPad;

    const xFor = (i) => (nSnaps === 1 ? leftMargin + plotWidth / 2 : leftMargin + (plotWidth * i) / (nSnaps - 1));
    const yFor = (slot) => {
      if (slot > visibleRows) {
        const extra = Math.min(2.2, 0.9 + (slot - visibleRows) * 0.12);
        return topPad + (visibleRows - 1 + extra) * rowH;
      }
      return topPad + (slot - 1) * rowH;
    };

    const firstShort = snapshots[0].updated_short;
    const lastShort = snapshots[snapshots.length - 1].updated_short;
    const rangeLabel = firstShort === lastShort ? lastShort : `${snapshots[0].axis_label} – ${lastShort}`;
    const title = activeRange && activeRange < totalMax ? `Rank Progression (Top ${visibleRows})` : "Rank Progression (All Teams)";

    const relevant = teams
      .map((t, idx) => ({ t, idx }))
      .filter(({ t }) => (t.points || []).some((p) => p.row_slot <= visibleRows))
      .sort((a, b) => (b.t.latest_row_slot ?? 9999) - (a.t.latest_row_slot ?? 9999));

    const parts = [
      `<svg class="bc-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}">`,
      "<defs>",
      `<clipPath id="bc-clip"><rect x="${(leftMargin - 18).toFixed(1)}" y="${(topPad - 18).toFixed(1)}" width="${(plotWidth + 36).toFixed(1)}" height="${(plotHeight + 34).toFixed(1)}"/></clipPath>`,
      "</defs>",
      `<rect width="${width}" height="${height}" rx="14" fill="${BG}"/>`,
      `<text x="34" y="46" fill="${TEXT_PRIMARY}" font-family="${FONT}" font-size="28" font-weight="800" letter-spacing="-0.5">SGEAI Challenge</text>`,
      `<text x="34" y="78" fill="${TEXT_PRIMARY}" font-family="${FONT}" font-size="23" font-weight="800" letter-spacing="-0.3">${esc(title)}</text>`,
      `<text x="34" y="102" fill="${TEXT_SECONDARY}" font-family="${FONT}" font-size="12.5">Continuous lines track rank per update · Circles mark new policy submissions</text>`,
    ];

    const pillW = Math.max(195, rangeLabel.length * 9 + 34);
    const pillX = width - 34 - pillW;
    parts.push(
      `<rect x="${pillX}" y="20" width="${pillW}" height="34" rx="17" fill="#111d35" stroke="#64748b" stroke-width="1.5"/>`,
      `<text x="${(pillX + pillW / 2).toFixed(1)}" y="42" fill="${TEXT_PRIMARY}" font-family="${FONT}" font-size="14" font-weight="700" text-anchor="middle">${esc(rangeLabel)}</text>`
    );

    const row1 = [
      ["#f43f5e", "Finalists (1–6)"],
      ["#f59e0b", "Standby (7–10)"],
      ["#38bdf8", "Contenders (11–20)"],
    ];
    let lx = width - 34;
    for (const [color, lbl] of [...row1].reverse()) {
      lx -= lbl.length * 7.2 + 28;
      parts.push(`<rect x="${lx.toFixed(1)}" y="71" width="16" height="5" rx="2.5" fill="${color}"/>`);
      parts.push(`<text x="${(lx + 21).toFixed(1)}" y="77" fill="#cbd5e1" font-family="${FONT}" font-size="12" font-weight="600">${esc(lbl)}</text>`);
      lx -= 14;
    }

    let lx2 = width - 34;
    for (const [kind, lbl] of [["node", "New Submission"], ["line", "Field (21+)"]]) {
      lx2 -= lbl.length * 7.2 + 28;
      if (kind === "node") {
        parts.push(`<circle cx="${(lx2 + 8).toFixed(1)}" cy="96" r="5.5" fill="#f43f5e" stroke="#ffffff" stroke-width="2"/>`);
      } else {
        parts.push(`<rect x="${lx2.toFixed(1)}" y="94" width="16" height="5" rx="2.5" fill="#818cf8"/>`);
      }
      parts.push(`<text x="${(lx2 + 21).toFixed(1)}" y="100" fill="#e2e8f0" font-family="${FONT}" font-size="12" font-weight="600">${esc(lbl)}</text>`);
      lx2 -= 14;
    }

    parts.push(`<line x1="34" y1="118" x2="${width - 34}" y2="118" stroke="${GRID}" stroke-width="1"/>`);

    // Column headers + vertical guides
    for (const s of snapshots) {
      const cx = xFor(s.idx);
      parts.push(
        `<text x="${cx.toFixed(1)}" y="${headerH + 16}" fill="${TEXT_PRIMARY}" font-family="${FONT}" font-size="15" font-weight="800" text-anchor="middle">${esc(s.axis_label)}</text>`,
        `<line x1="${cx.toFixed(1)}" y1="${topPad - 12}" x2="${cx.toFixed(1)}" y2="${topPad + plotHeight + 12}" stroke="${GRID}" stroke-width="1" stroke-dasharray="3 4"/>`
      );
    }

    // Horizontal grid + cutoffs
    for (let r = 1; r <= visibleRows; r += 1) {
      const ry = yFor(r);
      parts.push(`<line x1="${leftMargin}" y1="${ry.toFixed(1)}" x2="${leftMargin + plotWidth}" y2="${ry.toFixed(1)}" stroke="#132038" stroke-width="1"/>`);
    }
    if (visibleRows > 6) {
      const y6 = (yFor(6) + yFor(7)) / 2;
      parts.push(`<line x1="34" y1="${y6.toFixed(1)}" x2="${width - 34}" y2="${y6.toFixed(1)}" stroke="#f43f5e" stroke-opacity="0.35" stroke-width="1" stroke-dasharray="5 5"/>`);
    }
    if (visibleRows > 10) {
      const y10 = (yFor(10) + yFor(11)) / 2;
      parts.push(`<line x1="34" y1="${y10.toFixed(1)}" x2="${width - 34}" y2="${y10.toFixed(1)}" stroke="#f59e0b" stroke-opacity="0.3" stroke-width="1" stroke-dasharray="5 5"/>`);
    }

    const strokeW = isCompact ? 2.8 : 4.2;
    const haloW = isCompact ? 5.4 : 7.8;
    const nodeR = isCompact ? 4.6 : 6.4;
    const labelFont = isCompact ? 11.5 : 13;
    const scoreFont = isCompact ? 10.5 : 12;
    const rxBase = leftMargin + plotWidth + 18;

    // One <g class="bc-team"> per team containing its curve, submission nodes, and side labels
    for (const { t, idx } of relevant) {
      const pts = t.points || [];
      const color = teamColor(t.latest_rank, t.latest_row_slot, idx);
      const segs = [];
      for (let i = 0; i < pts.length - 1; i += 1) {
        const p1 = pts[i];
        const p2 = pts[i + 1];
        if (p2.snapshot_idx !== p1.snapshot_idx + 1) continue;
        if (p1.row_slot > visibleRows && p2.row_slot > visibleRows) continue;
        const x1 = xFor(p1.snapshot_idx);
        const y1 = yFor(p1.row_slot);
        const x2 = xFor(p2.snapshot_idx);
        const y2 = yFor(p2.row_slot);
        const mx = (x1 + x2) / 2;
        segs.push(`M ${x1.toFixed(1)},${y1.toFixed(1)} C ${mx.toFixed(1)},${y1.toFixed(1)} ${mx.toFixed(1)},${y2.toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)}`);
      }

      parts.push(`<g class="bc-team" data-team-id="${esc(t.team_id)}">`);
      parts.push('<g clip-path="url(#bc-clip)">');
      if (segs.length) {
        const d = segs.join(" ");
        parts.push(`<path d="${d}" fill="none" stroke="${BG}" stroke-width="${haloW}" stroke-linecap="round"/>`);
        parts.push(`<path class="bc-line" d="${d}" fill="none" stroke="${color}" stroke-width="${strokeW}" stroke-linecap="round"/>`);
        // Wider invisible hit target for easy hovering
        parts.push(`<path class="bc-hit" d="${d}" fill="none" stroke="transparent" stroke-width="14"/>`);
      }

      for (const p of pts) {
        if (!p.is_new_submission || p.row_slot > visibleRows) continue;
        const cx = xFor(p.snapshot_idx);
        const cy = yFor(p.row_slot);
        parts.push(`<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(nodeR + 2.2).toFixed(1)}" fill="${BG}"/>`);
        parts.push(
          `<circle class="bc-node" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${nodeR.toFixed(1)}" ` +
          `fill="${color}" stroke="#ffffff" stroke-width="2" ` +
          `data-snap-idx="${p.snapshot_idx}"/>`
        );
      }
      parts.push("</g>");

      // Left label (snapshot 0)
      const p0 = pts.find((p) => p.snapshot_idx === 0 && p.row_slot <= visibleRows);
      if (p0) {
        const cy = yFor(p0.row_slot) + 4.2;
        const lbl = t.short_label.length > 13 ? `${t.short_label.slice(0, 12)}…` : t.short_label;
        parts.push(
          `<text x="48" y="${cy.toFixed(1)}" fill="${TEXT_SECONDARY}" font-family="${FONT}" font-size="${labelFont}" font-weight="600" text-anchor="end">${p0.rank}</text>`,
          `<text x="58" y="${cy.toFixed(1)}" fill="${TEXT_PRIMARY}" font-family="${FONT}" font-size="${labelFont}" font-weight="700">${esc(lbl)}</text>`,
          `<text x="${(leftMargin - 18).toFixed(1)}" y="${cy.toFixed(1)}" fill="${TEXT_SECONDARY}" font-family="${FONT}" font-size="${scoreFont}" text-anchor="end">${esc(p0.score_display)}</text>`
        );
      }

      // Right label (latest snapshot)
      if (t.latest_row_slot != null && t.latest_row_slot <= visibleRows) {
        const cy = yFor(t.latest_row_slot) + 4.2;
        const lbl = t.short_label.length > 13 ? `${t.short_label.slice(0, 12)}…` : t.short_label;
        const [dTxt, dCol] = deltaTag(t.delta);
        parts.push(
          `<text x="${(rxBase + 18).toFixed(1)}" y="${cy.toFixed(1)}" fill="${TEXT_SECONDARY}" font-family="${FONT}" font-size="${labelFont}" font-weight="700" text-anchor="end">${t.latest_rank}</text>`,
          `<text x="${(rxBase + 28).toFixed(1)}" y="${cy.toFixed(1)}" fill="${TEXT_PRIMARY}" font-family="${FONT}" font-size="${labelFont}" font-weight="700">${esc(lbl)}</text>`,
          `<text x="${width - 78}" y="${cy.toFixed(1)}" fill="${TEXT_SECONDARY}" font-family="${FONT}" font-size="${scoreFont}" text-anchor="end">${esc(t.latest_score)}</text>`
        );
        if (dTxt) {
          parts.push(`<text x="${width - 28}" y="${cy.toFixed(1)}" fill="${dCol}" font-family="${FONT}" font-size="${scoreFont - 0.5}" font-weight="700" text-anchor="end">${esc(dTxt)}</text>`);
        }
      }

      parts.push("</g>");
    }

    parts.push("</svg>");
    chartWrap.innerHTML = parts.join("");

    const teamMap = new Map(teams.map((t) => [t.team_id, t]));
    chartWrap.querySelectorAll(".bc-team").forEach((g) => {
      const tid = g.getAttribute("data-team-id");
      const team = teamMap.get(tid);
      if (!team) return;

      g.addEventListener("mouseenter", (e) => {
        hoveredTeamId = tid;
        applyHighlight();
        const rowsHtml = (team.points || [])
          .map((p) => {
            const badge = p.is_new_submission ? ' <span class="tt-sub-dot">● New sub</span>' : "";
            return `<div><b>${esc(p.updated_short)}</b>: #${p.rank} · ${esc(p.score_display)} (Sub: ${esc(p.submission_display)})${badge}</div>`;
          })
          .join("");
        showTooltip(
          e,
          `<div class="tt-title">${esc(team.display_name)}</div>` +
            `<div class="tt-meta">Latest: ${team.latest_rank != null ? `#${team.latest_rank}` : "Unranked"} · ${esc(team.latest_score)} · ${team.submission_count} submission${team.submission_count === 1 ? "" : "s"}</div>` +
            `<div class="tt-list">${rowsHtml}</div>`
        );
      });

      g.addEventListener("mousemove", positionTooltip);

      g.addEventListener("mouseleave", () => {
        hoveredTeamId = null;
        applyHighlight();
        hideTooltip();
      });

      g.addEventListener("click", () => {
        pinnedTeamId = pinnedTeamId === tid ? null : tid;
        applyHighlight();
      });
    });

    applyHighlight();
  }

  function applyFilters() {
    if (!tbody) return;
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

  rangeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      rangeButtons.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const val = btn.dataset.rows;
      activeRange = val === "all" ? null : parseInt(val, 10);
      renderInteractiveBumpChart();
    });
  });

  if (clearPinBtn) {
    clearPinBtn.addEventListener("click", () => {
      pinnedTeamId = null;
      applyHighlight();
    });
  }

  fetch("./data/latest.json")
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data) {
        latestData = data;
        renderInteractiveBumpChart();
      }
    })
    .catch(() => {});

  applyFilters();
})();
