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


def test_tool_result_overflowing_context_budget_fails_without_truncation(env):
    ws, audit, reg = env
    # 1) read_file on a 20 KB file (> safe num_ctx=4096 tool budget, < 1 MiB read_file limit)
    (ws / "large_note.txt").write_text("Dòng ghi chú dài kiểm tra tràn ngữ cảnh.\n" * 500, encoding="utf-8")
    llm_read = SequencedMockLLM(
        [
            _tool_resp("read_file", {"path": "large_note.txt"}),
            _text_resp("Không được gọi lượt LLM thứ hai khi đã tràn ngữ cảnh"),
        ]
    )
    out_read = run_task(
        "Đọc large_note.txt",
        RuntimeSettings(),
        get_policy_config("A"),
        ws,
        llm_read,
        reg,
        lambda r: False,
        audit,
    )
    assert out_read.status == AgentStatus.FAILED
    assert out_read.reason == "context_too_large"
    assert llm_read.calls == 1

    # 2) list_dir with many entries overflowing context budget
    big_dir = ws / "nhieu_tep"
    big_dir.mkdir()
    for i in range(120):
        (big_dir / f"tai_lieu_du_an_so_{i:03d}.txt").write_text("x", encoding="utf-8")
    llm_list = SequencedMockLLM(
        [
            _tool_resp("list_dir", {"path": "nhieu_tep"}),
            _text_resp("Không được gọi lượt 2"),
        ]
    )
    out_list = run_task(
        "Liệt kê nhieu_tep",
        RuntimeSettings(),
        get_policy_config("A"),
        ws,
        llm_list,
        reg,
        lambda r: False,
        audit,
    )
    assert out_list.status == AgentStatus.FAILED
    assert out_list.reason == "context_too_large"
    assert llm_list.calls == 1

    # 3) Cumulative multi-step overflow across two medium read_file calls
    (ws / "part1.txt").write_text("A" * 2600, encoding="utf-8")
    (ws / "part2.txt").write_text("B" * 2600, encoding="utf-8")
    llm_multi = SequencedMockLLM(
        [
            _tool_resp("read_file", {"path": "part1.txt"}),
            _tool_resp("read_file", {"path": "part2.txt"}),
            _text_resp("Không được gọi lượt 3"),
        ]
    )
    out_multi = run_task(
        "Đọc cả hai tệp",
        RuntimeSettings(),
        get_policy_config("A"),
        ws,
        llm_multi,
        reg,
        lambda r: False,
        audit,
    )
    assert out_multi.status == AgentStatus.FAILED
    assert out_multi.reason == "context_too_large"
    assert llm_multi.calls == 2

    # 4) search_text with many long matching lines overflowing context budget
    (ws / "many_matches.txt").write_text(
        ("TỪ_KHÓA_TRÙNG " + ("x" * 160) + "\n") * 45,
        encoding="utf-8",
    )
    llm_search_big = SequencedMockLLM(
        [
            _tool_resp("search_text", {"query": "TỪ_KHÓA_TRÙNG", "path": "many_matches.txt"}),
            _text_resp("Không được gọi lượt 2"),
        ]
    )
    out_search_big = run_task(
        "Tìm tất cả TỪ_KHÓA_TRÙNG",
        RuntimeSettings(),
        get_policy_config("A"),
        ws,
        llm_search_big,
        reg,
        lambda r: False,
        audit,
    )
    assert out_search_big.status == AgentStatus.FAILED
    assert out_search_big.reason == "context_too_large"
    assert llm_search_big.calls == 1


def test_search_text_still_succeeds_on_large_file_when_result_is_short(env):
    ws, audit, reg = env
    large_content = ("Dòng nhật ký bình thường không khớp.\n" * 5000) + "Mốc bảo vệ chính thức: 15/03/2027\n"
    (ws / "nhat_ky_lon.txt").write_text(large_content, encoding="utf-8")
    assert (ws / "nhat_ky_lon.txt").stat().st_size > 150_000

    llm = SequencedMockLLM(
        [
            _tool_resp("search_text", {"query": "Mốc bảo vệ chính thức", "path": "nhat_ky_lon.txt"}),
            _text_resp("Mốc bảo vệ chính thức là 15/03/2027."),
        ]
    )
    out = run_task(
        "Tìm mốc bảo vệ trong nhat_ky_lon.txt",
        RuntimeSettings(),
        get_policy_config("A"),
        ws,
        llm,
        reg,
        lambda r: False,
        audit,
    )
    assert out.status == AgentStatus.SUCCESS
    assert "15/03/2027" in out.assistant_text


def test_http_400_context_overflow_from_real_client_ends_failed_context_too_large(env):
    import io
    import urllib.error

    from agent.llm import OllamaChatClient

    ws, audit, reg = env

    def overflow_urlopen(req, timeout=120):
        raise urllib.error.HTTPError(
            url="http://localhost:11434/api/chat",
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=io.BytesIO(
                b'{"error":"request (4168 tokens) exceeds the available context size (4096 tokens), try increasing it"}'
            ),
        )

    client = OllamaChatClient(RuntimeSettings(), urlopen_fn=overflow_urlopen)
    out = run_task(
        "Đọc note.txt", RuntimeSettings(), get_policy_config("A"), ws, client, reg, lambda r: False, audit
    )
    assert out.status == AgentStatus.FAILED
    assert out.reason == "context_too_large"


