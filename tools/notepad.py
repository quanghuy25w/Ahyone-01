"""PID-scoped Windows Notepad UI Automation tools (DOCX Section 5.1, Section 10, D-09).

STRICT LAYER RULE: Must NEVER import from agent/, eval/, or eval_oracle/.
"""

from dataclasses import dataclass, field
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import time
from typing import Any, Protocol

import psutil

from tools.paths import PathPolicyError, resolve_workspace_path
from tools.result import ToolResult


DEFAULT_MAX_OPEN_BYTES = 1 * 1024 * 1024
SYSTEM_NOTEPAD_EXE = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "notepad.exe"


class NotepadError(RuntimeError):
    """Base exception for Notepad UIA backend errors."""


class NotepadTimeoutError(NotepadError):
    """Raised when waiting for a Notepad window or dialog exceeds timeout_s (never retried)."""


class NotepadWindowHandoffError(NotepadError):
    """Raised when spawned notepad.exe exits or hands off to an existing user Notepad process."""


class NotepadUnexpectedDialogError(NotepadError):
    """Raised when an unrecognized modal dialog appears (must never be auto-answered)."""


class NotepadOverwriteNotApprovedError(NotepadError):
    """Raised when Notepad displays an overwrite confirmation while overwrite_approved is False."""


class NotepadUiaError(NotepadError):
    """Raised when UIA element lookup or property read/write fails."""


@dataclass(frozen=True)
class CleanupReport:
    closed: bool
    left_open: bool
    reason: str
    warning_vi: str = ""


class NotepadBackendProtocol(Protocol):
    def list_notepad_processes(self) -> dict[int, float]: ...

    def spawn_notepad(self, file_path: Path | None, timeout_s: float) -> tuple[int, float]: ...

    def is_process_alive(self, pid: int, create_time: float) -> bool: ...

    def wait_main_window(self, pid: int, timeout_s: float) -> int: ...

    def list_owned_windows(self, pid: int) -> list[int]: ...

    def count_tabs(self, pid: int, hwnd: int) -> int: ...

    def read_edit_text(self, pid: int, hwnd: int) -> str: ...

    def write_edit_text(self, pid: int, hwnd: int, text: str) -> None: ...

    def list_child_dialogs(self, pid: int, hwnd: int) -> list[dict[str, Any]]: ...

    def save_as(
        self,
        pid: int,
        hwnd: int,
        target_path: Path,
        *,
        overwrite_approved: bool,
        timeout_s: float,
    ) -> None: ...

    def close_window(self, pid: int, hwnd: int, timeout_s: float) -> None: ...

    def terminate_process(self, pid: int, create_time: float, timeout_s: float = 3.0) -> bool: ...


def _classify_dialog_controls(dlg: Any) -> dict[str, Any]:
    """Classify a Notepad child modal dialog solely by control structure / automation_id (DOCX §10)."""
    filename_edit = None
    save_btn = None
    cancel_btn = None
    yes_btn = None
    no_btn = None

    for ctrl in dlg.descendants():
        ei = ctrl.element_info
        ctype = ei.control_type
        aid = ei.automation_id or ""
        if ctype == "Edit" and aid == "1001":
            filename_edit = ctrl
        elif ctype == "Button":
            if aid == "1":
                save_btn = ctrl
            elif aid == "2":
                cancel_btn = ctrl
            elif aid in {"CommandButton_6", "6"}:
                yes_btn = ctrl
            elif aid in {"CommandButton_7", "7"}:
                no_btn = ctrl

    hwnd = int(getattr(dlg, "handle", 0) or 0)
    auto_id = dlg.element_info.automation_id or ""
    if filename_edit is not None and save_btn is not None:
        return {
            "hwnd": hwnd,
            "kind": "save_as",
            "auto_id": auto_id,
            "filename_edit": filename_edit,
            "save_btn": save_btn,
            "cancel_btn": cancel_btn,
        }
    if yes_btn is not None and no_btn is not None:
        return {
            "hwnd": hwnd,
            "kind": "confirm_overwrite",
            "auto_id": auto_id,
            "yes_btn": yes_btn,
            "no_btn": no_btn,
        }
    return {
        "hwnd": hwnd,
        "kind": "unknown",
        "auto_id": auto_id,
    }


_WM_SETTEXT = 0x000C
_WM_CLOSE = 0x0010
_WM_COMMAND = 0x0111
_EM_SETSEL = 0x00B1
_EM_REPLACESEL = 0x00C2
_BM_CLICK = 0x00F5
_MF_BYCOMMAND = 0x0000
_MF_GRAYED = 0x0001
_MF_DISABLED = 0x0002
_NOTEPAD_CMD_SAVE_AS = 4

if os.name == "nt":
    _user32 = ctypes.windll.user32
    _user32.IsWindow.argtypes = [wintypes.HWND]
    _user32.IsWindow.restype = wintypes.BOOL
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.SendMessageW.restype = wintypes.LPARAM
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostMessageW.restype = wintypes.BOOL
    _user32.GetMenu.argtypes = [wintypes.HWND]
    _user32.GetMenu.restype = wintypes.HMENU
    _user32.GetSubMenu.argtypes = [wintypes.HMENU, ctypes.c_int]
    _user32.GetSubMenu.restype = wintypes.HMENU
    _user32.GetMenuItemCount.argtypes = [wintypes.HMENU]
    _user32.GetMenuItemCount.restype = ctypes.c_int
    _user32.GetMenuItemID.argtypes = [wintypes.HMENU, ctypes.c_int]
    _user32.GetMenuItemID.restype = wintypes.UINT
    _user32.GetMenuState.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    _user32.GetMenuState.restype = wintypes.UINT
else:
    _user32 = None


