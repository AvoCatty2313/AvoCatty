
import tempfile
import unittest
from pathlib import Path
from config import settings
from database import database

class DatabaseSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        database.DB_PATH = Path(self.tmp.name) / "test.sqlite3"
        self.source_id = database.add_source("C:/Docs")
        database.upsert_document({
            "source_id": self.source_id, "path": "C:/Docs/order.pdf",
            "display_name": "order.pdf", "extension": ".pdf", "size": 10,
            "modified": "2026-01-01", "sha256": "abc",
            "archive_path": None, "archive_member": None,
            "extracted_text": "Наказ про відрядження",
            "indexed_at": "2026-01-01", "status": "indexed"
        })
        database.upsert_document({
            "source_id": self.source_id, "path": "C:/Docs/archive.zip",
            "display_name": "inside.pdf", "extension": ".pdf", "size": 10,
            "modified": "2026-01-02", "sha256": "def",
            "archive_path": "C:/Docs/archive.zip", "archive_member": "inside.pdf",
            "extracted_text": "Наказ про відрядження",
            "indexed_at": "2026-01-02", "status": "indexed"
        })

    def tearDown(self):
        self.tmp.cleanup()

    def test_text_search(self):
        rows = database.search("відрядження")
        self.assertEqual(len(rows), 2)

    def test_archive_filter(self):
        rows = database.search("відрядження", include_archives=False)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["archive_path"])

    def test_source_filter(self):
        rows = database.search("відрядження", sources=["C:/Docs"])
        self.assertEqual(len(rows), 2)

    def test_windows_backslash_source_filter(self):
        database.upsert_document({
            "source_id": self.source_id, "path": r"C:\Docs\nested\inside.pdf",
            "display_name": "inside.pdf", "extension": ".pdf", "size": 10,
            "modified": "2026-01-04", "sha256": "jkl",
            "archive_path": None, "archive_member": None,
            "extracted_text": "Наказ про відрядження",
            "indexed_at": "2026-01-04", "status": "indexed"
        })
        database.upsert_document({
            "source_id": self.source_id, "path": r"C:\Docs2\outside.pdf",
            "display_name": "outside.pdf", "extension": ".pdf", "size": 10,
            "modified": "2026-01-05", "sha256": "mno",
            "archive_path": None, "archive_member": None,
            "extracted_text": "Наказ про відрядження",
            "indexed_at": "2026-01-05", "status": "indexed"
        })
        rows = database.search("відрядження", sources=[r"C:\Docs"])
        paths = {row["path"] for row in rows}
        self.assertIn(r"C:\Docs\nested\inside.pdf", paths)
        self.assertNotIn(r"C:\Docs2\outside.pdf", paths)

    def test_source_filter_does_not_match_sibling_prefix(self):
        database.upsert_document({
            "source_id": self.source_id, "path": "C:/Docs2/other.pdf",
            "display_name": "other.pdf", "extension": ".pdf", "size": 10,
            "modified": "2026-01-03", "sha256": "ghi",
            "archive_path": None, "archive_member": None,
            "extracted_text": "Наказ про відрядження",
            "indexed_at": "2026-01-03", "status": "indexed"
        })
        rows = database.search("відрядження", sources=["C:/Docs"])
        self.assertEqual(len(rows), 2)

if __name__ == "__main__":
    unittest.main()
