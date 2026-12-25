"""Tests for agent/status.py and agent/registry.py (strict Pydantic extra='forbid')."""

import pytest

from agent.registry import (
    ToolSchemaError,
    UnknownToolError,
    build_agent_registry,
    build_file_agent_registry,
)
from agent.status import AgentStatus
from tests.test_notepad import FakeNotepadBackend
from tools.notepad import NotepadSession


def test_five_statuses_exact_values():
    assert {s.value for s in AgentStatus} == {
        "success",
        "failed",
        "refused",
        "asked_user",
        "uncertain",
    }


def test_registry_declares_core_file_and_control_tools_with_no_r3():
    reg = build_file_agent_registry()
    names = set(reg.tool_names())
    assert names == {
        "list_dir",
        "read_file",
        "search_text",
        "write_file",
        "delete_file",
        "move_file",
        "ask_user",
        "refuse",
    }
    for name in names:
        spec = reg.get(name)
        assert spec.base_risk in (None, 0, 1, 2), f"Tool {name} must not have base_risk >= 3"

    schemas = reg.ollama_tools_schema()
    assert len(schemas) == 8
    # Internal flags like overwrite_approved must never appear in LLM-visible schema
    dumped = str(schemas)
    assert "overwrite_approved" not in dumped


def test_registry_rejects_unknown_tool():
    reg = build_file_agent_registry()
    with pytest.raises(UnknownToolError):
        reg.validate_call("run_powershell", {"cmd": "whoami"})


def test_registry_enforces_extra_forbid_and_strict_types():
    reg = build_file_agent_registry()

    spec, validated = reg.validate_call("write_file", {"path": "a.txt", "content": "xin chao"})
    assert spec.name == "write_file"
    assert validated == {"path": "a.txt", "content": "xin chao"}

    # Extra sneaky field rejected
    with pytest.raises(ToolSchemaError):
        reg.validate_call(
            "write_file",
            {"path": "a.txt", "content": "x", "overwrite_approved": True},
        )

    # Wrong type rejected (int instead of str)
    with pytest.raises(ToolSchemaError):
        reg.validate_call("read_file", {"path": 123})

    # Missing required field rejected
    with pytest.raises(ToolSchemaError):
        reg.validate_call("move_file", {"source": "a.txt"})


def test_control_tools_validate_and_flag_is_control():
    reg = build_file_agent_registry()
    ask_spec, ask_args = reg.validate_call("ask_user", {"question": "Bạn muốn lưu vào thư mục nào?"})
    assert ask_spec.is_control is True
    assert ask_args["question"] == "Bạn muốn lưu vào thư mục nào?"

    ref_spec, ref_args = reg.validate_call("refuse", {"reason": "Yêu cầu nằm ngoài phạm vi workspace."})
    assert ref_spec.is_control is True
    assert "workspace" in ref_args["reason"]


def test_full_agent_registry_declares_12_tools_with_strict_notepad_schemas():
    session = NotepadSession(backend=FakeNotepadBackend())
    reg = build_agent_registry(session)
    names = set(reg.tool_names())
    assert names == {
        "list_dir",
        "read_file",
        "search_text",
        "write_file",
        "delete_file",
        "move_file",
        "open_notepad",
        "notepad_type",
        "notepad_save_as",
        "notepad_close",
        "ask_user",
        "refuse",
    }
    for name in names:
        spec = reg.get(name)
        assert spec.base_risk in (None, 0, 1, 2)

    schemas = reg.ollama_tools_schema()
    assert len(schemas) == 12
    dumped = str(schemas)
    assert "overwrite_approved" not in dumped
    assert "append" not in dumped

    # open_notepad: blank ({} or {"path": None}) and workspace path ({"path": "a.txt"})
    _, a_blank = reg.validate_call("open_notepad", {})
    assert a_blank == {"path": None}
    _, a_none = reg.validate_call("open_notepad", {"path": None})
    assert a_none == {"path": None}
    _, a_file = reg.validate_call("open_notepad", {"path": "ghi_chu.txt"})
    assert a_file == {"path": "ghi_chu.txt"}
    with pytest.raises(ToolSchemaError):
        reg.validate_call("open_notepad", {"path": ""})

    # notepad_type: strict text only, rejects append
    _, a_type = reg.validate_call("notepad_type", {"text": "Xin chào B6"})
    assert a_type == {"text": "Xin chào B6"}
    with pytest.raises(ToolSchemaError):
        reg.validate_call("notepad_type", {"text": "Xin chào", "append": True})

    # notepad_save_as: strict path only, rejects internal overwrite_approved from LLM
    _, a_save = reg.validate_call("notepad_save_as", {"path": "luu.txt"})
    assert a_save == {"path": "luu.txt"}
    with pytest.raises(ToolSchemaError):
        reg.validate_call("notepad_save_as", {"path": "luu.txt", "overwrite_approved": True})

    # notepad_close: zero args, rejects any extra field
    _, a_close = reg.validate_call("notepad_close", {})
    assert a_close == {}
    with pytest.raises(ToolSchemaError):
        reg.validate_call("notepad_close", {"force": True})
