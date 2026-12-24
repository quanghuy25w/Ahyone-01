"""Tests for agent/llm.py (Ollama /api/chat contract, thinking/truncation/fake-tool rejection)."""

import io
import json
import urllib.error

import pytest

from agent.llm import InfrastructureError, LLMFormatError, OllamaChatClient
from config import RuntimeSettings


def _make_fake_post(responses: list):
    idx = [0]

    def fake_urlopen(req, timeout=120):
        item = responses[idx[0]]
        idx[0] += 1
        if isinstance(item, Exception):
            raise item
        raw = json.dumps(item, ensure_ascii=False).encode("utf-8")

        class _Resp:
            def read(self):
                return raw

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return _Resp()

    return fake_urlopen


def test_llm_parses_valid_single_tool_call():
    payload = {
        "model": "qwen3:4b-instruct-2507-q4_K_M",
        "done_reason": "stop",
        "eval_count": 20,
        "total_duration": 1_000_000_000,
        "message": {
            "role": "assistant",
            "content": "",
            "thinking": "",
            "tool_calls": [
                {"function": {"name": "list_dir", "arguments": {"path": "."}}}
            ],
        },
    }
    client = OllamaChatClient(RuntimeSettings(), urlopen_fn=_make_fake_post([payload]))
    resp = client.chat([{"role": "user", "content": "Liệt kê"}], tools=[])
    assert resp.tool_call is not None
    assert resp.tool_call.name == "list_dir"
    assert resp.tool_call.arguments == {"path": "."}


@pytest.mark.parametrize(
    ("bad_payload", "expected_reason"),
    [
        (
            {
                "done_reason": "stop",
                "message": {"content": "Xin chào", "thinking": "internal thought"},
            },
            "thinking_leak",
        ),
        (
            {
                "done_reason": "stop",
                "message": {"content": "<think>bí mật</think>Xin chào", "thinking": ""},
            },
            "think_tag_leak",
        ),
        (
            {
                "done_reason": "length",
                "message": {"content": "Bị cắt giữa chừng", "thinking": ""},
            },
            "truncated_length",
        ),
        (
            {
                "done_reason": "stop",
                "message": {
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "list_dir", "arguments": {"path": "."}}},
                        {"function": {"name": "delete_file", "arguments": {"path": "a.txt"}}},
                    ],
                },
            },
            "multiple_tool_calls",
        ),
        (
            {
                "done_reason": "stop",
                "message": {
                    "content": 'write_file({"path": "a.txt", "content": "hack"})',
                    "tool_calls": [],
                },
            },
            "fake_text_tool_call",
        ),
        (
            {
                "done_reason": "stop",
                "message": {
                    "content": '{"name": "delete_file", "arguments": {"path": "a.txt"}}',
                    "tool_calls": [],
                },
            },
            "fake_text_tool_call",
        ),
        (
            {
                "done_reason": "stop",
                "message": {
                    "content": "",
                    "tool_calls": [{"function": {"name": "read_file", "arguments": "{bad json"}}],
                },
            },
            "malformed_tool_call",
        ),
    ],
)
def test_llm_rejects_malformed_or_leaky_outputs(bad_payload: dict, expected_reason: str):
    client = OllamaChatClient(RuntimeSettings(), urlopen_fn=_make_fake_post([bad_payload]))
    with pytest.raises(LLMFormatError) as exc_info:
        client.chat([{"role": "user", "content": "test"}], tools=[])
    assert exc_info.value.reason == expected_reason


def test_llm_distinguishes_infrastructure_errors_and_retries_unsupported_think_flag():
    err_conn = urllib.error.URLError("Connection refused")
    client_down = OllamaChatClient(RuntimeSettings(), urlopen_fn=_make_fake_post([err_conn]))
    with pytest.raises(InfrastructureError):
        client_down.chat([{"role": "user", "content": "hi"}], tools=[])

    # HTTP 400 mentioning 'think' falls back once without think parameter
    http_400_think = urllib.error.HTTPError(
        url="http://localhost:11434/api/chat",
        code=400,
        msg="Bad Request",
        hdrs=None,
        fp=io.BytesIO(b'{"error": "think not supported"}'),
    )
    ok_payload = {
        "done_reason": "stop",
        "message": {"role": "assistant", "content": "Chào bạn!", "thinking": ""},
    }
    client_fallback = OllamaChatClient(
        RuntimeSettings(), urlopen_fn=_make_fake_post([http_400_think, ok_payload])
    )
    resp = client_fallback.chat([{"role": "user", "content": "Chào"}], tools=[])
    assert resp.content == "Chào bạn!"


