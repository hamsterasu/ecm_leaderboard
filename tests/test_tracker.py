"""Unit tests for the SGEAI Challenge live leaderboard tracker."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.history import (
    MAX_HISTORY_SLOTS,
    build_tracker_data,
    compute_rank_delta,
    save_snapshot_if_changed,
)
from scripts.render import render_html, render_readme
from scripts.scraper import parse_leaderboard_html

SAMPLE_HTML = """<!doctype html>
<html><body>
<div class="lb-meta">
  <p class="lb-updated">Updated <time datetime="2026-12-25">25 December 2026</time></p>
</div>
<table class="lb-matrix">
  <thead>
    <tr>
      <th class="lb-team-h">Team</th>
      <th class="lb-score-h">Final score</th>
      <th class="lb-time-h">Completion time</th>
      <th class="lb-grp"><span class="lb-grp-no">Subtask 1</span><span class="lb-grp-name">Open chamber lid</span><span class="lb-grp-pts">2 points</span></th>
      <th class="lb-grp ge"><span class="lb-grp-no">Subtask 2</span><span class="lb-grp-name">Remove old disk</span><span class="lb-grp-pts">1 point</span></th>
    </tr>
  </thead>
  <tbody>
    <tr class="lb-top">
      <th scope="row" class="lb-team">
        <div>
          <span class="lb-rank"><span class="lb-sr">Rank </span>1</span>
          <span class="lb-who"><strong>manexus</strong><span>ECM-152</span><time datetime="2026-12-24T09:15+08:00">24 Dec 2026, 09:15</time></span>
        </div>
      </th>
      <td class="lb-score"><b>100.00%</b><span>260 / 260 pts</span></td>
      <td class="lb-time"><b>70.2 s</b><span>20 of 20 episodes</span></td>
      <td class="lb-s">
        <span class="lb-rate lv-full">100%<span class="lb-sr"> success rate</span></span>
        <ul class="lb-ms-list">
          <li><span class="lb-mini"><span style="--v:100"></span></span><span class="lb-ms-l">Lift ≥1 cm</span><b class="lv-full">100%</b></li>
          <li><span class="lb-mini"><span style="--v:95"></span></span><span class="lb-ms-l">Stable open</span><b class="lv-part">95%</b></li>
        </ul>
      </td>
      <td class="lb-s ge"><span class="lb-rate lv-full">100%<span class="lb-sr"> success rate</span></span></td>
    </tr>
    <tr class="lb-split-row"><td colspan="5"><span>Ranks 11 and below</span></td></tr>
    <tr class="lb-rest">
      <th scope="row" class="lb-team">
        <div>
          <span class="lb-rank"><span class="lb-sr">Rank </span>11</span>
          <span class="lb-who"><strong>ECM-999</strong><time datetime="2026-12-20">20 Dec 2026</time></span>
        </div>
      </th>
      <td class="lb-score"><b>10.00%</b><span>26 / 260 pts</span></td>
      <td class="lb-time"><b class="lb-time-none">–</b><span>No completed episodes</span></td>
      <td class="lb-s"><span class="lb-rate lv-zero">0%<span class="lb-sr"> success rate</span></span></td>
      <td class="lb-s ge"><span class="lb-rate lv-low">25%<span class="lb-sr"> success rate</span></span></td>
    </tr>
  </tbody>
