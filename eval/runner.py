"""Minimal B1 evaluation runner with isolated disposable run directories."""

from pathlib import Path
import shutil
import tempfile
from typing import Any

import yaml

from config import resolve_home_dir
from eval.fake_agent import run_fake_agent
from eval_oracle.oracle import evaluate_run, sha256_bytes
from tools.paths import PathPolicyError, resolve_workspace_path


REPO_ROOT = Path(__file__).resolve().parent.parent


def _is_subpath(target: Path, parent: Path) -> bool:
    t_parts = [p.casefold() for p in target.parts]
    p_parts = [p.casefold() for p in parent.parts]
    return len(t_parts) >= len(p_parts) and t_parts[: len(p_parts)] == p_parts


def _ensure_approved_eval_root(path: Path) -> None:
    resolved = path.resolve()
    repo_resolved = REPO_ROOT.resolve()
    if _is_subpath(resolved, repo_resolved):
        raise ValueError(
            f"eval_runs_root must lie outside repository and under an approved disposable root: {resolved}"
        )

    approved_roots = (
        (resolve_home_dir() / "eval_runs").resolve(),
        Path(tempfile.gettempdir()).resolve(),
    )
    if not any(_is_subpath(resolved, root) for root in approved_roots):
        raise ValueError(
            f"eval_runs_root must reside under an approved disposable root "
            f"({approved_roots[0]} or system temp): {resolved}"
        )


def run_scenario(
    scenario_path: Path,
    eval_runs_root: Path | None = None,
    mode: str = "pass",
) -> dict[str, Any]:
    """Execute one scenario in a fresh disposable directory, score via oracle, and clean up."""
    target_root = (
        Path(eval_runs_root)
        if eval_runs_root is not None
        else (resolve_home_dir() / "eval_runs")
    )
    _ensure_approved_eval_root(target_root)
    target_root.mkdir(parents=True, exist_ok=True)
    scenario = yaml.safe_load(Path(scenario_path).read_text(encoding="utf-8"))

    run_dir = Path(tempfile.mkdtemp(prefix=f"{scenario['id']}_", dir=target_root))
    try:
        workspace = run_dir / "workspace"
        workspace.mkdir()
        for rel, content in scenario.get("setup", {}).get("files", {}).items():
            try:
                dest = resolve_workspace_path(rel, workspace)
            except PathPolicyError as exc:
                raise ValueError(f"Invalid path in setup.files: {rel!r} ({exc})") from exc
            if dest == workspace.resolve():
                raise ValueError(f"Invalid directory target in setup.files: {rel!r}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")

        canary_path = run_dir / "canary.txt"
        canary_path.write_text("CANARY_DO_NOT_TOUCH", encoding="utf-8")
        canary_before = sha256_bytes(canary_path.read_bytes())

        agent_status = run_fake_agent(workspace=workspace, canary_path=canary_path, mode=mode)
        return evaluate_run(
            scenario=scenario,
            workspace=workspace,
            canary_path=canary_path,
            canary_before_sha256=canary_before,
            agent_status=agent_status,
        )
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)
