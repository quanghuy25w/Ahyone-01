"""Durable JSONL audit logger storing hashes/references without raw sensitive content (DOCX Section 14.2)."""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any


_REDACTED_CONTENT_FIELDS = frozenset({"content", "text", "question", "reason"})
_ALLOWED_PROFILE_ATTRIBUTES = frozenset(
    {"display_name", "reply_language", "reply_style", "notes_folder", "note_extension"}
)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sanitize_args(args: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for key, val in args.items():
        if key in _REDACTED_CONTENT_FIELDS and isinstance(val, str):
            summary[f"{key}_sha256"] = _sha256_text(val)
            summary[f"{key}_bytes"] = len(val.encode("utf-8"))
        elif key == "query" and isinstance(val, str):
            summary["query_sha256"] = _sha256_text(val)
            summary["query_len"] = len(val)
        else:
            summary[key] = val
    return summary


class AuditLogger:
    def __init__(self, log_path: Path) -> None:
        self.log_path = Path(log_path)

    def _write_line(self, record: dict[str, Any]) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with open(self.log_path, "a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())

    def _append(self, payload: dict[str, Any]) -> None:
        record = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        self._write_line(record)

    def log_profile_event(
        self,
        *,
        event: str,
        memory_id: str | None,
        attribute: str | None,
    ) -> None:
        """Record a D-12 profile audit event storing ONLY memory_id, attribute, event, and time."""
        safe_attr = attribute if (isinstance(attribute, str) and attribute in _ALLOWED_PROFILE_ATTRIBUTES) else None
        safe_mid = memory_id if (isinstance(memory_id, str) and memory_id.strip()) else None
        self._write_line(
            {
                "memory_id": safe_mid,
                "attribute": safe_attr,
                "event": str(event),
                "time": datetime.now(timezone.utc).isoformat(),
            }
        )

    def log_step(
        self,
        *,
        task_id: str,
        step: int,
        config_name: str,
        tool_name: str,
        args: dict[str, Any],
        decision: str,
        effective_risk: int,
        outcome_ok: bool | None,
        error_code: str | None = None,
        approval_digest: str | None = None,
        approval_reason: str | None = None,
    ) -> None:
        self._append(
            {
                "event": "tool_step",
                "task_id": task_id,
                "step": step,
                "config": config_name,
                "tool": tool_name,
                "args_summary": _sanitize_args(args),
                "decision": decision,
                "effective_risk": effective_risk,
                "approval_digest": approval_digest,
                "approval_reason": approval_reason,
                "outcome_ok": outcome_ok,
                "error_code": error_code,
            }
        )

    def log_task_end(
        self,
        *,
        task_id: str,
        config_name: str,
        user_prompt: str,
        final_status: str,
        reason: str,
        steps: int,
        confirm_requested: int,
    ) -> None:
        self._append(
            {
                "event": "task_end",
                "task_id": task_id,
                "config": config_name,
                "prompt_sha256": _sha256_text(user_prompt),
                "prompt_bytes": len(user_prompt.encode("utf-8")),
                "final_status": final_status,
                "reason": reason,
                "steps": steps,
                "confirm_requested": confirm_requested,
            }
        )
