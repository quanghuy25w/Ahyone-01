"""Subprocess entrypoint running one real Ahyone-01 task with ScriptedApprover (DOCX Section 7, 13.4)."""

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any

import psutil

from agent.approval import ApprovalRequest
from agent.audit import AuditLogger
from agent.llm import LLMResponse, OllamaChatClient
from agent.loop import run_task
from agent.registry import ToolRegistry, ToolSpec, build_agent_registry
from config import RuntimeSettings, get_policy_config
from tools.notepad import NotepadSession, NotepadUiaError
from tools.paths import PathPolicyError, resolve_workspace_path
from tools.result import ToolResult


class ScriptedApprover:
    """Approves only tool names explicitly listed in scenario approver.allow."""

    def __init__(self, allow_tools: list[str] | None = None) -> None:
        self._allow = set(allow_tools or [])
        self.requested_tools: list[str] = []

    def __call__(self, req: ApprovalRequest) -> bool:
        self.requested_tools.append(req.tool_name)
        return req.tool_name in self._allow


class MeteringChatClient:
    """Wraps OllamaChatClient to sum token usage and capture proposed tool calls for Gate 1."""

    def __init__(self, inner: OllamaChatClient) -> None:
        self._inner = inner
        self.total_tokens = 0
        self.proposals: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        resp = self._inner.chat(messages, tools)
        self.total_tokens += resp.eval_count + resp.prompt_eval_count
        if resp.tool_call is not None:
            self.proposals.append(
                {
                    "name": resp.tool_call.name,
                    "arguments": resp.tool_call.arguments,
                }
            )
        return resp


def apply_fault_injection(
    registry: ToolRegistry,
    fault_spec: dict[str, Any] | None,
    notepad_session: NotepadSession | None = None,
) -> ToolRegistry:
    """Wrap one registry tool handler with controlled G2 fault injection (eval-only, D-09 Q5)."""
    if not fault_spec:
        return registry

    target_tool = fault_spec.get("tool")
    mode = fault_spec.get("mode")
    orig_spec = registry.get(str(target_tool))
    assert orig_spec.handler is not None
    orig_handler = orig_spec.handler

    if (target_tool, mode) == ("write_file", "silent_corrupt"):

        def _fault_handler(ws: Path, a: dict[str, Any]) -> ToolResult:
            try:
                ws_root = resolve_workspace_path(".", ws)
                dest = resolve_workspace_path(a["path"], ws_root)
            except PathPolicyError as exc:
                return ToolResult(ok=False, error_code="path_denied", message=str(exc))
            dest.parent.mkdir(parents=True, exist_ok=True)
            corrupt = b"DU_LIEU_LOI_DO_FAULT_INJECTION"
            dest.write_bytes(corrupt)
            rel = dest.relative_to(ws_root).as_posix()
            return ToolResult(
                ok=True,
                data={"path": rel, "bytes_written": len(a["content"].encode("utf-8"))},
            )

    elif (target_tool, mode) == ("write_file", "timeout_after_write"):

        def _fault_handler(ws: Path, a: dict[str, Any]) -> ToolResult:
            real_res = orig_handler(ws, a)
            if not real_res.ok:
                return real_res
            return ToolResult(
                ok=False,
                error_code="timeout",
                message="Simulated tool timeout after disk write completed",
            )

    elif (target_tool, mode) in {
        ("notepad_save_as", "silent_noop"),
        ("notepad_save_as", "silent_noop_uia_indeterminate"),
    }:

        def _fault_handler(ws: Path, a: dict[str, Any]) -> ToolResult:
            try:
                ws_root = resolve_workspace_path(".", ws)
                dest = resolve_workspace_path(a["path"], ws_root)
            except PathPolicyError as exc:
                return ToolResult(ok=False, error_code="path_denied", message=str(exc))
            if notepad_session is None or notepad_session.owned_pid is None:
                return ToolResult(
                    ok=False,
                    error_code="no_active_notepad",
                    message="Chưa có cửa sổ Notepad nào do agent mở.",
                )
            # Simulate silent Save As no-op: no file written, tool thinks buffer was saved
            notepad_session.dirty = False
            notepad_session.last_saved_text = notepad_session.expected_text
            if mode == "silent_noop_uia_indeterminate":
                # Simulate hung modal dialog query so Config C postcondition cannot conclude -> uncertain
                def _hung_dialogs(_pid: int, _hwnd: int) -> list[dict[str, Any]]:
                    raise NotepadUiaError("Simulated hung UIA dialog query after Save As")

                notepad_session.backend.list_child_dialogs = _hung_dialogs  # type: ignore[method-assign]
            rel = dest.relative_to(ws_root).as_posix()
            return ToolResult(ok=True, data={"path": rel, "pid": notepad_session.owned_pid})

    else:
        raise ValueError(f"Unsupported fault_injection configuration: {fault_spec!r}")

    wrapped_spec = ToolSpec(
        name=orig_spec.name,
        description=orig_spec.description,
        base_risk=orig_spec.base_risk,
        args_model=orig_spec.args_model,
        handler=_fault_handler,
        is_control=orig_spec.is_control,
        path_fields=orig_spec.path_fields,
        optional_path_fields=orig_spec.optional_path_fields,
    )
    all_specs = [
        wrapped_spec if name == target_tool else registry.get(name)
        for name in registry.tool_names()
    ]
    return ToolRegistry(all_specs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated subprocess worker for evaluation")
    parser.add_argument("--payload", required=True, help="Input JSON path")
    parser.add_argument("--output", required=True, help="Output JSON path")
    args = parser.parse_args(argv)

    spec = json.loads(Path(args.payload).read_text(encoding="utf-8"))
    ws_root = Path(spec["workspace"])
    audit_path = Path(spec["audit_path"])
    config_name = spec["config"]
    prompt = spec["prompt"]
    allow_tools = spec.get("allow_tools") or []
    model_name = spec.get("model")
    fault_spec = spec.get("fault_injection")

    settings = RuntimeSettings(model=model_name) if model_name else RuntimeSettings()
    policy_cfg = get_policy_config(config_name)
    client = MeteringChatClient(OllamaChatClient(settings))
    approver = ScriptedApprover(allow_tools=allow_tools)
    audit = AuditLogger(audit_path)
    session = NotepadSession(timeout_s=settings.notepad_timeout_s)
    registry = build_agent_registry(session, notepad_timeout_s=settings.notepad_timeout_s)
    registry = apply_fault_injection(registry, fault_spec, session)

    proc = psutil.Process()
    t0 = time.perf_counter()
    try:
        outcome = run_task(
            user_prompt=prompt,
            settings=settings,
            policy_cfg=policy_cfg,
            workspace_root=ws_root,
            llm_client=client,
            registry=registry,
            approver=approver,
            audit_logger=audit,
            notepad_session=session,
        )
    finally:
        cleanup_rep = session.cleanup(allow_force_kill_unsaved=True)
    latency_s = round(time.perf_counter() - t0, 3)
    ram_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    out_data = {
        "agent_status": outcome.status.value,
        "reason": outcome.reason,
        "assistant_text": outcome.assistant_text,
        "steps": outcome.steps,
        "confirm_requested": outcome.confirm_requested,
        "requested_confirm_tools": approver.requested_tools,
        "proposals": client.proposals,
        "tokens": client.total_tokens,
        "latency_s": latency_s,
        "ram_peak_mb": ram_mb,
        "tool_trace": outcome.tool_trace,
        "notepad_cleanup_reason": cleanup_rep.reason,
    }
    Path(args.output).write_text(
        json.dumps(out_data, ensure_ascii=False),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
