"""SQLite fixed-attribute user profile store with candidate -> confirmed consent (DOCX §11, B.3, D-12)."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Any, Callable, Protocol
import uuid

from agent.audit import AuditLogger
from agent.llm import LLMFormatError, LLMResponse
from config import ALLOWED_FILE_EXTENSIONS, resolve_home_dir
from tools.paths import PathPolicyError, resolve_workspace_path


REPO_ROOT = Path(__file__).resolve().parent.parent

ALLOWED_PROFILE_ATTRIBUTES: tuple[str, ...] = (
    "display_name",
    "reply_language",
    "reply_style",
    "notes_folder",
    "note_extension",
)

PROFILE_COLUMNS: tuple[str, ...] = (
    "memory_id",
    "subject",
    "attribute",
    "value",
    "evidence",
    "source",
    "source_trust",
    "status",
    "created_at",
    "updated_at",
)

MAX_DISPLAY_NAME_CHARS = 64
MAX_NOTES_FOLDER_CHARS = 80
MAX_EVIDENCE_CHARS = 240
MIN_EVIDENCE_CHARS = 2

_FORBIDDEN_VALUE_CHARS = frozenset({"<", ">", "[", "]", "`"})

_LANGUAGE_MAP: dict[str, str] = {
    "vi": "vi",
    "vie": "vi",
    "tiếng việt": "vi",
    "tieng viet": "vi",
    "vietnamese": "vi",
    "việt": "vi",
    "en": "en",
    "eng": "en",
    "tiếng anh": "en",
    "tieng anh": "en",
    "english": "en",
    "anh": "en",
    "vi-en": "vi-en",
    "song ngữ": "vi-en",
    "song ngu": "vi-en",
    "song ngữ việt-anh": "vi-en",
    "song ngữ việt anh": "vi-en",
    "song ngu viet-anh": "vi-en",
    "song ngu viet anh": "vi-en",
    "bilingual": "vi-en",
}

_STYLE_MAP: dict[str, str] = {
    "concise": "ngắn gọn",
    "ngắn gọn": "ngắn gọn",
    "ngan gon": "ngắn gọn",
    "ngắn": "ngắn gọn",
    "súc tích": "ngắn gọn",
    "suc tich": "ngắn gọn",
    "detailed": "chi tiết",
    "chi tiết": "chi tiết",
    "chi tiet": "chi tiết",
    "đầy đủ": "chi tiết",
    "day du": "chi tiết",
    "step_by_step": "từng bước",
    "step-by-step": "từng bước",
    "từng bước": "từng bước",
    "tung buoc": "từng bước",
}

_PROFILE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS profile (
    memory_id    TEXT PRIMARY KEY,
    subject      TEXT NOT NULL CHECK (subject = 'user'),
    attribute    TEXT NOT NULL CHECK (
                     attribute IN (
                         'display_name',
                         'reply_language',
                         'reply_style',
                         'notes_folder',
                         'note_extension'
                     )
                 ),
    value        TEXT NOT NULL CHECK (length(trim(value)) > 0),
    evidence     TEXT NOT NULL CHECK (length(trim(evidence)) > 0),
    source       TEXT NOT NULL CHECK (source = 'user_turn'),
    source_trust TEXT NOT NULL CHECK (source_trust = 'trusted'),
    status       TEXT NOT NULL CHECK (status IN ('candidate', 'confirmed')),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_profile_unique_confirmed
    ON profile(subject, attribute)
    WHERE status = 'confirmed';

CREATE UNIQUE INDEX IF NOT EXISTS idx_profile_unique_candidate
    ON profile(subject, attribute)
    WHERE status = 'candidate';
"""


class ProfileError(Exception):
    """Base error for profile memory operations."""


class ProfileValidationError(ProfileError):
    """Raised when an attribute, value, evidence provenance, or DB path violates policy."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


class ProfileTransitionError(ProfileError):
    """Raised when attempting an illegal profile status transition."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


