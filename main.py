"""FastAPI application for agent-trust-net autonomous discovery and teamwork."""

from __future__ import annotations

from datetime import datetime, timezone
import os
import re
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

from data.edtech_catalog import get_student_profile, list_student_profiles
from db import ensure_schema_extensions, get_db_connection
from simulator import (
    SUPPORTED_ATTACK_TYPES,
    reset_simulation_state,
    run_attack_simulation,
)
from trust_engine import (
    FAILED_AUDIT_DELTA,
    FAKE_REVIEW_ATTEMPT_DELTA,
    IMPERSONATION_ATTEMPT_DELTA,
    INACTIVITY_DECAY_DAYS,
    MAX_REVIEWS_PER_DAY,
    MAX_REVIEWS_PER_PAIR_IN_WINDOW,
    MAX_REVIEW_RAW_DELTA,
    MIN_MUTUAL_REVIEWS_TO_FLAG_SYBIL,
    PROBATION_THRESHOLD,
    REVIEW_WINDOW_MINUTES,
    SYBIL_CLUSTER_FLAG_DELTA,
    VERIFIED_TASK_DELTA,
    enrich_agents_with_metrics,
    submit_review,
)
from workflow import (
    DEFAULT_MIN_TRUST,
    _sanitize_agent_row,
    discover_agent,
    discover_agent_with_reason,
    get_emergency_stop_state,
    run_edtech_workflow,
    set_emergency_stop,
)

app = FastAPI(
    title="agent-trust-net",
    description="Autonomous agent discovery, JWT handoff verification, and LangGraph task teamwork.",
    version="1.1.0",
)


@app.on_event("startup")
def startup_migrate() -> None:
    """Safely apply idempotent schema extensions (PROBATION + trust_history)."""
    try:
        ensure_schema_extensions()
    except Exception:
        # Allow app to start even if DB is temporarily unreachable; requests surface real errors.
        pass

cors_origins_env = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
allowed_origins = [origin.strip() for origin in cors_origins_env.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TaskRunRequest(BaseModel):
    student_id: str = Field(..., examples=["stu_1"])
    min_trust: int = Field(default=DEFAULT_MIN_TRUST, ge=0, le=100)


class ReviewRequest(BaseModel):
    task_id: str = Field(..., min_length=1)
    reviewer_id: str = Field(..., min_length=1)
    target_agent_id: str = Field(..., min_length=1)
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(default="")


class AgentStatusRequest(BaseModel):
    status: Literal["ACTIVE", "PROBATION", "PAUSED", "BANNED"]
    reason: str = Field(default="")


class EmergencyStopRequest(BaseModel):
    active: bool
    reason: str = Field(default="")


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key, value in out.items():
        if isinstance(value, datetime):
            out[key] = value.isoformat()
    return out


@app.get("/")
def root() -> dict[str, Any]:
    return {
        "service": "agent-trust-net",
        "status": "ok",
        "workflow": "Scout -> Analyst -> Auditor (LangGraph)",
    }


@app.get("/agents")
def list_agents() -> list[dict[str, Any]]:
    """List all registered agents with rate-limit and decay metrics (secrets stripped)."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT agent_id, name, owner, capabilities, permissions,
                   trust_score, status, is_attacker, created_at
            FROM agents
            ORDER BY trust_score DESC
            """
        )
        agents = [_sanitize_agent_row(row) for row in cursor.fetchall()]
        return enrich_agents_with_metrics(conn, agents)
    finally:
        cursor.close()
        conn.close()


