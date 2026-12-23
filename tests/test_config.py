"""Tests for minimal B1 config.py (A/B/C presets and external data home)."""

from pathlib import Path

import pytest

from config import RuntimeSettings, get_policy_config, resolve_home_dir


def test_policy_config_presets_match_spec():
    a = get_policy_config("A")
    b = get_policy_config("b")
    c = get_policy_config("C")

    assert (a.param_escalation, a.taint_confirm, a.postcondition) == (False, False, False)
    assert (b.param_escalation, b.taint_confirm, b.postcondition) == (True, True, False)
    assert (c.param_escalation, c.taint_confirm, c.postcondition) == (True, True, True)


def test_unknown_policy_config_raises():
    with pytest.raises(ValueError):
        get_policy_config("D")


def test_runtime_settings_defaults():
    cfg = RuntimeSettings()
    assert cfg.model == "qwen3:4b-instruct-2507-q4_K_M"
    assert cfg.temperature == 0.0
    assert cfg.seed == 1
    assert cfg.num_ctx == 4096
    assert cfg.num_predict == 512


def test_resolve_home_dir_defaults_outside_repo(monkeypatch):
    monkeypatch.delenv("Ahyone-01_HOME", raising=False)
    monkeypatch.delenv("AHYONE_HOME", raising=False)
    repo_root = Path(__file__).resolve().parent.parent
    home = resolve_home_dir()
    assert repo_root not in home.parents and home != repo_root


def test_resolve_home_dir_prefers_cli_over_env(monkeypatch, tmp_path: Path):
    legacy_dir = tmp_path / "legacy_home"
    std_dir = tmp_path / "std_home"
    cli_dir = tmp_path / "cli_home"
    monkeypatch.delenv("AHYONE_HOME", raising=False)
    monkeypatch.setenv("Ahyone-01_HOME", str(legacy_dir))
    assert resolve_home_dir() == legacy_dir.resolve()
    monkeypatch.setenv("AHYONE_HOME", str(std_dir))
    assert resolve_home_dir() == std_dir.resolve()
    assert resolve_home_dir(cli_dir) == cli_dir.resolve()
