#!/usr/bin/env python3
"""Fetch the NRP SGEAI Challenge leaderboard, update rank history, and render outputs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.history import build_tracker_data, load_snapshots, save_snapshot_if_changed
from scripts.render import render_html, render_readme
from scripts.scraper import LEADERBOARD_URL, fetch_html, parse_leaderboard_html


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update the SGEAI Challenge leaderboard tracker.")
    parser.add_argument(
        "--url",
        default=LEADERBOARD_URL,
        help="Leaderboard URL to fetch (default: official NRP leaderboard).",
    )
    parser.add_argument(
        "--html-file",
        type=Path,
        default=None,
        help="Parse a local HTML file instead of fetching over HTTP.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Skip fetching; only rebuild history, HTML, and README from existing snapshots.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT_DIR,
        help="Repository root directory (default: repo root).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.root.resolve()
    data_dir = root / "data"
    snapshots_dir = data_dir / "snapshots"
    docs_dir = root / "docs"
    docs_data_dir = docs_dir / "data"

    changed = False
    saved_path: Path | None = None

    if not args.offline:
        if args.html_file is not None:
            raw_html = args.html_file.read_text(encoding="utf-8")
        else:
            raw_html = fetch_html(args.url)
        snapshot = parse_leaderboard_html(raw_html, source_url=args.url)
        changed, saved_path, snapshots = save_snapshot_if_changed(snapshots_dir, snapshot)
        if changed:
            print(f"[updated] Saved new snapshot: {saved_path} ({len(snapshot['teams'])} teams)")
        else:
            print(
                f"[unchanged] Live leaderboard matches latest snapshot "
                f"({snapshots[-1]['snapshot_id']}, {len(snapshots[-1]['teams'])} teams)"
            )
    else:
        snapshots = load_snapshots(snapshots_dir)
        print(f"[offline] Loaded {len(snapshots)} existing snapshots.")

    if not snapshots:
        print("Error: no snapshots available to render.", file=sys.stderr)
        return 1

    history_index, latest_vm = build_tracker_data(snapshots)

    data_dir.mkdir(parents=True, exist_ok=True)
    docs_data_dir.mkdir(parents=True, exist_ok=True)

    (data_dir / "history.json").write_text(
        json.dumps(history_index, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    latest_json_text = json.dumps(latest_vm, indent=2, ensure_ascii=False) + "\n"
    (data_dir / "latest.json").write_text(latest_json_text, encoding="utf-8")
    (docs_data_dir / "latest.json").write_text(latest_json_text, encoding="utf-8")

    html_output = render_html(latest_vm)
    (docs_dir / "index.html").write_text(html_output, encoding="utf-8")

    readme_output = render_readme(latest_vm)
    (root / "README.md").write_text(readme_output, encoding="utf-8")

    print(
        f"[rendered] Updated docs/index.html, docs/data/latest.json, data/history.json, "
        f"data/latest.json, and README.md ({latest_vm['ranked_team_count']} ranked teams)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
