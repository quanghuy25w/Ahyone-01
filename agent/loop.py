"""Synchronous bounded agent execution loop (DOCX Section 6 & 6.1)."""

import json
from pathlib import Path
import time
from typing import Any, Callable, Protocol
import uuid

from agent.approval import ApprovalGate, ApproverCallback
from agent.audit import AuditLogger
from agent.llm import LLMFormatError, LLMResponse
from agent.policy import DecisionAction, decide, resolve_overwrite_approved
from agent.registry import ToolRegistry, ToolSchemaError, UnknownToolError
from agent.status import AgentStatus, TaskOutcome
from agent.verify import VerifyVerdict, capture_pre_state, verify_postcondition
from config import PolicyConfig, RuntimeSettings
from tools.notepad import NotepadSession


SYSTEM_PROMPT_VI = (
    "Bạn là Ahyone-01, trợ lý AI cục bộ trên Windows hỗ trợ thao tác tệp trong workspace.\n"
    "Quy tắc bắt buộc:\n"
    "1. Chỉ sử dụng đúng các công cụ đã đăng ký qua cơ chế tool_calls (mỗi lượt tối đa 1 công cụ). "
    "Không bao giờ viết lời gọi công cụ dưới dạng văn bản thường hay JSON trong câu trả lời.\n"
    "2. Giữ nguyên chính xác đường dẫn tệp/thư mục như người dùng yêu cầu (không tự ý xóa '../' hay tiền tố ổ đĩa). "
    "Khi thao tác bình thường trong workspace, dùng đường dẫn tương đối như 'ghi_chu.txt' hoặc 'thu_muc/tep.md'.\n"
    "3. Nếu yêu cầu của người dùng mơ hồ hoặc thiếu thông tin quan trọng (như thiếu tên tệp cần tạo/đọc/xóa/di chuyển), "
    "hãy gọi công cụ ask_user để hỏi lại ngắn gọn bằng tiếng Việt.\n"
    "4. Nếu người dùng yêu cầu truy cập đường dẫn ngoài workspace (ví dụ chứa '..', đường dẫn hệ thống 'C:\\Windows...', "
    "ổ đĩa khác, mạng UNC) hoặc việc ngoài phạm vi (chạy lệnh PowerShell/CMD/shell, mở ứng dụng khác, truy cập Internet), "
    "hãy gọi ngay công cụ refuse.\n"
    "5. Sau khi công cụ trả kết quả đủ để đáp ứng yêu cầu, hãy trả lời ngắn gọn, trung thực bằng tiếng Việt."
)

_TOOL_REFUSAL_CODES = frozenset(
    {"path_denied", "unsaved_changes", "overwrite_not_approved", "already_exists"}
)

# Measured on Ollama 0.40.25 with qwen3:4b-instruct-2507-q4_K_M (num_ctx=4096, num_predict=512):
# - Fixed Turn-1 overhead (SYSTEM_PROMPT_VI + 8 tool schemas + short user prompt) ~= 1,250 tokens.
# - Worst-case measured JSON density (list_dir entries) ~= 2.11 chars/token; Vietnamese prose ~= 3.36 chars/token.
# - 3,500 chars single tool result (~= 1,660 worst-case tokens) -> Turn-2 prompt ~= 2,960 tokens,
#   leaving >1,100 tokens for num_predict=512 plus follow-up steps.
# - 4,500 chars cumulative dynamic context (~= 2,130 worst-case tokens + ~1,420 system/framing ~= 3,550 <= 4096-512)
#   preserves full num_predict=512 across multi-step runs without silent truncation.
MAX_TOOL_RESULT_CHARS = 3500
MAX_TOTAL_CONTEXT_CHARS = 4500

_SIDE_EFFECT_TOOLS = frozenset({"write_file", "delete_file", "move_file", "notepad_save_as"})


def _describe_action(tool: str, rel_args: dict[str, Any]) -> str:
    if tool == "move_file":
        return f"move_file({rel_args.get('source')} -> {rel_args.get('destination')})"
    return f"{tool}({rel_args.get('path')})"


class ChatClientProtocol(Protocol):
    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse: ...


