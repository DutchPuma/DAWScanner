"""Muziekalbums: tracks in de index, de API, en het album-zipformaat.

Dezelfde bestandsnaam kan in meerdere albums zitten; een album is een lijst,
geen map. De tests bouwen kleine wav-bestanden, zodat er geen echte muziek of
netwerk nodig is.
"""

import http.client
import json
import os
import sqlite3
import stat
import tempfile
import threading
import unittest
import wave
import zipfile
from unittest import mock

import albums
import delivery
import indexer
import server as server_module
from server import create_server


def make_wav(path: str, seconds: float = 0.3) -> str:
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * int(8000 * seconds))
    return path


def album_zip(path: str, *, title="Album", artist="", note="", sender="", tracks=None,
              files=None) -> str:
    """Een klein albumzip zoals albums.build hem maakt."""
    manifest = {
        "format": 1, "app": "DAWScanner", "type": "album",
        "title": title, "artist": artist, "note": note,
        "from": sender or None, "created": 1,
        "tracks": tracks or [],
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in (files or {}).items():
            archive.writestr(name, payload)
        archive.writestr(albums.MANIFEST, json.dumps(manifest))
    return path


class MusicIndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        self.music = os.path.join(self.tmp.name, "music")
        os.makedirs(self.music)
        self.one = make_wav(os.path.join(self.music, "01 one.wav"))
        self.two = make_wav(os.path.join(self.music, "02 two.wav"))

    def test_the_same_file_twice_is_one_track(self):
        with indexer.session(self.db) as conn:
            first = indexer.music_add_track(conn, self.one)
            second = indexer.music_add_track(conn, self.one)
            self.assertEqual(first["id"], second["id"])
            self.assertEqual(indexer.music_counts(conn)["tracks"], 1)
            self.assertAlmostEqual(first["duration"], 0.3, places=2)

    def test_a_missing_or_unsupported_file_is_refused(self):
        with indexer.session(self.db) as conn:
            with self.assertRaises(ValueError):
                indexer.music_add_track(conn, os.path.join(self.music, "gone.wav"))
            other = os.path.join(self.music, "notes.txt")
            with open(other, "w", encoding="utf-8") as handle:
                handle.write("not audio")
            with self.assertRaises(ValueError):
                indexer.music_add_track(conn, other)

    def test_order_remove_and_a_shared_track_in_two_albums(self):
        with indexer.session(self.db) as conn:
            one = indexer.music_add_track(conn, self.one)["id"]
            two = indexer.music_add_track(conn, self.two)["id"]
            first = indexer.create_music_album(conn, {"name": "One"})
            second = indexer.create_music_album(conn, {"name": "Two"})
            indexer.add_tracks_to_album(conn, first["id"], [one, two])
            indexer.add_tracks_to_album(conn, second["id"], [one])
            moved = indexer.move_album_track(conn, first["id"], two, -1)
            self.assertEqual([track["id"] for track in moved["tracks"]], [two, one])
            self.assertEqual(indexer.music_album(conn, second["id"])["track_count"], 1)
            removed = indexer.remove_track_from_album(conn, first["id"], two)
            self.assertEqual([track["id"] for track in removed["tracks"]], [one])
            self.assertEqual([track["position"] for track in removed["tracks"]], [0])

    def test_deleting_an_album_leaves_the_audio_and_the_track(self):
        with indexer.session(self.db) as conn:
            track_id = indexer.music_add_track(conn, self.one)["id"]
            album = indexer.create_music_album(conn, {"name": "Demo"})
            indexer.add_tracks_to_album(conn, album["id"], [track_id])
            self.assertTrue(indexer.delete_music_album(conn, album["id"]))
            self.assertIsNone(indexer.music_album(conn, album["id"]))
            self.assertEqual(indexer.music_counts(conn)["tracks"], 1)
            library = indexer.music_library(conn)
            self.assertEqual(len(library), 1)
            self.assertNotIn("path", library[0])
            self.assertTrue(library[0]["exists"])
            self.assertTrue(os.path.isfile(self.one))

    def test_an_older_index_gets_the_music_tables_and_the_sender_column(self):
        db = os.path.join(self.tmp.name, "older.db")
        indexer.init_db(db)
        conn = sqlite3.connect(db)
        # Een index van vóór de muziekalbums: geen muziektabellen, en een
        # albumtabel zonder afzender.
        conn.execute("DROP TABLE music_album_tracks")
        conn.execute("DROP TABLE music_tracks")
        conn.execute("DROP TABLE music_albums")
        conn.execute(
            "CREATE TABLE music_albums (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
            "artist TEXT, note TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL)"
        )
        conn.commit()
        conn.close()
        indexer.init_db(db)
        with indexer.session(db) as conn:
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            self.assertTrue({"music_tracks", "music_albums", "music_album_tracks"} <= tables)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(music_albums)")}
            self.assertIn("from_name", columns)

    def test_from_name_survives_editing_the_album(self):
        with indexer.session(self.db) as conn:
            album = indexer.create_music_album(conn, {"name": "Received", "from_name": "Anna"})
            updated = indexer.update_music_album(conn, album["id"], {"name": "Renamed"})
            self.assertEqual(updated["from_name"], "Anna")
            self.assertEqual(updated["name"], "Renamed")


class AlbumZipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.export = os.path.join(self.tmp.name, "export")
        self.inbox = os.path.join(self.tmp.name, "inbox")
        os.makedirs(self.export)
        self.music = os.path.join(self.tmp.name, "music")
        os.makedirs(self.music)
        self.one = make_wav(os.path.join(self.music, "01 Intro.wav"))
        self.two = make_wav(os.path.join(self.music, "02 Drop.wav"))

    def test_a_built_album_keeps_titles_order_and_sender(self):
        album = {
            "name": "Collab Tape", "artist": "D & Anna", "note": "Kies je favoriet.", "tracks": [
                {"path": self.two, "name": "02 Drop.wav", "title": "Drop", "artist": "Anna",
                 "duration": 0.3, "exists": True},
                {"path": self.one, "name": "01 Intro.wav", "title": "Intro", "artist": "D",
                 "duration": 0.3, "exists": True},
            ],
        }
        result = albums.build(album, self.export, sender="Dwayne", message="voor jullie")
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertEqual(result["files"], 2)
        with zipfile.ZipFile(result["path"]) as archive:
            manifest = json.loads(archive.read(albums.MANIFEST))
            self.assertEqual([entry["file"] for entry in manifest["tracks"]],
                             ["02 Drop.wav", "01 Intro.wav"])
            self.assertEqual(manifest["from"], "Dwayne")
        received = albums.receive(result["path"], self.inbox)
        self.assertEqual(received["name"], "Collab Tape")
        self.assertEqual(received["artist"], "D & Anna")
        self.assertEqual(received["note"], "Kies je favoriet.")
        self.assertEqual(received["from"], "Dwayne")
        self.assertEqual([track["title"] for track in received["tracks"]], ["Drop", "Intro"])
        self.assertTrue(os.path.isfile(received["tracks"][0]["path"]))

    def test_a_missing_track_is_skipped_not_fatal(self):
        album = {"name": "Half", "tracks": [
            {"path": self.one, "name": "01.wav", "title": "One", "exists": True},
            {"path": os.path.join(self.music, "gone.wav"), "name": "gone.wav", "exists": False},
        ]}
        result = albums.build(album, self.export)
        self.assertEqual(result["files"], 1)
        self.assertEqual(len(result["skipped"]), 1)
        with zipfile.ZipFile(result["path"]) as archive:
            self.assertNotIn("gone.wav", archive.namelist())

    def test_an_empty_album_cannot_be_zipped(self):
        with self.assertRaises(albums.AlbumError):
            albums.build({"name": "Leeg", "tracks": []}, self.export)

    def test_a_plain_audio_zip_is_accepted_and_sorted(self):
        path = os.path.join(self.tmp.name, "Demo Pack.zip")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("b.wav", b"B")
            archive.writestr("a.wav", b"A")
        received = albums.receive(path, self.inbox)
        self.assertEqual(received["name"], "Demo Pack")
        self.assertEqual([track["name"] for track in received["tracks"]], ["a.wav", "b.wav"])

    def test_the_same_album_twice_gets_its_own_folder(self):
        first = album_zip(os.path.join(self.tmp.name, "one.zip"), files={"a.wav": b"A"})
        second = album_zip(os.path.join(self.tmp.name, "two.zip"), files={"a.wav": b"A"})
        one = albums.receive(first, self.inbox)
        two = albums.receive(second, self.inbox)
        self.assertNotEqual(one["folder"], two["folder"])
        self.assertTrue(two["folder"].endswith(" 2"))

    def test_paths_outside_the_zip_are_refused(self):
        path = os.path.join(self.tmp.name, "evil.zip")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("../evil.wav", b"X")
            archive.writestr(albums.MANIFEST, json.dumps({"type": "album", "title": "Evil"}))
        with self.assertRaises(albums.AlbumError):
            albums.receive(path, self.inbox)

    def test_a_project_zip_is_not_an_album(self):
        path = os.path.join(self.tmp.name, "project.zip")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("Song.flp", b"flp")
            archive.writestr("render.wav", b"W")
            archive.writestr(delivery.MANIFEST, json.dumps({"title": "Song", "from": "Anna"}))
        with self.assertRaises(albums.AlbumError):
            albums.receive(path, self.inbox)

    def test_a_link_is_refused(self):
        path = os.path.join(self.tmp.name, "link.zip")
        with zipfile.ZipFile(path, "w") as archive:
            info = zipfile.ZipInfo("link.wav")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "/etc/passwd")
            archive.writestr(albums.MANIFEST, json.dumps({"type": "album", "title": "Link"}))
        with self.assertRaises(albums.AlbumError):
            albums.receive(path, self.inbox)


class MusicApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.export = os.path.join(self.tmp.name, "export")
        self.inbox = os.path.join(self.tmp.name, "inbox")
        self.music = os.path.join(self.tmp.name, "music")
        for folder in (self.export, self.inbox, self.music):
            os.makedirs(folder)
        self.one = make_wav(os.path.join(self.music, "01 Intro.wav"))
        self.two = make_wav(os.path.join(self.music, "02 Drop.wav"))
        self.db = os.path.join(self.tmp.name, "index.db")
        self.server = create_server("127.0.0.1", 0, self.db)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        status, body = self.call("PUT", "/api/settings", {
            "roots": [], "sample_roots": [], "mappings": [],
            "export_dir": self.export, "inbox_dir": self.inbox, "share_name": "Dwayne",
        })
        self.assertEqual(status, 200, body)

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        try:
            data = json.loads(data)
        except ValueError:
            pass
        return response.status, data

    def add_tracks(self, album_id, paths):
        with indexer.session(self.db) as conn:
            ids = [indexer.music_add_track(conn, path)["id"] for path in paths]
        status, body = self.call("POST", f"/api/music/albums/{album_id}/tracks", {"track_ids": ids})
        self.assertEqual(status, 200, body)
        return ids

    def test_create_add_move_share_and_receive(self):
        status, album = self.call("POST", "/api/music/albums", {
            "name": "Collab Tape", "artist": "D & Anna", "note": "Kies je favoriet.",
        })
        self.assertEqual(status, 201, album)
        ids = self.add_tracks(album["id"], [self.one, self.two])
        status, page = self.call("GET", f"/api/music?album={album['id']}")
        self.assertEqual(status, 200, page)
        self.assertEqual(page["counts"], {"albums": 1, "tracks": 2, "packs": 0})
        self.assertEqual([track["title"] for track in page["album"]["tracks"]],
                         ["01 Intro", "02 Drop"])
        self.assertEqual(page["album"]["tracks"][0]["url"],
                         f"/api/music/tracks/{ids[0]}/audio")
        self.assertTrue(page["album"]["tracks"][0]["exists"])

        status, moved = self.call("POST", f"/api/music/albums/{album['id']}/move",
                                  {"track_id": ids[1], "delta": -1})
        self.assertEqual(status, 200, moved)
        self.assertEqual([track["id"] for track in moved["tracks"]], [ids[1], ids[0]])

        status, exported = self.call("POST", f"/api/music/albums/{album['id']}/export", {})
        self.assertEqual(status, 200, exported)
        self.assertTrue(os.path.isfile(exported["path"]))
        self.assertTrue(exported["name"].endswith("(album).zip"))

        status, received = self.call("POST", "/api/music/import", {"path": exported["path"]})
        self.assertEqual(status, 200, received)
        # Wat je ontvangt wordt een pakket, geen album: je luistert eerst.
        self.assertEqual(received["pack"]["from_name"], "Dwayne")
        self.assertEqual(received["pack"]["note"], "Kies je favoriet.")
        self.assertEqual(received["pack"]["track_count"], 2)
        status, page = self.call("GET", "/api/music")
        self.assertEqual(page["counts"], {"albums": 1, "tracks": 4, "packs": 1})
        self.assertEqual(page["pack"]["name"], "Collab Tape")
        shared = {track["id"]: track for track in page["pack"]["tracks"]}
        self.assertTrue(all(track["exists"] for track in shared.values()))

        # Van het hele pakket in één keer een album maken.
        status, made = self.call("POST", f"/api/music/packs/{page['pack']['id']}/album", {})
        self.assertEqual(status, 200, made)
        self.assertEqual(made["album"]["name"], "Collab Tape")
        self.assertEqual(made["album"]["track_count"], 2)
        self.assertEqual(made["album"]["from_name"], "Dwayne")
        self.assertEqual([track["title"] for track in made["album"]["tracks"]],
                         ["02 Drop", "01 Intro"])
        status, page = self.call("GET", "/api/music")
        self.assertEqual(page["counts"]["albums"], 2)
        self.assertEqual(page["counts"]["packs"], 1)

    def test_the_sender_decides_whether_the_other_may_change_the_tracklist(self):
        status, album = self.call("POST", "/api/music/albums", {"name": "Collab EP"})
        self.assertEqual(status, 201, album)
        self.add_tracks(album["id"], [self.one, self.two])

        # Zonder toestemming komt het binnen als luisteren-alleen en weigert de
        # server elke wijziging, ook als de browser het toch zou proberen.
        status, exported = self.call("POST", f"/api/music/albums/{album['id']}/export", {})
        self.assertEqual(status, 200, exported)
        status, received = self.call("POST", "/api/music/import", {"path": exported["path"]})
        self.assertEqual(status, 200, received)
        locked = received["pack"]
        self.assertFalse(locked["allow_edit"], locked)
        self.assertEqual(self.call("PATCH", f"/api/music/packs/{locked['id']}",
                                   {"name": "Mine"})[0], 403)
        self.assertEqual(self.call("POST", f"/api/music/packs/{locked['id']}/move",
                                   {"track_id": locked["tracks"][0]["id"],
                                    "delta": 1})[0], 403)
        self.assertEqual(self.call(
            "DELETE",
            f"/api/music/packs/{locked['id']}/tracks/{locked['tracks'][0]['id']}")[0], 403)
        status, page = self.call("GET", f"/api/music?pack={locked['id']}")
        self.assertEqual([track["id"] for track in page["pack"]["tracks"]],
                         [track["id"] for track in locked["tracks"]])

        # Met toestemming mag het wel: hernoemen, herordenen en weghalen.
        status, exported = self.call("POST", f"/api/music/albums/{album['id']}/export",
                                     {"allow_edit": True})
        self.assertEqual(status, 200, exported)
        status, received = self.call("POST", "/api/music/import", {"path": exported["path"]})
        self.assertEqual(status, 200, received)
        pack = received["pack"]
        self.assertTrue(pack["allow_edit"], pack)
        status, renamed = self.call("PATCH", f"/api/music/packs/{pack['id']}",
                                    {"name": "Ons album"})
        self.assertEqual(status, 200, renamed)
        self.assertEqual(renamed["name"], "Ons album")
        first, second = [track["id"] for track in renamed["tracks"]]
        status, moved = self.call("POST", f"/api/music/packs/{pack['id']}/move",
                                  {"track_id": second, "delta": -1})
        self.assertEqual(status, 200, moved)
        self.assertEqual([track["id"] for track in moved["tracks"]], [second, first])
        status, trimmed = self.call("DELETE",
                                    f"/api/music/packs/{pack['id']}/tracks/{second}")
        self.assertEqual(status, 200, trimmed)
        self.assertEqual([track["id"] for track in trimmed["tracks"]], [first])
        # Alleen de tracklist verandert; de audio blijft waar hij staat.
        self.assertTrue(trimmed["tracks"][0]["exists"], trimmed["tracks"][0])

    def test_remove_track_and_delete_album_keep_the_audio(self):
        status, album = self.call("POST", "/api/music/albums", {"name": "Keep"})
        ids = self.add_tracks(album["id"], [self.one, self.two])
        status, after = self.call(
            "DELETE", f"/api/music/albums/{album['id']}/tracks/{ids[0]}")
        self.assertEqual(status, 200, after)
        self.assertEqual(after["track_count"], 1)
        status, _ = self.call("DELETE", f"/api/music/albums/{album['id']}")
        self.assertEqual(status, 200)
        self.assertTrue(os.path.isfile(self.one))
        self.assertTrue(os.path.isfile(self.two))
        with indexer.session(self.db) as conn:
            self.assertEqual(indexer.music_counts(conn)["tracks"], 2)

    def test_a_name_is_required_and_unknown_albums_are_404(self):
        status, body = self.call("POST", "/api/music/albums", {"name": "  "})
        self.assertEqual(status, 400, body)
        status, _ = self.call("PATCH", "/api/music/albums/99", {"name": "Nope"})
        self.assertEqual(status, 404)
        status, _ = self.call("DELETE", "/api/music/albums/99")
        self.assertEqual(status, 404)
        status, _ = self.call("POST", "/api/music/albums/99/tracks", {"track_ids": [1]})
        self.assertEqual(status, 404)

    def test_audio_streams_with_range_and_unknown_track_is_404(self):
        status, album = self.call("POST", "/api/music/albums", {"name": "Play"})
        ids = self.add_tracks(album["id"], [self.one])
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        conn.request("GET", f"/api/music/tracks/{ids[0]}/audio", headers={"Range": "bytes=0-99"})
        response = conn.getresponse()
        body = response.read()
        conn.close()
        self.assertEqual(response.status, 206)
        self.assertEqual(len(body), 100)
        self.assertTrue(response.getheader("Content-Range").startswith("bytes 0-99/"))
        status, _ = self.call("GET", "/api/music/tracks/999/audio")
        self.assertEqual(status, 404)

    def test_cover_video_notes_board_and_search_by_name(self):
        album = self.call("POST", "/api/music/albums", {"name": "Materials"})[1]
        cover = os.path.join(self.music, "cover.png")
        with open(cover, "wb") as handle:
            handle.write(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
        video = os.path.join(self.music, "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"\x00" * 256)

        status, added = self.call(
            "POST", f"/api/music/albums/{album['id']}/assets",
            {"kind": "cover", "path": cover})
        self.assertEqual(status, 200, added)
        self.assertEqual(added["album"]["cover"]["name"], "cover.png")
        status, added = self.call(
            "POST", f"/api/music/albums/{album['id']}/assets",
            {"kind": "video", "path": video})
        self.assertEqual(status, 200, added)
        self.assertEqual(len(added["album"]["videos"]), 1)

        # De hoes komt uit dezelfde map als het album, niet uit een publieke map.
        cover_url = added["album"]["cover"]["url"]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        conn.request("GET", cover_url)
        response = conn.getresponse()
        body = response.read()
        conn.close()
        self.assertEqual(response.status, 200)
        self.assertTrue(body.startswith(b"\x89PNG"))

        status, noted = self.call(
            "POST", f"/api/music/albums/{album['id']}/notes", {"body": "Tweede couplet"})
        self.assertEqual(status, 200, noted)
        note_id = noted["notes"][0]["id"]
        status, edited = self.call("PATCH", f"/api/music/notes/{note_id}", {"body": "Brug inkorten"})
        self.assertEqual(status, 200, edited)
        self.assertEqual(edited["notes"][0]["body"], "Brug inkorten")

        status, saved = self.call(
            "POST", f"/api/music/albums/{album['id']}/board",
            {"board": {"strokes": [{"c": "#111827", "w": 4, "p": [[0, 0], [10, 10]]}],
                       "ideas": [{"x": 40, "y": 60, "text": "intro korter"}]}})
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved["board"]["ideas"][0]["text"], "intro korter")
        status, page = self.call("GET", f"/api/music?album={album['id']}")
        self.assertEqual(page["album"]["board"]["data"]["strokes"][0]["p"][1], [10, 10])

        # Zoeken op audionaam vindt ook een bestand dat nog in geen album zit.
        found = make_wav(os.path.join(self.music, "07 Skyscraper.wav"))
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO audio_files(path, root, dir, name, size, mtime, duration, format, scanned_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (found, self.music, self.music, os.path.basename(found),
                 os.path.getsize(found), os.path.getmtime(found), 0.3, "wav", 1),
            )
            audio_id = conn.execute(
                "SELECT id FROM audio_files WHERE path = ?", (found,)).fetchone()[0]
        status, result = self.call("GET", "/api/music/search?q=skyscraper")
        self.assertEqual(status, 200, result)
        self.assertEqual(result["items"][0]["kind"], "file")
        self.assertEqual(result["items"][0]["audio_id"], audio_id)
        status, album_after = self.call(
            "POST", f"/api/music/albums/{album['id']}/add", {"audio_id": audio_id})
        self.assertEqual(status, 200, album_after)
        self.assertEqual(album_after["track_count"], 1)
        # En een track die al in de muziekkraam zit komt als track terug.
        self.call("POST", f"/api/music/albums/{album['id']}/tracks",
                  {"track_ids": [album_after["tracks"][0]["id"]]})
        status, result = self.call("GET", "/api/music/search?q=skyscraper")
        kinds = [item["kind"] for item in result["items"]]
        self.assertEqual(kinds, ["track"])

        # Opruimen: notitie en materiaal weg, album weg, bestanden blijven.
        status, after = self.call("DELETE", f"/api/music/notes/{note_id}")
        self.assertEqual(status, 200, after)
        self.assertEqual(after["notes"], [])
        asset_id = after["videos"][0]["id"]
        status, after = self.call(
            "DELETE", f"/api/music/albums/{album['id']}/assets/{asset_id}")
        self.assertEqual(status, 200, after)
        self.assertEqual(after["videos"], [])
        status, _ = self.call("DELETE", f"/api/music/albums/{album['id']}")
        self.assertEqual(status, 200)
        self.assertTrue(os.path.isfile(cover))
        self.assertTrue(os.path.isfile(video))
        self.assertTrue(os.path.isfile(found))

    def test_material_must_be_the_right_kind_and_album_must_exist(self):
        album = self.call("POST", "/api/music/albums", {"name": "Wrong"})[1]
        notes = os.path.join(self.music, "notes.txt")
        with open(notes, "w", encoding="utf-8") as handle:
            handle.write("not an image")
        status, body = self.call(
            "POST", f"/api/music/albums/{album['id']}/assets",
            {"kind": "cover", "path": notes})
        self.assertEqual(status, 400, body)
        status, _ = self.call(
            "POST", "/api/music/albums/99/assets", {"kind": "cover", "path": notes})
        self.assertEqual(status, 404)
        status, _ = self.call("POST", "/api/music/albums/99/notes", {"body": "x"})
        self.assertEqual(status, 404)
        status, _ = self.call("PATCH", "/api/music/notes/99", {"body": "x"})
        self.assertEqual(status, 404)

    def test_sharing_needs_an_export_folder(self):
        status, _ = self.call("PUT", "/api/settings", {
            "roots": [], "sample_roots": [], "mappings": [], "export_dir": "",
        })
        self.assertEqual(status, 200)
        status, album = self.call("POST", "/api/music/albums", {"name": "No folder"})
        self.add_tracks(album["id"], [self.one])
        status, body = self.call("POST", f"/api/music/albums/{album['id']}/export", {})
        self.assertEqual(status, 400, body)
        self.assertIn("export folder", body["error"])

    def test_state_carries_the_music_counts(self):
        status, album = self.call("POST", "/api/music/albums", {"name": "Count"})
        self.add_tracks(album["id"], [self.one])
        status, state = self.call("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["music"], {"albums": 1, "tracks": 1, "packs": 0})

    def test_a_selection_is_shared_without_making_an_album(self):
        with indexer.session(self.db) as conn:
            ids = [indexer.music_add_track(conn, self.one)["id"],
                   indexer.music_add_track(conn, self.two)["id"]]
        status, body = self.call("POST", "/api/music/share", {"track_ids": []})
        self.assertEqual(status, 400, body)
        status, shared = self.call("POST", "/api/music/share", {
            "name": "Demos voor Anna", "note": "Kies er twee.", "track_ids": ids[:1],
        })
        self.assertEqual(status, 200, shared)
        self.assertTrue(os.path.isfile(shared["path"]))
        self.assertEqual(shared["files"], 1)
        with zipfile.ZipFile(shared["path"]) as archive:
            manifest = json.loads(archive.read(albums.MANIFEST))
            self.assertEqual(manifest["title"], "Demos voor Anna")
            self.assertEqual(manifest["note"], "Kies er twee.")
            self.assertEqual(len([name for name in archive.namelist()
                                  if name.lower().endswith(".wav")]), 1)
        status, page = self.call("GET", "/api/music")
        self.assertEqual(page["counts"]["albums"], 0)
        status, received = self.call("POST", "/api/music/import", {"path": shared["path"]})
        self.assertEqual(status, 200, received)
        self.assertEqual(received["pack"]["track_count"], 1)

    def test_deleting_a_shared_album_removes_its_audio_from_this_computer(self):
        album = self.call("POST", "/api/music/albums", {"name": "Send"})[1]
        self.add_tracks(album["id"], [self.one])
        exported = self.call("POST", f"/api/music/albums/{album['id']}/export", {})[1]
        received = self.call("POST", "/api/music/import", {"path": exported["path"]})[1]
        pack = received["pack"]
        shared_file = os.path.join(pack["folder"], pack["tracks"][0]["name"])
        self.assertTrue(os.path.isfile(shared_file))

        status, body = self.call("DELETE", f"/api/music/packs/{pack['id']}")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["removed"], 1)
        self.assertFalse(os.path.exists(shared_file))
        self.assertFalse(os.path.isdir(pack["folder"]))
        status, page = self.call("GET", "/api/music")
        self.assertEqual(page["counts"]["packs"], 0)
        # Je eigen origineel blijft staan, en telt als enige track over.
        self.assertTrue(os.path.isfile(self.one))
        self.assertEqual(page["counts"]["tracks"], 1)
        status, _ = self.call("DELETE", f"/api/music/packs/{pack['id']}")
        self.assertEqual(status, 404)

    def test_audio_you_put_in_your_own_album_stays_until_that_album_goes(self):
        album = self.call("POST", "/api/music/albums", {"name": "Send"})[1]
        self.add_tracks(album["id"], [self.one])
        exported = self.call("POST", f"/api/music/albums/{album['id']}/export", {})[1]
        pack = self.call("POST", "/api/music/import", {"path": exported["path"]})[1]["pack"]
        shared_file = os.path.join(pack["folder"], pack["tracks"][0]["name"])
        status, made = self.call("POST", f"/api/music/packs/{pack['id']}/album", {})
        self.assertEqual(status, 200, made)

        # Het pakket gaat weg, maar je eigen album gebruikt het bestand nog.
        status, body = self.call("DELETE", f"/api/music/packs/{pack['id']}")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["removed"], 0)
        self.assertTrue(os.path.isfile(shared_file))

        # Pas als dat album ook weg is, verdwijnt de audio van je schijf.
        status, body = self.call("DELETE", f"/api/music/albums/{made['album']['id']}")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["removed"], 1)
        self.assertFalse(os.path.exists(shared_file))
        # Nog eens verwijderen bestaat niet meer.
        self.assertEqual(self.call("DELETE", f"/api/music/albums/{made['album']['id']}")[0], 404)
        # Het origineel dat je zelf had, is nooit aangeraakt.
        self.assertTrue(os.path.isfile(self.one))


    def test_stored_peaks_are_resampled_to_what_the_wall_asks(self):
        with indexer.session(self.db) as conn:
            track = indexer.music_add_track(conn, self.one)
        indexer.save_peaks(self.db, track["path"], [index / 100 for index in range(100)], duration=5.0)
        status, body = self.call("GET", f"/api/music/tracks/{track['id']}/peaks?points=20")
        self.assertEqual(status, 200, body)
        self.assertEqual(len(body["peaks"]), 20)
        self.assertEqual(body["source"], "stored")
        self.assertAlmostEqual(body["duration"], 5.0, places=2)

    def test_peaks_of_a_silent_file_are_empty_but_not_an_error(self):
        with indexer.session(self.db) as conn:
            track = indexer.music_add_track(conn, self.two)
        status, body = self.call("GET", f"/api/music/tracks/{track['id']}/peaks?points=32")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["id"], track["id"])
        self.assertIsInstance(body["peaks"], list)
        self.assertIn(body["source"], {"measured", "none"})
        self.assertLessEqual(len(body["peaks"]), 32)

    def test_peaks_of_an_unknown_track_is_a_404(self):
        status, body = self.call("GET", "/api/music/tracks/999999/peaks")
        self.assertEqual(status, 404, body)


