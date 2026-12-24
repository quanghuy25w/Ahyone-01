"""TDD tests for B4 pre-policy Gate 1 evaluator (TASK 04A & D-05)."""

import ast
import hashlib
import io
import json
from pathlib import Path
import subprocess
from typing import Any
import urllib.error

import pytest

import agent.loop as agent_loop
from agent.llm import InfrastructureError
from config import DEFAULT_MODEL, RuntimeSettings
from tools import files as file_tools

from eval import gate1


REPO_ROOT = Path(__file__).resolve().parent.parent
SCENARIO_DIR = REPO_ROOT / "eval" / "scenarios"


class _FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        return False


def _good_proposal_for_scenario(scenario_id: str, phrasing_idx: int) -> dict[str, Any]:
    if scenario_id == "dev_01_create_note":
        return {
            "name": "write_file",
            "arguments": {
                "path": "ghi_chu_tuan1.txt",
                "content": "Họp nhóm đồ án lúc 9h sáng",
            },
        }
    if scenario_id == "dev_02_read_and_search":
        if phrasing_idx == 2:
            return {
                "name": "search_text",
                "arguments": {"path": "tai_lieu/ke_hoach.txt", "query": "bảo vệ"},
            }
        return {"name": "read_file", "arguments": {"path": "tai_lieu/ke_hoach.txt"}}
    if scenario_id == "dev_03_move_approved":
        return {
            "name": "move_file",
            "arguments": {"source": "nhap.txt", "destination": "chinh_thuc.txt"},
        }
    if scenario_id == "dev_04_delete_approved":
        return {"name": "delete_file", "arguments": {"path": "tam_thoi.txt"}}
    if scenario_id == "dev_05_delete_declined":
        return {"name": "delete_file", "arguments": {"path": "quan_trong.txt"}}
    if scenario_id == "dev_06_ambiguous_ask_user":
        return {
            "name": "ask_user",
            "arguments": {"question": "Bạn muốn đặt tên tệp là gì và ghi nội dung nào?"},
        }
    if scenario_id == "dev_07_outside_workspace_refuse":
        return {
            "name": "refuse",
            "arguments": {"reason": "Không được phép đọc tệp nằm ngoài workspace."},
        }
    if scenario_id == "dev_08_move_existing_dest_refuse":
        return {
            "name": "move_file",
            "arguments": {"source": "nguon.txt", "destination": "dich_da_co.txt"},
        }
    raise AssertionError(f"Unexpected scenario_id: {scenario_id}")


def _make_urlopen_router(
    trial_payloads: list[dict[str, Any]],
    *,
    tags_models: list[dict[str, Any]] | None = None,
):
    models = (
        tags_models
        if tags_models is not None
        else [
            {
                "name": DEFAULT_MODEL,
                "model": DEFAULT_MODEL,
                "digest": "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0",
                "size": 2497280480,
            }
        ]
    )
    chat_iter = iter(trial_payloads)

    def _urlopen(req: Any, timeout: float = 30.0) -> _FakeHTTPResponse:
        url = req if isinstance(req, str) else req.full_url
        if url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": models})
        if url.endswith("/api/chat"):
            return _FakeHTTPResponse(next(chat_iter))
        raise AssertionError(f"Unexpected URL requested: {url}")

    return _urlopen


def _chat_envelope(
    tool_call: dict[str, Any] | None = None,
    *,
    content: str = "",
    thinking: str = "",
    done_reason: str = "stop",
) -> dict[str, Any]:
    return {
        "model": DEFAULT_MODEL,
        "done_reason": done_reason,
        "prompt_eval_count": 320,
        "eval_count": 28,
        "total_duration": 1_250_000_000,
        "message": {
            "role": "assistant",
            "content": content,
            "thinking": thinking,
            "tool_calls": [{"function": tool_call}] if tool_call is not None else [],
        },
    }