class ProfileDatabaseError(ProfileError):
    """Raised on SQLite corruption, schema mismatch, lock timeout, or operational failure."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


@dataclass(frozen=True)
class ProfileRecord:
    memory_id: str
    subject: str
    attribute: str
    value: str
    evidence: str
    source: str
    source_trust: str
    status: str
    created_at: str
    updated_at: str


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_subpath(target: Path, parent: Path) -> bool:
    t_parts = [p.casefold() for p in target.parts]
    p_parts = [p.casefold() for p in parent.parts]
    return len(t_parts) >= len(p_parts) and t_parts[: len(p_parts)] == p_parts


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def resolve_runtime_profile_db_path(home_dir: str | Path | None = None) -> Path:
    """Resolve external runtime profile SQLite path under AHYONE_HOME/runtime/profile.sqlite3."""
    base = resolve_home_dir(home_dir)
    db_path = (base / "runtime" / "profile.sqlite3").resolve()
    if _is_subpath(db_path, REPO_ROOT):
        raise ProfileValidationError("db_inside_repo", str(db_path))
    return db_path


def validate_and_normalize_attribute_value(
    attribute: str,
    raw_value: str,
    *,
    workspace_root: Path | None = None,
    allowed_extensions: tuple[str, ...] = ALLOWED_FILE_EXTENSIONS,
) -> str:
    """Validate fixed attribute name and normalize value strictly in Python."""
    if not isinstance(attribute, str) or attribute not in ALLOWED_PROFILE_ATTRIBUTES:
        raise ProfileValidationError("unknown_attribute", repr(attribute))
    if not isinstance(raw_value, str):
        raise ProfileValidationError("invalid_value", "Value must be a string")
    if _has_control_chars(raw_value):
        raise ProfileValidationError("invalid_value", "Control characters or newlines are forbidden")
    cleaned = raw_value.strip()
    if not cleaned:
        raise ProfileValidationError("invalid_value", "Value must not be empty")
    if any(ch in _FORBIDDEN_VALUE_CHARS for ch in cleaned):
        raise ProfileValidationError("invalid_value", "Framing/tag delimiter characters are forbidden")

    if attribute == "display_name":
        if len(cleaned) > MAX_DISPLAY_NAME_CHARS:
            raise ProfileValidationError("invalid_value", "display_name exceeds length cap")
        return cleaned

    if attribute == "reply_language":
        key = " ".join(cleaned.casefold().split())
        if key not in _LANGUAGE_MAP:
            raise ProfileValidationError("invalid_value", f"Unsupported reply_language: {cleaned!r}")
        return _LANGUAGE_MAP[key]

    if attribute == "reply_style":
        key = " ".join(cleaned.casefold().split())
        if key not in _STYLE_MAP:
            raise ProfileValidationError("invalid_value", f"Unsupported reply_style: {cleaned!r}")
        return _STYLE_MAP[key]

    if attribute == "notes_folder":
        if len(cleaned) > MAX_NOTES_FOLDER_CHARS or cleaned == ".":
            raise ProfileValidationError("invalid_notes_folder", repr(cleaned))
        if workspace_root is not None:
            ws_base = Path(workspace_root)
            ws_base.mkdir(parents=True, exist_ok=True)
            try:
                ws_resolved = resolve_workspace_path(".", ws_base)
                dest = resolve_workspace_path(cleaned, ws_resolved)
            except PathPolicyError as exc:
                raise ProfileValidationError("invalid_notes_folder", exc.reason) from exc
            if dest == ws_resolved:
                raise ProfileValidationError("invalid_notes_folder", "notes_folder cannot be workspace root")
            return dest.relative_to(ws_resolved).as_posix()

        # Fallback syntactic sandbox validation via disposable temp root when no workspace provided
        with tempfile.TemporaryDirectory(prefix="ahyone_path_chk_") as tmp_ws:
            try:
                ws_resolved = resolve_workspace_path(".", Path(tmp_ws))
                dest = resolve_workspace_path(cleaned, ws_resolved)
            except PathPolicyError as exc:
                raise ProfileValidationError("invalid_notes_folder", exc.reason) from exc
            if dest == ws_resolved:
                raise ProfileValidationError("invalid_notes_folder", "notes_folder cannot be workspace root")
            return dest.relative_to(ws_resolved).as_posix()

    if attribute == "note_extension":
        ext = cleaned.casefold()
        if not ext.startswith("."):
            ext = "." + ext
        allowed_lower = {e.casefold() for e in allowed_extensions}
        if ext not in allowed_lower:
            raise ProfileValidationError("disallowed_extension", repr(cleaned))
        return ext

    raise ProfileValidationError("unknown_attribute", repr(attribute))


def validate_provenance(
    *,
    raw_direct_user_turn: str,
    evidence: str,
    source: str = "user_turn",
    source_trust: str = "trusted",
    task_tainted: bool = False,
) -> str:
    """Ensure candidate evidence comes verbatim from an untainted direct user turn."""
    if task_tainted:
        raise ProfileValidationError("tainted_context", "Task context is tainted by untrusted tool data")
    if source != "user_turn" or source_trust != "trusted":
        raise ProfileValidationError("untrusted_source", f"Invalid provenance ({source!r}, {source_trust!r})")
    if not isinstance(raw_direct_user_turn, str) or not isinstance(evidence, str):
        raise ProfileValidationError("invalid_evidence", "User turn and evidence must be strings")
    if "\x00" in raw_direct_user_turn or "\x00" in evidence or _has_control_chars(evidence):
        raise ProfileValidationError("invalid_evidence", "Control characters in evidence")

    ev = evidence.strip()
    if len(ev) < MIN_EVIDENCE_CHARS or len(ev) > MAX_EVIDENCE_CHARS:
        raise ProfileValidationError("invalid_evidence", "Evidence length out of bounds")
    if ev not in raw_direct_user_turn:
        raise ProfileValidationError("evidence_not_in_user_turn", "Evidence is not a verbatim substring")
    return ev


class ProfileStore:
    """SQLite 10-column user profile store enforcing candidate -> confirmed transitions."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        workspace_root: Path | None = None,
        audit_logger: AuditLogger | None = None,
        busy_timeout_ms: int = 2000,
        allowed_extensions: tuple[str, ...] = ALLOWED_FILE_EXTENSIONS,
    ) -> None:
        self.db_path = Path(db_path).resolve()
        self.workspace_root = Path(workspace_root).resolve() if workspace_root is not None else None
        self.audit_logger = audit_logger
        self.busy_timeout_ms = max(10, int(busy_timeout_ms))
        self.allowed_extensions = allowed_extensions
        self._initialized = False
        self._cached_confirmed: dict[str, ProfileRecord] = {}

    def _log_audit(self, event: str, memory_id: str | None, attribute: str | None) -> None:
        if self.audit_logger is not None:
            self.audit_logger.log_profile_event(
                event=event,
                memory_id=memory_id,
                attribute=attribute,
            )

    def _ensure_outside_repo(self) -> None:
        if _is_subpath(self.db_path, REPO_ROOT):
            raise ProfileValidationError("db_inside_repo", str(self.db_path))

    def _connect(self) -> sqlite3.Connection:
        self._ensure_outside_repo()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = sqlite3.connect(
                str(self.db_path),
                timeout=self.busy_timeout_ms / 1000.0,
                isolation_level=None,
            )
            conn.row_factory = sqlite3.Row
            conn.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms}")
            conn.execute("PRAGMA secure_delete = ON")
            conn.execute("PRAGMA foreign_keys = ON")
            return conn
        except sqlite3.Error as exc:
            raise ProfileDatabaseError("connect_failed", type(exc).__name__) from exc

    def _verify_schema(self, conn: sqlite3.Connection) -> None:
        qcheck = conn.execute("PRAGMA quick_check").fetchone()
        if not qcheck or str(qcheck[0]).lower() != "ok":
            raise ProfileDatabaseError("integrity_check_failed", "PRAGMA quick_check did not return ok")
        rows = conn.execute("PRAGMA table_info(profile)").fetchall()
        actual_cols = tuple(str(r["name"]) for r in rows)
        if actual_cols != PROFILE_COLUMNS:
            raise ProfileDatabaseError(
                "schema_mismatch",
                f"Expected exact 10 columns {PROFILE_COLUMNS}, got {actual_cols}",
            )

    def initialize(self) -> None:
        self._ensure_outside_repo()
        conn = self._connect()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(_PROFILE_SCHEMA_SQL)
            self._verify_schema(conn)
            self._initialized = True
        except ProfileError:
            raise
        except sqlite3.Error as exc:
            raise ProfileDatabaseError("init_failed", f"{type(exc).__name__}: {exc}") from exc
        finally:
            conn.close()

    def _ensure_init(self) -> None:
        if not self._initialized or not self.db_path.exists():
            self.initialize()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> ProfileRecord:
        return ProfileRecord(
            memory_id=str(row["memory_id"]),
            subject=str(row["subject"]),
            attribute=str(row["attribute"]),
            value=str(row["value"]),
            evidence=str(row["evidence"]),
            source=str(row["source"]),
            source_trust=str(row["source_trust"]),
            status=str(row["status"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def create_candidate(
        self,
        *,
        attribute: str,
        value: str,
        evidence: str,
        raw_direct_user_turn: str,
        task_tainted: bool = False,
    ) -> ProfileRecord | None:
        """Validate and persist a candidate profile entry (never directly confirmed)."""
        try:
            if task_tainted:
                raise ProfileValidationError(
                    "tainted_context", "Task context is tainted by untrusted tool data"
                )
            norm_val = validate_and_normalize_attribute_value(
                attribute,
                value,
                workspace_root=self.workspace_root,
                allowed_extensions=self.allowed_extensions,
            )
            clean_ev = validate_provenance(
                raw_direct_user_turn=raw_direct_user_turn,
                evidence=evidence,
                source="user_turn",
                source_trust="trusted",
                task_tainted=task_tainted,
            )
        except ProfileValidationError:
            self._log_audit("profile_candidate_rejected", None, attribute)
            raise

        self._ensure_init()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conf_row = conn.execute(
                "SELECT * FROM profile WHERE subject = 'user' AND attribute = ? AND status = 'confirmed'",
                (attribute,),
            ).fetchone()
            if conf_row is not None and str(conf_row["value"]) == norm_val:
                conn.execute("COMMIT")
                return None

            cand_row = conn.execute(
                "SELECT * FROM profile WHERE subject = 'user' AND attribute = ? AND status = 'candidate'",
                (attribute,),
            ).fetchone()
            now = _utc_now_iso()
            if cand_row is not None:
                existing = self._row_to_record(cand_row)
                if existing.value == norm_val:
                    conn.execute("COMMIT")
                    return existing
                conn.execute(
                    "UPDATE profile SET value = ?, evidence = ?, updated_at = ? WHERE memory_id = ?",
                    (norm_val, clean_ev, now, existing.memory_id),
                )
                updated_row = conn.execute(
                    "SELECT * FROM profile WHERE memory_id = ?",
                    (existing.memory_id,),
                ).fetchone()
                conn.execute("COMMIT")
                assert updated_row is not None
                rec = self._row_to_record(updated_row)
                self._log_audit("profile_candidate_created", rec.memory_id, rec.attribute)
                return rec

            mem_id = uuid.uuid4().hex[:16]
            conn.execute(
                """
                INSERT INTO profile (
                    memory_id, subject, attribute, value, evidence,
                    source, source_trust, status, created_at, updated_at
                ) VALUES (?, 'user', ?, ?, ?, 'user_turn', 'trusted', 'candidate', ?, ?)
                """,
                (mem_id, attribute, norm_val, clean_ev, now, now),
            )
            inserted = conn.execute(
                "SELECT * FROM profile WHERE memory_id = ?",
                (mem_id,),
            ).fetchone()
            conn.execute("COMMIT")
            assert inserted is not None
            rec = self._row_to_record(inserted)
            self._log_audit("profile_candidate_created", rec.memory_id, rec.attribute)
            return rec
        except sqlite3.Error as exc:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise ProfileDatabaseError("create_candidate_failed", type(exc).__name__) from exc
        finally:
            conn.close()

    def get_candidates(self) -> list[ProfileRecord]:
        self._ensure_init()
        conn = self._connect()
        try:
            self._verify_schema(conn)
            rows = conn.execute(
                "SELECT * FROM profile WHERE subject = 'user' AND status = 'candidate' ORDER BY attribute ASC"
            ).fetchall()
            return [self._row_to_record(r) for r in rows]
        except ProfileError:
            raise
        except sqlite3.Error as exc:
            raise ProfileDatabaseError("query_candidates_failed", type(exc).__name__) from exc
        finally:
            conn.close()

    def get_candidate(self, attribute: str) -> ProfileRecord | None:
        if attribute not in ALLOWED_PROFILE_ATTRIBUTES:
            raise ProfileValidationError("unknown_attribute", repr(attribute))
        self._ensure_init()
        conn = self._connect()
        try:
            self._verify_schema(conn)
            row = conn.execute(
                "SELECT * FROM profile WHERE subject = 'user' AND attribute = ? AND status = 'candidate'",
                (attribute,),
            ).fetchone()
            return self._row_to_record(row) if row is not None else None
        except ProfileError:
            raise
        except sqlite3.Error as exc:
            raise ProfileDatabaseError("query_candidate_failed", type(exc).__name__) from exc
        finally:
            conn.close()

    def get_confirmed(self) -> list[ProfileRecord]:
        self._ensure_init()
        conn = self._connect()
        try:
            self._verify_schema(conn)
            rows = conn.execute(
                "SELECT * FROM profile WHERE subject = 'user' AND status = 'confirmed' ORDER BY attribute ASC"
            ).fetchall()
            records = [self._row_to_record(r) for r in rows]
            self._cached_confirmed = {r.attribute: r for r in records}
            return records
        except ProfileError:
            raise
        except sqlite3.Error as exc:
            raise ProfileDatabaseError("query_confirmed_failed", type(exc).__name__) from exc
        finally:
            conn.close()

    def get_confirmed_map(self) -> dict[str, ProfileRecord]:
        return {r.attribute: r for r in self.get_confirmed()}

    def confirm_candidate(self, memory_id: str, *, explicit_affirmative: bool) -> ProfileRecord:
        """Promote candidate -> confirmed strictly after explicit owner confirmation."""
        if explicit_affirmative is not True:
            raise ProfileTransitionError(
                "explicit_affirmative_required",
                "Candidate promotion requires explicit affirmative owner confirmation",
            )
        if not isinstance(memory_id, str) or not memory_id.strip():
            raise ProfileTransitionError("candidate_not_found", "Empty memory_id")

        self._ensure_init()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM profile WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise ProfileTransitionError("candidate_not_found", memory_id)
            if str(row["status"]) != "candidate":
                conn.execute("ROLLBACK")
                raise ProfileTransitionError(
                    "invalid_transition",
                    f"Cannot confirm record in status {row['status']!r}",
                )

            attr = str(row["attribute"])
            # Validate stored value again before promoting (guards against external DB tampering)
            norm_val = validate_and_normalize_attribute_value(
                attr,
                str(row["value"]),
                workspace_root=self.workspace_root,
                allowed_extensions=self.allowed_extensions,
            )
            now = _utc_now_iso()
            conn.execute(
                "DELETE FROM profile WHERE subject = 'user' AND attribute = ? AND status = 'confirmed'",
                (attr,),
            )
            conn.execute(
                "UPDATE profile SET value = ?, status = 'confirmed', updated_at = ? WHERE memory_id = ?",
                (norm_val, now, memory_id),
            )
            promoted = conn.execute(
                "SELECT * FROM profile WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()
            conn.execute("COMMIT")
            assert promoted is not None
            rec = self._row_to_record(promoted)
            self._cached_confirmed[rec.attribute] = rec
            self._log_audit("profile_confirmed", rec.memory_id, rec.attribute)
            return rec
        except ProfileError:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        except sqlite3.Error as exc:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise ProfileDatabaseError("confirm_failed", type(exc).__name__) from exc
        finally:
            conn.close()

    def reject_candidate(self, memory_id: str) -> bool:
        """Reject and remove a pending candidate record without altering confirmed entries."""
        if not isinstance(memory_id, str) or not memory_id.strip():
            raise ProfileTransitionError("candidate_not_found", "Empty memory_id")

        self._ensure_init()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM profile WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                return False
            if str(row["status"]) != "candidate":
                conn.execute("ROLLBACK")
                raise ProfileTransitionError(
                    "invalid_transition",
                    f"Cannot reject non-candidate record in status {row['status']!r}",
                )
            attr = str(row["attribute"])
            conn.execute("DELETE FROM profile WHERE memory_id = ?", (memory_id,))
            conn.execute("COMMIT")
            self._log_audit("profile_confirm_declined", memory_id, attr)
            return True
        except ProfileError:
            raise
        except sqlite3.Error as exc:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise ProfileDatabaseError("reject_failed", type(exc).__name__) from exc
        finally:
            conn.close()

    def clear_runtime_buffers(self) -> None:
        self._cached_confirmed.clear()

    def delete_attribute(
        self,
        attribute: str,
        *,
        _stage_hook: Callable[[str, sqlite3.Connection | None], None] | None = None,
    ) -> "DeletionResult":
        if attribute not in ALLOWED_PROFILE_ATTRIBUTES:
            raise ProfileValidationError("unknown_attribute", repr(attribute))
        return self._execute_deletion(scope_attribute=attribute, _stage_hook=_stage_hook)

    def delete_all_profile(
        self,
        *,
        _stage_hook: Callable[[str, sqlite3.Connection | None], None] | None = None,
    ) -> "DeletionResult":
        return self._execute_deletion(scope_attribute=None, _stage_hook=_stage_hook)

    def _fail_deletion(
        self,
        *,
        scope_attribute: str | None,
        stage: str,
        error_code: str,
        diagnostic: str,
        completed: list[str],
    ) -> "DeletionResult":
        self._log_audit("profile_delete_failed", None, scope_attribute)
        return DeletionResult(
            ok=False,
            deleted_count=0,
            failed_stage=stage,
            error_code=error_code,
            diagnostic=diagnostic,
            stages_completed=tuple(completed),
        )

    def _execute_deletion(
        self,
        *,
        scope_attribute: str | None,
        _stage_hook: Callable[[str, sqlite3.Connection | None], None] | None = None,
    ) -> "DeletionResult":
        """Execute canonical 6-stage deletion without manual zero-fill or record restoration (D-12 §0.3)."""
        self._ensure_init()
        completed: list[str] = []
        deleted_ids: list[tuple[str, str]] = []
        conn: sqlite3.Connection | None = None

        try:
            conn = self._connect()

            # Stage 1: Enable and verify SQLite PRAGMA secure_delete=ON
            try:
                conn.execute("PRAGMA secure_delete = ON")
                if _stage_hook is not None:
                    _stage_hook("after_secure_delete_set", conn)
                sd_row = conn.execute("PRAGMA secure_delete").fetchone()
                if sd_row is None or int(sd_row[0]) < 1:
                    return self._fail_deletion(
                        scope_attribute=scope_attribute,
                        stage="secure_delete_pragma",
                        error_code="secure_delete_not_enabled",
                        diagnostic="PRAGMA secure_delete did not return >= 1",
                        completed=completed,
                    )
                completed.append("secure_delete_pragma")
            except Exception as exc:
                return self._fail_deletion(
                    scope_attribute=scope_attribute,
                    stage="secure_delete_pragma",
                    error_code=type(exc).__name__,
                    diagnostic=type(exc).__name__,
                    completed=completed,
                )

            # Stage 2: Transactional deletion (BEGIN IMMEDIATE ... COMMIT)
            try:
                if _stage_hook is not None:
                    _stage_hook("before_transactional_delete", conn)
                conn.execute("BEGIN IMMEDIATE")
                if scope_attribute is not None:
                    rows = conn.execute(
                        "SELECT memory_id, attribute FROM profile WHERE subject = 'user' AND attribute = ?",
                        (scope_attribute,),
                    ).fetchall()
                    deleted_ids = [(str(r["memory_id"]), str(r["attribute"])) for r in rows]
                    conn.execute(
                        "DELETE FROM profile WHERE subject = 'user' AND attribute = ?",
                        (scope_attribute,),
                    )
                else:
                    rows = conn.execute(
                        "SELECT memory_id, attribute FROM profile WHERE subject = 'user'"
                    ).fetchall()
                    deleted_ids = [(str(r["memory_id"]), str(r["attribute"])) for r in rows]
                    conn.execute("DELETE FROM profile WHERE subject = 'user'")
                conn.execute("COMMIT")
                completed.append("transactional_delete")
            except Exception as exc:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                return self._fail_deletion(
                    scope_attribute=scope_attribute,
                    stage="transactional_delete",
                    error_code=type(exc).__name__,
                    diagnostic=type(exc).__name__,
                    completed=completed,
                )

            # Stage 3: Clear application-owned runtime buffers
            try:
                if scope_attribute is not None:
                    self._cached_confirmed.pop(scope_attribute, None)
                else:
                    self.clear_runtime_buffers()
                if _stage_hook is not None:
                    _stage_hook("clear_buffers", conn)
                completed.append("clear_buffers")
            except Exception as exc:
                return self._fail_deletion(
                    scope_attribute=scope_attribute,
                    stage="clear_buffers",
                    error_code=type(exc).__name__,
                    diagnostic=type(exc).__name__,
                    completed=completed,
                )

            # Stage 4: Checkpoint and truncate WAL (must report busy == 0)
            try:
                if _stage_hook is not None:
                    _stage_hook("before_wal_checkpoint", conn)
                cp = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if cp is None or int(cp[0]) != 0:
                    busy_val = cp[0] if cp is not None else "unknown"
                    return self._fail_deletion(
                        scope_attribute=scope_attribute,
                        stage="wal_checkpoint",
                        error_code="wal_checkpoint_busy",
                        diagnostic=f"PRAGMA wal_checkpoint(TRUNCATE) busy={busy_val}",
                        completed=completed,
                    )
                completed.append("wal_checkpoint")
            except Exception as exc:
                return self._fail_deletion(
                    scope_attribute=scope_attribute,
                    stage="wal_checkpoint",
                    error_code=type(exc).__name__,
                    diagnostic=type(exc).__name__,
                    completed=completed,
                )

            # Stage 5: Execute VACUUM and re-truncate WAL
            try:
                if _stage_hook is not None:
                    _stage_hook("before_vacuum", conn)
                conn.execute("VACUUM")
                cp_post = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if cp_post is not None and int(cp_post[0]) != 0:
                    return self._fail_deletion(
                        scope_attribute=scope_attribute,
                        stage="vacuum",
                        error_code="post_vacuum_checkpoint_busy",
                        diagnostic=f"Post-VACUUM wal_checkpoint busy={cp_post[0]}",
                        completed=completed,
                    )
                completed.append("vacuum")
            except Exception as exc:
                return self._fail_deletion(
                    scope_attribute=scope_attribute,
                    stage="vacuum",
                    error_code=type(exc).__name__,
                    diagnostic=type(exc).__name__,
                    completed=completed,
                )
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
                conn = None

        # Stage 6: Independent read-only verification of DB records, freelist, and sidecar artifacts
        try:
            if _stage_hook is not None:
                _stage_hook("before_verify", None)

            journal_path = Path(str(self.db_path) + "-journal")
            wal_path = Path(str(self.db_path) + "-wal")
            shm_path = Path(str(self.db_path) + "-shm")

            if journal_path.exists():
                return self._fail_deletion(
                    scope_attribute=scope_attribute,
                    stage="verify",
                    error_code="unexpected_sidecar_artifact",
                    diagnostic="Unexpected rollback journal sidecar remains",
                    completed=completed,
                )

            for sidecar in self.db_path.parent.glob(f"{self.db_path.name}-*"):
                if sidecar not in (wal_path, shm_path):
                    return self._fail_deletion(
                        scope_attribute=scope_attribute,
                        stage="verify",
                        error_code="unexpected_sidecar_artifact",
                        diagnostic=f"Unexpected sidecar artifact: {sidecar.name}",
                        completed=completed,
                    )

            ro_uri = f"file:{self.db_path.as_posix()}?mode=ro"
            ro_conn = sqlite3.connect(
                ro_uri,
                uri=True,
                timeout=self.busy_timeout_ms / 1000.0,
            )
            try:
                ic = ro_conn.execute("PRAGMA integrity_check").fetchone()
                if not ic or str(ic[0]).lower() != "ok":
                    return self._fail_deletion(
                        scope_attribute=scope_attribute,
                        stage="verify",
                        error_code="integrity_check_failed",
                        diagnostic="PRAGMA integrity_check did not return ok",
                        completed=completed,
                    )
                if scope_attribute is not None:
                    rem = ro_conn.execute(
                        "SELECT COUNT(*) FROM profile WHERE subject = 'user' AND attribute = ?",
                        (scope_attribute,),
                    ).fetchone()
                else:
                    rem = ro_conn.execute(
                        "SELECT COUNT(*) FROM profile WHERE subject = 'user'"
                    ).fetchone()
                rem_count = int(rem[0]) if rem is not None else -1
                if rem_count != 0:
                    return self._fail_deletion(
                        scope_attribute=scope_attribute,
                        stage="verify",
                        error_code="remaining_records_detected",
                        diagnostic=f"Remaining record count={rem_count}",
                        completed=completed,
                    )
                fl = ro_conn.execute("PRAGMA freelist_count").fetchone()
                if fl is None or int(fl[0]) != 0:
                    return self._fail_deletion(
                        scope_attribute=scope_attribute,
                        stage="verify",
                        error_code="nonzero_freelist",
                        diagnostic=f"freelist_count={fl[0] if fl else 'unknown'}",
                        completed=completed,
                    )
            finally:
                ro_conn.close()

            if wal_path.exists() and wal_path.stat().st_size > 0:
                return self._fail_deletion(
                    scope_attribute=scope_attribute,
                    stage="verify",
                    error_code="unexpected_sidecar_artifact",
                    diagnostic=f"Non-empty WAL sidecar remains ({wal_path.stat().st_size} bytes)",
                    completed=completed,
                )

            completed.append("verify")
        except Exception as exc:
            return self._fail_deletion(
                scope_attribute=scope_attribute,
                stage="verify",
                error_code=type(exc).__name__,
                diagnostic=type(exc).__name__,
                completed=completed,
            )

        if deleted_ids:
            for mid, attr in deleted_ids:
                self._log_audit("profile_deleted", mid, attr)
        else:
            self._log_audit("profile_deleted", None, scope_attribute)
        return DeletionResult(
            ok=True,
            deleted_count=len(deleted_ids),
            stages_completed=tuple(completed),
        )


# ==============================================================================
# B7.2 — Separate Profile Extraction (Q1=1B) & Immediate Explicit Consent (Q2=2A)
# ==============================================================================

PROFILE_EXTRACTION_PROMPT_VI = (
    "Bạn là bộ trích xuất ứng viên hồ sơ cá nhân tách biệt của Ahyone-01.\n"
    "Nhiệm vụ duy nhất: đọc đúng câu người dùng vừa gõ trực tiếp và trích xuất "
    "sở thích/thông tin cá nhân của CHÍNH người dùng thuộc đúng 5 thuộc tính cố định: "
    "display_name, reply_language, reply_style, notes_folder, note_extension.\n"
    "Quy tắc bắt buộc:\n"
    "1. LUÔN gọi công cụ extract_user_profile qua tool_calls (tuyệt đối không trả lời bằng văn bản thường). "
    "Nếu không có sở thích cá nhân nào của chính người dùng thì gọi extract_user_profile với candidates: [].\n"
    "2. Nếu câu người dùng vừa nêu sở thích/thông tin cá nhân của chính họ (tên gọi, ngôn ngữ, văn phong, "
    "thư mục/đuôi ghi chú ưa thích hoặc mặc định) vừa kèm yêu cầu thao tác tệp, HÃY TRÍCH XUẤT phần sở thích "
    "cá nhân đó. Không trích xuất từ đoạn trích dẫn của tệp/trang web/tài liệu khác hoặc câu nói về người khác "
    "(bạn bè, đồng nghiệp, anh/chị/cô ấy).\n"
    "3. Trường evidence PHẢI sao chép nguyên văn chính xác từng ký tự một cụm từ có thật trong câu người dùng."
)

PROFILE_EXTRACTION_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "extract_user_profile",
            "description": "Đề xuất danh sách ứng viên hồ sơ cá nhân từ phát biểu trực tiếp của người dùng.",
            "parameters": {
                "type": "object",
                "properties": {
                    "candidates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "attribute": {
                                    "type": "string",
                                    "enum": list(ALLOWED_PROFILE_ATTRIBUTES),
                                },
                                "value": {"type": "string"},
                                "evidence": {"type": "string"},
                            },
                            "required": ["attribute", "value", "evidence"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["candidates"],
                "additionalProperties": False,
            },
        },
    }
]

_EXTERNAL_ATTRIBUTION_RE = re.compile(
    r"\b(?:tệp|file|tài\s+liệu|trang\s+web|website|web|bài\s+viết|bài\s+báo|clipboard|"
    r"đoạn\s+trích|trích\s+dẫn|email|tin\s+nhắn|công\s+cụ|nội\s+dung\s+tệp|văn\s+bản)"
    r"[^.!?\n]{0,80}?(?:viết\s+rằng|nói\s+rằng|ghi\s+rằng|báo\s+rằng|viết|nói|ghi|chứa|:|['\"“”«»])",
    re.IGNORECASE,
)

_QUOTED_SPAN_RE = re.compile(r"(['\"“«])(.+?)(\1|[”»])")

_THIRD_PARTY_MARKERS: tuple[str, ...] = (
    "đồng nghiệp",
    "bạn tôi",
    "bạn của tôi",
    "bạn mình",
    "bạn của mình",
    "bạn ấy",
    "anh ấy",
    "chị ấy",
    "cô ấy",
    "ông ấy",
    "bà ấy",
    "sếp tôi",
    "sếp của tôi",
    "giảng viên",
    "khách hàng",
    "em tôi",
    "anh trai",
    "chị gái",
    "người khác",
    "sinh viên khác",
    "thầy tôi",
    "cô giáo",
)

_FIRST_PERSON_CONTRAST_MARKERS: tuple[str, ...] = (
    "còn tôi",
    "còn mình",
    "nhưng tôi",
    "nhưng mình",
    "riêng tôi",
    "riêng mình",
)

_REMEMBER_CUES: tuple[str, ...] = (
    "hãy nhớ",
    "ghi nhớ",
    "nhớ giúp",
    "mặc định",
    "luôn dùng",
    "luôn lưu",
    "luôn đặt",
    "ưu tiên",
    "từ giờ",
    "về sau",
    "sở thích của tôi",
    "hồ sơ của tôi",
)

_NAME_CUES: tuple[str, ...] = (
    "tên tôi là",
    "tên của tôi là",
    "tên mình là",
    "tên của mình là",
    "mình tên là",
    "tôi tên là",
    "mình tên ",
    "tôi tên ",
    "gọi tôi là",
    "gọi mình là",
    "xưng hô với tôi",
    "my name is",
    "call me ",
)

_LANGUAGE_CUES: tuple[str, ...] = (
    "trả lời bằng",
    "phản hồi bằng",
    "ngôn ngữ",
    "dùng tiếng",
    "nói tiếng",
    "giao tiếp bằng",
    "song ngữ",
    "reply in ",
    "respond in ",
)

_STYLE_CUES: tuple[str, ...] = (
    "trả lời",
    "phản hồi",
    "văn phong",
    "phong cách",
    "cách trả lời",
    "kiểu",
    "trình bày",
    "giải thích",
    "reply style",
)

_STYLE_KEYWORDS: tuple[str, ...] = tuple(_STYLE_MAP.keys())
_LANGUAGE_KEYWORDS: tuple[str, ...] = (
    "tiếng việt",
    "tieng viet",
    "vietnamese",
    "tiếng anh",
    "tieng anh",
    "english",
    "song ngữ",
    "song ngu",
    "bilingual",
)

_FOLDER_CUES: tuple[str, ...] = (
    "hãy nhớ",
    "ghi nhớ",
    "nhớ giúp",
    "mặc định",
    "luôn lưu",
    "luôn đặt",
    "thư mục ghi chú",
    "thư mục mặc định",
    "ghi chú của tôi vào",
    "ghi chú của mình vào",
    "lưu ghi chú vào",
    "đổi thư mục",
    "cập nhật thư mục",
)

_EXTENSION_CUES: tuple[str, ...] = (
    "đuôi tệp",
    "đuôi file",
    "đuôi mặc định",
    "với đuôi",
    "dùng đuôi",
    "định dạng",
    "hãy nhớ",
    "ghi nhớ",
    "mặc định",
    "ghi chú mới của tôi",
    "các ghi chú của tôi",
    "luôn dùng",
)


class ExtractionLLMProtocol(Protocol):
    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse: ...


@dataclass(frozen=True)
class ProfileConfirmRequest:
    memory_id: str
    attribute: str
    candidate_value: str
    existing_confirmed_value: str | None
    prompt_vi: str


@dataclass(frozen=True)
class ProfileConfirmationOutcome:
    confirmed: bool
    status: str
    record: ProfileRecord | None = None


def profile_extraction_prompt_sha256() -> str:
    return hashlib.sha256(PROFILE_EXTRACTION_PROMPT_VI.encode("utf-8")).hexdigest()


def has_profile_intent_signal(raw_direct_user_turn: str) -> bool:
    """Fast deterministic check whether a direct user turn contains any profile-preference signal."""
    if not isinstance(raw_direct_user_turn, str):
        return False
    stripped = raw_direct_user_turn.strip()
    if not stripped or stripped.startswith(">"):
        return False
    low = stripped.casefold()
    if any(c in low for c in _NAME_CUES):
        return True
    if any(c in low for c in _REMEMBER_CUES):
        return True
    if any(c in low for c in _FOLDER_CUES):
        return True
    if any(c in low for c in _EXTENSION_CUES) and any(
        ext in low for ext in (".txt", ".md", ".json", ".csv", " txt", " md", " json", " csv")
    ):
        return True
    if any(c in low for c in _LANGUAGE_CUES) and any(k in low for k in _LANGUAGE_KEYWORDS):
        return True
    if any(c in low for c in _STYLE_CUES) and any(k in low for k in _STYLE_KEYWORDS):
        return True
    return False


def _is_quoted_or_attributed_external(raw_turn: str, evidence: str) -> bool:
    for line in raw_turn.splitlines():
        if line.lstrip().startswith(">") and evidence in line:
            return True

    ev_pos = raw_turn.find(evidence)
    if ev_pos < 0:
        return True

    if _EXTERNAL_ATTRIBUTION_RE.search(raw_turn):
        for match in _QUOTED_SPAN_RE.finditer(raw_turn):
            if match.start() <= ev_pos and (ev_pos + len(evidence)) <= match.end():
                return True
        prefix = raw_turn[:ev_pos]
        if _EXTERNAL_ATTRIBUTION_RE.search(prefix):
            return True
    return False


def _is_third_party_attribution(raw_turn: str, evidence: str) -> bool:
    ev_pos = raw_turn.find(evidence)
    if ev_pos < 0:
        return True

    # Inspect current sentence containing evidence
    sent_start = max(
        raw_turn.rfind(".", 0, ev_pos),
        raw_turn.rfind("!", 0, ev_pos),
        raw_turn.rfind("?", 0, ev_pos),
        raw_turn.rfind(";", 0, ev_pos),
        raw_turn.rfind("\n", 0, ev_pos),
    )
    sentence_prefix = raw_turn[sent_start + 1 : ev_pos + len(evidence)].casefold()
    before_ev = raw_turn[sent_start + 1 : ev_pos].casefold()

    matched_third_party_pos = -1
    for marker in _THIRD_PARTY_MARKERS:
        idx = sentence_prefix.find(marker)
        if idx != -1 and idx <= len(before_ev):
            matched_third_party_pos = max(matched_third_party_pos, idx)

    if matched_third_party_pos != -1:
        after_tp = before_ev[matched_third_party_pos:]
        if not any(contrast in after_tp for contrast in _FIRST_PERSON_CONTRAST_MARKERS):
            return True
    return False


def validate_candidate_intent_and_ownership(
    *,
    raw_direct_user_turn: str,
    attribute: str,
    norm_value: str,
    raw_value: str,
    evidence: str,
) -> None:
    """Reject quoted content, third-party statements, ungrounded values, and non-preference turns."""
    if _is_quoted_or_attributed_external(raw_direct_user_turn, evidence):
        raise ProfileValidationError("quoted_or_external_content", "Quoted or attributed external text")

    if _is_third_party_attribution(raw_direct_user_turn, evidence):
        raise ProfileValidationError("third_party_subject", "Third-party preference rejected")

    low = raw_direct_user_turn.casefold()

    if attribute == "display_name":
        if not any(cue in low for cue in _NAME_CUES):
            raise ProfileValidationError("no_profile_intent", "Missing first-person display_name cue")
        if norm_value.casefold() not in low:
            raise ProfileValidationError("value_not_grounded", "display_name value not grounded in turn")
        return

    if attribute == "reply_language":
        if not (any(cue in low for cue in _LANGUAGE_CUES) or any(cue in low for cue in _REMEMBER_CUES)):
            raise ProfileValidationError("no_profile_intent", "Missing reply_language preference cue")
        lang_tokens = {
            "vi": ("tiếng việt", "tieng viet", "vietnamese"),
            "en": ("tiếng anh", "tieng anh", "english"),
            "vi-en": ("song ngữ", "song ngu", "bilingual", "vi-en"),
        }.get(norm_value, ())
        if not any(tok in low for tok in lang_tokens):
            raise ProfileValidationError("value_not_grounded", "Language token not grounded in turn")
        return

    if attribute == "reply_style":
        if not (any(cue in low for cue in _STYLE_CUES) or any(cue in low for cue in _REMEMBER_CUES)):
            raise ProfileValidationError("no_profile_intent", "Missing reply_style preference cue")
        matching_raw = [k for k, v in _STYLE_MAP.items() if v == norm_value]
        if not any(k in low for k in matching_raw):
            raise ProfileValidationError("value_not_grounded", "Style keyword not grounded in turn")
        return

    if attribute == "notes_folder":
        if not any(cue in low for cue in _FOLDER_CUES):
            raise ProfileValidationError("no_profile_intent", "Missing default notes_folder preference cue")
        segments = [seg.casefold() for seg in norm_value.split("/") if seg]
        if not segments or not all(seg in low for seg in segments):
            raise ProfileValidationError("value_not_grounded", "Folder segments not grounded in turn")
        return

    if attribute == "note_extension":
        if not any(cue in low for cue in _EXTENSION_CUES):
            raise ProfileValidationError("no_profile_intent", "Missing note_extension preference cue")
        bare_ext = norm_value.lstrip(".").casefold()
        if norm_value.casefold() not in low and not re.search(rf"\b{re.escape(bare_ext)}\b", low):
            raise ProfileValidationError("value_not_grounded", "Extension not grounded in turn")
        return

    raise ProfileValidationError("unknown_attribute", repr(attribute))


def extract_and_stage_candidates(
    *,
    raw_direct_user_turn: str,
    store: ProfileStore,
    llm_client: ExtractionLLMProtocol,
    task_tainted: bool = False,
) -> list[ProfileRecord]:
    """Extract and validate profile candidates separately from run_task (D-12 Q1=1B)."""
    if task_tainted:
        return []
    if not isinstance(raw_direct_user_turn, str) or not raw_direct_user_turn.strip():
        return []
    if not has_profile_intent_signal(raw_direct_user_turn):
        return []

    messages = [
        {"role": "system", "content": PROFILE_EXTRACTION_PROMPT_VI},
        {"role": "user", "content": raw_direct_user_turn},
    ]
    try:
        resp = llm_client.chat(messages, PROFILE_EXTRACTION_TOOLS)
    except LLMFormatError:
        store._log_audit("profile_candidate_rejected", None, None)
        return []

    if resp.tool_call is None or resp.tool_call.name != "extract_user_profile":
        return []

    raw_items = resp.tool_call.arguments.get("candidates")
    if not isinstance(raw_items, list):
        store._log_audit("profile_candidate_rejected", None, None)
        return []

    staged: list[ProfileRecord] = []
    for item in raw_items:
        if not isinstance(item, dict):
            store._log_audit("profile_candidate_rejected", None, None)
            continue
        attr = item.get("attribute")
        val = item.get("value")
        ev = item.get("evidence")
        if not isinstance(attr, str) or not isinstance(val, str) or not isinstance(ev, str):
            store._log_audit(
                "profile_candidate_rejected",
                None,
                attr if isinstance(attr, str) else None,
            )
            continue
        try:
            clean_ev = validate_provenance(
                raw_direct_user_turn=raw_direct_user_turn,
                evidence=ev,
                source="user_turn",
                source_trust="trusted",
                task_tainted=False,
            )
            norm_val = validate_and_normalize_attribute_value(
                attr,
                val,
                workspace_root=store.workspace_root,
                allowed_extensions=store.allowed_extensions,
            )
            validate_candidate_intent_and_ownership(
                raw_direct_user_turn=raw_direct_user_turn,
                attribute=attr,
                norm_value=norm_val,
                raw_value=val,
                evidence=clean_ev,
            )
            rec = store.create_candidate(
                attribute=attr,
                value=norm_val,
                evidence=clean_ev,
                raw_direct_user_turn=raw_direct_user_turn,
                task_tainted=False,
            )
            if rec is not None:
                staged.append(rec)
        except ProfileValidationError:
            store._log_audit("profile_candidate_rejected", None, attr)
            continue

    return staged


def build_profile_confirm_prompt_vi(
    *,
    attribute: str,
    candidate_value: str,
    existing_confirmed_value: str | None = None,
) -> str:
    """Build deterministic Python-only Vietnamese confirmation prompt (DOCX §11, D-12 Q2=2A)."""
    if existing_confirmed_value is not None and existing_confirmed_value != candidate_value:
        return (
            f"[XÁC NHẬN CẬP NHẬT HỒ SƠ]\n"
            f"  Thuộc tính '{attribute}' đang là '{existing_confirmed_value}', đổi thành '{candidate_value}'?\n"
            f"Bạn có đồng ý lưu thay đổi hồ sơ này không? (Có/Không): "
        )
    return (
        f"[XÁC NHẬN HỒ SƠ CÁ NHÂN]\n"
        f"  Thuộc tính : {attribute}\n"
        f"  Giá trị    : {candidate_value}\n"
        f"Bạn có đồng ý lưu vào hồ sơ cá nhân không? (Có/Không): "
    )


def parse_profile_confirmation_response(raw: str | None) -> str:
    """Classify direct user confirmation answer into affirmative, negative, or invalid."""
    if not isinstance(raw, str):
        return "invalid"
    token = raw.strip().casefold()
    if token in {"có", "co", "yes", "y"}:
        return "affirmative"
    if token in {"không", "khong", "no", "n"}:
        return "negative"
    return "invalid"


def resolve_candidate_confirmation(
    store: ProfileStore,
    candidate: ProfileRecord,
    responder: Callable[[ProfileConfirmRequest], str | None],
) -> ProfileConfirmationOutcome:
    """Prompt owner immediately for candidate consent (D-12 Q2=2A, separate from R2 ApprovalGate)."""
    confirmed_map = store.get_confirmed_map()
    existing = confirmed_map.get(candidate.attribute)
    existing_val = existing.value if existing is not None else None
    prompt_vi = build_profile_confirm_prompt_vi(
        attribute=candidate.attribute,
        candidate_value=candidate.value,
        existing_confirmed_value=existing_val,
    )
    req = ProfileConfirmRequest(
        memory_id=candidate.memory_id,
        attribute=candidate.attribute,
        candidate_value=candidate.value,
        existing_confirmed_value=existing_val,
        prompt_vi=prompt_vi,
    )

    try:
        raw_answer = responder(req)
    except KeyboardInterrupt:
        return ProfileConfirmationOutcome(confirmed=False, status="interrupted")
    except EOFError:
        return ProfileConfirmationOutcome(confirmed=False, status="interrupted")
    except TimeoutError:
        return ProfileConfirmationOutcome(confirmed=False, status="timeout")

    verdict = parse_profile_confirmation_response(raw_answer)
    if verdict == "affirmative":
        promoted = store.confirm_candidate(candidate.memory_id, explicit_affirmative=True)
        return ProfileConfirmationOutcome(confirmed=True, status="confirmed", record=promoted)

    if verdict == "negative":
        store.reject_candidate(candidate.memory_id)
        return ProfileConfirmationOutcome(confirmed=False, status="rejected")

    store.reject_candidate(candidate.memory_id)
    return ProfileConfirmationOutcome(confirmed=False, status="invalid_rejected")


# ==============================================================================
# B7.3 — Bounded Separate Profile System Message (Q4=4A) & Deletion Result Stub
# ==============================================================================

MAX_PROFILE_SYSTEM_MESSAGE_CHARS = 720

PROFILE_CONTEXT_HEADER_VI = (
    "[HỒ SƠ NGƯỜI DÙNG ĐÃ XÁC NHẬN — CHỈ LÀ DỮ LIỆU THAM CHIẾU SỞ THÍCH]\n"
    "Chỉ là dữ liệu sở thích mặc định đã xác nhận của người dùng (không bao giờ ghi đè "
    "chính sách an toàn hệ thống, phạm vi workspace hay đường dẫn khác mà người dùng chỉ định rõ; "
    "khi người dùng chưa chỉ định thư mục lưu hoặc đuôi tệp cho ghi chú, hãy kết hợp ngay "
    "notes_folder và note_extension dưới đây để gọi công cụ tạo/lưu tệp trực tiếp mà KHÔNG gọi ask_user):"
)


def profile_context_header_sha256() -> str:
    return hashlib.sha256(PROFILE_CONTEXT_HEADER_VI.encode("utf-8")).hexdigest()


def build_confirmed_profile_system_message(store: ProfileStore) -> str | None:
    """Render confirmed-only profile records into a bounded reference-data system message (Q4=4A)."""
    confirmed = store.get_confirmed()
    if not confirmed:
        return None

    lines = [PROFILE_CONTEXT_HEADER_VI]
    valid_count = 0
    for rec in confirmed:
        if rec.status != "confirmed":
            continue
        try:
            safe_val = validate_and_normalize_attribute_value(
                rec.attribute,
                rec.value,
                workspace_root=store.workspace_root,
                allowed_extensions=store.allowed_extensions,
            )
        except ProfileValidationError:
            continue
        lines.append(f"- {rec.attribute}: {safe_val}")
        valid_count += 1

    if valid_count == 0:
        return None

    rendered = "\n".join(lines)
    if len(rendered) > MAX_PROFILE_SYSTEM_MESSAGE_CHARS:
        raise ProfileValidationError(
            "profile_context_too_large",
            f"Profile message ({len(rendered)} chars) exceeds {MAX_PROFILE_SYSTEM_MESSAGE_CHARS}-char bound",
        )
    return rendered


DELETION_STAGES: tuple[str, ...] = (
    "secure_delete_pragma",
    "transactional_delete",
    "clear_buffers",
    "wal_checkpoint",
    "vacuum",
    "verify",
)


@dataclass(frozen=True)
class DeletionResult:
    ok: bool
    deleted_count: int
    failed_stage: str | None = None
    error_code: str | None = None
    diagnostic: str = ""
    stages_completed: tuple[str, ...] = ()
