import os
import tempfile
import unittest
from unittest import mock

import access


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def folder(self, name, mode=None):
        path = os.path.join(self.root, name)
        os.makedirs(path, exist_ok=True)
        if mode is not None:
            os.chmod(path, mode)
            self.addCleanup(os.chmod, path, 0o755)
        return path

    def test_readable_folder_is_ok(self):
        path = self.folder("Projects")
        item = access.probe(path)
        self.assertEqual(item["state"], "ok")
        self.assertEqual(item["path"], path)
        self.assertEqual(item["detail"], "")

    def test_empty_path_is_not_an_error(self):
        self.assertEqual(access.probe("")["state"], "empty")
        self.assertEqual(access.probe("   ")["state"], "empty")

    def test_missing_folder(self):
        item = access.probe(os.path.join(self.root, "Weg"))
        self.assertEqual(item["state"], "missing")
        self.assertIn("not there", item["detail"])

    def test_a_file_is_not_a_folder(self):
        path = os.path.join(self.root, "project.flp")
        with open(path, "wb") as fh:
            fh.write(b"FLhd")
        self.assertEqual(access.probe(path)["state"], "not-folder")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root leest alles")
    def test_folder_without_permission_is_denied(self):
        path = self.folder("Dicht", 0o000)
        item = access.probe(path)
        self.assertEqual(item["state"], "denied")
        self.assertIn("No access", item["detail"])

    def test_tilde_is_expanded(self):
        item = access.probe("~")
        self.assertEqual(item["state"], "ok")
        self.assertEqual(item["path"], os.path.abspath(os.path.expanduser("~")))

    def test_writable_export_folder_is_ok_and_leaves_nothing_behind(self):
        path = self.folder("Export")
        before = sorted(os.listdir(path))
        item = access.probe(path, access.WRITE)
        self.assertEqual(item["state"], "ok")
        self.assertEqual(sorted(os.listdir(path)), before)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root schrijft overal")
    def test_read_only_folder_is_caught_for_writing(self):
        path = self.folder("Alleen-lezen", 0o555)
        self.assertEqual(access.probe(path)["state"], "ok")
        item = access.probe(path, access.WRITE)
        self.assertEqual(item["state"], "denied")
        self.assertIn("not write", item["detail"])

    def test_read_only_disk_is_named_as_such(self):
        """Een echte EROFS-laag is hier niet te maken, dus die fout wordt nagespeeld."""
        path = self.folder("Schijf")
        error = OSError(30, "Read-only file system")
        with mock.patch("tempfile.mkstemp", side_effect=error):
            item = access.probe(path, access.WRITE)
        self.assertEqual(item["state"], "readonly")
        self.assertIn("read-only", item["detail"])


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.good = os.path.join(self.tmp.name, "Goed")
        self.bad = os.path.join(self.tmp.name, "Weg")
        os.makedirs(self.good)

    def test_group_lists_every_folder_with_its_own_state(self):
        group = access.group("projects", "Project folders", "rootsInput", access.READ,
                             [self.good, self.bad], "hint", required=True)
        self.assertEqual(group["total"], 2)
        self.assertEqual(group["ok_count"], 1)
        self.assertEqual([item["state"] for item in group["paths"]], ["ok", "missing"])
        self.assertEqual(group["state"], "missing")
        self.assertTrue(group["required"])
        self.assertEqual(group["field"], "rootsInput")

    def test_duplicates_and_blank_lines_are_dropped(self):
        group = access.group("projects", "Project folders", "rootsInput", access.READ,
                             [self.good, "", "  ", self.good + "/", " " + self.good], "hint")
        self.assertEqual(group["total"], 1)

    def test_a_single_string_is_one_path_not_one_per_character(self):
        group = access.group("projects", "Project folders", "rootsInput", access.READ,
                             self.good, "hint")
        self.assertEqual(group["total"], 1)
        self.assertEqual(group["state"], "ok")

    def test_rubbish_paths_are_ignored(self):
        group = access.group("projects", "Project folders", "rootsInput", access.READ,
                             [None, 3, {"a": 1}], "hint")
        self.assertEqual(group["total"], 0)
        self.assertEqual(group["state"], "empty")

    def test_an_empty_group_says_so(self):
        group = access.group("samples", "Sample libraries", "sampleRootsInput", access.READ,
                             [], "hint")
        self.assertEqual(group["state"], "empty")
        self.assertEqual(group["ok_count"], 0)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root leest alles")
    def test_the_worst_folder_decides_the_state_of_the_group(self):
        locked = os.path.join(self.tmp.name, "Dicht")
        os.makedirs(locked)
        os.chmod(locked, 0o000)
        self.addCleanup(os.chmod, locked, 0o755)
        # Ontbrekend is erger dan leesbaar, een weigering is erger dan ontbrekend.
        self.assertEqual(
            access.group("projects", "Project folders", "rootsInput", access.READ,
                         [self.good, self.bad], "hint")["state"],
            "missing",
        )
        self.assertEqual(
            access.group("projects", "Project folders", "rootsInput", access.READ,
                         [self.good, self.bad, locked], "hint")["state"],
            "denied",
        )


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(self.root)

    def test_report_covers_projects_samples_and_export(self):
        data = access.report([self.root], [], self.root, platform="darwin")
        self.assertEqual([group["id"] for group in data["groups"]],
                         ["projects", "samples", "export"])
        self.assertEqual([group["field"] for group in data["groups"]],
                         ["rootsInput", "sampleRootsInput", "exportDirInput"])
        self.assertEqual(data["groups"][0]["state"], "ok")
        self.assertEqual(data["groups"][1]["state"], "empty")
        self.assertEqual(data["groups"][2]["state"], "ok")
        self.assertEqual(data["platform"], "darwin")

    def test_export_folder_without_a_path_is_empty(self):
        data = access.report([self.root], [], "", platform="linux")
        self.assertEqual(data["groups"][2]["state"], "empty")
        self.assertEqual(data["groups"][2]["total"], 0)

    def test_macos_explains_that_the_app_cannot_ask_again(self):
        system = access.report([], [], "", platform="darwin")["system"]
        ids = [action["id"] for action in system["actions"]]
        self.assertEqual(ids, ["macos-folders", "macos-allfiles"])
        # De lijst waar de app ontbreekt heeft geen toevoegknop; dat misverstand
        # moet de tekst wegnemen in plaats van de gebruiker te laten zoeken.
        self.assertIn("no button", system["detail"])
        self.assertIn("Full Disk Access", system["detail"])

    def test_windows_gets_an_explanation_without_a_button(self):
        system = access.report([], [], "", platform="win32")["system"]
        self.assertEqual(system["actions"], [])
        self.assertIn("Controlled folder access", system["detail"])

    def test_linux_gets_an_explanation_without_a_button(self):
        system = access.report([], [], "", platform="linux")["system"]
        self.assertEqual(system["actions"], [])


