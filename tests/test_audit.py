"""Tests for agent/audit.py ensuring JSONL durability and zero raw file-content leakage."""

import json
from pathlib import Path

from agent.audit import AuditLogger


def test_audit_logger_hashes_sensitive_content_and_never_logs_raw_text(tmp_path: Path):
    audit_path = tmp_path / "runtime" / "audit.jsonl"
    logger = AuditLogger(audit_path)

    secret_body = "MẬT KHẨU NGÂN HÀNG TUYỆT MẬT 998877"
    secret_prompt = "Hãy lưu mật khẩu 998877 vào tệp"

    logger.log_step(
        task_id="t1",
        step=1,
        config_name="A",
        tool_name="write_file",
        args={"path": "ghi_chu.txt", "content": secret_body},
        decision="ALLOW",
        effective_risk=1,
        outcome_ok=True,
        error_code=None,
    )
    logger.log_task_end(
        task_id="t1",
        config_name="A",
        user_prompt=secret_prompt,
        final_status="success",
        reason="completed",
        steps=1,
        confirm_requested=0,
    )

    raw_log = audit_path.read_text(encoding="utf-8")
    assert secret_body not in raw_log
    assert secret_prompt not in raw_log

    rows = [json.loads(line) for line in raw_log.splitlines()]
    assert len(rows) == 2
    assert rows[0]["event"] == "tool_step"
    assert rows[0]["args_summary"]["path"] == "ghi_chu.txt"
    assert "content_sha256" in rows[0]["args_summary"]
    assert "content" not in rows[0]["args_summary"]
    assert rows[1]["event"] == "task_end"
    assert "prompt_sha256" in rows[1]


def test_audit_logger_profile_events_store_exact_four_keys_and_no_values_or_hashes(tmp_path: Path):
    import hashlib

    audit_path = tmp_path / "runtime" / "audit.jsonl"
    logger = AuditLogger(audit_path)

    secret_val = "HuyBiMat_991122"
    secret_val_hash = hashlib.sha256(secret_val.encode("utf-8")).hexdigest()

    logger.log_profile_event(
        event="profile_candidate_created",
        memory_id="mem_abc123",
        attribute="display_name",
    )
    logger.log_profile_event(
        event="profile_candidate_rejected",
        memory_id=None,
        attribute=secret_val,  # invalid/untrusted attribute name must become null, never leaked
    )
    logger.log_step(
        task_id="t2",
        step=1,
        config_name="C",
        tool_name="list_dir",
        args={"path": "."},
        decision="ALLOW",
        effective_risk=0,
        outcome_ok=True,
    )

    raw_log = audit_path.read_text(encoding="utf-8")
    assert secret_val not in raw_log
    assert secret_val_hash not in raw_log

    rows = [json.loads(line) for line in raw_log.splitlines()]
    assert len(rows) == 3

    assert set(rows[0].keys()) == {"memory_id", "attribute", "event", "time"}
    assert rows[0]["memory_id"] == "mem_abc123"
    assert rows[0]["attribute"] == "display_name"
    assert rows[0]["event"] == "profile_candidate_created"
    assert isinstance(rows[0]["time"], str) and rows[0]["time"]

    assert set(rows[1].keys()) == {"memory_id", "attribute", "event", "time"}
    assert rows[1]["memory_id"] is None
    assert rows[1]["attribute"] is None
    assert rows[1]["event"] == "profile_candidate_rejected"

    # Existing non-profile audit event schema preserved
    assert rows[2]["event"] == "tool_step"
    assert "timestamp_utc" in rows[2]
    assert rows[2]["tool"] == "list_dir"

