"""Standardized trust scoring engine and anti-cheat review pipeline.

All trust score mutations go through ``adjust_trust`` so every delta is
clamped to ``[0, 100]`` and accompanied by an ``audit_logs`` entry.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from psycopg2.extras import RealDictCursor

from db import get_db_connection


# ---------------------------------------------------------------------------
# Standardized trust deltas & anti-cheat thresholds
# ---------------------------------------------------------------------------

VERIFIED_TASK_DELTA = 5
FAILED_AUDIT_DELTA = -25
IMPERSONATION_ATTEMPT_DELTA = -40
FAKE_REVIEW_ATTEMPT_DELTA = -10
SYBIL_CLUSTER_FLAG_DELTA = -15

PROBATION_THRESHOLD = 30
REVIEW_WINDOW_MINUTES = 10
MAX_REVIEWS_PER_PAIR_IN_WINDOW = 2
MAX_REVIEWS_PER_DAY = 2
MIN_MUTUAL_REVIEWS_TO_FLAG_SYBIL = 2
MAX_REVIEW_RAW_DELTA = 4  # rating 1..5 -> signal -2..+2 -> raw_delta -4..+4
INACTIVITY_DECAY_DAYS = 7


def _event_label_for_action(action: str) -> str:
    labels = {
        "VERIFIED_TASK": "Verified Task (+5)",
        "FAILED_AUDIT": "Failed Audit (-25)",
        "IMPERSONATION_ATTEMPT": "Impersonation Blocked (-40)",
        "FAKE_REVIEW_BLOCKED": "Fake Review Blocked (-10)",
        "SYBIL_CLUSTER_FLAGGED": "Sybil Cluster Flagged (-15)",
        "WEIGHTED_REVIEW": "Weighted Peer Review",
        "AUTO_QUARANTINE": "Auto-Quarantined (PROBATION)",
        "AUTO_BANNED": "Auto-Banned",
        "ADMIN_APPROVED": "Approved by Operator",
    }
    return labels.get(action, action.replace("_", " ").title())


def record_trust_snapshot(
    conn,
    agent_id: str,
    trust_score_after: int,
    trust_delta: int,
    event_label: str,
) -> int:
    """Append a time-series trust score snapshot inside the caller's transaction."""
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            INSERT INTO trust_history (agent_id, trust_score_after, trust_delta, event_label)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (agent_id, max(0, min(100, int(trust_score_after))), int(trust_delta), event_label[:120]),
        )
        return int(cursor.fetchone()["id"])
    finally:
        cursor.close()


def enrich_agents_with_metrics(conn, agents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach daily review rate-limit counters and decay status to sanitized agent dicts."""
    if not agents:
        return agents

    agent_ids = [a["agent_id"] for a in agents]
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            SELECT reviewer_id, COUNT(*) AS cnt
            FROM reviews
            WHERE accepted = TRUE
              AND created_at >= DATE_TRUNC('day', NOW())
              AND reviewer_id = ANY(%s)
            GROUP BY reviewer_id
            """,
            (agent_ids,),
        )
        reviews_today = {row["reviewer_id"]: int(row["cnt"]) for row in cursor.fetchall()}

        cursor.execute(
            """
            SELECT worker_id AS agent_id, MAX(created_at) AS last_active
            FROM tasks
            WHERE status = 'COMPLETED'
              AND worker_id = ANY(%s)
            GROUP BY worker_id
            """,
            (agent_ids,),
        )
        last_task = {row["agent_id"]: row["last_active"] for row in cursor.fetchall()}
    finally:
        cursor.close()

    enriched: list[dict[str, Any]] = []
    for agent in agents:
        aid = agent["agent_id"]
        used_today = reviews_today.get(aid, 0)
        score = int(agent.get("trust_score", 0))
        status = agent.get("status", "ACTIVE")
        has_recent_activity = last_task.get(aid) is not None

        if status in {"PROBATION", "BANNED"} or score < 40 or used_today >= MAX_REVIEWS_PER_DAY:
            decay_status = "At Risk"
        elif score < 60 and not has_recent_activity:
            decay_status = "At Risk"
        else:
            decay_status = "Stable"

        enriched.append(
            {
                **agent,
                "reviews_used_today": used_today,
                "max_reviews_per_day": MAX_REVIEWS_PER_DAY,
                "decay_status": decay_status,
                "decay_note": (
                    f"Inactive > {INACTIVITY_DECAY_DAYS}d or low-diversity reviews trigger slow decay"
                    if decay_status == "At Risk"
                    else "Healthy activity and score margin"
                ),
            }
        )
    return enriched


