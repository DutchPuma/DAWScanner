import json
import os
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import wave
from unittest import mock

import render_jobs

FAKE_ENGINE = textwrap.dedent('''
    import json, sys, wave
    args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
    mode = open(args["--flp"]).read().strip()
    print(json.dumps({"progress": 40, "message": "Mixing"}), flush=True)
    if mode == "fail":
        print(json.dumps({"ok": False, "error": "RuntimeError: no samples"}), flush=True)
        sys.exit(1)
    if mode == "crash":
        sys.exit(-1 & 0xFF)
    samples = json.load(open(args["--samples"]))
    with wave.open(args["--out"], "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\\x00\\x00" * 2 * 800)
    print(json.dumps({"ok": True, "path": args["--out"], "duration": 0.1, "samples": samples}), flush=True)
''')


class RenderQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        self.engine = os.path.join(self.tmp.name, "fake_engine.py")
        with open(self.engine, "w") as fh:
            fh.write(FAKE_ENGINE)
        self.projects = {}
        self.done = {}
        for pid, mode in ((1, "ok"), (2, "fail"), (3, "crash")):
            path = os.path.join(self.tmp.name, f"p{pid}.flp")
            with open(path, "w") as fh:
                fh.write(mode)
            self.projects[pid] = {"id": pid, "path": path, "mtime": 1.0, "size": 2, "kind": "flp"}
        patches = [
            mock.patch.object(render_jobs, "engine_problem", return_value=None),
            mock.patch.object(
                render_jobs, "engine_command",
                lambda flp, out, samples: [sys.executable, self.engine, "--flp", flp, "--out", out, "--samples", samples],
            ),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.queue = render_jobs.RenderQueue(
            self.db,
            lambda pid: self.projects.get(pid),
            lambda project: {0: "/samples/kick.wav"},
            lambda pid, path: self.done.__setitem__(pid, path),
        )

    def wait_idle(self):
        deadline = time.time() + 20
        while time.time() < deadline:
            status = self.queue.status()
            if not status["running"] and not status["queued"]:
                return status
            time.sleep(0.05)
        self.fail("render queue did not finish")

    def test_a_render_is_written_and_linked(self):
        self.assertEqual(self.queue.enqueue([1]), 1)
        status = self.wait_idle()
        job = status["jobs"]["1"]
        self.assertEqual(job["state"], "done", job)
        self.assertTrue(os.path.isfile(self.done[1]))
        self.assertTrue(render_jobs.is_engine_render(self.db, self.done[1]))
        with wave.open(self.done[1]) as w:
            self.assertEqual(w.getnchannels(), 2)

    def test_engine_errors_and_crashes_are_reported_and_the_queue_continues(self):
        self.queue.enqueue([2, 3, 1])
        status = self.wait_idle()
        self.assertEqual(status["jobs"]["2"]["state"], "failed")
        self.assertIn("no samples", status["jobs"]["2"]["error"])
        self.assertEqual(status["jobs"]["3"]["state"], "failed")
        self.assertEqual(status["jobs"]["1"]["state"], "done")
        self.assertEqual(list(self.done), [1])

    def test_a_done_project_is_not_rendered_twice_unless_forced(self):
        self.queue.enqueue([1])
        self.wait_idle()
        self.assertEqual(self.queue.enqueue([1]), 0)
        self.assertEqual(self.queue.enqueue([1], force=True), 1)
        self.wait_idle()

    def test_missing_engine_is_a_clear_failure(self):
        with mock.patch.object(render_jobs, "engine_problem", return_value="The render engine needs numpy."):
            self.queue.enqueue([1])
            status = self.wait_idle()
        self.assertIn("numpy", status["jobs"]["1"]["error"])

    def test_render_target_changes_when_the_project_changes(self):
        first = render_jobs.render_target(self.db, self.projects[1])
        changed = dict(self.projects[1], mtime=2.0)
        self.assertNotEqual(first, render_jobs.render_target(self.db, changed))

    def test_stems_land_in_a_folder_and_are_not_linked_as_a_render(self):
        script = os.path.join(self.tmp.name, "fake_stems.py")
        with open(script, "w") as fh:
            fh.write(textwrap.dedent('''
                import json, os, sys
                args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
                os.makedirs(args["--out"], exist_ok=True)
                open(os.path.join(args["--out"], "insert-001.flac"), "wb").close()
                print(json.dumps({"ok": True, "path": args["--out"], "tracks": 1, "seconds": 1.0}), flush=True)
            '''))

        def command(flp, out, samples, **extra):
            return [sys.executable, script, "--flp", flp, "--out", out, "--samples", samples]

        with mock.patch.object(render_jobs, "engine_command", command):
            self.assertEqual(self.queue.enqueue([1], options={"stems": True}), 1)
            status = self.wait_idle()
        job = status["jobs"]["1"]
        self.assertEqual(job["state"], "done", job)
        self.assertTrue(job.get("stems"))
        self.assertTrue(os.path.isdir(job["path"]))
        self.assertTrue(os.path.isfile(os.path.join(job["path"], "insert-001.flac")))
        # Een map sporen is geen render: hij wordt niet aan het project gekoppeld.
        self.assertNotIn(1, self.done)
        self.assertIn("average", status)


class EnginePythonTests(unittest.TestCase):
    """De server mag draaien met een Python zonder de engine-pakketten."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_the_engine_uses_the_install_engine_venv(self):
        venv = os.path.join(self.tmp.name, "python3")
        open(venv, "w").close()

        def missing(python):
            return ["pyflp"] if python == sys.executable else []

        with mock.patch.object(render_jobs, "ENGINE_VENV", venv), \
                mock.patch.object(render_jobs, "_missing_in", side_effect=missing), \
                mock.patch.object(render_jobs.resources, "is_frozen", return_value=False):
            self.assertEqual(render_jobs.engine_python(), venv)
            self.assertEqual(render_jobs.engine_command("a.flp", "o.wav", "s.json")[0], venv)
            self.assertIsNone(render_jobs.engine_problem())

    def test_without_a_venv_the_problem_names_the_packages(self):
        with mock.patch.object(render_jobs, "ENGINE_VENV", os.path.join(self.tmp.name, "nope")), \
                mock.patch.object(render_jobs, "_missing_in", return_value=["pyflp", "pedalboard"]), \
                mock.patch.object(render_jobs.resources, "is_frozen", return_value=False):
            self.assertEqual(render_jobs.engine_python(), sys.executable)
            problem = render_jobs.engine_problem()
            self.assertIn("pyflp, pedalboard", problem)
            self.assertIn("pip install -r requirements-engine.txt", problem)
