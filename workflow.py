"""LangGraph multi-agent workflow: Scout -> Analyst -> Auditor.

Zero hardcoded agent IDs are used anywhere in this module. Every hop
dynamically discovers the highest-trust ACTIVE agent for its required
capability from PostgreSQL, verifies the previous hop's JWT signature against
the issuer's DB secret, records audit logs, and updates trust scores.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import threading
from typing import Any, Optional, TypedDict
import uuid

import jwt
from langgraph.graph import END, START, StateGraph
from psycopg2.extras import RealDictCursor

from auth import create_agent_token, peek_token_issuer, verify_agent_token
from data.edtech_catalog import (
    build_ordered_roadmap,
    check_roadmap_prerequisites,
    get_course_catalog,
    get_student_profile,
)
from db import get_db_connection
from trust_engine import (
    FAILED_AUDIT_DELTA,
    IMPERSONATION_ATTEMPT_DELTA,
    VERIFIED_TASK_DELTA,
    adjust_trust,
)


DEFAULT_MIN_TRUST = 50


_EMERGENCY_STOP_LOCK = threading.Lock()
EMERGENCY_STOP: dict[str, Any] = {
    "active": False,
    "reason": None,
    "updated_at": None,
}


def get_emergency_stop_state() -> dict[str, Any]:
    """Return a thread-safe snapshot of the global Emergency Stop flag."""
    with _EMERGENCY_STOP_LOCK:
        return dict(EMERGENCY_STOP)


def is_emergency_stop_active() -> bool:
    with _EMERGENCY_STOP_LOCK:
        return bool(EMERGENCY_STOP["active"])


def set_emergency_stop(
    active: bool,
    reason: Optional[str] = None,
    log: bool = True,
) -> dict[str, Any]:
    """Flip the global Emergency Stop flag and optionally record it in ``audit_logs``."""
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_reason = reason.strip() if reason and reason.strip() else (
        "Global Emergency Stop engaged by operator."
        if active
        else "Global Emergency Stop cleared by operator."
    )
    with _EMERGENCY_STOP_LOCK:
        EMERGENCY_STOP["active"] = bool(active)
        EMERGENCY_STOP["reason"] = clean_reason if active else None
        EMERGENCY_STOP["updated_at"] = now_iso
        snapshot = dict(EMERGENCY_STOP)

    if log:
        action = "EMERGENCY_STOP_ENGAGED" if active else "EMERGENCY_STOP_CLEARED"
        severity = "CRITICAL" if active else "INFO"
        _log_audit(None, action, clean_reason, trust_delta=0, severity=severity)

    return snapshot


def _emergency_halt_response(
    state: WorkflowState,
    node_name: str,
    requester_id: Optional[str] = None,
    worker_id: Optional[str] = None,
) -> dict[str, Any]:
    """Short-circuit a LangGraph node when global Emergency Stop is active."""
    task_id = state["task_id"]
    stop_state = get_emergency_stop_state()
    stop_reason = stop_state.get("reason") or "Global Emergency Stop engaged."
    audit_reason = (
        f"[Task {task_id}] Halted by global Emergency Stop in '{node_name}'. "
        f"Reason: {stop_reason}"
    )
    audit_trail = list(state.get("audit_trail", []))
    audit_trail.append(
        _log_audit(
            worker_id or requester_id,
            "EMERGENCY_STOP_HALT",
            audit_reason,
            trust_delta=0,
            severity="CRITICAL",
        )
    )
    _upsert_task(
        task_id=task_id,
        description=f"Task halted by global Emergency Stop for student {state.get('student_id')}",
        requester_id=requester_id,
        worker_id=worker_id,
        status="REJECTED",
        output_summary="Halted by global Emergency Stop",
        signature_verified=False,
    )
    return {
        "auditor_result": {
            **(state.get("auditor_result") or {}),
            "passed": False,
            "halted": True,
            "reason": "Halted by global Emergency Stop",
            "violations": [],
        },
        "handoff_tokens": dict(state.get("handoff_tokens", {})),
        "audit_trail": audit_trail,
        "status": "REJECTED",
    }


class WorkflowState(TypedDict):
    task_id: str
    student_id: str
    min_trust: int
    scout_data: dict[str, Any]
    analyst_roadmap: list[dict[str, Any]]
    auditor_result: dict[str, Any]
    handoff_tokens: dict[str, Any]
    audit_trail: list[dict[str, Any]]
    status: str


# ---------------------------------------------------------------------------
# Database helpers (discovery, secrets, logging, tasks, trust updates)
# ---------------------------------------------------------------------------

def _parse_json_field(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _sanitize_agent_row(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize an agent row and guarantee ``public_key_or_secret`` is absent."""
    created_at = row.get("created_at")
    return {
        "agent_id": row["agent_id"],
        "name": row["name"],
        "owner": row["owner"],
        "capabilities": _parse_json_field(row["capabilities"]),
        "permissions": _parse_json_field(row["permissions"]),
        "trust_score": int(row["trust_score"]),
        "status": row["status"],
        "is_attacker": bool(row["is_attacker"]),
        "created_at": (
            (created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=timezone.utc))
            .astimezone(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
            if isinstance(created_at, datetime)
            else created_at
        ),
    }


