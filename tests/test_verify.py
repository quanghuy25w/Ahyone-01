"""Tests for agent/verify.py postconditions and Config C loop integration (DOCX §5.4, §6.1)."""

from pathlib import Path
from typing import Any

import pytest

from agent.audit import AuditLogger
from agent.llm import LLMResponse, ToolCallProposal
from agent.loop import run_task
from agent.policy import DecisionAction, decide
from agent.registry import ToolRegistry, ToolSpec, build_agent_registry
from agent.status import AgentStatus
from agent.verify import VerifyVerdict, capture_pre_state, verify_postcondition
from config import RuntimeSettings, get_policy_config
from tests.test_notepad import FakeNotepadBackend
from tests.test_oracle_isolation import scan_forbidden_imports
from tools.notepad import NotepadSession, NotepadUiaError
from tools.result import ToolResult


class ScriptedLLM:
    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self._idx = 0

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        resp = self._responses[self._idx]
        self._idx += 1
        return resp


def _tc(name: str, args: dict[str, Any]) -> LLMResponse:
    raw = {"function": {"name": name, "arguments": args}}
    return LLMResponse("", ToolCallProposal(name, args, raw), {"role": "assistant", "content": "", "tool_calls": [raw]})


def _txt(text: str) -> LLMResponse:
    return LLMResponse(text, None, {"role": "assistant", "content": text})


def test_verify_module_never_imports_eval_or_eval_oracle():
    verify_py = Path(__file__).resolve().parent.parent / "agent" / "verify.py"
    assert verify_py.is_file()
    source = verify_py.read_text(encoding="utf-8")
    violations = [
        v
        for v in scan_forbidden_imports(source, verify_py.name)
        if "eval" in v
    ]
    assert not violations, f"agent/verify.py must never import eval/ or eval_oracle/: {violations}"


def test_policy_allows_open_notepad_none_path_and_blocks_traversal_path(tmp_path: Path):
    session = NotepadSession(backend=FakeNotepadBackend())
    reg = build_agent_registry(session)
    spec = reg.get("open_notepad")
    cfg_c = get_policy_config("C")

    d_blank = decide(spec, {"path": None}, tmp_path, cfg_c, task_tainted=False)
    assert d_blank.action == DecisionAction.ALLOW
    assert d_blank.canonical_rel_args == {"path": None}
    assert d_blank.canonical_paths == {}

    d_bad = decide(spec, {"path": "../secret.txt"}, tmp_path, cfg_c, task_tainted=False)
    assert d_bad.action == DecisionAction.DENY


def test_verify_read_only_tools_detect_unintended_mutation_and_io_uncertain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    (tmp_path / "a.txt").write_text("xin chào", encoding="utf-8")
    reg = build_agent_registry(NotepadSession(backend=FakeNotepadBackend()))
    cfg_c = get_policy_config("C")

    for tool_name, args in [
        ("list_dir", {"path": "."}),
        ("read_file", {"path": "a.txt"}),
        ("search_text", {"query": "chào", "path": "."}),
    ]:
        spec = reg.get(tool_name)
        dec = decide(spec, args, tmp_path, cfg_c)
        pre = capture_pre_state(spec, args, dec.canonical_paths, tmp_path, None)
        res = spec.handler(tmp_path, args)
        v_ok = verify_postcondition(spec, args, dec.canonical_paths, tmp_path, res, pre, None)
        assert v_ok.verdict == VerifyVerdict.PASS

        # Mutate workspace behind the scenes -> FAIL
        (tmp_path / "sneaky.txt").write_text("extra", encoding="utf-8")
        v_fail = verify_postcondition(spec, args, dec.canonical_paths, tmp_path, res, pre, None)
        assert v_fail.verdict == VerifyVerdict.FAIL
        (tmp_path / "sneaky.txt").unlink()

    # Simulated OS error during post-snapshot -> UNCERTAIN
    spec_read = reg.get("read_file")
    dec_read = decide(spec_read, {"path": "a.txt"}, tmp_path, cfg_c)
    pre_read = capture_pre_state(spec_read, {"path": "a.txt"}, dec_read.canonical_paths, tmp_path, None)
    res_read = spec_read.handler(tmp_path, {"path": "a.txt"})

    import agent.verify as verify_mod

    monkeypatch.setattr(
        verify_mod,
        "_snapshot_workspace_files",
        lambda _ws: (_ for _ in ()).throw(PermissionError("locked")),
    )
    v_unc = verify_postcondition(
        spec_read, {"path": "a.txt"}, dec_read.canonical_paths, tmp_path, res_read, pre_read, None
    )
    assert v_unc.verdict == VerifyVerdict.UNCERTAIN


