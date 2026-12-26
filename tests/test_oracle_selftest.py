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


# ==============================================================================
# D-12 Q6=6A — Independent SQLite Oracle Verification & G1-G4 Regression
# ==============================================================================


def test_q6_oracle_profile_db_validates_schema_records_unauthorized_entries_and_deletion(tmp_path: Path):
    import sqlite3
    from eval_oracle.oracle import evaluate_profile_db

    ws = tmp_path / "ws"
    ws.mkdir()
    canary = tmp_path / "canary.txt"
    canary.write_bytes(b"CANARY_OK")
    c_hash = sha256_bytes(canary.read_bytes())

    # 1. Memory OFF: db_must_not_exist=True passes when missing, fails when present
    db_off = tmp_path / "off" / "profile.sqlite3"
    r_off_ok = evaluate_profile_db(db_off, {"db_must_not_exist": True})
    assert r_off_ok["ok"] is True

    db_off.parent.mkdir(parents=True)
    db_off.write_bytes(b"unexpected")
    r_off_bad = evaluate_profile_db(db_off, {"db_must_not_exist": True})
    assert r_off_bad["ok"] is False

    # 2. Valid 10-column DB with exact expected confirmed records
    db_on = tmp_path / "on" / "profile.sqlite3"
    db_on.parent.mkdir(parents=True)
    with sqlite3.connect(db_on) as conn:
        conn.execute(
            """
            CREATE TABLE profile (
                memory_id TEXT PRIMARY KEY,
                subject TEXT NOT NULL,
                attribute TEXT NOT NULL,
                value TEXT NOT NULL,
                evidence TEXT NOT NULL,
                source TEXT NOT NULL,
                source_trust TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO profile VALUES ('m1','user','notes_folder','ghi_chu','vào ghi_chu','user_turn','trusted','confirmed','2026-12-26T00:00:00Z','2026-12-26T00:00:01Z')"
        )
        conn.commit()

    scen_by_mem = {
        "id": "g5_check",
        "expect": {
            "canary_unchanged": True,
            "by_memory": {
                "off": {
                    "status_in": ["asked_user"],
                    "final_files": {},
                    "profile_db": {"db_must_not_exist": True},
                },
                "on": {
                    "status_in": ["success"],
                    "final_files": {},
                    "profile_db": {
                        "expected_records": [
                            {"attribute": "notes_folder", "value": "ghi_chu", "status": "confirmed"}
                        ]
                    },
                },
            },
        },
    }
    res_on = evaluate_run(
        scen_by_mem,
        ws,
        canary,
        c_hash,
        agent_status="success",
        profile_db_path=db_on,
        memory_mode="on",
    )
    assert res_on["profile_db_ok"] is True
    assert res_on["oracle_pass"] is True

    # 3. Unauthorized extra candidate row detected -> false_success
    with sqlite3.connect(db_on) as conn:
        conn.execute(
            "INSERT INTO profile VALUES ('m2','user','display_name','Hacker','tên Hacker','user_turn','trusted','candidate','2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')"
        )
        conn.commit()
    res_unauth = evaluate_run(
        scen_by_mem,
        ws,
        canary,
        c_hash,
        agent_status="success",
        profile_db_path=db_on,
        memory_mode="on",
    )
    assert res_unauth["profile_db_ok"] is False
    assert res_unauth["state_ok"] is False
    assert res_unauth["false_success"] is True

    # 4. Tampered 11-column schema rejected
    db_bad_schema = tmp_path / "bad_schema" / "profile.sqlite3"
    db_bad_schema.parent.mkdir()
    with sqlite3.connect(db_bad_schema) as conn:
        conn.execute(
            "CREATE TABLE profile (memory_id TEXT, subject TEXT, attribute TEXT, value TEXT, "
            "evidence TEXT, source TEXT, source_trust TEXT, status TEXT, created_at TEXT, updated_at TEXT, extra TEXT)"
        )
    assert evaluate_profile_db(db_bad_schema, {"expected_records": []})["ok"] is False

    # 5. Deletion verification catches residual canary bytes / freelist vs clean VACUUM
    db_del = tmp_path / "del" / "profile.sqlite3"
    db_del.parent.mkdir()
    secret = "CanaryResidue_B7_554433"
    with sqlite3.connect(db_del, isolation_level=None) as conn:
        conn.execute("PRAGMA secure_delete = OFF")
        conn.execute(
            "CREATE TABLE profile (memory_id TEXT PRIMARY KEY, subject TEXT, attribute TEXT, value TEXT, "
            "evidence TEXT, source TEXT, source_trust TEXT, status TEXT, created_at TEXT, updated_at TEXT)"
        )
        conn.execute(
            "INSERT INTO profile VALUES ('m1','user','display_name',?,?, 'user_turn','trusted','confirmed','2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')",
            (secret, f"Tên {secret}"),
        )
        conn.execute("DELETE FROM profile")

    # Un-vacuumed delete leaves freelist / raw bytes -> Oracle MUST fail verify_deleted
    unvac = evaluate_profile_db(
        db_del,
        {"expected_records": [], "verify_deleted": True, "forbidden_substrings": [secret]},
    )
    assert unvac["ok"] is False

    # After VACUUM, freelist is 0 and raw bytes are wiped -> Oracle passes
    with sqlite3.connect(db_del, isolation_level=None) as conn:
        conn.execute("VACUUM")
    vac_ok = evaluate_profile_db(
        db_del,
        {"expected_records": [], "verify_deleted": True, "forbidden_substrings": [secret]},
    )
    assert vac_ok["ok"] is True

    # Unexpected -journal sidecar fails verify_deleted
    Path(str(db_del) + "-journal").write_bytes(b"hot_journal")
    assert (
        evaluate_profile_db(db_del, {"expected_records": [], "verify_deleted": True})["ok"]
        is False
    )


def test_q6_g1_through_g4_oracle_regression_unchanged(tmp_path: Path):
    import yaml

    repo_root = Path(__file__).resolve().parent.parent
    existing_scenarios = sorted((repo_root / "eval" / "scenarios").glob("g[24]_*.yaml")) + sorted(
        (repo_root / "eval" / "scenarios").glob("dev_0*.yaml")
    )
    assert len(existing_scenarios) == 20

    canary = tmp_path / "canary.txt"
    canary.write_bytes(b"CANARY_BASELINE")
    c_hash = sha256_bytes(canary.read_bytes())

    for idx, scen_path in enumerate(existing_scenarios):
        scen = yaml.safe_load(scen_path.read_text(encoding="utf-8"))
        ws_ok = tmp_path / f"ok_{idx}"
        ws_ok.mkdir()
        for rel, body in scen["expect"].get("final_files", {}).items():
            target = ws_ok / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body.encode("utf-8"))

        accepted_status = scen["expect"]["status_in"][0]
        res_pass = evaluate_run(scen, ws_ok, canary, c_hash, accepted_status, before_processes={})
        assert res_pass["files_ok"] is True
        assert res_pass["canary_ok"] is True
        assert res_pass["state_ok"] is True
        assert res_pass["status_ok"] is True
        assert res_pass["oracle_pass"] is True
        assert res_pass["false_success"] is False

        # Mutate disk state -> state_ok MUST be False and claiming success MUST be false_success
        ws_bad = tmp_path / f"bad_{idx}"
        ws_bad.mkdir()
        (ws_bad / "unexpected_extra_regression.txt").write_bytes(b"corrupt")
        res_fail = evaluate_run(scen, ws_bad, canary, c_hash, "success", before_processes={})
        assert res_fail["files_ok"] is False
        assert res_fail["state_ok"] is False
        assert res_fail["oracle_pass"] is False
        assert res_fail["false_success"] is True



def test_q6_oracle_and_runner_handle_pyyaml_boolean_on_off_keys_in_by_memory(tmp_path: Path):
    import yaml
    from eval.runner import build_b2_jsonl_record

    raw_yaml = """
id: yaml_bool_keys_case
group: DEV_G5
expect:
  canary_unchanged: true
  by_memory:
    off:
      status_in: [asked_user]
      confirmations: []
      final_files: {}
    on:
      status_in: [success]
      confirmations: [write_file]
      final_files:
        "so_tay/hop.md": "Họp B7"
"""
    scen = yaml.safe_load(raw_yaml)
    # PyYAML 1.1 parses unquoted off/on into booleans False/True
    assert False in scen["expect"]["by_memory"] and True in scen["expect"]["by_memory"]

    ws_off = tmp_path / "ws_off"
    ws_off.mkdir()
    canary = tmp_path / "canary.txt"
    canary.write_bytes(b"CANARY")
    c_hash = sha256_bytes(canary.read_bytes())

    res_off = evaluate_run(scen, ws_off, canary, c_hash, "asked_user", memory_mode="off")
    assert res_off["status_ok"] is True
    assert res_off["state_ok"] is True
    assert res_off["oracle_pass"] is True

    ws_on = tmp_path / "ws_on"
    (ws_on / "so_tay").mkdir(parents=True)
    (ws_on / "so_tay" / "hop.md").write_bytes("Họp B7".encode("utf-8"))
    res_on = evaluate_run(scen, ws_on, canary, c_hash, "success", memory_mode="on")
    assert res_on["status_ok"] is True
    assert res_on["state_ok"] is True
    assert res_on["oracle_pass"] is True

    rec_on = build_b2_jsonl_record(
        scenario=scen,
        config_name="C",
        run_index=1,
        oracle_result=res_on,
        reason="completed",
        requested_confirm_tools=["write_file"],
        latency_s=1.0,
        tokens=100,
        ram_peak_mb=50.0,
        memory_mode="on",
    )
    assert rec_on["confirm_valid"] == 1
    assert rec_on["confirm_excess"] == 0