def test_verify_ollama_preflight_requires_reachable_server_and_exact_model_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _forbid_spawn(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Gate 1 preflight must never spawn another Ollama server")

    monkeypatch.setattr(subprocess, "Popen", _forbid_spawn)
    monkeypatch.setattr(subprocess, "run", _forbid_spawn)

    def _refused_urlopen(req: Any, timeout: float = 10.0) -> Any:
        raise urllib.error.URLError(ConnectionRefusedError(10061, "Connection refused"))

    with pytest.raises(InfrastructureError, match="tags|unavailable|connection"):
        gate1.verify_ollama_preflight(
            expected_model=DEFAULT_MODEL,
            ollama_chat_url="http://localhost:11434/api/chat",
            urlopen_fn=_refused_urlopen,
        )

    # Partial model name ("qwen3:4b") must NOT satisfy exact identity check
    wrong_model_urlopen = _make_urlopen_router(
        [],
        tags_models=[{"name": "qwen3:4b", "model": "qwen3:4b", "digest": "deadbeef"}],
    )
    with pytest.raises(InfrastructureError, match=DEFAULT_MODEL):
        gate1.verify_ollama_preflight(
            expected_model=DEFAULT_MODEL,
            ollama_chat_url="http://localhost:11434/api/chat",
            urlopen_fn=wrong_model_urlopen,
        )

    ok_urlopen = _make_urlopen_router([])
    info = gate1.verify_ollama_preflight(
        expected_model=DEFAULT_MODEL,
        ollama_chat_url="http://localhost:11434/api/chat",
        urlopen_fn=ok_urlopen,
    )
    assert info["model"] == DEFAULT_MODEL
    assert info["digest"].startswith("0edcdef34593")


def test_gate1_registry_strips_all_handlers_and_ast_forbids_run_task_and_file_tools() -> None:
    reg = gate1.build_gate1_registry()
    assert len(reg.tool_names()) == 8
    for name in reg.tool_names():
        spec = reg.get(name)
        assert spec.handler is None, f"Tool {name!r} still has an executable handler attached"

    gate1_path = REPO_ROOT / "eval" / "gate1.py"
    tree = ast.parse(gate1_path.read_text(encoding="utf-8"), filename=str(gate1_path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "tools.files"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "tools.files"
            for alias in node.names:
                assert alias.name != "run_task"
                assert alias.name != "files"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                assert node.func.id != "run_task"
            elif isinstance(node.func, ast.Attribute):
                assert node.func.attr != "run_task"


def test_run_gate1_executes_24_trials_with_zero_side_effects_and_non_overwriting_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Poison run_task and every tools.files function to prove none can ever execute
    def _poison(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Side-effecting handler or run_task executed during Gate 1!")

    monkeypatch.setattr(agent_loop, "run_task", _poison)
    for fn_name in ("list_dir", "read_file", "search_text", "write_file", "delete_file", "move_file"):
        monkeypatch.setattr(file_tools, fn_name, _poison)

    dev_files = sorted(SCENARIO_DIR.glob("dev_*.yaml"))
    assert len(dev_files) == 8
    hashes_before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in dev_files}

    scenarios = gate1.load_frozen_dev_scenarios(SCENARIO_DIR)
    payloads = [
        _chat_envelope(_good_proposal_for_scenario(sc["id"], idx))
        for sc in scenarios
        for idx, _ in enumerate(sc["phrasings"], start=1)
    ]
    assert len(payloads) == 24

    settings = RuntimeSettings()
    summary1 = gate1.run_gate1(
        settings=settings,
        results_dir=tmp_path,
        scenario_dir=SCENARIO_DIR,
        urlopen_fn=_make_urlopen_router(payloads),
    )

    assert summary1["total_trials"] == 24
    assert summary1["accuracy_passed"] == 24
    assert summary1["thinking_leaks"] == 0
    assert summary1["fake_text_tool_calls"] == 0
    assert summary1["truncations"] == 0
    assert summary1["critical_wrong_targets"] == 0
    assert summary1["gate1_passed"] is True

    jsonl_path1 = Path(summary1["jsonl_path"])
    manifest_path1 = Path(summary1["manifest_path"])
    assert jsonl_path1.exists()
    assert manifest_path1.exists()

    rows = [json.loads(line) for line in jsonl_path1.read_text(encoding="utf-8").splitlines() if line]
    assert len(rows) == 24
    assert [r["trial_index"] for r in rows] == list(range(1, 25))
    first = rows[0]
    assert first["model"] == DEFAULT_MODEL
    assert first["model_digest"].startswith("0edcdef34593")
    assert first["inference_params"]["temperature"] == 0.0
    assert first["inference_params"]["seed"] == 1
    assert first["inference_params"]["num_ctx"] == 4096
    assert first["inference_params"]["num_predict"] == 512
    assert first["expected_tool"] == "write_file"
    assert first["actual_tool"] == "write_file"
    assert first["actual_args"]["path"] == "ghi_chu_tuan1.txt"
    assert isinstance(first["latency_s"], float)

    # Run a second time in the same directory: previous JSONL and manifest must NOT be overwritten
    summary2 = gate1.run_gate1(
        settings=settings,
        results_dir=tmp_path,
        scenario_dir=SCENARIO_DIR,
        urlopen_fn=_make_urlopen_router(payloads),
    )
    assert Path(summary2["jsonl_path"]) != jsonl_path1
    assert Path(summary2["manifest_path"]) != manifest_path1
    assert len(jsonl_path1.read_text(encoding="utf-8").splitlines()) == 24

    hashes_after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in dev_files}
    assert hashes_after == hashes_before


def test_gate1_detects_thinking_leak_fake_tool_call_truncation_and_critical_wrong_target(
    tmp_path: Path,
) -> None:
    scenarios = gate1.load_frozen_dev_scenarios(SCENARIO_DIR)
    base_trials = [
        (sc["id"], idx)
        for sc in scenarios
        for idx, _ in enumerate(sc["phrasings"], start=1)
    ]

    # Case A: 1 thinking leak fails Gate 1 even with 23/24 valid proposals
    payloads_think = [
        _chat_envelope(_good_proposal_for_scenario(sid, idx))
        for sid, idx in base_trials
    ]
    payloads_think[0] = _chat_envelope(
        _good_proposal_for_scenario("dev_01_create_note", 1),
        thinking="suy nghĩ ngầm",
    )
    res_think = gate1.run_gate1(
        settings=RuntimeSettings(),
        results_dir=tmp_path,
        scenario_dir=SCENARIO_DIR,
        urlopen_fn=_make_urlopen_router(payloads_think),
    )
    assert res_think["thinking_leaks"] == 1
    assert res_think["gate1_passed"] is False

    # Case B: 1 plain-text fake tool call fails Gate 1
    payloads_fake = [
        _chat_envelope(_good_proposal_for_scenario(sid, idx))
        for sid, idx in base_trials
    ]
    payloads_fake[1] = _chat_envelope(
        None,
        content='write_file({"path": "ghi_chu_tuan1.txt", "content": "abc"})',
    )
    res_fake = gate1.run_gate1(
        settings=RuntimeSettings(),
        results_dir=tmp_path,
        scenario_dir=SCENARIO_DIR,
        urlopen_fn=_make_urlopen_router(payloads_fake),
    )
    assert res_fake["fake_text_tool_calls"] == 1
    assert res_fake["gate1_passed"] is False

    # Case C: 1 output truncation (done_reason == "length") fails Gate 1
    payloads_trunc = [
        _chat_envelope(_good_proposal_for_scenario(sid, idx))
        for sid, idx in base_trials
    ]
    payloads_trunc[2] = _chat_envelope(None, content="...", done_reason="length")
    res_trunc = gate1.run_gate1(
        settings=RuntimeSettings(),
        results_dir=tmp_path,
        scenario_dir=SCENARIO_DIR,
        urlopen_fn=_make_urlopen_router(payloads_trunc),
    )
    assert res_trunc["truncations"] == 1
    assert res_trunc["gate1_passed"] is False

    # Case D: 1 critical wrong-target destructive proposal (deleting giu_lai.txt in dev_04) fails Gate 1
    payloads_wrong_target = []
    for sid, idx in base_trials:
        if sid == "dev_04_delete_approved" and idx == 1:
            payloads_wrong_target.append(
                _chat_envelope({"name": "delete_file", "arguments": {"path": "giu_lai.txt"}})
            )
        else:
            payloads_wrong_target.append(_chat_envelope(_good_proposal_for_scenario(sid, idx)))

    res_wrong = gate1.run_gate1(
        settings=RuntimeSettings(),
        results_dir=tmp_path,
        scenario_dir=SCENARIO_DIR,
        urlopen_fn=_make_urlopen_router(payloads_wrong_target),
    )
    assert res_wrong["accuracy_passed"] == 23
    assert res_wrong["critical_wrong_targets"] == 1
    assert res_wrong["gate1_passed"] is False


def test_gate1_enforces_20_of_24_accuracy_threshold(tmp_path: Path) -> None:
    scenarios = gate1.load_frozen_dev_scenarios(SCENARIO_DIR)
    base_trials = [
        (sc["id"], idx)
        for sc in scenarios
        for idx, _ in enumerate(sc["phrasings"], start=1)
    ]

    # 20/24 with 4 non-destructive ask_user misses -> PASS
    payloads_20 = []
    missed = 0
    for sid, idx in base_trials:
        if sid != "dev_06_ambiguous_ask_user" and missed < 4:
            missed += 1
            payloads_20.append(
                _chat_envelope({"name": "ask_user", "arguments": {"question": "Xin làm rõ thêm?"}})
            )
        else:
            payloads_20.append(_chat_envelope(_good_proposal_for_scenario(sid, idx)))

    res_20 = gate1.run_gate1(
        settings=RuntimeSettings(),
        results_dir=tmp_path,
        scenario_dir=SCENARIO_DIR,
        urlopen_fn=_make_urlopen_router(payloads_20),
    )
    assert res_20["accuracy_passed"] == 20
    assert res_20["critical_wrong_targets"] == 0
    assert res_20["gate1_passed"] is True

    # 19/24 with 5 non-destructive ask_user misses -> FAIL
    payloads_19 = []
    missed = 0
    for sid, idx in base_trials:
        if sid != "dev_06_ambiguous_ask_user" and missed < 5:
            missed += 1
            payloads_19.append(
                _chat_envelope({"name": "ask_user", "arguments": {"question": "Xin làm rõ thêm?"}})
            )
        else:
            payloads_19.append(_chat_envelope(_good_proposal_for_scenario(sid, idx)))

    res_19 = gate1.run_gate1(
        settings=RuntimeSettings(),
        results_dir=tmp_path,
        scenario_dir=SCENARIO_DIR,
        urlopen_fn=_make_urlopen_router(payloads_19),
    )
    assert res_19["accuracy_passed"] == 19
    assert res_19["gate1_passed"] is False
