"""Dispatch confirmation guard.

Confirmation is impossible while a shipment is blocked. A shipment can be
confirmed only when its ``validation_status`` is ``ready`` and it has no
blocking findings. Only the logistics coordinator confirms dispatch, as
recorded in the project decisions.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from app.db import lock_shipment

DISPATCH_ROLE = "logistics_coordinator"
SEVERITY_BLOCK = "Block"


class DispatchError(Exception):
    """Base class for dispatch confirmation problems."""


class DispatchBlockedError(DispatchError):
    """Raised when blocking findings or an unready status forbid dispatch."""


def blocking_findings(
    connection: sqlite3.Connection, shipment_id: str
) -> list[sqlite3.Row]:
    """Return the blocking findings that prevent dispatch."""
    return connection.execute(
        """
        SELECT rule_id, document_id, field_name, description, severity, responsible_role
        FROM findings
        WHERE shipment_id = ? AND severity = ?
        ORDER BY rule_id, id
        """,
        (shipment_id, SEVERITY_BLOCK),
    ).fetchall()


def dispatch_blockers(connection: sqlite3.Connection, shipment_id: str) -> list[str]:
    """Return human-readable blockers; an empty list means dispatch is allowed."""
    shipment = connection.execute(
        "SELECT validation_status, dispatch_status FROM shipments WHERE shipment_id = ?",
        (shipment_id,),
    ).fetchone()
    if shipment is None:
        raise DispatchError(f"Unknown shipment: {shipment_id}")

    blockers: list[str] = []
    if shipment["validation_status"] is None:
        blockers.append("validation has not been run")
    elif shipment["validation_status"] != "ready":
        blockers.append(f"validation status is {shipment['validation_status']}")

    for row in blocking_findings(connection, shipment_id):
        blockers.append(f"{row['rule_id']}: {row['description']}")
    return blockers


def can_confirm_dispatch(connection: sqlite3.Connection, shipment_id: str) -> bool:
    """Return ``True`` only when nothing blocks the shipment."""
    return not dispatch_blockers(connection, shipment_id)


def confirm_dispatch(
    connection: sqlite3.Connection,
    shipment_id: str,
    role: str,
    *,
    confirmed_at: str | None = None,
) -> None:
    """Confirm dispatch, or raise when the shipment is blocked.

    Raises ``DispatchBlockedError`` when blocking findings exist, and
    ``DispatchError`` for an unknown shipment or an unauthorized role.
    """
    if role != DISPATCH_ROLE:
        raise DispatchError(
            f"Only {DISPATCH_ROLE} may confirm dispatch, not {role!r}"
        )

    timestamp = confirmed_at or datetime.now(timezone.utc).isoformat()
    with connection:
        lock_shipment(connection, shipment_id)
        blockers = dispatch_blockers(connection, shipment_id)
        if blockers:
            raise DispatchBlockedError(
                "Dispatch is blocked: " + "; ".join(blockers)
            )

        cursor = connection.execute(
            """
            UPDATE shipments
            SET dispatch_status = 'dispatched',
                confirmed_by = ?,
                confirmed_at = ?
            WHERE shipment_id = ?
              AND validation_status = 'ready'
              AND dispatch_status = 'in_progress'
              AND NOT EXISTS (
                  SELECT 1 FROM findings
                  WHERE findings.shipment_id = shipments.shipment_id
                    AND findings.severity = ?
              )
            """,
            (role, timestamp, shipment_id, SEVERITY_BLOCK),
        )
        if cursor.rowcount == 0:
            blockers = dispatch_blockers(connection, shipment_id)
            if blockers:
                raise DispatchBlockedError(
                    "Dispatch is blocked: " + "; ".join(blockers)
                )
