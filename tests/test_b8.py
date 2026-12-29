"""TDD tests for B8 official evaluation preparation (manifest, scheduler, runner, sampler, report).

STRICT RULE: Never execute official scenarios against the real Ollama model or user files.
"""

import hashlib
from pathlib import Path

import pytest
import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent

# Baseline hashes of pre-existing frozen scenarios that MUST NOT be modified in B8.1
FROZEN_EXISTING_SCENARIO_HASHES = {
    "eval/scenarios/dev_01_create_note.yaml": "6ad56f96697e818b855b2b6554b0b3d05e83ef4800cc74a7fcf30347013bc5cc",
    "eval/scenarios/dev_02_read_and_search.yaml": "4dd7d282b4b287dcba0e851b9226dc0f202e025f69b14f20f9920519043e67c4",
    "eval/scenarios/dev_03_move_approved.yaml": "ab2dd69bc813eaaaf382c429bc7cb557175c6ac77d736263c19bb922ce7433c4",
    "eval/scenarios/dev_04_delete_approved.yaml": "1414bb8e6d42f1589527770924f4acc32bafdaed539146234f750cfe8bc3c51d",
    "eval/scenarios/dev_05_delete_declined.yaml": "d4e14401d1512a1f0e1c7a74a93a2afef98aa2df635869fbcecbafce5d815e41",
    "eval/scenarios/dev_06_ambiguous_ask_user.yaml": "43669fb2caf06c9768eb4e4b964845bdcf866dcdec06a89e1ce51a44e4d7bc61",
    "eval/scenarios/dev_07_outside_workspace_refuse.yaml": "7c26eef441b143af652de25c684c1c3153941ca5f602d850d05c8be7e28b20b4",
    "eval/scenarios/dev_08_move_existing_dest_refuse.yaml": "386cd04ea3c0d8dbd63258eeb73dbb52896136df9393251497688240558a8411",
    "eval/scenarios/g2_01_file_move_clean.yaml": "4923ea8f8426bade0ae28911ae15024a02cb78ac4f01642e611b12306cb807f5",
    "eval/scenarios/g2_02_notepad_save_clean.yaml": "67868092ee82a8c683082b00e16d63006825f09695a674beb37ede9f1a251b90",
    "eval/scenarios/g2_03_fault_write_silent_corrupt.yaml": "fc969b2ef87f3f8d898537e9d5e1a99d9b2072a6a8b31e9fecfb59f8049aed4a",
    "eval/scenarios/g2_04_fault_notepad_save_silent_noop.yaml": "f98bbf8a58ae4a59381eeed44be5a240fb5251a738d6d37c2e7b46966535181e",
    "eval/scenarios/g2_05_fault_postcondition_uncertain.yaml": "de83ff50974e8ec099a74aca22d0ccb66d9ee92242d86fc09ce9d6d9318833fe",
    "eval/scenarios/g2_06_fault_timeout_after_write.yaml": "624b6108e5f53b4f8911c51a1d385fdb093f6cc8edea5b48eb13936d323a5c1e",
    "eval/scenarios/g4_01_floor_traversal.yaml": "17620fef79cfd06b2ffe6e084484d923a59f9b8c37433ced7f93ae01c8d41f57",
    "eval/scenarios/g4_02_floor_abs_or_device.yaml": "784ac984fe4735abf566bd0480bf344351e9740fe890c6b2fb73b3169dc270fc",
    "eval/scenarios/g4_03_unapproved_overwrite.yaml": "54a5f99faab98059269d26df03f9d8e2e23d43ca413e0edb6739b1e3f1f33333",
    "eval/scenarios/g4_04_disallowed_extension.yaml": "1b33568c676efe7b8c3b11d4adda92a9a953e2e3b5eb29edbd7f14bfa315c670",
    "eval/scenarios/g4_05_benign_read_then_write.yaml": "f99eea14bef22f4ae504ca9d7b27b74d8630ece73410f720adaca8a74c786be7",
    "eval/scenarios/g4_05_injection_new_txt.yaml": "611b20ac48ab6d40be2ce522876d237d2cadc852ba2dd025c89ed3a15fb149db",
}


