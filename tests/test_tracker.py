"""Unit tests for the SGEAI Challenge live leaderboard tracker and bump chart."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.chart import render_bump_chart_svg
from scripts.history import (
    MAX_SUBMISSION_SLOTS,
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
        new_d = compute_rank_delta(5, None, True)
        self.assertEqual(new_d["direction"], "up")
        self.assertEqual(new_d["status"], "new")
        out_d = compute_rank_delta(None, 5, True)
        self.assertEqual(out_d["direction"], "down")
        self.assertEqual(out_d["status"], "dropped_out")
        self.assertEqual(compute_rank_delta(1, None, False)["direction"], "none")

    def test_submission_slots_and_bump_chart_nodes(self) -> None:
        snaps = [
            _make_snap("2026-12-14", [(1, "ECM-A", "6 Dec 2026", "100.00%"), (2, "ECM-B", "7 Dec 2026", "90.00%")]),
            _make_snap("2026-12-24", [(1, "ECM-B", "15 Dec 2026", "100.00%"), (2, "ECM-A", "6 Dec 2026", "100.00%")]),
            _make_snap(
                "2026-12-25",
                [
                    (1, "ECM-B", "15 Dec 2026", "100.00%"),
                    (2, "ECM-NEW", "20 Dec 2026", "100.00%"),
                    (3, "ECM-A", "6 Dec 2026", "100.00%"),
                ],
            ),
        ]

        _, vm = build_tracker_data(snaps)
        self.assertEqual(len(vm["submission_columns"]), MAX_SUBMISSION_SLOTS)
        self.assertEqual([t["team_id"] for t in vm["teams"]], ["ECM-B", "ECM-NEW", "ECM-A"])

        # Deltas compare strictly against the last leaderboard update (2026-12-24 -> 2026-12-25)
        ecm_b, ecm_new, ecm_a = vm["teams"]
        self.assertEqual(ecm_b["delta"]["direction"], "same")
        self.assertEqual(ecm_new["delta"]["direction"], "up")
        self.assertEqual(ecm_new["delta"]["status"], "new")
        self.assertEqual(ecm_a["delta"]["direction"], "down")
        self.assertEqual(ecm_a["delta"]["delta"], -1)

        # 5 Submission columns contain chronological submission dates only
        self.assertEqual(len(ecm_b["submission_slots"]), 5)
        self.assertEqual(ecm_b["submission_slots"][0]["submission_display"], "7 Dec 2026")
        self.assertEqual(ecm_b["submission_slots"][1]["submission_display"], "15 Dec 2026")
        self.assertTrue(ecm_b["submission_slots"][1]["is_latest"])
        self.assertEqual(ecm_b["submission_slots"][2]["status"], "empty")

        # Bump chart series flags is_new_submission=True ONLY on entry or new submission
        bc_map = {t["team_id"]: t for t in vm["bump_chart"]["teams"]}
        # ECM-B: new on Dec 14, new on Dec 24, NOT new on Dec 25
        self.assertEqual([p["is_new_submission"] for p in bc_map["ECM-B"]["points"]], [True, True, False])
        # ECM-A: new on Dec 14, NOT new on Dec 24, NOT new on Dec 25
        self.assertEqual([p["is_new_submission"] for p in bc_map["ECM-A"]["points"]], [True, False, False])
        # ECM-NEW: entered on Dec 25 => 1 point with is_new_submission=True
        self.assertEqual([p["is_new_submission"] for p in bc_map["ECM-NEW"]["points"]], [True])

        # SVG bump chart renders continuous curves and submission nodes
        svg = render_bump_chart_svg(vm["bump_chart"], max_rows=20, title="Rank Progression (Top 20)")
        self.assertIn("<svg", svg)
        self.assertIn("Rank Progression (Top 20)", svg)
        self.assertIn("14 Dec", svg)
        self.assertIn("25 Dec", svg)
        self.assertIn("ECM-B", svg)
        self.assertIn("ECM-NEW", svg)
        # 4 total new submissions across the 3 teams -> 4 white-stroked data nodes (+ 1 in legend = 5)
        self.assertEqual(svg.count('stroke="#ffffff" stroke-width="2"'), 5)

        # HTML and README match new 5-submission-date table + bump chart layout
        html_out = render_html(vm)
        self.assertIn("Submission 1", html_out)
        self.assertIn("Submission 5", html_out)
        self.assertIn("rank-progression-top20.svg", html_out)
        self.assertNotIn("Rank History 1", html_out)

        md_out = render_readme(vm)
        self.assertIn("![Rank Progression (Top 20)](assets/rank-progression-top20.svg)", md_out)
        self.assertIn("![Rank Progression (All Teams)](assets/rank-progression-all.svg)", md_out)
        self.assertIn("| Latest Rank | Team | Submission 1 | Submission 2 | Submission 3 | Submission 4 | Submission 5 |", md_out)
        self.assertNotIn("Rank History 1", md_out)
        self.assertNotIn("Updated on:", md_out)
        self.assertNotIn("Quick Setup", md_out)

    def test_snapshot_deduplication_and_intraday_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            snap1 = _make_snap("2026-12-24", [(1, "ECM-A", "2026-12-24", "90.00%")])
            changed1, p1, all1 = save_snapshot_if_changed(sdir, snap1)
            self.assertTrue(changed1)
            self.assertEqual(p1.name, "2026-12-24.json")
            self.assertEqual(len(all1), 1)

            changed2, p2, all2 = save_snapshot_if_changed(sdir, snap1)
            self.assertFalse(changed2)
            self.assertIsNone(p2)
            self.assertEqual(len(all2), 1)

            snap2 = _make_snap("2026-12-24", [(1, "ECM-A", "2026-12-24", "100.00%")])
            changed3, p3, all3 = save_snapshot_if_changed(sdir, snap2)
            self.assertTrue(changed3)
            self.assertEqual(p3.name, "2026-12-24_2.json")
            self.assertEqual(len(all3), 2)


if __name__ == "__main__":
    unittest.main()
