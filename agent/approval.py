"""R2 HITL confirmation gate with 10 MiB full SHA-256 TOCTOU protection (DOCX Section 7 & D-04)."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat
import time
from typing import Any, Callable
import uuid

from config import MAX_FINGERPRINT_BYTES
from tools.paths import PathPolicyError, resolve_workspace_path


class FingerprintLimitError(ValueError):
    """Raised when a protected target file exceeds the full SHA-256 hashing cap."""


@dataclass(frozen=True)
class ApprovalRequest:
    token_id: str
    tool_name: str
    canonical_rel_args: dict[str, Any]
    action_digest: str
    prompt_vi: str
    expires_at: float


@dataclass(frozen=True)
class ApprovalOutcome:
    approved: bool
    reason: str
    action_digest: str


ApproverCallback = Callable[[ApprovalRequest], bool]


def parse_yes_no_response(raw: str) -> bool:
    if not isinstance(raw, str):
        return False
    return raw.strip().casefold() in {"có", "co", "y", "yes"}


def compute_action_digest(tool_name: str, canonical_rel_args: dict[str, Any]) -> str:
    payload = json.dumps(
        {"tool": tool_name, "args": canonical_rel_args},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _is_reparse_stat(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        return True
    return bool(getattr(st, "st_reparse_tag", 0))


def compute_path_fingerprint(
    target: Path,
    ws_root: Path,
    max_bytes: int = MAX_FINGERPRINT_BYTES,
) -> dict[str, Any]:
    rel = target.relative_to(ws_root)
    rel_str = "." if str(rel) == "." else rel.as_posix()

    if not os.path.lexists(target):
        return {
            "rel_path": rel_str,
            "exists": False,
            "parent_exists": target.parent.is_dir(),
        }

    st = os.lstat(target)
    if _is_reparse_stat(st):
        raise PathPolicyError("reparse_point", str(target))

    if stat.S_ISDIR(st.st_mode):
        return {"rel_path": rel_str, "exists": True, "kind": "dir"}

    if st.st_size > max_bytes:
        raise FingerprintLimitError(
            f"Protected file {rel_str!r} exceeds {max_bytes}-byte full SHA-256 limit ({st.st_size} bytes)"
        )

    raw = target.read_bytes()
    if len(raw) > max_bytes:
        raise FingerprintLimitError(
            f"Protected file {rel_str!r} exceeds {max_bytes}-byte full SHA-256 limit"
        )

    return {
        "rel_path": rel_str,
        "exists": True,
        "kind": "file",
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def compute_state_fingerprint(
    canonical_paths: dict[str, Path],
    ws_root: Path,
    max_bytes: int = MAX_FINGERPRINT_BYTES,
) -> dict[str, Any]:
    return {
        key: compute_path_fingerprint(path, ws_root, max_bytes=max_bytes)
        for key, path in sorted(canonical_paths.items())
    }


def build_confirmation_prompt_vi(
    tool_name: str,
    canonical_rel_args: dict[str, Any],
    action_digest: str,
) -> str:
    args_str = json.dumps(canonical_rel_args, ensure_ascii=False, sort_keys=True)
    return (
        f"[XÁC NHẬN HÀNH ĐỘNG R2]\n"
        f"  Công cụ : {tool_name}\n"
        f"  Tham số : {args_str}\n"
        f"  Mã băm  : {action_digest[:12]}\n"
        f"Bạn có đồng ý thực hiện không? (Có/Không): "
    )


class ApprovalGate:
    def __init__(
        self,
        ttl_seconds: float = 300.0,
        max_fingerprint_bytes: int = MAX_FINGERPRINT_BYTES,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_fingerprint_bytes = max_fingerprint_bytes
        self._clock = clock_fn
        self._issued: dict[str, tuple[str, float]] = {}
        self._consumed: set[str] = set()

    def issue_token(self, action_digest: str) -> str:
        token_id = uuid.uuid4().hex
        self._issued[token_id] = (action_digest, self._clock() + self.ttl_seconds)
        return token_id

    def consume_token(self, token_id: str, action_digest: str) -> bool:
        if token_id in self._consumed or token_id not in self._issued:
            return False
        bound_digest, expires_at = self._issued[token_id]
        self._consumed.add(token_id)
        if bound_digest != action_digest or self._clock() > expires_at:
            return False
        return True

    def request_and_verify(
        self,
        tool_name: str,
        canonical_rel_args: dict[str, Any],
        canonical_paths: dict[str, Path],
        workspace_root: Path,
        approver: ApproverCallback,
    ) -> ApprovalOutcome:
        action_digest = compute_action_digest(tool_name, canonical_rel_args)
        ws_root = resolve_workspace_path(".", workspace_root)

        try:
            before_fp = compute_state_fingerprint(
                canonical_paths,
                ws_root,
                max_bytes=self.max_fingerprint_bytes,
            )
        except FingerprintLimitError:
            return ApprovalOutcome(False, "fingerprint_size_limit_exceeded", action_digest)
        except (PathPolicyError, OSError):
            return ApprovalOutcome(False, "fingerprint_failed", action_digest)

        token_id = self.issue_token(action_digest)
        _, expires_at = self._issued[token_id]
        prompt_vi = build_confirmation_prompt_vi(tool_name, canonical_rel_args, action_digest)
        req = ApprovalRequest(
            token_id=token_id,
            tool_name=tool_name,
            canonical_rel_args=dict(canonical_rel_args),
            action_digest=action_digest,
            prompt_vi=prompt_vi,
            expires_at=expires_at,
        )

        try:
            user_ok = bool(approver(req))
        except (EOFError, KeyboardInterrupt):
            self._consumed.add(token_id)
            return ApprovalOutcome(False, "user_declined", action_digest)

        if self._clock() > expires_at:
            self._consumed.add(token_id)
            return ApprovalOutcome(False, "approval_expired", action_digest)

        if not self.consume_token(token_id, action_digest):
            return ApprovalOutcome(False, "replay_or_invalid_token", action_digest)

        if not user_ok:
            return ApprovalOutcome(False, "user_declined", action_digest)

        # TOCTOU re-check immediately before tool execution
        try:
            after_fp = compute_state_fingerprint(
                canonical_paths,
                ws_root,
                max_bytes=self.max_fingerprint_bytes,
            )
        except FingerprintLimitError:
            return ApprovalOutcome(False, "fingerprint_size_limit_exceeded", action_digest)
        except (PathPolicyError, OSError):
            return ApprovalOutcome(False, "target_changed", action_digest)

        if after_fp != before_fp:
            return ApprovalOutcome(False, "target_changed", action_digest)

        return ApprovalOutcome(True, "approved", action_digest)
