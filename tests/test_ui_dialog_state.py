from contextlib import nullcontext
import unittest
from unittest.mock import patch

import app.ui as ui


class SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class RecordDialogStateTests(unittest.TestCase):
    def test_selected_task_opens_its_shipment_and_close_preserves_tasks_state(
        self,
    ) -> None:
        state = SessionState(
            screen="tasks",
            **{
                "tasks-role-filter": "sales_manager",
                "tasks-document-filter": "Commercial invoice",
                "tasks-status-tab": "resolved",
                "tasks-resolved-table-sales_manager-Commercial invoice": {
                    "selection": {"rows": [1], "columns": [], "cells": []}
                },
            },
        )
        task_rows = [
            {"task_id": 11, "shipment_id": "SHIPMENT-001"},
            {"task_id": 12, "shipment_id": "SHIPMENT-002"},
        ]

        with patch.object(ui.st, "session_state", state):
            self.assertTrue(ui._handle_task_selection(task_rows, [1]))
            self.assertEqual(
                state["active_record_dialog"],
                {"type": "shipment", "id": "SHIPMENT-002"},
            )
            ui._close_record_dialog()

        self.assertNotIn("active_record_dialog", state)
        self.assertEqual(state["screen"], "tasks")
        self.assertEqual(state["tasks-role-filter"], "sales_manager")
        self.assertEqual(
            state["tasks-document-filter"], "Commercial invoice"
        )
        self.assertEqual(state["tasks-status-tab"], "resolved")
        self.assertEqual(
            state[
                "tasks-resolved-table-sales_manager-Commercial invoice"
            ]["selection"]["rows"],
            [1],
        )

    def test_opening_another_record_retargets_dialog_and_close_preserves_page_state(self) -> None:
        state = SessionState(
            screen="documents",
            documents_page=3,
            documents_type_filter="Commercial invoice",
        )
        with patch.object(ui.st, "session_state", state):
            ui._open_record_dialog("document", "DOC-001")
            self.assertEqual(
                state["active_record_dialog"],
                {"type": "document", "id": "DOC-001"},
            )

            ui._open_record_dialog("finding", 42)
            self.assertEqual(
                state["active_record_dialog"],
                {"type": "finding", "id": 42},
            )

            ui._close_record_dialog()

        self.assertNotIn("active_record_dialog", state)
        self.assertEqual(state["screen"], "documents")
        self.assertEqual(state["documents_page"], 3)
        self.assertEqual(state["documents_type_filter"], "Commercial invoice")

    def test_edit_forms_for_same_document_have_unique_stable_context_keys(self) -> None:
        document = {field: None for field, _, _ in ui.EDITABLE_FIELDS}
        document["document_id"] = "DOC-0035-CONTRACT_SPECIFICATION"
        scopes = (
            "shipment-card-SHIPMENT-1",
            "record-dialog-finding-42",
        )
        form_keys = []

        def capture_form(key: str):
            form_keys.append(key)
            return nullcontext()

        with (
            patch.object(ui.st, "form", side_effect=capture_form),
            patch.object(ui.st, "text_input", return_value=""),
            patch.object(ui.st, "form_submit_button", return_value=False),
        ):
            for scope in scopes:
                ui._render_edit_form(
                    None, {"role": "sales_manager"}, document, form_scope=scope
                )
            first_render = form_keys.copy()
            form_keys.clear()

            for scope in scopes:
                ui._render_edit_form(
                    None, {"role": "sales_manager"}, document, form_scope=scope
                )

        self.assertEqual(len(set(first_render)), 2)
        self.assertEqual(form_keys, first_render)


if __name__ == "__main__":
    unittest.main()
