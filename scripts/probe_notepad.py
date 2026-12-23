"""
Ahyone-01 - B0 Probe: Notepad UIA & Windows Junction Resolution.

Kiem tra tren Windows 10 that (chi tac dong PID do script mo va thu muc tam):
1. Khoi dong notepad.exe bang pywinauto backend="uia", xac dinh PID va cua so chinh.
2. Kiem tra cau truc dieu khien soan thao (control_type, automation_id).
3. Thu ghi truc tiep qua UIA (ValuePattern / set_edit_text) voi ASCII va tieng Viet co dau.
4. Kiem tra dau '*' tren tieu de khi chua luu va sau khi luu.
5. Mo hop thoai Save As, ghi nhan cau truc dieu khien (automation_id, control_type), luu tep tam.
6. Doc raw bytes cua tep da luu de xac dinh ma hoa (UTF-8 / BOM / UTF-16) va ky tu xuong dong.
7. Kiem tra Python phan giai junction (mklink /J) va thuoc tinh reparse point trong thu muc tam.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil
from pywinauto import Application
from pywinauto.findwindows import ElementNotFoundError

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


ASCII_SAMPLE = "Hello Ahyone-01 line 1\r\nLine 2 ASCII"
VI_SAMPLE = (
    "Ghi chú họp sáng thứ Hai: kiểm tra tiếng Việt có dấu.\r\n"
    "Đoạn 2: ă, â, đ, ê, ô, ơ, ư - ĐẶC TẢ."
)


def _find_edit_control(main_win):
    for ctrl in main_win.descendants():
        info = ctrl.element_info
        if info.control_type in ("Edit", "Document"):
            return ctrl
    raise RuntimeError("Khong tim thay control soan thao (Edit/Document)")


def _set_text_uia(edit_ctrl, text):
    """Thu ghi truc tiep qua UIA ValuePattern hoac set_edit_text."""
    try:
        iface = getattr(edit_ctrl, "iface_value", None)
        if iface is not None:
            iface.SetValue(text)
            return "iface_value.SetValue"
    except Exception:
        pass
    edit_ctrl.set_edit_text(text)
    return "set_edit_text"


def _read_text_uia(edit_ctrl):
    try:
        iface = getattr(edit_ctrl, "iface_value", None)
        if iface is not None:
            return iface.CurrentValue
    except Exception:
        pass
    return edit_ctrl.window_text()


def _detect_encoding(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig (UTF-8 with BOM)"
    if raw.startswith(b"\xff\xfe"):
        return "utf-16-le (with BOM)"
    if raw.startswith(b"\xfe\xff"):
        return "utf-16-be (with BOM)"
    try:
        raw.decode("utf-8")
        return "utf-8 (no BOM)"
    except UnicodeDecodeError:
        return "unknown/cp1252"


def probe_notepad(tmp_dir: Path) -> dict:
    report = {}
    app = None
    pid = None
    save_path = tmp_dir / "probe_vi_test.txt"

    try:
        app = Application(backend="uia").start("notepad.exe", timeout=10)
        pid = app.process
        report["pid"] = pid

        win = app.top_window()
        win.wait("ready", timeout=10)
        report["window_pid_matches"] = win.process_id() == pid
        report["initial_title"] = win.window_text()

        edit = _find_edit_control(win)
        report["edit_control"] = {
            "control_type": edit.element_info.control_type,
            "automation_id": edit.element_info.automation_id,
            "class_name": edit.element_info.class_name,
        }

        # 1. ASCII direct UIA
        method_ascii = _set_text_uia(edit, ASCII_SAMPLE)
        time.sleep(0.2)
        read_ascii = _read_text_uia(edit)
        report["ascii_method"] = method_ascii
        report["ascii_match"] = read_ascii.replace("\r\n", "\n") == ASCII_SAMPLE.replace("\r\n", "\n")
        report["ascii_read_repr"] = repr(read_ascii)

        # 2. Vietnamese direct UIA
        method_vi = _set_text_uia(edit, VI_SAMPLE)
        time.sleep(0.2)
        read_vi = _read_text_uia(edit)
        report["vi_method"] = method_vi
        report["vi_match"] = read_vi.replace("\r\n", "\n") == VI_SAMPLE.replace("\r\n", "\n")
        report["vi_read_repr"] = repr(read_vi)
        report["dirty_title"] = win.window_text()
        report["has_asterisk_when_dirty"] = win.window_text().startswith("*")

        # 3. Trigger Save As (Ctrl+Shift+S; fallback Ctrl+S on untitled)
        win.set_focus()
        win.type_keys("^+s")
        time.sleep(0.8)

        dlg = None
        for child in win.descendants(control_type="Window"):
            # Modal Save As dialog under Notepad window
            dlg = child
            break

        if dlg is None:
            # Try top-level dialog belonging to same PID
            for top in app.windows():
                if top.handle != win.handle:
                    dlg = top
                    break

        if dlg is None:
            raise RuntimeError("Khong tim thay hop thoai Save As")

        dlg_controls = []
        filename_edit = None
        save_button = None
        for c in dlg.descendants():
            ei = c.element_info
            if ei.automation_id or ei.control_type in ("Edit", "ComboBox", "Button"):
                dlg_controls.append(
                    {
                        "control_type": ei.control_type,
                        "automation_id": ei.automation_id,
                        "class_name": ei.class_name,
                        "name": ei.name,
                    }
                )
            if ei.control_type == "Edit" and ei.automation_id == "1001":
                filename_edit = c
            if ei.control_type == "Button" and ei.automation_id == "1":
                save_button = c

        report["save_as_dialog"] = {
            "title": dlg.window_text(),
            "control_type": dlg.element_info.control_type,
            "automation_id": dlg.element_info.automation_id,
            "filename_edit_found_by_auto_id_1001": filename_edit is not None,
            "save_button_found_by_auto_id_1": save_button is not None,
            "key_controls": dlg_controls[:20],
        }

        if filename_edit is None or save_button is None:
            raise RuntimeError("Thieu control auto_id 1001 hoac 1 trong Save As")

        _set_text_uia(filename_edit, str(save_path))
        time.sleep(0.3)
        save_button.invoke() if hasattr(save_button, "invoke") else save_button.click()
        # Wait up to 3s for modal dialog to close and main window to re-enable
        for _ in range(15):
            if win.is_enabled() and not list(win.descendants(control_type="Window")):
                break
            time.sleep(0.2)

        report["main_enabled_after_save"] = win.is_enabled()
        report["open_dialogs_after_save"] = [
            {"title": d.window_text(), "auto_id": d.element_info.automation_id}
            for d in win.descendants(control_type="Window")
        ]
        report["saved_file_exists"] = save_path.exists()
        report["title_after_save"] = win.window_text()
        report["asterisk_cleared_after_save"] = not win.window_text().startswith("*")

        if save_path.exists():
            raw = save_path.read_bytes()
            report["saved_encoding"] = _detect_encoding(raw)
            report["has_crlf"] = b"\r\n" in raw
            decoded = raw.decode("utf-8-sig")
            report["saved_text_match"] = decoded.replace("\r\n", "\n") == VI_SAMPLE.replace("\r\n", "\n")
            report["saved_text_repr"] = repr(decoded)
            report["saved_bytes_len"] = len(raw)

        # 4. Close Notepad cleanly if enabled
        if win.is_enabled():
            win.close()
            for _ in range(15):
                if not psutil.pid_exists(pid):
                    break
                time.sleep(0.2)
        report["process_exited_cleanly"] = not psutil.pid_exists(pid)

    finally:
        if pid and psutil.pid_exists(pid):
            try:
                psutil.Process(pid).terminate()
                psutil.Process(pid).wait(timeout=3)
            except Exception:
                pass
    return report


def probe_junction(tmp_dir: Path) -> dict:
    real_dir = tmp_dir / "real_target"
    real_dir.mkdir(parents=True, exist_ok=True)
    sample = real_dir / "secret.txt"
    sample.write_text("outside", encoding="utf-8")

    junc_dir = tmp_dir / "junc_link"
    proc = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junc_dir), str(real_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    info = {
        "mklink_rc": proc.returncode,
        "realpath_resolves_to_real_dir": os.path.realpath(junc_dir) == os.path.realpath(real_dir),
        "path_resolve_resolves_to_real_dir": str(junc_dir.resolve()) == str(real_dir.resolve()),
        "os_path_islink": os.path.islink(junc_dir),
        "path_is_junction": getattr(junc_dir, "is_junction", lambda: "n/a")(),
        "st_reparse_tag_nonzero": bool(getattr(os.lstat(junc_dir), "st_reparse_tag", 0)) if junc_dir.exists() else False,
        "file_attribute_reparse_point": bool(
            os.lstat(junc_dir).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ) if junc_dir.exists() else False,
    }
    if junc_dir.exists():
        # Remove junction without deleting target
        subprocess.run(["cmd", "/c", "rmdir", str(junc_dir)], capture_output=True, check=False)
    return info


def main():
    tmp_dir = Path(tempfile.mkdtemp(prefix="ahyone_b0_probe_"))
    try:
        result = {
            "notepad": probe_notepad(tmp_dir),
            "junction": probe_junction(tmp_dir),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
