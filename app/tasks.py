"""Task synchronization for validation findings.

Tasks are an operational history of findings. The live ``findings`` table
remains authoritative for validation and dispatch; resolving a task never
changes shipment state.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finding_key(finding: sqlite3.Row) -> str:
    """Build a stable identity that does not depend on volatile finding values."""
    identity = (
        finding["shipment_id"],
        finding["rule_id"],
        finding["document_id"],
        finding["document_type"],
        finding["field_name"],
    )
    serialized = json.dumps(identity, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _findings_for_shipment(
    connection: sqlite3.Connection, shipment_id: str
) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT f.id AS finding_id, f.shipment_id, f.rule_id, f.document_id,
               CASE
                   WHEN f.document_id IS NULL AND f.rule_id = 'D01'
                       THEN f.expected_value
                   ELSE d.document_type
               END AS document_type,
               f.field_name, f.expected_value, f.actual_value, f.description,
               COALESCE(f.responsible_role, dt.owner_role) AS responsible_role,
               f.detected_at
        FROM findings f
        LEFT JOIN documents d ON d.document_id = f.document_id
        LEFT JOIN document_types dt ON dt.document_type = d.document_type
        WHERE f.shipment_id = ?
        ORDER BY f.id
        """,
        (shipment_id,),
    ).fetchall()


def _create_task(
    connection: sqlite3.Connection,
    finding: sqlite3.Row,
    finding_key: str,
    timestamp: str,
) -> None:
    connection.execute(
        """
        INSERT INTO tasks (
            shipment_id, finding_key, finding_id, document_type, rule_id,
            field_name, expected_value, actual_value, description,
            responsible_role, status, created_at, updated_at, resolved_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, NULL)
        """,
        (
            finding["shipment_id"],
            finding_key,
            finding["finding_id"],
            finding["document_type"],
            finding["rule_id"],
            finding["field_name"],
            finding["expected_value"],
            finding["actual_value"],
            finding["description"],
            finding["responsible_role"],
            timestamp,
            timestamp,
        ),
    )


def sync_shipment_tasks(
    connection: sqlite3.Connection,
    shipment_id: str,
    *,
    timestamp: str | None = None,
) -> None:
    """Upsert active finding tasks and resolve tasks no longer found.

    Call within the validation transaction after replacing that shipment's
    live findings. A later recurrence creates a new row, preserving history.
    """
    now = timestamp or _now()
    findings = _findings_for_shipment(connection, shipment_id)
    active_keys: set[str] = set()

    for finding in findings:
        key = _finding_key(finding)
        active_keys.add(key)
        task = connection.execute(
            "SELECT task_id FROM tasks WHERE finding_key = ? AND status = 'open'",
            (key,),
        ).fetchone()
        if task is None:
            _create_task(connection, finding, key, now)
        else:
            connection.execute(
                """
                UPDATE tasks
                SET finding_id = ?, document_type = ?, field_name = ?,
                    expected_value = ?, actual_value = ?, description = ?,
                    responsible_role = ?, updated_at = ?
                WHERE task_id = ?
                """,
                (
                    finding["finding_id"],
                    finding["document_type"],
                    finding["field_name"],
                    finding["expected_value"],
                    finding["actual_value"],
                    finding["description"],
                    finding["responsible_role"],
                    now,
                    task["task_id"],
                ),
            )

    open_tasks = connection.execute(
        "SELECT task_id, finding_key FROM tasks WHERE shipment_id = ? AND status = 'open'",
        (shipment_id,),
    ).fetchall()
    for task in open_tasks:
        if task["finding_key"] not in active_keys:
            connection.execute(
                """
                UPDATE tasks
                SET status = 'resolved', updated_at = ?, resolved_at = ?
                WHERE task_id = ? AND status = 'open'
                """,
                (now, now, task["task_id"]),
            )


def backfill_existing_findings(connection: sqlite3.Connection) -> None:
    """Create tasks for findings already live when the task feature is deployed."""
    rows = connection.execute(
        "SELECT DISTINCT shipment_id FROM findings ORDER BY shipment_id"
    ).fetchall()
    now = _now()
    with connection:
        for row in rows:
            shipment_id = row["shipment_id"]
            for finding in _findings_for_shipment(connection, shipment_id):
                key = _finding_key(finding)
                existing = connection.execute(
                    "SELECT 1 FROM tasks WHERE finding_key = ? AND status = 'open'",
                    (key,),
                ).fetchone()
                if existing is None:
                    _create_task(connection, finding, key, now)


def open_task_count(
    connection: sqlite3.Connection, role: str | None = None
) -> int:
    if role is None:
        row = connection.execute(
            "SELECT COUNT(*) FROM tasks WHERE status = 'open'"
        ).fetchone()
    else:
        row = connection.execute(
            "SELECT COUNT(*) FROM tasks WHERE status = 'open' AND responsible_role = ?",
            (role,),
        ).fetchone()
    return row[0]