class AskFoldersTests(unittest.TestCase):
    def test_macos_probes_the_standard_folders(self):
        """Alleen door echt te kijken stelt macOS de vraag die de app in de lijst zet."""
        seen = []

        def fake_probe(path, need=access.READ):
            seen.append(path)
            return {"path": path, "state": "ok", "detail": ""}

        with mock.patch.object(access, "probe", side_effect=fake_probe):
            result = access.ask_system_folders(platform="darwin")
        self.assertTrue(result["prompted"])
        self.assertEqual(len(result["folders"]), 3)
        home = os.path.expanduser("~")
        self.assertEqual(
            seen,
            [os.path.join(home, name) for name in ("Desktop", "Documents", "Downloads")],
        )

    def test_elsewhere_there_is_nothing_to_ask(self):
        result = access.ask_system_folders(platform="linux")
        self.assertFalse(result["prompted"])
        self.assertEqual(result["folders"], [])
        self.assertIn("rights on the folder", result["detail"])


class OpenPaneTests(unittest.TestCase):
    def test_macos_opens_the_files_and_folders_panel(self):
        with mock.patch("access.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0)
            self.assertTrue(access.open_pane("macos-folders", platform="darwin"))
        command = run.call_args[0][0]
        self.assertEqual(command[0], "open")
        self.assertIn("Privacy_FilesAndFolders", command[1])
        self.assertTrue(run.call_args[1]["check"] is False)

    def test_macos_opens_full_disk_access(self):
        with mock.patch("access.subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0)
            self.assertTrue(access.open_pane("macos-allfiles", platform="darwin"))
        self.assertIn("Privacy_AllFiles", run.call_args[0][0][1])

    def test_failure_of_open_is_reported(self):
        with mock.patch("access.subprocess.run", side_effect=OSError("no open")):
            self.assertFalse(access.open_pane("macos-folders", platform="darwin"))

    def test_off_macos_there_is_no_panel(self):
        with self.assertRaises(LookupError):
            access.open_pane("macos-folders", platform="win32")

    def test_unknown_item_is_refused(self):
        with self.assertRaises(LookupError):
            access.open_pane("something-else", platform="darwin")

    def test_an_empty_item_is_refused(self):
        with self.assertRaises(LookupError):
            access.open_pane("", platform="darwin")


if __name__ == "__main__":
    unittest.main()
