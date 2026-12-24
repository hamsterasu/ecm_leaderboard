"""Render the live HTML tracker (docs/index.html) and live README.md table."""

from __future__ import annotations

import html
from typing import Any

UP_SVG = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1.5L11 9.5H1L6 1.5Z" fill="currentColor"/></svg>'
DOWN_SVG = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 10.5L1 2.5H11L6 10.5Z" fill="currentColor"/></svg>'


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _render_delta_html(delta: dict[str, Any] | None) -> str:
    if not delta or delta.get("direction") == "none":
        return ""
    direction = delta["direction"]
    status = delta.get("status", "")
    tooltip = _esc(delta.get("tooltip", ""))
    label = _esc(delta.get("label", ""))

    if direction == "up":
        extra = " rk-new" if status == "new" else ""
        text = "New" if status == "new" else label
        return f'<span class="rk-delta rk-up{extra}" title="{tooltip}">({UP_SVG}<span>{text}</span>)</span>'
    if direction == "down":
        text = "Out" if status == "dropped_out" else label
        return f'<span class="rk-delta rk-down" title="{tooltip}">({DOWN_SVG}<span>{text}</span>)</span>'
    if direction == "same":
        return f'<span class="rk-delta rk-same" title="{tooltip}">(–)</span>'
    return ""


def _render_delta_md(delta: dict[str, Any] | None) -> str:
    """Render green/red SVG arrows encapsulated in brackets on the same line."""
    if not delta or delta.get("direction") == "none":
        return ""
    direction = delta["direction"]
    status = delta.get("status", "")
    label = delta.get("label", "")

    if direction == "up":
        txt = "New" if status == "new" else label
        return f"&nbsp;(![▲](assets/arrow-up.svg)&nbsp;**{txt}**)"
    if direction == "down":
        txt = "Out" if status == "dropped_out" else label
        return f"&nbsp;(![▼](assets/arrow-down.svg)&nbsp;**{txt}**)"
    if direction == "same":
        return "&nbsp;(`–`)"
    return ""


def _render_history_cell_html(slot: dict[str, Any]) -> str:
    status = slot.get("status")
    if status == "placeholder":
        return '<div class="hist-placeholder"><strong>—</strong></div>'
    if status == "unranked":
        delta_html = _render_delta_html(slot.get("delta"))
        return (
            f'<div class="hist-top"><span class="hist-unranked-pill">Unranked</span>{delta_html}</div>'
            '<div class="hist-meta">'
            "<span>Submitted on: None</span>"
            f'<span>Updated on: <b>{_esc(slot.get("updated_short"))}</b></span>'
            "</div>"
        )

    delta_html = _render_delta_html(slot.get("delta"))
    score_disp = slot.get("score_display")
    score_line = f'<span>Score: <b>{_esc(score_disp)}</b></span>' if score_disp else ""
    return (
        f'<div class="hist-top"><span class="hist-rank">#{_esc(slot.get("rank"))}</span>{delta_html}</div>'
        '<div class="hist-meta">'
        f"{score_line}"
        f'<span>Submitted on: <b>{_esc(slot.get("submission_display") or "—")}</b></span>'
        f'<span>Updated on: <b>{_esc(slot.get("updated_short"))}</b></span>'
        "</div>"
    )


def _render_subtask_cell_html(sub: dict[str, Any]) -> str:
    td_cls = "lb-s ge" if sub.get("alt_tint") else "lb-s"
    level = _esc(sub.get("level", "lv-zero"))
    rate_disp = _esc(sub.get("rate_display", "0%"))
    ms_html = ""
    milestones = sub.get("milestones") or []
    if milestones:
        items: list[str] = []
        for ms in milestones:
            pct = int(ms.get("rate_pct", 0))
            mlv = _esc(ms.get("level", "lv-zero"))
            items.append(
                "<li>"
                f'<span class="lb-mini" aria-hidden="true"><span style="--v:{pct}"></span></span>'
                f'<span class="lb-ms-l">{_esc(ms.get("label"))}</span>'
                f'<b class="{mlv}">{_esc(ms.get("rate_display"))}</b>'
                "</li>"
            )
        ms_html = f'<ul class="lb-ms-list">{"".join(items)}</ul>'
    return (
        f'<td class="{td_cls}">'
        f'<span class="lb-rate {level}">{rate_disp}<span class="lb-sr"> success rate</span></span>'
        f"{ms_html}"
        "</td>"
    )


