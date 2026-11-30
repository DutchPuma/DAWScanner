import sqlite3
import tempfile
import unittest
from unittest import mock

import indexer


class MigrationTests(unittest.TestCase):
    """Een index bijwerken mag nooit data kosten en moet herhaalbaar zijn."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = self.tmp.name + "/index.db"
        indexer.init_db(self.db)

    def test_init_db_twice_keeps_data_and_columns(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO meta(key, value) VALUES('keep', 'me')")
            conn.execute("INSERT INTO labels(name, color) VALUES('Eigen label', '#8899aa')")
            before = conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0]
        indexer.init_db(self.db)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT value FROM meta WHERE key = 'keep'").fetchone()[0], "me"
            )
            labels = conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0]
            columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
        self.assertTrue({"kind", "label_id", "opens", "plays", "linked_render", "extra"} <= columns)
        self.assertEqual(labels, before)  # de standaardlabels zijn niet dubbel gezaaid

    def test_a_missing_column_is_added_again(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("ALTER TABLE projects DROP COLUMN extra")
        indexer.init_db(self.db)
        with sqlite3.connect(self.db) as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
        self.assertIn("extra", columns)

    def test_a_failed_migration_rolls_back_the_columns(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("ALTER TABLE projects DROP COLUMN extra")
        real = indexer._migrate

        def failing(conn):
            real(conn)
            raise RuntimeError("stop")

        with mock.patch.object(indexer, "_migrate", failing):
            with self.assertRaises(RuntimeError):
                indexer.init_db(self.db)
        with sqlite3.connect(self.db) as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
        self.assertNotIn("extra", columns)

    def test_an_old_index_without_the_new_tables_gets_them(self):
        old = self.tmp.name + "/old.db"
        with sqlite3.connect(old) as conn:
            conn.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO meta(key, value) VALUES('keep', 'me')")
        indexer.init_db(old)
        with sqlite3.connect(old) as conn:
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            self.assertEqual(
                conn.execute("SELECT value FROM meta WHERE key = 'keep'").fetchone()[0], "me"
            )
        self.assertTrue({"projects", "samples", "music_albums", "music_packs"} <= tables)


if __name__ == "__main__":
    unittest.main()
