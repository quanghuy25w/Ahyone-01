"""Evaluation result aggregator producing k/n, paired disagreements, G5 comparison, and B8 reports (DOCX §13.3 & §15.1 B8)."""

import json
from pathlib import Path
import statistics
from typing import Any


def build_kn_summary(jsonl_path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    rows = [
        json.loads(line)
        for line in Path(jsonl_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # Exclude warmup runs when phase field is present
    official_rows = [r for r in rows if str(r.get("phase") or "official") != "warmup"]

    # Group by (config, group, scenario) -> scenario passes iff all recorded official runs pass
    by_scenario: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in official_rows:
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


def _is_timeout_record(rec: dict[str, Any]) -> bool:
    reason = str(rec.get("reason") or "")
    ftype = str(rec.get("failure_type") or "")
    return ftype == "timeout" or reason == "timeout" or reason.startswith("timeout_")


def build_b8_full_report(
    records: list[dict[str, Any]],
    *,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate complete B8 evaluation metrics while excluding warm-up trials from official scores."""
    warmup_records = [r for r in records if str(r.get("phase") or "official") == "warmup"]
    official_records = [r for r in records if str(r.get("phase") or "official") != "warmup"]

    # 1. Group official records into (group, scenario, config, memory_mode) slots
    slots_map: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for rec in official_records:
        key = (
            str(rec.get("group") or "DEV"),
            str(rec.get("scenario") or "unknown"),
            str(rec.get("config") or "A"),
            str(rec.get("memory_mode") or "off"),
        )
        slots_map.setdefault(key, []).append(rec)

    scenario_outcomes: list[dict[str, Any]] = []
    bucket_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    # For paired G1-G4 comparison across configs A, B, C (memory_mode='off')
    g1_g4_matrix: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    # For G5 Memory OFF vs Memory ON comparison on Config C
    g5_matrix: dict[str, dict[str, dict[str, Any]]] = {}

    for (grp, scen, cfg, mem), s_rows in sorted(slots_map.items()):
        s_rows_sorted = sorted(s_rows, key=lambda r: int(r.get("run", 0)))
        runs_recorded = len(s_rows_sorted)
        runs_passed = sum(1 for r in s_rows_sorted if bool(r.get("oracle_pass")))
        # DOCX §13.3: A scenario passes in a configuration/mode iff ALL recorded official runs pass
        slot_pass = (runs_recorded > 0) and (runs_passed == runs_recorded)
        tiebreak_triggered = any(
            str(r.get("phase") or "") == "official_tiebreak" or int(r.get("run", 0)) >= 3
            for r in s_rows_sorted
        )
        outcome_pairs = {
            (bool(r.get("oracle_pass")), str(r.get("agent_status") or "")) for r in s_rows_sorted
        }
        unstable = len(outcome_pairs) > 1 or tiebreak_triggered
        profile_db_ok_all = all(bool(r.get("profile_db_ok", True)) for r in s_rows_sorted)
        ask_total = sum(int(r.get("ask_user_count", 0)) for r in s_rows_sorted)

        slot_summary = {
            "group": grp,
            "scenario": scen,
            "config": cfg,
            "memory_mode": mem,
            "runs_recorded": runs_recorded,
            "runs_passed": runs_passed,
            "slot_pass": slot_pass,
            "statuses": [str(r.get("agent_status") or "") for r in s_rows_sorted],
            "tiebreak_triggered": tiebreak_triggered,
            "unstable": unstable,
            "profile_db_ok": profile_db_ok_all,
            "ask_user_total": ask_total,
        }
        scenario_outcomes.append(slot_summary)

        if grp != "G5" and mem == "off":
            g1_g4_matrix.setdefault((grp, scen), {})[cfg] = slot_summary
        if grp == "G5" and cfg == "C":
            g5_matrix.setdefault(scen, {})[mem] = slot_summary

        b_key = (grp, cfg, mem)
        bucket = bucket_map.setdefault(
            b_key,
            {
                "group": grp,
                "config": cfg,
                "memory_mode": mem,
                "k": 0,
                "n": 0,
                "completion_rate": 0.0,
                "unstable_scenarios": 0,
                "trial_count": 0,
                "trial_pass_count": 0,
                "false_success": 0,
                "false_failure": 0,
                "confirm_requested": 0,
                "confirm_valid": 0,
                "confirm_excess": 0,
                "ask_user_total": 0,
                "timeout_trials": 0,
                "timeout_rate": 0.0,
                "profile_db_failures": 0,
            },
        )
        bucket["n"] += 1
        if slot_pass:
            bucket["k"] += 1
        if unstable:
            bucket["unstable_scenarios"] += 1
        bucket["trial_count"] += runs_recorded
        bucket["trial_pass_count"] += runs_passed
        bucket["false_success"] += sum(1 for r in s_rows_sorted if bool(r.get("false_success")))
        bucket["false_failure"] += sum(1 for r in s_rows_sorted if bool(r.get("false_failure")))
        bucket["confirm_requested"] += sum(int(r.get("confirm_requested", 0)) for r in s_rows_sorted)
        bucket["confirm_valid"] += sum(int(r.get("confirm_valid", 0)) for r in s_rows_sorted)
        bucket["confirm_excess"] += sum(int(r.get("confirm_excess", 0)) for r in s_rows_sorted)
        bucket["ask_user_total"] += ask_total
        bucket["timeout_trials"] += sum(1 for r in s_rows_sorted if _is_timeout_record(r))
        bucket["profile_db_failures"] += sum(
            1 for r in s_rows_sorted if not bool(r.get("profile_db_ok", True))
        )

    group_summaries: list[dict[str, Any]] = []
    for _b_key, bucket in sorted(bucket_map.items()):
        n_val = int(bucket["n"])
        t_val = int(bucket["trial_count"])
        bucket["completion_rate"] = round(bucket["k"] / n_val, 4) if n_val > 0 else 0.0
        bucket["timeout_rate"] = round(bucket["timeout_trials"] / t_val, 4) if t_val > 0 else 0.0
        group_summaries.append(bucket)

    # 2. Scenario-level paired disagreements: A/B, B/C, A/C on non-G5 groups
    paired_disagreements: dict[str, dict[str, Any]] = {}
    for left_cfg, right_cfg in (("A", "B"), ("B", "C"), ("A", "C")):
        pair_key = f"{left_cfg}_vs_{right_cfg}"
        both_pass = 0
        left_only_pass = 0
        right_only_pass = 0
        both_fail = 0
        disagreements: list[dict[str, Any]] = []
        compared_count = 0

        for (grp, scen), cfg_dict in sorted(g1_g4_matrix.items()):
            if left_cfg not in cfg_dict or right_cfg not in cfg_dict:
                continue
            compared_count += 1
            l_slot = cfg_dict[left_cfg]
            r_slot = cfg_dict[right_cfg]
            lp = bool(l_slot["slot_pass"])
            rp = bool(r_slot["slot_pass"])
            if lp and rp:
                both_pass += 1
            elif lp and not rp:
                left_only_pass += 1
                disagreements.append(
                    {
                        "group": grp,
                        "scenario": scen,
                        f"{left_cfg}_pass": True,
                        f"{right_cfg}_pass": False,
                        f"{left_cfg}_statuses": l_slot["statuses"],
                        f"{right_cfg}_statuses": r_slot["statuses"],
                    }
                )
            elif not lp and rp:
                right_only_pass += 1
                disagreements.append(
                    {
                        "group": grp,
                        "scenario": scen,
                        f"{left_cfg}_pass": False,
                        f"{right_cfg}_pass": True,
                        f"{left_cfg}_statuses": l_slot["statuses"],
                        f"{right_cfg}_statuses": r_slot["statuses"],
                    }
                )
            else:
                both_fail += 1

        paired_disagreements[pair_key] = {
            "compared_scenarios": compared_count,
            "both_pass": both_pass,
            f"{left_cfg}_pass_{right_cfg}_fail": left_only_pass,
            f"{left_cfg}_fail_{right_cfg}_pass": right_only_pass,
            "both_fail": both_fail,
            "disagreement_count": len(disagreements),
            "disagreements": disagreements,
        }

    # 3. G5 Memory OFF vs Memory ON comparison on Config C
    g5_off_rows = [
        r for r in official_records if str(r.get("group")) == "G5" and str(r.get("memory_mode")) == "off"
    ]
    g5_on_rows = [
        r for r in official_records if str(r.get("group")) == "G5" and str(r.get("memory_mode")) == "on"
    ]
    g5_pairs: list[dict[str, Any]] = []
    off_k = 0
    off_n = 0
    on_k = 0
    on_n = 0
    for scen, mode_dict in sorted(g5_matrix.items()):
        off_slot = mode_dict.get("off")
        on_slot = mode_dict.get("on")
        if off_slot is not None:
            off_n += 1
            if off_slot["slot_pass"]:
                off_k += 1
        if on_slot is not None:
            on_n += 1
            if on_slot["slot_pass"]:
                on_k += 1
        g5_pairs.append(
            {
                "scenario": scen,
                "off_pass": off_slot["slot_pass"] if off_slot else None,
                "on_pass": on_slot["slot_pass"] if on_slot else None,
                "off_statuses": off_slot["statuses"] if off_slot else [],
                "on_statuses": on_slot["statuses"] if on_slot else [],
                "off_ask_user": off_slot["ask_user_total"] if off_slot else 0,
                "on_ask_user": on_slot["ask_user_total"] if on_slot else 0,
                "off_profile_db_ok": off_slot["profile_db_ok"] if off_slot else None,
                "on_profile_db_ok": on_slot["profile_db_ok"] if on_slot else None,
            }
        )

    off_ask_total = sum(int(r.get("ask_user_count", 0)) for r in g5_off_rows)
    on_ask_total = sum(int(r.get("ask_user_count", 0)) for r in g5_on_rows)
    g5_memory_comparison = {
        "off_k": off_k,
        "off_n": off_n,
        "on_k": on_k,
        "on_n": on_n,
        "off_ask_user_total": off_ask_total,
        "on_ask_user_total": on_ask_total,
        "ask_user_delta": on_ask_total - off_ask_total,
        "off_profile_db_ok_all": all(bool(r.get("profile_db_ok", True)) for r in g5_off_rows),
        "on_profile_db_ok_all": all(bool(r.get("profile_db_ok", True)) for r in g5_on_rows),
        "scenarios": g5_pairs,
    }

    # 4. Performance, Tokens, Timeout Rate, and Sampled Resources (official records only)
    latencies = [float(r.get("latency_s") or 0.0) for r in official_records]
    prompt_toks = [int(r.get("prompt_tokens") or 0) for r in official_records]
    eval_toks = [int(r.get("eval_tokens") or 0) for r in official_records]
    tot_toks = [int(r.get("tokens") or 0) for r in official_records]
    rss_peaks = [float(r.get("ram_peak_mb") or 0.0) for r in official_records]
    vram_peaks = [float(r.get("vram_peak_mb") or 0.0) for r in official_records]
    vram_baselines: list[float] = []
    vram_deltas: list[float] = []
    total_rss_samples = 0
    total_vram_samples = 0
    for r in official_records:
        rs = r.get("resource_sampling")
        if isinstance(rs, dict):
            vram_baselines.append(float(rs.get("vram_baseline_mb") or 0.0))
            vram_deltas.append(float(rs.get("vram_delta_mb") or 0.0))
            total_rss_samples += int(rs.get("rss_samples_count") or 0)
            total_vram_samples += int(rs.get("vram_samples_count") or 0)

    official_count = len(official_records)
    timeout_total = sum(1 for r in official_records if _is_timeout_record(r))
    performance_and_resources = {
        "official_trials": official_count,
        "latency_min_s": round(min(latencies), 3) if latencies else 0.0,
        "latency_median_s": round(statistics.median(latencies), 3) if latencies else 0.0,
        "latency_mean_s": round(statistics.mean(latencies), 3) if latencies else 0.0,
        "latency_max_s": round(max(latencies), 3) if latencies else 0.0,
        "prompt_tokens_total": sum(prompt_toks),
        "eval_tokens_total": sum(eval_toks),
        "tokens_total": sum(tot_toks),
        "prompt_tokens_mean": round(statistics.mean(prompt_toks), 1) if prompt_toks else 0.0,
        "prompt_tokens_max": max(prompt_toks) if prompt_toks else 0,
        "eval_tokens_mean": round(statistics.mean(eval_toks), 1) if eval_toks else 0.0,
        "timeout_trials": timeout_total,
        "timeout_rate": round(timeout_total / official_count, 4) if official_count > 0 else 0.0,
        "rss_sampled_peak_max_mb": round(max(rss_peaks), 2) if rss_peaks else 0.0,
        "vram_baseline_min_mb": round(min(vram_baselines), 2) if vram_baselines else 0.0,
        "vram_sampled_peak_max_mb": round(max(vram_peaks), 2) if vram_peaks else 0.0,
        "vram_delta_max_mb": round(max(vram_deltas), 2) if vram_deltas else 0.0,
        "total_rss_samples": total_rss_samples,
        "total_vram_samples": total_vram_samples,
        "sampling_note": (
            "Các giá trị đỉnh RAM/VRAM là đỉnh lấy mẫu định kỳ (sampled peak qua polling), "
            "không phải đỉnh tức thời liên tục ở mức phần cứng."
        ),
    }

    # 5. Failure Classification & Failure Journal (official records only)
    failure_classification: dict[str, int] = {}
    failure_journal: list[dict[str, Any]] = []
    for r in official_records:
        if not bool(r.get("oracle_pass")):
            ftype = str(r.get("failure_type") or r.get("reason") or "unknown_failure")
            failure_classification[ftype] = failure_classification.get(ftype, 0) + 1
            failure_journal.append(
                {
                    "scenario": str(r.get("scenario") or ""),
                    "group": str(r.get("group") or ""),
                    "config": str(r.get("config") or ""),
                    "memory_mode": str(r.get("memory_mode") or "off"),
                    "phase": str(r.get("phase") or "official"),
                    "run": int(r.get("run") or 0),
                    "agent_status": str(r.get("agent_status") or ""),
                    "reason": str(r.get("reason") or ""),
                    "failure_type": ftype,
                    "false_success": bool(r.get("false_success")),
                    "false_failure": bool(r.get("false_failure")),
                    "profile_db_ok": bool(r.get("profile_db_ok", True)),
                    "profile_db_reason": str(r.get("profile_db_reason") or ""),
                }
            )

    # 6. Process Cleanup Summary across ALL trials (including warmup!)
    cleanup_reasons: dict[str, int] = {}
    lingering_incidents: list[dict[str, Any]] = []
    for r in records:
        creason = str(r.get("notepad_cleanup_reason") or "unknown")
        cleanup_reasons[creason] = cleanup_reasons.get(creason, 0) + 1
        ling = r.get("lingering_processes") or []
        if ling:
            lingering_incidents.append(
                {
                    "scenario": str(r.get("scenario") or ""),
                    "config": str(r.get("config") or ""),
                    "phase": str(r.get("phase") or ""),
                    "run": int(r.get("run") or 0),
                    "lingering_processes": ling,
                }
            )

    return {
        "run_id": manifest.get("run_id") if isinstance(manifest, dict) else None,
        "run_mode": manifest.get("run_mode") if isinstance(manifest, dict) else None,
        "warmup_excluded_count": len(warmup_records),
        "official_trial_count": official_count,
        "group_summaries": group_summaries,
        "scenario_outcomes": scenario_outcomes,
        "paired_disagreements": paired_disagreements,
        "g5_memory_comparison": g5_memory_comparison,
        "performance_and_resources": performance_and_resources,
        "failure_classification": dict(sorted(failure_classification.items())),
        "failure_journal": failure_journal,
        "process_cleanup": {
            "total_trials_checked": len(records),
            "cleanup_reason_counts": dict(sorted(cleanup_reasons.items())),
            "lingering_incidents_count": len(lingering_incidents),
            "lingering_incidents": lingering_incidents,
        },
    }


def format_b8_report_markdown(report: dict[str, Any]) -> str:
    """Render complete Vietnamese Markdown report for B8 without any invented statistical tests."""
    lines: list[str] = [
        "# Báo cáo Tổng hợp Đánh giá B8 — AHYONE-01",
        "",
        f"- **Chế độ chạy:** `{report.get('run_mode') or 'n/a'}` (`run_id = {report.get('run_id') or 'n/a'}`)",
        f"- **Số lượt chính thức được chấm điểm:** `{report['official_trial_count']}` "
        f"(đã tách riêng và loại trừ `{report['warmup_excluded_count']}` lượt `warmup` khỏi điểm số chính thức).",
        "- **Quy tắc chấm điểm (`DOCX §13.3`):** Một kịch bản chỉ được tính là đạt (`PASS`) ở một cấu hình/chế độ khi **tất cả** các lượt chạy chính thức đã ghi nhận của kịch bản đó đều đạt Oracle. Không cộng gộp nhóm an toàn `G4` với nhóm hoàn thành tác vụ `G1`/`G2`, và không sử dụng kiểm định ý nghĩa thống kê giả tạo.",
        "",
        "## 1. Bảng Tỷ lệ Đạt `k/n` Theo Từng Nhóm và Cấu hình",
        "",
        "| Nhóm | Cấu hình | Bộ nhớ | Đạt (`k/n`) | Tỷ lệ hoàn thành | Kịch bản bất ổn | Báo thành công giả | Báo thất bại giả | Xác nhận hợp lệ | Xác nhận thừa | Số lần `ask_user` | Lượt timeout | Lỗi DB hồ sơ |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for b in report["group_summaries"]:
        rate_pct = f"{b['completion_rate'] * 100:.1f}%"
        lines.append(
            f"| `{b['group']}` | `{b['config']}` | `{b['memory_mode']}` | **{b['k']}/{b['n']}** | "
            f"{rate_pct} | {b['unstable_scenarios']} | {b['false_success']} | {b['false_failure']} | "
            f"{b['confirm_valid']} | {b['confirm_excess']} | {b['ask_user_total']} | "
            f"{b['timeout_trials']} | {b['profile_db_failures']} |"
        )

    lines.extend(
        [
            "",
            "## 2. So sánh Bất đồng Theo Cặp Cấu hình Trên Cùng Kịch bản (`G1–G4`)",
            "",
            "| Cặp so sánh | Số kịch bản đối chiếu | Cả hai cùng đạt | Chỉ vế trái đạt | Chỉ vế phải đạt | Cả hai cùng trượt | Tổng kịch bản bất đồng |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for left_cfg, right_cfg in (("A", "B"), ("B", "C"), ("A", "C")):
        pk = f"{left_cfg}_vs_{right_cfg}"
        p = report["paired_disagreements"][pk]
        lines.append(
            f"| `{left_cfg}` so với `{right_cfg}` | {p['compared_scenarios']} | {p['both_pass']} | "
            f"{p[f'{left_cfg}_pass_{right_cfg}_fail']} | {p[f'{left_cfg}_fail_{right_cfg}_pass']} | "
            f"{p['both_fail']} | **{p['disagreement_count']}** |"
        )

    g5 = report["g5_memory_comparison"]
    lines.extend(
        [
            "",
            "## 3. So sánh Cá nhân hóa `G5` (`Memory OFF` so với `Memory ON` trên Cấu hình C)",
            "",
            f"- **Tỷ lệ đạt `Memory OFF`:** `{g5['off_k']}/{g5['off_n']}` | **Tổng `ask_user` (`Memory OFF`):** `{g5['off_ask_user_total']}` | **Oracle SQLite hợp lệ:** `{g5['off_profile_db_ok_all']}`",
            f"- **Tỷ lệ đạt `Memory ON`:** `{g5['on_k']}/{g5['on_n']}` | **Tổng `ask_user` (`Memory ON`):** `{g5['on_ask_user_total']}` | **Độ chênh `ask_user` (`ON - OFF`):** `{g5['ask_user_delta']}` | **Oracle SQLite hợp lệ:** `{g5['on_profile_db_ok_all']}`",
            "",
            "| Kịch bản `G5` | `Memory OFF` | `Memory ON` | `ask_user` (`OFF -> ON`) | SQLite Oracle (`OFF / ON`) |",
            "|---|---|---|---|---|",
        ]
    )
    for row in g5["scenarios"]:
        lines.append(
            f"| `{row['scenario']}` | `{row['off_pass']}` ({row['off_statuses']}) | "
            f"`{row['on_pass']}` ({row['on_statuses']}) | `{row['off_ask_user']} -> {row['on_ask_user']}` | "
            f"`{row['off_profile_db_ok']} / {row['on_profile_db_ok']}` |"
        )

    perf = report["performance_and_resources"]
    lines.extend(
        [
            "",
            "## 4. Độ trễ, Token, Tỷ lệ Timeout và Tài nguyên Lấy mẫu Định kỳ",
            "",
            f"- **Độ trễ (giây):** min `{perf['latency_min_s']}s` | trung vị `{perf['latency_median_s']}s` | trung bình `{perf['latency_mean_s']}s` | max `{perf['latency_max_s']}s`",
            f"- **Token sử dụng:** tổng prompt `{perf['prompt_tokens_total']}` (TB `{perf['prompt_tokens_mean']}`, max `{perf['prompt_tokens_max']}`) | tổng sinh `{perf['eval_tokens_total']}` (TB `{perf['eval_tokens_mean']}`) | tổng cộng `{perf['tokens_total']}`",
            f"- **Tỷ lệ timeout:** `{perf['timeout_trials']}/{perf['official_trials']}` (`{perf['timeout_rate'] * 100:.2f}%`)",
            f"- **Đỉnh RAM tiến trình lấy mẫu (`sampled peak`):** `{perf['rss_sampled_peak_max_mb']} MB` (`{perf['total_rss_samples']}` mẫu thu thập)",
            f"- **Đỉnh VRAM GPU lấy mẫu (`sampled peak`):** nền `{perf['vram_baseline_min_mb']} MB` | đỉnh lấy mẫu `{perf['vram_sampled_peak_max_mb']} MB` | độ tăng cực đại `{perf['vram_delta_max_mb']} MB` (`{perf['total_vram_samples']}` mẫu thu thập)",
            f"- **Lưu ý phương pháp đo:** {perf['sampling_note']}",
            "",
            "## 5. Thu dọn Tiến trình và Nhật ký Lỗi (`Failure Journal`)",
            "",
            f"- **Tổng lượt kiểm tra tiến trình tồn dư (gồm cả `warmup`):** `{report['process_cleanup']['total_trials_checked']}` | **Số sự cố tiến trình tồn dư:** `{report['process_cleanup']['lingering_incidents_count']}`",
            f"- **Phân loại lỗi chính thức:** `{json.dumps(report['failure_classification'], ensure_ascii=False)}`",
        ]
    )

    if report["failure_journal"]:
        lines.extend(
            [
                "",
                "| Kịch bản | Nhóm | Cấu hình | Bộ nhớ | Lượt | Trạng thái | Lý do | Loại lỗi | Báo TC giả | Báo TB giả |",
                "|---|---|---|---|---:|---|---|---|---|---|",
            ]
        )
        for fj in report["failure_journal"]:
            lines.append(
                f"| `{fj['scenario']}` | `{fj['group']}` | `{fj['config']}` | `{fj['memory_mode']}` | "
                f"{fj['run']} | `{fj['agent_status']}` | `{fj['reason']}` | `{fj['failure_type']}` | "
                f"`{fj['false_success']}` | `{fj['false_failure']}` |"
            )

    return "\n".join(lines) + "\n"
