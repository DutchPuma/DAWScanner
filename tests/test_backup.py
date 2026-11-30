import os
import sqlite3
import tempfile
import time
import unittest

from unittest import mock

import backup
import indexer


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        with indexer.connect(self.db) as conn:
            conn.execute("INSERT INTO meta(key, value) VALUES('proef', 'bewaard')")
            conn.commit()

    def test_backup_is_a_working_copy_next_to_the_index(self):
        result = backup.create_backup(self.db)
        self.assertEqual(result["folder"], os.path.join(self.tmp.name, "backups"))
        path = os.path.join(result["folder"], result["backup"]["name"])
        self.assertTrue(os.path.isfile(path))
        with sqlite3.connect(path) as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'proef'").fetchone()
        self.assertEqual(row[0], "bewaard")
        self.assertEqual([item["name"] for item in backup.list_backups(self.db)],
                         [result["backup"]["name"]])
        self.assertTrue(result["backup"]["name"].startswith("dawscanner-index-"))

    def test_only_the_last_backups_are_kept(self):
        folder = backup.backup_folder(self.db)
        os.makedirs(folder, exist_ok=True)
        # Bestaande kopieën met een eigen tijd, zodat de volgorde vastligt.
        for day in range(1, 6):
            path = os.path.join(folder, f"dawscanner-index-2026-01-0{day}_120000.sqlite3")
            with open(path, "wb") as fh:
                fh.write(b"x")
            stamp = time.mktime((2026, 1, day, 12, 0, 0, 0, 0, -1))
            os.utime(path, (stamp, stamp))
        # Een vreemd bestand in de map blijft staan.
        with open(os.path.join(folder, "notes.txt"), "w", encoding="utf-8") as fh:
            fh.write("blijf")

        result = backup.create_backup(self.db, keep=2)
        names = [item["name"] for item in backup.list_backups(self.db)]
        self.assertEqual(len(names), 2)
        self.assertIn(result["backup"]["name"], names)
        self.assertIn("dawscanner-index-2026-01-05_120000.sqlite3", names)
        self.assertIn("notes.txt", os.listdir(folder))

    def test_missing_index_is_not_replaced_by_an_empty_file(self):
        with self.assertRaises(FileNotFoundError):
            backup.create_backup(os.path.join(self.tmp.name, "weg.db"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "weg.db")))

    def test_a_new_copy_replaces_the_previous_one(self):
        """Standaard blijft er één kopie staan: ruimte boven geschiedenis."""
        folder = backup.backup_folder(self.db)
        os.makedirs(folder, exist_ok=True)
        old = os.path.join(folder, "dawscanner-index-2026-01-01_120000.sqlite3")
        with open(old, "wb") as fh:
            fh.write(b"x")
        stamp = time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))
        os.utime(old, (stamp, stamp))

        result = backup.create_backup(self.db)

        names = [item["name"] for item in backup.list_backups(self.db)]
        self.assertEqual(names, [result["backup"]["name"]])
        self.assertEqual(result["removed"], ["dawscanner-index-2026-01-01_120000.sqlite3"])
        self.assertFalse(os.path.exists(old))
        self.assertEqual(os.listdir(folder), [result["backup"]["name"]])

    def test_a_second_copy_clears_the_first(self):
        first = backup.create_backup(self.db)
        # De naam draagt een seconde; even wachten houdt de twee kopieën uit
        # elkaar zodat dit echt over opruimen gaat en niet over overschrijven.
        deadline = time.time() + 1.1
        while time.time() < deadline:
            time.sleep(0.05)
        second = backup.create_backup(self.db)

        self.assertNotEqual(first["backup"]["name"], second["backup"]["name"])
        self.assertEqual(second["removed"], [first["backup"]["name"]])
        self.assertEqual([item["name"] for item in backup.list_backups(self.db)],
                         [second["backup"]["name"]])
        self.assertFalse(os.path.exists(os.path.join(
            backup.backup_folder(self.db), first["backup"]["name"])))

    def test_the_copy_is_one_file_without_wal_or_shm(self):
        """Een back-up moet je als één bestand kunnen kopiëren of verplaatsen."""
        result = backup.create_backup(self.db)
        folder = result["folder"]
        path = os.path.join(folder, result["backup"]["name"])

        self.assertEqual(os.listdir(folder), [result["backup"]["name"]])
        conn = sqlite3.connect(path)
        try:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "delete")
            self.assertEqual(conn.execute("PRAGMA quick_check").fetchone()[0], "ok")
            row = conn.execute("SELECT value FROM meta WHERE key = 'proef'").fetchone()
        finally:
            conn.close()
        self.assertEqual(row[0], "bewaard")
        self.assertEqual(os.listdir(folder), [result["backup"]["name"]])
        self.assertTrue(backup.verify(path))

    def test_a_wal_and_shm_of_an_old_copy_go_along(self):
        folder = backup.backup_folder(self.db)
        os.makedirs(folder, exist_ok=True)
        name = "dawscanner-index-2026-01-01_120000.sqlite3"
        for suffix in ("", "-wal", "-shm"):
            with open(os.path.join(folder, name + suffix), "wb") as fh:
                fh.write(b"x")
        stamp = time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))
        for suffix in ("", "-wal", "-shm"):
            os.utime(os.path.join(folder, name + suffix), (stamp, stamp))

        result = backup.create_backup(self.db)

        self.assertIn(name, result["removed"])
        self.assertEqual(os.listdir(folder), [result["backup"]["name"]])

    def test_a_copy_that_does_not_open_keeps_the_previous_one(self):
        kept = backup.create_backup(self.db)
        with mock.patch("backup.verify", return_value=False):
            with self.assertRaises(sqlite3.Error):
                backup.create_backup(self.db)
        names = [item["name"] for item in backup.list_backups(self.db)]
        self.assertEqual(names, [kept["backup"]["name"]])
        self.assertTrue(os.path.isfile(os.path.join(
            backup.backup_folder(self.db), kept["backup"]["name"])))

    def test_a_real_copy_passes_the_check_and_rubbish_does_not(self):
        result = backup.create_backup(self.db)
        path = os.path.join(result["folder"], result["backup"]["name"])
        self.assertTrue(backup.verify(path))
        rubbish = os.path.join(self.tmp.name, "geen-database.sqlite3")
        with open(rubbish, "wb") as fh:
            fh.write(b"dit is geen SQLite-bestand" * 10)
        self.assertFalse(backup.verify(rubbish))
        self.assertFalse(backup.verify(os.path.join(self.tmp.name, "bestaat-niet.sqlite3")))

    def test_auto_backup_waits_a_week_and_survives_failures(self):
        job = backup.AutoBackup(self.db)
        self.assertEqual(job.interval_hours, 24 * 7)
        self.assertEqual(job.keep, 1)
        self.assertTrue(job.due(), "zonder kopieën is er altijd een nodig")
        self.assertIsNotNone(job.maybe_run())
        self.assertFalse(job.due(), "net een kopie gemaakt")
        self.assertIsNone(job.maybe_run())

        old = os.path.join(backup.backup_folder(self.db),
                           os.listdir(backup.backup_folder(self.db))[0])
        # Zes dagen oud: nog geen nieuwe nodig.
        stamp = time.time() - 6 * 24 * 3600
        os.utime(old, (stamp, stamp))
        self.assertFalse(job.due())
        stamp = time.time() - 8 * 24 * 3600
        os.utime(old, (stamp, stamp))
        self.assertTrue(job.due())
        self.assertIsNotNone(job.maybe_run())
        self.assertEqual(len(backup.list_backups(self.db)), 1)

        missing = backup.AutoBackup(os.path.join(self.tmp.name, "weg.db"))
        self.assertIsNone(missing.run_now())
        self.assertTrue(missing.last_error)

    def test_starting_the_app_clears_the_old_extras(self):
        """De kopieën van de vorige versie (de laatste zeven) verdwijnen meteen."""
        folder = backup.backup_folder(self.db)
        os.makedirs(folder, exist_ok=True)
        # Een echte kopie (de nieuwste) met daaronder vier oude van de vorige
        # versie, die de laatste zeven bewaarde.
        real = backup.create_backup(self.db, keep=9)
        old = []
        for day in range(1, 5):
            name = f"dawscanner-index-2026-01-0{day}_120000.sqlite3"
            path = os.path.join(folder, name)
            with open(path, "wb") as fh:
                fh.write(b"x")
            stamp = time.mktime((2026, 1, day, 12, 0, 0, 0, 0, -1))
            os.utime(path, (stamp, stamp))
            old.append(name)
        self.assertEqual(len(backup.list_backups(self.db)), 5)

        job = backup.AutoBackup(self.db)
        self.assertEqual(sorted(job.tidy()), sorted(old))
        self.assertEqual([item["name"] for item in backup.list_backups(self.db)],
                         [real["backup"]["name"]])
        self.assertEqual(job.tidy(), [])

    def test_an_unreadable_newest_copy_is_not_a_reason_to_throw_away_the_rest(self):
        folder = backup.backup_folder(self.db)
        os.makedirs(folder, exist_ok=True)
        for day in range(1, 4):
            with open(os.path.join(folder, f"dawscanner-index-2026-01-0{day}_120000.sqlite3"), "wb") as fh:
                fh.write(b"geen database")

        job = backup.AutoBackup(self.db)
        self.assertEqual(job.tidy(), [])
        self.assertEqual(len(backup.list_backups(self.db)), 3)

    def test_backups_can_be_switched_off(self):
        job = backup.AutoBackup(self.db, interval_hours=0)
        self.assertFalse(job.due())
        self.assertIsNone(job.maybe_run())


if __name__ == "__main__":
    unittest.main()
