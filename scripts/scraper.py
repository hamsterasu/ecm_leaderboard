"""Zero-dependency HTML scraper for the NRP SGEAI Challenge Simulation Leaderboard."""

from __future__ import annotations

import datetime as dt
import re
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

LEADERBOARD_URL = "https://nrp.gov.sg/SGEAIchallenge/leaderboard/"
SGT = dt.timezone(dt.timedelta(hours=8))
USER_AGENT = "ECM-Leaderboard-Tracker/1.0 (+https://github.com/ecm-leaderboard-tracker)"

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def has_class(self, cls: str) -> bool:
        return cls in self.classes

    def text(self, exclude_classes: set[str] | None = None) -> str:
        parts: list[str] = []
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                if exclude_classes and (child.classes & exclude_classes):
                    continue
                parts.append(child.text(exclude_classes=exclude_classes))
        return re.sub(r"\s+", " ", "".join(parts)).strip()

    def find_all(self, tag: str | None = None, cls: str | None = None) -> list[Node]:
        results: list[Node] = []
        for child in self.children:
            if isinstance(child, Node):
                tag_ok = tag is None or child.tag == tag
                cls_ok = cls is None or child.has_class(cls)
                if tag_ok and cls_ok:
                    results.append(child)
                results.extend(child.find_all(tag=tag, cls=cls))
        return results

    def find_first(self, tag: str | None = None, cls: str | None = None) -> Node | None:
        matches = self.find_all(tag=tag, cls=cls)
        return matches[0] if matches else None

    def direct_children(self, tag: str | None = None, cls: str | None = None) -> list[Node]:
        results: list[Node] = []
        for child in self.children:
            if isinstance(child, Node):
                if (tag is None or child.tag == tag) and (cls is None or child.has_class(cls)):
                    results.append(child)
        return results


class MiniDOMParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("document")
        self._stack: list[Node] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v if v is not None else "") for k, v in attrs}
        node = Node(tag=tag.lower(), attrs=attr_map)
        self._stack[-1].children.append(node)
        if node.tag not in VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v if v is not None else "") for k, v in attrs}
        node = Node(tag=tag.lower(), attrs=attr_map)
        self._stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == tag:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if data:
            self._stack[-1].children.append(data)


def fetch_html(url: str = LEADERBOARD_URL, timeout: int = 30) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def _rate_level_from_classes(classes: set[str], pct: int | None = None) -> str:
    for lv in ("lv-full", "lv-part", "lv-low", "lv-zero"):
        if lv in classes:
            return lv
    if pct is None or pct <= 0:
        return "lv-zero"
    if pct >= 100:
        return "lv-full"
    if pct >= 50:
        return "lv-part"
    return "lv-low"


def _parse_int(text: str) -> int | None:
    m = re.search(r"-?\d+", text)
    return int(m.group(0)) if m else None


def _parse_float(text: str) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", text)
    return float(m.group(0)) if m else None


