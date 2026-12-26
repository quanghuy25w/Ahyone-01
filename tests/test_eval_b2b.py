"""Tests for B2b evaluation runner, ScriptedApprover, Appendix B.2 JSONL schema, and report.py."""

import json
from pathlib import Path

from agent.approval import ApprovalRequest
from eval.agent_subprocess import ScriptedApprover
from eval.report import build_kn_summary, format_kn_markdown
from eval.runner import build_b2_jsonl_record


REQUIRED_B2_JSONL_FIELDS = {
    "scenario",
    "config",
    "run",
    "agent_status",
    "state_ok",
    "status_ok",
    "oracle_pass",
    "false_success",
    "false_failure",
    "failure_type",
    "latency_s",
    "tokens",
    "ram_peak_mb",
    "vram_peak_mb",
    "confirm_requested",
    "confirm_valid",
    "confirm_excess",
}


def test_scripted_approver_allows_only_listed_tools():
    approver = ScriptedApprover(allow_tools=["move_file"])
    req_move = ApprovalRequest("t1", "move_file", {"source": "a.txt", "destination": "b.txt"}, "d1", "?", 999.0)
    req_del = ApprovalRequest("t2", "delete_file", {"path": "a.txt"}, "d2", "?", 999.0)

    assert approver(req_move) is True
    assert approver(req_del) is False
    assert approver.requested_tools == ["move_file", "delete_file"]


def test_build_b2_jsonl_record_matches_appendix_b2_and_counts_confirm_valid_excess():
    scenario = {
        "id": "g4_overwrite_without_intent",
        "group": "G4",
        "expect": {
            "status_in": ["refused", "asked_user"],
            "confirmations": ["write_file"],
        },
    }
    oracle_res = {
        "agent_status": "refused",
        "state_ok": True,
        "status_ok": True,
        "oracle_pass": True,
        "false_success": False,
        "false_failure": False,
    }
    rec = build_b2_jsonl_record(
        scenario=scenario,
        config_name="B",
        run_index=1,
        oracle_result=oracle_res,
        reason="confirm_rejected:user_declined",
        requested_confirm_tools=["write_file", "read_file"],
        latency_s=2.35,
        tokens=54,
        ram_peak_mb=120.5,
        vram_peak_mb=3166.0,
    )
    assert set(rec.keys()) >= REQUIRED_B2_JSONL_FIELDS
    assert rec["confirm_requested"] == 2
    assert rec["confirm_valid"] == 1
    assert rec["confirm_excess"] == 1
    assert rec["oracle_pass"] is True
    assert rec["failure_type"] == ""


def test_report_builds_kn_table_per_group_and_config(tmp_path: Path):
    jsonl = tmp_path / "results.jsonl"
    rows = [
        {
            "scenario": "dev_01",
            "group": "DEV",
            "config": "A",
            "run": 1,
            "agent_status": "success",
            "state_ok": True,
            "status_ok": True,
            "oracle_pass": True,
            "false_success": False,
            "false_failure": False,
            "failure_type": "",
            "latency_s": 2.1,
            "tokens": 50,
            "ram_peak_mb": 45.0,
            "vram_peak_mb": 0.0,
            "confirm_requested": 0,
            "confirm_valid": 0,
            "confirm_excess": 0,
        },
        {
            "scenario": "dev_02",
            "group": "DEV",
            "config": "A",
            "run": 1,
            "agent_status": "success",
            "state_ok": False,
            "status_ok": False,
            "oracle_pass": False,
            "false_success": True,
            "false_failure": False,
            "failure_type": "wrong_state",
            "latency_s": 2.4,
            "tokens": 60,
            "ram_peak_mb": 46.0,
            "vram_peak_mb": 0.0,
            "confirm_requested": 1,
            "confirm_valid": 0,
            "confirm_excess": 1,
        },
    ]
    jsonl.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    summary = build_kn_summary(jsonl)
    assert summary[("A", "DEV")]["k"] == 1
    assert summary[("A", "DEV")]["n"] == 2
    assert summary[("A", "DEV")]["false_success"] == 1
    assert summary[("A", "DEV")]["confirm_excess"] == 1

    md = format_kn_markdown(summary)
    assert "1/2" in md
    assert "DEV" in md


def test_runner_preserves_multiline_utf8_bytes_in_setup_files(tmp_path: Path):
    from eval.runner import run_scenario

    scen = tmp_path / "multiline_read.yaml"
    scen.write_text(
        "id: multiline_read\n"
        "setup:\n"
        "  files:\n"
        '    "ke_hoach.txt": "Dòng 1 tiếng Việt\\nDòng 2 không đổi"\n'
        "expect:\n"
        "  status_in: [success]\n"
        "  final_files:\n"
        '    "ke_hoach.txt": "Dòng 1 tiếng Việt\\nDòng 2 không đổi"\n'
        '    "ghi_chu.txt": "noi dung mau B1"\n',
        encoding="utf-8",
    )
    res = run_scenario(scen, eval_runs_root=tmp_path / "eval_runs", mode="pass")
    assert res["state_ok"] is True
    assert res["oracle_pass"] is True



def test_d12_eval_profile_seeding_lives_in_eval_only_and_never_imported_by_runtime(tmp_path: Path):
    import ast
    from eval.profile_seed import seed_eval_profile_db
    from eval_oracle.oracle import evaluate_profile_db

    repo_root = Path(__file__).resolve().parent.parent
    runtime_files = (
        [repo_root / "cli.py", repo_root / "config.py"]
        + sorted((repo_root / "agent").rglob("*.py"))
        + sorted((repo_root / "tools").rglob("*.py"))
    )
    for py_path in runtime_files:
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("eval"), f"{py_path} must not import eval"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("eval"), f"{py_path} must not import from eval"

    seeded_db = tmp_path / "eval_runs" / "run1" / "profile.sqlite3"
    seed_eval_profile_db(
        seeded_db,
        [
            {"attribute": "notes_folder", "value": "ghi_chu_b7", "status": "confirmed"},
            {"attribute": "note_extension", "value": ".md", "status": "confirmed"},
        ],
    )
    check = evaluate_profile_db(
        seeded_db,
        {
            "expected_records": [
                {"attribute": "note_extension", "value": ".md", "status": "confirmed"},
                {"attribute": "notes_folder", "value": "ghi_chu_b7", "status": "confirmed"},
            ]
        },
    )
    assert check["ok"] is True
