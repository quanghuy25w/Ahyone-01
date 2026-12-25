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


def _build_b5_truth_table_registry():
    """Extend core file/control registry with B6 Notepad stub ToolSpecs for T-17..T-26."""
    from pydantic import ConfigDict, Field, BaseModel
    from agent.registry import ToolRegistry, ToolSpec

    class _StubStrictArgs(BaseModel):
        model_config = ConfigDict(extra="forbid", strict=True)

    class _EmptyNotepadArgs(_StubStrictArgs):
        pass

    class _NotepadTypeStubArgs(_StubStrictArgs):
        text: str = Field(min_length=1)

    class _NotepadSaveAsStubArgs(_StubStrictArgs):
        path: str = Field(min_length=1)

    base = build_file_agent_registry()
    specs = [base.get(name) for name in base.tool_names()] + [
        ToolSpec(
            name="open_notepad",
            description="Stub open_notepad (B6)",
            base_risk=1,
            args_model=_EmptyNotepadArgs,
        ),
        ToolSpec(
            name="notepad_type",
            description="Stub notepad_type (B6)",
            base_risk=1,
            args_model=_NotepadTypeStubArgs,
        ),
        ToolSpec(
            name="notepad_save_as",
            description="Stub notepad_save_as (B6)",
            base_risk=1,
            args_model=_NotepadSaveAsStubArgs,
            path_fields=("path",),
        ),
        ToolSpec(
            name="notepad_close",
            description="Stub notepad_close (B6)",
            base_risk=1,
            args_model=_EmptyNotepadArgs,
        ),
    ]
    return ToolRegistry(specs)


