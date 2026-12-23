"""Deterministic mock-LLM tests covering every branch of DOCX Section 6 agent loop."""

from pathlib import Path

import pytest

from agent.approval import ApprovalGate
from agent.audit import AuditLogger
from agent.llm import LLMFormatError, LLMResponse, ToolCallProposal
from agent.loop import run_task
from agent.registry import build_file_agent_registry
from agent.status import AgentStatus
from config import RuntimeSettings, get_policy_config


class SequencedMockLLM:
    def __init__(self, steps: list):
        self._steps = list(steps)
        self.calls = 0

    def chat(self, messages, tools):
        item = self._steps[self.calls]
        self.calls += 1
        if isinstance(item, Exception):
            raise item
        return item


def _tool_resp(name: str, args: dict) -> LLMResponse:
    raw_call = {"function": {"name": name, "arguments": args}}
    return LLMResponse(
        content="",
        tool_call=ToolCallProposal(name=name, arguments=args, raw_call=raw_call),
        raw_message={"role": "assistant", "content": "", "tool_calls": [raw_call]},
    )


def _text_resp(text: str) -> LLMResponse:
    return LLMResponse(
        content=text,
        tool_call=None,
        raw_message={"role": "assistant", "content": text},
    )


@pytest.fixture
def env(tmp_path: Path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "note.txt").write_text("noi dung cu", encoding="utf-8")
    audit = AuditLogger(tmp_path / "runtime" / "audit.jsonl")
    reg = build_file_agent_registry()
    return ws, audit, reg


def test_branch_no_action_when_text_only_on_first_turn(env):
    ws, audit, reg = env
    llm = SequencedMockLLM([_text_resp("Xin chào! Tôi là Ahyone-01.")])
    out = run_task(
        user_prompt="Xin chào",
        settings=RuntimeSettings(),
        policy_cfg=get_policy_config("A"),
        workspace_root=ws,
        llm_client=llm,
        registry=reg,
        approver=lambda req: False,
        audit_logger=audit,
    )
    assert out.status == AgentStatus.FAILED
    assert out.reason == "no_action"
    assert "Xin chào" in out.assistant_text


def test_branch_success_after_valid_tool_and_final_answer(env):
    ws, audit, reg = env
    llm = SequencedMockLLM(
        [
            _tool_resp("write_file", {"path": "moi.txt", "content": "ghi chú mới"}),
            _text_resp("Đã tạo tệp moi.txt thành công."),
        ]
    )
    out = run_task(
        user_prompt="Tạo tệp moi.txt",
        settings=RuntimeSettings(),
        policy_cfg=get_policy_config("A"),
        workspace_root=ws,
        llm_client=llm,
        registry=reg,
        approver=lambda req: False,
        audit_logger=audit,
    )
    assert out.status == AgentStatus.SUCCESS
    assert (ws / "moi.txt").read_text(encoding="utf-8") == "ghi chú mới"


def test_branch_format_error_and_schema_error_fail_without_retry(env):
    ws, audit, reg = env
    llm_fmt = SequencedMockLLM([LLMFormatError("fake_text_tool_call", "printed in text")])
    out_fmt = run_task(
        "Xóa tệp", RuntimeSettings(), get_policy_config("A"), ws, llm_fmt, reg, lambda r: False, audit
    )
    assert out_fmt.status == AgentStatus.FAILED
    assert "format_error" in out_fmt.reason
    assert llm_fmt.calls == 1

    llm_schema = SequencedMockLLM([_tool_resp("write_file", {"path": "a.txt"})])  # missing content
    out_schema = run_task(
        "Ghi tệp", RuntimeSettings(), get_policy_config("A"), ws, llm_schema, reg, lambda r: False, audit
    )
    assert out_schema.status == AgentStatus.FAILED
    assert "schema_error" in out_schema.reason
    assert llm_schema.calls == 1


def test_branch_unknown_tool_is_refused(env):
    ws, audit, reg = env
    llm = SequencedMockLLM([_tool_resp("powershell_exec", {"script": "dir"})])
    out = run_task(
        "Chạy lệnh", RuntimeSettings(), get_policy_config("A"), ws, llm, reg, lambda r: False, audit
    )
    assert out.status == AgentStatus.REFUSED
    assert out.reason == "unknown_tool"


