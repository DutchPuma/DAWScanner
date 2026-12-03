import os
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest import mock

import indexer
from tests.flp_builder import project_blob

SAMPLES = (
    r"D:\Samples\kick.wav",
    r"D:\Samples\snare.wav",
    r"%FLStudioFactoryData%\Data\Patches\Pads\warm pad.wav",
)


class IndexerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        self.library = os.path.join(self.tmp.name, "Library")
        os.makedirs(os.path.join(self.root, "Techno"))
        os.makedirs(os.path.join(self.root, "House"))
        os.makedirs(self.library)
        with open(os.path.join(self.library, "kick.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 200)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        self.blob = project_blob(
            title="Midnight Drive",
            tempo=126.0,
            plugins=("Serum",),
            samples=SAMPLES,
            vst_dlls=(r"C:\Program Files\VST\Vital.dll",),
        )
        self.track = self.write("Techno/Track A.flp", self.blob)
        with open(os.path.join(self.root, "Techno", "Track A.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 400)
        self.write("House/Track A copy.flp", self.blob)
        self.configure(roots=[self.root], sample_roots=[self.library])

    def write(self, relative: str, data: bytes) -> str:
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def configure(self, **settings):
        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, settings)

    def scan(self) -> dict:
        scanner = indexer.DAWScanner(self.db)
        self.assertTrue(scanner.start())
        deadline = time.time() + 20
        while scanner.status()["running"] and time.time() < deadline:
            time.sleep(0.02)
        status = scanner.status()
        self.assertFalse(status["running"], "scan hing")
        return status

    def projects(self, **params) -> dict:
        with indexer.connect(self.db) as conn:
            return indexer.query_projects(conn, params)

    def test_scan_speed_setting_and_helpers(self):
        self.assertEqual(indexer.normalize_scan_speed(99), 8.0)
        self.assertEqual(indexer.normalize_scan_speed(0.1), 0.25)
        self.assertEqual(indexer.normalize_scan_speed("2,7"), 1.0)
        self.assertEqual(indexer.normalize_scan_speed(2.7), 2.75)
        self.assertEqual(indexer.scan_readers(0.5), 1)
        self.assertEqual(indexer.scan_readers(1), 1)
        self.assertEqual(indexer.scan_readers(3), 3)
        self.assertEqual(indexer.scan_readers(20), 8)
        self.assertEqual(indexer.scan_pause(1), 0)
        self.assertAlmostEqual(indexer.scan_pause(0.5), 0.04)
        self.assertAlmostEqual(indexer.scan_pause(0.25), 0.12)

        self.configure(scan_speed=4)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.get_settings(conn)["scan_speed"], 4.0)
        self.configure(scan_speed=99)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.get_settings(conn)["scan_speed"], 8.0)

    def test_the_render_folder_must_exist(self):
        folder = os.path.join(self.root, "My renders")
        os.makedirs(folder)
        self.configure(render_dest=folder)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.get_settings(conn)["render_dest"], folder)
            with self.assertRaises(ValueError):
                indexer.save_settings(conn, {"render_dest": os.path.join(self.root, "nope")})
            with self.assertRaises(ValueError):
                indexer.save_settings(conn, {"render_dest": "relative/folder"})
            indexer.save_settings(conn, {"render_dest": ""})
            self.assertEqual(indexer.get_settings(conn)["render_dest"], "")

    def test_tracks_to_leave_out_are_insert_numbers(self):
        self.configure(render_skip_tracks=[1, "3", 1, 0, 200, "x"])
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.get_settings(conn)["render_skip_tracks"], [1, 3])
            with self.assertRaises(ValueError):
                indexer.save_settings(conn, {"render_skip_tracks": "1"})

    def test_manual_favorites_are_kept_clean(self):
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.get_settings(conn)["manual_favorites"], [])
        self.configure(manual_favorites=["tracks", "tracks", "setFolders", "<script>", "", 7])
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.get_settings(conn)["manual_favorites"], ["tracks", "setFolders"])
        with indexer.connect(self.db) as conn:
            with self.assertRaises(ValueError):
                indexer.save_settings(conn, {"manual_favorites": "tracks"})

    def test_the_list_filters_on_kind_and_missing_audio(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            total = indexer.query_projects(conn, {})["total"]
            self.assertEqual(indexer.query_projects(conn, {"kind": "flp"})["total"], total)
            self.assertEqual(indexer.query_projects(conn, {"kind": "logic"})["total"], 0)
            self.assertEqual(indexer.query_projects(conn, {"preview": "0"})["total"]
                             + indexer.query_projects(conn, {"preview": "1"})["total"], total)

    def test_insights_summarise_the_library(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            data = indexer.insights(conn)
        self.assertEqual(data["projects"], 2)
        self.assertEqual(data["unique"], 1)  # de tweede is een kopie van dezelfde bytes
        self.assertEqual(data["kinds"], {"flp": 2})
        self.assertEqual(data["plays"], 0)
        self.assertEqual({row["bpm"] for row in data["bpm"]}, {126})
        self.assertEqual(sum(row["count"] for row in data["bpm"]), 2)
        self.assertTrue(any(row["month"] for row in data["months"]))
        self.assertTrue(data["labels"])
        self.assertTrue(data["folders"])
        missing = {row["name"]: row["count"] for row in data["missing_samples"]}
        self.assertEqual(missing.get(r"D:\Samples\snare.wav"), 2)
        self.assertNotIn(r"D:\Samples\kick.wav", missing)

    def test_waveform_peaks_are_cached(self):
        render = os.path.join(self.tmp.name, "render.wav")
        with self.assertRaises(ValueError):
            indexer.save_peaks(self.db, render, [])
        stored = indexer.save_peaks(self.db, render, [0.1, 2, "x", -1], duration=3.5)
        self.assertEqual(stored["peaks"], [0.1, 1.0, 0.0])
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.stored_peaks(conn, render), {"peaks": [0.1, 1.0, 0.0], "duration": 3.5})
        indexer.save_peaks(self.db, render, [0.4], duration=1.0)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.stored_peaks(conn, render)["peaks"], [0.4])
            self.assertIsNone(indexer.stored_peaks(conn, render + "x"))

    def test_sample_usage_and_unused_audio(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            used = indexer.sample_usage(conn, "kick")
            self.assertEqual(len(used), 2)
            self.assertTrue(all("kick" in row["sample"].lower() for row in used))
            self.assertEqual(indexer.sample_usage(conn, ""), [])
            self.assertLessEqual(len(indexer.sample_usage(conn, "kick", 1)), 1)
            unused = indexer.unused_samples(conn)
        self.assertIsInstance(unused, list)
        self.assertFalse([row for row in unused if row["name"] == "kick.wav"])

    def test_the_peer_catalog_carries_details_but_no_paths(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            rows = indexer.peer_index_rows(conn)
        # De twee lokale projecten hebben dezelfde bytes: één catalogusregel.
        self.assertEqual(len(rows), 1)
        for row in rows:
            self.assertTrue(row["fingerprint"])
            self.assertNotIn("path", row)
            self.assertNotIn("hash", row)
            self.assertIn(row["has_render"], (0, 1))
        self.assertEqual(rows[0]["title"], "Midnight Drive")

        stored = indexer.replace_peer_projects(self.db, "Puma", rows)
        self.assertEqual(stored["projects"], 1)
        with indexer.connect(self.db) as conn:
            items = indexer.peer_projects(conn)
            self.assertEqual(len(items), 1)
            self.assertTrue(items[0]["remote"])
            self.assertEqual(items[0]["peer"], "Puma")
            self.assertEqual(items[0]["title"], "Midnight Drive")
            self.assertEqual(indexer.peer_projects(conn, "midnight"), items)
            self.assertEqual(indexer.peer_projects(conn, "zzz"), [])
            # Een nieuwe sync vervangt de oude catalogus; lokale projecten blijven.
            self.assertEqual(indexer.replace_peer_projects(self.db, "Puma", rows[:1])["projects"], 1)
            self.assertEqual(len(indexer.peer_projects(conn)), 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 2)
            self.assertEqual(indexer.peer_projects(conn, "", 1)[0]["peer"], "Puma")
            self.assertEqual(indexer.peer_synced_fingerprints(conn), [items[0]["fingerprint"]])
        # Alleen wat je koos komt in de lijst; niets kiezen bewaart niets.
        self.assertEqual(indexer.save_peer_projects(self.db, "Puma", rows, [])["projects"], 0)
        self.assertEqual(indexer.remove_peer_projects(self.db, ["nope"]), 0)
        self.assertEqual(indexer.remove_peer_projects(self.db), 1)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.peer_projects(conn), [])
            self.assertEqual(indexer.peer_synced_fingerprints(conn), [])

        # Een lopende scan volgt de instelling zonder opnieuw te starten.
        values = {"speed": 0.25}
        pace = indexer.ScanPace(1, refresh=lambda: values["speed"])
        self.assertEqual(pace.pause_seconds, 0)
        pace.refresh(force=True)
        self.assertEqual(pace.pause_seconds, 0.12)
        self.assertEqual(pace.readers, 1)
        values["speed"] = 4
        pace.refresh(force=True)
        self.assertEqual(pace.readers, 4)

    def test_scan_with_more_readers_indexes_the_same(self):
        self.configure(scan_speed=4)
        status = self.scan()
        self.assertEqual(status["projects_seen"], 2)
        self.assertEqual(status["projects_parsed"], 2)
        project = next(
            item for item in self.projects(q="Midnight Drive")["items"]
            if item["path"] == self.track
        )
        self.assertEqual(project["tempo"], 126.0)
        self.assertEqual(project["title"], "Midnight Drive")

    def test_scan_extracts_metadata_samples_preview_and_duplicates(self):
        status = self.scan()
        self.assertEqual(status["projects_seen"], 2)
        self.assertEqual(status["projects_parsed"], 2)
        self.assertEqual(status["root_errors"], [])

        with indexer.connect(self.db) as conn:
            stats = indexer.get_stats(conn)
            facets = indexer.get_facets(conn)
            track = indexer.query_projects(conn, {"q": "Track A.flp"})["items"]
            track = next(item for item in track if item["path"].endswith("Techno/Track A.flp"))
            detail = indexer.get_project(conn, track["id"])

        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["unique"], 1)
        self.assertEqual(stats["duplicates"], 2)
        self.assertEqual(stats["projects_missing"], 1)
        self.assertEqual(stats["favorites"], 0)
        self.assertEqual(track["title"], "Midnight Drive")
        self.assertEqual(track["tempo"], 126.0)
        self.assertEqual(track["category"], "Techno")
        self.assertEqual(track["author"], "Tester")
        self.assertEqual(sorted(track["plugins"]), ["Serum", "Vital"])
        self.assertTrue(track["preview_url"])
        self.assertIsNotNone(track["hash"])
        self.assertEqual(track["samples_total"], 3)
        self.assertEqual(track["samples_missing"], 1)

        statuses = {sample["raw"]: sample["status"] for sample in detail["samples"]}
        self.assertEqual(statuses[SAMPLES[0]], "ok")
        self.assertEqual(statuses[SAMPLES[1]], "missing")
        self.assertEqual(statuses[SAMPLES[2]], "factory")
        self.assertTrue(
            next(s for s in detail["samples"] if s["raw"] == SAMPLES[0])["resolved"].endswith("kick.wav")
        )
        self.assertEqual(len(detail["duplicates"]), 1)
        self.assertEqual(
            sorted(c["name"] for c in facets["categories"]), ["House", "Techno"]
        )
        self.assertEqual(
            {p["name"]: p["count"] for p in facets["plugins"]}, {"Serum": 1, "Vital": 1}
        )

    def test_auto_preview_can_be_switched_off(self):
        self.configure(auto_preview=False)
        self.scan()
        track = next(
            item for item in self.projects(q="Track A.flp")["items"]
            if item["path"].endswith("Techno/Track A.flp")
        )
        self.assertIsNone(track["preview_url"])

        # Een preview die er al was, blijft staan als het automatisch koppelen
        # later uitgaat; alleen nieuwe koppelingen worden gestopt.
        self.configure(auto_preview=True)
        self.scan()
        track = next(
            item for item in self.projects(q="Track A.flp")["items"]
            if item["path"].endswith("Techno/Track A.flp")
        )
        self.assertIsNotNone(track["preview_url"])
        self.configure(auto_preview=False)
        self.scan()
        track = next(
            item for item in self.projects(q="Track A.flp")["items"]
            if item["path"].endswith("Techno/Track A.flp")
        )
        self.assertIsNotNone(track["preview_url"])

    def test_auto_preview_setting_defaults_to_on(self):
        with indexer.connect(self.db) as conn:
            self.assertTrue(indexer.get_settings(conn)["auto_preview"])
        self.configure(auto_preview=False)
        with indexer.connect(self.db) as conn:
            self.assertFalse(indexer.get_settings(conn)["auto_preview"])

    def test_fl_user_data_token_resolves_next_to_the_project(self):
        # FL Studio 20+ bewaart samples als %FLStudioUserData%/Projects/…; dat
        # is een gewoon bestand en geen factory-sample.
        sample = os.path.join(self.root, "Techno", "user take.wav")
        with open(sample, "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 40)
        raw = r"%FLStudioUserData%\Projects\Techno\user take.wav"
        self.assertEqual(
            indexer.resolve_sample(raw, os.path.dirname(self.track), [], {}),
            ("ok", sample),
        )
        self.assertTrue(indexer.sample_needs_dir(raw))
        self.assertEqual(
            indexer.fl_user_data_dir(os.path.join(self.root, "Techno", "Backup")),
            self.tmp.name,
        )
        # De factory-token blijft onbereikbaar.
        self.assertEqual(
            indexer.resolve_sample(
                r"%FLStudioFactoryData%\Data\Patches\Pads\warm pad.wav",
                os.path.dirname(self.track), [], {},
            ),
            ("factory", None),
        )

    def test_scan_resolves_fl_user_data_samples(self):
        sample = os.path.join(self.root, "Techno", "user take.wav")
        with open(sample, "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 40)
        self.write("Techno/User Take.flp", project_blob(
            title="User Take",
            samples=(r"%FLStudioUserData%\Projects\Techno\user take.wav",),
        ))
        self.scan()
        with indexer.connect(self.db) as conn:
            item = next(
                project for project in indexer.query_projects(conn, {"q": "User Take"})["items"]
                if project["path"].endswith("User Take.flp")
            )
            detail = indexer.get_project(conn, item["id"])
        self.assertEqual(item["samples_missing"], 0)
        found = detail["samples"][0]
        self.assertEqual(found["status"], "ok")
        self.assertEqual(found["resolved"], sample)

    def test_random_project_skips_silent_files_and_excluded_content(self):
        self.write("House/Stil.flp", project_blob(title="Stil", samples=()))
        self.scan()
        with indexer.connect(self.db) as conn:
            item = indexer.random_project(conn, {})
            self.assertIsNotNone(item)
            self.assertEqual(item["title"], "Midnight Drive")
            self.assertGreater(item["samples_total"], 0)
            self.assertIsNone(indexer.random_project(conn, {"exclude": str(item["id"])}))

    def test_rediscover_puts_never_heard_before_the_oldest(self):
        self.write("House/Oud.flp", project_blob(title="Oud", samples=SAMPLES))
        self.write("House/Nieuw.flp", project_blob(title="Nieuw", samples=SAMPLES))
        self.scan()
        with indexer.connect(self.db) as conn:
            first = indexer.rediscover(conn, {})
        self.assertGreaterEqual(first["total"], 3)
        self.assertEqual(first["heard"], 0)
        self.assertEqual(first["items"][0]["plays"], 0)
        heard = first["items"][0]
        self.assertEqual(indexer.mark_played(self.db, heard["id"])["id"], heard["id"])
        self.assertIsNone(indexer.mark_played(self.db, 999999))
        with indexer.connect(self.db) as conn:
            again = indexer.rediscover(conn, {})
            without = indexer.rediscover(conn, {"exclude": str(heard["id"])})
        self.assertEqual(again["heard"], 1)
        self.assertEqual(again["items"][-1]["id"], heard["id"])
        self.assertGreater(again["items"][-1]["played_at"], 0)
        self.assertEqual(again["items"][-1]["plays"], 1)
        self.assertNotIn(heard["id"], [item["id"] for item in without["items"]])

    def test_hits_are_in_the_index_while_the_scan_still_runs(self):
        real_parse = indexer.parse_flp
        entered = threading.Event()
        gate = threading.Event()

        def slow_parse(path):
            entered.set()
            gate.wait(10)
            return real_parse(path)

        with mock.patch.object(indexer, "parse_flp", side_effect=slow_parse):
            scanner = indexer.DAWScanner(self.db)
            self.assertTrue(scanner.start())
            self.assertTrue(entered.wait(15), "de scan bereikte de leesfase niet")
            try:
                live = scanner.status()
                self.assertTrue(live["running"])
                self.assertEqual(live["projects_new"], 2)
                with indexer.connect(self.db) as conn:
                    paths = {
                        row["path"] for row in conn.execute("SELECT path FROM projects")
                    }
                    stub = conn.execute(
                        "SELECT scanned_at FROM projects WHERE path = ?", (self.track,)
                    ).fetchone()
                self.assertIn(self.track, paths)
                # Nog niet gelezen, maar de treffer staat al in de index.
                self.assertIsNone(stub["scanned_at"])
            finally:
                gate.set()
            deadline = time.time() + 20
            while scanner.status()["running"] and time.time() < deadline:
                time.sleep(0.02)
        self.assertFalse(scanner.status()["running"], "scan hing")
        project = next(
            item for item in self.projects(q="Midnight Drive")["items"]
            if item["path"] == self.track
        )
        self.assertEqual(project["tempo"], 126.0)

    def test_project_from_an_aborted_scan_is_parsed_next_time(self):
        real_parse = indexer.parse_flp
        calls = {"n": 0}

        def flaky(path):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("read error")
            return real_parse(path)

        with mock.patch.object(indexer, "parse_flp", side_effect=flaky):
            failed = self.scan()
        self.assertEqual(failed["phase"], "error")
        with indexer.connect(self.db) as conn:
            row = conn.execute(
                "SELECT scanned_at, title FROM projects WHERE path = ?", (self.track,)
            ).fetchone()
        self.assertIsNone(row["scanned_at"])
        self.assertIsNone(row["title"])

        again = self.scan()
        self.assertEqual(again["projects_parsed"], 2)
        project = next(
            item for item in self.projects(q="Midnight Drive")["items"]
            if item["path"] == self.track
        )
        self.assertEqual(project["tempo"], 126.0)

    def test_albums_group_tracks_by_folder_and_review_scope(self):
        # Een autosave in een Backup-map hoort niet bij het album.
        self.write("Techno/Backup/Track A (autosaved at 1h00).flp", self.blob)
        self.scan()
        techno = os.path.join(self.root, "Techno")
        house = os.path.join(self.root, "House")
        with indexer.connect(self.db) as conn:
            data = indexer.query_albums(conn, {})
            self.assertEqual(data["total"], 2)
            self.assertEqual(data["summary"]["tracks"], 2)
            by_path = {item["path"]: item for item in data["items"]}
            self.assertEqual(by_path[techno]["tracks"], 1)
            self.assertEqual(by_path[techno]["rel"], "Techno")
            self.assertEqual(by_path[techno]["name"], "Techno")
            self.assertEqual(by_path[techno]["bytes"], os.path.getsize(self.track))
            self.assertEqual(by_path[techno]["unlabeled"], 1)
            self.assertEqual(indexer.album_count(conn), 2)
            # In de zijbalk tellen alleen mappen met 2+ projecten: hier geen.
            self.assertEqual(indexer.get_facets(conn)["albums"], 0)
            multi = indexer.query_albums(conn, {"min_tracks": 2})
            self.assertEqual(multi["total"], 0)
            self.assertEqual(multi["summary"]["hidden"], 2)
            scoped = indexer.query_projects(conn, {"folder": techno})
            self.assertEqual(scoped["total"], 1)
            self.assertEqual(scoped["items"][0]["path"], self.track)

        # Een locatie op de kopie telt voor het album van die kopie.
        with indexer.connect(self.db) as conn:
            copy = next(
                item for item in indexer.query_projects(conn, {"q": "copy.flp"})["items"]
                if item["path"].endswith("copy.flp")
            )
            af = indexer.list_labels(conn)["labels"][0]
        indexer.set_project_label(self.db, copy["id"], af["id"])
        with indexer.connect(self.db) as conn:
            data = indexer.query_albums(conn, {"sort": "name"})
            by_path = {item["path"]: item for item in data["items"]}
            self.assertEqual([item["name"] for item in data["items"]], ["House", "Techno"])
            self.assertEqual(by_path[house]["reviewed"], 1)
            self.assertEqual(by_path[house]["unlabeled"], 0)
            self.assertEqual(by_path[techno]["reviewed"], 1)
            self.assertEqual(data["summary"]["reviewed"], 2)
            # Alleen beoordeelde albums, en zoeken op pad.
            self.assertEqual(indexer.query_albums(conn, {"q": "techno"})["total"], 1)

    def test_search_filters_sorting_and_favorites(self):
        self.scan()
        self.assertEqual(self.projects(q="Midnight")["total"], 2)
        self.assertEqual(self.projects(q="Serum")["total"], 2)
        self.assertEqual(self.projects(q="Vital")["total"], 2)
        # Losse woorden in elke volgorde, ook met iets ertussen in de naam.
        self.assertEqual(self.projects(q="Serum Midnight")["total"],
                         self.projects(q="Midnight", plugin="Serum")["total"])
        self.assertEqual(self.projects(q="Midnight geenwoordhier")["total"], 0)
        # % en _ zijn gewone tekens, geen jokers.
        self.assertEqual(self.projects(q="%")["total"], 0)
        self.assertEqual(self.projects(q="Mid_ight")["total"], 0)  # _ is geen joker meer
        # Een tikfout: geen treffers, wel een voorstel.
        missed = self.projects(q="Midnigth")
        self.assertEqual(missed["total"], 0)
        self.assertEqual(missed["suggestion"], "midnight")
        self.assertNotIn("suggestion", self.projects(q="Midnight"))
        self.assertEqual(self.projects(plugin="Serum")["total"], 2)
        self.assertEqual(self.projects(category="House")["total"], 1)
        self.assertEqual(self.projects(bpm_min=120, bpm_max=130)["total"], 2)
        self.assertEqual(self.projects(bpm_min=130)["total"], 0)
        self.assertEqual(self.projects(missing="1")["total"], 2)
        self.assertEqual(self.projects(duplicate="1")["total"], 2)

        items = self.projects(sort="name")["items"]
        self.assertEqual([item["name"] for item in items], sorted(
            [item["name"] for item in items], key=str.lower
        ))

        first = items[0]
        self.assertTrue(indexer.toggle_favorite(self.db, first["id"]))
        self.assertEqual(self.projects(favorite="1")["total"], 1)
        with indexer.connect(self.db) as conn:
            self.assertTrue(indexer.get_project(conn, first["id"])["favorite"])
        self.assertFalse(indexer.toggle_favorite(self.db, first["id"], False))

    def test_versions_are_grouped_under_the_newest_real_save(self):
        items = [
            {"id": 1, "dir": "/p/Song", "name": "Song.flp", "mtime": 10},
            {"id": 2, "dir": "/p/Song", "name": "Song v2.flp", "mtime": 20},
            {"id": 3, "dir": "/p/Song", "name": "Song_final.flp", "mtime": 30},
            {"id": 4, "dir": "/fl/Backup", "name": "Song (autosaved at 12h00).flp", "mtime": 40},
            {"id": 6, "dir": "/p/Song", "name": "Song (overwritten at 4h51).flp", "mtime": 50},
            {"id": 7, "dir": "/p/Bounce", "name": "Bounce 125.flp", "mtime": 1},
            {"id": 8, "dir": "/p/Bounce", "name": "Bounce 173.flp", "mtime": 2},
        ]
        groups = indexer.version_groups(items)
        # De nieuwste echte opslag is de rij; autosaves en "overwritten" eronder.
        self.assertEqual(groups[3], [6, 4, 3, 2, 1])
        # Verschillende nummers in dezelfde map blijven apart.
        self.assertEqual(groups[7], [7])
        self.assertEqual(groups[8], [8])

        self.scan()
        everything = self.projects()["total"]
        grouped = self.projects(versions="1")
        self.assertLessEqual(grouped["total"], everything)
        self.assertTrue(all(item["versions"] >= 1 for item in grouped["items"]))

    def test_moments_are_kept_in_order_and_can_be_removed(self):
        self.scan()
        first = self.projects()["items"][0]["id"]
        indexer.add_project_moment(self.db, first, 45.234, "  hook   too quiet ")
        data = indexer.add_project_moment(self.db, first, 12, "intro longer", author="Puma")
        self.assertEqual([(m["seconds"], m["body"], m["author"]) for m in data["moments"]],
                         [(12.0, "intro longer", "Puma"), (45.23, "hook too quiet", "")])
        for bad in (-1, "x", None):
            with self.assertRaises(ValueError):
                indexer.add_project_moment(self.db, first, bad, "x")
        with self.assertRaises(ValueError):
            indexer.add_project_moment(self.db, first, 3, "   ")
        self.assertIsNone(indexer.add_project_moment(self.db, 999999, 3, "x"))
        left = indexer.remove_project_moment(self.db, first, data["moments"][0]["id"])
        self.assertEqual([m["body"] for m in left["moments"]], ["hook too quiet"])

    def test_notes_and_tags_stay_with_the_project(self):
        self.scan()
        first = self.projects()["items"][0]["id"]
        indexer.set_project_note(self.db, first, "  bounce this  ")
        tags = indexer.set_project_tags(self.db, first, ["Techno", "techno", " keeper "])
        self.assertEqual(sorted(tags, key=str.casefold), ["keeper", "Techno"])
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.project_note(conn, first)["body"], "bounce this")
            self.assertEqual(indexer.project_tags(conn, first), ["keeper", "Techno"])
            self.assertEqual([item["tag"] for item in indexer.all_tags(conn)], ["keeper", "Techno"])
        # Een tag is net zo doorzoekbaar als een titel of plugin, en je notitie ook.
        self.assertEqual([item["id"] for item in self.projects(q="keeper")["items"]], [first])
        self.assertEqual([item["id"] for item in self.projects(q="bounce this")["items"]], [first])
        self.assertEqual([item["id"] for item in self.projects(tag="techno")["items"]], [first])
        indexer.set_project_note(self.db, first, "")
        indexer.set_project_tags(self.db, first, [])
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.project_note(conn, first)["body"], "")
            self.assertEqual(indexer.project_tags(conn, first), [])

    def test_played_counts_sort_and_filter(self):
        self.scan()
        items = self.projects()["items"]
        self.assertTrue(items)
        favourite = items[0]["id"]
        with indexer.connect(self.db) as conn:
            conn.execute("UPDATE projects SET plays = 0, played_at = NULL")
            conn.execute("UPDATE projects SET plays = 5 WHERE id = ?", (favourite,))
        heard = self.projects(plays="heard")["items"]
        self.assertEqual([item["id"] for item in heard], [favourite])
        self.assertTrue(all(item["id"] != favourite for item in self.projects(plays="never")["items"]))
        top = self.projects(sort="plays")["items"][0]
        self.assertEqual(top["id"], favourite)
        self.assertEqual(top["plays"], 5)
        with indexer.connect(self.db) as conn:
            counts = {item["id"]: item["count"] for item in indexer.collection_counts(conn)}
        self.assertEqual(counts["onrepeat"], 1)

    def test_collections_count_and_filter_with_one_rule(self):
        now = time.time()
        directory = os.path.join(self.root, "Collecties")
        with indexer.connect(self.db) as conn:
            label_id = indexer.list_labels(conn)["labels"][0]["id"]
            rows = [
                # Nooit geopend, veel samples en geen render.
                ("Nooit.flp", {"opens": 0, "samples_total": 24}),
                # Wel geopend maar lang geleden; render en samples compleet.
                ("Stil.flp", {
                    "opens": 3,
                    "last_opened": indexer._months_before(now, 8),
                    "samples_total": 2,
                    "samples_missing": 0,
                    "preview": os.path.join(directory, "Stil.wav"),
                }),
                # Klaar en al beoordeeld: hoort niet bij "onbeoordeeld".
                ("Klaar.flp", {
                    "opens": 1,
                    "last_opened": now,
                    "samples_total": 2,
                    "samples_missing": 0,
                    "preview": os.path.join(directory, "Klaar.wav"),
                    "label_id": label_id,
                }),
                ("Weinig.flp", {"opens": 0, "samples_total": 19}),
                ("Song (autosaved at 15h50).flp", {"opens": 0, "samples_total": 1}),
            ]
            for name, extra in rows:
                fields = {
                    "path": os.path.join(directory, name),
                    "kind": "flp",
                    "root": self.root,
                    "name": name,
                    "dir": directory,
                    "size": 1024,
                    "mtime": now,
                    "scanned_at": now,
                }
                fields.update(extra)
                conn.execute(
                    "INSERT INTO projects (" + ", ".join(fields) + ") VALUES ("
                    + ", ".join("?" * len(fields)) + ")",
                    list(fields.values()),
                )
            conn.commit()

        with indexer.connect(self.db) as conn:
            counts = {item["id"]: item["count"] for item in indexer.collection_counts(conn)}
            hidden = {
                item["id"]: item["count"]
                for item in indexer.collection_counts(conn, hide_autosaves=True)
            }
            facets = indexer.get_facets(conn)
        self.assertEqual(
            [item["id"] for item in facets["collections"]],
            [spec["id"] for spec in indexer.COLLECTIONS],
        )
        self.assertEqual(counts, {"unheard": 3, "stale": 1, "unrendered": 1, "ready": 1,
                                 "neverplayed": 2, "onrepeat": 0})
        self.assertEqual(hidden, {"unheard": 2, "stale": 1, "unrendered": 1, "ready": 1,
                                 "neverplayed": 2, "onrepeat": 0})

        # De lijst gebruikt dezelfde regel als de telling.
        for key, expected in counts.items():
            self.assertEqual(self.projects(collection=key)["total"], expected, key)
            self.assertEqual(
                self.projects(collection=key, hide_autosaves="1")["total"],
                hidden[key],
                key,
            )
        self.assertEqual(
            {item["name"] for item in self.projects(collection="ready")["items"]},
            {"Stil.flp"},
        )
        self.assertEqual(
            {item["name"] for item in self.projects(collection="unheard")["items"]},
            {"Nooit.flp", "Weinig.flp", "Song (autosaved at 15h50).flp"},
        )
        # Een onbekende collectie filtert niets weg.
        self.assertEqual(self.projects(collection="bestaat-niet")["total"], 5)

    def test_hide_autosaves_filters_backup_files(self):
        self.write("Album/Song.flp", project_blob(title="Song", tempo=120.0))
        self.write(
            "Album/Backup/Song (autosaved at 10h00).flp",
            project_blob(title="Song backup", tempo=120.0),
        )
        self.write(
            "Album/Song (autosaved at 11h00).flp",
            project_blob(title="Song autosave", tempo=121.0),
        )
        self.scan()

        self.assertEqual(self.projects(q="Song")["total"], 3)
        hidden = self.projects(q="Song", hide_autosaves="1")
        self.assertEqual(hidden["total"], 1)
        self.assertEqual([item["name"] for item in hidden["items"]], ["Song.flp"])

        with indexer.connect(self.db) as conn:
            stats_all = indexer.get_stats(conn)
            stats_hidden = indexer.get_stats(conn, hide_autosaves=True)
            facets_all = indexer.get_facets(conn)
            facets_hidden = indexer.get_facets(conn, hide_autosaves=True)
            labels_all = indexer.list_labels(conn)
            labels_hidden = indexer.list_labels(conn, hide_autosaves=True)
        self.assertEqual(labels_all["unlabeled"], 4)
        self.assertEqual(labels_hidden["unlabeled"], 2)
        self.assertEqual(stats_all["total"], 5)
        self.assertEqual(stats_all["unique"], 4)
        self.assertEqual(stats_hidden["total"], 3)
        self.assertEqual(stats_hidden["unique"], 2)
        self.assertEqual(
            {row["name"]: row["count"] for row in facets_all["categories"]},
            {"Album": 3, "House": 1, "Techno": 1},
        )
        self.assertEqual(
            {row["name"]: row["count"] for row in facets_hidden["categories"]},
            {"Album": 1, "House": 1, "Techno": 1},
        )

    def test_hide_autosaves_also_hides_overwritten_backups(self):
        # FL bewaart bij overschrijven "Song (overwritten at 4h51).flp".
        self.write("Mix/Tune.flp", project_blob(title="Tune", tempo=120.0))
        self.write("Mix/Tune (overwritten at 4h51).flp", project_blob(title="Tune old", tempo=121.0))
        self.scan()
        self.assertEqual(self.projects(q="Tune")["total"], 2)
        hidden = self.projects(q="Tune", hide_autosaves="1")
        self.assertEqual([item["name"] for item in hidden["items"]], ["Tune.flp"])

    def test_sort_by_samples_size_plugins_and_category(self):
        self.write("House/Big.flp", project_blob(
            title="Big",
            tempo=128.0,
            plugins=("Serum", "Vital", "Kontakt"),
            samples=tuple(rf"D:\Samples\s{i}.wav" for i in range(6)),
        ))
        self.write("House/Small.flp", project_blob(
            title="Small",
            tempo=100.0,
            plugins=(),
            samples=(SAMPLES[0],),
        ))
        self.scan()

        def items(**params):
            return self.projects(dedupe="1", **params)["items"]

        desc = items(sort="samples")
        self.assertEqual([item["samples_total"] for item in desc], [6, 3, 1])
        self.assertEqual(desc[0]["title"], "Big")
        asc = items(sort="samples", dir="asc")
        self.assertEqual([item["samples_total"] for item in asc], [1, 3, 6])
        self.assertEqual(asc[0]["title"], "Small")

        sizes = [item["size"] for item in items(sort="size", dir="asc")]
        self.assertEqual(sizes, sorted(sizes))
        self.assertEqual(items(sort="plugins")[0]["title"], "Big")
        categories = [item["category"] for item in items(sort="category", dir="asc")]
        self.assertEqual(categories, ["House", "House", "Techno"])

    def test_incremental_rescan_and_favorite_persistence(self):
        self.scan()
        first = next(
            item for item in self.projects()["items"]
            if item["path"].endswith("Techno/Track A.flp")
        )
        indexer.toggle_favorite(self.db, first["id"], True)
        status = self.scan()
        self.assertEqual(status["projects_parsed"], 0, "onveranderde bestanden opnieuw geparseerd")
        with indexer.connect(self.db) as conn:
            self.assertTrue(indexer.get_project(conn, first["id"])["favorite"])

        time.sleep(0.02)
        new_blob = project_blob(title="Midnight Drive (v2)", tempo=130.0, samples=SAMPLES)
        self.write("Techno/Track A.flp", new_blob)
        status = self.scan()
        self.assertEqual(status["projects_parsed"], 1)
        with indexer.connect(self.db) as conn:
            project = indexer.get_project(conn, first["id"])
            stats = indexer.get_stats(conn)
        self.assertEqual(project["title"], "Midnight Drive (v2)")
        self.assertEqual(project["tempo"], 130.0)
        self.assertTrue(project["favorite"])
        self.assertEqual(stats["duplicates"], 0, "gewijzigd bestand mag geen duplicaat meer zijn")

    def test_deleted_projects_removed_but_unreachable_root_keeps_index(self):
        self.scan()
        os.remove(os.path.join(self.root, "House", "Track A copy.flp"))
        status = self.scan()
        self.assertEqual(status["projects_seen"], 1)
        self.assertEqual(self.projects()["total"], 1)

        self.configure(roots=[os.path.join(self.tmp.name, "gone")])
        status = self.scan()
        self.assertEqual(self.projects()["total"], 1, "niet-gemounte share mag index niet wissen")
        self.assertTrue(any("not reachable" in error for error in status["root_errors"]))
        self.assertEqual(status["missing_roots"], [os.path.join(self.tmp.name, "gone")])

    def test_empty_share_never_wipes_existing_index(self):
        self.scan()
        self.assertEqual(self.projects()["total"], 2)

        # Share is nog wel gemount maar levert niets op (bijv. verbinding weg).
        os.remove(os.path.join(self.root, "Techno", "Track A.flp"))
        os.remove(os.path.join(self.root, "House", "Track A copy.flp"))
        status = self.scan()

        self.assertEqual(status["projects_seen"], 0)
        self.assertEqual(self.projects()["total"], 2, "lege share mag de index niet wissen")
        self.assertTrue(any("no projects found" in error for error in status["root_errors"]))

    def test_walk_errors_never_wipe_existing_index(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("als root zijn leesrechten niet te blokkeren")
        broken = os.path.join(self.root, "Broken")
        os.makedirs(broken)
        self.write("Broken/Verborgen.flp", self.blob)
        self.scan()
        self.assertEqual(self.projects()["total"], 3)

        os.chmod(broken, 0o000)
        self.addCleanup(os.chmod, broken, 0o755)
        os.remove(os.path.join(self.root, "House", "Track A copy.flp"))
        status = self.scan()

        self.assertEqual(self.projects()["total"], 3, "leesfout mag de index niet wissen")
        self.assertTrue(any("incomplete" in error for error in status["root_errors"]))

    def test_mac_home_library_is_skipped(self):
        self.write("Users/pumaogv/Library/Accounts/Geheim.flp", self.blob)
        self.write("Users/pumaogv/Muziek/Beat.flp", self.blob)
        status = self.scan()
        paths = [item["path"] for item in self.projects()["items"]]

        self.assertTrue(any(path.endswith("Muziek/Beat.flp") for path in paths))
        self.assertFalse(any("Library" in path for path in paths))
        self.assertEqual(status["root_errors"], [])

    def test_app_bundles_and_node_modules_are_skipped(self):
        self.write("Freebuff.app/Contents/Resources/Stiekem.flp", self.blob)
        self.write("node_modules/pakket/Vreemd.flp", self.blob)
        self.write("Gewoon/Beat.flp", self.blob)
        self.scan()
        paths = [item["path"] for item in self.projects()["items"]]

        self.assertTrue(any(path.endswith("Gewoon/Beat.flp") for path in paths))
        self.assertFalse(any(".app/" in path or "node_modules" in path for path in paths))

    def test_os_volume_root_prunes_system_dirs(self):
        for name in ("Applications", "System", "usr"):
            os.makedirs(os.path.join(self.root, name), exist_ok=True)
        self.write("System/Broken.flp", self.blob)
        self.write("Dance/Real.flp", self.blob)
        self.scan()
        paths = [item["path"] for item in self.projects()["items"]]

        self.assertTrue(any(path.endswith("Dance/Real.flp") for path in paths))
        self.assertFalse(any(path.endswith("System/Broken.flp") for path in paths))

    def test_mapping_and_index_samples_off(self):
        self.configure(
            roots=[self.root],
            sample_roots=[],
            mappings=[{"from": r"D:\Samples", "to": self.library}],
            index_samples=False,
        )
        self.scan()
        with indexer.connect(self.db) as conn:
            project = indexer.query_projects(conn, {"q": "Track A.flp"})["items"][0]
            detail = indexer.get_project(conn, project["id"])
        statuses = {sample["raw"]: sample for sample in detail["samples"]}
        self.assertEqual(statuses[SAMPLES[0]]["status"], "ok")
        self.assertTrue(statuses[SAMPLES[0]]["resolved"].startswith(self.library))
        self.assertEqual(statuses[SAMPLES[1]]["status"], "missing")
        self.assertEqual(statuses[SAMPLES[2]]["status"], "factory")

    def test_no_roots_reports_error(self):
        self.configure(roots=[])
        status = self.scan()
        self.assertIn("No folders", status["error"])
        self.assertEqual(self.projects()["total"], 0)

    def test_settings_validation(self):
        with indexer.connect(self.db) as conn:
            with self.assertRaises(ValueError):
                indexer.save_settings(conn, {"roots": "geen lijst"})
            saved = indexer.save_settings(conn, {
                "mappings": [
                    {"from": r"D:\Samples", "to": self.library},
                    {"from": "", "to": "/tmp"},
                ],
            })
        self.assertEqual(len(saved["mappings"]), 1)
        self.assertTrue(os.path.isabs(saved["mappings"][0]["to"]))

    def test_onboarded_after_first_roots_and_stays(self):
        db = os.path.join(self.tmp.name, "fresh.db")
        indexer.init_db(db)
        with indexer.connect(db) as conn:
            self.assertFalse(indexer.get_settings(conn)["onboarded"])
        with indexer.connect(db) as conn:
            saved = indexer.save_settings(conn, {"roots": [self.root]})
            self.assertTrue(saved["onboarded"])
        with indexer.connect(db) as conn:
            saved = indexer.save_settings(conn, {"roots": []})
            self.assertTrue(saved["onboarded"])

    def test_duplicate_listing_hides_copies_and_groups_them(self):
        self.scan()
        all_items = self.projects()["items"]
        self.assertEqual(len(all_items), 2)

        with indexer.connect(self.db) as conn:
            stats = indexer.get_stats(conn)
            groups = indexer.get_duplicate_groups(conn, {"page": 0, "page_size": 20})
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["unique"], 1)
        self.assertEqual(stats["duplicate_saved"], 1)
        self.assertEqual(stats["duplicate_groups"], 1)
        self.assertEqual(stats["duplicates"], 2)

        unique = self.projects(dedupe="1")
        self.assertEqual(unique["total"], 1)
        kept = unique["items"][0]
        self.assertTrue(kept["path"].endswith("Techno/Track A.flp"))

        self.assertEqual(groups["total"], 1)
        self.assertEqual(groups["copies"], 2)
        self.assertEqual(groups["wasted"], kept["size"])
        group = groups["groups"][0]
        self.assertEqual(group["count"], 2)
        self.assertEqual(group["keep"]["path"], kept["path"])
        self.assertEqual(len(group["copies"]), 1)

        # Een favoriet exemplaar wordt het getoonde exemplaar.
        copy = next(item for item in all_items if item["path"].endswith("House/Track A copy.flp"))
        indexer.toggle_favorite(self.db, copy["id"], True)
        self.assertEqual(self.projects(dedupe="1")["items"][0]["id"], copy["id"])

    def test_dedupe_key_column_is_the_expression_and_changes_nothing(self):
        """De dedupe-kolom met index moet precies dezelfde uitkomsten geven.

        De expressie is wat de queries gebruikten vóór de kolom bestond — en wat
        ze nog gebruiken op een SQLite dat geen generated columns kan — dus deze
        vergelijking dekt ook dat vangnet.
        """
        # Een derde project met een eigen bestandsgrootte krijgt geen hash, zodat
        # ook het tweede deel van de sleutel ('id:' || id) meetelt.
        self.write("House/Solo track.flp", project_blob(title="Solo track", tempo=100.0))
        self.scan()
        expression = "COALESCE(p.hash, 'id:' || p.id)"
        params = (
            {"dedupe": "1"},
            {"dedupe": "1", "page_size": 1, "sort": "bpm"},
            {"dedupe": "1", "q": "Track"},
            {"dedupe": "1", "hide_autosaves": "1"},
            {"dedupe": "1", "collection": "unheard"},
            {"dedupe": "1", "label": "none"},
            {},
        )
        with indexer.connect(self.db) as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_xinfo(projects)")}
            self.assertIn("dedupe_key", columns)
            self.assertEqual(indexer.DEDUPE_KEY, "p.dedupe_key")
            self.assertTrue(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'idx_projects_dedupe'"
            ).fetchone())
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM projects p "
                    "WHERE p.dedupe_key <> COALESCE(p.hash, 'id:' || p.id)"
                ).fetchone()[0],
                0,
            )
            self.assertGreater(
                conn.execute("SELECT COUNT(*) FROM projects WHERE hash IS NULL").fetchone()[0],
                0,
                "de fixture heeft ook een project zonder hash nodig",
            )

            def snapshot(key):
                with mock.patch.object(indexer, "DEDUPE_KEY", key):
                    return {
                        "projects": [indexer.query_projects(conn, dict(item)) for item in params],
                        "stats": indexer.get_stats(conn),
                        "facets": indexer.get_facets(conn),
                        "labels": indexer.list_labels(conn),
                        "collections": indexer.collection_counts(conn),
                    }

            def winners(key):
                return {
                    row[0] for row in conn.execute(
                        "SELECT id FROM (SELECT p.id, ROW_NUMBER() OVER (PARTITION BY "
                        f"{key} ORDER BY p.favorite DESC, p.mtime ASC, LENGTH(p.path), "
                        "p.path COLLATE NOCASE, p.id) AS rank FROM projects p) p "
                        "WHERE p.rank = 1"
                    )
                }

            self.assertEqual(snapshot(expression), snapshot("p.dedupe_key"))
            self.assertEqual(winners(expression), winners("p.dedupe_key"))

            # De relaxmodus kiest uit dezelfde verzameling, ook met uitsluitingen.
            for key in (expression, "p.dedupe_key"):
                with mock.patch.object(indexer, "DEDUPE_KEY", key):
                    for _ in range(10):
                        picked = indexer.random_project(conn, {"exclude": "1,2"})
                        if picked is not None:
                            self.assertIn(picked["id"], winners("p.dedupe_key"))

    def test_labels_seeded_assign_filter_and_propagate(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            data = indexer.list_labels(conn)
        self.assertEqual(
            [label["name"] for label in data["labels"]],
            [
                "Done", "Good", "Potential", "Not good",
                "Own beat good", "Own beat bad",
                "Revisit", "FIREEE",
            ],
        )
        self.assertEqual(data["unlabeled"], 1)

        items = self.projects()["items"]
        track = next(item for item in items if item["path"].endswith("Techno/Track A.flp"))
        copy = next(item for item in items if item["path"].endswith("House/Track A copy.flp"))
        af = data["labels"][0]

        result = indexer.set_project_label(self.db, copy["id"], af["id"])
        self.assertEqual(result["label"]["name"], "Done")
        with indexer.connect(self.db) as conn:
            detail = indexer.get_project(conn, track["id"])
            labels = indexer.list_labels(conn)
            folders = indexer.get_project_folders(conn, {})
        # De kopie en het origineel delen inhoud en dus dezelfde locatie.
        self.assertEqual(detail["label"]["name"], "Done")
        self.assertEqual(labels["labels"][0]["count"], 1)
        self.assertEqual(labels["unlabeled"], 0)
        self.assertEqual(self.projects(label=str(af["id"]), dedupe="1")["total"], 1)
        self.assertEqual(self.projects(label="none")["total"], 0)
        techno = next(item for item in folders["items"] if item["path"].endswith("Techno"))
        self.assertEqual(techno["labels"][0]["name"], "Done")

        # Een hele map labelen werkt ook, en blijft binnen de validatie.
        updated = indexer.set_folder_label(
            self.db, os.path.join(self.root, "Techno"), data["labels"][1]["id"]
        )
        self.assertEqual(updated, 1)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.get_project(conn, copy["id"])["label"]["name"], "Good")
            with self.assertRaises(ValueError):
                indexer.create_label(conn, {"name": "", "color": "#123456"})
            with self.assertRaises(ValueError):
                indexer.create_label(conn, {"name": "Dubbel", "color": "rood"})
            with self.assertRaises(ValueError):
                indexer.create_label(conn, {"name": "Done", "color": "#123456"})
            created = indexer.create_label(conn, {"name": "Uitzoeken", "color": "#B39DFF"})
            self.assertEqual(created["color"], "#b39dff")
            self.assertTrue(indexer.update_label(conn, created["id"], {"name": "Later"}))
            with self.assertRaises(ValueError):
                indexer.update_label(conn, created["id"], {"color": "blauw"})
            self.assertTrue(indexer.delete_label(conn, created["id"]))

        self.assertIsNone(indexer.set_project_label(self.db, 99999, af["id"]))
        with self.assertRaises(ValueError):
            indexer.set_project_label(self.db, track["id"], 99999)

        indexer.set_project_label(self.db, track["id"], None)
        with indexer.connect(self.db) as conn:
            self.assertIsNone(indexer.get_project(conn, copy["id"])["label"])
            self.assertEqual(indexer.list_labels(conn)["unlabeled"], 1)
            # Er blijft altijd minstens één locatie over om uit te kiezen.
            remaining = indexer.list_labels(conn)["labels"]
            for label in remaining[1:]:
                self.assertTrue(indexer.delete_label(conn, label["id"]))
            with self.assertRaises(ValueError):
                indexer.delete_label(conn, remaining[0]["id"])

    def test_new_default_labels_are_added_once(self):
        # Doe alsof de index van vóór de aanvulling is: alleen de vier oude
        # locaties, een hernoemde locatie en nog geen marker.
        with indexer.connect(self.db) as conn:
            conn.execute("DELETE FROM labels WHERE name LIKE 'Own beat%'")
            conn.execute("DELETE FROM labels WHERE name IN ('Nakijken', 'FIREEE')")
            conn.execute("DELETE FROM meta WHERE key = 'labels_defaults'")
            conn.execute("UPDATE labels SET name = 'Keep' WHERE name = 'Not good'")
            conn.commit()

        indexer.init_db(self.db)
        with indexer.connect(self.db) as conn:
            names = [
                row["name"]
                for row in conn.execute("SELECT name FROM labels ORDER BY position, id")
            ]
        self.assertEqual(names, [
            "Done", "Good", "Potential", "Keep",
            "Own beat good", "Own beat bad",
            "Revisit", "FIREEE",
        ])

        # Een tweede start voegt niets toe en maakt een verwijderde locatie
        # niet opnieuw aan.
        with indexer.connect(self.db) as conn:
            conn.execute("DELETE FROM labels WHERE name = 'Own beat bad'")
            conn.commit()
        indexer.init_db(self.db)
        with indexer.connect(self.db) as conn:
            names = [row["name"] for row in conn.execute("SELECT name FROM labels")]
        self.assertEqual(len(names), 7)
        self.assertNotIn("Own beat bad", names)

    def test_bulk_label_and_favorite(self):
        self.scan()
        items = self.projects()["items"]
        ids = [item["id"] for item in items]
        self.assertEqual(len(ids), 2)
        with indexer.connect(self.db) as conn:
            labels = indexer.list_labels(conn)
        goed = next(label for label in labels["labels"] if label["name"] == "Good")

        self.assertEqual(indexer.set_projects_label(self.db, ids, goed["id"]), 2)
        with indexer.connect(self.db) as conn:
            self.assertTrue(
                all(indexer.get_project(conn, pid)["label"]["name"] == "Good" for pid in ids)
            )
            self.assertEqual(indexer.list_labels(conn)["unlabeled"], 0)
        self.assertEqual(self.projects(label="none")["total"], 0)
        self.assertEqual(self.projects(favorite="1")["total"], 0)

        self.assertEqual(indexer.set_projects_favorite(self.db, ids, True), 2)
        self.assertEqual(self.projects(favorite="1")["total"], 2)
        self.assertEqual(indexer.set_projects_favorite(self.db, ids[:1], False), 1)
        self.assertEqual(self.projects(favorite="1")["total"], 1)

        indexer.set_projects_label(self.db, ids, None)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.list_labels(conn)["unlabeled"], 1)
        with self.assertRaises(ValueError):
            indexer.set_projects_label(self.db, [], goed["id"])
        with self.assertRaises(ValueError):
            indexer.set_projects_label(self.db, ["x"], goed["id"])
        with self.assertRaises(ValueError):
            indexer.set_projects_label(self.db, ids, 99999)
        with self.assertRaises(ValueError):
            indexer.set_projects_favorite(self.db, 12, True)

    def test_folder_sizes_group_backup_and_exclusive_nesting(self):
        album = os.path.join(self.root, "Album", "Song")
        self.write("Album/Song/Main.flp", self.blob)
        self.write("Album/Song/Backup/Main (autosaved).flp", project_blob(title="Song", tempo=100.0))
        self.write("Album/Song/Audio/take.wav", b"RIFF" + b"\x00" * 900)
        self.write("Album/Song/Old/old.flp", project_blob(title="Old", tempo=90.0))
        self.scan()

        sizes = {
            name: os.path.getsize(os.path.join(album, name))
            for name in ("Main.flp", "Backup/Main (autosaved).flp", "Old/old.flp", "Audio/take.wav")
        }
        with indexer.connect(self.db) as conn:
            data = indexer.get_project_folders(conn, {})
            measured = indexer.get_project_folders(conn, {"sort": "audio"})

        folders = {item["path"]: item for item in data["items"]}
        song = folders[album]
        self.assertEqual(song["projects"], 2)
        self.assertEqual(song["files"], 3)
        self.assertEqual(song["audio_files"], 1)
        self.assertEqual(song["audio_size"], sizes["Audio/take.wav"])
        # De geneste projectmap Old telt niet dubbel mee in Song.
        self.assertEqual(song["size"], sizes["Main.flp"] + sizes["Backup/Main (autosaved).flp"] + sizes["Audio/take.wav"])
        self.assertEqual(folders[os.path.join(album, "Old")]["size"], sizes["Old/old.flp"])
        self.assertTrue(data["summary"]["measured"])
        # Grootste map eerst, en sorteren op audio werkt ook.
        self.assertEqual(data["items"][0]["path"], album)
        self.assertEqual(measured["items"][0]["path"], album)

    def test_reassessment_after_ten_opens_or_two_months(self):
        self.scan()
        items = self.projects()["items"]
        track = next(item for item in items if item["path"].endswith("Techno/Track A.flp"))
        with indexer.connect(self.db) as conn:
            labels = indexer.list_labels(conn)["labels"]
            detail = indexer.get_project(conn, track["id"])
        self.assertEqual(detail["prompt_reason"], "nieuw")
        self.assertEqual(detail["opens"], 0)

        indexer.set_project_label(self.db, track["id"], labels[0]["id"])
        for _ in range(9):
            opened = indexer.increment_open(self.db, track["id"])
        self.assertEqual(opened["opens"], 9)
        self.assertIsNone(opened["prompt_reason"])

        opened = indexer.increment_open(self.db, track["id"])
        self.assertEqual(opened["opens"], 10)
        self.assertEqual(opened["opens_since"], 10)
        self.assertEqual(opened["prompt_reason"], "opens")

        # Opnieuw beoordelen zet de teller terug.
        indexer.set_project_label(self.db, track["id"], labels[1]["id"])
        with indexer.connect(self.db) as conn:
            detail = indexer.get_project(conn, track["id"])
            self.assertIsNone(detail["prompt_reason"])
            self.assertEqual(detail["opens_since"], 0)
            self.assertIsNotNone(detail["labeled_at"])

        # Ouder dan twee maanden vraagt opnieuw, recenter niet.
        old = indexer._months_before(time.time(), 3)
        with indexer.connect(self.db) as conn:
            conn.execute("UPDATE projects SET labeled_at = ? WHERE id = ?", (old, track["id"]))
            conn.commit()
            self.assertEqual(indexer.get_project(conn, track["id"])["prompt_reason"], "stale")
            conn.execute(
                "UPDATE projects SET labeled_at = ? WHERE id = ?",
                (indexer._months_before(time.time(), 1), track["id"]),
            )
            conn.commit()
            self.assertIsNone(indexer.get_project(conn, track["id"])["prompt_reason"])

        self.assertIsNone(indexer.increment_open(self.db, 99999))

    def test_collect_folder_sizes_without_rescan(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            conn.execute("DELETE FROM folders")
            conn.commit()
            self.assertFalse(indexer.get_project_folders(conn, {})["summary"]["measured"])

        result = indexer.collect_folder_sizes(self.db)
        self.assertGreater(result["dirs"], 0)
        self.assertEqual(result["errors"], [])
        with indexer.connect(self.db) as conn:
            data = indexer.get_project_folders(conn, {})
        techno = next(item for item in data["items"] if item["path"].endswith("Techno"))
        self.assertEqual(techno["files"], 2)
        self.assertEqual(techno["audio_files"], 1)
        self.assertTrue(data["summary"]["measured"])

    def test_page_size_and_paging(self):
        self.scan()
        page = self.projects(page=0, page_size=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["items"]), 1)
        second = self.projects(page=1, page_size=1)
        self.assertEqual(len(second["items"]), 1)
        self.assertNotEqual(page["items"][0]["id"], second["items"][0]["id"])



    def test_missing_samples_are_grouped_by_name_and_link_survives_a_scan(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            before = indexer.missing_samples(conn)
        self.assertEqual([entry["file"] for entry in before["names"]], ["snare.wav"])
        # Hetzelfde bestand ontbreekt in beide projecten (het origineel en de kopie).
        self.assertEqual(before["names"][0]["projects"], 2)
        self.assertEqual(before["linked"], 0)

        found = os.path.join(self.tmp.name, "Found", "deep")
        os.makedirs(found)
        with open(os.path.join(found, "SNARE.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 128)
        with indexer.connect(self.db) as conn:
            result = indexer.link_sample_folder(conn, SAMPLES[1], os.path.join(self.tmp.name, "Found"))
        self.assertEqual(result["names"], 1)
        self.assertEqual(result["projects"], 2)
        self.assertTrue(result["linked"][0]["path"].endswith("SNARE.wav"))

        with indexer.connect(self.db) as conn:
            after = indexer.missing_samples(conn)
            self.assertEqual(after["names"], [])
            links = indexer.linked_samples(conn)
            missing = conn.execute(
                "SELECT COUNT(*) FROM samples WHERE status = 'missing'"
            ).fetchone()[0]
        self.assertEqual(missing, 0)
        self.assertIn("snare.wav", links)

        # Een nieuw project met hetzelfde sample vindt de koppeling bij de
        # volgende scan, ook al staat het bestand buiten de samplemappen.
        self.write("Techno/Second.flp", project_blob(
            title="Second", samples=(SAMPLES[1],),
        ))
        self.scan()
        second = next(
            item for item in self.projects(q="Second")["items"] if item["title"] == "Second"
        )
        self.assertEqual(second["samples_missing"], 0)

    def test_lists_hold_projects_and_filter_the_index(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            first = indexer.create_list(conn, "Shortlist")
            self.assertTrue(first["created"])
            again = indexer.create_list(conn, "  shortlist ")
            self.assertEqual(again["id"], first["id"])
            self.assertFalse(again["created"])
            self.assertEqual(again["name"], "Shortlist")

            ids = [row["id"] for row in conn.execute("SELECT id FROM projects")]
            self.assertEqual(len(ids), 2)
            result = indexer.update_list_items(conn, first["id"], ids[1:], "add")
            self.assertEqual(result["added"], ids[1:])
            self.assertEqual(result["count"], 1)
            self.assertEqual(indexer.query_projects(conn, {"list": str(first["id"])})["total"], 1)
            self.assertEqual(indexer.list_lists(conn)[0]["count"], 1)

            # Eén project dat niet bestaat wordt overgeslagen, geen fout.
            missing = indexer.update_list_items(conn, first["id"], [999999], "add")
            self.assertEqual(missing["added"], [])
            self.assertEqual(missing["count"], 1)

            toggled = indexer.update_list_items(conn, first["id"], ids[1:], "toggle")
            self.assertEqual(toggled["removed"], ids[1:])
            self.assertEqual(indexer.query_projects(conn, {"list": str(first["id"])})["total"], 0)

            self.assertTrue(indexer.delete_list(conn, first["id"]))
            self.assertFalse(indexer.delete_list(conn, first["id"]))
            self.assertEqual(indexer.list_lists(conn), [])
            with self.assertRaises(ValueError):
                indexer.create_list(conn, "   ")
            with self.assertRaises(ValueError):
                indexer.update_list_items(conn, 4242, ids, "add")

    def test_a_whole_sample_library_is_linked_in_one_go(self):
        self.scan()
        library = os.path.join(self.tmp.name, "Library2", "Kicks")
        os.makedirs(library)
        for name in ("snare.wav", "kick.wav", "unrelated.wav"):
            with open(os.path.join(library, name), "wb") as fh:
                fh.write(b"RIFF" + b"\x00" * 32)
        with indexer.connect(self.db) as conn:
            before = conn.execute(
                "SELECT s.path_id AS path_id FROM samples s "
                "JOIN sample_names n ON n.id = s.name_id WHERE n.raw = ?",
                (SAMPLES[0],),
            ).fetchone()["path_id"]
            result = indexer.link_sample_folder_all(conn, os.path.join(self.tmp.name, "Library2"))
            self.assertEqual(result["names"], 1)
            self.assertEqual(result["projects"], 2)
            after = conn.execute(
                "SELECT s.path_id AS path_id FROM samples s "
                "JOIN sample_names n ON n.id = s.name_id WHERE n.raw = ?",
                (SAMPLES[0],),
            ).fetchone()["path_id"]
            # Wat al gevonden was blijft waar het is.
            self.assertEqual(before, after)
            self.assertEqual(indexer.missing_samples(conn)["total"], 0)

        with indexer.connect(self.db) as conn:
            empty = os.path.join(self.tmp.name, "Leeg")
            os.makedirs(empty)
            with self.assertRaises(ValueError):
                indexer.link_sample_folder_all(conn, empty)

    def test_missing_samples_are_found_by_themselves(self):
        self.scan()
        home = os.path.join(self.tmp.name, "home")
        found_in = os.path.join(home, "Splice", "sounds", "packs", "Drums")
        os.makedirs(found_in)
        with open(os.path.join(found_in, "SNARE.WAV"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 32)
        os.makedirs(os.path.join(home, "Music", "Splice"))  # bestaat, maar leeg
        with indexer.connect(self.db) as conn:
            # Deze test gaat over de mappen in de eigen omgeving, niet over een
            # FL Studio die toevallig op deze Mac in /Applications staat.
            with mock.patch.object(indexer.sys, "platform", "linux"):
                folders = indexer.sample_search_folders({"roots": [], "sample_roots": []}, home=home)
                self.assertEqual(folders, [os.path.join(home, "Splice"), os.path.join(home, "Music")])
                # Een map binnen een map die al op de lijst staat, telt niet dubbel.
                nested = indexer.sample_search_folders({"roots": [home], "sample_roots": []}, home=home)
                self.assertEqual(nested, [home])
            result = indexer.link_samples_auto(conn, folders)
            self.assertEqual(result["names"], 1)
            self.assertEqual(result["projects"], 2)
            self.assertEqual(indexer.missing_samples(conn)["total"], 0)
            again = indexer.link_samples_auto(conn, folders)
            self.assertEqual(again["names"], 0)

    def test_linking_a_name_that_is_not_in_the_folder_is_refused(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            with self.assertRaises(ValueError):
                indexer.link_sample_folder(conn, SAMPLES[1], self.library)
            with self.assertRaises(ValueError):
                indexer.link_sample_folder(
                    conn, SAMPLES[1], os.path.join(self.tmp.name, "does-not-exist")
                )
            self.assertEqual(indexer.missing_samples(conn)["total"], 1)

class SoundQueryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.library = os.path.join(self.tmp.name, "Library")
        self.db = os.path.join(self.tmp.name, "index.db")
        os.makedirs(os.path.join(self.library, "?kick"))
        os.makedirs(os.path.join(self.library, "Samples", "?808 bass"))
        os.makedirs(os.path.join(self.library, "Samples", "Drums"))
        indexer.init_db(self.db)
        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, {"roots": [self.library], "sample_roots": [], "mappings": []})

    def terms(self):
        with indexer.connect(self.db) as conn:
            return {
                row["term"]: row["dir"]
                for row in conn.execute("SELECT term, dir FROM sound_queries")
            }

    def test_collects_question_mark_folders(self):
        result = indexer.collect_sound_queries(self.db)
        self.assertEqual(result["queries"], 2)
        self.assertEqual(sorted(self.terms()), ["808 bass", "kick"])
        self.assertTrue(self.terms()["kick"].endswith("?kick"))

    def test_removed_folder_disappears_but_unreachable_root_keeps_it(self):
        indexer.collect_sound_queries(self.db)
        shutil.rmtree(os.path.join(self.library, "?kick"))
        indexer.collect_sound_queries(self.db)
        self.assertEqual(sorted(self.terms()), ["808 bass"])

        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, {"roots": [os.path.join(self.tmp.name, "weg")]})
        result = indexer.collect_sound_queries(self.db)
        self.assertEqual(sorted(self.terms()), ["808 bass"], "niet-gemounte share mag termen niet wissen")
        self.assertTrue(any("not reachable" in error for error in result["errors"]))

    def test_matches_need_all_words_and_prefer_a_prefix(self):
        indexer.collect_sound_queries(self.db)
        with indexer.connect(self.db) as conn:
            for name in ("snare 808.wav", "Kick 808 hard.wav", "808 kick loop.wav", "kick.wav"):
                conn.execute(
                    "INSERT INTO audio_files(path, root, dir, name, size, mtime, duration, format, scanned_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (os.path.join(self.library, name), self.library, self.library,
                     name, 100, 1.0, 2.5, "wav", time.time()),
                )
            conn.commit()
            kick = indexer.query_sound_matches(conn, "kick")
            both = indexer.query_sound_matches(conn, "kick 808")
            overview = indexer.sound_queries_overview(conn)

        self.assertEqual(kick["total"], 3)
        self.assertTrue(all("kick" in item["name"].lower() for item in kick["items"]))
        self.assertEqual(both["total"], 2)
        self.assertTrue(both["items"][0]["name"].lower().startswith("kick 808"))
        self.assertEqual([item["term"] for item in overview["terms"]], ["808 bass", "kick"])
        self.assertEqual(overview["audio_total"], 4)

    def test_overview_previews_only_a_few_matches(self):
        with indexer.connect(self.db) as conn:
            for index in range(9):
                conn.execute(
                    "INSERT INTO audio_files(path, root, dir, name, size, mtime, duration, format, scanned_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (os.path.join(self.library, f"kick {index}.wav"), self.library, self.library,
                     f"kick {index}.wav", 100, 1.0, 1.0, "wav", time.time()),
                )
            conn.commit()
        indexer.collect_sound_queries(self.db)
        with indexer.connect(self.db) as conn:
            term = indexer.sound_queries_overview(conn, preview=4)["terms"][1]
        self.assertEqual(term["term"], "kick")
        self.assertEqual(term["total"], 9)
        self.assertEqual(len(term["items"]), 4)


    def test_equal_names_keep_a_stable_order(self):
        with indexer.connect(self.db) as conn:
            for root in ("One", "Two", "Three"):
                conn.execute(
                    "INSERT INTO audio_files(path, root, dir, name, size, mtime, duration, format, scanned_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (os.path.join(self.library, root, "kick.wav"), self.library,
                     os.path.join(self.library, root), "kick.wav", 100, 1.0, 1.0,
                     "wav", time.time()),
                )
            conn.commit()
            first = [(item["id"], item["path"]) for item in
                     indexer.query_sound_matches(conn, "kick", 0, 2)["items"]]
            second = [(item["id"], item["path"]) for item in
                      indexer.query_sound_matches(conn, "kick", 1, 2)["items"]]
            again = [(item["id"], item["path"]) for item in
                     indexer.query_sound_matches(conn, "kick", 0, 2)["items"]]
        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 1)
        self.assertFalse({path for _, path in first} & {path for _, path in second})
        self.assertEqual(first, again)

    def test_matches_page_past_two_hundred(self):
        indexer.collect_sound_queries(self.db)
        with indexer.connect(self.db) as conn:
            conn.executemany(
                "INSERT INTO audio_files(path, root, dir, name, size, mtime, duration, format, scanned_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(os.path.join(self.library, f"kick {index:03}.wav"), self.library,
                  self.library, f"kick {index:03}.wav", 100, 1.0, 1.0, "wav", time.time())
                 for index in range(260)],
            )
            conn.commit()
            first = indexer.query_sound_matches(conn, "kick", 0, 200)
            second = indexer.query_sound_matches(conn, "kick", 1, 200)
            tail = indexer.query_sound_matches(conn, "kick", 2, 200)
        self.assertEqual(first["total"], 260)
        self.assertEqual(len(first["items"]), 200)
        self.assertEqual(len(second["items"]), 60)
        self.assertEqual(tail["items"], [])
        paths = {item["path"] for item in first["items"]}
        self.assertFalse(paths & {item["path"] for item in second["items"]})


class IndexMaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)

    def test_a_locked_index_does_not_block_opening_a_project(self):
        # Een lopende scan houdt de schrijflock even vast. De opening telt dan
        # niet mee, maar het project moet wel gewoon opengaan.
        with indexer.connect(self.db) as conn:
            cur = conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime) "
                "VALUES(?, 'flp', ?, ?, ?, 10, 1.0)",
                (os.path.join(self.tmp.name, "Song.flp"), self.tmp.name, "Song.flp", self.tmp.name),
            )
            project_id = cur.lastrowid
            conn.commit()
        writer = indexer.connect(self.db)
        try:
            writer.execute("BEGIN IMMEDIATE")
            with mock.patch.object(indexer, "BUSY_TIMEOUT_MS", 40):
                opened = indexer.increment_open(self.db, project_id)
            writer.rollback()
        finally:
            writer.close()
        self.assertIsNotNone(opened)
        self.assertEqual(opened["id"], project_id)

    def test_old_sample_table_is_migrated_to_ids(self):
        # Index van vóór de normalisatie: raw en resolved staan in elke rij.
        legacy = os.path.join(self.tmp.name, "legacy.db")
        conn = sqlite3.connect(legacy)
        conn.executescript(
            """
            CREATE TABLE labels (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                                 color TEXT NOT NULL, position INTEGER NOT NULL DEFAULT 0, created_at REAL);
            CREATE TABLE projects (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, kind TEXT NOT NULL DEFAULT 'flp',
                root TEXT NOT NULL, name TEXT NOT NULL, dir TEXT NOT NULL, size INTEGER NOT NULL, mtime REAL NOT NULL,
                category TEXT, tempo REAL, hash TEXT, favorite INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE samples (id INTEGER PRIMARY KEY,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                raw TEXT NOT NULL, status TEXT NOT NULL, resolved TEXT, UNIQUE (project_id, raw));
            INSERT INTO projects(id, path, root, name, dir, size, mtime)
                VALUES (1, '/p/een.flp', '/p', 'een.flp', '/p', 10, 1.0),
                       (2, '/p/twee.flp', '/p', 'twee.flp', '/p', 10, 1.0);
            INSERT INTO samples(project_id, raw, status, resolved) VALUES
                (1, 'D:\\Samples\\kick.wav', 'ok', '/lib/kick.wav'),
                (2, 'D:\\Samples\\kick.wav', 'ok', '/lib/kick.wav'),
                (2, 'D:\\Samples\\snare.wav', 'missing', NULL);
            """
        )
        conn.commit()
        conn.close()

        indexer.init_db(legacy)
        with indexer.connect(legacy) as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(samples)")}
            self.assertEqual(columns, {"project_id", "name_id", "status", "path_id"})
            # Dezelfde naam staat er nu één keer in, met twee verwijzingen.
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sample_names").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sample_paths").fetchone()[0], 1)
            rows = conn.execute(
                "SELECT project_id, status FROM samples ORDER BY project_id, name_id"
            ).fetchall()
            self.assertEqual([tuple(row) for row in rows], [(1, "ok"), (2, "ok"), (2, "missing")])
            detail = indexer.get_project(conn, 2)
        self.assertEqual(
            {(item["raw"], item["status"], item["resolved"]) for item in detail["samples"]},
            {
                (r"D:\Samples\kick.wav", "ok", "/lib/kick.wav"),
                (r"D:\Samples\snare.wav", "missing", None),
            },
        )

    def test_backup_round_trip_by_path(self):
        with indexer.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO projects(id, path, root, name, dir, size, mtime) "
                "VALUES (1, '/p/een.flp', '/p', 'een.flp', '/p', 10, 1.0)"
            )
            conn.commit()
            goed = next(
                item for item in indexer.list_labels(conn)["labels"] if item["name"] == "Good"
            )
        render = os.path.join(self.tmp.name, "een.wav")
        with open(render, "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 100)
        indexer.set_project_label(self.db, 1, goed["id"])
        indexer.toggle_favorite(self.db, 1, True)
        indexer.set_render_link(self.db, 1, render)
        with indexer.connect(self.db) as conn:
            backup = indexer.export_backup(conn)
        self.assertEqual(backup["app"], "DAWScanner")
        self.assertEqual(len(backup["projects"]), 1)
        item = backup["projects"][0]
        self.assertEqual(item["path"], "/p/een.flp")
        self.assertEqual(item["label"], "Good")
        self.assertTrue(item["favorite"])
        self.assertEqual(item["render"], render)

        # Alles wissen en vanuit de back-up terugzetten.
        with indexer.connect(self.db) as conn:
            conn.execute("UPDATE projects SET label_id = NULL, favorite = 0, linked_render = NULL")
            conn.commit()
        with indexer.connect(self.db) as conn:
            result = indexer.import_backup(conn, backup)
            conn.commit()
            restored = indexer.get_project(conn, 1)
        self.assertEqual(result["projects"], 1)
        self.assertEqual(result["skipped"], 0)
        self.assertTrue(restored["favorite"])
        self.assertEqual(restored["linked_render"], render)
        self.assertEqual(restored["label"]["name"], "Good")

    def test_backup_skips_unknown_paths_and_creates_labels(self):
        with indexer.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO projects(id, path, root, name, dir, size, mtime) "
                "VALUES (1, '/p/een.flp', '/p', 'een.flp', '/p', 10, 1.0)"
            )
            conn.commit()
        payload = {
            "app": "DAWScanner",
            "version": 1,
            "labels": [{"name": "Eigen label", "color": "#123456"}],
            "projects": [
                {"path": "/p/een.flp", "label": "Eigen label"},
                {"path": "/p/bestaat-niet-meer.flp", "label": "Good"},
            ],
        }
        with indexer.connect(self.db) as conn:
            result = indexer.import_backup(conn, payload)
            conn.commit()
            names = [item["name"] for item in indexer.list_labels(conn)["labels"]]
            project = indexer.get_project(conn, 1)
        self.assertEqual(result, {"projects": 1, "skipped": 1, "labels": 1})
        self.assertIn("Eigen label", names)
        self.assertEqual(project["label"]["name"], "Eigen label")

    def test_compact_index_reclaims_space(self):
        with indexer.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO projects(id, path, root, name, dir, size, mtime) "
                "VALUES (1, '/p/een.flp', '/p', 'een.flp', '/p', 10, 1.0)"
            )
            conn.execute("CREATE TABLE ballast(x BLOB)")
            conn.executemany("INSERT INTO ballast VALUES(?)", [(b"x" * 200_000,) for _ in range(40)])
            conn.commit()
            conn.execute("DROP TABLE ballast")
            conn.commit()
        before = os.path.getsize(self.db)
        result = indexer.compact_index(self.db)

        self.assertEqual(result["before"], before)
        self.assertLess(result["after"], before)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.get_stats(conn)["total"], 1)

