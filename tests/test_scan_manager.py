import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import wave

import indexer
import scan_manager
from tests.flp_builder import project_blob


class ScanManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(os.path.join(self.root, "Techno"))
        self.project_path = os.path.join(self.root, "Techno", "Detached.flp")
        with open(self.project_path, "wb") as fh:
            fh.write(project_blob(title="Detached", tempo=128.0))
        indexer.init_db(self.db)
        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, {"roots": [self.root], "sample_roots": [], "mappings": []})

    def slow_projects(self, count=24, folders=1):
        """Genoeg werk om een scan van 0,25× lang genoeg te laten duren."""
        for index in range(count):
            folder = os.path.join(self.root, f"Langzaam {index % folders}")
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, f"Langzaam {index}.flp"), "wb") as fh:
                fh.write(project_blob(title=f"Langzaam {index}", tempo=120.0))
        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, {
                "roots": [self.root], "sample_roots": [], "mappings": [],
                "scan_speed": 0.25,
            })

    def wait_running(self, manager, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = manager.status()
            if state["running"] and state.get("pid"):
                return state
            time.sleep(0.05)
        self.fail("scan kwam niet op gang")

    def wait_done(self, manager, timeout=20):
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = manager.status()
            if not state["running"]:
                if manager._proc is not None:
                    manager._proc.wait(timeout=5)
                return state
            time.sleep(0.05)
        self.fail("scanworker werd niet op tijd klaar")

    def test_scan_runs_in_detached_worker_and_persists(self):
        manager = scan_manager.ScanManager(self.db)
        self.assertTrue(manager.start())

        final = self.wait_done(manager)
        self.assertEqual(final["phase"], "done")
        self.assertEqual(final["projects_seen"], 1)
        self.assertIsNotNone(final["finished_at"])
        self.assertTrue(final["pid"])
        self.assertNotEqual(final["pid"], os.getpid(), "scan hoort in een eigen proces te draaien")

        with indexer.connect(self.db) as conn:
            rows = conn.execute("SELECT path, title FROM projects").fetchall()
        self.assertEqual([row["path"] for row in rows], [self.project_path])
        self.assertEqual(rows[0]["title"], "Detached")

        # Een verse manager (zoals na een herstart van de server) leest dezelfde afloop.
        restarted = scan_manager.ScanManager(self.db)
        after = restarted.status()
        self.assertFalse(after["running"])
        self.assertEqual(after["phase"], "done")
        self.assertEqual(after["projects_seen"], 1)

    def test_running_scan_can_be_stopped(self):
        self.slow_projects()
        manager = scan_manager.ScanManager(self.db)
        self.assertTrue(manager.start())
        self.wait_running(manager)

        self.assertTrue(manager.stop())
        self.assertTrue(manager.status()["stopping"], "de UI hoort meteen ‘stoppen’ te zien")

        final = self.wait_done(manager, timeout=30)
        self.assertFalse(final["running"])
        self.assertFalse(final["stopping"])
        self.assertEqual(final["phase"], "stopped")
        self.assertIsNone(final["error"])
        self.assertIsNotNone(final["finished_at"])
        # Nogmaals stoppen heeft geen zin meer.
        self.assertFalse(manager.stop())

    def wav_files(self, count=32):
        folder = os.path.join(self.root, "Audio")
        os.makedirs(folder, exist_ok=True)
        for index in range(count):
            with wave.open(os.path.join(folder, f"Opname {index}.wav"), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(8000)
                handle.writeframes(b"\x00\x00" * 8000)

    def test_audio_worker_stops_cleanly(self):
        self.wav_files()
        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, {
                "roots": [self.root], "sample_roots": [], "mappings": [],
                "scan_speed": 0.25,
            })
        manager = scan_manager.ScanManager(self.db)
        self.assertTrue(manager.start("audio"))
        self.wait_running(manager)
        self.assertTrue(manager.stop())

        final = self.wait_done(manager, timeout=30)
        self.assertEqual(final["phase"], "stopped")
        self.assertIsNone(final["error"])

    def test_sizes_worker_stops_without_marking_it_interrupted(self):
        self.slow_projects(count=40, folders=40)
        manager = scan_manager.ScanManager(self.db)
        self.assertTrue(manager.start("sizes"))
        self.wait_running(manager)
        self.assertTrue(manager.stop())

        final = self.wait_done(manager, timeout=30)
        self.assertEqual(final["phase"], "stopped")
        self.assertIsNone(final["error"])

    def test_stopping_an_idle_scan_does_nothing(self):
        manager = scan_manager.ScanManager(self.db)
        self.assertFalse(manager.stop())
        self.assertEqual(manager.status()["phase"], "idle")

    def test_worker_keeps_own_session_and_survives_manager(self):
        sleeper = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            start_new_session=True,
        )
        def stop_sleeper():
            if sleeper.poll() is None:
                sleeper.kill()
            sleeper.wait(timeout=5)

        self.addCleanup(stop_sleeper)
        started = scan_manager.pid_start_time(sleeper.pid)
        manager = scan_manager.ScanManager(self.db)
        scan_manager._write_status(
            scan_manager.status_path(self.db),
            {
                **scan_manager.IDLE_STATE,
                "running": True,
                "phase": "scanning folders",
                "started_at": time.time(),
                "updated_at": time.time(),
                "pid": sleeper.pid,
                "pid_start": started,
            },
        )

        self.assertEqual(os.getsid(sleeper.pid), sleeper.pid)
        self.assertNotEqual(os.getsid(sleeper.pid), os.getsid(0))
        self.assertTrue(manager.status()["running"])
        self.assertFalse(manager.start())

        # Een nieuwe manager zonder proceshandvat ziet het proces nog steeds.
        self.assertTrue(scan_manager.ScanManager(self.db).status()["running"])

        sleeper.terminate()
        sleeper.wait(timeout=5)
        state = manager.status()
        self.assertFalse(state["running"])
        self.assertEqual(state["phase"], "interrupted")
        self.assertIn("unexpectedly", state["error"])

    def test_dead_pid_marks_scan_interrupted(self):
        scan_manager._write_status(
            scan_manager.status_path(self.db),
            {
                **scan_manager.IDLE_STATE,
                "running": True,
                "phase": "scanning folders",
                "started_at": time.time(),
                "updated_at": time.time(),
                "pid": 99999999,
                "pid_start": 1.0,
            },
        )
        manager = scan_manager.ScanManager(self.db)
        state = manager.status()
        self.assertFalse(state["running"])
        self.assertEqual(state["phase"], "interrupted")
        with open(scan_manager.status_path(self.db), encoding="utf-8") as fh:
            persisted = json.load(fh)
        self.assertFalse(persisted["running"])
        self.assertEqual(persisted["phase"], "interrupted")

    def test_missing_or_corrupt_status_is_idle(self):
        manager = scan_manager.ScanManager(self.db)
        self.assertEqual(manager.status()["phase"], "idle")
        with open(scan_manager.status_path(self.db), "w", encoding="utf-8") as fh:
            fh.write("{geen json")
        self.assertEqual(manager.status()["phase"], "idle")

    def test_status_compacts_stored_duplicate_errors(self):
        errors = [
            f"/share/Freebuff.app/Contents/Frameworks/deel{index}: Invalid argument"
            for index in range(1000)
        ]
        scan_manager._write_status(
            scan_manager.status_path(self.db),
            {**scan_manager.IDLE_STATE, "phase": "done", "root_errors": errors},
        )

        state = scan_manager.ScanManager(self.db).status()
        self.assertEqual(len(state["root_errors"]), 1)
        self.assertIn("1000× Invalid argument", state["root_errors"][0])

        # Ook het bestand zelf is opgeruimd, niet alleen wat de UI te zien krijgt.
        path = scan_manager.status_path(self.db)
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(len(json.load(fh)["root_errors"]), 1)
        self.assertLess(os.path.getsize(path), 5000)

    def test_compact_errors_keeps_plain_messages(self):
        self.assertEqual(
            scan_manager.compact_errors(["No folders configured."]),
            ["No folders configured."],
        )
        self.assertEqual(
            scan_manager.compact_errors(["/pad: error", "/pad: error"]),
            ["2× error (e.g. /pad)"],
        )

    def test_worker_imports_from_its_own_directory(self):
        self.assertTrue(os.path.isfile(scan_manager.WORKER_SCRIPT))
        self.assertIn("scan_manager.py", scan_manager.WORKER_SCRIPT)


if __name__ == "__main__":
    unittest.main()