def parse_leaderboard_html(
    html: str,
    source_url: str = LEADERBOARD_URL,
    captured_at: str | None = None,
) -> dict[str, Any]:
    """Parse the NRP SGEAI Challenge leaderboard HTML into a structured snapshot dict."""
    parser = MiniDOMParser()
    parser.feed(html)
    parser.close()
    doc = parser.root

    # 1. Updated date
    updated_p = doc.find_first("p", "lb-updated")
    updated_time = updated_p.find_first("time") if updated_p else None
    updated_date = updated_time.attrs.get("datetime", "").strip() if updated_time else ""
    updated_display = updated_time.text() if updated_time else ""
    if not updated_date:
        now_sgt = dt.datetime.now(SGT)
        updated_date = now_sgt.strftime("%Y-%m-%d")
        updated_display = now_sgt.strftime("%-d %B %Y")

    # 2. Main desktop table (<table class="lb-matrix">)
    table = doc.find_first("table", "lb-matrix")
    if table is None:
        raise ValueError("Could not find <table class='lb-matrix'> in leaderboard HTML.")

    # Parse subtask column metadata from <thead>
    thead = table.find_first("thead")
    subtask_headers: list[dict[str, Any]] = []
    if thead:
        for idx, th in enumerate(thead.find_all("th", "lb-grp"), start=1):
            no_el = th.find_first("span", "lb-grp-no")
            name_el = th.find_first("span", "lb-grp-name")
            pts_el = th.find_first("span", "lb-grp-pts")
            subtask_headers.append(
                {
                    "number": idx,
                    "label": no_el.text() if no_el else f"Subtask {idx}",
                    "name": name_el.text() if name_el else f"Subtask {idx}",
                    "points_label": pts_el.text() if pts_el else "",
                    "points": _parse_int(pts_el.text()) if pts_el else None,
                    "alt_tint": th.has_class("ge"),
                }
            )

    tbody = table.find_first("tbody")
    if tbody is None:
        raise ValueError("Could not find <tbody> inside leaderboard table.")

    teams: list[dict[str, Any]] = []
    for tr in tbody.direct_children("tr"):
        if tr.has_class("lb-split-row"):
            continue

        th_team = tr.find_first("th", "lb-team")
        if th_team is None:
            continue

        # Rank
        rank_el = th_team.find_first("span", "lb-rank")
        rank_text = rank_el.text(exclude_classes={"lb-sr"}) if rank_el else ""
        rank = _parse_int(rank_text)
        if rank is None:
            continue

        # Team name, ID, and submission timestamp
        who_el = th_team.find_first("span", "lb-who")
        strong_el = who_el.find_first("strong") if who_el else None
        primary_label = strong_el.text() if strong_el else ""

        secondary_span = None
        if who_el:
            for ch in who_el.direct_children("span"):
                secondary_span = ch
                break

        if secondary_span is not None and secondary_span.text():
            team_name: str | None = primary_label
            team_id = secondary_span.text()
        else:
            team_name = None
            team_id = primary_label

        time_el = who_el.find_first("time") if who_el else None
        sub_dt = time_el.attrs.get("datetime", "").strip() if time_el else ""
        sub_disp = time_el.text() if time_el else ""

        # Final score cell
        score_td = tr.find_first("td", "lb-score")
        score_b = score_td.find_first("b") if score_td else None
        score_span = score_td.find_first("span") if score_td else None
        score_display = score_b.text() if score_b else ""
        score_pct = _parse_float(score_display)
        points_text = score_span.text() if score_span else ""
        pts_match = re.search(r"(\d+)\s*/\s*(\d+)", points_text)
        points = int(pts_match.group(1)) if pts_match else None
        max_points = int(pts_match.group(2)) if pts_match else 260

        # Completion time cell
        time_td = tr.find_first("td", "lb-time")
        time_b = time_td.find_first("b") if time_td else None
        time_span = time_td.find_first("span") if time_td else None
        comp_display = time_b.text() if time_b else "–"
        comp_s = None if (time_b and time_b.has_class("lb-time-none")) else _parse_float(comp_display)
        episodes_display = time_span.text() if time_span else ""

        # Subtask cells
        subtasks: list[dict[str, Any]] = []
        sub_tds = tr.direct_children("td", "lb-s")
        for idx, td in enumerate(sub_tds):
            header = (
                subtask_headers[idx]
                if idx < len(subtask_headers)
                else {"number": idx + 1, "name": f"Subtask {idx + 1}", "points_label": "", "alt_tint": False}
            )
            rate_el = td.find_first("span", "lb-rate")
            rate_display = rate_el.text(exclude_classes={"lb-sr"}) if rate_el else "0%"
            rate_pct = _parse_int(rate_display)
            rate_level = _rate_level_from_classes(rate_el.classes if rate_el else set(), rate_pct)

            milestones: list[dict[str, Any]] = []
            ms_list = td.find_first("ul", "lb-ms-list")
            if ms_list:
                for li in ms_list.direct_children("li"):
                    lbl_el = li.find_first("span", "lb-ms-l")
                    val_el = li.find_first("b")
                    val_disp = val_el.text() if val_el else "0%"
                    val_pct = _parse_int(val_disp)
                    milestones.append(
                        {
                            "label": lbl_el.text() if lbl_el else "",
                            "rate_pct": val_pct if val_pct is not None else 0,
                            "rate_display": val_disp,
                            "level": _rate_level_from_classes(val_el.classes if val_el else set(), val_pct),
                        }
                    )

            subtasks.append(
                {
                    "number": header["number"],
                    "name": header["name"],
                    "points_label": header.get("points_label", ""),
                    "alt_tint": td.has_class("ge"),
                    "rate_pct": rate_pct if rate_pct is not None else 0,
                    "rate_display": rate_display,
                    "level": rate_level,
                    "milestones": milestones,
                }
            )

        teams.append(
            {
                "rank": rank,
                "team_id": team_id,
                "team_name": team_name,
                "is_top_tier": tr.has_class("lb-top"),
                "submission_datetime": sub_dt,
                "submission_display": sub_disp,
                "score_pct": score_pct,
                "score_display": score_display,
                "points": points,
                "max_points": max_points,
                "completion_time_s": comp_s,
                "completion_time_display": comp_display,
                "completed_episodes_display": episodes_display,
                "subtasks": subtasks,
            }
        )

    if not teams:
        raise ValueError("Parsed 0 teams from leaderboard HTML; page format may have changed.")

    now_iso = captured_at or dt.datetime.now(SGT).replace(microsecond=0).isoformat()
    return {
        "snapshot_id": updated_date,
        "updated_date": updated_date,
        "updated_display": updated_display,
        "captured_at": now_iso,
        "source": "live",
        "source_url": source_url,
        "subtask_headers": subtask_headers,
        "teams": teams,
    }
