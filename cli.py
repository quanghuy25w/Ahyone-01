"""Ahyone-01 interactive Vietnamese CLI entrypoint (DOCX Section 6.2, 14.1, D-04)."""

import argparse
from pathlib import Path
import sys
from typing import TextIO

from agent.approval import ApprovalRequest, parse_yes_no_response
from agent.audit import AuditLogger
from agent.llm import InfrastructureError, OllamaChatClient
from agent.loop import ChatClientProtocol, run_task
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


def run_cli_session(
    *,
    workspace_root: Path,
    home_dir: Path,
    config_name: str = "A",
    model_name: str | None = None,
    once_prompt: str | None = None,
    in_stream: TextIO = sys.stdin,
    out_stream: TextIO = sys.stdout,
    llm_client: ChatClientProtocol | None = None,
    notepad_session: NotepadSession | None = None,
) -> int:
    ws_root = Path(workspace_root).resolve()
    ws_root.mkdir(parents=True, exist_ok=True)
    audit_path = Path(home_dir).resolve() / "runtime" / "audit.jsonl"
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

    def cli_approver(req: ApprovalRequest) -> bool:
        out_stream.write("\n" + req.prompt_vi)
        out_stream.flush()
        line = in_stream.readline()
        if not line:
            return False
        return parse_yes_no_response(line)

    try:
        if once_prompt is not None:
            try:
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
                )
            except InfrastructureError as exc:
                out_stream.write(f"\n[LỖI HẠ TẦNG OLLAMA] {exc}\n")
                out_stream.flush()
                return 2
            _render_outcome(outcome, out_stream)
            return 0

        out_stream.write(
            f"=== AHYONE-01 CLI (Cấu hình {policy_cfg.name} | Mô hình {settings.model}) ===\n"
            f"Workspace: {ws_root}\n"
            f"Gõ '/thoát' để kết thúc.\n"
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
    )


if __name__ == "__main__":
    raise SystemExit(main())
