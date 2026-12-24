"""Ollama /api/chat gateway using Python stdlib urllib only (DOCX Section 12.1)."""

from dataclasses import dataclass
import json
import re
from typing import Any, Callable
import urllib.error
import urllib.request

from config import RuntimeSettings


_THINK_TAG_RE = re.compile(r"<\s*/?\s*think\b", re.IGNORECASE)
_TOOL_CALL_TAG_RE = re.compile(r"<\s*/?\s*tool_call\b", re.IGNORECASE)
_DEFAULT_REGISTERED_TOOLS = frozenset(
    {
        "list_dir",
        "read_file",
        "search_text",
        "write_file",
        "delete_file",
        "move_file",
        "open_notepad",
        "notepad_type",
        "notepad_save_as",
        "notepad_close",
        "ask_user",
        "refuse",
    }
)


def _json_refers_to_tool(node: Any, active_tools: set[str]) -> bool:
    if isinstance(node, dict):
        name_val = node.get("name")
        if isinstance(name_val, str) and name_val.strip().lower() in active_tools:
            return True
        fn_val = node.get("function")
        if isinstance(fn_val, str) and fn_val.strip().lower() in active_tools:
            return True
        if isinstance(fn_val, dict):
            fn_name = fn_val.get("name")
            if isinstance(fn_name, str) and fn_name.strip().lower() in active_tools:
                return True
        return any(_json_refers_to_tool(v, active_tools) for v in node.values())
    if isinstance(node, list):
        return any(_json_refers_to_tool(item, active_tools) for item in node)
    return False


def has_fake_text_tool_call(content: str, tools: list[dict[str, Any]] | None = None) -> bool:
    """Detect plain-text tool call syntax without false-flagging normal JSON data."""
    if not content:
        return False
    if _TOOL_CALL_TAG_RE.search(content):
        return True

    active_tools = set(_DEFAULT_REGISTERED_TOOLS)
    for entry in tools or ():
        if isinstance(entry, dict):
            fn = entry.get("function")
            if isinstance(fn, dict) and isinstance(fn.get("name"), str) and fn["name"].strip():
                active_tools.add(fn["name"].strip().lower())

    tool_alt = "|".join(re.escape(name) for name in sorted(active_tools))
    if re.search(rf"\b(?:{tool_alt})\s*\(\s*\{{", content, re.IGNORECASE):
        return True

    decoder = json.JSONDecoder()
    for idx, ch in enumerate(content):
        if ch in "{[":
            try:
                parsed, _ = decoder.raw_decode(content, idx)
            except ValueError:
                continue
            if _json_refers_to_tool(parsed, active_tools):
                return True

    if re.search(rf'"(?:name|function)"\s*:\s*"(?:{tool_alt})"\s*[,}}]', content, re.IGNORECASE):
        return True
    return False


class InfrastructureError(RuntimeError):
    """Raised when Ollama is unreachable, times out at HTTP layer, or model is missing."""


class LLMFormatError(ValueError):
    """Raised when model output violates strict tool_calls, thinking, or truncation rules."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


@dataclass(frozen=True)
class ToolCallProposal:
    name: str
    arguments: dict[str, Any]
    raw_call: dict[str, Any]


@dataclass(frozen=True)
class LLMResponse:
    content: str
    tool_call: ToolCallProposal | None
    raw_message: dict[str, Any]
    eval_count: int = 0
    prompt_eval_count: int = 0
    total_duration_s: float = 0.0
    model: str = ""


class OllamaChatClient:
    def __init__(
        self,
        settings: RuntimeSettings,
        urlopen_fn: Callable[..., Any] = urllib.request.urlopen,
    ) -> None:
        self.settings = settings
        self._urlopen = urlopen_fn
        self._send_think_flag = True

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.settings.ollama_url,
            data=payload,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with self._urlopen(req, timeout=self.settings.llm_timeout_s) as resp:
                raw_bytes = resp.read()
        except urllib.error.HTTPError as exc:
            err_body = ""
            if exc.fp is not None:
                try:
                    err_body = exc.fp.read().decode("utf-8", "replace")
                except Exception:
                    err_body = ""
            if exc.code == 400 and "exceeds the available context size" in err_body:
                raise LLMFormatError("context_too_large", err_body[:200]) from exc
            if exc.code == 400 and self._send_think_flag and "think" in err_body.lower():
                self._send_think_flag = False
                retry_body = dict(body)
                retry_body.pop("think", None)
                return self._post(retry_body)
            raise InfrastructureError(
                f"Ollama HTTP {exc.code}: {err_body[:300] or exc.reason}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise InfrastructureError(f"Ollama connection failed: {exc}") from exc

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise InfrastructureError(f"Invalid JSON from Ollama: {exc}") from exc

        if not isinstance(data, dict):
            raise LLMFormatError("invalid_response_payload", "Top-level JSON must be an object")
        return data

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "options": {
                "temperature": self.settings.temperature,
                "seed": self.settings.seed,
                "num_ctx": self.settings.num_ctx,
                "num_predict": self.settings.num_predict,
            },
        }
        if self._send_think_flag:
            body["think"] = False

        data = self._post(body)
        message = data.get("message")
        if not isinstance(message, dict):
            raise LLMFormatError("invalid_response_payload", "Missing message object")

        thinking = (message.get("thinking") or "").strip()
        content = message.get("content") or ""
        if not isinstance(content, str):
            raise LLMFormatError("invalid_response_payload", "message.content must be string")

        if thinking:
            raise LLMFormatError("thinking_leak", "Non-empty thinking field returned")
        if _THINK_TAG_RE.search(content):
            raise LLMFormatError("think_tag_leak", "message.content contains <think> tag")
        if data.get("done_reason") == "length":
            raise LLMFormatError("truncated_length", "Output truncated at num_predict limit")

        raw_calls = message.get("tool_calls") or []
        if not isinstance(raw_calls, list):
            raise LLMFormatError("malformed_tool_call", "tool_calls must be a list")

        if len(raw_calls) > 1:
            raise LLMFormatError(
                "multiple_tool_calls",
                f"Expected at most 1 tool call per step, got {len(raw_calls)}",
            )

        proposal: ToolCallProposal | None = None
        if len(raw_calls) == 1:
            call_obj = raw_calls[0]
            if not isinstance(call_obj, dict):
                raise LLMFormatError("malformed_tool_call", "Tool call entry must be an object")
            fn = call_obj.get("function")
            if not isinstance(fn, dict):
                raise LLMFormatError("malformed_tool_call", "Missing function object in tool_call")
            fn_name = fn.get("name")
            if not isinstance(fn_name, str) or not fn_name.strip():
                raise LLMFormatError("malformed_tool_call", "Missing function.name")
            raw_args = fn.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except ValueError as exc:
                    raise LLMFormatError("malformed_tool_call", f"Invalid JSON arguments: {exc}") from exc
            if not isinstance(raw_args, dict):
                raise LLMFormatError("malformed_tool_call", "function.arguments must be an object")
            proposal = ToolCallProposal(name=fn_name, arguments=raw_args, raw_call=call_obj)
        else:
            if has_fake_text_tool_call(content, tools):
                raise LLMFormatError(
                    "fake_text_tool_call",
                    "Tool call syntax detected in plain-text content",
                )

        return LLMResponse(
            content=content,
            tool_call=proposal,
            raw_message=message,
            eval_count=int(data.get("eval_count") or 0),
            prompt_eval_count=int(data.get("prompt_eval_count") or 0),
            total_duration_s=float(data.get("total_duration") or 0) / 1_000_000_000,
            model=str(data.get("model") or self.settings.model),
        )
