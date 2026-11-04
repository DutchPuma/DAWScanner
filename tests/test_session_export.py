import json
import os
import shutil
import tempfile
import unittest

import session_export


class SessionExportTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def write_manifest(self, data: dict) -> None:
        with open(os.path.join(self.folder, session_export.MANIFEST), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def manifest(self) -> dict:
        data = {
            "tempo": 128,
            "duration": 12.5,
            "tracks": [
                {"file": "insert-001.flac", "name": "Kick", "volume_db": -3.0,
                 "pan": -0.25, "length": 12.5},
                {"file": "insert-002.flac", "name": 'Bass "sub"', "volume_db": 0,
                 "pan": 0, "length": 12.5, "mute": True},
            ],
        }
        self.write_manifest(data)
        return data

    def test_writes_a_reaper_session_next_to_the_stems(self):
        self.manifest()
        result = session_export.write_session(self.folder)

        self.assertEqual(result["tracks"], 2)
        self.assertEqual(result["path"], os.path.join(self.folder, "session.rpp"))
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertFalse(os.path.exists(result["path"] + ".part"))

        with open(result["path"], encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("TEMPO 128 4 4", text)
        self.assertIn('NAME "Kick"', text)
        self.assertIn("VOLPAN -3.00 -0.250", text)
        self.assertIn("MUTESOLO 1 0 0", text)
        self.assertIn('FILE "' + os.path.join(self.folder, "insert-001.flac") + '"', text)
        # Een aanhalingsteken in een spoor mag het .rpp niet breken.
        self.assertIn("Bass 'sub'", text)

    def test_one_track_per_stem(self):
        self.manifest()
        text = session_export.build_rpp(session_export.read_manifest(self.folder), self.folder)
        self.assertEqual(text.count("<TRACK"), 2)
        self.assertTrue(text.startswith("<REAPER_PROJECT"))

    def test_without_manifest_it_says_what_is_missing(self):
        with self.assertRaises(ValueError) as caught:
            session_export.write_session(self.folder)
        self.assertIn("stems.json", str(caught.exception))

    def test_empty_manifest_is_refused(self):
        self.write_manifest({"tracks": []})
        with self.assertRaises(ValueError):
            session_export.write_session(self.folder)
        self.assertFalse(os.path.exists(os.path.join(self.folder, "session.rpp")))

    def test_bad_manifest_is_ignored(self):
        with open(os.path.join(self.folder, session_export.MANIFEST), "w", encoding="utf-8") as handle:
            handle.write("not json")
        self.assertIsNone(session_export.read_manifest(self.folder))

    def test_missing_numbers_fall_back(self):
        self.write_manifest({"tracks": [{"file": "a.flac", "length": "x"}]})
        text = session_export.build_rpp(session_export.read_manifest(self.folder), self.folder)
        self.assertIn("TEMPO 120 4 4", text)
        self.assertIn("LENGTH 0.000000", text)
        self.assertIn("VOLPAN 0.00 0.000", text)


if __name__ == "__main__":
    unittest.main()
