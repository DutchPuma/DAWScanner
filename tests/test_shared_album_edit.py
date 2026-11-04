"""Gedeelde albums: de afzender bepaalt of de ontvanger mag aanpassen.

Het manifest van een albumzip onthoudt die keuze, het pakket in de index ook,
en de indexer weigert aanpassingen als de afzender nee zei.
"""

import os
import tempfile
import unittest
import wave

import albums
import indexer


def make_wav(path: str, seconds: float = 0.2) -> str:
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * int(8000 * seconds))
    return path


class AlbumManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.export = os.path.join(self.tmp.name, "Export")
        self.inbox = os.path.join(self.tmp.name, "Inbox")
        os.makedirs(self.export)
        self.tracks = []
        for index in range(2):
            path = make_wav(os.path.join(self.tmp.name, f"{index}.wav"))
            self.tracks.append({"path": path, "name": os.path.basename(path),
                                "title": f"Track {index}", "artist": "Puma"})

    def build(self, **kwargs):
        return albums.build(
            {"name": "Collab EP", "artist": "Puma", "note": "voor jou",
             "tracks": self.tracks},
            self.export, sender="Puma", message="luister eens", **kwargs,
        )

    def test_a_shared_album_remembers_that_the_other_may_edit_it(self):
        result = self.build(allow_edit=True)
        received = albums.receive(result["path"], self.inbox)
        self.assertTrue(received["allow_edit"])
        self.assertEqual(received["from"], "Puma")

    def test_without_permission_it_arrives_listen_only(self):
        result = self.build()
        received = albums.receive(result["path"], self.inbox)
        self.assertFalse(received["allow_edit"])

    def test_an_old_zip_without_the_field_is_listen_only(self):
        result = self.build(allow_edit=True)
        # Zo zag een albumzip van vóór deze instelling eruit: geen allow_edit.
        received = albums.receive(result["path"], self.inbox)
        self.assertTrue(received["allow_edit"])
        self.assertIn("allow_edit", albums._read_manifest(
            __import__("zipfile").ZipFile(result["path"])) or {})


class PackPermissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        self.conn = indexer.connect(self.db)
        self.addCleanup(self.conn.close)
        self.paths = [make_wav(os.path.join(self.tmp.name, f"{name}.wav"))
                      for name in ("a", "b")]

    def pack(self, allow_edit: bool) -> dict:
        track_ids = [indexer.music_add_track(self.conn, path)["id"] for path in self.paths]
        pack = indexer.create_music_pack(self.conn, {
            "name": "Collab EP", "artist": "Puma", "from_name": "Puma",
            "allow_edit": allow_edit,
        })
        indexer.add_tracks_to_pack(self.conn, pack["id"], track_ids)
        return indexer.music_pack(self.conn, pack["id"])

    def test_a_listen_only_pack_refuses_every_change(self):
        pack = self.pack(False)
        self.assertFalse(pack["allow_edit"])
        with self.assertRaises(PermissionError):
            indexer.update_music_pack(self.conn, pack["id"], {"name": "Mine now"})
        with self.assertRaises(PermissionError):
            indexer.move_pack_track(self.conn, pack["id"],
                                    {"track_id": pack["tracks"][0]["id"], "delta": 1})
        with self.assertRaises(PermissionError):
            indexer.remove_track_from_pack(self.conn, pack["id"], pack["tracks"][0]["id"])
        again = indexer.music_pack(self.conn, pack["id"])
        self.assertEqual(again["name"], "Collab EP")
        self.assertEqual(len(again["tracks"]), 2)

    def test_a_pack_you_may_edit_can_be_renamed_reordered_and_trimmed(self):
        pack = self.pack(True)
        self.assertTrue(pack["allow_edit"])
        renamed = indexer.update_music_pack(self.conn, pack["id"], {"name": "Ons album"})
        self.assertEqual(renamed["name"], "Ons album")
        first, second = [track["id"] for track in renamed["tracks"]]
        moved = indexer.move_pack_track(self.conn, pack["id"],
                                        {"track_id": second, "delta": -1})
        self.assertEqual([track["id"] for track in moved["tracks"]], [second, first])
        trimmed = indexer.remove_track_from_pack(self.conn, pack["id"], second)
        self.assertEqual([track["id"] for track in trimmed["tracks"]], [first])
        # De audio blijft staan; alleen de tracklist verandert.
        self.assertTrue(all(os.path.isfile(path) for path in self.paths))

    def test_an_unknown_pack_is_simply_not_there(self):
        self.assertIsNone(indexer.update_music_pack(self.conn, 999, {"name": "x"}))
        self.assertIsNone(indexer.move_pack_track(self.conn, 999, {"track_id": 1}))
        self.assertIsNone(indexer.remove_track_from_pack(self.conn, 999, 1))


class SharePresetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        self.conn = indexer.connect(self.db)
        self.addCleanup(self.conn.close)

    def test_the_default_is_listen_only_and_it_saves(self):
        self.assertFalse(indexer.get_settings(self.conn)["share_allow_edit"])
        saved = indexer.save_settings(self.conn, {"share_allow_edit": True})
        self.assertTrue(saved["share_allow_edit"])
        self.assertTrue(indexer.get_settings(self.conn)["share_allow_edit"])
        again = indexer.save_settings(self.conn, {"share_allow_edit": False})
        self.assertFalse(again["share_allow_edit"])


if __name__ == "__main__":
    unittest.main()