def _verify_owned_hwnd(
    hwnd: int,
    expected_pid: int,
    expected_create_time: float | None = None,
) -> int:
    """Validate that hwnd is a live Win32 window belonging strictly to the Agent-owned Notepad PID/session."""
    if _user32 is None:
        raise NotepadUiaError("Win32 HWND operations require Windows")
    if not isinstance(hwnd, int) or hwnd <= 0 or not _user32.IsWindow(wintypes.HWND(hwnd)):
        raise NotepadUiaError(f"Stale or invalid HWND: {hwnd}")

    owner_pid = wintypes.DWORD(0)
    tid = _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(owner_pid))
    if not tid or not _user32.IsWindow(wintypes.HWND(hwnd)):
        raise NotepadUiaError(f"Stale or invalid HWND: {hwnd}")
    if int(owner_pid.value) != int(expected_pid):
        raise NotepadUiaError(
            f"Refusing HWND {hwnd} owned by pid={owner_pid.value} (expected pid={expected_pid})"
        )

    try:
        proc = psutil.Process(expected_pid)
        if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
            raise NotepadUiaError(f"Process pid={expected_pid} is no longer running")
        if (proc.name() or "").casefold() != "notepad.exe":
            raise NotepadUiaError(f"Process pid={expected_pid} is not notepad.exe")
        if expected_create_time is not None and (
            round(float(proc.create_time()), 3) != round(float(expected_create_time), 3)
        ):
            raise NotepadUiaError(
                f"Process pid={expected_pid} create_time mismatch during HWND verification"
            )
    except (psutil.NoSuchProcess, psutil.ZombieProcess) as exc:
        raise NotepadUiaError(f"Process pid={expected_pid} exited during HWND verification") from exc
    except psutil.AccessDenied as exc:
        raise NotepadUiaError(f"Access denied verifying pid={expected_pid}: {exc}") from exc

    if not _user32.IsWindow(wintypes.HWND(hwnd)):
        raise NotepadUiaError(f"Stale or invalid HWND: {hwnd}")
    return int(hwnd)


def _resolve_save_as_command_id(
    main_hwnd: int,
    expected_pid: int,
    expected_create_time: float | None = None,
) -> int:
    """Resolve and validate the Win32 File > Save As menu command ID directly from owned_hwnd."""
    verified_hwnd = _verify_owned_hwnd(main_hwnd, expected_pid, expected_create_time)
    hmenu = _user32.GetMenu(wintypes.HWND(verified_hwnd))
    if not hmenu:
        raise NotepadUiaError(f"Owned Notepad window hwnd={verified_hwnd} has no Win32 menu bar")
    file_menu = _user32.GetSubMenu(wintypes.HMENU(hmenu), 0)
    if not file_menu:
        raise NotepadUiaError(f"Owned Notepad window hwnd={verified_hwnd} has no File submenu")

    item_count = int(_user32.GetMenuItemCount(wintypes.HMENU(file_menu)))
    found_cmd = False
    for idx in range(max(0, item_count)):
        if int(_user32.GetMenuItemID(wintypes.HMENU(file_menu), idx)) == _NOTEPAD_CMD_SAVE_AS:
            found_cmd = True
            break
    if not found_cmd:
        raise NotepadUiaError("File > Save As command ID not found in owned Notepad menu")

    state = int(_user32.GetMenuState(wintypes.HMENU(file_menu), _NOTEPAD_CMD_SAVE_AS, _MF_BYCOMMAND))
    if state == 0xFFFFFFFF or (state & (_MF_DISABLED | _MF_GRAYED)):
        raise NotepadUiaError("File > Save As menu command is unavailable or disabled")
    return _NOTEPAD_CMD_SAVE_AS


def _trigger_save_as_command(
    main_hwnd: int,
    expected_pid: int,
    expected_create_time: float | None = None,
) -> None:
    """Open Save As via targeted WM_COMMAND on the verified Notepad HWND (zero global keyboard input)."""
    cmd_id = _resolve_save_as_command_id(main_hwnd, expected_pid, expected_create_time)
    verified_hwnd = _verify_owned_hwnd(main_hwnd, expected_pid, expected_create_time)
    if not _user32.PostMessageW(wintypes.HWND(verified_hwnd), _WM_COMMAND, cmd_id & 0xFFFF, 0):
        raise NotepadUiaError(f"PostMessageW(WM_COMMAND, SaveAs) failed for hwnd={verified_hwnd}")


def _click_owned_button(
    btn: Any,
    expected_pid: int,
    expected_create_time: float | None = None,
) -> None:
    """Click a dialog Button strictly belonging to expected_pid via async Win32 BM_CLICK (no mouse/keyboard fallback)."""
    btn_hwnd = _verify_owned_hwnd(
        int(getattr(btn, "handle", 0) or 0),
        expected_pid,
        expected_create_time,
    )
    if not _user32.PostMessageW(wintypes.HWND(btn_hwnd), _BM_CLICK, 0, 0):
        raise NotepadUiaError(f"PostMessageW(BM_CLICK) failed for button hwnd={btn_hwnd}")


def _set_save_as_filename(
    edit_ctrl: Any,
    target_path: Path,
    expected_pid: int,
    expected_create_time: float | None = None,
) -> None:
    """Set Unicode path in Common Item Dialog Edit 1001 via targeted EM_SETSEL + EM_REPLACESEL (fires EN_CHANGE, zero global keys)."""
    edit_hwnd = _verify_owned_hwnd(
        int(getattr(edit_ctrl, "handle", 0) or 0),
        expected_pid,
        expected_create_time,
    )
    path_str = str(target_path)
    _user32.SendMessageW(wintypes.HWND(edit_hwnd), _EM_SETSEL, 0, -1)
    path_buf = ctypes.create_unicode_buffer(path_str)
    _user32.SendMessageW(wintypes.HWND(edit_hwnd), _EM_REPLACESEL, 1, ctypes.addressof(path_buf))

    _verify_owned_hwnd(edit_hwnd, expected_pid, expected_create_time)
    live = _read_uia_text(edit_ctrl)
    if live != path_str:
        raise NotepadUiaError(
            f"Save As filename Edit 1001 mismatch after EM_REPLACESEL update: {live!r} != {path_str!r}"
        )


