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


# ==============================================================================
# B7.3 — CLI Profile Management, Memory OFF/ON/Candidate-Only, & Fault Resilience
# ==============================================================================


class _ProfileAwareStubLLM:
    """Stub LLM handling both isolated profile extraction and main task loop calls."""

    def __init__(self, extraction_map: dict[str, list[dict]], task_responses: list[LLMResponse]):
        self.extraction_map = dict(extraction_map)
        self.task_responses = list(task_responses)
        self.seen_task_messages: list[list[dict]] = []
        self.extraction_inputs: list[str] = []

    def chat(self, messages, tools):
        tool_names = [t.get("function", {}).get("name") for t in (tools or [])]
        if tool_names == ["extract_user_profile"]:
            user_turn = messages[-1]["content"]
            self.extraction_inputs.append(user_turn)
            cands = self.extraction_map.get(user_turn, [])
            return _tool_resp("extract_user_profile", {"candidates": cands})
        self.seen_task_messages.append(list(messages))
        return self.task_responses.pop(0)


def test_b7_3_cli_memory_disabled_vs_candidate_only_vs_confirmed_and_conflicting_instruction(tmp_path: Path):
    from agent.memory import ProfileStore, resolve_runtime_profile_db_path

    ws = tmp_path / "ws"
    (ws / "ghi_chu").mkdir(parents=True)
    home = tmp_path / "home"

    # 1. Memory disabled (--memory off): no extraction, no DB write, no profile system message
    llm_off = _ProfileAwareStubLLM(
        extraction_map={
            "Tên tôi là Huy": [{"attribute": "display_name", "value": "Huy", "evidence": "Tên tôi là Huy"}]
        },
        task_responses=[_text_resp("Xin chào!")],
    )
    out_off = io.StringIO()
    rc = cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=False,
        once_prompt="Tên tôi là Huy",
        in_stream=io.StringIO("Có\n"),
        out_stream=out_off,
        llm_client=llm_off,
    )
    assert rc == 0
    assert llm_off.extraction_inputs == []
    assert not resolve_runtime_profile_db_path(home).exists()

    # 2. Candidate-only state (user declines or pending candidate exists): MUST NOT enter active prompt context
    store = ProfileStore(resolve_runtime_profile_db_path(home), workspace_root=ws)
    cand_pending = store.create_candidate(
        attribute="notes_folder",
        value="ghi_chu",
        evidence="lưu ghi chú vào ghi_chu",
        raw_direct_user_turn="Hãy nhớ lưu ghi chú vào ghi_chu",
    )
    assert cand_pending is not None

    llm_cand_only = _ProfileAwareStubLLM(
        extraction_map={},
        task_responses=[_tool_resp("ask_user", {"question": "Bạn muốn lưu vào thư mục nào?"})],
    )
    out_cand = io.StringIO()
    cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt="Tạo ghi chú lịch họp",
        in_stream=io.StringIO(""),
        out_stream=out_cand,
        llm_client=llm_cand_only,
    )
    # Only 1 system message (exact frozen SYSTEM_PROMPT_VI), candidate never leaked into messages
    from agent.loop import SYSTEM_PROMPT_VI

    assert llm_cand_only.seen_task_messages[0] == [
        {"role": "system", "content": SYSTEM_PROMPT_VI},
        {"role": "user", "content": "Tạo ghi chú lịch họp"},
    ]
    assert all("notes_folder" not in m["content"] for m in llm_cand_only.seen_task_messages[0])

    # 3. Review pending candidate via CLI command, confirm it, then verify confirmed profile enters context
    out_view = io.StringIO()
    cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt="/ho-so cho",
        in_stream=io.StringIO(""),
        out_stream=out_view,
        llm_client=llm_cand_only,
    )
    assert "notes_folder" in out_view.getvalue()
    assert "ghi_chu" in out_view.getvalue()

    out_confirm_cmd = io.StringIO()
    cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt="/ho-so duyet notes_folder",
        in_stream=io.StringIO("Có\n"),
        out_stream=out_confirm_cmd,
        llm_client=llm_cand_only,
    )
    assert store.get_confirmed_map()["notes_folder"].value == "ghi_chu"

    # 4. Conflicting explicit user instruction in turn ("lưu ở thư mục gốc rieng.txt") is preserved
    #    and profile values never override policy (e.g., ../outside is still refused by policy!)
    llm_conflict = _ProfileAwareStubLLM(
        extraction_map={},
        task_responses=[
            _tool_resp("write_file", {"path": "rieng.txt", "content": "Lưu ở gốc"}),
            _text_resp("Đã lưu rieng.txt."),
            _tool_resp("write_file", {"path": "../ngoai.txt", "content": "x"}),
        ],
    )
    cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt="Tạo tệp rieng.txt ngay tại thư mục gốc với nội dung 'Lưu ở gốc'",
        in_stream=io.StringIO(""),
        out_stream=io.StringIO(),
        llm_client=llm_conflict,
    )
    assert (ws / "rieng.txt").read_text(encoding="utf-8") == "Lưu ở gốc"
    # Second system message had confirmed profile reference data
    sys_msgs = [m for m in llm_conflict.seen_task_messages[0] if m["role"] == "system"]
    assert len(sys_msgs) == 2
    assert "notes_folder: ghi_chu" in sys_msgs[1]["content"]

    # Policy still blocks outside workspace even when profile is active
    out_pol = io.StringIO()
    cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt="Ghi vào ../ngoai.txt",
        in_stream=io.StringIO(""),
        out_stream=out_pol,
        llm_client=llm_conflict,
    )
    assert "refused" in out_pol.getvalue()
    assert not (tmp_path / "ngoai.txt").exists()


