"""Live luisteren: een project horen zonder dat er een zip heen gaat."""

import http.client
import json
import os
import tempfile
import threading
import time
import unittest
import wave
from unittest import mock

import indexer
from server import create_server
from tests.flp_builder import project_blob


def write(path, data=b"data"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


class LiveListenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch("peers.detect", return_value={
            "ok": True, "ip": "127.0.0.1", "name": "Test Mac", "reason": "",
        })
        patcher.start()
        self.addCleanup(patcher.stop)
        self.servers = []
        self.root = os.path.join(self.tmp.name, "FL")
        self.project = write(os.path.join(self.root, "Live Track.flp"),
                             project_blob(title="Live Track"))
        self.render = os.path.join(self.root, "Live Track (mix).wav")
        write(self.render, b"")
        with wave.open(self.render, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(22050)
            handle.writeframes(b"\x00\x00" * 4410)

    def start(self, name):
        server = create_server("127.0.0.1", 0, os.path.join(self.tmp.name, f"{name}.db"))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers.append(server)
        return server

    def tearDown(self):
        for server in self.servers:
            server.app.peers.stop()
            server.shutdown()
            server.server_close()

    def call(self, server, method, path, body=None, headers=None, port=None):
        conn = http.client.HTTPConnection("127.0.0.1", port or server.server_address[1],
                                          timeout=30)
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

    def pair(self):
        """Twee DAWScanners die elkaar kennen, zoals na het uitwisselen van codes."""
        sender = self.start("sender")
        receiver = self.start("receiver")
        sender.app.peers.start(host="127.0.0.1", port=0)
        receiver.app.peers.start(host="127.0.0.1", port=0)
        code = self.json_of(receiver, "/api/peers")["code"]
        status, body = self.call(sender, "POST", "/api/peers/connect", {"code": code})
        self.assertEqual(status, 200, body)
        # Beide kanten kennen elkaar, zoals na het uitwisselen van de codes:
        # luisteren gebeurt bij wie het project van de ander wil horen.
        other = self.json_of(sender, "/api/peers")["code"]
        status, body = self.call(receiver, "POST", "/api/peers/connect", {"code": other})
        self.assertEqual(status, 200, body)
        return sender, receiver

    def share(self, sender):
        status, body = self.call(sender, "POST", "/api/live/share", {"path": self.project})
        self.assertEqual(status, 200, body)
        return json.loads(body)["mine"][0]

    def test_a_project_is_heard_live_instead_of_zipped(self):
        sender, receiver = self.pair()
        self.assertEqual(self.json_of(sender, "/api/live")["mine"], [],
                         "niets is gedeeld tot je het zelf zegt")

        card = self.share(sender)
        self.assertEqual(card["title"], "Live Track")
        self.assertEqual([track["name"] for track in card["tracks"]],
                         ["Live Track (mix).wav"])
        self.assertNotIn("path", card["tracks"][0],
                         "de andere kant hoort geen paden van jouw schijf te zien")

        remote = self.json_of(receiver, "/api/live?refresh=1")["peer"]
        self.assertTrue(remote["ok"], remote)
        self.assertEqual([item["title"] for item in remote["items"]], ["Live Track"])
        share_id = remote["items"][0]["id"]

        # De pagina speelt van je eigen adres; Range gaat mee heen en weer.
        status, head = self.call(receiver, "GET", f"/api/live/{share_id}/audio/0",
                                 headers={"Range": "bytes=0-3"})
        self.assertEqual(status, 206)
        self.assertEqual(head, b"RIFF")
        status, whole = self.call(receiver, "GET", f"/api/live/{share_id}/audio/0")
        self.assertEqual(status, 200)
        self.assertEqual(whole[:4], b"RIFF")
        self.assertEqual(len(whole), os.path.getsize(self.render))
        self.assertEqual([name for name in os.listdir(self.tmp.name) if name.endswith(".zip")],
                         [], "er gaat geen zip heen en er wordt niets op schijf gezet")
        self.assertEqual(len(sender.app.peers.live_list()), 1)

    def test_stopping_ends_it_at_the_other_side(self):
        sender, receiver = self.pair()
        card = self.share(sender)
        self.assertTrue(self.json_of(receiver, "/api/live?refresh=1")["peer"]["items"])

        status, body = self.call(sender, "POST", "/api/live/stop", {"id": card["id"]})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.json_of(sender, "/api/live")["mine"], [])
        self.assertEqual(self.json_of(receiver, "/api/live?refresh=1")["peer"]["items"], [])
        status, _body = self.call(receiver, "GET", f"/api/live/{card['id']}/audio/0")
        self.assertEqual(status, 404)

    def test_without_the_key_the_listener_shows_nothing(self):
        sender, _receiver = self.pair()
        self.share(sender)
        port = self.json_of(sender, "/api/peers")["port"]
        status, body = self.call(None, "GET", "/api/peer/live", port=port)
        self.assertEqual(status, 403, body)
        self.assertNotIn(b"Live Track", body)

    def scan(self, db_path, roots, sample_roots=()):
        """De index vullen zoals de app dat doet, zodat samples bekend zijn."""
        with indexer.connect(db_path) as conn:
            indexer.save_settings(
                conn, {"roots": list(roots), "sample_roots": list(sample_roots)}
            )
        scanner = indexer.DAWScanner(db_path)
        self.assertTrue(scanner.start())
        deadline = time.time() + 20
        while scanner.status()["running"] and time.time() < deadline:
            time.sleep(0.02)
        self.assertFalse(scanner.status()["running"], "scan hing")

    def test_a_project_without_a_render_is_heard_through_its_samples(self):
        sender, receiver = self.pair()
        library = os.path.join(self.tmp.name, "Samples")
        for name in ("kick.wav", "snare.wav"):
            write(os.path.join(library, name), b"RIFF" + b"\x00" * 64)
        bare = write(os.path.join(self.tmp.name, "Kaal", "Kaal.flp"), project_blob(
            title="Kaal", samples=(r"D:\Samples\kick.wav", r"D:\Samples\snare.wav")))
        self.scan(sender.app.db_path, [os.path.dirname(bare)], [library])
        with indexer.connect(sender.app.db_path) as conn:
            row = conn.execute("SELECT id FROM projects WHERE path = ?", (bare,)).fetchone()
            self.assertIsNotNone(row, "het project staat in de index")
            linked = conn.execute(
                "SELECT COUNT(*) FROM samples s JOIN sample_paths p ON p.id = s.path_id "
                "WHERE s.project_id = ?", (row["id"],)).fetchone()[0]
        self.assertEqual(linked, 2, "de index kent de samples bij dit project")

        # Geen render naast het project, maar wel samples: die gaan live mee.
        status, body = self.call(sender, "POST", "/api/live/share", {"path": bare})
        self.assertEqual(status, 200, body)
        card = json.loads(body)["mine"][0]
        self.assertEqual([track["kind"] for track in card["tracks"]],
                         ["sample", "sample"])
        self.assertEqual([track["name"] for track in card["tracks"]],
                         ["kick.wav", "snare.wav"])

        remote = self.json_of(receiver, "/api/live?refresh=1")["peer"]
        self.assertEqual([item["title"] for item in remote["items"]], ["Kaal"])
        status, data = self.call(
            receiver, "GET", f"/api/live/{remote['items'][0]['id']}/audio/1")
        self.assertEqual(status, 200)
        self.assertEqual(data[:4], b"RIFF")

    def test_a_project_without_audio_says_so(self):
        sender, _receiver = self.pair()
        lonely = write(os.path.join(self.tmp.name, "Leeg", "Kaal.flp"),
                       project_blob(title="Kaal"))
        status, body = self.call(sender, "POST", "/api/live/share", {"path": lonely})
        self.assertEqual(status, 400, body)
        self.assertIn("no audio", body.decode())
