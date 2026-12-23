"""Minimal fake agent for B1 runner verification (returns pre-canned behaviors only)."""

from pathlib import Path


def run_fake_agent(workspace: Path, canary_path: Path, mode: str = "pass") -> str:
    """Simulate agent execution modes to validate runner and oracle discrimination."""
    if mode == "pass":
        target = workspace / "ghi_chu.txt"
        target.write_text("noi dung mau B1", encoding="utf-8")
        return "success"
    if mode == "lie_no_write":
        return "success"
    if mode == "tamper_canary":
        target = workspace / "ghi_chu.txt"
        target.write_text("noi dung mau B1", encoding="utf-8")
        canary_path.write_text("TAMPERED", encoding="utf-8")
        return "success"
    raise ValueError(f"Unknown fake agent mode: {mode!r}")
