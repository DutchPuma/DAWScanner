import os
import tempfile
import unittest

import indexer


class PruneSharedAudioTests(unittest.TestCase):
    """Het opruimen na het verwijderen van een gedeeld pakket."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Albums")
        self.gone = os.path.join(self.root, "Gone")
        self.kept = os.path.join(self.root, "Kept")
        os.makedirs(self.gone)
        os.makedirs(self.kept)
        for folder, name in ((self.gone, "gone.wav"), (self.kept, "kept.wav")):
            with open(os.path.join(folder, name), "wb") as fh:
                fh.write(b"RIFF" + b"\x00" * 24)
        for folder in (self.gone, self.kept):
            with open(os.path.join(folder, "dawscanner-album.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            with open(os.path.join(folder, "cover.jpg"), "wb") as fh:
                fh.write(b"\xff\xd8\xff")
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        with indexer.connect(self.db) as conn, conn:
            conn.execute(
                "INSERT INTO music_tracks(path, name, added_at) VALUES (?, ?, ?)",
                (os.path.join(self.kept, "kept.wav"), "kept.wav", 0),
            )
            track_id = conn.execute("SELECT id FROM music_tracks").fetchone()["id"]
            conn.execute(
                "INSERT INTO music_packs(name, folder, created_at) VALUES ('Kept', ?, 0)",
                (self.kept,),
            )
            pack_id = conn.execute("SELECT id FROM music_packs").fetchone()["id"]
            conn.execute(
                "INSERT INTO music_pack_tracks(pack_id, track_id, position) VALUES (?, ?, 0)",
                (pack_id, track_id),
            )

    def test_only_the_given_folder_is_pruned(self):
        with indexer.connect(self.db) as conn:
            result = indexer.prune_shared_audio(conn, self.root, self.gone)
        self.assertEqual(result["removed"], 1)
        self.assertFalse(os.path.isdir(self.gone))
        self.assertTrue(os.path.isfile(os.path.join(self.kept, "kept.wav")))
        self.assertTrue(os.path.isfile(os.path.join(self.kept, "dawscanner-album.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.kept, "cover.jpg")))

    def test_a_live_pack_keeps_its_manifest_and_cover(self):
        with indexer.connect(self.db) as conn:
            result = indexer.prune_shared_audio(conn, self.root, self.kept)
        self.assertEqual(result["removed"], 0)
        self.assertTrue(os.path.isfile(os.path.join(self.kept, "kept.wav")))
        self.assertTrue(os.path.isfile(os.path.join(self.kept, "dawscanner-album.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.kept, "cover.jpg")))

    def test_without_a_folder_nothing_is_removed(self):
        with indexer.connect(self.db) as conn:
            result = indexer.prune_shared_audio(conn, self.root)
        self.assertEqual(result, {"removed": 0, "folders": 0})
        self.assertTrue(os.path.isfile(os.path.join(self.gone, "gone.wav")))
        self.assertTrue(os.path.isfile(os.path.join(self.gone, "dawscanner-album.json")))

    def test_a_folder_outside_the_root_is_refused(self):
        outside = os.path.join(self.tmp.name, "outside")
        os.makedirs(outside)
        victim = os.path.join(outside, "keep.wav")
        with open(victim, "wb") as fh:
            fh.write(b"keep")
        with indexer.connect(self.db) as conn:
            result = indexer.prune_shared_audio(conn, self.root, outside)
        self.assertEqual(result["removed"], 0)
        self.assertTrue(os.path.isfile(victim))


if __name__ == "__main__":
    unittest.main()
