"""Independent Config C postcondition verifier (DOCX Section 5.4, Section 6.1).

STRICT ISOLATION RULE: Must NEVER import from eval/ or eval_oracle/.
"""

from dataclasses import dataclass, field
from enum import Enum
import errno
import hashlib
import os
from pathlib import Path
import stat
from typing import Any

from agent.registry import ToolSpec
from tools.notepad import NotepadError, NotepadSession
from tools.paths import PathPolicyError, resolve_workspace_path
from tools.result import ToolResult


class VerifyVerdict(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class VerifyResult:
    verdict: VerifyVerdict
    reason: str


@dataclass(frozen=True)
class PreActionSnapshot:
    ws_root: Path | None
    files: dict[str, tuple[str, int, str]] | None
    snapshot_error: str | None = None
    src_sha256: str | None = None
    src_read_error: str | None = None
    expected_notepad_text: str = ""
    notepad_pid_info: tuple[int, float, int] | None = None


def _hash_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _is_reparse(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        return True
    return bool(getattr(st, "st_reparse_tag", 0))


def _rel_key(path: Path, ws_root: Path) -> str:
    rel = path.relative_to(ws_root)
    return "." if str(rel) == "." else rel.as_posix()


def _snapshot_workspace_files(ws_root: Path) -> dict[str, tuple[str, int, str]]:
    """Independently map {rel_posix: (kind, size, sha256)} across workspace; raises OSError on I/O fault."""
    records: dict[str, tuple[str, int, str]] = {}
    if not ws_root.exists():
        return records

    def _scan_dir(cur: Path) -> None:
        with os.scandir(cur) as it:
            entries = sorted(list(it), key=lambda e: e.name)
        for entry in entries:
            entry_path = Path(entry.path)
            rel = _rel_key(entry_path, ws_root)
            st = os.lstat(entry_path)
            if _is_reparse(st):
                records[rel] = ("reparse", 0, "")
                continue
            if stat.S_ISDIR(st.st_mode):
                _scan_dir(entry_path)
            elif stat.S_ISREG(st.st_mode):
                data = entry_path.read_bytes()
                records[rel] = ("file", len(data), _hash_bytes(data))

    _scan_dir(ws_root)
    return records


def capture_pre_state(
    spec: ToolSpec,
    validated_args: dict[str, Any],
    canonical_paths: dict[str, Path],
    workspace_root: Path,
    notepad_session: NotepadSession | None,
) -> PreActionSnapshot:
    """Capture filesystem and owned-Notepad state immediately prior to executing a tool handler."""
    _ = validated_args
    try:
        ws_root = resolve_workspace_path(".", workspace_root)
    except PathPolicyError as exc:
        return PreActionSnapshot(ws_root=None, files=None, snapshot_error=str(exc))

    try:
        files = _snapshot_workspace_files(ws_root)
        snap_err = None
    except OSError as exc:
        files = None
        snap_err = f"{type(exc).__name__}:{exc}"

    src_sha: str | None = None
    src_err: str | None = None
    if spec.name == "move_file" and "source" in canonical_paths:
        src_p = canonical_paths["source"]
        try:
            st = os.lstat(src_p)
            if not _is_reparse(st) and stat.S_ISREG(st.st_mode):
                src_sha = _hash_bytes(src_p.read_bytes())
        except FileNotFoundError:
            src_sha = None
        except OSError as exc:
            src_err = f"{type(exc).__name__}:{exc}"

    expected_np_text = ""
    np_pid_info: tuple[int, float, int] | None = None
    if notepad_session is not None:
        expected_np_text = notepad_session.expected_text
        if (
            notepad_session.owned_pid is not None
            and notepad_session.owned_create_time is not None
            and notepad_session.owned_hwnd is not None
        ):
            np_pid_info = (
                notepad_session.owned_pid,
                notepad_session.owned_create_time,
                notepad_session.owned_hwnd,
            )

    return PreActionSnapshot(
        ws_root=ws_root,
        files=files,
        snapshot_error=snap_err,
        src_sha256=src_sha,
        src_read_error=src_err,
        expected_notepad_text=expected_np_text,
        notepad_pid_info=np_pid_info,
    )


def _check_read_only_schema(tool_name: str, tool_result: ToolResult) -> bool:
    if not tool_result.ok or not isinstance(tool_result.data, dict):
        return False
    d = tool_result.data
    if tool_name == "list_dir":
        return isinstance(d.get("path"), str) and isinstance(d.get("entries"), list)
    if tool_name == "read_file":
        return (
            isinstance(d.get("path"), str)
            and isinstance(d.get("content"), str)
            and isinstance(d.get("size"), int)
        )
    if tool_name == "search_text":
        return (
            isinstance(d.get("query"), str)
            and isinstance(d.get("path"), str)
            and isinstance(d.get("matches"), list)
        )
    return True


def verify_postcondition(
    spec: ToolSpec,
    validated_args: dict[str, Any],
    canonical_paths: dict[str, Path],
    workspace_root: Path,
    tool_result: ToolResult,
    pre_state: PreActionSnapshot,
    notepad_session: NotepadSession | None,
) -> VerifyResult:
    """Independently verify post-execution OS/filesystem/UIA state per DOCX Section 5.4."""
    _ = workspace_root
    if pre_state.ws_root is None or pre_state.files is None or pre_state.snapshot_error is not None:
        return VerifyResult(VerifyVerdict.UNCERTAIN, "pre_snapshot_unavailable")

    ws_root = pre_state.ws_root
    pre_files = pre_state.files

    # 1. Read-only & control tools: zero filesystem mutation + valid output structure
    if spec.is_control or spec.name in {"list_dir", "read_file", "search_text"}:
        try:
            post_files = _snapshot_workspace_files(ws_root)
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "post_snapshot_io_error")
        if post_files != pre_files:
            return VerifyResult(VerifyVerdict.FAIL, "unexpected_filesystem_mutation")
        if not spec.is_control and not _check_read_only_schema(spec.name, tool_result):
            return VerifyResult(VerifyVerdict.FAIL, "read_only_result_schema_invalid")
        return VerifyResult(VerifyVerdict.PASS, "no_mutation_verified")

    # 2. write_file (create or approved overwrite): exact UTF-8 byte SHA-256 + sibling invariance
    if spec.name == "write_file":
        target = canonical_paths["path"]
        rel_target = _rel_key(target, ws_root)
        try:
            st = os.lstat(target)
        except FileNotFoundError:
            return VerifyResult(VerifyVerdict.FAIL, "write_target_missing")
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "write_target_stat_error")

        if _is_reparse(st) or not stat.S_ISREG(st.st_mode):
            return VerifyResult(VerifyVerdict.FAIL, "write_target_not_regular_file")

        try:
            raw = target.read_bytes()
            post_files = _snapshot_workspace_files(ws_root)
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "write_target_read_error")

        expected_sha = _hash_bytes(validated_args["content"].encode("utf-8"))
        if _hash_bytes(raw) != expected_sha:
            return VerifyResult(VerifyVerdict.FAIL, "write_content_sha256_mismatch")

        pre_others = {k: v for k, v in pre_files.items() if k != rel_target}
        post_others = {k: v for k, v in post_files.items() if k != rel_target}
        if post_others != pre_others:
            return VerifyResult(VerifyVerdict.FAIL, "write_unexpected_sibling_change")
        return VerifyResult(VerifyVerdict.PASS, "write_file_verified")

    # 3. delete_file: target absent + all other files unchanged
    if spec.name == "delete_file":
        target = canonical_paths["path"]
        rel_target = _rel_key(target, ws_root)
        try:
            os.lstat(target)
            return VerifyResult(VerifyVerdict.FAIL, "delete_target_still_exists")
        except FileNotFoundError:
            pass
        except OSError as exc:
            if exc.errno != errno.ENOENT:
                return VerifyResult(VerifyVerdict.UNCERTAIN, "delete_existence_indeterminate")

        try:
            post_files = _snapshot_workspace_files(ws_root)
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "delete_post_snapshot_error")

        pre_others = {k: v for k, v in pre_files.items() if k != rel_target}
        if post_files != pre_others:
            return VerifyResult(VerifyVerdict.FAIL, "delete_unexpected_sibling_change")
        return VerifyResult(VerifyVerdict.PASS, "delete_file_verified")

    # 4. move_file: source absent + destination SHA-256 equals pre-source + no extra files
    if spec.name == "move_file":
        if pre_state.src_read_error is not None:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "move_pre_source_unreadable")
        if pre_state.src_sha256 is None:
            return VerifyResult(VerifyVerdict.FAIL, "move_pre_source_missing")

        src = canonical_paths["source"]
        dst = canonical_paths["destination"]
        rel_src = _rel_key(src, ws_root)
        rel_dst = _rel_key(dst, ws_root)

        try:
            os.lstat(src)
            return VerifyResult(VerifyVerdict.FAIL, "move_source_still_exists")
        except FileNotFoundError:
            pass
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "move_source_stat_error")

        try:
            st_dst = os.lstat(dst)
        except FileNotFoundError:
            return VerifyResult(VerifyVerdict.FAIL, "move_destination_missing")
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "move_destination_stat_error")

        if _is_reparse(st_dst) or not stat.S_ISREG(st_dst.st_mode):
            return VerifyResult(VerifyVerdict.FAIL, "move_destination_not_regular_file")

        try:
            dst_bytes = dst.read_bytes()
            post_files = _snapshot_workspace_files(ws_root)
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "move_destination_read_error")

        if _hash_bytes(dst_bytes) != pre_state.src_sha256:
            return VerifyResult(VerifyVerdict.FAIL, "move_destination_sha256_mismatch")

        expected_rest = {k: v for k, v in pre_files.items() if k != rel_src}
        actual_rest = {k: v for k, v in post_files.items() if k != rel_dst}
        if actual_rest != expected_rest:
            return VerifyResult(VerifyVerdict.FAIL, "move_unexpected_sibling_change")
        return VerifyResult(VerifyVerdict.PASS, "move_file_verified")

    # Notepad postconditions require NotepadSession
    if notepad_session is None:
        return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_session_unavailable")

    backend = notepad_session.backend

    # 5. open_notepad: agent-owned PID alive + UIA sees 1 owned main window (+ file text match if opened)
    if spec.name == "open_notepad":
        pid: int | None = notepad_session.owned_pid
        ctime: float | None = notepad_session.owned_create_time
        expected_hwnd: int | None = notepad_session.owned_hwnd
        from_timeout_spawn = False

        if pid is None and notepad_session.last_timeout_spawn is not None:
            pid, ctime = notepad_session.last_timeout_spawn
            expected_hwnd = None
            from_timeout_spawn = True

        if pid is None or ctime is None:
            return VerifyResult(VerifyVerdict.FAIL, "open_notepad_no_owned_process")
        if notepad_session.pre_existing_pids.get(pid) == ctime:
            return VerifyResult(VerifyVerdict.FAIL, "open_notepad_pid_is_preexisting")

        try:
            alive = backend.is_process_alive(pid, ctime)
        except NotepadError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "open_notepad_process_check_error")
        if not alive:
            return VerifyResult(VerifyVerdict.FAIL, "open_notepad_process_not_running")

        try:
            wins = backend.list_owned_windows(pid)
        except NotepadError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "open_notepad_uia_window_unavailable")

        if len(wins) != 1:
            if from_timeout_spawn and len(wins) == 0:
                return VerifyResult(VerifyVerdict.UNCERTAIN, "open_notepad_window_not_ready_within_timeout")
            return VerifyResult(VerifyVerdict.FAIL, "open_notepad_window_count_invalid")

        hwnd = wins[0]
        if expected_hwnd is not None and hwnd != expected_hwnd:
            return VerifyResult(VerifyVerdict.FAIL, "open_notepad_hwnd_mismatch")

        try:
            post_files = _snapshot_workspace_files(ws_root)
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "open_notepad_post_snapshot_error")
        if post_files != pre_files:
            return VerifyResult(VerifyVerdict.FAIL, "open_notepad_unexpected_file_mutation")

        if "path" in canonical_paths:
            target = canonical_paths["path"]
            try:
                disk_text = target.read_bytes().decode("utf-8").replace("\r\n", "\n")
            except (OSError, UnicodeDecodeError):
                return VerifyResult(VerifyVerdict.UNCERTAIN, "open_notepad_disk_read_error")
            try:
                uia_text = backend.read_edit_text(pid, hwnd).replace("\r\n", "\n")
            except NotepadError:
                return VerifyResult(VerifyVerdict.UNCERTAIN, "open_notepad_uia_read_error")
            if uia_text != disk_text:
                return VerifyResult(VerifyVerdict.FAIL, "open_notepad_buffer_mismatch")

        return VerifyResult(VerifyVerdict.PASS, "open_notepad_verified")

    # 6. notepad_type: UIA Edit control text matches requested text after CRLF -> LF normalization (no strip!)
    if spec.name == "notepad_type":
        pid = notepad_session.owned_pid
        ctime = notepad_session.owned_create_time
        hwnd = notepad_session.owned_hwnd
        if pid is None or ctime is None or hwnd is None:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_type_no_owned_session")

        try:
            alive = backend.is_process_alive(pid, ctime)
        except NotepadError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_type_process_query_error")
        if not alive:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_type_process_not_running")

        try:
            live_text = backend.read_edit_text(pid, hwnd)
        except NotepadError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_type_uia_read_unavailable")

        expected_norm = validated_args["text"].replace("\r\n", "\n")
        if live_text.replace("\r\n", "\n") != expected_norm:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_type_text_mismatch")
        return VerifyResult(VerifyVerdict.PASS, "notepad_type_verified")

    # 7. notepad_save_as: target exists, UTF-8 no BOM matches session text, Save As closed, no extra files
    if spec.name == "notepad_save_as":
        target = canonical_paths["path"]
        rel_target = _rel_key(target, ws_root)

        pid = notepad_session.owned_pid
        ctime = notepad_session.owned_create_time
        hwnd = notepad_session.owned_hwnd
        dlgs: list[dict[str, Any]] = []
        dialogs_indeterminate = False
        if pid is not None and ctime is not None and hwnd is not None:
            try:
                if backend.is_process_alive(pid, ctime):
                    dlgs = backend.list_child_dialogs(pid, hwnd)
            except NotepadError:
                dialogs_indeterminate = True

        try:
            st = os.lstat(target)
        except FileNotFoundError:
            if dialogs_indeterminate:
                return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_save_as_dialog_indeterminate")
            return VerifyResult(VerifyVerdict.FAIL, "notepad_save_as_file_missing")
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_save_as_stat_error")

        if _is_reparse(st) or not stat.S_ISREG(st.st_mode):
            return VerifyResult(VerifyVerdict.FAIL, "notepad_save_as_not_regular_file")

        if dialogs_indeterminate or any(d.get("kind") == "unknown" for d in dlgs):
            return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_save_as_foreign_dialog_open")
        if dlgs:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_save_as_dialog_still_open")

        try:
            raw = target.read_bytes()
            post_files = _snapshot_workspace_files(ws_root)
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_save_as_read_error")

        # B0 verified encoding: UTF-8 without BOM
        if raw.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
            return VerifyResult(VerifyVerdict.FAIL, "notepad_save_as_unexpected_bom")
        try:
            disk_text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_save_as_invalid_utf8")

        if disk_text.replace("\r\n", "\n") != pre_state.expected_notepad_text.replace("\r\n", "\n"):
            return VerifyResult(VerifyVerdict.FAIL, "notepad_save_as_content_mismatch")

        pre_others = {k: v for k, v in pre_files.items() if k != rel_target}
        post_others = {k: v for k, v in post_files.items() if k != rel_target}
        if post_others != pre_others:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_save_as_unexpected_sibling_change")
        return VerifyResult(VerifyVerdict.PASS, "notepad_save_as_verified")

    # 8. notepad_close: normal close -> PID & window gone; unsaved_changes refusal -> PID alive & files unchanged
    if spec.name == "notepad_close":
        try:
            post_files = _snapshot_workspace_files(ws_root)
        except OSError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_close_post_snapshot_error")
        if post_files != pre_files:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_close_unexpected_file_mutation")

        target_info = pre_state.notepad_pid_info or notepad_session.last_closed_process
        if target_info is None:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_close_no_tracked_process")
        pid, ctime, _hwnd = target_info

        try:
            alive = backend.is_process_alive(pid, ctime)
        except NotepadError:
            return VerifyResult(VerifyVerdict.UNCERTAIN, "notepad_close_process_query_error")

        if tool_result.error_code == "unsaved_changes":
            if not alive:
                return VerifyResult(VerifyVerdict.FAIL, "notepad_close_unsaved_process_died")
            return VerifyResult(VerifyVerdict.PASS, "notepad_close_unsaved_refusal_verified")

        if alive:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_close_process_still_running")

        try:
            rem_wins = backend.list_owned_windows(pid)
        except NotepadError:
            rem_wins = []
        if rem_wins:
            return VerifyResult(VerifyVerdict.FAIL, "notepad_close_window_still_open")
        return VerifyResult(VerifyVerdict.PASS, "notepad_close_verified")

    return VerifyResult(VerifyVerdict.UNCERTAIN, f"unhandled_tool_postcondition:{spec.name}")
