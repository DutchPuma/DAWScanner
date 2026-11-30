"""Rauw renderen met de engine, en volledig via FL Studio zelf."""

import os
import stat
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest import mock

import daw_render
import render_jobs

# Doet wat FL doet: een wav met de naam van het project ernaast, en klaar.
FAKE_FL = '''#!{python}
import os, sys
args = sys.argv[1:]
assert "/R" in args and "/Ewav" in args, args
mode = os.environ.get("FAKE_FL_MODE")
flp = args[-1]
if mode == "linger":
    # Zoals FL op de Mac: eerst alleen de kop, dan plugins laden, dan de audio,
    # en daarna blijft hij open.
    import time
    with open(os.path.splitext(flp)[0] + ".wav", "wb") as handle:
        handle.write(b"RIFF" + bytes(40))
    time.sleep(3)
    with open(os.path.splitext(flp)[0] + ".wav", "ab") as handle:
        handle.write(b"x" * 8192)
    time.sleep(120)
elif mode == "header":
    # FL begint, schrijft de kop en blijft dan hangen.
    import time
    with open(os.path.splitext(flp)[0] + ".wav", "wb") as handle:
        handle.write(b"RIFF" + bytes(40))
    time.sleep(120)
elif mode != "silent":
    with open(os.path.splitext(flp)[0] + ".wav", "wb") as handle:
        handle.write(b"RIFF-from-fl")
'''


class RawMixTests(unittest.TestCase):
    def test_raw_turns_every_effect_off_and_sends_everything_to_the_master(self):
        from engine.cli import raw_mix

        effect = NS(enabled=True)
        master = NS(iid=0, is_master=True, effects=[NS(enabled=True)], low_gain=3, mid_gain=0, high_gain=0, routes=None)
        vocal = NS(iid=1, is_master=False, effects=[effect], low_gain=-4, mid_gain=2, high_gain=1, routes={})
        bus = NS(iid=2, is_master=False, effects=[], low_gain=0, mid_gain=0, high_gain=0, routes={5: 12800})
        song = NS(inserts=[master, vocal, bus])
        raw_mix(song)
        self.assertFalse(effect.enabled)
        self.assertFalse(master.effects[0].enabled)
        self.assertEqual((vocal.low_gain, vocal.mid_gain, vocal.high_gain), (0, 0, 0))
        self.assertIsNone(vocal.routes)  # stond nergens heen: nu gewoon naar de master
        self.assertIsNone(bus.routes)

    def test_a_raw_render_has_its_own_file(self):
        project = {"id": 4, "path": "/x/song.flp", "mtime": 1.0, "size": 9}
        self.assertNotEqual(render_jobs.render_target("/db/i.db", project),
                            render_jobs.render_target("/db/i.db", project, raw=True))
        self.assertNotEqual(render_jobs.render_target("/db/i.db", project, raw=True),
                            render_jobs.render_target("/db/i.db", project, daw=True))
        self.assertIn("--raw", render_jobs.engine_command("/x/song.flp", "/o.wav", "/s.json", raw=True))


class FlStudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fl = os.path.join(self.tmp.name, "FL64")
        with open(self.fl, "w") as handle:
            handle.write(FAKE_FL.format(python=sys.executable))
        os.chmod(self.fl, os.stat(self.fl).st_mode | stat.S_IEXEC)
        self.project_dir = os.path.join(self.tmp.name, "My Song")
        os.makedirs(self.project_dir)
        self.flp = os.path.join(self.project_dir, "My Song.flp")
        with open(self.flp, "wb") as handle:
            handle.write(b"FLhd-project")
        # Een export van de gebruiker met dezelfde naam mag nooit geraakt worden.
        self.own_export = os.path.join(self.project_dir, "My Song.wav")
        with open(self.own_export, "wb") as handle:
            handle.write(b"user-export")
        patcher = mock.patch.dict(os.environ, {"DAWSCANNER_FL_APP": self.fl})
        patcher.start()
        self.addCleanup(patcher.stop)

    def fl_info(self):
        found = daw_render.find_fl_studio()
        return {**found, "platform": "win"}  # het nep-FL volgt de Windows-schakelaars

    def test_the_commands_follow_the_manual(self):
        mac = {"platform": "mac", "app": "/Applications/FL Studio 2025.app", "name": "FL Studio 2025"}
        # Op de Mac: het programma zelf, met de map (``open --args`` negeert FL).
        self.assertEqual(daw_render.render_command(mac, "/tmp/dawscanner-fl-x/a.flp"),
                         ["/Applications/FL Studio 2025.app/Contents/MacOS/OsxFL",
                          "-R", "-Ewav", "-F/tmp/dawscanner-fl-x/"])
        win = {"platform": "win", "app": r"C:\FL\FL64.exe", "name": "FL Studio 2025"}
        self.assertEqual(daw_render.render_command(win, "c:/p/a.flp"), [r"C:\FL\FL64.exe", "/R", "/Ewav", "c:/p/a.flp"])

    def test_the_newest_fl_studio_wins(self):
        self.assertGreater(daw_render._version_key("FL Studio 2025.app"), daw_render._version_key("FL Studio 21.app"))

    def test_fl_renders_a_copy_and_the_users_files_stay(self):
        before = sorted(os.listdir(self.project_dir))
        out = os.path.join(self.tmp.name, "renders", "4-full.wav")
        steps = []
        result = daw_render.render(self.flp, out, fl=self.fl_info(), progress=lambda v, m: steps.append(v))
        self.assertTrue(result["ok"])
        with open(out, "rb") as handle:
            self.assertEqual(handle.read(), b"RIFF-from-fl")
        self.assertEqual(sorted(os.listdir(self.project_dir)), before)  # kopie en zijn wav zijn weg
        with open(self.own_export, "rb") as handle:
            self.assertEqual(handle.read(), b"user-export")
        self.assertEqual(steps[-1], 100)

    def test_fl_that_stays_open_is_closed_once_the_wav_is_done(self):
        out = os.path.join(self.tmp.name, "renders", "5-full.wav")
        started = time.time()
        with mock.patch.dict(os.environ, {"FAKE_FL_MODE": "linger"}), \
                mock.patch.object(daw_render, "STABLE_SECONDS", 1.0):
            result = daw_render.render(self.flp, out, fl=self.fl_info())
        self.assertTrue(result["ok"])
        self.assertLess(time.time() - started, 30)  # niet de 120 s van het nep-FL afgewacht
        with open(out, "rb") as handle:
            self.assertEqual(len(handle.read()), 44 + 8192)  # niet afgekapt na de kop

    def test_a_wav_that_stays_a_bare_header_is_an_error(self):
        out = os.path.join(self.tmp.name, "renders", "6-full.wav")
        started = time.time()
        with mock.patch.dict(os.environ, {"FAKE_FL_MODE": "header"}), \
                mock.patch.object(daw_render, "EMPTY_SECONDS", 2.0):
            with self.assertRaises(daw_render.DawError):
                daw_render.render(self.flp, out, fl=self.fl_info())
        self.assertLess(time.time() - started, 30)
        self.assertFalse(os.path.exists(out))

    def test_the_users_folder_is_never_touched(self):
        before = {name: os.path.getmtime(os.path.join(self.project_dir, name)) for name in os.listdir(self.project_dir)}
        daw_render.render(self.flp, os.path.join(self.tmp.name, "o.wav"), fl=self.fl_info())
        after = {name: os.path.getmtime(os.path.join(self.project_dir, name)) for name in os.listdir(self.project_dir)}
        self.assertEqual(before, after)

    def test_fl_that_writes_nothing_is_an_error_and_leaves_no_trace(self):
        before = sorted(os.listdir(self.project_dir))
        with mock.patch.dict(os.environ, {"FAKE_FL_MODE": "silent"}):
            with self.assertRaises(daw_render.DawError):
                daw_render.render(self.flp, os.path.join(self.tmp.name, "o.wav"), fl=self.fl_info())
        self.assertEqual(sorted(os.listdir(self.project_dir)), before)

    def test_without_fl_studio_there_is_a_clear_message(self):
        with mock.patch.object(daw_render, "find_fl_studio", return_value=None):
            with self.assertRaisesRegex(daw_render.DawError, "not installed"):
                daw_render.render(self.flp, os.path.join(self.tmp.name, "o.wav"))

    def test_an_open_fl_studio_is_not_disturbed(self):
        with mock.patch.object(daw_render, "fl_running", return_value=True):
            with self.assertRaisesRegex(daw_render.DawError, "Close"):
                daw_render.render(self.flp, os.path.join(self.tmp.name, "o.wav"), fl=self.fl_info())

    def test_the_queue_links_a_full_render(self):
        done = {}
        project = {"id": 7, "path": self.flp, "mtime": 1.0, "size": 12, "kind": "flp"}
        queue = render_jobs.RenderQueue(os.path.join(self.tmp.name, "index.db"), lambda pid: project,
                                        lambda p: {}, lambda pid, path: done.__setitem__(pid, path))
        with mock.patch.object(daw_render, "find_fl_studio", return_value=self.fl_info()):
            queue.enqueue([7], force=True, options={"daw": True})
            deadline = time.time() + 20
            while time.time() < deadline and queue.status(7).get("state") not in ("done", "failed"):
                time.sleep(0.05)
        job = queue.status(7)
        self.assertEqual(job.get("state"), "done", job)
        self.assertEqual(done[7], render_jobs.render_target(queue.db_path, project, daw=True))
        info = render_jobs.render_info(queue.db_path, done[7])
        self.assertEqual(info["source"], "fl")

    def test_logic_has_no_full_render(self):
        project = {"id": 8, "path": self.flp, "mtime": 1.0, "size": 12, "kind": "logic"}
        queue = render_jobs.RenderQueue(os.path.join(self.tmp.name, "index.db"), lambda pid: project,
                                        lambda p: {}, lambda pid, path: None)
        queue.enqueue([8], force=True, options={"daw": True})
        deadline = time.time() + 10
        while time.time() < deadline and queue.status(8).get("state") not in ("done", "failed"):
            time.sleep(0.05)
        self.assertIn("Logic", queue.status(8).get("error", ""))