def _set_owned_edit_text(
    ctrl: Any,
    text: str,
    expected_pid: int,
    expected_create_time: float | None = None,
) -> None:
    edit_hwnd = _verify_owned_hwnd(
        int(getattr(ctrl, "handle", 0) or 0),
        expected_pid,
        expected_create_time,
    )
    iface = getattr(ctrl, "iface_value", None)
    if iface is not None:
        try:
            iface.SetValue(text)
            return
        except Exception:
            pass
    _verify_owned_hwnd(edit_hwnd, expected_pid, expected_create_time)
    text_buf = ctypes.create_unicode_buffer(text)
    if not _user32.SendMessageW(wintypes.HWND(edit_hwnd), _WM_SETTEXT, 0, ctypes.addressof(text_buf)):
        if text != "":
            raise NotepadUiaError(f"WM_SETTEXT failed for owned Edit hwnd={edit_hwnd}")


def _read_uia_text(ctrl: Any) -> str:
    try:
        iface = getattr(ctrl, "iface_value", None)
        if iface is not None:
            val = iface.CurrentValue
            return "" if val is None else str(val)
    except Exception:
        pass
    return str(ctrl.window_text())


class PywinautoUiaBackend:
    """Production Windows UIA backend restricted strictly to agent-spawned Notepad PIDs."""

    def __init__(self, notepad_exe: Path = SYSTEM_NOTEPAD_EXE) -> None:
        self._notepad_exe = Path(notepad_exe)

    def list_notepad_processes(self) -> dict[int, float]:
        snap: dict[int, float] = {}
        for proc in psutil.process_iter(["pid", "name", "create_time", "status"]):
            try:
                info = proc.info
                if (info.get("name") or "").casefold() != "notepad.exe":
                    continue
                if info.get("status") == psutil.STATUS_ZOMBIE or not proc.is_running():
                    continue
                snap[int(info["pid"])] = round(float(info.get("create_time") or 0.0), 3)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return snap

    def spawn_notepad(self, file_path: Path | None, timeout_s: float) -> tuple[int, float]:
        if not self._notepad_exe.is_file():
            raise NotepadUiaError(f"System Notepad binary not found: {self._notepad_exe}")
        cmd = [str(self._notepad_exe)]
        if file_path is not None:
            cmd.append(str(file_path))
        try:
            popen = subprocess.Popen(cmd, shell=False)
            p = psutil.Process(popen.pid)
            ctime = round(float(p.create_time()), 3)
            return int(popen.pid), ctime
        except (OSError, psutil.Error) as exc:
            raise NotepadUiaError(f"Failed to launch notepad.exe: {exc}") from exc

    def is_process_alive(self, pid: int, create_time: float) -> bool:
        try:
            p = psutil.Process(pid)
            if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
                return False
            if (p.name() or "").casefold() != "notepad.exe":
                return False
            return round(float(p.create_time()), 3) == round(create_time, 3)
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            return False
        except psutil.AccessDenied as exc:
            raise NotepadUiaError(f"Access denied querying pid={pid}: {exc}") from exc

    def _connect_main_window(self, pid: int, hwnd: int | None = None) -> Any:
        from pywinauto import Application

        try:
            app = Application(backend="uia").connect(process=pid)
            wins = [w for w in app.windows() if int(w.process_id()) == pid]
        except Exception as exc:
            raise NotepadUiaError(f"UIA connect failed for pid={pid}: {exc}") from exc

        if hwnd is not None:
            for w in wins:
                if int(w.handle) == hwnd:
                    return w
            raise NotepadUiaError(f"Window hwnd={hwnd} not found under pid={pid}")
        return wins

    def wait_main_window(self, pid: int, timeout_s: float) -> int:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() <= deadline:
            if not psutil.pid_exists(pid):
                raise NotepadWindowHandoffError(
                    f"Spawned notepad.exe (pid={pid}) exited before owning a main window"
                )
            try:
                wins = self._connect_main_window(pid)
            except NotepadUiaError:
                wins = []

            if len(wins) == 1:
                win = wins[0]
                if int(win.process_id()) == pid and int(win.handle) != 0:
                    return int(win.handle)
            elif len(wins) > 1:
                raise NotepadWindowHandoffError(
                    f"Spawned pid={pid} owns multiple top-level windows ({len(wins)}); refusing ownership"
                )
            time.sleep(0.15)

        if not psutil.pid_exists(pid):
            raise NotepadWindowHandoffError(
                f"Spawned notepad.exe (pid={pid}) handed off to existing instance"
            )
        raise NotepadTimeoutError(f"Timed out ({timeout_s}s) waiting for Notepad window on pid={pid}")

    def list_owned_windows(self, pid: int) -> list[int]:
        wins = self._connect_main_window(pid)
        return [int(w.handle) for w in wins if int(w.process_id()) == pid]

    def _find_edit_ctrl(self, win: Any) -> Any:
        for ctrl in win.descendants():
            if ctrl.element_info.control_type in ("Edit", "Document"):
                return ctrl
        raise NotepadUiaError("Could not locate Edit/Document control in Notepad window")

    def _require_notepad_ctime(self, pid: int) -> float:
        try:
            proc = psutil.Process(pid)
            if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
                raise NotepadUiaError(f"Notepad pid={pid} is not running")
            if (proc.name() or "").casefold() != "notepad.exe":
                raise NotepadUiaError(f"Process pid={pid} is not notepad.exe")
            return round(float(proc.create_time()), 3)
        except (psutil.NoSuchProcess, psutil.ZombieProcess) as exc:
            raise NotepadUiaError(f"Notepad pid={pid} no longer exists") from exc
        except psutil.Error as exc:
            raise NotepadUiaError(f"Failed querying Notepad pid={pid}: {exc}") from exc

    def count_tabs(self, pid: int, hwnd: int) -> int:
        ctime = self._require_notepad_ctime(pid)
        _verify_owned_hwnd(hwnd, pid, ctime)
        win = self._connect_main_window(pid, hwnd=hwnd)
        try:
            return len(list(win.descendants(control_type="TabItem")))
        except Exception as exc:
            raise NotepadUiaError(f"Failed counting TabItem controls: {exc}") from exc

    def read_edit_text(self, pid: int, hwnd: int) -> str:
        ctime = self._require_notepad_ctime(pid)
        _verify_owned_hwnd(hwnd, pid, ctime)
        win = self._connect_main_window(pid, hwnd=hwnd)
        edit = self._find_edit_ctrl(win)
        _verify_owned_hwnd(int(getattr(edit, "handle", 0) or 0), pid, ctime)
        try:
            return _read_uia_text(edit)
        except Exception as exc:
            raise NotepadUiaError(f"Failed reading Edit control text via UIA: {exc}") from exc

    def write_edit_text(self, pid: int, hwnd: int, text: str) -> None:
        ctime = self._require_notepad_ctime(pid)
        _verify_owned_hwnd(hwnd, pid, ctime)
        win = self._connect_main_window(pid, hwnd=hwnd)
        edit = self._find_edit_ctrl(win)
        try:
            _set_owned_edit_text(edit, text, pid, ctime)
        except NotepadError:
            raise
        except Exception as exc:
            raise NotepadUiaError(f"Failed writing Edit control text via UIA: {exc}") from exc

    def _raw_child_dialogs(self, pid: int, win: Any) -> list[Any]:
        dialogs = list(win.descendants(control_type="Window"))
        if dialogs:
            return dialogs
        # Fallback if Windows surfaces a modal dialog as a top-level window under the same PID
        try:
            top_wins = self._connect_main_window(pid)
            return [w for w in top_wins if int(w.handle) != int(win.handle)]
        except NotepadError:
            return []

    def list_child_dialogs(self, pid: int, hwnd: int) -> list[dict[str, Any]]:
        win = self._connect_main_window(pid, hwnd=hwnd)
        result: list[dict[str, Any]] = []
        for dlg in self._raw_child_dialogs(pid, win):
            classified = _classify_dialog_controls(dlg)
            result.append(
                {
                    "hwnd": classified["hwnd"],
                    "kind": classified["kind"],
                    "auto_id": classified["auto_id"],
                }
            )
        return result

    def save_as(
        self,
        pid: int,
        hwnd: int,
        target_path: Path,
        *,
        overwrite_approved: bool,
        timeout_s: float,
    ) -> None:
        ctime = self._require_notepad_ctime(pid)
        _verify_owned_hwnd(hwnd, pid, ctime)
        win = self._connect_main_window(pid, hwnd=hwnd)
        _trigger_save_as_command(hwnd, pid, ctime)

        deadline = time.monotonic() + timeout_s
        save_info: dict[str, Any] | None = None
        while time.monotonic() <= deadline:
            dlgs = self._raw_child_dialogs(pid, win)
            if dlgs:
                info = _classify_dialog_controls(dlgs[0])
                if info["hwnd"]:
                    _verify_owned_hwnd(info["hwnd"], pid, ctime)
                if info["kind"] == "save_as":
                    save_info = info
                    break
                raise NotepadUnexpectedDialogError(
                    f"Unexpected modal dialog (auto_id={info['auto_id']!r}) instead of Save As"
                )
            time.sleep(0.15)

        if save_info is None:
            raise NotepadTimeoutError(f"Timed out ({timeout_s}s) waiting for Save As dialog")

        try:
            _set_save_as_filename(save_info["filename_edit"], target_path, pid, ctime)
            time.sleep(0.25)
            _click_owned_button(save_info["save_btn"], pid, ctime)
        except NotepadError:
            raise
        except Exception as exc:
            raise NotepadUiaError(f"Failed interacting with Save As controls: {exc}") from exc

        # Allow Win32 Common Item Dialog to transition to disk write or Confirm Save As modal
        time.sleep(0.3)

        # Wait for Save As completion (2 consecutive clean polls) or Notepad's overwrite dialog
        post_deadline = time.monotonic() + timeout_s
        clean_ticks = 0
        while time.monotonic() <= post_deadline:
            dlgs = self._raw_child_dialogs(pid, win)
            if not dlgs and win.is_enabled():
                clean_ticks += 1
                if clean_ticks >= 2:
                    return
                time.sleep(0.2)
                continue
            clean_ticks = 0

            for dlg in dlgs:
                # Check nested overwrite confirmation inside Save As first
                nested = list(dlg.descendants(control_type="Window"))
                candidates = nested if nested else [dlg]
                for cand in candidates:
                    c_info = _classify_dialog_controls(cand)
                    if c_info["hwnd"]:
                        _verify_owned_hwnd(c_info["hwnd"], pid, ctime)
                    if c_info["kind"] == "confirm_overwrite":
                        if overwrite_approved:
                            _click_owned_button(c_info["yes_btn"], pid, ctime)
                            time.sleep(0.25)
                            ok_ticks = 0
                            while time.monotonic() <= post_deadline:
                                if not self._raw_child_dialogs(pid, win) and win.is_enabled():
                                    ok_ticks += 1
                                    if ok_ticks >= 2:
                                        return
                                else:
                                    ok_ticks = 0
                                time.sleep(0.15)
                            raise NotepadTimeoutError("Timed out after confirming overwrite in Save As")

                        # Overwrite NOT approved -> press No, then cancel Save As and wait for clean return
                        _click_owned_button(c_info["no_btn"], pid, ctime)
                        time.sleep(0.25)
                        cancel_deadline = min(post_deadline, time.monotonic() + 4.0)
                        while time.monotonic() <= cancel_deadline:
                            rem_dlgs = self._raw_child_dialogs(pid, win)
                            if not rem_dlgs and win.is_enabled():
                                break
                            for rem in rem_dlgs:
                                r_info = _classify_dialog_controls(rem)
                                if r_info["hwnd"]:
                                    _verify_owned_hwnd(r_info["hwnd"], pid, ctime)
                                if r_info["kind"] == "save_as" and r_info.get("cancel_btn") is not None:
                                    _click_owned_button(r_info["cancel_btn"], pid, ctime)
                            time.sleep(0.2)
                        raise NotepadOverwriteNotApprovedError(
                            f"Target file already exists and overwrite was not approved: {target_path.name}"
                        )
                    if c_info["kind"] == "unknown":
                        raise NotepadUnexpectedDialogError(
                            f"Unexpected dialog during Save As (auto_id={c_info['auto_id']!r})"
                        )
            time.sleep(0.15)

        raise NotepadTimeoutError(f"Timed out ({timeout_s}s) waiting for Save As dialog to close")

    def close_window(self, pid: int, hwnd: int, timeout_s: float) -> None:
        ctime = self._require_notepad_ctime(pid)
        verified_hwnd = _verify_owned_hwnd(hwnd, pid, ctime)
        if not _user32.PostMessageW(wintypes.HWND(verified_hwnd), _WM_CLOSE, 0, 0):
            raise NotepadUiaError(f"PostMessageW(WM_CLOSE) failed for Notepad hwnd={verified_hwnd}")

        deadline = time.monotonic() + timeout_s
        while time.monotonic() <= deadline:
            if not self.is_process_alive(pid, ctime):
                return
            time.sleep(0.15)
        raise NotepadTimeoutError(f"Timed out ({timeout_s}s) waiting for Notepad pid={pid} to exit")

    def _safe_ctime(self, pid: int) -> float:
        try:
            return round(float(psutil.Process(pid).create_time()), 3)
        except psutil.Error:
            return -1.0

    def terminate_process(self, pid: int, create_time: float, timeout_s: float = 3.0) -> bool:
        if not self.is_process_alive(pid, create_time):
            return False
        try:
            proc = psutil.Process(pid)
            if round(float(proc.create_time()), 3) != round(create_time, 3):
                return False
            proc.terminate()
            try:
                proc.wait(timeout=timeout_s)
            except psutil.TimeoutExpired:
                if round(float(proc.create_time()), 3) == round(create_time, 3):
                    proc.kill()
                    proc.wait(timeout=2.0)
            return True
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            return True
        except psutil.Error:
            return False