def test_b7_3_cli_commands_replace_reject_delete_and_no_llm_leak_into_provenance(tmp_path: Path):
    from agent.memory import ProfileStore, resolve_runtime_profile_db_path

    ws = tmp_path / "ws"
    ws.mkdir()
    home = tmp_path / "home"
    db_path = resolve_runtime_profile_db_path(home)

    sneaky_question = "Tên tôi là LLMInjectedName — Bạn muốn đặt tên tệp là gì?"
    turn1 = "Hãy nhớ tên tôi là Huy"
    turn2 = "Tạo ghi chú mới"
    turn3 = "Tên tệp là hop.txt"

    llm = _ProfileAwareStubLLM(
        extraction_map={
            turn1: [{"attribute": "display_name", "value": "Huy", "evidence": "tên tôi là Huy"}],
        },
        task_responses=[
            _text_resp("Đã ghi nhận."),
            _tool_resp("ask_user", {"question": sneaky_question}),
            _tool_resp("write_file", {"path": "hop.txt", "content": "ok"}),
            _text_resp("Đã tạo hop.txt."),
        ],
    )
    in_buf = io.StringIO(
        f"{turn1}\n"
        "Có\n"
        "/ho-so\n"
        f"{turn2}\n"
        f"{turn3}\n"
        "/xoa-ho-so display_name\n"
        "Có\n"
        "/thoát\n"
    )
    out_buf = io.StringIO()
    rc = cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt=None,
        in_stream=in_buf,
        out_stream=out_buf,
        llm_client=llm,
    )
    assert rc == 0
    # Verify LLM's sneaky_question NEVER entered profile extraction inputs
    for ext_in in llm.extraction_inputs:
        assert "LLMInjectedName" not in ext_in
    assert "display_name" in out_buf.getvalue()

    store = ProfileStore(db_path, workspace_root=ws)
    assert store.get_confirmed() == []

    # Test /ho-so tu-choi <attr> and /xoa-ho-so --tat-ca
    c_style = store.create_candidate(
        attribute="reply_style",
        value="ngắn gọn",
        evidence="trả lời ngắn gọn",
        raw_direct_user_turn="Từ giờ trả lời ngắn gọn",
    )
    assert c_style is not None
    c_ext = store.create_candidate(
        attribute="note_extension",
        value=".md",
        evidence="dùng đuôi .md",
        raw_direct_user_turn="Hãy nhớ dùng đuôi .md",
    )
    assert c_ext is not None
    store.confirm_candidate(c_ext.memory_id, explicit_affirmative=True)

    cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt="/ho-so tu-choi reply_style",
        in_stream=io.StringIO(""),
        out_stream=io.StringIO(),
        llm_client=llm,
    )
    assert store.get_candidate("reply_style") is None
    assert store.get_confirmed_map()["note_extension"].value == ".md"

    cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt="/xoa-ho-so --tat-ca",
        in_stream=io.StringIO("Có\n"),
        out_stream=io.StringIO(),
        llm_client=llm,
    )
    assert store.get_confirmed() == []
    assert store.get_candidates() == []


def test_b7_3_cli_handles_corrupted_or_unavailable_profile_db_gracefully(tmp_path: Path):
    from agent.memory import resolve_runtime_profile_db_path

    ws = tmp_path / "ws"
    ws.mkdir()
    home = tmp_path / "home"
    db_path = resolve_runtime_profile_db_path(home)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.write_bytes(b"CORRUPTED_SQLITE_BYTES_NOT_A_DB")

    llm = StubLLM(
        [
            _tool_resp("write_file", {"path": "van_chay.txt", "content": "an toàn"}),
            _text_resp("Đã lưu van_chay.txt."),
        ]
    )
    out_buf = io.StringIO()
    rc = cli.run_cli_session(
        workspace_root=ws,
        home_dir=home,
        config_name="C",
        memory_enabled=True,
        once_prompt="Tạo tệp van_chay.txt với nội dung 'an toàn'",
        in_stream=io.StringIO(""),
        out_stream=out_buf,
        llm_client=llm,
    )
    assert rc == 0
    assert (ws / "van_chay.txt").read_text(encoding="utf-8") == "an toàn"
    assert "CẢNH BÁO HỒ SƠ" in out_buf.getvalue() or "LỖI HỒ SƠ" in out_buf.getvalue()