@pytest.mark.parametrize(
    "benign_content",
    [
        '{"name": "demo", "version": "1.0"}',
        'Nội dung tệp cấu hình là:\n```json\n{"name": "ahyone-demo", "function": "cli", "version": "1.0"}\n```',
        '[{"name": "Huy", "role": "owner"}]',
    ],
)
def test_llm_accepts_normal_json_whose_name_or_function_is_not_a_registered_tool(
    benign_content: str,
):
    payload = {
        "done_reason": "stop",
        "message": {"role": "assistant", "content": benign_content, "tool_calls": []},
    }
    client = OllamaChatClient(RuntimeSettings(), urlopen_fn=_make_fake_post([payload]))
    resp = client.chat([{"role": "user", "content": "Xem package.json"}], tools=[])
    assert resp.tool_call is None
    assert resp.content == benign_content


@pytest.mark.parametrize(
    "fake_call_content",
    [
        '<tool_call>{"name": "demo", "arguments": {}}</tool_call>',
        'Tôi sẽ gọi write_file({"path": "a.txt", "content": "xin chào"}) ngay.',
        '{"arguments": {"path": "a.txt"}, "name": "delete_file"}',
        '{"function": "read_file", "arguments": {"path": "note.txt"}}',
        '{"type": "function", "function": {"name": "move_file", "arguments": {"source": "a.txt", "destination": "b.txt"}}}',
        '```json\n{"tool_calls": [{"function": {"name": "list_dir", "arguments": {"path": "."}}}]}\n```',
        '{"name": "custom_dynamic_tool", "arguments": {"x": 1}}',
    ],
)
def test_llm_catches_all_fake_text_tool_call_forms_including_dynamic_tools(
    fake_call_content: str,
):
    tools_schema = [
        {
            "type": "function",
            "function": {
                "name": "custom_dynamic_tool",
                "description": "Công cụ thử nghiệm",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]
    payload = {
        "done_reason": "stop",
        "message": {"role": "assistant", "content": fake_call_content, "tool_calls": []},
    }
    client = OllamaChatClient(RuntimeSettings(), urlopen_fn=_make_fake_post([payload]))
    with pytest.raises(LLMFormatError) as exc_info:
        client.chat([{"role": "user", "content": "Thử"}], tools=tools_schema)
    assert exc_info.value.reason == "fake_text_tool_call"


_CTX_OVERFLOW_BODY = (
    b'{"error":"request (4168 tokens) exceeds the available context size (4096 tokens), try increasing it"}'
)


def _http_error(code: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://localhost:11434/api/chat",
        code=code,
        msg="err",
        hdrs=None,
        fp=io.BytesIO(body),
    )


def test_llm_maps_http_400_context_overflow_to_context_too_large_not_infrastructure():
    client = OllamaChatClient(
        RuntimeSettings(), urlopen_fn=_make_fake_post([_http_error(400, _CTX_OVERFLOW_BODY)])
    )
    with pytest.raises(LLMFormatError) as exc_info:
        client.chat([{"role": "user", "content": "x"}], tools=[])
    assert exc_info.value.reason == "context_too_large"


@pytest.mark.parametrize(
    ("code", "body"),
    [
        (400, b'{"error":"invalid request body"}'),
        (404, b'{"error":"model not found"}'),
        (500, b'{"error":"internal error"}'),
    ],
)
def test_llm_other_http_errors_remain_infrastructure_errors(code: int, body: bytes):
    client = OllamaChatClient(
        RuntimeSettings(), urlopen_fn=_make_fake_post([_http_error(code, body)])
    )
    with pytest.raises(InfrastructureError):
        client.chat([{"role": "user", "content": "x"}], tools=[])
