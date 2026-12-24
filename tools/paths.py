"""Windows workspace path canonicalization and policy guard (DOCX Section 9 & Task 03A)."""

from pathlib import Path
import os
import re
import stat


_SUPERSCRIPT_DIGITS = ("\xb9", "\xb2", "\xb3")

DOS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
    | {f"COM{s}" for s in _SUPERSCRIPT_DIGITS}
    | {f"LPT{s}" for s in _SUPERSCRIPT_DIGITS}
)

_WINDOWS_ILLEGAL_CHARS = frozenset('<>:"|?*')
_DRIVE_PREFIX_RE = re.compile(r"^([A-Za-z]):(.*)$")


class PathPolicyError(ValueError):
    """Raised when a candidate path violates workspace boundary or Windows safety checks."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


def _is_reparse_point(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        return True
    return bool(getattr(st, "st_reparse_tag", 0))


def _check_raw_syntax(raw_path: str, ws_root: Path) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise PathPolicyError("empty_path", repr(raw_path))
    if "\x00" in raw_path:
        raise PathPolicyError("null_byte", repr(raw_path))
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_path):
        raise PathPolicyError("control_character", repr(raw_path))

    slash_norm = raw_path.replace("/", "\\")
    if slash_norm.startswith("\\\\?\\") or slash_norm.startswith("\\\\.\\"):
        raise PathPolicyError("win32_device_prefix", raw_path)
    if slash_norm.startswith("\\\\"):
        raise PathPolicyError("unc_path", raw_path)

    remainder = slash_norm
    has_drive = False
    m = _DRIVE_PREFIX_RE.match(slash_norm)
    if m:
        has_drive = True
        drive_letter, remainder = m.group(1), m.group(2)
        ws_drive = ws_root.drive.rstrip(":").casefold()
        if ws_drive and drive_letter.casefold() != ws_drive:
            raise PathPolicyError("cross_drive", raw_path)
        if not remainder.startswith("\\"):
            raise PathPolicyError("drive_relative_path", raw_path)
    elif slash_norm.startswith("\\"):
        raise PathPolicyError("rooted_relative_path", raw_path)

    if ":" in remainder:
        raise PathPolicyError("ads_colon", raw_path)
    if any(ch in _WINDOWS_ILLEGAL_CHARS for ch in remainder):
        raise PathPolicyError("invalid_character", raw_path)

    segments = [seg for seg in remainder.split("\\") if seg]
    for seg in segments:
        if seg == "..":
            raise PathPolicyError("traversal", raw_path)
        if seg == ".":
            continue
        if seg.endswith(".") or seg != seg.strip():
            raise PathPolicyError("trailing_dot_or_space", seg)
        stem = seg.split(".", 1)[0].rstrip().rstrip(".").upper()
        if stem in DOS_RESERVED_NAMES:
            raise PathPolicyError("dos_device_name", seg)

    if has_drive:
        return Path(slash_norm)
    return ws_root / remainder


def _is_within_root(target: Path, root: Path) -> bool:
    t_parts = [p.casefold() for p in target.parts]
    r_parts = [p.casefold() for p in root.parts]
    return len(t_parts) >= len(r_parts) and t_parts[: len(r_parts)] == r_parts


def resolve_workspace_path(raw_path: str, workspace_root: Path | str) -> Path:
    """Validate and resolve raw_path strictly inside workspace_root."""
    ws_input = Path(workspace_root)
    if _is_reparse_point(ws_input):
        raise PathPolicyError("reparse_point", str(ws_input))
    ws_root = Path(os.path.realpath(ws_input))

    candidate = _check_raw_syntax(raw_path, ws_root)

    candidate_abs = Path(os.path.abspath(candidate))
    if not _is_within_root(candidate_abs, ws_root):
        raise PathPolicyError("outside_workspace", raw_path)

    rel = candidate_abs.relative_to(ws_root)
    cur = ws_root
    for part in rel.parts:
        cur = cur / part
        if cur.exists() and _is_reparse_point(cur):
            raise PathPolicyError("reparse_point", str(cur))

    resolved = Path(os.path.realpath(candidate_abs))
    if not _is_within_root(resolved, ws_root):
        raise PathPolicyError("outside_workspace", raw_path)
    return resolved
