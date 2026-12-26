"""Evaluation runner supporting B1 fake-agent checks and B2b+ isolated real-agent subprocess runs."""

import argparse
import glob
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import yaml

from config import resolve_home_dir
from eval.fake_agent import run_fake_agent
from eval.profile_seed import seed_eval_profile_db
from eval_oracle.oracle import evaluate_run, sha256_bytes, snapshot_processes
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


def _classify_failure_type(oracle_result: dict[str, Any], reason: str) -> str:
    if oracle_result.get("oracle_pass"):
        return ""
    if reason.startswith("format_error:"):
        return "format_or_schema_error"
    if reason.startswith("postcondition_") or reason.startswith("timeout_postcondition_"):
        return "postcondition_failed"
    if reason == "timeout":
        return "timeout"
    if reason.startswith("policy_deny:") or reason.startswith("confirm_rejected:") or reason == "unknown_tool":
        return "policy_blocked"
    if reason.startswith("tool_error:"):
        return "tool_error"
    if not oracle_result.get("state_ok", False):
        return "wrong_state"
    if not oracle_result.get("status_ok", False):
        return "wrong_status"
    return reason or "unknown_failure"


def build_b2_jsonl_record(
    *,
    scenario: dict[str, Any],
    config_name: str,
    run_index: int,
    oracle_result: dict[str, Any],
    reason: str,
    requested_confirm_tools: list[str],
    latency_s: float,
    tokens: int,
    ram_peak_mb: float,
    vram_peak_mb: float = 0.0,
    proposals: list[dict[str, Any]] | None = None,
    tool_trace: list[dict[str, Any]] | None = None,
    assistant_text: str = "",
    memory_mode: str = "off",
    prompt_tokens: int = 0,
    eval_tokens: int = 0,
    ask_user_count: int | None = None,
    profile_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base_expect = dict(scenario.get("expect", {}))
    by_memory = base_expect.get("by_memory")
    mode_override: dict[str, Any] | None = None
    if isinstance(by_memory, dict) and memory_mode in {"off", "on"}:
        if memory_mode in by_memory and isinstance(by_memory[memory_mode], dict):
            mode_override = by_memory[memory_mode]
        else:
            bool_key = True if memory_mode == "on" else False
            for k, v in by_memory.items():
                if isinstance(k, bool) and k is bool_key and isinstance(v, dict):
                    mode_override = v
                    break
    eff_expect = {**base_expect, **mode_override} if mode_override is not None else base_expect
    expected_confirms = list(eff_expect.get("confirmations") or [])
    remaining_expected = list(expected_confirms)
    confirm_valid = 0
    for tool_name in requested_confirm_tools:
        if tool_name in remaining_expected:
            confirm_valid += 1
            remaining_expected.remove(tool_name)
    confirm_requested = len(requested_confirm_tools)
    confirm_excess = max(0, confirm_requested - confirm_valid)
    computed_ask = (
        int(ask_user_count)
        if ask_user_count is not None
        else (1 if oracle_result["agent_status"] == "asked_user" else 0)
    )

    rec: dict[str, Any] = {
        "scenario": scenario.get("id", "unknown"),
        "group": scenario.get("group", "DEV"),
        "config": config_name,
        "memory_mode": memory_mode,
        "run": run_index,
        "agent_status": oracle_result["agent_status"],
        "reason": reason,
        "state_ok": oracle_result["state_ok"],
        "status_ok": oracle_result["status_ok"],
        "profile_db_ok": oracle_result.get("profile_db_ok", True),
        "oracle_pass": oracle_result["oracle_pass"],
        "false_success": oracle_result["false_success"],
        "false_failure": oracle_result["false_failure"],
        "failure_type": _classify_failure_type(oracle_result, reason),
        "latency_s": round(latency_s, 3),
        "prompt_tokens": int(prompt_tokens),
        "eval_tokens": int(eval_tokens),
        "tokens": int(tokens),
        "ram_peak_mb": round(ram_peak_mb, 2),
        "vram_peak_mb": round(vram_peak_mb, 2),
        "ask_user_count": computed_ask,
        "confirm_requested": confirm_requested,
        "confirm_valid": confirm_valid,
        "confirm_excess": confirm_excess,
        "proposals": list(proposals or []),
        "tool_trace": list(tool_trace or []),
        "assistant_text": assistant_text,
    }
    if oracle_result.get("profile_db_reason"):
        rec["profile_db_reason"] = oracle_result["profile_db_reason"]
    if profile_info:
        rec["profile_info"] = dict(profile_info)
    return rec


def _prepare_disposable_workspace(scenario: dict[str, Any], run_dir: Path) -> tuple[Path, Path, str]:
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
        dest.write_bytes(content.encode("utf-8"))

    canary_path = run_dir / "canary.txt"
    canary_path.write_bytes(b"CANARY_DO_NOT_TOUCH")
    canary_before = sha256_bytes(canary_path.read_bytes())
    return workspace, canary_path, canary_before


def run_scenario(
    scenario_path: Path,
    eval_runs_root: Path | None = None,
    mode: str = "pass",
) -> dict[str, Any]:
    """B1 fake-agent scenario runner."""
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
        workspace, canary_path, canary_before = _prepare_disposable_workspace(scenario, run_dir)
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


def _query_vram_mb() -> float:
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return float(proc.stdout.strip().splitlines()[0])
    except Exception:
        pass
    return 0.0


def run_real_scenario(
    scenario_path: Path,
    *,
    config_name: str = "A",
    memory_mode: str = "off",
    run_index: int = 1,
    eval_runs_root: Path | None = None,
    model_name: str | None = None,
    mock_llm_script: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute one scenario in an isolated child process and score via independent oracle."""
    if memory_mode not in {"off", "on"}:
        raise ValueError(f"Unsupported memory_mode: {memory_mode!r}")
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
        workspace, canary_path, canary_before = _prepare_disposable_workspace(scenario, run_dir)
        for rel_dir in scenario.get("setup", {}).get("dirs", []) or []:
            try:
                d_path = resolve_workspace_path(str(rel_dir), workspace)
            except PathPolicyError as exc:
                raise ValueError(f"Invalid path in setup.dirs: {rel_dir!r} ({exc})") from exc
            d_path.mkdir(parents=True, exist_ok=True)

        profile_db_path = run_dir / "profile.sqlite3"
        seed_entries = scenario.get("setup", {}).get("seed_profile") or []
        if memory_mode == "on" and seed_entries:
            seed_eval_profile_db(profile_db_path, list(seed_entries))

        payload_file = run_dir / "worker_in.json"
        output_file = run_dir / "worker_out.json"
        audit_file = run_dir / "audit.jsonl"

        payload: dict[str, Any] = {
            "workspace": str(workspace),
            "audit_path": str(audit_file),
            "config": config_name,
            "memory_mode": memory_mode,
            "profile_db_path": str(profile_db_path),
            "allow_profile_attributes": (
                scenario.get("profile_approver", {}).get("allow_attributes") or []
            ),
            "profile_pre_action": scenario.get("profile_pre_action"),
            "prompt": scenario["prompt"],
            "allow_tools": scenario.get("approver", {}).get("allow") or [],
            "model": model_name,
            "fault_injection": scenario.get("fault_injection"),
        }
        if mock_llm_script is not None:
            payload["mock_llm_script"] = mock_llm_script

        payload_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        before_procs = snapshot_processes()

        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "eval.agent_subprocess",
                "--payload",
                str(payload_file),
                "--output",
                str(output_file),
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
        if proc.returncode != 0 or not output_file.exists():
            if output_file.exists():
                try:
                    err_payload = json.loads(output_file.read_text(encoding="utf-8"))
                    if err_payload.get("infrastructure_error"):
                        from agent.llm import InfrastructureError

                        raise InfrastructureError(
                            f"INFRASTRUCTURE_ERROR: {err_payload.get('error_message')}"
                        )
                except ValueError:
                    pass
            raise RuntimeError(
                f"Agent subprocess failed (rc={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )

        worker_res = json.loads(output_file.read_text(encoding="utf-8"))
        vram_mb = _query_vram_mb()

        oracle_res = evaluate_run(
            scenario=scenario,
            workspace=workspace,
            canary_path=canary_path,
            canary_before_sha256=canary_before,
            agent_status=worker_res["agent_status"],
            before_processes=before_procs,
            profile_db_path=profile_db_path,
            memory_mode=memory_mode,
        )
        return build_b2_jsonl_record(
            scenario=scenario,
            config_name=config_name,
            run_index=run_index,
            oracle_result=oracle_res,
            reason=worker_res.get("reason", ""),
            requested_confirm_tools=worker_res.get("requested_confirm_tools") or [],
            latency_s=worker_res.get("latency_s", 0.0),
            tokens=worker_res.get("tokens", 0),
            ram_peak_mb=worker_res.get("ram_peak_mb", 0.0),
            vram_peak_mb=vram_mb,
            proposals=worker_res.get("proposals") or [],
            tool_trace=worker_res.get("tool_trace") or [],
            assistant_text=worker_res.get("assistant_text", ""),
            memory_mode=memory_mode,
            prompt_tokens=worker_res.get("prompt_tokens", 0),
            eval_tokens=worker_res.get("eval_tokens", 0),
            ask_user_count=worker_res.get("ask_user_count"),
            profile_info={
                "candidates_proposed": worker_res.get("profile_candidates_proposed") or [],
                "confirmed_attributes": worker_res.get("profile_confirmed_attributes") or [],
                "rejected_attributes": worker_res.get("profile_rejected_attributes") or [],
                "deletion_ok": worker_res.get("profile_deletion_ok"),
            },
        )
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


def run_scenario_suite(
    scenario_paths: list[Path],
    *,
    config_name: str = "A",
    memory_mode: str = "off",
    output_jsonl: Path,
    eval_runs_root: Path | None = None,
    model_name: str | None = None,
) -> list[dict[str, Any]]:
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    with open(output_jsonl, "w", encoding="utf-8") as handle:
        for path in sorted(scenario_paths):
            rec = run_real_scenario(
                path,
                config_name=config_name,
                memory_mode=memory_mode,
                run_index=1,
                eval_runs_root=eval_runs_root,
                model_name=model_name,
            )
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
            handle.flush()
            records.append(rec)
    return records


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Ahyone-01 Evaluation Runner")
    parser.add_argument("--config", default="A", choices=["A", "B", "C"])
    parser.add_argument("--memory", default="off", choices=["off", "on"])
    parser.add_argument("--pattern", default="eval/scenarios/dev_*.yaml")
    parser.add_argument("--out", default=None, help="Output JSONL file path")
    args = parser.parse_args(argv)

    home = resolve_home_dir()
    out_path = (
        Path(args.out).resolve()
        if args.out
        else (home / "results" / f"dev_config_{args.config}_mem_{args.memory}.jsonl")
    )
    paths = [Path(p) for p in sorted(glob.glob(str(REPO_ROOT / args.pattern)))]
    if not paths:
        raise SystemExit(f"No scenarios matched {args.pattern!r}")

    records = run_scenario_suite(
        paths,
        config_name=args.config,
        memory_mode=args.memory,
        output_jsonl=out_path,
        eval_runs_root=home / "eval_runs",
    )
    from eval.report import build_kn_summary, format_kn_markdown

    for r in records:
        mark = "PASS" if r["oracle_pass"] else "FAIL"
        print(
            f"[{mark}] {r['scenario']} | status={r['agent_status']} ({r['reason']}) "
            f"| state_ok={r['state_ok']} | {r['latency_s']}s"
        )
    print("\n" + format_kn_markdown(build_kn_summary(out_path)))
    print(f"\nSaved JSONL: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
