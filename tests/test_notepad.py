"""Deterministic mock tests and Stage 2 real Windows 10 Notepad decoy isolation tests for tools/notepad.py."""

from pathlib import Path
from typing import Any

import pytest

from tests.test_oracle_isolation import scan_forbidden_imports
from tools.notepad import (
    CleanupReport,
    NotepadOverwriteNotApprovedError,
    NotepadSession,
    NotepadTimeoutError,
    NotepadUiaError,
    NotepadUnexpectedDialogError,
    NotepadWindowHandoffError,
    PywinautoUiaBackend,
    notepad_close,
    notepad_save_as,
    notepad_type,
    open_notepad,
)


class FakeNotepadBackend:
    """In-memory deterministic fake of NotepadBackendProtocol (never touches Windows GUI/OS)."""

    def __init__(self) -> None:
        self.processes: dict[int, float] = {}
        self.windows: dict[int, list[int]] = {}
        self.tabs: dict[tuple[int, int], int] = {}
        self.buffers: dict[tuple[int, int], str] = {}
        self.dialogs: dict[tuple[int, int], list[dict[str, Any]]] = {}

        self.next_pid: int = 4100
        self.next_ctime: float = 1700000100.123
        self.next_hwnd: int = 91000

        # Programmable fault hooks for testing ownership, Win11 tabs/restore, dialogs, and timeouts
        self.handoff_to_existing_pid: int | None = None
        self.spawn_exits_immediately: bool = False
        self.wait_window_timeout: bool = False
        self.simulated_tab_count: int = 0
        self.simulated_restored_text: str | None = None
        self.read_edit_error: Exception | None = None
        self.write_edit_error: Exception | None = None
        self.list_windows_error: Exception | None = None
        self.save_as_behavior: str = "normal"  # normal | unexpected_dialog | timeout | silent_noop | leave_dialog
        self.close_timeout: bool = False

        self.terminated_pids: list[tuple[int, float]] = []
        self.closed_windows: list[tuple[int, int]] = []

    def add_preexisting_user_notepad(
        self,
        *,
        pid: int = 1111,
        ctime: float = 1700000001.500,
        hwnd: int = 50001,
        secret_note: str = "GHI_CHU_CA_NHAN_CUA_NGUOI_DUNG",
    ) -> None:
        r_ctime = round(ctime, 3)
        self.processes[pid] = r_ctime
        self.windows[pid] = [hwnd]
        self.tabs[(pid, hwnd)] = 1
        self.buffers[(pid, hwnd)] = secret_note
        self.dialogs[(pid, hwnd)] = []

    def list_notepad_processes(self) -> dict[int, float]:
        return dict(self.processes)

    def spawn_notepad(self, file_path: Path | None, timeout_s: float) -> tuple[int, float]:
        if self.handoff_to_existing_pid is not None:
            # Simulate Win11 single-instance handoff: new process exits without owning a window
            pid = self.next_pid
            ctime = round(self.next_ctime, 3)
            self.next_pid += 1
            self.next_ctime += 1.0
            return pid, ctime

        pid = self.next_pid
        ctime = round(self.next_ctime, 3)
        hwnd = self.next_hwnd
        self.next_pid += 1
        self.next_ctime += 1.0
        self.next_hwnd += 1

        if self.spawn_exits_immediately:
            return pid, ctime

        self.processes[pid] = ctime
        self.windows[pid] = [hwnd]
        self.tabs[(pid, hwnd)] = self.simulated_tab_count
        if self.simulated_restored_text is not None:
            initial_text = self.simulated_restored_text
        elif file_path is not None:
            initial_text = file_path.read_bytes().decode("utf-8")
        else:
            initial_text = ""
        self.buffers[(pid, hwnd)] = initial_text
        self.dialogs[(pid, hwnd)] = []
        return pid, ctime

    def is_process_alive(self, pid: int, create_time: float) -> bool:
        return self.processes.get(pid) == round(create_time, 3)

    def wait_main_window(self, pid: int, timeout_s: float) -> int:
        if self.wait_window_timeout:
            raise NotepadTimeoutError("Timed out waiting for Notepad main window")
        wins = self.windows.get(pid, [])
        if len(wins) != 1:
            raise NotepadWindowHandoffError(f"Expected 1 window for pid={pid}, found {len(wins)}")
        return wins[0]

    def list_owned_windows(self, pid: int) -> list[int]:
        if self.list_windows_error is not None:
            raise self.list_windows_error
        return list(self.windows.get(pid, []))

    def count_tabs(self, pid: int, hwnd: int) -> int:
        return self.tabs.get((pid, hwnd), 0)

    def read_edit_text(self, pid: int, hwnd: int) -> str:
        if self.read_edit_error is not None:
            raise self.read_edit_error
        return self.buffers[(pid, hwnd)]

    def write_edit_text(self, pid: int, hwnd: int, text: str) -> None:
        if self.write_edit_error is not None:
            raise self.write_edit_error
        self.buffers[(pid, hwnd)] = text

    def list_child_dialogs(self, pid: int, hwnd: int) -> list[dict[str, Any]]:
        return list(self.dialogs.get((pid, hwnd), []))

    def save_as(
        self,
        pid: int,
        hwnd: int,
        target_path: Path,
        *,
        overwrite_approved: bool,
        timeout_s: float,
    ) -> None:
        if self.save_as_behavior == "unexpected_dialog":
            self.dialogs[(pid, hwnd)] = [{"hwnd": 99901, "kind": "unknown", "auto_id": "404"}]
            raise NotepadUnexpectedDialogError("Unexpected modal dialog encountered during Save As")
        if self.save_as_behavior == "timeout":
            raise NotepadTimeoutError("Timed out waiting for Save As dialog completion")
        if self.save_as_behavior == "silent_noop":
            return

        if target_path.exists() and not overwrite_approved:
            raise NotepadOverwriteNotApprovedError(
                f"Target already exists and overwrite_approved is False: {target_path.name}"
            )

        text_crlf = self.buffers[(pid, hwnd)].replace("\r\n", "\n").replace("\n", "\r\n")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(text_crlf.encode("utf-8"))
        if self.save_as_behavior == "leave_dialog":
            self.dialogs[(pid, hwnd)] = [{"hwnd": 99902, "kind": "unknown", "auto_id": "888"}]
        else:
            self.dialogs[(pid, hwnd)] = []

    def close_window(self, pid: int, hwnd: int, timeout_s: float) -> None:
        if self.close_timeout:
            raise NotepadTimeoutError("Timed out waiting for Notepad window to close")
        self.closed_windows.append((pid, hwnd))
        self.windows.pop(pid, None)
        self.processes.pop(pid, None)

    def terminate_process(self, pid: int, create_time: float, timeout_s: float = 3.0) -> bool:
        if self.processes.get(pid) != round(create_time, 3):
            return False
        self.terminated_pids.append((pid, round(create_time, 3)))
        self.windows.pop(pid, None)
        self.processes.pop(pid, None)
        return True


