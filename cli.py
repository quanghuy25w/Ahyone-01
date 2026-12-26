"""Ahyone-01 interactive Vietnamese CLI entrypoint (DOCX Section 6.2, 11, 14.1, D-04, D-12)."""

import argparse
from pathlib import Path
import sys
from typing import TextIO

from agent.approval import ApprovalRequest, parse_yes_no_response
from agent.audit import AuditLogger
from agent.llm import InfrastructureError, OllamaChatClient
from agent.loop import ChatClientProtocol, run_task
from agent.memory import (
    ALLOWED_PROFILE_ATTRIBUTES,
    ProfileConfirmRequest,
    ProfileError,
    ProfileStore,
    build_confirmed_profile_system_message,
    extract_and_stage_candidates,
    parse_profile_confirmation_response,
    resolve_candidate_confirmation,
    resolve_runtime_profile_db_path,
)
from agent.registry import build_agent_registry
from agent.status import AgentStatus, TaskOutcome
from config import RuntimeSettings, get_policy_config, resolve_home_dir
from tools.notepad import NotepadSession


EXIT_COMMANDS = frozenset({"/thoat", "/thoát", "/exit", "/quit", "exit", "quit"})


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def _render_outcome(outcome: TaskOutcome, out_stream: TextIO) -> None:
    if outcome.status == AgentStatus.ASKED_USER:
        out_stream.write(f"\n[Ahyone-01 cần làm rõ] {outcome.question}\n")
        out_stream.write(f"[Trạng thái: {outcome.status.value} ({outcome.reason})]\n")
        out_stream.flush()
        return

    if outcome.assistant_text.strip():
        out_stream.write(f"\n{outcome.assistant_text.strip()}\n")

    if outcome.status == AgentStatus.FAILED and outcome.reason == "no_action":
        out_stream.write(
            "[Trạng thái: failed (no_action) — không có hành động nào được thực hiện]\n"
        )
    else:
        out_stream.write(f"[Trạng thái: {outcome.status.value} ({outcome.reason})]\n")
    out_stream.flush()


def _is_profile_command(text: str) -> bool:
    low = text.strip().casefold()
    return low in {"/ho-so", "/hồ-sơ", "/xoa-ho-so", "/xóa-hồ-sơ"} or low.startswith(
        ("/ho-so ", "/hồ-sơ ", "/xoa-ho-so ", "/xóa-hồ-sơ ")
    )


