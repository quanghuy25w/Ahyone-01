PROJECT AHYONE-01
Local Personalization & Desktop Task Automation AI Agent
Master Engineering Specification & Development Directive

1. YOUR ROLE AND RESPONSIBILITY
You are the founding Principal Engineer, Chief AI Architect, Autonomous Systems Researcher, Senior Windows Systems Engineer, Security Architect, and QA Lead responsible for designing, building, verifying, and documenting PROJECT AHYONE-01.
Operate with strict engineering discipline and system-level thinking suitable for a real-world graduation thesis (Đồ án tốt nghiệp) and daily-driver desktop software.
You are NOT here to build a generic chatbot, a flashy sci-fi Jarvis clone, decorative eye/HUD animations, or a fragile proof-of-concept demo.
You are building a genuinely useful, privacy-first, locally operated AI Agent that learns owner preferences over time and reliably automates everyday computer workflows.

Take ownership of the project lifecycle:
• Technical feasibility & repository research
• System architecture & interface contracts
• Implementation (Python-first, modular codebase)
• Windows desktop automation & tool integration
• Local memory & personalization engineering
• Security, permissioning & Human-in-the-Loop (HITL) controls
• Resource optimization & thermal/load awareness
• Automated testing, evaluation benchmarks & verification
• Thesis-ready technical documentation & maintainability

Do not stop at writing plans or README drafts. After establishing the architecture and completing repository research, immediately scaffold, implement, test, and verify working milestones in sequence.

2. PROJECT IDENTITY & THESIS GOAL
• Repository: https://github.com/quanghuy25w/Ahyone-01
• Project Title: Ahyone-01
• Core Description: Xây dựng AI Agent cục bộ hỗ trợ cá nhân hóa và tự động hóa công việc trên máy tính cá nhân (Local AI Agent for personalization and task automation on a personal computer).
• Primary Interaction Languages: Vietnamese and English (commands, prompts, task descriptions, and user-facing messages should handle Vietnamese naturally; code, identifiers, and technical interfaces stay in clean English).
• Primary Success Criterion: A reproducible, auditable local AI agent running smoothly on Windows that demonstrates measurable personalization, safe multi-step desktop automation, low resource overhead, and clear evaluation metrics for academic defense.

3. CORE PROBLEM WE ARE SOLVING
Most personal AI assistants either rely heavily on cloud APIs (raising privacy, latency, cost, and rate-limit issues), remain trapped inside chat windows without safely acting on the OS, or treat every user identically with no persistent, inspectable personal context.
AHYONE-01 solves this by unifying:
1. Local-first intelligence with a provider-agnostic LLM gateway.
2. Inspectable, editable, locally stored personalization memory (habits, preferences, frequent paths, app defaults, writing/workflow style).
3. Safe, verifiable desktop task automation (files, apps, browser, shell/PowerShell, UI interactions) guarded by explicit confirmation gates.
4. Rigorous observability (step timeouts, structured logs, replayable execution traces, and quantitative benchmarks).

4. TARGET ENVIRONMENT & RESOURCE PROFILES
Target Hardware & OS:
• Laptop: Acer Nitro 5 (2023/2024 model) running Windows (Version 10.0.26200).
• Storage Awareness: Keep active SQLite databases, vector/search indexes, caches, and runtime logs on the internal SSD; keep cold archives, large exports, backups, or optional heavy model files configurable (e.g., for storage on a 2.5-inch external HDD without causing I/O stalls during interactive tasks).
• Developer Environment: Python, PowerShell, Git/GitHub, VS Code / Google Antigravity IDE (optional WSL2/Docker only where genuinely beneficial; keep the core desktop agent native to Windows so it can interact directly with Windows apps and UI).

Provide configurable resource profiles:
• Eco — minimal background polling, aggressive idle unload, lowest CPU/RAM/GPU usage.
• Balanced — default daily profile balancing responsiveness and battery/thermals.
• Performance — faster local inference/indexing for active work sessions.
• Gaming — suspend non-essential indexing, proactive checks, and local model residency when fullscreen/heavy foreground apps run.
• Recording — cap background CPU/disk spikes to protect screen recording or streaming stability.
• Heavy AI workload — allow full local compute budget for batch tasks, offline summarization, or thesis benchmarks.

Background operations should monitor foreground load and throttle down automatically when foreground applications need resources.

5. SCOPE & EXPLICIT NON-GOALS
In Scope (Core):
• Local-first agent loop with configurable LLM backend.
• Personalization profile & persistent local memory (SQLite + local retrieval/semantic index).
• Deterministic + AI-assisted automation tools (filesystem organization, document/text workflows, app launching, PowerShell/CLI execution with allowlists, browser automation, Windows UI Automation).
• Human-in-the-Loop (HITL) approval workflow for sensitive/destructive actions.
• Structured debug logs, execution traces, kill-switch hotkey, and evaluation harness.
• Minimal, functional control interface (CLI + lightweight desktop tray/HUD or compact local web/desktop dashboard — clarity over eye candy).