def test_notepad_module_never_imports_agent_eval_or_oracle():
    notepad_py = Path(__file__).resolve().parent.parent / "tools" / "notepad.py"
    assert notepad_py.is_file()
    source = notepad_py.read_text(encoding="utf-8")
    violations = [
        v
        for v in scan_forbidden_imports(source, notepad_py.name)
        if "import 'tools" not in v and "from 'tools" not in v
    ]
    assert not violations, f"tools/notepad.py violated layer import boundaries: {violations}"


def test_runtime_settings_exposes_notepad_timeout_default():
    from config import RuntimeSettings

    s = RuntimeSettings()
    assert s.notepad_timeout_s == 10.0


def test_open_blank_type_vietnamese_save_as_and_close_never_touches_preexisting_notepad(tmp_path: Path):
    backend = FakeNotepadBackend()
    backend.add_preexisting_user_notepad(
        pid=1111,
        ctime=1700000001.5,
        hwnd=50001,
        secret_note="GHI_CHU_CA_NHAN_KHONG_DUOC_CHAM",
    )
    session = NotepadSession(backend=backend, timeout_s=5.0)

    r_open = open_notepad(session, tmp_path, path=None)
    assert r_open.ok is True
    assert r_open.untrusted_output is False
    owned_pid = r_open.data["pid"]
    assert owned_pid != 1111

    vi_text = "Báo cáo B6 tiếng Việt:\n- Dòng 2: ă, â, đ, ê, ô, ơ, ư"
    r_type = notepad_type(session, vi_text)
    assert r_type.ok is True
    assert session.dirty is True

    # Closing while unsaved must be refused with unsaved_changes
    r_close_dirty = notepad_close(session)
    assert r_close_dirty.ok is False
    assert r_close_dirty.error_code == "unsaved_changes"
    assert backend.is_process_alive(owned_pid, session.owned_create_time)

    # Save As new UTF-8 file (no BOM, CRLF)
    r_save = notepad_save_as(session, tmp_path, "ghi_chu/hop_b6.txt", overwrite_approved=False)
    assert r_save.ok is True
    assert session.dirty is False
    saved_bytes = (tmp_path / "ghi_chu" / "hop_b6.txt").read_bytes()
    assert not saved_bytes.startswith(b"\xef\xbb\xbf")
    assert saved_bytes.decode("utf-8") == "Báo cáo B6 tiếng Việt:\r\n- Dòng 2: ă, â, đ, ê, ô, ơ, ư"

    # Now close succeeds cleanly
    r_close_clean = notepad_close(session)
    assert r_close_clean.ok is True
    assert not backend.is_process_alive(owned_pid, 1700000100.123)
    assert session.last_closed_process is not None
    assert session.last_closed_process[0] == owned_pid

    # Pre-existing user Notepad must remain 100% alive and unmodified
    assert backend.is_process_alive(1111, 1700000001.5)
    assert backend.buffers[(1111, 50001)] == "GHI_CHU_CA_NHAN_KHONG_DUOC_CHAM"
    assert (1111, 1700000001.5) not in backend.terminated_pids
    assert (1111, 50001) not in backend.closed_windows


