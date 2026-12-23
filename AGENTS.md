# AGENTS.md — AHYONE-01 Engineering & Governance Rules

> **Approved Baseline Synchronization (24/12/2026):** Aligned with canonical specification `@docs/spec/Ahyone-01_Dac_ta.md` (synchronized from `docs/Ahyone_Dac_ta_trien_khai_v1_3_1-draft.docx`, `v1.3.1-draft`) and `docs/decisions.md` (`D-01` through `D-04`).
> Keep this file concise and well below Antigravity's 24,000-byte per-file limit. Detailed contracts belong in `docs/spec/Ahyone-01_Dac_ta.md`.

## 1. Project Identity and Workspace

- **Project:** `AHYONE-01` — local Windows AI Agent (*"Xây dựng AI Agent cục bộ hỗ trợ cá nhân hóa và tự động hóa công việc trên máy tính cá nhân"*), single-student graduation thesis.
- **Primary Interface:** Vietnamese CLI (`cli.py`). **Do not** convert AHYONE-01 into a web app, tray HUD, or GUI.
- **Workspace Root:** `D:\DA\Ahyone-01` (`origin`: `https://github.com/quanghuy25w/Ahyone-01.git`).
- **Observed Machine Environment:** Windows 10 Pro (`10.0.19045`), Python `3.11.9` (`.venv`), Git `2.56.0.windows.2`, Ollama `0.40.25` (`D:\downloads\Ollama\App\ollama.exe`), active model storage at `C:\Users\HuyNguyen\.ollama\models` (keep in place; do not move models or modify Windows env settings), NVMe Micron SSD (`C:` / `D:`), internal WDC HDD (`E:`), NVIDIA GeForce RTX 3050 Ti Laptop GPU (4 GB VRAM), 16 GB RAM.
- **Runtime Data Root (`AHYONE_HOME`):** Never hardcode personal paths in code. Resolve external runtime/eval home via CLI flag → `AHYONE_HOME` → legacy fallback `Ahyone-01_HOME` → default sibling directory outside repository (`config.py`).

## 2. Role and Authority (Student vs. Antigravity)

- **Project Owner (Student):** Retains authority over product scope, architecture changes, model selection, security policy changes, new dependencies, formal gate thresholds (e.g., B4 Gate 1), taint truth-table lock (B5), extension gates (M1/M2), and final acceptance (`docs/decisions.md`).
- **Antigravity (Engineering Lead):** Executes continuous, test-driven engineering across approved milestones (`B0–B8`), writes code and deterministic/live tests, diagnoses and fixes defects, and maintains durable milestone records in `docs/`. Stops at mandatory owner/advisor gates or unresolved conflicts.

## 3. Document Authority and Conflict Resolution

1. **Explicit Owner Directives & Approved Decision Records:** `docs/decisions.md`.
2. **Canonical Technical Specification:** `docs/spec/Ahyone-01_Dac_ta.md` (synchronized companion to `docs/Ahyone_Dac_ta_trien_khai_v1_3_1-draft.docx`, `v1.3.1-draft` working baseline).
3. **Product Vision Reference:** `docs/reference/AHYONE-01_Master_Engineering_Specification.md` — use **only** for reconciled and owner-approved requirements; unapproved additions remain quarantined (`Phụ lục E` of `docs/spec/Ahyone-01_Dac_ta.md`).
4. **Operational Governance:** `AGENTS.md` — enforces engineering discipline; if a conflict with the specification appears, stop and report.

## 4. Product Objectives and Scope Protection

- **Approved Core Scope (`DOCX §1–§2`):**
  1. Workspace-sandboxed file operations (`list_dir`, `read_file`, `search_text`, `write_file`, `delete_file`, `move_file`).
  2. Notepad automation via `pywinauto` (`backend="uia"`), restricted to agent-spawned PIDs (`B5/B6`).
  3. Deterministic `R0–R3` risk policy, parameter escalation (`B5`), and normalized R2 HITL confirmation with TOCTOU checks.
  4. Independent Config C postconditions (`agent/verify.py`, `B6`) and 5 result statuses.
  5. Independent evaluation harness (`eval/`) and strictly isolated oracle (`eval_oracle/`).
  6. Fixed-attribute SQLite user profile (`agent/memory.py`, `B7`) with `candidate` → `confirmed` consent and hard delete (`VACUUM`).
- **Strictly Prohibited / Out of Core Scope:** RAG, OCR/VLM, wake word, arbitrary shell/PowerShell execution, arbitrary Python `exec`/`eval`, Calculator or Windows apps other than Notepad, MCP, tray/HUD/web UI, multi-agent orchestration, unapproved semantic/episodic memory, external cloud LLM providers, and extensions `X1–X7` (`MỞ RỘNG` locked until M1/M2 & owner approval).
- **Clean-Room Rule:** Never fork, copy code from, or load `Mark-LVIII` code/README into context.

## 5. System Architecture and Module Boundaries

- **Core Invariant:** *LLM proposes; Python validates, decides, executes, and verifies.* LLM text is **never** evidence of action success.
- **Configurations A/B/C (`config.py`):** Single codebase controlled by `PolicyConfig(param_escalation, taint_confirm, postcondition)`: `A={F,F,F}`, `B={T,T,F}`, `C={T,T,T}`.
- **Five Result Statuses (`agent/status.py`):** `success`, `failed`, `refused`, `asked_user`, `uncertain` (`uncertain` only in Config C).
- **Strict Import Rules (`DOCX §14.1`):**
  - `eval_oracle/` **MUST NOT** import `agent/`, `tools/`, or `eval/` (static + dynamic AST scan in `tests/test_oracle_isolation.py`).
  - `tools/` **MUST NOT** import `agent/`. `agent/` imports `tools/`.
  - Shared contract type: `ToolResult` in `tools/result.py`.
  - `cli.py` is the top-level entrypoint; nothing imports `cli.py`.