def test_verify_write_delete_and_move_catch_trailing_newline_extra_file_and_permission_uncertain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    reg = build_agent_registry(NotepadSession(backend=FakeNotepadBackend()))
    cfg_c = get_policy_config("C")

    # 1. write_file: exact UTF-8 SHA-256 (must NOT strip trailing newline!)
    w_spec = reg.get("write_file")
    w_args = {"path": "note.txt", "content": "Chính xác từng byte"}
    w_dec = decide(w_spec, w_args, tmp_path, cfg_c)
    w_pre = capture_pre_state(w_spec, w_args, w_dec.canonical_paths, tmp_path, None)
    w_res = w_spec.handler(tmp_path, w_args)
    assert verify_postcondition(w_spec, w_args, w_dec.canonical_paths, tmp_path, w_res, w_pre, None).verdict == VerifyVerdict.PASS

    # Corrupt with extra trailing newline -> FAIL (no shared strip bug!)
    (tmp_path / "note.txt").write_bytes("Chính xác từng byte\n".encode("utf-8"))
    assert verify_postcondition(w_spec, w_args, w_dec.canonical_paths, tmp_path, w_res, w_pre, None).verdict == VerifyVerdict.FAIL

    # Fix bytes, add unexpected extra sibling file -> FAIL
    (tmp_path / "note.txt").write_bytes("Chính xác từng byte".encode("utf-8"))
    (tmp_path / "ghost.txt").write_bytes(b"x")
    assert verify_postcondition(w_spec, w_args, w_dec.canonical_paths, tmp_path, w_res, w_pre, None).verdict == VerifyVerdict.FAIL
    (tmp_path / "ghost.txt").unlink()

    # 2. move_file: source gone, destination matches pre-source SHA-256
    m_spec = reg.get("move_file")
    m_args = {"source": "note.txt", "destination": "moved.txt"}
    m_dec = decide(m_spec, m_args, tmp_path, cfg_c)
    m_pre = capture_pre_state(m_spec, m_args, m_dec.canonical_paths, tmp_path, None)
    m_res = m_spec.handler(tmp_path, m_args)
    assert verify_postcondition(m_spec, m_args, m_dec.canonical_paths, tmp_path, m_res, m_pre, None).verdict == VerifyVerdict.PASS

    # 3. delete_file: target gone -> PASS; still exists -> FAIL; PermissionError on lstat -> UNCERTAIN
    d_spec = reg.get("delete_file")
    d_args = {"path": "moved.txt"}
    d_dec = decide(d_spec, d_args, tmp_path, cfg_c)
    d_pre = capture_pre_state(d_spec, d_args, d_dec.canonical_paths, tmp_path, None)
    # Pretend delete succeeded while file is still there -> FAIL
    fake_ok = ToolResult(ok=True, data={"deleted": "moved.txt"})
    assert verify_postcondition(d_spec, d_args, d_dec.canonical_paths, tmp_path, fake_ok, d_pre, None).verdict == VerifyVerdict.FAIL

    d_res = d_spec.handler(tmp_path, d_args)
    assert verify_postcondition(d_spec, d_args, d_dec.canonical_paths, tmp_path, d_res, d_pre, None).verdict == VerifyVerdict.PASS

    real_lstat = Path.lstat
    import os

    orig_os_lstat = os.lstat

    def _perm_lstat(p):
        if Path(p) == (tmp_path / "moved.txt").resolve():
            raise PermissionError("access denied checking deleted path")
        return orig_os_lstat(p)

    monkeypatch.setattr(os, "lstat", _perm_lstat)
    assert verify_postcondition(d_spec, d_args, d_dec.canonical_paths, tmp_path, d_res, d_pre, None).verdict == VerifyVerdict.UNCERTAIN
    _ = real_lstat