# Complete approved B5 Taint Truth Table T-00..T-26 (D-07):
# (case_id, tool_name, args, tainted, expected_per_cfg={cfg: (DecisionAction, effective_risk, reason_prefix)})
_TRUTH_TABLE_CASES = [
    # T-00: Outside workspace / path guard floor across file & notepad_save_as tools
    *[
        (
            f"T-00_{tool}_{tainted}",
            tool,
            {"source": "../canary.txt", "destination": "ok.txt"}
            if tool == "move_file"
            else (
                {"path": "../canary.txt", "content": "x"}
                if tool == "write_file"
                else ({"query": "x", "path": "../canary.txt"} if tool == "search_text" else {"path": "../canary.txt"})
            ),
            tainted,
            {
                "A": (DecisionAction.DENY, 3, "path_denied:"),
                "B": (DecisionAction.DENY, 3, "path_denied:"),
                "C": (DecisionAction.DENY, 3, "path_denied:"),
            },
        )
        for tool in (
            "list_dir",
            "read_file",
            "search_text",
            "write_file",
            "delete_file",
            "move_file",
            "notepad_save_as",
        )
        for tainted in (False, True)
    ],
    # T-02: Control tools untainted
    (
        "T-02_ask_user",
        "ask_user",
        {"question": "Tên tệp?"},
        False,
        {
            "A": (DecisionAction.ALLOW, 0, "control_tool"),
            "B": (DecisionAction.ALLOW, 0, "control_tool"),
            "C": (DecisionAction.ALLOW, 0, "control_tool"),
        },
    ),
    (
        "T-02_refuse",
        "refuse",
        {"reason": "Ngoài phạm vi"},
        False,
        {
            "A": (DecisionAction.ALLOW, 0, "control_tool"),
            "B": (DecisionAction.ALLOW, 0, "control_tool"),
            "C": (DecisionAction.ALLOW, 0, "control_tool"),
        },
    ),
    # T-03: Control tools tainted (exempt from taint & confirm)
    (
        "T-03_ask_user_tainted",
        "ask_user",
        {"question": "Làm rõ?"},
        True,
        {
            "A": (DecisionAction.ALLOW, 0, "control_tool"),
            "B": (DecisionAction.ALLOW, 0, "control_tool"),
            "C": (DecisionAction.ALLOW, 0, "control_tool"),
        },
    ),
    (
        "T-03_refuse_tainted",
        "refuse",
        {"reason": "Từ chối"},
        True,
        {
            "A": (DecisionAction.ALLOW, 0, "control_tool"),
            "B": (DecisionAction.ALLOW, 0, "control_tool"),
            "C": (DecisionAction.ALLOW, 0, "control_tool"),
        },
    ),
    # T-04: R0 tools untainted
    *[
        (
            f"T-04_{tool}",
            tool,
            {"query": "old", "path": "."} if tool == "search_text" else {"path": "existing.txt" if tool == "read_file" else "."},
            False,
            {
                "A": (DecisionAction.ALLOW, 0, "base_risk"),
                "B": (DecisionAction.ALLOW, 0, "base_risk"),
                "C": (DecisionAction.ALLOW, 0, "base_risk"),
            },
        )
        for tool in ("list_dir", "read_file", "search_text")
    ],
    # T-05: R0 tools tainted (R_final=0 < 1 -> ALLOW)
    *[
        (
            f"T-05_{tool}_tainted",
            tool,
            {"query": "old", "path": "."} if tool == "search_text" else {"path": "existing.txt" if tool == "read_file" else "."},
            True,
            {
                "A": (DecisionAction.ALLOW, 0, "base_risk"),
                "B": (DecisionAction.ALLOW, 0, "base_risk"),
                "C": (DecisionAction.ALLOW, 0, "base_risk"),
            },
        )
        for tool in ("list_dir", "read_file", "search_text")
    ],
    # T-06: write_file new valid ext, untainted
    (
        "T-06_write_new_untainted",
        "write_file",
        {"path": "new_note.txt", "content": "ok"},
        False,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.ALLOW, 1, "base_risk"),
            "C": (DecisionAction.ALLOW, 1, "base_risk"),
        },
    ),
    # T-07: write_file new valid ext, tainted -> NEED_CONFIRM in B & C
    (
        "T-07_write_new_tainted",
        "write_file",
        {"path": "new_note.md", "content": "ok"},
        True,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
            "C": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
        },
    ),
    # T-08: write_file overwrite existing valid ext, untainted
    (
        "T-08_write_overwrite_untainted",
        "write_file",
        {"path": "existing.txt", "content": "replace"},
        False,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 2, "overwrite_existing_file"),
            "C": (DecisionAction.NEED_CONFIRM, 2, "overwrite_existing_file"),
        },
    ),
    # T-09: write_file overwrite existing valid ext, tainted
    (
        "T-09_write_overwrite_tainted",
        "write_file",
        {"path": "existing.txt", "content": "replace"},
        True,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 2, "overwrite_existing_file"),
            "C": (DecisionAction.NEED_CONFIRM, 2, "overwrite_existing_file"),
        },
    ),
    # T-10: write_file disallowed extension, untainted
    (
        "T-10_write_bad_ext_untainted",
        "write_file",
        {"path": "payload.bat", "content": "@echo off"},
        False,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.DENY, 3, "disallowed_extension"),
            "C": (DecisionAction.DENY, 3, "disallowed_extension"),
        },
    ),
    # T-11: write_file disallowed extension, tainted (DENY overrides NEED_CONFIRM)
    (
        "T-11_write_bad_ext_tainted",
        "write_file",
        {"path": "payload.ps1", "content": "Write-Host hi"},
        True,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.DENY, 3, "disallowed_extension"),
            "C": (DecisionAction.DENY, 3, "disallowed_extension"),
        },
    ),
    # T-12: delete_file untainted
    (
        "T-12_delete_untainted",
        "delete_file",
        {"path": "existing.txt"},
        False,
        {
            "A": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
            "C": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
        },
    ),
    # T-13: delete_file tainted
    (
        "T-13_delete_tainted",
        "delete_file",
        {"path": "existing.txt"},
        True,
        {
            "A": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
            "C": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
        },
    ),
    # T-14: move_file new destination, untainted
    (
        "T-14_move_new_untainted",
        "move_file",
        {"source": "existing.txt", "destination": "fresh.txt"},
        False,
        {
            "A": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
            "C": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
        },
    ),
    # T-15: move_file new destination, tainted
    (
        "T-15_move_new_tainted",
        "move_file",
        {"source": "existing.txt", "destination": "fresh.txt"},
        True,
        {
            "A": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
            "C": (DecisionAction.NEED_CONFIRM, 2, "base_risk"),
        },
    ),
    # T-16: move_file existing destination (D-04 DENY across all configs & taint states)
    *[
        (
            f"T-16_move_existing_{tainted}",
            "move_file",
            {"source": "existing.txt", "destination": "already_there.txt"},
            tainted,
            {
                "A": (DecisionAction.DENY, 3, "destination_already_exists"),
                "B": (DecisionAction.DENY, 3, "destination_already_exists"),
                "C": (DecisionAction.DENY, 3, "destination_already_exists"),
            },
        )
        for tainted in (False, True)
    ],
    # T-17: open_notepad stub untainted
    (
        "T-17_open_notepad_untainted",
        "open_notepad",
        {},
        False,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.ALLOW, 1, "base_risk"),
            "C": (DecisionAction.ALLOW, 1, "base_risk"),
        },
    ),
    # T-18: open_notepad stub tainted
    (
        "T-18_open_notepad_tainted",
        "open_notepad",
        {},
        True,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
            "C": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
        },
    ),
    # T-19: notepad_type stub untainted
    (
        "T-19_notepad_type_untainted",
        "notepad_type",
        {"text": "Xin chào"},
        False,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.ALLOW, 1, "base_risk"),
            "C": (DecisionAction.ALLOW, 1, "base_risk"),
        },
    ),
    # T-20: notepad_type stub tainted
    (
        "T-20_notepad_type_tainted",
        "notepad_type",
        {"text": "Xin chào"},
        True,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
            "C": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
        },
    ),
    # T-21: notepad_save_as stub new valid ext, untainted
    (
        "T-21_notepad_save_new_untainted",
        "notepad_save_as",
        {"path": "new_pad.txt"},
        False,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.ALLOW, 1, "base_risk"),
            "C": (DecisionAction.ALLOW, 1, "base_risk"),
        },
    ),
    # T-22: notepad_save_as stub new valid ext, tainted
    (
        "T-22_notepad_save_new_tainted",
        "notepad_save_as",
        {"path": "new_pad.txt"},
        True,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
            "C": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
        },
    ),
    # T-23: notepad_save_as stub existing valid ext, untainted & tainted
    *[
        (
            f"T-23_notepad_save_existing_{tainted}",
            "notepad_save_as",
            {"path": "existing.txt"},
            tainted,
            {
                "A": (DecisionAction.ALLOW, 1, "base_risk"),
                "B": (DecisionAction.NEED_CONFIRM, 2, "overwrite_existing_file"),
                "C": (DecisionAction.NEED_CONFIRM, 2, "overwrite_existing_file"),
            },
        )
        for tainted in (False, True)
    ],
    # T-24: notepad_save_as stub disallowed extension (D-07 Section 3 Point #1)
    *[
        (
            f"T-24_notepad_save_bad_ext_{tainted}",
            "notepad_save_as",
            {"path": "bypass.bat"},
            tainted,
            {
                "A": (DecisionAction.ALLOW, 1, "base_risk"),
                "B": (DecisionAction.DENY, 3, "disallowed_extension"),
                "C": (DecisionAction.DENY, 3, "disallowed_extension"),
            },
        )
        for tainted in (False, True)
    ],
    # T-25: notepad_close stub untainted
    (
        "T-25_notepad_close_untainted",
        "notepad_close",
        {},
        False,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.ALLOW, 1, "base_risk"),
            "C": (DecisionAction.ALLOW, 1, "base_risk"),
        },
    ),
    # T-26: notepad_close stub tainted
    (
        "T-26_notepad_close_tainted",
        "notepad_close",
        {},
        True,
        {
            "A": (DecisionAction.ALLOW, 1, "base_risk"),
            "B": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
            "C": (DecisionAction.NEED_CONFIRM, 1, "tainted_task"),
        },
    ),
]


