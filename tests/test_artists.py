"""Het profiel van een artiest: wat hij kreeg, koos en wat bij hem past."""

import os
import tempfile
import unittest

import artists
import feedback
import indexer


class ArtistTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "i.db")
        indexer.init_db(self.db)
        render = os.path.join(self.tmp.name, "r.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF")
        self.ids = {}
        rows = [  # titel, tempo, toonsoort, categorie
            ("Drill A", 142, "F# minor", "Drill"), ("Drill B", 144, "A minor", "Drill"),
            ("Afro C", 104, "C major", "Afro"), ("Drill D", 140, "C# minor", "Drill"),
            ("Afro E", 102, "G major", "Afro"), ("Drill New", 143, "F# minor", "Drill"),
            ("Drill New 2", 141, "C major", "Drill"), ("Slow Pad", 70, "D major", "Ambient"),
        ]
        with indexer.session(self.db) as conn:
            for title, bpm, key, cat in rows:
                cursor = conn.execute(
                    "INSERT INTO projects(path, kind, root, name, dir, size, mtime, title, tempo, musical_key, "
                    "category, preview) VALUES(?, 'flp', ?, ?, ?, 1, 1, ?, ?, ?, ?, ?)",
                    (os.path.join(self.tmp.name, f"{title}.flp"), self.tmp.name, f"{title}.flp", self.tmp.name,
                     title, bpm, key, cat, render))
                self.ids[title] = cursor.lastrowid
            pack = [self.ids[t] for t in ("Drill A", "Drill B", "Afro C", "Drill D", "Afro E")]
            feedback.remember_pack(conn, "tok", "For Puma", pack)
            conn.commit()
            code = feedback.encode({"pack": "tok", "artist": "Puma", "items": [
                {"id": self.ids["Drill A"], "verdict": "want"},
                {"id": self.ids["Drill B"], "verdict": "want"},
                {"id": self.ids["Drill D"], "verdict": "maybe", "note": "darker"},
                {"id": self.ids["Afro C"], "verdict": "pass"},
            ]})
            feedback.apply(conn, self.db, code)

    def test_the_profile_knows_what_he_got_and_chose(self):
        with indexer.session(self.db) as conn:
            listed = artists.list_artists(conn)
            self.assertEqual([(a["name"], a["sent"], a["want"], a["maybe"], a["pass"]) for a in listed],
                             [("Puma", 5, 2, 1, 1)])
            found = artists.profile(conn, "puma")  # hoofdletters maken niet uit
        self.assertEqual(found["name"], "Puma")
        verdicts = {pick["title"]: pick["verdict"] for pick in found["picks"]}
        self.assertEqual(verdicts["Afro E"], "")  # gekregen, niets over gezegd
        self.assertEqual(found["taste"]["bpm_mid"], 142)
        self.assertEqual(found["taste"]["mode"], "minor")
        self.assertEqual(found["taste"]["categories"], ["Drill"])

    def test_suggestions_fit_his_taste_and_skip_what_he_had(self):
        with indexer.session(self.db) as conn:
            found = artists.profile(conn, "Puma")
        titles = [item["title"] for item in found["suggestions"]]
        self.assertEqual(titles[0], "Drill New")       # tempo, toonsoort én categorie
        self.assertIn("Drill New 2", titles)
        self.assertNotIn("Slow Pad", titles)            # past nergens bij
        self.assertNotIn("Drill A", titles)             # had hij al
        self.assertIn("F#m", found["suggestions"][0]["why"])

    def test_unknown_artist(self):
        with indexer.session(self.db) as conn:
            self.assertIsNone(artists.profile(conn, "Nobody"))

    def test_relative_keys_count_as_close(self):
        self.assertEqual(artists._key_distance("A minor", "C major"), 1)
        self.assertEqual(artists._key_distance("F# minor", "F# minor"), 0)
        self.assertEqual(artists._key_distance("F# minor", "F# major"), 1)
        self.assertEqual(artists._key_distance("F# minor", "D major"), 2)
