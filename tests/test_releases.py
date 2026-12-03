"""Releasebegeleiding: distributeurprofielen, deadline en BumaStemra.

De app uploadt niets; deze tests controleren de profielen, de berekende
uiterste uploaddatum, het werkblad en de routes die de browser openen.
"""

import datetime
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

import indexer
import releases
import server as server_module
from server import create_server


class ReleasePlanTests(unittest.TestCase):
    def test_the_distributors_and_buma_are_listed(self):
        data = releases.profiles()
        slugs = [profile["slug"] for profile in data["distributors"]]
        self.assertEqual(slugs, ["distrokid", "tunecore", "amuse", "ditto", "bandcamp"])
        for profile in data["distributors"]:
            self.assertTrue(profile["url"].startswith("https://"))
            self.assertTrue(profile["audio"])
            self.assertTrue(profile["artwork"])
        self.assertIn("BumaStemra", data["buma"]["note"])
        self.assertGreaterEqual(len(data["buma"]["steps"]), 4)

    def test_the_deadline_is_the_lead_time_before_the_release(self):
        plan = releases.plan("distrokid", "2026-12-01", today=datetime.date(2026, 11, 1))
        self.assertEqual(plan["deadline"], "2026-11-03")
        self.assertEqual(plan["release_date"], "2026-12-01")
        self.assertEqual(plan["name"], "DistroKid")
        self.assertEqual(plan["slug"], "distrokid")
        self.assertEqual(plan["warnings"], [])

    def test_bandcamp_publishes_the_same_day(self):
        plan = releases.plan("bandcamp", "2026-12-01")
        self.assertEqual(plan["deadline"], "2026-12-01")

    def test_a_passed_deadline_is_reported_but_not_refused(self):
        plan = releases.plan("tunecore", "2026-01-10", today=datetime.date(2026, 1, 5))
        self.assertEqual(plan["deadline"], "2025-12-13")
        self.assertLess(plan["days_left"], 0)
        self.assertTrue(plan["warnings"])

    def test_an_unknown_distributor_or_bad_date_is_refused(self):
        with self.assertRaises(releases.ReleaseError):
            releases.plan("nope", "2026-12-01")
        with self.assertRaises(releases.ReleaseError):
            releases.plan("distrokid", "01-12-2026")
        with self.assertRaises(releases.ReleaseError):
            releases.plan("distrokid", "")

    def test_the_sheet_lists_the_tracks_and_the_registration_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = releases.plan("amuse", "2026-12-01")
            path = releases.write_sheet(
                tmp, "Ready EP", plan,
                [{"title": "One", "name": "one.flp", "kind": "flp", "tempo": 140},
                 {"title": "Two", "name": "two.flp", "kind": "logic"}],
            )
            self.assertTrue(os.path.isfile(path))
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        self.assertIn("Ready EP", text)
        self.assertIn("1. One (FL Studio, 140 BPM)", text)
        self.assertIn("2. Two (Logic Pro)", text)
        self.assertIn("MijnBumaStemra", text)
        self.assertIn("100%", text)
        self.assertIn("SENA", text)
        self.assertIn("i-DEPOT", text)


class ReleaseServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.export = os.path.join(self.tmp.name, "export")
        os.makedirs(self.export)
        self.server = create_server("127.0.0.1", 0, os.path.join(self.tmp.name, "i.db"))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))

    def call(self, method, path, body=None):
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if payload else {}
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def test_the_profiles_are_served(self):
        status, body = self.call("GET", "/api/release/profiles")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(len(data["distributors"]), 5)
        self.assertIn("works_url", data["buma"])

    def test_an_unknown_distributor_is_refused(self):
        status, body = self.call("POST", "/api/release/open", {"distributor": "nowhere"})
        self.assertEqual(status, 400)
        self.assertIn("distributor", json.loads(body)["error"])

    def test_opening_a_distributor_uses_its_own_page(self):
        with mock.patch.object(server_module, "open_external") as opened:
            status, body = self.call("POST", "/api/release/open", {"distributor": "distrokid"})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["name"], "DistroKid")
        opened.assert_called_once_with("https://distrokid.com/new/")

    def test_opening_buma_uses_the_works_page(self):
        with mock.patch.object(server_module, "open_external") as opened:
            status, _ = self.call("POST", "/api/release/open", {"distributor": "bumastemra"})
        self.assertEqual(status, 200)
        opened.assert_called_once_with(releases.BUMA["works_url"])

    def test_export_writes_the_release_and_the_buma_sheet(self):
        project = {
            "id": 1, "title": "One", "name": "one.flp", "kind": "flp",
            "path": os.path.join(self.tmp.name, "one.flp"), "dir": self.tmp.name,
            "tempo": 140, "genre": "", "category": "", "label_id": None,
            "samples_total": 0, "samples_missing": 0, "mtime": 0,
            "preview": "", "linked_render": "",
        }
        settings = {"export_dir": self.export, "share_name": "Puma",
                    "share_allow_edit": False}
        with mock.patch.object(indexer, "get_project", return_value=project), \
                mock.patch.object(indexer, "get_settings", return_value=settings):
            result = self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP",
                "distributor": "tunecore", "release_date": "2026-12-01",
            })
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["distributor"]["slug"], "tunecore")
        self.assertEqual(result["distributor"]["deadline"], "2026-11-03")
        names = {os.path.basename(path) for path in result["files"]}
        self.assertEqual(names, {"catalog.csv", "catalog.json", "catalog.html",
                                 "release.json", "bumastemra-werken.txt"})
        with open(os.path.join(result["folder"], "release.json"), encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertEqual(saved["distributor"]["name"], "TuneCore")
        self.assertEqual(saved["projects"][0]["title"], "One")
        with open(os.path.join(result["folder"], "bumastemra-werken.txt"), encoding="utf-8") as handle:
            sheet = handle.read()
        self.assertIn("Ready EP", sheet)
        self.assertIn("1. One (FL Studio, 140 BPM)", sheet)

    def test_export_copies_the_render_as_a_numbered_track(self):
        render = os.path.join(self.tmp.name, "one.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF-one")
        project = {
            "id": 1, "title": "One", "name": "one.flp", "kind": "flp",
            "path": os.path.join(self.tmp.name, "one.flp"), "dir": self.tmp.name,
            "tempo": 140, "genre": "", "category": "", "label_id": None,
            "samples_total": 0, "samples_missing": 0, "mtime": 0,
            "preview": render, "linked_render": "",
        }
        settings = {"export_dir": self.export, "share_name": "Puma",
                    "share_allow_edit": False}
        with mock.patch.object(indexer, "get_project", return_value=project), \
                mock.patch.object(indexer, "get_settings", return_value=settings):
            result = self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP", "copy_audio": True,
            })
        self.assertEqual(result["copied"], 1)
        self.assertEqual(result["without_render"], 0)
        copied = os.path.join(result["folder"], "audio", "01 - One.wav")
        self.assertTrue(os.path.isfile(copied))
        with open(copied, "rb") as handle:
            self.assertEqual(handle.read(), b"RIFF-one")
        with open(os.path.join(result["folder"], "catalog.json"), encoding="utf-8") as handle:
            row = json.load(handle)["projects"][0]
        self.assertEqual(row["audio"], "audio/01 - One.wav")
        with open(os.path.join(result["folder"], "catalog.html"), encoding="utf-8") as handle:
            self.assertIn("audio/01%20-%20One.wav", handle.read())
        with open(os.path.join(result["folder"], "catalog.csv"), encoding="utf-8") as handle:
            self.assertIn("audio", handle.readline().strip().split(","))

    def test_a_second_export_leaves_no_old_track_copies(self):
        one = os.path.join(self.tmp.name, "one.wav")
        two = os.path.join(self.tmp.name, "two.wav")
        for path, payload in ((one, b"RIFF-one"), (two, b"RIFF-two")):
            with open(path, "wb") as handle:
                handle.write(payload)
        projects = {
            1: {"id": 1, "title": "One", "name": "one.flp", "kind": "flp",
                "path": os.path.join(self.tmp.name, "one.flp"), "dir": self.tmp.name,
                "tempo": 140, "genre": "", "category": "", "label_id": None,
                "samples_total": 0, "samples_missing": 0, "mtime": 0,
                "preview": one, "linked_render": ""},
            2: {"id": 2, "title": "Two", "name": "two.flp", "kind": "flp",
                "path": os.path.join(self.tmp.name, "two.flp"), "dir": self.tmp.name,
                "tempo": 0, "genre": "", "category": "", "label_id": None,
                "samples_total": 0, "samples_missing": 0, "mtime": 0,
                "preview": two, "linked_render": ""},
        }
        settings = {"export_dir": self.export, "share_name": "Puma",
                    "share_allow_edit": False}
        with mock.patch.object(indexer, "get_project",
                               side_effect=lambda _conn, pid: projects.get(pid)), \
                mock.patch.object(indexer, "get_settings", return_value=settings):
            first = self.server.app.export_release({
                "project_ids": [1, 2], "name": "Ready EP", "copy_audio": True,
            })
            audio = os.path.join(first["folder"], "audio")
            self.assertTrue(os.path.isfile(os.path.join(audio, "02 - Two.wav")))
            # Iets wat de gebruiker zelf in audio/ zet, blijft staan.
            mine = os.path.join(audio, "hoes-notitie.txt")
            with open(mine, "w", encoding="utf-8") as handle:
                handle.write("keep me")
            second = self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP", "copy_audio": True,
            })
            self.assertEqual(second["removed_audio"], 1)
            self.assertFalse(os.path.exists(os.path.join(audio, "02 - Two.wav")))
            self.assertTrue(os.path.isfile(os.path.join(audio, "01 - One.wav")))
            third = self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP", "copy_audio": False,
            })
        # Een export zonder kopieën haalt de oude kopieën alsnog weg.
        self.assertEqual(third["removed_audio"], 1)
        self.assertFalse(os.path.exists(os.path.join(audio, "01 - One.wav")))
        self.assertTrue(os.path.isfile(mine))

    def test_a_case_only_title_change_keeps_the_new_copy(self):
        render = os.path.join(self.tmp.name, "one.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF")
        project = {
            "id": 1, "title": "One", "name": "one.flp", "kind": "flp",
            "path": os.path.join(self.tmp.name, "one.flp"), "dir": self.tmp.name,
            "tempo": 140, "genre": "", "category": "", "label_id": None,
            "samples_total": 0, "samples_missing": 0, "mtime": 0,
            "preview": render, "linked_render": "",
        }
        settings = {"export_dir": self.export, "share_name": "Puma",
                    "share_allow_edit": False}
        with mock.patch.object(indexer, "get_project", return_value=project), \
                mock.patch.object(indexer, "get_settings", return_value=settings):
            first = self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP", "copy_audio": True,
            })
            audio = os.path.join(first["folder"], "audio")
            # APFS is hoofdletterongevoelig: dit houdt de oude bestandsnaam.
            project["title"] = "one"
            second = self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP", "copy_audio": True,
            })
        self.assertEqual(second["removed_audio"], 0)
        self.assertEqual(os.listdir(audio), ["01 - one.wav"])

    def test_export_reports_tracks_without_a_render(self):
        project = {
            "id": 1, "title": "One", "name": "one.flp", "kind": "flp",
            "path": os.path.join(self.tmp.name, "one.flp"), "dir": self.tmp.name,
            "tempo": 140, "genre": "", "category": "", "label_id": None,
            "samples_total": 0, "samples_missing": 0, "mtime": 0,
            "preview": "", "linked_render": "",
        }
        settings = {"export_dir": self.export, "share_name": "Puma",
                    "share_allow_edit": False}
        with mock.patch.object(indexer, "get_project", return_value=project), \
                mock.patch.object(indexer, "get_settings", return_value=settings):
            result = self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP", "copy_audio": True,
            })
        self.assertEqual(result["copied"], 0)
        self.assertEqual(result["without_render"], 1)
        self.assertFalse(os.path.isdir(os.path.join(result["folder"], "audio")))

    def test_revealing_a_release_folder_stays_inside_the_export_folder(self):
        folder = os.path.join(self.export, "release-ready")
        os.makedirs(folder)
        settings = {"export_dir": self.export}
        with mock.patch.object(indexer, "get_settings", return_value=settings), \
                mock.patch.object(server_module, "open_folder") as opened:
            with self.assertRaises(ValueError):
                self.server.app.reveal_release_folder({"folder": self.tmp.name})
            result = self.server.app.reveal_release_folder({"folder": folder})
        self.assertTrue(result["ok"])
        opened.assert_called_once_with(os.path.realpath(folder))

    def test_the_release_reveal_route_opens_the_folder(self):
        folder = os.path.join(self.export, "release-ready")
        os.makedirs(folder)
        settings = {"export_dir": self.export}
        with mock.patch.object(indexer, "get_settings", return_value=settings), \
                mock.patch.object(server_module, "open_folder") as opened:
            status, body = self.call("POST", "/api/release/reveal", {"folder": folder})
        self.assertEqual(status, 200, body)
        opened.assert_called_once_with(os.path.realpath(folder))

    def test_wetransfer_needs_a_recipient_address(self):
        path = os.path.join(self.export, "Ready.zip")
        with open(path, "wb") as handle:
            handle.write(b"PK")
        settings = {"export_dir": self.export}
        with mock.patch.object(indexer, "get_settings", return_value=settings), \
                mock.patch.object(server_module, "open_external") as opened:
            with self.assertRaises(ValueError):
                self.server.app.send_with_wetransfer({"path": path})
            with self.assertRaises(ValueError):
                self.server.app.send_with_wetransfer({"path": path, "email": "not-an-address"})
        opened.assert_not_called()

    def test_wetransfer_copies_the_address_and_selects_the_zip(self):
        path = os.path.join(self.export, "Ready.zip")
        with open(path, "wb") as handle:
            handle.write(b"PK")
        settings = {"export_dir": self.export}
        with mock.patch.object(indexer, "get_settings", return_value=settings), \
                mock.patch.object(server_module, "open_external") as opened, \
                mock.patch.object(server_module, "reveal_file") as revealed, \
                mock.patch.object(server_module, "copy_to_clipboard", return_value=True) as copied, \
                mock.patch.object(server_module, "_wetransfer_fill_email", return_value=False), \
                mock.patch.object(server_module.time, "sleep"):
            result = self.server.app.send_with_wetransfer({"path": path, "email": "ana@example.com"})
        self.assertEqual(result["email"], "ana@example.com")
        self.assertTrue(result["copied"])
        self.assertFalse(result["filled"])
        opened.assert_called_once_with(server_module.WETRANSFER_URL)
        revealed.assert_called_once_with(os.path.realpath(path))
        copied.assert_called_once_with("ana@example.com")

    def test_a_distributor_needs_a_release_date(self):
        with self.assertRaises(ValueError):
            self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP", "distributor": "tunecore",
            })
        with self.assertRaises(ValueError):
            self.server.app.export_release({
                "project_ids": [1], "name": "Ready EP", "release_date": "2026-12-01",
            })


