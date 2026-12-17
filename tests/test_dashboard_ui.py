import unittest

from app.ui import _activity_table, _format_activity_timestamp


class DashboardFormattingTests(unittest.TestCase):
    def test_activity_timestamp_uses_compact_russian_format(self) -> None:
        self.assertEqual(
            _format_activity_timestamp("2026-12-17T16:06:42"),
            "17.12.2026, 16:06",
        )
        self.assertEqual(_format_activity_timestamp(None), "—")

    def test_activity_table_escapes_record_text(self) -> None:
        table = _activity_table(
            [
                {
                    "at": "2026-12-17T16:06:00",
                    "kind": "Правка документа",
                    "shipment": "S-1",
                    "description": "<script>alert(1)</script>",
                }
            ]
        )
        self.assertIn("17.12.2026, 16:06", table)
        self.assertIn("&lt;script&gt;", table)
        self.assertNotIn("<script>", table)


if __name__ == "__main__":
    unittest.main()
