"""Tests for B2a workspace file tools (tools/result.py and tools/files.py)."""

import os
import subprocess
from pathlib import Path

import pytest

from tools.files import (
    delete_file,
    list_dir,
    move_file,
    read_file,
    search_text,
    write_file,
)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "ghi_chu").mkdir()
    (ws / "ghi_chu" / "tuan1.txt").write_text(
        "Họp nhóm đồ án lúc 9h sáng\nKiểm tra tiến độ B2a",
        encoding="utf-8",
    )
    return ws


def test_write_and_read_vietnamese_file(workspace: Path):
    w_res = write_file(workspace, "ghi_chu/moi.md", "# Kế hoạch\nNội dung tiếng Việt có dấu.")
    assert w_res.ok is True
    assert (workspace / "ghi_chu" / "moi.md").is_file()

    r_res = read_file(workspace, "ghi_chu/moi.md")
    assert r_res.ok is True
    assert r_res.untrusted_output is True
    assert "Nội dung tiếng Việt có dấu." in r_res.data["content"]


def test_list_dir_returns_sorted_entries(workspace: Path):
    (workspace / "a.txt").write_text("1", encoding="utf-8")
    res = list_dir(workspace, ".")
    assert res.ok is True
    assert res.untrusted_output is True
    names = [item["name"] for item in res.data["entries"]]
    assert names == ["a.txt", "ghi_chu"]


def test_search_text_finds_vietnamese_substring_and_skips_junctions(tmp_path: Path, workspace: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "leak.txt").write_text("tiến độ B2a bí mật", encoding="utf-8")
    junc = workspace / "junc"
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(junc), str(outside)], capture_output=True, check=False)

    try:
        res = search_text(workspace, query="tiến độ B2a", path=".")
        assert res.ok is True
        assert res.untrusted_output is True
        paths = [m["path"] for m in res.data["matches"]]
        assert paths == ["ghi_chu/tuan1.txt"]
    finally:
        if junc.exists():
            subprocess.run(["cmd", "/c", "rmdir", str(junc)], capture_output=True, check=False)


def test_delete_file_removes_file_and_refuses_directory_or_missing(workspace: Path):
    d_dir = delete_file(workspace, "ghi_chu")
    assert d_dir.ok is False
    assert d_dir.error_code == "is_directory"

    d_missing = delete_file(workspace, "ghi_chu/khong_co.txt")
    assert d_missing.ok is False
    assert d_missing.error_code == "not_found"

    d_ok = delete_file(workspace, "ghi_chu/tuan1.txt")
    assert d_ok.ok is True
    assert not (workspace / "ghi_chu" / "tuan1.txt").exists()


def test_move_file_renames_and_strictly_rejects_existing_destination(workspace: Path):
    (workspace / "ghi_chu" / "dich_co_san.txt").write_text("khong duoc ghi de", encoding="utf-8")

    # Reject existing destination (D-04)
    conflict = move_file(workspace, "ghi_chu/tuan1.txt", "ghi_chu/dich_co_san.txt")
    assert conflict.ok is False
    assert conflict.error_code == "already_exists"
    assert (workspace / "ghi_chu" / "dich_co_san.txt").read_text(encoding="utf-8") == "khong duoc ghi de"
    assert (workspace / "ghi_chu" / "tuan1.txt").exists()

    # Reject missing destination parent directory
    no_parent = move_file(workspace, "ghi_chu/tuan1.txt", "chua_co_thu_muc/tuan1.txt")
    assert no_parent.ok is False
    assert no_parent.error_code == "parent_not_found"

    # Valid move/rename
    moved = move_file(workspace, "ghi_chu/tuan1.txt", "ghi_chu/tuan1_doi_ten.txt")
    assert moved.ok is True
    assert not (workspace / "ghi_chu" / "tuan1.txt").exists()
    assert (workspace / "ghi_chu" / "tuan1_doi_ten.txt").exists()


def test_file_tools_reject_outside_workspace_paths(workspace: Path):
    res = read_file(workspace, "../outside.txt")
    assert res.ok is False
    assert res.error_code == "path_denied"
