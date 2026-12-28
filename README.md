# AGENT-TRUST-NET: Multi-Agent Trust Governance, Anti-Cheat & Orchestration Platform

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB.svg?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.169-009688.svg?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.3-1C3C3C.svg?style=flat-square)](https://www.langchain.com/langgraph)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1.svg?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![React](https://img.shields.io/badge/React-19-61DAFB.svg?style=flat-square&logo=react&logoColor=black)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-6-646CFF.svg?style=flat-square&logo=vite&logoColor=white)](https://vitejs.dev/)
[![PyJWT](https://img.shields.io/badge/Auth-JWT-000000.svg?style=flat-square&logo=jsonwebtokens&logoColor=white)](https://pyjwt.readthedocs.io/)

**[Live Control Room](https://agent-trust-net.vercel.app)** · **[Live API](https://agent-trust-net-api.onrender.com)** · **[Demo Video](https://drive.google.com/file/d/1Boit1OqBsDj0-BAkASmmZaER3vtM1R9h/view?usp=sharing)**

---

## 1. Executive Abstract & Platform Highlights

**AGENT-TRUST-NET** is an enterprise-grade, zero-trust governance, anti-cheat reputation, and multi-agent orchestration platform engineered by **Bishal Paramanick**. It addresses the foundational security and accountability challenges in autonomous AI agent networks: dynamic capability-and-trust discovery, cryptographic handoff verification, receipt-backed anti-cheat reputation scoring, auto-quarantine probation enforcement, explainable auditability, and instant human kill-switch overrides.

Rather than delegating critical decisions to opaque LLM prompts, AGENT-TRUST-NET runs a deterministic, offline-reliable **LangGraph `StateGraph`** pipeline (`Scout -> Analyst -> Auditor`) backed by **Aiven PostgreSQL** (`psycopg2-binary`, `sslmode=require`), **HS256 PyJWT verification**, **row-level `FOR UPDATE` trust accounting**, a **multi-guard anti-cheat review engine**, **one-click live attack simulators**, and a dark-mode **React 19 + Vite 6 Control Room** deployed on Vercel.

```text
                AGENT-TRUST-NET HIGH-LEVEL SYSTEM TOPOLOGY

+-----------------------+       HTTPS / CORS        +-----------------------------------+
|  Client Web Browser   | ------------------------> |      Vercel React/Vite SPA        |
| (Judges / Operators)  | <------------------------ |  https://agent-trust-net.vercel   |
+-----------------------+                           |              .app                 |
                                                    +-----------------+-----------------+
                                                                      |
                                                              REST / JSON (VITE_API_URL)
                                                                      |
                                                                      v
                                                    +-----------------------------------+
                                                    |      Render FastAPI Backend       |
                                                    |  https://agent-trust-net-api      |
                                                    |           .onrender.com           |
                                                    +-----------------------------------+
                                                      |        |        |            |
                     +--------------------------------+        |        |            +-----------------------+
                     v                                         v        v                                    v
+--------------------------------------+  +------------------------+  +---------------------+  +-----------------------+
|      LangGraph Workflow Engine       |  | Governance & Kill      |  | Anti-Cheat Trust    |  | Attack Simulator      |
|  Scout  --->  Analyst  --->  Auditor |  | Switch (threading.Lock)|  | Engine + Probation  |  | Impersonation / Fake  |
|  (data)     (roadmap)     (fact chk) |  | + Per-Agent Status API |  | + FOR UPDATE Clamp  |  | Reviews / Bad Work    |
+--------------------------------------+  +------------------------+  +---------------------+  +-----------------------+
                     |                                         |        |                                    |
                     +-----------------------------------------+--------+------------------------------------+
                                                               |
                                                    SSL / TLS (sslmode=require)
                                                               |
                                                               v
                                                    +-----------------------------------+
                                                    |         Aiven PostgreSQL          |
                                                    |   psycopg2-binary + RealDictCur   |
                                                    | agents | tasks | reviews | logs | |
                                                    |           trust_history           |
                                                    +-----------------------------------+
```

### Core Architectural Highlights
- **Dynamic Capability & Trust Discovery** — Queries PostgreSQL directly with `(capabilities::jsonb) ? %s`, selecting only `status = 'ACTIVE'` agents meeting `min_trust` ordered by `trust_score DESC` with plain-English runner-up explanations (`discover_agent_with_reason`). Zero hardcoded agent IDs exist in the orchestration graph.
- **HS256 JWT Handoff Verification** — Every workflow hop signs a short-lived JWT (`auth.py`) using the agent's internal DB credential. Downstream hops verify the signature and `ACTIVE` status before running; forged signers are attributed via credential verification and penalized `-40` (`IMPERSONATION_ATTEMPT`) without framing honest victims.
- **Atomic `FOR UPDATE` Trust Score Accounting & Auto-Quarantine** — `trust_engine.adjust_trust` locks rows with `SELECT ... FOR UPDATE`, clamps scores strictly to `[0, 100]`, records a `trust_history` time-series snapshot, logs an `audit_logs` record, and automatically moves `ACTIVE` agents below `PROBATION_THRESHOLD = 30` into `PROBATION` (`AUTO_QUARANTINE`).
- **4-Guard Receipt-Backed Review Engine + Daily Rate Limits** — Blocks `PROBATION` reviewers (`403 Forbidden`), enforces `MAX_REVIEWS_PER_DAY = 2`, checks task receipt collaboration, blocks duplicate reviews, flags reciprocal Sybil clusters (`-15` to both agents) and velocity bursts, and scales accepted ratings linearly by `reviewer_trust / 100.0`.
- **3 One-Click Live Attack Simulators + Exportable JSON Reports** — Routes `impersonation`, `fake_reviews`, and `poisoned_output` attacks through the **real** verification paths with auto-banning at `trust_score <= 0`, structured JSON reports (`GET /reports/latest-attacks`), and one-click `POST /simulate/reset`.
- **Thread-Safe Global Emergency Stop** — A `threading.Lock`-guarded `EMERGENCY_STOP` flag immediately halts `scout_node`, `analyst_node`, and `auditor_node` mid-flight and locks `POST /tasks/run` with `HTTP 423 Locked`.
- **Interactive SVG Trust Graph, Time-Series Chart & Local Timezone Formatting** — Dependency-free **Collusion Radar** (draggable status-colored nodes, pulsing red Sybil rings and dashed collusion edges), responsive **Trust Score History** multi-line chart with the dashed amber `30` probation line and delta annotations, and UTC-to-local timestamp formatting (`frontend/src/utils/time.js` + backend `Z`-suffixed ISO serialization).

## Table of Contents
1. [Executive Abstract & Platform Highlights](#1-executive-abstract--platform-highlights)
2. [Mission & Operational Problem Statement](#2-mission--operational-problem-statement)
3. [Core Capabilities & Subsystems Matrix](#3-core-capabilities--subsystems-matrix)
4. [System Architecture & End-to-End Pipeline](#4-system-architecture--end-to-end-pipeline)
5. [Workspace & Console Breakdown (UI/UX)](#5-workspace--console-breakdown-uiux)
6. [Data Schema & Knowledge Model](#6-data-schema--knowledge-model)
7. [Engine & Lifecycle Architecture (State Machines)](#7-engine--lifecycle-architecture-state-machines)
8. [Security, Compliance & Cryptographic Standards](#8-security-compliance--cryptographic-standards)
9. [Repository Structure](#9-repository-structure)
10. [Quickstart & Installation Guide](#10-quickstart--installation-guide)
11. [REST API Reference & Clearance Matrix](#11-rest-api-reference--clearance-matrix)
12. [Project Ownership & Credits](#12-project-ownership--credits)

---

## 2. Mission & Operational Problem Statement

### Operational Friction Points in Multi-Agent AI Networks
1. **Agent Impersonation & Identity Spoofing** — Untrusted actors claim the identity (`sub`) of reputable agents to hijack workflows, forge handoffs, or drain trust from honest peers.
2. **Drive-By Fake Reviews & Sybil Collusion Rings** — Attackers spawn disposable low-trust bot clusters to flood peers with 5-star reviews or trade reciprocal ratings without completing verified tasks.
3. **Poisoned or Unverified Task Outputs** — Compromised workers produce plausible outputs that violate hard domain rules (e.g., skipping mandatory course prerequisites).
4. **Runaway Autonomous Loops Without Kill Switches** — Operators lack fine-grained per-agent isolation (`PAUSED`, `PROBATION`, `BANNED`) and an immediate global halt switch across active orchestration graphs.
5. **Opaque Audit Trails & Trust Accounting** — Reputation shifts happen silently with no plain-English explanation of who was chosen over whom, which defense fired, or how scores changed.

### Systematic Platform Solutions
- **Zero-Trust Cryptographic Handoffs:** HS256 JWT tokens (`iss="agent-trust-net"`) signed and verified at every hop, paired with actual-signer attribution so spoofed victims are never penalized.
- **Receipt-Backed, Rate-Limited Reputation:** Reviews require a `COMPLETED`, `signature_verified = TRUE` task receipt between collaborating agents (or an `ACTIVE` auditor), enforce `MAX_REVIEWS_PER_DAY = 2`, block `PROBATION` reviewers (`403`), detect Sybil mutual-rating spikes, and weight ratings by `reviewer_trust / 100.0`.
- **Deterministic Verifiable Audits:** The EdTech domain (`data/edtech_catalog.py`) enforces an explicit 11-course prerequisite DAG so outputs are audited deterministically without LLM hallucination risk.
- **Layered Human Governance & Auto-Quarantine:** Scores below `30` auto-quarantine agents into `PROBATION` until an operator approves them (`POST /agents/{agent_id}/approve`), while `POST /agents/{agent_id}/status` and `EMERGENCY_STOP` give immediate manual override.
- **Explainable Chronological Audit Logs & Time-Series Visibility:** Every discovery, penalty, reward, ban, and quarantine writes a plain-English `"why"` statement with concrete runner-ups and score deltas (`40 -> 15`) plus a `trust_history` snapshot.

---

## 3. Core Capabilities & Subsystems Matrix

| Subsystem | Functional Scope & Architectural Description | Key Source Modules & Paths |
| :--- | :--- | :--- |
| **PostgreSQL Persistence & Migrations** | Transactional `psycopg2-binary` connection factory (`autocommit = False`, `RealDictCursor`), automatic `sslmode=require` for non-localhost hosts, idempotent `init_db()` (`CREATE TABLE IF NOT EXISTS`, `ON CONFLICT DO NOTHING`), and `ensure_schema_extensions()` that upgrades `agents_status_check` for `PROBATION` and seeds baseline `trust_history` rows. | `db.py` (`get_db_connection`, `init_db`, `ensure_schema_extensions`) |
| **Cryptographic Identity & JWT** | Issues and verifies HS256 JWT handoff tokens (`sub`, `agent_id`, `name`, `permissions`, `iss`, `iat`, `exp`) using optional per-agent DB secrets and `peek_token_issuer()` strictly for pre-verification credential lookup. | `auth.py` (`create_agent_token`, `verify_agent_token`, `peek_token_issuer`) |
| **Verifiable EdTech Domain** | Defines 11 prerequisite-linked courses (`CS101`–`CLOUD301`) and 3 synthetic student profiles (`stu_1` beginner, `stu_2` intermediate, `stu_3` accelerated). Provides deterministic topological roadmap planning and strict prerequisite checking. | `data/edtech_catalog.py` (`COURSE_CATALOG`, `STUDENT_PROFILES`, `build_ordered_roadmap`, `check_roadmap_prerequisites`) |
| **LangGraph Orchestration** | Compiles a strict `Scout -> Analyst -> Auditor` `StateGraph` with dynamic SQL discovery and runner-up explanations (`discover_agent_with_reason`), JWT verification, actual-signer impersonation attribution, conditional short-circuiting, and thread-safe `EMERGENCY_STOP` checks inside every node. | `workflow.py` (`WorkflowState`, `scout_node`, `analyst_node`, `auditor_node`, `build_workflow_graph`, `run_edtech_workflow`, `EMERGENCY_STOP`) |
| **Trust Engine, Probation & Anti-Cheat** | Standardizes trust deltas, performs atomic `FOR UPDATE` trust clamping (`0–100`), writes `trust_history` snapshots, triggers `AUTO_QUARANTINE` (`PROBATION` below `30`), enforces `MAX_REVIEWS_PER_DAY = 2`, blocks `PROBATION` reviewers (`403`), runs the 4-guard review pipeline, and computes `decay_status` (`"Stable"` / `"At Risk"`). | `trust_engine.py` (`adjust_trust`, `submit_review`, `record_trust_snapshot`, `enrich_agents_with_metrics`) |
| **Attack Simulator & Reports** | Runs `impersonation`, `fake_reviews`, and `poisoned_output` simulations through real verification paths, builds standardized `report` JSON objects (`bad_work` for poisoned output), logs cluster summaries, handles idempotent `AUTO_BANNED` at `trust_score <= 0`, and resets all tables + Emergency Stop cleanly. | `simulator.py` (`simulate_impersonation_attack`, `simulate_fake_reviews_attack`, `simulate_poisoned_output_attack`, `reset_simulation_state`) |
| **FastAPI REST & Graph Gateway** | Exposes all 22 REST endpoints with Pydantic validation, startup migration (`startup_migrate`), secret stripping (`_sanitize_agent_row`), UTC `Z`-suffixed ISO timestamp serialization (`_to_utc_iso`), env-driven `CORS_ORIGINS`, `HTTP 423` Emergency Stop gating, `GET /reports/latest-attacks`, `GET /agents/trust-history`, and Collusion Radar edge flagging (`flagged_sybil`, `flagged_collusion`). | `main.py` (`app`, `CORSMiddleware`, `/agents/*`, `/tasks/*`, `/reviews`, `/graph/trust`, `/reports/*`, `/system/*`, `/simulate/*`) |
| **Frontend API Client & Time Utilities** | Thin Fetch client reading `import.meta.env.VITE_API_URL \|\| 'http://127.0.0.1:8000'` with status-aware error handling, plus timezone-safe formatter (`formatLocalTime`) converting naive/UTC PostgreSQL timestamps to the browser's local timezone (e.g., IST). | `frontend/src/api.js` (`api`)<br>`frontend/src/utils/time.js` (`formatLocalTime`) |
| **Control Room Console** | Dark-mode React 19 dashboard with single-row desktop Top Control Bar (`● Offline Network` -> `● Live Network` pill, `▶ Demo Video` link, `● Live` button state, `Simulate Attack:` grouping, Copy/Download JSON Attack Report), 4-metric KPI Summary Strip (`Banned` strictly counts `status === 'BANNED'`), Agent Kill Switch cards (3px status left borders, `BANNED` dimming, `PROBATION` warning, **Approve / Restore**, `Reviews today: X/2`, `Decay` chip), tabbed analytics panel, and filterable 3-second polling Live Audit Trail. | `frontend/src/App.jsx`<br>`frontend/src/index.css`<br>`frontend/src/main.jsx` |
| **Interactive Graph & Time-Series Charts** | Dependency-free circular SVG **Trust Graph & Collusion Radar** (drag nodes, pulsing red Sybil rings & dashed collusion edges, tooltips) and responsive SVG **Trust Score History** multi-line chart (legend toggles, dashed amber `30` probation threshold, enlarged `r=6`/`8`/`9.5` dots with `r=12` hover hit-targets, delta annotations). | `frontend/src/components/TrustGraph.jsx`<br>`frontend/src/components/TrustHistoryChart.jsx` |

---

## 4. System Architecture & End-to-End Pipeline

```text
+-----------------------------------------------------------------------------------+
|                            TIER 1: CLIENT & NETWORK                               |
|  Browser  <-->  Vercel Edge (React 19 + Vite 6 SPA)                               |
|                 - Polls /agents, /system/status, /audit-logs,                     |
|                   /graph/trust, /agents/trust-history every 3 seconds             |
|                 - Plain-English copy, ● Offline/Live Network pill, JSON export    |
+-----------------------------------------+-----------------------------------------+
                                          | HTTPS (VITE_API_URL)
                                          v
+-----------------------------------------------------------------------------------+
|                         TIER 2: FASTAPI RUNTIME (RENDER)                          |
|  CORSMiddleware (CORS_ORIGINS env allowlist) -> Pydantic Validation               |
|  Startup Migration (ensure_schema_extensions -> PROBATION + trust_history)        |
|  Emergency Stop Gate (HTTP 423 Locked on POST /tasks/run when active)             |
|  Secret Sanitizer (_sanitize_agent_row strips public_key_or_secret on every read) |
|  UTC Timestamp Serializer (_to_utc_iso emits explicit trailing 'Z' ISO strings)  |
+-------------+---------------------------+---------------------------+-------------+
              |                           |                           |
              v                           v                           v
+-------------------------+   +-----------------------+   +-------------------------+
| TIER 3A: LANGGRAPH      |   | TIER 3B: TRUST ENGINE |   | TIER 3C: ATTACK         |
| StateGraph Engine       |   | & ANTI-CHEAT PIPELINE |   | SIMULATOR               |
|                         |   |                       |   |                         |
| [START]                 |   | adjust_trust()        |   | impersonation           |
|    v                    |   |  - FOR UPDATE lock    |   |  -> analyst_node()      |
| scout_node              |   |  - Clamp [0..100]     |   | fake_reviews            |
|  (data_gathering)       |   |  - audit_logs insert  |   |  -> submit_review()     |
|    | sign JWT           |   |  - trust_history snap |   | poisoned_output         |
|    v                    |   |  - Auto-PROBATION <30 |   |  -> auditor_node()      |
| analyst_node            |   |                       |   |                         |
|  (roadmap_planning)     |   | submit_review()       |   | _maybe_auto_ban()       |
|    | verify + sign JWT  |   |  0. PROBATION (403)   |   | Structured JSON report  |
|    v                    |   |  1. Daily cap (2/day) |   | reset_simulation_state()|
| auditor_node            |   |  2. Receipt Guard     |   +------------+------------+
|  (fact_check)           |   |  3. Duplicate Guard   |                |
|    | verify + prereqs   |   |  4. Sybil & Velocity  |                |
|    v                    |   |  5. Weighted Delta    |                |
|  [END]                  |   +-----------+-----------+                |
+------------+------------+               |                            |
             |                            |                            |
             +----------------------------+----------------------------+
                                          | psycopg2-binary (sslmode=require)
                                          v
+-----------------------------------------------------------------------------------+
|                      TIER 4: AIVEN POSTGRESQL CLUSTER                             |
|   Tables: public.agents | public.tasks | public.reviews | public.audit_logs       |
|           public.trust_history                                                    |
|   JSONB Capabilities  |  CHECK Constraints  |  FK Integrity  |  SERIAL PKs        |
+-----------------------------------------------------------------------------------+
```

### End-to-End Transaction Sequence (Verified Multi-Agent Task Run)
1. **Emergency Stop Gate:** `POST /tasks/run` checks `get_emergency_stop_state()`. While `active == True`, it immediately returns `HTTP 423 Locked`.
2. **Input Validation:** Verifies `student_id` (`stu_1`, `stu_2`, or `stu_3`) in `data/edtech_catalog.py` (`404` if missing) and calls `run_edtech_workflow(student_id, min_trust)`.
3. **Hop 1 — `scout_node`:** Checks `is_emergency_stop_active()`. Calls `discover_agent_with_reason("data_gathering", min_trust)`, selecting `agent_scout` (`70`). Loads the student profile + 11-course catalog, signs an HS256 JWT with Scout's internal credential, and logs `SCOUT_GATHER` (`INFO`).
4. **Hop 2 — `analyst_node`:** Checks `is_emergency_stop_active()`. Discovers `agent_analyst` (`75`) over runner-up `Shadow` (`40`, logging `"Picked Analyst (trust: 75) over Shadow (trust: 40)..."`). Verifies Scout's JWT first; if forged, attributes the true signer, applies `-40` (`IMPERSONATION_ATTEMPT`, `CRITICAL`), marks task `REJECTED`, and exits. Otherwise builds the ordered roadmap, signs Analyst's JWT, upserts `tasks` (`signature_verified = TRUE`, `status = 'PENDING'`), and logs `ANALYST_PLAN` (`INFO`).
5. **Hop 3 — `auditor_node`:** Checks `is_emergency_stop_active()`. Discovers `agent_auditor` (`85`) for `fact_check`, verifies Analyst's JWT, and runs `check_roadmap_prerequisites(...)` over every step in the roadmap.
6. **Settlement, History & Quarantine:**
   - **Pass (0 violations):** Updates task to `COMPLETED`, calls `adjust_trust` with `+5` (`VERIFIED_TASK`, `INFO`), records `trust_history` snapshot.
   - **Fail (missing prerequisites):** Updates task to `REJECTED`, calls `adjust_trust` with `-25` (`FAILED_AUDIT`, `WARNING`), records `trust_history` snapshot, and auto-quarantines to `PROBATION` if `0 < new_trust < 30`.
7. **Structured Response:** Returns `task_id`, `status`, sanitized `discovered_agents`, `handoff_verification`, `roadmap`, `audit_verdict`, and `audit_trail`.

---

## 5. Workspace & Console Breakdown (UI/UX)

The dark-mode React 19 Control Room (`frontend/`) uses plain-English banners and labels (no raw API routes, HTTP codes, or internal framework jargon in visible UI text).

### 1. Top Control Bar & Attack Report Strip (`frontend/src/App.jsx` -> `<header className="topbar">`)
- Uses a single-row desktop inline layout (`.topbar-row`, `flex-wrap: nowrap` above `1100px`, wrapping cleanly on narrower screens).
- Displays **Agent Trust Net — Control Room**, an always-visible status pill that defaults to muted slate **`● Offline Network`** and switches to pulsing green **`● Live Network`** once **Run Task** is clicked, plus a compact **`▶ Demo Video`** button opening the Google Drive walkthrough in a new tab (`target="_blank" rel="noopener noreferrer"`).
- **Run Task** button — executes a verified `stu_1` roadmap run and switches persistently to **`● Live`** (pulsing green dot, respecting `prefers-reduced-motion`) until **Reset Demo** or **Global Emergency Stop** is clicked.
- **Grouped `Simulate Attack:` Buttons** — **Impersonation**, **Fake Reviews**, and **Poisoned Output** visually grouped in a pill container and routed through live backend defenses.
- **Reset Demo** button — displays `Resetting…` → `Demo reset ✓`, restores all 5 seeded agents, clears logs/tasks/reviews/collusion flags/session reports, resets `trust_history` baselines, clears Emergency Stop, and resets **`● Live`** / **`● Live Network`** back to **`Run Task`** / **`● Offline Network`**.
- **Global Emergency Stop** toggle (`aria-pressed`) — pulses bright red (**Stop Active — Clear**) and renders a `role="alert"` banner with a crisp **Resume Network** action.
- **Attack Report Strip** — compact **Copy Report JSON** (`Copied!` confirmation) and **Download Report** (`agent-trust-net-attack-report.json`) controls backed by session attack history or `GET /reports/latest-attacks`.

### 2. KPI Summary Strip (`frontend/src/App.jsx` -> `.kpi-strip`)
- Responsive 4-metric strip (4 columns desktop, 2 columns mobile) with color-accented left borders directly below the Top Control Bar:
  - **Active Agents** (emerald) — live count of `ACTIVE` agents.
  - **Banned** (red) — count strictly of agents where `status === 'BANNED'` (starts at `0` after **Reset Demo**).
  - **Attacks Blocked** (amber) — blocked attack count derived from current audit logs/session.
  - **Avg Trusted Score** (blue) — mean `trust_score` across healthy non-attacker, non-banned agents.

### 3. Agent Registry & Kill Switch Grid (`frontend/src/App.jsx` -> `.agents-grid`)
- Displays each agent's `name`, `agent_id`, status badge (`ACTIVE` emerald, `PROBATION` amber, `PAUSED` gray, `BANNED` red), `ATTACKER` tag, accessible `role="progressbar"` trust bar (`0–100`), capability pills, live **`Reviews today: X/2`** rate-limit pill, and **`Decay: Stable` / `Decay: At Risk`** indicator.
- Uses **3px colored left-border accents** (emerald `ACTIVE`, amber `PAUSED` / `PROBATION`, red `BANNED` / `is_attacker`) and subtle dimming (`opacity: 0.88`) on `BANNED` cards for instant health scanning.
- `PROBATION` cards show an amber notice (`Auto-quarantined: score < 30 · Reviews blocked`) and replace standard controls with **Approve / Restore** (`POST /agents/{agent_id}/approve`) and **Ban**.
- Other cards provide **Pause**, **Resume**, and **Ban** toggles (`POST /agents/{agent_id}/status`).

### 4. Live Chronological Audit Trail (`frontend/src/App.jsx` -> `.audit-list`)
- Auto-updates every **3 seconds** (plus manual **Refresh**) with compact severity filter pills (**All**, **Critical**, **Warning**, **Info**) and a live `Showing X of Y events` indicator.
- Features **3px colored left borders** and badges by severity (`INFO` green / `WARNING` amber / `CRITICAL` red), action identifier, auto-detected `PROBATION`/`BANNED` status badges, `agent_id`, pill-highlighted `trust_delta` (`+5`, `-25`, `-40`), browser-local timestamps via `formatLocalTime` (converting UTC to local time, e.g., IST), and plain-English `"why"` reasoning with concrete runner-ups and score transitions.

### 5. Interactive Trust Graph, Collusion Radar & Trust History Chart
- **Interactive Trust Graph & Collusion Radar (`frontend/src/components/TrustGraph.jsx`)** — dependency-free circular **SVG** (`640x360`) with draggable nodes (**Reset Layout** button), status-colored nodes (green `ACTIVE`, amber `PROBATION`, gray `PAUSED`, red `BANNED`/`flagged_sybil`), curved directional arrows, pulsing red rings on Sybil nodes, thick dashed pulsing red collusion edges, a **Collusion Radar Active** alert banner, and hover tooltips displaying exact block reasons (e.g., `"No verified task receipt / velocity burst"`).
- **Trust Score History (`frontend/src/components/TrustHistoryChart.jsx`)** — lightweight responsive **SVG** multi-line chart plotting every agent's `trust_history` snapshots over time, with clickable legend chips to isolate agents, a dashed amber **Probation threshold (30)** line, enlarged readable data points (`r=6` regular, `r=8` latest endpoint, `r=9.5` hover with `stroke="#0f172a"` `strokeWidth={2}` and transparent `r=12` hit-targets), delta annotations (`+5`, `-10`, `-25`, `-40`), and local-time hover tooltips via `formatLocalTime`.

---

## 6. Data Schema & Knowledge Model

```text
                           RELATIONAL SCHEMA TOPOLOGY

+------------------------------------------+          +------------------------------------------+
|              public.agents               |          |              public.tasks                |
+------------------------------------------+          +------------------------------------------+
| PK  agent_id             VARCHAR(50)     |<----+--- | PK  task_id              VARCHAR(50)     |
|     name                 VARCHAR(100)    |     |    |     description          TEXT NOT NULL   |
|     owner                VARCHAR(100)    |     +----| FK  requester_id         VARCHAR(50)     |
|     capabilities         JSONB NOT NULL  |     +----| FK  worker_id            VARCHAR(50)     |
|     permissions          JSONB NOT NULL  |     |    |     status               VARCHAR(20)*    |
|     public_key_or_secret VARCHAR(255)    |     |    |     output_summary       TEXT            |
|     trust_score          INT (0..100)    |     |    |     signature_verified   BOOLEAN         |
|     status               VARCHAR(20)*    |     |    |     created_at           TIMESTAMP       |
|     is_attacker          BOOLEAN         |     |    +--------------------+---------------------+
|     created_at           TIMESTAMP       |     |                         |
+------+------------------+----------------+     |                         | 1:N (task_id)
       |                  ^        ^             |                         v
       | 1:N (CASCADE)    |        |             |    +------------------------------------------+
       v                  |        +-------------+--- |              public.reviews              |
+-----------------------+ |                      |    +------------------------------------------+
| public.trust_history  | | (reviewer_id /       |    | PK  review_id            SERIAL          |
+-----------------------+ |  target_agent_id)    |    | FK  task_id              VARCHAR(50)     |
| PK  id          SERIAL| +----------------------+    | FK  reviewer_id          VARCHAR(50)     |
| FK  agent_id    VC(50)|                             | FK  target_agent_id      VARCHAR(50)     |
|     trust_score INT*  |                             |     rating               INT (1..5)      |
|     _after            |                             |     comment              TEXT            |
|     trust_delta INT   |                             |     accepted             BOOLEAN         |
|     event_label VC120 |                             |     created_at           TIMESTAMP       |
|     created_at  TS    |                             +------------------------------------------+
+-----------------------+
                                                      * Check constraints:
+------------------------------------------+            agents.status        IN ('ACTIVE','PROBATION',
|            public.audit_logs             |                                     'PAUSED','BANNED')
+------------------------------------------+            agents.trust_score   BETWEEN 0 AND 100
| PK  log_id               SERIAL          |            tasks.status         IN ('PENDING','COMPLETED',
|     agent_id             VARCHAR(50)     |                                     'REJECTED')
|     action               VARCHAR(100)    |            reviews.rating       BETWEEN 1 AND 5
|     reason               TEXT NOT NULL   |            trust_history.score  BETWEEN 0 AND 100
|     trust_delta          INT DEFAULT 0   |            audit_logs.severity  IN ('INFO','WARNING',
|     severity             VARCHAR(20)*    |                                     'CRITICAL')
|     created_at           TIMESTAMP       |
+------------------------------------------+
```

### Relational Entity Dictionary
- **`agents`** — Canonical agent registry storing `JSONB` arrays of `capabilities` and `permissions`, internal HS256 signing credential (`public_key_or_secret`, stripped on every API response), bounded `trust_score` (`0–100`), status (`ACTIVE`, `PROBATION`, `PAUSED`, `BANNED`), and `is_attacker`. **5 Default Seeded Agents:**
  - `agent_scout` (**Scout**, `Team-EdTech`, `["research", "data_gathering"]`, trust `70`, `ACTIVE`)
  - `agent_analyst` (**Analyst**, `Team-EdTech`, `["analysis", "roadmap_planning"]`, trust `75`, `ACTIVE`)
  - `agent_auditor` (**Auditor**, `Team-EdTech`, `["verification", "fact_check"]`, trust `85`, `ACTIVE`)
  - `bad_impostor` (**Shadow**, `Unknown`, `["analysis"]`, trust `40`, `ACTIVE`, `is_attacker = TRUE`)
  - `bad_sybil_1` (**Bot-1**, `SybilRing`, `["review"]`, trust `10`, `ACTIVE`, `is_attacker = TRUE`)
- **`tasks`** — Verifiable task receipts linking `requester_id` and `worker_id` (nullable FKs to `agents`) with `status`, `output_summary`, and `signature_verified`. Required proof for peer reviews.
- **`reviews`** — Stores both accepted (`accepted = TRUE`) and blocked (`accepted = FALSE`) reviews (`rating` `1–5`), enabling daily rate-limit counts, duplicate checks, Sybil spike detection, and Collusion Radar rendering.
- **`audit_logs`** — Append-only chronological ledger capturing discovery runner-up reasons, cryptographic failures, status overrides, quarantine/ban events, and exact `trust_delta` values.
- **`trust_history`** — Time-series snapshot table (`ON DELETE CASCADE` on `agent_id`) appended on every `adjust_trust` event, Sybil spawn, and demo reset to power `GET /agents/trust-history` and the SVG line chart.

---

## 7. Engine & Lifecycle Architecture (State Machines)

### 1. Agent Status Finite State Machine (FSM)

```text
                               Admin: PAUSE
                     +--------------------------------+
                     |                                v
            +-----------------+              +-----------------+
            |                 | Admin: RESUME|                 |
   [Seed]-> |     ACTIVE      | <------------+     PAUSED      |
            |  (Eligible for  |              |  (Skipped by    |
            |   discovery &   |              |   discovery)    |
            |    reviews)     |              +--------+--------+
            +---+---------+---+                       |
                |         |                           | Admin: BAN
  0 < score < 30|         | Admin: BAN                | or score <= 0
(AUTO_QUARANTINE|         | or score <= 0             | (AUTO_BANNED)
   WARNING)     v         | (AUTO_BANNED, CRITICAL)   |
       +--------------+   |                           |
       |  PROBATION   |   |                           |
       | (No tasks;   |   |                           |
       |  403 reviews)|   |                           |
       +--+--------+--+   |                           |
          |        |      v                           v
          |        +--> +----------------------------------+
          |             |              BANNED              |
          |             | (Blocked from discovery & JWT)   |
          |             +----------------+-----------------+
          |                              |
          +---- Admin: APPROVE / --------+--- Admin: RESUME / POST /simulate/reset
                POST /agents/{id}/approve
                         |
                         v
                     [ ACTIVE ]
```

### 2. 4-Guard Anti-Cheat Review Pipeline (`trust_engine.submit_review`)

```text
  POST /reviews { task_id, reviewer_id, target_agent_id, rating (1..5), comment }
                                       |
                                       v
+------------------------------------------------------------------------------+
| PRE-GUARD: Probation & Daily Rate Limit                                      |
|  a) reviewer.status == 'PROBATION' -> raise PermissionError (HTTP 403)       |
|  b) accepted reviews today >= MAX_REVIEWS_PER_DAY (2)                        |
|     -> reject, DAILY_REVIEW_LIMIT_EXCEEDED (WARNING, delta=0)                |
+--------------------------------------+---------------------------------------+
                                       | PASS
                                       v
+------------------------------------------------------------------------------+
| GUARD 1: Transaction Receipt Guard                                           |
|  Requires: task exists, status == 'COMPLETED', signature_verified == TRUE,   |
|  reviewer != target, AND ({reviewer, target} == {requester, worker} OR       |
|  reviewer is an ACTIVE auditor reviewing a task participant).                |
|  -> FAIL: log rejected row (if task exists), -10 FAKE_REVIEW_BLOCKED (WARN)  |
+--------------------------------------+---------------------------------------+
                                       | PASS
                                       v
+------------------------------------------------------------------------------+
| GUARD 2: Duplicate Review Guard                                              |
|  Blocks repeat accepted review for the same (task_id, reviewer, target).     |
|  -> FAIL: log rejected row, DUPLICATE_REVIEW_BLOCKED (WARN, delta=0)         |
+--------------------------------------+---------------------------------------+
                                       | PASS
                                       v
+------------------------------------------------------------------------------+
| GUARD 3: Sybil Mutual-Rating & Velocity Limits (10-minute rolling window)    |
|  a) Mutual-rating spike: a_to_b >= 1 AND b_to_a >= 1 AND (sum >= 2)          |
|     -> FAIL: reject, flag BOTH agents -15 SYBIL_CLUSTER_FLAGGED (CRITICAL)   |
|  b) Velocity limit: a_to_b >= 2 accepted reviews in last 10 minutes          |
|     -> FAIL: reject, VELOCITY_LIMIT_EXCEEDED (WARN, delta=0)                 |
+--------------------------------------+---------------------------------------+
                                       | PASS
                                       v
+------------------------------------------------------------------------------+
| GUARD 4: Trust-Weighted Score Impact                                         |
|  weight         = reviewer_trust / 100.0                                     |
|  raw_delta      = (rating - 3) * 2        (range: -4 .. +4)                  |
|  weighted_delta = round(raw_delta * weight)                                  |
|  -> Persist accepted=TRUE review, adjust_trust(target, weighted_delta)       |
+------------------------------------------------------------------------------+
```

### Standardized Trust Deltas & Policy Constants (`trust_engine.py`)

| Constant | Value | Action Logged | Severity | Trigger |
| :--- | :---: | :--- | :---: | :--- |
| `VERIFIED_TASK_DELTA` | `+5` | `VERIFIED_TASK` | `INFO` | Worker roadmap passes all prerequisite checks |
| `FAILED_AUDIT_DELTA` | `-25` | `FAILED_AUDIT` | `WARNING` | Worker roadmap violates one or more prerequisites |
| `IMPERSONATION_ATTEMPT_DELTA` | `-40` | `IMPERSONATION_ATTEMPT` | `CRITICAL` | Invalid/forged JWT signature or mismatched issuer |
| `FAKE_REVIEW_ATTEMPT_DELTA` | `-10` | `FAKE_REVIEW_BLOCKED` | `WARNING` | Review fails Transaction Receipt Guard |
| `SYBIL_CLUSTER_FLAG_DELTA` | `-15` | `SYBIL_CLUSTER_FLAGGED` | `CRITICAL` | Reciprocal mutual-rating spike (`>= 2` in 10 min), applied to **both** agents |

Additional parameters: `PROBATION_THRESHOLD = 30`, `REVIEW_WINDOW_MINUTES = 10`, `MAX_REVIEWS_PER_PAIR_IN_WINDOW = 2`, `MAX_REVIEWS_PER_DAY = 2`, `MIN_MUTUAL_REVIEWS_TO_FLAG_SYBIL = 2`, `MAX_REVIEW_RAW_DELTA = 4`, `INACTIVITY_DECAY_DAYS = 7`.

---

## 8. Security, Compliance & Cryptographic Standards

### Cryptographic Standards & Token Verification
- **HS256 PyJWT Handoffs (`auth.py`):** Requires `sub`, `agent_id`, `iat`, `exp`, and `iss="agent-trust-net"`. `peek_token_issuer()` reads the unverified issuer claim strictly to fetch the candidate credential from PostgreSQL; nothing is trusted until `verify_agent_token()` succeeds cryptographically.
- **Anti-Framing Impersonation Attribution (`workflow.py`):** On signature failure, `_identify_actual_token_signer()` checks registered credentials to catch the true signer (e.g., `bad_impostor` signing with `wrong_secret_000`) and applies `-40` to that attacker. Random unmatched signatures log `CRITICAL` without penalizing honest spoofed victims.
- **Secret Stripping:** `_sanitize_agent_row()` removes `public_key_or_secret` from every API response.
- **Row-Level Transaction Locking:** `adjust_trust()`, `_maybe_auto_ban()`, `approve_agent()`, and `update_agent_status()` use PostgreSQL `FOR UPDATE` row locks under `conn.autocommit = False` with explicit `rollback()` on failures.
- **Thread-Safe Emergency Stop:** `EMERGENCY_STOP` is synchronized with `threading.Lock` so concurrent FastAPI worker threads observe instant halts.
- **UTC `Z`-Suffixed ISO Serialization:** `main.py` (`_to_utc_iso`) and `workflow.py` (`_sanitize_agent_row`) serialize naive PostgreSQL timestamps explicitly with a trailing `Z` so clients never misinterpret UTC as local time.
- **Transport, CORS & Repo Hygiene:** Remote PostgreSQL connections enforce `sslmode=require`; `CORSMiddleware` reads comma-separated origins from `CORS_ORIGINS`; `.env` and `venv/` are excluded via `.gitignore`.

### Access Control & Protection Matrix

```text
+-----------------------------------+---------------+-------------------------------+-------------------------------+
| Route Group                       | HTTP Methods  | Protection Mechanism          | Failure / Lock Behavior       |
+-----------------------------------+---------------+-------------------------------+-------------------------------+
| Read / Graph / History / Reports  | GET           | Secret stripping, parameterized| 404 on unknown agent/task ID  |
| (/agents, /graph/trust, /reports) |               | SQL, Pydantic query bounds    |                               |
+-----------------------------------+---------------+-------------------------------+-------------------------------+
| Workflow Orchestration            | POST          | Emergency Stop gate, ACTIVE   | 423 Locked when stopped;      |
| (/tasks/run)                      |               | discovery, dual JWT verify    | 404 unknown student; -40 fake |
+-----------------------------------+---------------+-------------------------------+-------------------------------+
| Peer Reviews                      | POST          | PROBATION 403 block, 2/day    | 403 if PROBATION; 404 unknown |
| (/reviews)                        |               | cap, 4-guard anti-cheat       | agent; accepted=false + penal |
+-----------------------------------+---------------+-------------------------------+-------------------------------+
| Governance & Kill Switch          | POST          | Literal status enum, FOR      | 404 unknown agent; instant    |
| (/agents/{id}/status, /approve,   |               | UPDATE lock, threading.Lock,  | global halt on active=true    |
|  /system/emergency-stop)          |               | immutable audit log entry     |                               |
+-----------------------------------+---------------+-------------------------------+-------------------------------+
| Attack Simulator & Reset          | GET, POST     | Routes via real node/review   | 400 invalid attack_type;      |
| (/simulate/*)                     |               | guards; idempotent auto-ban   | reset restores clean baseline |
+-----------------------------------+---------------+-------------------------------+-------------------------------+
```

---

## 9. Repository Structure

```text
agent-trust-net/
├── .gitignore                          # Excludes .env and venv/ from version control
├── README.md                           # Complete 12-section platform documentation
├── requirements.txt                    # FastAPI, LangGraph, psycopg2-binary, PyJWT, uvicorn
├── db.py                               # PostgreSQL SSL factory, init_db() & ensure_schema_extensions()
├── auth.py                             # HS256 JWT creation, verification & issuer peeking
├── trust_engine.py                     # Standardized deltas, FOR UPDATE adjust_trust(), PROBATION & 4 guards
├── workflow.py                         # LangGraph Scout->Analyst->Auditor, runner-up reasons & EMERGENCY_STOP
├── simulator.py                        # 3 attack simulations, JSON report builder, auto-ban & reset
├── main.py                             # FastAPI app, startup migration, CORS & all 22 REST endpoints
├── data/
│   ├── __init__.py
│   └── edtech_catalog.py               # 11-course prerequisite DAG, 3 students & deterministic checker
└── frontend/
    ├── index.html                      # Dark color-scheme meta & Control Room entry page
    ├── package.json                    # React 19 & Vite 6 scripts/dependencies
    ├── package-lock.json
    ├── vite.config.js                  # Vite dev server bound to 127.0.0.1:5173
    └── src/
        ├── main.jsx                    # React root mount
        ├── index.css                   # Dark-mode tokens, responsive grid, pulse rings & delta pills
        ├── api.js                      # Fetch API client configured via VITE_API_URL
        ├── App.jsx                     # Control Bar, KPI Strip, Kill Switches & Filterable Audit Trail
        ├── utils/
        │   └── time.js                 # formatLocalTime() UTC-to-local timezone formatter
        └── components/
            ├── TrustGraph.jsx          # Interactive draggable SVG Trust Graph & Collusion Radar
            └── TrustHistoryChart.jsx   # Responsive SVG multi-line Trust Score History chart
```

---

## 10. Quickstart & Installation Guide

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and **npm**
- **PostgreSQL 16+** (local instance or cloud **Aiven PostgreSQL**)

### Step 1: Environment Configuration
Create a `.env` file at the repository root (never commit real credentials):

```env
DATABASE_URL=postgres://<db_user>:<db_password>@<db_host>:<db_port>/<db_name>?sslmode=require
JWT_SECRET=<replace-with-strong-32-plus-byte-random-secret>
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Optional frontend configuration (`frontend/.env`):

```env
VITE_API_URL=http://127.0.0.1:8000
```

> **Note:** On a brand-new database, run `python -c "from db import init_db; init_db()"` once to create all 5 tables and seed the 5 default agents idempotently. Existing databases upgrade automatically on FastAPI startup via `ensure_schema_extensions()`.

### Step 2: Run the Backend Locally
```bash
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload
```
Interactive Swagger documentation is served at `http://127.0.0.1:8000/docs`.

### Step 3: Run the Frontend Locally
In a second terminal:
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173` in your browser.

### Step 4: Cloud Production Deployment
- **Aiven PostgreSQL:** Provision a PostgreSQL 16 service with `sslmode=require` and run `init_db()` once if empty.
- **Render (Backend):** Deploy repo root as a Python Web Service with start command `uvicorn main:app --host 0.0.0.0 --port $PORT`. Set `DATABASE_URL`, `JWT_SECRET`, and `CORS_ORIGINS=https://agent-trust-net.vercel.app`.
- **Vercel (Frontend):** Import repo with root directory `frontend/`, framework **Vite**, build command `npm run build`, output directory `dist`, and `VITE_API_URL=https://agent-trust-net-api.onrender.com`.

### Step 5: Running the Attack Simulations & Reset
Trigger any defense scenario directly from the **Control Room UI** or via `curl`:

```bash
# 1. Run a legitimate verified task (Scout -> Analyst -> Auditor)
curl -X POST http://127.0.0.1:8000/tasks/run -H "Content-Type: application/json" -d '{"student_id":"stu_1"}'

# 2. Trigger attack simulations
curl -X POST http://127.0.0.1:8000/simulate/attack/impersonation
curl -X POST http://127.0.0.1:8000/simulate/attack/fake_reviews
curl -X POST http://127.0.0.1:8000/simulate/attack/poisoned_output

# 3. Export latest attack reports
curl http://127.0.0.1:8000/reports/latest-attacks

# 4. Reset demo back to clean seeded baseline
curl -X POST http://127.0.0.1:8000/simulate/reset
```

---

## 11. REST API Reference & Clearance Matrix

### System & Health
| Method | Endpoint | Params / Body | Description | Access |
| :---: | :--- | :--- | :--- | :---: |
| `GET` | `/` | — | Health check and active workflow descriptor. | Public |
| `GET` | `/system/status` | — | Read global `emergency_stop` state (`active`, `reason`, `updated_at`). | Public |
| `POST` | `/system/emergency-stop` | `{ "active": bool, "reason": str }` | Engage or clear the global Emergency Stop circuit breaker. | Governance |

### Agents, Discovery & Kill Switch
| Method | Endpoint | Params / Body | Description | Access |
| :---: | :--- | :--- | :--- | :---: |
| `GET` | `/agents` | — | List all agents with `reviews_used_today`, `max_reviews_per_day`, and `decay_status` (secrets stripped). | Public |
| `GET` | `/agents/trust-history` | `?agent_id=...&limit=300` | Time-ordered `trust_history` snapshots per agent and `probation_threshold`. | Public |
| `GET` | `/agents/discover` | `?capability=<str>&min_trust=50` | Highest-trust `ACTIVE` agent matching capability; logs `AGENT_DISCOVERY` with runner-up reason (`404` if none). | Public |
| `GET` | `/agents/{agent_id}` | Path: `agent_id` | Single enriched agent profile (`404` if missing). | Public |
| `POST` | `/agents/{agent_id}/approve` | Path: `agent_id` | Promote/restore an agent from `PROBATION` (or `PAUSED`/`BANNED`) to `ACTIVE`. | Governance |
| `POST` | `/agents/{agent_id}/status` | `{ "status": "ACTIVE"\|"PROBATION"\|"PAUSED"\|"BANNED", "reason": str }` | Per-agent kill switch updating status and logging `ADMIN_STATUS_CHANGE`. | Governance |
| `GET` | `/students` | — | List the 3 synthetic EdTech student profiles (`stu_1`, `stu_2`, `stu_3`). | Public |

### Workflow Orchestration & Tasks
| Method | Endpoint | Params / Body | Description | Access |
| :---: | :--- | :--- | :--- | :---: |
| `POST` | `/tasks/run` | `{ "student_id": "stu_1", "min_trust": 50 }` | Execute `Scout -> Analyst -> Auditor` workflow (`423 Locked` if Emergency Stop active). | Runtime |
| `GET` | `/tasks` | `?limit=20` (`1..100`) | List recent task receipts from PostgreSQL. | Public |
| `GET` | `/tasks/{task_id}` | Path: `task_id` | Fetch a single task receipt (`404` if missing). | Public |

### Reviews, Trust Policy, Graph & Audit Logs
| Method | Endpoint | Params / Body | Description | Access |
| :---: | :--- | :--- | :--- | :---: |
| `POST` | `/reviews` | `{ "task_id", "reviewer_id", "target_agent_id", "rating": 1..5, "comment" }` | Submit review through probation check (`403`), daily cap (`2/day`), and 4 anti-cheat guards. | Runtime |
| `GET` | `/reviews` | `?limit=50&task_id=...&accepted=bool` | List accepted and blocked reviews (`limit` `1..200`). | Public |
| `GET` | `/trust/policy` | — | Expose standardized trust deltas, probation threshold, daily cap, and decay rules. | Public |
| `GET` | `/audit-logs` | `?limit=50` (`1..200`) | Fetch chronological plain-English audit logs ordered by `log_id DESC`. | Public |
| `GET` | `/graph/trust` | — | Return Collusion Radar `nodes` (`flagged_sybil`) and `edges` (`flagged_collusion`, `reason`). | Public |

### Attack Simulations, Reports & Reset
| Method | Endpoint | Params / Body | Description | Access |
| :---: | :--- | :--- | :--- | :---: |
| `GET` | `/simulate/attacks` | — | List available simulation types (`impersonation`, `fake_reviews`, `poisoned_output`). | Public |
| `POST` | `/simulate/attack/{attack_type}` | Path: `impersonation` \| `fake_reviews` \| `poisoned_output` | Trigger live attack through real defenses and return structured `report` JSON. | Simulator |
| `GET` | `/reports/latest-attacks` | `?limit=20` (`1..100`) | Export recent structured attack reports (`trust_before`, `trust_after`, `status_after`). | Public |
| `POST` | `/simulate/reset` | — | Restore 5 seeded agents, clear tasks/reviews/logs/Sybil bots, re-seed `trust_history`, clear Emergency Stop. | Simulator |

---

## 12. Project Ownership & Credits

- **Author:** Bishal Paramanick — Full-Stack Software Engineer & AI Systems Architect
- **Affiliation:** B.Tech IT, A.K. Choudhury School of Information Technology, University of Calcutta
- **Email:** [bishalparamanick312@gmail.com](mailto:bishalparamanick312@gmail.com)
- **GitHub:** [@Bishal-Paramanick](https://github.com/Bishal-Paramanick)
- **Demo Video Walkthrough:** [https://drive.google.com/file/d/1Boit1OqBsDj0-BAkASmmZaER3vtM1R9h/view?usp=sharing](https://drive.google.com/file/d/1Boit1OqBsDj0-BAkASmmZaER3vtM1R9h/view?usp=sharing)
- **Live Control Room Demo:** [https://agent-trust-net.vercel.app](https://agent-trust-net.vercel.app)
- **Live API Service:** [https://agent-trust-net-api.onrender.com](https://agent-trust-net-api.onrender.com)

### Engineering Philosophy
Autonomous agents should earn collaboration through cryptographic proof, verifiable output, and continuous accountability — never blind trust. Security belongs inside the orchestration runtime itself, with deterministic auditability, bounded reputation dynamics, and instant human override.

```text
                AGENT-TRUST-NET RUNTIME READY
            Engineered with Precision & Resilience.
```
