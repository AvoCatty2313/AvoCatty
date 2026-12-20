
import tempfile
import unittest
import zipfile
from pathlib import Path
from core.extractors import archive_members

class ArchiveReaderTests(unittest.TestCase):
    def test_zip_reads_members_without_extracting(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "sample.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("docs/report.txt", "hello DCC")
            items = list(archive_members(archive))
            self.assertEqual(items, [("docs/report.txt", b"hello DCC")])

    def test_zip_rejects_parent_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "unsafe.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("../outside.txt", "not safe")
            self.assertEqual(list(archive_members(archive)), [])

if __name__ == "__main__":
    unittest.main()