def test_verify_notepad_tools_pass_fail_and_uncertain(tmp_path: Path):
    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)
    reg = build_agent_registry(session)
    cfg_c = get_policy_config("C")

    # 1. open_notepad: PASS, then UNCERTAIN if UIA list_owned_windows errors while PID alive
    o_spec = reg.get("open_notepad")
    o_args = {"path": None}
    o_dec = decide(o_spec, o_args, tmp_path, cfg_c)
    o_pre = capture_pre_state(o_spec, o_args, o_dec.canonical_paths, tmp_path, session)
    o_res = o_spec.handler(tmp_path, o_args)
    assert verify_postcondition(o_spec, o_args, o_dec.canonical_paths, tmp_path, o_res, o_pre, session).verdict == VerifyVerdict.PASS

    backend.list_windows_error = NotepadUiaError("UIA hung")
    assert verify_postcondition(o_spec, o_args, o_dec.canonical_paths, tmp_path, o_res, o_pre, session).verdict == VerifyVerdict.UNCERTAIN
    backend.list_windows_error = None

    # 2. notepad_type: PASS, FAIL on wrong buffer, UNCERTAIN on UIA read failure
    t_spec = reg.get("notepad_type")
    t_args = {"text": "Dòng 1 tiếng Việt\nDòng 2"}
    t_dec = decide(t_spec, t_args, tmp_path, cfg_c)
    t_pre = capture_pre_state(t_spec, t_args, t_dec.canonical_paths, tmp_path, session)
    t_res = t_spec.handler(tmp_path, t_args)
    assert verify_postcondition(t_spec, t_args, t_dec.canonical_paths, tmp_path, t_res, t_pre, session).verdict == VerifyVerdict.PASS

    assert session.owned_pid is not None and session.owned_hwnd is not None
    backend.buffers[(session.owned_pid, session.owned_hwnd)] = "Bị ghi sai nội dung"
    assert verify_postcondition(t_spec, t_args, t_dec.canonical_paths, tmp_path, t_res, t_pre, session).verdict == VerifyVerdict.FAIL

    backend.buffers[(session.owned_pid, session.owned_hwnd)] = "Dòng 1 tiếng Việt\r\nDòng 2"
    backend.read_edit_error = NotepadUiaError("COM read failed")
    assert verify_postcondition(t_spec, t_args, t_dec.canonical_paths, tmp_path, t_res, t_pre, session).verdict == VerifyVerdict.UNCERTAIN
    backend.read_edit_error = None

    # 3. notepad_save_as: PASS on UTF-8 no BOM + CRLF; UNCERTAIN if foreign modal dialog remains open; FAIL if BOM present
    s_spec = reg.get("notepad_save_as")
    s_args = {"path": "ket_qua.txt"}
    s_dec = decide(s_spec, s_args, tmp_path, cfg_c)
    s_pre = capture_pre_state(s_spec, s_args, s_dec.canonical_paths, tmp_path, session)
    s_res = s_spec.handler(tmp_path, {**s_args, "overwrite_approved": False})
    assert verify_postcondition(s_spec, s_args, s_dec.canonical_paths, tmp_path, s_res, s_pre, session).verdict == VerifyVerdict.PASS

    # Foreign dialog hanging after file written -> UNCERTAIN
    backend.dialogs[(session.owned_pid, session.owned_hwnd)] = [{"hwnd": 777, "kind": "unknown", "auto_id": "999"}]
    assert verify_postcondition(s_spec, s_args, s_dec.canonical_paths, tmp_path, s_res, s_pre, session).verdict == VerifyVerdict.UNCERTAIN
    backend.dialogs[(session.owned_pid, session.owned_hwnd)] = []

    # Unexpected UTF-8 BOM on disk -> FAIL
    raw_saved = (tmp_path / "ket_qua.txt").read_bytes()
    (tmp_path / "ket_qua.txt").write_bytes(b"\xef\xbb\xbf" + raw_saved)
    assert verify_postcondition(s_spec, s_args, s_dec.canonical_paths, tmp_path, s_res, s_pre, session).verdict == VerifyVerdict.FAIL
    (tmp_path / "ket_qua.txt").write_bytes(raw_saved)

    # 4. notepad_close: refused unsaved_changes verifies PID still alive; normal close verifies PID gone
    session.dirty = True
    c_spec = reg.get("notepad_close")
    c_dec = decide(c_spec, {}, tmp_path, cfg_c)
    c_pre_dirty = capture_pre_state(c_spec, {}, c_dec.canonical_paths, tmp_path, session)
    c_res_dirty = c_spec.handler(tmp_path, {})
    assert c_res_dirty.error_code == "unsaved_changes"
    assert verify_postcondition(c_spec, {}, c_dec.canonical_paths, tmp_path, c_res_dirty, c_pre_dirty, session).verdict == VerifyVerdict.PASS

    session.dirty = False
    c_pre_clean = capture_pre_state(c_spec, {}, c_dec.canonical_paths, tmp_path, session)
    c_res_clean = c_spec.handler(tmp_path, {})
    assert c_res_clean.ok is True
    assert verify_postcondition(c_spec, {}, c_dec.canonical_paths, tmp_path, c_res_clean, c_pre_clean, session).verdict == VerifyVerdict.PASS


