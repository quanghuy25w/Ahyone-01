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