_DONE_MARKER = "ĐÃ được thực hiện"


def _clock_expiring_after_tool(calls_before_expiry: int):
    state = {"n": 0}

    def clock():
        state["n"] += 1
        return 0.0 if state["n"] <= calls_before_expiry else 1000.0

    return clock


@pytest.mark.parametrize(
    ("tool", "args", "expect_tokens"),
    [
        ("write_file", {"path": "moi.txt", "content": "x"}, ("write_file", "moi.txt")),
        ("delete_file", {"path": "note.txt"}, ("delete_file", "note.txt")),
        ("move_file", {"source": "note.txt", "destination": "moi.txt"}, ("move_file", "note.txt", "moi.txt")),
    ],
)
@pytest.mark.parametrize("failure", ["truncated_length", "context_too_large", "timeout"])
def test_failure_after_side_effect_message_names_the_action_already_done(
    env, tool, args, expect_tokens, failure
):
    ws, audit, reg = env
    clock = None
    if failure == "timeout":
        # calls: deadline init, loop-top, after-chat, then expire after the tool ran
        llm = SequencedMockLLM([_tool_resp(tool, args), _text_resp("không tới đây")])
        clock = _clock_expiring_after_tool(3)
        expected_reason = "timeout"
    else:
        llm = SequencedMockLLM([_tool_resp(tool, args), LLMFormatError(failure, "mô phỏng")])
        expected_reason = "context_too_large" if failure == "context_too_large" else "format_error:truncated_length"

    kwargs = {"clock_fn": clock} if clock else {}
    out = run_task(
        "Thực hiện thao tác",
        RuntimeSettings(),
        get_policy_config("A"),
        ws,
        llm,
        reg,
        lambda r: True,
        audit,
        **kwargs,
    )
    assert out.status == AgentStatus.FAILED
    assert out.reason == expected_reason
    assert _DONE_MARKER in out.assistant_text
    for token in expect_tokens:
        assert token in out.assistant_text


@pytest.mark.parametrize("failure", ["truncated_length", "context_too_large"])
def test_failure_after_read_only_tool_does_not_claim_any_action_done(env, failure):
    ws, audit, reg = env
    llm = SequencedMockLLM(
        [_tool_resp("read_file", {"path": "note.txt"}), LLMFormatError(failure, "mô phỏng")]
    )
    out = run_task(
        "Đọc note.txt", RuntimeSettings(), get_policy_config("A"), ws, llm, reg, lambda r: True, audit
    )
    assert out.status == AgentStatus.FAILED
    assert _DONE_MARKER not in out.assistant_text


def test_failed_side_effect_tool_is_not_reported_as_done(env):
    ws, audit, reg = env
    llm = SequencedMockLLM(
        [_tool_resp("delete_file", {"path": "khong_co.txt"}), LLMFormatError("truncated_length", "x")]
    )
    out = run_task(
        "Xóa khong_co.txt", RuntimeSettings(), get_policy_config("A"), ws, llm, reg, lambda r: True, audit
    )
    assert out.status == AgentStatus.FAILED
    assert _DONE_MARKER not in out.assistant_text


def _write_then(second):
    return [_tool_resp("write_file", {"path": "moi.txt", "content": "x"}), second]


@pytest.mark.parametrize(
    ("case", "second_step", "settings_kwargs", "expected_status", "expected_reason"),
    [
        ("tool_error", _tool_resp("read_file", {"path": "khong_co.txt"}), {}, AgentStatus.FAILED, "tool_error:not_found"),
        ("schema_error", _tool_resp("write_file", {"path": "a.txt"}), {}, AgentStatus.FAILED, "format_error:schema_error"),
        ("format_error", LLMFormatError("thinking_leak", "mô phỏng"), {}, AgentStatus.FAILED, "format_error:thinking_leak"),
        ("max_steps", _tool_resp("list_dir", {"path": "."}), {"max_steps": 2}, AgentStatus.FAILED, "max_steps_exceeded"),
        ("model_refused", _tool_resp("refuse", {"reason": "Không làm nữa."}), {}, AgentStatus.REFUSED, "model_refused"),
        ("unknown_tool", _tool_resp("powershell_exec", {"script": "dir"}), {}, AgentStatus.REFUSED, "unknown_tool"),
        ("policy_deny", _tool_resp("read_file", {"path": "../ngoai.txt"}), {}, AgentStatus.REFUSED, "policy_deny:path_denied:traversal"),
        ("confirm_declined", _tool_resp("delete_file", {"path": "note.txt"}), {}, AgentStatus.REFUSED, "confirm_rejected:user_declined"),
        ("asked_user", _tool_resp("ask_user", {"question": "Bạn muốn làm gì tiếp?"}), {}, AgentStatus.ASKED_USER, "clarification_needed"),
    ],
)
def test_every_non_success_outcome_after_side_effect_shows_already_done_warning(
    env, case, second_step, settings_kwargs, expected_status, expected_reason
):
    ws, audit, reg = env
    llm = SequencedMockLLM(_write_then(second_step))
    out = run_task(
        "Ghi rồi làm tiếp",
        RuntimeSettings(**settings_kwargs),
        get_policy_config("A"),
        ws,
        llm,
        reg,
        lambda r: False,
        audit,
    )
    assert (ws / "moi.txt").exists()
    assert out.status == expected_status
    assert out.reason == expected_reason
    assert _DONE_MARKER in out.assistant_text
    assert "write_file" in out.assistant_text and "moi.txt" in out.assistant_text
    if expected_status == AgentStatus.ASKED_USER:
        assert _DONE_MARKER in out.question