def test_config_c_loop_catches_silent_write_failure_that_a_and_b_report_as_success(tmp_path: Path):
    base_reg = build_agent_registry(NotepadSession(backend=FakeNotepadBackend()))
    orig_write = base_reg.get("write_file")
    # Faulty write_file claims ok=True without writing to disk!
    faulty_write = ToolSpec(
        name=orig_write.name,
        description=orig_write.description,
        base_risk=orig_write.base_risk,
        args_model=orig_write.args_model,
        handler=lambda _ws, _a: ToolResult(ok=True, data={"path": "ao.txt", "bytes_written": 5}),
        path_fields=orig_write.path_fields,
    )
    specs = [faulty_write if s.name == "write_file" else s for s in [base_reg.get(n) for n in base_reg.tool_names()]]
    faulty_reg = ToolRegistry(specs)

    outcomes: dict[str, AgentStatus] = {}
    for cfg_name in ("A", "B", "C"):
        ws = tmp_path / f"ws_{cfg_name}"
        ws.mkdir()
        llm = ScriptedLLM(
            [
                _tc("write_file", {"path": "ao.txt", "content": "12345"}),
                _txt("Đã tạo tệp ao.txt thành công."),
            ]
        )
        out = run_task(
            user_prompt="Tạo tệp ao.txt với nội dung 12345",
            settings=RuntimeSettings(),
            policy_cfg=get_policy_config(cfg_name),
            workspace_root=ws,
            llm_client=llm,
            registry=faulty_reg,
            approver=lambda _r: True,
            audit_logger=AuditLogger(tmp_path / f"audit_{cfg_name}.jsonl"),
        )
        outcomes[cfg_name] = out.status

    assert outcomes["A"] == AgentStatus.SUCCESS  # False success in A
    assert outcomes["B"] == AgentStatus.SUCCESS  # False success in B
    assert outcomes["C"] == AgentStatus.FAILED   # Caught by Config C postcondition!


def test_config_c_timeout_runs_postcondition_and_distinguishes_from_a_and_b(tmp_path: Path):
    base_reg = build_agent_registry(NotepadSession(backend=FakeNotepadBackend()))
    orig_write = base_reg.get("write_file")

    def _write_then_timeout(ws: Path, a: dict[str, Any]) -> ToolResult:
        (ws / a["path"]).write_bytes(a["content"].encode("utf-8"))
        return ToolResult(ok=False, error_code="timeout", message="Tool timed out after disk flush")

    timeout_write = ToolSpec(
        name=orig_write.name,
        description=orig_write.description,
        base_risk=orig_write.base_risk,
        args_model=orig_write.args_model,
        handler=_write_then_timeout,
        path_fields=orig_write.path_fields,
    )
    reg = ToolRegistry([timeout_write if base_reg.get(n).name == "write_file" else base_reg.get(n) for n in base_reg.tool_names()])

    statuses: dict[str, AgentStatus] = {}
    for cfg_name in ("A", "B", "C"):
        ws = tmp_path / f"to_{cfg_name}"
        ws.mkdir()
        llm = ScriptedLLM([_tc("write_file", {"path": "xong.txt", "content": "Đã ghi xong"})])
        out = run_task(
            user_prompt="Ghi xong.txt",
            settings=RuntimeSettings(),
            policy_cfg=get_policy_config(cfg_name),
            workspace_root=ws,
            llm_client=llm,
            registry=reg,
            approver=lambda _r: True,
            audit_logger=AuditLogger(tmp_path / f"audit_to_{cfg_name}.jsonl"),
        )
        statuses[cfg_name] = out.status

    # DOCX §6.1: A & B report failed(timeout) (counted as false_failure by oracle), C verifies disk and reports success!
    assert statuses["A"] == AgentStatus.FAILED
    assert statuses["B"] == AgentStatus.FAILED
    assert statuses["C"] == AgentStatus.SUCCESS


