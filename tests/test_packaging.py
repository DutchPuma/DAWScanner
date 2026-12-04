"""Tests voor het inpakken: waar de app zijn bestanden vindt, welke poort hij pakt
en hoe het losse scanproces in een pakket wordt gestart."""

import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import indexer
import mkapp
import places
import resources
import scan_manager
import server as server_module
from server import create_server
from tests.flp_builder import project_blob


class ResourceTests(unittest.TestCase):
    def test_without_a_package_the_app_dir_is_the_source_dir(self):
        self.assertFalse(resources.is_frozen())
        self.assertEqual(resources.base_dir(), os.path.dirname(os.path.abspath(indexer.__file__)))
        self.assertEqual(resources.source_dir(), os.path.dirname(os.path.abspath(resources.__file__)))

    def test_a_package_reads_its_files_from_the_unpacked_dir(self):
        with mock.patch.object(resources.sys, "frozen", True, create=True), \
                mock.patch.object(resources.sys, "_MEIPASS", "/tmp/uitgepakt", create=True):
            self.assertTrue(resources.is_frozen())
            self.assertEqual(resources.base_dir(), "/tmp/uitgepakt")
            self.assertEqual(resources.resource("web"), os.path.join("/tmp/uitgepakt", "web"))
            # Ook in een pakket wijst source_dir naar de broncode zelf.
            self.assertEqual(
                resources.source_dir(), os.path.dirname(os.path.abspath(resources.__file__))
            )

    def test_missing_unpacked_dir_falls_back_to_the_executable(self):
        with mock.patch.object(resources.sys, "frozen", True, create=True), \
                mock.patch.object(resources.sys, "_MEIPASS", None, create=True):
            expected = os.path.dirname(os.path.abspath(sys.executable))
            self.assertEqual(resources.base_dir(), expected)

    def test_the_web_ui_is_where_the_server_looks_for_it(self):
        web = resources.resource("web")
        self.assertTrue(os.path.isdir(web))
        for name in ("index.html", "app.js", "style.css", "themes.js"):
            self.assertTrue(os.path.isfile(os.path.join(web, name)), name)
        self.assertEqual(server_module.WEB_DIR, web)


class PortTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)

    def test_candidate_ports_start_at_the_asked_port(self):
        self.assertEqual(server_module.candidate_ports(8765, 3), [8765, 8766, 8767])

    def test_candidate_ports_do_not_run_past_the_last_port(self):
        self.assertEqual(
            server_module.candidate_ports(65530, 10),
            [65530, 65531, 65532, 65533, 65534, 65535],
        )

    def test_a_port_the_system_chooses_is_left_alone(self):
        self.assertEqual(server_module.candidate_ports(0), [0])
        self.assertEqual(server_module.candidate_ports(70000), [70000])

    def test_nothing_listening_is_not_an_existing_instance(self):
        port = free_port()
        self.assertFalse(server_module.existing_instance("127.0.0.1", port, self.db, timeout=0.5))

    def test_an_existing_instance_is_found_by_its_index(self):
        server = create_server("127.0.0.1", 0, self.db)
        port = server.server_address[1]
        thread = self.serve(server)
        try:
            self.assertTrue(server_module.existing_instance("127.0.0.1", port, self.db))
            # Dezelfde app maar een andere index is een ander exemplaar.
            other = os.path.join(self.tmp.name, "ander.db")
            indexer.init_db(other)
            self.assertFalse(server_module.existing_instance("127.0.0.1", port, other))
        finally:
            stop_serving(server, thread)

    def test_an_existing_instance_for_the_same_index_is_reused(self):
        server = create_server("127.0.0.1", 0, self.db)
        port = server.server_address[1]
        thread = self.serve(server)
        try:
            with self.assertRaises(server_module.InstanceRunning) as caught:
                server_module.open_server("127.0.0.1", port, self.db)
            self.assertEqual(caught.exception.url, f"http://127.0.0.1:{port}/")
        finally:
            stop_serving(server, thread)

    def test_a_package_moves_to_the_next_port_when_the_port_is_taken(self):
        port = self.block_a_port()

        with mock.patch.object(server_module.resources, "is_frozen", return_value=True):
            server = server_module.open_server("127.0.0.1", port, self.db, span=3)
        self.addCleanup(server.server_close)
        self.assertEqual(server.server_address[1], port + 1)

    def test_without_a_package_a_taken_port_stays_an_error(self):
        port = self.block_a_port()

        with mock.patch.object(server_module.resources, "is_frozen", return_value=False):
            with self.assertRaises(OSError):
                server_module.open_server("127.0.0.1", port, self.db, span=3)

    def block_a_port(self) -> int:
        """Houd een poort bezet met iets anders dan deze app."""
        blocker = socket.socket()
        self.addCleanup(blocker.close)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        return blocker.getsockname()[1]

    def serve(self, server):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        # Wachten tot het antwoord op /api/state er echt is.
        for _ in range(150):
            if server_module.existing_instance("127.0.0.1", server.server_address[1], self.db):
                return thread
            time.sleep(0.02)
        self.fail("de server werd niet bereikbaar")