def discover_agent_with_reason(
    capability: str,
    min_trust: int = DEFAULT_MIN_TRUST,
) -> tuple[Optional[dict[str, Any]], str]:
    """Discover highest-trust ACTIVE agent plus a plain-English runner-up explanation."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT agent_id, name, owner, capabilities, permissions,
                   trust_score, status, is_attacker, created_at
            FROM agents
            WHERE status = 'ACTIVE'
              AND trust_score >= %s
              AND (capabilities::jsonb) ? %s
            ORDER BY trust_score DESC
            LIMIT 1
            """,
            (min_trust, capability),
        )
        winner_row = cursor.fetchone()
        if not winner_row:
            return (
                None,
                f"No ACTIVE agent found with capability '{capability}' and trust >= {min_trust}.",
            )

        winner = _sanitize_agent_row(winner_row)

        # Look up the strongest runner-up (including related 'analysis' candidates
        # when selecting 'roadmap_planning' so judges see why Shadow was skipped).
        related_caps = [capability]
        if capability == "roadmap_planning":
            related_caps.append("analysis")

        cursor.execute(
            """
            SELECT agent_id, name, trust_score, status
            FROM agents
            WHERE agent_id <> %s
              AND (capabilities::jsonb) ?| %s
            ORDER BY trust_score DESC
            LIMIT 1
            """,
            (winner["agent_id"], related_caps),
        )
        runner_up = cursor.fetchone()

        if runner_up:
            status_note = (
                f", {runner_up['status']}" if runner_up["status"] != "ACTIVE" else ""
            )
            reason = (
                f"Picked {winner['name']} (trust: {winner['trust_score']}) over "
                f"{runner_up['name']} (trust: {runner_up['trust_score']}{status_note}) "
                f"because highest ACTIVE score for capability '{capability}'."
            )
        else:
            reason = (
                f"Picked {winner['name']} (trust: {winner['trust_score']}) because "
                f"highest ACTIVE score for capability '{capability}'."
            )
        return winner, reason
    finally:
        cursor.close()
        conn.close()


def discover_agent(capability: str, min_trust: int = DEFAULT_MIN_TRUST) -> Optional[dict[str, Any]]:
    """Query PostgreSQL for the highest-trust ACTIVE agent matching ``capability``."""
    winner, _ = discover_agent_with_reason(capability=capability, min_trust=min_trust)
    return winner