def _render_team_row_html(row: dict[str, Any], subtask_count: int) -> str:
    is_top = bool(row.get("is_top_tier"))
    tr_cls = "lb-top" if is_top else "lb-rest"
    tid = row["team_id"]
    tname = row.get("team_name")
    display_name = tname or tid
    search_tokens = f"{tid} {tname or ''}".strip()

    delta = row.get("delta") or {}
    delta_html = _render_delta_html(delta)
    rank_val = row.get("rank")
    rank_html = (
        f'<span class="lb-rank"><span class="lb-sr">Rank </span>#{_esc(rank_val)}</span>'
        if rank_val is not None
        else '<span class="hist-unranked-pill">Unranked</span>'
    )

    id_badge = f'<span class="team-id-sub">{_esc(tid)}</span>' if tname else ""
    new_sub_badge = (
        '<span class="sub-new-badge" title="New submission since previous state">New sub</span>'
        if row.get("submission_changed") and delta.get("status") != "new"
        else ""
    )

    sub_disp = _esc(row.get("submission_display") or "—")
    upd_short = _esc(row.get("updated_short") or "")

    # 5 Rank history cells
    hist_tds: list[str] = []
    for idx, slot in enumerate(row.get("history_slots", [])):
        alt_cls = " alt" if idx % 2 == 1 else ""
        hist_tds.append(f'<td class="lb-hist{alt_cls}">{_render_history_cell_html(slot)}</td>')

    # Score & completion time
    score_disp = _esc(row.get("score_display") or "–")
    pts = row.get("points")
    max_pts = row.get("max_points", 260)
    pts_str = f"{pts} / {max_pts} pts" if pts is not None else "—"

    time_disp = _esc(row.get("completion_time_display") or "–")
    time_cls = ' class="lb-time-none"' if row.get("completion_time_s") is None else ""
    eps_disp = _esc(row.get("completed_episodes_display") or "")

    # Subtask cells
    subtasks = row.get("subtasks") or []
    if subtasks:
        sub_tds = [_render_subtask_cell_html(s) for s in subtasks]
    else:
        sub_tds = [
            f'<td class="lb-s{" ge" if i % 2 == 1 else ""}"><span class="lb-rate lv-zero">–</span></td>'
            for i in range(subtask_count)
        ]

    return (
        f'<tr class="{tr_cls}" '
        f'data-team-id="{_esc(tid)}" '
        f'data-search="{_esc(search_tokens)}" '
        f'data-top-tier="{"1" if is_top else "0"}" '
        f'data-delta-dir="{_esc(delta.get("direction", "none"))}" '
        f'data-delta-status="{_esc(delta.get("status", ""))}" '
        f'data-sub-changed="{"1" if row.get("submission_changed") else "0"}">'
        '<th scope="row" class="lb-rank-col">'
        f'<div class="lb-rank-line">{rank_html}{delta_html}</div>'
        '<div class="lb-dates">'
        f"<span>Submitted on: <b>{sub_disp}</b></span>"
        f"<span>Updated on: <b>{upd_short}</b></span>"
        "</div>"
        "</th>"
        '<td class="lb-team">'
        '<div class="lb-who">'
        f'<strong>{_esc(display_name)}{new_sub_badge}</strong>'
        f"{id_badge}"
        "</div>"
        "</td>"
        f'{"".join(hist_tds)}'
        f'<td class="lb-score"><b>{score_disp}</b><span>{_esc(pts_str)}</span></td>'
        f'<td class="lb-time"><b{time_cls}>{time_disp}</b><span>{eps_disp}</span></td>'
        f'{"".join(sub_tds)}'
        "</tr>"
    )


