"""Overal met effecten: welke render de speler gebruikt."""

import os
import tempfile
import time
import unittest

import render_jobs


class EffectsAudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.flp = os.path.join(self.tmp.name, "song.flp")
        self.wav = os.path.join(self.tmp.name, "song.wav")
        for path in (self.flp, self.wav):
            with open(path, "wb") as fh:
                fh.write(b"x")

    def project(self, **extra):
        return {"id": 7, "path": self.flp, "mtime": os.path.getmtime(self.flp), "size": 1, "kind": "flp", **extra}

    def test_a_fresh_export_from_fl_wins(self):
        self.assertEqual(render_jobs.fresh_export(self.project(preview=self.wav)), self.wav)

    def test_an_export_older_than_the_project_is_not_used(self):
        old = time.time() - 3600
        os.utime(self.wav, (old, old))
        self.assertIsNone(render_jobs.fresh_export(self.project(preview=self.wav)))
        self.assertIsNone(render_jobs.fresh_export(self.project()))
        self.assertIsNone(render_jobs.fresh_export(self.project(preview=self.wav, kind="logic")))

    def test_a_new_engine_or_project_version_gets_a_new_render(self):
        db = os.path.join(self.tmp.name, "index.db")
        first = render_jobs.effects_target(db, self.project())
        self.assertEqual(first, render_jobs.effects_target(db, self.project()))
        self.assertNotEqual(first, render_jobs.effects_target(db, self.project(mtime=1)))
        self.assertTrue(first.startswith(render_jobs.render_dir(db)))


if __name__ == "__main__":
    unittest.main()
