import http.client
import json
import os
import tempfile
import threading
import time
import unittest
import wave
from unittest import mock

import albums
import delivery
import peers
from server import create_server
from tests.flp_builder import project_blob


def write(path, data=b"data"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


class CodeTests(unittest.TestCase):
    def test_a_code_is_address_port_and_key(self):
        host, port, token = peers.parse_code("100.66.85.50:8791:" + "a" * 48)
        self.assertEqual((host, port, token), ("100.66.85.50", 8791, "a" * 48))
        self.assertEqual(peers.parse_code("dawscanner://100.100.1.2:9000:" + "b" * 24)[0], "100.100.1.2")

    def test_only_tailscale_or_localhost(self):
        peers.parse_code("127.0.0.1:8791:" + "a" * 24)
        with self.assertRaises(peers.PeerError):
            peers.parse_code("8.8.8.8:8791:" + "a" * 24)
        with self.assertRaises(peers.PeerError):
            peers.parse_code("192.168.1.20:8791:" + "a" * 24)

    def test_broken_codes_are_refused(self):
        for code in ("", "100.100.1.2", "100.100.1.2:8791", "100.100.1.2:0:" + "a" * 24,
                     "100.100.1.2:8791:short", "100.100.1.2:8791:" + "a" * 24 + "/x",
                     "100.100.1.2:8791:" + "a" * 24 + " x"):
            with self.assertRaises(peers.PeerError, msg=code):
                peers.parse_code(code)


class TransferTests(unittest.TestCase):
    """Twee echte servers op localhost: de een ontvangt, de ander stuurt."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.export = os.path.join(self.tmp.name, "Export")
        self.inbox = os.path.join(self.tmp.name, "Received")
        os.makedirs(self.export)
        os.makedirs(self.inbox)
        patcher = mock.patch("peers.detect", return_value={
            "ok": True, "ip": "127.0.0.1", "name": "Test Mac", "reason": "",
        })
        patcher.start()
        self.addCleanup(patcher.stop)
        self.servers = []

    def start(self, name):
        server = create_server("127.0.0.1", 0, os.path.join(self.tmp.name, f"{name}.db"))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers.append(server)
        return server

    def call(self, server, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
        payload = None
        sent = dict(headers or {})
        if body is not None:
            payload = json.dumps(body).encode()
            sent["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=sent)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def json_of(self, server, path):
        status, body = self.call(server, "GET", path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def configure(self, server, **settings):
        status, body = self.call(server, "PUT", "/api/settings", settings)
        self.assertEqual(status, 200, body)

    def code_of(self, server):
        server.app.peers.start(host="127.0.0.1", port=0)
        data = self.json_of(server, "/api/peers")
        self.assertTrue(data["available"], data)
        self.assertTrue(data["code"])
        return data

    def tearDown(self):
        for server in self.servers:
            server.app.peers.stop()
            server.shutdown()
            server.server_close()

    def project_zip(self):
        folder = os.path.join(self.tmp.name, "FL")
        flp = write(os.path.join(folder, "Peer Track.flp"), project_blob(title="Peer Track"))
        project = {
            "id": 1, "kind": "flp", "name": "Peer Track.flp", "title": "Peer Track",
            "path": flp, "linked_render": None, "preview": None,
            "samples_total": 0, "samples": [],
        }
        return delivery.build(project, ["project"], self.export)

    def album_zip(self):
        wav = os.path.join(self.tmp.name, "Music", "demo.wav")
        os.makedirs(os.path.dirname(wav), exist_ok=True)
        with wave.open(wav, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(22050)
            handle.writeframes(b"\x00\x00" * 2205)
        album = {
            "name": "Collab EP", "artist": "Puma", "note": "voor jou",
            "tracks": [{"path": wav, "title": "Demo", "artist": "Puma", "duration": 0.1}],
        }
        return albums.build(album, self.export, sender="Puma", message="check dit")

    def test_a_project_lands_in_the_inbox_and_is_indexed(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[],
                       inbox_dir=self.inbox, export_dir=self.export, share_name="Test Mac")
        self.configure(sender, roots=[], sample_roots=[], mappings=[], export_dir=self.export)

        code = self.code_of(receiver)["code"]
        status, body = self.call(sender, "POST", "/api/peers/connect", {"code": code})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["peer"]["name"], "Test Mac")

        built = self.project_zip()
        status, body = self.call(sender, "POST", "/api/peers/send", {"path": built["path"]})
        self.assertEqual(status, 200, body)
        sent = json.loads(body)
        self.assertEqual(sent["kind"], "project")
        self.assertEqual(sent["title"], "Peer Track")

        folder = os.path.join(self.inbox, "Peer Track")
        self.assertTrue(os.path.isdir(folder), os.listdir(self.inbox))
        self.assertTrue(os.path.isfile(os.path.join(folder, "Peer Track.flp")))

        deadline = time.time() + 20
        while time.time() < deadline:
            if not self.json_of(receiver, "/api/state")["scan"]["running"]:
                break
            time.sleep(0.05)
        shared = self.json_of(receiver, "/api/shared")
        self.assertEqual([item["title"] for item in shared["received"]], ["Peer Track"])
        self.assertEqual(shared["received"][0]["from"], "")
        status_data = self.json_of(receiver, "/api/peers")
        self.assertEqual(status_data["received"], 1)
        self.assertEqual(status_data["last"]["kind"], "project")

    def test_the_library_catalog_comes_over_without_files(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        root = os.path.join(self.tmp.name, "Projects")
        write(os.path.join(root, "Techno", "Peer Track.flp"),
              project_blob(title="Peer Track", tempo=128.0))
        self.configure(receiver, roots=[root], sample_roots=[], mappings=[],
                       inbox_dir=self.inbox, export_dir=self.export, share_name="Test Mac")
        self.configure(sender, roots=[], sample_roots=[], mappings=[], export_dir=self.export)
        status, body = self.call(receiver, "POST", "/api/scan", {})
        self.assertEqual(status, 202, body)
        deadline = time.time() + 20
        while time.time() < deadline:
            if not self.json_of(receiver, "/api/state")["scan"]["running"]:
                break
            time.sleep(0.05)

        code = self.code_of(receiver)["code"]
        host, port, _token = peers.parse_code(code)
        # Zonder het geheim uit de code geeft de andere kant niets.
        probe = http.client.HTTPConnection(host, port, timeout=10)
        probe.request("GET", "/api/peer/index")
        self.assertEqual(probe.getresponse().status, 403)
        probe.close()

        status, body = self.call(sender, "POST", "/api/peers/connect", {"code": code})
        self.assertEqual(status, 200, body)
        # De catalogus komt eerst los binnen: nog niets bewaard.
        catalog = self.json_of(sender, "/api/peers/catalog")
        self.assertEqual(catalog["name"], "Test Mac")
        self.assertEqual([item["title"] for item in catalog["projects"]], ["Peer Track"])
        self.assertFalse(catalog["projects"][0]["synced"])
        fingerprint = catalog["projects"][0]["fingerprint"]
        self.assertEqual(self.json_of(sender, "/api/peers/projects")["items"], [])

        # Zonder keuze wordt er niets bewaard.
        status, body = self.call(sender, "POST", "/api/peers/sync", {})
        self.assertEqual(status, 400, body)
        self.assertIn("select", json.loads(body)["error"])

        status, body = self.call(sender, "POST", "/api/peers/sync",
                                 {"fingerprints": [fingerprint]})
        self.assertEqual(status, 200, body)
        synced = json.loads(body)
        self.assertEqual(synced["name"], "Test Mac")
        self.assertEqual(synced["projects"], 1)
        self.assertEqual(synced["mode"], "selection")

        library = self.json_of(sender, "/api/peers/projects")
        self.assertEqual([item["title"] for item in library["items"]], ["Peer Track"])
        self.assertTrue(library["items"][0]["remote"])
        self.assertNotIn("path", library["items"][0])
        self.assertEqual(self.json_of(sender, "/api/peers/projects?q=peer")["items"],
                         library["items"])
        self.assertEqual(self.json_of(sender, "/api/peers/projects?q=zzz")["items"], [])
        # De catalogus weet nu dat dit project in de synced-lijst staat.
        self.assertTrue(self.json_of(sender, "/api/peers/catalog")["projects"][0]["synced"])
        # Alleen gegevens: het project zelf is niet meegekomen.
        self.assertEqual(self.json_of(sender, "/api/projects")["total"], 0)

        # Weghalen laat de eigen bibliotheek ongemoeid.
        status, body = self.call(sender, "POST", "/api/peers/forget-projects",
                                 {"fingerprints": [fingerprint]})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["removed"], 1)
        self.assertEqual(self.json_of(sender, "/api/peers/projects")["items"], [])
        self.assertEqual(self.json_of(sender, "/api/projects")["total"], 0)

    def test_a_music_album_lands_under_shared_with_you(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[],
                       inbox_dir=self.inbox, export_dir=self.export)
        self.configure(sender, roots=[], sample_roots=[], mappings=[], export_dir=self.export)
        self.call(sender, "POST", "/api/peers/connect", {"code": self.code_of(receiver)["code"]})

        built = self.album_zip()
        status, body = self.call(sender, "POST", "/api/peers/send", {"path": built["path"]})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["kind"], "album")

        page = self.json_of(receiver, "/api/music?tab=shared")
        self.assertEqual([pack["name"] for pack in page["packs"]], ["Collab EP"])
        self.assertEqual(page["pack"]["from_name"], "Puma")
        self.assertEqual(len(page["pack"]["tracks"]), 1)
        self.assertTrue(os.path.isdir(os.path.join(self.inbox, "Albums", "Collab EP")))

    def test_a_zip_goes_to_a_saved_contact_without_connecting_first(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[],
                       inbox_dir=self.inbox, export_dir=self.export, share_name="Test Mac")
        self.configure(sender, roots=[], sample_roots=[], mappings=[], export_dir=self.export)
        code = self.code_of(receiver)["code"]

        # Alleen bewaren, niet verbinden: het boek moet de lijn zelf leggen.
        status, body = self.call(sender, "POST", "/api/peers/contacts/save",
                                 {"code": code, "name": "Puma"})
        self.assertEqual(status, 200, body)
        saved = json.loads(body)
        self.assertFalse(saved["peer"])
        contact_id = saved["contacts"][0]["id"]

        built = self.project_zip()
        status, body = self.call(sender, "POST", "/api/peers/send",
                                 {"path": built["path"], "contact_id": contact_id})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["kind"], "project")
        self.assertTrue(os.path.isfile(
            os.path.join(self.inbox, "Peer Track", "Peer Track.flp")), os.listdir(self.inbox))
        self.assertEqual(self.json_of(sender, "/api/peers")["peer"]["name"], "Test Mac")

    def test_sending_by_project_id_says_what_is_missing(self):
        sender = self.start("sender")
        self.configure(sender, roots=[], sample_roots=[], mappings=[], export_dir=self.export)

        # Een contact zonder code is geen adres om naartoe te sturen.
        status, body = self.call(sender, "POST", "/api/peers/send",
                                 {"project_id": 4242, "contact_id": 99})
        self.assertEqual(status, 400, body)
        self.assertIn("Tailscale code", json.loads(body)["error"])

        status, body = self.call(sender, "POST", "/api/peers/send", {"project_id": 4242})
        self.assertEqual(status, 400, body)
        self.assertIn("project not found", json.loads(body)["error"])

    def test_a_contact_can_be_renamed_and_keeps_its_code(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[], share_name="Test Mac")
        self.configure(sender, roots=[], sample_roots=[], mappings=[])
        status, body = self.call(sender, "POST", "/api/peers/contacts/save",
                                 {"code": self.code_of(receiver)["code"], "name": "Puma"})
        self.assertEqual(status, 200, body)
        contact = json.loads(body)["contacts"][0]

        status, body = self.call(sender, "POST", "/api/peers/contacts/rename",
                                 {"id": contact["id"], "name": "Puma Beats"})
        self.assertEqual(status, 200, body)
        renamed = json.loads(body)["contacts"][0]
        self.assertEqual(renamed["name"], "Puma Beats")
        self.assertEqual(renamed["peer"], contact["peer"], "de code moet blijven staan")

        # Een lege naam is geen naam.
        status, body = self.call(sender, "POST", "/api/peers/contacts/rename",
                                 {"id": contact["id"], "name": "   "})
        self.assertEqual(status, 400, body)
        status, body = self.call(sender, "POST", "/api/peers/contacts/rename",
                                 {"id": 9999, "name": "Ghost"})
        self.assertEqual(status, 400, body)

    def test_removing_a_contact_hands_the_code_back_for_undo(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[], share_name="Test Mac")
        self.configure(sender, roots=[], sample_roots=[], mappings=[])
        status, body = self.call(sender, "POST", "/api/peers/contacts/save",
                                 {"code": self.code_of(receiver)["code"], "name": "Puma"})
        contact = json.loads(body)["contacts"][0]

        status, body = self.call(sender, "POST", "/api/peers/contacts/forget",
                                 {"id": contact["id"]})
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        # Het boekje toont alleen kaarten mét code; deze is er dus uit.
        self.assertEqual(data["contacts"], [])
        self.assertEqual(data["removed"]["name"], "Puma")
        self.assertTrue(data["removed"]["code"], data)

        # Undo: met de teruggegeven code staat hij er zo weer in.
        status, body = self.call(sender, "POST", "/api/peers/contacts/save",
                                 {"code": data["removed"]["code"],
                                  "name": data["removed"]["name"]})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["contacts"][0]["peer"], contact["peer"])

    def test_the_book_says_which_contacts_answer(self):
        receiver = self.start("receiver")
        other = self.start("other")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[], share_name="Test Mac")
        self.configure(other, roots=[], sample_roots=[], mappings=[], share_name="Other Mac")
        self.configure(sender, roots=[], sample_roots=[], mappings=[])
        ids = {}
        for name, app in (("Puma", receiver), ("Other", other)):
            status, body = self.call(sender, "POST", "/api/peers/contacts/save",
                                     {"code": self.code_of(app)["code"], "name": name})
            self.assertEqual(status, 200, body)
            ids[name] = [item for item in json.loads(body)["contacts"]
                         if item["name"] == name][0]["id"]

        status, body = self.call(sender, "POST", "/api/peers/contacts/reachable",
                                 {"ids": list(ids.values())})
        self.assertEqual(status, 200, body)
        seen = json.loads(body)["contacts"]
        self.assertTrue(seen[str(ids["Puma"])]["reachable"], seen)
        self.assertTrue(seen[str(ids["Other"])]["reachable"], seen)

        other.app.peers.stop()
        status, body = self.call(sender, "POST", "/api/peers/contacts/reachable",
                                 {"ids": [ids["Other"]], "fresh": True})
        self.assertEqual(status, 200, body)
        gone = json.loads(body)["contacts"][str(ids["Other"])]
        self.assertFalse(gone["reachable"], gone)
        self.assertTrue(gone["reason"])

    def test_a_send_reports_progress_and_can_be_followed(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[],
                       inbox_dir=self.inbox, export_dir=self.export, share_name="Test Mac")
        self.configure(sender, roots=[], sample_roots=[], mappings=[], export_dir=self.export)
        self.call(sender, "POST", "/api/peers/connect", {"code": self.code_of(receiver)["code"]})
        built = self.project_zip()

        status, body = self.call(sender, "POST", "/api/peers/send",
                                 {"path": built["path"], "async": True})
        self.assertEqual(status, 200, body)
        job = json.loads(body)
        self.assertTrue(job["id"])
        self.assertGreater(job["total"], 0)

        deadline = time.time() + 30
        while time.time() < deadline:
            job = self.json_of(sender, f"/api/peers/send/{job['id']}")
            if job["state"] != "sending":
                break
            time.sleep(0.1)
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(job["sent"], job["total"])
        self.assertEqual(job["progress"], 1.0)
        self.assertEqual(job["result"]["kind"], "project")
        folder = os.path.join(self.inbox, "Peer Track")
        self.assertTrue(os.path.isfile(os.path.join(folder, "Peer Track.flp")), os.listdir(self.inbox))

        # Een tweede verzending naast de eerste mag niet stil naast elkaar lopen.
        status, body = self.call(sender, "POST", "/api/peers/send",
                                 {"path": built["path"], "async": True})
        self.assertEqual(status, 200, body)
        second = json.loads(body)
        self.assertTrue(second["id"])

    def test_the_card_says_whether_the_other_scanner_answers(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[], share_name="Test Mac")
        self.configure(sender, roots=[], sample_roots=[], mappings=[])
        self.call(sender, "POST", "/api/peers/connect", {"code": self.code_of(receiver)["code"]})

        reach = self.json_of(sender, "/api/peers/reachable")
        self.assertTrue(reach["reachable"], reach)
        self.assertEqual(reach["name"], "Test Mac")

        # De andere DAWScanner dicht: de kaart moet dat zeggen, niet "connected".
        receiver.app.peers.stop()
        reach = sender.app.peers.peer_reachable(max_age=0)
        self.assertFalse(reach["reachable"], reach)
        self.assertTrue(reach["reason"])

    def test_a_running_send_can_be_stopped_and_blocks_a_second_one(self):
        receiver = self.start("receiver")
        sender = self.start("sender")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[])
        self.configure(sender, roots=[], sample_roots=[], mappings=[], export_dir=self.export)
        self.call(sender, "POST", "/api/peers/connect", {"code": self.code_of(receiver)["code"]})
        built = self.project_zip()

        started = threading.Event()
        real_send = sender.app.peers.send
        self.addCleanup(setattr, sender.app.peers, "send", real_send)

        def slow_send(path, kind="", progress=None, cancel=None):
            """Doet alsof de overdracht lang duurt en kijkt of er gestopt wordt."""
            started.set()
            for _ in range(200):
                if cancel is not None and cancel.is_set():
                    raise peers.PeerError("sending was cancelled")
                time.sleep(0.05)
            raise peers.PeerError("the test send took too long")

        sender.app.peers.send = slow_send
        status, body = self.call(sender, "POST", "/api/peers/send",
                                 {"path": built["path"], "async": True})
        self.assertEqual(status, 200, body)
        job = json.loads(body)
        self.assertTrue(started.wait(5), job)

        # Een tweede verzending mag niet stil naast de eerste lopen.
        status, body = self.call(sender, "POST", "/api/peers/send",
                                 {"path": built["path"], "async": True})
        self.assertEqual(status, 400, body)
        self.assertIn("already running", json.loads(body)["error"])

        status, body = self.call(sender, "POST", f"/api/peers/send/{job['id']}/cancel", {})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["state"], "cancelling")

        deadline = time.time() + 10
        while time.time() < deadline:
            job = self.json_of(sender, f"/api/peers/send/{job['id']}")
            if job["state"] != "cancelling":
                break
            time.sleep(0.05)
        self.assertEqual(job["state"], "cancelled", job)
        self.assertFalse(os.path.isdir(os.path.join(self.inbox, "Peer Track")))

        # Na het stoppen mag er weer gewoon verzonden worden.
        sender.app.peers.send = real_send
        status, body = self.call(sender, "POST", "/api/peers/send",
                                 {"path": built["path"], "async": True})
        self.assertEqual(status, 200, body)
        deadline = time.time() + 30
        job = json.loads(body)
        while time.time() < deadline:
            job = self.json_of(sender, f"/api/peers/send/{job['id']}")
            if job["state"] != "sending":
                break
            time.sleep(0.1)
        self.assertEqual(job["state"], "done", job)

    def test_a_saved_contact_is_connected_from_the_book(self):
        receiver = self.start("receiver")
        other = self.start("other")
        code = self.code_of(other)["code"]

        # Bewaren zonder te verbinden: één kaart met een naam, geen sleutel.
        status, body = self.call(receiver, "POST", "/api/peers/contacts/save",
                                 {"code": code, "name": "Puma"})
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertFalse(data["peer"], "bewaren verbindt nog niets")
        self.assertEqual([contact["name"] for contact in data["contacts"]], ["Puma"])
        contact = data["contacts"][0]
        self.assertEqual(contact["peer"],
                         f"127.0.0.1:{other.app.peers.status()['port']}")
        self.assertNotIn("sword", json.dumps(contact))
        self.assertNotIn("key", json.dumps(contact).lower())

        # Eén klik vanuit het boekje: verbonden, zonder de code opnieuw te plakken.
        status, body = self.call(receiver, "POST", "/api/peers/contacts/connect",
                                 {"id": contact["id"]})
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertTrue(data["peer"], data)
        self.assertEqual(data["contacts"][0]["name"], "Puma")

        # Weghalen laat de kaart in het adresboek staan, maar zonder code.
        status, body = self.call(receiver, "POST", "/api/peers/contacts/forget",
                                 {"id": contact["id"]})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["contacts"], [])

    def test_without_a_connected_peer_nothing_is_sent(self):
        sender = self.start("sender")
        self.configure(sender, roots=[], sample_roots=[], mappings=[], export_dir=self.export)
        built = self.project_zip()
        status, body = self.call(sender, "POST", "/api/peers/send", {"path": built["path"]})
        self.assertEqual(status, 400, body)
        self.assertIn("connect a DAWScanner first", json.loads(body)["error"])

    def test_a_wrong_key_is_refused_before_anything_is_unpacked(self):
        receiver = self.start("receiver")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[],
                       inbox_dir=self.inbox, export_dir=self.export)
        data = self.code_of(receiver)
        host, port = data["ip"], data["port"]
        built = self.project_zip()
        with open(built["path"], "rb") as handle:
            payload = handle.read()
        conn = http.client.HTTPConnection(host, port, timeout=10)
        conn.request("POST", "/api/peer/receive", body=payload, headers={
            "X-DAWScanner-Peer": "0" * 48,
            "Content-Type": "application/zip",
            "Content-Length": str(len(payload)),
        })
        response = conn.getresponse()
        body = response.read()
        conn.close()
        self.assertEqual(response.status, 403, body)
        self.assertEqual(os.listdir(self.inbox), [])

    def test_a_file_that_is_not_a_zip_is_refused(self):
        receiver = self.start("receiver")
        self.configure(receiver, roots=[], sample_roots=[], mappings=[],
                       inbox_dir=self.inbox, export_dir=self.export)
        data = self.code_of(receiver)
        conn = http.client.HTTPConnection(data["ip"], data["port"], timeout=10)
        conn.request("POST", "/api/peer/receive", body=b"not a zip at all", headers={
            "X-DAWScanner-Peer": data["code"].rsplit(":", 1)[1],
            "Content-Type": "application/zip",
            "Content-Length": "15",
        })
        response = conn.getresponse()
        body = response.read()
        conn.close()
        self.assertEqual(response.status, 400, body)
        self.assertIn("not a zip", body.decode())
        self.assertEqual(os.listdir(self.inbox), [])


class DetectTests(unittest.TestCase):
    """Het eigen Tailscale-adres vinden als de CLI niet antwoordt."""

    def _socket_at(self, address):
        probe = mock.Mock()
        probe.getsockname.return_value = (address, 51234)
        return probe

    def test_the_route_gives_the_address_when_the_cli_refuses(self):
        # De Mac-CLI weigert vanuit een pakket (“The Tailscale GUI failed to
        # start”); de route naar de Tailscale-DNS weet het adres wel.
        with mock.patch("peers._tailscale_binary", return_value="/nowhere/tailscale"), \
                mock.patch("peers.subprocess.run", side_effect=OSError("no such file")), \
                mock.patch("peers.socket.socket", return_value=self._socket_at("100.66.85.50")):
            info = peers.detect()
        self.assertTrue(info["ok"], info)
        self.assertEqual(info["ip"], "100.66.85.50")

    def test_a_wifi_address_is_not_mistaken_for_tailscale(self):
        with mock.patch("peers._tailscale_binary", return_value="/nowhere/tailscale"), \
                mock.patch("peers.subprocess.run", side_effect=OSError("no such file")), \
                mock.patch("peers.socket.socket", return_value=self._socket_at("192.168.1.20")), \
                mock.patch("peers._local_tailscale_ip", return_value=""):
            info = peers.detect()
        self.assertFalse(info["ok"], info)
        self.assertIn("not running", info["reason"])


class ReceiverGraceTests(unittest.TestCase):
    """Een mislukte meting mag de ontvanger niet meteen dichtgooien."""

    UP = {"ok": True, "ip": "127.0.0.1", "name": "Test Mac", "reason": ""}
    DOWN = {"ok": False, "ip": "", "name": "Test Mac",
            "reason": "Tailscale is not running on this computer"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.share = peers.PeerShare(os.path.join(self.tmp.name, "peer.db"),
                                     lambda path: {}, lambda path: {})
        self.addCleanup(self.share.stop)

    def _open(self):
        with mock.patch("peers.detect", return_value=self.UP):
            self.assertTrue(self.share.start(host="127.0.0.1", port=0))

    def test_one_missed_probe_keeps_the_receiver_open(self):
        self._open()
        with mock.patch("peers.detect", return_value=self.DOWN):
            self.share.ensure(fresh=True)
            self.assertTrue(self.share.status()["available"],
                            "een hikje in de detectie mag de ontvanger niet stoppen")

    def test_after_a_few_misses_the_receiver_stops(self):
        self._open()
        with mock.patch("peers.detect", return_value=self.DOWN):
            for _ in range(peers.MISSES_BEFORE_STOP):
                self.share.ensure(fresh=True)
            self.assertFalse(self.share.status()["available"])


if __name__ == "__main__":
    unittest.main()


class _FakeResponse:
    status = 200

    def read(self):
        return json.dumps({"ok": True, "kind": "project", "title": "Titel"}).encode()


class _FakeConnection:
    """Doet alsof de andere DAWScanner aan de lijn hangt, zonder netwerk."""

    sent = 0

    def __init__(self, *args, **kwargs):
        pass

    def putrequest(self, *args):
        pass

    def putheader(self, *args):
        pass

    def endheaders(self):
        pass

    def send(self, chunk):
        type(self).sent += len(chunk)

    def getresponse(self):
        return _FakeResponse()

    def close(self):
        pass


class SendFileTests(unittest.TestCase):
    """Voortgang en stoppen, los van het netwerk."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "blok.zip")
        with open(self.path, "wb") as handle:
            handle.write(b"PK" + b"x" * (peers.CHUNK + 10))
        self.size = os.path.getsize(self.path)
        self.share = peers.PeerShare(os.path.join(self.tmp.name, "peer.db"),
                                     lambda path: {}, lambda path: {})

    def test_progress_counts_the_bytes_that_went_out(self):
        marks = []
        _FakeConnection.sent = 0
        with mock.patch("peers.http.client.HTTPConnection", _FakeConnection):
            data = self.share._send_file("127.0.0.1", 8791, "a" * 24, self.path,
                                         self.size, "project",
                                         progress=lambda sent, total: marks.append((sent, total)))
        self.assertTrue(data["ok"])
        self.assertEqual(marks[-1], (self.size, self.size))
        self.assertEqual(_FakeConnection.sent, self.size)

    def test_cancelling_stops_before_the_next_block(self):
        cancel = threading.Event()
        cancel.set()
        _FakeConnection.sent = 0
        with mock.patch("peers.http.client.HTTPConnection", _FakeConnection):
            with self.assertRaises(peers.PeerError) as caught:
                self.share._send_file("127.0.0.1", 8791, "a" * 24, self.path,
                                      self.size, "project", cancel=cancel)
        self.assertIn("cancelled", str(caught.exception))
        self.assertEqual(_FakeConnection.sent, 0)
