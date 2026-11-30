import http.client
import json
import os
import tempfile
import threading
import time
import unittest

import delivery
from server import create_server
from tests.test_server import song_blob


class ExportListTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_only_zips_newest_first(self):
        folder = self.tmp.name
        for name, stamp in (("old.zip", 1000), ("new.zip", 2000), ("notes.txt", 3000)):
            path = os.path.join(folder, name)
            with open(path, "wb") as fh:
                fh.write(b"x" * 10)
            os.utime(path, (stamp, stamp))
        self.assertEqual([item["name"] for item in delivery.exports(folder)], ["new.zip", "old.zip"])

    def test_an_empty_or_missing_folder_gives_nothing(self):
        self.assertEqual(delivery.exports(""), [])
        self.assertEqual(delivery.exports(os.path.join(self.tmp.name, "nope")), [])


class SharedPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inbox_dir = os.path.join(self.tmp.name, "DAWScanner Received")
        self.export_dir = os.path.join(self.tmp.name, "Export")
        self.folder = os.path.join(self.inbox_dir, "Song")
        os.makedirs(self.folder)
        os.makedirs(self.export_dir)
        with open(os.path.join(self.folder, "Song.flp"), "wb") as fh:
            fh.write(song_blob(title="Puma Ready"))
        with open(os.path.join(self.folder, delivery.MANIFEST), "w", encoding="utf-8") as fh:
            json.dump({"title": "Puma Ready", "kind": "flp", "project": "Song.flp",
                       "from": "Puma", "message": "check de drop", "created": "2026-10-30"}, fh)
        self.server = create_server("127.0.0.1", 0, os.path.join(self.tmp.name, "index.db"))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        payload = None
        headers = {}
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def scan(self):
        status, body = self.call("PUT", "/api/settings", {
            "roots": [self.inbox_dir], "sample_roots": [], "mappings": [],
            "inbox_dir": self.inbox_dir, "export_dir": self.export_dir,
        })
        self.assertEqual(status, 200, body)
        status, body = self.call("POST", "/api/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 20
        while time.time() < deadline:
            status, body = self.call("GET", "/api/state")
            if not json.loads(body)["scan"]["running"]:
                return
            time.sleep(0.05)
        self.fail("scan kwam niet op gang")

    def test_received_projects_keep_who_sent_them(self):
        self.scan()
        status, body = self.call("GET", "/api/shared")
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertEqual(len(data["received"]), 1)
        item = data["received"][0]
        self.assertEqual(item["title"], "Puma Ready")
        self.assertEqual(item["from"], "Puma")
        self.assertEqual(item["message"], "check de drop")
        self.assertEqual(item["shared_at"], "2026-10-30")
        self.assertEqual(os.path.realpath(data["inbox"]), os.path.realpath(self.inbox_dir))

    def test_sent_lists_the_zips_in_the_export_folder(self):
        self.scan()
        old = os.path.join(self.export_dir, "Older.zip")
        new = os.path.join(self.export_dir, "Newer.zip")
        for path, stamp in ((old, 1000), (new, 2000)):
            with open(path, "wb") as fh:
                fh.write(b"x" * 32)
            os.utime(path, (stamp, stamp))
        with open(os.path.join(self.export_dir, "readme.txt"), "w", encoding="utf-8") as fh:
            fh.write("not a zip")
        status, body = self.call("GET", "/api/shared")
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertEqual([item["name"] for item in data["sent"]], ["Newer.zip", "Older.zip"])
        self.assertEqual(data["sent"][0]["bytes"], 32)
        self.assertEqual(os.path.realpath(data["export_dir"]), os.path.realpath(self.export_dir))
        self.assertEqual(data["export_status"], "ok")

    def test_a_missing_export_folder_is_reported_not_hidden(self):
        status, body = self.call("PUT", "/api/settings", {
            "roots": [], "sample_roots": [], "mappings": [],
            "export_dir": os.path.join(self.tmp.name, "gone"),
        })
        self.assertEqual(status, 200, body)
        status, body = self.call("GET", "/api/shared")
        data = json.loads(body)
        self.assertEqual(data["sent"], [])
        self.assertEqual(data["export_status"], "missing")

    def test_opening_the_export_folder_needs_a_folder(self):
        status, body = self.call("GET", "/api/shared")
        self.assertEqual(json.loads(body)["export_dir"], "")
        status, body = self.call("POST", "/api/export/folder", {})
        self.assertEqual(status, 400, body)


if __name__ == "__main__":
    unittest.main()
