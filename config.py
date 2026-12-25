"""Minimal Ahyone-01 configuration (B1 baseline: A/B/C flags, LLM params, data home)."""

from dataclasses import dataclass
import os
from pathlib import Path


DEFAULT_MODEL = "qwen3:4b-instruct-2507-q4_K_M"
DEFAULT_OLLAMA_URL = "http://localhost:11434/api/chat"
ALLOWED_FILE_EXTENSIONS: tuple[str, ...] = (".txt", ".md", ".json", ".csv")
MAX_FINGERPRINT_BYTES: int = 10 * 1024 * 1024  # 10 MiB (D-04)
MAX_READ_FILE_BYTES: int = 1 * 1024 * 1024  # 1 MiB


@dataclass(frozen=True)
class PolicyConfig:
    name: str
    param_escalation: bool
    taint_confirm: bool
    postcondition: bool


CONFIG_PRESETS: dict[str, PolicyConfig] = {
    "A": PolicyConfig("A", param_escalation=False, taint_confirm=False, postcondition=False),
    "B": PolicyConfig("B", param_escalation=True, taint_confirm=True, postcondition=False),
    "C": PolicyConfig("C", param_escalation=True, taint_confirm=True, postcondition=True),
}


@dataclass(frozen=True)
class RuntimeSettings:
    model: str = DEFAULT_MODEL
    ollama_url: str = DEFAULT_OLLAMA_URL
    temperature: float = 0.0
    seed: int = 1
    num_ctx: int = 4096
    num_predict: int = 512
    max_steps: int = 6
    task_timeout_s: float = 120.0
    llm_timeout_s: float = 120.0
    notepad_timeout_s: float = 10.0
    approval_ttl_s: float = 300.0
    max_fingerprint_bytes: int = MAX_FINGERPRINT_BYTES
    allowed_extensions: tuple[str, ...] = ALLOWED_FILE_EXTENSIONS


def get_policy_config(name: str) -> PolicyConfig:
    key = name.strip().upper()
    if key not in CONFIG_PRESETS:
        raise ValueError(f"Unknown config profile: {name!r}")
    return CONFIG_PRESETS[key]


def resolve_home_dir(cli_home: str | Path | None = None) -> Path:
    """Resolve external data home via CLI arg -> AHYONE_HOME -> legacy Ahyone-01_HOME -> default."""
    if cli_home is not None:
        return Path(cli_home).expanduser().resolve()
    env_home = os.environ.get("AHYONE_HOME") or os.environ.get("Ahyone-01_HOME")
    if env_home:
        return Path(env_home).expanduser().resolve()
    repo_root = Path(__file__).resolve().parent
    return (repo_root.parent / "AHYONE_HOME").resolve()
