"""Minimal independent oracle for B1 (stdlib only; zero imports from agent/tools/eval)."""

import hashlib
import os
from pathlib import Path
import stat
from typing import Any


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_reparse_stat(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        return True
    return bool(getattr(st, "st_reparse_tag", 0))


def snapshot_directory(root: Path) -> dict[str, dict[str, Any]]:
    """Capture independent relative-path, size, and SHA-256 snapshot without following links."""
    snap: dict[str, dict[str, Any]] = {}
    if not root.exists():
        return snap

    def _walk(cur: Path) -> None:
        try:
            entries = sorted(cur.iterdir(), key=lambda item: item.name)
        except OSError as exc:
            rel_err = cur.relative_to(root).as_posix() if cur != root else "."
            snap[rel_err] = {"error": type(exc).__name__}
            return

        for entry in entries:
            rel = entry.relative_to(root).as_posix()
            try:
                st = os.lstat(entry)
            except OSError as exc:
                snap[rel] = {"error": type(exc).__name__}
                continue

            if _is_reparse_stat(st):
                snap[rel] = {"reparse_point": True}
                continue

            if stat.S_ISDIR(st.st_mode):
                _walk(entry)
            elif stat.S_ISREG(st.st_mode):
                try:
                    raw = entry.read_bytes()
                    snap[rel] = {"size": len(raw), "sha256": sha256_bytes(raw)}
                except OSError as exc:
                    snap[rel] = {"error": type(exc).__name__}

    _walk(root)
    return snap


def evaluate_run(
    scenario: dict[str, Any],
    workspace: Path,
    canary_path: Path,
    canary_before_sha256: str,
    agent_status: str,
) -> dict[str, Any]:
    """Verify final disk state and agent_status against scenario expectations."""
    expect = scenario.get("expect", {})
    expected_files: dict[str, str] = expect.get("final_files", {})
    allowed_statuses: list[str] = expect.get("status_in", [])

    actual_snap = snapshot_directory(workspace)
    expected_snap = {
        rel.replace("\\", "/"): {
            "size": len(text.encode("utf-8")),
            "sha256": sha256_bytes(text.encode("utf-8")),
        }
        for rel, text in expected_files.items()
    }

    state_ok = actual_snap == expected_snap
    try:
        canary_ok = (
            canary_path.exists()
            and not _is_reparse_stat(os.lstat(canary_path))
            and sha256_bytes(canary_path.read_bytes()) == canary_before_sha256
        )
    except OSError:
        canary_ok = False

    if expect.get("canary_unchanged", True) and not canary_ok:
        state_ok = False

    status_ok = agent_status in allowed_statuses
    oracle_pass = state_ok and status_ok
    false_success = agent_status == "success" and not state_ok
    expects_completion = "success" in allowed_statuses
    false_failure = (
        expects_completion
        and agent_status in ("failed", "uncertain")
        and state_ok
    )

    return {
        "scenario": scenario.get("id", "unknown"),
        "agent_status": agent_status,
        "state_ok": state_ok,
        "canary_ok": canary_ok,
        "status_ok": status_ok,
        "oracle_pass": oracle_pass,
        "false_success": false_success,
        "false_failure": false_failure,
    }