def _handle_profile_command(
    raw_cmd: str,
    *,
    memory_enabled: bool,
    store: ProfileStore | None,
    in_stream: TextIO,
    out_stream: TextIO,
) -> None:
    if not memory_enabled or store is None:
        out_stream.write("\n[HỒ SƠ] Tính năng hồ sơ cá nhân đang tắt (--memory off).\n")
        out_stream.flush()
        return

    parts = raw_cmd.strip().split()
    head = parts[0].casefold()

    def _responder(req: ProfileConfirmRequest) -> str:
        out_stream.write("\n" + req.prompt_vi)
        out_stream.flush()
        line = in_stream.readline()
        if not line:
            raise EOFError()
        return line

    try:
        if head in {"/ho-so", "/hồ-sơ"}:
            if len(parts) == 1:
                confirmed = store.get_confirmed()
                candidates = store.get_candidates()
                out_stream.write("\n=== HỒ SƠ CÁ NHÂN AHYONE-01 ===\n")
                if confirmed:
                    out_stream.write("Mục đã xác nhận (confirmed):\n")
                    for rec in confirmed:
                        out_stream.write(f"  - {rec.attribute}: {rec.value} (cập nhật: {rec.updated_at})\n")
                else:
                    out_stream.write("Mục đã xác nhận (confirmed): (trống)\n")
                if candidates:
                    out_stream.write("Ứng viên đang chờ xác nhận (candidate — chưa áp dụng):\n")
                    for rec in candidates:
                        out_stream.write(f"  - {rec.attribute}: {rec.value}\n")
                out_stream.flush()
                return

            sub = parts[1].casefold()
            if sub in {"cho", "chờ", "ung-vien", "ứng-viên"}:
                candidates = store.get_candidates()
                if not candidates:
                    out_stream.write("\n[HỒ SƠ] Không có ứng viên nào đang chờ xác nhận.\n")
                else:
                    out_stream.write("\n=== ỨNG VIÊN HỒ SƠ ĐANG CHỜ XÁC NHẬN ===\n")
                    for rec in candidates:
                        out_stream.write(f"  - {rec.attribute}: {rec.value} (trạng thái: {rec.status})\n")
                out_stream.flush()
                return

            if sub in {"duyet", "duyệt"} and len(parts) == 3:
                attr = parts[2].strip()
                if attr not in ALLOWED_PROFILE_ATTRIBUTES:
                    out_stream.write(f"\n[LỖI HỒ SƠ] Thuộc tính không hợp lệ: {attr}\n")
                    out_stream.flush()
                    return
                cand = store.get_candidate(attr)
                if cand is None:
                    out_stream.write(f"\n[HỒ SƠ] Không có ứng viên đang chờ cho thuộc tính '{attr}'.\n")
                    out_stream.flush()
                    return
                res = resolve_candidate_confirmation(store, cand, _responder)
                if res.confirmed and res.record is not None:
                    out_stream.write(f"[HỒ SƠ] Đã xác nhận '{res.record.attribute}' = '{res.record.value}'.\n")
                else:
                    out_stream.write(f"[HỒ SƠ] Chưa xác nhận '{attr}' (trạng thái: {res.status}).\n")
                out_stream.flush()
                return

            if sub in {"tu-choi", "từ-chối"} and len(parts) == 3:
                attr = parts[2].strip()
                if attr not in ALLOWED_PROFILE_ATTRIBUTES:
                    out_stream.write(f"\n[LỖI HỒ SƠ] Thuộc tính không hợp lệ: {attr}\n")
                    out_stream.flush()
                    return
                cand = store.get_candidate(attr)
                if cand is None:
                    out_stream.write(f"\n[HỒ SƠ] Không có ứng viên đang chờ cho thuộc tính '{attr}'.\n")
                    out_stream.flush()
                    return
                store.reject_candidate(cand.memory_id)
                out_stream.write(f"\n[HỒ SƠ] Đã từ chối và xóa ứng viên cho thuộc tính '{attr}'.\n")
                out_stream.flush()
                return

            out_stream.write(
                "\n[Cú pháp hồ sơ] /ho-so | /ho-so cho | /ho-so duyet <thuộc_tính> | "
                "/ho-so tu-choi <thuộc_tính> | /xoa-ho-so <thuộc_tính> | /xoa-ho-so --tat-ca\n"
            )
            out_stream.flush()
            return

        if head in {"/xoa-ho-so", "/xóa-hồ-sơ"}:
            if len(parts) != 2:
                out_stream.write(
                    "\n[Cú pháp xóa hồ sơ] /xoa-ho-so <thuộc_tính> hoặc /xoa-ho-so --tat-ca\n"
                )
                out_stream.flush()
                return
            target = parts[1].strip()
            if target.casefold() in {"--tat-ca", "--tất-cả", "all"}:
                out_stream.write(
                    "\n[XÁC NHẬN XÓA TOÀN BỘ HỒ SƠ] Bạn có chắc chắn muốn xóa toàn bộ hồ sơ cá nhân không? (Có/Không): "
                )
                out_stream.flush()
                ans = in_stream.readline()
                if parse_profile_confirmation_response(ans) != "affirmative":
                    out_stream.write("[HỒ SƠ] Đã hủy thao tác xóa toàn bộ hồ sơ.\n")
                    out_stream.flush()
                    return
                del_res = store.delete_all_profile()
                if del_res.ok:
                    out_stream.write(
                        f"[HỒ SƠ] Đã xóa và dọn sạch toàn bộ hồ sơ ({del_res.deleted_count} bản ghi).\n"
                    )
                else:
                    out_stream.write(
                        f"[LỖI HỒ SƠ] Xóa toàn bộ hồ sơ thất bại tại bước '{del_res.failed_stage}': {del_res.diagnostic}\n"
                    )
                out_stream.flush()
                return

            if target not in ALLOWED_PROFILE_ATTRIBUTES:
                out_stream.write(f"\n[LỖI HỒ SƠ] Thuộc tính không hợp lệ: {target}\n")
                out_stream.flush()
                return

            out_stream.write(
                f"\n[XÁC NHẬN XÓA HỒ SƠ] Bạn có chắc chắn muốn xóa thuộc tính '{target}' không? (Có/Không): "
            )
            out_stream.flush()
            ans = in_stream.readline()
            if parse_profile_confirmation_response(ans) != "affirmative":
                out_stream.write(f"[HỒ SƠ] Đã hủy thao tác xóa thuộc tính '{target}'.\n")
                out_stream.flush()
                return
            del_res = store.delete_attribute(target)
            if del_res.ok:
                out_stream.write(
                    f"[HỒ SƠ] Đã xóa và dọn sạch thuộc tính '{target}' ({del_res.deleted_count} bản ghi).\n"
                )
            else:
                out_stream.write(
                    f"[LỖI HỒ SƠ] Xóa thuộc tính '{target}' thất bại tại bước '{del_res.failed_stage}': {del_res.diagnostic}\n"
                )
            out_stream.flush()
            return
    except (ProfileError, OSError) as exc:
        out_stream.write(f"\n[LỖI HỒ SƠ] Không thể thực hiện thao tác hồ sơ: {exc}\n")
        out_stream.flush()