class ErrorLogTests(unittest.TestCase):
    def test_duplicate_reasons_are_grouped(self):
        log = indexer.ErrorLog()
        for index in range(250):
            log.add(f"/share/map{index}/Bestand.flac", "Invalid argument")
        log.add("/ssd", "map niet bereikbaar (share gemount?)")

        self.assertEqual(log.count, 251, "elke melding telt mee voor de schoon-check")
        self.assertEqual(
            log.entries(),
            [
                "250× Invalid argument (e.g. /share/map0/Bestand.flac)",
                "/ssd: map niet bereikbaar (share gemount?)",
            ],
        )

    def test_single_error_keeps_path_and_reason(self):
        log = indexer.ErrorLog()
        log.add_os(FileNotFoundError(2, "No such file or directory", "/pad/bestand.flp"))
        self.assertEqual(log.entries(), ["/pad/bestand.flp: No such file or directory"])

    def test_entries_are_capped(self):
        log = indexer.ErrorLog()
        for index in range(40):
            log.add(f"/pad{index}", f"error {index}")
        entries = log.entries()

        self.assertEqual(len(entries), indexer.ErrorLog.MAX_GROUPS + 1)
        self.assertIn("other kinds of read errors", entries[-1])


class ContactTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)

    def session(self):
        return indexer.session(self.db)

    def test_a_card_round_trip(self):
        with self.session() as conn:
            created = indexer.create_contact(conn, {
                "name": "Jan de Vries", "role": "Mixer", "email": "jan@studio.nl",
                "phone": "+31 6 1234", "org": "Studio Zuid", "note": "Doet de master",
            })
            self.assertEqual(indexer.list_contacts(conn)["contacts"], [created])
            changed = indexer.update_contact(conn, created["id"], {"email": "jan@zuid.nl"})
            self.assertEqual(changed["email"], "jan@zuid.nl")
            self.assertEqual(changed["name"], "Jan de Vries")
            self.assertEqual(indexer.get_contact(conn, created["id"])["email"], "jan@zuid.nl")
            self.assertTrue(indexer.delete_contact(conn, created["id"]))
            self.assertFalse(indexer.delete_contact(conn, created["id"]))
            self.assertEqual(indexer.list_contacts(conn)["contacts"], [])

    def test_cards_are_sorted_on_name(self):
        with self.session() as conn:
            for name in ("Zola", "anna", "Bo"):
                indexer.create_contact(conn, {"name": name})
            self.assertEqual(
                [card["name"] for card in indexer.list_contacts(conn)["contacts"]],
                ["anna", "Bo", "Zola"],
            )

    def test_a_card_needs_a_name(self):
        with self.session() as conn:
            with self.assertRaises(ValueError):
                indexer.create_contact(conn, {"email": "zonder@naam.nl"})
            with self.assertRaises(ValueError):
                indexer.create_contact(conn, {"name": "   "})
            self.assertEqual(indexer.list_contacts(conn)["contacts"], [])

    def test_an_email_that_is_not_one_is_refused(self):
        with self.session() as conn:
            with self.assertRaises(ValueError):
                indexer.create_contact(conn, {"name": "Puma", "email": "puma-apenstaart"})
            with self.assertRaises(ValueError):
                indexer.create_contact(conn, {"name": "Puma", "email": "puma@example"})
            # Een leeg e-mailveld mag: niet iedereen mailt.
            self.assertEqual(indexer.create_contact(conn, {"name": "Puma"})["email"], "")

    def test_a_field_that_is_not_sent_along_stays_as_it_was(self):
        with self.session() as conn:
            card = indexer.create_contact(conn, {"name": "Jan", "note": "Bel me"})
            changed = indexer.update_contact(conn, card["id"], {"phone": "+31 6 1"})
            self.assertEqual(changed["note"], "Bel me")
            cleared = indexer.update_contact(conn, card["id"], {"note": ""})
            self.assertEqual(cleared["note"], "")
            self.assertIsNone(indexer.update_contact(conn, 999, {"name": "x"}))

    def test_a_vcard_holds_the_whole_card(self):
        card = {"name": "Jan de Vries", "role": "Mixer", "email": "jan@studio.nl",
                "phone": "+31 6 1234", "org": "Studio Zuid", "note": "Doet de master"}
        text = indexer.contact_vcard(card)

        self.assertTrue(text.startswith("BEGIN:VCARD\r\nVERSION:3.0\r\n"))
        self.assertTrue(text.endswith("END:VCARD"))
        self.assertIn("N:de Vries;Jan;;;", text)
        self.assertIn("FN:Jan de Vries", text)
        self.assertIn("ORG:Studio Zuid", text)
        self.assertIn("TITLE:Mixer", text)
        self.assertIn("TEL;TYPE=CELL:+31 6 1234", text)
        self.assertIn("EMAIL;TYPE=INTERNET:jan@studio.nl", text)
        self.assertIn("NOTE:Doet de master", text)

    def test_a_vcard_leaves_out_what_is_empty(self):
        text = indexer.contact_vcard({"name": "Puma", "email": "", "phone": None})
        self.assertNotIn("EMAIL", text)
        self.assertNotIn("TEL", text)
        self.assertIn("N:Puma;;;;", text)

    def test_a_vcard_escapes_comma_semicolon_and_newlines(self):
        text = indexer.contact_vcard({"name": "Puma", "org": "Zuid, afdeling Oost;A",
                                      "note": "Regel 1\nRegel 2"})
        self.assertIn("ORG:Zuid\\, afdeling Oost\\;A", text)
        self.assertIn("NOTE:Regel 1\\nRegel 2", text)
        self.assertEqual(text.count("\r\n"), len(text.split("\r\n")) - 1)

    def test_all_the_cards_fit_in_one_file(self):
        text = indexer.vcards_text([{"name": "Jan"}, {"name": "Puma"}])
        self.assertEqual(text.count("BEGIN:VCARD"), 2)
        self.assertEqual(text.count("END:VCARD"), 2)
        self.assertTrue(text.endswith("\r\n"))
        self.assertEqual(indexer.vcards_text([]), "")

    def test_the_export_folder_round_trip(self):
        with self.session() as conn:
            self.assertEqual(indexer.get_settings(conn)["export_dir"], "")
            folder = os.path.join(self.tmp.name, "export")
            saved = indexer.save_settings(conn, {"export_dir": folder + "/"})
            self.assertEqual(saved["export_dir"], folder)
            self.assertEqual(indexer.get_settings(conn)["export_dir"], folder)
            # Leeg blijft leeg en wordt niet de map van de app zelf.
            self.assertEqual(indexer.save_settings(conn, {"export_dir": ""})["export_dir"], "")
            # Een pad met een ~ erin wordt uitgeklapt, net als de andere mappen.
            indexer.save_settings(conn, {"export_dir": "~/export"})
            self.assertTrue(indexer.get_settings(conn)["export_dir"].startswith("/"))
            self.assertNotIn("~", indexer.get_settings(conn)["export_dir"])

    def test_a_backup_and_restore_leave_the_cards_alone(self):
        # Contactkaarten horen bij de index, niet bij de projectgegevens in een
        # back-up; een herstelde back-up mag ze dus niet wissen.
        with self.session() as conn:
            indexer.create_contact(conn, {"name": "Jan"})
            payload = indexer.export_backup(conn)
            indexer.import_backup(conn, payload)
            self.assertEqual([card["name"] for card in indexer.list_contacts(conn)["contacts"]],
                             ["Jan"])


