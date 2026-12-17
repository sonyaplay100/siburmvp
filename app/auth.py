"""Local authentication for the SIBUR MVP.

The workbook ``users`` table has no password column, so it cannot authenticate
on its own. This module adds a small, additive credential store and hashes
passwords with PBKDF2-HMAC-SHA256 and a per-user random salt (standard library
only, no external services).

The credential store is created with ``CREATE TABLE IF NOT EXISTS`` in the
existing local database. No existing table or column is changed. On first run
each user gets a demo password ``<username>-demo``; change it with::

    python -m app.auth set-password <username>

This is an MVP compromise: the passwords are hashed and salted, but the demo
defaults are documented and should be rotated before any real use.
"""

from __future__ import annotations

import getpass
import hashlib
import hmac
import os
import sqlite3
import sys

from app.db import connect

ALGO = "pbkdf2_sha256"
ITERATIONS = 200_000
DEFAULT_PASSWORD_TEMPLATE = "{username}-demo"

CREDENTIALS_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_credentials (
    username TEXT PRIMARY KEY REFERENCES users (username),
    algo TEXT NOT NULL,
    iterations INTEGER NOT NULL,
    salt TEXT NOT NULL,
    password_hash TEXT NOT NULL
);
"""


def _hash_password(password: str, salt: str, iterations: int) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        iterations,
    ).hex()


def default_password(username: str) -> str:
    return DEFAULT_PASSWORD_TEMPLATE.format(username=username)


def ensure_schema(connection: sqlite3.Connection) -> None:
    connection.execute(CREDENTIALS_SCHEMA)
    connection.commit()


def set_password(
    connection: sqlite3.Connection, username: str, password: str
) -> None:
    exists = connection.execute(
        "SELECT 1 FROM users WHERE username = ?", (username,)
    ).fetchone()
    if exists is None:
        raise ValueError(f"Unknown user: {username}")
    salt = os.urandom(16).hex()
    password_hash = _hash_password(password, salt, ITERATIONS)
    with connection:
        connection.execute(
            """
            INSERT INTO user_credentials (username, algo, iterations, salt, password_hash)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (username) DO UPDATE SET
                algo = excluded.algo,
                iterations = excluded.iterations,
                salt = excluded.salt,
                password_hash = excluded.password_hash
            """,
            (username, ALGO, ITERATIONS, salt, password_hash),
        )


def provision(connection: sqlite3.Connection) -> list[str]:
    """Create the credential store and demo passwords for users missing one."""
    ensure_schema(connection)
    created: list[str] = []
    users = connection.execute("SELECT username FROM users ORDER BY id").fetchall()
    for row in users:
        username = row["username"]
        existing = connection.execute(
            "SELECT 1 FROM user_credentials WHERE username = ?", (username,)
        ).fetchone()
        if existing is not None:
            continue
        set_password(connection, username, default_password(username))
        created.append(username)
    return created


def authenticate(
    connection: sqlite3.Connection, username: str, password: str
) -> dict | None:
    """Return the user row as a dict when the password is correct."""
    credentials = connection.execute(
        "SELECT * FROM user_credentials WHERE username = ?", (username,)
    ).fetchone()
    if credentials is None:
        return None
    expected = credentials["password_hash"]
    actual = _hash_password(password, credentials["salt"], credentials["iterations"])
    if not hmac.compare_digest(expected, actual):
        return None
    user = connection.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()
    return dict(user) if user is not None else None


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in {"provision", "set-password"}:
        print("Usage:")
        print("  python -m app.auth provision")
        print("  python -m app.auth set-password <username>")
        return 1

    connection = connect()
    try:
        if argv[0] == "provision":
            created = provision(connection)
            if created:
                print("Demo passwords created for: " + ", ".join(created))
            else:
                print("All users already have a password.")
            return 0

        if len(argv) < 2:
            print("set-password requires a username")
            return 1
        username = argv[1]
        password = getpass.getpass("Новый пароль: ")
        confirm = getpass.getpass("Повторите пароль: ")
        if password != confirm:
            print("Пароли не совпадают.")
            return 1
        if not password:
            print("Пароль не может быть пустым.")
            return 1
        set_password(connection, username, password)
        print(f"Пароль для {username} обновлён.")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