@dataclass
class NotepadSession:
    """Tracks strict triple-locked ownership (pid, create_time, hwnd) and Python dirty state."""

    backend: NotepadBackendProtocol = field(default_factory=PywinautoUiaBackend)
    timeout_s: float = 10.0
    pre_existing_pids: dict[int, float] = field(default_factory=dict)

    owned_pid: int | None = None
    owned_create_time: float | None = None
    owned_hwnd: int | None = None

    dirty: bool = False
    expected_text: str = ""
    last_saved_text: str | None = None
    last_saved_path: Path | None = None

    ownership_unsure: bool = False
    ownership_unsure_reason: str = ""
    last_timeout_spawn: tuple[int, float] | None = None
    last_closed_process: tuple[int, float, int] | None = None

    def _clear_active(self) -> None:
        self.owned_pid = None
        self.owned_create_time = None
        self.owned_hwnd = None
        self.dirty = False
        self.expected_text = ""
        self.last_saved_text = None
        self.last_saved_path = None

    def _mark_unsure_and_detach(self, reason: str) -> None:
        self.ownership_unsure = True
        self.ownership_unsure_reason = reason
        self._clear_active()

    def verify_active_ownership(self) -> tuple[bool, str, str]:
        """Re-verify (owned_pid, owned_create_time, owned_hwnd) before any UIA action."""
        if self.ownership_unsure:
            return (
                False,
                "ownership_unsure",
                f"Quyền sở hữu cửa sổ Notepad không chắc chắn ({self.ownership_unsure_reason}); giữ nguyên không can thiệp.",
            )
        if self.owned_pid is None or self.owned_create_time is None or self.owned_hwnd is None:
            return (False, "no_active_notepad", "Chưa có cửa sổ Notepad nào do agent mở.")

        pid = self.owned_pid
        ctime = self.owned_create_time
        hwnd = self.owned_hwnd

        if self.pre_existing_pids.get(pid) == ctime:
            self._mark_unsure_and_detach("pre_existing_pid_collision")
            return (
                False,
                "ownership_unsure",
                "PID trùng với tiến trình Notepad có sẵn của người dùng; giữ nguyên không can thiệp.",
            )

        current_procs = self.backend.list_notepad_processes()
        if pid in current_procs and current_procs[pid] != ctime:
            self._mark_unsure_and_detach("pid_reused_create_time_mismatch")
            return (
                False,
                "ownership_unsure",
                "PID Notepad đã đổi create_time (nghi tái sử dụng PID); giữ nguyên không can thiệp.",
            )

        if not self.backend.is_process_alive(pid, ctime):
            self._clear_active()
            return (
                False,
                "notepad_closed_unexpectedly",
                "Cửa sổ Notepad do agent mở không còn hoạt động.",
            )

        try:
            wins = self.backend.list_owned_windows(pid)
        except NotepadTimeoutError as exc:
            return (False, "timeout", str(exc))
        except NotepadUiaError as exc:
            return (False, "uia_error", str(exc))

        if wins != [hwnd]:
            self._mark_unsure_and_detach("hwnd_mismatch")
            return (
                False,
                "ownership_unsure",
                "Cửa sổ chính của Notepad không còn khớp định danh hwnd ban đầu; giữ nguyên không can thiệp.",
            )

        return (True, "", "")

    def cleanup(self, *, allow_force_kill_unsaved: bool) -> CleanupReport:
        """Clean up verified agent-owned Notepad session per D-09 Option 2A safety rules."""
        if self.ownership_unsure:
            return CleanupReport(
                closed=False,
                left_open=True,
                reason=f"ownership_unsure:{self.ownership_unsure_reason or 'unknown'}",
                warning_vi=(
                    "[CẢNH BÁO AN TOÀN NOTEPAD] Quyền sở hữu tiến trình hoặc cửa sổ Notepad không chắc chắn "
                    f"({self.ownership_unsure_reason or 'unknown'}); Ahyone-01 giữ nguyên cửa sổ và không tự đóng."
                ),
            )

        if self.owned_pid is None or self.owned_create_time is None or self.owned_hwnd is None:
            return CleanupReport(closed=False, left_open=False, reason="no_active_session")

        pid = self.owned_pid
        ctime = self.owned_create_time
        hwnd = self.owned_hwnd

        if self.pre_existing_pids.get(pid) == ctime:
            self._mark_unsure_and_detach("pre_existing_pid_collision")
            return CleanupReport(
                closed=False,
                left_open=True,
                reason="ownership_unsure:pre_existing_pid_collision",
                warning_vi="[CẢNH BÁO AN TOÀN NOTEPAD] PID thuộc sổ đen cửa sổ có trước; giữ nguyên không đóng.",
            )

        current_procs = self.backend.list_notepad_processes()
        if pid in current_procs and current_procs[pid] != ctime:
            self._mark_unsure_and_detach("pid_reused_create_time_mismatch")
            return CleanupReport(
                closed=False,
                left_open=True,
                reason="ownership_unsure:pid_reused_create_time_mismatch",
                warning_vi=(
                    "[CẢNH BÁO AN TOÀN NOTEPAD] PID Notepad đã thay đổi create_time; "
                    "giữ nguyên cửa sổ và không tự đóng."
                ),
            )

        if not self.backend.is_process_alive(pid, ctime):
            self._clear_active()
            return CleanupReport(closed=False, left_open=False, reason="already_exited")

        # Verify window handle still belongs uniquely to our PID
        wins_ok = True
        try:
            wins = self.backend.list_owned_windows(pid)
            if wins != [hwnd]:
                self._mark_unsure_and_detach("hwnd_mismatch")
                return CleanupReport(
                    closed=False,
                    left_open=True,
                    reason="ownership_unsure:hwnd_mismatch",
                    warning_vi=(
                        "[CẢNH BÁO AN TOÀN NOTEPAD] Định danh cửa sổ Notepad (hwnd) không còn khớp; "
                        "giữ nguyên cửa sổ và không tự đóng."
                    ),
                )
        except NotepadError:
            wins_ok = False

        if not allow_force_kill_unsaved:
            # CLI mode (D-09 Q3): NEVER force-kill a window with unsaved or unreadable content
            has_unsaved = self.dirty or (not wins_ok)
            if not has_unsaved:
                try:
                    if self.backend.list_child_dialogs(pid, hwnd):
                        has_unsaved = True
                    else:
                        live = self.backend.read_edit_text(pid, hwnd).replace("\r\n", "\n")
                        baseline = self.last_saved_text if self.last_saved_text is not None else ""
                        if live != baseline:
                            has_unsaved = True
                except NotepadError:
                    has_unsaved = True

            if has_unsaved:
                return CleanupReport(
                    closed=False,
                    left_open=True,
                    reason="unsaved_changes_preserved",
                    warning_vi=(
                        "[CẢNH BÁO NOTEPAD] Cửa sổ Notepad do Ahyone-01 mở vẫn còn nội dung chưa lưu; "
                        "hệ thống giữ nguyên cửa sổ mở để bạn tự lưu hoặc đóng, không ép buộc tắt."
                    ),
                )

            try:
                self.backend.close_window(pid, hwnd, min(3.0, self.timeout_s))
                self.last_closed_process = (pid, ctime, hwnd)
                self._clear_active()
                return CleanupReport(closed=True, left_open=False, reason="closed_cleanly")
            except NotepadError:
                return CleanupReport(
                    closed=False,
                    left_open=True,
                    reason="close_failed_left_open",
                    warning_vi=(
                        "[CẢNH BÁO NOTEPAD] Không thể đóng sạch cửa sổ Notepad khi thoát CLI; "
                        "hệ thống giữ nguyên cửa sổ mở để tránh mất dữ liệu."
                    ),
                )

        # Eval mode (allow_force_kill_unsaved=True): terminate verified (pid, ctime)
        killed = self.backend.terminate_process(pid, ctime)
        self.last_closed_process = (pid, ctime, hwnd)
        self._clear_active()
        return CleanupReport(
            closed=killed,
            left_open=not killed,
            reason="terminated_owned_eval_process" if killed else "already_exited",
        )