def _get_agent_auth_record(agent_id: str) -> Optional[dict[str, Any]]:
    """Internal-only lookup for cryptographic signing and signature verification."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT agent_id, name, permissions, public_key_or_secret, status, trust_score
            FROM agents
            WHERE agent_id = %s
            LIMIT 1
            """,
            (agent_id,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        row["permissions"] = _parse_json_field(row["permissions"])
        return row
    finally:
        cursor.close()
        conn.close()


def _log_audit(
    agent_id: Optional[str],
    action: str,
    reason: str,
    trust_delta: int = 0,
    severity: str = "INFO",
) -> dict[str, Any]:
    """Insert an audit record into ``audit_logs`` and return its summary dict."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING log_id
            """,
            (agent_id, action, reason, trust_delta, severity),
        )
        log_id = cursor.fetchone()["log_id"]
        conn.commit()
    finally:
        cursor.close()
        conn.close()

    return {
        "log_id": log_id,
        "agent_id": agent_id,
        "action": action,
        "reason": reason,
        "trust_delta": trust_delta,
        "severity": severity,
    }


def _upsert_task(
    task_id: str,
    description: str,
    requester_id: Optional[str],
    worker_id: Optional[str],
    status: str,
    output_summary: str,
    signature_verified: bool,
) -> None:
    """Insert or update a task receipt in the ``tasks`` table."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO tasks (
                task_id, description, requester_id, worker_id,
                status, output_summary, signature_verified
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (task_id) DO UPDATE SET
                description = EXCLUDED.description,
                requester_id = EXCLUDED.requester_id,
                worker_id = EXCLUDED.worker_id,
                status = EXCLUDED.status,
                output_summary = EXCLUDED.output_summary,
                signature_verified = EXCLUDED.signature_verified
            """,
            (
                task_id,
                description,
                requester_id,
                worker_id,
                status,
                output_summary,
                bool(signature_verified),
            ),
        )
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def _update_task_outcome(
    task_id: str,
    status: str,
    output_summary: str,
    signature_verified: Optional[bool] = None,
) -> None:
    """Update a task's status/summary (and optionally signature_verified flag)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        if signature_verified is None:
            cursor.execute(
                """
                UPDATE tasks
                SET status = %s, output_summary = %s
                WHERE task_id = %s
                """,
                (status, output_summary, task_id),
            )
        else:
            cursor.execute(
                """
                UPDATE tasks
                SET status = %s, output_summary = %s, signature_verified = %s
                WHERE task_id = %s
                """,
                (status, output_summary, bool(signature_verified), task_id),
            )
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def _apply_trust_event(
    agent_id: str,
    delta: int,
    action: str,
    reason: str,
    severity: str,
) -> dict[str, Any]:
    """Commit a single standardized trust adjustment through ``trust_engine.adjust_trust``."""
    conn = get_db_connection()
    try:
        result = adjust_trust(
            conn=conn,
            agent_id=agent_id,
            delta=delta,
            action=action,
            reason=reason,
            severity=severity,
        )
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _identify_actual_token_signer(token: Optional[str]) -> Optional[str]:
    """Best-effort internal check to catch which registered agent signed a forged JWT."""
    if not token:
        return None
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute("SELECT agent_id, public_key_or_secret FROM agents")
        rows = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    for row in rows:
        try:
            verify_agent_token(token, secret=row["public_key_or_secret"])
            return row["agent_id"]
        except (jwt.PyJWTError, ValueError):
            continue
    return None


def _handle_impersonation_attempt(
    task_id: str,
    token: Optional[str],
    expected_agent_id: Optional[str],
    verifier_id: str,
    err: str,
) -> dict[str, Any]:
    """Penalize the real offending signer (if identified) by -40 and log CRITICAL.

    If a forged token cannot be matched to any registered agent's secret, logs
    the CRITICAL event with ``trust_delta=IMPERSONATION_ATTEMPT_DELTA`` without
    draining an innocent victim's trust score.
    """
    actual_signer = _identify_actual_token_signer(token)
    if actual_signer:
        signer_rec = _get_agent_auth_record(actual_signer)
        expected_rec = _get_agent_auth_record(expected_agent_id) if expected_agent_id else None
        signer_name = signer_rec["name"] if signer_rec else actual_signer
        expected_name = expected_rec["name"] if expected_rec else (expected_agent_id or "trusted agent")
        before_score = int(signer_rec["trust_score"]) if signer_rec else 0
        after_score = max(0, min(100, before_score + IMPERSONATION_ATTEMPT_DELTA))
        outcome_label = "BANNED" if after_score <= 0 else ("PROBATION" if after_score < 30 else "ACTIVE")
        reason = (
            f"Blocked {signer_name} ({actual_signer}) claiming to be {expected_name} "
            f"(expected '{expected_agent_id}'): JWT signature mismatch. "
            f"Score dropped {before_score} -> {after_score} ({outcome_label})."
        )
        return _apply_trust_event(
            agent_id=actual_signer,
            delta=IMPERSONATION_ATTEMPT_DELTA,
            action="IMPERSONATION_ATTEMPT",
            reason=reason,
            severity="CRITICAL",
        )

    claimed = peek_token_issuer(token) if token else None
    reason = (
        f"Blocked unverified token claiming to be '{claimed or 'unknown'}' "
        f"(expected '{expected_agent_id}'): JWT signature mismatch. "
        "No registered signer matched, so no honest agent was penalized."
    )
    return _log_audit(
        agent_id=claimed or verifier_id,
        action="IMPERSONATION_ATTEMPT",
        reason=reason,
        trust_delta=IMPERSONATION_ATTEMPT_DELTA,
        severity="CRITICAL",
    )


def _token_preview(token: str) -> str:
    if len(token) <= 24:
        return "***"
    return f"{token[:12]}...{token[-10:]}"


def _verify_handoff_jwt(
    token: Optional[str],
    expected_agent_id: Optional[str] = None,
) -> tuple[bool, Optional[dict[str, Any]], Optional[str]]:
    """Verify a handoff JWT against the issuer's secret stored in PostgreSQL."""
    if not token:
        return False, None, "Missing handoff JWT token."

    claimed_issuer = peek_token_issuer(token)
    if not claimed_issuer:
        return False, None, "Malformed JWT token: unable to read issuer claim."

    issuer_record = _get_agent_auth_record(claimed_issuer)
    if not issuer_record:
        return False, None, f"Unknown token issuer '{claimed_issuer}'."

    if issuer_record["status"] != "ACTIVE":
        return (
            False,
            None,
            f"Token issuer '{claimed_issuer}' is not ACTIVE (status={issuer_record['status']}).",
        )

    try:
        claims = verify_agent_token(token, secret=issuer_record["public_key_or_secret"])
    except (jwt.PyJWTError, ValueError) as exc:
        return False, None, f"JWT signature/claim verification failed for '{claimed_issuer}': {exc}"

    if expected_agent_id and claims.get("agent_id") != expected_agent_id:
        return (
            False,
            None,
            f"Token issuer mismatch: expected '{expected_agent_id}', got '{claims.get('agent_id')}'.",
        )

    return True, claims, None


