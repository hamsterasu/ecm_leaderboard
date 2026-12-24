"""Snapshot storage, deduplication, submission tracking, and bump-chart series builder."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

MAX_SUBMISSION_SLOTS = 5


def _short_date(updated_date: str, updated_display: str = "") -> str:
    """Format '2026-12-14' or '14 December 2026' concisely as '14 Dec 2026'."""
    months = {
        "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr",
        "05": "May", "06": "Jun", "07": "Jul", "08": "Aug",
        "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
    }
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", updated_date.strip())
    if m:
        year, mon, day = m.groups()
        return f"{int(day)} {months.get(mon, mon)} {year}"
    return updated_display or updated_date


def _compact_date(updated_date: str, updated_display: str = "") -> str:
    """Format '2026-12-14' concisely as '14 Dec' for chart column headings."""
    months = {
        "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr",
        "05": "May", "06": "Jun", "07": "Jul", "08": "Aug",
        "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
    }
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", updated_date.strip())
    if m:
        _, mon, day = m.groups()
        return f"{int(day)} {months.get(mon, mon)}"
    return updated_display or updated_date


def snapshot_content_digest(snapshot: dict[str, Any]) -> str:
    """Stable hash of leaderboard rankings, scores, submissions, and subtasks."""
    normalized = {
        "updated_date": snapshot.get("updated_date", ""),
        "teams": [
            {
                "rank": t.get("rank"),
                "team_id": t.get("team_id"),
                "team_name": t.get("team_name"),
                "submission_datetime": t.get("submission_datetime"),
                "score_display": t.get("score_display"),
                "points": t.get("points"),
                "completion_time_display": t.get("completion_time_display"),
                "completed_episodes_display": t.get("completed_episodes_display"),
                "subtasks": t.get("subtasks", []),
            }
            for t in snapshot.get("teams", [])
        ],
    }
    raw = json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _snapshot_sort_key(snapshot: dict[str, Any]) -> tuple[str, int, str]:
    sid = str(snapshot.get("snapshot_id", ""))
    updated_date = str(snapshot.get("updated_date", ""))
    m = re.search(r"_(\d+)$", sid)
    seq = int(m.group(1)) if m else 1
    return (updated_date, seq, sid)


def load_snapshots(snapshots_dir: Path) -> list[dict[str, Any]]:
    """Load all JSON snapshots sorted chronologically (oldest -> newest)."""
    if not snapshots_dir.exists():
        return []
    snapshots: list[dict[str, Any]] = []
    for path in sorted(snapshots_dir.glob("*.json")):
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not data.get("snapshot_id"):
            data["snapshot_id"] = path.stem
        snapshots.append(data)
    snapshots.sort(key=_snapshot_sort_key)
    return snapshots


def save_snapshot_if_changed(
    snapshots_dir: Path,
    new_snapshot: dict[str, Any],
) -> tuple[bool, Path | None, list[dict[str, Any]]]:
    """Persist new_snapshot if it represents a new update or changed standings.

    Returns (changed, saved_path, all_snapshots_sorted).
    """
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    existing = load_snapshots(snapshots_dir)
    new_digest = snapshot_content_digest(new_snapshot)

    if existing:
        latest = existing[-1]
        if snapshot_content_digest(latest) == new_digest:
            return (False, None, existing)

    updated_date = new_snapshot["updated_date"]
    same_date = [s for s in existing if s.get("updated_date") == updated_date]
    if not same_date:
        snapshot_id = updated_date
    else:
        max_seq = 1
        for s in same_date:
            m = re.search(r"_(\d+)$", str(s.get("snapshot_id", "")))
            if m:
                max_seq = max(max_seq, int(m.group(1)))
        snapshot_id = f"{updated_date}_{max_seq + 1}"

    to_save = dict(new_snapshot)
    to_save["snapshot_id"] = snapshot_id
    out_path = snapshots_dir / f"{snapshot_id}.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(to_save, f, indent=2, ensure_ascii=False)
        f.write("\n")

    all_snapshots = load_snapshots(snapshots_dir)
    return (True, out_path, all_snapshots)


def compute_rank_delta(
    current_rank: int | None,
    prev_rank: int | None,
    has_prev_snapshot: bool,
) -> dict[str, Any]:
    """Compute green/red arrow metadata comparing current_rank against prev_rank.

    Lower numeric rank is better (#1 > #2).
    """
    if not has_prev_snapshot:
        return {
            "direction": "none",
            "delta": None,
            "status": "initial",
            "label": "",
            "tooltip": "Earliest recorded snapshot",
        }

    if current_rank is not None and prev_rank is None:
        return {
            "direction": "up",
            "delta": None,
            "status": "new",
            "label": "New",
            "tooltip": f"Newly ranked at #{current_rank} (unranked in last update)",
        }

    if current_rank is None and prev_rank is not None:
        return {
            "direction": "down",
            "delta": None,
            "status": "dropped_out",
            "label": "Out",
            "tooltip": f"Unranked (was #{prev_rank} in last update)",
        }

    if current_rank is None and prev_rank is None:
        return {
            "direction": "none",
            "delta": None,
            "status": "unranked",
            "label": "",
            "tooltip": "Unranked in both updates",
        }

    assert current_rank is not None and prev_rank is not None
    diff = prev_rank - current_rank  # positive = improved (e.g. 16 -> 10 => +6)
    if diff > 0:
        return {
            "direction": "up",
            "delta": diff,
            "status": "improved",
            "label": str(diff),
            "tooltip": f"Improved {diff} {'place' if diff == 1 else 'places'} vs last update (#{prev_rank} → #{current_rank})",
        }
    if diff < 0:
        drop = abs(diff)
        return {
            "direction": "down",
            "delta": diff,
            "status": "declined",
            "label": str(drop),
            "tooltip": f"Dropped {drop} {'place' if drop == 1 else 'places'} vs last update (#{prev_rank} → #{current_rank})",
        }
    return {
        "direction": "same",
        "delta": 0,
        "status": "unchanged",
        "label": "0",
        "tooltip": f"No rank change vs last update (remained #{current_rank})",
    }


def _team_submission_key(entry: dict[str, Any] | None) -> tuple[Any, ...]:
    """Identify a distinct policy submission for a team."""
    if entry is None:
        return ("unranked",)
    sub_dt = (entry.get("submission_datetime") or "").strip()
    score = (entry.get("score_display") or "").strip()
    pts = entry.get("points")
    return (sub_dt, score, pts)


def build_tracker_data(snapshots: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build (history_index, latest_viewmodel) from chronologically sorted snapshots.

    - Current rank arrow compares strictly against the immediately preceding leaderboard update.
    - 5 submission columns track each team's chronological submission dates (Submission 1..5).
    - `bump_chart` provides continuous per-team rank trajectories across all leaderboard updates,
      flagging `is_new_submission=True` whenever a team submits a new policy (or enters the board).
    """
    if not snapshots:
        raise ValueError("Cannot build tracker data without at least one snapshot.")

    latest_snap = snapshots[-1]
    has_prev = len(snapshots) > 1
    prev_snap = snapshots[-2] if has_prev else None

    # Map team_id -> (row_slot_1based, team_dict) per snapshot
    snap_team_maps: list[dict[str, dict[str, Any]]] = []
    snap_slot_maps: list[dict[str, int]] = []
    for s in snapshots:
        tmap: dict[str, dict[str, Any]] = {}
        smap: dict[str, int] = {}
        for row_idx, t in enumerate(s.get("teams", []), start=1):
            tid = t["team_id"]
            tmap[tid] = t
            smap[tid] = row_idx
        snap_team_maps.append(tmap)
        snap_slot_maps.append(smap)

    prev_team_map = snap_team_maps[-2] if has_prev else {}
    submission_columns = [{"slot": i + 1} for i in range(MAX_SUBMISSION_SLOTS)]

    def build_team_submissions_and_series(
        team_id: str,
    ) -> tuple[list[dict[str, Any]], int, list[dict[str, Any]]]:
        """Return (5 submission_slots, total_distinct_submissions, bump_chart_points)."""
        distinct_subs: list[dict[str, Any]] = []
        last_seen_sub_key: tuple[Any, ...] | None = None
        seen_sub_keys: set[tuple[Any, ...]] = set()
        series_points: list[dict[str, Any]] = []

        for snap_idx, snap in enumerate(snapshots):
            entry = snap_team_maps[snap_idx].get(team_id)
            if entry is None:
                continue

            sub_key = _team_submission_key(entry)
            is_new_sub = (last_seen_sub_key is None) or (sub_key != last_seen_sub_key)
            last_seen_sub_key = sub_key

            if sub_key not in seen_sub_keys:
                seen_sub_keys.add(sub_key)
                distinct_subs.append(
                    {
                        "submission_datetime": entry.get("submission_datetime") or "",
                        "submission_display": entry.get("submission_display") or "—",
                        "score_display": entry.get("score_display") or "",
                        "rank_at_submission": entry.get("rank"),
                    }
                )

            series_points.append(
                {
                    "snapshot_idx": snap_idx,
                    "snapshot_id": snap["snapshot_id"],
                    "updated_date": snap["updated_date"],
                    "updated_short": _short_date(snap["updated_date"], snap.get("updated_display", "")),
                    "rank": entry["rank"],
                    "row_slot": snap_slot_maps[snap_idx][team_id],
                    "score_display": entry.get("score_display") or "",
                    "points": entry.get("points"),
                    "completion_time_display": entry.get("completion_time_display") or "–",
                    "submission_datetime": entry.get("submission_datetime") or "",
                    "submission_display": entry.get("submission_display") or "—",
                    "is_new_submission": is_new_sub,
                }
            )

        # Keep up to 5 chronological submissions (if >5 ever recorded, keep the 5 most recent)
        visible_subs = distinct_subs[-MAX_SUBMISSION_SLOTS:]
        slots: list[dict[str, Any]] = []
        for idx in range(MAX_SUBMISSION_SLOTS):
            if idx < len(visible_subs):
                rec = visible_subs[idx]
                slots.append(
                    {
                        "slot": idx + 1,
                        "status": "submitted",
                        "is_latest": idx == len(visible_subs) - 1,
                        "submission_datetime": rec["submission_datetime"],
                        "submission_display": rec["submission_display"],
                        "score_display": rec["score_display"],
                    }
                )
            else:
                slots.append(
                    {
                        "slot": idx + 1,
                        "status": "empty",
                        "is_latest": False,
                        "submission_datetime": None,
                        "submission_display": None,
                        "score_display": None,
                    }
                )

        return slots, len(distinct_subs), series_points

    latest_updated_short = _short_date(latest_snap["updated_date"], latest_snap.get("updated_display", ""))
    ranked_rows: list[dict[str, Any]] = []
    chart_teams: list[dict[str, Any]] = []
    latest_ids: set[str] = set()
    stats = {"improved": 0, "declined": 0, "unchanged": 0, "newly_ranked": 0, "new_submissions": 0}

    for row_slot, team in enumerate(latest_snap.get("teams", []), start=1):
        tid = team["team_id"]
        latest_ids.add(tid)
        prev_entry = prev_team_map.get(tid)
        delta = compute_rank_delta(team["rank"], prev_entry["rank"] if prev_entry else None, has_prev)
        sub_changed = has_prev and (_team_submission_key(team) != _team_submission_key(prev_entry))

        if delta["status"] == "improved":
            stats["improved"] += 1
        elif delta["status"] == "declined":
            stats["declined"] += 1
        elif delta["status"] == "unchanged":
            stats["unchanged"] += 1
        elif delta["status"] == "new":
            stats["newly_ranked"] += 1
        if sub_changed and prev_entry is not None:
            stats["new_submissions"] += 1

        sub_slots, sub_count, series_points = build_team_submissions_and_series(tid)

        row = dict(team)
        row["row_slot"] = row_slot
        row["updated_date"] = latest_snap["updated_date"]
        row["updated_short"] = latest_updated_short
        row["delta"] = delta
        row["submission_changed"] = sub_changed
        row["submission_count"] = sub_count
        row["submission_slots"] = sub_slots
        ranked_rows.append(row)

        chart_teams.append(
            {
                "team_id": tid,
                "team_name": team.get("team_name"),
                "display_name": f"{team['team_name']} ({tid})" if team.get("team_name") else tid,
                "short_label": team.get("team_name") or tid,
                "latest_rank": team["rank"],
                "latest_row_slot": row_slot,
                "latest_score": team.get("score_display") or "",
                "delta": delta,
                "submission_count": sub_count,
                "points": series_points,
            }
        )

    # Preserve any teams ranked in earlier snapshots that are absent from the latest leaderboard
    dropped_rows: list[dict[str, Any]] = []
    seen_dropped: set[str] = set()
    for snap_idx in range(len(snapshots) - 2, -1, -1):
        for team in snapshots[snap_idx].get("teams", []):
            tid = team["team_id"]
            if tid in latest_ids or tid in seen_dropped:
                continue
            seen_dropped.add(tid)
            prev_entry = prev_team_map.get(tid)
            delta = compute_rank_delta(None, prev_entry["rank"] if prev_entry else None, has_prev)
            sub_slots, sub_count, series_points = build_team_submissions_and_series(tid)
            dropped_rows.append(
                {
                    "rank": None,
                    "row_slot": None,
                    "team_id": tid,
                    "team_name": team.get("team_name"),
                    "is_top_tier": False,
                    "submission_datetime": None,
                    "submission_display": "None",
                    "updated_date": latest_snap["updated_date"],
                    "updated_short": latest_updated_short,
                    "score_pct": None,
                    "score_display": "–",
                    "points": None,
                    "max_points": 260,
                    "completion_time_s": None,
                    "completion_time_display": "–",
                    "completed_episodes_display": "Not on latest leaderboard",
                    "subtasks": [],
                    "delta": delta,
                    "submission_changed": False,
                    "submission_count": sub_count,
                    "submission_slots": sub_slots,
                }
            )
            chart_teams.append(
                {
                    "team_id": tid,
                    "team_name": team.get("team_name"),
                    "display_name": f"{team['team_name']} ({tid})" if team.get("team_name") else tid,
                    "short_label": team.get("team_name") or tid,
                    "latest_rank": None,
                    "latest_row_slot": None,
                    "latest_score": "–",
                    "delta": delta,
                    "submission_count": sub_count,
                    "points": series_points,
                }
            )

    # Build snapshot labels for chart X-axis (handle intraday duplicates cleanly)
    date_counts: dict[str, int] = {}
    for s in snapshots:
        d = s["updated_date"]
        date_counts[d] = date_counts.get(d, 0) + 1

    seen_dates: dict[str, int] = {}
    chart_snapshots: list[dict[str, Any]] = []
    for idx, s in enumerate(snapshots):
        d = s["updated_date"]
        seen_dates[d] = seen_dates.get(d, 0) + 1
        base_lbl = _compact_date(d, s.get("updated_display", ""))
        axis_lbl = f"{base_lbl} #{seen_dates[d]}" if date_counts[d] > 1 else base_lbl
        chart_snapshots.append(
            {
                "idx": idx,
                "snapshot_id": s["snapshot_id"],
                "updated_date": d,
                "updated_display": s.get("updated_display") or d,
                "updated_short": _short_date(d, s.get("updated_display", "")),
                "axis_label": axis_lbl,
                "team_count": len(s.get("teams", [])),
            }
        )

    bump_chart = {
        "snapshots": chart_snapshots,
        "max_rank": max((len(s.get("teams", [])) for s in snapshots), default=0),
        "teams": chart_teams,
    }

    # Consolidated history.json
    all_team_ids = [r["team_id"] for r in ranked_rows] + [r["team_id"] for r in dropped_rows]
    team_timelines: dict[str, list[dict[str, Any]]] = {}
    for tid in all_team_ids:
        timeline: list[dict[str, Any]] = []
        last_sub: tuple[Any, ...] | None = None
        for idx, snap in enumerate(snapshots):
            entry = snap_team_maps[idx].get(tid)
            older = snap_team_maps[idx - 1].get(tid) if idx > 0 else None
            delta = compute_rank_delta(
                entry["rank"] if entry else None,
                older["rank"] if older else None,
                idx > 0,
            )
            is_new_sub = False
            if entry is not None:
                sk = _team_submission_key(entry)
                is_new_sub = (last_sub is None) or (sk != last_sub)
                last_sub = sk
            timeline.append(
                {
                    "snapshot_id": snap["snapshot_id"],
                    "updated_date": snap["updated_date"],
                    "rank": entry["rank"] if entry else None,
                    "status": "ranked" if entry else "unranked",
                    "delta": delta,
                    "is_new_submission": is_new_sub,
                    "submission_datetime": entry.get("submission_datetime") if entry else None,
                    "submission_display": entry.get("submission_display") if entry else None,
                    "score_display": entry.get("score_display") if entry else None,
                    "points": entry.get("points") if entry else None,
                }
            )
        team_timelines[tid] = timeline

    history_index = {
        "source_url": latest_snap.get("source_url"),
        "snapshot_count": len(snapshots),
        "snapshots": [
            {
                "snapshot_id": s["snapshot_id"],
                "updated_date": s["updated_date"],
                "updated_display": s.get("updated_display") or s["updated_date"],
                "captured_at": s.get("captured_at"),
                "source": s.get("source", "live"),
                "source_note": s.get("source_note"),
                "team_count": len(s.get("teams", [])),
            }
            for s in snapshots
        ],
        "teams": team_timelines,
    }

    latest_viewmodel = {
        "source_url": latest_snap.get("source_url"),
        "latest_snapshot_id": latest_snap["snapshot_id"],
        "previous_snapshot_id": prev_snap["snapshot_id"] if prev_snap else None,
        "previous_updated_short": _short_date(prev_snap["updated_date"], prev_snap.get("updated_display", ""))
        if prev_snap
        else None,
        "updated_date": latest_snap["updated_date"],
        "updated_display": latest_snap.get("updated_display") or latest_snap["updated_date"],
        "updated_short": latest_updated_short,
        "captured_at": latest_snap.get("captured_at"),
        "snapshot_count": len(snapshots),
        "ranked_team_count": len(ranked_rows),
        "dropped_team_count": len(dropped_rows),
        "stats": stats,
        "subtask_headers": latest_snap.get("subtask_headers", []),
        "submission_columns": submission_columns,
        "snapshots_meta": history_index["snapshots"],
        "bump_chart": bump_chart,
        "teams": ranked_rows,
        "dropped_teams": dropped_rows,
    }

    return history_index, latest_viewmodel