def _rel_posix(target: Path, ws_root: Path) -> str:
    rel = target.relative_to(ws_root)
    return "." if str(rel) == "." else rel.as_posix()


def open_notepad(
    session: NotepadSession,
    workspace_root: Path,
    path: str | None = None,
    *,
    max_bytes: int = DEFAULT_MAX_OPEN_BYTES,
) -> ToolResult:
    """Open a blank Notepad window or an existing workspace text file (DOCX §10, D-09 Q2)."""
    try:
        ws_root = resolve_workspace_path(".", workspace_root)
    except PathPolicyError as exc:
        return ToolResult(ok=False, error_code="path_denied", message=str(exc))

    target: Path | None = None
    expected_initial_text = ""
    if path is not None:
        try:
            target = resolve_workspace_path(path, ws_root)
        except PathPolicyError as exc:
            return ToolResult(ok=False, error_code="path_denied", message=str(exc))

        if not target.exists():
            return ToolResult(ok=False, error_code="not_found", message=f"File not found: {path}")
        if target.is_dir():
            return ToolResult(
                ok=False,
                error_code="is_directory",
                message=f"Target is a directory: {path}",
            )
        try:
            st = os.lstat(target)
            if st.st_size > max_bytes:
                return ToolResult(
                    ok=False,
                    error_code="file_too_large",
                    message=f"File exceeds Notepad open limit ({st.st_size} > {max_bytes} bytes)",
                )
            raw = target.read_bytes()
        except OSError as exc:
            return ToolResult(ok=False, error_code="io_error", message=str(exc))

        try:
            expected_initial_text = raw.decode("utf-8").replace("\r\n", "\n")
        except UnicodeDecodeError as exc:
            return ToolResult(ok=False, error_code="decode_error", message=str(exc))

    if session.ownership_unsure:
        return ToolResult(
            ok=False,
            error_code="ownership_unsure",
            message="Quyền sở hữu phiên Notepad trước đó không chắc chắn; từ chối mở thêm.",
        )

    # Handle an already-open agent-owned Notepad window safely
    if session.owned_pid is not None:
        ok_own, err_code, err_msg = session.verify_active_ownership()
        if not ok_own:
            if err_code != "notepad_closed_unexpectedly":
                return ToolResult(ok=False, error_code=err_code, message=err_msg)
        else:
            # Active owned window is alive: never close if unsaved changes exist!
            assert session.owned_pid is not None and session.owned_hwnd is not None
            if session.dirty:
                return ToolResult(
                    ok=False,
                    error_code="unsaved_changes",
                    message="Cửa sổ Notepad hiện tại còn thay đổi chưa lưu; từ chối mở đè cửa sổ mới.",
                )
            try:
                live = session.backend.read_edit_text(session.owned_pid, session.owned_hwnd).replace(
                    "\r\n", "\n"
                )
            except NotepadTimeoutError as exc:
                return ToolResult(ok=False, error_code="timeout", message=str(exc))
            except NotepadUiaError as exc:
                return ToolResult(ok=False, error_code="uia_error", message=str(exc))

            baseline = session.last_saved_text if session.last_saved_text is not None else ""
            if live != baseline:
                session.dirty = True
                return ToolResult(
                    ok=False,
                    error_code="unsaved_changes",
                    message="Cửa sổ Notepad hiện tại có nội dung chưa lưu; từ chối mở đè cửa sổ mới.",
                )
            try:
                session.backend.close_window(
                    session.owned_pid,
                    session.owned_hwnd,
                    session.timeout_s,
                )
            except NotepadTimeoutError as exc:
                return ToolResult(ok=False, error_code="timeout", message=str(exc))
            except NotepadUiaError as exc:
                return ToolResult(ok=False, error_code="uia_error", message=str(exc))
            session._clear_active()

    session.last_timeout_spawn = None
    pre_snap = session.backend.list_notepad_processes()
    session.pre_existing_pids.update(pre_snap)

    try:
        pid, ctime = session.backend.spawn_notepad(target, session.timeout_s)
    except NotepadTimeoutError as exc:
        return ToolResult(ok=False, error_code="timeout", message=str(exc))
    except NotepadError as exc:
        return ToolResult(ok=False, error_code="uia_error", message=str(exc))

    if session.pre_existing_pids.get(pid) == ctime or not session.backend.is_process_alive(pid, ctime):
        return ToolResult(
            ok=False,
            error_code="window_handoff_or_unavailable",
            message="Notepad đã chuyển phiên sang cửa sổ cũ hoặc tự thoát; không chạm vào cửa sổ có sẵn.",
        )

    try:
        hwnd = session.backend.wait_main_window(pid, session.timeout_s)
    except NotepadWindowHandoffError as exc:
        return ToolResult(
            ok=False,
            error_code="window_handoff_or_unavailable",
            message=str(exc),
        )
    except NotepadTimeoutError as exc:
        session.last_timeout_spawn = (pid, ctime)
        session._mark_unsure_and_detach("wait_main_window_timeout")
        return ToolResult(ok=False, error_code="timeout", message=str(exc))
    except NotepadError as exc:
        session._mark_unsure_and_detach("wait_main_window_error")
        return ToolResult(ok=False, error_code="uia_error", message=str(exc))

    # Windows 11 Tab & Session Restore guard: inspect tabs + initial buffer WITHOUT leaking content
    try:
        tab_count = session.backend.count_tabs(pid, hwnd)
        initial_uia_text = session.backend.read_edit_text(pid, hwnd).replace("\r\n", "\n")
    except NotepadTimeoutError as exc:
        session.last_timeout_spawn = (pid, ctime)
        session._mark_unsure_and_detach("initial_inspect_timeout")
        return ToolResult(ok=False, error_code="timeout", message=str(exc))
    except NotepadError as exc:
        session._mark_unsure_and_detach("initial_inspect_uia_error")
        return ToolResult(ok=False, error_code="uia_error", message=str(exc))

    if tab_count > 1:
        # Detach without reading text into ToolResult and without attaching to cleanup
        return ToolResult(
            ok=False,
            error_code="restored_session_detected",
            message=(
                f"Phát hiện Notepad tự khôi phục nhiều thẻ (TabItem={tab_count}); "
                "đã tách phiên và giữ nguyên cửa sổ của người dùng."
            ),
        )

    if target is None and len(initial_uia_text) > 0:
        return ToolResult(
            ok=False,
            error_code="restored_session_detected",
            message=(
                "Phát hiện Notepad tự khôi phục nội dung phiên cũ trên cửa sổ trống; "
                "đã tách phiên, không đọc nội dung và giữ nguyên cửa sổ."
            ),
        )

    if target is not None and initial_uia_text != expected_initial_text:
        return ToolResult(
            ok=False,
            error_code="restored_session_detected",
            message=(
                "Nội dung cửa sổ Notepad không khớp tệp vừa mở (nghi khôi phục phiên); "
                "đã tách phiên và giữ nguyên cửa sổ."
            ),
        )

    # Safe: lock triple (owned_pid, owned_create_time, owned_hwnd)
    session.owned_pid = pid
    session.owned_create_time = ctime
    session.owned_hwnd = hwnd
    session.dirty = False
    session.expected_text = expected_initial_text
    session.last_saved_text = expected_initial_text
    session.last_saved_path = target
    session.last_closed_process = None

    rel_str = _rel_posix(target, ws_root) if target is not None else None
    return ToolResult(
        ok=True,
        data={
            "pid": pid,
            "path": rel_str,
            "opened_existing": target is not None,
        },
        untrusted_output=(target is not None),
    )


