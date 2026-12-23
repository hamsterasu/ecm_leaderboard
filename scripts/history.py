"""Snapshot storage, deduplication, and 5-column rank history computation."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

MAX_HISTORY_SLOTS = 5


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
    - Improved rank or Unranked -> Ranked => direction='up' (green arrow)
    - Worsened rank or Ranked -> Unranked => direction='down' (red arrow)
    - Same rank => direction='same'
    - No previous snapshot or remained unranked => direction='none'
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
            "label": "NEW",
            "tooltip": f"Newly ranked at #{current_rank} (previously unranked)",
        }

    if current_rank is None and prev_rank is not None:
        return {
            "direction": "down",
            "delta": None,
            "status": "dropped_out",
            "label": "OUT",
            "tooltip": f"Unranked (previously #{prev_rank})",
        }

    if current_rank is None and prev_rank is None:
        return {
            "direction": "none",
            "delta": None,
            "status": "unranked",
            "label": "",
            "tooltip": "Unranked in both snapshots",
        }

    assert current_rank is not None and prev_rank is not None
    diff = prev_rank - current_rank  # positive = improved (e.g. 6 -> 1 => +5)
    if diff > 0:
        return {
            "direction": "up",
            "delta": diff,
            "status": "improved",
            "label": str(diff),
            "tooltip": f"Improved {diff} {'place' if diff == 1 else 'places'} (from #{prev_rank} to #{current_rank})",
        }
    if diff < 0:
        drop = abs(diff)
        return {
            "direction": "down",
            "delta": diff,
            "status": "declined",
            "label": str(drop),
            "tooltip": f"Dropped {drop} {'place' if drop == 1 else 'places'} (from #{prev_rank} to #{current_rank})",
        }
    return {
        "direction": "same",
        "delta": 0,
        "status": "unchanged",
        "label": "0",
        "tooltip": f"No change (remained #{current_rank})",
    }


def _team_submission_key(entry: dict[str, Any] | None) -> tuple[Any, ...]:
    if entry is None:
        return ("unranked",)
    return (
        entry.get("submission_datetime") or "",
        entry.get("score_display") or "",
        entry.get("points"),
        entry.get("completion_time_display") or "",
    )


def build_tracker_data(snapshots: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build (history_index, latest_viewmodel) from chronologically sorted snapshots."""
    if not snapshots:
        raise ValueError("Cannot build tracker data without at least one snapshot.")

    latest_snap = snapshots[-1]
    prev_snaps_all = snapshots[:-1]  # chronological: oldest -> most recent prior
    # Index team lookups per snapshot
    snap_team_maps: list[dict[str, dict[str, Any]]] = [
        {t["team_id"]: t for t in s.get("teams", [])}
        for s in snapshots
    ]

    # Metadata for the 5 previous rank history columns (Prev 1 = most recent prior)
    prev_indices_desc = list(range(len(snapshots) - 2, -1, -1))[:MAX_HISTORY_SLOTS]
    history_columns: list[dict[str, Any]] = []
    for slot_idx in range(MAX_HISTORY_SLOTS):
        if slot_idx < len(prev_indices_desc):
            snap_idx = prev_indices_desc[slot_idx]
            snap = snapshots[snap_idx]
            history_columns.append(
                {
                    "slot": slot_idx + 1,
                    "status": "populated",
                    "snapshot_id": snap["snapshot_id"],
                    "updated_date": snap["updated_date"],
                    "updated_display": snap.get("updated_display") or snap["updated_date"],
                    "updated_short": _short_date(snap["updated_date"], snap.get("updated_display", "")),
                    "source": snap.get("source", "live"),
                    "team_count": len(snap.get("teams", [])),
                }
            )
        else:
            history_columns.append(
                {
                    "slot": slot_idx + 1,
                    "status": "placeholder",
                    "snapshot_id": None,
                    "updated_date": None,
                    "updated_display": None,
                    "updated_short": None,
                    "source": None,
                    "team_count": 0,
                }
            )

    def build_team_history_slots(team_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Build 5 update-aligned history slots AND up to 5 distinct-submission history slots."""
        # 1. Update-aligned 5 slots (Prev 1 = most recent prior snapshot .. Prev 5)
        slots: list[dict[str, Any]] = []
        for slot_idx in range(MAX_HISTORY_SLOTS):
            if slot_idx >= len(prev_indices_desc):
                slots.append(
                    {
                        "slot": slot_idx + 1,
                        "status": "placeholder",
                        "rank": None,
                        "delta": compute_rank_delta(None, None, False),
                        "submission_datetime": None,
                        "submission_display": None,
                        "updated_date": None,
                        "updated_short": None,
                        "score_display": None,
                        "points": None,
                        "submission_changed": False,
                    }
                )
                continue

            snap_idx = prev_indices_desc[slot_idx]
            snap = snapshots[snap_idx]
            entry = snap_team_maps[snap_idx].get(team_id)
            has_older = snap_idx > 0
            older_entry = snap_team_maps[snap_idx - 1].get(team_id) if has_older else None

            cur_rank = entry["rank"] if entry else None
            old_rank = older_entry["rank"] if older_entry else None
            delta = compute_rank_delta(cur_rank, old_rank, has_older)

            sub_changed = False
            if entry is not None and has_older:
                sub_changed = _team_submission_key(entry) != _team_submission_key(older_entry)

            if entry is not None:
                slots.append(
                    {
                        "slot": slot_idx + 1,
                        "status": "ranked",
                        "snapshot_id": snap["snapshot_id"],
                        "rank": entry["rank"],
                        "delta": delta,
                        "submission_datetime": entry.get("submission_datetime") or "",
                        "submission_display": entry.get("submission_display") or "",
                        "updated_date": snap["updated_date"],
                        "updated_short": _short_date(snap["updated_date"], snap.get("updated_display", "")),
                        "score_display": entry.get("score_display") or "",
                        "points": entry.get("points"),
                        "submission_changed": sub_changed,
                    }
                )
            else:
                slots.append(
                    {
                        "slot": slot_idx + 1,
                        "status": "unranked",
                        "snapshot_id": snap["snapshot_id"],
                        "rank": None,
                        "delta": delta,
                        "submission_datetime": None,
                        "submission_display": "No submission",
                        "updated_date": snap["updated_date"],
                        "updated_short": _short_date(snap["updated_date"], snap.get("updated_display", "")),
                        "score_display": None,
                        "points": None,
                        "submission_changed": False,
                    }
                )

        # 2. Distinct-submission history (prior snapshots where the team had a distinct submission or unranked state)
        latest_entry = snap_team_maps[-1].get(team_id)
        latest_sub_key = _team_submission_key(latest_entry)
        distinct_records: list[dict[str, Any]] = []
        seen_keys: set[tuple[Any, ...]] = {latest_sub_key}
        for snap_idx in range(len(snapshots) - 2, -1, -1):
            snap = snapshots[snap_idx]
            entry = snap_team_maps[snap_idx].get(team_id)
            key = _team_submission_key(entry)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            has_older = snap_idx > 0
            older_entry = snap_team_maps[snap_idx - 1].get(team_id) if has_older else None
            delta = compute_rank_delta(
                entry["rank"] if entry else None,
                older_entry["rank"] if older_entry else None,
                has_older,
            )
            if entry is not None:
                distinct_records.append(
                    {
                        "status": "ranked",
                        "snapshot_id": snap["snapshot_id"],
                        "rank": entry["rank"],
                        "delta": delta,
                        "submission_datetime": entry.get("submission_datetime") or "",
                        "submission_display": entry.get("submission_display") or "",
                        "updated_date": snap["updated_date"],
                        "updated_short": _short_date(snap["updated_date"], snap.get("updated_display", "")),
                        "score_display": entry.get("score_display") or "",
                        "points": entry.get("points"),
                        "submission_changed": True,
                    }
                )
            else:
                distinct_records.append(
                    {
                        "status": "unranked",
                        "snapshot_id": snap["snapshot_id"],
                        "rank": None,
                        "delta": delta,
                        "submission_datetime": None,
                        "submission_display": "No submission",
                        "updated_date": snap["updated_date"],
                        "updated_short": _short_date(snap["updated_date"], snap.get("updated_display", "")),
                        "score_display": None,
                        "points": None,
                        "submission_changed": False,
                    }
                )
            if len(distinct_records) >= MAX_HISTORY_SLOTS:
                break

        sub_slots: list[dict[str, Any]] = []
        for idx in range(MAX_HISTORY_SLOTS):
            if idx < len(distinct_records):
                rec = dict(distinct_records[idx])
                rec["slot"] = idx + 1
                sub_slots.append(rec)
            else:
                sub_slots.append(
                    {
                        "slot": idx + 1,
                        "status": "placeholder",
                        "rank": None,
                        "delta": compute_rank_delta(None, None, False),
                        "submission_datetime": None,
                        "submission_display": None,
                        "updated_date": None,
                        "updated_short": None,
                        "score_display": None,
                        "points": None,
                        "submission_changed": False,
                    }
                )

        return slots, sub_slots

    # Assemble ranked teams in exact latest leaderboard order
    has_prev = len(prev_snaps_all) > 0
    prev_latest_map = snap_team_maps[-2] if has_prev else {}
    latest_updated_short = _short_date(latest_snap["updated_date"], latest_snap.get("updated_display", ""))

    ranked_rows: list[dict[str, Any]] = []
    latest_ids: set[str] = set()
    stats = {"improved": 0, "declined": 0, "unchanged": 0, "newly_ranked": 0, "new_submissions": 0}

    for team in latest_snap.get("teams", []):
        tid = team["team_id"]
        latest_ids.add(tid)
        prev_entry = prev_latest_map.get(tid)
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

        history_slots, submission_slots = build_team_history_slots(tid)
        row = dict(team)
        row["updated_date"] = latest_snap["updated_date"]
        row["updated_short"] = latest_updated_short
        row["delta"] = delta
        row["submission_changed"] = sub_changed
        row["history_slots"] = history_slots
        row["submission_slots"] = submission_slots
        ranked_rows.append(row)

    # Check for any teams ranked in earlier snapshots that are no longer on the latest leaderboard
    dropped_rows: list[dict[str, Any]] = []
    seen_dropped: set[str] = set()
    for snap_idx in range(len(snapshots) - 2, -1, -1):
        for team in snapshots[snap_idx].get("teams", []):
            tid = team["team_id"]
            if tid in latest_ids or tid in seen_dropped:
                continue
            seen_dropped.add(tid)
            prev_entry = prev_latest_map.get(tid)
            delta = compute_rank_delta(None, prev_entry["rank"] if prev_entry else None, has_prev)
            history_slots, submission_slots = build_team_history_slots(tid)
            dropped_rows.append(
                {
                    "rank": None,
                    "team_id": tid,
                    "team_name": team.get("team_name"),
                    "is_top_tier": False,
                    "submission_datetime": None,
                    "submission_display": "Currently unranked",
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
                    "history_slots": history_slots,
                    "submission_slots": submission_slots,
                }
            )

    # Build consolidated history.json (compact per-team timeline across all snapshots)
    all_team_ids = [r["team_id"] for r in ranked_rows] + [r["team_id"] for r in dropped_rows]
    team_timelines: dict[str, list[dict[str, Any]]] = {}
    for tid in all_team_ids:
        timeline: list[dict[str, Any]] = []
        for idx, snap in enumerate(snapshots):
            entry = snap_team_maps[idx].get(tid)
            older = snap_team_maps[idx - 1].get(tid) if idx > 0 else None
            delta = compute_rank_delta(
                entry["rank"] if entry else None,
                older["rank"] if older else None,
                idx > 0,
            )
            timeline.append(
                {
                    "snapshot_id": snap["snapshot_id"],
                    "updated_date": snap["updated_date"],
                    "rank": entry["rank"] if entry else None,
                    "status": "ranked" if entry else "unranked",
                    "delta": delta,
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
        "updated_date": latest_snap["updated_date"],
        "updated_display": latest_snap.get("updated_display") or latest_snap["updated_date"],
        "updated_short": latest_updated_short,
        "captured_at": latest_snap.get("captured_at"),
        "snapshot_count": len(snapshots),
        "ranked_team_count": len(ranked_rows),
        "dropped_team_count": len(dropped_rows),
        "stats": stats,
        "subtask_headers": latest_snap.get("subtask_headers", []),
        "history_columns": history_columns,
        "snapshots_meta": history_index["snapshots"],
        "teams": ranked_rows,
        "dropped_teams": dropped_rows,
    }

    return history_index, latest_viewmodel