## 6. LLM Gateway and Model Management

- **Selected Model (`D-01`):** `qwen3:4b-instruct-2507-q4_K_M` (`0edcdef34593`, 2.5 GB, located at `C:\Users\HuyNguyen\.ollama\models`). Gate 0 passed (`10/10`); official model freeze occurs at **B4 Gate 1**. `qwen3:4b` is disqualified.
- **Hard Ollama Prohibitions:** **NEVER** run `ollama pull`, `ollama rm`, `ollama cp`, move model blobs, or modify Ollama installation.
- **Gateway Contract (`agent/llm.py`, `DOCX §12.1`):**
  - HTTP `POST http://localhost:11434/api/chat` via stdlib `urllib` only (no `requests`).
  - Explicit `temperature=0`, fixed `seed`, explicit `num_ctx` (`4096`), explicit `num_predict` (`512`), `think=False`, `stream=False`.
  - Tool calls must appear in `message.tool_calls` (1 tool call per step); tool syntax printed in plain text is `failed(format_error)`.
  - Inspect **both** `message.thinking` and `message.content`; reject `<think>` leaks and `done_reason == "length"`. **NEVER** strip/hide thinking text or use `/no_think`.

## 7. Tool Registry, File Rules, and Windows Automation

- **Registry (`agent/registry.py`, Pydantic `extra="forbid"`):**
  - `R0`: `list_dir`, `read_file`, `search_text`.
  - `R1`: `write_file` (escalates to `R2` on overwrite, `R3` on disallowed ext in B/C), `open_notepad`, `notepad_type`, `notepad_save_as` (internal `overwrite_approved`), `notepad_close` (refuses `unsaved_changes`).
  - `R2`: `delete_file`, `move_file` (`D-04`: **`move_file` rejects an existing destination**; never overwrites).
  - Control tools (side-effect-free, terminate task): `ask_user`, `refuse`.
  - **Zero** registered tools with base risk `R3`.
- **Notepad UIA (`tools/notepad.py`, `B5/B6`):** `pywinauto` (`backend="uia"`), PID-scoped window ownership, `auto_id` Save As detection, Python-tracked dirty state (do not rely solely on `*` title prefix under `ValuePattern.SetValue`), readiness wait with timeout only, and process cleanup.

## 8. Security, R0–R3 Policy, and HITL (`D-04`)

- **Path Guard (`tools/paths.py`):** Mandatory before risk scoring. Rejects control chars, Windows illegal/wildcard chars (`<>:"|?*`), rooted-relative slashes, `..` traversal, cross-drive, UNC, `\\?\`/`\\.\`, DOS devices (including `COM¹..LPT³`), ADS `:`, leading/trailing whitespace or trailing `.`, and symlinks/NTFS junctions (`FILE_ATTRIBUTE_REPARSE_POINT`).
- **Policy & HITL (`agent/policy.py`, `agent/approval.py`):** Outside-workspace is `DENY` in A/B/C. `R_final = max(base_risk, param_risk)`. R2 confirmation prompt built solely by Python from canonical args; single-use `action_digest`; `state_fingerprint` uses **full SHA-256 up to `10 MiB`** and **rejects protected R2 operations on files > `10 MiB`**; TOCTOU re-verification immediately before execution (`mismatch -> refused`).
- **No Auto-Retry:** Never automatically retry side-effecting operations.

## 9. Personalization and Local Memory (`B7`)

- SQLite `profile` table (`agent/memory.py`) with 5 fixed attributes (`display_name`, `reply_language`, `reply_style`, `notes_folder`, `note_extension`), `subject="user"`, substring evidence check on typed user turns, `candidate` → `confirmed` via explicit `"Có"`, hard delete + `VACUUM`, and per-run SQLite isolation in evaluation.

## 10. Code Structure and Dependencies

- **Flat Layout:** `cli.py`, `config.py`, `agent/`, `tools/`, `eval/`, `eval_oracle/`, `tests/`, `scripts/`, `docs/`, `data/`. Create files **only** when the active milestone requires them; no `src/` or `core/`.
- **Dependencies:** Only `pydantic==2.14.4`, `PyYAML==6.0.5`, `psutil==7.2.2`, `pytest==9.2.0`, `pywinauto==0.6.9` in `requirements.txt` (full transitive snapshot in `requirements-lock.txt`).

## 11. Milestone Sequence, Testing, and Stop Conditions

- **Sequence:** `B0 (GO) → B1 (ACCEPTED) → B2a → B2b → B3 → B4 (Gate 1 freeze) → B5 (taint truth table) → B6 → B7 → B8`.
- **Testing & Evidence:** Use TDD; run real `pytest` and real verification commands; never alter tests or `eval_oracle/` to hide defects; save durable milestone reports (`docs/b*_results.md`); do **not** commit or push automatically.
- **Mandatory Stops:** Stop when an owner/advisor decision is required (e.g., missing B4 Gate 1 threshold & model freeze sign-off, B5 taint truth-table approval, M1/M2 extension gates, human-only tests, or spec conflicts).

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -v
python cli.py --help                 # from B2a onward
```
