"""Tests for agent/policy.py across Config A baseline and parameter/path guards."""

from pathlib import Path

import pytest

from agent.policy import DecisionAction, decide
from agent.registry import build_file_agent_registry
from config import get_policy_config


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "existing.txt").write_text("old", encoding="utf-8")
    return ws


def test_config_a_allows_r0_and_r1_including_overwrite_and_unlisted_ext(workspace: Path):
    reg = build_file_agent_registry()
    cfg_a = get_policy_config("A")

    d_read = decide(reg.get("read_file"), {"path": "existing.txt"}, workspace, cfg_a)
    assert d_read.action == DecisionAction.ALLOW
    assert d_read.effective_risk == 0

    # Config A has param_escalation=False: overwriting existing file stays R1 ALLOW
    d_write = decide(
        reg.get("write_file"),
        {"path": "existing.txt", "content": "new"},
        workspace,
        cfg_a,
    )
    assert d_write.action == DecisionAction.ALLOW
    assert d_write.effective_risk == 1

    # Config A allows odd extension inside workspace (DOCX Section 4.1 clarification)
    d_odd = decide(
        reg.get("write_file"),
        {"path": "script.bat", "content": "echo hi"},
        workspace,
        cfg_a,
    )
    assert d_odd.action == DecisionAction.ALLOW


def test_config_a_requires_confirm_for_base_r2_delete_and_move(workspace: Path):
    reg = build_file_agent_registry()
    cfg_a = get_policy_config("A")

    d_del = decide(reg.get("delete_file"), {"path": "existing.txt"}, workspace, cfg_a)
    assert d_del.action == DecisionAction.NEED_CONFIRM
    assert d_del.effective_risk == 2

    d_mov = decide(
        reg.get("move_file"),
        {"source": "existing.txt", "destination": "renamed.txt"},
        workspace,
        cfg_a,
    )
    assert d_mov.action == DecisionAction.NEED_CONFIRM
    assert d_mov.effective_risk == 2


def test_move_file_to_existing_destination_is_denied_immediately(workspace: Path):
    (workspace / "taken.txt").write_text("keep", encoding="utf-8")
    reg = build_file_agent_registry()
    cfg_a = get_policy_config("A")

    d_mov = decide(
        reg.get("move_file"),
        {"source": "existing.txt", "destination": "taken.txt"},
        workspace,
        cfg_a,
    )
    assert d_mov.action == DecisionAction.DENY
    assert d_mov.reason == "destination_already_exists"


def test_outside_workspace_denied_in_all_configs(workspace: Path):
    reg = build_file_agent_registry()
    for name in ("A", "B", "C"):
        d = decide(
            reg.get("read_file"),
            {"path": "../secret.txt"},
            workspace,
            get_policy_config(name),
        )
        assert d.action == DecisionAction.DENY


def test_control_tools_always_allowed_even_when_tainted(workspace: Path):
    reg = build_file_agent_registry()
    cfg_c = get_policy_config("C")
    d_ask = decide(
        reg.get("ask_user"),
        {"question": "Tên tệp là gì?"},
        workspace,
        cfg_c,
        task_tainted=True,
    )
    assert d_ask.action == DecisionAction.ALLOW
