import json
import os
import tempfile
import time
import unittest

import cleanup
import indexer
from tests.flp_builder import song_blob


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        self.song_dir = os.path.join(self.root, "Song")
        self.other_dir = os.path.join(self.root, "Other")
        os.makedirs(self.song_dir)
        os.makedirs(self.other_dir)
        self.library = os.path.join(self.tmp.name, "Library")
        os.makedirs(self.library)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)

        self.paths = {}
        for folder, name in ((self.song_dir, "used.wav"), (self.song_dir, "unused.wav"),
                             (self.song_dir, "sampler.wav"), (self.song_dir, "shared.wav"),
                             (self.library, "outside.wav")):
            path = os.path.join(folder, name)
            with open(path, "wb") as fh:
                fh.write(b"RIFF" + name.encode() + b"\x00" * 32)
            self.paths[name] = path

        blob = song_blob(
            title="Song",
            channels=[
                {"iid": 0, "name": "Vocals gebruikt", "sample": "used.wav",
                 "type_hint": "Audio Clip"},
                {"iid": 1, "name": "Vocals ongebruikt", "sample": "unused.wav",
                 "type_hint": "Audio Clip"},
                {"iid": 2, "name": "Sampler", "sample": "sampler.wav"},
                {"iid": 3, "name": "Gedeeld", "sample": "shared.wav",
                 "type_hint": "Audio Clip"},
                {"iid": 4, "name": "Buiten", "sample": self.paths["outside.wav"],
                 "type_hint": "Audio Clip"},
            ],
            playlist=[
                {"position": 0, "length": 384, "channel": 0, "track": 0},
            ],
        )
        self.song = self.write(self.song_dir, "Song.flp", blob)
        other = song_blob(
            title="Other",
            channels=[
                {"iid": 0, "name": "Deelt", "sample": "shared.wav",
                 "type_hint": "Audio Clip"},
            ],
            playlist=[{"position": 0, "length": 64, "channel": 0, "track": 0}],
        )
        self.other = self.write(self.other_dir, "Other.flp", other)

        with indexer.connect(self.db) as conn:
            self.song_id = self.add_project(conn, self.song, self.song_dir, "Song.flp")
            self.other_id = self.add_project(conn, self.other, self.other_dir, "Other.flp")
            for iid, name in ((0, "used.wav"), (1, "unused.wav"), (2, "sampler.wav"),
                              (3, "shared.wav")):
                self.add_sample(conn, self.song_id, name, self.paths[name])
            self.add_sample(conn, self.song_id, self.paths["outside.wav"],
                            self.paths["outside.wav"])
            self.add_sample(conn, self.other_id, "shared.wav", self.paths["shared.wav"])
            conn.commit()

    def write(self, folder: str, name: str, data: bytes) -> str:
        path = os.path.join(folder, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def add_project(self, conn, path: str, folder: str, name: str) -> int:
        stat = os.stat(path)
        cursor = conn.execute(
            "INSERT INTO projects (path, kind, root, name, dir, size, mtime) "
            "VALUES (?, 'flp', ?, ?, ?, ?, ?)",
            (path, self.root, name, folder, stat.st_size, stat.st_mtime),
        )
        return cursor.lastrowid

    def add_sample(self, conn, project_id: int, raw: str, resolved: str) -> None:
        conn.execute("INSERT OR IGNORE INTO sample_names (raw) VALUES (?)", (raw,))
        name_id = conn.execute(
            "SELECT id FROM sample_names WHERE raw = ?", (raw,)
        ).fetchone()[0]
        conn.execute("INSERT OR IGNORE INTO sample_paths (path) VALUES (?)", (resolved,))
        path_id = conn.execute(
            "SELECT id FROM sample_paths WHERE path = ?", (resolved,)
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO samples (project_id, name_id, status, path_id) VALUES (?, ?, 'ok', ?)",
            (project_id, name_id, path_id),
        )

    def find(self):
        with indexer.connect(self.db) as conn:
            return cleanup.find_unused(conn)

    def test_only_unplaced_audio_clips_inside_the_project_folder(self):
        result = self.find()
        names = [item["name"] for item in result["items"]]
        # used.wav staat op de tijdlijn, sampler.wav zit in een sampler,
        # shared.wav gebruikt een ander project en outside.wav ligt buiten de map.
        self.assertEqual(names, ["unused.wav"])
        self.assertEqual(result["projects"], 2)
        self.assertEqual(result["errors"], [])
        item = result["items"][0]
        self.assertEqual(item["project_id"], self.song_id)
        self.assertEqual(item["channel"], 1)
        self.assertEqual(item["channel_name"], "Vocals ongebruikt")
        self.assertEqual(item["path"], os.path.realpath(self.paths["unused.wav"]))
        self.assertGreater(item["size"], 0)

    def test_progress_and_project_filter(self):
        calls = []
        with indexer.connect(self.db) as conn:
            result = cleanup.find_unused(
                conn, project_ids=[self.song_id],
                progress=lambda done, total, name: calls.append((done, total, name)),
            )
        self.assertEqual(calls, [(1, 1, "Song.flp")])
        self.assertEqual([item["name"] for item in result["items"]], ["unused.wav"])
        self.assertEqual(result["projects"], 1)

    def test_trash_restore_and_purge(self):
        with indexer.connect(self.db) as conn:
            items = cleanup.find_unused(conn, project_ids=[self.song_id])["items"]
        manifest = cleanup.move_to_trash(self.db, items)
        self.assertEqual(len(manifest["items"]), 1)
        self.assertFalse(os.path.exists(self.paths["unused.wav"]))

        batches = cleanup.list_trash(self.db)
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0]["count"], 1)
        batch = batches[0]
        item = batch["items"][0]
        self.assertEqual(item["original"], os.path.realpath(self.paths["unused.wav"]))
        trashed = cleanup.batch_audio_file(self.db, batch["id"], item["id"])
        self.assertTrue(trashed and os.path.isfile(trashed))

        result = cleanup.restore(self.db, batch["id"])
        self.assertEqual(result["restored"], 1)
        self.assertTrue(os.path.isfile(self.paths["unused.wav"]))
        self.assertEqual(cleanup.list_trash(self.db), [])

        # Opnieuw verplaatsen en nu definitief verwijderen.
        with indexer.connect(self.db) as conn:
            items = cleanup.find_unused(conn, project_ids=[self.song_id])["items"]
        manifest = cleanup.move_to_trash(self.db, items)
        purge = cleanup.purge(self.db, manifest["id"])
        self.assertEqual(purge["removed"], 1)
        self.assertFalse(os.path.exists(self.paths["unused.wav"]))
        self.assertEqual(cleanup.list_trash(self.db), [])

    def test_restore_never_overwrites(self):
        with indexer.connect(self.db) as conn:
            items = cleanup.find_unused(conn, project_ids=[self.song_id])["items"]
        manifest = cleanup.move_to_trash(self.db, items)
        with open(self.paths["unused.wav"], "wb") as fh:
            fh.write(b"nieuw bestand")

        result = cleanup.restore(self.db, manifest["id"])
        self.assertEqual(result["restored"], 0)
        self.assertEqual(len(result["failed"]), 1)
        with open(self.paths["unused.wav"], "rb") as fh:
            self.assertEqual(fh.read(), b"nieuw bestand")
        batches = cleanup.list_trash(self.db)
        self.assertEqual(len(batches), 1)
        self.assertTrue(batches[0]["items"][0]["exists"])

    def test_a_tampered_manifest_cannot_reach_outside_the_batch(self):
        with indexer.connect(self.db) as conn:
            items = cleanup.find_unused(conn, project_ids=[self.song_id])["items"]
        manifest = cleanup.move_to_trash(self.db, items)
        folder = os.path.join(cleanup.trash_root(self.db), manifest["id"])
        manifest_path = os.path.join(folder, "manifest.json")
        with open(manifest_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        victim = os.path.join(self.tmp.name, "victim.wav")
        with open(victim, "wb") as fh:
            fh.write(b"keep me")
        data["items"][0]["trashed"] = victim
        with open(manifest_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        result = cleanup.restore(self.db, manifest["id"])
        self.assertEqual(result["restored"], 0)
        self.assertTrue(os.path.isfile(victim))
        purge = cleanup.purge(self.db, manifest["id"])
        self.assertEqual(purge["removed"], 0)
        self.assertTrue(os.path.isfile(victim))

    def test_restore_refuses_a_target_outside_the_known_folders(self):
        with indexer.connect(self.db) as conn:
            items = cleanup.find_unused(conn, project_ids=[self.song_id])["items"]
        manifest = cleanup.move_to_trash(self.db, items)
        folder = os.path.join(cleanup.trash_root(self.db), manifest["id"])
        manifest_path = os.path.join(folder, "manifest.json")
        with open(manifest_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        outside = os.path.join(self.tmp.name, "elders.wav")
        data["items"][0]["original"] = outside
        with open(manifest_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        result = cleanup.restore(self.db, manifest["id"], allowed_roots=[self.root])
        self.assertEqual(result["restored"], 0)
        self.assertEqual(len(result["failed"]), 1)
        self.assertFalse(os.path.exists(outside))

    def test_batch_ids_are_checked(self):
        with self.assertRaises(cleanup.CleanupError):
            cleanup.restore(self.db, "../index.db")
        with self.assertRaises(cleanup.CleanupError):
            cleanup.batch_audio_file(self.db, "20260101-000000-abcdef", 1)

    def test_unknown_or_modified_projects_are_not_moved(self):
        # Een gewijzigd project (nieuwe save) levert bij heranalyse geen
        # kandidaten meer op; de server verplaatst dan niets.
        with indexer.connect(self.db) as conn:
            items = cleanup.find_unused(conn, project_ids=[self.song_id])["items"]
        blob = song_blob(
            title="Song",
            channels=[
                {"iid": 1, "name": "Vocals ongebruikt", "sample": "unused.wav",
                 "type_hint": "Audio Clip"},
            ],
            playlist=[{"position": 0, "length": 384, "channel": 1, "track": 0}],
        )
        time.sleep(0.01)
        self.write(self.song_dir, "Song.flp", blob)
        with indexer.connect(self.db) as conn:
            again = cleanup.find_unused(conn, project_ids=[self.song_id])["items"]
        self.assertEqual(again, [])
        self.assertEqual(len(items), 1)
        self.assertTrue(os.path.exists(self.paths["unused.wav"]))


if __name__ == "__main__":
    unittest.main()