class BrowserTests(unittest.TestCase):
    def test_from_the_folder_the_browser_opens_only_when_asked(self):
        self.assertFalse(server_module.browser_wanted(False, False))
        self.assertTrue(server_module.browser_wanted(True, False))

    def test_a_package_opens_no_browser_by_itself(self):
        # Een pakket opent zijn eigen venster; een tab is geen vervanging.
        with mock.patch.object(server_module.resources, "is_frozen", return_value=True):
            self.assertFalse(server_module.browser_wanted(False, False))
            self.assertFalse(server_module.browser_wanted(False, True))
            self.assertTrue(server_module.browser_wanted(True, False), "--open blijft een bewuste keuze")
            self.assertFalse(server_module.browser_wanted(True, True), "--no-open wint")


class WindowTests(unittest.TestCase):
    def test_from_the_folder_a_window_opens_only_when_asked(self):
        self.assertFalse(server_module.window_wanted(False, False))
        self.assertTrue(server_module.window_wanted(True, False))

    def test_a_package_opens_a_window_by_itself(self):
        with mock.patch.object(server_module.resources, "is_frozen", return_value=True):
            self.assertTrue(server_module.window_wanted(False, False))
            self.assertFalse(server_module.window_wanted(False, True))
            self.assertFalse(server_module.window_wanted(True, True), "--no-window wint")

    def test_a_package_without_a_window_falls_back_to_the_browser(self):
        # Een ontbrekende GTK-stack is geen reden om een geïnstalleerde app te
        # laten weigeren: de pagina gaat naar de browser en de reden staat in
        # het log, zodat je kunt zien wat je mist.
        with mock.patch.object(server_module.window, "problem",
                               return_value="PyGObject is not installed"), \
                mock.patch.object(server_module, "report_window_failure") as report, \
                mock.patch.object(server_module, "open_server") as started, \
                mock.patch.object(server_module, "open_in_browser") as browser, \
                mock.patch.object(server_module.resources, "is_frozen", return_value=True):
            server = started.return_value
            server.server_address = ("127.0.0.1", 1234)
            server.serve_forever.side_effect = KeyboardInterrupt
            self.assertEqual(server_module.main([]), 0)
        self.assertTrue(report.called, "de reden hoort in het log")
        self.assertTrue(started.called, "de app hoort gewoon te starten")
        self.assertTrue(browser.called, "zonder venster gaat de pagina naar de browser")

    def test_from_the_folder_a_missing_window_is_not_fatal(self):
        # Daar is de terminal de uitvoer, dus een regel volstaat; geen rapport,
        # geen afgebroken start.
        # open_in_browser moet gemockt: zonder venster gaat de pagina hier naar
        # de browser, en zonder mock opent de suite bij elke run een echte tab op
        # http://127.0.0.1:1234.
        with mock.patch.object(server_module.window, "problem",
                               return_value="pywebview is not available"), \
                mock.patch.object(server_module, "report_window_failure") as report, \
                mock.patch.object(server_module, "open_server") as started, \
                mock.patch.object(server_module, "open_in_browser") as browser, \
                mock.patch.object(server_module.resources, "is_frozen", return_value=False):
            server = started.return_value
            server.server_address = ("127.0.0.1", 1234)
            server.serve_forever.side_effect = KeyboardInterrupt
            self.assertEqual(server_module.main(["--window"]), 0)
        self.assertFalse(report.called)
        browser.assert_called_once_with("http://127.0.0.1:1234/")

    def test_open_still_opens_the_browser(self):
        with mock.patch.object(server_module, "open_server") as started, \
                mock.patch.object(server_module, "open_in_browser") as browser:
            server = started.return_value
            server.server_address = ("127.0.0.1", 1234)
            server.serve_forever.side_effect = KeyboardInterrupt
            self.assertEqual(server_module.main(["--open"]), 0)
        self.assertTrue(browser.called, "--open blijft de browser openen")


