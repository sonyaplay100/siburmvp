import sqlite3
import unittest

from app import dispatch, tasks, validation
from app.db import ensure_schema


class TaskWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        ensure_schema(self.connection)
        self._insert_fixture()

    def tearDown(self) -> None:
        self.connection.close()

    def _insert_fixture(self) -> None:
        roles = (
            "sales_manager",
            "plant_laboratory",
            "logistics_coordinator",
            "customs_broker",
            "head_of_rail_logistics",
        )
        self.connection.executemany(
            "INSERT INTO users (username, full_name, role) VALUES (?, ?, ?)",
            [(role, role, role) for role in roles],
        )
        self.connection.execute(
            "INSERT INTO issuer_role_map (source_label, role) VALUES (?, ?)",
            ("Invoice issuer", "sales_manager"),
        )
        self.connection.execute(
            """
            INSERT INTO document_types (document_type, owner_role, editable)
            VALUES ('Commercial invoice', 'sales_manager', 1)
            """
        )
        self.connection.execute(
            """
            INSERT INTO products (product_id, grade, polymer_type, plant, plant_city)
            VALUES ('P1', 'Grade A', 'Polymer', 'Plant', 'City')
            """
        )
        self.connection.execute(
            """
            INSERT INTO routes (route_id, plant_city, destination_country)
            VALUES ('R1', 'City', 'China')
            """
        )
        self.connection.execute(
            """
            INSERT INTO batches (batch_id, batch_number, product_id, grade, plant)
            VALUES ('B1', 'BATCH-1', 'P1', 'Grade A', 'Plant')
            """
        )
        self.connection.execute(
            """
            INSERT INTO shipments (
                shipment_id, product_id, route_id, buyer, batch_number,
                container_number, seal_number, planned_dispatch, bags,
                net_weight_per_bag_kg, net_weight_kg, packaging_tare_kg,
                cargo_gross_weight_kg, container_tare_kg,
                loaded_container_mass_kg, demo_price_usd_t,
                demo_invoice_amount_usd
            ) VALUES (
                'S1', 'P1', 'R1', 'Buyer', 'BATCH-1', 'ABCU1234567',
                'SEAL-1', '2027-01-01', 1, 100, 100, 1, 101, 2000, 2101,
                1000, 100
            )
            """
        )
        self.connection.execute(
            """
            INSERT INTO documents (
                document_id, shipment_id, document_type, document_number,
                version, status, is_current, issuer_role, net_weight_kg
            ) VALUES (
                'D1', 'S1', 'Commercial invoice', 'INV-1', 1,
                'Approved (demo)', 1, 'Invoice issuer', 90
            )
            """
        )
        self.connection.execute(
            """
            INSERT INTO rules (rule_id, check_name, logic, severity)
            VALUES ('W01', 'Net weight matches shipment', 'test rule', 'Block')
            """
        )
        self.connection.commit()

    def test_validation_updates_resolves_and_reopens_task_history(self) -> None:
        first = validation.run_validation(self.connection, ["S1"])["S1"]
        self.assertEqual(first["status"], "blocked")
        task = self.connection.execute(
            "SELECT * FROM tasks WHERE status = 'open'"
        ).fetchone()
        self.assertEqual(task["responsible_role"], "sales_manager")
        self.assertEqual(task["document_type"], "Commercial invoice")
        first_task_id = task["task_id"]
        first_created_at = task["created_at"]
        first_updated_at = task["updated_at"]

        validation.run_validation(self.connection, ["S1"])
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
            1,
        )
        updated = self.connection.execute(
            "SELECT * FROM tasks WHERE task_id = ?", (first_task_id,)
        ).fetchone()
        self.assertEqual(updated["created_at"], first_created_at)
        self.assertEqual(updated["actual_value"], "90")
        self.assertNotEqual(updated["updated_at"], first_updated_at)

        self.connection.execute(
            "UPDATE documents SET net_weight_kg = 80 WHERE document_id = 'D1'"
        )
        validation.run_validation(self.connection, ["S1"])
        changed_finding = self.connection.execute(
            "SELECT * FROM tasks WHERE status = 'open'"
        ).fetchone()
        self.assertEqual(changed_finding["task_id"], first_task_id)
        self.assertEqual(changed_finding["actual_value"], "80")
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
            1,
        )

        self.connection.execute(
            "UPDATE documents SET net_weight_kg = 100 WHERE document_id = 'D1'"
        )
        corrected = validation.run_validation(self.connection, ["S1"])["S1"]
        self.assertEqual(corrected["status"], "ready")
        resolved = self.connection.execute(
            "SELECT status, resolved_at FROM tasks WHERE task_id = ?",
            (first_task_id,),
        ).fetchone()
        self.assertEqual(resolved["status"], "resolved")
        self.assertIsNotNone(resolved["resolved_at"])

        self.connection.execute(
            "UPDATE documents SET net_weight_kg = 80 WHERE document_id = 'D1'"
        )
        validation.run_validation(self.connection, ["S1"])
        history = self.connection.execute(
            "SELECT status FROM tasks ORDER BY task_id"
        ).fetchall()
        self.assertEqual([row["status"] for row in history], ["resolved", "open"])

    def test_backfill_is_idempotent_and_preserves_existing_shipment_data(self) -> None:
        validation.run_validation(self.connection, ["S1"])
        existing_ids = [
            row[0]
            for row in self.connection.execute(
                "SELECT task_id FROM tasks ORDER BY task_id"
            )
        ]
        shipment_count = self.connection.execute(
            "SELECT COUNT(*) FROM shipments"
        ).fetchone()[0]

        ensure_schema(self.connection)
        tasks.backfill_existing_findings(self.connection)
        ensure_schema(self.connection)
        tasks.backfill_existing_findings(self.connection)

        self.assertEqual(
            [
                row[0]
                for row in self.connection.execute(
                    "SELECT task_id FROM tasks ORDER BY task_id"
                )
            ],
            existing_ids,
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM shipments").fetchone()[0],
            shipment_count,
        )

    def test_resolved_task_cannot_bypass_dispatch_blockers(self) -> None:
        validation.run_validation(self.connection, ["S1"])
        self.connection.execute("UPDATE tasks SET status = 'resolved'")

        with self.assertRaises(dispatch.DispatchBlockedError):
            dispatch.confirm_dispatch(
                self.connection, "S1", "logistics_coordinator"
            )

        shipment = self.connection.execute(
            "SELECT validation_status, dispatch_status FROM shipments WHERE shipment_id = 'S1'"
        ).fetchone()
        self.assertEqual(shipment["validation_status"], "blocked")
        self.assertEqual(shipment["dispatch_status"], "in_progress")

    def test_only_coordinator_can_dispatch_and_ready_shipment_can_dispatch(self) -> None:
        validation.run_validation(self.connection, ["S1"])
        self.connection.execute(
            "UPDATE documents SET net_weight_kg = 100 WHERE document_id = 'D1'"
        )
        validation.run_validation(self.connection, ["S1"])

        with self.assertRaises(dispatch.DispatchError):
            dispatch.confirm_dispatch(self.connection, "S1", "head_of_rail_logistics")

        dispatch.confirm_dispatch(
            self.connection, "S1", "logistics_coordinator"
        )
        shipment = self.connection.execute(
            "SELECT validation_status, dispatch_status, confirmed_by "
            "FROM shipments WHERE shipment_id = 'S1'"
        ).fetchone()
        self.assertEqual(shipment["validation_status"], "ready")
        self.assertEqual(shipment["dispatch_status"], "dispatched")
        self.assertEqual(shipment["confirmed_by"], "logistics_coordinator")


if __name__ == "__main__":
    unittest.main()