def render_html(vm: dict[str, Any]) -> str:
    """Render the complete standalone docs/index.html page."""
    subtask_headers = vm.get("subtask_headers") or []
    history_columns = vm.get("history_columns") or []
    teams = vm.get("teams") or []
    dropped_teams = vm.get("dropped_teams") or []
    stats = vm.get("stats") or {}
    source_url = vm.get("source_url") or "https://nrp.gov.sg/SGEAIchallenge/leaderboard/"
    total_cols = 2 + len(history_columns) + 2 + len(subtask_headers)

    # Colgroup
    cols = ['<col class="c-rank">', '<col class="c-team">']
    cols.extend('<col class="c-hist">' for _ in history_columns)
    cols.extend(['<col class="c-score">', '<col class="c-time">'])
    for sh in subtask_headers:
        has_ms = sh.get("number") in (1, 4, 5)
        cols.append(f'<col class="{"c-s-ms" if has_ms else "c-s"}">')

    # Table headers (no dates or "(Placeholder)" in headings)
    hist_ths: list[str] = []
    for idx, col in enumerate(history_columns):
        alt = " alt" if idx % 2 == 1 else ""
        hist_ths.append(
            f'<th scope="col" class="lb-hist-h{alt}">'
            f'<span class="lb-hist-name">Rank History {col["slot"]}</span>'
            "</th>"
        )

    sub_ths: list[str] = []
    for sh in subtask_headers:
        ge = " ge" if sh.get("alt_tint") else ""
        sub_ths.append(
            f'<th scope="col" class="lb-grp{ge}">'
            f'<span class="lb-grp-no">{_esc(sh.get("label"))}</span>'
            f'<span class="lb-grp-name">{_esc(sh.get("name"))}</span>'
            f'<span class="lb-grp-pts">{_esc(sh.get("points_label"))}</span>'
            "</th>"
        )

    # Table body rows (preserve Top 10 / Ranks 11 and below split row)
    body_rows: list[str] = []
    split_inserted = False
    for row in teams:
        if not split_inserted and not row.get("is_top_tier"):
            body_rows.append(
                f'<tr class="lb-split-row"><td colspan="{total_cols}"><span>Ranks 11 and below</span></td></tr>'
            )
            split_inserted = True
        body_rows.append(_render_team_row_html(row, len(subtask_headers)))

    if dropped_teams:
        body_rows.append(
            f'<tr class="lb-split-row"><td colspan="{total_cols}">'
            "<span>Previously Ranked — Currently Unranked</span></td></tr>"
        )
        for row in dropped_teams:
            body_rows.append(_render_team_row_html(row, len(subtask_headers)))

    # Snapshot log items
    snap_items: list[str] = []
    for s in reversed(vm.get("snapshots_meta") or []):
        src = s.get("source", "live")
        note = f" — {_esc(s['source_note'])}" if s.get("source_note") else ""
        snap_items.append(
            f'<li><strong>{_esc(s["updated_display"])}</strong> '
            f'(snapshot <code>{_esc(s["snapshot_id"])}</code>, '
            f'{s.get("team_count", 0)} ranked teams, source: <code>{_esc(src)}</code>){note}</li>'
        )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Live Leaderboard Tracker | Singapore Embodied AI Challenge</title>
  <meta name="description" content="Automated live tracking of the NRP Singapore Embodied AI Challenge for Manufacturing simulation leaderboard with 5-slot rank history and movement indicators.">
  <link rel="stylesheet" href="./style.css">
