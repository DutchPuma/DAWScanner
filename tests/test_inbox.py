import json
import os
import tempfile
import unittest
import zipfile

import delivery
import inbox


class ReceiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inbox = os.path.join(self.tmp.name, "Received")

    def make_zip(self, entries, manifest=None, name="Song.zip"):
        path = os.path.join(self.tmp.name, name)
        with zipfile.ZipFile(path, "w") as archive:
            for arcname, data in entries.items():
                archive.writestr(arcname, data)
            if manifest is not None:
                archive.writestr(delivery.MANIFEST, json.dumps(manifest))
        return path

    def test_a_scanner_zip_is_unpacked_with_its_note(self):
        path = self.make_zip(
            {"Song.flp": b"FLhd", "Samples/kick.wav": b"RIFF"},
            {"title": "Puma: Ready?", "kind": "flp", "project": "Song.flp", "from": "Puma", "message": "check de drop"},
        )
        result = inbox.receive(path, self.inbox)
        self.assertEqual(os.path.basename(result["folder"]), "Puma Ready")
        self.assertEqual(result["project"], os.path.join(result["folder"], "Song.flp"))
        self.assertTrue(os.path.isfile(os.path.join(result["folder"], "Samples", "kick.wav")))
        self.assertEqual((result["from"], result["message"]), ("Puma", "check de drop"))
        self.assertEqual(inbox.shared_info(result["project"])["from"], "Puma")
        # Twee keer hetzelfde: een nieuwe map, niets overschreven.
        again = inbox.receive(path, self.inbox)
        self.assertEqual(os.path.basename(again["folder"]), "Puma Ready 2")

    def test_a_plain_zip_with_a_logic_bundle_works_too(self):
        path = self.make_zip({"Beat.logicx/Alternatives/000/ProjectData": b"\x00" * 10}, name="Beat.zip")
        result = inbox.receive(path, self.inbox)
        self.assertTrue(result["project"].endswith("Beat.logicx"))
        self.assertEqual(result["kind"], "logic")
        self.assertIsNone(inbox.shared_info(result["project"]))

    def test_paths_outside_the_folder_are_refused(self):
        for bad in ("../evil.flp", "/etc/evil.flp", "a/../../evil.flp"):
            path = self.make_zip({"Song.flp": b"x", bad: b"x"}, name="bad.zip")
            with self.assertRaises(inbox.ReceiveError):
                inbox.receive(path, self.inbox)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "evil.flp")))

    def test_links_and_zips_without_a_project_are_refused(self):
        path = os.path.join(self.tmp.name, "link.zip")
        with zipfile.ZipFile(path, "w") as archive:
            info = zipfile.ZipInfo("Song.flp")
            info.external_attr = (0o120777 << 16)
            archive.writestr(info, "/etc/passwd")
        with self.assertRaises(inbox.ReceiveError):
            inbox.receive(path, self.inbox)
        with self.assertRaises(inbox.ReceiveError):
            inbox.receive(self.make_zip({"notes.txt": b"hoi"}, name="none.zip"), self.inbox)
        not_zip = os.path.join(self.tmp.name, "x.zip")
        with open(not_zip, "wb") as fh:
            fh.write(b"geen zip")
        with self.assertRaises(inbox.ReceiveError):
            inbox.receive(not_zip, self.inbox)


class RoundTripTests(unittest.TestCase):
    def test_a_built_zip_opens_on_the_other_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            flp = os.path.join(tmp, "src", "Song.flp")
            kick = os.path.join(tmp, "lib", "kick.wav")
            for path in (flp, kick):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as fh:
                    fh.write(b"RIFF" + b"\x00" * 10)
            export = os.path.join(tmp, "export")
            os.makedirs(export)
            project = {"id": 1, "kind": "flp", "title": "Song", "path": flp, "tempo": 140,
                       "label": {"name": "Ready", "color": "#0f0"},
                       "samples": [{"raw": r"D:\\Samples\\kick.wav", "status": "ok", "resolved": kick}]}
            built = delivery.build(project, ["project", "samples"], export, sender="Puma", message="hoi")
            result = inbox.receive(built["path"], os.path.join(tmp, "in"))
            self.assertTrue(os.path.isfile(os.path.join(result["folder"], "Samples", "kick.wav")))
            self.assertEqual(result["label"], {"name": "Ready", "color": "#0f0"})
            with open(os.path.join(result["folder"], delivery.MANIFEST), encoding="utf-8") as fh:
                manifest = json.load(fh)
            self.assertEqual(manifest["samples"], {r"D:\\Samples\\kick.wav": "Samples/kick.wav"})
            self.assertEqual(manifest["tempo"], 140)
