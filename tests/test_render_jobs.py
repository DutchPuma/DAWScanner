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


    def test_a_failure_keeps_the_whole_trace_in_a_log(self):
        self.queue._jobs[2] = {"state": "running"}
        self.queue._log_failure(2, self.projects[2], "KeyError: 7232",
                                "Traceback (most recent call last):\n  File \"render.py\", line 276\nKeyError: 7232")
        self.assertIn("render.py", self.queue._jobs[2]["trace"])
        with open(os.path.join(self.tmp.name, "render-errors.log"), encoding="utf-8") as handle:
            log = handle.read()
        self.assertIn(self.projects[2]["path"], log)
        self.assertIn("line 276", log)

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


class DeliveryTests(unittest.TestCase):
    """Een kopie van elke klare render in de map die je in de renderstudio koos."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dest = os.path.join(self.tmp.name, "My renders")
        os.makedirs(self.dest)
        self.project = {"id": 7, "kind": "flp", "path": "/x/Haters.flp", "name": "Haters.flp", "title": "J Jordan: Haters"}
        self.queue = render_jobs.RenderQueue(os.path.join(self.tmp.name, "i.db"), lambda _id: self.project,
                                             lambda _p: {}, lambda *_: None)
        self.queue.dest_dir = lambda: self.dest

    def finish(self, path, options, **job):
        self.queue._options[7] = options
        self.queue._jobs[7] = {"state": "done", "path": path, **job}
        self.queue._deliver(7)
        return self.queue.status(7)

    def test_a_render_is_copied_with_a_readable_name_and_never_overwrites(self):
        render = os.path.join(self.tmp.name, "7-abc.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF")
        first = self.finish(render, {"raw": True})
        self.assertEqual(os.path.basename(first["delivered"]), "J Jordan- Haters - raw.wav")
        second = self.finish(render, {"raw": True})
        self.assertEqual(os.path.basename(second["delivered"]), "J Jordan- Haters - raw (2).wav")
        self.assertTrue(os.path.isfile(render))  # de eigen render van DAWScanner blijft voor de speler

    def test_separate_tracks_go_into_their_own_folder(self):
        folder = os.path.join(self.tmp.name, "7-tracks-fx")
        os.makedirs(folder)
        with open(os.path.join(folder, "02 Vocals.wav"), "wb") as handle:
            handle.write(b"RIFF")
        job = self.finish(folder, {"tracks": [2], "effects": True}, tracks_dir=True)
        self.assertEqual(os.path.basename(job["delivered"]), "J Jordan- Haters - tracks (with effects)")
        self.assertEqual(os.listdir(job["delivered"]), ["02 Vocals.wav"])

    def test_without_a_folder_nothing_is_copied_and_a_missing_folder_is_a_warning(self):
        render = os.path.join(self.tmp.name, "7.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF")
        self.queue.dest_dir = lambda: ""
        self.assertNotIn("delivered", self.finish(render, {"raw": True}))
        self.queue.dest_dir = lambda: os.path.join(self.tmp.name, "gone")
        job = self.finish(render, {"daw": True})
        self.assertNotIn("delivered", job)
        self.assertTrue(any("is not there" in warning for warning in job.get("warnings", [])))


class PlayingTracksTests(unittest.TestCase):
    """Losse sporen voor een wachtrij van projecten: wat speelt, min wat je standaard uitzet."""

    def queue_for(self, project):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return render_jobs.RenderQueue(os.path.join(tmp.name, "i.db"), lambda _id: project, lambda _p: {}, lambda *_: None)

    def test_the_playing_tracks_minus_the_skipped_ones_are_rendered(self):
        queue = self.queue_for({"id": 7, "kind": "flp", "path": "/x/a.flp"})
        queue._options[7] = {"tracks": "playing", "skip": [1], "effects": True}
        seen = []
        listed = [{"iid": 1, "playing": True}, {"iid": 2, "playing": True}, {"iid": 3, "playing": False}, {"iid": 5, "playing": True}]
        with mock.patch.object(render_jobs.track_render, "list_tracks", return_value=listed), \
                mock.patch.object(queue, "_render_tracks_fl", side_effect=lambda pid, project, tracks: seen.append(tracks)):
            queue._render_one(7)
        self.assertEqual(seen, [[2, 5]])

    def test_nothing_left_is_a_clear_failure(self):
        queue = self.queue_for({"id": 7, "kind": "flp", "path": "/x/a.flp"})
        queue._options[7] = {"tracks": "playing", "skip": [1], "effects": True}
        with mock.patch.object(render_jobs.track_render, "list_tracks", return_value=[{"iid": 1, "playing": True}]):
            queue._render_one(7)
        job = queue.status(7)
        self.assertEqual(job["state"], "failed")
        self.assertIn("no track left", job["error"])

    def test_logic_projects_have_no_separate_tracks(self):
        queue = self.queue_for({"id": 7, "kind": "logic", "path": "/x/a.logicx"})
        queue._options[7] = {"tracks": "playing", "effects": False}
        queue._render_one(7)
        self.assertIn("only available for FL Studio", queue.status(7)["error"])


class MixQueueTests(unittest.TestCase):
    """Instrumental en Acapella in de wachtrij: zangsporen per project op naam."""

    queue_for = PlayingTracksTests.queue_for

    def test_auto_instrumental_renders_the_tracks_without_vocals(self):
        queue = self.queue_for({"id": 7, "kind": "flp", "path": "/x/a.flp"})
        queue._options[7] = {"mix": "instrumental", "tracks": "auto", "effects": True}
        listed = [{"iid": 1, "playing": True, "vocal": False}, {"iid": 2, "playing": True, "vocal": True}]
        seen = []
        with mock.patch.object(render_jobs.track_render, "list_tracks", return_value=listed), \
                mock.patch.object(render_jobs.track_render, "render_mix_with_fl",
                                  side_effect=lambda flp, out, tracks, **_: seen.append((out, tracks)) or {"app": "FL"}):
            queue._render_one(7)
        self.assertEqual(seen[0][1], [1])
        self.assertTrue(seen[0][0].endswith("7-instrumental.wav"))
        job = queue.status(7)
        self.assertEqual(job["state"], "done")
        self.assertEqual(job["mix"], "instrumental")
        self.assertEqual(render_jobs.delivery_label(queue._options[7], {}, job), "Instrumental")

    def test_an_acapella_without_vocal_names_says_so(self):
        queue = self.queue_for({"id": 7, "kind": "flp", "path": "/x/a.flp"})
        queue._options[7] = {"mix": "acapella", "tracks": "auto", "effects": True}
        with mock.patch.object(render_jobs.track_render, "list_tracks",
                               return_value=[{"iid": 1, "playing": True, "vocal": False}]):
            queue._render_one(7)
        self.assertIn("no vocal track", queue.status(7)["error"])

    def test_chosen_tracks_win_over_the_names(self):
        queue = self.queue_for({"id": 7, "kind": "flp", "path": "/x/a.flp"})
        queue._options[7] = {"mix": "acapella", "tracks": [4, 5], "effects": True}
        seen = []
        with mock.patch.object(render_jobs.track_render, "render_mix_with_fl",
                               side_effect=lambda flp, out, tracks, **_: seen.append(tracks) or {"app": "FL"}):
            queue._render_one(7)
        self.assertEqual(seen, [[4, 5]])


class StopProcessTests(unittest.TestCase):
    """Een render die niet op SIGTERM reageert mag niet blijven draaien."""

    def test_a_process_that_ignores_terminate_is_killed(self):
        class Proc:
            def __init__(self):
                self.terminated = False
                self.killed = False

            def terminate(self):
                self.terminated = True

            def poll(self):
                return -9 if self.killed else None

            def kill(self):
                self.killed = True

        proc = Proc()
        render_jobs._stop_process(proc, grace=0.05)
        deadline = time.time() + 2
        while time.time() < deadline and not proc.killed:
            time.sleep(0.01)
        self.assertTrue(proc.terminated)
        self.assertTrue(proc.killed)

    def test_a_process_that_stops_is_not_killed(self):
        class Proc:
            def __init__(self):
                self.killed = False

            def terminate(self):
                pass

            def poll(self):
                return 0

            def kill(self):
                self.killed = True

        proc = Proc()
        render_jobs._stop_process(proc, grace=0.05)
        time.sleep(0.2)
        self.assertFalse(proc.killed)