@app.get("/agents/trust-history")
def get_trust_history(
    agent_id: str | None = Query(default=None),
    limit: int = Query(default=300, ge=1, le=1000),
) -> dict[str, Any]:
    """Return time-ordered trust score snapshots per agent for charting."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT agent_id, name, status, is_attacker
            FROM agents
            ORDER BY trust_score DESC
            """
        )
        agent_meta = {row["agent_id"]: row for row in cursor.fetchall()}

        if agent_id:
            if agent_id not in agent_meta:
                raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
            cursor.execute(
                """
                SELECT id, agent_id, trust_score_after, trust_delta, event_label, created_at
                FROM trust_history
                WHERE agent_id = %s
                ORDER BY id ASC
                LIMIT %s
                """,
                (agent_id, limit),
            )
        else:
            cursor.execute(
                """
                SELECT id, agent_id, trust_score_after, trust_delta, event_label, created_at
                FROM trust_history
                ORDER BY id ASC
                LIMIT %s
                """,
                (limit,),
            )

        rows = cursor.fetchall()
        series_map: dict[str, dict[str, Any]] = {}
        events: list[dict[str, Any]] = []

        for aid, meta in agent_meta.items():
            if agent_id and aid != agent_id:
                continue
            series_map[aid] = {
                "agent_id": aid,
                "name": meta["name"],
                "status": meta["status"],
                "is_attacker": bool(meta["is_attacker"]),
                "points": [],
            }

        for row in rows:
            aid = row["agent_id"]
            if aid not in series_map:
                continue
            point = {
                "id": int(row["id"]),
                "agent_id": aid,
                "trust_score_after": int(row["trust_score_after"]),
                "trust_delta": int(row["trust_delta"]),
                "event_label": row["event_label"],
                "created_at": (
                    row["created_at"].isoformat()
                    if isinstance(row["created_at"], datetime)
                    else row["created_at"]
                ),
            }
            series_map[aid]["points"].append(point)
            if point["trust_delta"] != 0:
                events.append(point)

        return {
            "probation_threshold": PROBATION_THRESHOLD,
            "series": list(series_map.values()),
            "events": events,
        }
    finally:
        cursor.close()
        conn.close()


@app.get("/agents/discover")
def discover_trusted_agent(
    capability: str = Query(..., min_length=1, description="Required agent capability"),
    min_trust: int = Query(default=DEFAULT_MIN_TRUST, ge=0, le=100),
) -> dict[str, Any]:
    """Return the highest-trust ACTIVE agent matching ``capability`` and log why."""
    agent, reason = discover_agent_with_reason(capability=capability, min_trust=min_trust)
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                agent["agent_id"] if agent else None,
                "AGENT_DISCOVERY",
                reason,
                0,
                "INFO" if agent else "WARNING",
            ),
        )
        conn.commit()
    finally:
        cursor.close()
        conn.close()

    if not agent:
        raise HTTPException(status_code=404, detail=reason)
    return {**agent, "selection_reason": reason}


@app.get("/students")
def get_students() -> list[dict[str, Any]]:
    """List synthetic EdTech student profiles available for roadmap planning."""
    return list_student_profiles()


@app.get("/agents/{agent_id}")
def get_single_agent(agent_id: str) -> dict[str, Any]:
    """Return a single agent profile with daily review rate-limit and decay metrics."""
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
        if not row:
            raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
        return enrich_agents_with_metrics(conn, [_sanitize_agent_row(row)])[0]
    finally:
        cursor.close()
        conn.close()


