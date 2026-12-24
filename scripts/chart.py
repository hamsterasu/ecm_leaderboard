"""Zero-dependency SVG bump chart generator for team rank progression."""

from __future__ import annotations

import html
from typing import Any

BG_COLOR = "#0b1426"
GRID_COLOR = "#1e293b"
TEXT_PRIMARY = "#f8fafc"
TEXT_SECONDARY = "#94a3b8"
TEXT_MUTED = "#64748b"

# Tier palettes (curated within cohesive color families matching the infographic style)
TIER_FINALISTS = ["#fb7185", "#f43f5e", "#fda4af", "#e11d48", "#fb7185", "#f43f5e"]  # Ranks 1-6 (Coral-Red)
TIER_STANDBY = ["#fbbf24", "#f59e0b", "#fcd34d", "#d97706"]  # Ranks 7-10 (Amber-Gold)
TIER_CONTENDERS = ["#38bdf8", "#0ea5e9", "#22d3ee", "#06b6d4", "#60a5fa"]  # Ranks 11-20 (Sky-Cyan)
TIER_FIELD = ["#818cf8", "#a78bfa", "#6366f1", "#94a3b8", "#64748b"]  # Ranks 21+ (Indigo-Slate)

FONT_FAMILY = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _team_color(latest_rank: int | None, latest_slot: int | None, fallback_idx: int = 0) -> str:
    rank = latest_rank if latest_rank is not None else 999
    slot = (latest_slot - 1) if latest_slot is not None else fallback_idx
    if rank <= 6:
        return TIER_FINALISTS[slot % len(TIER_FINALISTS)]
    if rank <= 10:
        return TIER_STANDBY[slot % len(TIER_STANDBY)]
    if rank <= 20:
        return TIER_CONTENDERS[slot % len(TIER_CONTENDERS)]
    return TIER_FIELD[slot % len(TIER_FIELD)]


def _delta_tag(delta: dict[str, Any] | None) -> tuple[str, str]:
    if not delta or delta.get("direction") == "none":
        return ("", TEXT_MUTED)
    direction = delta["direction"]
    status = delta.get("status", "")
    label = delta.get("label", "")
    if direction == "up":
        txt = "▲ New" if status == "new" else f"▲{label}"
        return (txt, "#4ade80")
    if direction == "down":
        txt = "▼ Out" if status == "dropped_out" else f"▼{label}"
        return (txt, "#f87171")
    return ("–", TEXT_MUTED)


