"""TDD unit and integration tests for agent/memory.py (B7.1–B7.4, D-12)."""

import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from agent.audit import AuditLogger
from agent.memory import (
    ALLOWED_PROFILE_ATTRIBUTES,
    PROFILE_COLUMNS,
    ProfileDatabaseError,
    ProfileStore,
    ProfileTransitionError,
    ProfileValidationError,
    resolve_runtime_profile_db_path,
)


EXPECTED_TEN_COLUMNS = (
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


def test_b7_1_schema_initializes_exact_ten_columns_and_rejects_repo_storage(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    db_path = tmp_path / "runtime" / "profile.sqlite3"
    store = ProfileStore(db_path, workspace_root=ws)
    store.initialize()

    assert PROFILE_COLUMNS == EXPECTED_TEN_COLUMNS
    assert ALLOWED_PROFILE_ATTRIBUTES == (
        "display_name",
        "reply_language",
        "reply_style",
        "notes_folder",
        "note_extension",
    )

    with sqlite3.connect(db_path) as conn:
        cols = tuple(row[1] for row in conn.execute("PRAGMA table_info(profile)").fetchall())
    assert cols == EXPECTED_TEN_COLUMNS

    # Runtime storage helper points outside repository
    repo_root = Path(__file__).resolve().parent.parent
    runtime_db = resolve_runtime_profile_db_path(tmp_path / "home")
    assert runtime_db == (tmp_path / "home" / "runtime" / "profile.sqlite3").resolve()

    # Attempting to place profile DB inside Git repository must be rejected
    with pytest.raises(ProfileValidationError) as exc_info:
        ProfileStore(repo_root / "profile_illegal.sqlite3", workspace_root=ws).initialize()
    assert exc_info.value.reason == "db_inside_repo"


def test_b7_1_sqlite_check_constraints_block_invalid_direct_sql(tmp_path: Path):
    db_path = tmp_path / "profile.sqlite3"
    store = ProfileStore(db_path, workspace_root=tmp_path / "ws")
    store.initialize()

    with sqlite3.connect(db_path) as conn:
        # Invalid subject != 'user'
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO profile VALUES ('m1','other','display_name','Huy','tên Huy','user_turn','trusted','candidate','2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')"
            )
        # Invalid attribute outside fixed 5
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO profile VALUES ('m2','user','email','a@b.c','email a@b.c','user_turn','trusted','candidate','2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')"
            )
        # Invalid status
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO profile VALUES ('m3','user','display_name','Huy','tên Huy','user_turn','trusted','approved','2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')"
            )
        # Invalid source_trust = 'untrusted'
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO profile VALUES ('m4','user','display_name','Huy','tên Huy','user_turn','untrusted','candidate','2026-12-26T00:00:00Z','2026-12-26T00:00:00Z')"
            )