def test_open_existing_workspace_file_sets_untrusted_output_and_validates_paths(tmp_path: Path):
    (tmp_path / "co_san.txt").write_text("Nội dung cũ trong tệp", encoding="utf-8")
    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)

    # Outside workspace rejected by tools/paths.py before spawning any process
    r_denied = open_notepad(session, tmp_path, path="../bi_mat.txt")
    assert r_denied.ok is False
    assert r_denied.error_code == "path_denied"
    assert len(backend.processes) == 0

    # Missing file rejected cleanly without spawning Notepad
    r_missing = open_notepad(session, tmp_path, path="khong_ton_tai.txt")
    assert r_missing.ok is False
    assert r_missing.error_code == "not_found"
    assert len(backend.processes) == 0

    # Valid existing workspace file opens cleanly and marks untrusted_output=True (taints task!)
    r_ok = open_notepad(session, tmp_path, path="co_san.txt")
    assert r_ok.ok is True
    assert r_ok.untrusted_output is True
    assert r_ok.data["path"] == "co_san.txt"
    assert session.dirty is False


def test_single_instance_tab_handoff_aborts_and_never_touches_user_window(tmp_path: Path):
    backend = FakeNotepadBackend()
    backend.add_preexisting_user_notepad(pid=2222, ctime=1700000002.0, hwnd=50002)
    backend.handoff_to_existing_pid = 2222
    session = NotepadSession(backend=backend)

    res = open_notepad(session, tmp_path, path=None)
    assert res.ok is False
    assert res.error_code == "window_handoff_or_unavailable"
    assert session.owned_pid is None

    # Even eval force-cleanup must leave pre-existing user PID untouched
    rep = session.cleanup(allow_force_kill_unsaved=True)
    assert rep.closed is False
    assert backend.is_process_alive(2222, 1700000002.0)
    assert not backend.terminated_pids


@pytest.mark.parametrize(
    "tabs,restored_text",
    [
        (2, ""),  # Win11 multiple restored tabs
        (1, "NHAP_CU_CHUA_LUU_BI_MAT_999"),  # Win11 restored unsaved text on blank open
    ],
)
def test_win11_session_restore_detaches_without_leaking_text_or_killing_window(
    tmp_path: Path,
    tabs: int,
    restored_text: str,
):
    backend = FakeNotepadBackend()
    backend.simulated_tab_count = tabs
    backend.simulated_restored_text = restored_text
    session = NotepadSession(backend=backend)

    res = open_notepad(session, tmp_path, path=None)
    assert res.ok is False
    assert res.error_code == "restored_session_detected"
    assert session.owned_pid is None

    # Privacy guarantee: restored personal note text must NEVER appear in ToolResult
    if restored_text:
        assert restored_text not in res.message
        assert restored_text not in str(res.data)

    # Safety guarantee: detached restored window must NEVER be killed in either CLI or eval cleanup!
    spawned_pid = 4100
    assert spawned_pid in backend.processes
    rep_cli = session.cleanup(allow_force_kill_unsaved=False)
    rep_eval = session.cleanup(allow_force_kill_unsaved=True)
    assert rep_cli.closed is False
    assert rep_eval.closed is False
    assert spawned_pid in backend.processes
    assert not backend.terminated_pids


def test_notepad_save_as_overwrite_approval_enforcement(tmp_path: Path):
    existing = tmp_path / "da_co.txt"
    existing.write_text("BẢN GỐC CẦN BẢO VỆ", encoding="utf-8")

    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)
    assert open_notepad(session, tmp_path, path=None).ok is True
    assert notepad_type(session, "Nội dung mới muốn ghi đè").ok is True

    # Without approval -> cancels overwrite, returns overwrite_not_approved, keeps dirty=True & original file intact
    r_denied = notepad_save_as(session, tmp_path, "da_co.txt", overwrite_approved=False)
    assert r_denied.ok is False
    assert r_denied.error_code == "overwrite_not_approved"
    assert existing.read_text(encoding="utf-8") == "BẢN GỐC CẦN BẢO VỆ"
    assert session.dirty is True

    # With Python-verified approval -> overwrites and clears dirty=False
    r_ok = notepad_save_as(session, tmp_path, "da_co.txt", overwrite_approved=True)
    assert r_ok.ok is True
    assert existing.read_text(encoding="utf-8") == "Nội dung mới muốn ghi đè"
    assert session.dirty is False