def notepad_type(session: NotepadSession, text: str) -> ToolResult:
    """Replace the entire edit area of the agent-owned Notepad window (DOCX §10, D-09 Q2)."""
    ok_own, err_code, err_msg = session.verify_active_ownership()
    if not ok_own:
        return ToolResult(ok=False, error_code=err_code, message=err_msg)

    assert session.owned_pid is not None and session.owned_hwnd is not None
    norm_text = text.replace("\r\n", "\n")
    win32_text = norm_text.replace("\n", "\r\n")

    try:
        session.backend.write_edit_text(session.owned_pid, session.owned_hwnd, win32_text)
    except NotepadTimeoutError as exc:
        return ToolResult(ok=False, error_code="timeout", message=str(exc))
    except NotepadError as exc:
        return ToolResult(ok=False, error_code="uia_error", message=str(exc))

    session.expected_text = norm_text
    session.dirty = True
    return ToolResult(
        ok=True,
        data={"pid": session.owned_pid, "chars_typed": len(norm_text)},
    )


def notepad_save_as(
    session: NotepadSession,
    workspace_root: Path,
    path: str,
    *,
    overwrite_approved: bool = False,
) -> ToolResult:
    """Save the agent-owned Notepad buffer to a validated workspace path via Save As UIA."""
    try:
        ws_root = resolve_workspace_path(".", workspace_root)
        target = resolve_workspace_path(path, ws_root)
    except PathPolicyError as exc:
        return ToolResult(ok=False, error_code="path_denied", message=str(exc))

    if target == ws_root or target.is_dir():
        return ToolResult(
            ok=False,
            error_code="is_directory",
            message=f"Target is a directory: {path}",
        )

    ok_own, err_code, err_msg = session.verify_active_ownership()
    if not ok_own:
        return ToolResult(ok=False, error_code=err_code, message=err_msg)

    assert session.owned_pid is not None and session.owned_hwnd is not None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return ToolResult(ok=False, error_code="io_error", message=str(exc))

    try:
        session.backend.save_as(
            session.owned_pid,
            session.owned_hwnd,
            target,
            overwrite_approved=overwrite_approved,
            timeout_s=session.timeout_s,
        )
    except NotepadOverwriteNotApprovedError as exc:
        return ToolResult(ok=False, error_code="overwrite_not_approved", message=str(exc))
    except NotepadUnexpectedDialogError as exc:
        return ToolResult(ok=False, error_code="unexpected_dialog", message=str(exc))
    except NotepadTimeoutError as exc:
        return ToolResult(ok=False, error_code="timeout", message=str(exc))
    except (NotepadError, OSError) as exc:
        return ToolResult(ok=False, error_code="uia_error", message=str(exc))

    session.dirty = False
    session.last_saved_text = session.expected_text
    session.last_saved_path = target
    return ToolResult(
        ok=True,
        data={"path": _rel_posix(target, ws_root), "pid": session.owned_pid},
    )


