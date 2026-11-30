"""Feedback van een artiest: luisterpagina in het beatpack, code terug in DAWScanner."""

import os
import tempfile
import unittest
import zipfile

import delivery
import feedback
import indexer


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "i.db")
        indexer.init_db(self.db)
        with indexer.session(self.db) as conn:
            self.ids = []
            for title in ("Draai", "Congo", "Other"):
                cursor = conn.execute(
                    "INSERT INTO projects(path, kind, root, name, dir, size, mtime, title) "
                    "VALUES(?, 'flp', ?, ?, ?, 1, 1, ?)",
                    (os.path.join(self.tmp.name, f"{title}.flp"), self.tmp.name, f"{title}.flp", self.tmp.name, title))
                self.ids.append(cursor.lastrowid)
            feedback.remember_pack(conn, "tok123", "Puma beats", self.ids[:2])
            conn.commit()

    def code(self, items, artist="Puma", pack="tok123"):
        return feedback.encode({"pack": pack, "artist": artist, "items": items})

    def test_picks_become_tags_and_moments(self):
        draai, congo, other = self.ids
        text = "My picks — paste this in DAWScanner:\n" + self.code([
            {"id": draai, "verdict": "want", "note": "hard", "moments": [{"t": 45.5, "text": "drop the hats"}]},
            {"id": congo, "verdict": "pass"},
            {"id": other, "verdict": "want"},  # niet in dit pack: genegeerd
        ])
        with indexer.session(self.db) as conn:
            result = feedback.apply(conn, self.db, text)
            self.assertEqual((result["want"], result["pass"], result["projects"]), (["Draai"], ["Congo"], 2))
            self.assertEqual(indexer.project_tags(conn, draai), ["Puma: want"])
            self.assertEqual(indexer.project_tags(conn, other), [])
            moments = indexer.project_moments(conn, draai)
            self.assertEqual([(m["seconds"], m["body"], m["author"]) for m in moments],
                             [(0.0, "hard", "Puma"), (45.5, "drop the hats", "Puma")])
            # Opnieuw inlezen met een ander oordeel vervangt, verdubbelt niet.
            feedback.apply(conn, self.db, self.code([{"id": draai, "verdict": "maybe"}]))
            self.assertEqual(indexer.project_tags(conn, draai), ["Puma: maybe"])
            self.assertEqual(indexer.project_moments(conn, draai), [])

    def test_strange_or_broken_codes_are_refused(self):
        with indexer.session(self.db) as conn:
            for bad, message in (("hello", "not a feedback code"),
                                 ("DAWSCANNER-FEEDBACK:%%%", "not a feedback code"),
                                 ("DAWSCANNER-FEEDBACK:abc", "damaged"),
                                 (self.code([{"id": self.ids[0], "verdict": "want"}], pack="other"), "did not make"),
                                 (self.code([{"id": 999, "verdict": "want"}]), "none of the beats")):
                with self.assertRaisesRegex(ValueError, message):
                    feedback.apply(conn, self.db, bad)

    def test_a_beatpack_carries_the_listening_page(self):
        render = os.path.join(self.tmp.name, "draai.wav")
        with open(render, "wb") as handle:
            handle.write(b"RIFF" + b"\x00" * 64)
        export = os.path.join(self.tmp.name, "export")
        os.makedirs(export)
        project = {"id": self.ids[0], "title": "Draai </script>", "tempo": 140.0, "preview": render,
                   "musical_key": "A minor", "path": "/x/a.flp"}
        result = delivery.build_beatpack([project], export, "Puma beats", token="tok123", producer="Mabuto")
        with zipfile.ZipFile(result["path"]) as archive:
            names = archive.namelist()
            page = archive.read("Listen & pick.html").decode()
        self.assertIn("Draai script - 140bpm - Am.wav", names)
        self.assertIn('"pack": "tok123"', page)
        self.assertIn('"file": "Draai script - 140bpm - Am.wav"', page)
        self.assertNotIn("Draai </script>", page)  # een titel kan de pagina niet breken
        self.assertIn("Draai <\\/script>", page)


if __name__ == "__main__":
    unittest.main()