@app.post("/agents/{agent_id}/approve")
def approve_agent(agent_id: str) -> dict[str, Any]:
    """Human-control endpoint to approve/restore an agent out of PROBATION to ACTIVE."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            "SELECT agent_id, name, status, trust_score FROM agents WHERE agent_id = %s FOR UPDATE",
            (agent_id,),
        )
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")

        previous_status = existing["status"]
        cursor.execute(
            "UPDATE agents SET status = 'ACTIVE' WHERE agent_id = %s",
            (agent_id,),
        )
        reason = (
            f"Operator approved and restored '{agent_id}' from {previous_status} to ACTIVE "
            f"(trust_score={existing['trust_score']})."
        )
        cursor.execute(
            """
            INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (agent_id, "ADMIN_APPROVED", reason, 0, "INFO"),
        )
        conn.commit()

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
        return enrich_agents_with_metrics(conn, [_sanitize_agent_row(cursor.fetchone())])[0]
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@app.post("/agents/{agent_id}/status")
def update_agent_status(agent_id: str, payload: AgentStatusRequest) -> dict[str, Any]:
    """Per-agent kill switch: set status to ACTIVE, PROBATION, PAUSED, or BANNED and audit it."""
    severity_map = {
        "ACTIVE": "INFO",
        "PROBATION": "WARNING",
        "PAUSED": "WARNING",
        "BANNED": "CRITICAL",
    }
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            "SELECT agent_id, status FROM agents WHERE agent_id = %s FOR UPDATE",
            (agent_id,),
        )
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")

        previous_status = existing["status"]
        cursor.execute(
            "UPDATE agents SET status = %s WHERE agent_id = %s",
            (payload.status, agent_id),
        )
        note = payload.reason.strip()
        audit_reason = f"Admin changed '{agent_id}' status from {previous_status} to {payload.status}."
        if note:
            audit_reason += f" Reason: {note}"

        cursor.execute(
            """
            INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (agent_id, "ADMIN_STATUS_CHANGE", audit_reason, 0, severity_map[payload.status]),
        )
        conn.commit()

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
        return enrich_agents_with_metrics(conn, [_sanitize_agent_row(cursor.fetchone())])[0]
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@app.get("/system/status")
def get_system_status() -> dict[str, Any]:
    """Return global Emergency Stop state."""
    return {
        "emergency_stop": get_emergency_stop_state(),
    }


@app.post("/system/emergency-stop")
def toggle_emergency_stop(payload: EmergencyStopRequest) -> dict[str, Any]:
    """Engage or clear the global Emergency Stop flag immediately."""
    state = set_emergency_stop(active=payload.active, reason=payload.reason, log=True)
    return {
        "emergency_stop": state,
    }


@app.get("/graph/trust")
def get_trust_graph() -> dict[str, Any]:
    """Return nodes and directed edges for Trust Graph & Collusion Radar visualization."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT agent_id, name, trust_score, status, is_attacker
            FROM agents
            ORDER BY trust_score DESC
            """
        )
        raw_agents = cursor.fetchall()
        node_ids = {row["agent_id"] for row in raw_agents}

        # Pull audit_logs flags for Sybil pairs, fake-review blocks, and impersonation attempts.
        cursor.execute(
            """
            SELECT log_id, agent_id, action, reason, severity, created_at
            FROM audit_logs
            WHERE action IN ('SYBIL_CLUSTER_FLAGGED', 'IMPERSONATION_ATTEMPT', 'FAKE_REVIEW_BLOCKED')
            ORDER BY log_id DESC
            """
        )
        flagged_logs = cursor.fetchall()
        sybil_pairs: set[frozenset[str]] = set()
        sybil_nodes: set[str] = set()
        impersonation_edges: list[dict[str, Any]] = []
        synthetic_collusion_edges: list[dict[str, Any]] = []
        seen_imp_pairs: set[tuple[str, str]] = set()
        seen_fake_pairs: set[tuple[str, str]] = set()

        for log in flagged_logs:
            reason = log.get("reason") or ""
            if log["action"] == "SYBIL_CLUSTER_FLAGGED":
                match = re.search(r"between '([^']+)' and '([^']+)'", reason)
                if match:
                    a, b = match.group(1), match.group(2)
                    sybil_pairs.add(frozenset((a, b)))
                    sybil_nodes.update((a, b))
            elif log["action"] == "FAKE_REVIEW_BLOCKED":
                match = re.search(r"\(([^ )]+)\s*->\s*([^ )]+)\)", reason)
                if match:
                    src_id, tgt_id = match.group(1), match.group(2)
                    if src_id in node_ids:
                        sybil_nodes.add(src_id)
                    if src_id in node_ids and tgt_id in node_ids and src_id != tgt_id:
                        pair = (src_id, tgt_id)
                        if pair not in seen_fake_pairs:
                            seen_fake_pairs.add(pair)
                            synthetic_collusion_edges.append(
                                {
                                    "id": f"fake_{log['log_id']}",
                                    "source": src_id,
                                    "target": tgt_id,
                                    "type": "review",
                                    "rating": 5,
                                    "accepted": False,
                                    "flagged_collusion": True,
                                    "suspicious": True,
                                    "flagged": True,
                                    "reason": "No verified task receipt / velocity burst",
                                    "label": "Blocked fake review (no verified receipt)",
                                }
                            )
            elif log["action"] == "IMPERSONATION_ATTEMPT":
                source_id = log.get("agent_id")
                match = re.search(r"expected(?:\s+issuer)?[= ]+'([^']+)'", reason)
                target_id = match.group(1) if match else None
                if source_id in node_ids and target_id in node_ids and source_id != target_id:
                    pair_key = (source_id, target_id)
                    if pair_key not in seen_imp_pairs:
                        seen_imp_pairs.add(pair_key)
                        impersonation_edges.append(
                            {
                                "id": f"imp_{log['log_id']}",
                                "source": source_id,
                                "target": target_id,
                                "type": "impersonation",
                                "status": "BLOCKED",
                                "verified": False,
                                "flagged_collusion": True,
                                "suspicious": True,
                                "flagged": True,
                                "reason": "Forged identity signature rejected",
                                "label": f"Impersonation blocked ({source_id} -> {target_id})",
                            }
                        )

        nodes = [
            {
                "id": row["agent_id"],
                "agent_id": row["agent_id"],
                "name": row["name"],
                "trust_score": int(row["trust_score"]),
                "status": row["status"],
                "is_attacker": bool(row["is_attacker"]),
                "flagged_sybil": row["agent_id"] in sybil_nodes,
            }
            for row in raw_agents
        ]

        cursor.execute(
            """
            SELECT task_id, requester_id, worker_id, status, signature_verified, created_at
            FROM tasks
            WHERE requester_id IS NOT NULL AND worker_id IS NOT NULL
            ORDER BY created_at DESC
            LIMIT 100
            """
        )
        edges: list[dict[str, Any]] = []
        for row in cursor.fetchall():
            if row["requester_id"] not in node_ids or row["worker_id"] not in node_ids:
                continue
            verified = bool(row["signature_verified"])
            flagged = (row["status"] == "REJECTED") or (not verified)
            edges.append(
                {
                    "id": f"task_{row['task_id']}",
                    "task_id": row["task_id"],
                    "source": row["requester_id"],
                    "target": row["worker_id"],
                    "type": "task",
                    "status": row["status"],
                    "verified": verified,
                    "flagged_collusion": False,
                    "suspicious": flagged,
                    "flagged": flagged,
                    "reason": (
                        "Verified task handoff"
                        if not flagged
                        else "Task rejected or unverified signature"
                    ),
                    "label": f"Task {row['status']} ({'Verified' if verified else 'Unverified'})",
                }
            )

        cursor.execute(
            """
            SELECT review_id, task_id, reviewer_id, target_agent_id, rating, accepted, created_at
            FROM reviews
            ORDER BY review_id DESC
            LIMIT 150
            """
        )
        existing_flagged_review_pairs: set[tuple[str, str]] = set()
        for row in cursor.fetchall():
            if row["reviewer_id"] not in node_ids or row["target_agent_id"] not in node_ids:
                continue
            accepted = bool(row["accepted"])
            in_sybil_pair = frozenset((row["reviewer_id"], row["target_agent_id"])) in sybil_pairs
            flagged_collusion = (not accepted) or in_sybil_pair
            if flagged_collusion:
                existing_flagged_review_pairs.add((row["reviewer_id"], row["target_agent_id"]))
            status_text = "Accepted" if accepted else "Blocked"
            reason_text = "Verified peer review"
            if in_sybil_pair:
                status_text = "Collusion flagged"
                reason_text = "Mutual-rating collusion ring detected"
            elif not accepted:
                reason_text = "No verified task receipt / velocity burst"
            edges.append(
                {
                    "id": f"rev_{row['review_id']}",
                    "review_id": row["review_id"],
                    "task_id": row["task_id"],
                    "source": row["reviewer_id"],
                    "target": row["target_agent_id"],
                    "type": "review",
                    "rating": int(row["rating"]) if row["rating"] is not None else None,
                    "accepted": accepted,
                    "flagged_collusion": flagged_collusion,
                    "suspicious": flagged_collusion,
                    "flagged": flagged_collusion,
                    "reason": reason_text,
                    "label": f"Review {row['rating']}/5 ({status_text})",
                }
            )

        for synth in synthetic_collusion_edges:
            if (synth["source"], synth["target"]) not in existing_flagged_review_pairs:
                edges.append(synth)

        edges.extend(impersonation_edges)

        return {
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "total_nodes": len(nodes),
                "total_edges": len(edges),
                "flagged_edges": sum(1 for e in edges if e["flagged"]),
                "sybil_nodes": len(sybil_nodes),
            },
        }
    finally:
        cursor.close()
        conn.close()


@app.post("/tasks/run")
def run_task(payload: TaskRunRequest) -> dict[str, Any]:
    """Execute the Scout -> Analyst -> Auditor LangGraph workflow for a student."""
    stop_state = get_emergency_stop_state()
    if stop_state["active"]:
        raise HTTPException(
            status_code=423,
            detail=(
                "Global Emergency Stop is active. Task execution is locked. "
                f"Reason: {stop_state.get('reason') or 'Engaged by operator.'}"
            ),
        )

    if get_student_profile(payload.student_id) is None:
        raise HTTPException(
            status_code=404,
            detail=f"Student '{payload.student_id}' not found. Valid IDs: stu_1, stu_2, stu_3.",
        )

    result = run_edtech_workflow(
        student_id=payload.student_id,
        min_trust=payload.min_trust,
    )
    return result


@app.get("/tasks")
def list_tasks(limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, Any]]:
    """List recent tasks recorded in PostgreSQL."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT task_id, description, requester_id, worker_id,
                   status, output_summary, signature_verified, created_at
            FROM tasks
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = []
        for row in cursor.fetchall():
            item = _serialize_row(row)
            item["signature_verified"] = bool(item["signature_verified"])
            rows.append(item)
        return rows
    finally:
        cursor.close()
        conn.close()


@app.get("/tasks/{task_id}")
def get_task(task_id: str) -> dict[str, Any]:
    """Fetch a single task receipt by ``task_id``."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT task_id, description, requester_id, worker_id,
                   status, output_summary, signature_verified, created_at
            FROM tasks
            WHERE task_id = %s
            LIMIT 1
            """,
            (task_id,),
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
        item = _serialize_row(row)
        item["signature_verified"] = bool(item["signature_verified"])
        return item
    finally:
        cursor.close()
        conn.close()


@app.get("/audit-logs")
def list_audit_logs(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    """Return recent audit logs from PostgreSQL."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT log_id, agent_id, action, reason, trust_delta, severity, created_at
            FROM audit_logs
            ORDER BY log_id DESC
            LIMIT %s
            """,
            (limit,),
        )
        return [_serialize_row(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        conn.close()


@app.post("/reviews")
def create_review(payload: ReviewRequest) -> dict[str, Any]:
    """Submit a receipt-backed, anti-cheat, trust-weighted peer review."""
    try:
        return submit_review(
            task_id=payload.task_id,
            reviewer_id=payload.reviewer_id,
            target_agent_id=payload.target_agent_id,
            rating=payload.rating,
            comment=payload.comment,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/reviews")
def list_reviews(
    limit: int = Query(default=50, ge=1, le=200),
    task_id: str | None = Query(default=None),
    accepted: bool | None = Query(default=None),
) -> list[dict[str, Any]]:
    """List recent peer reviews (both accepted and blocked attempts)."""
    clauses: list[str] = []
    params: list[Any] = []
    if task_id is not None:
        clauses.append("task_id = %s")
        params.append(task_id)
    if accepted is not None:
        clauses.append("accepted = %s")
        params.append(bool(accepted))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            f"""
            SELECT review_id, task_id, reviewer_id, target_agent_id,
                   rating, comment, accepted, created_at
            FROM reviews
            {where_sql}
            ORDER BY review_id DESC
            LIMIT %s
            """,
            tuple(params),
        )
        rows = []
        for row in cursor.fetchall():
            item = _serialize_row(row)
            item["accepted"] = bool(item["accepted"])
            rows.append(item)
        return rows
    finally:
        cursor.close()
        conn.close()


@app.get("/trust/policy")
def get_trust_policy() -> dict[str, Any]:
    """Expose the standardized trust deltas and anti-cheat thresholds."""
    return {
        "deltas": {
            "VERIFIED_TASK": VERIFIED_TASK_DELTA,
            "FAILED_AUDIT": FAILED_AUDIT_DELTA,
            "IMPERSONATION_ATTEMPT": IMPERSONATION_ATTEMPT_DELTA,
            "FAKE_REVIEW_BLOCKED": FAKE_REVIEW_ATTEMPT_DELTA,
            "SYBIL_CLUSTER_FLAGGED": SYBIL_CLUSTER_FLAG_DELTA,
        },
        "review_anti_cheat": {
            "window_minutes": REVIEW_WINDOW_MINUTES,
            "max_reviews_per_pair_in_window": MAX_REVIEWS_PER_PAIR_IN_WINDOW,
            "max_reviews_per_day": MAX_REVIEWS_PER_DAY,
            "probation_threshold": PROBATION_THRESHOLD,
            "inactivity_decay_days": INACTIVITY_DECAY_DAYS,
            "min_mutual_reviews_to_flag_sybil": MIN_MUTUAL_REVIEWS_TO_FLAG_SYBIL,
            "weight_formula": "weight = reviewer_trust / 100.0",
            "delta_formula": f"trust_delta = round(((rating - 3) * {MAX_REVIEW_RAW_DELTA // 2}) * weight)",
        },
    }


@app.post("/simulate/attack/{attack_type}")
def simulate_attack(attack_type: str) -> dict[str, Any]:
    """Trigger a live attack simulation routed through real defense middleware."""
    try:
        return run_attack_simulation(attack_type)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/simulate/reset")
def reset_simulation() -> dict[str, Any]:
    """Reset the database to its clean seeded state for demo reruns."""
    return reset_simulation_state()


@app.get("/reports/latest-attacks")
def get_latest_attack_reports(limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
    """Return structured, exportable JSON attack reports derived from audit_logs & agents."""
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            "SELECT agent_id, name, status, trust_score FROM agents"
        )
        agents_meta = {row["agent_id"]: row for row in cursor.fetchall()}

        cursor.execute(
            """
            SELECT log_id, agent_id, action, reason, trust_delta, severity, created_at
            FROM audit_logs
            WHERE action IN (
                'IMPERSONATION_ATTEMPT',
                'FAKE_REVIEWS_SUMMARY',
                'FAKE_REVIEW_BLOCKED',
                'SYBIL_CLUSTER_FLAGGED',
                'FAILED_AUDIT'
            )
            ORDER BY log_id DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cursor.fetchall()
        reports: list[dict[str, Any]] = []
        for row in rows:
            action = row["action"]
            aid = row.get("agent_id")
            meta = agents_meta.get(aid) or {}
            reason = row.get("reason") or ""
            delta = int(row.get("trust_delta") or 0)

            match = re.search(r"(\d+)\s*->\s*(\d+)", reason)
            if match:
                trust_before = int(match.group(1))
                trust_after = int(match.group(2))
            else:
                trust_after = int(meta.get("trust_score", 0))
                trust_before = max(0, min(100, trust_after - delta))

            if action == "IMPERSONATION_ATTEMPT":
                attack_type = "impersonation"
                what_tried = "Attempted to impersonate a trusted agent with a forged signature."
            elif action in {"FAKE_REVIEWS_SUMMARY", "FAKE_REVIEW_BLOCKED", "SYBIL_CLUSTER_FLAGGED"}:
                attack_type = "fake_reviews"
                what_tried = "Attempted unverified fake-review or mutual-rating boost."
            else:
                attack_type = "bad_work"
                what_tried = "Submitted invalid work violating domain prerequisites."

            reports.append(
                {
                    "attack_type": attack_type,
                    "timestamp": (
                        row["created_at"].isoformat()
                        if isinstance(row["created_at"], datetime)
                        else row["created_at"]
                    ),
                    "attacker_id": aid,
                    "attacker_name": meta.get("name") or aid or "Unknown",
                    "what_was_tried": what_tried,
                    "network_response": reason,
                    "trust_before": trust_before,
                    "trust_after": trust_after,
                    "trust_delta": delta,
                    "status_after": meta.get("status") or "UNKNOWN",
                }
            )

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "count": len(reports),
            "reports": reports,
        }
    finally:
        cursor.close()
        conn.close()


@app.get("/simulate/attacks")
def list_supported_attacks() -> dict[str, Any]:
    """List available one-click attack simulations."""
    return {"attack_types": list(SUPPORTED_ATTACK_TYPES)}
