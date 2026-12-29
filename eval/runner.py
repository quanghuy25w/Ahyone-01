"""Evaluation runner supporting B1 fake-agent checks and B2b+ isolated real-agent subprocess runs."""

import argparse
import glob
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable

import psutil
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
    if not oracle_result.get("profile_db_ok", True):
        return "profile_db_failed"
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
    notepad_cleanup_reason: str = "",
    resource_sampling: dict[str, Any] | None = None,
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
        "notepad_cleanup_reason": notepad_cleanup_reason,
        "lingering_processes": list(oracle_result.get("lingering_processes") or []),
    }
    if resource_sampling is not None:
        rec["resource_sampling"] = dict(resource_sampling)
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
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return float(proc.stdout.strip().splitlines()[0])
    except Exception:
        pass
    return 0.0


def _sample_process_tree_rss_mb(pid: int) -> float | None:
    """Sum RSS (MB) across worker process and its active child processes."""
    try:
        root_proc = psutil.Process(pid)
        procs = [root_proc] + root_proc.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None
    total_rss = 0
    for p in procs:
        try:
            total_rss += int(p.memory_info().rss)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return round(total_rss / (1024 * 1024), 2) if total_rss > 0 else None


def _run_worker_with_periodic_sampling(
    cmd: list[str],
    *,
    cwd: str,
    run_dir: Path,
    timeout_s: float = 180.0,
    sample_interval_s: float = 0.25,
    vram_sample_interval_s: float = 1.0,
    query_vram_fn: Callable[[], float] = _query_vram_mb,
) -> tuple[int, str, str, dict[str, Any]]:
    """Run worker subprocess while periodically sampling process-tree RSS and GPU VRAM."""
    eff_interval = max(0.01, float(sample_interval_s))
    eff_vram_interval = max(eff_interval, float(vram_sample_interval_s))
    rss_baseline_mb = round(psutil.Process().memory_info().rss / (1024 * 1024), 2)
    vram_baseline_mb = round(float(query_vram_fn()), 2)

    rss_samples: list[float] = []
    vram_samples: list[float] = [vram_baseline_mb]

    stdout_path = run_dir / "worker_stdout.log"
    stderr_path = run_dir / "worker_stderr.log"
    start_t = time.perf_counter()
    last_vram_t = start_t

    worker_env = dict(os.environ)
    worker_env["PYTHONIOENCODING"] = "utf-8"

    with (
        open(stdout_path, "w", encoding="utf-8", errors="replace") as out_f,
        open(stderr_path, "w", encoding="utf-8", errors="replace") as err_f,
    ):
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out_f, stderr=err_f, env=worker_env)
        try:
            while proc.poll() is None:
                now = time.perf_counter()
                if now - start_t > timeout_s:
                    try:
                        parent = psutil.Process(proc.pid)
                        for child in parent.children(recursive=True):
                            child.kill()
                        parent.kill()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        proc.kill()
                    proc.wait(timeout=5)
                    raise subprocess.TimeoutExpired(cmd, timeout_s)

                rss_now = _sample_process_tree_rss_mb(proc.pid)
                if rss_now is not None:
                    rss_samples.append(rss_now)
                if now - last_vram_t >= eff_vram_interval:
                    vram_samples.append(round(float(query_vram_fn()), 2))
                    last_vram_t = now
                time.sleep(eff_interval)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

    vram_samples.append(round(float(query_vram_fn()), 2))
    stdout_txt = stdout_path.read_text(encoding="utf-8", errors="replace") if stdout_path.is_file() else ""
    stderr_txt = stderr_path.read_text(encoding="utf-8", errors="replace") if stderr_path.is_file() else ""

    vram_peak = round(max(vram_samples) if vram_samples else 0.0, 2)
    sampling_meta = {
        "peak_method": "periodic_polling_sampled_peak",
        "sample_interval_s": eff_interval,
        "vram_sample_interval_s": eff_vram_interval,
        "rss_baseline_mb": rss_baseline_mb,
        "rss_sampled_peak_mb": round(max(rss_samples) if rss_samples else 0.0, 2),
        "rss_samples_count": len(rss_samples),
        "vram_baseline_mb": vram_baseline_mb,
        "vram_sampled_peak_mb": vram_peak,
        "vram_delta_mb": round(max(0.0, vram_peak - vram_baseline_mb), 2),
        "vram_samples_count": len(vram_samples),
    }
    return int(proc.returncode or 0), stdout_txt, stderr_txt, sampling_meta


def run_real_scenario(
    scenario_path: Path,
    *,
    config_name: str = "A",
    memory_mode: str = "off",
    run_index: int = 1,
    eval_runs_root: Path | None = None,
    model_name: str | None = None,
    mock_llm_script: list[dict[str, Any]] | None = None,
    sample_interval_s: float = 0.25,
    vram_sample_interval_s: float = 1.0,
    query_vram_fn: Callable[[], float] = _query_vram_mb,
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

        returncode, stdout_txt, stderr_txt, sampling_meta = _run_worker_with_periodic_sampling(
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
            run_dir=run_dir,
            timeout_s=180.0,
            sample_interval_s=sample_interval_s,
            vram_sample_interval_s=vram_sample_interval_s,
            query_vram_fn=query_vram_fn,
        )
        if returncode != 0 or not output_file.exists():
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
                f"Agent subprocess failed (rc={returncode}): {stderr_txt.strip() or stdout_txt.strip()}"
            )

        worker_res = json.loads(output_file.read_text(encoding="utf-8"))
        worker_rss = float(worker_res.get("ram_peak_mb") or 0.0)
        rss_sampled_peak = round(max(float(sampling_meta["rss_sampled_peak_mb"]), worker_rss), 2)
        sampling_meta["rss_sampled_peak_mb"] = rss_sampled_peak
        if sampling_meta["rss_samples_count"] == 0 and worker_rss > 0.0:
            sampling_meta["rss_samples_count"] = 1
        vram_sampled_peak = float(sampling_meta["vram_sampled_peak_mb"])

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
            ram_peak_mb=rss_sampled_peak,
            vram_peak_mb=vram_sampled_peak,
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
            notepad_cleanup_reason=str(worker_res.get("notepad_cleanup_reason") or ""),
            resource_sampling=sampling_meta,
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
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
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
