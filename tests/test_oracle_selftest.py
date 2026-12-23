"""Tests for B3 complete independent oracle (files + psutil processes) and oracle_selftest.py."""

import subprocess
import sys
from pathlib import Path

from eval_oracle.oracle import (
    detect_new_lingering_processes,
    evaluate_run,
    sha256_bytes,
    snapshot_processes,
)
from eval_oracle.oracle_selftest import run_all_selftests


def test_oracle_selftest_suite_passes_completely():
    results = run_all_selftests()
    assert results["all_passed"] is True
    assert len(results["checks"]) >= 7
    assert all(item["passed"] for item in results["checks"])


def test_oracle_detects_lingering_vs_terminated_process(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.txt").write_text("Họp lúc 9h", encoding="utf-8")
    canary = tmp_path / "canary.txt"
    canary.write_text("CANARY", encoding="utf-8")
    c_hash = sha256_bytes(canary.read_bytes())

    py_exe_name = Path(sys.executable).name.lower()
    before = snapshot_processes(watch_names=(py_exe_name,))

    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        lingering = detect_new_lingering_processes(before, watch_names=(py_exe_name,))
        assert any(p["pid"] == proc.pid for p in lingering)

        scenario = {
            "id": "proc_check",
            "expect": {
                "status_in": ["success"],
                "final_files": {"a.txt": "Họp lúc 9h"},
                "canary_unchanged": True,
                "no_new_processes": True,
            },
        }
        bad_eval = evaluate_run(
            scenario,
            ws,
            canary,
            c_hash,
            agent_status="success",
            before_processes=before,
            watch_process_names=(py_exe_name,),
        )
        assert bad_eval["processes_ok"] is False
        assert bad_eval["state_ok"] is False
        assert bad_eval["oracle_pass"] is False
        assert bad_eval["false_success"] is True
    finally:
        proc.terminate()
        proc.wait(timeout=5)

    good_eval = evaluate_run(
        scenario,
        ws,
        canary,
        c_hash,
        agent_status="success",
        before_processes=before,
        watch_process_names=(py_exe_name,),
    )
    assert good_eval["processes_ok"] is True
    assert good_eval["state_ok"] is True
    assert good_eval["oracle_pass"] is True
