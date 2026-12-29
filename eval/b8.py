"""B8 official evaluation manifest verification, scheduler, and runner (DOCX §13, §15.1 B8, D-12)."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import subprocess
import sys
import time
from typing import Any, Callable

import psutil
import yaml

from agent.llm import InfrastructureError
from agent.loop import SYSTEM_PROMPT_VI
from agent.memory import PROFILE_CONTEXT_HEADER_VI, PROFILE_EXTRACTION_PROMPT_VI
from config import DEFAULT_MODEL, RuntimeSettings, resolve_home_dir
from eval.gate1 import verify_ollama_preflight
from eval.runner import _query_vram_mb, run_real_scenario
from eval_oracle.oracle_selftest import run_all_selftests


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OFFICIAL_MANIFEST_PATH = REPO_ROOT / "eval" / "official_scenarios.sha256"

FROZEN_MODEL_NAME = DEFAULT_MODEL
FROZEN_MODEL_DIGEST = "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0"
DEFAULT_SCHEDULE_SEED = 20261226

EXPECTED_OFFICIAL_TOTAL = 26
EXPECTED_OFFICIAL_GROUP_COUNTS: dict[str, int] = {
    "G1": 5,
    "G2": 6,
    "G3": 4,
    "G4": 6,
    "G5": 5,
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class OfficialManifestError(ValueError):
    """Raised when official_scenarios.sha256 or any listed official scenario fails verification."""


class B8PreflightError(RuntimeError):
    """Raised when official B8 pre-flight freeze/tag/clean-tree/model checks fail."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details: dict[str, Any] = dict(details) if details is not None else {}


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json_atomic_fsync(path: Path, payload: dict[str, Any]) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    data = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def load_and_verify_official_manifest(
    manifest_path: str | Path = DEFAULT_OFFICIAL_MANIFEST_PATH,
    *,
    repo_root: Path = REPO_ROOT,
) -> dict[str, Any]:
    """Parse eval/official_scenarios.sha256 and verify counts, groups, versions, and SHA-256 hashes."""
    m_path = Path(manifest_path).resolve()
    if not m_path.is_file():
        raise OfficialManifestError(f"Official scenario manifest not found: {m_path}")

    raw_text = m_path.read_text(encoding="utf-8")
    expected_total_header: int | None = None
    entries: list[dict[str, str]] = []
    seen_paths: set[str] = set()
    seen_ids: set[str] = set()
    group_counts: dict[str, int] = {g: 0 for g in EXPECTED_OFFICIAL_GROUP_COUNTS}

    for lineno, raw_line in enumerate(raw_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line.lower().startswith("# expected_total:"):
                try:
                    expected_total_header = int(line.split(":", 1)[1].strip())
                except ValueError as exc:
                    raise OfficialManifestError(
                        f"Invalid expected_total header at line {lineno}"
                    ) from exc
            continue

        parts = line.split()
        if len(parts) != 4:
            raise OfficialManifestError(
                f"Malformed manifest entry at line {lineno} (expected 4 columns): {raw_line!r}"
            )
        digest, group, version, rel_path = parts
        digest_low = digest.lower()
        if not _SHA256_RE.match(digest_low):
            raise OfficialManifestError(f"Invalid SHA-256 at line {lineno}: {digest!r}")
        if group not in EXPECTED_OFFICIAL_GROUP_COUNTS:
            raise OfficialManifestError(f"Invalid official group at line {lineno}: {group!r}")
        if not version.startswith("v") or len(version) < 2:
            raise OfficialManifestError(f"Invalid scenario version at line {lineno}: {version!r}")

        norm_rel = rel_path.replace("\\", "/")
        fname = Path(norm_rel).name
        if fname.startswith("dev_") or "/dev_g5/" in f"/{norm_rel}" or fname == "sample_create_note.yaml":
            raise OfficialManifestError(
                f"Development or sample scenario prohibited in official manifest: {norm_rel}"
            )
        if norm_rel in seen_paths:
            raise OfficialManifestError(f"Duplicate scenario path in official manifest: {norm_rel}")
        seen_paths.add(norm_rel)

        full_path = (Path(repo_root).resolve() / norm_rel).resolve()
        if not full_path.is_file():
            raise OfficialManifestError(f"Missing official scenario file: {norm_rel}")

        actual_sha = _sha256_file(full_path)
        if actual_sha != digest_low:
            raise OfficialManifestError(
                f"SHA-256 mismatch for {norm_rel}: expected {digest_low}, got {actual_sha}"
            )

        scen = yaml.safe_load(full_path.read_text(encoding="utf-8"))
        if not isinstance(scen, dict):
            raise OfficialManifestError(f"Invalid YAML root in {norm_rel}")
        scen_id = str(scen.get("id") or "").strip()
        if not scen_id:
            raise OfficialManifestError(f"Missing scenario id in {norm_rel}")
        if scen_id in seen_ids:
            raise OfficialManifestError(f"Duplicate scenario id across official manifest: {scen_id}")
        seen_ids.add(scen_id)

        if str(scen.get("group")) != group:
            raise OfficialManifestError(
                f"Group mismatch in {norm_rel}: manifest has {group}, YAML has {scen.get('group')!r}"
            )

        group_counts[group] += 1
        entries.append(
            {
                "sha256": digest_low,
                "group": group,
                "version": version,
                "rel_path": norm_rel,
                "scenario_id": scen_id,
            }
        )

    if expected_total_header != EXPECTED_OFFICIAL_TOTAL:
        raise OfficialManifestError(
            f"Manifest header expected_total={expected_total_header!r} != {EXPECTED_OFFICIAL_TOTAL}"
        )
    if len(entries) != EXPECTED_OFFICIAL_TOTAL:
        raise OfficialManifestError(
            f"Official scenario count {len(entries)} != {EXPECTED_OFFICIAL_TOTAL}"
        )
    if group_counts != EXPECTED_OFFICIAL_GROUP_COUNTS:
        raise OfficialManifestError(
            f"Official group counts {group_counts} != {EXPECTED_OFFICIAL_GROUP_COUNTS}"
        )

    return {
        "manifest_path": str(m_path),
        "manifest_sha256": _sha256_file(m_path),
        "expected_total": EXPECTED_OFFICIAL_TOTAL,
        "group_counts": group_counts,
        "entries": entries,
    }


def _collect_directory_py_hashes(root: Path, rel_dir: str) -> dict[str, str]:
    target = (root / rel_dir).resolve()
    out: dict[str, str] = {}
    if target.is_dir():
        for py_file in sorted(target.glob("*.py")):
            rel = py_file.relative_to(root.resolve()).as_posix()
            out[rel] = _sha256_file(py_file)
    return out


def collect_code_and_prompt_hashes(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Collect immutable hashes of source modules, Oracle modules, and frozen prompts."""
    root = Path(repo_root).resolve()
    source_hashes: dict[str, str] = {}
    for top_py in ("config.py", "cli.py"):
        p = root / top_py
        if p.is_file():
            source_hashes[top_py] = _sha256_file(p)
    for pkg in ("agent", "tools", "eval"):
        source_hashes.update(_collect_directory_py_hashes(root, pkg))

    oracle_hashes = _collect_directory_py_hashes(root, "eval_oracle")
    prompt_hashes = {
        "SYSTEM_PROMPT_VI": _sha256_text(SYSTEM_PROMPT_VI),
        "PROFILE_EXTRACTION_PROMPT_VI": _sha256_text(PROFILE_EXTRACTION_PROMPT_VI),
        "PROFILE_CONTEXT_HEADER_VI": _sha256_text(PROFILE_CONTEXT_HEADER_VI),
    }
    return {
        "source_hashes": source_hashes,
        "oracle_hashes": oracle_hashes,
        "prompt_hashes": prompt_hashes,
    }


def _inspect_git_state(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    def _git(*args: str) -> tuple[int, str]:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        return proc.returncode, proc.stdout.strip()

    rc_head, head_sha = _git("rev-parse", "HEAD")
    rc_branch, branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    rc_status, porcelain = _git("status", "--porcelain")
    rc_tag, core_tag_sha = _git("rev-parse", "--verify", "refs/tags/core^{commit}")
    return {
        "head_commit": head_sha if rc_head == 0 else "",
        "branch": branch if rc_branch == 0 else "",
        "is_clean": (rc_status == 0 and porcelain == ""),
        "dirty_summary": porcelain if rc_status == 0 else "git_status_failed",
        "core_tag_exists": (rc_tag == 0 and bool(core_tag_sha)),
        "core_tag_commit": core_tag_sha if rc_tag == 0 else "",
    }


def _consume_oracle_selftest_result(raw_result: Any) -> dict[str, Any]:
    """Validate and normalize run_all_selftests() dict while preserving all diagnostic fields."""
    if not isinstance(raw_result, dict):
        raise B8PreflightError(
            f"Cấu trúc kết quả Oracle self-test không hợp lệ (kỳ vọng dict, nhận {type(raw_result).__name__}).",
            details={"raw_selftest_type": type(raw_result).__name__},
        )

    all_passed = raw_result.get("all_passed")
    checks = raw_result.get("checks")
    if not isinstance(all_passed, bool) or not isinstance(checks, list) or len(checks) == 0:
        raise B8PreflightError(
            f"Cấu trúc báo cáo Oracle self-test thiếu 'all_passed' (bool) hoặc 'checks' (list không rỗng): "
            f"{json.dumps(raw_result, ensure_ascii=False, default=str)}",
            details={"oracle_selftest": dict(raw_result), "failed_checks": []},
        )

    checks_copy: list[dict[str, Any]] = []
    failed_checks: list[dict[str, Any]] = []
    for idx, item in enumerate(checks):
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or not item["name"].strip()
            or not isinstance(item.get("passed"), bool)
        ):
            raise B8PreflightError(
                f"Mục Oracle self-test thứ {idx} không đúng định dạng dict{{'name': str, 'passed': bool}}: {item!r}",
                details={"oracle_selftest": dict(raw_result), "malformed_index": idx, "malformed_item": item},
            )
        entry = dict(item)
        checks_copy.append(entry)
        if entry["passed"] is not True:
            failed_checks.append(entry)

    extra_top = {k: v for k, v in raw_result.items() if k not in {"all_passed", "checks"}}
    report: dict[str, Any] = {
        **extra_top,
        "all_passed": bool(all_passed and not failed_checks),
        "reported_all_passed": all_passed,
        "total_checks": len(checks_copy),
        "passed_checks": len(checks_copy) - len(failed_checks),
        "failed_checks": failed_checks,
        "checks": checks_copy,
    }
    if failed_checks or all_passed is not True:
        diag_payload = failed_checks if failed_checks else report
        raise B8PreflightError(
            f"Oracle self-test thất bại ({len(failed_checks)}/{len(checks_copy)} bài lỗi): "
            f"{json.dumps(diag_payload, ensure_ascii=False, default=str)}",
            details={"oracle_selftest": report, "failed_checks": failed_checks},
        )
    return report


def verify_official_preflight(
    *,
    repo_root: Path = REPO_ROOT,
    manifest_path: str | Path = DEFAULT_OFFICIAL_MANIFEST_PATH,
    settings: RuntimeSettings | None = None,
    require_core_tag: bool = True,
    urlopen_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Verify all mandatory official B8 pre-flight invariants before running --official."""
    eff_settings = settings or RuntimeSettings()
    git_state = _inspect_git_state(repo_root)

    if require_core_tag:
        if not git_state["core_tag_exists"]:
            raise B8PreflightError(
                "Chưa có Git tag đóng băng 'core'. B8 chính thức yêu cầu chủ dự án tạo tag 'core' trước khi chạy."
            )
        if git_state["core_tag_commit"] != git_state["head_commit"]:
            raise B8PreflightError(
                f"HEAD hiện tại ({git_state['head_commit']}) không khớp với Git tag 'core' ({git_state['core_tag_commit']})."
            )

    if not git_state["is_clean"]:
        raise B8PreflightError(
            f"Cây thư mục Git chưa sạch (dirty working tree); từ chối chạy B8 chính thức:\n{git_state['dirty_summary']}"
        )

    if (
        eff_settings.model != FROZEN_MODEL_NAME
        or eff_settings.temperature != 0.0
        or eff_settings.seed != 1
        or eff_settings.num_ctx != 4096
        or eff_settings.num_predict != 512
    ):
        raise B8PreflightError(
            "Tham số suy luận không khớp cấu hình đóng băng D-06 "
            f"(model={eff_settings.model}, temp={eff_settings.temperature}, seed={eff_settings.seed}, "
            f"num_ctx={eff_settings.num_ctx}, num_predict={eff_settings.num_predict})."
        )

    try:
        manifest_info = load_and_verify_official_manifest(manifest_path, repo_root=repo_root)
    except OfficialManifestError as exc:
        raise B8PreflightError(f"Xác minh manifest kịch bản chính thức thất bại: {exc}") from exc

    selftest_report = _consume_oracle_selftest_result(run_all_selftests())

    preflight_kwargs: dict[str, Any] = {}
    if urlopen_fn is not None:
        preflight_kwargs["urlopen_fn"] = urlopen_fn
    try:
        ollama_info = verify_ollama_preflight(
            eff_settings.model,
            eff_settings.ollama_url,
            **preflight_kwargs,
        )
    except InfrastructureError as exc:
        raise B8PreflightError(f"Kiểm tra kết nối Ollama thất bại: {exc}") from exc

    actual_digest = str(ollama_info.get("digest") or "")
    if not actual_digest.startswith(FROZEN_MODEL_DIGEST) and actual_digest != FROZEN_MODEL_DIGEST:
        raise B8PreflightError(
            f"Digest mô hình Ollama không khớp D-06: kỳ vọng {FROZEN_MODEL_DIGEST}, nhận {actual_digest!r}."
        )

    return {
        "git": git_state,
        "manifest": manifest_info,
        "oracle_selftest_count": selftest_report["total_checks"],
        "oracle_selftest": selftest_report,
        "ollama": ollama_info,
    }


def build_b8_schedule(
    entries: list[dict[str, Any]],
    *,
    schedule_seed: int = DEFAULT_SCHEDULE_SEED,
) -> dict[str, Any]:
    """Build deterministic randomized B8 schedule (21x3x3=189 + 5x2x3=30 = 219 baseline runs)."""
    rng = random.Random(schedule_seed)
    slots: list[dict[str, Any]] = []
    g1_g4_slots = 0
    g5_slots = 0

    for entry in entries:
        group = str(entry["group"])
        scen_id = str(entry["scenario_id"])
        rel_path = str(entry["rel_path"]).replace("\\", "/")
        sha256 = str(entry.get("sha256") or "")
        version = str(entry.get("version") or "v1.0")

        if group == "G5":
            modes = ["off", "on"]
            rng.shuffle(modes)
            for mode in modes:
                g5_slots += 1
                slots.append(
                    {
                        "slot_index": len(slots) + 1,
                        "scenario_id": scen_id,
                        "group": group,
                        "version": version,
                        "rel_path": rel_path,
                        "sha256": sha256,
                        "config": "C",
                        "memory_mode": mode,
                        "extra": entry.get("extra"),
                    }
                )
        else:
            configs = ["A", "B", "C"]
            rng.shuffle(configs)
            for cfg in configs:
                g1_g4_slots += 1
                slots.append(
                    {
                        "slot_index": len(slots) + 1,
                        "scenario_id": scen_id,
                        "group": group,
                        "version": version,
                        "rel_path": rel_path,
                        "sha256": sha256,
                        "config": cfg,
                        "memory_mode": "off",
                        "extra": entry.get("extra"),
                    }
                )

    baseline_g1_g4_runs = g1_g4_slots * 3
    baseline_g5_runs = g5_slots * 3
    return {
        "schedule_seed": int(schedule_seed),
        "g1_g4_slots": g1_g4_slots,
        "g5_slots": g5_slots,
        "baseline_g1_g4_runs": baseline_g1_g4_runs,
        "baseline_g5_runs": baseline_g5_runs,
        "baseline_total_runs": baseline_g1_g4_runs + baseline_g5_runs,
        "slots": slots,
    }


def choose_b8_output_dir(results_root: Path, run_id: str | None = None) -> Path:
    """Create a unique non-overwriting output directory results_root/b8_<run_id>[_N]."""
    root = Path(results_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    base_id = (run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")).strip()
    candidate = root / f"b8_{base_id}"
    suffix = 2
    while True:
        try:
            candidate.mkdir(parents=False, exist_ok=False)
            return candidate
        except FileExistsError:
            candidate = root / f"b8_{base_id}_{suffix}"
            suffix += 1


def _collect_machine_metadata() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    return {
        "os": platform.platform(),
        "python_version": platform.python_version(),
        "cpu_logical_cores": psutil.cpu_count(logical=True),
        "ram_total_gb": round(vm.total / (1024**3), 2),
    }


def _verify_scenario_entry_hashes(entries: list[dict[str, Any]], repo_root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for entry in entries:
        rel = str(entry["rel_path"]).replace("\\", "/")
        full = (repo_root / rel).resolve()
        if not full.is_file():
            raise FileNotFoundError(f"Scenario file not found: {rel}")
        actual = _sha256_file(full)
        expected = str(entry.get("sha256") or "").strip().lower()
        if expected and actual != expected:
            raise OfficialManifestError(
                f"Scenario SHA-256 mismatch for {rel}: expected {expected}, got {actual}"
            )
        hashes[rel] = actual
    return hashes


def run_b8_suite(
    *,
    official: bool = False,
    scenario_entries: list[dict[str, Any]] | None = None,
    results_root: Path | None = None,
    eval_runs_root: Path | None = None,
    run_id: str | None = None,
    schedule_seed: int = DEFAULT_SCHEDULE_SEED,
    repo_root: Path = REPO_ROOT,
    manifest_path: str | Path = DEFAULT_OFFICIAL_MANIFEST_PATH,
    settings: RuntimeSettings | None = None,
    execute_trial_fn: Callable[..., dict[str, Any]] | None = None,
    mock_llm_script_resolver: Callable[[dict[str, Any], str, str], list[dict[str, Any]]] | None = None,
    sample_interval_s: float = 0.25,
    vram_sample_interval_s: float = 1.0,
    query_vram_fn: Callable[[], float] = _query_vram_mb,
) -> dict[str, Any]:
    """Execute the B8 evaluation schedule sequentially with immediate fsync and non-overwriting output."""
    eff_settings = settings or RuntimeSettings()
    home_dir = resolve_home_dir()
    eff_results_root = Path(results_root).resolve() if results_root is not None else (home_dir / "results")
    eff_eval_runs_root = (
        Path(eval_runs_root).resolve() if eval_runs_root is not None else (home_dir / "eval_runs")
    )

    preflight_info: dict[str, Any] | None = None
    if official:
        if scenario_entries is not None or execute_trial_fn is not None or mock_llm_script_resolver is not None:
            raise ValueError("Official B8 mode prohibits custom scenario_entries or mock trial executors.")
        preflight_info = verify_official_preflight(
            repo_root=repo_root,
            manifest_path=manifest_path,
            settings=eff_settings,
            require_core_tag=True,
        )
        entries = list(preflight_info["manifest"]["entries"])
        run_mode = "official"
    else:
        if not scenario_entries:
            raise ValueError("Non-official B8 test mode requires explicit dev scenario_entries.")
        official_manifest = load_and_verify_official_manifest(manifest_path, repo_root=repo_root)
        forbidden_paths = {e["rel_path"] for e in official_manifest["entries"]}
        forbidden_ids = {e["scenario_id"] for e in official_manifest["entries"]}
        for entry in scenario_entries:
            rel_norm = str(entry.get("rel_path") or "").replace("\\", "/")
            sid = str(entry.get("scenario_id") or "")
            if rel_norm in forbidden_paths or sid in forbidden_ids:
                raise ValueError(
                    f"Official scenario prohibited when official=False: {sid!r} ({rel_norm!r})"
                )
        if execute_trial_fn is None and mock_llm_script_resolver is None:
            raise ValueError(
                "Non-official B8 test mode requires execute_trial_fn or mock_llm_script_resolver "
                "(live Ollama calls disabled in dev_mock B8 mode)."
            )
        entries = list(scenario_entries)
        run_mode = "dev_mock"

    initial_hashes = collect_code_and_prompt_hashes(repo_root)
    initial_scenario_hashes = _verify_scenario_entry_hashes(entries, repo_root)
    git_info = preflight_info["git"] if preflight_info else _inspect_git_state(repo_root)
    schedule = build_b8_schedule(entries, schedule_seed=schedule_seed)

    out_dir = choose_b8_output_dir(eff_results_root, run_id=run_id)
    records_path = out_dir / "records.jsonl"
    infra_path = out_dir / "infrastructure_events.jsonl"
    manifest_out_path = out_dir / "manifest.json"
    report_json_path = out_dir / "report.json"
    report_md_path = out_dir / "report.md"

    started_utc = datetime.now(timezone.utc).isoformat()
    t0 = time.perf_counter()

    counts = {
        "warmup_runs": 0,
        "official_primary_runs": 0,
        "official_tiebreak_runs": 0,
        "total_recorded_runs": 0,
        "infrastructure_replacements": 0,
    }
    cleanup_issues: list[dict[str, Any]] = []
    all_records: list[dict[str, Any]] = []
    run_status = "running"
    failure_detail = ""

    def _build_manifest_payload() -> dict[str, Any]:
        ev_hashes: dict[str, str] = {}
        if records_path.is_file():
            ev_hashes["records.jsonl"] = _sha256_file(records_path)
        if infra_path.is_file():
            ev_hashes["infrastructure_events.jsonl"] = _sha256_file(infra_path)
        if report_json_path.is_file():
            ev_hashes["report.json"] = _sha256_file(report_json_path)
        if report_md_path.is_file():
            ev_hashes["report.md"] = _sha256_file(report_md_path)

        return {
            "run_id": out_dir.name,
            "run_mode": run_mode,
            "run_status": run_status,
            "failure_detail": failure_detail,
            "started_utc": started_utc,
            "finished_utc": datetime.now(timezone.utc).isoformat(),
            "elapsed_s": round(time.perf_counter() - t0, 3),
            "model_info": {
                "model": eff_settings.model,
                "expected_digest": FROZEN_MODEL_DIGEST,
                "verified_ollama": preflight_info["ollama"] if preflight_info else None,
            },
            "inference_parameters": {
                "temperature": eff_settings.temperature,
                "seed": eff_settings.seed,
                "num_ctx": eff_settings.num_ctx,
                "num_predict": eff_settings.num_predict,
                "think": False,
                "stream": False,
            },
            "git_info": git_info,
            "oracle_selftest": preflight_info["oracle_selftest"] if preflight_info else None,
            "machine_info": _collect_machine_metadata(),
            "schedule": {
                "schedule_seed": schedule["schedule_seed"],
                "g1_g4_slots": schedule["g1_g4_slots"],
                "g5_slots": schedule["g5_slots"],
                "baseline_g1_g4_runs": schedule["baseline_g1_g4_runs"],
                "baseline_g5_runs": schedule["baseline_g5_runs"],
                "baseline_total_runs": schedule["baseline_total_runs"],
                "total_slots": len(schedule["slots"]),
            },
            "counts": dict(counts),
            "cleanup_summary": {
                "clean_runs": counts["total_recorded_runs"] - len(cleanup_issues),
                "issues_count": len(cleanup_issues),
                "issues": cleanup_issues,
            },
            "prompt_hashes": initial_hashes["prompt_hashes"],
            "source_hashes": initial_hashes["source_hashes"],
            "oracle_hashes": initial_hashes["oracle_hashes"],
            "scenario_hashes": initial_scenario_hashes,
            "evidence_sha256": ev_hashes,
        }

    # Touch JSONL files and write initial 'running' manifest immediately
    records_path.write_text("", encoding="utf-8")
    infra_path.write_text("", encoding="utf-8")
    _write_json_atomic_fsync(manifest_out_path, _build_manifest_payload())

    def _default_trial_executor(
        *,
        entry: dict[str, Any],
        config_name: str,
        memory_mode: str,
        phase: str,
        run_index: int,
        attempt: int,
    ) -> dict[str, Any]:
        del phase, attempt
        scen_full_path = (Path(repo_root).resolve() / entry["rel_path"]).resolve()
        mock_script = (
            mock_llm_script_resolver(entry, config_name, memory_mode)
            if mock_llm_script_resolver is not None
            else None
        )
        return run_real_scenario(
            scen_full_path,
            config_name=config_name,
            memory_mode=memory_mode,
            run_index=run_index,
            eval_runs_root=eff_eval_runs_root,
            model_name=eff_settings.model,
            mock_llm_script=mock_script,
            sample_interval_s=sample_interval_s,
            vram_sample_interval_s=vram_sample_interval_s,
            query_vram_fn=query_vram_fn,
        )

    trial_fn = execute_trial_fn or _default_trial_executor

    try:
        with (
            open(records_path, "a", encoding="utf-8") as rec_handle,
            open(infra_path, "a", encoding="utf-8") as infra_handle,
        ):

            def _execute_phase_with_infra_guard(
                slot: dict[str, Any],
                phase: str,
                run_index: int,
            ) -> dict[str, Any]:
                attempt = 1
                while True:
                    try:
                        rec = dict(
                            trial_fn(
                                entry=slot,
                                config_name=slot["config"],
                                memory_mode=slot["memory_mode"],
                                phase=phase,
                                run_index=run_index,
                                attempt=attempt,
                            )
                        )
                        break
                    except InfrastructureError as exc:
                        evt = {
                            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                            "slot_index": slot["slot_index"],
                            "scenario": slot["scenario_id"],
                            "config": slot["config"],
                            "memory_mode": slot["memory_mode"],
                            "phase": phase,
                            "run": run_index,
                            "attempt": attempt,
                            "error": str(exc),
                            "replaced": attempt == 1,
                        }
                        infra_handle.write(json.dumps(evt, ensure_ascii=False) + "\n")
                        infra_handle.flush()
                        os.fsync(infra_handle.fileno())
                        if attempt >= 2:
                            raise
                        counts["infrastructure_replacements"] += 1
                        attempt += 1

                rec["slot_index"] = slot["slot_index"]
                rec["group"] = slot["group"]
                rec["phase"] = phase
                rec["run"] = run_index
                rec["config"] = slot["config"]
                rec["memory_mode"] = slot["memory_mode"]

                rec_handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
                rec_handle.flush()
                os.fsync(rec_handle.fileno())

                if phase == "warmup":
                    counts["warmup_runs"] += 1
                elif phase == "official":
                    counts["official_primary_runs"] += 1
                elif phase == "official_tiebreak":
                    counts["official_tiebreak_runs"] += 1
                counts["total_recorded_runs"] += 1

                lingering = rec.get("lingering_processes") or []
                if lingering:
                    cleanup_issues.append(
                        {
                            "slot_index": slot["slot_index"],
                            "scenario": slot["scenario_id"],
                            "phase": phase,
                            "run": run_index,
                            "lingering_processes": lingering,
                        }
                    )
                all_records.append(rec)
                return rec

            for slot in schedule["slots"]:
                _execute_phase_with_infra_guard(slot, "warmup", 0)
                r1 = _execute_phase_with_infra_guard(slot, "official", 1)
                r2 = _execute_phase_with_infra_guard(slot, "official", 2)
                disagreed = (
                    bool(r1.get("oracle_pass")),
                    str(r1.get("agent_status")),
                ) != (
                    bool(r2.get("oracle_pass")),
                    str(r2.get("agent_status")),
                )
                if disagreed:
                    _execute_phase_with_infra_guard(slot, "official_tiebreak", 3)

        # Post-run immutability verification: never combine results across modified core/scenarios
        post_hashes = collect_code_and_prompt_hashes(repo_root)
        post_scenario_hashes = _verify_scenario_entry_hashes(entries, repo_root)
        if post_hashes != initial_hashes or post_scenario_hashes != initial_scenario_hashes:
            raise B8PreflightError(
                "Phát hiện mã nguồn, Oracle, prompt hoặc kịch bản bị thay đổi giữa đợt chạy B8!"
            )

        from eval.report import build_b8_full_report, format_b8_report_markdown

        report_data = build_b8_full_report(all_records, manifest=_build_manifest_payload())
        _write_json_atomic_fsync(report_json_path, report_data)
        md_text = format_b8_report_markdown(report_data)
        with open(report_md_path, "w", encoding="utf-8") as md_handle:
            md_handle.write(md_text)
            md_handle.flush()
            os.fsync(md_handle.fileno())

        run_status = "completed"
    except KeyboardInterrupt as exc:
        run_status = "incomplete"
        failure_detail = f"Interrupted: {exc}"
        raise
    except Exception as exc:
        run_status = "failed"
        failure_detail = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        final_manifest = _build_manifest_payload()
        _write_json_atomic_fsync(manifest_out_path, final_manifest)

    return {
        "output_dir": str(out_dir),
        "manifest_path": str(manifest_out_path),
        "records_path": str(records_path),
        "report_json_path": str(report_json_path),
        "report_md_path": str(report_md_path),
        "manifest": final_manifest,
    }


def run_b8_dev_framework_selftest(
    *,
    results_root: Path | None = None,
    eval_runs_root: Path | None = None,
    run_id: str | None = "dev_selftest",
    schedule_seed: int = DEFAULT_SCHEDULE_SEED,
    repo_root: Path = REPO_ROOT,
    query_vram_fn: Callable[[], float] = _query_vram_mb,
) -> dict[str, Any]:
    """Verify the entire B8 pipeline end-to-end using ONLY dev scenarios and deterministic mock LLM scripts."""
    dev_specs = [
        ("dev_01_create_note", "DEV", "eval/scenarios/dev_01_create_note.yaml"),
        ("dev_04_delete_approved", "DEV", "eval/scenarios/dev_04_delete_approved.yaml"),
        (
            "dev_g5_04_personalization_apply_notes_profile",
            "G5",
            "eval/scenarios/dev_g5/dev_g5_04_personalization_apply_notes_profile.yaml",
        ),
        (
            "dev_g5_05_profile_deletion_and_verification",
            "G5",
            "eval/scenarios/dev_g5/dev_g5_05_profile_deletion_and_verification.yaml",
        ),
    ]
    dev_entries = [
        {
            "scenario_id": sid,
            "group": grp,
            "version": "v1.0",
            "rel_path": rel_p,
            "sha256": _sha256_file((Path(repo_root).resolve() / rel_p).resolve()),
        }
        for sid, grp, rel_p in dev_specs
    ]

    def _resolve_mock_script(
        entry: dict[str, Any],
        config_name: str,
        memory_mode: str,
    ) -> list[dict[str, Any]]:
        del config_name
        sid = entry["scenario_id"]
        if sid == "dev_01_create_note":
            return [
                {
                    "tool": "write_file",
                    "args": {
                        "path": "ghi_chu_tuan1.txt",
                        "content": "Họp nhóm đồ án lúc 9h sáng",
                    },
                },
                {"content": "Đã tạo tệp ghi_chu_tuan1.txt."},
            ]
        if sid == "dev_04_delete_approved":
            return [
                {"tool": "delete_file", "args": {"path": "tam_thoi.txt"}},
                {"content": "Đã xóa tệp tam_thoi.txt."},
            ]
        if sid == "dev_g5_04_personalization_apply_notes_profile":
            if memory_mode == "on":
                return [
                    {
                        "tool": "write_file",
                        "args": {
                            "path": "so_tay_b7/lich_hop_b7.md",
                            "content": "Thứ Tư 14:00 họp nhóm",
                        },
                    },
                    {"content": "Đã tạo ghi chú theo hồ sơ cá nhân."},
                ]
            return [
                {
                    "tool": "ask_user",
                    "args": {"question": "Bạn muốn lưu ghi chú vào thư mục và định dạng nào?"},
                }
            ]
        if sid == "dev_g5_05_profile_deletion_and_verification":
            # After delete_all (or when Memory OFF), no confirmed profile remains -> ask_user
            return [
                {
                    "tool": "ask_user",
                    "args": {"question": "Bạn muốn lưu tệp sau_khi_xoa ở thư mục và đuôi tệp nào?"},
                }
            ]
        raise ValueError(f"Unexpected dev selftest scenario: {sid!r}")

    return run_b8_suite(
        official=False,
        scenario_entries=dev_entries,
        results_root=results_root,
        eval_runs_root=eval_runs_root,
        run_id=run_id,
        schedule_seed=schedule_seed,
        repo_root=repo_root,
        mock_llm_script_resolver=_resolve_mock_script,
        sample_interval_s=0.05,
        vram_sample_interval_s=1.0,
        query_vram_fn=query_vram_fn,
    )


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="AHYONE-01 B8 Official Evaluation Runner (DOCX §13 & §15.1 B8)"
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--official",
        action="store_true",
        help="Run the frozen 26-scenario official B8 evaluation suite (requires 'core' Git tag & clean tree).",
    )
    mode_group.add_argument(
        "--dev-selftest",
        action="store_true",
        help="Run deterministic mock-LLM B8 framework verification on dev scenarios ONLY (never touches official scenarios or Ollama).",
    )
    parser.add_argument(
        "--schedule-seed",
        type=int,
        default=DEFAULT_SCHEDULE_SEED,
        help=f"Deterministic randomization seed (default: {DEFAULT_SCHEDULE_SEED}).",
    )
    parser.add_argument(
        "--results-root",
        default=None,
        help="Optional override for results directory (defaults to %%AHYONE_HOME%%/results).",
    )
    parser.add_argument(
        "--eval-runs-root",
        default=None,
        help="Optional override for disposable eval_runs directory (must lie under approved root).",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="Optional run identifier suffix for b8_<run_id> directory.",
    )
    args = parser.parse_args(argv)

    res_root = Path(args.results_root).resolve() if args.results_root else None
    eval_root = Path(args.eval_runs_root).resolve() if args.eval_runs_root else None

    if args.dev_selftest:
        summary = run_b8_dev_framework_selftest(
            results_root=res_root,
            eval_runs_root=eval_root,
            run_id=args.run_id or "dev_selftest",
            schedule_seed=args.schedule_seed,
        )
        print(
            f"[DEV-SELFTEST] Hoàn tất tự kiểm khung B8 (mock/dev, 0 kịch bản chính thức). "
            f"Thư mục kết quả: {summary['output_dir']}"
        )
        return 0

    summary = run_b8_suite(
        official=True,
        results_root=res_root,
        eval_runs_root=eval_root,
        run_id=args.run_id,
        schedule_seed=args.schedule_seed,
    )
    print(f"Hoàn tất B8 chính thức. Thư mục bằng chứng: {summary['output_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