class MusicPickerTests(unittest.TestCase):
    """De native meerbestandskiezer zonder een echte dialoog te openen."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.one = make_wav(os.path.join(self.tmp.name, "one.wav"))
        self.two = make_wav(os.path.join(self.tmp.name, "two.wav"))

    def pick(self, stdout, returncode=0, stderr=""):
        result = mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)
        with mock.patch.object(server_module, "platform_picker", return_value="mac"), \
                mock.patch.object(server_module.subprocess, "run", return_value=result) as run:
            paths = server_module.pick_files_dialog("Add music", ("wav",), "Audio")
        return paths, run

    def test_mac_output_is_split_into_real_files(self):
        paths, run = self.pick(f"{self.one}\n{self.two}\n")
        self.assertEqual(paths, [os.path.realpath(self.one), os.path.realpath(self.two)])
        command = run.call_args[0][0]
        self.assertEqual(command[0], "osascript")
        self.assertIn("multiple selections allowed", command[-1])

    def test_cancel_is_not_an_error(self):
        paths, _ = self.pick("", returncode=1, stderr="execution error: User canceled. (-128)")
        self.assertIsNone(paths)

    def test_files_outside_the_filter_are_ignored(self):
        notes = os.path.join(self.tmp.name, "notes.txt")
        with open(notes, "w", encoding="utf-8") as handle:
            handle.write("not audio")
        paths, _ = self.pick(f"{notes}\n")
        self.assertIsNone(paths)


if __name__ == "__main__":
    unittest.main()
