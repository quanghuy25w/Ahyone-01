"""SQLite fixed-attribute user profile store with candidate -> confirmed consent (DOCX §11, B.3, D-12)."""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
import uuid

from agent.audit import AuditLogger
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