</head>
<body>
  <header class="site-hero">
    <div class="container">
      <div class="hero-top">
        <div>
          <p class="hero-eyebrow">Singapore Embodied AI Challenge for Manufacturing · RoboSG! 2027</p>
          <h1>Simulation Leaderboard Live Tracker</h1>
          <p class="hero-lead">
            Automated mirror of the official NRP simulation leaderboard with 5 rank history columns (aligned to the 5-submission limit), submission &amp; update timestamps, unranked provisions, and rank movement arrows.
          </p>
        </div>
        <div class="hero-links">
          <a class="btn btn-primary" href="{_esc(source_url)}" target="_blank" rel="noopener noreferrer">Official Leaderboard ↗</a>
          <a class="btn btn-outline" href="./data/latest.json" target="_blank" rel="noopener noreferrer">JSON Data</a>
        </div>
      </div>
    </div>
  </header>

  <main class="container lb-page">
    <section class="stats-grid" aria-label="Leaderboard summary">
      <div class="stat-card stat-red">
        <span class="stat-label">Official Update</span>
        <span class="stat-value">{_esc(vm.get("updated_short"))}</span>
        <span class="stat-sub">Checked {_esc(vm.get("captured_at"))}</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">Ranked Teams</span>
        <span class="stat-value">{vm.get("ranked_team_count", 0)}</span>
        <span class="stat-sub">{vm.get("snapshot_count", 0)} snapshots tracked</span>
      </div>
      <div class="stat-card stat-up">
        <span class="stat-label">Improved / New</span>
        <span class="stat-value">{stats.get("improved", 0)} / {stats.get("newly_ranked", 0)}</span>
        <span class="stat-sub">vs previous state</span>
      </div>
      <div class="stat-card stat-down">
        <span class="stat-label">Dropped Rank</span>
        <span class="stat-value">{stats.get("declined", 0)}</span>
        <span class="stat-sub">{stats.get("unchanged", 0)} unchanged</span>
      </div>
      <div class="stat-card">
        <span class="stat-label">Updated Policies</span>
        <span class="stat-value">{stats.get("new_submissions", 0)}</span>
        <span class="stat-sub">existing teams re-submitted</span>
      </div>
    </section>

    <div class="lb-meta">
      <div>
        <p>
          <strong>Scoring:</strong> Final scores are points earned out of 260 across 20 episodes (13 points per episode across 6 subtasks). Ties are broken by average completion time (fastest first). All times are in Singapore Time (SGT, UTC+8).
        </p>
        <p>
          <strong>Rank History (5 columns):</strong> Each column records a team&rsquo;s previous distinct rank or submission state (or <code>Unranked</code> if no policy was ranked yet), along with its rank-change arrow, submission date, and leaderboard update date.
        </p>
      </div>
      <div class="lb-legend">
        <span>Movement:</span>
        <span class="rk-delta rk-up">({UP_SVG}<span>Improved</span>)</span>
        <span class="rk-delta rk-up rk-new">({UP_SVG}<span>New</span>)</span>
        <span class="rk-delta rk-down">({DOWN_SVG}<span>Dropped</span>)</span>
        <span class="rk-delta rk-same">(–)</span>
        <span>Rates:</span>
        <span class="lb-chip lv-full">100%</span>
        <span class="lb-chip lv-part">50–99%</span>
        <span class="lb-chip lv-low">1–49%</span>
        <span class="lb-chip lv-zero">0%</span>
      </div>
    </div>

    <div class="toolbar">
      <div class="toolbar-left">
        <input id="team-search" class="search-input" type="search" placeholder="Search team ID or name (e.g. ECM-301, manexus)…" aria-label="Search teams">
        <button type="button" class="filter-pill active" data-filter="all">All Teams</button>
        <button type="button" class="filter-pill" data-filter="top10">Top 10</button>
        <button type="button" class="filter-pill" data-filter="up">Improved / New</button>
        <button type="button" class="filter-pill" data-filter="down">Dropped</button>
        <button type="button" class="filter-pill" data-filter="new-sub">Re-submitted</button>
      </div>
      <div class="toolbar-right">
        <div class="mode-group" role="group" aria-label="Rank history display mode">
          <button type="button" class="mode-pill active" data-mode="updates">All Rank Changes</button>
          <button type="button" class="mode-pill" data-mode="submissions">Policy Submissions Only</button>
        </div>
        <span id="row-count" class="row-count">Showing {len(teams)} of {len(teams)} teams</span>
      </div>
    </div>

    <div class="lb-matrix-wrap" tabindex="0" aria-label="Live leaderboard table">
      <table class="lb-matrix">
        <colgroup>{"".join(cols)}</colgroup>
        <thead>
          <tr>
            <th scope="col" class="lb-rank-h">Latest Rank</th>
            <th scope="col" class="lb-team-h">Team</th>
            {"".join(hist_ths)}
            <th scope="col" class="lb-score-h">Final score</th>
            <th scope="col" class="lb-time-h">Completion time</th>
            {"".join(sub_ths)}
          </tr>
        </thead>
        <tbody id="lb-tbody">
          {"".join(body_rows)}
        </tbody>
      </table>
    </div>

    <section class="snapshots-panel" aria-label="Captured leaderboard snapshots">
      <h2>Captured Leaderboard Snapshots</h2>
      <ul class="snapshot-list">
        {"".join(snap_items)}
      </ul>
    </section>
  </main>

  <footer class="site-footer">
    <div class="container">
      Automatically updated via GitHub Actions from
      <a href="{_esc(source_url)}" target="_blank" rel="noopener noreferrer">{_esc(source_url)}</a>.
      Scroll sideways on the table to view all 5 rank history columns and all 6 subtask milestone breakdowns.
    </div>
  </footer>

  <script src="./app.js" defer></script>