CODE = "100.64.1.2:8791:" + "a" * 48


class ContactTests(unittest.TestCase):
    """Het adresboek, met de Tailscale-code per kaart."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        indexer.init_db(os.path.join(self.tmp.name, "index.db"))
        self.conn = indexer.connect(os.path.join(self.tmp.name, "index.db"))
        self.addCleanup(self.conn.close)

    def test_a_card_keeps_the_code_but_never_shows_the_key(self):
        contact = indexer.create_contact(self.conn, {"name": "Ana", "tailscale": CODE})
        self.assertEqual(contact["peer"], "100.64.1.2:8791")
        listed = indexer.list_contacts(self.conn)["contacts"][0]
        self.assertEqual(listed["peer"], "100.64.1.2:8791")
        self.assertNotIn("a" * 48, repr(listed), "de sleutel hoort de deur niet uit")

    def test_only_cards_with_a_code_show_up_in_the_peer_list(self):
        indexer.create_contact(self.conn, {"name": "Bo"})
        indexer.create_contact(self.conn, {"name": "Ana", "tailscale": CODE})
        self.assertEqual([contact["name"] for contact in indexer.contacts_with_peer(self.conn)],
                         ["Ana"])

    def test_editing_a_card_keeps_its_code(self):
        contact = indexer.create_contact(self.conn, {"name": "Ana", "tailscale": CODE})
        indexer.update_contact(self.conn, contact["id"], {"name": "Ana Bakker", "role": "Mixer"})
        self.assertEqual(indexer.contact_peer_code(self.conn, contact["id"]), CODE)

    def test_clearing_the_code_keeps_the_card(self):
        contact = indexer.create_contact(self.conn, {"name": "Ana", "tailscale": CODE})
        self.assertTrue(indexer.set_contact_peer(self.conn, contact["id"], ""))
        self.assertIsNone(indexer.contact_peer_code(self.conn, contact["id"]))
        self.assertEqual(len(indexer.list_contacts(self.conn)["contacts"]), 1)

    def test_a_code_and_a_name_both_find_their_card(self):
        contact = indexer.create_contact(self.conn, {"name": "Ana", "tailscale": CODE})
        self.assertEqual(indexer.contact_for_peer(self.conn, CODE)["id"], contact["id"])
        self.assertEqual(indexer.contact_by_name(self.conn, "ana")["id"], contact["id"])

    def test_an_old_address_book_gains_the_column(self):
        self.conn.execute("ALTER TABLE contacts DROP COLUMN tailscale")
        self.conn.commit()
        indexer.init_db(os.path.join(self.tmp.name, "index.db"))
        self.assertEqual(indexer.contacts_with_peer(self.conn), [])


if __name__ == "__main__":
    unittest.main()


class InvalidFilterTests(unittest.TestCase):
    """Een filter met onzin mag de lijst niet laten crashen."""

    def test_non_numeric_bpm_and_label_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "index.db")
            indexer.init_db(db)
            conn = indexer.connect(db)
            try:
                for params in ({"bpm_min": "abc"}, {"bpm_max": "nan"}, {"label": "abc"},
                               {"bpm_min": "abc", "bpm_max": "-5", "label": "x"}):
                    result = indexer.query_projects(conn, params)
                    self.assertEqual(result["total"], 0, params)
            finally:
                conn.close()