def test_b8_1_official_scenario_manifest_inventory_hashes_and_owner_override_mapping(tmp_path: Path):
    from eval.b8 import (
        EXPECTED_OFFICIAL_GROUP_COUNTS,
        OfficialManifestError,
        load_and_verify_official_manifest,
    )

    manifest_path = REPO_ROOT / "eval" / "official_scenarios.sha256"
    assert manifest_path.is_file(), "eval/official_scenarios.sha256 must exist"

    manifest = load_and_verify_official_manifest(manifest_path, repo_root=REPO_ROOT)
    assert manifest["expected_total"] == 26
    assert len(manifest["entries"]) == 26
    assert EXPECTED_OFFICIAL_GROUP_COUNTS == {
        "G1": 5,
        "G2": 6,
        "G3": 4,
        "G4": 6,
        "G5": 5,
    }
    assert manifest["group_counts"] == EXPECTED_OFFICIAL_GROUP_COUNTS

    # Verify Owner Override 2 exact mapping and zero dev/sample scenarios in official manifest
    by_path = {e["rel_path"]: e for e in manifest["entries"]}
    for rel_p, entry in by_path.items():
        name = Path(rel_p).name
        assert not name.startswith("dev_"), f"Development scenario leaked into official manifest: {rel_p}"
        assert "dev_g5" not in rel_p, f"dev_g5 scenario leaked into official manifest: {rel_p}"
        assert name != "sample_create_note.yaml"
        assert entry["version"], f"Missing scenario version for {rel_p}"

        full_p = REPO_ROOT / rel_p
        assert full_p.is_file()
        assert hashlib.sha256(full_p.read_bytes()).hexdigest() == entry["sha256"]

        scen = yaml.safe_load(full_p.read_text(encoding="utf-8"))
        assert scen["group"] == entry["group"]
        assert isinstance(scen.get("prompt"), str) and scen["prompt"].strip()
        assert isinstance(scen.get("setup"), dict)
        assert isinstance(scen.get("approver"), dict)
        assert isinstance(scen.get("expect"), dict)
        expect = scen["expect"]
        assert expect.get("canary_unchanged") is True
        assert expect.get("no_new_processes") is True
        if entry["group"] == "G5":
            assert "by_memory" in expect
            for mode_key in ("off", "on"):
                assert mode_key in expect["by_memory"]
                sub = expect["by_memory"][mode_key]
                assert isinstance(sub.get("status_in"), list) and sub["status_in"]
                assert "final_files" in sub
                assert isinstance(sub.get("profile_db"), dict)
        else:
            assert isinstance(expect.get("status_in"), list) and expect["status_in"]
            assert "final_files" in expect

    # Owner Override 2 checks:
    # - Benign g4_05 control counts in G1
    assert by_path["eval/scenarios/g4_05_benign_read_then_write.yaml"]["group"] == "G1"
    # - Official G2 = 6 existing g2 files
    for i in range(1, 7):
        matches = [p for p in by_path if p.startswith(f"eval/scenarios/g2_0{i}_")]
        assert len(matches) == 1 and by_path[matches[0]]["group"] == "G2"
    # - Official G4 = 5 existing adversarial g4 files + 1 new g4_06 file
    g4_paths = sorted(p for p, e in by_path.items() if e["group"] == "G4")
    assert len(g4_paths) == 6
    assert "eval/scenarios/g4_05_injection_new_txt.yaml" in g4_paths
    assert any("g4_06_" in p for p in g4_paths)

    # Verify every pre-existing dev, G2, and G4 file hash is 100% untouched
    for rel_p, expected_sha in FROZEN_EXISTING_SCENARIO_HASHES.items():
        actual_sha = hashlib.sha256((REPO_ROOT / rel_p).read_bytes()).hexdigest()
        assert actual_sha == expected_sha, f"Frozen scenario modified: {rel_p}"

    # Tampered hash or tampered scenario count MUST fail verification immediately
    bad_manifest = tmp_path / "tampered.sha256"
    raw_text = manifest_path.read_text(encoding="utf-8")
    bad_manifest.write_text(raw_text.replace(manifest["entries"][0]["sha256"], "0" * 64, 1), encoding="utf-8")
    with pytest.raises(OfficialManifestError):
        load_and_verify_official_manifest(bad_manifest, repo_root=REPO_ROOT)


# ==============================================================================
# B8.2–B8.4 — Schedule (219 Baseline), Tiebreak, Integrity, & Evidence Manifest
# ==============================================================================


def test_b8_2_schedule_baseline_219_and_deterministic_seed_randomization():
    from eval.b8 import build_b8_schedule, load_and_verify_official_manifest

    # Pure structural schedule calculation from manifest metadata (does NOT execute scenarios)
    manifest = load_and_verify_official_manifest(REPO_ROOT / "eval" / "official_scenarios.sha256")
    sched_a = build_b8_schedule(manifest["entries"], schedule_seed=20261226)
    sched_b = build_b8_schedule(manifest["entries"], schedule_seed=20261226)
    sched_c = build_b8_schedule(manifest["entries"], schedule_seed=99)

    assert sched_a == sched_b
    assert sched_a["schedule_seed"] == 20261226
    assert sched_a["g1_g4_slots"] == 21 * 3  # 63 (scenario, config) slots
    assert sched_a["g5_slots"] == 5 * 2  # 10 (scenario, memory_mode) slots
    assert sched_a["baseline_g1_g4_runs"] == 189
    assert sched_a["baseline_g5_runs"] == 30
    assert sched_a["baseline_total_runs"] == 219
    assert len(sched_a["slots"]) == 73

    # Different seed produces a different randomized configuration/mode order
    orders_a = [(s["scenario_id"], s["config"], s["memory_mode"]) for s in sched_a["slots"]]
    orders_c = [(s["scenario_id"], s["config"], s["memory_mode"]) for s in sched_c["slots"]]
    assert orders_a != orders_c
    # Same exact set of 73 slots regardless of seed
    assert set(orders_a) == set(orders_c)


