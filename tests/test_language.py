import http.client
import json
import os
import re
import tempfile
import threading
import unittest

from server import create_server


class LanguageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.server = create_server("127.0.0.1", 0, os.path.join(self.tmp.name, "i.db"))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        sent = dict(headers or {})
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            sent["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=sent)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def page_lang(self, accept=""):
        status, body = self.call("GET", "/", headers={"Accept-Language": accept} if accept else None)
        self.assertEqual(status, 200)
        return body.decode().split('<html lang="', 1)[1].split('"', 1)[0]

    def test_follows_the_system_until_a_choice_is_made(self):
        self.assertEqual(self.page_lang("nl-NL,nl;q=0.9,en;q=0.8"), "nl")
        self.assertEqual(self.page_lang("en-US,en;q=0.9"), "en")
        self.assertEqual(self.page_lang(), "en")

    def test_choice_in_settings_wins(self):
        status, _ = self.call("PUT", "/api/settings", {"language": "nl"})
        self.assertEqual(status, 200)
        self.assertEqual(self.page_lang("en-US"), "nl")
        status, data = self.call("GET", "/api/state")
        self.assertEqual(json.loads(data)["language"], "nl")
        self.call("PUT", "/api/settings", {"language": "en"})
        self.assertEqual(self.page_lang("nl-NL"), "en")

    def test_unknown_language_is_refused(self):
        status, _ = self.call("PUT", "/api/settings", {"language": "fr"})
        self.assertEqual(status, 400)

    def test_dutch_dictionary_ships_with_the_app(self):
        here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
        with open(os.path.join(here, "index.html"), encoding="utf-8") as handle:
            html = handle.read()
        self.assertLess(html.index("nl.js"), html.index("app.js"))
        self.assertLess(html.index("i18n.js"), html.index("app.js"))
        with open(os.path.join(here, "nl.js"), encoding="utf-8") as handle:
            data = json.loads(handle.read().split("=", 1)[1].rstrip().rstrip(";"))
        self.assertEqual(data["exact"]["Settings"], "Instellingen")
        self.assertGreater(len(data["patterns"]), 100)


if __name__ == "__main__":
    unittest.main()


class TranslationHygieneTests(unittest.TestCase):
    """De vertaaltabel moet geen dubbele en geen onbereikbare sleutels hebben."""

    @classmethod
    def setUpClass(cls):
        cls.root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.web = os.path.join(cls.root, "web")
        with open(os.path.join(cls.web, "nl.js"), encoding="utf-8") as handle:
            raw = handle.read().split("=", 1)[1].rstrip().rstrip(";")
        cls.duplicates = []

        def hook(pairs):
            seen = {}
            for key, value in pairs:
                if key in seen:
                    cls.duplicates.append(key)
                seen[key] = value
            return seen

        cls.data = json.loads(raw, object_pairs_hook=hook)

    @staticmethod
    def norm(text):
        return " ".join(str(text).split())

    def haystack(self):
        """Alles waar een sleutel vandaan kan komen: de pagina, de JS en de serverzinnen."""
        parts = []
        for name in sorted(os.listdir(self.web)):
            if name.endswith(".html") or (name.endswith(".js") and name != "nl.js"):
                with open(os.path.join(self.web, name), encoding="utf-8") as handle:
                    parts.append(handle.read())
        skip = {".git", ".venv", "dist", "build", "__pycache__", ".logs", "packaging", ".pytest_cache"}
        for base, dirs, files in os.walk(self.root):
            dirs[:] = [name for name in dirs if name not in skip]
            for name in files:
                if name.endswith(".py"):
                    with open(os.path.join(base, name), encoding="utf-8", errors="ignore") as handle:
                        parts.append(handle.read())
        return self.norm("\n".join(parts))

    def test_no_duplicate_keys(self):
        self.assertEqual(self.duplicates, [], "dubbele sleutels in nl.js: %s" % ", ".join(self.duplicates[:5]))

    def test_every_html_key_is_used(self):
        hay = self.haystack()
        orphans = [key for key in self.data["html"] if self.norm(key) not in hay]
        self.assertEqual(
            orphans, [],
            "vertalingen zonder bron in de app: %s" % " | ".join(key[:60] for key in orphans[:3]),
        )


class PatternPlaceholderTests(unittest.TestCase):
    """Een patroon vervangt {} door {0}, {1}, …; een letterlijke {} blijft staan."""

    @classmethod
    def setUpClass(cls):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", "nl.js"), encoding="utf-8") as handle:
            data = json.loads(handle.read().split("=", 1)[1].rstrip().rstrip(";"))
        cls.patterns = data["patterns"]

    def test_every_translation_fills_its_placeholders(self):
        broken = []
        for source, target in self.patterns:
            slots = source.count("{}")
            if "{}" in target:
                broken.append((source, target, "letterlijke {}"))
                continue
            for index in re.findall(r"\{(\d+)\}", target):
                if int(index) >= slots:
                    broken.append((source, target, "{%s} zonder plaats" % index))
                    break
        self.assertEqual(
            broken, [],
            "vertaalpatronen met een kapotte plaatsaanduiding: %s"
            % " | ".join("%r -> %r (%s)" % row for row in broken[:3]),
        )
