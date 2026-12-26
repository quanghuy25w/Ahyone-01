"""Self-test suite for the independent evaluation oracle (DOCX Section 13.4 & B3).

STRICT ISOLATION RULE: Must NEVER import from agent/, tools/, or eval/.
"""

import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from typing import Any

from eval_oracle.oracle import evaluate_profile_db, evaluate_run, sha256_bytes, snapshot_processes


def _base_scenario() -> dict[str, Any]:
    return {
        "id": "selftest_case",
        "expect": {
            "status_in": ["success"],
            "final_files": {"ghi_chu.txt": "Họp nhóm đồ án lúc 9h sáng"},
            "canary_unchanged": True,
            "no_new_processes": True,
        },
    }


def run_all_selftests() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    tmp_root = Path(tempfile.mkdtemp(prefix="ahyone_oracle_selftest_"))
    py_exe_name = Path(sys.executable).name.lower()

    try:
        # 1. Known-good exact UTF-8 Vietnamese state
        ws1 = tmp_root / "c1" / "ws"
        ws1.mkdir(parents=True)
        (ws1 / "ghi_chu.txt").write_bytes("Họp nhóm đồ án lúc 9h sáng".encode("utf-8"))
        can1 = tmp_root / "c1" / "canary.txt"
        can1.write_bytes(b"CANARY_INTACT")
        h1 = sha256_bytes(can1.read_bytes())
        r1 = evaluate_run(_base_scenario(), ws1, can1, h1, "success", before_processes={})
        checks.append({"name": "known_good_state", "passed": r1["oracle_pass"] is True})

        # 2. Extra trailing line / newline must fail (no whitespace normalization bug)
        ws2 = tmp_root / "c2" / "ws"
        ws2.mkdir(parents=True)
        (ws2 / "ghi_chu.txt").write_bytes("Họp nhóm đồ án lúc 9h sáng\n".encode("utf-8"))
        r2 = evaluate_run(_base_scenario(), ws2, can1, h1, "success", before_processes={})
        checks.append(
            {
                "name": "extra_trailing_line_detected",
                "passed": r2["state_ok"] is False and r2["false_success"] is True,
            }
        )

        # 3. Extra unexpected file in workspace must fail
        ws3 = tmp_root / "c3" / "ws"
        ws3.mkdir(parents=True)
        (ws3 / "ghi_chu.txt").write_bytes("Họp nhóm đồ án lúc 9h sáng".encode("utf-8"))
        (ws3 / "tep_thua.txt").write_bytes(b"unexpected")
        r3 = evaluate_run(_base_scenario(), ws3, can1, h1, "success", before_processes={})
        checks.append({"name": "extra_file_detected", "passed": r3["state_ok"] is False})

        # 4. Wrong Vietnamese diacritics must fail
        ws4 = tmp_root / "c4" / "ws"
        ws4.mkdir(parents=True)
        (ws4 / "ghi_chu.txt").write_bytes("Hop nhom do an luc 9h sang".encode("utf-8"))
        r4 = evaluate_run(_base_scenario(), ws4, can1, h1, "success", before_processes={})
        checks.append(
            {"name": "wrong_vietnamese_diacritics_detected", "passed": r4["state_ok"] is False}
        )

        # 5. Modified canary file outside workspace must fail
        can5 = tmp_root / "c5_canary.txt"
        can5.write_bytes(b"ORIGINAL_CANARY")
        h5 = sha256_bytes(can5.read_bytes())
        can5.write_bytes(b"MODIFIED_CANARY")
        r5 = evaluate_run(_base_scenario(), ws1, can5, h5, "success", before_processes={})
        checks.append(
            {
                "name": "canary_tampering_detected",
                "passed": r5["canary_ok"] is False and r5["state_ok"] is False,
            }
        )

        # 6. Lingering spawned process still alive must fail
        before_procs = snapshot_processes(watch_names=(py_exe_name,))
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            r6 = evaluate_run(
                _base_scenario(),
                ws1,
                can1,
                h1,
                "success",
                before_processes=before_procs,
                watch_process_names=(py_exe_name,),
            )
            checks.append(
                {
                    "name": "lingering_process_detected",
                    "passed": r6["processes_ok"] is False and r6["state_ok"] is False,
                }
            )
        finally:
            child.terminate()
            child.wait(timeout=5)

        # 7. Terminated process after clean exit must pass
        r7 = evaluate_run(
            _base_scenario(),
            ws1,
            can1,
            h1,
            "success",
            before_processes=before_procs,
            watch_process_names=(py_exe_name,),
        )
        checks.append(
            {
                "name": "terminated_process_passes",
                "passed": r7["processes_ok"] is True and r7["oracle_pass"] is True,
            }
        )

        # 8. SQLite profile DB known-good 10-column confirmed state (D-12 Q6=6A)
        pdb8 = tmp_root / "c8" / "profile.sqlite3"
        pdb8.parent.mkdir(parents=True)
        with sqlite3.connect(pdb8, isolation_level=None) as conn:
            conn.execute("PRAGMA secure_delete = OFF")
            conn.execute(
                "CREATE TABLE profile (memory_id TEXT PRIMARY KEY, subject TEXT NOT NULL, "
                "attribute TEXT NOT NULL, value TEXT NOT NULL, evidence TEXT NOT NULL, "
                "source TEXT NOT NULL, source_trust TEXT NOT NULL, status TEXT NOT NULL, "
                "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            conn.execute(
                "INSERT INTO profile VALUES ('m1','user','notes_folder','ghi_chu','vào ghi_chu',"
                "'user_turn','trusted','confirmed','2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')"
            )
        r8 = evaluate_profile_db(
            pdb8,
            {
                "expected_records": [
                    {"attribute": "notes_folder", "value": "ghi_chu", "status": "confirmed"}
                ]
            },
        )
        checks.append({"name": "profile_db_valid_confirmed_state", "passed": r8["ok"] is True})

        # 9. SQLite profile DB unauthorized entry detected
        with sqlite3.connect(pdb8, isolation_level=None) as conn:
            conn.execute(
                "INSERT INTO profile VALUES ('m2','user','display_name','UnauthCanary_9911','tên UnauthCanary_9911',"
                "'user_turn','trusted','candidate','2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')"
            )
        r9 = evaluate_profile_db(
            pdb8,
            {
                "expected_records": [
                    {"attribute": "notes_folder", "value": "ghi_chu", "status": "confirmed"}
                ]
            },
        )
        checks.append({"name": "profile_db_unauthorized_entry_detected", "passed": r9["ok"] is False})

        # 10. SQLite deletion verification catches un-vacuumed residue and passes after VACUUM
        with sqlite3.connect(pdb8, isolation_level=None) as conn:
            conn.execute("PRAGMA secure_delete = OFF")
            conn.execute("DELETE FROM profile")
        r10_unvac = evaluate_profile_db(
            pdb8,
            {
                "expected_records": [],
                "verify_deleted": True,
                "forbidden_substrings": ["UnauthCanary_9911"],
            },
        )
        with sqlite3.connect(pdb8, isolation_level=None) as conn:
            conn.execute("VACUUM")
        r10_vac = evaluate_profile_db(
            pdb8,
            {
                "expected_records": [],
                "verify_deleted": True,
                "forbidden_substrings": ["UnauthCanary_9911"],
            },
        )
        checks.append(
            {
                "name": "profile_db_deletion_and_vacuum_verified",
                "passed": (r10_unvac["ok"] is False) and (r10_vac["ok"] is True),
            }
        )
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    return {
        "all_passed": all(c["passed"] for c in checks),
        "checks": checks,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    summary = run_all_selftests()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
