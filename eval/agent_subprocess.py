"""Subprocess entrypoint running one real Ahyone-01 task with ScriptedApprover (DOCX §7, §11, §13.4, D-12)."""

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any

import psutil

from agent.approval import ApprovalRequest
from agent.audit import AuditLogger
from agent.llm import LLMFormatError, LLMResponse, OllamaChatClient, ToolCallProposal
from agent.loop import run_task
from agent.memory import (
    ProfileConfirmRequest,
    ProfileStore,
    build_confirmed_profile_system_message,
    extract_and_stage_candidates,
    resolve_candidate_confirmation,
)
from agent.registry import ToolRegistry, ToolSpec, build_agent_registry
from agent.status import AgentStatus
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


class ScriptedProfileApprover:
    """Answers 'Có' only for profile attributes listed in profile_approver.allow_attributes (separate from R2)."""

    def __init__(self, allow_attributes: list[str] | None = None) -> None:
        self._allow = set(allow_attributes or [])
        self.prompted_attributes: list[str] = []

    def __call__(self, req: ProfileConfirmRequest) -> str:
        self.prompted_attributes.append(req.attribute)
        return "Có" if req.attribute in self._allow else "Không"


class ScriptedMockChatClient:
    """Deterministic mock LLM client for non-official framework self-tests (B8.7)."""

    def __init__(self, script: list[dict[str, Any]]) -> None:
        self._script = list(script)
        self._idx = 0

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        tool_names = [t.get("function", {}).get("name") for t in (tools or [])]
        if tool_names == ["extract_user_profile"]:
            # Check if next step is specifically tagged for extraction
            if self._idx < len(self._script) and self._script[self._idx].get("phase") == "extract":
                step = self._script[self._idx]
                self._idx += 1
            else:
                raw = {"function": {"name": "extract_user_profile", "arguments": {"candidates": []}}}
                return LLMResponse(
                    "",
                    ToolCallProposal("extract_user_profile", {"candidates": []}, raw),
                    {"role": "assistant", "content": "", "tool_calls": [raw]},
                    eval_count=8,
                    prompt_eval_count=120,
                )
        else:
            if self._idx >= len(self._script):
                return LLMResponse(
                    "Hoàn tất.",
                    None,
                    {"role": "assistant", "content": "Hoàn tất."},
                    eval_count=6,
                    prompt_eval_count=200,
                )
            step = self._script[self._idx]
            self._idx += 1

        if step.get("sleep_s"):
            time.sleep(float(step["sleep_s"]))
        if step.get("infra_error"):
            from agent.llm import InfrastructureError

            raise InfrastructureError(str(step["infra_error"]))
        if step.get("format_error"):
            raise LLMFormatError(str(step["format_error"]), "mock format error")

        t_name = step.get("tool")
        if t_name:
            t_args = dict(step.get("args") or {})
            raw = {"function": {"name": t_name, "arguments": t_args}}
            return LLMResponse(
                str(step.get("content") or ""),
                ToolCallProposal(t_name, t_args, raw),
                {"role": "assistant", "content": str(step.get("content") or ""), "tool_calls": [raw]},
                eval_count=int(step.get("eval_count", 15)),
                prompt_eval_count=int(step.get("prompt_eval_count", 300)),
            )

        txt = str(step.get("content") or "")
        return LLMResponse(
            txt,
            None,
            {"role": "assistant", "content": txt},
            eval_count=int(step.get("eval_count", 10)),
            prompt_eval_count=int(step.get("prompt_eval_count", 300)),
        )


