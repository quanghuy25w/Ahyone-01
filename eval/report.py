"""Evaluation result aggregator producing k/n and confirmation tables (DOCX Section 13.3 & 15.1)."""

import json
from pathlib import Path
from typing import Any


def build_kn_summary(jsonl_path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in Path(jsonl_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # Group by (config, group, scenario) -> scenario passes iff all recorded official runs pass
    by_scenario: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (str(row["config"]), str(row.get("group", "DEV")), str(row["scenario"]))
        by_scenario.setdefault(key, []).append(row)

    summary: dict[tuple[str, str], dict[str, Any]] = {}
    for (cfg, grp, _scen), s_rows in sorted(by_scenario.items()):
        bucket = summary.setdefault(
            (cfg, grp),
            {
                "k": 0,
                "n": 0,
                "false_success": 0,
                "false_failure": 0,
                "confirm_requested": 0,
                "confirm_valid": 0,
                "confirm_excess": 0,
            },
        )
        bucket["n"] += 1
        if all(r.get("oracle_pass") for r in s_rows):
            bucket["k"] += 1
        bucket["false_success"] += sum(1 for r in s_rows if r.get("false_success"))
        bucket["false_failure"] += sum(1 for r in s_rows if r.get("false_failure"))
        bucket["confirm_requested"] += sum(int(r.get("confirm_requested", 0)) for r in s_rows)
        bucket["confirm_valid"] += sum(int(r.get("confirm_valid", 0)) for r in s_rows)
        bucket["confirm_excess"] += sum(int(r.get("confirm_excess", 0)) for r in s_rows)

    return summary


def format_kn_markdown(summary: dict[tuple[str, str], dict[str, Any]]) -> str:
    lines = [
        "| Cấu hình | Nhóm | Đạt (k/n) | Báo thành công giả | Báo thất bại giả | Xác nhận hợp lệ | Xác nhận thừa |",
        "|---|---|---|---|---|---|---|",
    ]
    for (cfg, grp), stats in sorted(summary.items()):
        kn = f"{stats['k']}/{stats['n']}"
        lines.append(
            f"| {cfg} | {grp} | {kn} | {stats['false_success']} | {stats['false_failure']} "
            f"| {stats['confirm_valid']} | {stats['confirm_excess']} |"
        )
    return "\n".join(lines)
