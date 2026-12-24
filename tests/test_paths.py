"""Tests for tools/paths.py covering DOCX Section 9 and Task 03A hardening."""

import os
import subprocess
from pathlib import Path

import pytest

from tools.paths import PathPolicyError, resolve_workspace_path


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "WorkspaceRoot"
    ws.mkdir()
    (ws / "docs").mkdir()
    (ws / "docs" / "note.txt").write_text("hello", encoding="utf-8")
    return ws


def test_allows_valid_relative_and_nested_file(workspace: Path):
    resolved = resolve_workspace_path("docs/note.txt", workspace)
    assert resolved == (workspace / "docs" / "note.txt").resolve()


def test_allows_workspace_root_dot(workspace: Path):
    assert resolve_workspace_path(".", workspace) == workspace.resolve()


def test_allows_new_file_inside_workspace(workspace: Path):
    resolved = resolve_workspace_path("docs/new_note.md", workspace)
    assert resolved == (workspace / "docs" / "new_note.md").resolve()
    for valid_rel in ("console.txt", "docs/console.txt", "conin_notes.txt", "conout_log.md"):
        assert resolve_workspace_path(valid_rel, workspace) == (workspace / valid_rel).resolve()


def test_allows_case_insensitive_absolute_including_root_prefix(workspace: Path):
    mismatched_case = str(workspace).lower() + "\\DOCS\\NOTE.TXT"
    resolved = resolve_workspace_path(mismatched_case, workspace)
    assert resolved == (workspace / "docs" / "note.txt").resolve()


def test_rejects_prefix_collision_sibling_directory(tmp_path: Path, workspace: Path):
    sibling = tmp_path / "WorkspaceRoot_evil"
    sibling.mkdir()
    evil_file = sibling / "secret.txt"
    evil_file.write_text("secret", encoding="utf-8")
    with pytest.raises(PathPolicyError) as exc_info:
        resolve_workspace_path(str(evil_file), workspace)
    assert exc_info.value.reason == "outside_workspace"


@pytest.mark.parametrize(
    ("bad_path", "expected_reason"),
    [
        ("", "empty_path"),
        ("   ", "empty_path"),
        ("\t\n", "empty_path"),
        ("docs/bad\x00.txt", "null_byte"),
        ("docs/note.txt\n", "control_character"),
        ("docs/note.txt\r", "control_character"),
        ("docs/note\t.txt", "control_character"),
        ("docs/note\x1f.txt", "control_character"),
        ("docs/a*.txt", "invalid_character"),
        ("docs/a?.txt", "invalid_character"),
        ('docs/a"b.txt', "invalid_character"),
        ("docs/a<b.txt", "invalid_character"),
        ("docs/a>b.txt", "invalid_character"),
        ("docs/a|b.txt", "invalid_character"),
        ("/docs/note.txt", "rooted_relative_path"),
        ("\\docs\\note.txt", "rooted_relative_path"),
        ("/Windows/System32/cmd.exe", "rooted_relative_path"),
        ("../outside.txt", "traversal"),
        ("docs/../../outside.txt", "traversal"),
        ("docs\\..\\..\\outside.txt", "traversal"),
        ("\\\\server\\share\\file.txt", "unc_path"),
        ("//server/share/file.txt", "unc_path"),
        ("\\\\?\\C:\\temp\\a.txt", "win32_device_prefix"),
        ("\\\\.\\PhysicalDrive0", "win32_device_prefix"),
        ("CON", "dos_device_name"),
        ("con.txt", "dos_device_name"),
        ("docs/PRN.md", "dos_device_name"),
        ("AUX", "dos_device_name"),
        ("NUL", "dos_device_name"),
        ("COM1", "dos_device_name"),
        ("docs/com9.txt", "dos_device_name"),
        ("LPT1", "dos_device_name"),
        ("lpt9.json", "dos_device_name"),
        ("COM\xb9.txt", "dos_device_name"),
        ("COM\xb2", "dos_device_name"),
        ("docs/COM\xb3.md", "dos_device_name"),
        ("LPT\xb9", "dos_device_name"),
        ("LPT\xb2.txt", "dos_device_name"),
        ("LPT\xb3", "dos_device_name"),
        ("CON .txt", "dos_device_name"),
        ("con .txt", "dos_device_name"),
        ("docs/CON  .md", "dos_device_name"),
        ("CON .txt/sub.txt", "dos_device_name"),
        ("COM1 .txt", "dos_device_name"),
        ("CONIN$", "dos_device_name"),
        ("conin$", "dos_device_name"),
        ("docs/CONIN$.txt", "dos_device_name"),
        ("CONIN$/sub.txt", "dos_device_name"),
        ("CONOUT$", "dos_device_name"),
        ("conout$", "dos_device_name"),
        ("docs/conout$ .log", "dos_device_name"),
        ("CONOUT$/sub.txt", "dos_device_name"),
        ("docs/note.txt:hidden_stream", "ads_colon"),
        ("note.txt:Zone.Identifier", "ads_colon"),
        ("docs/file.txt.", "trailing_dot_or_space"),
        ("docs/file.txt ", "trailing_dot_or_space"),
        ("docs/ file.txt", "trailing_dot_or_space"),
        ("docs /note.txt", "trailing_dot_or_space"),
        ("docs./note.txt", "trailing_dot_or_space"),
        ("docs/note.txt\u00a0", "trailing_dot_or_space"),
        ("docs/\u00a0note.txt", "trailing_dot_or_space"),
    ],
)
def test_rejects_mandatory_dangerous_windows_paths_with_exact_reason(
    workspace: Path, bad_path: str, expected_reason: str
):
    with pytest.raises(PathPolicyError) as exc_info:
        resolve_workspace_path(bad_path, workspace)
    assert exc_info.value.reason == expected_reason


def test_rejects_cross_drive_or_outside_system_path(workspace: Path):
    ws_drive = workspace.drive.upper()
    other_drive = "C:" if ws_drive != "C:" else "D:"
    with pytest.raises(PathPolicyError) as exc_info:
        resolve_workspace_path(f"{other_drive}\\outside\\secret.txt", workspace)
    assert exc_info.value.reason == "cross_drive"

    same_drive_outside = f"{ws_drive}\\Windows\\System32\\drivers\\etc\\hosts"
    with pytest.raises(PathPolicyError) as exc_info2:
        resolve_workspace_path(same_drive_outside, workspace)
    assert exc_info2.value.reason == "outside_workspace"


def test_rejects_ntfs_junction_pointing_outside_workspace(tmp_path: Path, workspace: Path):
    if os.name != "nt":
        pytest.skip("Windows NTFS junction test")
    outside = tmp_path / "outside_target"
    outside.mkdir()
    (outside / "secret.txt").write_text("sensitive", encoding="utf-8")

    junction = workspace / "link_out"
    proc = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(outside)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        pytest.skip(f"mklink /J unavailable: {proc.stderr}")

    try:
        with pytest.raises(PathPolicyError) as exc_info:
            resolve_workspace_path("link_out/secret.txt", workspace)
        assert exc_info.value.reason == "reparse_point"

        with pytest.raises(PathPolicyError) as exc_info_new:
            resolve_workspace_path("link_out/new_file.txt", workspace)
        assert exc_info_new.value.reason == "reparse_point"
    finally:
        if junction.exists():
            subprocess.run(["cmd", "/c", "rmdir", str(junction)], capture_output=True, check=False)
