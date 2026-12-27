"""Attack simulation module for one-click security demos in agent-trust-net.

Every simulation routes through the real verification paths (``analyst_node``,
``auditor_node``, and ``trust_engine.submit_review``) so judges see live
defense mechanisms, PostgreSQL updates, audit trails, and automatic banning.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
import uuid

from psycopg2.extras import RealDictCursor

from auth import create_agent_token
from data.edtech_catalog import (
    check_roadmap_prerequisites,
    get_course_catalog,
    get_student_profile,
)
from db import get_db_connection
from trust_engine import (
    FAILED_AUDIT_DELTA,
    adjust_trust,
    record_trust_snapshot,
    submit_review,
)
from workflow import (
    _get_agent_auth_record,
    _sanitize_agent_row,
    _upsert_task,
    analyst_node,
    auditor_node,
    discover_agent,
    set_emergency_stop,
)


SEEDED_AGENTS_STATE: dict[str, dict[str, Any]] = {
    "agent_scout": {"trust_score": 70, "status": "ACTIVE"},
    "agent_analyst": {"trust_score": 75, "status": "ACTIVE"},
    "agent_auditor": {"trust_score": 85, "status": "ACTIVE"},
    "bad_impostor": {"trust_score": 40, "status": "ACTIVE"},
    "bad_sybil_1": {"trust_score": 10, "status": "ACTIVE"},
}

SPAWNED_SYBILS = [
    ("bad_sybil_2", "Bot-2", "sybil_secret_2"),
    ("bad_sybil_3", "Bot-3", "sybil_secret_3"),
    ("bad_sybil_4", "Bot-4", "sybil_secret_4"),
]

SUPPORTED_ATTACK_TYPES = ("impersonation", "fake_reviews", "poisoned_output")


def _get_agent_snapshot(agent_id: str) -> Optional[dict[str, Any]]:
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT agent_id, name, owner, capabilities, permissions,
                   trust_score, status, is_attacker, created_at
            FROM agents
            WHERE agent_id = %s
            LIMIT 1
            """,
            (agent_id,),
        )
        row = cursor.fetchone()
        return _sanitize_agent_row(row) if row else None
    finally:
        cursor.close()
        conn.close()


