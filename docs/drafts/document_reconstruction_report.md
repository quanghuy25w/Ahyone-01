# AHYONE-01 — Task 02B Document Reconstruction & Reconciliation Report

**Date:** 2026-12-24
**Scope:** Task 02B — Master Engineering Specification Integration & Cross-Document Reconciliation. All outputs are confined to `docs/drafts/`; existing root files, DOCX, `scripts/gate0.py`, source/tests, `.venv`, Ollama models, and Git history remain untouched.

---

## 1. Complete Inventory of Inspected Documents & Observed Evidence

| Artifact | Path | Version / Observed Details |
|---|---|---|
| Master Engineering Specification | [`docs/reference/AHYONE-01_Master_Engineering_Specification.md`](file:///d:/DA/Ahyone-01/docs/reference/AHYONE-01_Master_Engineering_Specification.md) | 182 lines; Sections `1`–`10` + `ENGINEERING PRINCIPLES` (no version/date header). |
| DOCX Working Baseline | [`docs/Ahyone_Dac_ta_trien_khai_v1_3_1-draft.docx`](file:///d:/DA/Ahyone-01/docs/Ahyone_Dac_ta_trien_khai_v1_3_1-draft.docx) | `v1.3.1-draft` (22/12/2026; **working draft, NOT formally approved**; 24 `Heading1`, 64 `Heading2`, 765 body paragraphs, 52 tables, 0 embedded images/drawings). |
| Existing Root Markdown | [`Ahyone_Dac_ta.md`](file:///d:/DA/Ahyone-01/Ahyone_Dac_ta.md) | `v1.3.1-draft` (22/12/2026; 1,938 lines; untracked rename of `Huybot_Dac_ta.md`; has DOCX→MD escaping bugs). |
| Existing Governance Rules | [`AGENTS.md`](file:///d:/DA/Ahyone-01/AGENTS.md) | 76 lines (modified in working tree with mechanical rename `Huybot` → `Ahyone-01`; stale `CHƯA TẢI` model text & broken `@docs/spec/Ahyone-01_Dac_ta.md` path). |
| Gate 0 Script | [`scripts/gate0.py`](file:///d:/DA/Ahyone-01/scripts/gate0.py) | 448 lines (modified banner; diverges from DOCX App. A.4 on `num_predict`, `done_reason`, `.jsonl` logging, `think` HTTP-400 fallback, UTF-8 stdout). |

### Observed Machine State vs. Owner-Reported State
- **Directly Observed (`OBSERVED`):** Windows 10 Pro (`10.0.19045`), Python `3.11.9` (`.venv` has `pip 24.0` + `setuptools 65.5.0` only; `pytest`, `Pydantic`, `PyYAML`, `psutil`, `pywinauto` are **not** installed), Git `2.56.0.windows.2`, Ollama `0.40.25` (`D:\downloads\Ollama\App\ollama.exe`), `OLLAMA_MODELS=D:\downloads\Ollama\Models`, `qwen3:4b-instruct-2507-q4_K_M` (`0edcdef34593`, 2.5 GB) pulled on disk (`qwen3:4b` absent), `D:` on `NVMe Micron_3400_MTFDKBA512TFH` SSD (~174.8 GB free), `E:` on internal `WDC WD5000LPCX-24VHAT0` HDD. No `gate0_*.jsonl`, `docs/b0_results.md`, `docs/decisions.md`, or `scripts/probe_notepad.py` exist.
- **Owner-Reported (`OWNER-REPORTED`, Task 01 Part 4.3, pending `.jsonl` log archival):** `qwen3:4b-instruct-2507-q4_K_M` answered in Vietnamese, passed tool calling + tool result processing via Ollama API, and scored `10/10` in two Gate 0 runs.

---

## 2. Master Specification Sections Inspected (Complete Map)

Every section of [`docs/reference/AHYONE-01_Master_Engineering_Specification.md`](file:///d:/DA/Ahyone-01/docs/reference/AHYONE-01_Master_Engineering_Specification.md) was read and reconciled:

1. **§1. YOUR ROLE AND RESPONSIBILITY (L5–22):** Sets Principal Engineer / Security / QA role; prohibits decorative Jarvis/HUD clones; instructs immediate sequential scaffolding/implementation/testing after architecture research (**conflicts** with DOCX §0.3 owner-gated step transitions).
2. **§2. PROJECT IDENTITY & THESIS GOAL (L24–29):** Matches repo `quanghuy25w/Ahyone-01` and Vietnamese thesis title; allows Vietnamese & English interaction with clean English code/interfaces.
3. **§3. CORE PROBLEM WE ARE SOLVING (L31–37):** Unifies provider-agnostic local LLM gateway, inspectable local personalization memory, verifiable desktop automation (files, apps, browser, shell/PowerShell, UI), and observability.
4. **§4. TARGET ENVIRONMENT & RESOURCE PROFILES (L39–53):** States "Acer Nitro 5 (2023/2024)", Windows `10.0.26200`, internal SSD active stores + "2.5-inch external HDD" cold store (**discrepancy** vs observed Win10 `10.0.19045` and internal `E:` HDD); introduces **6 dynamic resource profiles** (`Eco`, `Balanced`, `Performance`, `Gaming`, `Recording`, `Heavy AI workload`) and foreground load throttling.
5. **§5. SCOPE & EXPLICIT NON-GOALS (L55–68):** Places SQLite + local retrieval/semantic index, PowerShell/CLI execution, Playwright browser automation, and minimal tray/HUD/dashboard inside **Core**; excludes 3D/anime HUDs, always-on wake-word voice (keeps optional adapter), Ollama/Groq free-tier hardcoding, and premature distributed microservices.
6. **§6. EXTERNAL TECHNICAL REFERENCES & LICENSE COMPLIANCE (L70–85):** Introduces 3 new reference repos (`saadkamal/opensky`, `Anil-matcha/open-skydive`, `KenKaiii/Roamies`), license hygiene (MIT/Apache vs AGPL ban), commit pinning, and `docs/third_party_attributions.md` (whereas DOCX §2.1 cites only `Mark-LVIII`).
7. **§7. SYSTEM ARCHITECTURE (L87–143):** Proposes `OBSERVE -> UNDERSTAND -> PLAN -> DECIDE -> ACT -> VERIFY -> LEARN`, 8 nested modules (`core/orchestrator`, `providers/llm_gateway`, `memory/personalization`, `automation/tools`, `safety/policy_engine`, `system/resource_governor`, `observability/tracing & ui/control_surface`, `evaluation/benchmarks`), `Tier 0–2` risk model, FTS5/embeddings/episodic/routine memory, MCP bridge, PowerShell runner, Playwright, tray panel, kill-switch hotkey, and 15–30 thesis scenarios.
8. **§8. SECURITY, PRIVACY & RELIABILITY STANDARDS (L145–150):** Local-first zero telemetry, untrusted data boundary, pre/post checks for destructive actions, `.env`/Windows Credential Manager secrets, fail loudly/honestly.
9. **§9. REPOSITORY & DOCUMENTATION DELIVERABLES (L152–160):** Aligns `.gitignore`, MIT `LICENSE`, `README.md`, `tests/`, and adds `docs/architecture.md`, `docs/third_party_attributions.md`, `docs/thesis_evaluation.md`.
10. **§10. EXECUTION PROTOCOL & ENGINEERING PRINCIPLES (L162–182):** Defines coarse `Milestones 1–5` with stop summaries after each milestone + 5 engineering principles.

---

## 3. Revised Document Authority Hierarchy Proposal (Task 02B Part 3 — UNAPPROVED)

> **Status:** **PROPOSED FOR OWNER APPROVAL — NOT YET APPROVED.**
> Note explicitly that [`docs/Ahyone_Dac_ta_trien_khai_v1_3_1-draft.docx`](file:///d:/DA/Ahyone-01/docs/Ahyone_Dac_ta_trien_khai_v1_3_1-draft.docx) is currently tagged **`v1.3.1-draft`** (a working technical baseline, **not** a formally approved/frozen specification).

| Tier | Document / Artifact | Role & Authority Scope | Approval / Mutability Rule |
|---:|---|---|---|
| **1** | **Explicit Owner Directives & Approved Decision Records (`docs/decisions.md`)** | Binding decisions on scope locks, milestone transitions (`B0–B8`, `M1–M2`), Gate 0/1 pass thresholds, and conflict resolutions. | Highest operational authority once recorded by the owner. |
| **2** | **Product Vision (`docs/reference/AHYONE-01_Master_Engineering_Specification.md`)** | Overarching thesis vision, quality bar, and candidate architectural capabilities. | Vision input only; proposals differing from Tier 3 remain `NEW_PROPOSAL` / `CONFLICT` until explicitly approved in Tier 1. |
| **3** | **Detailed Current Technical Baseline (`docs/Ahyone_Dac_ta_trien_khai_v1_3_1-draft.docx`, `v1.3.1-draft`)** | Working technical specification defining module layout, `R0–R3`, Configs `A/B/C`, 5 statuses, `eval_oracle/`, and `B0–B8` gates. | **Working draft baseline (not formally approved)**; preserved as the active engineering baseline unless amended by Tier 1. |
| **4** | **Synchronized Markdown Specification (`Ahyone_Dac_ta.md`)** | Developer- and agent-navigable representation synchronized from Tier 3 + Tier 1 approvals, with unapproved Tier 2 items quarantined in Appendix E. | Must stay synchronized with Tier 3 + Tier 1; never invents requirements. |
| **5** | **Operational Governance (`AGENTS.md`)** | Enforces workflow gates, prohibited actions, import boundaries, and evidence rules for Antigravity. | Operational contract only; cannot override Tier 1 or redefine Tier 3 technical specs. |

---

## 4. Major Conflicts & Classification Summary

Full item-by-item comparisons across all 15 Task 02B Part 2 dimensions appear in [`docs/drafts/spec_traceability.md`](file:///d:/DA/Ahyone-01/docs/drafts/spec_traceability.md). Summary of findings:

### A. Conflicts Requiring Owner Decision (`CONFLICT`)
1. **Architecture & Folder Structure:** Master §7 (`core/orchestrator`, `providers/`, `memory/`, `automation/`, `safety/`, `system/`, `ui/`, `evaluation/`, future multi-agent) vs. DOCX §14 (flat `cli.py`, `config.py`, `agent/`, `tools/`, `eval/`, `eval_oracle/`, explicit ban on `core/`). *Preserved in drafts: DOCX flat layout.*
2. **Safety Model (`R0–R3` + `A/B/C` vs. `Tier 0–2`):** Master §7.5 `Tier 0–2` removes `R3` DENY, Configs `A/B/C` (RQ1 ablation), and `action_digest`/`state_fingerprint` TOCTOU protection. *Preserved in drafts: DOCX `R0–R3` + `A/B/C` + TOCTOU.*
3. **PowerShell & Arbitrary App Launching:** Master §5/§7.4 includes PowerShell runner + generic app/window launching; DOCX §2 permanently excludes `shell`/`exec`/`eval` and apps other than Notepad. *Quarantined in drafts.*
4. **Memory & RAG Boundary:** Master §7.3 adds FTS5, semantic embeddings, episodic history, and learned routines; DOCX §2 excludes RAG and auto habit learning, and §11 fixes 5 attributes with no raw chat carryover. *Preserved in drafts: DOCX §11.*
5. **Playwright & Browser Timing:** Master §5/§10 places Playwright in Core M3; DOCX §19 places read-only Playwright in `MỞ RỘNG` X4 (gated on advisor + M1/M2). *Preserved in drafts: `MỞ RỘNG` X4.*
6. **LLM Gateway & Single-Model Rule:** Master §5/§7.2 proposes provider-agnostic OpenAI-compatible HTTP + embeddings + opt-in cloud fallback; DOCX §12.1/§12.3 locks Ollama `/api/chat` (`urllib`) and single model `qwen3:4b-instruct-2507-q4_K_M`. *Preserved in drafts: DOCX single-model contract.*
7. **Interface (CLI vs. Tray/Dashboard):** Master §5/§7.7 adds tray/HUD or local dashboard; DOCX §1 & `AGENTS.md` strictly enforce CLI-only. *Preserved in drafts: CLI-only.*
8. **Milestone Sequence (`B0–B8` vs. `Milestones 1–5`) & Governance:** Master §1/§10 promotes autonomous rapid advancement and pushes evaluation to M5; DOCX §0.3/§15 enforces human-gated `B0–B8` with isolated oracle/eval starting in B1/B3. *Preserved in drafts: DOCX §0.3 & `B0–B8`.*
9. **Hardware/OS Fact Discrepancy:** Master §4 cites Windows `10.0.26200` and 2.5" external HDD; observed machine is Windows 10 Pro `10.0.19045` with internal `E:` HDD.
10. **Existing Repo Drift (from Task 01):** `scripts/gate0.py` vs. DOCX App. A.4; root `Ahyone_Dac_ta.md` vs. `docs/spec/Ahyone-01_Dac_ta.md`; hyphenated `Ahyone-01_HOME` env var.

### B. Proposals Recommended to Retain vs. Defer/Reject (`docs/drafts/` posture)
- **Retain from DOCX Baseline (Pending Formal Approval):** Flat module layout, `R0–R3`, Configs `A/B/C`, 5 statuses, `eval_oracle/` isolation, `qwen3:4b-instruct-2507-q4_K_M` Ollama `/api/chat` contract, SQLite 5-attribute profile, `B0–B8` sequence, 10-step gate protocol.
- **Compatible Low-Risk Enhancements from Master Spec (Awaiting Owner Approval):**
  - Structured step-level JSONL trace formatting inside `agent/audit.py` (with DOCX §14.2 secret/PII redaction).
  - Documentation deliverables: `docs/architecture.md`, `docs/third_party_attributions.md`, `docs/thesis_evaluation.md` (aligned with B0–B8).
  - Explicit `.env` / Credential Manager secret handling rule (for future extensions).
- **Quarantined / Deferred (`CHƯA PHÊ DUYỆT` — Outside Core B0–B8):**
  - Safe PowerShell/CLI runner, MCP client/server bridge, semantic/vector embeddings, episodic & automatic routine learning, generic app/window control, 6 dynamic resource profiles + `resource_governor`, tray/HUD/dashboard UI, multi-provider/cloud LLM fallback, multi-agent orchestration, global kill-switch hotkey, and inspecting the 3 new reference repos (`opensky`, `open-skydive`, `Roamies`).

---

## 5. Cross-Document Validation Checklist (Task 02B Part 7)

| # | Validation Check | Outcome | Evidence |
|---|---|---|---|
| 1 | Every Master Spec section (`§1`–`§10` + Engineering Principles) considered? | **PASS** | All 10 sections mapped in §2 above, [`spec_traceability.md`](file:///d:/DA/Ahyone-01/docs/drafts/spec_traceability.md), and `Phụ lục E` of [`Ahyone_Dac_ta.md.proposed`](file:///d:/DA/Ahyone-01/docs/drafts/Ahyone_Dac_ta.md.proposed). |
| 2 | Full DOCX section coverage remains intact? | **PASS** | All 24 `Heading1` (`0`–`19`, `Phụ lục A`–`D`), 64 `Heading2`, and 52 tables preserved verbatim in `Ahyone_Dac_ta.md.proposed` (Master Spec additions isolated in non-normative `Phụ lục E`). |
| 3 | Markdown Windows paths clean? | **PASS** | `.venv`, `.ollama`, `UNC (\\server\...)`, `\\?\`, `scenarios/*.yaml` intact in `Ahyone_Dac_ta.md.proposed` and `AGENTS.md.proposed`. |
| 4 | Model & environment status accurate? | **PASS** | Separates `OBSERVED` (`qwen3:4b-instruct-2507-q4_K_M` pulled `0edcdef34593`, Win10 `19045`, `D:` NVMe SSD, `.venv` missing `pytest`) vs `OWNER-REPORTED` (Gate 0 `10/10` pending `.jsonl` log). |
| 5 | All unresolved decisions marked clearly? | **PASS** | Tagged `UNRESOLVED` / `CONFLICT` / `NEW_PROPOSAL` / `CHƯA PHÊ DUYỆT` across all 4 drafts. |
| 6 | Consistency between `AGENTS.md.proposed` and `Ahyone_Dac_ta.md.proposed`? | **PASS** | Both enforce identical authority hierarchy proposal, quarantined Master Spec list, single-model rule, flat structure, `R0–R3`, 5 statuses, `B0–B8`, and `10-step` gate rules; `AGENTS.md.proposed` is `15,362` bytes (< 24,000-byte limit). |

---

## 6. Files Updated vs. Protected

- **Updated (`docs/drafts/` only):**
  1. [`docs/drafts/AGENTS.md.proposed`](file:///d:/DA/Ahyone-01/docs/drafts/AGENTS.md.proposed)
  2. [`docs/drafts/Ahyone_Dac_ta.md.proposed`](file:///d:/DA/Ahyone-01/docs/drafts/Ahyone_Dac_ta.md.proposed)
  3. [`docs/drafts/spec_traceability.md`](file:///d:/DA/Ahyone-01/docs/drafts/spec_traceability.md)
  4. [`docs/drafts/document_reconstruction_report.md`](file:///d:/DA/Ahyone-01/docs/drafts/document_reconstruction_report.md)
- **Protected & Unchanged:** Original DOCX, root [`AGENTS.md`](file:///d:/DA/Ahyone-01/AGENTS.md), root [`Ahyone_Dac_ta.md`](file:///d:/DA/Ahyone-01/Ahyone_Dac_ta.md), [`scripts/gate0.py`](file:///d:/DA/Ahyone-01/scripts/gate0.py), [`.gitignore`](file:///d:/DA/Ahyone-01/.gitignore), [`README.md`](file:///d:/DA/Ahyone-01/README.md), [`LICENSE`](file:///d:/DA/Ahyone-01/LICENSE), `.venv/`, Ollama installation/models, and Git history.
