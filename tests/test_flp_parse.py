import os
import struct
import tempfile
import unittest

from flp_parse import parse_flp, parse_flp_song
from tests.flp_builder import (
    ascii_text,
    build_flp,
    event,
    project_blob,
    song_blob,
    text,
)


class ParseFlpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, data: bytes, name: str = "test.flp") -> str:
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_reads_header_and_metadata(self):
        blob = project_blob(
            title="Midnight Drive",
            tempo=124.5,
            plugins=("Serum", "Fruity Parametric EQ 2"),
            samples=(r"D:\Samples\kick.wav", r"%FLStudioFactoryData%\Data\clap.wav"),
            vst_dlls=(r"C:\Program Files\VST\Vital.dll",),
            comments="mooie track",
        )
        result = parse_flp(self.write(blob))
        self.assertTrue(result["ok"], result["error"])
        self.assertEqual(result["title"], "Midnight Drive")
        self.assertEqual(result["tempo"], 124.5)
        self.assertEqual(result["version"], "20.9.2.2963")
        self.assertEqual(result["author"], "Tester")
        self.assertEqual(result["genre"], "Techno")
        self.assertEqual(result["ppq"], 96)
        self.assertEqual(result["channels"], 3)
        self.assertIn("Serum", result["plugins"])
        self.assertIn("Fruity Parametric EQ 2", result["plugins"])
        self.assertIn("Vital", result["plugins"])
        self.assertEqual(result["samples"][0], r"D:\Samples\kick.wav")
        self.assertEqual(len(result["samples"]), 2)
        self.assertEqual(result["comments"], "mooie track")

    def test_legacy_tempo_events(self):
        blob = build_flp([
            event(66, struct.pack("<H", 120)),
            event(93, struct.pack("<H", 500)),
            event(194, text("Old project")),
        ])
        result = parse_flp(self.write(blob))
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(result["tempo"], 120.5, places=3)

    def test_ignores_ui_noise_as_plugins(self):
        blob = project_blob(
            plugins=("BooBass", "Fruity Wrapper", "Sampler"),
            extra_text_events=("Zipped", "Iconified", "100% L", "Fruity Limiter"),
        )
        result = parse_flp(self.write(blob))
        # "Sampler" is a channel-type label, not a plugin worth indexing.
        self.assertEqual(result["plugins"], ["BooBass", "Fruity Limiter"])

    def test_rtf_comments_are_cleaned(self):
        blob = project_blob(comments=r"{\rtf1\ansi\deff0 Hello\par World}")
        result = parse_flp(self.write(blob))
        self.assertTrue(result["ok"])
        self.assertEqual(result["comments"], "Hello\nWorld")

    def test_non_flp_file_reports_error(self):
        result = parse_flp(self.write(b"not an flp at all", "broken.flp"))
        self.assertFalse(result["ok"])
        self.assertIn("FLhd", result["error"])
        self.assertEqual(result["plugins"], [])

    def test_truncated_event_section_reports_error(self):
        blob = project_blob(title="Cut")
        result = parse_flp(self.write(blob[: len(blob) - 4]))
        self.assertFalse(result["ok"])

    def test_missing_file_reports_error(self):
        result = parse_flp(os.path.join(self.tmp.name, "nope.flp"))
        self.assertFalse(result["ok"])
        self.assertIn("cannot read", result["error"])

    def test_optional_real_world_samples(self):
        folder = os.environ.get("FLP_TEST_DIR")
        if not folder:
            self.skipTest("zet FLP_TEST_DIR om echte .flp-bestanden te testen")
        files = [os.path.join(folder, name) for name in os.listdir(folder) if name.lower().endswith(".flp")]
        self.assertTrue(files, "geen .flp-bestanden gevonden")
        for path in files:
            with self.subTest(path=path):
                result = parse_flp(path)
                self.assertTrue(result["ok"], result["error"])
                self.assertIsNotNone(result["tempo"])
                self.assertGreater(result["ppq"], 0)


class ParseSongTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, data: bytes, name: str = "song.flp") -> str:
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def song(self):
        blob = song_blob(
            tempo=128.0,
            channels=[
                {
                    "iid": 0,
                    "sample": r"D:\Samples\kick.wav",
                    "generator": "Sampler",
                    "root": 72,
                    "fine": -100,
                    "volume": 8000,
                    "pan": 3200,
                },
                {"iid": 1, "generator": "Serum", "type_hint": "VST2"},
                {"iid": 2, "name": "Loop", "sample": "loop.wav", "type_hint": "Audio Clip"},
                {"iid": 3, "name": "Bass", "generator": "BooBass"},
            ],
            patterns=[
                {"id": 2, "name": "Beat", "notes": [(0, 60, 48, 0, 100, 64), (48, 64, 24, 0, 90, 32)]},
                {"id": 5, "name": "Fill", "notes": [(0, 72, 96, 0, 110, 64)]},
            ],
            playlist=[
                {"position": 0, "length": 384, "pattern": 2, "track": 0},
                {"position": 384, "length": 192, "pattern": 5, "track": 1},
                {"position": 0, "length": 768, "channel": 2, "track": 2,
                 "trim": (1500.0, 3768.0)},
            ],
        )
        return parse_flp_song(self.write(blob))

    def test_reads_channels(self):
        song = self.song()
        self.assertTrue(song["ok"], song["error"])
        self.assertEqual(song["tempo"], 128.0)
        self.assertEqual(song["ppq"], 96)
        channels = {channel["iid"]: channel for channel in song["channels"]}
        self.assertEqual(len(channels), 4)

        kick = channels[0]
        self.assertEqual(kick["kind"], "sampler")
        self.assertEqual(kick["name"], "kick")
        self.assertEqual(kick["sample"], r"D:\Samples\kick.wav")
        self.assertEqual(kick["root"], 72)
        self.assertEqual(kick["fine"], -100)
        self.assertAlmostEqual(kick["volume"], 0.8)
        self.assertAlmostEqual(kick["pan"], -0.5)

        self.assertEqual(channels[1]["kind"], "generator")
        self.assertEqual(channels[1]["name"], "Serum")
        loop = channels[2]
        self.assertEqual(loop["kind"], "audio_clip")
        self.assertEqual(loop["name"], "Loop")
        self.assertEqual(channels[3]["name"], "Bass")

    def test_reads_patterns_and_notes(self):
        song = self.song()
        patterns = {pattern["id"]: pattern for pattern in song["patterns"]}
        self.assertEqual(set(patterns), {2, 5})
        self.assertEqual(patterns[2]["name"], "Beat")
        self.assertEqual(patterns[2]["notes"], [
            [0, 60, 48, 0, 100, 64, 120],
            [48, 64, 24, 0, 90, 32, 120],
        ])
        self.assertEqual(patterns[5]["notes"], [[0, 72, 96, 0, 110, 64, 120]])

    def test_reads_playlist_arrangement(self):
        song = self.song()
        self.assertEqual(len(song["pattern_clips"]), 2)
        first = song["pattern_clips"][0]
        self.assertEqual(first["position"], 0)
        self.assertEqual(first["length"], 384)
        self.assertEqual(first["pattern"], 2)
        self.assertEqual(first["track"], 0)
        self.assertEqual(song["pattern_clips"][1]["pattern"], 5)
        self.assertEqual(song["pattern_clips"][1]["track"], 1)
        # FL 20 heeft nog geen trimvelden; het startpunt blijft dan 0.
        self.assertEqual(song["channel_clips"], [
            {"position": 0, "length": 768, "channel": 2, "track": 2, "start": 0.0}
        ])

    def test_reads_the_names_of_playlist_tracks(self):
        blob = song_blob(
            channels=[{"iid": 0, "name": "Take", "sample": "take.wav", "type_hint": "Audio Clip"}],
            playlist=[{"position": 0, "length": 384, "channel": 0, "track": 1}],
            track_names={0: "Lead", 1: "", 2: "Adlibs"},
        )
        song = parse_flp_song(self.write(blob))
        self.assertTrue(song["ok"], song["error"])
        # 0 = het bovenste spoor, net als "track" bij de clips; naamloze sporen ontbreken.
        self.assertEqual(song["track_names"], {0: "Lead", 2: "Adlibs"})
        self.assertEqual(song["channel_clips"][0]["track"], 1)

    def test_used_channels_counts_every_arrangement(self):
        blob = song_blob(
            channels=[
                {"iid": 0, "name": "Take", "sample": "take.wav", "type_hint": "Audio Clip"},
                {"iid": 1, "name": "Alt", "sample": "alt.wav", "type_hint": "Audio Clip"},
                {"iid": 2, "name": "Piano", "sample": "piano.wav"},
            ],
            playlists=[
                [{"position": 0, "length": 384, "channel": 0, "track": 0}],
                [{"position": 0, "length": 768, "channel": 1, "track": 1}],
            ],
        )
        song = parse_flp_song(self.write(blob))
        self.assertTrue(song["ok"], song["error"])
        self.assertEqual(song["used_channels"], [0, 1])
        # De speler pakt het volste arrangement; bij gelijke lengte het eerste.
        self.assertEqual([clip["channel"] for clip in song["channel_clips"]], [0])

        zonder = parse_flp_song(self.write(song_blob(
            channels=[{"iid": 0, "sample": "take.wav", "type_hint": "Audio Clip"}],
        )))
        self.assertEqual(zonder["used_channels"], [])

    def test_reads_clip_trim_for_new_layout(self):
        blob = song_blob(
            version="21.2.3.3586",
            channels=[{"iid": 0, "sample": "loop.wav", "type_hint": "Audio Clip"}],
            playlist=[{
                "position": 0, "length": 384, "channel": 0, "track": 0,
                "trim": (1500.0, 3768.0),
            }],
        )
        song = parse_flp_song(self.write(blob))
        self.assertTrue(song["ok"], song["error"])
        self.assertEqual(song["channel_clips"], [
            {"position": 0, "length": 384, "channel": 0, "track": 0, "start": 1.5}
        ])

        blob = song_blob(
            version="25.2.4.4960",
            fl25=True,
            channels=[{"iid": 0, "sample": "loop.wav", "type_hint": "Audio Clip"}],
            playlist=[{
                "position": 0, "length": 384, "channel": 0, "track": 0,
                "trim": (2500.0, 4000.0),
            }],
        )
        song = parse_flp_song(self.write(blob))
        self.assertTrue(song["ok"], song["error"])
        self.assertEqual(song["channel_clips"][0]["start"], 2.5)

    def test_pattern_without_notes_is_dropped(self):
        blob = song_blob(
            channels=[{"iid": 0, "generator": "Serum"}],
            patterns=[{"id": 1, "name": "Leeg"}],
        )
        song = parse_flp_song(self.write(blob))
        self.assertTrue(song["ok"], song["error"])
        self.assertEqual(song["patterns"], [])

    def test_reads_fl21_note_opcode(self):
        blob = song_blob(
            version="21.2.3.3586",
            note_event=208,
            channels=[{"iid": 0, "sample": "kick.wav", "generator": "Sampler"}],
            patterns=[{"id": 1, "name": "Beat", "notes": [(0, 60, 48, 0, 100, 64)]}],
            playlist=[{"position": 0, "length": 384, "pattern": 1, "track": 0}],
        )
        song = parse_flp_song(self.write(blob))
        self.assertTrue(song["ok"], song["error"])
        self.assertEqual(song["version"], "21.2.3.3586")
        self.assertEqual(song["patterns"][0]["notes"], [[0, 60, 48, 0, 100, 64, 120]])
        self.assertEqual(len(song["pattern_clips"]), 1)

    def test_reads_fl25_layout(self):
        blob = song_blob(
            version="25.2.4.4960",
            fl25=True,
            channels=[
                {"iid": 0, "name": "Kick", "sample": "kick.wav", "generator": "Sampler"},
                {"iid": 1, "name": "Lead", "generator": "Serum"},
            ],
            patterns=[{"id": 1, "name": "P1", "notes": [(0, 60, 48, 0, 100, 64)]}],
            playlist=[{"position": 0, "length": 384, "pattern": 1, "track": 0}],
        )
        song = parse_flp_song(self.write(blob))
        self.assertTrue(song["ok"], song["error"])
        self.assertEqual(song["version"], "25.2.4.4960")
        channels = {channel["iid"]: channel for channel in song["channels"]}
        self.assertEqual(channels[0]["name"], "Kick")
        self.assertEqual(channels[0]["kind"], "sampler")
        self.assertEqual(channels[1]["name"], "Lead")
        self.assertEqual(song["patterns"][0]["name"], "P1")
        self.assertEqual(len(song["patterns"][0]["notes"]), 1)
        self.assertEqual(len(song["pattern_clips"]), 1)

    def test_broken_file_reports_error(self):
        song = parse_flp_song(self.write(b"FLhd\x06\x00", "broken.flp"))
        self.assertFalse(song["ok"])
        self.assertTrue(song["error"])
        self.assertEqual(song["channels"], [])
        self.assertEqual(song["patterns"], [])


class MixerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, data: bytes, name: str = "mixer.flp") -> str:
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def project(self, *, base=0, fl25=False, insert=2):
        blob = song_blob(
            channels=[
                {"iid": 0, "sample": "vocal.wav", "type_hint": "Audio Clip", "insert": insert},
                {"iid": 1, "sample": "kick.wav", "generator": "Sampler"},
            ],
            mixer=[
                {"index": 0, "volume": 6400, "effects": ((9, "Fruity Limiter"),)},
                {"index": 1},
                {
                    "index": 2,
                    "volume": 12135,
                    "pan": -2125,
                    "effects": ((0, "Fruity Limiter"), (2, "Fruity Parametric EQ 2")),
                    "vst_effects": ((1, "Auto-Tune Pro"),),
                },
            ],
            fl25=fl25,
            mixer_base=base,
        )
        return parse_flp_song(self.write(blob))

    def test_reads_faders_and_effect_chain(self):
        song = self.project()
        self.assertTrue(song["ok"], song["error"])
        mixer = song["mixer"]
        self.assertTrue(mixer["routing"])
        self.assertEqual(len(mixer["inserts"]), 3)

        master = mixer["inserts"][0]
        self.assertEqual(master["volume"], 6400)
        self.assertEqual([item["name"] for item in master["effects"]], ["Fruity Limiter"])
        # Een insert zonder effecten en met standaardwaarden blijft leeg.
        self.assertEqual(mixer["inserts"][1]["effects"], [])

        insert = mixer["inserts"][2]
        self.assertEqual(insert["volume"], 12135)
        self.assertEqual(insert["pan"], -2125)
        # Op slotvolgorde, en de VST achter zijn wrapper krijgt zijn eigen naam.
        self.assertEqual(
            [item["name"] for item in insert["effects"]],
            ["Fruity Limiter", "Auto-Tune Pro", "Fruity Parametric EQ 2"],
        )
        self.assertEqual([item["slot"] for item in insert["effects"]], [0, 1, 2])

        channels = {channel["iid"]: channel for channel in song["channels"]}
        self.assertEqual(channels[0]["insert"], 2)
        self.assertIsNone(channels[1]["insert"])

    def test_fl25_offsets_the_packed_insert_index(self):
        song = self.project(base=0x7000, fl25=True)
        self.assertTrue(song["ok"], song["error"])
        inserts = song["mixer"]["inserts"]
        self.assertEqual(sorted(inserts), [0, 1, 2])
        self.assertEqual(inserts[0]["volume"], 6400)
        self.assertEqual(inserts[2]["volume"], 12135)
        self.assertEqual(inserts[2]["pan"], -2125)
        # Zonder routing-byte in het bestand blijft de koppeling onbekend.
        self.assertFalse(song["mixer"]["routing"])

    def test_routing_between_inserts_and_send_levels(self):
        for fl25, base in ((False, 0), (True, 0x7000)):
            blob = song_blob(
                channels=[{"iid": 0, "sample": "vocal.wav", "insert": 2}],
                mixer=[
                    {"index": 0, "routes": [], "trimmed": fl25},
                    {"index": 1, "routes": [], "trimmed": fl25},
                    {"index": 2, "routes": [11], "trimmed": fl25},
                    {"index": 3, "routes": [0, 11], "send_levels": {11: 6400}, "trimmed": fl25},
                    {"index": 4, "routes": [0, 3], "send_levels": {3: 0}, "trimmed": fl25},
                ] + [{"index": i, "routes": [0], "trimmed": fl25} for i in range(5, 12)],
                fl25=fl25, mixer_base=base,
            )
            inserts = parse_flp_song(self.write(blob))["mixer"]["inserts"]
            self.assertEqual(inserts[1]["routes"], [])  # nergens heen: in FL stil
            self.assertEqual(inserts[2]["routes"], [11])  # een bus
            self.assertEqual(inserts[3]["routes"], [0, 11])  # master plus een send
            self.assertEqual(inserts[3]["send_levels"], {11: 6400})
            self.assertEqual(inserts[4]["send_levels"], {3: 0})  # alleen sidechain
            self.assertEqual(inserts[11]["routes"], [0])

    def test_project_without_mixer(self):
        blob = song_blob(channels=[{"iid": 0, "sample": "kick.wav"}])
        song = parse_flp_song(self.write(blob))
        self.assertTrue(song["ok"], song["error"])
        self.assertEqual(song["mixer"], {"inserts": {}, "routing": False})


if __name__ == "__main__":
    unittest.main()