</body>
</html>
"""


def _format_history_cell_md(slot: dict[str, Any]) -> str:
    status = slot.get("status")
    if status == "placeholder":
        return "—"
    if status == "unranked":
        delta_md = _render_delta_md(slot.get("delta"))
        return (
            f"`Unranked`{delta_md}"
            f"<br><sub>Submitted on: None<br>Updated on: {slot.get('updated_short')}</sub>"
        )

    delta_md = _render_delta_md(slot.get("delta"))
    sub_disp = slot.get("submission_display") or "—"
    upd_short = slot.get("updated_short") or "—"
    score_disp = slot.get("score_display")
    score_line = f"Score: {score_disp}<br>" if score_disp else ""
    return (
        f"**#{slot.get('rank')}**{delta_md}"
        f"<br><sub>{score_line}Submitted on: {sub_disp}<br>Updated on: {upd_short}</sub>"
    )


def _format_subtask_md(sub: dict[str, Any]) -> str:
    rate = sub.get("rate_display", "0%")
    milestones = sub.get("milestones") or []
    if not milestones:
        return f"**{rate}**"
    ms_parts = [f"{m['label']}: {m['rate_display']}" for m in milestones]
    return f"**{rate}**<br><sub>{' · '.join(ms_parts)}</sub>"


def render_readme(vm: dict[str, Any]) -> str:
    """Render the repository README.md with the full live Markdown leaderboard table."""
    source_url = vm.get("source_url") or "https://nrp.gov.sg/SGEAIchallenge/leaderboard/"
    history_columns = vm.get("history_columns") or []
    subtask_headers = vm.get("subtask_headers") or []
    teams = vm.get("teams") or []
    dropped_teams = vm.get("dropped_teams") or []
    stats = vm.get("stats") or {}

    hist_headers = [f"Rank History {col['slot']}" for col in history_columns]
    sub_headers = [
        f"S{sh['number']}: {sh['name']}<br><sub>({sh.get('points_label', '')})</sub>"
        for sh in subtask_headers
    ]

    header_cells = [
        "Latest Rank",
        "Team",
        *hist_headers,
        "Final Score",
        "Completion Time",
        *sub_headers,
    ]
    align_cells = [":---", ":---"] + [":---"] * len(hist_headers) + [":---:", ":---:"] + [":---:"] * len(sub_headers)

    lines = [
        "# Singapore Embodied AI Challenge — Live Leaderboard Tracker",
        "",
        f"Automated live tracker for the official NRP simulation leaderboard: **{source_url}**",
        "",
        f"- **Official Leaderboard Updated:** `{vm.get('updated_display')}`",
        f"- **Last Checked (SGT):** `{vm.get('captured_at')}`",
        f"- **Ranked Teams:** `{vm.get('ranked_team_count', 0)}` "
        f"(![▲](assets/arrow-up.svg) **{stats.get('improved', 0)}** improved · "
        f"![▲](assets/arrow-up.svg) **{stats.get('newly_ranked', 0)}** newly ranked · "
        f"![▼](assets/arrow-down.svg) **{stats.get('declined', 0)}** dropped · "
        f"**{stats.get('unchanged', 0)}** unchanged)",
        f"- **Snapshots Recorded:** `{vm.get('snapshot_count', 0)}`",
        "",
        "## Legend",
        "",
        "- (![▲](assets/arrow-up.svg) **N**) — Improved by N ranks compared to the previous recorded rank",
        "- (![▲](assets/arrow-up.svg) **New**) — Newly ranked (was `Unranked` previously)",
        "- (![▼](assets/arrow-down.svg) **N**) — Dropped by N ranks compared to the previous recorded rank",
        "- (`–`) — Rank unchanged from the previous recorded rank",
        "- `Unranked` — Team had not submitted a policy or was unranked on that update",
        "- `—` — Empty history slot (5 history columns total, aligned to the 5-submission limit)",
        "",
        "## Live Leaderboard",
        "",
        "| " + " | ".join(header_cells) + " |",
        "| " + " | ".join(align_cells) + " |",
    ]

    def build_md_row(row: dict[str, Any]) -> str:
        rank_val = row.get("rank")
        delta_md = _render_delta_md(row.get("delta"))
        sub_disp = row.get("submission_display") or "—"
        upd_short = row.get("updated_short") or "—"
        rank_top = f"**#{rank_val}**{delta_md}" if rank_val is not None else f"`Unranked`{delta_md}"
        rank_cell = f"{rank_top}<br><sub>Submitted on: {sub_disp}<br>Updated on: {upd_short}</sub>"

        tid = row["team_id"]
        tname = row.get("team_name")
        team_cell = f"**{tname}** (`{tid}`)" if tname else f"**{tid}**"

        hist_cells = [_format_history_cell_md(s) for s in row.get("history_slots", [])]

        score_disp = row.get("score_display") or "–"
        pts = row.get("points")
        max_pts = row.get("max_points", 260)
        score_cell = f"**{score_disp}**<br><sub>{pts} / {max_pts} pts</sub>" if pts is not None else "–"

        time_disp = row.get("completion_time_display") or "–"
        eps_disp = row.get("completed_episodes_display") or ""
        time_cell = f"**{time_disp}**<br><sub>{eps_disp}</sub>" if eps_disp else f"**{time_disp}**"

        subtasks = row.get("subtasks") or []
        if subtasks:
            sub_cells = [_format_subtask_md(s) for s in subtasks]
        else:
            sub_cells = ["–"] * len(subtask_headers)

        cells = [rank_cell, team_cell, *hist_cells, score_cell, time_cell, *sub_cells]
        return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"

    for row in teams:
        lines.append(build_md_row(row))

    if dropped_teams:
        lines.append("")
        lines.append("### Previously Ranked — Currently Unranked")
        lines.append("")
        lines.append("| " + " | ".join(header_cells) + " |")
        lines.append("| " + " | ".join(align_cells) + " |")
        for row in dropped_teams:
            lines.append(build_md_row(row))

    lines.extend(
        [
            "",
            "## Snapshot History",
            "",
        ]
    )
    for s in reversed(vm.get("snapshots_meta") or []):
        note = f" — {s['source_note']}" if s.get("source_note") else ""
        lines.append(
            f"- **{s['updated_display']}** (`data/snapshots/{s['snapshot_id']}.json`) · "
            f"{s['team_count']} ranked teams · source: `{s.get('source', 'live')}`{note}"
        )

    lines.append("")
    return "\n".join(lines)
