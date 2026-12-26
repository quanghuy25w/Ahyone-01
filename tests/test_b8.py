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
