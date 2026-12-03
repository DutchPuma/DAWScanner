"""Onderhoudspagina: de index tegen de schijf en veilige reparaties."""

import http.client
import json
import os
import tempfile
import threading
import time
import unittest

import cleanup
import indexer
import maintenance
from server import create_server


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(self.root)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)

    def project(self, title, path=None, preview="", linked_render="", root=None,
                make_file=True, kind="flp"):
        root = root or self.root
        path = path or os.path.join(root, f"{title}.flp")
        if make_file and path.startswith(root) and root == self.root:
            if kind == "logic":
                os.makedirs(path, exist_ok=True)
            else:
                with open(path, "wb") as handle:
                    handle.write(b"FLhd-test")
        with indexer.session(self.db) as conn:
            cursor = conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime, title, "
                " preview, linked_render) VALUES(?, ?, ?, ?, ?, 0, 0, ?, ?, ?)",
                (path, kind, root, os.path.basename(path), os.path.dirname(path), title,
                 preview, linked_render),
            )
            conn.commit()
            return cursor.lastrowid

    def sample(self, project_id, raw, path, status="ok"):
        with indexer.session(self.db) as conn:
            conn.execute("INSERT OR IGNORE INTO sample_names(raw) VALUES(?)", (raw,))
            conn.execute("INSERT OR IGNORE INTO sample_paths(path) VALUES(?)", (path,))
            name_id = conn.execute("SELECT id FROM sample_names WHERE raw = ?", (raw,)).fetchone()[0]
            path_id = conn.execute("SELECT id FROM sample_paths WHERE path = ?", (path,)).fetchone()[0]
            conn.execute(
                "INSERT INTO samples(project_id, name_id, status, path_id) VALUES(?, ?, ?, ?)",
                (project_id, name_id, status, path_id),
            )
            conn.execute(
                "UPDATE projects SET samples_total = samples_total + 1, "
                "samples_missing = samples_missing + ? WHERE id = ?",
                (1 if status == "missing" else 0, project_id),
            )
            conn.commit()

    def check(self):
        with indexer.session(self.db) as conn:
            return maintenance.check(conn, self.db)

    def repair(self, action, **payload):
        with indexer.session(self.db) as conn:
            return maintenance.repair(conn, self.db, action, payload)

    def test_missing_projects_are_forgotten_without_touching_the_disk(self):
        gone = self.project("Gone", path=os.path.join(self.root, "Gone.flp"))
        os.remove(os.path.join(self.root, "Gone.flp"))
        healthy = self.project("Healthy")
        self.sample(gone, "kick.wav", os.path.join(self.root, "kick.wav"))
        with indexer.session(self.db) as conn:
            conn.execute(
                "INSERT INTO cleanup_items(project_id, project, project_dir, channel, "
                " channel_name, path, name, ext, size, mtime) "
                "VALUES(?, 'Gone', ?, 1, 'Kick', ?, 'kick.wav', '.wav', 10, 0)",
                (gone, self.root, os.path.join(self.root, "kick.wav")),
            )
            conn.commit()

        report = self.check()
        self.assertEqual(report["counts"]["projects"], 1)
        self.assertEqual(report["projects"][0]["id"], gone)
        self.assertEqual(report["projects"][0]["title"], "Gone")

        result = self.repair("forget_projects", ids=[gone, healthy])
        self.assertEqual(result["removed"], 1)
        self.assertEqual(result["skipped"], 1)
        with indexer.session(self.db) as conn:
            ids = {row[0] for row in conn.execute("SELECT id FROM projects")}
            self.assertEqual(ids, {healthy})
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0], 0)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM cleanup_items").fetchone()[0], 0)

    def test_a_broken_render_is_unlinked_but_never_deleted(self):
        empty = os.path.join(self.root, "empty.wav")
        with open(empty, "wb"):
            pass
        broken = self.project("Broken", preview=os.path.join(self.root, "gone.wav"),
                              linked_render=empty)
        healthy_render = os.path.join(self.root, "healthy.wav")
        with open(healthy_render, "wb") as handle:
            handle.write(b"RIFF")
        healthy = self.project("Healthy", preview=healthy_render)

        report = self.check()
        self.assertEqual(report["counts"]["renders"], 2)
        self.assertEqual({item["project_id"] for item in report["renders"]}, {broken})

        result = self.repair("unlink_renders", ids=[broken, healthy])
        self.assertEqual(result["unlinked"], 1)
        self.assertEqual(result["fields"], 2)
        with indexer.session(self.db) as conn:
            row = conn.execute(
                "SELECT preview, linked_render FROM projects WHERE id = ?", (broken,)
            ).fetchone()
            healthy_row = conn.execute(
                "SELECT preview FROM projects WHERE id = ?", (healthy,)
            ).fetchone()
        self.assertEqual(tuple(row), (None, None))
        self.assertEqual(healthy_row[0], healthy_render)
        self.assertTrue(os.path.isfile(empty))
        self.assertTrue(os.path.isfile(healthy_render))

    def test_a_logic_project_bundle_is_not_missing(self):
        bundle = os.path.join(self.root, "Song.logicx")
        project = self.project("Song", path=bundle, kind="logic")
        self.assertTrue(os.path.isdir(bundle))
        report = self.check()
        self.assertEqual(report["counts"]["projects"], 0)
        self.assertEqual(self.repair("forget_projects", ids=[project])["removed"], 0)
        with indexer.session(self.db) as conn:
            self.assertIsNotNone(conn.execute(
                "SELECT 1 FROM projects WHERE id = ?", (project,)).fetchone())

    def test_a_render_under_a_missing_folder_is_not_unlinked(self):
        preview = os.path.join(self.tmp.name, "Disconnected", "render.wav")
        project = self.project("Here", preview=preview)
        report = self.check()
        self.assertEqual(report["counts"]["renders"], 0)
        self.assertEqual(report["counts"]["offline_renders"], 1)
        self.assertEqual(self.repair("unlink_renders", ids=[project])["unlinked"], 0)
        with indexer.session(self.db) as conn:
            row = conn.execute("SELECT preview FROM projects WHERE id = ?", (project,)).fetchone()
        self.assertEqual(row[0], preview)

    def test_a_stale_sample_path_marks_samples_missing(self):
        project = self.project("One")
        gone = os.path.join(self.root, "gone.wav")
        self.sample(project, "gone.wav", gone)
        healthy_path = os.path.join(self.root, "ok.wav")
        with open(healthy_path, "wb") as handle:
            handle.write(b"RIFF")
        self.sample(project, "ok.wav", healthy_path, status="ok")

        report = self.check()
        self.assertEqual(report["counts"]["samples"], 1)
        path_id = report["sample_paths"][0]["path_id"]
        result = self.repair("mark_sample_paths_missing", path_ids=[path_id])
        self.assertEqual(result["paths"], 1)
        self.assertEqual(result["samples"], 1)
        with indexer.session(self.db) as conn:
            rows = {row["raw"]: row for row in conn.execute(
                "SELECT n.raw AS raw, s.status AS status, s.path_id AS path_id "
                "FROM samples s JOIN sample_names n ON n.id = s.name_id "
                "WHERE s.project_id = ?", (project,))}
            missing = conn.execute(
                "SELECT samples_missing FROM projects WHERE id = ?", (project,)
            ).fetchone()[0]
        self.assertEqual(rows["gone.wav"]["status"], "missing")
        self.assertIsNone(rows["gone.wav"]["path_id"])
        self.assertEqual(rows["ok.wav"]["status"], "ok")
        self.assertEqual(missing, 1)
        self.assertFalse(os.path.exists(gone))

    def test_missing_sample_and_plugin_folders_can_be_removed(self):
        samples = os.path.join(self.tmp.name, "Samples")
        os.makedirs(samples)
        gone_samples = os.path.join(self.tmp.name, "Old Samples")
        gone_plugins = os.path.join(self.tmp.name, "Old Plugins")
        with indexer.session(self.db) as conn:
            indexer.save_settings(conn, {
                "roots": [self.root], "sample_roots": [samples, gone_samples],
                "plugin_dirs": [gone_plugins],
            })

        report = self.check()
        self.assertEqual({item["path"] for item in report["settings_paths"]},
                         {gone_samples, gone_plugins})

        removed_samples = self.repair("remove_setting_paths", key="sample_roots",
                                      paths=[gone_samples])
        removed_plugins = self.repair("remove_setting_paths", key="plugin_dirs",
                                      paths=[gone_plugins])
        self.assertEqual(removed_samples["removed"], 1)
        self.assertEqual(removed_plugins["removed"], 1)
        with indexer.session(self.db) as conn:
            settings = indexer.get_settings(conn)
        self.assertEqual(settings["sample_roots"], [samples])
        self.assertEqual(settings["plugin_dirs"], [])
        self.assertFalse(os.path.exists(gone_samples))

    def test_a_plugin_folder_on_a_missing_disk_is_reported(self):
        plugin = os.path.join(self.tmp.name, "Disconnected", "Plugins")
        with indexer.session(self.db) as conn:
            indexer.save_settings(conn, {"plugin_dirs": [plugin]})
        report = self.check()
        self.assertEqual(report["settings_paths"], [])
        self.assertEqual(report["offline_roots"][0]["path"], plugin)
        self.assertEqual(report["offline_roots"][0]["kind"], "plugins")
        self.assertFalse(os.path.exists(plugin))

    def test_the_export_folder_can_be_created_from_the_check(self):
        export = os.path.join(self.tmp.name, "Export")
        with indexer.session(self.db) as conn:
            indexer.save_settings(conn, {"export_dir": export})
        report = self.check()
        self.assertEqual(report["export"]["state"], "missing")
        self.assertTrue(report["export"]["creatable"])
        self.assertEqual(report["counts"]["export"], 1)

        self.assertEqual(self.repair("create_export_dir")["created"], True)
        self.assertTrue(os.path.isdir(export))
        self.assertEqual(self.check()["export"]["state"], "ok")
        self.assertEqual(self.repair("create_export_dir")["created"], False)

        with indexer.session(self.db) as conn:
            indexer.save_settings(conn, {"export_dir": ""})
        self.assertEqual(self.check()["export"]["state"], "unset")
        with self.assertRaises(ValueError):
            self.repair("create_export_dir")

    def test_an_unreachable_root_is_never_forgotten(self):
        offline_root = os.path.join(self.tmp.name, "External")
        project = self.project("Away", path=os.path.join(offline_root, "Away.flp"),
                               root=offline_root,
                               preview=os.path.join(offline_root, "Away.wav"))
        self.assertEqual(self.check()["counts"]["projects"], 0)
        self.assertEqual(self.check()["counts"]["renders"], 0)
        report = self.check()
        self.assertEqual(report["counts"]["offline_projects"], 1)
        self.assertEqual(report["offline_roots"][0]["path"], offline_root)
        result = self.repair("forget_projects", ids=[project])
        self.assertEqual(result["removed"], 0)
        self.assertEqual(result["skipped"], 1)
        with indexer.session(self.db) as conn:
            self.assertIsNotNone(conn.execute(
                "SELECT 1 FROM projects WHERE id = ?", (project,)).fetchone())

    def test_a_project_in_a_missing_subfolder_is_not_forgotten(self):
        nested = os.path.join(self.root, "Unplugged", "Song.flp")
        project = self.project("Nested", path=nested, make_file=False)
        report = self.check()
        self.assertEqual(report["counts"]["projects"], 0)
        self.assertEqual(report["counts"]["offline_projects"], 1)
        self.assertEqual(self.repair("forget_projects", ids=[project])["removed"], 0)
        with indexer.session(self.db) as conn:
            self.assertIsNotNone(conn.execute(
                "SELECT 1 FROM projects WHERE id = ?", (project,)).fetchone())

    def test_a_sample_in_a_missing_subfolder_is_not_marked(self):
        project = self.project("Here")
        path = os.path.join(self.root, "Unplugged", "kick.wav")
        self.sample(project, "nested.wav", path)
        with indexer.session(self.db) as conn:
            path_id = conn.execute(
                "SELECT id FROM sample_paths WHERE path = ?", (path,)).fetchone()[0]
        report = self.check()
        self.assertEqual(report["counts"]["samples"], 0)
        self.assertEqual(report["counts"]["offline_samples"], 1)
        self.assertEqual(self.repair("mark_sample_paths_missing",
                                     path_ids=[path_id])["paths"], 0)
        with indexer.session(self.db) as conn:
            row = conn.execute(
                "SELECT status, path_id FROM samples WHERE project_id = ?", (project,)
            ).fetchone()
        self.assertEqual(tuple(row), ("ok", path_id))

    def test_a_sample_under_an_unreachable_folder_is_left_alone(self):
        offline_root = os.path.join(self.tmp.name, "Unplugged")
        project = self.project("Here")
        sample_path = os.path.join(offline_root, "kick.wav")
        self.sample(project, "kick.wav", sample_path)
        with indexer.session(self.db) as conn:
            indexer.save_settings(conn, {"sample_roots": [offline_root]})
            path_id = conn.execute(
                "SELECT id FROM sample_paths WHERE path = ?", (sample_path,)
            ).fetchone()[0]
        report = self.check()
        self.assertEqual(report["counts"]["samples"], 0)
        self.assertEqual(report["counts"]["offline_samples"], 1)
        self.assertEqual(self.repair("mark_sample_paths_missing",
                                     path_ids=[path_id])["paths"], 0)
        with indexer.session(self.db) as conn:
            row = conn.execute(
                "SELECT status, path_id FROM samples WHERE project_id = ?", (project,)
            ).fetchone()
        self.assertEqual(tuple(row), ("ok", path_id))

    @unittest.skipUnless(os.name == "posix", "mode bits are a POSIX check")
    def test_the_export_folder_is_not_offered_under_a_read_only_parent(self):
        parent = os.path.join(self.tmp.name, "Locked")
        os.makedirs(parent)
        os.chmod(parent, 0o555)
        self.addCleanup(os.chmod, parent, 0o755)
        export = os.path.join(parent, "Export")
        with indexer.session(self.db) as conn:
            indexer.save_settings(conn, {"export_dir": export})
        report = self.check()
        self.assertEqual(report["export"]["state"], "missing")
        self.assertFalse(report["export"]["creatable"])
        with self.assertRaises(ValueError):
            self.repair("create_export_dir")
        self.assertFalse(os.path.exists(export))

    def test_a_missing_volume_root_is_never_created(self):
        export = "/Volumes/DAWScanner-maintenance-never-create"
        with indexer.session(self.db) as conn:
            indexer.save_settings(conn, {"export_dir": export})
        report = self.check()
        self.assertEqual(report["export"]["state"], "missing")
        self.assertFalse(report["export"]["creatable"])
        with self.assertRaises(ValueError):
            self.repair("create_export_dir")
        self.assertFalse(os.path.exists(export))

    def test_a_malformed_trash_manifest_does_not_break_the_check(self):
        folder = os.path.join(cleanup.trash_root(self.db), "malformed")
        os.makedirs(folder)
        with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as handle:
            json.dump({"id": "malformed", "items": "not-a-list", "skipped": []}, handle)
        report = self.check()
        self.assertEqual(len(report["trash"]["empty"]), 1)
        self.assertEqual(self.repair("clean_trash")["batches_removed"], 1)
        self.assertFalse(os.path.exists(folder))

    def test_cleaning_the_trash_manifest_never_deletes_a_file(self):
        first = os.path.join(self.tmp.name, "first.wav")
        second = os.path.join(self.tmp.name, "second.wav")
        for path in (first, second):
            with open(path, "wb") as handle:
                handle.write(b"RIFF")
        broken_batch = cleanup.move_to_trash(self.db, [{"path": first}], note="test")
        healthy_batch = cleanup.move_to_trash(self.db, [{"path": second}], note="test")
        folder = os.path.join(cleanup.trash_root(self.db), broken_batch["id"])
        with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as handle:
            manifest = json.load(handle)
        os.remove(manifest["items"][0]["trashed"])
        orphan = os.path.join(cleanup.trash_root(self.db), "orphan")
        os.makedirs(orphan)
        with open(os.path.join(orphan, "keep.txt"), "w", encoding="utf-8") as handle:
            handle.write("keep me")

        report = self.check()
        self.assertEqual(len(report["trash"]["broken"]), 1)
        self.assertEqual(len(report["trash"]["orphans"]), 1)
        result = self.repair("clean_trash")
        self.assertEqual(result["forgotten"], 1)
        batches = cleanup.list_trash(self.db)
        self.assertEqual([batch["id"] for batch in batches], [healthy_batch["id"]])
        trashed = batches[0]["items"][0]
        self.assertTrue(os.path.isfile(os.path.join(
            cleanup.trash_root(self.db), healthy_batch["id"], trashed["name"])))
        self.assertTrue(os.path.isfile(os.path.join(orphan, "keep.txt")))

    def test_repair_skips_anything_that_is_healthy_again(self):
        project = self.project("Healthy")
        render = os.path.join(self.root, "ok.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF")
        with indexer.session(self.db) as conn:
            conn.execute("UPDATE projects SET preview = ? WHERE id = ?", (render, project))
            conn.execute("INSERT OR IGNORE INTO sample_names(raw) VALUES('ok.wav')")
            conn.execute("INSERT OR IGNORE INTO sample_paths(path) VALUES(?)", (render,))
            name_id = conn.execute("SELECT id FROM sample_names WHERE raw = 'ok.wav'").fetchone()[0]
            path_id = conn.execute("SELECT id FROM sample_paths WHERE path = ?", (render,)).fetchone()[0]
            conn.execute("INSERT INTO samples(project_id, name_id, status, path_id) VALUES(?, ?, 'ok', ?)",
                         (project, name_id, path_id))
            conn.commit()
        self.assertEqual(self.repair("forget_projects", ids=[project])["removed"], 0)
        self.assertEqual(self.repair("unlink_renders", ids=[project])["unlinked"], 0)
        self.assertEqual(self.repair("mark_sample_paths_missing", path_ids=[path_id])["paths"], 0)


class MaintenanceServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(self.root)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        self.server = create_server("127.0.0.1", 0, self.db)
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        with indexer.session(self.db) as conn:
            cursor = conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime, title) "
                "VALUES(?, 'flp', ?, 'Gone.flp', ?, 0, 0, 'Gone')",
                (os.path.join(self.root, "Gone.flp"), self.root, self.root),
            )
            conn.commit()
            self.project_id = cursor.lastrowid

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if payload else {}
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, json.loads(data or b"{}")

    def run_check(self):
        status, _ = self.call("POST", "/api/maintenance/check", {})
        self.assertEqual(status, 202)
        deadline = time.time() + 10
        while time.time() < deadline:
            status, data = self.call("GET", "/api/maintenance")
            self.assertEqual(status, 200)
            if not data["running"]:
                return data
            time.sleep(0.05)
        self.fail("maintenance check did not finish")

    def test_the_page_checks_and_repairs_over_http(self):
        status, data = self.call("GET", "/api/maintenance")
        self.assertEqual(status, 200)
        self.assertIsNone(data["report"])
        report = self.run_check()
        self.assertEqual(report["report"]["counts"]["projects"], 1)

        status, result = self.call("POST", "/api/maintenance/repair", {
            "action": "forget_projects", "ids": [self.project_id],
        })
        self.assertEqual(status, 200)
        self.assertEqual(result["removed"], 1)
        report = self.run_check()
        self.assertEqual(report["report"]["counts"]["projects"], 0)

    def test_forgetting_a_project_also_clears_the_cleanup_page(self):
        with indexer.session(self.db) as conn:
            conn.execute(
                "INSERT INTO cleanup_items(project_id, project, project_dir, channel, "
                " channel_name, path, name, ext, size, mtime) "
                "VALUES(?, 'Gone', ?, 1, 'Kick', ?, 'kick.wav', '.wav', 10, 0)",
                (self.project_id, self.root, os.path.join(self.root, "kick.wav")),
            )
            conn.commit()
        self.server.app.load_cleanup()
        _, data = self.call("GET", "/api/cleanup")
        self.assertTrue(any(item["project_id"] == self.project_id for item in data["items"]))
        self.run_check()
        status, _ = self.call("POST", "/api/maintenance/repair", {
            "action": "forget_projects", "ids": [self.project_id],
        })
        self.assertEqual(status, 200)
        _, data = self.call("GET", "/api/cleanup")
        self.assertFalse(any(item["project_id"] == self.project_id for item in data["items"]))
        with indexer.session(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM cleanup_items").fetchone()[0], 0)

    def test_an_unknown_repair_is_refused(self):
        status, _ = self.call("POST", "/api/maintenance/repair",
                              {"action": "delete_everything"})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()