</table>
</body></html>
"""


def _make_snap(updated_date: str, entries: list[tuple[int, str, str, str]]) -> dict:
    return {
        "snapshot_id": updated_date,
        "updated_date": updated_date,
        "updated_display": updated_date,
        "captured_at": f"{updated_date}T12:00:00+08:00",
        "source": "test",
        "source_url": "https://nrp.gov.sg/SGEAIchallenge/leaderboard/",
        "subtask_headers": [
            {"number": 1, "label": "Subtask 1", "name": "Open chamber lid", "points_label": "2 points", "alt_tint": False}
        ],
        "teams": [
            {
                "rank": rank,
                "team_id": tid,
                "team_name": None,
                "is_top_tier": rank <= 10,
                "submission_datetime": sub_dt,
                "submission_display": sub_dt,
                "score_pct": float(score.rstrip("%")),
                "score_display": score,
                "points": 260,
                "max_points": 260,
                "completion_time_s": 100.0,
                "completion_time_display": "100.0 s",
                "completed_episodes_display": "20 of 20 episodes",
                "subtasks": [
                    {
                        "number": 1,
                        "name": "Open chamber lid",
                        "points_label": "2 points",
                        "alt_tint": False,
                        "rate_pct": 100,
                        "rate_display": "100%",
                        "level": "lv-full",
                        "milestones": [],
                    }
                ],
            }
            for rank, tid, sub_dt, score in entries
        ],
    }


class TestTracker(unittest.TestCase):
    def test_parse_leaderboard_html(self) -> None:
        snap = parse_leaderboard_html(SAMPLE_HTML)
        self.assertEqual(snap["updated_date"], "2026-12-25")
        self.assertEqual(snap["updated_display"], "25 December 2026")
        self.assertEqual(len(snap["teams"]), 2)

        t1 = snap["teams"][0]
        self.assertEqual(t1["rank"], 1)
        self.assertEqual(t1["team_id"], "ECM-152")
        self.assertEqual(t1["team_name"], "manexus")
        self.assertEqual(t1["submission_datetime"], "2026-12-24T09:15+08:00")
        self.assertEqual(t1["score_display"], "100.00%")
        self.assertEqual(t1["points"], 260)
        self.assertEqual(t1["completion_time_s"], 70.2)
        self.assertEqual(len(t1["subtasks"]), 2)
        self.assertEqual(len(t1["subtasks"][0]["milestones"]), 2)
        self.assertEqual(t1["subtasks"][0]["milestones"][1]["rate_pct"], 95)

        t2 = snap["teams"][1]
        self.assertEqual(t2["rank"], 11)
        self.assertEqual(t2["team_id"], "ECM-999")
        self.assertIsNone(t2["team_name"])
        self.assertIsNone(t2["completion_time_s"])
        self.assertFalse(t2["is_top_tier"])

    def test_rank_delta_directions(self) -> None:
        self.assertEqual(compute_rank_delta(1, 6, True)["direction"], "up")
        self.assertEqual(compute_rank_delta(1, 6, True)["delta"], 5)
        self.assertEqual(compute_rank_delta(4, 2, True)["direction"], "down")
        self.assertEqual(compute_rank_delta(4, 2, True)["delta"], -2)
        self.assertEqual(compute_rank_delta(3, 3, True)["direction"], "same")
        # Unranked -> Ranked is green up arrow (NEW)
        new_d = compute_rank_delta(5, None, True)
        self.assertEqual(new_d["direction"], "up")
        self.assertEqual(new_d["status"], "new")
        # Ranked -> Unranked is red down arrow (OUT)
        out_d = compute_rank_delta(None, 5, True)
        self.assertEqual(out_d["direction"], "down")
        self.assertEqual(out_d["status"], "dropped_out")
        # No previous snapshot -> none
        self.assertEqual(compute_rank_delta(1, None, False)["direction"], "none")

    def test_five_history_slots_unranked_and_arrows_in_history(self) -> None:
        # 7 snapshots so we verify:
        # - strictly 5 history slots rendered
        # - arrows appear inside rank history slots (including slot 5 vs snapshot 6!)
        # - unranked teams are marked Unranked with UP/NEW arrows when entering
        snaps = [
            _make_snap("2026-12-01", [(1, "ECM-A", "2026-12-01", "80.00%"), (2, "ECM-DROP", "2026-12-01", "50.00%")]),
            _make_snap("2026-12-05", [(1, "ECM-A", "2026-12-01", "80.00%"), (2, "ECM-B", "2026-12-04", "75.00%")]),
            _make_snap("2026-12-10", [(1, "ECM-B", "2026-12-09", "90.00%"), (2, "ECM-A", "2026-12-01", "80.00%")]),
            _make_snap("2026-12-15", [(1, "ECM-B", "2026-12-09", "90.00%"), (2, "ECM-A", "2026-12-01", "80.00%")]),
            _make_snap("2026-12-20", [(1, "ECM-A", "2026-12-19", "95.00%"), (2, "ECM-B", "2026-12-09", "90.00%")]),
            _make_snap("2026-12-22", [(1, "ECM-A", "2026-12-19", "95.00%"), (2, "ECM-B", "2026-12-09", "90.00%"), (3, "ECM-NEW", "2026-12-21", "70.00%")]),
            _make_snap("2026-12-24", [(1, "ECM-B", "2026-12-23", "100.00%"), (2, "ECM-A", "2026-12-19", "95.00%"), (3, "ECM-NEW", "2026-12-21", "70.00%")]),
        ]

        _, vm = build_tracker_data(snaps)
        self.assertEqual(len(vm["history_columns"]), MAX_HISTORY_SLOTS)
        # Order matches latest snapshot: ECM-B (#1), ECM-A (#2), ECM-NEW (#3)
        self.assertEqual([t["team_id"] for t in vm["teams"]], ["ECM-B", "ECM-A", "ECM-NEW"])
        # ECM-DROP is preserved in dropped_teams
        self.assertEqual([t["team_id"] for t in vm["dropped_teams"]], ["ECM-DROP"])

        ecm_b = vm["teams"][0]
        self.assertEqual(len(ecm_b["history_slots"]), 5)
        # Current (2026-12-24): #1 vs prev distinct state #2 (2026-12-20) => green up 1
        self.assertEqual(ecm_b["delta"]["direction"], "up")
        self.assertEqual(ecm_b["delta"]["delta"], 1)
        # Slot 1 (2026-12-20, collapsed with unchanged 2026-12-22): #2 vs #1 => red down 1
        self.assertEqual(ecm_b["history_slots"][0]["updated_date"], "2026-12-20")
        self.assertEqual(ecm_b["history_slots"][0]["delta"]["direction"], "down")
        self.assertEqual(ecm_b["history_slots"][0]["delta"]["delta"], -1)
        # Slot 2 (2026-12-10, collapsed with unchanged 2026-12-15): #1 vs #2 => green up 1
        self.assertEqual(ecm_b["history_slots"][1]["updated_date"], "2026-12-10")
        self.assertEqual(ecm_b["history_slots"][1]["delta"]["direction"], "up")
        # Slot 3 (2026-12-05): Unranked (2026-12-01) -> #2 => green New!
        self.assertEqual(ecm_b["history_slots"][2]["updated_date"], "2026-12-05")
        self.assertEqual(ecm_b["history_slots"][2]["delta"]["direction"], "up")
        self.assertEqual(ecm_b["history_slots"][2]["delta"]["status"], "new")
        # Slot 4 (2026-12-01): Unranked initial state
        self.assertEqual(ecm_b["history_slots"][3]["status"], "unranked")
        # Slot 5: empty placeholder
        self.assertEqual(ecm_b["history_slots"][4]["status"], "placeholder")

        ecm_new = vm["teams"][2]
        # ECM-NEW entered on 2026-12-22 at #3 and stayed #3 on 2026-12-24;
        # its prior state is Unranked (most recent unranked date 2026-12-20)
        self.assertEqual(ecm_new["history_slots"][0]["status"], "unranked")
        self.assertEqual(ecm_new["history_slots"][0]["updated_date"], "2026-12-20")
        self.assertEqual(ecm_new["delta"]["direction"], "up")
        self.assertEqual(ecm_new["delta"]["status"], "new")

        # Verify rendered HTML and README formatting requirements
        html_out = render_html(vm)
        self.assertIn("rk-up", html_out)
        self.assertIn("rk-down", html_out)
        self.assertIn("Unranked", html_out)
        self.assertIn("Rank History 5", html_out)
        self.assertIn("Submitted on:", html_out)
        self.assertIn("Updated on:", html_out)
        self.assertNotIn("(Placeholder)", html_out)

        md_out = render_readme(vm)
        self.assertIn("assets/arrow-up.svg", md_out)
        self.assertIn("assets/arrow-down.svg", md_out)
        self.assertIn("&nbsp;(![", md_out)
        self.assertIn("`Unranked`", md_out)
        self.assertIn("| Latest Rank | Team | Rank History 1 | Rank History 2 | Rank History 3 | Rank History 4 | Rank History 5 |", md_out)
        self.assertIn("<sub>Submitted on:", md_out)
        self.assertNotIn("(Placeholder)", md_out)
        self.assertNotIn("Quick Setup", md_out)
        self.assertNotIn("Interactive Web Table", md_out)

    def test_snapshot_deduplication_and_intraday_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            snap1 = _make_snap("2026-12-24", [(1, "ECM-A", "2026-12-24", "90.00%")])
            changed1, p1, all1 = save_snapshot_if_changed(sdir, snap1)
            self.assertTrue(changed1)
            self.assertEqual(p1.name, "2026-12-24.json")
            self.assertEqual(len(all1), 1)

            # Identical content => no new snapshot
            changed2, p2, all2 = save_snapshot_if_changed(sdir, snap1)
            self.assertFalse(changed2)
            self.assertIsNone(p2)
            self.assertEqual(len(all2), 1)

            # Same date, updated standings => 2026-12-24_2.json
            snap2 = _make_snap("2026-12-24", [(1, "ECM-A", "2026-12-24", "100.00%")])
            changed3, p3, all3 = save_snapshot_if_changed(sdir, snap2)
            self.assertTrue(changed3)
            self.assertEqual(p3.name, "2026-12-24_2.json")
            self.assertEqual(len(all3), 2)


if __name__ == "__main__":
    unittest.main()