# ---------------------------------------------------------------------------
# LangGraph Nodes: Scout -> Analyst -> Auditor
# ---------------------------------------------------------------------------

def scout_node(state: WorkflowState) -> dict[str, Any]:
    """Node 1: Discover data_gathering agent, sign handoff JWT, load student + catalog."""
    if is_emergency_stop_active():
        return _emergency_halt_response(state, "scout_node")

    task_id = state["task_id"]
    student_id = state["student_id"]
    min_trust = int(state.get("min_trust", DEFAULT_MIN_TRUST))
    audit_trail = list(state.get("audit_trail", []))
    handoff_tokens = dict(state.get("handoff_tokens", {}))

    scout_agent, discovery_reason = discover_agent_with_reason("data_gathering", min_trust=min_trust)
    if not scout_agent:
        reason = (
            f"[Task {task_id}] No ACTIVE agent with capability 'data_gathering' "
            f"and trust_score >= {min_trust} found."
        )
        audit_trail.append(_log_audit(None, "SCOUT_GATHER", reason, trust_delta=0, severity="CRITICAL"))
        return {
            "scout_data": {"error": reason},
            "handoff_tokens": handoff_tokens,
            "audit_trail": audit_trail,
            "status": "FAILED",
        }

    scout_id = scout_agent["agent_id"]
    auth_record = _get_agent_auth_record(scout_id)
    if not auth_record:
        reason = f"[Task {task_id}] Failed to load signing credentials for '{scout_id}'."
        audit_trail.append(_log_audit(scout_id, "SCOUT_GATHER", reason, trust_delta=0, severity="CRITICAL"))
        return {
            "scout_data": {"agent": scout_agent, "error": reason},
            "handoff_tokens": handoff_tokens,
            "audit_trail": audit_trail,
            "status": "FAILED",
        }

    student_profile = get_student_profile(student_id)
    if not student_profile:
        reason = f"[Task {task_id}] Student profile '{student_id}' not found."
        audit_trail.append(_log_audit(scout_id, "SCOUT_GATHER", reason, trust_delta=0, severity="WARNING"))
        return {
            "scout_data": {"agent": scout_agent, "error": reason},
            "handoff_tokens": handoff_tokens,
            "audit_trail": audit_trail,
            "status": "FAILED",
        }

    catalog = get_course_catalog()
    scout_token = create_agent_token(
        agent_id=scout_id,
        name=scout_agent["name"],
        permissions=scout_agent["permissions"],
        secret=auth_record["public_key_or_secret"],
        extra_claims={"task_id": task_id, "hop": "scout_to_analyst"},
    )

    handoff_tokens["scout_token"] = scout_token
    handoff_tokens["scout_to_analyst"] = {
        "issuer_agent_id": scout_id,
        "issuer_name": scout_agent["name"],
        "token_preview": _token_preview(scout_token),
        "signed": True,
        "verified": False,
        "error": None,
    }

    reason = (
        f"{discovery_reason} Loaded profile for {student_profile['name']} "
        f"({student_profile['tier']}, targets: {', '.join(student_profile['target_courses'])}) "
        f"and {len(catalog)} courses. Signed verified handoff token."
    )
    audit_trail.append(_log_audit(scout_id, "SCOUT_GATHER", reason, trust_delta=0, severity="INFO"))

    return {
        "scout_data": {
            "agent": scout_agent,
            "student_profile": student_profile,
            "catalog": catalog,
        },
        "handoff_tokens": handoff_tokens,
        "audit_trail": audit_trail,
        "status": "SCOUT_DONE",
    }