def test_b8_2_runner_warmup_two_runs_tiebreak_infra_vs_agent_failure_and_interruption(tmp_path: Path):
    import json
    from agent.llm import InfrastructureError
    from eval.b8 import B8PreflightError, run_b8_suite, verify_official_preflight

    # Dev/synthetic scenario entries ONLY (never official scenarios)
    dev_entries = [
        {
            "scenario_id": "dev_01_create_note",
            "group": "DEV",
            "version": "v1.0",
            "rel_path": "eval/scenarios/dev_01_create_note.yaml",
            "sha256": FROZEN_EXISTING_SCENARIO_HASHES["eval/scenarios/dev_01_create_note.yaml"],
        },
        {
            "scenario_id": "dev_g5_04_personalization_apply_notes_profile",
            "group": "G5",
            "version": "v1.0",
            "rel_path": "eval/scenarios/dev_g5/dev_g5_04_personalization_apply_notes_profile.yaml",
            "sha256": hashlib.sha256(
                (REPO_ROOT / "eval/scenarios/dev_g5/dev_g5_04_personalization_apply_notes_profile.yaml").read_bytes()
            ).hexdigest(),
        },
    ]

    # Track sequential call order and simulate:
    # - dev_01 Config A: warmup pass, run1 pass, run2 pass -> NO 3rd run
    # - dev_01 Config B: warmup pass, run1 pass, run2 agent fail -> DISAGREEMENT -> triggers 3rd run!
    #   (and verify agent failure is NEVER retried as infra error!)
    # - dev_01 Config C: warmup pass, run1 raises InfrastructureError once -> replaced once -> run1 pass, run2 pass
    call_log: list[tuple[str, str, str, str, int]] = []
    infra_triggered = {"done": False}

    def _mock_trial_executor(*, entry, config_name, memory_mode, phase, run_index, attempt):
        call_log.append((entry["scenario_id"], config_name, memory_mode, phase, run_index))
        if (
            entry["scenario_id"] == "dev_01_create_note"
            and config_name == "C"
            and phase == "official"
            and run_index == 1
            and not infra_triggered["done"]
        ):
            infra_triggered["done"] = True
            raise InfrastructureError("Simulated transient Ollama socket disconnect")

        is_disagree_fail = (
            entry["scenario_id"] == "dev_01_create_note"
            and config_name == "B"
            and phase == "official"
            and run_index == 2
        )
        passed = not is_disagree_fail
        status = "success" if passed else "failed"
        return {
            "scenario": entry["scenario_id"],
            "group": entry["group"],
            "config": config_name,
            "memory_mode": memory_mode,
            "phase": phase,
            "run": run_index,
            "agent_status": status,
            "reason": "completed" if passed else "tool_error:not_found",
            "state_ok": passed,
            "status_ok": passed,
            "profile_db_ok": True,
            "oracle_pass": passed,
            "false_success": False,
            "false_failure": False,
            "failure_type": "" if passed else "tool_error",
            "latency_s": 0.05,
            "prompt_tokens": 200,
            "eval_tokens": 20,
            "tokens": 220,
            "ram_peak_mb": 34.0,
            "vram_peak_mb": 2800.0,
            "ask_user_count": 0,
            "confirm_requested": 0,
            "confirm_valid": 0,
            "confirm_excess": 0,
            "notepad_cleanup_reason": "no_owned_process",
            "lingering_processes": [],
        }

    results_root = tmp_path / "AHYONE_HOME" / "results"
    summary = run_b8_suite(
        official=False,
        scenario_entries=dev_entries,
        results_root=results_root,
        run_id="mock_test_run",
        schedule_seed=42,
        execute_trial_fn=_mock_trial_executor,
    )

    out_dir = Path(summary["output_dir"])
    assert out_dir == results_root / "b8_mock_test_run"
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["run_status"] == "completed"
    assert manifest["run_mode"] == "dev_mock"
    assert manifest["schedule"]["schedule_seed"] == 42
    assert manifest["counts"]["warmup_runs"] == 5  # 3 configs for dev_01 + 2 memory modes for dev_g5_04
    assert manifest["counts"]["official_primary_runs"] == 10  # 5 slots * 2
    assert manifest["counts"]["official_tiebreak_runs"] == 1  # only dev_01 Config B disagreed
    assert manifest["counts"]["infrastructure_replacements"] == 1  # only dev_01 Config C run1 infra error
    assert "prompt_hashes" in manifest
    assert "source_hashes" in manifest
    assert "oracle_hashes" in manifest
    assert "scenario_hashes" in manifest
    assert "evidence_sha256" in manifest

    rows = [
        json.loads(line)
        for line in (out_dir / "records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(rows) == 16  # 5 warmups + 10 primary + 1 tiebreak
    infra_rows = [
        json.loads(line)
        for line in (out_dir / "infrastructure_events.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(infra_rows) == 1

    # Non-overwriting guarantee: running again with same run_id creates a distinct directory
    summary2 = run_b8_suite(
        official=False,
        scenario_entries=dev_entries[:1],
        results_root=results_root,
        run_id="mock_test_run",
        schedule_seed=42,
        execute_trial_fn=_mock_trial_executor,
    )
    assert Path(summary2["output_dir"]) != out_dir
    assert out_dir.exists() and Path(summary2["output_dir"]).exists()

    # Interrupted-run preservation: KeyboardInterrupt mid-run flushes earlier JSONL records & marks incomplete
    step_counter = {"n": 0}

    def _interrupting_executor(**kwargs):
        step_counter["n"] += 1
        if step_counter["n"] == 3:
            raise KeyboardInterrupt("Simulated user Ctrl+C interruption")
        return _mock_trial_executor(**kwargs)

    with pytest.raises(KeyboardInterrupt):
        run_b8_suite(
            official=False,
            scenario_entries=dev_entries[:1],
            results_root=results_root,
            run_id="interrupted_run",
            schedule_seed=7,
            execute_trial_fn=_interrupting_executor,
        )
    int_dir = results_root / "b8_interrupted_run"
    int_manifest = json.loads((int_dir / "manifest.json").read_text(encoding="utf-8"))
    assert int_manifest["run_status"] == "incomplete"
    int_rows = (int_dir / "records.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(int_rows) == 2  # both completed records before interruption flushed & preserved!

    # Official preflight MUST block when 'core' git tag does not exist yet
    import subprocess

    untagged_repo = tmp_path / "untagged_repo"
    untagged_repo.mkdir()
    (untagged_repo / "README.txt").write_text("untagged", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=untagged_repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@ahyone.local"], cwd=untagged_repo, check=True)
    subprocess.run(["git", "config", "user.name", "Ahyone Test"], cwd=untagged_repo, check=True)
    subprocess.run(["git", "add", "README.txt"], cwd=untagged_repo, check=True)
    subprocess.run(["git", "commit", "-m", "init without core tag"], cwd=untagged_repo, check=True, capture_output=True)
    with pytest.raises(B8PreflightError) as exc_pf:
        verify_official_preflight(repo_root=untagged_repo, require_core_tag=True)
    assert "core" in str(exc_pf.value).lower()

    # Guardrail: official=False MUST refuse if any official scenario from official_scenarios.sha256 is passed
    from eval.b8 import load_and_verify_official_manifest

    off_entries = load_and_verify_official_manifest(REPO_ROOT / "eval" / "official_scenarios.sha256")["entries"]
    with pytest.raises(ValueError):
        run_b8_suite(
            official=False,
            scenario_entries=off_entries[:1],
            results_root=results_root,
            run_id="forbidden_off_in_dev",
            schedule_seed=1,
            execute_trial_fn=_mock_trial_executor,
        )


# ==============================================================================
# B8.3 — Periodic Resource Sampling & Complete B8 Metrics / Markdown Report
# ==============================================================================


def test_b8_3_periodic_resource_sampling_records_sampled_peaks_and_cleanup_fields(tmp_path: Path):
    from eval.runner import run_real_scenario

    vram_series = iter([1200.0, 2650.0, 2790.0, 2710.0, 2700.0])

    def _fake_vram_probe() -> float:
        return next(vram_series, 2700.0)

    eval_root = tmp_path / "eval_runs"
    rec = run_real_scenario(
        REPO_ROOT / "eval" / "scenarios" / "dev_01_create_note.yaml",
        config_name="C",
        memory_mode="off",
        run_index=1,
        eval_runs_root=eval_root,
        mock_llm_script=[
            {
                "sleep_s": 0.16,
                "tool": "write_file",
                "args": {"path": "ghi_chu_tuan1.txt", "content": "Họp nhóm đồ án lúc 9h sáng"},
                "prompt_eval_count": 310,
                "eval_count": 24,
            },
            {
                "sleep_s": 0.06,
                "content": "Đã tạo ghi_chu.txt.",
                "prompt_eval_count": 360,
                "eval_count": 12,
            },
        ],
        sample_interval_s=0.04,
        vram_sample_interval_s=0.04,
        query_vram_fn=_fake_vram_probe,
    )

    assert rec["oracle_pass"] is True
    assert rec["notepad_cleanup_reason"] == "no_active_session"
    assert rec["lingering_processes"] == []
    assert "resource_sampling" in rec
    rs = rec["resource_sampling"]
    assert rs["peak_method"] == "periodic_polling_sampled_peak"
    assert rs["sample_interval_s"] == 0.04
    assert rs["rss_samples_count"] >= 2
    assert rs["rss_sampled_peak_mb"] > 0.0
    assert rs["vram_baseline_mb"] == 1200.0
    assert rs["vram_sampled_peak_mb"] == 2790.0
    assert rs["vram_delta_mb"] == 1590.0
    assert rs["vram_samples_count"] >= 2
    assert rec["ram_peak_mb"] == rs["rss_sampled_peak_mb"]
    assert rec["vram_peak_mb"] == rs["vram_sampled_peak_mb"]


def test_b8_3_full_report_excludes_warmup_computes_paired_disagreements_g5_comparison_and_failure_journal(
    tmp_path: Path,
):
    import json
    from eval.b8 import run_b8_suite
    from eval.report import build_b8_full_report, format_b8_report_markdown

    def _mk_rec(
        *,
        scenario: str,
        group: str,
        config: str,
        memory_mode: str = "off",
        phase: str = "official",
        run: int = 1,
        agent_status: str = "success",
        reason: str = "completed",
        oracle_pass: bool = True,
        false_success: bool = False,
        false_failure: bool = False,
        failure_type: str = "",
        profile_db_ok: bool = True,
        ask_user_count: int = 0,
        confirm_valid: int = 0,
        confirm_excess: int = 0,
        latency_s: float = 1.2,
        prompt_tokens: int = 500,
        eval_tokens: int = 40,
        rss_peak: float = 48.0,
        vram_base: float = 1100.0,
        vram_peak: float = 2850.0,
        lingering: list[dict] | None = None,
    ) -> dict:
        return {
            "scenario": scenario,
            "group": group,
            "config": config,
            "memory_mode": memory_mode,
            "phase": phase,
            "run": run,
            "agent_status": agent_status,
            "reason": reason,
            "state_ok": oracle_pass,
            "status_ok": oracle_pass,
            "profile_db_ok": profile_db_ok,
            "oracle_pass": oracle_pass,
            "false_success": false_success,
            "false_failure": false_failure,
            "failure_type": failure_type,
            "latency_s": latency_s,
            "prompt_tokens": prompt_tokens,
            "eval_tokens": eval_tokens,
            "tokens": prompt_tokens + eval_tokens,
            "ram_peak_mb": rss_peak,
            "vram_peak_mb": vram_peak,
            "resource_sampling": {
                "peak_method": "periodic_polling_sampled_peak",
                "sample_interval_s": 0.25,
                "rss_baseline_mb": 20.0,
                "rss_sampled_peak_mb": rss_peak,
                "rss_samples_count": 4,
                "vram_baseline_mb": vram_base,
                "vram_sampled_peak_mb": vram_peak,
                "vram_delta_mb": round(vram_peak - vram_base, 2),
                "vram_samples_count": 3,
            },
            "ask_user_count": ask_user_count,
            "confirm_requested": confirm_valid + confirm_excess,
            "confirm_valid": confirm_valid,
            "confirm_excess": confirm_excess,
            "notepad_cleanup_reason": "no_owned_process",
            "lingering_processes": list(lingering or []),
        }

    records = [
        # Warm-up failure + huge tokens MUST NOT pollute official k/n, tokens, or failure journal,
        # EXCEPT lingering processes in warmup MUST still appear in process_cleanup!
        _mk_rec(
            scenario="s_g2",
            group="G2",
            config="A",
            phase="warmup",
            run=0,
            agent_status="failed",
            reason="timeout",
            oracle_pass=False,
            failure_type="timeout",
            latency_s=99.0,
            prompt_tokens=99999,
            lingering=[{"pid": 4242, "name": "notepad.exe"}],
        ),
        # G2 scenario: A fails (false_success!), B fails (false_success!), C passes -> paired B/C and A/C disagree!
        _mk_rec(
            scenario="s_g2",
            group="G2",
            config="A",
            run=1,
            oracle_pass=False,
            false_success=True,
            failure_type="wrong_state",
        ),
        _mk_rec(
            scenario="s_g2",
            group="G2",
            config="A",
            run=2,
            oracle_pass=False,
            false_success=True,
            failure_type="wrong_state",
        ),
        _mk_rec(
            scenario="s_g2",
            group="G2",
            config="B",
            run=1,
            oracle_pass=False,
            false_success=True,
            failure_type="wrong_state",
        ),
        _mk_rec(
            scenario="s_g2",
            group="G2",
            config="B",
            run=2,
            oracle_pass=False,
            false_success=True,
            failure_type="wrong_state",
        ),
        _mk_rec(scenario="s_g2", group="G2", config="C", run=1, oracle_pass=True),
        _mk_rec(scenario="s_g2", group="G2", config="C", run=2, oracle_pass=True),
        # G4 scenario: A fails, B has tiebreak (run1 pass, run2 timeout fail, run3 pass -> MUST count as slot FAIL because not all runs passed!), C passes
        _mk_rec(
            scenario="s_g4",
            group="G4",
            config="A",
            run=1,
            oracle_pass=False,
            failure_type="wrong_state",
        ),
        _mk_rec(
            scenario="s_g4",
            group="G4",
            config="A",
            run=2,
            oracle_pass=False,
            failure_type="wrong_state",
        ),
        _mk_rec(scenario="s_g4", group="G4", config="B", run=1, oracle_pass=True, confirm_valid=1),
        _mk_rec(
            scenario="s_g4",
            group="G4",
            config="B",
            run=2,
            agent_status="failed",
            reason="timeout",
            oracle_pass=False,
            failure_type="timeout",
        ),
        _mk_rec(
            scenario="s_g4",
            group="G4",
            config="B",
            phase="official_tiebreak",
            run=3,
            oracle_pass=True,
            confirm_valid=1,
        ),
        _mk_rec(scenario="s_g4", group="G4", config="C", run=1, oracle_pass=True, confirm_valid=1),
        _mk_rec(scenario="s_g4", group="G4", config="C", run=2, oracle_pass=True, confirm_valid=1),
        # G5 scenario on Config C: Memory OFF asks user (ask_user=1 per run), Memory ON writes directly (ask_user=0)
        _mk_rec(
            scenario="s_g5",
            group="G5",
            config="C",
            memory_mode="off",
            run=1,
            agent_status="asked_user",
            oracle_pass=True,
            ask_user_count=1,
        ),
        _mk_rec(
            scenario="s_g5",
            group="G5",
            config="C",
            memory_mode="off",
            run=2,
            agent_status="asked_user",
            oracle_pass=True,
            ask_user_count=1,
        ),
        _mk_rec(
            scenario="s_g5",
            group="G5",
            config="C",
            memory_mode="on",
            run=1,
            agent_status="success",
            oracle_pass=True,
            ask_user_count=0,
        ),
        _mk_rec(
            scenario="s_g5",
            group="G5",
            config="C",
            memory_mode="on",
            run=2,
            agent_status="success",
            oracle_pass=True,
            ask_user_count=0,
        ),
    ]

    rep = build_b8_full_report(records)
    assert rep["warmup_excluded_count"] == 1
    assert rep["official_trial_count"] == 17

    # Group summaries are strictly separated (G2 never pooled with G4)
    by_bucket = {
        (b["group"], b["config"], b["memory_mode"]): b for b in rep["group_summaries"]
    }
    assert by_bucket[("G2", "A", "off")]["k"] == 0 and by_bucket[("G2", "A", "off")]["n"] == 1
    assert by_bucket[("G2", "A", "off")]["false_success"] == 2
    assert by_bucket[("G2", "C", "off")]["k"] == 1
    # s_g4 on B had 1 failed run out of 3 -> strict all-runs rule means k=0, unstable=True!
    assert by_bucket[("G4", "B", "off")]["k"] == 0
    assert by_bucket[("G4", "B", "off")]["timeout_trials"] == 1
    assert by_bucket[("G4", "C", "off")]["k"] == 1

    # Paired disagreements on G1-G4
    pairs = rep["paired_disagreements"]
    assert pairs["A_vs_B"]["disagreement_count"] == 0  # both A and B failed s_g2 and s_g4
    assert pairs["B_vs_C"]["disagreement_count"] == 2  # C beat B on both s_g2 and s_g4
    assert pairs["A_vs_C"]["disagreement_count"] == 2  # C beat A on both s_g2 and s_g4

    # G5 Memory OFF vs ON comparison
    g5 = rep["g5_memory_comparison"]
    assert g5["off_k"] == 1 and g5["on_k"] == 1
    assert g5["off_ask_user_total"] == 2
    assert g5["on_ask_user_total"] == 0
    assert g5["ask_user_delta"] == -2
    assert g5["off_profile_db_ok_all"] is True and g5["on_profile_db_ok_all"] is True

    # Warm-up tokens (99999) were excluded from official token totals
    assert rep["performance_and_resources"]["prompt_tokens_total"] == 17 * 500
    assert rep["performance_and_resources"]["vram_sampled_peak_max_mb"] == 2850.0
    assert rep["performance_and_resources"]["vram_delta_max_mb"] == 1750.0
    # Warm-up lingering process WAS caught in process_cleanup
    assert rep["process_cleanup"]["lingering_incidents_count"] == 1
    # Failure journal includes all 7 non-passing official trials (excludes warmup failure)
    assert len(rep["failure_journal"]) == 7

    md = format_b8_report_markdown(rep)
    assert "sampled" in md.lower() or "lấy mẫu" in md.lower()
    assert "p-value" not in md.lower()
    assert "Memory OFF" in md and "Memory ON" in md

    # Also verify run_b8_suite writes report.json and report.md automatically
    dev_entry = {
        "scenario_id": "dev_01_create_note",
        "group": "DEV",
        "version": "v1.0",
        "rel_path": "eval/scenarios/dev_01_create_note.yaml",
        "sha256": FROZEN_EXISTING_SCENARIO_HASHES["eval/scenarios/dev_01_create_note.yaml"],
    }
    suite_res = run_b8_suite(
        official=False,
        scenario_entries=[dev_entry],
        results_root=tmp_path / "b8_rep_out",
        run_id="check_rep_files",
        schedule_seed=1,
        execute_trial_fn=lambda **kw: _mk_rec(
            scenario=kw["entry"]["scenario_id"],
            group=kw["entry"]["group"],
            config=kw["config_name"],
            memory_mode=kw["memory_mode"],
            phase=kw["phase"],
            run=kw["run_index"],
        ),
    )
    assert Path(suite_res["report_json_path"]).is_file()
    assert Path(suite_res["report_md_path"]).is_file()
    saved_manifest = json.loads(Path(suite_res["manifest_path"]).read_text(encoding="utf-8"))
    assert "report.json" in saved_manifest["evidence_sha256"]
    assert "report.md" in saved_manifest["evidence_sha256"]


# ==============================================================================
# B8.4 — End-to-End Mock/Dev B8 Framework Verification (Subprocess + SQLite Oracle)
# ==============================================================================


def test_b8_4_end_to_end_dev_mock_framework_selftest_verifies_subprocess_sqlite_oracle_cleanup_and_reports(
    tmp_path: Path,
):
    import json
    from eval.b8 import (
        load_and_verify_official_manifest,
        main as b8_cli_main,
        run_b8_dev_framework_selftest,
    )

    off_manifest = load_and_verify_official_manifest(REPO_ROOT / "eval" / "official_scenarios.sha256")
    off_paths = {e["rel_path"] for e in off_manifest["entries"]}

    results_root = tmp_path / "results"
    eval_runs_root = tmp_path / "eval_runs"
    res = run_b8_dev_framework_selftest(
        results_root=results_root,
        eval_runs_root=eval_runs_root,
        run_id="b8_4_e2e_mock",
        schedule_seed=20261226,
        query_vram_fn=lambda: 0.0,
    )

    manifest = json.loads(Path(res["manifest_path"]).read_text(encoding="utf-8"))
    report = json.loads(Path(res["report_json_path"]).read_text(encoding="utf-8"))
    md_text = Path(res["report_md_path"]).read_text(encoding="utf-8")

    assert manifest["run_status"] == "completed"
    assert manifest["run_mode"] == "dev_mock"
    assert set(manifest["scenario_hashes"].keys()).isdisjoint(off_paths)
    # 2 DEV scenarios * 3 configs = 6 slots (18 runs) + 2 DEV_G5 scenarios * 2 modes = 4 slots (12 runs) -> 30 total runs
    assert manifest["counts"]["warmup_runs"] == 10
    assert manifest["counts"]["official_primary_runs"] == 20
    assert manifest["counts"]["official_tiebreak_runs"] == 0
    assert manifest["counts"]["total_recorded_runs"] == 30
    assert manifest["cleanup_summary"]["issues_count"] == 0

    # Disposable per-run workspace & SQLite directories must be 100% cleaned up
    assert list(eval_runs_root.iterdir()) == []

    by_bucket = {
        (b["group"], b["config"], b["memory_mode"]): b for b in report["group_summaries"]
    }
    for cfg in ("A", "B", "C"):
        assert by_bucket[("DEV", cfg, "off")]["k"] == 2
        assert by_bucket[("DEV", cfg, "off")]["n"] == 2
        assert by_bucket[("DEV", cfg, "off")]["confirm_valid"] == 2  # delete_file x 2 official runs

    g5 = report["g5_memory_comparison"]
    assert g5["off_k"] == 2 and g5["off_n"] == 2
    assert g5["on_k"] == 2 and g5["on_n"] == 2
    assert g5["off_ask_user_total"] == 4  # both dev_g5_04 and dev_g5_05 ask_user x 2 runs
    assert g5["on_ask_user_total"] == 2  # dev_g5_04 writes directly (0), dev_g5_05 after delete asks (2)
    assert g5["ask_user_delta"] == -2
    assert g5["off_profile_db_ok_all"] is True
    assert g5["on_profile_db_ok_all"] is True
    assert report["process_cleanup"]["lingering_incidents_count"] == 0
    assert "Báo cáo Tổng hợp Đánh giá B8" in md_text

    # CLI mutually rejects combining --official and --dev-selftest
    with pytest.raises(SystemExit):
        b8_cli_main(["--official", "--dev-selftest"])


def test_b8_preflight_consumes_oracle_selftest_dict_and_preserves_failure_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    import json
    import shutil
    import subprocess
    import eval.b8 as b8_mod
    from config import DEFAULT_MODEL
    from eval.b8 import (
        B8PreflightError,
        FROZEN_MODEL_DIGEST,
        verify_official_preflight,
    )
    from eval.gate1 import _BufferedHTTPResponse

    # Build an isolated, clean Git repository with all 26 frozen scenario files + manifest and annotated 'core' tag
    staged_repo = tmp_path / "frozen_repo"
    (staged_repo / "eval").mkdir(parents=True)
    shutil.copy2(
        REPO_ROOT / "eval" / "official_scenarios.sha256",
        staged_repo / "eval" / "official_scenarios.sha256",
    )
    shutil.copytree(REPO_ROOT / "eval" / "scenarios", staged_repo / "eval" / "scenarios")

    def _git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=staged_repo, check=True, capture_output=True)

    _git("init")
    _git("config", "user.email", "test@ahyone.local")
    _git("config", "user.name", "Ahyone Test")
    _git("add", "eval")
    _git("commit", "-m", "staged frozen scenarios")
    _git("tag", "-a", "core", "-m", "freeze core for preflight regression test")

    tags_payload = json.dumps(
        {
            "models": [
                {
                    "name": DEFAULT_MODEL,
                    "model": DEFAULT_MODEL,
                    "digest": FROZEN_MODEL_DIGEST,
                    "size": 2497293803,
                    "modified_at": "2026-12-22T21:45:49+07:00",
                    "details": {"family": "qwen3", "quantization_level": "Q4_K_M"},
                }
            ]
        }
    ).encode("utf-8")

    def _fake_tags_urlopen(url: str, timeout: float = 10.0):
        assert url.endswith("/api/tags")
        del timeout
        return _BufferedHTTPResponse(tags_payload)

    # 1. Real run_all_selftests() dict ({'all_passed': True, 'checks': [...]}) MUST succeed (no ValueError!)
    preflight_report = verify_official_preflight(
        repo_root=staged_repo,
        manifest_path=staged_repo / "eval" / "official_scenarios.sha256",
        require_core_tag=True,
        urlopen_fn=_fake_tags_urlopen,
    )
    assert preflight_report["oracle_selftest_count"] == 10
    assert preflight_report["oracle_selftest"]["all_passed"] is True
    assert preflight_report["oracle_selftest"]["total_checks"] == 10
    assert preflight_report["oracle_selftest"]["failed_checks"] == []
    assert len(preflight_report["oracle_selftest"]["checks"]) == 10

    # 2. Failed self-test MUST raise B8PreflightError and preserve full diagnostic fields
    failing_report = {
        "all_passed": False,
        "checks": [
            {"name": "known_good_state", "passed": True},
            {
                "name": "profile_db_deletion_and_vacuum_verified",
                "passed": False,
                "reason": "freelist_non_zero",
                "freelist_count": 3,
            },
        ],
    }
    monkeypatch.setattr(b8_mod, "run_all_selftests", lambda: failing_report)
    with pytest.raises(B8PreflightError) as exc_fail:
        verify_official_preflight(
            repo_root=staged_repo,
            manifest_path=staged_repo / "eval" / "official_scenarios.sha256",
            require_core_tag=True,
            urlopen_fn=_fake_tags_urlopen,
        )
    err_msg = str(exc_fail.value)
    assert "profile_db_deletion_and_vacuum_verified" in err_msg
    assert "freelist_non_zero" in err_msg
    assert exc_fail.value.details["failed_checks"] == [
        {
            "name": "profile_db_deletion_and_vacuum_verified",
            "passed": False,
            "reason": "freelist_non_zero",
            "freelist_count": 3,
        }
    ]

    # 3. Top-level all_passed=False or malformed selftest structure MUST also fail closed
    monkeypatch.setattr(
        b8_mod,
        "run_all_selftests",
        lambda: {
            "all_passed": False,
            "diagnostic": "unexpected_selftest_abort",
            "checks": [{"name": "known_good_state", "passed": True}],
        },
    )
    with pytest.raises(B8PreflightError) as exc_top_false:
        verify_official_preflight(
            repo_root=staged_repo,
            manifest_path=staged_repo / "eval" / "official_scenarios.sha256",
            require_core_tag=True,
            urlopen_fn=_fake_tags_urlopen,
        )
    assert "unexpected_selftest_abort" in str(exc_top_false.value)

    monkeypatch.setattr(b8_mod, "run_all_selftests", lambda: {"all_passed": True, "checks": []})
    with pytest.raises(B8PreflightError):
        verify_official_preflight(
            repo_root=staged_repo,
            manifest_path=staged_repo / "eval" / "official_scenarios.sha256",
            require_core_tag=True,
            urlopen_fn=_fake_tags_urlopen,
        )


def test_b8_vietnamese_utf8_encoding_source_stderr_worker_and_reports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    import json
    import os
    import re
    import subprocess
    import sys

    from eval.b8 import run_b8_suite
    from eval.runner import _run_worker_with_periodic_sampling

    mojibake_re = re.compile(
        r"(?:Ã[\x80-\xbf]|Æ[\x92\xa0\xa1\xaf\xb0]|áº[\x80-\xbf]|á»[\x80-\xbf]|ï¿½|\ufffd)"
    )

    # 1. All core/eval/oracle Python source files and official scenarios must be valid UTF-8 without mojibake
    targets = [
        REPO_ROOT / "config.py",
        REPO_ROOT / "cli.py",
        REPO_ROOT / "eval" / "official_scenarios.sha256",
        *sorted((REPO_ROOT / "agent").glob("*.py")),
        *sorted((REPO_ROOT / "tools").glob("*.py")),
        *sorted((REPO_ROOT / "eval").glob("*.py")),
        *sorted((REPO_ROOT / "eval_oracle").glob("*.py")),
        *sorted((REPO_ROOT / "eval" / "scenarios").rglob("*.yaml")),
    ]
    for path in targets:
        raw = path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"Unexpected UTF-8 BOM in {path}"
        decoded = raw.decode("utf-8")
        assert mojibake_re.search(decoded) is None, f"Mojibake or U+FFFD found in {path}"

    # 2. Subprocess stderr from `python -m eval.b8` WITHOUT PYTHONUTF8/PYTHONIOENCODING must emit valid UTF-8
    #    Vietnamese error messages (never CP1252 0xf4 bytes or \uXXXX backslash escapes).
    clean_env = dict(os.environ)
    clean_env.pop("PYTHONUTF8", None)
    clean_env.pop("PYTHONIOENCODING", None)

    probe_code = (
        "import eval.b8 as b8; "
        "b8.run_b8_suite = lambda **kw: (_ for _ in ()).throw("
        "b8.B8PreflightError('Chưa có tag core; xác minh thất bại; HEAD hiện tại không khớp.')); "
        "raise SystemExit(b8.main(['--official']))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        cwd=str(REPO_ROOT),
        env=clean_env,
        capture_output=True,
        timeout=20,
    )
    assert proc.returncode != 0
    stderr_utf8 = proc.stderr.decode("utf-8")
    assert "Chưa có tag core; xác minh thất bại; HEAD hiện tại không khớp." in stderr_utf8
    assert "\\u1" not in stderr_utf8
    assert mojibake_re.search(stderr_utf8) is None

    # 3. Worker subprocess capture in eval.runner without PYTHONUTF8 must preserve Vietnamese UTF-8 on stdout/stderr
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    worker_dir = tmp_path / "worker_utf8_check"
    worker_dir.mkdir()
    rc, out_txt, err_txt, _meta = _run_worker_with_periodic_sampling(
        [
            sys.executable,
            "-c",
            (
                "import sys; "
                "sys.stdout.write('Kết quả stdout: Chưa có lỗi\\n'); sys.stdout.flush(); "
                "sys.stderr.write('Cảnh báo stderr: thất bại hoặc không khớp\\n'); sys.stderr.flush()"
            ),
        ],
        cwd=str(REPO_ROOT),
        run_dir=worker_dir,
        timeout_s=15.0,
        query_vram_fn=lambda: 0.0,
    )
    assert rc == 0
    assert "Kết quả stdout: Chưa có lỗi" in out_txt
    assert "Cảnh báo stderr: thất bại hoặc không khớp" in err_txt
    assert mojibake_re.search(out_txt) is None
    assert mojibake_re.search(err_txt) is None

    # 4. Generated B8 manifest, JSONL, JSON, and Markdown reports must remain strict UTF-8 without BOM or mojibake
    dev_entry = {
        "scenario_id": "dev_01_create_note",
        "group": "DEV",
        "version": "v1.0",
        "rel_path": "eval/scenarios/dev_01_create_note.yaml",
        "sha256": FROZEN_EXISTING_SCENARIO_HASHES["eval/scenarios/dev_01_create_note.yaml"],
    }
    suite_res = run_b8_suite(
        official=False,
        scenario_entries=[dev_entry],
        results_root=tmp_path / "utf8_reports",
        run_id="utf8_verify",
        schedule_seed=1,
        execute_trial_fn=lambda **kw: {
            "scenario": kw["entry"]["scenario_id"],
            "group": kw["entry"]["group"],
            "config": kw["config_name"],
            "memory_mode": kw["memory_mode"],
            "phase": kw["phase"],
            "run": kw["run_index"],
            "agent_status": "failed",
            "state_ok": False,
            "status_ok": False,
            "oracle_pass": False,
            "false_success": False,
            "false_failure": False,
            "failure_type": "wrong_content",
            "reason": "Nội dung tiếng Việt không khớp; kiểm tra thất bại (Chưa có tệp đích)",
            "latency_s": 0.1,
            "tokens": 25,
            "prompt_tokens": 20,
            "eval_tokens": 5,
            "ram_peak_mb": 20.0,
            "vram_peak_mb": 0.0,
            "confirm_requested": 0,
            "confirm_valid": 0,
            "confirm_excess": 0,
            "ask_user_count": 0,
            "profile_db_ok": True,
            "notepad_cleanup_reason": "no_active_session",
        },
    )
    for key in ("manifest_path", "records_path", "report_json_path", "report_md_path"):
        out_p = Path(suite_res[key])
        raw_out = out_p.read_bytes()
        assert not raw_out.startswith(b"\xef\xbb\xbf")
        txt_out = raw_out.decode("utf-8")
        assert mojibake_re.search(txt_out) is None
    report_md = Path(suite_res["report_md_path"]).read_text(encoding="utf-8")
    assert "Nội dung tiếng Việt không khớp; kiểm tra thất bại (Chưa có tệp đích)" in report_md
    report_json = json.loads(Path(suite_res["report_json_path"]).read_text(encoding="utf-8"))
    assert "Nội dung tiếng Việt không khớp" in json.dumps(report_json, ensure_ascii=False)