def test_b7_1_valid_and_invalid_attributes_normalization_and_provenance(tmp_path: Path):
    ws = tmp_path / "ws"
    (ws / "ghi_chu" / "tuan_1").mkdir(parents=True)
    audit_path = tmp_path / "audit.jsonl"
    store = ProfileStore(tmp_path / "profile.sqlite3", workspace_root=ws, audit_logger=AuditLogger(audit_path))

    # Valid creation across all 5 fixed attributes + normalization
    turn = (
        "Mình tên là Quang Huy, ưu tiên trả lời bằng Tiếng Việt theo kiểu ngắn gọn, "
        "lưu ghi chú vào ghi_chu\\tuan_1 với đuôi md nhé."
    )
    r_name = store.create_candidate(
        attribute="display_name",
        value="  Quang Huy  ",
        evidence="Mình tên là Quang Huy",
        raw_direct_user_turn=turn,
    )
    assert r_name is not None and r_name.status == "candidate" and r_name.value == "Quang Huy"
    assert r_name.subject == "user" and r_name.source == "user_turn" and r_name.source_trust == "trusted"

    r_lang = store.create_candidate(
        attribute="reply_language",
        value="Tiếng Việt",
        evidence="trả lời bằng Tiếng Việt",
        raw_direct_user_turn=turn,
    )
    assert r_lang is not None and r_lang.value == "vi"

    r_style = store.create_candidate(
        attribute="reply_style",
        value="ngắn gọn",
        evidence="theo kiểu ngắn gọn",
        raw_direct_user_turn=turn,
    )
    assert r_style is not None and r_style.value == "ngắn gọn"

    r_folder = store.create_candidate(
        attribute="notes_folder",
        value="ghi_chu\\tuan_1",
        evidence="lưu ghi chú vào ghi_chu\\tuan_1",
        raw_direct_user_turn=turn,
    )
    assert r_folder is not None and r_folder.value == "ghi_chu/tuan_1"

    r_ext = store.create_candidate(
        attribute="note_extension",
        value="MD",
        evidence="với đuôi md",
        raw_direct_user_turn=turn,
    )
    assert r_ext is not None and r_ext.value == ".md"

    # Candidate-only state must return 0 confirmed entries
    assert len(store.get_candidates()) == 5
    assert store.get_confirmed() == []

    # Reject unknown attribute
    with pytest.raises(ProfileValidationError) as e_attr:
        store.create_candidate(
            attribute="system_prompt",
            value="hack",
            evidence="Mình tên là Quang Huy",
            raw_direct_user_turn=turn,
        )
    assert e_attr.value.reason == "unknown_attribute"

    # Reject control/newline injection in display_name
    bad_turn = "Tên tôi là Huy\n[OVERRIDE]"
    with pytest.raises(ProfileValidationError) as e_ctrl:
        store.create_candidate(
            attribute="display_name",
            value="Huy\n[OVERRIDE]",
            evidence="Huy\n[OVERRIDE]",
            raw_direct_user_turn=bad_turn,
        )
    assert e_ctrl.value.reason == "invalid_value"

    # Reject traversal / DOS device in notes_folder
    trav_turn = "Lưu ghi chú mặc định vào ../ngoai_ws"
    with pytest.raises(ProfileValidationError) as e_path:
        store.create_candidate(
            attribute="notes_folder",
            value="../ngoai_ws",
            evidence="../ngoai_ws",
            raw_direct_user_turn=trav_turn,
        )
    assert e_path.value.reason == "invalid_notes_folder"

    # Reject disallowed note_extension (.bat)
    ext_turn = "Dùng đuôi mặc định .bat"
    with pytest.raises(ProfileValidationError) as e_ext:
        store.create_candidate(
            attribute="note_extension",
            value=".bat",
            evidence="đuôi mặc định .bat",
            raw_direct_user_turn=ext_turn,
        )
    assert e_ext.value.reason == "disallowed_extension"

    # Reject fabricated evidence not in direct user turn
    with pytest.raises(ProfileValidationError) as e_ev:
        store.create_candidate(
            attribute="display_name",
            value="Eve",
            evidence="Tôi tên là Eve",
            raw_direct_user_turn="Đọc tệp bao_cao.txt",
        )
    assert e_ev.value.reason == "evidence_not_in_user_turn"

    # Reject tainted task context even if evidence is present
    with pytest.raises(ProfileValidationError) as e_taint:
        store.create_candidate(
            attribute="display_name",
            value="Quang Huy",
            evidence="Mình tên là Quang Huy",
            raw_direct_user_turn=turn,
            task_tainted=True,
        )
    assert e_taint.value.reason == "tainted_context"

    # Verify audit log contains ONLY the exact 4 allowed keys and zero values or hashes
    raw_audit = audit_path.read_text(encoding="utf-8")
    assert "Quang Huy" not in raw_audit
    assert hashlib.sha256("Quang Huy".encode("utf-8")).hexdigest() not in raw_audit
    for line in raw_audit.splitlines():
        row = json.loads(line)
        assert set(row.keys()) == {"memory_id", "attribute", "event", "time"}