def analyst_node(state: WorkflowState) -> dict[str, Any]:
    """Node 2: Discover roadmap_planning agent, verify Scout JWT, build roadmap, upsert task."""
    if is_emergency_stop_active():
        scout_agent_id = ((state.get("scout_data") or {}).get("agent") or {}).get("agent_id")
        return _emergency_halt_response(state, "analyst_node", requester_id=scout_agent_id)

    task_id = state["task_id"]
    min_trust = int(state.get("min_trust", DEFAULT_MIN_TRUST))
    scout_data = state.get("scout_data", {})
    audit_trail = list(state.get("audit_trail", []))
    handoff_tokens = dict(state.get("handoff_tokens", {}))

    analyst_agent, discovery_reason = discover_agent_with_reason("roadmap_planning", min_trust=min_trust)
    if not analyst_agent:
        reason = (
            f"[Task {task_id}] No ACTIVE agent with capability 'roadmap_planning' "
            f"and trust_score >= {min_trust} found."
        )
        audit_trail.append(_log_audit(None, "ANALYST_PLAN", reason, trust_delta=0, severity="CRITICAL"))
        return {
            "analyst_roadmap": [],
            "auditor_result": {"error": reason},
            "handoff_tokens": handoff_tokens,
            "audit_trail": audit_trail,
            "status": "FAILED",
        }

    analyst_id = analyst_agent["agent_id"]
    scout_agent = scout_data.get("agent") or {}
    expected_scout_id = scout_agent.get("agent_id")
    student_profile = scout_data.get("student_profile") or {}
    catalog = scout_data.get("catalog") or get_course_catalog()
    description = (
        f"Generate prerequisite-safe study roadmap for {student_profile.get('student_id', state['student_id'])} "
        f"({student_profile.get('name', 'unknown')}) -> {student_profile.get('target_courses', [])}"
    )

    scout_token = handoff_tokens.get("scout_token")
    valid, claims, err = _verify_handoff_jwt(scout_token, expected_agent_id=expected_scout_id)
    handoff_tokens["scout_to_analyst"] = {
        **(handoff_tokens.get("scout_to_analyst") or {}),
        "verified": valid,
        "verified_by": analyst_id,
        "verified_claims_sub": claims.get("sub") if claims else None,
        "error": err,
    }

    if not valid:
        audit_entry = _handle_impersonation_attempt(
            task_id=task_id,
            token=scout_token,
            expected_agent_id=expected_scout_id,
            verifier_id=analyst_id,
            err=err or "Invalid JWT.",
        )
        audit_trail.append(audit_entry)
        _upsert_task(
            task_id=task_id,
            description=description,
            requester_id=expected_scout_id,
            worker_id=analyst_id,
            status="REJECTED",
            output_summary=f"Rejected: invalid Scout JWT signature ({err}).",
            signature_verified=False,
        )
        return {
            "analyst_roadmap": [],
            "auditor_result": {
                "passed": False,
                "reason": audit_entry["reason"],
                "analyst_agent": analyst_agent,
                "trust_delta": IMPERSONATION_ATTEMPT_DELTA,
                "violations": [],
            },
            "handoff_tokens": handoff_tokens,
            "audit_trail": audit_trail,
            "status": "REJECTED",
        }

    roadmap = build_ordered_roadmap(
        completed_courses=student_profile.get("completed_courses", []),
        target_courses=student_profile.get("target_courses", []),
        catalog=catalog,
    )

    auth_record = _get_agent_auth_record(analyst_id)
    if not auth_record:
        reason = f"[Task {task_id}] Failed to load signing credentials for '{analyst_id}'."
        audit_trail.append(_log_audit(analyst_id, "ANALYST_PLAN", reason, trust_delta=0, severity="CRITICAL"))
        return {
            "analyst_roadmap": roadmap,
            "handoff_tokens": handoff_tokens,
            "audit_trail": audit_trail,
            "status": "FAILED",
        }

    analyst_token = create_agent_token(
        agent_id=analyst_id,
        name=analyst_agent["name"],
        permissions=analyst_agent["permissions"],
        secret=auth_record["public_key_or_secret"],
        extra_claims={"task_id": task_id, "hop": "analyst_to_auditor"},
    )
    handoff_tokens["analyst_token"] = analyst_token
    handoff_tokens["analyst_to_auditor"] = {
        "issuer_agent_id": analyst_id,
        "issuer_name": analyst_agent["name"],
        "token_preview": _token_preview(analyst_token),
        "signed": True,
        "verified": False,
        "error": None,
    }

    course_sequence = [step["course_id"] for step in roadmap]
    _upsert_task(
        task_id=task_id,
        description=description,
        requester_id=expected_scout_id,
        worker_id=analyst_id,
        status="PENDING",
        output_summary=f"Draft roadmap ({len(roadmap)} courses): {' -> '.join(course_sequence)}",
        signature_verified=True,
    )

    reason = (
        f"{discovery_reason} Verified handoff from {scout_agent.get('name', expected_scout_id)}. "
        f"Planned {len(roadmap)}-course roadmap ({' -> '.join(course_sequence)}) "
        "and logged verified task receipt."
    )
    audit_trail.append(_log_audit(analyst_id, "ANALYST_PLAN", reason, trust_delta=0, severity="INFO"))

    return {
        "analyst_roadmap": roadmap,
        "auditor_result": {"analyst_agent": analyst_agent},
        "handoff_tokens": handoff_tokens,
        "audit_trail": audit_trail,
        "status": "ANALYST_DONE",
    }