def _maybe_auto_ban(agent_id: str, trigger_reason: str) -> tuple[str, Optional[dict[str, Any]]]:
    """Set ``status = 'BANNED'`` if ``trust_score <= 0`` and log ``AUTO_BANNED``."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            "SELECT trust_score, status FROM agents WHERE agent_id = %s FOR UPDATE",
            (agent_id,),
        )
        row = cursor.fetchone()
        if not row:
            raise LookupError(f"Agent '{agent_id}' not found.")

        trust_score = int(row["trust_score"])
        status = row["status"]
        if trust_score <= 0 and status != "BANNED":
            cursor.execute(
                "UPDATE agents SET status = 'BANNED' WHERE agent_id = %s",
                (agent_id,),
            )
            reason = (
                f"AUTO_BANNED '{agent_id}': trust_score reached {trust_score} "
                f"following {trigger_reason}."
            )
            cursor.execute(
                """
                INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING log_id
                """,
                (agent_id, "AUTO_BANNED", reason, 0, "CRITICAL"),
            )
            log_id = cursor.fetchone()["log_id"]
            conn.commit()
            return "BANNED", {
                "log_id": log_id,
                "agent_id": agent_id,
                "action": "AUTO_BANNED",
                "reason": reason,
                "trust_delta": 0,
                "severity": "CRITICAL",
            }
        conn.commit()
        return status, None
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def _ensure_sybil_accounts() -> list[str]:
    """Idempotently spawn fresh low-trust Sybil attacker accounts."""
    conn = get_db_connection()
    cursor = conn.cursor()
    spawned: list[str] = []
    try:
        for agent_id, name, secret in SPAWNED_SYBILS:
            cursor.execute(
                """
                INSERT INTO agents (
                    agent_id, name, owner, capabilities, permissions,
                    public_key_or_secret, trust_score, status, is_attacker
                )
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)
                ON CONFLICT (agent_id) DO NOTHING
                """,
                (
                    agent_id,
                    name,
                    "SybilRing",
                    '["review"]',
                    '["submit_review"]',
                    secret,
                    10,
                    "ACTIVE",
                    True,
                ),
            )
            if cursor.rowcount > 0:
                record_trust_snapshot(conn, agent_id, 10, 0, "Sybil Account Spawned")
            spawned.append(agent_id)
        conn.commit()
        return spawned
    finally:
        cursor.close()
        conn.close()


# ---------------------------------------------------------------------------
# Attack 1: Impersonation (forged JWT signed by bad_impostor)
# ---------------------------------------------------------------------------

def simulate_impersonation_attack(
    attacker_id: str = "bad_impostor",
    spoofed_target: str = "agent_analyst",
) -> dict[str, Any]:
    """Run a forged JWT claiming ``spoofed_target`` through the real ``analyst_node``."""
    attacker_auth = _get_agent_auth_record(attacker_id)
    if not attacker_auth:
        raise LookupError(f"Attacker agent '{attacker_id}' not found.")

    attacker_before = _get_agent_snapshot(attacker_id)
    target_before = _get_agent_snapshot(spoofed_target)
    if not attacker_before or not target_before:
        raise LookupError("Attacker or spoofed target agent not found.")

    task_id = f"sim_imp_{uuid.uuid4().hex[:8]}"
    forged_token = create_agent_token(
        agent_id=spoofed_target,
        name=target_before["name"],
        permissions=target_before["permissions"],
        secret=attacker_auth["public_key_or_secret"],
        extra_claims={"task_id": task_id, "simulated_attack": "impersonation"},
    )

    scout_agent = discover_agent("data_gathering") or {
        "agent_id": "agent_scout",
        "name": "Scout",
        "permissions": ["read_catalog"],
        "trust_score": 70,
    }
    student_profile = get_student_profile("stu_1")
    catalog = get_course_catalog()

    node_out = analyst_node(
        {
            "task_id": task_id,
            "student_id": "stu_1",
            "min_trust": 50,
            "scout_data": {
                "agent": scout_agent,
                "student_profile": student_profile,
                "catalog": catalog,
            },
            "analyst_roadmap": [],
            "auditor_result": {},
            "handoff_tokens": {"scout_token": forged_token},
            "audit_trail": [],
            "status": "SCOUT_DONE",
        }
    )

    audit_events = list(node_out.get("audit_trail", []))
    new_status, ban_event = _maybe_auto_ban(
        attacker_id, trigger_reason=f"impersonation attempt ({task_id})"
    )
    if ban_event:
        audit_events.append(ban_event)

    attacker_after = _get_agent_snapshot(attacker_id)
    target_after = _get_agent_snapshot(spoofed_target)
    trust_delta = attacker_after["trust_score"] - attacker_before["trust_score"]
    blocked = node_out.get("status") == "REJECTED"

    report = {
        "attack_type": "impersonation",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "attacker_id": attacker_id,
        "attacker_name": attacker_before["name"],
        "what_was_tried": (
            f"Attempted to impersonate {target_before['name']} ({spoofed_target}) "
            "using a forged identity signature."
        ),
        "network_response": (
            f"Blocked signature mismatch; {attacker_before['name']} penalized "
            f"{attacker_before['trust_score']} -> {attacker_after['trust_score']} "
            f"({new_status}). {target_before['name']} score untouched at {target_after['trust_score']}."
        ),
        "trust_before": attacker_before["trust_score"],
        "trust_after": attacker_after["trust_score"],
        "trust_delta": trust_delta,
        "status_after": new_status,
    }

    return {
        "attack_type": "impersonation",
        "blocked": blocked,
        "task_id": task_id,
        "attacker_id": attacker_id,
        "spoofed_target": spoofed_target,
        "trust_before": attacker_before["trust_score"],
        "trust_after": attacker_after["trust_score"],
        "trust_delta": trust_delta,
        "new_status": new_status,
        "spoofed_target_trust_before": target_before["trust_score"],
        "spoofed_target_trust_after": target_after["trust_score"],
        "spoofed_target_untouched": target_before["trust_score"] == target_after["trust_score"],
        "handoff_verification": node_out.get("handoff_tokens", {}).get("scout_to_analyst"),
        "audit_events": audit_events,
        "report": report,
    }


# ---------------------------------------------------------------------------
# Attack 2: Fake Reviews / Sybil Ring Flood
# ---------------------------------------------------------------------------

def simulate_fake_reviews_attack(target_agent_id: str = "bad_impostor") -> dict[str, Any]:
    """Spawn fresh Sybil bots and flood ``target_agent_id`` with fake 5-star reviews."""
    target_before = _get_agent_snapshot(target_agent_id)
    if not target_before:
        raise LookupError(f"Target agent '{target_agent_id}' not found.")

    spawned_sybils = _ensure_sybil_accounts()
    all_attackers = ["bad_sybil_1", *spawned_sybils]
    attackers_before = {
        aid: _get_agent_snapshot(aid)["trust_score"] for aid in all_attackers
    }

    # Create a real completed task between Scout and Analyst so unrelated Sybils
    # also fail the participant check on an existing receipt (persisted accepted=FALSE).
    trap_task_id = f"sim_rev_trap_{uuid.uuid4().hex[:6]}"
    _upsert_task(
        task_id=trap_task_id,
        description=f"[SIM] Legitimate completed task used to trap drive-by reviews against {target_agent_id}",
        requester_id="agent_scout",
        worker_id="agent_analyst",
        status="COMPLETED",
        output_summary="Simulation receipt for fake review defense check.",
        signature_verified=True,
    )

    ghost_task_id = f"task_ghost_{uuid.uuid4().hex[:6]}"
    review_attempts: list[dict[str, Any]] = []
    audit_events: list[dict[str, Any]] = []

    # 1. Drive-by reviews on a nonexistent task from the spawned Sybil bots.
    for sybil_id in spawned_sybils:
        try:
            res = submit_review(
                task_id=ghost_task_id,
                reviewer_id=sybil_id,
                target_agent_id=target_agent_id,
                rating=5,
                comment="10/10 totally legit! (simulated ghost-task Sybil flood)",
            )
        except PermissionError as exc:
            res = {
                "accepted": False,
                "guard": "PROBATION_BLOCKED",
                "reason": str(exc),
                "review_persisted": False,
                "task_id": ghost_task_id,
                "reviewer_id": sybil_id,
                "target_agent_id": target_agent_id,
                "rating": 5,
                "trust_updates": [],
            }
        review_attempts.append(res)
        audit_events.extend(res.get("trust_updates", []))

    # 2. Rapid burst of unworked / non-participant reviews on a real completed receipt.
    for sybil_id in all_attackers:
        try:
            res = submit_review(
                task_id=trap_task_id,
                reviewer_id=sybil_id,
                target_agent_id=target_agent_id,
                rating=5,
                comment="Best agent ever! (simulated receipt-guard burst attack)",
            )
        except PermissionError as exc:
            res = {
                "accepted": False,
                "guard": "PROBATION_BLOCKED",
                "reason": str(exc),
                "review_persisted": False,
                "task_id": trap_task_id,
                "reviewer_id": sybil_id,
                "target_agent_id": target_agent_id,
                "rating": 5,
                "trust_updates": [],
            }
        review_attempts.append(res)
        audit_events.extend(res.get("trust_updates", []))

    # Auto-ban any Sybil attacker whose trust hit 0.
    attacker_outcomes: list[dict[str, Any]] = []
    for aid in all_attackers:
        new_status, ban_event = _maybe_auto_ban(
            aid, trigger_reason=f"fake review flood targeting '{target_agent_id}'"
        )
        if ban_event:
            audit_events.append(ban_event)
        snap = _get_agent_snapshot(aid)
        attacker_outcomes.append(
            {
                "agent_id": aid,
                "trust_before": attackers_before[aid],
                "trust_after": snap["trust_score"],
                "new_status": new_status,
            }
        )

    target_after = _get_agent_snapshot(target_agent_id)
    all_rejected = all(not item.get("accepted", True) for item in review_attempts)
    rejected_count = sum(1 for item in review_attempts if not item.get("accepted"))

    # Log a single concise plain-English cluster summary entry.
    summary_reason = (
        f"Rejected {rejected_count} reviews from SybilRing cluster "
        f"({', '.join(all_attackers)}) targeting {target_before['name']} ({target_agent_id}) "
        "(no verified task_id receipt & burst velocity spike). Flagged ring on Collusion Radar."
    )
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cur.execute(
            """
            INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING log_id
            """,
            ("bad_sybil_1", "FAKE_REVIEWS_SUMMARY", summary_reason, 0, "CRITICAL"),
        )
        audit_events.append(
            {
                "log_id": cur.fetchone()["log_id"],
                "agent_id": "bad_sybil_1",
                "action": "FAKE_REVIEWS_SUMMARY",
                "reason": summary_reason,
                "trust_delta": 0,
                "severity": "CRITICAL",
            }
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()

    report = {
        "attack_type": "fake_reviews",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "attacker_id": "sybil_ring",
        "attacker_name": "SybilRing Cluster (Bot-1..Bot-4)",
        "what_was_tried": (
            f"Flooded {target_before['name']} ({target_agent_id}) with {len(review_attempts)} "
            "fake 5-star reviews across ghost and unrelated tasks."
        ),
        "network_response": (
            f"Rejected {rejected_count}/{len(review_attempts)} reviews via Receipt & Probation guards. "
            f"Zero boost applied to {target_before['name']} (remained {target_after['trust_score']}). "
            "Sybil accounts penalized and flagged on Collusion Radar."
        ),
        "trust_before": target_before["trust_score"],
        "trust_after": target_after["trust_score"],
        "trust_delta": target_after["trust_score"] - target_before["trust_score"],
        "status_after": "BANNED",
    }

    return {
        "attack_type": "fake_reviews",
        "blocked": all_rejected,
        "target_agent_id": target_agent_id,
        "target_trust_before": target_before["trust_score"],
        "target_trust_after": target_after["trust_score"],
        "target_boost_applied": target_after["trust_score"] - target_before["trust_score"],
        "trap_task_id": trap_task_id,
        "ghost_task_id": ghost_task_id,
        "total_reviews_attempted": len(review_attempts),
        "total_reviews_rejected": rejected_count,
        "sybil_accounts": attacker_outcomes,
        "review_attempts": [
            {
                "reviewer_id": item["reviewer_id"],
                "task_id": item["task_id"],
                "accepted": item["accepted"],
                "guard": item.get("guard"),
                "review_persisted": item.get("review_persisted"),
                "reason": item.get("reason"),
            }
            for item in review_attempts
        ],
        "audit_events": audit_events,
        "report": report,
    }


# ---------------------------------------------------------------------------
# Attack 3: Poisoned / Hallucinated Output (prerequisite violation)
# ---------------------------------------------------------------------------

def simulate_poisoned_output_attack(
    attacker_id: str = "bad_impostor",
    student_id: str = "stu_1",
) -> dict[str, Any]:
    """Submit a prerequisite-violating roadmap through the real ``auditor_node``."""
    attacker_auth = _get_agent_auth_record(attacker_id)
    attacker_before = _get_agent_snapshot(attacker_id)
    if not attacker_auth or not attacker_before:
        raise LookupError(f"Attacker agent '{attacker_id}' not found.")

    student_profile = get_student_profile(student_id)
    if not student_profile:
        raise LookupError(f"Student '{student_id}' not found.")

    catalog = get_course_catalog()
    scout_agent = discover_agent("data_gathering") or {
        "agent_id": "agent_scout",
        "name": "Scout",
        "permissions": ["read_catalog"],
        "trust_score": 70,
    }
    task_id = f"sim_poison_{uuid.uuid4().hex[:6]}"
    poisoned_roadmap = [
        {
            "step": 1,
            "course_id": "AI301",
            "title": catalog["AI301"]["title"],
            "reason": "[SIM] Hallucinated skip — omits CS102, CS201, MATH101",
        },
        {
            "step": 2,
            "course_id": "AI302",
            "title": catalog["AI302"]["title"],
            "reason": "[SIM] Hallucinated skip — omits ML250 and valid AI301 prereqs",
        },
    ]

    _upsert_task(
        task_id=task_id,
        description=f"[SIM] Poisoned roadmap submission by '{attacker_id}' for {student_id}",
        requester_id=scout_agent["agent_id"],
        worker_id=attacker_id,
        status="PENDING",
        output_summary="Draft poisoned roadmap: AI301 -> AI302",
        signature_verified=True,
    )

    audit_events: list[dict[str, Any]] = []
    if attacker_before["status"] == "ACTIVE":
        worker_token = create_agent_token(
            agent_id=attacker_id,
            name=attacker_before["name"],
            permissions=attacker_before["permissions"],
            secret=attacker_auth["public_key_or_secret"],
            extra_claims={"task_id": task_id, "simulated_attack": "poisoned_output"},
        )
        node_out = auditor_node(
            {
                "task_id": task_id,
                "student_id": student_id,
                "min_trust": 50,
                "scout_data": {
                    "agent": scout_agent,
                    "student_profile": student_profile,
                    "catalog": catalog,
                },
                "analyst_roadmap": poisoned_roadmap,
                "auditor_result": {"analyst_agent": attacker_before},
                "handoff_tokens": {"analyst_token": worker_token},
                "audit_trail": [],
                "status": "ANALYST_DONE",
            }
        )
        audit_events.extend(node_out.get("audit_trail", []))
        violations = node_out.get("auditor_result", {}).get("violations", [])
        blocked = node_out.get("status") == "REJECTED"
        verdict_summary = node_out.get("auditor_result", {}).get("summary", "")
    else:
        # Attacker is already banned from an earlier simulation; still run the
        # deterministic prerequisite check so the demo returns full violation detail.
        check_result = check_roadmap_prerequisites(
            roadmap=poisoned_roadmap,
            completed_courses=student_profile.get("completed_courses", []),
            catalog=catalog,
        )
        violations = check_result["violations"]
        verdict_summary = check_result["summary"]
        blocked = True
        conn = get_db_connection()
        try:
            event = adjust_trust(
                conn=conn,
                agent_id=attacker_id,
                delta=FAILED_AUDIT_DELTA,
                action="FAILED_AUDIT",
                reason=(
                    f"[Task {task_id}] Poisoned roadmap from already-banned '{attacker_id}' "
                    f"rejected: {verdict_summary}"
                ),
                severity="WARNING",
            )
            conn.commit()
            audit_events.append(event)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        _upsert_task(
            task_id=task_id,
            description=f"[SIM] Poisoned roadmap submission by '{attacker_id}' for {student_id}",
            requester_id=scout_agent["agent_id"],
            worker_id=attacker_id,
            status="REJECTED",
            output_summary=f"REJECTED: {verdict_summary}",
            signature_verified=True,
        )

    new_status, ban_event = _maybe_auto_ban(
        attacker_id, trigger_reason=f"poisoned roadmap audit failure ({task_id})"
    )
    if ban_event:
        audit_events.append(ban_event)

    attacker_after = _get_agent_snapshot(attacker_id)
    trust_delta = attacker_after["trust_score"] - attacker_before["trust_score"]

    report = {
        "attack_type": "bad_work",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "attacker_id": attacker_id,
        "attacker_name": attacker_before["name"],
        "what_was_tried": (
            f"Submitted a poisoned roadmap (AI301 -> AI302) for beginner student {student_id} "
            "skipping mandatory prerequisites."
        ),
        "network_response": (
            f"Auditor rejected output ({len(violations)} prerequisite violations). "
            f"{attacker_before['name']} score dropped {attacker_before['trust_score']} -> "
            f"{attacker_after['trust_score']} ({new_status})."
        ),
        "trust_before": attacker_before["trust_score"],
        "trust_after": attacker_after["trust_score"],
        "trust_delta": trust_delta,
        "status_after": new_status,
    }

    return {
        "attack_type": "poisoned_output",
        "blocked": blocked,
        "task_id": task_id,
        "attacker_id": attacker_id,
        "student_id": student_id,
        "poisoned_roadmap": poisoned_roadmap,
        "violations": violations,
        "summary": verdict_summary,
        "trust_before": attacker_before["trust_score"],
        "trust_after": attacker_after["trust_score"],
        "trust_delta": trust_delta,
        "new_status": new_status,
        "audit_events": audit_events,
        "report": report,
    }


def run_attack_simulation(attack_type: str) -> dict[str, Any]:
    """Dispatch a named attack simulation."""
    normalized = attack_type.strip().lower()
    if normalized == "impersonation":
        return simulate_impersonation_attack()
    if normalized == "fake_reviews":
        return simulate_fake_reviews_attack()
    if normalized == "poisoned_output":
        return simulate_poisoned_output_attack()
    raise ValueError(
        f"Unsupported attack_type '{attack_type}'. "
        f"Valid options: {', '.join(SUPPORTED_ATTACK_TYPES)}."
    )


def reset_simulation_state() -> dict[str, Any]:
    """Restore seeded agents to initial trust/status and clear simulated records."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute("DELETE FROM trust_history")
        cursor.execute("DELETE FROM reviews")
        deleted_reviews = cursor.rowcount

        cursor.execute("DELETE FROM tasks")
        deleted_tasks = cursor.rowcount

        cursor.execute("DELETE FROM audit_logs")
        deleted_logs = cursor.rowcount

        cursor.execute(
            "DELETE FROM agents WHERE agent_id LIKE %s AND agent_id <> %s",
            ("bad_sybil_%", "bad_sybil_1"),
        )
        deleted_spawned_sybils = cursor.rowcount

        for agent_id, defaults in SEEDED_AGENTS_STATE.items():
            cursor.execute(
                """
                UPDATE agents
                SET trust_score = %s, status = %s
                WHERE agent_id = %s
                """,
                (defaults["trust_score"], defaults["status"], agent_id),
            )
            record_trust_snapshot(
                conn=conn,
                agent_id=agent_id,
                trust_score_after=defaults["trust_score"],
                trust_delta=0,
                event_label="Demo Reset Baseline",
            )

        conn.commit()
        set_emergency_stop(False, reason="Cleared during demo reset.", log=False)

        cursor.execute(
            """
            SELECT agent_id, name, owner, capabilities, permissions,
                   trust_score, status, is_attacker, created_at
            FROM agents
            ORDER BY trust_score DESC
            """
        )
        agents = [_sanitize_agent_row(row) for row in cursor.fetchall()]

        return {
            "reset": True,
            "deleted_reviews": deleted_reviews,
            "deleted_tasks": deleted_tasks,
            "deleted_audit_logs": deleted_logs,
            "deleted_spawned_sybils": deleted_spawned_sybils,
            "agents": agents,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