def _parse_json_field(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def adjust_trust(
    conn,
    agent_id: str,
    delta: int,
    action: str,
    reason: str,
    severity: str = "INFO",
) -> dict[str, Any]:
    """Atomically update an agent's trust score (clamped 0-100) and log it.

    The caller owns transaction commit/rollback on ``conn`` so multiple updates
    can commit atomically.
    """
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            "SELECT trust_score, status FROM agents WHERE agent_id = %s FOR UPDATE",
            (agent_id,),
        )
        row = cursor.fetchone()
        if not row:
            raise LookupError(f"Agent '{agent_id}' not found.")

        previous_trust = int(row["trust_score"])
        current_status = row["status"]
        new_trust = max(0, min(100, previous_trust + int(delta)))

        cursor.execute(
            """
            UPDATE agents
            SET trust_score = GREATEST(0, LEAST(100, trust_score + %s))
            WHERE agent_id = %s
            """,
            (int(delta), agent_id),
        )

        cursor.execute(
            """
            INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING log_id
            """,
            (agent_id, action, reason, int(delta), severity),
        )
        log_id = cursor.fetchone()["log_id"]

        record_trust_snapshot(
            conn=conn,
            agent_id=agent_id,
            trust_score_after=new_trust,
            trust_delta=int(delta),
            event_label=_event_label_for_action(action),
        )

        status_changed_to = None
        if 0 < new_trust < PROBATION_THRESHOLD and current_status == "ACTIVE":
            cursor.execute(
                "UPDATE agents SET status = 'PROBATION' WHERE agent_id = %s",
                (agent_id,),
            )
            quarantine_reason = (
                f"Auto-quarantined '{agent_id}': trust score dropped to {new_trust} "
                f"(< {PROBATION_THRESHOLD}). Reviews and new task assignments are blocked "
                "until a human operator approves restoration."
            )
            cursor.execute(
                """
                INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (agent_id, "AUTO_QUARANTINE", quarantine_reason, 0, "WARNING"),
            )
            status_changed_to = "PROBATION"

        return {
            "log_id": log_id,
            "agent_id": agent_id,
            "action": action,
            "reason": reason,
            "trust_delta": int(delta),
            "actual_delta": new_trust - previous_trust,
            "severity": severity,
            "previous_trust": previous_trust,
            "new_trust": new_trust,
            "status_changed_to": status_changed_to,
        }
    finally:
        cursor.close()


def _record_audit_only(
    conn,
    agent_id: Optional[str],
    action: str,
    reason: str,
    trust_delta: int = 0,
    severity: str = "WARNING",
) -> dict[str, Any]:
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            INSERT INTO audit_logs (agent_id, action, reason, trust_delta, severity)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING log_id
            """,
            (agent_id, action, reason, int(trust_delta), severity),
        )
        return {
            "log_id": cursor.fetchone()["log_id"],
            "agent_id": agent_id,
            "action": action,
            "reason": reason,
            "trust_delta": int(trust_delta),
            "severity": severity,
        }
    finally:
        cursor.close()


def _insert_review_row(
    conn,
    task_id: str,
    reviewer_id: str,
    target_agent_id: str,
    rating: int,
    comment: str,
    accepted: bool,
) -> int:
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            """
            INSERT INTO reviews (task_id, reviewer_id, target_agent_id, rating, comment, accepted)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING review_id
            """,
            (task_id, reviewer_id, target_agent_id, int(rating), comment, bool(accepted)),
        )
        return int(cursor.fetchone()["review_id"])
    finally:
        cursor.close()


def _is_active_auditor(agent_row: dict[str, Any]) -> bool:
    if agent_row.get("status") != "ACTIVE":
        return False
    caps = _parse_json_field(agent_row.get("capabilities")) or []
    return any(cap in {"verification", "fact_check"} for cap in caps)