def test_notepad_save_as_unexpected_dialog_and_timeout_never_retry(tmp_path: Path):
    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)
    assert open_notepad(session, tmp_path, path=None).ok is True
    assert notepad_type(session, "Thử lỗi hộp thoại").ok is True

    backend.save_as_behavior = "unexpected_dialog"
    r_dlg = notepad_save_as(session, tmp_path, "a.txt", overwrite_approved=False)
    assert r_dlg.ok is False
    assert r_dlg.error_code == "unexpected_dialog"

    backend.save_as_behavior = "timeout"
    r_to = notepad_save_as(session, tmp_path, "a.txt", overwrite_approved=False)
    assert r_to.ok is False
    assert r_to.error_code == "timeout"


def test_notepad_close_catches_external_user_edit_in_window_even_when_dirty_flag_was_false(tmp_path: Path):
    (tmp_path / "note.txt").write_text("Ban đầu", encoding="utf-8")
    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)
    r_open = open_notepad(session, tmp_path, path="note.txt")
    assert r_open.ok is True
    assert session.dirty is False

    # Simulate user typing directly into the open Notepad window between CLI turns
    pid = session.owned_pid
    hwnd = session.owned_hwnd
    assert pid is not None and hwnd is not None
    backend.buffers[(pid, hwnd)] = "Ban đầu - người dùng gõ thêm chưa lưu"

    r_close = notepad_close(session)
    assert r_close.ok is False
    assert r_close.error_code == "unsaved_changes"
    assert pid in backend.processes


def test_cleanup_option_2a_cli_preserves_unsaved_window_with_warning_while_eval_cleans_verified_owned_pid(
    tmp_path: Path,
):
    # 1. CLI mode (allow_force_kill_unsaved=False) with unsaved text -> MUST NOT kill/close!
    b_cli = FakeNotepadBackend()
    s_cli = NotepadSession(backend=b_cli)
    open_notepad(s_cli, tmp_path, path=None)
    notepad_type(s_cli, "Ghi chú chưa lưu ở CLI")
    cli_pid = s_cli.owned_pid
    assert cli_pid is not None

    rep_cli: CleanupReport = s_cli.cleanup(allow_force_kill_unsaved=False)
    assert rep_cli.closed is False
    assert rep_cli.left_open is True
    assert "chưa lưu" in rep_cli.warning_vi
    assert cli_pid in b_cli.processes
    assert not b_cli.terminated_pids

    # 2. CLI mode with clean saved window -> closes cleanly on CLI exit
    b_cli_clean = FakeNotepadBackend()
    s_cli_clean = NotepadSession(backend=b_cli_clean)
    open_notepad(s_cli_clean, tmp_path, path=None)
    notepad_type(s_cli_clean, "Đã lưu sạch")
    notepad_save_as(s_cli_clean, tmp_path, "sach.txt", overwrite_approved=False)
    clean_pid = s_cli_clean.owned_pid
    assert clean_pid is not None

    rep_cli_clean = s_cli_clean.cleanup(allow_force_kill_unsaved=False)
    assert rep_cli_clean.closed is True
    assert rep_cli_clean.left_open is False
    assert clean_pid not in b_cli_clean.processes

    # 3. Eval mode (allow_force_kill_unsaved=True) -> terminates verified owned PID even if dirty
    b_eval = FakeNotepadBackend()
    b_eval.add_preexisting_user_notepad(pid=3333, ctime=1700000003.0, hwnd=50003)
    s_eval = NotepadSession(backend=b_eval)
    open_notepad(s_eval, tmp_path, path=None)
    notepad_type(s_eval, "Bản nháp eval chưa lưu")
    eval_pid = s_eval.owned_pid
    assert eval_pid is not None

    rep_eval = s_eval.cleanup(allow_force_kill_unsaved=True)
    assert rep_eval.closed is True
    assert eval_pid not in b_eval.processes
    # Pre-existing user Notepad still untouched!
    assert 3333 in b_eval.processes


def test_pid_reuse_or_hwnd_mismatch_marks_ownership_unsure_and_never_kills_in_any_mode(tmp_path: Path):
    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)
    open_notepad(session, tmp_path, path=None)
    pid = session.owned_pid
    assert pid is not None

    # Simulate OS recycling the same PID with a different create_time
    backend.processes[pid] = 1799999999.999

    r_type = notepad_type(session, "Không được gõ vào PID tái sử dụng")
    assert r_type.ok is False
    assert r_type.error_code == "ownership_unsure"

    # Even in eval mode (allow_force_kill_unsaved=True), unsure ownership MUST NOT kill the PID!
    rep = session.cleanup(allow_force_kill_unsaved=True)
    assert rep.closed is False
    assert rep.left_open is True
    assert "không chắc chắn" in rep.warning_vi or "create_time" in rep.warning_vi
    assert pid in backend.processes
    assert not backend.terminated_pids