class WindowRunTests(unittest.TestCase):
    class FakeServer:
        """Een server die blijft draaien tot er om gestopt wordt."""

        server_address = ("127.0.0.1", 4242)

        def __init__(self):
            self.app = mock.Mock()
            self.stopped = threading.Event()
            self.closed = False

        def serve_forever(self):
            self.stopped.wait(10)

        def shutdown(self):
            self.stopped.set()

        def server_close(self):
            self.closed = True

    def test_closing_the_window_stops_the_app(self):
        server = self.FakeServer()
        with mock.patch.object(server_module.window, "problem", return_value=None), \
                mock.patch.object(server_module.window, "show") as shown, \
                mock.patch.object(server_module, "open_server", return_value=server), \
                mock.patch.object(server_module, "open_in_browser") as browser, \
                mock.patch.object(server_module.resources, "is_frozen", return_value=True):
            # show() blokkeert normaal tot het venster dicht gaat; hier is dat
            # meteen, dus de app hoort daarna te stoppen.
            self.assertEqual(server_module.main([]), 0)
        shown.assert_called_once_with("http://127.0.0.1:4242/")
        self.assertTrue(server.closed, "na het sluiten van het venster hoort de server dicht te gaan")
        self.assertFalse(browser.called, "met een venster hoort er geen browser bij te komen")


class WorkerCommandTests(unittest.TestCase):
    def test_outside_a_package_the_worker_is_the_script_itself(self):
        command = scan_manager.worker_command("/tmp/index.db", "sizes")
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[1], scan_manager.WORKER_SCRIPT)
        self.assertEqual(command[2:], ["--worker", "--db", "/tmp/index.db", "--sizes"])
        self.assertEqual(scan_manager.worker_cwd(), os.path.dirname(scan_manager.WORKER_SCRIPT))

    def test_in_a_package_the_app_starts_itself_as_the_worker(self):
        with mock.patch.object(scan_manager.resources, "is_frozen", return_value=True):
            command = scan_manager.worker_command("/tmp/index.db", "audio")
            self.assertEqual(
                command, [sys.executable, "--worker", "--db", "/tmp/index.db", "--audio"]
            )
            self.assertNotIn(scan_manager.WORKER_SCRIPT, command)
            self.assertEqual(
                scan_manager.worker_cwd(), os.path.dirname(os.path.abspath(sys.executable))
            )

    def test_a_full_scan_needs_no_extra_option(self):
        self.assertEqual(scan_manager.worker_command("/tmp/index.db", "scan")[-1], "/tmp/index.db")


