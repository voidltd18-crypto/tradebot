from pathlib import Path
import sqlite3
import tempfile
import unittest
from backend.supreme.snapshot import backup_database


class SnapshotTests(unittest.TestCase):
    def test_wal_backup_contains_committed_data_without_modifying_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/"live.db"
            dest=Path(directory)/"copy.db"
            conn=sqlite3.connect(source)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("CREATE TABLE data(v INTEGER)")
                conn.execute("INSERT INTO data VALUES (42)")
                conn.commit()
                before=source.read_bytes()
                backup_database(source,dest)
                self.assertEqual(source.read_bytes(),before)
                self.assertFalse(Path(str(dest)+"-wal").exists())
                self.assertEqual(dest.stat().st_mode & 0o777,0o600)
                with sqlite3.connect(dest) as copy:
                    self.assertEqual(copy.execute("SELECT v FROM data").fetchone()[0],42)
                with self.assertRaises(ValueError):
                    backup_database(source,dest)
            finally:
                conn.close()

    def test_no_source_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"missing.db"
            with self.assertRaises(FileNotFoundError):
                backup_database(path,Path(directory)/"copy.db")
            self.assertFalse(path.exists())

if __name__=="__main__":
    unittest.main()
