"""Releasebegeleiding: distributeurprofielen, deadline en BumaStemra.

De app uploadt niets; deze tests controleren de profielen, de berekende
uiterste uploaddatum, het werkblad en de routes die de browser openen.
"""

import datetime
import json
import os
import tempfile
import threading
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


class ReleaseAgendaMigrationTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