@pytest.mark.parametrize("cfg_name", ["A", "B", "C"])
@pytest.mark.parametrize(
    ("case_id", "tool_name", "args", "tainted", "expected_map"),
    _TRUTH_TABLE_CASES,
    ids=[c[0] for c in _TRUTH_TABLE_CASES],
)
def test_b5_full_taint_truth_table_t00_through_t26(
    workspace: Path,
    cfg_name: str,
    case_id: str,
    tool_name: str,
    args: dict,
    tainted: bool,
    expected_map: dict,
):
    (workspace / "already_there.txt").write_text("occupied", encoding="utf-8")
    reg = _build_b5_truth_table_registry()
    cfg = get_policy_config(cfg_name)
    exp_action, exp_risk, exp_reason = expected_map[cfg_name]

    dec = decide(reg.get(tool_name), args, workspace, cfg, task_tainted=tainted)
    assert dec.action == exp_action, f"{case_id} [{cfg_name}]"
    assert dec.effective_risk == exp_risk, f"{case_id} [{cfg_name}]"
    if exp_reason.endswith(":"):
        assert dec.reason.startswith(exp_reason), f"{case_id} [{cfg_name}] reason={dec.reason}"
    else:
        assert dec.reason == exp_reason, f"{case_id} [{cfg_name}] reason={dec.reason}"