class ReleaseAgendaTests(unittest.TestCase):
    """De agenda bewaart de planning, maar raakt de projecten zelf niet aan."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "i.db")
        self.server = create_server("127.0.0.1", 0, self.db)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))

    def call(self, method, path, body=None):
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if payload else {}
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def project(self, title, render=""):
        with indexer.session(self.db) as conn:
            cursor = conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime, title, preview) "
                "VALUES(?, 'flp', ?, ?, ?, 0, 0, ?, ?)",
                (os.path.join(self.tmp.name, f"{title}.flp"), self.tmp.name,
                 f"{title}.flp", self.tmp.name, title, render),
            )
            conn.commit()
            return cursor.lastrowid

    def test_planning_a_release_keeps_order_and_computes_the_deadline(self):
        render = os.path.join(self.tmp.name, "one.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF-one")
        one = self.project("One", render)
        two = self.project("Two")
        expected = releases.plan("distrokid", "2027-06-01")
        status, body = self.call("POST", "/api/release/agenda", {
            "name": "Ready EP", "distributor": "distrokid",
            "release_date": "2027-06-01", "project_ids": [two, one, two, 9999],
        })
        self.assertEqual(status, 201, body)
        saved = json.loads(body)
        self.assertEqual(saved["name"], "Ready EP")
        self.assertEqual(saved["deadline"], expected["deadline"])
        self.assertEqual(saved["track_count"], 2)
        self.assertEqual(saved["with_render"], 1)
        self.assertEqual(saved["without_render"], 1)
        self.assertEqual([track["id"] for track in saved["tracks"]], [two, one])
        self.assertTrue(saved["tracks"][1]["has_render"])
        self.assertEqual(saved["tracks"][0]["title"], "Two")

        status, body = self.call("GET", "/api/release/agenda")
        self.assertEqual(status, 200)
        items = json.loads(body)["items"]
        self.assertEqual([item["name"] for item in items], ["Ready EP"])

    def test_a_plan_can_be_changed_and_removed_without_touching_projects(self):
        one = self.project("One")
        two = self.project("Two")
        status, body = self.call("POST", "/api/release/agenda", {
            "name": "Ready EP", "distributor": "amuse",
            "release_date": "2027-06-01", "project_ids": [one, two],
        })
        release_id = json.loads(body)["id"]

        status, body = self.call("PATCH", f"/api/release/agenda/{release_id}", {
            "name": "Ready EP (deluxe)", "status": "uploaded", "project_ids": [two],
        })
        self.assertEqual(status, 200, body)
        changed = json.loads(body)
        self.assertEqual(changed["name"], "Ready EP (deluxe)")
        self.assertEqual(changed["status"], "uploaded")
        self.assertEqual(changed["track_count"], 1)
        self.assertEqual(changed["tracks"][0]["id"], two)

        status, body = self.call("PATCH", f"/api/release/agenda/{release_id}", {"status": "nope"})
        self.assertEqual(status, 400, body)
        status, _ = self.call("PATCH", "/api/release/agenda/9999", {"status": "uploaded"})
        self.assertEqual(status, 404)

        status, body = self.call("DELETE", f"/api/release/agenda/{release_id}")
        self.assertEqual(status, 200, body)
        status, body = self.call("GET", "/api/release/agenda")
        self.assertEqual(json.loads(body)["items"], [])
        with indexer.session(self.db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 2)

    def test_an_incomplete_plan_is_refused(self):
        one = self.project("One")
        base = {"name": "Ready EP", "distributor": "amuse",
                "release_date": "2027-06-01", "project_ids": [one]}
        for change in ({"name": ""}, {"distributor": "nowhere"},
                       {"release_date": "01-06-2027"}, {"project_ids": []}):
            payload = dict(base)
            payload.update(change)
            status, body = self.call("POST", "/api/release/agenda", payload)
            self.assertEqual(status, 400, (change, body))
        status, body = self.call("GET", "/api/release/agenda")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["items"], [])

    def test_a_release_shows_its_own_cover_or_the_album_cover(self):
        render = os.path.join(self.tmp.name, "one.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF-one")
        art = os.path.join(self.tmp.name, "album.png")
        with open(art, "wb") as handle:
            handle.write(b"\x89PNG album")
        own = os.path.join(self.tmp.name, "own.jpg")
        with open(own, "wb") as handle:
            handle.write(b"\xff\xd8 own")
        one = self.project("One", render)
        status, body = self.call("POST", "/api/release/agenda", {
            "name": "Ready EP", "distributor": "amuse",
            "release_date": "2027-06-01", "project_ids": [one],
        })
        saved = json.loads(body)
        self.assertIsNone(saved["cover"])
        self.assertNotIn("cover_path", saved)

        # De render staat in een muziekalbum met een hoes: die wordt geleend.
        with indexer.session(self.db) as conn:
            now = 1.0
            album = conn.execute(
                "INSERT INTO music_albums(name, created_at, updated_at) VALUES('EP', ?, ?)",
                (now, now)).lastrowid
            track = conn.execute(
                "INSERT INTO music_tracks(path, name, added_at) VALUES(?, 'one.wav', ?)",
                (render, now)).lastrowid
            conn.execute("INSERT INTO music_album_tracks VALUES(?, ?, 0)", (album, track))
            conn.commit()
            indexer.music_add_asset(conn, album, "cover", art)
        items = json.loads(self.call("GET", "/api/release/agenda")[1])["items"]
        cover = items[0]["cover"]
        self.assertEqual(cover["source"], "album")
        self.assertEqual(cover["album"], "EP")
        status, data = self.call("GET", cover["url"])
        self.assertEqual((status, data), (200, b"\x89PNG album"))

        # Een eigen hoes gaat voor, en wissen valt terug op die van het album.
        status, body = self.call("POST", f"/api/release/agenda/{saved['id']}/cover", {"path": own})
        self.assertEqual(status, 200, body)
        cover = json.loads(body)["release"]["cover"]
        self.assertEqual(cover["source"], "release")
        status, data = self.call("GET", cover["url"])
        self.assertEqual((status, data), (200, b"\xff\xd8 own"))
        status, body = self.call("POST", f"/api/release/agenda/{saved['id']}/cover", {"clear": True})
        self.assertEqual(json.loads(body)["release"]["cover"]["source"], "album")
        status, _ = self.call("GET", f"/api/release/agenda/{saved['id']}/cover")
        self.assertEqual(status, 404)

        status, body = self.call("POST", f"/api/release/agenda/{saved['id']}/cover", {"path": render})
        self.assertEqual(status, 400, body)
        status, _ = self.call("POST", "/api/release/agenda/9999/cover", {"path": own})
        self.assertEqual(status, 404)
        self.assertTrue(os.path.isfile(own))


class ReleaseAgendaMigrationTests(unittest.TestCase):
    def test_an_older_release_table_gets_the_cover_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "older.db")
            indexer.init_db(db)
            with indexer.session(db) as conn:
                conn.execute("DROP TABLE release_plan_tracks")
                conn.execute("DROP TABLE release_plans")
                conn.execute(
                    "CREATE TABLE release_plans (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                    "distributor TEXT NOT NULL, release_date TEXT NOT NULL, "
                    "status TEXT NOT NULL DEFAULT 'planned', created_at REAL NOT NULL, "
                    "updated_at REAL NOT NULL)")
                conn.commit()
            indexer.init_db(db)
            with indexer.session(db) as conn:
                columns = {row["name"] for row in conn.execute(
                    "PRAGMA table_info(release_plans)")}
                self.assertIn("cover_path", columns)

    def test_an_older_index_gets_the_release_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "older.db")
            indexer.init_db(db)
            with indexer.session(db) as conn:
                conn.execute("DROP TABLE release_plan_tracks")
                conn.execute("DROP TABLE release_plans")
                conn.commit()
            indexer.init_db(db)
            with indexer.session(db) as conn:
                tables = {row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'")}
                self.assertTrue({"release_plans", "release_plan_tracks"} <= tables)
                columns = {row["name"] for row in conn.execute(
                    "PRAGMA table_info(release_plans)")}
                self.assertTrue({"name", "distributor", "release_date", "status"} <= columns)


class ReleaseTracksAndSplitsTests(unittest.TestCase):
    """Een release mengt bounces en projecten, met een fase en splits per nummer."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "i.db")
        self.server = create_server("127.0.0.1", 0, self.db)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))

    def call(self, method, path, body=None):
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if payload else {}
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def project(self, title):
        with indexer.session(self.db) as conn:
            cursor = conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime, title) "
                "VALUES(?, 'flp', ?, ?, ?, 0, 0, ?)",
                (os.path.join(self.tmp.name, f"{title}.flp"), self.tmp.name,
                 f"{title}.flp", self.tmp.name, title),
            )
            conn.commit()
            return cursor.lastrowid

    def track(self, title):
        path = os.path.join(self.tmp.name, f"{title}.wav")
        with open(path, "wb") as handle:
            handle.write(b"RIFF-test")
        with indexer.session(self.db) as conn:
            return indexer.music_add_track(conn, path)["id"]

    def start(self, items, **extra):
        body = {"name": "Later EP", "distributor": "amuse",
                "release_date": "2027-06-01", "items": items}
        body.update(extra)
        status, data = self.call("POST", "/api/release/agenda", body)
        self.assertEqual(status, 201, data)
        return json.loads(data)

    def test_a_release_holds_bounces_and_projects_with_their_phase(self):
        sketch = self.project("Sketch")
        bounce = self.track("Bounce")
        saved = self.start([{"kind": "project", "project_id": sketch, "status": "mix"},
                            {"kind": "audio", "track_id": bounce}],
                           kind="ep", artist="Puma")
        self.assertEqual(saved["kind"], "ep")
        self.assertEqual(saved["artist"], "Puma")
        self.assertEqual(saved["track_count"], 2)
        self.assertEqual([item["kind"] for item in saved["items"]], ["project", "audio"])
        self.assertEqual([item["status"] for item in saved["items"]], ["mix", "idea"])
        self.assertTrue(saved["items"][1]["has_render"])
        self.assertEqual(saved["tracks"][1]["id"], bounce)
        self.assertEqual(saved["done"], 0)

        item_id = saved["items"][0]["id"]
        status, body = self.call("PATCH", f"/api/release/agenda/{saved['id']}/items/{item_id}",
                                 {"status": "done"})
        self.assertEqual(status, 200, body)
        moved = json.loads(body)
        self.assertEqual(moved["done"], 1)
        self.assertEqual(moved["progress"], 50)
        status, _ = self.call("PATCH", f"/api/release/agenda/{saved['id']}/items/{item_id}",
                              {"status": "nope"})
        self.assertEqual(status, 400)

    def test_a_bounce_keeps_its_splits_on_the_buma_sheet(self):
        bounce = self.track("Bounce")
        project = self.project("One")
        saved = self.start([{"kind": "project", "project_id": project},
                            {"kind": "audio", "track_id": bounce}])
        bounce_item = saved["items"][1]["id"]
        status, body = self.call(
            "POST", f"/api/release/agenda/{saved['id']}/items/{bounce_item}/splits",
            {"splits": [{"name": "Nina", "role": "producer", "share": 100}]})
        self.assertEqual(status, 200, body)
        export = os.path.join(self.tmp.name, "export")
        os.makedirs(export)
        settings = {"export_dir": export, "share_name": "Puma",
                    "share_allow_edit": False}
        with mock.patch.object(indexer, "get_settings", return_value=settings):
            result = self.server.app.export_release({
                "release_id": saved["id"], "name": "Ready EP", "copy_audio": False,
            })
        with open(os.path.join(result["folder"], "bumastemra-werken.txt"),
                  encoding="utf-8") as handle:
            sheet = handle.read()
        self.assertIn("producer: Nina", sheet)

    def test_the_same_project_goes_on_a_release_only_once(self):
        """Nog eens sturen is de fase verzetten, niet een tweede regel maken."""
        sketch = self.project("Sketch")
        saved = self.start([{"kind": "project", "project_id": sketch, "status": "idea"}])
        status, body = self.call("POST", f"/api/release/agenda/{saved['id']}/items",
                                 {"kind": "project", "project_id": sketch, "status": "mix"})
        self.assertEqual(status, 201, body)
        again = json.loads(body)
        self.assertEqual(again["track_count"], 1)
        self.assertEqual([item["kind"] for item in again["items"]], ["project"])
        self.assertEqual(again["items"][0]["id"], saved["items"][0]["id"])
        self.assertEqual([item["status"] for item in again["items"]], ["mix"])

        # Een andere fase via dezelfde route blijft dezelfde regel.
        status, body = self.call("POST", f"/api/release/agenda/{saved['id']}/items",
                                 {"kind": "project", "project_id": sketch, "status": "master"})
        self.assertEqual(status, 201, body)
        final = json.loads(body)
        self.assertEqual(final["track_count"], 1)
        self.assertEqual(final["items"][0]["status"], "master")
        self.assertEqual(final["items"][0]["id"], saved["items"][0]["id"])

    def test_the_same_bounce_goes_on_a_release_only_once(self):
        """Nog eens "+ Track…" op dezelfde bounce voegt geen tweede regel toe."""
        bounce = self.track("Bounce")
        saved = self.start([{"kind": "audio", "track_id": bounce}])
        self.assertEqual(saved["track_count"], 1)
        status, body = self.call("POST", f"/api/release/agenda/{saved['id']}/items",
                                 {"kind": "audio", "track_id": bounce})
        self.assertEqual(status, 201, body)
        again = json.loads(body)
        self.assertEqual(again["track_count"], 1)
        self.assertEqual([item["id"] for item in again["items"]],
                         [saved["items"][0]["id"]])

    def test_credits_added_later_reach_the_release_when_you_send_again(self):
        one = self.project("Later")
        saved = self.start([{"kind": "project", "project_id": one}])
        self.assertEqual(saved["items"][0]["splits"], [])
        status, _ = self.call("POST", f"/api/projects/{one}/credits", {"credits": [
            {"name": "Puma", "role": "composer", "share": 100}]})
        self.assertEqual(status, 200)
        status, body = self.call("POST", f"/api/release/agenda/{saved['id']}/items",
                                 {"kind": "project", "project_id": one, "status": "progress"})
        self.assertEqual(status, 201, body)
        again = json.loads(body)
        self.assertEqual(again["track_count"], 1)
        self.assertEqual([(s["name"], s["share"]) for s in again["items"][0]["splits"]],
                         [("Puma", 100)])
        self.assertEqual(again["items"][0]["status"], "progress")

    def test_two_sends_at_once_still_leave_one_row(self):
        one = self.project("Race")
        saved = self.start([{"kind": "project", "project_id": one}])
        with indexer.session(self.db) as conn:
            conn.execute("DELETE FROM release_items WHERE release_id = ?", (saved["id"],))
            conn.commit()
        errors = []

        def send(phase):
            try:
                with indexer.session(self.db) as conn:
                    indexer.add_release_item(
                        conn, saved["id"],
                        {"kind": "project", "project_id": one, "status": phase})
            except Exception as error:  # een mislukte thread mag niet stil zijn
                errors.append(error)

        threads = [threading.Thread(target=send, args=(phase,))
                   for phase in ("mix", "master", "done", "progress")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        with indexer.session(self.db) as conn:
            rows = conn.execute("SELECT id FROM release_items WHERE release_id = ?",
                                (saved["id"],)).fetchall()
        self.assertEqual(len(rows), 1)

    def test_the_migration_merges_existing_duplicate_project_rows(self):
        one = self.project("Dubbel")
        saved = self.start([{"kind": "project", "project_id": one, "status": "idea"}])
        with indexer.session(self.db) as conn:
            conn.execute("DROP INDEX idx_release_items_project")
            conn.execute(
                "INSERT INTO release_items(release_id, position, kind, project_id, title, "
                "                          status, created_at) VALUES(?, 9, 'project', ?, 'Dubbel', 'mix', ?)",
                (saved["id"], one, time.time()),
            )
            conn.commit()
            rows = conn.execute("SELECT id FROM release_items WHERE release_id = ? ORDER BY id",
                                (saved["id"],)).fetchall()
            self.assertEqual(len(rows), 2)
            keep, extra = rows[0]["id"], rows[1]["id"]
            # De tweede rij heeft de splits; die horen na de migratie bij de eerste.
            conn.execute(
                "INSERT INTO release_splits(item_id, name, role, share, status, created_at) "
                "VALUES(?, 'Puma', 'composer', 100, 'pending', ?)", (extra, time.time()))
            conn.commit()
            indexer._migrate(conn)
            conn.commit()
            remaining = conn.execute("SELECT id FROM release_items WHERE release_id = ?",
                                     (saved["id"],)).fetchall()
            self.assertEqual([row["id"] for row in remaining], [keep])
            self.assertEqual(len(conn.execute("SELECT 1 FROM release_splits WHERE item_id = ?",
                                              (keep,)).fetchall()), 1)
            self.assertIsNotNone(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'index' "
                "AND name = 'idx_release_items_project'").fetchone())

    def test_a_song_can_be_added_later_and_taken_off_again(self):
        saved = self.start([{"kind": "project", "project_id": self.project("One")}])
        bounce = self.track("Two")
        status, body = self.call("POST", f"/api/release/agenda/{saved['id']}/items",
                                 {"kind": "audio", "track_id": bounce})
        self.assertEqual(status, 201, body)
        added = json.loads(body)
        self.assertEqual([item["kind"] for item in added["items"]], ["project", "audio"])
        status, body = self.call("DELETE",
                                 f"/api/release/agenda/{saved['id']}/items/{added['items'][1]['id']}")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["track_count"], 1)
        status, _ = self.call("POST", "/api/release/agenda/9999/items",
                              {"kind": "audio", "track_id": bounce})
        self.assertEqual(status, 404)

    def test_project_credits_travel_to_a_release_and_back(self):
        one = self.project("One")
        status, body = self.call("POST", f"/api/projects/{one}/credits", {"credits": [
            {"name": "Puma", "role": "composer", "share": 60},
            {"name": "Nina", "role": "lyricist", "share": 30},
        ]})
        self.assertEqual(status, 200, body)
        credits = json.loads(body)
        self.assertEqual((credits["total"], credits["complete"]), (90, False))
        status, _ = self.call("POST", f"/api/projects/{one}/credits", {"credits": [{"name": "", "share": 10}]})
        self.assertEqual(status, 400)
        # Op een release: de credits worden de splits van dat nummer.
        saved = self.start([{"kind": "project", "project_id": one}])
        self.assertEqual([(s["name"], s["share"]) for s in saved["items"][0]["splits"]],
                         [("Puma", 60), ("Nina", 30)])
        later = self.call("POST", f"/api/release/agenda/{saved['id']}/items", {"kind": "project", "project_id": one})
        again = json.loads(later[1])
        self.assertEqual(again["track_count"], 1)
        self.assertEqual(len(again["items"][0]["splits"]), 2)
        # Andersom: splits bij een project zonder credits worden zijn credits.
        two = self.project("Two")
        saved = self.start([{"kind": "project", "project_id": two}])
        path = f"/api/release/agenda/{saved['id']}/items/{saved['items'][0]['id']}/splits"
        self.call("POST", path, {"splits": [{"name": "Mabuto", "role": "producer", "share": 100}]})
        with indexer.session(self.db) as conn:
            self.assertEqual(indexer.project_credits(conn, two)["credits"][0]["name"], "Mabuto")
        # Het BumaStemra-werkblad telt dezelfde rollen als de releasekaart:
        # componist, tekstschrijver én producer. 60 + 40 is samen 100%.
        import releases
        lines = releases._track_line(1, {"title": "One", "credits": [
            {"name": "Puma", "role": "composer", "share": 60}, {"name": "Mabuto", "role": "producer", "share": 40}]})
        self.assertIn("writer: Puma", lines[1])
        self.assertTrue(any("producer: Mabuto" in line for line in lines))
        self.assertFalse(any("⚠" in line for line in lines))
        self.assertTrue(any("SENA" in line and "release card" in line for line in lines))
        # En als het niet optelt, waarschuwt de sheet met hetzelfde totaal.
        short = releases._track_line(1, {"title": "One", "credits": [
            {"name": "Puma", "role": "composer", "share": 60},
            {"name": "Mabuto", "role": "producer", "share": 20}]})
        self.assertTrue(any("add up to 80%" in line for line in short))

    def test_splits_are_kept_per_track_and_warn_when_they_do_not_add_up(self):
        with indexer.session(self.db) as conn:
            indexer.create_contact(conn, {"name": "Nina"})
            nina = conn.execute("SELECT id FROM contacts WHERE name = 'Nina'").fetchone()[0]
        saved = self.start([{"kind": "project", "project_id": self.project("One")}])
        item_id = saved["items"][0]["id"]
        path = f"/api/release/agenda/{saved['id']}/items/{item_id}/splits"

        status, body = self.call("POST", path, {"splits": [
            {"name": "Nina", "role": "producer", "share": 50, "status": "approved"},
            {"name": "Guest", "role": "composer", "share": 40, "status": "pending"},
        ]})
        self.assertEqual(status, 200, body)
        updated = json.loads(body)
        item = updated["items"][0]
        self.assertEqual(item["share_total"], 90)
        self.assertFalse(item["share_ok"])
        self.assertIn("90", item["share_warning"])
        # De naam uit het adresboek houdt de contactkaart gekoppeld.
        self.assertEqual(item["splits"][0]["contact_id"], nina)
        self.assertEqual(updated["collaborators"], 2)
        self.assertEqual(updated["splits_pending"], 1)
        self.assertEqual(updated["share_issues"], 1)

        status, body = self.call("POST", path, {"splits": [
            {"contact_id": nina, "role": "producer", "share": 100, "status": "approved"},
        ]})
        self.assertEqual(status, 200, body)
        updated = json.loads(body)
        self.assertTrue(updated["items"][0]["share_ok"])
        self.assertEqual(updated["items"][0]["splits"][0]["name"], "Nina")
        self.assertEqual(updated["share_issues"], 0)

        status, _ = self.call("POST", path, {"splits": [{"name": "Nina", "share": 120}]})
        self.assertEqual(status, 400)

    def test_an_album_can_be_planned_as_a_release_and_stays_linked(self):
        bounce = self.track("Song")
        with indexer.session(self.db) as conn:
            album = indexer.create_music_album(conn, {"name": "Night EP", "artist": "Puma"})
            conn.execute("INSERT INTO music_album_tracks(album_id, track_id, position) "
                         "VALUES(?, ?, 0)", (album["id"], bounce))
            conn.commit()
        status, body = self.call("POST", "/api/release/agenda", {
            "name": "Night EP", "distributor": "distrokid", "release_date": "2027-06-01",
            "album_id": album["id"],
        })
        self.assertEqual(status, 201, body)
        saved = json.loads(body)
        self.assertEqual(saved["album_id"], album["id"])
        self.assertEqual(saved["track_count"], 1)
        self.assertEqual(saved["items"][0]["kind"], "audio")
        self.assertEqual(saved["items"][0]["title"], "Song")


if __name__ == "__main__":
    unittest.main()