def auditor_node(state: WorkflowState) -> dict[str, Any]:
    """Node 3: Discover fact_check agent, verify Analyst JWT, audit prerequisites, update trust."""
    if is_emergency_stop_active():
        scout_agent_id = ((state.get("scout_data") or {}).get("agent") or {}).get("agent_id")
        worker_agent_id = ((state.get("auditor_result") or {}).get("analyst_agent") or {}).get("agent_id")
        return _emergency_halt_response(
            state, "auditor_node", requester_id=scout_agent_id, worker_id=worker_agent_id
        )

    task_id = state["task_id"]
    min_trust = int(state.get("min_trust", DEFAULT_MIN_TRUST))
    scout_data = state.get("scout_data", {})
    roadmap = state.get("analyst_roadmap", [])
    prior_auditor_result = dict(state.get("auditor_result") or {})
    audit_trail = list(state.get("audit_trail", []))
    handoff_tokens = dict(state.get("handoff_tokens", {}))

    auditor_agent, discovery_reason = discover_agent_with_reason("fact_check", min_trust=min_trust)
    if not auditor_agent:
        reason = (
            f"[Task {task_id}] No ACTIVE agent with capability 'fact_check' "
            f"and trust_score >= {min_trust} found."
        )
        audit_trail.append(_log_audit(None, "AUDITOR_VERIFY", reason, trust_delta=0, severity="CRITICAL"))
        return {
            "auditor_result": {**prior_auditor_result, "error": reason},
            "handoff_tokens": handoff_tokens,
            "audit_trail": audit_trail,
            "status": "FAILED",
        }

    auditor_id = auditor_agent["agent_id"]
    analyst_agent = prior_auditor_result.get("analyst_agent") or {}
    worker_id = analyst_agent.get("agent_id")

    analyst_token = handoff_tokens.get("analyst_token")
    valid, claims, err = _verify_handoff_jwt(analyst_token, expected_agent_id=worker_id)
    handoff_tokens["analyst_to_auditor"] = {
        **(handoff_tokens.get("analyst_to_auditor") or {}),
        "verified": valid,
        "verified_by": auditor_id,
        "verified_claims_sub": claims.get("sub") if claims else None,
        "error": err,
    }

    if not valid:
        audit_entry = _handle_impersonation_attempt(
            task_id=task_id,
            token=analyst_token,
            expected_agent_id=worker_id,
            verifier_id=auditor_id,
            err=err or "Invalid JWT.",
        )
        audit_trail.append(audit_entry)
        _update_task_outcome(
            task_id=task_id,
            status="REJECTED",
            output_summary=f"Rejected: invalid Analyst JWT signature ({err}).",
            signature_verified=False,
        )
        return {
            "auditor_result": {
                **prior_auditor_result,
                "auditor_agent": auditor_agent,
                "passed": False,
                "violations": [],
                "summary": audit_entry["reason"],
                "trust_delta": IMPERSONATION_ATTEMPT_DELTA,
            },
            "handoff_tokens": handoff_tokens,
            "audit_trail": audit_trail,
            "status": "REJECTED",
        }

    student_profile = scout_data.get("student_profile") or {}
    catalog = scout_data.get("catalog") or get_course_catalog()
    check_result = check_roadmap_prerequisites(
        roadmap=roadmap,
        completed_courses=student_profile.get("completed_courses", []),
        catalog=catalog,
    )

    passed = check_result["passed"]
    verdict_status = "COMPLETED" if passed else "REJECTED"
    trust_delta = VERIFIED_TASK_DELTA if passed else FAILED_AUDIT_DELTA
    trust_action = "VERIFIED_TASK" if passed else "FAILED_AUDIT"
    severity = "INFO" if passed else "WARNING"

    course_sequence = " -> ".join(check_result["checked_courses"])
    output_summary = f"{verdict_status}: {check_result['summary']} Roadmap: {course_sequence}"
    _update_task_outcome(
        task_id=task_id,
        status=verdict_status,
        output_summary=output_summary,
    )

    prev_trust = None
    new_trust = None
    worker_name = analyst_agent.get("name") or worker_id or "worker"
    worker_before_score = int(analyst_agent.get("trust_score", 0))
    projected_after = max(0, min(100, worker_before_score + trust_delta))
    if passed:
        reason = (
            f"Auditor approved output from {worker_name} ({worker_id}): "
            f"all {check_result['total_steps']} roadmap step(s) passed prerequisite checks. "
            f"Score rose {worker_before_score} -> {projected_after} (+{trust_delta}). "
            f"({discovery_reason})"
        )
    else:
        status_outcome = (
            "BANNED"
            if projected_after <= 0
            else "AUTO-QUARANTINED to PROBATION"
            if projected_after < 30
            else f"penalty {trust_delta}"
        )
        reason = (
            f"Auditor rejected output from {worker_name} ({worker_id}): "
            f"{len(check_result['violations'])} prerequisite violation(s) failed source check. "
            f"Score dropped {worker_before_score} -> {projected_after} ({status_outcome})."
        )
    if worker_id:
        trust_event = _apply_trust_event(
            agent_id=worker_id,
            delta=trust_delta,
            action=trust_action,
            reason=reason,
            severity=severity,
        )
        prev_trust = trust_event["previous_trust"]
        new_trust = trust_event["new_trust"]
        audit_trail.append(trust_event)
    else:
        audit_trail.append(
            _log_audit(auditor_id, trust_action, reason, trust_delta=trust_delta, severity=severity)
        )

    return {
        "auditor_result": {
            "auditor_agent": auditor_agent,
            "analyst_agent": analyst_agent,
            **check_result,
            "verdict": verdict_status,
            "action": trust_action,
            "worker_agent_id": worker_id,
            "trust_delta": trust_delta,
            "worker_trust_before": prev_trust,
            "worker_trust_after": new_trust,
        },
        "handoff_tokens": handoff_tokens,
        "audit_trail": audit_trail,
        "status": verdict_status,
    }


