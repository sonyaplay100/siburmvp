"""User profile helpers: display name migration and access.

The workbook ``users`` table has ``username`` (login), ``full_name`` and
``role``. It has no separate human display name, and the interface was showing
the login/role instead of the employee's name. This module adds the smallest
safe migration: an additive ``display_name`` column.

- ``username`` stays the login used for authentication.
- ``role`` stays the assigned position and permissions.
- ``display_name`` is the employee's name shown in the interface. It is not
  invented: when it is not configured the interface shows "Имя не указано".

Nothing here changes authentication, permissions or the imported data.
"""

from __future__ import annotations

import sqlite3
import sys

from app.db import connect

UNKNOWN_NAME = "Имя не указано"


def ensure_display_name_column(connection: sqlite3.Connection) -> None:
    """Add the ``display_name`` column to ``users`` if it is missing."""
    columns = [
        row["name"] for row in connection.execute("PRAGMA table_info(users)")
    ]
    if "display_name" not in columns:
        with connection:
            connection.execute("ALTER TABLE users ADD COLUMN display_name TEXT")


def display_name(user: dict | sqlite3.Row | None) -> str:
    """Return the configured name, or the neutral placeholder."""
    if user is None:
        return UNKNOWN_NAME
    name = user["display_name"]
    if isinstance(name, str) and name.strip():
        return name.strip()
    return UNKNOWN_NAME


def set_display_name(
    connection: sqlite3.Connection, username: str, name: str | None
) -> None:
    clean = name.strip() if isinstance(name, str) else None
    cursor = connection.execute(
        "UPDATE users SET display_name = ? WHERE username = ?",
        (clean or None, username),
    )
    connection.commit()
    if cursor.rowcount == 0:
        raise ValueError(f"Unknown user: {username}")


def role_display_names(connection: sqlite3.Connection) -> dict[str, str]:
    """Map each role to the display name of the employee who holds it."""
    return {
        row["role"]: display_name(row)
        for row in connection.execute(
            "SELECT role, display_name FROM users ORDER BY id"
        )
    }


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in {"list", "set-name"}:
        print("Usage:")
        print("  python -m app.profile list")
        print("  python -m app.profile set-name <username> <Имя>")
        return 1

    connection = connect()
    try:
        ensure_display_name_column(connection)
        if argv[0] == "list":
            for row in connection.execute(
                "SELECT username, full_name, role, display_name FROM users ORDER BY id"
            ):
                print(
                    f"{row['username']:<24} {row['role']:<24} "
                    f"{display_name(row)}"
                )
            return 0

        if len(argv) < 3:
            print("set-name requires a username and a name")
            return 1
        set_display_name(connection, argv[1], argv[2])
        print(f"Имя для {argv[1]} сохранено: {argv[2]}")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