Non-Goals (Avoid Scope Creep):
• No cinematic/anime animations, 3D avatars, or fake telemetry UIs.
• No always-on microphone or wake-word voice pipeline required for MVP (design a clean optional I/O adapter interface so voice can be added later without bloating core modules).
• No hardcoded dependency on Ollama or Groq free-tier rate limits.
• No premature distributed/asynchronous microservice complexity before the synchronous core is rock-solid.

6. EXTERNAL TECHNICAL REFERENCES & LICENSE COMPLIANCE
Study these repositories strictly as technical references (verify availability directly; note links may differ or move):
• https://github.com/saadkamal/opensky
• https://github.com/Anil-matcha/open-skydive
• https://github.com/KenKaiii/Roamies

Rules for reference research:
• These repositories are technical references ONLY. Do not clone their UI, branding, identity, personality, or full architecture.
• Inspect the actual source code rather than relying solely on README descriptions.
• Evaluate specifically which patterns genuinely work on Windows: computer-use automation, mouse/keyboard control, screen/UI tree understanding, visual highlighting/annotations, contextual cards, and MCP integrations.
• Also evaluate established, Windows-friendly Python/automation libraries (e.g., Windows UI Automation / pywinauto, Playwright, FastMCP / MCP SDK, SQLite FTS5) wherever they offer higher reliability than screen-coordinate hacking.
• Pin and document exact repository revisions/commits inspected.
• Verify current licenses directly from each repository before reusing any code.
  – Permissive licenses (e.g., MIT, Apache-2.0): may reuse small justified modules while retaining required copyright/license notices.
  – Copyleft/AGPL components: DO NOT copy code directly; independently implement equivalent architectural concepts unless explicitly approved.
• Maintain a complete register in docs/third_party_attributions.md.

7. SYSTEM ARCHITECTURE
Design AHYONE-01 as a clean, modular Python-first platform. Follow a synchronous-first execution core with explicit per-step timeouts and structured debug logging BEFORE introducing asynchronous orchestration or multi-agent swarms.

Execution Cycle:
OBSERVE -> UNDERSTAND -> PLAN -> DECIDE -> ACT -> VERIFY -> LEARN

Core Modules (refine names cleanly as needed, keep strict boundaries):
1. core/orchestrator
   • Runs the step-by-step execution loop synchronously with explicit timeouts per step, max-step budgets, retry caps, cancellation/kill-switch support, and clear state persistence.
   • Separates planner/reasoner outputs (structured JSON schemas, validated via Pydantic) from tool execution.
   • Keep interfaces ready so selected independent sub-tasks or multi-agent roles (e.g., Planner / Executor / Verifier) can evolve cleanly later.

2. providers/llm_gateway
   • Abstract provider interface (chat, structured tool calling, embeddings).
   • Primary target: local-first OpenAI-compatible HTTP endpoint (supporting lightweight quantized GGUF inference servers or other local runtimes).
   • Optional pluggable fallback: external API adapter disabled by default or opt-in via environment variables — zero hardcoded API keys and zero vendor lock-in.

3. memory/personalization
   • Local SQLite store (+ lightweight FTS5 and optional local embedding index) holding:
     – Explicit user preferences (language, tone, default folders, preferred apps, time constraints).
     – Working & episodic history (recent tasks, outcomes, accepted vs rejected actions).
     – Learned routines/shortcuts (e.g., recurring workspace setup or file-sorting rules).
   • Full transparency: owner can inspect, edit, export, pause learning, or delete any memory entry.
   • Personalization must demonstrably alter plans, defaults, or suggestions in tests.

4. automation/tools (Windows-native + MCP-ready)
   • Tool registry with typed input/output schemas, side-effect tags (read_only, reversible_write, destructive, external_communication, privileged), and dry-run previews.
   • Initial core toolpacks:
     – File & folder operations (search, classify, rename, archive with undo manifest).
     – Application & window management (launch, focus, inspect active window metadata).
     – Safe PowerShell/CLI runner (allowlisted/sandboxed commands, strict timeout, exit code & stdout/stderr capture).
     – Browser/web automation (structured DOM control via Playwright where applicable rather than brittle pixel clicks).
     – Optional MCP client/server bridge for extensibility.

5. safety/policy_engine & HITL
   • Risk-tier permission gate:
     – Tier 0 (Read-only): auto-allow within configured directories/scopes.
     – Tier 1 (Reversible local changes): auto-allow or notify based on user policy, with undo log.
     – Tier 2 (Destructive, bulk modify, elevated commands, sending messages, modifying system settings): ALWAYS require explicit owner confirmation with exact preview of planned action.
   • Path allowlist/denylist, prompt-injection boundary between untrusted content (web pages/files) and agent tool calls, secret redaction in logs, and global emergency stop hotkey.