def render_bump_chart_svg(
    bump_chart: dict[str, Any],
    *,
    max_rows: int | None = 20,
    title: str = "Rank Progression",
    subtitle: str | None = None,
) -> str:
    """Render a dark-themed smooth Bézier bump chart SVG.

    - Each column is a leaderboard update (progressing left to right).
    - Each team's rank is drawn as a continuous smooth curve.
    - Circular nodes are rendered ONLY when a team makes a new submission
      (including their initial submission entering the leaderboard).
    """
    snapshots = bump_chart.get("snapshots") or []
    teams = bump_chart.get("teams") or []
    total_max_rank = int(bump_chart.get("max_rank") or 0)

    if not snapshots or not teams:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="220" viewBox="0 0 900 220">'
            f'<rect width="900" height="220" rx="14" fill="{BG_COLOR}"/>'
            f'<text x="450" y="115" fill="{TEXT_SECONDARY}" font-family="{FONT_FAMILY}" '
            f'font-size="16" text-anchor="middle">No leaderboard snapshots available yet.</text></svg>'
        )

    visible_rows = min(max_rows, total_max_rank) if max_rows is not None else total_max_rank
    visible_rows = max(visible_rows, 1)
    is_compact = visible_rows > 25

    n_snaps = len(snapshots)
    left_margin = 218
    right_margin = 258
    col_spacing = max(145, min(230, 560 // max(n_snaps - 1, 1))) if n_snaps > 1 else 260
    plot_width = col_spacing * max(n_snaps - 1, 1)
    width = max(1040, left_margin + plot_width + right_margin)
    if width > left_margin + plot_width + right_margin:
        plot_width = width - left_margin - right_margin

    header_h = 136
    col_header_h = 38
    top_pad = header_h + col_header_h
    row_h = 23 if is_compact else 35
    bottom_pad = 42
    plot_height = (visible_rows - 1) * row_h
    height = top_pad + plot_height + bottom_pad

    def x_for(snap_idx: int) -> float:
        if n_snaps == 1:
            return left_margin + plot_width / 2.0
        return left_margin + (plot_width * snap_idx) / (n_snaps - 1)

    def y_for(row_slot: int) -> float:
        # Clamp off-chart rows slightly below the bottom boundary so lines sweep smoothly up/down
        if row_slot > visible_rows:
            extra = min(2.2, 0.9 + (row_slot - visible_rows) * 0.12)
            return top_pad + (visible_rows - 1 + extra) * row_h
        return top_pad + (row_slot - 1) * row_h

    # Date range badge text
    first_short = snapshots[0]["updated_short"]
    last_short = snapshots[-1]["updated_short"]
    if first_short == last_short:
        range_label = last_short
    else:
        first_compact = snapshots[0]["axis_label"]
        range_label = f"{first_compact} – {last_short}"

    sub_text = subtitle or (
        f"Top {visible_rows} teams · Continuous lines track rank per update · Circles mark new submissions"
        if max_rows is not None and max_rows < total_max_rank
        else f"All {visible_rows} ranked teams · Continuous lines track rank per update · Circles mark new submissions"
    )

    # Filter teams that appear within visible_rows in at least one snapshot
    relevant_teams: list[tuple[int, dict[str, Any]]] = []
    for idx, t in enumerate(teams):
        pts = t.get("points") or []
        if any(p["row_slot"] <= visible_rows for p in pts):
            relevant_teams.append((idx, t))

    # Draw lower-ranked teams first so top-ranked teams render cleanly on top
    relevant_teams.sort(
        key=lambda item: (
            item[1]["latest_row_slot"] if item[1]["latest_row_slot"] is not None else 9999,
            item[0],
        ),
        reverse=True,
    )

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{_esc(title)}">',
        "<defs>",
        f'  <clipPath id="plot-clip">'
        f'    <rect x="{left_margin - 18:.1f}" y="{top_pad - 18:.1f}" '
        f'width="{plot_width + 36:.1f}" height="{plot_height + 34:.1f}"/>'
        f"  </clipPath>",
        "</defs>",
        # Card background
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="14" fill="{BG_COLOR}"/>',
        # Header title (left)
        f'<text x="34" y="48" fill="{TEXT_PRIMARY}" font-family="{FONT_FAMILY}" '
        f'font-size="30" font-weight="800" letter-spacing="-0.6">SGEAI Challenge</text>',
        f'<text x="34" y="82" fill="{TEXT_PRIMARY}" font-family="{FONT_FAMILY}" '
        f'font-size="26" font-weight="800" letter-spacing="-0.4">{_esc(title)}</text>',
        f'<text x="34" y="108" fill="{TEXT_SECONDARY}" font-family="{FONT_FAMILY}" '
        f'font-size="13">{_esc(sub_text)}</text>',
    ]

    # Top-right date range pill + legend
    pill_w = max(195, len(range_label) * 9 + 34)
    pill_x = width - 34 - pill_w
    parts.extend(
        [
            f'<rect x="{pill_x}" y="22" width="{pill_w}" height="34" rx="17" '
            f'fill="#111d35" stroke="#64748b" stroke-width="1.5"/>',
            f'<text x="{pill_x + pill_w / 2:.1f}" y="44" fill="{TEXT_PRIMARY}" font-family="{FONT_FAMILY}" '
            f'font-size="14" font-weight="700" text-anchor="middle">{_esc(range_label)}</text>',
        ]
    )

    # Legend items (2 neat rows right-aligned under pill)
    legend_row1 = [
        ("#f43f5e", "Finalists (1–6)"),
        ("#f59e0b", "Standby (7–10)"),
        ("#38bdf8", "Contenders (11–20)"),
    ]
    lx = width - 34
    for color, lbl in reversed(legend_row1):
        item_w = len(lbl) * 7.2 + 28
        lx -= item_w
        parts.append(f'<rect x="{lx:.1f}" y="73" width="16" height="5" rx="2.5" fill="{color}"/>')
        parts.append(
            f'<text x="{lx + 21:.1f}" y="79" fill="#cbd5e1" font-family="{FONT_FAMILY}" '
            f'font-size="12" font-weight="600">{_esc(lbl)}</text>'
        )
        lx -= 14

    # Row 2 of legend: Field (21+) + New Submission node indicator
    row2_items = [
        ("node", "New Submission"),
        ("line", "Field (21+)"),
    ]
    lx2 = width - 34
    for kind, lbl in row2_items:
        item_w = len(lbl) * 7.2 + 28
        lx2 -= item_w
        if kind == "node":
            parts.append(
                f'<circle cx="{lx2 + 8:.1f}" cy="99" r="5.5" fill="#f43f5e" '
                f'stroke="#ffffff" stroke-width="2"/>'
            )
            parts.append(
                f'<text x="{lx2 + 21:.1f}" y="103" fill="#e2e8f0" font-family="{FONT_FAMILY}" '
                f'font-size="12" font-weight="600">{_esc(lbl)}</text>'
            )
        else:
            parts.append(f'<rect x="{lx2:.1f}" y="97" width="16" height="5" rx="2.5" fill="#818cf8"/>')
            parts.append(
                f'<text x="{lx2 + 21:.1f}" y="103" fill="#cbd5e1" font-family="{FONT_FAMILY}" '
                f'font-size="12" font-weight="600">{_esc(lbl)}</text>'
            )
        lx2 -= 14

    # Subtle divider under header
    parts.append(f'<line x1="34" y1="124" x2="{width - 34}" y2="124" stroke="#1e293b" stroke-width="1"/>')

    # Column headers (leaderboard update dates) & vertical guide lines
    for s in snapshots:
        cx = x_for(s["idx"])
        parts.append(
            f'<text x="{cx:.1f}" y="{header_h + 16}" fill="{TEXT_PRIMARY}" font-family="{FONT_FAMILY}" '
            f'font-size="15" font-weight="800" text-anchor="middle">{_esc(s["axis_label"])}</text>'
        )
        parts.append(
            f'<line x1="{cx:.1f}" y1="{top_pad - 12}" x2="{cx:.1f}" y2="{top_pad + plot_height + 12}" '
            f'stroke="{GRID_COLOR}" stroke-width="1" stroke-dasharray="3 4"/>'
        )

    # Subtle horizontal rank guide lines + Top 6 / Top 10 cutoff lines
    for r in range(1, visible_rows + 1):
        ry = y_for(r)
        parts.append(
            f'<line x1="{left_margin}" y1="{ry:.1f}" x2="{left_margin + plot_width}" y2="{ry:.1f}" '
            f'stroke="#132038" stroke-width="1"/>'
        )

    if visible_rows > 6:
        cut6_y = (y_for(6) + y_for(7)) / 2.0
        parts.append(
            f'<line x1="34" y1="{cut6_y:.1f}" x2="{width - 34}" y2="{cut6_y:.1f}" '
            f'stroke="#f43f5e" stroke-opacity="0.35" stroke-width="1" stroke-dasharray="5 5"/>'
        )
    if visible_rows > 10:
        cut10_y = (y_for(10) + y_for(11)) / 2.0
        parts.append(
            f'<line x1="34" y1="{cut10_y:.1f}" x2="{width - 34}" y2="{cut10_y:.1f}" '
            f'stroke="#f59e0b" stroke-opacity="0.3" stroke-width="1" stroke-dasharray="5 5"/>'
        )

    # Draw continuous rank progression curves (clipped cleanly to plot window)
    stroke_w = 2.8 if is_compact else 4.2
    halo_w = 5.4 if is_compact else 7.8
    node_r = 4.6 if is_compact else 6.4
    node_halo_r = node_r + 2.2

    parts.append('<g clip-path="url(#plot-clip)">')
    for idx, team in relevant_teams:
        pts = team.get("points") or []
        if not pts:
            continue
        color = _team_color(team.get("latest_rank"), team.get("latest_row_slot"), idx)
        # Build continuous cubic Bezier path across consecutive snapshot indices
        seg_paths: list[str] = []
        for i in range(len(pts) - 1):
            p1, p2 = pts[i], pts[i + 1]
            # Only connect adjacent snapshots (if a team dropped out and re-entered later, break cleanly)
            if p2["snapshot_idx"] != p1["snapshot_idx"] + 1:
                continue
            if p1["row_slot"] > visible_rows and p2["row_slot"] > visible_rows:
                continue
            x1, y1 = x_for(p1["snapshot_idx"]), y_for(p1["row_slot"])
            x2, y2 = x_for(p2["snapshot_idx"]), y_for(p2["row_slot"])
            mx = (x1 + x2) / 2.0
            seg_paths.append(f"M {x1:.1f},{y1:.1f} C {mx:.1f},{y1:.1f} {mx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}")

        if seg_paths:
            d_attr = " ".join(seg_paths)
            tip = (
                f"{team['display_name']} — Latest: "
                f"{'#' + str(team['latest_rank']) if team['latest_rank'] is not None else 'Unranked'} "
                f"({team['latest_score']})"
            )
            parts.append(
                f'<path d="{d_attr}" fill="none" stroke="{BG_COLOR}" '
                f'stroke-width="{halo_w}" stroke-linecap="round"/>'
            )
            parts.append(
                f'<path d="{d_attr}" fill="none" stroke="{color}" '
                f'stroke-width="{stroke_w}" stroke-linecap="round" stroke-opacity="0.92">'
                f"<title>{_esc(tip)}</title></path>"
            )

    # Draw submission nodes ONLY where is_new_submission == True (on top of all lines)
    for idx, team in relevant_teams:
        pts = team.get("points") or []
        color = _team_color(team.get("latest_rank"), team.get("latest_row_slot"), idx)
        for p in pts:
            if not p.get("is_new_submission"):
                continue
            if p["row_slot"] > visible_rows:
                continue
            cx = x_for(p["snapshot_idx"])
            cy = y_for(p["row_slot"])
            node_tip = (
                f"{team['display_name']} · Rank #{p['rank']} on {p['updated_short']} · "
                f"Score: {p['score_display']} · Submitted: {p['submission_display']}"
            )
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{node_halo_r:.1f}" fill="{BG_COLOR}"/>')
            parts.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{node_r:.1f}" fill="{color}" '
                f'stroke="#ffffff" stroke-width="2"><title>{_esc(node_tip)}</title></circle>'
            )
    parts.append("</g>")

    # Left-side labels (earliest snapshot standings)
    label_font = 11.5 if is_compact else 13.0
    score_font = 10.5 if is_compact else 12.0
    first_snap_idx = 0
    for team in teams:
        for p in team.get("points") or []:
            if p["snapshot_idx"] == first_snap_idx and p["row_slot"] <= visible_rows:
                cy = y_for(p["row_slot"]) + 4.2
                lbl = team["short_label"]
                if len(lbl) > 13:
                    lbl = lbl[:12] + "…"
                parts.append(
                    f'<text x="48" y="{cy:.1f}" fill="{TEXT_SECONDARY}" font-family="{FONT_FAMILY}" '
                    f'font-size="{label_font}" font-weight="600" text-anchor="end">{p["rank"]}</text>'
                )
                parts.append(
                    f'<text x="58" y="{cy:.1f}" fill="{TEXT_PRIMARY}" font-family="{FONT_FAMILY}" '
                    f'font-size="{label_font}" font-weight="700">{_esc(lbl)}</text>'
                )
                parts.append(
                    f'<text x="{left_margin - 18:.1f}" y="{cy:.1f}" fill="{TEXT_SECONDARY}" font-family="{FONT_FAMILY}" '
                    f'font-size="{score_font}" text-anchor="end">{_esc(p["score_display"])}</text>'
                )
                break

    # Right-side labels (latest snapshot standings)
    rx_base = left_margin + plot_width + 18
    for team in teams:
        slot = team.get("latest_row_slot")
        if slot is None or slot > visible_rows:
            continue
        cy = y_for(slot) + 4.2
        lbl = team["short_label"]
        if len(lbl) > 13:
            lbl = lbl[:12] + "…"
        d_txt, d_col = _delta_tag(team.get("delta"))
        parts.append(
            f'<text x="{rx_base + 18:.1f}" y="{cy:.1f}" fill="{TEXT_SECONDARY}" font-family="{FONT_FAMILY}" '
            f'font-size="{label_font}" font-weight="700" text-anchor="end">{team["latest_rank"]}</text>'
        )
        parts.append(
            f'<text x="{rx_base + 28:.1f}" y="{cy:.1f}" fill="{TEXT_PRIMARY}" font-family="{FONT_FAMILY}" '
            f'font-size="{label_font}" font-weight="700">{_esc(lbl)}</text>'
        )
        parts.append(
            f'<text x="{width - 78:.1f}" y="{cy:.1f}" fill="{TEXT_SECONDARY}" font-family="{FONT_FAMILY}" '
            f'font-size="{score_font}" text-anchor="end">{_esc(team["latest_score"])}</text>'
        )
        if d_txt:
            parts.append(
                f'<text x="{width - 28:.1f}" y="{cy:.1f}" fill="{d_col}" font-family="{FONT_FAMILY}" '
                f'font-size="{score_font - 0.5}" font-weight="700" text-anchor="end">{_esc(d_txt)}</text>'
            )

    parts.append("</svg>\n")
    return "\n".join(parts)
