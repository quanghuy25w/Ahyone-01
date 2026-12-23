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
from agent.registry import build_file_agent_registry
from config import RuntimeSettings, get_policy_config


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

    settings = RuntimeSettings(model=model_name) if model_name else RuntimeSettings()
    policy_cfg = get_policy_config(config_name)
    client = MeteringChatClient(OllamaChatClient(settings))
    approver = ScriptedApprover(allow_tools=allow_tools)
    audit = AuditLogger(audit_path)
    registry = build_file_agent_registry()

    proc = psutil.Process()
    t0 = time.perf_counter()
    outcome = run_task(
        user_prompt=prompt,
        settings=settings,
        policy_cfg=policy_cfg,
        workspace_root=ws_root,
        llm_client=client,
        registry=registry,
        approver=approver,
        audit_logger=audit,
    )
    latency_s = round(time.perf_counter() - t0, 3)
    ram_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    out_data = {
        "agent_status": outcome.status.value,
        "reason": outcome.reason,
        "steps": outcome.steps,
        "confirm_requested": outcome.confirm_requested,
        "requested_confirm_tools": approver.requested_tools,
        "proposals": client.proposals,
        "tokens": client.total_tokens,
        "latency_s": latency_s,
        "ram_peak_mb": ram_mb,
        "tool_trace": outcome.tool_trace,
    }
    Path(args.output).write_text(
        json.dumps(out_data, ensure_ascii=False),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
