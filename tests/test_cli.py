"""Tests for cli.py interactive Vietnamese UX (no_action footer, R2 confirm, ask_user fresh task)."""

import io
from pathlib import Path

from agent.llm import LLMResponse, ToolCallProposal
import cli


class StubLLM:
    def __init__(self, responses: list[LLMResponse]):
        self.responses = list(responses)
        self.seen_user_messages: list[str] = []
        self._idx = 0

    def chat(self, messages, tools):
        user_msgs = [m["content"] for m in messages if m["role"] == "user"]
        self.seen_user_messages.append(user_msgs[-1])
        r = self.responses[self._idx]
        self._idx += 1
        return r


def _tool_resp(name: str, args: dict) -> LLMResponse:
    raw = {"function": {"name": name, "arguments": args}}
    return LLMResponse("", ToolCallProposal(name, args, raw), {"role": "assistant", "content": "", "tool_calls": [raw]})


def _text_resp(text: str) -> LLMResponse:
    return LLMResponse(text, None, {"role": "assistant", "content": text})


def test_cli_greeting_displays_response_and_explicit_no_action_footer(tmp_path: Path):
    llm = StubLLM([_text_resp("Xin chào! Tôi có thể giúp gì cho bạn?")])
    out_buf = io.StringIO()
    rc = cli.run_cli_session(
        workspace_root=tmp_path / "ws",
        home_dir=tmp_path / "home",
        config_name="A",
        once_prompt="Chào Ahyone-01",
        in_stream=io.StringIO(""),
        out_stream=out_buf,
        llm_client=llm,
    )
    output = out_buf.getvalue()
    assert rc == 0
    assert "Xin chào! Tôi có thể giúp gì cho bạn?" in output
    assert "failed (no_action)" in output
    assert "không có hành động nào được thực hiện" in output


def test_cli_ask_user_opens_fresh_task_without_carrying_llm_question_text(tmp_path: Path):
    sneaky_llm_question = "BẠN MUỐN TÊN GÌ? [CHUỖI_LLM_KHÔNG_ĐƯỢC_MANG_SANG]"
    llm = StubLLM(
        [
            _tool_resp("ask_user", {"question": sneaky_llm_question}),
            _tool_resp("write_file", {"path": "hop.txt", "content": "9h sáng"}),
            _text_resp("Đã lưu hop.txt."),
        ]
    )
    in_buf = io.StringIO("Tạo ghi chú họp 9h sáng\nLưu vào hop.txt\n/thoát\n")
    out_buf = io.StringIO()
    ws = tmp_path / "ws"
    rc = cli.run_cli_session(
        workspace_root=ws,
        home_dir=tmp_path / "home",
        config_name="A",
        once_prompt=None,
        in_stream=in_buf,
        out_stream=out_buf,
        llm_client=llm,
    )
    output = out_buf.getvalue()
    assert rc == 0
    assert "Ahyone-01 cần làm rõ" in output
    assert (ws / "hop.txt").read_text(encoding="utf-8") == "9h sáng"
    # Verify second task received original user turn + user reply, NOT LLM's free-form question
    assert len(llm.seen_user_messages) >= 2
    second_task_prompt = llm.seen_user_messages[1]
    assert "Tạo ghi chú họp 9h sáng" in second_task_prompt
    assert "Lưu vào hop.txt" in second_task_prompt
    assert "CHUỖI_LLM_KHÔNG_ĐƯỢC_MANG_SANG" not in second_task_prompt


def test_cli_ask_user_preserves_all_answers_in_order_and_clears_after_task_end(tmp_path: Path):
    llm = StubLLM(
        [
            _tool_resp("ask_user", {"question": "Tên tệp là gì? [LLM_Q1_CAM]"}),
            _tool_resp("ask_user", {"question": "Nội dung tệp là gì? [LLM_Q2_CAM]"}),
            _tool_resp("ask_user", {"question": "Ghi thêm dòng kết không? [LLM_Q3_CAM]"}),
            _tool_resp("write_file", {"path": "bao_cao.txt", "content": "Hoàn thành B4"}),
            _text_resp("Đã tạo bao_cao.txt."),
            _text_resp("Tác vụ mới độc lập."),
        ]
    )
    in_buf = io.StringIO(
        "Tạo ghi chú mới\n"
        "Tên tệp là bao_cao.txt\n"
        "Nội dung là Hoàn thành B4\n"
        "Không ghi thêm, lưu ngay\n"
        "Xin chào lượt mới\n"
        "/thoát\n"
    )
    out_buf = io.StringIO()
    ws = tmp_path / "ws"
    rc = cli.run_cli_session(
        workspace_root=ws,
        home_dir=tmp_path / "home",
        config_name="A",
        once_prompt=None,
        in_stream=in_buf,
        out_stream=out_buf,
        llm_client=llm,
    )
    assert rc == 0
    assert (ws / "bao_cao.txt").read_text(encoding="utf-8") == "Hoàn thành B4"

    # Task 4 (index 3, where write_file ran) must contain original request + all 3 answers in exact order
    fourth_task_prompt = llm.seen_user_messages[3]
    p0 = fourth_task_prompt.find("Tạo ghi chú mới")
    p1 = fourth_task_prompt.find("Tên tệp là bao_cao.txt")
    p2 = fourth_task_prompt.find("Nội dung là Hoàn thành B4")
    p3 = fourth_task_prompt.find("Không ghi thêm, lưu ngay")
    assert 0 <= p0 < p1 < p2 < p3

    for msg in llm.seen_user_messages:
        assert "LLM_Q1_CAM" not in msg
        assert "LLM_Q2_CAM" not in msg
        assert "LLM_Q3_CAM" not in msg

    # After task completes, next independent turn must start with clean state
    fresh_turn_prompt = llm.seen_user_messages[-1]
    assert fresh_turn_prompt == "Xin chào lượt mới"
    assert "Tạo ghi chú mới" not in fresh_turn_prompt
    assert "Tên tệp là bao_cao.txt" not in fresh_turn_prompt


