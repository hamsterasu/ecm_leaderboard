"""Snapshot storage, deduplication, and per-team 5-column rank history computation."""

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
            "tooltip": "Earliest recorded state",
        }

    if current_rank is not None and prev_rank is None:
        return {
            "direction": "up",
            "delta": None,
            "status": "new",
            "label": "New",
            "tooltip": f"Newly ranked at #{current_rank} (previously unranked)",
        }

    if current_rank is None and prev_rank is not None:
        return {
            "direction": "down",
            "delta": None,
            "status": "dropped_out",
            "label": "Out",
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
        "tooltip": f"No rank change (remained #{current_rank})",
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


def _team_state_key(entry: dict[str, Any] | None) -> tuple[Any, ...]:
    """Key representing a team's distinct rank/submission state on a leaderboard update."""
    if entry is None:
        return ("unranked",)
    return (
        "ranked",
        entry.get("rank"),
        entry.get("submission_datetime") or "",
        entry.get("score_display") or "",
        entry.get("points"),
    )


def _make_placeholder_slot(slot_num: int) -> dict[str, Any]:
    return {
        "slot": slot_num,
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


def build_tracker_data(snapshots: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build (history_index, latest_viewmodel) from chronologically sorted snapshots.

    Each team maintains its own per-team rank history (up to 5 slots) capturing
    distinct previous rank/submission states (including prior 'Unranked' states),
    so different teams can naturally have different update dates in Rank History N.
    """
    if not snapshots:
        raise ValueError("Cannot build tracker data without at least one snapshot.")

    latest_snap = snapshots[-1]
    snap_team_maps: list[dict[str, dict[str, Any]]] = [
        {t["team_id"]: t for t in s.get("teams", [])}
        for s in snapshots
    ]

    history_columns = [{"slot": i + 1} for i in range(MAX_HISTORY_SLOTS)]

    def build_team_states(team_id: str) -> list[dict[str, Any]]:
        """Compress a team's chronological snapshots into distinct state transitions."""
        states: list[dict[str, Any]] = []
        for idx, snap in enumerate(snapshots):
            entry = snap_team_maps[idx].get(team_id)
            state_key = _team_state_key(entry)
            updated_short = _short_date(snap["updated_date"], snap.get("updated_display", ""))

            if states and states[-1]["_state_key"] == state_key:
                # For consecutive unranked states, keep the most recent unranked date
                # so the date shown right before entry is the closest preceding update.
                # For the latest snapshot on a ranked state, update latest_updated_*
                # while preserving first_updated_* for historical entries.
                states[-1]["last_snapshot_id"] = snap["snapshot_id"]
                states[-1]["last_updated_date"] = snap["updated_date"]
                states[-1]["last_updated_short"] = updated_short
                if entry is None:
                    states[-1]["snapshot_id"] = snap["snapshot_id"]
                    states[-1]["updated_date"] = snap["updated_date"]
                    states[-1]["updated_short"] = updated_short
                continue

            if entry is not None:
                states.append(
                    {
                        "_state_key": state_key,
                        "_sub_key": _team_submission_key(entry),
                        "status": "ranked",
                        "snapshot_id": snap["snapshot_id"],
                        "last_snapshot_id": snap["snapshot_id"],
                        "rank": entry["rank"],
                        "submission_datetime": entry.get("submission_datetime") or "",
                        "submission_display": entry.get("submission_display") or "",
                        "updated_date": snap["updated_date"],
                        "updated_short": updated_short,
                        "last_updated_date": snap["updated_date"],
                        "last_updated_short": updated_short,
                        "score_display": entry.get("score_display") or "",
                        "points": entry.get("points"),
                    }
                )
            else:
                states.append(
                    {
                        "_state_key": state_key,
                        "_sub_key": ("unranked",),
                        "status": "unranked",
                        "snapshot_id": snap["snapshot_id"],
                        "last_snapshot_id": snap["snapshot_id"],
                        "rank": None,
                        "submission_datetime": None,
                        "submission_display": "None",
                        "updated_date": snap["updated_date"],
                        "updated_short": updated_short,
                        "last_updated_date": snap["updated_date"],
                        "last_updated_short": updated_short,
                        "score_display": None,
                        "points": None,
                    }
                )

        # Compute chained deltas across states (each state vs the immediately prior state)
        for i, st in enumerate(states):
            if i == 0:
                st["delta"] = compute_rank_delta(st["rank"], None, False)
                st["submission_changed"] = False
            else:
                prev_st = states[i - 1]
                st["delta"] = compute_rank_delta(st["rank"], prev_st["rank"], True)
                st["submission_changed"] = st["_sub_key"] != prev_st["_sub_key"]

        return states

    def build_team_history_slots(
        team_id: str,
    ) -> tuple[dict[str, Any], bool, list[dict[str, Any]], list[dict[str, Any]]]:
        """Return (latest_delta, submission_changed, rank_history_slots, submission_history_slots)."""
        states = build_team_states(team_id)
        latest_state = states[-1]

        # If multiple snapshots exist but the team never changed state at all, mark delta as unchanged
        if len(states) == 1 and len(snapshots) > 1 and latest_state["rank"] is not None:
            latest_delta = compute_rank_delta(latest_state["rank"], latest_state["rank"], True)
            latest_sub_changed = False
        else:
            latest_delta = latest_state["delta"]
            latest_sub_changed = latest_state["submission_changed"]

        # 1. Per-team previous rank states (Rank History 1 = most recent prior state .. Rank History 5)
        prior_states_desc = list(reversed(states[:-1]))[:MAX_HISTORY_SLOTS]
        history_slots: list[dict[str, Any]] = []
        for idx in range(MAX_HISTORY_SLOTS):
            if idx < len(prior_states_desc):
                st = prior_states_desc[idx]
                history_slots.append(
                    {
                        "slot": idx + 1,
                        "status": st["status"],
                        "snapshot_id": st["snapshot_id"],
                        "rank": st["rank"],
                        "delta": st["delta"],
                        "submission_datetime": st["submission_datetime"],
                        "submission_display": st["submission_display"],
                        "updated_date": st["updated_date"],
                        "updated_short": st["updated_short"],
                        "score_display": st["score_display"],
                        "points": st["points"],
                        "submission_changed": st["submission_changed"],
                    }
                )
            else:
                history_slots.append(_make_placeholder_slot(idx + 1))

        # 2. Per-team distinct-submission history (prior states where submission/score differed)
        distinct_subs: list[dict[str, Any]] = []
        seen_sub_keys: set[tuple[Any, ...]] = {latest_state["_sub_key"]}
        for st in reversed(states[:-1]):
            if st["_sub_key"] in seen_sub_keys:
                continue
            seen_sub_keys.add(st["_sub_key"])
            distinct_subs.append(
                {
                    "status": st["status"],
                    "snapshot_id": st["snapshot_id"],
                    "rank": st["rank"],
                    "delta": st["delta"],
                    "submission_datetime": st["submission_datetime"],
                    "submission_display": st["submission_display"],
                    "updated_date": st["updated_date"],
                    "updated_short": st["updated_short"],
                    "score_display": st["score_display"],
                    "points": st["points"],
                    "submission_changed": True,
                }
            )
            if len(distinct_subs) >= MAX_HISTORY_SLOTS:
                break

        submission_slots: list[dict[str, Any]] = []
        for idx in range(MAX_HISTORY_SLOTS):
            if idx < len(distinct_subs):
                rec = dict(distinct_subs[idx])
                rec["slot"] = idx + 1
                submission_slots.append(rec)
            else:
                submission_slots.append(_make_placeholder_slot(idx + 1))

        return latest_delta, latest_sub_changed, history_slots, submission_slots

    # Assemble ranked teams in exact latest leaderboard order
    latest_updated_short = _short_date(latest_snap["updated_date"], latest_snap.get("updated_display", ""))
    ranked_rows: list[dict[str, Any]] = []
    latest_ids: set[str] = set()
    stats = {"improved": 0, "declined": 0, "unchanged": 0, "newly_ranked": 0, "new_submissions": 0}

    for team in latest_snap.get("teams", []):
        tid = team["team_id"]
        latest_ids.add(tid)
        delta, sub_changed, history_slots, submission_slots = build_team_history_slots(tid)

        if delta["status"] == "improved":
            stats["improved"] += 1
        elif delta["status"] == "declined":
            stats["declined"] += 1
        elif delta["status"] == "unchanged":
            stats["unchanged"] += 1
        elif delta["status"] == "new":
            stats["newly_ranked"] += 1
        if sub_changed and delta["status"] != "new":
            stats["new_submissions"] += 1

        row = dict(team)
        row["updated_date"] = latest_snap["updated_date"]
        row["updated_short"] = latest_updated_short
        row["delta"] = delta
        row["submission_changed"] = sub_changed
        row["history_slots"] = history_slots
        row["submission_slots"] = submission_slots
        ranked_rows.append(row)

    # Preserve any teams ranked in earlier snapshots that are absent from the latest leaderboard
    dropped_rows: list[dict[str, Any]] = []
    seen_dropped: set[str] = set()
    for snap_idx in range(len(snapshots) - 2, -1, -1):
        for team in snapshots[snap_idx].get("teams", []):
            tid = team["team_id"]
            if tid in latest_ids or tid in seen_dropped:
                continue
            seen_dropped.add(tid)
            delta, _, history_slots, submission_slots = build_team_history_slots(tid)
            dropped_rows.append(
                {
                    "rank": None,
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
                    "history_slots": history_slots,
                    "submission_slots": submission_slots,
                }
            )

    # Consolidated history.json (compact per-team timeline across all snapshots)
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
