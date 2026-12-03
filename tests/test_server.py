import contextlib
import http.client
import io
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
import wave
import zipfile
from unittest import mock
from urllib.parse import quote

import indexer
import server as server_module
from server import create_server
from tests.flp_builder import project_blob, song_blob


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(os.path.join(self.root, "Techno"))
        self.db = os.path.join(self.tmp.name, "index.db")
        blob = project_blob(
            title="API Track",
            tempo=140.0,
            plugins=("Serum", "Fruity Limiter"),
            samples=(r"D:\Samples\kick.wav", r"D:\Samples\snare.wav"),
        )
        self.project_path = os.path.join(self.root, "Techno", "API Track.flp")
        with open(self.project_path, "wb") as fh:
            fh.write(blob)
        with open(os.path.join(self.root, "Techno", "API Track.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 1000)

        self.server = create_server("127.0.0.1", 0, self.db)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = None
        request_headers = dict(headers or {})
        if body is not None:
            payload = json.dumps(body).encode()
            request_headers["Content-Type"] = "application/json"
            request_headers["Content-Length"] = str(len(payload))
        conn.request(method, path, body=payload, headers=request_headers)
        response = conn.getresponse()
        data = response.read()
        result = (response.status, dict(response.getheaders()), data)
        conn.close()
        return result

    def get_json(self, path):
        status, headers, body = self.request("GET", path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def configure_and_scan(self):
        status, _, body = self.request("PUT", "/api/settings", {
            "roots": [self.root],
            "sample_roots": [],
            "mappings": [{"from": r"D:\Samples", "to": os.path.join(self.tmp.name, "nope")}],
        })
        self.assertEqual(status, 200, body)
        status, _, body = self.request("POST", "/api/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 15
        while time.time() < deadline:
            state = self.get_json("/api/state")
            if not state["scan"]["running"]:
                self.assertIsNone(state["scan"]["error"])
                return state
            time.sleep(0.05)
        self.fail("scanfinished niet op tijd")

    def test_insights_samples_waveform_and_session(self):
        self.configure_and_scan()
        data = self.get_json("/api/insights")
        self.assertGreaterEqual(data["projects"], 1)
        self.assertIn("bpm", data)
        self.assertIn("labels", data)

        usage = self.get_json("/api/samples/usage?name=kick")
        self.assertEqual(usage["name"], "kick")
        self.assertEqual(len(usage["items"]), 1)

        project = self.get_json("/api/projects?limit=5")["items"][0]
        self.assertTrue(project["preview_url"])
        wave = self.get_json(f"/api/projects/{project['id']}/peaks")
        self.assertEqual(wave["url"], project["preview_url"])
        self.assertIsNone(wave["peaks"])
        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/peaks", {"peaks": [0.2, 0.9], "duration": 1.5}
        )
        self.assertEqual(status, 200, body)
        wave = self.get_json(f"/api/projects/{project['id']}/peaks")
        self.assertEqual(wave["peaks"], [0.2, 0.9])
        self.assertEqual(wave["duration"], 1.5)

        ab = self.get_json(f"/api/projects/{project['id']}/ab")
        self.assertEqual(ab["project"]["id"], project["id"])
        self.assertIsInstance(ab["variants"], list)
        status, _, body = self.request("POST", f"/api/projects/{project['id']}/session", {})
        self.assertEqual(status, 409, body)
        self.assertIn("stems", json.loads(body)["error"])

    def test_scan_can_be_stopped_through_the_api(self):
        status, _, body = self.request("POST", "/api/scan/stop", {})
        self.assertEqual(status, 409, body)
        self.assertFalse(json.loads(body)["stopping"])

        folder = os.path.join(self.root, "Langzaam")
        os.makedirs(folder, exist_ok=True)
        for index in range(24):
            with open(os.path.join(folder, f"Langzaam {index}.flp"), "wb") as fh:
                fh.write(project_blob(title=f"Langzaam {index}", tempo=120.0))
        status, _, body = self.request(
            "PUT", "/api/settings", {"roots": [self.root], "scan_speed": 0.25}
        )
        self.assertEqual(status, 200, body)
        status, _, body = self.request("POST", "/api/scan", {})
        self.assertEqual(status, 202, body)

        deadline = time.time() + 10
        while time.time() < deadline:
            scan = self.get_json("/api/state")["scan"]
            if scan["running"] and scan["pid"]:
                break
            time.sleep(0.05)
        else:
            self.fail("scan kwam niet op gang")

        status, _, body = self.request("POST", "/api/scan/stop", {})
        self.assertEqual(status, 202, body)
        self.assertTrue(json.loads(body)["stopping"])

        deadline = time.time() + 30
        while time.time() < deadline:
            scan = self.get_json("/api/state")["scan"]
            if not scan["running"]:
                self.assertEqual(scan["phase"], "stopped")
                self.assertFalse(scan["stopping"])
                self.assertIsNone(scan["error"])
                return
            time.sleep(0.05)
        self.fail("scan stopte niet op tijd")

    def test_static_ui_and_security_headers(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("DAWScanner", body.decode())
        self.assertIn("text/html", headers["Content-Type"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        status, headers, body = self.request("GET", "/style.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", headers["Content-Type"])
        status, _, _ = self.request("GET", "/../server.py")
        self.assertEqual(status, 404)
        status, _, _ = self.request("GET", "/favicon.ico")
        self.assertEqual(status, 204)

    def test_app_files_are_compressed_and_revalidated(self):
        import gzip

        status, headers, plain = self.request("GET", "/app.js")
        self.assertEqual(status, 200)
        etag = headers["ETag"]
        self.assertNotIn("Content-Encoding", headers)
        status, headers, packed = self.request("GET", "/app.js", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(headers.get("Content-Encoding"), "gzip")
        self.assertEqual(gzip.decompress(packed), plain)
        self.assertLess(len(packed), len(plain) // 2)
        self.assertEqual(headers["ETag"], etag)
        status, headers, body = self.request("GET", "/app.js", headers={"If-None-Match": etag})
        self.assertEqual((status, body), (304, b""))
        status, _, _ = self.request("GET", "/app.js", headers={"If-None-Match": '"oud"'})
        self.assertEqual(status, 200)

    def test_index_survives_app_restart(self):
        self.configure_and_scan()
        first = self.get_json("/api/state")
        self.assertEqual(first["stats"]["total"], 1)
        self.assertEqual(first["index"]["path"], os.path.abspath(self.db))
        self.assertGreater(first["index"]["size"], 0)

        # App sluiten en opnieuw starten op dezelfde index: data blijft staan.
        self._stop()
        self.server = create_server("127.0.0.1", 0, self.db)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        state = self.get_json("/api/state")
        self.assertEqual(state["stats"]["total"], 1)
        self.assertEqual(self.get_json("/api/projects")["total"], 1)

    def test_state_stays_small_with_thousands_of_read_errors(self):
        self.configure_and_scan()
        errors = [
            f"/share/Freebuff.app/Contents/Frameworks/Electron Framework/deel{index}: Invalid argument"
            for index in range(900)
        ]
        with open(self.db + ".scan.json", "w", encoding="utf-8") as fh:
            json.dump({"running": False, "phase": "done", "root_errors": errors}, fh)

        status, _, body = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        state = json.loads(body)

        self.assertEqual(len(state["scan"]["root_errors"]), 1)
        self.assertIn("900× Invalid argument", state["scan"]["root_errors"][0])
        self.assertLess(len(body), 20_000, "de pol hoort geen honderden KB te zijn")

    def test_stats_are_reused_until_a_change_drops_them(self):
        self.configure_and_scan()
        app = self.server.app

        with app.session() as conn:
            first, _ = app._stats(conn, False)
        self.assertEqual(first["favorites"], 0)

        # Buiten de app om gewijzigd: binnen de houdbaarheid komt het uit de cache.
        with indexer.connect(self.db) as conn:
            conn.execute("UPDATE projects SET favorite = 1")
            conn.commit()
        with app.session() as conn:
            cached, _ = app._stats(conn, False)
        self.assertEqual(cached["favorites"], 0)

        app.invalidate_stats()
        with app.session() as conn:
            fresh, _ = app._stats(conn, False)
        self.assertEqual(fresh["favorites"], 1)

    def test_state_counts_follow_a_rating_immediately(self):
        self.configure_and_scan()
        project_id = self.get_json("/api/projects")["items"][0]["id"]
        self.assertEqual(self.get_json("/api/state")["stats"]["favorites"], 0)

        self.request("POST", f"/api/projects/{project_id}/favorite", {"value": True})

        # Ondanks de cache moet de teller meteen kloppen.
        self.assertEqual(self.get_json("/api/state")["stats"]["favorites"], 1)

    def test_sound_queries_scan_and_matches(self):
        self.configure_and_scan()
        os.makedirs(os.path.join(self.root, "Techno", "?kick"))

        status, _, body = self.request("POST", "/api/sounds/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 30
        scan = None
        while time.time() < deadline:
            scan = self.get_json("/api/state")["scan"]
            if not scan["running"]:
                break
            time.sleep(0.05)
        self.assertEqual(scan["kind"], "queries")
        self.assertEqual(scan["phase"], "done")

        data = self.get_json("/api/sounds")
        self.assertEqual([term["term"] for term in data["terms"]], ["kick"])
        self.assertEqual(data["terms"][0]["total"], 0, "nog geen audio geïndexeerd")

        with indexer.connect(self.db) as conn:
            for name in ("kick 808.wav", "snare.wav", "808 kick.wav"):
                conn.execute(
                    "INSERT INTO audio_files(path, root, dir, name, size, mtime, duration, format, scanned_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (os.path.join(self.root, name), self.root, self.root,
                     name, 100, 1.0, 12.5, "wav", time.time()),
                )
            conn.commit()

        data = self.get_json("/api/sounds")
        self.assertEqual(data["terms"][0]["total"], 2)
        self.assertTrue(all("kick" in item["name"] for item in data["terms"][0]["items"]))
        self.assertTrue(data["terms"][0]["items"][0]["url"].startswith("/api/audio-files/"))

        matches = self.get_json("/api/sounds/matches?term=808")
        self.assertEqual(matches["total"], 2)
        self.assertEqual(matches["term"], "808")
        # De lijst laat zich in brokken ophalen, zodat "Show all" verder kan dan
        # de eerste pagina; meer dan duizend per keer vraagt de client nooit.
        paged = self.get_json("/api/sounds/matches?term=808&page_size=1&page=1")
        self.assertEqual(paged["total"], 2)
        self.assertEqual(paged["page_size"], 1)
        self.assertEqual(paged["page"], 1)
        self.assertEqual(len(paged["items"]), 1)
        self.assertNotEqual(paged["items"][0]["name"], matches["items"][0]["name"])
        capped = self.get_json("/api/sounds/matches?term=808&page_size=9999")
        self.assertEqual(capped["page_size"], 1000)

    def test_backup_endpoint_downloads_and_restores(self):
        self.configure_and_scan()
        project_id = self.get_json("/api/projects")["items"][0]["id"]
        self.request("POST", f"/api/projects/{project_id}/favorite", {"value": True})

        status, headers, body = self.request("GET", "/api/backup")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        backup = json.loads(body)
        self.assertEqual(backup["app"], "DAWScanner")
        self.assertEqual(len(backup["projects"]), 1)

        self.request("POST", f"/api/projects/{project_id}/favorite", {"value": False})
        self.assertEqual(self.get_json("/api/state")["stats"]["favorites"], 0)

        status, _, body = self.request("POST", "/api/backup", backup)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["projects"], 1)
        self.assertEqual(self.get_json("/api/state")["stats"]["favorites"], 1)

    def test_backup_endpoint_rejects_a_foreign_file(self):
        status, _, body = self.request("POST", "/api/backup", {"app": "Iets anders"})
        self.assertEqual(status, 400, body)

    def test_missing_samples_can_be_linked_through_the_api(self):
        self.configure_and_scan()
        page = self.get_json("/api/samples/missing")
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["projects"], 1)
        self.assertEqual([item["file"] for item in page["names"]], ["kick.wav", "snare.wav"])

        folder = os.path.join(self.tmp.name, "Found")
        os.makedirs(folder)
        with open(os.path.join(folder, "snare.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 64)
        status, _, body = self.request("POST", "/api/samples/link", {
            "name": r"D:\Samples\snare.wav", "folder": folder,
        })
        self.assertEqual(status, 200, body)
        result = json.loads(body)
        self.assertEqual(result["names"], 1)
        self.assertEqual(result["projects"], 1)

        page = self.get_json("/api/samples/missing")
        self.assertEqual(page["total"], 1)
        self.assertEqual([item["file"] for item in page["names"]], ["kick.wav"])
        project = self.get_json("/api/projects")["items"][0]
        self.assertEqual(project["samples_missing"], 1)

        # Een naam die niet in die map ligt wordt geweigerd in plaats van stil
        # niets te doen.
        status, _, body = self.request("POST", "/api/samples/link", {
            "name": r"D:\Samples\kick.wav", "folder": folder,
        })
        self.assertEqual(status, 400, body)
        self.assertIn(b"kick.wav", body)

        # Zonder naam doet dezelfde oproep de hele map in één keer.
        with open(os.path.join(folder, "kick.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 64)
        status, _, body = self.request("POST", "/api/samples/link", {"folder": folder})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["names"], 1)
        self.assertEqual(json.loads(body)["projects"], 1)
        self.assertEqual(self.get_json("/api/samples/missing")["total"], 0)

    def test_lists_can_be_made_and_filled_through_the_api(self):
        self.configure_and_scan()
        project_id = self.get_json("/api/projects")["items"][0]["id"]
        status, _, body = self.request("POST", "/api/lists", {
            "name": "Shortlist", "project_id": project_id,
        })
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertTrue(data["created"])
        self.assertEqual(data["lists"][0]["count"], 1)
        self.assertEqual(self.get_json(f"/api/projects?list={data['id']}")["total"], 1)
        self.assertEqual(self.get_json("/api/lists")["lists"][0]["name"], "Shortlist")

        status, _, body = self.request(
            "POST", f"/api/lists/{data['id']}/items",
            {"project_id": project_id, "action": "remove"},
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["count"], 0)
        self.assertEqual(self.get_json(f"/api/projects?list={data['id']}")["total"], 0)

        status, _, body = self.request("DELETE", f"/api/lists/{data['id']}")
        self.assertEqual(status, 200, body)
        self.assertEqual(self.get_json("/api/lists")["lists"], [])
        self.assertEqual(self.request("DELETE", f"/api/lists/{data['id']}")[0], 404)

    def test_index_backups_can_be_made_through_the_api(self):
        self.configure_and_scan()
        self.assertEqual(self.get_json("/api/backups")["backups"], [])

        status, _, body = self.request("POST", "/api/backups", {})
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertEqual(len(data["backups"]), 1)
        copy = os.path.join(data["folder"], data["backups"][0]["name"])
        self.assertTrue(os.path.isfile(copy))
        with sqlite3.connect(copy) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 1)
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0], 0)

    def test_compact_endpoint_runs_in_the_background(self):
        self.configure_and_scan()
        status, _, body = self.request("POST", "/api/index/compact", {})
        self.assertEqual(status, 202, body)

        deadline = time.time() + 30
        scan = None
        while time.time() < deadline:
            scan = self.get_json("/api/state")["scan"]
            if not scan["running"]:
                break
            time.sleep(0.05)
        self.assertIsNotNone(scan)
        self.assertEqual(scan["kind"], "compact")
        self.assertEqual(scan["phase"], "done")
        self.assertIsNone(scan["error"])
        self.assertEqual(self.get_json("/api/projects")["total"], 1)

    def test_favorite_change_is_visible_in_state_immediately(self):
        self.configure_and_scan()
        project_id = self.get_json("/api/projects")["items"][0]["id"]
        status, _, body = self.request("POST", f"/api/projects/{project_id}/favorite", {})
        self.assertEqual(status, 200, body)

        self.assertEqual(self.get_json("/api/state")["stats"]["favorites"], 1)

    def test_duplicate_page_hides_and_groups_copies(self):
        with open(self.project_path, "rb") as fh:
            blob = fh.read()
        with open(os.path.join(self.root, "Techno", "API Track copy.flp"), "wb") as fh:
            fh.write(blob)
        state = self.configure_and_scan()
        self.assertEqual(state["stats"]["total"], 2)
        self.assertEqual(state["stats"]["unique"], 1)

        self.assertEqual(self.get_json("/api/projects")["total"], 2)
        deduped = self.get_json("/api/projects?dedupe=1")
        self.assertEqual(deduped["total"], 1)
        self.assertEqual(deduped["items"][0]["path"], self.project_path)

        dups = self.get_json("/api/duplicates")
        self.assertEqual(dups["total"], 1)
        self.assertEqual(dups["copies"], 2)
        self.assertEqual(dups["wasted"], os.path.getsize(self.project_path))
        group = dups["groups"][0]
        self.assertEqual(group["count"], 2)
        self.assertEqual(group["keep"]["path"], self.project_path)
        self.assertEqual(len(group["copies"]), 1)
        self.assertTrue(group["keep"]["preview_url"])

    def test_duplicate_copies_can_go_to_the_trash(self):
        with open(self.project_path, "rb") as fh:
            blob = fh.read()
        copy = os.path.join(self.root, "Techno", "API Track copy.flp")
        with open(copy, "wb") as fh:
            fh.write(blob)
        self.configure_and_scan()
        group = self.get_json("/api/duplicates")["groups"][0]
        self.assertEqual([item["path"] for item in group["copies"]], [copy])

        status, _, body = self.request("POST", "/api/duplicates/trash", {"paths": [copy]})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["moved"], 1)
        self.assertFalse(os.path.exists(copy))
        # Het bestand staat in de prullenbak met zijn oude pad, en de index is
        # meteen bij: de groep is weg zonder dat je opnieuw hoeft te scannen.
        trash = os.path.join(os.path.dirname(self.db), "trash")
        self.assertTrue(os.listdir(trash))
        self.assertEqual(self.get_json("/api/duplicates")["groups"], [])

        status, _, body = self.request("POST", "/api/duplicates/trash", {"paths": [copy]})
        self.assertEqual(status, 400, body)

    def test_project_notes_and_tags_through_the_api(self):
        self.configure_and_scan()
        project_id = self.get_json("/api/projects")["items"][0]["id"]
        status, _, body = self.request("POST", f"/api/projects/{project_id}/note", {"body": "bounce this"})
        self.assertEqual(status, 200, body)
        status, _, body = self.request(
            "POST", f"/api/projects/{project_id}/tags", {"tags": ["keeper", "Techno", "keeper"]}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["tags"], ["keeper", "Techno"])
        project = self.get_json(f"/api/projects/{project_id}")
        self.assertEqual(project["note"]["body"], "bounce this")
        self.assertEqual(project["tags"], ["keeper", "Techno"])
        self.assertEqual(self.get_json("/api/projects?q=keeper")["total"], 1)
        status, _, body = self.request("POST", "/api/projects/999999/note", {"body": "x"})
        self.assertEqual(status, 404, body)

    def test_collections_are_listed_and_filter_the_api(self):
        self.configure_and_scan()
        facets = self.get_json("/api/facets")
        collections = {item["id"]: item for item in facets["collections"]}
        self.assertEqual(list(collections), [spec["id"] for spec in indexer.COLLECTIONS])
        # De fixture heeft een render, twee missende samples en is nooit geopend.
        self.assertEqual(collections["unheard"]["count"], 1)
        self.assertEqual(collections["unrendered"]["count"], 0)
        self.assertEqual(collections["ready"]["count"], 0)
        self.assertEqual(collections["unheard"]["name"], "Never opened")

        self.assertEqual(self.get_json("/api/projects?collection=unheard")["total"], 1)
        empty = self.get_json("/api/projects?collection=ready")
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["items"], [])
        # Een onbekende collectie filtert niets weg.
        self.assertEqual(self.get_json("/api/projects?collection=onbekend")["total"], 1)

    def test_facets_are_reused_between_polls_and_refreshed_after_a_change(self):
        self.configure_and_scan()
        first = self.get_json("/api/facets")
        counted = []
        real = indexer.get_facets

        def counting(*args, **kwargs):
            counted.append(1)
            return real(*args, **kwargs)

        with mock.patch.object(indexer, "get_facets", counting):
            # Pal erna: hetzelfde antwoord komt uit het geheugen, zonder opnieuw
            # over alle projecten te tellen (de UI vraagt dit elke 0,8 s).
            self.assertEqual(self.get_json("/api/facets"), first)
            self.assertEqual(counted, [])
            # Een andere autosave-stand is een andere telling en telt dus wel.
            self.get_json("/api/facets?hide_autosaves=1")
            self.assertEqual(len(counted), 1)

        # Een wijziging via de app gooit de bewaarde tellingen meteen weg.
        project = self.get_json("/api/projects?dedupe=1")["items"][0]
        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/favorite", {"value": True}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(self.get_json("/api/facets")["stats"]["favorites"], 1)

    def test_scan_filters_detail_favorite_and_audio_range(self):
        state = self.configure_and_scan()
        self.assertEqual(state["stats"]["total"], 1)
        self.assertEqual(state["roots"], [self.root])

        listing = self.get_json("/api/projects?q=API")
        self.assertEqual(listing["total"], 1)
        project = listing["items"][0]
        self.assertEqual(project["title"], "API Track")
        self.assertEqual(project["tempo"], 140.0)
        self.assertEqual(sorted(project["plugins"]), ["Fruity Limiter", "Serum"])
        self.assertTrue(project["preview_url"])
        self.assertEqual(project["samples_missing"], 2)

        detail = self.get_json(f"/api/projects/{project['id']}")
        self.assertEqual(detail["ppq"], 96)
        self.assertEqual(len(detail["samples"]), 2)
        self.assertTrue(detail["preview_url"])

        status, _, body = self.request("POST", f"/api/projects/{project['id']}/favorite", {"value": True})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["favorite"])
        self.assertEqual(self.get_json("/api/projects?favorite=1")["total"], 1)
        self.assertEqual(self.get_json("/api/facets")["stats"]["favorites"], 1)

        status, headers, body = self.request("GET", project["preview_url"], headers={"Range": "bytes=0-3"})
        self.assertEqual(status, 206)
        self.assertEqual(body, b"RIFF")
        self.assertEqual(headers["Content-Range"], "bytes 0-3/1004")
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        self.assertIn("audio/", headers["Content-Type"])

        status, headers, body = self.request("HEAD", project["preview_url"])
        self.assertIn(status, (200, 206))
        self.assertEqual(body, b"")
        self.assertEqual(headers["Content-Length"], "1004")

        status, headers, _ = self.request("GET", project["preview_url"], headers={"Range": "bytes=1000-"})
        self.assertEqual(status, 206)
        self.assertTrue(headers["Content-Range"].startswith("bytes 1000-1003/"))

        status, headers, _ = self.request("GET", project["preview_url"], headers={"Range": "bytes=99999-"})
        self.assertEqual(status, 416)

    def test_labels_folders_and_size_measurement(self):
        self.configure_and_scan()
        labels = self.get_json("/api/labels")
        self.assertEqual(len(labels["labels"]), 8)
        self.assertEqual(labels["unlabeled"], 1)

        project = self.get_json("/api/projects?dedupe=1")["items"][0]
        af = labels["labels"][0]
        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/label", {"label_id": af["id"]}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["label"]["name"], "Done")
        self.assertEqual(self.get_json(f"/api/projects/{project['id']}")["label"]["name"], "Done")
        self.assertEqual(self.get_json("/api/labels")["unlabeled"], 0)
        self.assertEqual(self.get_json(f"/api/projects?label={af['id']}")["total"], 1)
        self.assertEqual(self.get_json("/api/projects?label=none")["total"], 0)

        folders = self.get_json("/api/folders")
        self.assertEqual(folders["total"], 1)
        folder = folders["items"][0]
        self.assertEqual(folder["path"], os.path.join(self.root, "Techno"))
        self.assertEqual(folder["projects"], 1)
        self.assertEqual(folder["audio_files"], 1)
        self.assertGreater(folder["size"], os.path.getsize(self.project_path))
        self.assertEqual(folder["labels"][0]["name"], "Done")
        self.assertTrue(folders["summary"]["measured"])

        status, _, body = self.request("POST", "/api/folders/label", {
            "path": folder["path"], "label_id": labels["labels"][1]["id"],
        })
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["updated"], 1)
        self.assertEqual(self.get_json(f"/api/projects/{project['id']}")["label"]["name"], "Good")

        status, _, _ = self.request("POST", "/api/folders/label", {"path": "/nergens", "label_id": None})
        self.assertEqual(status, 404)
        status, _, _ = self.request("POST", "/api/folders/label", {"label_id": None})
        self.assertEqual(status, 400)

        status, _, body = self.request("POST", "/api/labels", {"name": "Uitzoeken", "color": "#B39DFF"})
        self.assertEqual(status, 201, body)
        created = json.loads(body)
        status, _, body = self.request("PATCH", f"/api/labels/{created['id']}", {"name": "Later"})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["name"], "Later")
        status, _, _ = self.request("PATCH", "/api/labels/9999", {"name": "x"})
        self.assertEqual(status, 404)
        status, _, _ = self.request("POST", "/api/labels", {"name": "", "color": "#123456"})
        self.assertEqual(status, 400)
        status, _, _ = self.request("DELETE", f"/api/labels/{created['id']}")
        self.assertEqual(status, 200)
        status, _, _ = self.request("DELETE", f"/api/labels/{created['id']}")
        self.assertEqual(status, 404)

        status, _, body = self.request("POST", "/api/folders/sizes", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 15
        while time.time() < deadline:
            state = self.get_json("/api/state")
            if not state["scan"]["running"]:
                self.assertEqual(state["scan"]["kind"], "sizes")
                self.assertIsNone(state["scan"]["error"])
                break
            time.sleep(0.05)
        else:
            self.fail("groottemeting werd niet op tijd klaar")
        self.assertTrue(self.get_json("/api/folders")["summary"]["measured"])

    def test_open_endpoint_counts_and_asks_again(self):
        self.configure_and_scan()
        project = self.get_json("/api/projects?dedupe=1")["items"][0]
        labels = self.get_json("/api/labels")["labels"]

        status, _, body = self.request("POST", f"/api/projects/{project['id']}/open", {})
        self.assertEqual(status, 200, body)
        opened = json.loads(body)
        self.assertEqual(opened["opens"], 1)
        self.assertEqual(opened["prompt_reason"], "nieuw")
        self.assertEqual(opened["opens_since"], 1)

        status, _, _ = self.request(
            "POST", f"/api/projects/{project['id']}/label", {"label_id": labels[0]["id"]}
        )
        self.assertEqual(status, 200)
        status, _, body = self.request("POST", f"/api/projects/{project['id']}/open", {})
        self.assertEqual(status, 200)
        self.assertIsNone(json.loads(body)["prompt_reason"])

        opened = None
        for _ in range(9):
            status, _, body = self.request("POST", f"/api/projects/{project['id']}/open", {})
            self.assertEqual(status, 200)
            opened = json.loads(body)
        self.assertEqual(opened["opens"], 11)
        self.assertEqual(opened["opens_since"], 10)
        self.assertEqual(opened["prompt_reason"], "opens")

        # Beoordeling opnieuw vastleggen en de tijd terugzetten.
        status, _, _ = self.request(
            "POST", f"/api/projects/{project['id']}/label", {"label_id": labels[1]["id"]}
        )
        self.assertEqual(status, 200)
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "UPDATE projects SET labeled_at = ? WHERE id = ?",
                (time.time() - 95 * 86400, project["id"]),
            )
            conn.commit()
        detail = self.get_json(f"/api/projects/{project['id']}")
        self.assertEqual(detail["prompt_reason"], "stale")

        status, _, _ = self.request("POST", "/api/projects/9999/open", {})
        self.assertEqual(status, 404)

    def test_albums_endpoint_and_folder_scope(self):
        self.configure_and_scan()
        albums = self.get_json("/api/albums")
        self.assertEqual(albums["total"], 1)
        album = albums["items"][0]
        self.assertEqual(album["path"], os.path.join(self.root, "Techno"))
        self.assertEqual(album["name"], "Techno")
        self.assertEqual(album["tracks"], 1)
        self.assertEqual(album["unlabeled"], 1)
        self.assertEqual(albums["summary"]["tracks"], 1)

        scoped = self.get_json(f"/api/projects?folder={quote(album['path'])}")
        self.assertEqual(scoped["total"], 1)
        album_track_id = scoped["items"][0]["id"]

        status, _, _ = self.request(
            "POST", f"/api/projects/{album_track_id}/label",
            {"label_id": self.get_json("/api/labels")["labels"][0]["id"]},
        )
        self.assertEqual(status, 200)
        album = self.get_json("/api/albums")["items"][0]
        self.assertEqual(album["reviewed"], 1)
        self.assertEqual(album["unlabeled"], 0)

    def test_bulk_label_and_favorite_endpoints(self):
        self.configure_and_scan()
        extra = os.path.join(self.root, "Techno", "Tweede.flp")
        with open(extra, "wb") as fh:
            fh.write(project_blob(title="Tweede Track", tempo=128.0))
        self.configure_and_scan()

        items = self.get_json("/api/projects?dedupe=1")["items"]
        self.assertEqual(len(items), 2)
        ids = [item["id"] for item in items]
        labels = self.get_json("/api/labels")["labels"]
        goed = next(label for label in labels if label["name"] == "Good")

        status, _, body = self.request(
            "POST", "/api/projects/label", {"ids": ids, "label_id": goed["id"]}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["updated"], 2)
        self.assertEqual(self.get_json("/api/projects?label=none")["total"], 0)
        self.assertEqual(self.get_json(f"/api/projects?label={goed['id']}")["total"], 2)
        self.assertEqual(self.get_json("/api/labels")["labels"][1]["count"], 2)

        status, _, body = self.request(
            "POST", "/api/projects/favorite", {"ids": ids, "value": True}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["updated"], 2)
        self.assertEqual(self.get_json("/api/projects?favorite=1")["total"], 2)

        status, _, _ = self.request(
            "POST", "/api/projects/label", {"ids": [], "label_id": goed["id"]}
        )
        self.assertEqual(status, 400)
        status, _, _ = self.request(
            "POST", "/api/projects/label", {"ids": ids, "label_id": 9999}
        )
        self.assertEqual(status, 400)
        status, _, _ = self.request("POST", "/api/projects/favorite", {"ids": "oeps"})
        self.assertEqual(status, 400)

    def test_beatpack_endpoint_is_guarded_and_needs_an_export_folder(self):
        self.configure_and_scan()
        project = self.get_json("/api/projects?dedupe=1")["items"][0]
        status, _, _ = self.request("POST", "/api/export/beatpack", {"ids": [project["id"]]},
                                    headers={"Origin": "http://kwaad.example"})
        self.assertEqual(status, 403)
        status, _, body = self.request("POST", "/api/export/beatpack", {"ids": []})
        self.assertEqual(status, 400, body)
        status, _, body = self.request("POST", "/api/export/beatpack", {"ids": [project["id"]]})
        self.assertEqual(status, 400, body)
        self.assertIn(b"export folder", body)

    def test_skipped_plugins_can_be_listed_and_forgotten(self):
        import render_jobs
        path = render_jobs.slow_plugins_path(self.db)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            json.dump(["auto-tune pro", "slow verb"], handle)
        self.assertEqual(self.get_json("/api/renders/slow-plugins")["plugins"], ["auto-tune pro", "slow verb"])
        status, _, body = self.request("POST", "/api/renders/slow-plugins/forget", {"name": "Auto-Tune Pro"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.get_json("/api/renders/slow-plugins")["plugins"], ["slow verb"])
        self.request("POST", "/api/renders/slow-plugins/forget", {})
        self.assertFalse(os.path.exists(path))

    def test_launch_endpoint_opens_project_or_folder(self):
        self.configure_and_scan()
        project = self.get_json("/api/projects?dedupe=1")["items"][0]
        calls = []
        real = server_module.launch_path
        self.addCleanup(setattr, server_module, "launch_path", real)
        server_module.launch_path = lambda path, folder=False: calls.append((path, folder))

        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/launch", {"target": "file"}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(calls, [(self.project_path, False)])

        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/launch", {"target": "folder"}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(calls[-1], (self.project_path, True))

        revealed = []
        real_reveal = server_module.reveal_file
        self.addCleanup(setattr, server_module, "reveal_file", real_reveal)
        server_module.reveal_file = revealed.append
        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/launch", {"target": "reveal"}
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(revealed, [self.project_path])
        real_exists = server_module.os.path.exists
        server_module.os.path.exists = lambda path: False if path == self.project_path else real_exists(path)
        try:
            status, _, body = self.request(
                "POST", f"/api/projects/{project['id']}/launch", {"target": "reveal"}
            )
        finally:
            server_module.os.path.exists = real_exists
        self.assertEqual(status, 409, body)
        self.assertEqual(len(revealed), 1)

        status, _, _ = self.request(
            "POST", f"/api/projects/{project['id']}/launch", {"target": "anders"}
        )
        self.assertEqual(status, 400)
        status, _, _ = self.request("POST", "/api/projects/9999/launch", {"target": "file"})
        self.assertEqual(status, 404)
        status, _, _ = self.request(
            "POST",
            f"/api/projects/{project['id']}/launch",
            {"target": "file"},
            headers={"Origin": "http://kwaad.example"},
        )
        self.assertEqual(status, 403)

        def unavailable(path, folder=False):
            raise server_module.LaunchUnavailable("no program found")

        server_module.launch_path = unavailable
        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/launch", {"target": "file"}
        )
        self.assertEqual(status, 501, body)
        self.assertIn("no program found", json.loads(body)["error"])

    def test_launch_path_reports_missing_file(self):
        with self.assertRaises(server_module.LaunchError):
            server_module.launch_path(os.path.join(self.tmp.name, "weg.flp"))

    def test_access_endpoint_checks_readable_paths(self):
        missing = os.path.join(self.tmp.name, "bestaat-niet")
        status, _, body = self.request(
            "POST", "/api/access", {"paths": [self.root, missing]}
        )
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertFalse(data["ok"])
        self.assertTrue(data["paths"][0]["readable"])
        self.assertFalse(data["paths"][1]["readable"])
        self.assertIn("does not exist", data["paths"][1]["error"])

        status, _, body = self.request(
            "POST",
            "/api/access",
            {"paths": [self.root]},
            headers={"Origin": "http://kwaad.example"},
        )
        self.assertEqual(status, 403, body)

    def test_access_report_measures_the_saved_folders(self):
        status, _, body = self.request("PUT", "/api/settings", {
            "roots": [self.root],
            "sample_roots": [],
            "export_dir": self.tmp.name,
        })
        self.assertEqual(status, 200, body)
        data = self.get_json("/api/access")
        groups = {group["id"]: group for group in data["groups"]}
        self.assertEqual(groups["projects"]["state"], "ok")
        self.assertEqual(groups["projects"]["paths"][0]["path"], self.root)
        self.assertEqual(groups["samples"]["state"], "empty")
        self.assertEqual(groups["export"]["state"], "ok")
        self.assertIn("system", data)

    def test_access_report_uses_the_folders_from_the_form(self):
        missing = os.path.join(self.tmp.name, "bestaat-niet")
        status, _, body = self.request("POST", "/api/access/report", {
            "roots": [self.root, missing],
            "sample_roots": [self.root],
            "export_dir": "",
        })
        self.assertEqual(status, 200, body)
        groups = {group["id"]: group for group in json.loads(body)["groups"]}
        self.assertEqual(groups["projects"]["state"], "missing")
        self.assertEqual(groups["projects"]["ok_count"], 1)
        self.assertEqual(groups["samples"]["state"], "ok")
        self.assertEqual(groups["export"]["state"], "empty")

    def test_open_settings_endpoint(self):
        with mock.patch.object(server_module.access, "open_pane", return_value=True) as opened:
            status, _, body = self.request(
                "POST", "/api/access/open-settings", {"item": "macos-folders"}
            )
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)["opened"])
        opened.assert_called_once_with("macos-folders")

        with mock.patch.object(server_module.access, "open_pane", side_effect=LookupError("geen paneel")):
            status, _, body = self.request(
                "POST", "/api/access/open-settings", {"item": "macos-folders"}
            )
        self.assertEqual(status, 400, body)
        self.assertIn("geen paneel", json.loads(body)["error"])

        status, _, body = self.request(
            "POST",
            "/api/access/open-settings",
            {"item": "macos-folders"},
            headers={"Origin": "http://kwaad.example"},
        )
        self.assertEqual(status, 403, body)

    def test_ask_macos_endpoint(self):
        payload = {"prompted": True, "platform": "darwin", "folders": [], "detail": ""}
        with mock.patch.object(
            server_module.access, "ask_system_folders", return_value=payload
        ) as asked:
            status, _, body = self.request("POST", "/api/access/ask-macos", {})
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)["prompted"])
        asked.assert_called_once_with()

        status, _, body = self.request(
            "POST", "/api/access/ask-macos", {}, headers={"Origin": "http://kwaad.example"}
        )
        self.assertEqual(status, 403, body)

    def _configure_unmounted_gvfs_root(self):
        gvfs = os.path.join(self.tmp.name, "gvfs")
        os.makedirs(gvfs)
        share = os.path.join(gvfs, "smb-share:server=nas.local,share=ssd")
        status, _, body = self.request("PUT", "/api/settings", {"roots": [share]})
        self.assertEqual(status, 200, body)
        return share

    def test_reconnect_remounts_gvfs_share(self):
        share = self._configure_unmounted_gvfs_root()

        def mount(uri):
            self.assertEqual(uri, "smb://nas.local/ssd")
            os.makedirs(share)
            return True, None

        with mock.patch.object(server_module, "mount_share", side_effect=mount):
            status, _, body = self.request("POST", "/api/reconnect", {})
        data = json.loads(body)
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])
        item = data["paths"][0]
        self.assertTrue(item["mounted"])
        self.assertTrue(item["attempted"])
        self.assertEqual(item["uri"], "smb://nas.local/ssd")
        self.assertIsNone(item["error"])

    def test_reconnect_reports_mount_failure(self):
        share = self._configure_unmounted_gvfs_root()
        with mock.patch.object(
            server_module, "mount_share", return_value=(False, "wachtwoord geweigerd")
        ):
            status, _, body = self.request("POST", "/api/reconnect", {})
        data = json.loads(body)
        self.assertEqual(status, 200, data)
        self.assertFalse(data["ok"])
        self.assertFalse(data["paths"][0]["mounted"])
        self.assertEqual(data["paths"][0]["error"], "wachtwoord geweigerd")

    def test_reconnect_explains_unmountable_local_path(self):
        missing = os.path.join(self.tmp.name, "ssd")
        status, _, body = self.request("PUT", "/api/settings", {"roots": [missing]})
        self.assertEqual(status, 200, body)
        with mock.patch.object(server_module, "mount_share") as mounted:
            status, _, body = self.request("POST", "/api/reconnect", {})
        data = json.loads(body)
        self.assertEqual(status, 200, data)
        self.assertFalse(data["ok"])
        mounted.assert_not_called()
        self.assertIn("cannot be mounted automatically", data["paths"][0]["error"])

    def test_onboarded_stays_after_first_setup(self):
        state = self.get_json("/api/state")
        self.assertFalse(state["onboarded"])

        status, _, body = self.request("PUT", "/api/settings", {"roots": [self.root]})
        self.assertEqual(status, 200, body)
        self.assertTrue(self.get_json("/api/state")["onboarded"])

        status, _, body = self.request("PUT", "/api/settings", {"roots": []})
        self.assertEqual(status, 200, body)
        self.assertTrue(self.get_json("/api/state")["onboarded"])

    def test_pick_folder_endpoint_returns_choice(self):
        with tempfile.TemporaryDirectory() as chosen:
            real = server_module.pick_folder_dialog
            seen = {}

            def choose(*args, **kwargs):
                seen["start"] = kwargs.get("start")
                return os.path.realpath(chosen)

            server_module.pick_folder_dialog = choose
            self.addCleanup(setattr, server_module, "pick_folder_dialog", real)

            status, _, body = self.request("POST", "/api/pick-folder", {})
            self.assertEqual(status, 200, body)
            self.assertEqual(json.loads(body)["path"], os.path.realpath(chosen))
            self.assertIsNone(seen["start"])

            status, _, body = self.request(
                "POST",
                "/api/pick-folder",
                {"path": chosen},
                headers={"Origin": f"http://127.0.0.1:{self.port}"},
            )
            self.assertEqual(status, 200, body)
            self.assertEqual(seen["start"], chosen)

    def test_pick_folder_cancel_busy_and_unavailable(self):
        real = server_module.pick_folder_dialog
        server_module.pick_folder_dialog = lambda *args, **kwargs: None
        self.addCleanup(setattr, server_module, "pick_folder_dialog", real)
        status, _, body = self.request("POST", "/api/pick-folder", {})
        self.assertEqual(status, 200, body)
        self.assertIsNone(json.loads(body)["path"])

        lock = self.server.app._picker_lock
        lock.acquire()
        try:
            status, _, body = self.request("POST", "/api/pick-folder", {})
            self.assertEqual(status, 409, body)
            self.assertIn("error", json.loads(body))
        finally:
            lock.release()

        def unavailable(*args, **kwargs):
            raise server_module.PickerUnavailable("no folder picker")

        server_module.pick_folder_dialog = unavailable
        status, _, body = self.request("POST", "/api/pick-folder", {})
        self.assertEqual(status, 501, body)
        self.assertIn("no folder picker", json.loads(body)["error"])

    def test_pick_folder_rejects_foreign_origin(self):
        status, _, body = self.request(
            "POST",
            "/api/pick-folder",
            {},
            headers={"Origin": "http://kwaad.example"},
        )
        self.assertEqual(status, 403, body)

    def test_picker_uses_zenity_and_handles_cancel_and_absence(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = os.path.join(tmp, "Muziek")
            os.makedirs(chosen)
            bin_dir = os.path.join(tmp, "bin")
            os.makedirs(bin_dir)
            fake = os.path.join(bin_dir, "zenity")
            with open(fake, "w") as fh:
                fh.write(f"#!/bin/sh\necho '{chosen}'\n")
            os.chmod(fake, 0o755)

            old_path = os.environ.get("PATH", "")
            self.addCleanup(lambda: os.environ.__setitem__("PATH", old_path))
            os.environ["PATH"] = bin_dir
            self.assertEqual(server_module.pick_folder_dialog(), os.path.realpath(chosen))

            with open(fake, "w") as fh:
                fh.write("#!/bin/sh\nexit 1\n")
            self.assertIsNone(server_module.pick_folder_dialog())

            with open(fake, "w") as fh:
                fh.write("#!/bin/sh\nkill -TERM $$\n")
            self.assertIsNone(server_module.pick_folder_dialog())

            os.environ["PATH"] = os.path.join(tmp, "leeg")
            os.makedirs(os.path.join(tmp, "leeg"))
            with self.assertRaises(server_module.PickerUnavailable):
                server_module.pick_folder_dialog()

    def test_folder_picker_starts_in_given_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = os.path.join(tmp, "Muziek")
            os.makedirs(chosen)
            bin_dir = os.path.join(tmp, "bin")
            os.makedirs(bin_dir)
            log = os.path.join(tmp, "args.txt")
            fake = os.path.join(bin_dir, "zenity")
            with open(fake, "w") as fh:
                fh.write(
                    "#!/bin/sh\n"
                    f"printf '%s\\n' \"$@\" > '{log}'\n"
                    f"echo '{chosen}'\n"
                )
            os.chmod(fake, 0o755)

            old_path = os.environ.get("PATH", "")
            self.addCleanup(lambda: os.environ.__setitem__("PATH", old_path))
            os.environ["PATH"] = bin_dir
            self.assertEqual(
                server_module.pick_folder_dialog(start=chosen), os.path.realpath(chosen)
            )
            with open(log) as fh:
                self.assertIn(f"--filename={chosen}/", fh.read())

    def test_file_picker_uses_zenity_and_handles_cancel_and_absence(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = os.path.join(tmp, "render.mp3")
            with open(chosen, "wb") as fh:
                fh.write(b"\xff\xfb\x90\xc0" + b"\x00" * 100)
            bin_dir = os.path.join(tmp, "bin")
            os.makedirs(bin_dir)
            fake = os.path.join(bin_dir, "zenity")
            with open(fake, "w") as fh:
                fh.write(f"#!/bin/sh\necho '{chosen}'\n")
            os.chmod(fake, 0o755)

            old_path = os.environ.get("PATH", "")
            self.addCleanup(lambda: os.environ.__setitem__("PATH", old_path))
            os.environ["PATH"] = bin_dir
            self.assertEqual(server_module.pick_file_dialog(), os.path.realpath(chosen))

            with open(fake, "w") as fh:
                fh.write("#!/bin/sh\nexit 1\n")
            self.assertIsNone(server_module.pick_file_dialog())

            os.environ["PATH"] = os.path.join(tmp, "leeg")
            os.makedirs(os.path.join(tmp, "leeg"))
            with self.assertRaises(server_module.PickerUnavailable):
                server_module.pick_file_dialog()

    def mac_picker(self, tmp: str, body: str) -> str:
        """Zet een nep-osascript op de PATH en doe alsof dit macOS is."""
        bin_dir = os.path.join(tmp, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        fake = os.path.join(bin_dir, "osascript")
        with open(fake, "w") as fh:
            fh.write(body)
        os.chmod(fake, 0o755)
        old_path = os.environ.get("PATH", "")
        self.addCleanup(lambda: os.environ.__setitem__("PATH", old_path))
        os.environ["PATH"] = bin_dir
        real = server_module.platform_picker
        server_module.platform_picker = lambda: "mac"
        self.addCleanup(setattr, server_module, "platform_picker", real)
        return fake

    def test_platform_picker_without_any_tool(self):
        real = server_module.shutil.which
        server_module.shutil.which = lambda name: None
        self.addCleanup(setattr, server_module.shutil, "which", real)
        self.assertIsNone(server_module.platform_picker())
        self.assertFalse(server_module.picker_available())
        with self.assertRaises(server_module.PickerUnavailable):
            server_module.pick_folder_dialog()

    def test_applescript_literal_escapes_quotes_and_slashes(self):
        self.assertEqual(
            server_module.applescript_literal('Zeg "hallo" \\ nu'),
            '"Zeg \\"hallo\\" \\\\ nu"',
        )

    def test_mac_folder_picker_uses_applescript(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = os.path.join(tmp, "Muziek")
            os.makedirs(chosen)
            log = os.path.join(tmp, "args.txt")
            fake = self.mac_picker(
                tmp,
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$@\" > '{log}'\n"
                f"echo '{chosen}/'\n",
            )
            self.assertTrue(server_module.picker_available())
            self.assertEqual(
                server_module.pick_folder_dialog(start=chosen), os.path.realpath(chosen)
            )
            with open(log) as fh:
                args = fh.read()
            self.assertIn("-e", args)
            self.assertIn("choose folder with prompt", args)
            self.assertIn("Choose a project folder", args)
            self.assertIn(f'default location (POSIX file "{chosen}")', args)

            # Annuleren in de Verkenner-dialoog: osascript stopt met -128.
            with open(fake, "w") as fh:
                fh.write(
                    "#!/bin/sh\n"
                    "echo 'execution error: User canceled. (-128)' >&2\n"
                    "exit 1\n"
                )
            self.assertIsNone(server_module.pick_folder_dialog())

            # Een echte AppleScript-fout mag niet als annulering wegvallen.
            with open(fake, "w") as fh:
                fh.write(
                    "#!/bin/sh\n"
                    "echo 'execution error: Kan het bestand niet vinden. (-1728)' >&2\n"
                    "exit 1\n"
                )
            with self.assertRaises(server_module.PickerError) as caught:
                server_module.pick_folder_dialog()
            self.assertIn("-1728", str(caught.exception))
            self.assertNotIsInstance(caught.exception, server_module.PickerUnavailable)

    def test_mac_file_picker_filters_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = os.path.join(tmp, "render.mp3")
            with open(chosen, "wb") as fh:
                fh.write(b"\xff\xfb\x90\xc0" + b"\x00" * 100)
            log = os.path.join(tmp, "args.txt")
            fake = self.mac_picker(
                tmp,
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$@\" > '{log}'\n"
                f"echo '{chosen}'\n",
            )
            self.assertEqual(server_module.pick_file_dialog(), os.path.realpath(chosen))
            with open(log) as fh:
                args = fh.read()
            self.assertIn("choose file with prompt", args)
            self.assertIn('of type {"wav", "mp3", "aiff", "flac", "m4a", "ogg"}', args)

            with open(fake, "w") as fh:
                fh.write(
                    "#!/bin/sh\n"
                    "echo 'execution error: User canceled. (-128)' >&2\n"
                    "exit 1\n"
                )
            self.assertIsNone(server_module.pick_file_dialog())

    def test_loopback_detection(self):
        self.assertTrue(server_module.is_loopback("127.0.0.1"))
        self.assertTrue(server_module.is_loopback("::1"))
        self.assertFalse(server_module.is_loopback("192.168.1.20"))
        self.assertFalse(server_module.is_loopback("geen-ip"))

    def test_browse_endpoint_lists_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "B"))
            os.makedirs(os.path.join(tmp, "a"))
            status, _, body = self.request("GET", "/api/browse?path=" + quote(tmp))
            self.assertEqual(status, 200, body)
            data = json.loads(body)
            self.assertEqual([entry["name"] for entry in data["entries"]], ["a", "B"])
            self.assertEqual(data["parent"], os.path.dirname(os.path.realpath(tmp)))
            self.assertIn("shortcuts", data)

            status, _, _ = self.request("GET", "/api/browse?path=" + quote(__file__))
            self.assertEqual(status, 400)

    def test_random_project_endpoint_returns_playable_and_excludes(self):
        self.configure_and_scan()
        project = self.get_json("/api/random")["project"]
        self.assertIsNotNone(project)
        self.assertTrue(project["preview_url"] or project["samples_total"])
        self.assertIsNone(
            self.get_json(f"/api/random?exclude={project['id']}")["project"]
        )

    def test_validation_and_unknown_routes(self):
        status, _, body = self.request("PUT", "/api/settings", {"roots": "oeps"})
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(body))

        status, _, _ = self.request("GET", "/api/does-not-exist")
        self.assertEqual(status, 404)
        status, _, _ = self.request("GET", "/api/projects/9999")
        self.assertEqual(status, 404)
        status, _, _ = self.request("POST", "/api/projects/9999/favorite", {})
        self.assertEqual(status, 404)

    def test_logic_project_is_listed_with_render_and_an_empty_timeline(self):
        bundle = os.path.join(self.root, "Techno", "Logic idee.logicx")
        os.makedirs(os.path.join(bundle, "Alternatives", "000"))
        with open(os.path.join(bundle, "Alternatives", "000", "ProjectData"), "wb") as fh:
            fh.write(b"\x23\x47\xc0\xab" + b"\x00" * 40)
        media = os.path.join(bundle, "Media", "Audio Files")
        os.makedirs(media)
        with open(os.path.join(media, "take.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 200)
        with open(os.path.join(self.root, "Techno", "Logic idee.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 800)
        self.configure_and_scan()

        data = self.get_json("/api/projects?q=Logic")
        item = next(entry for entry in data["items"] if entry["name"] == "Logic idee.logicx")
        self.assertEqual(item["kind"], "logic")
        self.assertTrue(item["preview_url"])

        status, _, body = self.request("GET", f"/api/projects/{item['id']}/player")
        self.assertEqual(status, 200, body)
        payload = json.loads(body)
        self.assertEqual(payload["audio_clips"], [])
        self.assertIn("No audio regions", payload["warnings"][0])

        status, headers, body = self.request("GET", item["preview_url"])
        self.assertEqual(status, 200)
        self.assertEqual(len(body), 804)
        self.assertIn("audio", headers["Content-Type"])

        listing = self.get_json(f"/api/projects/{item['id']}/bundle")
        self.assertEqual(listing["total"], 1)
        self.assertEqual(listing["files"][0]["name"], "Media/Audio Files/take.wav")
        status, headers, body = self.request("GET", listing["files"][0]["url"])
        self.assertEqual(status, 200)
        self.assertEqual(len(body), 204)
        self.assertIn("audio", headers["Content-Type"])

        flp = self.get_json("/api/projects?q=" + quote("API Track"))["items"][0]
        status, _, _ = self.request("GET", f"/api/projects/{flp['id']}/bundle")
        self.assertEqual(status, 404)


class LogicFolderAudioTests(unittest.TestCase):
    """Logic zet opnames vaak naast de bundel en bounces in Bounces/."""

    def test_bounces_and_side_audio_files_are_found_bounce_first(self):
        import server as srv
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "Nachtwerk")
            bundle = os.path.join(folder, "Nachtwerk.logicx")
            os.makedirs(os.path.join(bundle, "Media", "Audio Files"))
            os.makedirs(os.path.join(folder, "Audio Files"))
            os.makedirs(os.path.join(folder, "Bounces"))
            for path in (
                os.path.join(bundle, "Media", "Audio Files", "inside.wav"),
                os.path.join(folder, "Audio Files", "vocal take.wav"),
                os.path.join(folder, "Bounces", "Other song.wav"),
                os.path.join(folder, "Bounces", "Nachtwerk mix.wav"),
            ):
                with open(path, "wb") as fh:
                    fh.write(b"RIFF" + b"\x00" * 40)
            sources = srv.bundle_audio_sources(bundle)
            names = [os.path.relpath(path, folder) for path, _ in sources]
            kinds = [kind for _, kind in sources]
            self.assertEqual(names[0], os.path.join("Bounces", "Nachtwerk mix.wav"))
            self.assertEqual(kinds[:2], ["bounce", "bounce"])
            self.assertIn(os.path.join("Audio Files", "vocal take.wav"), names)
            self.assertIn(os.path.join("Nachtwerk.logicx", "Media", "Audio Files", "inside.wav"), names)
            roots = [os.path.realpath(r) for r in srv.bundle_audio_roots(bundle)]
            self.assertIn(os.path.realpath(os.path.join(folder, "Bounces")), roots)
            self.assertNotIn(os.path.realpath(tmp), roots)


class CleanupApiTests(unittest.TestCase):
    """Modus X via de API: analyseren, naar de prullenbak en terugzetten."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        self.folder = os.path.join(self.root, "Song")
        os.makedirs(self.folder)
        self.used = os.path.join(self.folder, "used.wav")
        self.unused = os.path.join(self.folder, "unused.wav")
        for path in (self.used, self.unused):
            with open(path, "wb") as fh:
                fh.write(b"RIFF" + b"\x00" * 200)
        blob = song_blob(
            title="Song",
            channels=[
                {"iid": 0, "name": "Gebruikt", "sample": self.used, "type_hint": "Audio Clip"},
                {"iid": 1, "name": "Ongebruikt", "sample": self.unused, "type_hint": "Audio Clip"},
            ],
            playlist=[{"position": 0, "length": 384, "channel": 0, "track": 0}],
        )
        with open(os.path.join(self.folder, "Song.flp"), "wb") as fh:
            fh.write(blob)
        self.db = os.path.join(self.tmp.name, "index.db")
        self.server = create_server("127.0.0.1", 0, self.db)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = None
        headers = {}
        if body is not None:
            payload = json.dumps(body).encode()
            headers = {"Content-Type": "application/json", "Content-Length": str(len(payload))}
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        status = response.status
        conn.close()
        return status, data

    def get_json(self, path):
        status, body = self.request("GET", path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def post_json(self, path, body, expect=200):
        status, data = self.request("POST", path, body)
        self.assertEqual(status, expect, data)
        return json.loads(data)

    def scan(self):
        status, body = self.request("PUT", "/api/settings", {
            "roots": [self.root], "sample_roots": [], "mappings": [],
        })
        self.assertEqual(status, 200, body)
        status, body = self.request("POST", "/api/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 20
        while time.time() < deadline:
            if not self.get_json("/api/state")["scan"]["running"]:
                return
            time.sleep(0.05)
        self.fail("scan kwam niet op gang")

    def analyze(self):
        self.post_json("/api/cleanup/scan", {}, expect=202)
        deadline = time.time() + 20
        while time.time() < deadline:
            data = self.get_json("/api/cleanup")
            if not data["running"]:
                return data
            time.sleep(0.05)
        self.fail("analyse kwam niet op gang")

    def test_analyze_play_trash_and_restore(self):
        self.scan()
        data = self.analyze()
        self.assertEqual(data["summary"]["count"], 1)
        self.assertEqual([item["name"] for item in data["items"]], ["unused.wav"])
        self.assertEqual(data["trash"], [])
        item = data["items"][0]

        # Een gemanipuleerde selectie verplaatst niets.
        status, body = self.request("POST", "/api/cleanup/trash", {
            "items": [{"project_id": item["project_id"], "channel": 99, "path": item["path"]}],
        })
        self.assertEqual(status, 400, body)
        self.assertTrue(os.path.exists(self.unused))

        result = self.post_json("/api/cleanup/trash", {"items": [{
            "project_id": item["project_id"],
            "channel": item["channel"],
            "path": item["path"],
        }]})
        self.assertEqual(result["moved"], 1)
        self.assertFalse(os.path.exists(self.unused))
        self.assertTrue(os.path.exists(self.used))
        batch = result["batch"]
        entry = result["trash"][0]["items"][0]
        self.assertEqual(entry["original"], os.path.realpath(self.unused))

        # De prullenbak speelt het bestand af, zodat je het kunt beluisteren.
        status, body = self.request("GET", f"/api/trash/{batch}/{entry['id']}")
        self.assertEqual(status, 200, body)
        self.assertTrue(body.startswith(b"RIFF"))
        status, _ = self.request("GET", f"/api/trash/{batch}/99")
        self.assertEqual(status, 404)
        status, _ = self.request("GET", f"/api/trash/../index.db/1")
        self.assertEqual(status, 404)

        restored = self.post_json("/api/cleanup/restore", {"batch": batch})
        self.assertEqual(restored["restored"], 1)
        self.assertEqual(restored["trash"], [])
        self.assertTrue(os.path.exists(self.unused))

    def test_purge_removes_the_trashed_file(self):
        self.scan()
        item = self.analyze()["items"][0]
        result = self.post_json("/api/cleanup/trash", {"items": [{
            "project_id": item["project_id"],
            "channel": item["channel"],
            "path": item["path"],
        }]})
        purge = self.post_json("/api/cleanup/purge", {"batch": result["batch"]})
        self.assertEqual(purge["removed"], 1)
        self.assertEqual(purge["trash"], [])
        self.assertFalse(os.path.exists(self.unused))
        status, _ = self.request("GET", f"/api/trash/{result['batch']}/1")
        self.assertEqual(status, 404)


class PlayerApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(self.root)
        self.db = os.path.join(self.tmp.name, "index.db")

        with wave.open(os.path.join(self.root, "kick.wav"), "wb") as fh:
            fh.setnchannels(1)
            fh.setsampwidth(2)
            fh.setframerate(22050)
            fh.writeframes(b"\x00\x00" * 2205)

        blob = song_blob(
            title="Speelbaar",
            tempo=128.0,
            channels=[
                {"iid": 0, "sample": "kick.wav", "generator": "Sampler", "root": 60, "insert": 2},
                {"iid": 1, "generator": "Serum", "type_hint": "VST2"},
                {"iid": 2, "sample": "kwijt.wav", "type_hint": "Audio Clip"},
            ],
            mixer=[
                {"index": 0, "volume": 6400, "effects": ((9, "Fruity Limiter"),)},
                {"index": 1},
                {"index": 2, "volume": 6400, "pan": -3200,
                 "effects": ((0, "Fruity Limiter"), (2, "Fruity Parametric EQ 2"))},
            ],
            patterns=[
                {"id": 1, "name": "Beat", "notes": [(0, 60, 48, 0, 100, 64), (48, 64, 24, 0, 90, 32)]},
                {"id": 2, "name": "Fill", "notes": [(0, 72, 96, 0, 110, 64)]},
            ],
            playlist=[
                {"position": 0, "length": 384, "pattern": 1, "track": 0},
                {"position": 384, "length": 192, "pattern": 2, "track": 1},
            ],
        )
        with open(os.path.join(self.root, "Speelbaar.flp"), "wb") as fh:
            fh.write(blob)
        with open(os.path.join(self.root, "Kapot.flp"), "wb") as fh:
            fh.write(b"geen flp")

        audio_clip_blob = song_blob(
            title="Audio-arrangement",
            tempo=90.0,
            version="21.2.3.3586",
            channels=[
                {"iid": 0, "sample": "kick.wav", "type_hint": "Audio Clip"},
            ],
            playlist=[
                {"position": 0, "length": 960, "channel": 0, "track": 0,
                 "trim": (10.0, 110.0)},
            ],
        )
        with open(os.path.join(self.root, "Clips.flp"), "wb") as fh:
            fh.write(audio_clip_blob)

        self.server = create_server("127.0.0.1", 0, self.db)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = None
        request_headers = dict(headers or {})
        if body is not None:
            payload = json.dumps(body).encode()
            request_headers["Content-Type"] = "application/json"
            request_headers["Content-Length"] = str(len(payload))
        conn.request(method, path, body=payload, headers=request_headers)
        response = conn.getresponse()
        outcome = (response.status, dict(response.getheaders()), response.read())
        conn.close()
        return outcome

    def get_json(self, path):
        status, headers, body = self.request("GET", path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def scan(self):
        status, _, body = self.request("PUT", "/api/settings", {"roots": [self.root]})
        self.assertEqual(status, 200, body)
        status, _, body = self.request("POST", "/api/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 15
        while time.time() < deadline:
            state = self.get_json("/api/state")
            if not state["scan"]["running"]:
                self.assertIsNone(state["scan"]["error"])
                return self.get_json("/api/projects?dedupe=0")
            time.sleep(0.05)
        self.fail("scan finished niet op tijd")

    def project_id(self, name):
        items = self.scan()["items"]
        match = next(item for item in items if item["name"] == name)
        return match["id"]

    def test_player_payload(self):
        project_id = self.project_id("Speelbaar.flp")
        data = self.get_json(f"/api/projects/{project_id}/player")
        self.assertEqual(data["mode"], "arrangement")
        self.assertEqual(data["bpm"], 128.0)
        self.assertEqual(data["ppq"], 96)
        self.assertGreater(data["duration"], 4)
        self.assertEqual(data["stats"]["patterns"], 2)
        self.assertEqual(data["stats"]["notes"], 3)
        self.assertEqual(data["stats"]["playable"], 1)
        self.assertEqual(len(data["clips"]), 2)
        self.assertEqual([clip["pattern"] for clip in data["clips"]], [1, 2])

        channels = {channel["iid"]: channel for channel in data["channels"]}
        self.assertEqual(channels[0]["status"], "ok")
        self.assertTrue(
            channels[0]["audio_url"].startswith(f"/api/projects/{project_id}/sample/0?v="),
            channels[0]["audio_url"],
        )
        self.assertEqual(channels[1]["kind"], "generator")
        self.assertIsNone(channels[1]["audio_url"])
        self.assertEqual(channels[2]["kind"], "audio_clip")
        self.assertEqual(channels[2]["status"], "missing")
        self.assertTrue(data["warnings"])
        self.assertTrue(any("silent" in text for text in data["warnings"]))

    def test_player_payload_carries_the_mixer(self):
        project_id = self.project_id("Speelbaar.flp")
        data = self.get_json(f"/api/projects/{project_id}/player")
        mixer = data["mixer"]
        self.assertTrue(mixer["routed"])
        self.assertEqual(mixer["master"]["db"], -6.0)
        self.assertEqual(
            [effect["name"] for effect in mixer["master"]["effects"]],
            ["Fruity Limiter"],
        )
        self.assertEqual(data["master_gain"], 0.5)

        row = next(row for row in mixer["inserts"] if row["index"] == 2)
        self.assertEqual(row["db"], -6.0)
        self.assertEqual(row["pan"], -0.5)
        self.assertEqual(
            [effect["name"] for effect in row["effects"]],
            ["Fruity Limiter", "Fruity Parametric EQ 2"],
        )
        # Keuzes voor het kanaal → insert: alleen de inserts die iets bijzonders
        # hebben, zonder de limiet van de zichtbare lijst.
        self.assertEqual(
            [choice["index"] for choice in mixer["choices"]], [2]
        )
        self.assertEqual(mixer["choices"][0]["db"], -6.0)
        self.assertEqual(mixer["choices"][0]["pan"], -0.5)

        channels = {channel["iid"]: channel for channel in data["channels"]}
        self.assertEqual(channels[0]["insert"], 2)
        # Het kanaal erft de fader van zijn insert; kanalen zonder insert niet.
        self.assertAlmostEqual(channels[0]["gain"], 0.5, places=3)
        self.assertAlmostEqual(channels[0]["pan"], -0.5, places=3)
        self.assertAlmostEqual(channels[1]["gain"], 1.0, places=3)

    def test_player_payload_for_audio_clip_arrangement(self):
        project_id = self.project_id("Clips.flp")
        data = self.get_json(f"/api/projects/{project_id}/player")
        self.assertEqual(data["mode"], "arrangement")
        self.assertEqual(data["stats"]["patterns"], 0)
        self.assertEqual(len(data["clips"]), 0)
        self.assertEqual(len(data["audio_clips"]), 1)
        self.assertEqual(data["audio_clips"][0]["channel"], 0)
        self.assertEqual(data["audio_clips"][0]["len"], 960)
        # FL's trim (startpunt in de opname) gaat mee naar de speler.
        self.assertEqual(data["audio_clips"][0]["start"], 0.01)
        self.assertFalse(
            any("cannot be played" in text for text in data["warnings"]), data["warnings"]
        )

    def test_sample_streaming_with_range(self):
        project_id = self.project_id("Speelbaar.flp")
        url = f"/api/projects/{project_id}/sample/0"
        status, headers, body = self.request("GET", url)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "audio/x-wav")
        self.assertGreater(len(body), 1000)
        self.assertEqual(headers["Accept-Ranges"], "bytes")

        status, headers, body = self.request("GET", url, headers={"Range": "bytes=0-99"})
        self.assertEqual(status, 206)
        self.assertEqual(len(body), 100)
        self.assertTrue(headers["Content-Range"].startswith("bytes 0-99/"))

    def test_player_errors(self):
        project_id = self.project_id("Speelbaar.flp")
        status, _, _ = self.request("GET", f"/api/projects/{project_id}/sample/1")
        self.assertEqual(status, 404)

        status, _, _ = self.request("GET", "/api/projects/9999/player")
        self.assertEqual(status, 404)

        broken_id = self.project_id("Kapot.flp")
        status, _, body = self.request("GET", f"/api/projects/{broken_id}/player")
        self.assertEqual(status, 422)
        self.assertIn("read error", json.loads(body)["error"])

    def test_unexpected_failure_still_answers(self):
        """Een onverwachte fout hoort een antwoord te zijn, geen dode verbinding.

        Zonder vangnet sluit de handler de socket en ziet de UI een netwerkfout:
        dan lijkt de app gestopt terwijl hij gewoon draait, en de echte fout is
        nergens te vinden.
        """
        project_id = self.project_id("Speelbaar.flp")
        with mock.patch.object(
            server_module.player, "build_payload", side_effect=RuntimeError("cache kapot")
        ):
            with contextlib.redirect_stderr(io.StringIO()) as captured:
                status, _, body = self.request(
                    "GET", f"/api/projects/{project_id}/player"
                )
        self.assertEqual(status, 500, body)
        error = json.loads(body)["error"]
        self.assertIn("RuntimeError", error)
        self.assertIn("cache kapot", error)
        self.assertIn("RuntimeError", captured.getvalue(), "de fout hoort ook in het log")


class AudioApiTests(unittest.TestCase):
    def setUp(self):
        from tests.test_audio import write_mp3, write_wav

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(os.path.join(self.root, "Renders"))
        self.db = os.path.join(self.tmp.name, "index.db")
        with open(os.path.join(self.root, "Track.flp"), "wb") as fh:
            fh.write(project_blob(title="Zonder render", tempo=120.0))
        self.render = os.path.join(self.root, "Renders", "Losse render.mp3")
        write_mp3(self.render, frames=300)
        self.long = os.path.join(self.root, "Renders", "Lang nummer.wav")
        write_wav(self.long, 95)
        self.short = os.path.join(self.root, "Renders", "Kort.wav")
        write_wav(self.short, 2)

        self.server = create_server("127.0.0.1", 0, self.db)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.configure_and_scan()

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = None
        request_headers = dict(headers or {})
        if body is not None:
            payload = json.dumps(body).encode()
            request_headers["Content-Type"] = "application/json"
            request_headers["Content-Length"] = str(len(payload))
        conn.request(method, path, body=payload, headers=request_headers)
        response = conn.getresponse()
        outcome = (response.status, dict(response.getheaders()), response.read())
        conn.close()
        return outcome

    def get_json(self, path):
        status, headers, body = self.request("GET", path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def configure_and_scan(self):
        status, _, body = self.request("PUT", "/api/settings", {"roots": [self.root]})
        self.assertEqual(status, 200, body)
        status, _, body = self.request("POST", "/api/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 15
        while time.time() < deadline:
            if not self.get_json("/api/state")["scan"]["running"]:
                return
            time.sleep(0.05)
        self.fail("scan finished niet op tijd")

    def project(self):
        return self.get_json("/api/projects?q=Zonder")["items"][0]

    def test_render_can_be_linked_played_and_removed(self):
        project = self.project()
        self.assertIsNone(project["preview_url"])

        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/render", {"path": self.render}
        )
        self.assertEqual(status, 200, body)
        linked = json.loads(body)
        self.assertEqual(linked["linked_render"], self.render)
        self.assertEqual(linked["render_name"], "Losse render.mp3")
        self.assertTrue(linked["preview_url"])

        status, headers, body = self.request("GET", linked["preview_url"])
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "audio/mpeg")
        with open(self.render, "rb") as fh:
            self.assertEqual(body, fh.read())

        # De lijst en de details weten meteen van de koppeling.
        item = self.get_json("/api/projects?q=Zonder")["items"][0]
        self.assertTrue(item["preview_url"])
        self.assertEqual(item["render_name"], "Losse render.mp3")

        # Alleen bestaande audiobestanden mogen eraan.
        for bad in ("/bestaat/niet.mp3", os.path.join(self.root, "Track.flp")):
            status, _, _ = self.request(
                "POST", f"/api/projects/{project['id']}/render", {"path": bad}
            )
            self.assertEqual(status, 400, bad)

        status, _, body = self.request(
            "POST", f"/api/projects/{project['id']}/render", {"path": None}
        )
        self.assertEqual(status, 200, body)
        cleared = json.loads(body)
        self.assertIsNone(cleared["linked_render"])
        self.assertIsNone(cleared["preview_url"])
        status, _, _ = self.request("GET", f"/api/audio/{project['id']}")
        self.assertEqual(status, 404)

    def test_audio_scan_and_length_filter(self):
        status, _, body = self.request("POST", "/api/audio/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 20
        state = None
        while time.time() < deadline:
            state = self.get_json("/api/state")
            if not state["scan"]["running"]:
                break
            time.sleep(0.05)
        self.assertFalse(state["scan"]["running"], state["scan"])
        self.assertEqual(state["scan"]["kind"], "audio")
        self.assertIsNone(state["scan"]["error"])
        self.assertEqual(state["audio"]["total"], 3)
        self.assertEqual(state["audio"]["known"], 3)

        data = self.get_json("/api/audio-files?min_duration=90")
        self.assertEqual([item["name"] for item in data["items"]], ["Lang nummer.wav"])
        self.assertAlmostEqual(data["items"][0]["duration"], 95, places=1)
        self.assertEqual(data["summary"]["shorter"], 2)

        item = data["items"][0]
        self.assertTrue(item["url"].startswith("/api/audio-files/"))
        status, headers, body = self.request("GET", item["url"], headers={"Range": "bytes=0-99"})
        self.assertEqual(status, 206)
        self.assertEqual(len(body), 100)
        self.assertIn("audio", headers["Content-Type"])

        everything = self.get_json("/api/audio-files?min_duration=0")
        self.assertEqual(everything["total"], 3)
        self.assertEqual(everything["items"][0]["name"], "Lang nummer.wav")

        status, _, _ = self.request("GET", "/api/audio-files?min_duration=abc")
        self.assertEqual(status, 200)


class WrappedOggTests(unittest.TestCase):
    def _page(self, serial: int, sequence: int, payload: bytes, page_type: int = 0, granule: int = 0) -> bytes:
        segments = [255] * (len(payload) // 255) + [len(payload) % 255]
        page = bytearray(
            b"OggS" + bytes([0, page_type]) + granule.to_bytes(8, "little")
            + serial.to_bytes(4, "little") + sequence.to_bytes(4, "little")
            + b"\x00\x00\x00\x00" + bytes([len(segments)]) + bytes(segments) + payload
        )
        page[22:26] = server_module._ogg_crc(bytes(page)).to_bytes(4, "little")
        return bytes(page)

    def test_unwraps_ogg_with_zero_serial(self):
        stream = (
            self._page(0, 0, b"\x01vorbis" + b"\x00" * 23, page_type=2)
            + self._page(0, 1, b"x" * 300, page_type=4, granule=1024)
        )
        riff = (
            b"RIFF" + (len(stream) + 77).to_bytes(4, "little") + b"WAVE"
            + b"fmt " + (16).to_bytes(4, "little")
            + (server_module.WAV_OGG_TAG).to_bytes(2, "little") + (1).to_bytes(2, "little")
            + (44100).to_bytes(4, "little") + (88200).to_bytes(4, "little")
            + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
            + b"data" + len(stream).to_bytes(4, "little") + stream + b"trailing junk"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "wrapped.wav")
            with open(path, "wb") as fh:
                fh.write(riff)
            payload = server_module.ogg_payload(path)
        self.assertIsNotNone(payload)
        self.assertEqual(payload[:4], b"OggS")
        self.assertEqual(len(payload), len(stream))
        self.assertNotEqual(int.from_bytes(payload[14:18], "little"), 0)
        segments = payload[26]
        total = 27 + segments + sum(payload[27:27 + segments])
        page = bytearray(payload[:total])
        stored = int.from_bytes(page[22:26], "little")
        page[22:26] = b"\x00" * 4
        self.assertEqual(stored, server_module._ogg_crc(bytes(page)))

    def test_regular_wav_is_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plain.wav")
            with wave.open(path, "wb") as fh:
                fh.setnchannels(1)
                fh.setsampwidth(2)
                fh.setframerate(22050)
                fh.writeframes(b"\x00\x00" * 100)
            self.assertIsNone(server_module.ogg_payload(path))


class DeliveryApiTests(unittest.TestCase):
    """Contactkaarten en de zip van een project over HTTP."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        self.samples = os.path.join(self.tmp.name, "Samples")
        self.export = os.path.join(self.tmp.name, "export")
        os.makedirs(os.path.join(self.root, "Techno"))
        os.makedirs(self.samples)
        os.makedirs(self.export)
        self.db = os.path.join(self.tmp.name, "index.db")
        for name in ("kick.wav", "snare.wav"):
            with open(os.path.join(self.samples, name), "wb") as fh:
                fh.write(b"RIFF" + name.encode() + b"\x00" * 64)
        blob = project_blob(
            title="Send Track",
            tempo=128.0,
            samples=(r"D:\Samples\kick.wav", r"D:\Samples\snare.wav"),
        )
        with open(os.path.join(self.root, "Techno", "Send Track.flp"), "wb") as fh:
            fh.write(blob)
        with open(os.path.join(self.root, "Techno", "Send Track.mp3"), "wb") as fh:
            fh.write(b"ID3" + b"\x00" * 128)

        self.server = create_server("127.0.0.1", 0, self.db)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.configure_and_scan()

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = None
        request_headers = dict(headers or {})
        if body is not None:
            payload = json.dumps(body).encode()
            request_headers["Content-Type"] = "application/json"
            request_headers["Content-Length"] = str(len(payload))
        conn.request(method, path, body=payload, headers=request_headers)
        response = conn.getresponse()
        outcome = (response.status, dict(response.getheaders()), response.read())
        conn.close()
        return outcome

    def get_json(self, path):
        status, headers, body = self.request("GET", path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def configure_and_scan(self):
        status, _, body = self.request("PUT", "/api/settings", {
            "roots": [self.root],
            "sample_roots": [],
            "mappings": [{"from": r"D:\Samples", "to": self.samples}],
        })
        self.assertEqual(status, 200, body)
        status, _, body = self.request("POST", "/api/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 15
        while time.time() < deadline:
            if not self.get_json("/api/state")["scan"]["running"]:
                return
            time.sleep(0.05)
        self.fail("scan finished niet op tijd")

    def project_id(self):
        return self.get_json("/api/projects")["items"][0]["id"]

    def set_export_dir(self, folder):
        status, _, body = self.request("PUT", "/api/settings", {"export_dir": folder})
        self.assertEqual(status, 200, body)
        return json.loads(body)["export_dir"]

    def add_card(self, **fields):
        payload = {"name": "Jan de Vries", "role": "Mixer", "email": "jan@studio.nl",
                   "phone": "+31 6 1234", "org": "Studio Zuid", "note": "Doet de master"}
        payload.update(fields)
        status, _, body = self.request("POST", "/api/contacts", payload)
        self.assertEqual(status, 201, body)
        return json.loads(body)

    # -- contactkaarten ----------------------------------------------------
    def test_a_card_goes_in_changes_and_out_again(self):
        card = self.add_card()
        self.assertEqual([item["name"] for item in self.get_json("/api/contacts")["contacts"]],
                         ["Jan de Vries"])
        status, _, body = self.request("PATCH", f"/api/contacts/{card['id']}",
                                       {"phone": "+31 6 9999"})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["phone"], "+31 6 9999")
        self.assertEqual(json.loads(body)["email"], "jan@studio.nl")
        status, _, body = self.request("DELETE", f"/api/contacts/{card['id']}")
        self.assertEqual(status, 200, body)
        self.assertEqual(self.get_json("/api/contacts")["contacts"], [])

    def test_a_card_without_a_name_or_with_a_wrong_email_is_a_400(self):
        status, _, body = self.request("POST", "/api/contacts", {"role": "Mixer"})
        self.assertEqual(status, 400, body)
        status, _, body = self.request("POST", "/api/contacts",
                                       {"name": "Puma", "email": "geen-apenstaart"})
        self.assertEqual(status, 400, body)
        self.assertIn("email", json.loads(body)["error"])

    def test_a_card_that_is_not_there_is_a_404(self):
        for method, path in (("PATCH", "/api/contacts/999"), ("DELETE", "/api/contacts/999"),
                             ("GET", "/api/contacts/999/vcf")):
            status, _, body = self.request(method, path, {} if method != "GET" else None)
            self.assertEqual(status, 404, body)

    def test_one_card_downloads_as_a_vcf_for_the_phone(self):
        card = self.add_card()
        status, headers, body = self.request("GET", f"/api/contacts/{card['id']}/vcf")
        text = body.decode("utf-8")

        self.assertEqual(status, 200, body)
        self.assertTrue(headers["Content-Type"].startswith("text/vcard"))
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertIn("Jan de Vries.vcf", headers["Content-Disposition"])
        self.assertIn("BEGIN:VCARD", text)
        self.assertIn("FN:Jan de Vries", text)
        self.assertIn("TEL;TYPE=CELL:+31 6 1234", text)

    def test_all_the_cards_come_as_one_file(self):
        self.add_card()
        self.add_card(name="Puma", email="puma@example.com")
        status, headers, body = self.request("GET", "/api/contacts/vcf")

        self.assertEqual(status, 200, body)
        self.assertIn("dawscanner-contacts.vcf", headers["Content-Disposition"])
        self.assertEqual(body.decode("utf-8").count("BEGIN:VCARD"), 2)

    def test_an_empty_card_list_still_downloads_a_file(self):
        status, _, body = self.request("GET", "/api/contacts/vcf")
        self.assertEqual(status, 200, body)
        self.assertEqual(body, b"")

    # -- zip van een project -----------------------------------------------
    def test_the_export_folder_shows_up_in_the_state(self):
        self.assertEqual(self.get_json("/api/state")["export_dir"], "")
        self.assertEqual(self.set_export_dir(self.export), self.export)
        self.assertEqual(self.get_json("/api/state")["export_dir"], self.export)

    def test_the_sender_email_shows_up_in_the_state(self):
        self.assertEqual(self.get_json("/api/state")["send_email"], "")
        status, _, body = self.request("PUT", "/api/settings", {"send_email": "me@example.com"})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["send_email"], "me@example.com")
        self.assertEqual(self.get_json("/api/state")["send_email"], "me@example.com")

    def test_export_writes_a_zip_with_the_ticked_parts(self):
        self.set_export_dir(self.export)
        status, _, body = self.request("POST", f"/api/projects/{self.project_id()}/export",
                                       {"contents": ["project", "render"]})
        result = json.loads(body)

        self.assertEqual(status, 200, body)
        self.assertEqual(result["dir"], self.export)
        self.assertEqual(result["name"], "Send Track.zip")
        self.assertEqual(result["skipped"], [])
        self.assertTrue(os.path.isfile(os.path.join(self.export, "Send Track.zip")))
        with zipfile.ZipFile(result["path"]) as archive:
            self.assertEqual(sorted(archive.namelist()),
                             ["Send Track.flp", "Send Track.mp3", "dawscanner-share.json"])
            self.assertGreater(archive.getinfo("Send Track.flp").file_size, 0)

    def test_export_can_include_the_samples(self):
        self.set_export_dir(self.export)
        status, _, body = self.request("POST", f"/api/projects/{self.project_id()}/export",
                                       {"contents": ["project", "samples"]})
        self.assertEqual(status, 200, body)
        with zipfile.ZipFile(json.loads(body)["path"]) as archive:
            self.assertEqual(sorted(archive.namelist()),
                             ["Samples/kick.wav", "Samples/snare.wav", "Send Track.flp", "dawscanner-share.json"])

    def test_export_without_an_export_folder_is_refused(self):
        status, _, body = self.request("POST", f"/api/projects/{self.project_id()}/export",
                                       {"contents": ["project"]})
        self.assertEqual(status, 400, body)
        self.assertIn("export folder", json.loads(body)["error"])
        self.assertEqual(os.listdir(self.export), [])

    def test_export_of_no_parts_at_all_is_refused(self):
        self.set_export_dir(self.export)
        status, _, body = self.request("POST", f"/api/projects/{self.project_id()}/export",
                                       {"contents": []})
        self.assertEqual(status, 400, body)
        self.assertEqual(os.listdir(self.export), [])

    def test_export_for_a_project_that_is_not_there(self):
        self.set_export_dir(self.export)
        status, _, body = self.request("POST", "/api/projects/999999/export",
                                       {"contents": ["project"]})
        self.assertEqual(status, 404, body)

    def test_export_from_another_site_is_refused(self):
        self.set_export_dir(self.export)
        status, _, body = self.request(
            "POST", f"/api/projects/{self.project_id()}/export",
            {"contents": ["project"]}, headers={"Origin": "https://ergens-anders.example"},
        )
        self.assertEqual(status, 403, body)
        self.assertEqual(os.listdir(self.export), [])

    def test_a_finished_zip_can_be_shown_in_the_file_manager(self):
        self.set_export_dir(self.export)
        status, _, body = self.request("POST", f"/api/projects/{self.project_id()}/export",
                                       {"contents": ["project"]})
        self.assertEqual(status, 200, body)
        path = json.loads(body)["path"]
        with mock.patch.object(server_module, "reveal_file") as shown:
            status, _, body = self.request("POST", "/api/export/reveal", {"path": path})
        self.assertEqual(status, 200, body)
        shown.assert_called_once_with(os.path.realpath(path))
        # Alleen een zip direct in de exportmap; geen willekeurig pad.
        for bad in (os.path.join(self.tmp.name, "elders.zip"),
                    os.path.join(self.export, "not-a-zip.txt"), ""):
            status, _, body = self.request("POST", "/api/export/reveal", {"path": bad})
            self.assertEqual(status, 400, body)


class WindowFallbackTests(unittest.TestCase):
    """Het venster is de mooiere vorm; de app hoort zonder door te draaien."""

    def test_a_webview_that_breaks_does_not_take_the_app_down(self):
        # Bijvoorbeeld: WebView2 dat niet start of pythonnet dat zijn .NET niet
        # vindt. Vroeger kwam die fout naar buiten en stopte de app.
        with mock.patch.object(server_module.window, "show", side_effect=RuntimeError("no .NET")):
            self.assertFalse(server_module.show_window("http://127.0.0.1:8765/"))

    def test_a_missing_webview_is_a_fallback_too(self):
        failure = server_module.window.WindowUnavailable("pywebview is not installed")
        with mock.patch.object(server_module.window, "show", side_effect=failure):
            self.assertFalse(server_module.show_window("http://127.0.0.1:8765/"))

    def test_a_window_that_opens_is_reported_as_such(self):
        with mock.patch.object(server_module.window, "show", return_value=None):
            self.assertTrue(server_module.show_window("http://127.0.0.1:8765/"))


class WebView2OfferTests(unittest.TestCase):
    """WebView2 mag de app zelf installeren, maar alleen als dat de reden is."""

    def test_elsewhere_the_reason_stays_untouched(self):
        with mock.patch.object(server_module.webview2, "available", return_value=False):
            self.assertEqual(server_module.offer_webview2("no window"), "no window")

    def test_a_present_webview2_is_not_installed_again(self):
        with mock.patch.object(server_module.webview2, "available", return_value=True), \
                mock.patch.object(server_module.window, "webview2_build",
                                  return_value="120.0.1.0"), \
                mock.patch.object(server_module, "install_webview2") as install:
            self.assertEqual(server_module.offer_webview2("too old"), "too old")
        self.assertFalse(install.called, "een oude versie installeer je niet opnieuw")

    def test_a_missing_webview2_is_installed_and_the_reason_rechecked(self):
        with mock.patch.object(server_module.webview2, "available", return_value=True), \
                mock.patch.object(server_module.window, "webview2_build", return_value=None), \
                mock.patch.object(server_module, "install_webview2",
                                  return_value=(True, "WebView2 120 is installed")) as install, \
                mock.patch.object(server_module.window, "problem", return_value=None):
            self.assertIsNone(server_module.offer_webview2("not installed"))
        self.assertTrue(install.called)

    def test_a_failed_install_becomes_part_of_the_reason(self):
        with mock.patch.object(server_module.webview2, "available", return_value=True), \
                mock.patch.object(server_module.window, "webview2_build", return_value=None), \
                mock.patch.object(server_module, "install_webview2",
                                  return_value=(False, "downloading the installer failed: no internet")):
            reason = server_module.offer_webview2("Microsoft Edge WebView2 is not installed")
        self.assertIn("no internet", reason)

    def test_a_package_asks_first_and_a_no_changes_nothing(self):
        with mock.patch.object(server_module.resources, "is_frozen", return_value=True), \
                mock.patch.object(server_module.window, "ask", return_value=False) as ask, \
                mock.patch.object(server_module.webview2, "install") as install:
            self.assertEqual(server_module.install_webview2(), (False, ""))
        self.assertTrue(ask.called, "iets installeren hoort een vraag te zijn")
        self.assertFalse(install.called)

    def test_a_yes_runs_the_installer_and_returns_its_detail(self):
        result = {"ok": True, "detail": "WebView2 120 is installed", "sha256": "abc",
                  "path": "/tmp/setup.exe"}
        with mock.patch.object(server_module.resources, "is_frozen", return_value=True), \
                mock.patch.object(server_module.window, "ask", return_value=True), \
                mock.patch.object(server_module.webview2, "install", return_value=result):
            self.assertEqual(server_module.install_webview2(),
                             (True, "WebView2 120 is installed"))

    def test_from_the_folder_it_only_points_at_microsoft(self):
        with mock.patch.object(server_module.resources, "is_frozen", return_value=False), \
                mock.patch.object(server_module.window, "ask") as ask:
            self.assertEqual(server_module.install_webview2(), (False, ""))
        self.assertFalse(ask.called, "zonder venster valt er niets te vragen")


class WindowReportTests(unittest.TestCase):
    """Als er geen venster komt, moet het rapport genoeg zeggen om het te maken."""

    def test_the_report_names_the_reason_the_machine_and_the_traceback(self):
        details = {"platform": "win32", "engine": "mshtml", "webview2": None}
        text = server_module.window_report(
            "the window did not start", details, RuntimeError("no .NET")
        )
        self.assertIn(server_module.WINDOW_FAILURE, text)
        self.assertIn("reason: the window did not start", text)
        self.assertIn("engine: mshtml", text)
        self.assertIn("webview2: (none)", text)
        self.assertIn("RuntimeError: no .NET", text)
        self.assertIn("did not open a browser tab", text)
        self.assertIn("Send this whole block", text)

    def test_the_report_uses_live_diagnostics_when_none_are_given(self):
        text = server_module.window_report("the window did not start")
        self.assertIn("platform: ", text)
        self.assertIn("pywebview: ", text)

    def test_a_package_both_shows_and_logs_the_failure(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(server_module, "log_file",
                                  return_value=os.path.join(tmp, "app.log")), \
                mock.patch.object(server_module.window, "alert") as alert, \
                mock.patch.object(server_module.resources, "is_frozen", return_value=True), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            path = server_module.report_window_failure("the window did not start")
        self.assertTrue(alert.called, "een venster-app hoort de fout ook te tonen")
        self.assertEqual(path, os.path.join(tmp, "app.log"))
        self.assertIn(server_module.WINDOW_FAILURE, err.getvalue())

    def test_a_failed_window_keeps_its_error_for_the_report(self):
        with mock.patch.object(server_module.window, "show",
                               side_effect=RuntimeError("no .NET")):
            self.assertFalse(server_module.show_window("http://127.0.0.1:8765/"))
        self.assertIsInstance(server_module.window_error(), RuntimeError)


class WindowedLogTests(unittest.TestCase):
    def test_a_window_app_without_a_console_still_gets_streams(self):
        """Op Windows is er geen console: zonder dit stopt elke print de app."""
        saved = (os.dup(1), os.dup(2))
        self.addCleanup(lambda: [os.close(fd) for fd in saved])
        self.addCleanup(lambda: [os.dup2(fd, number) for number, fd in zip((1, 2), saved)])

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "DAWScanner.log")
            with mock.patch.object(server_module.sys, "frozen", True, create=True), \
                 mock.patch.object(server_module.sys, "stdout", None), \
                 mock.patch.object(server_module.sys, "stderr", None):
                self.assertEqual(server_module.keep_output(path), path)
                self.assertIsNotNone(server_module.sys.stdout)
                self.assertIsNotNone(server_module.sys.stderr)
                print("hallo uit een venster-app")
                server_module.sys.stdout.flush()

            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()

        self.assertIn("DAWScanner started", text)
        self.assertIn("hallo uit een venster-app", text)



class LogicPlayerApiTests(unittest.TestCase):
    """Een Logic-project speelt in de projectspeler zoals een FLP: regio's op de tijdlijn."""

    def setUp(self):
        CleanupApiTests.setUp(self)
        import wave
        from tests.logic_builder import project_data, write_project

        folder = os.path.join(self.root, "Logicsong")
        os.makedirs(os.path.join(folder, "Audio Files"))
        self.beat = os.path.join(folder, "Audio Files", "beat.wav")
        with wave.open(self.beat, "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100); w.writeframes(b"\x00" * 4000)
        data = project_data(
            files=[(10, "beat.wav", "Audio Files", 44100, 2), (20, "gone.wav", "Audio Files", 44100, 1)],
            regions=[(10, 1, 0, 88200, "beat.1"), (20, 1, 0, 44100, "gone.1")],
            placements=[(34560, 1, 10, 1), (34560 + 3840, 2, 20, 1)],
            bpm=120.0,
        )
        write_project(folder, "Logicsong", data, {"BeatsPerMinute": 120, "NumberOfTracks": 2})

    _stop = CleanupApiTests._stop
    request = CleanupApiTests.request
    get_json = CleanupApiTests.get_json
    scan = CleanupApiTests.scan

    def test_logic_regions_play_in_the_project_player(self):
        self.scan()
        items = self.get_json("/api/projects?q=Logicsong")["items"]
        logic = next(item for item in items if item["kind"] == "logic")
        payload = self.get_json(f"/api/projects/{logic['id']}/player")
        self.assertEqual(payload["mode"], "arrangement")
        self.assertEqual(payload["bpm"], 120.0)
        clips = payload["audio_clips"]
        self.assertEqual([(c["pos"], c["track"]) for c in clips], [(0, 1), (3840, 2)])
        self.assertEqual(clips[0]["len"], 2 * 960 * 2)  # 2 seconden op 120 BPM = 4 kwarten
        channels = {c["sample"]: c for c in payload["channels"]}
        self.assertEqual(channels["gone.wav"]["status"], "missing")
        self.assertIsNone(channels["gone.wav"]["audio_url"])
        url = channels["beat.wav"]["audio_url"]
        status, body = self.request("GET", url)
        self.assertEqual(status, 200)
        with open(self.beat, "rb") as fh:
            self.assertEqual(body, fh.read())
        self.assertTrue(any("not found" in w for w in payload["warnings"]))


if __name__ == "__main__":
    unittest.main()


class CrossSiteTests(unittest.TestCase):
    """Een andere website mag niets veranderen in DAWScanner.

    De server draait op een vaste poort. Zonder deze controles kon elke pagina
    in de browser met een text/plain-POST (geen CORS-preflight) de prullenbak
    voorgoed legen of projecten openen.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.server = create_server("127.0.0.1", 0, os.path.join(self.tmp.name, "index.db"))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def raw(self, method, path, body=b"", headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        request_headers = {"Content-Length": str(len(body))}
        request_headers.update(headers or {})
        conn.request(method, path, body=body or None, headers=request_headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def test_a_simple_post_from_another_site_cannot_empty_the_trash(self):
        with mock.patch.object(server_module.App, "empty_trash") as empty:
            status, _ = self.raw(
                "POST", "/api/cleanup/empty", b"{}",
                {"Origin": "https://evil.example", "Content-Type": "text/plain"},
            )
        self.assertEqual(status, 403)
        empty.assert_not_called()

    def test_a_bodyless_post_from_another_site_is_refused(self):
        for path in ("/api/cleanup/empty", "/api/cleanup/purge", "/api/cleanup/trash",
                     "/api/scan", "/api/backups"):
            status, _ = self.raw("POST", path, headers={"Origin": "https://evil.example"})
            self.assertEqual(status, 403, path)

    def test_every_mutating_route_refuses_a_foreign_origin(self):
        evil = {"Origin": "https://evil.example"}
        paths = (
            "/api/system/sound-settings", "/api/client-log", "/api/scan",
            "/api/cleanup/scan", "/api/release/agenda", "/api/release/export",
            "/api/release/open", "/api/release/reveal", "/api/samples/link",
            "/api/lists", "/api/backups", "/api/cleanup/trash",
            "/api/cleanup/restore", "/api/cleanup/purge", "/api/cleanup/empty",
            "/api/renders/batch", "/api/duplicates/trash", "/api/renders/stop",
            "/api/scan/stop", "/api/projects/label", "/api/projects/favorite",
            "/api/wetransfer", "/api/export/reveal", "/api/renders/folder",
            "/api/export/folder", "/api/music/albums", "/api/music/import",
            "/api/music/share", "/api/share/receive", "/api/peers/sync",
            "/api/peers/forget-projects", "/api/peers/connect", "/api/peers/forget",
            "/api/peers/send", "/api/labels", "/api/contacts", "/api/folders/label",
            "/api/folders/sizes", "/api/audio/scan", "/api/sounds/scan",
            "/api/index/compact", "/api/backup", "/api/access", "/api/reconnect",
            "/api/access/report", "/api/access/ask-macos", "/api/access/open-settings",
            "/api/pick-folder", "/api/pick-file",
        )
        for path in paths:
            status, _ = self.raw("POST", path, headers=evil)
            self.assertEqual(status, 403, path)
        for method, path in (("PUT", "/api/settings"), ("PATCH", "/api/labels/1"),
                             ("DELETE", "/api/labels/1"),
                             ("DELETE", "/api/music/albums/1"),
                             ("PUT", "/api/lists/1")):
            self.assertEqual(self.raw(method, path, headers=evil)[0], 403,
                             f"{method} {path}")

    def test_a_null_origin_is_refused(self):
        # Gezandboxte iframes en file://-pagina's sturen "Origin: null".
        status, _ = self.raw("POST", "/api/cleanup/empty", headers={"Origin": "null"})
        self.assertEqual(status, 403)

    def test_fetch_metadata_without_origin_is_refused(self):
        status, _ = self.raw("POST", "/api/cleanup/empty", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(status, 403)

    def test_put_patch_delete_from_another_site_are_refused(self):
        evil = {"Origin": "https://evil.example", "Content-Type": "application/json"}
        self.assertEqual(self.raw("PUT", "/api/settings", b"{}", evil)[0], 403)
        self.assertEqual(self.raw("PATCH", "/api/labels/1", b"{}", evil)[0], 403)
        self.assertEqual(self.raw("DELETE", "/api/labels/1", headers=evil)[0], 403)

    def test_a_body_that_is_not_json_is_refused(self):
        status, _ = self.raw(
            "POST", "/api/lists", b'{"name": "x"}', {"Content-Type": "text/plain"}
        )
        self.assertEqual(status, 415)

    def test_the_app_itself_still_works(self):
        own = f"http://127.0.0.1:{self.port}"
        status, body = self.raw(
            "POST", "/api/cleanup/empty", b"{}",
            {"Origin": own, "Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"},
        )
        self.assertEqual(status, 200, body)
        status, _ = self.raw(
            "POST", "/api/cleanup/empty", b"{}",
            {"Origin": own, "Content-Type": "application/json; charset=utf-8"},
        )
        self.assertEqual(status, 200)

    def test_dns_rebinding_hosts_are_refused(self):
        status, _ = self.raw("GET", "/api/state", headers={"Host": f"evil.example:{self.port}"})
        self.assertEqual(status, 403)

    def test_ip_localhost_and_local_hosts_are_allowed(self):
        for host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}",
                     f"[::1]:{self.port}", f"studio-mac.local:{self.port}",
                     f"192.168.1.20:{self.port}"):
            status, _ = self.raw("GET", "/api/state", headers={"Host": host})
            self.assertEqual(status, 200, host)


class EngineRenderApiTests(unittest.TestCase):
    """Renderen via de API koppelt het resultaat als preview van het project."""

    def setUp(self):
        import sys
        import render_jobs
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(self.root)
        with open(os.path.join(self.root, "Beat.flp"), "wb") as fh:
            fh.write(project_blob(title="Beat", tempo=140.0))
        self.db = os.path.join(self.tmp.name, "index.db")
        engine = os.path.join(self.tmp.name, "engine.py")
        with open(engine, "w") as fh:
            fh.write(
                "import json, sys, wave\n"
                "a = dict(zip(sys.argv[1::2], sys.argv[2::2]))\n"
                "w = wave.open(a['--out'], 'wb'); w.setnchannels(2); w.setsampwidth(2); w.setframerate(8000)\n"
                "w.writeframes(b'\\x00' * 3200); w.close()\n"
                "print(json.dumps({'ok': True, 'path': a['--out'], 'duration': 0.1}), flush=True)\n"
            )
        for patch in (
            mock.patch.object(render_jobs, "engine_problem", return_value=None),
            mock.patch.object(
                render_jobs, "engine_command",
                lambda flp, out, samples: [sys.executable, engine, "--flp", flp, "--out", out, "--samples", samples],
            ),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.server = create_server("127.0.0.1", 0, self.db)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers = {"Content-Type": "application/json", "Content-Length": str(len(payload))}
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, json.loads(data or b"{}")

    def test_render_becomes_the_preview(self):
        self.call("PUT", "/api/settings", {"roots": [self.root], "sample_roots": []})
        self.call("POST", "/api/scan", {})
        deadline = time.time() + 20
        while time.time() < deadline:
            status, state = self.call("GET", "/api/state")
            if not state["scan"]["running"] and state["stats"]["total"]:
                break
            time.sleep(0.1)
        _, listing = self.call("GET", "/api/projects")
        project = listing["items"][0]
        self.assertIsNone(project["preview_url"])

        status, body = self.call("POST", f"/api/projects/{project['id']}/render-audio", {})
        self.assertEqual(status, 202, body)
        while time.time() < deadline:
            _, renders = self.call("GET", "/api/renders")
            if not renders["running"] and not renders["queued"]:
                break
            time.sleep(0.05)
        self.assertEqual(renders["jobs"][str(project["id"])]["state"], "done", renders)
        _, detail = self.call("GET", f"/api/projects/{project['id']}")
        self.assertTrue(detail["preview_url"])

        status, body = self.call("POST", "/api/renders/batch", {"params": {}})
        self.assertEqual(status, 202)
        self.assertEqual(body["added"], 0)  # het enige project heeft nu een render

        # Een selectie gaat voor de filter: met force doet hij ook een project
        # dat al een render heeft opnieuw, en de wachtrij kent de naam.
        status, body = self.call("POST", "/api/renders/batch", {"ids": [project["id"]], "force": True})
        self.assertEqual(status, 202, body)
        self.assertEqual(body["added"], 1)
        self.assertEqual(body["titles"][str(project["id"])], "Beat")

    def test_missing_engine_gives_a_clear_400(self):
        import render_jobs
        with mock.patch.object(render_jobs, "engine_problem", return_value="The render engine needs numpy."):
            status, body = self.call("POST", "/api/projects/1/render-audio", {})
        self.assertIn(status, (400, 404))


class ReceiveShareApiTests(unittest.TestCase):
    """Een DAWScanner-zip van iemand anders: uitpakken, scannen, samples gekoppeld."""

    setUp = CleanupApiTests.setUp
    _stop = CleanupApiTests._stop
    request = CleanupApiTests.request
    get_json = CleanupApiTests.get_json
    post_json = CleanupApiTests.post_json
    scan = CleanupApiTests.scan

    def test_a_received_project_is_indexed_with_its_samples(self):
        import zipfile
        import delivery
        self.scan()
        blob = song_blob(
            title="Gedeeld",
            channels=[{"iid": 0, "name": "Kick", "sample": r"D:\Elders\kick.wav", "type_hint": "Audio Clip"}],
            playlist=[{"position": 0, "length": 384, "channel": 0, "track": 0}],
        )
        package = os.path.join(self.tmp.name, "Gedeeld.zip")
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("Gedeeld.flp", blob)
            archive.writestr("Samples/kick.wav", b"RIFF" + b"\x00" * 100)
            archive.writestr(delivery.MANIFEST, json.dumps(
                {"title": "Gedeeld", "kind": "flp", "project": "Gedeeld.flp", "from": "Puma"}))
        inbox_dir = os.path.join(self.tmp.name, "Inbox")
        status, body = self.request("PUT", "/api/settings", {"inbox_dir": inbox_dir})
        self.assertEqual(status, 200, body)

        result = self.post_json("/api/share/receive", {"path": package})
        self.assertEqual(result["from"], "Puma")
        self.assertTrue(result["project"].startswith(inbox_dir))
        settings = self.get_json("/api/settings")
        self.assertIn(inbox_dir, settings["roots"])
        deadline = time.time() + 20
        while time.time() < deadline and self.get_json("/api/state")["scan"]["running"]:
            time.sleep(0.05)
        items = self.get_json("/api/projects?q=Gedeeld")["items"]
        item = next(entry for entry in items if entry["path"] == result["project"])
        project = self.get_json(f"/api/projects/{item['id']}")
        self.assertEqual(project["shared"]["from"], "Puma")
        self.assertEqual(project["samples"][0]["status"], "ok")
        self.assertEqual(project["samples"][0]["resolved"],
                         os.path.join(os.path.dirname(result["project"]), "Samples", "kick.wav"))

    def test_a_bad_zip_is_a_clear_error(self):
        bad = os.path.join(self.tmp.name, "bad.zip")
        with open(bad, "wb") as fh:
            fh.write(b"nope")
        status, body = self.request("POST", "/api/share/receive", {"path": bad})
        self.assertEqual(status, 400, body)
        self.assertIn("zip", json.loads(body)["error"])