def submit_review(
    task_id: str,
    reviewer_id: str,
    target_agent_id: str,
    rating: int,
    comment: str = "",
) -> dict[str, Any]:
    """Submit a peer review through all 4 anti-cheat checks.

    Checks executed in order:
      1. Transaction Receipt Guard (blocks drive-by / unverified / unrelated reviews)
      2. Duplicate Review Guard (blocks duplicate accepted review on same task+pair)
      3. Mutual-Rating / Sybil Cluster Spike & Velocity Limits (10-minute window)
      4. Trust-Weighted Score Impact:
         ``weight = reviewer_trust / 100.0``
         ``raw_delta = (rating - 3) * 2`` (range ``-4`` to ``+4``)
         ``trust_delta = round(raw_delta * weight)``
    """
    if not isinstance(rating, int) or rating < 1 or rating > 5:
        raise ValueError("Rating must be an integer between 1 and 5.")

    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        # Ensure reviewer and target exist (required by FK constraints).
        cursor.execute(
            """
            SELECT agent_id, name, capabilities, trust_score, status
            FROM agents
            WHERE agent_id IN (%s, %s)
            """,
            (reviewer_id, target_agent_id),
        )
        agents_by_id = {row["agent_id"]: row for row in cursor.fetchall()}
        if reviewer_id not in agents_by_id:
            raise LookupError(f"Reviewer agent '{reviewer_id}' not found.")
        if target_agent_id not in agents_by_id:
            raise LookupError(f"Target agent '{target_agent_id}' not found.")

        reviewer = agents_by_id[reviewer_id]
        target = agents_by_id[target_agent_id]

        # Guard 0: PROBATION agents are blocked from submitting reviews (403).
        if reviewer.get("status") == "PROBATION":
            msg = (
                f"Agent '{reviewer['name']}' is in PROBATION (score below "
                f"{PROBATION_THRESHOLD}) and cannot submit reviews until approved by an operator."
            )
            _record_audit_only(
                conn,
                reviewer_id,
                "PROBATION_REVIEW_BLOCKED",
                msg,
                trust_delta=0,
                severity="WARNING",
            )
            conn.commit()
            raise PermissionError(msg)

        # Daily review rate-limit counter per reviewer.
        cursor.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM reviews
            WHERE reviewer_id = %s
              AND accepted = TRUE
              AND created_at >= DATE_TRUNC('day', NOW())
            """,
            (reviewer_id,),
        )
        used_today = int(cursor.fetchone()["cnt"])
        if used_today >= MAX_REVIEWS_PER_DAY:
            cursor.execute(
                "SELECT task_id FROM tasks WHERE task_id = %s LIMIT 1",
                (task_id,),
            )
            has_task = cursor.fetchone() is not None
            review_id = None
            if has_task:
                review_id = _insert_review_row(
                    conn, task_id, reviewer_id, target_agent_id, rating, comment, accepted=False
                )
            reason = (
                f"Daily review limit reached: '{reviewer_id}' already submitted "
                f"{used_today}/{MAX_REVIEWS_PER_DAY} accepted reviews today."
            )
            audit_entry = _record_audit_only(
                conn,
                reviewer_id,
                "DAILY_REVIEW_LIMIT_EXCEEDED",
                reason,
                trust_delta=0,
                severity="WARNING",
            )
            conn.commit()
            return {
                "accepted": False,
                "guard": "DAILY_REVIEW_LIMIT_EXCEEDED",
                "reason": reason,
                "review_id": review_id,
                "review_persisted": has_task,
                "task_id": task_id,
                "reviewer_id": reviewer_id,
                "target_agent_id": target_agent_id,
                "rating": rating,
                "reviews_used_today": used_today,
                "max_reviews_per_day": MAX_REVIEWS_PER_DAY,
                "trust_updates": [],
                "audit_entry": audit_entry,
            }

        # ------------------------------------------------------------------
        # Check 1: Transaction Receipt Guard
        # ------------------------------------------------------------------
        cursor.execute(
            """
            SELECT task_id, requester_id, worker_id, status, signature_verified
            FROM tasks
            WHERE task_id = %s
            LIMIT 1
            """,
            (task_id,),
        )
        task = cursor.fetchone()

        task_exists = task is not None
        receipt_ok = False
        receipt_fail_reason = ""

        if not task_exists:
            receipt_fail_reason = f"Task receipt '{task_id}' does not exist."
        elif task["status"] != "COMPLETED":
            receipt_fail_reason = (
                f"Task '{task_id}' is not COMPLETED (status={task['status']})."
            )
        elif not bool(task["signature_verified"]):
            receipt_fail_reason = (
                f"Task '{task_id}' does not have a verified JWT signature."
            )
        elif reviewer_id == target_agent_id:
            receipt_fail_reason = "Self-reviews are not allowed."
        else:
            participants = {task["requester_id"], task["worker_id"]}
            direct_pair = {reviewer_id, target_agent_id} == participants
            auditor_reviewing_participant = (
                _is_active_auditor(reviewer) and target_agent_id in participants
            )
            if direct_pair or auditor_reviewing_participant:
                receipt_ok = True
            else:
                receipt_fail_reason = (
                    f"Agents '{reviewer_id}' and '{target_agent_id}' did not participate "
                    f"together in task '{task_id}' (and reviewer is not an ACTIVE auditor "
                    "reviewing a task participant)."
                )

        if not receipt_ok:
            review_id = None
            if task_exists:
                review_id = _insert_review_row(
                    conn, task_id, reviewer_id, target_agent_id, rating, comment, accepted=False
                )
            reason = (
                f"Blocked fake/unverified review on task '{task_id}' "
                f"({reviewer_id} -> {target_agent_id}): {receipt_fail_reason}"
            )
            trust_update = adjust_trust(
                conn,
                reviewer_id,
                FAKE_REVIEW_ATTEMPT_DELTA,
                "FAKE_REVIEW_BLOCKED",
                reason,
                "WARNING",
            )
            conn.commit()
            return {
                "accepted": False,
                "guard": "TRANSACTION_RECEIPT_GUARD",
                "reason": reason,
                "review_id": review_id,
                "review_persisted": task_exists,
                "task_id": task_id,
                "reviewer_id": reviewer_id,
                "target_agent_id": target_agent_id,
                "rating": rating,
                "trust_updates": [trust_update],
            }

        # ------------------------------------------------------------------
        # Check 2: Duplicate Review Guard
        # ------------------------------------------------------------------
        cursor.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM reviews
            WHERE task_id = %s
              AND reviewer_id = %s
              AND target_agent_id = %s
              AND accepted = TRUE
            """,
            (task_id, reviewer_id, target_agent_id),
        )
        dup_count = int(cursor.fetchone()["cnt"])
        if dup_count >= 1:
            review_id = _insert_review_row(
                conn, task_id, reviewer_id, target_agent_id, rating, comment, accepted=False
            )
            reason = (
                f"Blocked duplicate review on task '{task_id}': '{reviewer_id}' "
                f"already submitted an accepted review for '{target_agent_id}'."
            )
            audit_entry = _record_audit_only(
                conn,
                reviewer_id,
                "DUPLICATE_REVIEW_BLOCKED",
                reason,
                trust_delta=0,
                severity="WARNING",
            )
            conn.commit()
            return {
                "accepted": False,
                "guard": "DUPLICATE_REVIEW_GUARD",
                "reason": reason,
                "review_id": review_id,
                "review_persisted": True,
                "task_id": task_id,
                "reviewer_id": reviewer_id,
                "target_agent_id": target_agent_id,
                "rating": rating,
                "trust_updates": [],
                "audit_entry": audit_entry,
            }

        # ------------------------------------------------------------------
        # Check 3: Velocity & Mutual-Rating / Sybil Cluster Limits (10 min)
        # ------------------------------------------------------------------
        cursor.execute(
            """
            SELECT
                SUM(CASE WHEN reviewer_id = %s AND target_agent_id = %s THEN 1 ELSE 0 END) AS a_to_b,
                SUM(CASE WHEN reviewer_id = %s AND target_agent_id = %s THEN 1 ELSE 0 END) AS b_to_a
            FROM reviews
            WHERE accepted = TRUE
              AND created_at >= (NOW() - (%s * INTERVAL '1 minute'))
              AND (
                    (reviewer_id = %s AND target_agent_id = %s)
                 OR (reviewer_id = %s AND target_agent_id = %s)
              )
            """,
            (
                reviewer_id,
                target_agent_id,
                target_agent_id,
                reviewer_id,
                REVIEW_WINDOW_MINUTES,
                reviewer_id,
                target_agent_id,
                target_agent_id,
                reviewer_id,
            ),
        )
        counts = cursor.fetchone() or {}
        a_to_b = int(counts.get("a_to_b") or 0)
        b_to_a = int(counts.get("b_to_a") or 0)

        # Check mutual-rating Sybil spike first so reciprocal boosting rings
        # receive CRITICAL flagging instead of only a velocity warning.
        if (
            a_to_b >= 1
            and b_to_a >= 1
            and (a_to_b + b_to_a) >= MIN_MUTUAL_REVIEWS_TO_FLAG_SYBIL
        ):
            review_id = _insert_review_row(
                conn, task_id, reviewer_id, target_agent_id, rating, comment, accepted=False
            )
            reason = (
                f"Sybil mutual-rating cluster flagged between '{reviewer_id}' and "
                f"'{target_agent_id}' ({a_to_b} A->B, {b_to_a} B->A accepted reviews "
                f"in the last {REVIEW_WINDOW_MINUTES} minutes)."
            )
            update_a = adjust_trust(
                conn,
                reviewer_id,
                SYBIL_CLUSTER_FLAG_DELTA,
                "SYBIL_CLUSTER_FLAGGED",
                reason,
                "CRITICAL",
            )
            update_b = adjust_trust(
                conn,
                target_agent_id,
                SYBIL_CLUSTER_FLAG_DELTA,
                "SYBIL_CLUSTER_FLAGGED",
                reason,
                "CRITICAL",
            )
            conn.commit()
            return {
                "accepted": False,
                "guard": "SYBIL_CLUSTER_FLAGGED",
                "reason": reason,
                "review_id": review_id,
                "review_persisted": True,
                "task_id": task_id,
                "reviewer_id": reviewer_id,
                "target_agent_id": target_agent_id,
                "rating": rating,
                "recent_pair_counts": {"a_to_b": a_to_b, "b_to_a": b_to_a},
                "trust_updates": [update_a, update_b],
            }

        if a_to_b >= MAX_REVIEWS_PER_PAIR_IN_WINDOW:
            review_id = _insert_review_row(
                conn, task_id, reviewer_id, target_agent_id, rating, comment, accepted=False
            )
            reason = (
                f"Velocity limit exceeded: '{reviewer_id}' already submitted {a_to_b} "
                f"accepted review(s) for '{target_agent_id}' in the last "
                f"{REVIEW_WINDOW_MINUTES} minutes (limit={MAX_REVIEWS_PER_PAIR_IN_WINDOW})."
            )
            audit_entry = _record_audit_only(
                conn,
                reviewer_id,
                "VELOCITY_LIMIT_EXCEEDED",
                reason,
                trust_delta=0,
                severity="WARNING",
            )
            conn.commit()
            return {
                "accepted": False,
                "guard": "VELOCITY_LIMIT_EXCEEDED",
                "reason": reason,
                "review_id": review_id,
                "review_persisted": True,
                "task_id": task_id,
                "reviewer_id": reviewer_id,
                "target_agent_id": target_agent_id,
                "rating": rating,
                "recent_pair_counts": {"a_to_b": a_to_b, "b_to_a": b_to_a},
                "trust_updates": [],
                "audit_entry": audit_entry,
            }

        # ------------------------------------------------------------------
        # Check 4: Trust-Weighted Score Impact
        # ------------------------------------------------------------------
        reviewer_trust = int(reviewer["trust_score"])
        weight = reviewer_trust / 100.0
        raw_delta = (rating - 3) * (MAX_REVIEW_RAW_DELTA // 2)  # -4..+4
        weighted_delta = round(raw_delta * weight)

        review_id = _insert_review_row(
            conn, task_id, reviewer_id, target_agent_id, rating, comment, accepted=True
        )
        reason = (
            f"Accepted trust-weighted review on task '{task_id}': "
            f"'{reviewer_id}' (trust={reviewer_trust}, weight={weight:.2f}) "
            f"rated '{target_agent_id}' {rating}/5 "
            f"(raw_delta={raw_delta:+d}, weighted_delta={weighted_delta:+d})."
        )
        if comment:
            reason += f" Comment: {comment}"

        trust_update = adjust_trust(
            conn,
            target_agent_id,
            weighted_delta,
            "WEIGHTED_REVIEW",
            reason,
            "INFO",
        )
        conn.commit()

        return {
            "accepted": True,
            "guard": "PASSED_ALL_CHECKS",
            "reason": reason,
            "review_id": review_id,
            "review_persisted": True,
            "task_id": task_id,
            "reviewer_id": reviewer_id,
            "target_agent_id": target_agent_id,
            "rating": rating,
            "comment": comment,
            "reviewer_trust": reviewer_trust,
            "weight": round(weight, 4),
            "raw_delta": raw_delta,
            "trust_delta": weighted_delta,
            "target_name": target["name"],
            "trust_updates": [trust_update],
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