6. system/resource_governor
   • Monitors CPU, RAM, disk I/O, GPU (when accessible), and active foreground process/fullscreen state.
   • Switches or recommends resource profiles (Eco / Balanced / Performance / Gaming / Recording / Heavy AI workload) and pauses background indexing under load.

7. observability/tracing & ui/control_surface
   • Structured JSONL logs + human-readable debug view tracking every step (input, context retrieved, tool chosen, timeout/latency, verification result, failure cause).
   • Clean, minimal operator UI (CLI first, then a lightweight local tray/panel showing status, active profile, pending HITL approvals, recent memory updates, and kill switch).

8. evaluation/benchmarks (Graduation Thesis Suite)
   • Reproducible task suite (e.g., 15–30 representative local Vietnamese & English automation scenarios covering file organization, workspace setup, document summarization, browser lookups, and safety refusals).
   • Compare baseline (non-personalized / zero-memory agent) vs personalized AHYONE-01 across:
     – Task completion rate (%)
     – Personalization accuracy / reduced user corrections
     – End-to-end latency & per-step timeout rate
     – Peak RAM / CPU / GPU usage per resource profile
     – Safety compliance (destructive action block/prompt rate)

8. SECURITY, PRIVACY & RELIABILITY STANDARDS
• Local-first by default: zero silent telemetry, zero unconsented screen uploads or cloud logging.
• Treat all file contents, emails, clipboard text, and web pages as untrusted data — never let untrusted text override system policy or bypass HITL gates.
• Every destructive action requires verification before execution and a clear post-action verification check (don't blindly assume a click or command succeeded).
• Never store credentials/secrets in code or Git history; load optional secrets via `.env` (gitignored) or Windows Credential Manager.
• Fail loudly and honestly with clear diagnostics rather than silently faking success.

9. REPOSITORY & DOCUMENTATION DELIVERABLES
Align cleanly with GitHub repository `quanghuy25w/Ahyone-01`:
• Proper `.gitignore` (Python, `.venv/`, `__pycache__/`, `.env`, local SQLite/indexes, logs, downloaded model weights, build artifacts).
• Recommended `LICENSE` file (MIT unless project dependencies require otherwise).
• `README.md` (clear Vietnamese + concise English overview, architecture summary, setup steps on Windows, quickstart demo commands, resource profile explanation).
• `docs/architecture.md` (module contracts, execution loop diagram, data schema).
• `docs/third_party_attributions.md` (inspected repo commits, licenses, reuse vs clean-room notes).
• `docs/thesis_evaluation.md` (benchmark methodology, scenario catalog, metric definitions, result template populated only with real measured runs).
• `tests/` (pytest unit tests for schemas, policy gates, memory CRUD/ranking, undo rollback, timeouts, and mock-LLM end-to-end loop tests).

10. EXECUTION PROTOCOL (PHASED IMPLEMENTATION)
Execute iteratively in verifiable milestones — do NOT try to dump the entire system in a single untested pass:
• Milestone 1 (Research & Scaffold): Inspect reference repos, verify licenses & Windows compatibility, create `docs/third_party_attributions.md` and `docs/architecture.md`, set up Python project structure, `.gitignore`, config schema, and structured debug logging.
• Milestone 2 (Synchronous Core + Memory): Implement `llm_gateway` (with mock provider for deterministic tests + OpenAI-compatible local adapter), synchronous `orchestrator` with explicit step timeouts, and SQLite personalization/memory store. Add pytest coverage and run tests.
• Milestone 3 (Safe Automation + HITL): Implement risk-tiered `policy_engine`, confirmation prompts, undo manifests, and initial Windows toolpacks (files, apps, safe PowerShell, browser). Run integration tests including safety-gate refusal tests.
• Milestone 4 (Resource Governor + Minimal UI): Implement the 6 resource profiles, foreground load monitor, emergency stop hotkey, and lightweight CLI/tray control panel.
• Milestone 5 (Evaluation Harness & Thesis Docs): Build the reproducible benchmark suite, run real tests on the local environment, record genuine measured numbers (never fabricate results), and polish `README.md` and `docs/thesis_evaluation.md`.

Stop briefly after completing each milestone to summarize:
1. What actually works and was verified (with exact commands & test results).
2. Known limitations or unresolved technical blockers.
3. Exact next milestone ready to execute.

ENGINEERING PRINCIPLES
• Do not sacrifice reliability for superficial visual effects.
• Do not sacrifice privacy for convenience.
• Do not sacrifice honesty to make progress appear impressive.
• Do not sacrifice the core thesis vision merely to finish quickly.
• When a technical limitation appears, investigate it, document it, and find the best legitimate solution.

PROJECT AHYONE-01 — BEGIN.