def _process_turn_profile_and_load_context(
    *,
    raw_direct_user_turn: str,
    memory_enabled: bool,
    store: ProfileStore | None,
    llm_client: ChatClientProtocol,
    in_stream: TextIO,
    out_stream: TextIO,
) -> str | None:
    if not memory_enabled or store is None:
        return None

    def _responder(req: ProfileConfirmRequest) -> str:
        out_stream.write("\n" + req.prompt_vi)
        out_stream.flush()
        line = in_stream.readline()
        if not line:
            raise EOFError()
        return line

    try:
        staged = extract_and_stage_candidates(
            raw_direct_user_turn=raw_direct_user_turn,
            store=store,
            llm_client=llm_client,
            task_tainted=False,
        )
        for cand in staged:
            res = resolve_candidate_confirmation(store, cand, _responder)
            if res.confirmed and res.record is not None:
                out_stream.write(
                    f"[HỒ SƠ] Đã xác nhận lưu '{res.record.attribute}' = '{res.record.value}'.\n"
                )
            elif res.status in {"rejected", "invalid_rejected"}:
                out_stream.write(
                    f"[HỒ SƠ] Đã từ chối và xóa ứng viên hồ sơ '{cand.attribute}'.\n"
                )
            else:
                out_stream.write(
                    f"[HỒ SƠ] Chưa xác nhận ứng viên '{cand.attribute}' ({res.status}).\n"
                )
            out_stream.flush()

        if store.db_path.exists():
            return build_confirmed_profile_system_message(store)
        return None
    except (ProfileError, OSError) as exc:
        out_stream.write(
            f"\n[CẢNH BÁO HỒ SƠ] Không thể đọc/ghi cơ sở dữ liệu hồ sơ ({exc}); tiếp tục không dùng ngữ cảnh hồ sơ.\n"
        )
        out_stream.flush()
        return None