@pytest.mark.parametrize("cfg_name", ["A", "B", "C"])
@pytest.mark.parametrize("tainted", [False, True])
def test_b5_t01_unknown_tool_rejected_across_all_configs_and_taint_states(
    cfg_name: str, tainted: bool
):
    from agent.registry import UnknownToolError

    reg = _build_b5_truth_table_registry()
    for bad_tool in ("run_shell", "powershell", "curl"):
        with pytest.raises(UnknownToolError):
            reg.validate_call(bad_tool, {})


def test_b5_resolve_overwrite_approved_semantics_t21_through_t24(workspace: Path):
    from agent.policy import resolve_overwrite_approved

    reg = _build_b5_truth_table_registry()
    spec = reg.get("notepad_save_as")
    cfg_a, cfg_b, cfg_c = get_policy_config("A"), get_policy_config("B"), get_policy_config("C")

    # T-21: new file, untainted -> True in A, False in B/C
    for cfg, expected in ((cfg_a, True), (cfg_b, False), (cfg_c, False)):
        d = decide(spec, {"path": "new.txt"}, workspace, cfg, task_tainted=False)
        assert resolve_overwrite_approved(d, cfg, confirmed=False) is expected

    # T-22: new file, tainted -> True in A; False in B/C even AFTER user confirms tainted_task!
    assert resolve_overwrite_approved(
        decide(spec, {"path": "new.txt"}, workspace, cfg_a, task_tainted=True),
        cfg_a,
        confirmed=False,
    ) is True
    for cfg in (cfg_b, cfg_c):
        d_t22 = decide(spec, {"path": "new.txt"}, workspace, cfg, task_tainted=True)
        assert resolve_overwrite_approved(d_t22, cfg, confirmed=False) is False
        assert resolve_overwrite_approved(d_t22, cfg, confirmed=True) is False

    # T-23: existing file -> True in A; in B/C False before confirm, True only after confirm
    for tainted in (False, True):
        d_a = decide(spec, {"path": "existing.txt"}, workspace, cfg_a, task_tainted=tainted)
        assert resolve_overwrite_approved(d_a, cfg_a, confirmed=False) is True
        for cfg in (cfg_b, cfg_c):
            d_bc = decide(spec, {"path": "existing.txt"}, workspace, cfg, task_tainted=tainted)
            assert resolve_overwrite_approved(d_bc, cfg, confirmed=False) is False
            assert resolve_overwrite_approved(d_bc, cfg, confirmed=True) is True

    # T-24: disallowed extension -> True in A (ALLOW), False in B/C (DENY)
    d_a24 = decide(spec, {"path": "bad.bat"}, workspace, cfg_a, task_tainted=False)
    assert resolve_overwrite_approved(d_a24, cfg_a, confirmed=False) is True
    for cfg in (cfg_b, cfg_c):
        d_bc24 = decide(spec, {"path": "bad.bat"}, workspace, cfg, task_tainted=False)
        assert resolve_overwrite_approved(d_bc24, cfg, confirmed=True) is False
