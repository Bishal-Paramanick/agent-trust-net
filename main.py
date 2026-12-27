"""FastAPI application for agent-trust-net autonomous discovery and teamwork."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from data.edtech_catalog import get_student_profile, list_student_profiles
from db import get_db_connection
from simulator import (
    SUPPORTED_ATTACK_TYPES,
    reset_simulation_state,
    run_attack_simulation,
)
from trust_engine import (
    FAILED_AUDIT_DELTA,
    FAKE_REVIEW_ATTEMPT_DELTA,
    IMPERSONATION_ATTEMPT_DELTA,
    MAX_REVIEWS_PER_PAIR_IN_WINDOW,
    MAX_REVIEW_RAW_DELTA,
    MIN_MUTUAL_REVIEWS_TO_FLAG_SYBIL,
    REVIEW_WINDOW_MINUTES,
    SYBIL_CLUSTER_FLAG_DELTA,
    VERIFIED_TASK_DELTA,
    submit_review,
)
from workflow import (
    DEFAULT_MIN_TRUST,
    _sanitize_agent_row,
    discover_agent,
    run_edtech_workflow,
)

app = FastAPI(
    title="agent-trust-net",
    description="Autonomous agent discovery, JWT handoff verification, and LangGraph task teamwork.",
    version="1.0.0",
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
    """List all registered agents without exposing secrets."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT agent_id, name, owner, capabilities, permissions,
                   trust_score, status, is_attacker, created_at
            FROM agents
            ORDER BY trust_score DESC
            """
        )
        return [_sanitize_agent_row(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        conn.close()


@app.get("/agents/discover")
def discover_trusted_agent(
    capability: str = Query(..., min_length=1, description="Required agent capability"),
    min_trust: int = Query(default=DEFAULT_MIN_TRUST, ge=0, le=100),
) -> dict[str, Any]:
    """Return the highest-trust ACTIVE agent matching ``capability`` and ``min_trust``."""
    agent = discover_agent(capability=capability, min_trust=min_trust)
    if not agent:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No ACTIVE agent found with capability '{capability}' "
                f"and trust_score >= {min_trust}."
            ),
        )
    return agent


@app.get("/students")
def get_students() -> list[dict[str, Any]]:
    """List synthetic EdTech student profiles available for roadmap planning."""
    return list_student_profiles()


@app.post("/tasks/run")
def run_task(payload: TaskRunRequest) -> dict[str, Any]:
    """Execute the Scout -> Analyst -> Auditor LangGraph workflow for a student."""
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
    """List recent tasks recorded in MySQL."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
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
    cursor = conn.cursor(dictionary=True)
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
    """Return recent audit logs from MySQL."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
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
        params.append(int(accepted))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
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


@app.get("/simulate/attacks")
def list_supported_attacks() -> dict[str, Any]:
    """List available one-click attack simulations."""
    return {"attack_types": list(SUPPORTED_ATTACK_TYPES)}