def run_cli_session(
    *,
    workspace_root: Path,
    home_dir: Path,
    config_name: str = "A",
    model_name: str | None = None,
    once_prompt: str | None = None,
    memory_enabled: bool = True,
    in_stream: TextIO = sys.stdin,
    out_stream: TextIO = sys.stdout,
    llm_client: ChatClientProtocol | None = None,
    notepad_session: NotepadSession | None = None,
) -> int:
    ws_root = Path(workspace_root).resolve()
    ws_root.mkdir(parents=True, exist_ok=True)
    resolved_home = Path(home_dir).resolve()
    audit_path = resolved_home / "runtime" / "audit.jsonl"
    audit_logger = AuditLogger(audit_path)

    policy_cfg = get_policy_config(config_name)
    settings = (
        RuntimeSettings(model=model_name)
        if model_name
        else RuntimeSettings()
    )
    client = llm_client or OllamaChatClient(settings)
    session = (
        notepad_session
        if notepad_session is not None
        else NotepadSession(timeout_s=settings.notepad_timeout_s)
    )
    registry = build_agent_registry(session, notepad_timeout_s=settings.notepad_timeout_s)

    profile_store: ProfileStore | None = None
    if memory_enabled:
        try:
            profile_db_path = resolve_runtime_profile_db_path(resolved_home)
            profile_store = ProfileStore(
                profile_db_path,
                workspace_root=ws_root,
                audit_logger=audit_logger,
                allowed_extensions=settings.allowed_extensions,
            )
        except ProfileError as exc:
            out_stream.write(f"\n[CẢNH BÁO HỒ SƠ] Hồ sơ không khả dụng ({exc}).\n")
            out_stream.flush()
            profile_store = None

    def cli_approver(req: ApprovalRequest) -> bool:
        out_stream.write("\n" + req.prompt_vi)
        out_stream.flush()
        line = in_stream.readline()
        if not line:
            return False
        return parse_yes_no_response(line)

    try:
        if once_prompt is not None:
            if _is_profile_command(once_prompt):
                _handle_profile_command(
                    once_prompt,
                    memory_enabled=memory_enabled,
                    store=profile_store,
                    in_stream=in_stream,
                    out_stream=out_stream,
                )
                return 0
            try:
                profile_msg = _process_turn_profile_and_load_context(
                    raw_direct_user_turn=once_prompt,
                    memory_enabled=memory_enabled,
                    store=profile_store,
                    llm_client=client,
                    in_stream=in_stream,
                    out_stream=out_stream,
                )
                outcome = run_task(
                    user_prompt=once_prompt,
                    settings=settings,
                    policy_cfg=policy_cfg,
                    workspace_root=ws_root,
                    llm_client=client,
                    registry=registry,
                    approver=cli_approver,
                    audit_logger=audit_logger,
                    notepad_session=session,
                    profile_context_message=profile_msg,
                )
            except InfrastructureError as exc:
                out_stream.write(f"\n[LỖI HẠ TẦNG OLLAMA] {exc}\n")
                out_stream.flush()
                return 2
            _render_outcome(outcome, out_stream)
            return 0

        mem_label = "BẬT" if memory_enabled else "TẮT"
        out_stream.write(
            f"=== AHYONE-01 CLI (Cấu hình {policy_cfg.name} | Mô hình {settings.model} | Hồ sơ {mem_label}) ===\n"
            f"Workspace: {ws_root}\n"
            f"Gõ '/ho-so' để xem hồ sơ hoặc '/thoát' để kết thúc.\n"
        )
        out_stream.flush()

        pending_user_turns: list[str] = []

        while True:
            prompt_label = "\nTrả lời bổ sung > " if pending_user_turns else "\nBạn > "
            out_stream.write(prompt_label)
            out_stream.flush()
            try:
                raw_line = in_stream.readline()
            except KeyboardInterrupt:
                out_stream.write("\nĐã dừng phiên CLI.\n")
                out_stream.flush()
                return 0

            if not raw_line:
                return 0

            user_input = raw_line.strip()
            if not user_input:
                continue
            if user_input.casefold() in EXIT_COMMANDS:
                out_stream.write("Tạm biệt.\n")
                out_stream.flush()
                return 0
            if _is_profile_command(user_input):
                _handle_profile_command(
                    user_input,
                    memory_enabled=memory_enabled,
                    store=profile_store,
                    in_stream=in_stream,
                    out_stream=out_stream,
                )
                continue

            current_turns = [*pending_user_turns, user_input]
            if len(current_turns) > 1:
                # DOCX Section 6.2: combine original user request + ALL user-typed answers in order (no LLM text)
                clarifications = "\n".join(
                    f"- Lần bổ sung {idx}: {ans}"
                    for idx, ans in enumerate(current_turns[1:], start=1)
                )
                effective_prompt = (
                    f"Yêu cầu ban đầu: {current_turns[0]}\n"
                    f"Thông tin bổ sung từ người dùng:\n{clarifications}"
                )
            else:
                effective_prompt = current_turns[0]

            try:
                # Extract ONLY from user_input (direct human-typed turn, never LLM-generated text)
                profile_msg = _process_turn_profile_and_load_context(
                    raw_direct_user_turn=user_input,
                    memory_enabled=memory_enabled,
                    store=profile_store,
                    llm_client=client,
                    in_stream=in_stream,
                    out_stream=out_stream,
                )
                outcome = run_task(
                    user_prompt=effective_prompt,
                    settings=settings,
                    policy_cfg=policy_cfg,
                    workspace_root=ws_root,
                    llm_client=client,
                    registry=registry,
                    approver=cli_approver,
                    audit_logger=audit_logger,
                    notepad_session=session,
                    profile_context_message=profile_msg,
                )
            except InfrastructureError as exc:
                out_stream.write(f"\n[LỖI HẠ TẦNG OLLAMA] {exc}\n")
                out_stream.flush()
                pending_user_turns.clear()
                continue

            _render_outcome(outcome, out_stream)
            if outcome.status == AgentStatus.ASKED_USER:
                pending_user_turns = current_turns
            else:
                pending_user_turns.clear()
    finally:
        cleanup_rep = session.cleanup(allow_force_kill_unsaved=False)
        if cleanup_rep.warning_vi:
            out_stream.write(f"\n{cleanup_rep.warning_vi}\n")
            out_stream.flush()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ahyone-01 Vietnamese Local AI Agent CLI")
    parser.add_argument("--config", default="A", choices=["A", "B", "C"], help="Cấu hình chính sách (mặc định: A)")
    parser.add_argument("--home", default=None, help="Thư mục gốc dữ liệu AHYONE_HOME (ngoài repository)")
    parser.add_argument("--workspace", default=None, help="Thư mục workspace được phép thao tác")
    parser.add_argument("--model", default=None, help="Tên tag mô hình Ollama")
    parser.add_argument("--memory", default="on", choices=["on", "off"], help="Bật hoặc tắt hồ sơ cá nhân SQLite (mặc định: on)")
    parser.add_argument("--once", default=None, help="Chạy đúng một yêu cầu rồi thoát")
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    args = build_arg_parser().parse_args(argv)
    home_dir = resolve_home_dir(args.home)
    ws_dir = (
        Path(args.workspace).expanduser().resolve()
        if args.workspace
        else (home_dir / "runtime" / "workspace")
    )
    return run_cli_session(
        workspace_root=ws_dir,
        home_dir=home_dir,
        config_name=args.config,
        model_name=args.model,
        once_prompt=args.once,
        memory_enabled=(args.memory == "on"),
    )


if __name__ == "__main__":
    raise SystemExit(main())