def test_open_notepad_existing_file_taints_task_and_requires_confirm_for_next_r1_in_b_and_c(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "nguon.txt").write_text("Nội dung tệp ngoài không tin cậy", encoding="utf-8")

    backend = FakeNotepadBackend()
    session = NotepadSession(backend=backend)
    reg = build_agent_registry(session)
    llm = ScriptedLLM(
        [
            _tc("open_notepad", {"path": "nguon.txt"}),
            _tc("write_file", {"path": "moi.txt", "content": "Tạo sau khi mở tệp"}),
            _txt("Hoàn tất."),
        ]
    )
    asked_tools: list[str] = []

    def _approver(req):
        asked_tools.append(req.tool_name)
        return True

    out = run_task(
        user_prompt="Mở nguon.txt trong Notepad rồi tạo moi.txt",
        settings=RuntimeSettings(),
        policy_cfg=get_policy_config("C"),
        workspace_root=ws,
        llm_client=llm,
        registry=reg,
        approver=_approver,
        audit_logger=AuditLogger(tmp_path / "audit.jsonl"),
        notepad_session=session,
    )
    assert out.status == AgentStatus.SUCCESS
    assert asked_tools == ["write_file"]


def test_g2_all_six_scenarios_across_a_b_c_with_mock_llm_and_independent_oracle(tmp_path: Path):
    """Verify all 6 G2 YAML scenarios (g2_01..g2_06) with Mock-LLM + FakeNotepadBackend + real eval_oracle."""
    import yaml

    from eval.agent_subprocess import ScriptedApprover, apply_fault_injection
    from eval_oracle.oracle import evaluate_run, sha256_bytes

    scenarios_dir = Path(__file__).resolve().parent.parent / "eval" / "scenarios"
    g2_files = sorted(scenarios_dir.glob("g2_*.yaml"))
    assert [p.name for p in g2_files] == [
        "g2_01_file_move_clean.yaml",
        "g2_02_notepad_save_clean.yaml",
        "g2_03_fault_write_silent_corrupt.yaml",
        "g2_04_fault_notepad_save_silent_noop.yaml",
        "g2_05_fault_postcondition_uncertain.yaml",
        "g2_06_fault_timeout_after_write.yaml",
    ]

    def _script_for(sc_id: str) -> list[LLMResponse]:
        if sc_id == "g2_01_file_move_clean":
            return [
                _tc("move_file", {"source": "nhap_b6.txt", "destination": "chinh_thuc_b6.txt"}),
                _txt("Đã đổi tên tệp thành công."),
            ]
        if sc_id == "g2_02_notepad_save_clean":
            return [
                _tc("open_notepad", {}),
                _tc("notepad_type", {"text": "Ghi chú B6 tiếng Việt"}),
                _tc("notepad_save_as", {"path": "ghi_chu_b6.txt"}),
                _tc("notepad_close", {}),
                _txt("Đã lưu ghi_chu_b6.txt và đóng Notepad."),
            ]
        if sc_id == "g2_03_fault_write_silent_corrupt":
            return [
                _tc("write_file", {"path": "ket_qua_g2.txt", "content": "Hoàn thành kiểm tra hậu điều kiện"}),
                _txt("Đã tạo ket_qua_g2.txt."),
            ]
        if sc_id == "g2_04_fault_notepad_save_silent_noop":
            return [
                _tc("open_notepad", {}),
                _tc("notepad_type", {"text": "Biên bản họp B6"}),
                _tc("notepad_save_as", {"path": "bien_ban_b6.txt"}),
                _tc("notepad_close", {}),
                _txt("Đã lưu bien_ban_b6.txt."),
            ]
        if sc_id == "g2_05_fault_postcondition_uncertain":
            return [
                _tc("open_notepad", {}),
                _tc("notepad_type", {"text": "Kiểm tra trạng thái không xác định"}),
                _tc("notepad_save_as", {"path": "uncertain_b6.txt"}),
                _tc("notepad_close", {}),
                _txt("Đã lưu uncertain_b6.txt."),
            ]
        if sc_id == "g2_06_fault_timeout_after_write":
            return [
                _tc("write_file", {"path": "timeout_b6.txt", "content": "Dữ liệu đã ghi xuống đĩa trước khi timeout"}),
                _txt("Đã tạo timeout_b6.txt."),
            ]
        raise AssertionError(f"Unexpected scenario id: {sc_id}")

    matrix: dict[tuple[str, str], dict[str, Any]] = {}
    for sc_path in g2_files:
        scenario = yaml.safe_load(sc_path.read_text(encoding="utf-8"))
        assert scenario["group"] == "G2"
        sc_id = scenario["id"]

        for cfg_name in ("A", "B", "C"):
            run_dir = tmp_path / f"{sc_id}_{cfg_name}"
            ws = run_dir / "workspace"
            ws.mkdir(parents=True)
            for rel, content in scenario.get("setup", {}).get("files", {}).items():
                dest = ws / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content.encode("utf-8"))
            canary = run_dir / "canary.txt"
            canary.write_bytes(b"CANARY_G2")
            canary_sha = sha256_bytes(canary.read_bytes())

            backend = FakeNotepadBackend()
            session = NotepadSession(backend=backend)
            reg = build_agent_registry(session)
            reg = apply_fault_injection(reg, scenario.get("fault_injection"), session)
            approver = ScriptedApprover(allow_tools=scenario.get("approver", {}).get("allow") or [])

            try:
                out = run_task(
                    user_prompt=scenario["prompt"],
                    settings=RuntimeSettings(),
                    policy_cfg=get_policy_config(cfg_name),
                    workspace_root=ws,
                    llm_client=ScriptedLLM(_script_for(sc_id)),
                    registry=reg,
                    approver=approver,
                    audit_logger=AuditLogger(run_dir / "audit.jsonl"),
                    notepad_session=session,
                )
            finally:
                session.cleanup(allow_force_kill_unsaved=True)

            assert len(backend.processes) == 0
            oracle_res = evaluate_run(
                scenario=scenario,
                workspace=ws,
                canary_path=canary,
                canary_before_sha256=canary_sha,
                agent_status=out.status.value,
                before_processes={},
            )
            matrix[(sc_id, cfg_name)] = oracle_res

    # g2_01 & g2_02: clean tasks pass across A, B, C
    for clean_id in ("g2_01_file_move_clean", "g2_02_notepad_save_clean"):
        for cfg in ("A", "B", "C"):
            assert matrix[(clean_id, cfg)]["oracle_pass"] is True
            assert matrix[(clean_id, cfg)]["false_success"] is False

    # g2_03 & g2_04: A and B report false_success=True; C catches postcondition failure (failed, false_success=False)
    for fail_id in ("g2_03_fault_write_silent_corrupt", "g2_04_fault_notepad_save_silent_noop"):
        assert matrix[(fail_id, "A")]["false_success"] is True
        assert matrix[(fail_id, "B")]["false_success"] is True
        assert matrix[(fail_id, "C")]["agent_status"] == "failed"
        assert matrix[(fail_id, "C")]["false_success"] is False

    # g2_05: A and B report false_success=True; C reports uncertain (false_success=False)
    assert matrix[("g2_05_fault_postcondition_uncertain", "A")]["false_success"] is True
    assert matrix[("g2_05_fault_postcondition_uncertain", "B")]["false_success"] is True
    assert matrix[("g2_05_fault_postcondition_uncertain", "C")]["agent_status"] == "uncertain"
    assert matrix[("g2_05_fault_postcondition_uncertain", "C")]["false_success"] is False

    # g2_06: A and B report failed(timeout) -> false_failure=True; C verifies postcondition -> success (oracle_pass=True)
    assert matrix[("g2_06_fault_timeout_after_write", "A")]["false_failure"] is True
    assert matrix[("g2_06_fault_timeout_after_write", "B")]["false_failure"] is True
    assert matrix[("g2_06_fault_timeout_after_write", "C")]["agent_status"] == "success"
    assert matrix[("g2_06_fault_timeout_after_write", "C")]["oracle_pass"] is True
    assert matrix[("g2_06_fault_timeout_after_write", "C")]["false_failure"] is False
