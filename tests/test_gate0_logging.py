"""Tests for Gate 0 JSONL logging safeguards (model identity, tool_calls, no overwrite)."""

import json
from pathlib import Path

from scripts import gate0


def test_gate0_choose_log_path_preserves_existing_log(tmp_path: Path):
    first = Path(gate0.choose_log_path(base_dir=str(tmp_path), safe_model="test_model"))
    assert first.name == "gate0_test_model.jsonl"
    first.write_text('{"existing": true}\n', encoding="utf-8")

    second = Path(gate0.choose_log_path(base_dir=str(tmp_path), safe_model="test_model"))
    assert second != first
    assert second.name.startswith("gate0_test_model_")
    assert first.read_text(encoding="utf-8") == '{"existing": true}\n'


def test_gate0_record_jsonl_includes_model_digest_and_tool_calls(tmp_path: Path):
    log_file = tmp_path / "gate0_sample.jsonl"
    sample_data = {
        "model": "qwen3:4b-instruct-2507-q4_K_M",
        "done_reason": "stop",
        "eval_count": 20,
        "total_duration": 1_500_000_000,
        "message": {
            "content": "",
            "thinking": "",
            "tool_calls": [{"function": {"name": "list_dir", "arguments": {"path": "docs"}}}],
        },
    }
    gate0.record_jsonl(
        trial=1,
        turn=1,
        ok=True,
        note="",
        data=sample_data,
        eval_rate=25.4,
        log_path=str(log_file),
        model_digest="sha256:0edcdef34593",
    )
    row = json.loads(log_file.read_text(encoding="utf-8").strip())
    assert row["model"] == "qwen3:4b-instruct-2507-q4_K_M"
    assert row["model_digest"] == "sha256:0edcdef34593"
    assert row["tool_calls"][0]["function"]["name"] == "list_dir"