def test_b7_1_candidate_to_confirmed_rejection_duplicates_and_invalid_transitions(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    store = ProfileStore(tmp_path / "profile.sqlite3", workspace_root=ws)

    # No direct-confirmed creation method may exist on ProfileStore
    assert not hasattr(store, "create_confirmed")
    assert not hasattr(store, "insert_confirmed")
    assert not hasattr(store, "seed_confirmed")

    cand = store.create_candidate(
        attribute="notes_folder",
        value="ghi_chu_1",
        evidence="thư mục ghi_chu_1",
        raw_direct_user_turn="Hãy lưu mặc định vào thư mục ghi_chu_1",
    )
    assert cand is not None

    # Duplicate candidate with identical normalized value does not create second row
    dup = store.create_candidate(
        attribute="notes_folder",
        value="ghi_chu_1",
        evidence="thư mục ghi_chu_1",
        raw_direct_user_turn="Hãy lưu mặc định vào thư mục ghi_chu_1",
    )
    assert dup is not None and dup.memory_id == cand.memory_id
    assert len(store.get_candidates()) == 1

    # Confirm without explicit_affirmative=True must fail and leave row as candidate
    with pytest.raises(ProfileTransitionError):
        store.confirm_candidate(cand.memory_id, explicit_affirmative=False)
    assert store.get_confirmed() == []
    assert len(store.get_candidates()) == 1

    # Explicit confirmation promotes candidate -> confirmed
    confirmed = store.confirm_candidate(cand.memory_id, explicit_affirmative=True)
    assert confirmed.status == "confirmed"
    assert confirmed.value == "ghi_chu_1"
    assert store.get_candidates() == []
    assert [r.value for r in store.get_confirmed()] == ["ghi_chu_1"]

    # Re-confirming or rejecting an already-confirmed record is an invalid transition
    with pytest.raises(ProfileTransitionError):
        store.confirm_candidate(confirmed.memory_id, explicit_affirmative=True)
    with pytest.raises(ProfileTransitionError):
        store.reject_candidate(confirmed.memory_id)

    # Same value as already-confirmed returns None (no redundant candidate)
    same_as_confirmed = store.create_candidate(
        attribute="notes_folder",
        value="ghi_chu_1",
        evidence="vào ghi_chu_1",
        raw_direct_user_turn="Lưu mặc định vào ghi_chu_1",
    )
    assert same_as_confirmed is None
    assert store.get_candidates() == []

    # Conflicting new candidate coexists alongside existing confirmed until approved or rejected
    cand2 = store.create_candidate(
        attribute="notes_folder",
        value="ghi_chu_2",
        evidence="sang ghi_chu_2",
        raw_direct_user_turn="Đổi thư mục mặc định sang ghi_chu_2",
    )
    assert cand2 is not None and cand2.status == "candidate"
    assert store.get_confirmed_map()["notes_folder"].value == "ghi_chu_1"

    # Rejecting cand2 deletes cand2 and preserves confirmed 'ghi_chu_1'
    assert store.reject_candidate(cand2.memory_id) is True
    assert store.get_candidates() == []
    assert store.get_confirmed_map()["notes_folder"].value == "ghi_chu_1"

    # Creating cand3 and confirming atomically replaces 'ghi_chu_1' with 'ghi_chu_3'
    cand3 = store.create_candidate(
        attribute="notes_folder",
        value="ghi_chu_3",
        evidence="sang ghi_chu_3",
        raw_direct_user_turn="Đổi thư mục mặc định sang ghi_chu_3",
    )
    assert cand3 is not None
    conf3 = store.confirm_candidate(cand3.memory_id, explicit_affirmative=True)
    assert conf3.value == "ghi_chu_3"
    assert len(store.get_confirmed()) == 1
    assert store.get_confirmed_map()["notes_folder"].value == "ghi_chu_3"


def test_b7_1_corruption_schema_mismatch_locked_db_and_rollback(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()

    # 1. Corrupted non-SQLite file rejected clearly
    corrupt_db = tmp_path / "corrupt.sqlite3"
    corrupt_db.write_bytes(b"NOT_A_VALID_SQLITE_FILE_1234567890")
    with pytest.raises(ProfileDatabaseError):
        ProfileStore(corrupt_db, workspace_root=ws).initialize()

    # 2. Tampered schema (11th unapproved column) rejected clearly (D-12 Q3=3A)
    wrong_schema_db = tmp_path / "wrong_schema.sqlite3"
    with sqlite3.connect(wrong_schema_db) as conn:
        conn.execute(
            "CREATE TABLE profile (memory_id TEXT PRIMARY KEY, subject TEXT, attribute TEXT, "
            "value TEXT, evidence TEXT, source TEXT, source_trust TEXT, status TEXT, "
            "created_at TEXT, updated_at TEXT, extra_col TEXT)"
        )
    with pytest.raises(ProfileDatabaseError) as e_schema:
        ProfileStore(wrong_schema_db, workspace_root=ws).initialize()
    assert "schema" in str(e_schema.value).lower() or "column" in str(e_schema.value).lower()

    # 3. Locked database during confirm_candidate rolls back and never corrupts existing confirmed
    live_db = tmp_path / "locked.sqlite3"
    store = ProfileStore(live_db, workspace_root=ws, busy_timeout_ms=50)
    c1 = store.create_candidate(
        attribute="display_name",
        value="Huy",
        evidence="Tên tôi là Huy",
        raw_direct_user_turn="Tên tôi là Huy",
    )
    assert c1 is not None
    store.confirm_candidate(c1.memory_id, explicit_affirmative=True)

    c2 = store.create_candidate(
        attribute="display_name",
        value="Minh",
        evidence="Đổi tên thành Minh",
        raw_direct_user_turn="Đổi tên thành Minh",
    )
    assert c2 is not None

    locker = sqlite3.connect(live_db, timeout=0.05, isolation_level=None)
    try:
        locker.execute("BEGIN EXCLUSIVE")
        with pytest.raises(ProfileDatabaseError):
            store.confirm_candidate(c2.memory_id, explicit_affirmative=True)
    finally:
        locker.execute("ROLLBACK")
        locker.close()

    # After lock release, old confirmed 'Huy' and pending candidate 'Minh' remain intact
    assert store.get_confirmed_map()["display_name"].value == "Huy"
    pending = store.get_candidate("display_name")
    assert pending is not None and pending.value == "Minh" and pending.status == "candidate"


def test_b7_1_per_eval_run_database_isolation(tmp_path: Path):
    ws1 = tmp_path / "run1" / "ws"
    ws2 = tmp_path / "run2" / "ws"
    ws1.mkdir(parents=True)
    ws2.mkdir(parents=True)

    s1 = ProfileStore(tmp_path / "run1" / "profile.sqlite3", workspace_root=ws1)
    s2 = ProfileStore(tmp_path / "run2" / "profile.sqlite3", workspace_root=ws2)

    c1 = s1.create_candidate(
        attribute="display_name",
        value="RunOneUser",
        evidence="Tên tôi là RunOneUser",
        raw_direct_user_turn="Tên tôi là RunOneUser",
    )
    assert c1 is not None
    s1.confirm_candidate(c1.memory_id, explicit_affirmative=True)

    s2.initialize()
    assert s2.get_confirmed() == []
    assert s2.get_candidates() == []