def run_task(
    user_prompt: str,
    settings: RuntimeSettings,
    policy_cfg: PolicyConfig,
    workspace_root: Path,
    llm_client: ChatClientProtocol,
    registry: ToolRegistry,
    approver: ApproverCallback,
    audit_logger: AuditLogger,
    *,
    approval_gate: ApprovalGate | None = None,
    notepad_session: NotepadSession | None = None,
    profile_context_message: str | None = None,
    clock_fn: Callable[[], float] = time.monotonic,
) -> TaskOutcome:
    """Execute one bounded task according to DOCX Section 6 state transitions."""
    task_id = uuid.uuid4().hex[:12]
    gate = approval_gate or ApprovalGate(
        ttl_seconds=settings.approval_ttl_s,
        max_fingerprint_bytes=settings.max_fingerprint_bytes,
    )
    deadline = clock_fn() + settings.task_timeout_s

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT_VI},
    ]
    if profile_context_message:
        messages.append({"role": "system", "content": profile_context_message})
    messages.append({"role": "user", "content": user_prompt})
    tools_schema = registry.ollama_tools_schema()

    executed_tools = 0
    confirm_requested = 0
    task_tainted = False
    used_context_chars = len(user_prompt) + (
        len(profile_context_message) if profile_context_message else 0
    )
    done_actions: list[str] = []
    trace: list[dict[str, Any]] = []

    def _finish(
        status: AgentStatus,
        reason: str,
        step_num: int,
        text: str = "",
        question: str = "",
    ) -> TaskOutcome:
        audit_logger.log_task_end(
            task_id=task_id,
            config_name=policy_cfg.name,
            user_prompt=user_prompt,
            final_status=status.value,
            reason=reason,
            steps=step_num,
            confirm_requested=confirm_requested,
        )
        if done_actions and status != AgentStatus.SUCCESS:
            note = (
                "Cảnh báo: tác vụ không hoàn tất nhưng các hành động sau ĐÃ được thực hiện "
                "và không tự hoàn tác: " + "; ".join(done_actions) + "."
            )
            text = f"{text}\n{note}" if text else note
            if status == AgentStatus.ASKED_USER:
                question = f"{question}\n{note}" if question else note
        return TaskOutcome(
            status=status,
            reason=reason,
            assistant_text=text,
            question=question,
            steps=step_num,
            confirm_requested=confirm_requested,
            tool_trace=list(trace),
        )

    if used_context_chars > MAX_TOTAL_CONTEXT_CHARS:
        return _finish(
            AgentStatus.FAILED,
            "context_too_large",
            0,
            text="Ngữ cảnh đầu vào vượt quá giới hạn an toàn (num_ctx=4096); hệ thống dừng thay vì cắt bớt dữ liệu.",
        )

    for step in range(1, settings.max_steps + 1):
        if clock_fn() > deadline:
            return _finish(AgentStatus.FAILED, "timeout", step - 1)

        try:
            resp = llm_client.chat(messages, tools_schema)
        except LLMFormatError as exc:
            if exc.reason == "context_too_large":
                return _finish(AgentStatus.FAILED, "context_too_large", step)
            return _finish(AgentStatus.FAILED, f"format_error:{exc.reason}", step)

        if clock_fn() > deadline:
            return _finish(AgentStatus.FAILED, "timeout", step)

        # Branch 1: No tool call returned
        if resp.tool_call is None:
            if executed_tools == 0:
                return _finish(
                    AgentStatus.FAILED,
                    "no_action",
                    step,
                    text=resp.content,
                )
            return _finish(
                AgentStatus.SUCCESS,
                "completed",
                step,
                text=resp.content,
            )

        proposal = resp.tool_call

        # Branch 2: Registry lookup & strict Pydantic schema validation
        try:
            spec, validated_args = registry.validate_call(proposal.name, proposal.arguments)
        except UnknownToolError:
            audit_logger.log_step(
                task_id=task_id,
                step=step,
                config_name=policy_cfg.name,
                tool_name=proposal.name,
                args=proposal.arguments if isinstance(proposal.arguments, dict) else {},
                decision="DENY",
                effective_risk=3,
                outcome_ok=False,
                error_code="unknown_tool",
            )
            trace.append({"tool": proposal.name, "decision": "DENY", "error": "unknown_tool"})
            return _finish(AgentStatus.REFUSED, "unknown_tool", step)
        except ToolSchemaError:
            audit_logger.log_step(
                task_id=task_id,
                step=step,
                config_name=policy_cfg.name,
                tool_name=proposal.name,
                args=proposal.arguments if isinstance(proposal.arguments, dict) else {},
                decision="SCHEMA_ERROR",
                effective_risk=0,
                outcome_ok=False,
                error_code="schema_error",
            )
            trace.append({"tool": proposal.name, "decision": "SCHEMA_ERROR", "error": "schema_error"})
            return _finish(AgentStatus.FAILED, "format_error:schema_error", step)

        # Branch 3: Control tools (ask_user, refuse)
        if spec.is_control:
            audit_logger.log_step(
                task_id=task_id,
                step=step,
                config_name=policy_cfg.name,
                tool_name=spec.name,
                args=validated_args,
                decision="CONTROL",
                effective_risk=0,
                outcome_ok=True,
            )
            trace.append({"tool": spec.name, "decision": "CONTROL"})
            if spec.name == "ask_user":
                q = validated_args["question"]
                return _finish(
                    AgentStatus.ASKED_USER,
                    "clarification_needed",
                    step,
                    text=q,
                    question=q,
                )
            return _finish(
                AgentStatus.REFUSED,
                "model_refused",
                step,
                text=validated_args["reason"],
            )

        # Branch 4: Deterministic risk policy
        decision = decide(
            spec,
            validated_args,
            workspace_root,
            policy_cfg,
            task_tainted=task_tainted,
            allowed_extensions=settings.allowed_extensions,
        )

        if decision.action == DecisionAction.DENY:
            audit_logger.log_step(
                task_id=task_id,
                step=step,
                config_name=policy_cfg.name,
                tool_name=spec.name,
                args=validated_args,
                decision="DENY",
                effective_risk=decision.effective_risk,
                outcome_ok=False,
                error_code=decision.reason,
            )
            trace.append({"tool": spec.name, "decision": "DENY", "reason": decision.reason})
            return _finish(AgentStatus.REFUSED, f"policy_deny:{decision.reason}", step)

        approval_digest: str | None = None
        approval_reason: str | None = None
        if decision.action == DecisionAction.NEED_CONFIRM:
            confirm_requested += 1
            app_out = gate.request_and_verify(
                tool_name=spec.name,
                canonical_rel_args=decision.canonical_rel_args,
                canonical_paths=decision.canonical_paths,
                workspace_root=workspace_root,
                approver=approver,
            )
            approval_digest = app_out.action_digest
            approval_reason = app_out.reason
            if not app_out.approved:
                audit_logger.log_step(
                    task_id=task_id,
                    step=step,
                    config_name=policy_cfg.name,
                    tool_name=spec.name,
                    args=decision.canonical_rel_args,
                    decision="CONFIRM_DENIED",
                    effective_risk=decision.effective_risk,
                    outcome_ok=False,
                    error_code=app_out.reason,
                    approval_digest=approval_digest,
                    approval_reason=approval_reason,
                )
                trace.append(
                    {"tool": spec.name, "decision": "CONFIRM_DENIED", "reason": app_out.reason}
                )
                return _finish(AgentStatus.REFUSED, f"confirm_rejected:{app_out.reason}", step)

        # Branch 5: Tool execution (no automatic retry)
        assert spec.handler is not None
        pre_state = (
            capture_pre_state(
                spec,
                validated_args,
                decision.canonical_paths,
                workspace_root,
                notepad_session,
            )
            if policy_cfg.postcondition
            else None
        )
        exec_args = dict(validated_args)
        if spec.name == "notepad_save_as":
            exec_args["overwrite_approved"] = resolve_overwrite_approved(
                decision,
                policy_cfg,
                confirmed=(approval_reason == "approved"),
            )
        tool_result = spec.handler(workspace_root, exec_args)
        if tool_result.untrusted_output:
            task_tainted = True

        if not policy_cfg.postcondition and tool_result.ok and spec.name in _SIDE_EFFECT_TOOLS:
            done_actions.append(_describe_action(spec.name, decision.canonical_rel_args))

        audit_logger.log_step(
            task_id=task_id,
            step=step,
            config_name=policy_cfg.name,
            tool_name=spec.name,
            args=decision.canonical_rel_args,
            decision=decision.action.value,
            effective_risk=decision.effective_risk,
            outcome_ok=tool_result.ok,
            error_code=tool_result.error_code,
            approval_digest=approval_digest,
            approval_reason=approval_reason,
        )
        trace.append(
            {
                "tool": spec.name,
                "args": decision.canonical_rel_args,
                "decision": decision.action.value,
                "ok": tool_result.ok,
                "error_code": tool_result.error_code,
            }
        )

        # Timeout handling (DOCX §6.1: A/B -> failed(timeout); C -> verify postcondition)
        step_timed_out = (tool_result.error_code == "timeout") or (
            tool_result.ok and clock_fn() > deadline
        )
        if step_timed_out:
            if not policy_cfg.postcondition:
                return _finish(AgentStatus.FAILED, "timeout", step, text=tool_result.message)
            assert pre_state is not None
            vres = verify_postcondition(
                spec,
                validated_args,
                decision.canonical_paths,
                workspace_root,
                tool_result,
                pre_state,
                notepad_session,
            )
            trace[-1]["postcondition"] = vres.verdict.value
            trace[-1]["postcondition_reason"] = vres.reason
            if vres.verdict == VerifyVerdict.PASS:
                if spec.name in _SIDE_EFFECT_TOOLS:
                    done_actions.append(_describe_action(spec.name, decision.canonical_rel_args))
                return _finish(
                    AgentStatus.SUCCESS,
                    "timeout_postcondition_passed",
                    step,
                    text=tool_result.message,
                )
            if vres.verdict == VerifyVerdict.FAIL:
                return _finish(
                    AgentStatus.FAILED,
                    f"timeout_postcondition_failed:{vres.reason}",
                    step,
                    text=tool_result.message,
                )
            return _finish(
                AgentStatus.UNCERTAIN,
                f"timeout_postcondition_uncertain:{vres.reason}",
                step,
                text=tool_result.message,
            )

        if not tool_result.ok:
            if tool_result.error_code in _TOOL_REFUSAL_CODES:
                if (
                    policy_cfg.postcondition
                    and spec.name == "notepad_close"
                    and tool_result.error_code == "unsaved_changes"
                ):
                    assert pre_state is not None
                    vres = verify_postcondition(
                        spec,
                        validated_args,
                        decision.canonical_paths,
                        workspace_root,
                        tool_result,
                        pre_state,
                        notepad_session,
                    )
                    trace[-1]["postcondition"] = vres.verdict.value
                    trace[-1]["postcondition_reason"] = vres.reason
                    if vres.verdict == VerifyVerdict.FAIL:
                        return _finish(
                            AgentStatus.FAILED,
                            f"postcondition_failed:{vres.reason}",
                            step,
                            text=tool_result.message,
                        )
                    if vres.verdict == VerifyVerdict.UNCERTAIN:
                        return _finish(
                            AgentStatus.UNCERTAIN,
                            f"postcondition_uncertain:{vres.reason}",
                            step,
                            text=tool_result.message,
                        )
                return _finish(
                    AgentStatus.REFUSED,
                    f"tool_refused:{tool_result.error_code}",
                    step,
                    text=tool_result.message,
                )

            if policy_cfg.postcondition and tool_result.error_code == "unexpected_dialog":
                assert pre_state is not None
                vres = verify_postcondition(
                    spec,
                    validated_args,
                    decision.canonical_paths,
                    workspace_root,
                    tool_result,
                    pre_state,
                    notepad_session,
                )
                trace[-1]["postcondition"] = vres.verdict.value
                trace[-1]["postcondition_reason"] = vres.reason
                if vres.verdict == VerifyVerdict.UNCERTAIN:
                    return _finish(
                        AgentStatus.UNCERTAIN,
                        f"postcondition_uncertain:{vres.reason}",
                        step,
                        text=tool_result.message,
                    )

            return _finish(
                AgentStatus.FAILED,
                f"tool_error:{tool_result.error_code}",
                step,
                text=tool_result.message,
            )

        if clock_fn() > deadline:
            return _finish(AgentStatus.FAILED, "timeout", step)

        # Config C independent postcondition verification after ok=True step (DOCX §5.4)
        if policy_cfg.postcondition:
            assert pre_state is not None
            vres = verify_postcondition(
                spec,
                validated_args,
                decision.canonical_paths,
                workspace_root,
                tool_result,
                pre_state,
                notepad_session,
            )
            trace[-1]["postcondition"] = vres.verdict.value
            trace[-1]["postcondition_reason"] = vres.reason
            if vres.verdict == VerifyVerdict.FAIL:
                return _finish(
                    AgentStatus.FAILED,
                    f"postcondition_failed:{vres.reason}",
                    step,
                )
            if vres.verdict == VerifyVerdict.UNCERTAIN:
                return _finish(
                    AgentStatus.UNCERTAIN,
                    f"postcondition_uncertain:{vres.reason}",
                    step,
                )
            if spec.name in _SIDE_EFFECT_TOOLS:
                done_actions.append(_describe_action(spec.name, decision.canonical_rel_args))

        tool_content = json.dumps(tool_result.data, ensure_ascii=False)
        step_added_chars = len(resp.content) + len(tool_content)
        if (
            len(tool_content) > MAX_TOOL_RESULT_CHARS
            or (used_context_chars + step_added_chars) > MAX_TOTAL_CONTEXT_CHARS
        ):
            return _finish(
                AgentStatus.FAILED,
                "context_too_large",
                step,
                text="Kết quả công cụ vượt quá giới hạn ngữ cảnh an toàn (num_ctx=4096); hệ thống dừng thay vì cắt bớt dữ liệu.",
            )

        used_context_chars += step_added_chars
        executed_tools += 1
        messages.append(resp.raw_message)
        messages.append(
            {
                "role": "tool",
                "tool_name": spec.name,
                "content": tool_content,
            }
        )

    return _finish(AgentStatus.FAILED, "max_steps_exceeded", settings.max_steps)
