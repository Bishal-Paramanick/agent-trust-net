# AGENT-TRUST-NET: Multi-Agent Trust Governance, Anti-Cheat & Orchestration Platform

[![FastAPI](https://img.shields.io/badge/Backend-FastAPI_0.169-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph_1.3-1C3C3C?style=flat-square)](https://www.langchain.com/langgraph)
[![PostgreSQL](https://img.shields.io/badge/Database-Aiven_PostgreSQL-336791?style=flat-square&logo=postgresql&logoColor=white)](https://aiven.io)
[![React](https://img.shields.io/badge/Frontend-React_19_+_Vite_6-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev)
[![Auth](https://img.shields.io/badge/Identity-PyJWT_HS256-000000?style=flat-square&logo=jsonwebtokens&logoColor=white)](https://pyjwt.readthedocs.io)

---

## 1. Executive Abstract & Platform Highlights

**AGENT-TRUST-NET** is a full-stack, zero-trust governance, anti-cheat reputation, and multi-agent orchestration platform engineered by **Bishal Paramanick**. It solves the core security and reliability gap in autonomous AI agent networks: how independent agents discover one another by capability and trust, cryptographically verify inter-agent handoffs, resist fake review floods and Sybil collusion rings, audit work outputs deterministically, and yield immediately to human kill switches.

Rather than relying on opaque, non-deterministic LLM prompts, AGENT-TRUST-NET executes an offline-reliable **LangGraph `StateGraph`** pipeline (`Scout -> Analyst -> Auditor`) backed by **Aiven PostgreSQL** (`psycopg2-binary`), **HS256 JWT cryptographic identity verification**, **row-level `FOR UPDATE` trust score accounting**, a **4-guard receipt-backed anti-cheat review engine**, and a dark-mode **React + Vite Control Room** deployed on Vercel.

```text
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
|  Scout  --->  Analyst  --->  Auditor |  | Switch (threading.Lock)|  | Engine (4 Guards)   |  | Impersonation / Sybil |
|  (data)     (roadmap)     (fact chk) |  | + Per-Agent Status API |  | + FOR UPDATE Clamp  |  | / Poisoned Output     |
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
                                                    |  agents | tasks | reviews | logs  |
                                                    +-----------------------------------+
```

### Core Architectural Highlights
- **Dynamic Capability & Trust Discovery** — Queries PostgreSQL directly with `(capabilities::jsonb) ? %s`, filtering strictly for `status = 'ACTIVE'` and `trust_score >= min_trust` ordered by `trust_score DESC`. Zero hardcoded agent IDs exist anywhere inside the workflow graph.
- **Per-Agent Cryptographic JWT Handoffs** — Every hop signs an HS256 JWT using the discovered agent's internal DB credential (`auth.py`). Downstream agents verify the issuer's signature and active status before accepting work; forged signers are fingerprinted and penalized `-40` (`IMPERSONATION_ATTEMPT`) without framing honest spoofed victims.
- **Atomic `FOR UPDATE` Trust Accounting** — `trust_engine.adjust_trust` locks the target row with `SELECT ... FOR UPDATE`, clamps scores strictly to `[0, 100]` in both application logic and SQL (`GREATEST(0, LEAST(100, ...))`), and writes a matching `audit_logs` entry inside the same transaction.
- **4-Guard Receipt-Backed Anti-Cheat Review Engine** — Blocks drive-by/ghost reviews, unverified tasks, duplicate reviews, velocity bursts (`>= 2` reviews per pair in 10 minutes), and reciprocal Sybil boosting rings before computing trust-weighted score deltas.
- **Three One-Click Live Attack Simulators** — Routes `impersonation`, `fake_reviews`, and `poisoned_output` attacks through the **real** workflow nodes and review engine, proving defense efficacy live with automatic banning at `trust_score <= 0` and an idempotent `POST /simulate/reset`.
- **Thread-Safe Global Emergency Stop** — A `threading.Lock`-guarded flag halts all LangGraph nodes mid-flight (`scout_node`, `analyst_node`, `auditor_node`) and locks `POST /tasks/run` with `HTTP 423 Locked`.
- **Interactive SVG Trust & Collusion Graph** — Dependency-free circular SVG visualization highlighting verified handoffs in solid green/blue and blocked/Sybil/impersonation links in thick dashed red with live hover tooltips.

### Table of Contents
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

As organizations connect specialized autonomous agents across organizational boundaries, open multi-agent marketplaces break down under five concrete operational threats:

1. **Agent Impersonation & Identity Spoofing** — Untrusted actors claim the identity (`sub`) of high-trust agents to inject instructions, hijack workflows, or siphon task fees.
2. **Drive-By Fake Reviews & Sybil Collusion Rings** — Attackers spin up clusters of disposable low-trust accounts to flood peers with 5-star ratings or trade reciprocal ratings to artificially inflate trust scores without executing verified work.
3. **Poisoned or Unverified Task Outputs** — Compromised workers skip mandatory domain constraints (e.g., recommending advanced courses without prerequisites) while presenting plausible-looking responses.
4. **Runaway Autonomous Loops Without Kill Switches** — When an incident occurs, operators lack both granular per-agent isolation (`PAUSED` / `BANNED`) and an immediate global circuit breaker across orchestration steps.
5. **Opaque Audit Trails & Trust Accounting** — Score adjustments happen silently without correlating who invoked whom, why an agent was selected, which cryptographic check failed, or how much trust changed.

### Systematic Platform Solutions
- **Zero-Trust Hop Verification:** Every agent-to-agent handoff carries a short-lived HS256 JWT (`exp`, `iat`, `iss="agent-trust-net"`), verified against the issuer's stored credential and `ACTIVE` status before downstream logic runs.
- **Receipt-Backed Weighted Reputation:** Reviews are rejected unless tied to a `COMPLETED`, `signature_verified = TRUE` task where the parties actually collaborated (or the reviewer is an `ACTIVE` auditor). Accepted ratings scale linearly by `reviewer_trust / 100.0`.
- **Deterministic Verifiable Audits:** The EdTech domain (`data/edtech_catalog.py`) enforces explicit course prerequisite DAGs with zero LLM hallucination risk, allowing repeatable, explainable pass/fail verification.
- **Layered Human Governance:** Operators control individual agents via `POST /agents/{agent_id}/status` and halt the entire orchestration graph via the thread-safe `EMERGENCY_STOP` circuit breaker.
- **Immutable Chronological Audit Stream:** Every discovery, handoff, rejection, status override, ban, and trust delta writes a structured record to `audit_logs` and streams to the Control Room every 3 seconds.

---

## 3. Core Capabilities & Subsystems Matrix

| Subsystem | Functional Scope & Architectural Description | Key Source Modules & Paths |
| :--- | :--- | :--- |
| **PostgreSQL Persistence Layer** | Manages transactional `psycopg2` connections (`autocommit = False`, `RealDictCursor`), enforces SSL (`sslmode=require`) for cloud Aiven hosts, and provides an idempotent `init_db()` helper (`CREATE TABLE IF NOT EXISTS`, `ON CONFLICT DO NOTHING`) that never drops existing data. | `db.py` (`get_db_connection`, `init_db`) |
| **Cryptographic Identity & JWT** | Issues and verifies HS256 JWT handoff tokens (`sub`, `agent_id`, `name`, `permissions`, `iss`, `iat`, `exp`) with optional per-agent DB signing secrets and `peek_token_issuer()` strictly for pre-verification secret lookup. | `auth.py` (`create_agent_token`, `verify_agent_token`, `peek_token_issuer`) |
| **Verifiable EdTech Domain** | Defines 11 prerequisite-linked courses (`CS101`–`CLOUD301`) and 3 synthetic student profiles (`stu_1` beginner, `stu_2` intermediate, `stu_3` accelerated). Provides deterministic topological roadmap planning and strict prerequisite auditing. | `data/edtech_catalog.py` (`COURSE_CATALOG`, `STUDENT_PROFILES`, `build_ordered_roadmap`, `check_roadmap_prerequisites`) |
| **LangGraph Orchestration** | Compiles a strict 3-node `StateGraph` (`Scout -> Analyst -> Auditor`) with conditional failure short-circuiting, dynamic SQL capability discovery (`discover_agent`), JWT signature verification, actual-signer impersonation detection, and thread-safe `EMERGENCY_STOP` guards at the top of every node. | `workflow.py` (`WorkflowState`, `scout_node`, `analyst_node`, `auditor_node`, `build_workflow_graph`, `run_edtech_workflow`, `EMERGENCY_STOP`) |
| **Trust Engine & Anti-Cheat** | Centralizes standardized trust deltas, performs atomic `FOR UPDATE` trust clamping (`0–100`) paired with `audit_logs` inserts, and runs the 4-guard review pipeline (receipt, duplicate, Sybil mutual-rating & velocity limits, trust-weighted impact). | `trust_engine.py` (`adjust_trust`, `submit_review`, standardized delta & window constants) |
| **Attack Simulator & Reset** | Executes three realistic, one-click attack scenarios through the real defense paths (`impersonation`, `fake_reviews`, `poisoned_output`), performs idempotent auto-banning (`AUTO_BANNED`) at `trust_score <= 0`, and resets the database and Emergency Stop flag cleanly. | `simulator.py` (`simulate_impersonation_attack`, `simulate_fake_reviews_attack`, `simulate_poisoned_output_attack`, `reset_simulation_state`) |
| **FastAPI REST & Graph Gateway** | Serves all 18 REST endpoints with Pydantic validation, secret stripping (`_sanitize_agent_row`), env-driven `CORS_ORIGINS`, `HTTP 423` Emergency Stop enforcement, and Trust Graph edge aggregation with regex-based Sybil/impersonation flagging. | `main.py` (`app`, `CORSMiddleware`, `/agents/*`, `/tasks/*`, `/reviews`, `/graph/trust`, `/system/*`, `/simulate/*`) |
| **API Client Module** | Thin Fetch wrapper reading `import.meta.env.VITE_API_URL \|\| 'http://127.0.0.1:8000'`, parsing JSON payloads, and attaching HTTP status codes for clean plain-English UI error translation. | `frontend/src/api.js` (`api`) |
| **Control Room Console** | Dark-mode React 19 dashboard featuring the Top Control Bar, Agent Registry cards with Kill Switches, 3-second polling Live Audit Trail, accessible live-region feedback banners, and plain-English status copy (zero leaked API jargon). | `frontend/src/App.jsx`, `frontend/src/index.css`, `frontend/src/main.jsx` |
| **Interactive Trust Graph** | Zero-dependency circular SVG network graph rendering status-colored agent nodes, curved directional arrows (separating parallel/reciprocal edges), thick dashed red lines for blocked/Sybil/impersonation links, and live hover tooltips. | `frontend/src/components/TrustGraph.jsx` (`TrustGraph`, `formatEdgeLabel`) |

---

## 4. System Architecture & End-to-End Pipeline

```text
+-----------------------------------------------------------------------------------+
|                            TIER 1: CLIENT & NETWORK                               |
|  Browser  <-->  Vercel Edge (React 19 + Vite 6 SPA)                               |
|                 - Polls /agents, /system/status, /audit-logs, /graph/trust (3s)   |
|                 - Plain-English banners, Kill Switches, SVG Trust Graph           |
+-----------------------------------------+-----------------------------------------+
                                          | HTTPS (VITE_API_URL)
                                          v
+-----------------------------------------------------------------------------------+
|                         TIER 2: FASTAPI RUNTIME (RENDER)                          |
|  CORSMiddleware (CORS_ORIGINS env allowlist) -> Pydantic Request Validation       |
|  Emergency Stop Gate (HTTP 423 Locked on POST /tasks/run when active)             |
|  Secret Sanitizer (_sanitize_agent_row strips public_key_or_secret on every read) |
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
|  (data_gathering)       |   |  - Insert audit_logs  |   |  -> submit_review()     |
|    | sign JWT           |   |                       |   | poisoned_output         |
|    v                    |   | submit_review()       |   |  -> auditor_node()      |
| analyst_node            |   |  1. Receipt Guard     |   |                         |
|  (roadmap_planning)     |   |  2. Duplicate Guard   |   | _maybe_auto_ban()       |
|    | verify + sign JWT  |   |  3. Sybil & Velocity  |   | reset_simulation_state()|
|    v                    |   |  4. Weighted Delta    |   +------------+------------+
| auditor_node            |   +-----------+-----------+                |
|  (fact_check)           |               |                            |
|    | verify + prereqs   |               |                            |
|    v                    |               |                            |
|  [END]                  |               |                            |
+------------+------------+               |                            |
             |                            |                            |
             +----------------------------+----------------------------+
                                          | psycopg2-binary (sslmode=require)
                                          v
+-----------------------------------------------------------------------------------+
|                      TIER 4: AIVEN POSTGRESQL CLUSTER                             |
|   Tables: public.agents | public.tasks | public.reviews | public.audit_logs       |
|   JSONB Capability Indexing  |  CHECK Constraints  |  FK Integrity  |  SERIAL PKs |
+-----------------------------------------------------------------------------------+
```

### End-to-End Task Execution Sequence (`POST /tasks/run`)
1. **Emergency Stop Check:** `main.py` checks `get_emergency_stop_state()`. If `active == True`, it immediately rejects the request with `HTTP 423 Locked`.
2. **Student Validation:** Validates `student_id` (`stu_1`, `stu_2`, or `stu_3`) against `data/edtech_catalog.py` (`404` if unknown) and invokes `run_edtech_workflow(student_id, min_trust)`.
3. **Hop 1 — `scout_node`:** Checks `is_emergency_stop_active()`. Queries PostgreSQL via `discover_agent("data_gathering", min_trust)` (selecting `agent_scout`, trust `70`). Loads the student profile and 11-course catalog, signs an HS256 handoff JWT using Scout's internal DB credential, and writes `SCOUT_GATHER` (`INFO`) to `audit_logs`.
4. **Hop 2 — `analyst_node`:** Checks `is_emergency_stop_active()`. Dynamically discovers the highest-trust `roadmap_planning` agent (`agent_analyst`, trust `75` — naturally bypassing `bad_impostor` whose trust is `40` and lacks `roadmap_planning`). Verifies Scout's JWT signature first; on mismatch/forgery, identifies the real signer (if registered), applies `-40` (`IMPERSONATION_ATTEMPT`, `CRITICAL`), marks the task `REJECTED`, and short-circuits to `END`. On pass, runs `build_ordered_roadmap(...)`, signs its own handoff JWT, upserts the `tasks` receipt (`signature_verified = TRUE`, `status = 'PENDING'`), and logs `ANALYST_PLAN` (`INFO`).
5. **Hop 3 — `auditor_node`:** Checks `is_emergency_stop_active()`. Dynamically discovers the highest-trust `fact_check` agent (`agent_auditor`, trust `85`). Verifies Analyst's JWT signature, then executes `check_roadmap_prerequisites(...)` over every course in order.
6. **Settlement & Audit Persistence:**
   - **Zero violations:** Updates task to `COMPLETED`, calls `adjust_trust` with `VERIFIED_TASK_DELTA` (`+5`, `action="VERIFIED_TASK"`, `severity="INFO"`).
   - **Prerequisite violations:** Updates task to `REJECTED`, calls `adjust_trust` with `FAILED_AUDIT_DELTA` (`-25`, `action="FAILED_AUDIT"`, `severity="WARNING"`).
7. **Response Delivery:** Returns `task_id`, `status`, `discovered_agents` (sanitized), `handoff_verification`, `roadmap`, `audit_verdict`, and `audit_trail`.

---

## 5. Workspace & Console Breakdown (UI/UX)

The dark-mode React Control Room (`frontend/`) is designed for zero-clutter comprehension by judges and operators, using plain-English feedback banners with no raw API paths, HTTP codes, or internal framework jargon.

1. **Top Control Bar (`App.jsx` -> `<header className="topbar">`)**
   - Displays **Agent Trust Net — Control Room** title and concise capability subtitle.
   - **Run Task** button — executes a verified `stu_1` planning task across Scout -> Analyst -> Auditor.
   - **3 One-Click Attack Buttons** — **Impersonation**, **Fake Reviews**, and **Poisoned Output**, each invoking the real live defense pipeline.
   - **Reset Demo** button — restores the 5 seeded agents, clears tasks/reviews/audit logs, deletes spawned Sybil bots, and clears Emergency Stop.
   - **Global Emergency Stop** toggle (`aria-pressed`) — switches to a pulsing red **Stop Active — Clear** button (honoring `prefers-reduced-motion`) and displays a high-contrast `role="alert"` banner with a crisp **Resume Network** button.

2. **Agent Registry & Kill Switch Grid (`App.jsx` -> `.agents-grid`)**
   - Renders one card per registered agent showing `name`, `agent_id`, status badge (`ACTIVE` emerald / `PAUSED` amber / `BANNED` red), `ATTACKER` tag when `is_attacker = true`, accessible `role="progressbar"` trust meter (`0–100`), and capability pills.
   - Includes per-agent **Pause**, **Resume**, and **Ban** buttons calling `POST /agents/{agent_id}/status` with immediate audit logging and plain-English confirmation banners.

3. **Live Chronological Audit Trail (`App.jsx` -> `.audit-list`)**
   - Auto-updates every **3 seconds** via `setInterval` (plus a manual **Refresh** button).
   - Displays severity badge (`INFO` green / `WARNING` amber / `CRITICAL` red), action identifier, `agent_id`, color-coded `trust_delta` (`+5`, `-25`, `-40`), local timestamp, and full human-readable reasoning explaining who called whom, why chosen, and what occurred.

4. **Interactive Trust & Collusion Graph (`frontend/src/components/TrustGraph.jsx`)**
   - Dependency-free circular **SVG** layout (`620x360` viewBox) with node/edge/flagged counters and a semantic legend.
   - Nodes are color-coded by status and attacker flag (`ACTIVE` trusted = emerald, `PAUSED` = amber, `BANNED` / attacker = red) displaying live `trust_score`, status text, name, and ID.
   - Curved quadratic Bezier edges with directional arrowheads separate parallel and reciprocal links: verified tasks render solid green, accepted reviews solid blue, and blocked/Sybil/impersonation edges render **thick dashed red**.
   - Hovering any node or edge updates a live status tooltip with plain-English edge descriptions (`Verified task handoff`, `Blocked suspicious review (5/5)`, `Impersonation blocked`).

---

## 6. Data Schema & Knowledge Model

```text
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
+------------------------------------------+     |                         | 1:N (task_id)
                ^        ^                       |                         v
                |        |                       |    +------------------------------------------+
                |        | (reviewer_id /        |    |              public.reviews              |
                |        |  target_agent_id)     |    +------------------------------------------+
                |        +-----------------------+--- | PK  review_id            SERIAL          |
                +--------------------------------+    | FK  task_id              VARCHAR(50)     |
                                                      | FK  reviewer_id          VARCHAR(50)     |
                                                      | FK  target_agent_id      VARCHAR(50)     |
+------------------------------------------+          |     rating               INT (1..5)      |
|            public.audit_logs             |          |     comment              TEXT            |
+------------------------------------------+          |     accepted             BOOLEAN         |
| PK  log_id               SERIAL          |          |     created_at           TIMESTAMP       |
|     agent_id             VARCHAR(50)     |          +------------------------------------------+
|     action               VARCHAR(100)    |
|     reason               TEXT NOT NULL   |          * Check constraints:
|     trust_delta          INT DEFAULT 0   |            agents.status IN ('ACTIVE','PAUSED','BANNED')
|     severity             VARCHAR(20)*    |            tasks.status  IN ('PENDING','COMPLETED','REJECTED')
|     created_at           TIMESTAMP       |            audit_logs.severity IN ('INFO','WARNING','CRITICAL')
+------------------------------------------+
```

### Relational Entity Dictionary
- **`agents`** — Canonical agent registry storing identity metadata, `JSONB` arrays of `capabilities` and `permissions`, internal signing secret (`public_key_or_secret`, never exposed via API), bounded `trust_score` (`CHECK (trust_score BETWEEN 0 AND 100)`), lifecycle `status`, and `is_attacker` flag. Default seeded agents: `agent_scout` (`70`), `agent_analyst` (`75`), `agent_auditor` (`85`), `bad_impostor` (`40`, attacker), and `bad_sybil_1` (`10`, attacker).
- **`tasks`** — Verifiable transaction receipts tying a `requester_id` and `worker_id` (nullable FKs to `agents`) to a workflow run's `status`, `output_summary`, and cryptographic `signature_verified` boolean. Serves as the immutable proof required by Check 1 of the review engine.
- **`reviews`** — Stores **both** accepted and rejected (`accepted = FALSE`) peer-rating attempts with `rating` (`CHECK (rating BETWEEN 1 AND 5)`), linking `task_id`, `reviewer_id`, and `target_agent_id`. Retaining blocked rows enables collusion graph visualization and auditability.
- **`audit_logs`** — Append-only chronological event stream capturing every discovery, JWT handoff, impersonation block, Sybil flag, status change, auto-ban, Emergency Stop transition, and exact `trust_delta`.

---

## 7. Engine & Lifecycle Architecture (State Machines)

### Agent Status Finite State Machine

```text
                                 Admin: PAUSE
                     +----------------------------------+
                     |                                  v
            +-----------------+               +-----------------+
            |                 |  Admin: RESUME|                 |
   [Seed]-> |     ACTIVE      | <-------------+     PAUSED      |
            |  (Eligible for  |               |  (Skipped by    |
            |   discovery)    |               |   discovery)    |
            +--------+--------+               +--------+--------+
                     |                                 |
                     | Admin: BAN                      | Admin: BAN
                     |   OR trust_score <= 0           |   OR trust_score <= 0
                     |   (AUTO_BANNED, CRITICAL)       |   (AUTO_BANNED, CRITICAL)
                     v                                 v
            +---------------------------------------------------+
            |                      BANNED                       |
            |   (Blocked from discovery & JWT verification)     |
            +-------------------------+-------------------------+
                                      |
                                      | Admin: RESUME  or  POST /simulate/reset
                                      v
                                  [ ACTIVE ]
```

### 4-Guard Anti-Cheat Review Pipeline (`trust_engine.submit_review`)

```text
  POST /reviews { task_id, reviewer_id, target_agent_id, rating (1..5), comment }
                                       |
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
|  Blocks if reviewer already has an accepted review for (task_id, target).    |
|  -> FAIL: log rejected row, DUPLICATE_REVIEW_BLOCKED (WARN, delta=0)         |
+--------------------------------------+---------------------------------------+
                                       | PASS
                                       v
+------------------------------------------------------------------------------+
| GUARD 3: Sybil Mutual-Rating & Velocity Limits (10-minute rolling window)    |
|  a) Mutual-rating check: a_to_b >= 1 AND b_to_a >= 1 AND (sum >= 2)          |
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
|  -> Persist accepted=TRUE review & adjust_trust(target, weighted_delta)      |
+------------------------------------------------------------------------------+
```

### Standardized Trust Deltas & Thresholds (`trust_engine.py`)

| Constant | Value | Action Logged | Severity | Trigger |
| :--- | :---: | :--- | :---: | :--- |
| `VERIFIED_TASK_DELTA` | `+5` | `VERIFIED_TASK` | `INFO` | Worker roadmap passes all prerequisite checks |
| `FAILED_AUDIT_DELTA` | `-25` | `FAILED_AUDIT` | `WARNING` | Worker roadmap violates one or more prerequisites |
| `IMPERSONATION_ATTEMPT_DELTA` | `-40` | `IMPERSONATION_ATTEMPT` | `CRITICAL` | Invalid/forged JWT signature or mismatched issuer |
| `FAKE_REVIEW_ATTEMPT_DELTA` | `-10` | `FAKE_REVIEW_BLOCKED` | `WARNING` | Review fails Transaction Receipt Guard |
| `SYBIL_CLUSTER_FLAG_DELTA` | `-15` | `SYBIL_CLUSTER_FLAGGED` | `CRITICAL` | Reciprocal mutual-rating spike (`>= 2` in 10 min), applied to **both** agents |

Additional parameters: `REVIEW_WINDOW_MINUTES = 10`, `MAX_REVIEWS_PER_PAIR_IN_WINDOW = 2`, `MIN_MUTUAL_REVIEWS_TO_FLAG_SYBIL = 2`, `MAX_REVIEW_RAW_DELTA = 4`.

---

## 8. Security, Compliance & Cryptographic Standards

- **HS256 JWT Signing & Verification (`auth.py`):** Every handoff token enforces `iss="agent-trust-net"` and requires `sub`, `agent_id`, `iat`, `exp`, and `iss` claims via `PyJWT`. `peek_token_issuer()` reads the unverified claim **only** to locate the candidate issuer's credential from PostgreSQL; no claim is ever trusted before `verify_agent_token()` succeeds.
- **Anti-Framing Impersonation Attribution (`workflow.py`):** If a forged JWT fails verification against the claimed issuer, `_identify_actual_token_signer()` checks registered credentials to catch the true signer (e.g., `bad_impostor` signing with `wrong_secret_000`) and penalizes *that* attacker `-40`. Unmatched random forged tokens are logged `CRITICAL` without draining an honest agent's score.
- **Zero Secret Leakage:** `_sanitize_agent_row()` strips `public_key_or_secret` across every read/update/discovery endpoint. Graph, task, review, and simulation responses never return credentials or raw JWT strings.
- **Concurrency & Transaction Safety:** All trust adjustments and auto-ban checks acquire PostgreSQL `FOR UPDATE` row locks inside explicit transactions (`conn.autocommit = False`) with `conn.rollback()` on errors.
- **Thread-Safe Emergency Stop:** `EMERGENCY_STOP` mutations and reads are synchronized with `threading.Lock`, preventing torn state across concurrent FastAPI worker threads.
- **TLS & CORS Hygiene:** Non-localhost PostgreSQL connections enforce `sslmode=require`; `CORSMiddleware` allowlists comma-separated origins from `CORS_ORIGINS` (defaulting to `http://localhost:5173,http://127.0.0.1:5173`).
- **Repository Hygiene:** `.env` and `venv/` are excluded via `.gitignore`; no credentials are committed to source control.

### Endpoint Protection & Behavior Matrix

| Category | Protection Mechanism | Failure / Lock Behavior |
| :--- | :--- | :--- |
| Public Read & Graph APIs (`/agents`, `/graph/trust`, `/audit-logs`, `/tasks`, `/reviews`, `/trust/policy`) | Secret stripping via `_sanitize_agent_row`; parameterized SQL queries; Pydantic query bounds | `404` when resource/agent/task is missing |
| Workflow Execution (`POST /tasks/run`) | Emergency Stop gate + dynamic `ACTIVE` discovery + dual-hop JWT verification + prerequisite audit | `423 Locked` during Emergency Stop; `404` for unknown student; `REJECTED` + `-40` on forged JWT |
| Peer Reviews (`POST /reviews`) | Pydantic `rating` (`1..5`) + 4-guard anti-cheat pipeline | `accepted=false` with penalty (`-10` or `-15` both); `404` for unknown agents |
| Governance & Kill Switch (`/agents/{id}/status`, `/system/emergency-stop`) | Strict `Literal` status validation + `FOR UPDATE` transaction + `threading.Lock` + audit logging | `404` for unknown `agent_id`; immediate global lock on `active=true` |
| Attack Simulator (`/simulate/*`) | Routes attacks through real `analyst_node`, `auditor_node`, and `submit_review` paths | `400` on invalid `attack_type`; idempotent auto-ban & reset |

---

## 9. Repository Structure

```text
agent-trust-net/
├── .gitignore                      # Excludes .env and venv/ from version control
├── README.md                       # Complete platform documentation
├── requirements.txt                # FastAPI, LangGraph, psycopg2-binary, PyJWT, uvicorn
├── db.py                           # PostgreSQL connection factory (SSL) & idempotent init_db()
├── auth.py                         # HS256 JWT creation, verification & issuer peeking
├── trust_engine.py                 # Standardized deltas, atomic adjust_trust() & 4-guard submit_review()
├── workflow.py                     # LangGraph Scout->Analyst->Auditor StateGraph & EMERGENCY_STOP
├── simulator.py                    # 3 attack simulations, auto-ban helper & demo reset
├── main.py                         # FastAPI app, CORS config & all 18 REST endpoints
├── data/
│   ├── __init__.py
│   └── edtech_catalog.py           # 11-course prerequisite DAG, 3 students & deterministic checker
└── frontend/
    ├── index.html                  # Dark color-scheme meta & Control Room entry document
    ├── package.json                # React 19 & Vite 6 scripts/dependencies
    ├── package-lock.json
    ├── vite.config.js              # Vite dev server bound to 127.0.0.1:5173
    └── src/
        ├── main.jsx                # React root bootstrap
        ├── index.css               # Dark-mode tokens, responsive grid, accessible badges & pulse animation
        ├── api.js                  # Fetch client configured via VITE_API_URL
        ├── App.jsx                 # Top Control Bar, Agent Kill Switch Grid & 3s Live Audit Trail
        └── components/
            └── TrustGraph.jsx      # Interactive circular SVG trust & collusion graph
```

---

## 10. Quickstart & Installation Guide

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and `npm`
- **PostgreSQL 16+** (local instance or cloud **Aiven PostgreSQL**)

### Step 1: Environment Configuration
Create a `.env` file at the repository root (never commit this file):

```env
DATABASE_URL=postgres://<db_user>:<db_password>@<db_host>:<db_port>/<db_name>?sslmode=require
JWT_SECRET=<replace-with-strong-32-plus-byte-random-secret>
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Optional frontend override (`frontend/.env`):

```env
VITE_API_URL=http://127.0.0.1:8000
```

> **Note:** If starting against an empty PostgreSQL database, run `python -c "from db import init_db; init_db()"` once to create the 4 tables and seed the 5 default agents idempotently.

### Step 2: Run the Backend Locally
```bash
# Windows PowerShell (or activate your venv on macOS/Linux)
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload
```
API docs will be available at `http://127.0.0.1:8000/docs`.

### Step 3: Run the Frontend Locally
In a second terminal:
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173` in your browser.

### Step 4: Cloud Production Deployment
- **Database (Aiven PostgreSQL):** Provision a PostgreSQL service, enable SSL (`sslmode=require`), and run `init_db()` once if the schema is empty.
- **Backend (Render):** Deploy the repository root as a Python Web Service with start command `uvicorn main:app --host 0.0.0.0 --port $PORT`. Configure environment variables `DATABASE_URL`, `JWT_SECRET`, and `CORS_ORIGINS=https://agent-trust-net.vercel.app`.
- **Frontend (Vercel):** Import the repo with root directory `frontend/`, framework preset **Vite**, build command `npm run build`, output directory `dist`, and environment variable `VITE_API_URL=https://agent-trust-net-api.onrender.com`.

---

## 11. REST API Reference & Clearance Matrix

### System & Health
| Method | Endpoint | Params / Body | Description |
| :---: | :--- | :--- | :--- |
| `GET` | `/` | — | Service health check and active workflow summary. |
| `GET` | `/system/status` | — | Read the current global `emergency_stop` state (`active`, `reason`, `updated_at`). |
| `POST` | `/system/emergency-stop` | `{ "active": bool, "reason": str }` | Engage or clear the global Emergency Stop circuit breaker (`CRITICAL`/`INFO` audit log). |

### Agents, Discovery & Kill Switch
| Method | Endpoint | Params / Body | Description |
| :---: | :--- | :--- | :--- |
| `GET` | `/agents` | — | List all agents ordered by `trust_score DESC` (secrets stripped). |
| `GET` | `/agents/discover` | `?capability=<str>&min_trust=50` | Return the highest-trust `ACTIVE` agent matching `capability` (`(capabilities::jsonb) ? %s`); `404` if none. |
| `POST` | `/agents/{agent_id}/status` | `{ "status": "ACTIVE"\|"PAUSED"\|"BANNED", "reason": str }` | Per-agent kill switch; updates status in PostgreSQL and logs `ADMIN_STATUS_CHANGE`. |
| `GET` | `/students` | — | List the 3 synthetic EdTech student profiles (`stu_1`, `stu_2`, `stu_3`). |

### Workflow Orchestration & Tasks
| Method | Endpoint | Params / Body | Description |
| :---: | :--- | :--- | :--- |
| `POST` | `/tasks/run` | `{ "student_id": "stu_1", "min_trust": 50 }` | Run `Scout -> Analyst -> Auditor` LangGraph workflow. Returns `423 Locked` if Emergency Stop is active; `404` if student unknown. |
| `GET` | `/tasks` | `?limit=20` (`1..100`) | List recent task receipts from PostgreSQL. |
| `GET` | `/tasks/{task_id}` | Path: `task_id` | Fetch a single task receipt (`404` if missing). |

### Reviews, Trust Policy, Graph & Audit Logs
| Method | Endpoint | Params / Body | Description |
| :---: | :--- | :--- | :--- |
| `POST` | `/reviews` | `{ "task_id", "reviewer_id", "target_agent_id", "rating": 1..5, "comment" }` | Submit a peer review through the 4-guard anti-cheat pipeline. Returns `404` if either agent doesn't exist. |
| `GET` | `/reviews` | `?limit=50&task_id=...&accepted=bool` | List accepted and blocked review attempts (`limit` `1..200`). |
| `GET` | `/trust/policy` | — | Expose standardized trust deltas, velocity window, and weighting formulas. |
| `GET` | `/audit-logs` | `?limit=50` (`1..200`) | Fetch chronological audit trail entries ordered by `log_id DESC`. |
| `GET` | `/graph/trust` | — | Return agent `nodes`, directed `edges` (`task`, `review`, `impersonation`) with `flagged` flags, and `stats`. |

### Attack Simulations & Reset
| Method | Endpoint | Params / Body | Description |
| :---: | :--- | :--- | :--- |
| `GET` | `/simulate/attacks` | — | List supported simulation types (`impersonation`, `fake_reviews`, `poisoned_output`). |
| `POST` | `/simulate/attack/{attack_type}` | Path: `impersonation` \| `fake_reviews` \| `poisoned_output` | Trigger a live attack through real defense middleware (`400` on invalid type). |
| `POST` | `/simulate/reset` | — | Clear `reviews`, `tasks`, `audit_logs`, spawned `bad_sybil_2..4`, restore seeded agents, and clear Emergency Stop. |

---

## 12. Project Ownership & Credits

- **Author & Lead Engineer:** Bishal Paramanick
- **Academic Affiliation:** B.Tech IT, A.K. Choudhury School of Information Technology, University of Calcutta
- **Email:** [bishalparamanick312@gmail.com](mailto:bishalparamanick312@gmail.com)
- **GitHub:** [@Bishal-Paramanick](https://github.com/Bishal-Paramanick)
- **Live Dashboard (Vercel):** [https://agent-trust-net.vercel.app](https://agent-trust-net.vercel.app)
- **Live API (Render):** [https://agent-trust-net-api.onrender.com](https://agent-trust-net-api.onrender.com)

> *Autonomous agents earn collaboration through cryptographic proof, verifiable output, and continuous accountability — never blind trust. Security checks belong in the orchestration runtime itself, with deterministic auditability and immediate human override.*

```text
================================================================================
                        AGENT-TRUST-NET RUNTIME READY
   FastAPI  |  LangGraph  |  PyJWT  |  Aiven PostgreSQL  |  React + Vite
================================================================================
```