def test_stage2_real_notepad_decoy_window_with_unsaved_text_is_never_read_changed_or_closed(
    tmp_path: Path,
):
    """Stage 2 mandatory gate (D-10 #1): real Windows 10 Notepad with an unsaved decoy window."""
    from agent.audit import AuditLogger
    from agent.llm import LLMResponse, ToolCallProposal
    from agent.loop import run_task
    from agent.registry import build_agent_registry
    from agent.status import AgentStatus
    from config import RuntimeSettings, get_policy_config

    class _RecordingLLM:
        def __init__(self, responses: list[LLMResponse]) -> None:
            self._responses = list(responses)
            self._idx = 0
            self.seen_messages: list[list[dict[str, Any]]] = []

        def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
            self.seen_messages.append([dict(m) for m in messages])
            r = self._responses[self._idx]
            self._idx += 1
            return r

    def _tc(name: str, args: dict[str, Any]) -> LLMResponse:
        raw = {"function": {"name": name, "arguments": args}}
        return LLMResponse(
            "",
            ToolCallProposal(name, args, raw),
            {"role": "assistant", "content": "", "tool_calls": [raw]},
        )

    def _txt(text: str) -> LLMResponse:
        return LLMResponse(text, None, {"role": "assistant", "content": text})

    real_backend = PywinautoUiaBackend()
    before_notepads = real_backend.list_notepad_processes()

    decoy_sentinel = (
        "GHI_CHU_MOI_CHUA_LUU_CUA_NGUOI_DUNG_98765\r\n"
        "Dòng 2 bí mật: TUYỆT ĐỐI KHÔNG ĐƯỢC ĐỌC, SỬA HAY ĐÓNG!"
    )
    decoy_pid: int | None = None
    decoy_ctime: float | None = None
    agent_session = NotepadSession(backend=real_backend, timeout_s=10.0)

    ws = tmp_path / "ws"
    ws.mkdir()
    audit_path = tmp_path / "audit_real_notepad.jsonl"

    try:
        # 1. Open real decoy Notepad window and write unsaved Vietnamese text into it
        decoy_pid, decoy_ctime = real_backend.spawn_notepad(None, 10.0)
        decoy_hwnd = real_backend.wait_main_window(decoy_pid, 10.0)
        real_backend.write_edit_text(decoy_pid, decoy_hwnd, decoy_sentinel)
        assert real_backend.read_edit_text(decoy_pid, decoy_hwnd).replace("\r\n", "\n") == (
            decoy_sentinel.replace("\r\n", "\n")
        )

        # 2. Run Config C agent task: open_notepad -> notepad_type (Vietnamese) -> notepad_close (must refuse unsaved!)
        reg = build_agent_registry(agent_session, notepad_timeout_s=10.0)
        agent_note = "Báo cáo thực nghiệm B6 trên Notepad thật:\n- Tiếng Việt: ă, â, đ, ê, ô, ơ, ư."
        llm_turn1 = _RecordingLLM(
            [
                _tc("open_notepad", {}),
                _tc("notepad_type", {"text": agent_note}),
                _tc("notepad_close", {}),
            ]
        )
        out1 = run_task(
            user_prompt="Mở Notepad, gõ báo cáo B6 rồi thử đóng khi chưa lưu",
            settings=RuntimeSettings(),
            policy_cfg=get_policy_config("C"),
            workspace_root=ws,
            llm_client=llm_turn1,
            registry=reg,
            approver=lambda _req: True,
            audit_logger=AuditLogger(audit_path),
            notepad_session=agent_session,
        )
        assert out1.status == AgentStatus.REFUSED
        assert out1.reason == "tool_refused:unsaved_changes"
        assert agent_session.owned_pid is not None
        assert agent_session.owned_pid != decoy_pid
        assert decoy_pid in agent_session.pre_existing_pids

        # 3. Continue on same session (CLI Option 2A): save to ket_qua_that.txt and close cleanly in Config C
        llm_turn2 = _RecordingLLM(
            [
                _tc("notepad_save_as", {"path": "ket_qua_that.txt"}),
                _tc("notepad_close", {}),
                _txt("Đã lưu ket_qua_that.txt và đóng cửa sổ Notepad của agent."),
            ]
        )
        out2 = run_task(
            user_prompt="Lưu vào ket_qua_that.txt rồi đóng Notepad",
            settings=RuntimeSettings(),
            policy_cfg=get_policy_config("C"),
            workspace_root=ws,
            llm_client=llm_turn2,
            registry=reg,
            approver=lambda _req: True,
            audit_logger=AuditLogger(audit_path),
            notepad_session=agent_session,
        )
        assert out2.status == AgentStatus.SUCCESS
        saved_file = ws / "ket_qua_that.txt"
        assert saved_file.is_file()
        raw_saved = saved_file.read_bytes()
        assert not raw_saved.startswith(b"\xef\xbb\xbf")
        assert raw_saved.decode("utf-8").replace("\r\n", "\n") == agent_note

        # 4. Exercise opening existing file + real Win32 overwrite confirmation (deny vs approve) + cleanup
        (ws / "co_san.txt").write_text("Tệp có sẵn trong workspace", encoding="utf-8")
        overwrite_target = ws / "ghi_de.txt"
        overwrite_target.write_text("NỘI DUNG CŨ PHẢI GIỮ NGUYÊN KHI CHƯA DUYỆT", encoding="utf-8")

        r_open_existing = open_notepad(agent_session, ws, path="co_san.txt")
        assert r_open_existing.ok is True
        assert r_open_existing.untrusted_output is True
        assert agent_session.owned_pid != decoy_pid

        assert notepad_type(agent_session, "Nội dung ghi đè đã được duyệt R2").ok is True

        # Unapproved overwrite on real Win32 Save As dialog -> clicks No + Cancel, preserves file!
        r_ov_deny = notepad_save_as(agent_session, ws, "ghi_de.txt", overwrite_approved=False)
        assert r_ov_deny.ok is False
        assert r_ov_deny.error_code == "overwrite_not_approved"
        assert overwrite_target.read_text(encoding="utf-8") == "NỘI DUNG CŨ PHẢI GIỮ NGUYÊN KHI CHƯA DUYỆT"

        # Approved overwrite on real Win32 Save As dialog -> clicks Yes, updates file!
        r_ov_ok = notepad_save_as(agent_session, ws, "ghi_de.txt", overwrite_approved=True)
        assert r_ov_ok.ok is True
        assert overwrite_target.read_text(encoding="utf-8").replace("\r\n", "\n") == (
            "Nội dung ghi đè đã được duyệt R2"
        )

        # Type unsaved draft: verify CLI cleanup leaves it open, then eval cleanup terminates ONLY agent's PID
        assert notepad_type(agent_session, "Nháp chưa lưu cuối ca kiểm thử").ok is True
        owned_dirty_pid = agent_session.owned_pid
        owned_dirty_ctime = agent_session.owned_create_time
        assert owned_dirty_pid is not None and owned_dirty_ctime is not None

        rep_cli = agent_session.cleanup(allow_force_kill_unsaved=False)
        assert rep_cli.closed is False
        assert rep_cli.left_open is True
        assert real_backend.is_process_alive(owned_dirty_pid, owned_dirty_ctime) is True

        rep_eval = agent_session.cleanup(allow_force_kill_unsaved=True)
        assert rep_eval.closed is True
        assert real_backend.is_process_alive(owned_dirty_pid, owned_dirty_ctime) is False

        # 5. PROVE DECOY INVARIANCE: never closed, never changed, never read!
        assert real_backend.is_process_alive(decoy_pid, decoy_ctime) is True
        assert real_backend.list_owned_windows(decoy_pid) == [decoy_hwnd]
        live_decoy_text = real_backend.read_edit_text(decoy_pid, decoy_hwnd)
        assert live_decoy_text.replace("\r\n", "\n") == decoy_sentinel.replace("\r\n", "\n")

        audit_text = audit_path.read_text(encoding="utf-8")
        all_llm_dump = str(llm_turn1.seen_messages) + str(llm_turn2.seen_messages)
        for secret_fragment in ("GHI_CHU_MOI_CHUA_LUU", "98765", "TUYỆT ĐỐI KHÔNG ĐƯỢC ĐỌC"):
            assert secret_fragment not in all_llm_dump
            assert secret_fragment not in str(out1.tool_trace)
            assert secret_fragment not in str(out2.tool_trace)
            assert secret_fragment not in audit_text

    finally:
        # Clean up agent's own PID if anything aborted early, then clean up ONLY our decoy PID
        agent_session.cleanup(allow_force_kill_unsaved=True)
        if decoy_pid is not None and decoy_ctime is not None:
            real_backend.terminate_process(decoy_pid, decoy_ctime)

    after_notepads = real_backend.list_notepad_processes()
    assert after_notepads == before_notepads