class WorkerEntryTests(unittest.TestCase):
    """Een pakket start zichzelf opnieuw met --worker; server.py moet dat doorsturen."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        self.root = os.path.join(self.tmp.name, "Projects")
        folder = os.path.join(self.root, "Techno")
        os.makedirs(folder)
        self.project_path = os.path.join(folder, "Worker.flp")
        with open(self.project_path, "wb") as handle:
            handle.write(project_blob(title="Worker", tempo=128.0))
        indexer.init_db(self.db)
        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, {"roots": [self.root], "sample_roots": [], "mappings": []})

    def test_server_py_runs_the_scan_when_asked_for_the_worker(self):
        # Zo start een pakket zijn eigen scanproces: hetzelfde uitvoerbare bestand,
        # met --worker. Uit de map is dat server.py met --worker.
        process = subprocess.Popen(
            [
                sys.executable,
                os.path.join(resources.source_dir(), "server.py"),
                "--worker",
                "--db",
                self.db,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=resources.source_dir(),
        )
        try:
            self.assertEqual(process.wait(timeout=60), 0)
        finally:
            if process.poll() is None:
                process.kill()

        state = scan_manager.ScanManager(self.db).status()
        self.assertFalse(state["running"], "de scan hoort klaar te zijn")
        self.assertEqual(state["phase"], "done")
        self.assertEqual(state["projects_seen"], 1)
        with indexer.connect(self.db) as conn:
            titles = [row["title"] for row in conn.execute("SELECT title FROM projects")]
        self.assertEqual(titles, ["Worker"])


class DataPathTests(unittest.TestCase):
    def test_windows_keeps_its_data_in_localappdata(self):
        with mock.patch.object(indexer.os, "name", "nt"), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": r"C:\Users\puma\AppData\Local"}):
            self.assertEqual(
                indexer.default_db_path(),
                os.path.join(r"C:\Users\puma\AppData\Local", "dawscanner", "index.db"),
            )

    def test_macos_and_linux_keep_the_old_location(self):
        # Een bestaande index mag na deze wijziging niet ineens ergens anders staan.
        with mock.patch.object(indexer.os, "name", "posix"), \
                mock.patch.dict(os.environ, {"XDG_DATA_HOME": "/tmp/xdg"}):
            self.assertEqual(indexer.default_db_path(), "/tmp/xdg/dawscanner/index.db")


class HomeFolderTests(unittest.TestCase):
    def test_home_falls_back_when_pwd_is_missing(self):
        with mock.patch.object(places, "pwd", None):
            self.assertEqual(places._home(), os.path.expanduser("~"))

    def test_the_module_works_without_the_pwd_module(self):
        # Windows heeft geen pwd; zo ziet die situatie eruit.
        code = (
            "import sys\n"
            "sys.modules['pwd'] = None\n"
            "sys.path.insert(0, %r)\n"
            "import places\n"
            "print(places._home())\n" % resources.source_dir()
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            cwd=resources.source_dir(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip())


class IconTests(unittest.TestCase):
    def test_the_icon_files_are_there_for_both_platforms(self):
        # Het bouwen van de .app en de .exe mag niet van Pillow afhangen: de
        # bestanden staan er al; alleen opnieuw tekenen vraagt Pillow.
        packaging = os.path.join(resources.source_dir(), "packaging")
        with open(os.path.join(packaging, "icon-1024.png"), "rb") as handle:
            self.assertEqual(handle.read(8), b"\x89PNG\r\n\x1a\n")
        with open(os.path.join(packaging, "DAWScanner.icns"), "rb") as handle:
            self.assertEqual(handle.read(4), b"icns")
        with open(os.path.join(packaging, "DAWScanner.ico"), "rb") as handle:
            self.assertEqual(handle.read(4), b"\x00\x00\x01\x00")


class BuildScriptTests(unittest.TestCase):
    """Wat het bouwscript maakt, zonder PyInstaller er echt bij te halen.

    De Windows-versie kan hier niet gebouwd worden (PyInstaller bouwt niet over
    platforms heen), dus leggen deze tests vast hoe dat bestand eruit moet zien.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dist = Path(self.tmp.name) / "dist"
        self.dist.mkdir()
        self.patch(mkapp, "DIST", self.dist)

    def patch(self, module, name, value):
        patcher = mock.patch.object(module, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_installer(self, kind):
        """Doet alsof PyInstaller klaar is en levert het resultaat op."""
        calls = []

        def fake(args):
            calls.append(args)
            if kind == "windows":
                (self.dist / f"{args[args.index('--name') + 1]}.exe").write_bytes(b"MZ")
            else:
                app = self.dist / f"{args[args.index('--name') + 1]}.app"
                (app / "Contents" / "MacOS").mkdir(parents=True)
                (app / "Contents" / "MacOS" / f"{args[args.index('--name') + 1]}").write_bytes(b"\xcf\xfa\xed\xfe")
                (app / "Contents" / "Info.plist").write_bytes(b"")
            return 0

        self.patch(mkapp, "run_pyinstaller", fake)
        return calls

    def test_windows_build_is_one_exe_named_after_the_python_bits(self):
        bits = struct.calcsize("P") * 8
        calls = self.fake_installer("windows")
        self.assertEqual(mkapp.build_windows("1.0.0"), 0)

        args = calls[0]
        self.assertEqual(args[args.index("--name") + 1], f"DAWScanner-{bits}bit")
        self.assertIn("--onefile", args, "één bestand om weg te geven")
        self.assertIn("--windowed", args, "geen zwart consolevenster naast de app")
        self.assertIn(str(mkapp.PACKAGING / "DAWScanner.ico"), args)
        data = args[args.index("--add-data") + 1]
        self.assertEqual(data, f"{mkapp.WEB_DIR}{os.pathsep}web")
        self.assertTrue((self.dist / f"DAWScanner-{bits}bit.exe").is_file())

    def test_macos_build_makes_an_app_and_a_dmg(self):
        calls = self.fake_installer("macos")
        self.patch(mkapp, "stamp_bundle_version", lambda app, version: None)
        dmgs = []
        self.patch(mkapp, "make_dmg", lambda app, dmg: dmgs.append(dmg))

        self.assertEqual(mkapp.build_macos("1.2.3"), 0)

        args = calls[0]
        self.assertEqual(args[args.index("--name") + 1], mkapp.APP_NAME)
        self.assertIn("--onedir", args, "een .app is altijd een map")
        self.assertIn("--windowed", args)
        self.assertIn(str(mkapp.PACKAGING / "DAWScanner.icns"), args)
        self.assertEqual(args[args.index("--osx-bundle-identifier") + 1], mkapp.BUNDLE_ID)
        self.assertEqual(len(dmgs), 1)
        self.assertTrue(dmgs[0].name.endswith(".dmg"), dmgs[0].name)
        # De map waaruit de .app is opgebouwd hoort niet in dist te blijven staan.
        self.assertFalse((self.dist / mkapp.APP_NAME).exists())

    def test_building_for_the_other_platform_is_refused_here(self):
        other = "windows" if sys.platform == "darwin" else "macos"
        self.assertEqual(mkapp.main(["--target", other]), 2)

    def test_a_present_builder_is_used_as_it_is(self):
        with mock.patch.object(mkapp.importlib.util, "find_spec", return_value=object()), \
                mock.patch.object(mkapp.subprocess, "run") as run, \
                mock.patch.object(mkapp.os, "execv") as execv:
            mkapp.ensure_builder()
        run.assert_not_called()
        execv.assert_not_called()

    def test_a_missing_builder_gets_its_own_environment(self):
        # PyInstaller hoort niet in de Python van het systeem te belanden: het
        # bouwen krijgt een eigen omgeving in packaging/.venv.
        venv_python = mkapp.PACKAGING / ".venv" / (
            "Scripts/python.exe" if os.name == "nt" else "bin/python3"
        )
        # Alsof er nog geen omgeving staat, ook als die van deze machine er wel is.
        with mock.patch.object(mkapp.importlib.util, "find_spec", return_value=None), \
                mock.patch.object(Path, "exists", return_value=False), \
                mock.patch.object(mkapp.subprocess, "run") as run, \
                mock.patch.object(mkapp.os, "execv") as execv:
            mkapp.ensure_builder()

        self.assertEqual(len(run.call_args_list), 2, "omgeving maken en PyInstaller zetten")
        self.assertEqual(run.call_args_list[0].args[0][1:3], ["-m", "venv"])
        self.assertIn("pip", run.call_args_list[1].args[0])
        self.assertEqual(execv.call_args.args[0], str(venv_python))
        self.assertEqual(execv.call_args.args[1][1], str(Path(mkapp.__file__).resolve()))


def free_port() -> int:
    """Een poortnummer waarop niets luistert (en dat meteen weer vrij is)."""
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def stop_serving(server, thread) -> None:
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
