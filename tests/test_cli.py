import json
import os
import tempfile
import unittest

import indexer
import dawscanner


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        with indexer.session(self.db) as conn, conn:
            rows = (
                ("/p/Techno/A.flp", "A.flp", "Midnight", 128.0, 1, "/p/Techno/A.wav"),
                ("/p/Techno/B.flp", "B.flp", "Slow One", 90.0, 0, None),
            )
            for path, name, title, tempo, favorite, preview in rows:
                conn.execute(
                    "INSERT INTO projects(path, kind, root, name, dir, size, mtime, title, tempo, "
                    "favorite, samples_missing, preview) VALUES (?, 'flp', '/p', ?, ?, 10, 1.0, ?, ?, ?, 0, ?)",
                    (path, name, "/p/Techno", title, tempo, favorite, preview),
                )
            conn.execute("INSERT INTO sample_names(raw) VALUES ('kick.wav')")
            name_id = conn.execute("SELECT id FROM sample_names").fetchone()[0]
            project = conn.execute("SELECT id FROM projects WHERE name = 'A.flp'").fetchone()[0]
            conn.execute(
                "INSERT INTO samples(project_id, name_id, status) VALUES (?, ?, 'missing')",
                (project, name_id),
            )
            conn.execute(
                "INSERT INTO audio_files(path, root, dir, name, size, mtime, duration) "
                "VALUES ('/p/Techno/A.wav', '/p', '/p/Techno', 'A.wav', 20, 1.0, 180)"
            )
            conn.execute(
                "INSERT INTO audio_files(path, root, dir, name, size, mtime, duration) "
                "VALUES ('/p/Samples/unused.wav', '/p', '/p/Samples', 'unused.wav', 30, 1.0, 5)"
            )

    def test_parse_query_reads_filters_and_free_text(self):
        text, params = dawscanner.parse_query('club bpm:>120 cat:"Drum & Bass"')
        self.assertEqual(text, "club")
        self.assertEqual(params, {"bpm_min": "120", "category": "Drum & Bass"})
        text, params = dawscanner.parse_query("bpm:120-140 fav:yes")
        self.assertEqual(text, "")
        self.assertEqual(params, {"bpm_min": "120", "bpm_max": "140", "favorite": "1"})
        text, params = dawscanner.parse_query("notakey:1 kick")
        self.assertEqual(text, "notakey:1 kick")
        self.assertEqual(params, {})

    def test_search_uses_the_same_index_as_the_app(self):
        result = dawscanner.search(self.db, "bpm:>120")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["name"], "A.flp")
        self.assertEqual(dawscanner.search(self.db, "Midnight")["total"], 1)
        self.assertEqual(dawscanner.search(self.db, "", {"favorite": "1"})["total"], 1)
        self.assertEqual(dawscanner.search(self.db, "", limit=1)["page_size"], 1)

    def test_stats_counts_the_index(self):
        data = dawscanner.stats(self.db)
        self.assertEqual(data["projects"], 2)
        self.assertEqual(data["favorites"], 1)
        self.assertEqual(data["with_render"], 1)
        self.assertEqual(data["audio_files"], 2)
        self.assertEqual(sum(item["count"] for item in data["labels"]), 0)

    def test_sample_usage_and_unused_audio(self):
        used = dawscanner.sample_usage(self.db, "kick")
        self.assertEqual([item["name"] for item in used], ["A.flp"])
        unused = dawscanner.unused_samples(self.db, limit=10)
        self.assertEqual([item["name"] for item in unused], ["unused.wav"])

    def test_main_prints_the_rows(self):
        self.assertEqual(dawscanner.main(["--db", self.db, "search", "bpm:>120"]), 0)
        self.assertEqual(
            dawscanner.main(["--db", self.db, "stats", "--json"]), 0
        )


if __name__ == "__main__":
    unittest.main()