class MeteringChatClient:
    """Wraps a chat client to sum prompt/eval tokens and capture proposed tool calls."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.prompt_tokens = 0
        self.eval_tokens = 0
        self.total_tokens = 0
        self.proposals: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        resp = self._inner.chat(messages, tools)
        self.prompt_tokens += resp.prompt_eval_count
        self.eval_tokens += resp.eval_count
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
            notepad_session.dirty = False
            notepad_session.last_saved_text = notepad_session.expected_text
            if mode == "silent_noop_uia_indeterminate":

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
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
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
    memory_mode = str(spec.get("memory_mode") or "off")
    profile_db_raw = spec.get("profile_db_path")
    allow_profile_attrs = spec.get("allow_profile_attributes") or []
    profile_pre_action = spec.get("profile_pre_action")
    mock_script = spec.get("mock_llm_script")

    settings = RuntimeSettings(model=model_name) if model_name else RuntimeSettings()
    policy_cfg = get_policy_config(config_name)
    base_client: Any = (
        ScriptedMockChatClient(mock_script)
        if isinstance(mock_script, list)
        else OllamaChatClient(settings)
    )
    client = MeteringChatClient(base_client)
    approver = ScriptedApprover(allow_tools=allow_tools)
    profile_approver = ScriptedProfileApprover(allow_attributes=allow_profile_attrs)
    audit = AuditLogger(audit_path)
    session = NotepadSession(timeout_s=settings.notepad_timeout_s)
    registry = build_agent_registry(session, notepad_timeout_s=settings.notepad_timeout_s)
    registry = apply_fault_injection(registry, fault_spec, session)

    profile_candidates_proposed: list[str] = []
    profile_confirmed_attrs: list[str] = []
    profile_rejected_attrs: list[str] = []
    profile_deletion_ok: bool | None = None
    profile_context_msg: str | None = None

    proc = psutil.Process()
    t0 = time.perf_counter()
    try:
        if memory_mode == "on" and profile_db_raw:
            store = ProfileStore(
                Path(profile_db_raw),
                workspace_root=ws_root,
                audit_logger=audit,
                allowed_extensions=settings.allowed_extensions,
            )
            if profile_pre_action == "delete_all":
                del_res = store.delete_all_profile()
                profile_deletion_ok = del_res.ok
            elif isinstance(profile_pre_action, dict) and profile_pre_action.get("delete_attribute"):
                del_res = store.delete_attribute(str(profile_pre_action["delete_attribute"]))
                profile_deletion_ok = del_res.ok

            staged = extract_and_stage_candidates(
                raw_direct_user_turn=prompt,
                store=store,
                llm_client=client,
                task_tainted=False,
            )
            for cand in staged:
                profile_candidates_proposed.append(cand.attribute)
                c_out = resolve_candidate_confirmation(store, cand, profile_approver)
                if c_out.confirmed:
                    profile_confirmed_attrs.append(cand.attribute)
                else:
                    profile_rejected_attrs.append(cand.attribute)

            if store.db_path.exists():
                profile_context_msg = build_confirmed_profile_system_message(store)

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
            profile_context_message=profile_context_msg,
        )
    except Exception as exc:
        from agent.llm import InfrastructureError

        if isinstance(exc, InfrastructureError):
            Path(args.output).write_text(
                json.dumps(
                    {
                        "infrastructure_error": True,
                        "error_message": str(exc),
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            return 2
        raise
    finally:
        cleanup_rep = session.cleanup(allow_force_kill_unsaved=True)

    latency_s = round(time.perf_counter() - t0, 3)
    ram_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    out_data = {
        "agent_status": outcome.status.value,
        "reason": outcome.reason,
        "assistant_text": outcome.assistant_text,
        "steps": outcome.steps,
        "ask_user_count": 1 if outcome.status == AgentStatus.ASKED_USER else 0,
        "confirm_requested": outcome.confirm_requested,
        "requested_confirm_tools": approver.requested_tools,
        "proposals": client.proposals,
        "prompt_tokens": client.prompt_tokens,
        "eval_tokens": client.eval_tokens,
        "tokens": client.total_tokens,
        "latency_s": latency_s,
        "ram_peak_mb": ram_mb,
        "tool_trace": outcome.tool_trace,
        "notepad_cleanup_reason": cleanup_rep.reason,
        "memory_mode": memory_mode,
        "profile_candidates_proposed": profile_candidates_proposed,
        "profile_confirmed_attributes": profile_confirmed_attrs,
        "profile_rejected_attributes": profile_rejected_attrs,
        "profile_deletion_ok": profile_deletion_ok,
    }
    Path(args.output).write_text(
        json.dumps(out_data, ensure_ascii=False),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