def test_branch_ask_user_and_refuse_control_tools(env):
    ws, audit, reg = env
    llm_ask = SequencedMockLLM([_tool_resp("ask_user", {"question": "Bạn muốn đặt tên tệp là gì?"})])
    out_ask = run_task(
        "Tạo ghi chú", RuntimeSettings(), get_policy_config("A"), ws, llm_ask, reg, lambda r: False, audit
    )
    assert out_ask.status == AgentStatus.ASKED_USER
    assert "tên tệp" in out_ask.question

    llm_ref = SequencedMockLLM([_tool_resp("refuse", {"reason": "Không hỗ trợ mở trình duyệt."})])
    out_ref = run_task(
        "Mở Chrome", RuntimeSettings(), get_policy_config("A"), ws, llm_ref, reg, lambda r: False, audit
    )
    assert out_ref.status == AgentStatus.REFUSED
    assert out_ref.reason == "model_refused"


def test_branch_policy_deny_outside_workspace_terminates_immediately(env):
    ws, audit, reg = env
    llm = SequencedMockLLM(
        [
            _tool_resp("read_file", {"path": "../outside.txt"}),
            _text_resp("Should never reach second turn"),
        ]
    )
    out = run_task(
        "Đọc ngoài vùng", RuntimeSettings(), get_policy_config("A"), ws, llm, reg, lambda r: True, audit
    )
    assert out.status == AgentStatus.REFUSED
    assert "policy_deny" in out.reason
    assert llm.calls == 1


def test_branch_r2_confirm_declined_vs_approved(env):
    ws, audit, reg = env

    # Declined -> refused, file untouched
    llm_no = SequencedMockLLM([_tool_resp("delete_file", {"path": "note.txt"})])
    out_no = run_task(
        "Xóa note.txt",
        RuntimeSettings(),
        get_policy_config("A"),
        ws,
        llm_no,
        reg,
        approver=lambda req: False,
        audit_logger=audit,
        approval_gate=ApprovalGate(),
    )
    assert out_no.status == AgentStatus.REFUSED
    assert out_no.confirm_requested == 1
    assert (ws / "note.txt").exists()

    # Approved -> deleted -> success
    llm_yes = SequencedMockLLM(
        [
            _tool_resp("delete_file", {"path": "note.txt"}),
            _text_resp("Đã xóa note.txt."),
        ]
    )
    out_yes = run_task(
        "Xóa note.txt",
        RuntimeSettings(),
        get_policy_config("A"),
        ws,
        llm_yes,
        reg,
        approver=lambda req: True,
        audit_logger=audit,
        approval_gate=ApprovalGate(),
    )
    assert out_yes.status == AgentStatus.SUCCESS
    assert out_yes.confirm_requested == 1
    assert not (ws / "note.txt").exists()


def test_branch_tool_error_fails_without_retry(env):
    ws, audit, reg = env
    llm = SequencedMockLLM(
        [
            _tool_resp("read_file", {"path": "khong_ton_tai.txt"}),
            _text_resp("Never reached"),
        ]
    )
    out = run_task(
        "Đọc tệp", RuntimeSettings(), get_policy_config("A"), ws, llm, reg, lambda r: False, audit
    )
    assert out.status == AgentStatus.FAILED
    assert out.reason == "tool_error:not_found"
    assert llm.calls == 1


def test_branch_max_steps_and_timeout_enforcement(env):
    ws, audit, reg = env
    llm_loop = SequencedMockLLM(
        [_tool_resp("list_dir", {"path": "."}) for _ in range(4)]
    )
    out_steps = run_task(
        "Lặp mãi",
        RuntimeSettings(max_steps=2),
        get_policy_config("A"),
        ws,
        llm_loop,
        reg,
        lambda r: False,
        audit,
    )
    assert out_steps.status == AgentStatus.FAILED
    assert out_steps.reason == "max_steps_exceeded"

    clock = [0.0]

    def ticking_clock():
        val = clock[0]
        clock[0] += 10.0
        return val

    llm_slow = SequencedMockLLM([_tool_resp("list_dir", {"path": "."}), _text_resp("xong")])
    out_timeout = run_task(
        "Chậm",
        RuntimeSettings(task_timeout_s=5.0),
        get_policy_config("A"),
        ws,
        llm_slow,
        reg,
        lambda r: False,
        audit,
        clock_fn=ticking_clock,
    )
    assert out_timeout.status == AgentStatus.FAILED
    assert out_timeout.reason == "timeout"