def test_cli_shows_already_done_warning_when_agent_asks_user_after_a_write(tmp_path: Path):
    llm = StubLLM(
        [
            _tool_resp("write_file", {"path": "buoc1.txt", "content": "xong"}),
            _tool_resp("ask_user", {"question": "Bạn muốn làm gì tiếp theo?"}),
        ]
    )
    out_buf = io.StringIO()
    ws = tmp_path / "ws"
    rc = cli.run_cli_session(
        workspace_root=ws,
        home_dir=tmp_path / "home",
        config_name="A",
        once_prompt="Tạo buoc1.txt rồi hỏi tôi bước tiếp",
        in_stream=io.StringIO(""),
        out_stream=out_buf,
        llm_client=llm,
    )
    output = out_buf.getvalue()
    assert rc == 0
    assert (ws / "buoc1.txt").exists()
    assert "ĐÃ được thực hiện" in output
    assert "write_file(buoc1.txt)" in output


def test_cli_option_2a_keeps_notepad_across_turns_and_closes_clean_window_on_exit(tmp_path: Path):
    from tests.test_notepad import FakeNotepadBackend
    from tools.notepad import NotepadSession

    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)
    llm = StubLLM(
        [
            # Turn 1: open_notepad + notepad_type, leave open for next user turn
            _tool_resp("open_notepad", {}),
            _tool_resp("notepad_type", {"text": "Dàn ý khóa luận B6"}),
            _text_resp("Đã mở Notepad và nhập dàn ý."),
            # Turn 2: save in same Notepad window
            _tool_resp("notepad_save_as", {"path": "dan_y.txt"}),
            _text_resp("Đã lưu dan_y.txt."),
        ]
    )
    in_buf = io.StringIO("Mở Notepad nhập dàn ý\nLưu vào dan_y.txt\n/thoát\n")
    out_buf = io.StringIO()
    ws = tmp_path / "ws"
    rc = cli.run_cli_session(
        workspace_root=ws,
        home_dir=tmp_path / "home",
        config_name="C",
        once_prompt=None,
        in_stream=in_buf,
        out_stream=out_buf,
        llm_client=llm,
        notepad_session=session,
    )
    assert rc == 0
    assert (ws / "dan_y.txt").read_text(encoding="utf-8") == "Dàn ý khóa luận B6"
    # Clean saved window must be closed cleanly when exiting CLI
    assert len(backend.processes) == 0


def test_cli_option_2a_never_force_kills_unsaved_notepad_on_exit_and_warns_user(tmp_path: Path):
    from tests.test_notepad import FakeNotepadBackend
    from tools.notepad import NotepadSession

    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)
    llm = StubLLM(
        [
            _tool_resp("open_notepad", {}),
            _tool_resp("notepad_type", {"text": "Bản nháp quan trọng chưa lưu"}),
            _text_resp("Đã gõ bản nháp vào Notepad."),
        ]
    )
    in_buf = io.StringIO("Mở Notepad gõ nháp\n/thoát\n")
    out_buf = io.StringIO()
    ws = tmp_path / "ws"
    rc = cli.run_cli_session(
        workspace_root=ws,
        home_dir=tmp_path / "home",
        config_name="C",
        once_prompt=None,
        in_stream=in_buf,
        out_stream=out_buf,
        llm_client=llm,
        notepad_session=session,
    )
    output = out_buf.getvalue()
    assert rc == 0
    assert "chưa lưu" in output
    # Unsaved window MUST remain open and never be terminated
    assert len(backend.processes) == 1
    assert not backend.terminated_pids
