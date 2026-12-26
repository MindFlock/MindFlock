#!/usr/bin/env python3
"""Turn perf.py results into the tables of docs/qa/1.0-performance.md.

    python scripts/qa/perf_report.py OLD/results.json NEW/results.json [MORE/results.json …]

The first file is the reference (0.24); every other column is compared with
it. Each cell is "middle (worst)" over the runs, with the 1-minute load the
runs started at. Prints Markdown to stdout.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional


def cell(s: Optional[Dict[str, Any]], unit: str = "", digits: int = 0) -> str:
    if not s or not s.get("n"):
        return "–"
    f = "%." + str(digits) + "f"
    return (f % s["median"]) + unit + " (" + (f % s["worst"]) + ")"


def mid(s: Optional[Dict[str, Any]]) -> Optional[float]:
    return s.get("median") if s and s.get("n") else None


def ratio(a: Optional[float], b: Optional[float]) -> str:
    if a in (None, 0) or b is None:
        return ""
    return "%+.0f %%" % (100.0 * (b - a) / a)


def get(d: Dict[str, Any], *path: str) -> Any:
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def loads(d: Dict[str, Any], *path: str) -> str:
    x = get(d, *path)
    if isinstance(x, list) and x:
        return "%.1f–%.1f" % (min(x), max(x))
    return ""


def table(head: List[str], rows: List[List[str]]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def kb(n: Optional[float]) -> str:
    return "–" if n is None else "{:,.0f} KB".format(n / 1024)


def bytes_rows(res: List[Dict[str, Any]]) -> str:
    rows = []
    for key, label in (
        ("app.js", "app.js on disk"),
        ("chunks_total", "lazy chunks on disk (all)"),
        ("style.css", "style.css on disk"),
        ("fonts_woff2", "fonts (woff2) on disk"),
        ("phone_total", "phone page files on disk"),
    ):
        vals = [get(r, "bytes", "disk", key) for r in res]
        rows.append(
            [label] + [kb(v) for v in vals] + [ratio(vals[0], v) for v in vals[1:]]
        )
    for which in ("desktop", "phone"):
        kinds = sorted(
            {
                k
                for r in res
                for run in (get(r, "bytes", which) or [])
                for k in run["by_kind"]
            }
        )
        for k in kinds:
            vals = []
            for r in res:
                runs = get(r, "bytes", which) or []
                vals.append(runs[0]["by_kind"].get(k, {}).get("body") if runs else None)
            rows.append(
                ["first screen %s: %s" % ("(/m)" if which == "phone" else "(/)", k)]
                + [kb(v) for v in vals]
                + [ratio(vals[0], v) for v in vals[1:]]
            )
        tot = []
        for r in res:
            runs = get(r, "bytes", which) or []
            tot.append(
                sum(v.get("body", 0) for v in runs[0]["by_kind"].values())
                if runs
                else None
            )
        rows.append(
            ["first screen %s: everything" % ("(/m)" if which == "phone" else "(/)")]
            + [kb(v) for v in tot]
            + [ratio(tot[0], v) for v in tot[1:]]
        )
    return table(
        [
            "What",
            *[r["label"] for r in res],
            *["vs " + res[0]["label"]] * (len(res) - 1),
        ],
        rows,
    )


def browser_rows(res: List[Dict[str, Any]]) -> str:
    rows = []
    for key, label, unit, dg in (
        ("heap_after_load_mb", "JS heap after load", " MB", 1),
        ("heap_after_use_mb", "JS heap after 10 min of use", " MB", 1),
        ("long_tasks_load", "long tasks (> 50 ms) during load", "", 0),
        ("long_tasks_use_per_min", "long tasks per minute of use", "", 1),
        ("longest_task_ms", "longest task", " ms", 0),
    ):
        vals = [get(r, "browser", key) for r in res]
        rows.append(
            [label]
            + [cell(v, unit, dg) for v in vals]
            + [ratio(mid(vals[0]), mid(v)) for v in vals[1:]]
        )
    rows.append(
        ["load at start (1 min)"]
        + [
            ", ".join("%.1f" % x["load"] for x in (get(r, "browser", "runs") or []))
            for r in res
        ]
        + [""] * (len(res) - 1)
    )
    return table(
        [
            "Browser, 14 sessions",
            *[r["label"] for r in res],
            *["vs " + res[0]["label"]] * (len(res) - 1),
        ],
        rows,
    )


def click_rows(res: List[Dict[str, Any]]) -> str:
    acts = list((get(res[-1], "browser", "clicks_ms") or {}).keys())
    rows = []
    for a in acts:
        vals = [get(r, "browser", "clicks_ms", a) for r in res]
        rows.append(
            [a]
            + [cell(v, " ms") for v in vals]
            + [ratio(mid(vals[0]), mid(v)) for v in vals[1:]]
        )
    for k in get(res[-1], "browser", "extra") or {}:
        vals = [get(r, "browser", "extra", k) for r in res]
        rows.append(
            [k]
            + [cell(v, " s", 2) for v in vals]
            + [ratio(mid(vals[0]), mid(v)) for v in vals[1:]]
        )
    return table(
        [
            "Click → visible change",
            *[r["label"] for r in res],
            *["vs " + res[0]["label"]] * (len(res) - 1),
        ],
        rows,
    )


def server_rows(res: List[Dict[str, Any]]) -> str:
    rows = []
    many = res[-1].get("many", 40)
    n = res[-1].get("sessions", 14)
    for st in ("rest_0", "rest_%d" % n, "rest_%d" % many):
        label = st.replace("rest_", "") + " sessions"
        for key, what, unit, dg in (
            ("server_footprint_mb", "server memory (footprint)", " MB", 0),
            ("server_rss_mb", "server resident (RSS)", " MB", 0),
            ("server_cpu_pct", "server CPU", " %", 1),
            ("opens_per_min", "files opened per minute", "", 0),
            ("spawns_per_min", "programs started per minute", "", 0),
            ("worst_stall_ms", "worst event-loop stall", " ms", 0),
        ):
            vals = [get(r, "server", st, key) for r in res]
            rows.append(
                ["%s, %s" % (what, label)]
                + [cell(v, unit, dg) for v in vals]
                + [ratio(mid(vals[0]), mid(v)) for v in vals[1:]]
            )
        rows.append(
            ["load at start, %s" % label]
            + [loads(r, "server", st, "loads") for r in res]
            + [""] * (len(res) - 1)
        )
    for key, what in (
        ("footprint_mb_per_session", "MindFlock memory per session (footprint)"),
        (
            "mindflock_mb_per_session",
            "MindFlock memory per session (RSS, server + tmux)",
        ),
    ):
        vals = [get(r, "server", "per_session", key) for r in res]
        rows.append(
            [what]
            + [cell(v, " MB", 1) for v in vals]
            + [ratio(mid(vals[0]), mid(v)) for v in vals[1:]]
        )
    return table(
        [
            "Server",
            *[r["label"] for r in res],
            *["vs " + res[0]["label"]] * (len(res) - 1),
        ],
        rows,
    )


def poll_rows(res: List[Dict[str, Any]]) -> str:
    rows = []
    for mode, what in (
        ("visible", "one idle window"),
        ("hidden", "one hidden window"),
        ("phone", "the phone page"),
    ):
        vals = [get(r, "polls", mode, "per_min") for r in res]
        rows.append(
            ["requests per minute, %s" % what]
            + [cell(v, "", 1) for v in vals]
            + [ratio(mid(vals[0]), mid(v)) for v in vals[1:]]
        )
        vals = [get(r, "polls", mode, "ws_recv_per_min") for r in res]
        rows.append(
            ["socket messages in per minute, %s" % what]
            + [cell(v, "", 0) for v in vals]
            + [ratio(mid(vals[0]), mid(v)) for v in vals[1:]]
        )
    return table(
        [
            "Polling",
            *[r["label"] for r in res],
            *["vs " + res[0]["label"]] * (len(res) - 1),
        ],
        rows,
    )


def poll_urls(res: List[Dict[str, Any]]) -> str:
    out = []
    for r in res:
        for mode in ("visible", "hidden", "phone"):
            samples = get(r, "polls", mode, "samples") or []
            urls: Dict[str, int] = {}
            for s in samples:
                for u, c in s["urls"].items():
                    urls[u] = urls.get(u, 0) + c
            minutes = max(len(samples), 1)
            top = ", ".join(
                "%s %.1f" % (u, c / minutes)
                for u, c in sorted(urls.items(), key=lambda kv: -kv[1])[:10]
            )
            out.append("- %s, %s: %s" % (r["label"], mode, top or "none"))
    return "\n".join(out)


def main(argv: List[str]) -> int:
    res = [json.load(open(p)) for p in argv]
    print("### Bytes\n\n" + bytes_rows(res) + "\n")
    print("### Browser\n\n" + browser_rows(res) + "\n")
    print("### Clicks\n\n" + click_rows(res) + "\n")
    print("### Server\n\n" + server_rows(res) + "\n")
    print("### Polling\n\n" + poll_rows(res) + "\n")
    print("Requests per minute by path (middle run):\n\n" + poll_urls(res) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
