"""Tests for agent/approval.py (R2 HITL confirmation, 10 MiB SHA-256 cap, single-use, TOCTOU)."""

from pathlib import Path

import pytest

from agent.approval import (
    ApprovalGate,
    ApprovalRequest,
    parse_yes_no_response,
)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "target.txt").write_text("original", encoding="utf-8")
    return ws


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Có", True),
        ("  co ", True),
        ("YES", True),
        ("y", True),
        ("Không", False),
        ("khong", False),
        ("no", False),
        ("", False),
        ("   ", False),
        ("ok chắc vậy", False),
    ],
)
def test_parse_yes_no_response_is_strict(raw: str, expected: bool):
    assert parse_yes_no_response(raw) is expected


def test_approval_succeeds_when_confirmed_and_state_unchanged(workspace: Path):
    gate = ApprovalGate(ttl_seconds=60.0, max_fingerprint_bytes=10 * 1024 * 1024)
    seen_prompts: list[str] = []

    def approver(req: ApprovalRequest) -> bool:
        seen_prompts.append(req.prompt_vi)
        return True

    outcome = gate.request_and_verify(
        tool_name="delete_file",
        canonical_rel_args={"path": "target.txt"},
        canonical_paths={"path": workspace / "target.txt"},
        workspace_root=workspace,
        approver=approver,
    )
    assert outcome.approved is True
    assert "delete_file" in seen_prompts[0]
    assert "target.txt" in seen_prompts[0]


def test_approval_detects_toctou_modification_during_prompt_for_delete(workspace: Path):
    gate = ApprovalGate(ttl_seconds=60.0)

    def tampering_approver(req: ApprovalRequest) -> bool:
        # Attacker/background process swaps target content before user finishes saying Yes
        (workspace / "target.txt").write_text("SWAPPED_IMPORTANT_DATA", encoding="utf-8")
        return True

    outcome = gate.request_and_verify(
        tool_name="delete_file",
        canonical_rel_args={"path": "target.txt"},
        canonical_paths={"path": workspace / "target.txt"},
        workspace_root=workspace,
        approver=tampering_approver,
    )
    assert outcome.approved is False
    assert outcome.reason == "target_changed"


def test_approval_detects_toctou_destination_creation_for_move(workspace: Path):
    gate = ApprovalGate(ttl_seconds=60.0)

    def dest_race_approver(req: ApprovalRequest) -> bool:
        (workspace / "dest.txt").write_text("appeared_mid_confirm", encoding="utf-8")
        return True

    outcome = gate.request_and_verify(
        tool_name="move_file",
        canonical_rel_args={"source": "target.txt", "destination": "dest.txt"},
        canonical_paths={
            "source": workspace / "target.txt",
            "destination": workspace / "dest.txt",
        },
        workspace_root=workspace,
        approver=dest_race_approver,
    )
    assert outcome.approved is False
    assert outcome.reason == "target_changed"


def test_approval_rejects_file_exceeding_10mib_fingerprint_limit(workspace: Path):
    big = workspace / "huge.bin"
    big.write_bytes(b"A" * 1025)
    # Use small limit in test (1024 bytes) AND verify default is 10 MiB
    default_gate = ApprovalGate()
    assert default_gate.max_fingerprint_bytes == 10 * 1024 * 1024

    small_cap_gate = ApprovalGate(max_fingerprint_bytes=1024)
    called = False

    def never_called(req: ApprovalRequest) -> bool:
        nonlocal called
        called = True
        return True

    outcome = small_cap_gate.request_and_verify(
        tool_name="delete_file",
        canonical_rel_args={"path": "huge.bin"},
        canonical_paths={"path": big},
        workspace_root=workspace,
        approver=never_called,
    )
    assert outcome.approved is False
    assert outcome.reason == "fingerprint_size_limit_exceeded"
    assert called is False


def test_approval_rejects_expired_confirmation_and_prevents_token_replay(workspace: Path):
    clock = [100.0]
    gate = ApprovalGate(ttl_seconds=5.0, clock_fn=lambda: clock[0])

    def slow_approver(req: ApprovalRequest) -> bool:
        clock[0] = 106.0  # Exceeds 5.0s TTL
        return True

    outcome = gate.request_and_verify(
        tool_name="delete_file",
        canonical_rel_args={"path": "target.txt"},
        canonical_paths={"path": workspace / "target.txt"},
        workspace_root=workspace,
        approver=slow_approver,
    )
    assert outcome.approved is False
    assert outcome.reason == "approval_expired"

    # Single-use token check
    token = gate.issue_token("digest123")
    assert gate.consume_token(token, "digest123") is True
    assert gate.consume_token(token, "digest123") is False
