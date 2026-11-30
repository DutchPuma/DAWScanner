import os
import plistlib
import tempfile
import time
import unittest

import indexer
import logic_parse
from tests.flp_builder import project_blob


def chunk(tag: str, payload: bytes) -> bytes:
    header = bytearray(36)
    header[0:4] = tag[::-1].encode("latin1")
    header[28:36] = len(payload).to_bytes(8, "little")
    return bytes(header) + payload


def project_data(tempo: float | None = None) -> bytes:
    """Een minimaal ProjectData zoals Logic het schrijft: kop + chunks."""
    header = b"\x23\x47\xc0\xab" + b"\x00" * 4 + b"\x00" * 8 + b"\x00" * 8
    body = b""
    if tempo is not None:
        event = bytearray(32)
        event[0] = 0x60
        event[16:20] = int(round(tempo * 10000)).to_bytes(4, "little")
        body += chunk("EvSq", bytes(event))
    return header + body


class LogicParseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def bundle(self, name: str, *, tempo: float | None = None,
               plist: dict | None = None) -> str:
        path = os.path.join(self.tmp.name, name)
        os.makedirs(os.path.join(path, "Alternatives", "000"))
        os.makedirs(os.path.join(path, "Resources"))
        with open(os.path.join(path, "Alternatives", "000", "ProjectData"), "wb") as fh:
            fh.write(project_data(tempo))
        if plist is not None:
            with open(os.path.join(path, "Resources", "ProjectInformation.plist"), "wb") as fh:
                plistlib.dump(plist, fh)
        return path

    def test_tempo_from_tempo_map(self):
        self.assertEqual(logic_parse.tempo_from_projectdata(project_data(128.0)), 128.0)
        self.assertIsNone(logic_parse.tempo_from_projectdata(project_data(None)))
        self.assertIsNone(logic_parse.tempo_from_projectdata(b"niet echt een project"))

    def test_reads_plist_metadata_and_projectdata_tempo(self):
        path = self.bundle(
            "Mijn nummer.logicx",
            tempo=97.5,
            plist={"Title": "Mijn nummer", "Artist": "Dylan", "Genre": "Zouk"},
        )
        meta = logic_parse.read_logic_project(path, True)
        self.assertEqual(meta["title"], "Mijn nummer")
        self.assertEqual(meta["author"], "Dylan")
        self.assertEqual(meta["genre"], "Zouk")
        self.assertEqual(meta["tempo"], 97.5)
        self.assertIsNone(meta["error"])

    def test_plist_tempo_wins_and_missing_data_is_tolerated(self):
        path = self.bundle("Tweede.logicx", tempo=90.0, plist={"Tempo": "101,5"})
        meta = logic_parse.read_logic_project(path, True)
        self.assertEqual(meta["tempo"], 101.5)
        self.assertIsNone(meta["title"])

    def test_loose_logic_file_has_no_metadata(self):
        meta = logic_parse.read_logic_project("/ergens/Oud nummer.logic", False)
        self.assertEqual(meta, {
            "title": None, "author": None, "genre": None, "tempo": None, "error": None,
            "key": None, "time_signature": None, "tracks": None, "sample_rate": None,
            "logic_version": None, "audio_files": [], "unused_audio": 0,
        })

    def test_metadata_plist_gives_key_signature_tracks_and_audio_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "Song")
            bundle = os.path.join(folder, "Song.logicx")
            os.makedirs(os.path.join(bundle, "Alternatives", "000"))
            os.makedirs(os.path.join(bundle, "Resources"))
            os.makedirs(os.path.join(bundle, "Media", "Audio Files"))
            os.makedirs(os.path.join(folder, "Audio Files"))
            for path in (os.path.join(bundle, "Media", "Audio Files", "kick.wav"),
                         os.path.join(folder, "Audio Files", "vox.wav")):
                with open(path, "wb") as fh:
                    fh.write(b"RIFF")
            with open(os.path.join(bundle, "Alternatives", "000", "MetaData.plist"), "wb") as fh:
                plistlib.dump({
                    "BeatsPerMinute": 92.0, "SongKey": "A", "SongGenderKey": "minor",
                    "SongSignatureNumerator": 6, "SongSignatureDenominator": 8,
                    "NumberOfTracks": 14, "SampleRate": 48000,
                    "AudioFiles": ["Media/Audio Files/kick.wav", "Audio Files/vox.wav", "/elders/weg.wav"],
                    "UnusedAudioFiles": ["oud.wav"],
                }, fh)
            with open(os.path.join(bundle, "Resources", "ProjectInformation.plist"), "wb") as fh:
                plistlib.dump({"LastSavedFrom": "11.1.2"}, fh, fmt=plistlib.FMT_BINARY)
            meta = logic_parse.read_logic_project(bundle, True)
        self.assertEqual(meta["tempo"], 92.0)
        self.assertEqual(meta["key"], "A minor")
        self.assertEqual(meta["time_signature"], "6/8")
        self.assertEqual(meta["tracks"], 14)
        self.assertEqual(meta["sample_rate"], 48000)
        self.assertEqual(meta["logic_version"], "11.1.2")
        self.assertEqual(meta["unused_audio"], 1)
        self.assertEqual(len(meta["audio_files"]), 3)
        self.assertTrue(meta["audio_files"][0].endswith(os.path.join("Media", "Audio Files", "kick.wav")))
        self.assertTrue(meta["audio_files"][1].endswith(os.path.join("Song", "Audio Files", "vox.wav")))
        self.assertEqual(meta["audio_files"][2], "/elders/weg.wav")

    def test_odd_metadata_values_are_ignored(self):
        values = {"songkey": " ", "songsignaturenumerator": 7, "songsignaturedenominator": 3}
        self.assertIsNone(logic_parse.song_key(values))
        self.assertIsNone(logic_parse.time_signature(values))


class LogicScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(os.path.join(self.root, "Muziek"))
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)

        bundle = os.path.join(self.root, "Muziek", "Mijn nummer.logicx")
        os.makedirs(os.path.join(bundle, "Alternatives", "000"))
        os.makedirs(os.path.join(bundle, "Resources"))
        os.makedirs(os.path.join(bundle, "Media", "Audio Files"))
        self.project_data_size = len(project_data(128.0))
        with open(os.path.join(bundle, "Alternatives", "000", "ProjectData"), "wb") as fh:
            fh.write(project_data(128.0))
        with open(os.path.join(bundle, "Resources", "ProjectInformation.plist"), "wb") as fh:
            plistlib.dump({"Title": "Mijn nummer", "Artist": "Dylan"}, fh)
        with open(os.path.join(bundle, "Media", "Audio Files", "take.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 64)
        with open(os.path.join(bundle, "Alternatives", "000", "MetaData.plist"), "wb") as fh:
            plistlib.dump({
                "SongKey": "F", "SongGenderKey": "major", "SongSignatureNumerator": 4,
                "SongSignatureDenominator": 4, "NumberOfTracks": 9, "SampleRate": 44100,
                "AudioFiles": ["Media/Audio Files/take.wav", "/elders/weg.wav"],
            }, fh)
        with open(os.path.join(self.root, "Muziek", "Mijn nummer.wav"), "wb") as fh:
            fh.write(b"RIFF" + b"\x00" * 400)
        with open(os.path.join(self.root, "Muziek", "Oud nummer.logic"), "wb") as fh:
            fh.write(b"logic5" + b"\x00" * 32)
        with open(os.path.join(self.root, "Muziek", "Beat.flp"), "wb") as fh:
            fh.write(project_blob(title="Beat", tempo=150.0))

        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, {"roots": [self.root], "sample_roots": []})

    def scan(self) -> dict:
        scanner = indexer.DAWScanner(self.db)
        self.assertTrue(scanner.start())
        deadline = time.time() + 20
        while scanner.status()["running"] and time.time() < deadline:
            time.sleep(0.02)
        status = scanner.status()
        self.assertFalse(status["running"], "scan hing")
        return status

    def projects(self) -> dict[str, dict]:
        with indexer.connect(self.db) as conn:
            data = indexer.query_projects(conn, {"page_size": 100})
        return {item["name"]: item for item in data["items"]}

    def test_bundle_and_loose_logic_are_indexed(self):
        self.scan()
        items = self.projects()
        self.assertEqual(set(items), {"Mijn nummer.logicx", "Oud nummer.logic", "Beat.flp"})

        bundle = items["Mijn nummer.logicx"]
        self.assertEqual(bundle["kind"], "logic")
        self.assertEqual(bundle["title"], "Mijn nummer")
        self.assertEqual(bundle["tempo"], 128.0)
        self.assertEqual(bundle["category"], "Muziek")
        self.assertEqual(bundle["size"], self.project_data_size)
        self.assertTrue(bundle["preview_url"], "render naast de bundel niet gevonden")
        self.assertTrue(bundle["preview"].endswith("Mijn nummer.wav"))

        loose = items["Oud nummer.logic"]
        self.assertEqual(loose["kind"], "logic")
        self.assertIsNone(loose["title"])
        self.assertIsNone(loose["preview_url"])
        self.assertEqual(loose["size"], len(b"logic5" + b"\x00" * 32))

        flp = items["Beat.flp"]
        self.assertEqual(flp["kind"], "flp")
        self.assertEqual(flp["tempo"], 150.0)

    def test_random_project_picks_logic_with_a_render(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            item = indexer.random_project(conn, {})
            self.assertIsNotNone(item)
            self.assertEqual(item["name"], "Mijn nummer.logicx")
            self.assertTrue(item["preview_url"])
            self.assertIsNone(indexer.random_project(conn, {"exclude": str(item["id"])}))

    def test_rescan_does_not_parse_again(self):
        self.scan()
        status = self.scan()
        self.assertEqual(status["projects_parsed"], 0)

    def test_project_detail_has_kind(self):
        self.scan()
        bundle = self.projects()["Mijn nummer.logicx"]
        with indexer.connect(self.db) as conn:
            project = indexer.get_project(conn, bundle["id"])
        self.assertEqual(project["kind"], "logic")
        self.assertEqual(project["title"], "Mijn nummer")
        # De audiobestanden uit MetaData.plist: één in de bundel, één onvindbaar.
        self.assertEqual(
            sorted(sample["status"] for sample in project["samples"]), ["missing", "ok"]
        )

    def test_logic_details_and_audio_files_reach_the_index(self):
        self.scan()
        item = self.projects()["Mijn nummer.logicx"]
        with indexer.connect(self.db) as conn:
            project = indexer.get_project(conn, item["id"])
        self.assertEqual(project["extra"]["key"], "F major")
        self.assertEqual(project["extra"]["time_signature"], "4/4")
        self.assertEqual(project["extra"]["sample_rate"], 44100)
        self.assertEqual(project["channels"], 9)
        self.assertEqual(project["samples_total"], 2)
        self.assertEqual(project["samples_missing"], 1)

    def test_old_logic_rows_without_details_are_read_again(self):
        self.scan()
        with indexer.connect(self.db) as conn:
            conn.execute("UPDATE projects SET extra = NULL, channels = NULL WHERE kind = 'logic'")
            conn.commit()
        self.scan()
        item = self.projects()["Mijn nummer.logicx"]
        with indexer.connect(self.db) as conn:
            project = indexer.get_project(conn, item["id"])
        self.assertEqual(project["channels"], 9)
