"""B8 official evaluation manifest verification, scheduler, and runner (DOCX §13, §15.1 B8, D-12)."""

import hashlib
from pathlib import Path
import re
from typing import Any

import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OFFICIAL_MANIFEST_PATH = REPO_ROOT / "eval" / "official_scenarios.sha256"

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

        actual_sha = hashlib.sha256(full_path.read_bytes()).hexdigest()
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
        "manifest_sha256": hashlib.sha256(m_path.read_bytes()).hexdigest(),
        "expected_total": EXPECTED_OFFICIAL_TOTAL,
        "group_counts": group_counts,
        "entries": entries,
    }