class ServerDawTests(unittest.TestCase):
    def setUp(self):
        import json
        import threading

        import indexer
        from server import create_server

        self.json = json
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "i.db")
        self.server = create_server("127.0.0.1", 0, self.db)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        flp = os.path.join(self.tmp.name, "a.flp")
        with open(flp, "wb") as handle:
            handle.write(b"FLhd")
        with indexer.session(self.db) as conn:
            self.flp_id = conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime) VALUES(?, 'flp', ?, 'a.flp', ?, 4, 1)",
                (flp, self.tmp.name, self.tmp.name)).lastrowid
            self.logic_id = conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime) VALUES(?, 'logic', ?, 'b.logicx', ?, 4, 1)",
                (flp + ".logicx", self.tmp.name, self.tmp.name)).lastrowid
            conn.commit()

    def call(self, method, path, body=None):
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        payload = self.json.dumps(body).encode() if body is not None else None
        conn.request(method, path, body=payload, headers={"Content-Type": "application/json"} if payload else {})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def test_status_says_whether_fl_studio_is_there(self):
        import server

        server.App._fl_cache = (0.0, None)
        with mock.patch.object(daw_render, "find_fl_studio", return_value=None):
            status, body = self.call("GET", "/api/renders")
            self.assertIsNone(self.json.loads(body)["fl_studio"])
            status, body = self.call("POST", f"/api/projects/{self.flp_id}/render-audio", {"daw": True})
            self.assertEqual(status, 400, body)
            self.assertIn(b"not installed", body)
        server.App._fl_cache = (0.0, None)
        with mock.patch.object(daw_render, "find_fl_studio",
                               return_value={"platform": "mac", "app": "/A/FL Studio 2025.app", "name": "FL Studio 2025"}):
            status, body = self.call("GET", "/api/renders")
            self.assertEqual(self.json.loads(body)["fl_studio"], "FL Studio 2025")
            status, body = self.call("POST", f"/api/projects/{self.logic_id}/render-audio", {"daw": True})
            self.assertEqual(status, 400, body)
        server.App._fl_cache = (0.0, None)


if __name__ == "__main__":
    unittest.main()


class RetryKeepsTheModeTests(unittest.TestCase):
    """Opnieuw proberen maakt van een FL-render geen rauwe render."""

    def test_keep_leaves_the_options_of_each_job_alone(self):
        import tempfile as _tempfile
        from unittest import mock as _mock

        import server

        with _tempfile.TemporaryDirectory() as tmp:
            app = server.App(os.path.join(tmp, "i.db"))
            seen = []
            with _mock.patch("render_jobs.engine_problem", return_value=None), \
                    _mock.patch.object(server.App, "_fl_studio", return_value={"name": "FL Studio 2025"}), \
                    _mock.patch.object(app.renders, "enqueue",
                                    side_effect=lambda ids, force=False, options=None: seen.append(options) or 0):
                app.render_batch({"ids": [1, 2], "force": True, "keep": True})
                app.render_batch({"ids": [1, 2], "force": True})
                app.render_batch({"ids": [1, 2], "force": True, "daw": True})
        self.assertEqual(seen, [None, {"raw": True}, {"daw": True}])

    def test_a_full_render_does_not_need_the_engine(self):
        import tempfile as _tempfile
        from unittest import mock as _mock

        import server

        with _tempfile.TemporaryDirectory() as tmp:
            app = server.App(os.path.join(tmp, "i.db"))
            with _mock.patch("render_jobs.engine_problem", return_value="numpy is missing"), \
                    _mock.patch.object(server.App, "_fl_studio", return_value={"name": "FL Studio 2025"}), \
                    _mock.patch.object(app.renders, "enqueue", return_value=0):
                app.render_batch({"ids": [1], "daw": True})  # geen ValueError
                with self.assertRaises(ValueError):
                    app.render_batch({"ids": [1]})