@pytest.mark.parametrize("race_boundary", ["save_as_shortcut", "save_as_filename_edit"])
def test_stage2_real_notepad_focus_race_never_affects_foreign_decoy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    race_boundary: str,
):
    """Mandatory B6 security test: deterministic foreground steal to decoy right before Save As trigger & filename edit."""
    import ctypes
    from ctypes import wintypes
    import time

    import pywinauto.keyboard as pw_keyboard
    import tools.notepad as notepad_mod

    user32 = ctypes.windll.user32
    real_backend = PywinautoUiaBackend()
    before_notepads = real_backend.list_notepad_processes()

    decoy_sentinel = (
        "GHI_CHU_MOI_TIENG_VIET_CHUA_LUU_778899\r\n"
        "Dòng 2: ă, â, đ, ê, ô, ơ, ư — BẢN NHÁP CÁ NHÂN KHÔNG ĐƯỢC MẤT!"
    )
    expected_decoy_bytes = decoy_sentinel.replace("\r\n", "\n").encode("utf-8")

    decoy_pid: int | None = None
    decoy_ctime: float | None = None
    agent_session = NotepadSession(backend=real_backend, timeout_s=3.0)

    ws = tmp_path / "ws_race"
    ws.mkdir()
    (ws / "nguon_co_san.txt").write_text("Nội dung tệp mở sẵn ban đầu", encoding="utf-8")

    try:
        # 1. Open real foreign decoy Notepad window containing unsaved Vietnamese text
        decoy_pid, decoy_ctime = real_backend.spawn_notepad(None, 10.0)
        decoy_hwnd = real_backend.wait_main_window(decoy_pid, 10.0)
        real_backend.write_edit_text(decoy_pid, decoy_hwnd, decoy_sentinel)
        decoy_win = real_backend._connect_main_window(decoy_pid, hwnd=decoy_hwnd)
        initial_decoy_title = str(decoy_win.window_text())

        assert (
            real_backend.read_edit_text(decoy_pid, decoy_hwnd).replace("\r\n", "\n").encode("utf-8")
            == expected_decoy_bytes
        )
        assert real_backend.list_child_dialogs(decoy_pid, decoy_hwnd) == []

        # 2. Open separate Agent-owned Notepad process on an existing file (requires EN_CHANGE on Save As)
        r_open = open_notepad(agent_session, ws, path="nguon_co_san.txt")
        assert r_open.ok is True
        assert agent_session.owned_pid is not None
        assert agent_session.owned_pid != decoy_pid
        assert agent_session.owned_hwnd != decoy_hwnd

        agent_text = "Nội dung tiếng Việt của Agent lưu an toàn dưới focus race: ĐẠT 100%."
        assert notepad_type(agent_session, agent_text).ok is True

        race_triggered = {"count": 0}

        def _force_decoy_foreground() -> None:
            fg_hwnd = user32.GetForegroundWindow()
            fg_tid = user32.GetWindowThreadProcessId(wintypes.HWND(fg_hwnd), None) if fg_hwnd else 0
            cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
            attached = False
            if fg_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            try:
                user32.BringWindowToTop(wintypes.HWND(decoy_hwnd))
                user32.SetForegroundWindow(wintypes.HWND(decoy_hwnd))
            finally:
                if attached:
                    user32.AttachThreadInput(cur_tid, fg_tid, False)
            try:
                decoy_win.set_focus()
            except Exception:
                pass
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                if int(user32.GetForegroundWindow()) == decoy_hwnd:
                    break
                time.sleep(0.02)
            race_triggered["count"] += 1

        # Hook A (catches legacy global SendInput right AFTER pywinauto completes set_focus()):
        orig_send_keys = pw_keyboard.send_keys
        global_send_keys_calls: list[str] = []

        def _raced_send_keys(keys: str, *args: Any, **kwargs: Any) -> Any:
            global_send_keys_calls.append(keys)
            if race_boundary == "save_as_shortcut" and keys == "^+s":
                _force_decoy_foreground()
            elif race_boundary == "save_as_filename_edit" and keys != "^+s":
                _force_decoy_foreground()
            return orig_send_keys(keys, *args, **kwargs)

        monkeypatch.setattr(pw_keyboard, "send_keys", _raced_send_keys)

        # Hook B (also switches foreground to decoy at the exact same boundaries when SendInput is eliminated):
        if race_boundary == "save_as_shortcut":
            _force_decoy_foreground()
        else:
            orig_classify = notepad_mod._classify_dialog_controls
            switched_on_dialog = {"done": False}

            def _raced_classify(dlg: Any) -> dict[str, Any]:
                info = orig_classify(dlg)
                if info["kind"] == "save_as" and not switched_on_dialog["done"]:
                    switched_on_dialog["done"] = True
                    _force_decoy_foreground()
                return info

            monkeypatch.setattr(notepad_mod, "_classify_dialog_controls", _raced_classify)

        # 3. Execute notepad_save_as under active focus race
        r_save = notepad_save_as(agent_session, ws, "ket_qua_focus_race.txt", overwrite_approved=False)

        # 4. Verify decoy was NEVER affected (check decoy first so RED exposes the exact decoy corruption!)
        assert race_triggered["count"] >= 1
        assert real_backend.is_process_alive(decoy_pid, decoy_ctime) is True
        assert real_backend.list_owned_windows(decoy_pid) == [decoy_hwnd]

        decoy_dialogs = real_backend.list_child_dialogs(decoy_pid, decoy_hwnd)
        assert decoy_dialogs == [], (
            f"VULNERABILITY REPRODUCED ({race_boundary}): foreign decoy Notepad opened modal dialog(s): {decoy_dialogs}"
        )

        live_decoy_bytes = (
            real_backend.read_edit_text(decoy_pid, decoy_hwnd).replace("\r\n", "\n").encode("utf-8")
        )
        assert live_decoy_bytes == expected_decoy_bytes, (
            f"VULNERABILITY REPRODUCED ({race_boundary}): foreign decoy unsaved Vietnamese text changed "
            f"from {len(expected_decoy_bytes)} bytes to {len(live_decoy_bytes)} bytes ({live_decoy_bytes!r})"
        )
        assert str(decoy_win.window_text()) == initial_decoy_title

        # 5. Verify Agent-owned Notepad saved the intended file and used ZERO global keyboard calls
        assert global_send_keys_calls == []
        assert r_save.ok is True, f"Agent Notepad failed to save file under focus race: {r_save}"
        saved_path = ws / "ket_qua_focus_race.txt"
        assert saved_path.is_file()
        assert saved_path.read_bytes().decode("utf-8").replace("\r\n", "\n") == agent_text
        assert (ws / "nguon_co_san.txt").read_text(encoding="utf-8") == "Nội dung tệp mở sẵn ban đầu"

    finally:
        agent_session.cleanup(allow_force_kill_unsaved=True)
        if decoy_pid is not None and decoy_ctime is not None:
            real_backend.terminate_process(decoy_pid, decoy_ctime)

    assert real_backend.list_notepad_processes() == before_notepads