def _route_after_node(state: WorkflowState) -> str:
    if state.get("status") in {"FAILED", "REJECTED"}:
        return END
    return "continue"


def build_workflow_graph():
    """Compile the strict Scout -> Analyst -> Auditor LangGraph StateGraph."""
    graph = StateGraph(WorkflowState)
    graph.add_node("scout", scout_node)
    graph.add_node("analyst", analyst_node)
    graph.add_node("auditor", auditor_node)

    graph.add_edge(START, "scout")
    graph.add_conditional_edges("scout", _route_after_node, {"continue": "analyst", END: END})
    graph.add_conditional_edges("analyst", _route_after_node, {"continue": "auditor", END: END})
    graph.add_edge("auditor", END)
    return graph.compile()


edtech_workflow = build_workflow_graph()


def run_edtech_workflow(student_id: str, min_trust: int = DEFAULT_MIN_TRUST) -> dict[str, Any]:
    """Execute the Scout -> Analyst -> Auditor workflow and format the API payload."""
    task_id = f"task_{uuid.uuid4().hex[:12]}"
    initial_state: WorkflowState = {
        "task_id": task_id,
        "student_id": student_id,
        "min_trust": min_trust,
        "scout_data": {},
        "analyst_roadmap": [],
        "auditor_result": {},
        "handoff_tokens": {},
        "audit_trail": [],
        "status": "PENDING",
    }

    final_state = edtech_workflow.invoke(initial_state)

    scout_data = final_state.get("scout_data") or {}
    auditor_result = final_state.get("auditor_result") or {}
    handoff_tokens = final_state.get("handoff_tokens") or {}

    discovered_agents = {
        "scout": scout_data.get("agent"),
        "analyst": auditor_result.get("analyst_agent"),
        "auditor": auditor_result.get("auditor_agent"),
    }

    handoff_verification = {
        "scout_to_analyst": handoff_tokens.get("scout_to_analyst"),
        "analyst_to_auditor": handoff_tokens.get("analyst_to_auditor"),
    }

    # Build clean audit verdict without duplicating nested agent objects.
    audit_verdict = {
        k: v
        for k, v in auditor_result.items()
        if k not in {"analyst_agent", "auditor_agent"}
    }

    return {
        "task_id": final_state["task_id"],
        "student_id": final_state["student_id"],
        "student_profile": scout_data.get("student_profile"),
        "status": final_state["status"],
        "discovered_agents": discovered_agents,
        "handoff_verification": handoff_verification,
        "roadmap": final_state.get("analyst_roadmap", []),
        "audit_verdict": audit_verdict,
        "audit_trail": final_state.get("audit_trail", []),
    }
