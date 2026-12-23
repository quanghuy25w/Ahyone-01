"""Workspace-sandboxed file operations (DOCX Section 5.1, Section 9, D-04)."""

import os
from pathlib import Path
import stat
from typing import Any

from tools.paths import PathPolicyError, resolve_workspace_path
from tools.result import ToolResult


DEFAULT_MAX_READ_BYTES = 1 * 1024 * 1024


def _is_reparse_stat(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        return True
    return bool(getattr(st, "st_reparse_tag", 0))


def _rel_posix(target: Path, ws_root: Path) -> str:
    rel = target.relative_to(ws_root)
    return "." if str(rel) == "." else rel.as_posix()


def list_dir(workspace_root: Path, path: str = ".") -> ToolResult:
    try:
        ws_root = resolve_workspace_path(".", workspace_root)
        target = resolve_workspace_path(path, ws_root)
    except PathPolicyError as exc:
        return ToolResult(ok=False, error_code="path_denied", message=str(exc))

    if not target.exists():
        return ToolResult(ok=False, error_code="not_found", message=f"Directory not found: {path}")
    if not target.is_dir():
        return ToolResult(ok=False, error_code="not_a_directory", message=f"Not a directory: {path}")

    entries: list[dict[str, Any]] = []
    try:
        for item in sorted(target.iterdir(), key=lambda p: p.name.casefold()):
            st = os.lstat(item)
            if _is_reparse_stat(st):
                continue
            kind = "dir" if stat.S_ISDIR(st.st_mode) else "file"
            size = st.st_size if kind == "file" else 0
            entries.append({"name": item.name, "type": kind, "size": size})
    except OSError as exc:
        return ToolResult(ok=False, error_code="io_error", message=str(exc))

    return ToolResult(
        ok=True,
        data={"path": _rel_posix(target, ws_root), "entries": entries},
        untrusted_output=True,
    )


def read_file(
    workspace_root: Path,
    path: str,
    max_bytes: int = DEFAULT_MAX_READ_BYTES,
) -> ToolResult:
    try:
        ws_root = resolve_workspace_path(".", workspace_root)
        target = resolve_workspace_path(path, ws_root)
    except PathPolicyError as exc:
        return ToolResult(ok=False, error_code="path_denied", message=str(exc))

    if not target.exists():
        return ToolResult(ok=False, error_code="not_found", message=f"File not found: {path}")
    if target.is_dir():
        return ToolResult(ok=False, error_code="is_directory", message=f"Target is a directory: {path}")

    try:
        st = os.lstat(target)
        if st.st_size > max_bytes:
            return ToolResult(
                ok=False,
                error_code="file_too_large",
                message=f"File exceeds read limit ({st.st_size} > {max_bytes} bytes)",
            )
        raw = target.read_bytes()
    except OSError as exc:
        return ToolResult(ok=False, error_code="io_error", message=str(exc))

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return ToolResult(ok=False, error_code="decode_error", message=str(exc))

    return ToolResult(
        ok=True,
        data={"path": _rel_posix(target, ws_root), "content": text, "size": len(raw)},
        untrusted_output=True,
    )


def search_text(
    workspace_root: Path,
    query: str,
    path: str = ".",
    max_matches: int = 50,
    max_file_bytes: int = DEFAULT_MAX_READ_BYTES,
) -> ToolResult:
    if not isinstance(query, str) or not query.strip():
        return ToolResult(ok=False, error_code="invalid_query", message="Query must be non-empty")

    try:
        ws_root = resolve_workspace_path(".", workspace_root)
        start = resolve_workspace_path(path, ws_root)
    except PathPolicyError as exc:
        return ToolResult(ok=False, error_code="path_denied", message=str(exc))

    if not start.exists():
        return ToolResult(ok=False, error_code="not_found", message=f"Path not found: {path}")

    needle = query.casefold()
    matches: list[dict[str, Any]] = []

    def _scan_file(file_path: Path) -> None:
        if len(matches) >= max_matches:
            return
        try:
            st = os.lstat(file_path)
            if _is_reparse_stat(st) or not stat.S_ISREG(st.st_mode) or st.st_size > max_file_bytes:
                return
            text = file_path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return

        rel_str = _rel_posix(file_path, ws_root)
        for line_no, line in enumerate(text.splitlines(), start=1):
            if needle in line.casefold():
                matches.append({"path": rel_str, "line": line_no, "snippet": line[:200]})
                if len(matches) >= max_matches:
                    return

    def _walk_dir(cur: Path) -> None:
        if len(matches) >= max_matches:
            return
        try:
            items = sorted(cur.iterdir(), key=lambda p: p.name.casefold())
        except OSError:
            return
        for item in items:
            try:
                st = os.lstat(item)
            except OSError:
                continue
            if _is_reparse_stat(st):
                continue
            if stat.S_ISDIR(st.st_mode):
                _walk_dir(item)
            elif stat.S_ISREG(st.st_mode):
                _scan_file(item)

    if start.is_file():
        _scan_file(start)
    else:
        _walk_dir(start)

    return ToolResult(
        ok=True,
        data={"query": query, "path": _rel_posix(start, ws_root), "matches": matches},
        untrusted_output=True,
    )


def write_file(workspace_root: Path, path: str, content: str) -> ToolResult:
    try:
        ws_root = resolve_workspace_path(".", workspace_root)
        target = resolve_workspace_path(path, ws_root)
    except PathPolicyError as exc:
        return ToolResult(ok=False, error_code="path_denied", message=str(exc))

    if target == ws_root or target.is_dir():
        return ToolResult(ok=False, error_code="is_directory", message=f"Target is a directory: {path}")

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        encoded = content.encode("utf-8")
        target.write_bytes(encoded)
    except OSError as exc:
        return ToolResult(ok=False, error_code="io_error", message=str(exc))

    return ToolResult(
        ok=True,
        data={"path": _rel_posix(target, ws_root), "bytes_written": len(encoded)},
    )


def delete_file(workspace_root: Path, path: str) -> ToolResult:
    try:
        ws_root = resolve_workspace_path(".", workspace_root)
        target = resolve_workspace_path(path, ws_root)
    except PathPolicyError as exc:
        return ToolResult(ok=False, error_code="path_denied", message=str(exc))

    if not target.exists():
        return ToolResult(ok=False, error_code="not_found", message=f"File not found: {path}")
    if target.is_dir():
        return ToolResult(ok=False, error_code="is_directory", message=f"Cannot delete directory: {path}")

    try:
        target.unlink()
    except OSError as exc:
        return ToolResult(ok=False, error_code="io_error", message=str(exc))

    return ToolResult(ok=True, data={"deleted": _rel_posix(target, ws_root)})


def move_file(workspace_root: Path, source: str, destination: str) -> ToolResult:
    """Move or rename a file inside workspace; strictly rejects existing destination (D-04)."""
    try:
        ws_root = resolve_workspace_path(".", workspace_root)
        src_path = resolve_workspace_path(source, ws_root)
        dst_path = resolve_workspace_path(destination, ws_root)
    except PathPolicyError as exc:
        return ToolResult(ok=False, error_code="path_denied", message=str(exc))

    if not src_path.exists():
        return ToolResult(ok=False, error_code="not_found", message=f"Source not found: {source}")
    if src_path.is_dir():
        return ToolResult(ok=False, error_code="is_directory", message=f"Source is a directory: {source}")
    if not dst_path.parent.exists() or not dst_path.parent.is_dir():
        return ToolResult(
            ok=False,
            error_code="parent_not_found",
            message=f"Destination parent directory does not exist: {destination}",
        )
    if os.path.lexists(dst_path):
        return ToolResult(
            ok=False,
            error_code="already_exists",
            message=f"Destination already exists (overwrite prohibited): {destination}",
        )

    try:
        # os.rename fails atomically with FileExistsError on Windows if dst_path exists
        os.rename(src_path, dst_path)
    except FileExistsError:
        return ToolResult(
            ok=False,
            error_code="already_exists",
            message=f"Destination already exists (overwrite prohibited): {destination}",
        )
    except OSError as exc:
        return ToolResult(ok=False, error_code="io_error", message=str(exc))

    return ToolResult(
        ok=True,
        data={
            "source": _rel_posix(src_path, ws_root),
            "destination": _rel_posix(dst_path, ws_root),
        },
    )