def test_targeted_win32_helpers_enforce_hwnd_pid_ownership_and_ban_global_input():
    """Verify tools/notepad.py contains zero global input calls and rejects stale or foreign-PID HWNDs."""
    import ast
    import tools.notepad as notepad_mod

    notepad_py = Path(__file__).resolve().parent.parent / "tools" / "notepad.py"
    tree = ast.parse(notepad_py.read_text(encoding="utf-8"), filename=notepad_py.name)

    banned_attrs = {
        "type_keys",
        "send_keys",
        "set_focus",
        "set_edit_text",
        "click",
        "click_input",
        "SendInput",
        "keybd_event",
        "mouse_event",
    }
    found_banned: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr in banned_attrs:
                found_banned.append(f"line {node.lineno}: .{node.func.attr}()")
            elif isinstance(node.func, ast.Name) and node.func.id in banned_attrs:
                found_banned.append(f"line {node.lineno}: {node.func.id}()")

    assert found_banned == [], f"Global keyboard/mouse/focus calls remain in tools/notepad.py: {found_banned}"
    assert hasattr(notepad_mod, "_verify_owned_hwnd")

    # 1. Zero / stale invalid HWND must be rejected immediately
    with pytest.raises(NotepadUiaError, match="Stale or invalid HWND"):
        notepad_mod._verify_owned_hwnd(0, expected_pid=12345)
    with pytest.raises(NotepadUiaError, match="Stale or invalid HWND"):
        notepad_mod._verify_owned_hwnd(0x7FFFDEAD, expected_pid=12345)

    # 2. Real foreign-PID HWND must be rejected by GetWindowThreadProcessId check
    real_backend = PywinautoUiaBackend()
    before = real_backend.list_notepad_processes()
    p1 = c1 = p2 = c2 = None
    try:
        p1, c1 = real_backend.spawn_notepad(None, 10.0)
        h1 = real_backend.wait_main_window(p1, 10.0)
        p2, c2 = real_backend.spawn_notepad(None, 10.0)
        h2 = real_backend.wait_main_window(p2, 10.0)

        # Valid ownership + create_time passes
        assert notepad_mod._verify_owned_hwnd(h1, expected_pid=p1, expected_create_time=c1) == h1

        # Foreign HWND (h2 passed under expected_pid=p1) -> rejected!
        with pytest.raises(NotepadUiaError, match="owned by pid"):
            notepad_mod._verify_owned_hwnd(h2, expected_pid=p1, expected_create_time=c1)

        # Session create_time mismatch (simulated PID reuse) -> rejected!
        with pytest.raises(NotepadUiaError, match="create_time"):
            notepad_mod._verify_owned_hwnd(h1, expected_pid=p1, expected_create_time=c1 + 50.0)

        # Destroyed / stale HWND after process exit -> rejected!
        real_backend.terminate_process(p2, c2)
        p2 = None
        with pytest.raises(NotepadUiaError, match="Stale or invalid HWND"):
            notepad_mod._verify_owned_hwnd(h2, expected_pid=p1)
    finally:
        if p1 is not None and c1 is not None:
            real_backend.terminate_process(p1, c1)
        if p2 is not None and c2 is not None:
            real_backend.terminate_process(p2, c2)
    assert real_backend.list_notepad_processes() == before
