"""PostgreSQL database connection helper for agent-trust-net."""

from __future__ import annotations

import os
from urllib.parse import urlparse

from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import RealDictCursor

load_dotenv()


def _get_database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL environment variable is not set. "
            "Configure your PostgreSQL connection string in .env or host settings."
        )
    return url


def get_db_connection():
    """Open a transactional psycopg2 connection respecting SSL for Aiven PostgreSQL."""
    database_url = _get_database_url()
    connect_kwargs = {}
    parsed = urlparse(database_url)
    host = (parsed.hostname or "").lower()
    if "sslmode=" not in (parsed.query or "").lower() and host not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        connect_kwargs["sslmode"] = "require"

    conn = psycopg2.connect(database_url, **connect_kwargs)
    conn.autocommit = False
    return conn


def init_db() -> None:
    """Idempotently ensure tables and default seeded agents exist without dropping data."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS agents (
                agent_id VARCHAR(50) PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                owner VARCHAR(100) NOT NULL,
                capabilities JSONB NOT NULL,
                permissions JSONB NOT NULL,
                public_key_or_secret VARCHAR(255) NOT NULL,
                trust_score INT DEFAULT 50 CHECK (trust_score BETWEEN 0 AND 100),
                status VARCHAR(20) DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'PROBATION', 'PAUSED', 'BANNED')),
                is_attacker BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                task_id VARCHAR(50) PRIMARY KEY,
                description TEXT NOT NULL,
                requester_id VARCHAR(50) REFERENCES agents(agent_id),
                worker_id VARCHAR(50) REFERENCES agents(agent_id),
                status VARCHAR(20) DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'COMPLETED', 'REJECTED')),
                output_summary TEXT,
                signature_verified BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS reviews (
                review_id SERIAL PRIMARY KEY,
                task_id VARCHAR(50) NOT NULL REFERENCES tasks(task_id),
                reviewer_id VARCHAR(50) NOT NULL REFERENCES agents(agent_id),
                target_agent_id VARCHAR(50) NOT NULL REFERENCES agents(agent_id),
                rating INT CHECK (rating BETWEEN 1 AND 5),
                comment TEXT,
                accepted BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                log_id SERIAL PRIMARY KEY,
                agent_id VARCHAR(50),
                action VARCHAR(100) NOT NULL,
                reason TEXT NOT NULL,
                trust_delta INT DEFAULT 0,
                severity VARCHAR(20) DEFAULT 'INFO' CHECK (severity IN ('INFO', 'WARNING', 'CRITICAL')),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS trust_history (
                id SERIAL PRIMARY KEY,
                agent_id VARCHAR(50) NOT NULL REFERENCES agents(agent_id) ON DELETE CASCADE,
                trust_score_after INT NOT NULL CHECK (trust_score_after BETWEEN 0 AND 100),
                trust_delta INT NOT NULL DEFAULT 0,
                event_label VARCHAR(120) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # Safely upgrade existing agents_status_check constraint to include PROBATION.
        cursor.execute(
            "ALTER TABLE agents DROP CONSTRAINT IF EXISTS agents_status_check"
        )
        cursor.execute(
            """
            ALTER TABLE agents ADD CONSTRAINT agents_status_check
            CHECK (status IN ('ACTIVE', 'PROBATION', 'PAUSED', 'BANNED'))
            """
        )

        seeded_agents = [
            (
                "agent_scout",
                "Scout",
                "Team-EdTech",
                '["research", "data_gathering"]',
                '["read_catalog", "discover_agents"]',
                "secret_scout_123",
                70,
                "ACTIVE",
                False,
            ),
            (
                "agent_analyst",
                "Analyst",
                "Team-EdTech",
                '["analysis", "roadmap_planning"]',
                '["draft_plan", "handoff_task"]',
                "secret_analyst_456",
                75,
                "ACTIVE",
                False,
            ),
            (
                "agent_auditor",
                "Auditor",
                "Team-EdTech",
                '["verification", "fact_check"]',
                '["approve_task", "penalize_agent"]',
                "secret_auditor_789",
                85,
                "ACTIVE",
                False,
            ),
            (
                "bad_impostor",
                "Shadow",
                "Unknown",
                '["analysis"]',
                '["draft_plan"]',
                "wrong_secret_000",
                40,
                "ACTIVE",
                True,
            ),
            (
                "bad_sybil_1",
                "Bot-1",
                "SybilRing",
                '["review"]',
                '["submit_review"]',
                "sybil_secret_1",
                10,
                "ACTIVE",
                True,
            ),
        ]
        for row in seeded_agents:
            cursor.execute(
                """
                INSERT INTO agents (
                    agent_id, name, owner, capabilities, permissions,
                    public_key_or_secret, trust_score, status, is_attacker
                )
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)
                ON CONFLICT (agent_id) DO NOTHING
                """,
                row,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def ensure_schema_extensions() -> None:
    """Idempotently migrate existing databases for PROBATION and trust_history.

    Never drops tables or touches tables outside agent-trust-net.
    """
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute(
            "ALTER TABLE agents DROP CONSTRAINT IF EXISTS agents_status_check"
        )
        cursor.execute(
            """
            ALTER TABLE agents ADD CONSTRAINT agents_status_check
            CHECK (status IN ('ACTIVE', 'PROBATION', 'PAUSED', 'BANNED'))
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS trust_history (
                id SERIAL PRIMARY KEY,
                agent_id VARCHAR(50) NOT NULL REFERENCES agents(agent_id) ON DELETE CASCADE,
                trust_score_after INT NOT NULL CHECK (trust_score_after BETWEEN 0 AND 100),
                trust_delta INT NOT NULL DEFAULT 0,
                event_label VARCHAR(120) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # Seed baseline trust_history points for any agent lacking history rows.
        cursor.execute(
            """
            SELECT a.agent_id, a.trust_score
            FROM agents a
            WHERE NOT EXISTS (
                SELECT 1 FROM trust_history th WHERE th.agent_id = a.agent_id
            )
            """
        )
        for row in cursor.fetchall():
            cursor.execute(
                """
                INSERT INTO trust_history (agent_id, trust_score_after, trust_delta, event_label)
                VALUES (%s, %s, %s, %s)
                """,
                (row["agent_id"], int(row["trust_score"]), 0, "Initial Baseline"),
            )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cursor.execute("SELECT agent_id, name, trust_score, status, is_attacker FROM agents;")
        for row in cursor.fetchall():
            print(dict(row))
    finally:
        cursor.close()
        conn.close()
