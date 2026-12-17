import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.db import PostgresConnection, connect


class _FakePostgresCursor:
    def __init__(self, result=None, description=None, rowcount=0):
        self.result = list(result or [])
        self.description = description
        self.rowcount = rowcount
        self.closed = False
        self.executed = []

    def execute(self, sql, params=()):
        self.executed.append((sql, params))

    def executemany(self, sql, params):
        self.executed.append((sql, list(params)))

    def fetchall(self):
        return self.result

    def close(self):
        self.closed = True


class _FakePostgresRawConnection:
    def __init__(self):
        self.cursors = []
        self.closed = False

    def cursor(self):
        cursor = _FakePostgresCursor(
            result=[("shipment-1", "ready"), ("shipment-2", "blocked")],
            description=(("shipment_id",), ("validation_status",)),
            rowcount=2,
        )
        self.cursors.append(cursor)
        return cursor

    def close(self):
        self.closed = True


class DatabaseConnectionLifecycleTests(unittest.TestCase):
    def test_sqlite_connection_is_independent_and_closes(self):
        with patch.dict(os.environ, {"DATABASE_URL": ""}):
            with tempfile.TemporaryDirectory() as directory:
                connection = connect(Path(directory) / "test.db")
                self.assertEqual(connection.execute("SELECT 1").fetchone()[0], 1)

                second_connection = connect(Path(directory) / "test.db")
                self.assertIsNot(connection, second_connection)
                second_connection.close()
                connection.close()

                with self.assertRaises(sqlite3.ProgrammingError):
                    connection.execute("SELECT 1")

    def test_postgres_results_are_buffered_before_cursor_closes(self):
        raw = _FakePostgresRawConnection()
        connection = PostgresConnection(raw)

        result = connection.execute(
            "SELECT shipment_id, validation_status FROM shipments WHERE id = ?",
            (7,),
        )

        self.assertTrue(raw.cursors[0].closed)
        self.assertEqual(
            raw.cursors[0].executed,
            [
                (
                    "SELECT shipment_id, validation_status FROM shipments WHERE id = %s",
                    (7,),
                )
            ],
        )
        self.assertEqual(result.fetchone()["shipment_id"], "shipment-1")
        self.assertEqual(result.fetchall()[0]["validation_status"], "blocked")
        self.assertEqual(result.rowcount, 2)

    def test_postgres_write_and_script_cursors_close(self):
        raw = _FakePostgresRawConnection()
        connection = PostgresConnection(raw)

        result = connection.executemany(
            "UPDATE shipments SET validation_status = ? WHERE shipment_id = ?",
            [("ready", "shipment-1")],
        )
        connection.executescript("CREATE TABLE a (id INT); CREATE TABLE b (id INT);")

        self.assertTrue(all(cursor.closed for cursor in raw.cursors))
        self.assertEqual(result.rowcount, 2)
        self.assertEqual(len(raw.cursors[1].executed), 2)
        connection.close()
        self.assertTrue(raw.closed)

    def test_postgres_cursor_closes_when_execution_fails(self):
        class FailingCursor(_FakePostgresCursor):
            def execute(self, sql, params=()):
                raise RuntimeError("query failed")

        class FailingRawConnection(_FakePostgresRawConnection):
            def cursor(self):
                cursor = FailingCursor()
                self.cursors.append(cursor)
                return cursor

        raw = FailingRawConnection()
        connection = PostgresConnection(raw)

        with self.assertRaisesRegex(RuntimeError, "query failed"):
            connection.execute("SELECT 1")

        self.assertTrue(raw.cursors[0].closed)


if __name__ == "__main__":
    unittest.main()