def notepad_close(session: NotepadSession) -> ToolResult:
    """Close the agent-owned Notepad window if and only if no unsaved changes exist (DOCX §5.1, §10)."""
    ok_own, err_code, err_msg = session.verify_active_ownership()
    if not ok_own:
        return ToolResult(ok=False, error_code=err_code, message=err_msg)

    assert (
        session.owned_pid is not None
        and session.owned_create_time is not None
        and session.owned_hwnd is not None
    )
    pid = session.owned_pid
    ctime = session.owned_create_time
    hwnd = session.owned_hwnd

    if session.dirty:
        return ToolResult(
            ok=False,
            error_code="unsaved_changes",
            message="Cửa sổ Notepad còn thay đổi chưa lưu; từ chối đóng để bảo vệ dữ liệu.",
        )

    try:
        live = session.backend.read_edit_text(pid, hwnd).replace("\r\n", "\n")
    except NotepadTimeoutError as exc:
        return ToolResult(ok=False, error_code="timeout", message=str(exc))
    except NotepadError as exc:
        return ToolResult(ok=False, error_code="uia_error", message=str(exc))

    baseline = session.last_saved_text if session.last_saved_text is not None else ""
    if live != baseline:
        session.dirty = True
        return ToolResult(
            ok=False,
            error_code="unsaved_changes",
            message="Nội dung trên cửa sổ Notepad đã thay đổi so với bản lưu cuối; từ chối đóng.",
        )

    try:
        session.backend.close_window(pid, hwnd, session.timeout_s)
    except NotepadTimeoutError as exc:
        return ToolResult(ok=False, error_code="timeout", message=str(exc))
    except NotepadError as exc:
        return ToolResult(ok=False, error_code="uia_error", message=str(exc))

    session.last_closed_process = (pid, ctime, hwnd)
    session._clear_active()
    return ToolResult(ok=True, data={"closed_pid": pid})
