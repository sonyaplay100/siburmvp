import unittest
from unittest.mock import patch

import app.ui as ui


class SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class RecordDialogStateTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()