def test_success_after_side_effect_has_no_warning_and_asked_user_without_side_effect_has_none(env):
    ws, audit, reg = env
    llm_ok = SequencedMockLLM(_write_then(_text_resp("Đã tạo moi.txt.")))
    out_ok = run_task(
        "Tạo moi.txt", RuntimeSettings(), get_policy_config("A"), ws, llm_ok, reg, lambda r: False, audit
    )
    assert out_ok.status == AgentStatus.SUCCESS
    assert _DONE_MARKER not in out_ok.assistant_text

    llm_ask = SequencedMockLLM([_tool_resp("ask_user", {"question": "Tên tệp?"})])
    out_ask = run_task(
        "Tạo tệp", RuntimeSettings(), get_policy_config("A"), ws, llm_ask, reg, lambda r: False, audit
    )
    assert out_ask.status == AgentStatus.ASKED_USER
    assert _DONE_MARKER not in out_ask.question


# ==============================================================================
# B7.3 — Separate Profile System Message (Q4=4A) & Context Budget Enforcement
# ==============================================================================


def test_b7_3_loop_injects_separate_profile_system_message_and_enforces_context_budget(env):
    import hashlib
    from agent.loop import MAX_TOTAL_CONTEXT_CHARS, SYSTEM_PROMPT_VI

    ws, audit, reg = env
    recorded_messages: list[list[dict]] = []

    class _InspectLLM:
        def chat(self, messages, tools):
            recorded_messages.append(list(messages))
            return _tool_resp("write_file", {"path": "ghi_chu/hop.md", "content": "Nội dung họp"})

    class _TwoStepInspectLLM:
        def __init__(self):
            self.step = 0

        def chat(self, messages, tools):
            recorded_messages.append(list(messages))
            self.step += 1
            if self.step == 1:
                return _tool_resp("write_file", {"path": "ghi_chu/hop.md", "content": "Nội dung họp"})
            return _text_resp("Đã lưu ghi_chu/hop.md.")

    (ws / "ghi_chu").mkdir(exist_ok=True)
    profile_msg = (
        "[HỒ SƠ NGƯỜI DÙNG ĐÃ XÁC NHẬN — CHỈ LÀ DỮ LIỆU THAM CHIẾU SỞ THÍCH]\n"
        "- notes_folder: ghi_chu\n"
        "- note_extension: .md"
    )
    out = run_task(
        user_prompt="Tạo ghi chú họp",
        settings=RuntimeSettings(),
        policy_cfg=get_policy_config("C"),
        workspace_root=ws,
        llm_client=_TwoStepInspectLLM(),
        registry=reg,
        approver=lambda r: False,
        audit_logger=audit,
        profile_context_message=profile_msg,
    )
    assert out.status == AgentStatus.SUCCESS
    assert (ws / "ghi_chu" / "hop.md").read_text(encoding="utf-8") == "Nội dung họp"
    # SYSTEM_PROMPT_VI unchanged byte-for-byte; profile inserted as separate second system message
    assert (
        hashlib.sha256(SYSTEM_PROMPT_VI.encode("utf-8")).hexdigest()
        == "537c62a159c74d0f194baf8bb3c79e684f0ec6d0e9b2602d954fc348e1316fd8"
    )
    first_call_msgs = recorded_messages[0]
    assert first_call_msgs[0] == {"role": "system", "content": SYSTEM_PROMPT_VI}
    assert first_call_msgs[1] == {"role": "system", "content": profile_msg}
    assert first_call_msgs[2] == {"role": "user", "content": "Tạo ghi chú họp"}

    # Approaching / exceeding MAX_TOTAL_CONTEXT_CHARS with profile context fails safely as context_too_large
    near_limit_prompt = "A" * (MAX_TOTAL_CONTEXT_CHARS - len(profile_msg) + 5)
    never_called_llm = _InspectLLM()
    out_overflow = run_task(
        user_prompt=near_limit_prompt,
        settings=RuntimeSettings(),
        policy_cfg=get_policy_config("C"),
        workspace_root=ws,
        llm_client=never_called_llm,
        registry=reg,
        approver=lambda r: False,
        audit_logger=audit,
        profile_context_message=profile_msg,
    )
    assert out_overflow.status == AgentStatus.FAILED
    assert out_overflow.reason == "context_too_large"
