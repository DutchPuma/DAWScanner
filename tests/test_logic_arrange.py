import os
import tempfile
import unittest
import wave

import logic_arrange
from tests.logic_builder import channel, project_data, strip, write_project

BAR = 3840  # ticks per maat in 4/4 (960 per kwart)


def beat_project():
    files = [(6760, "beat.wav", "Audio Files", 44100, 2), (6912, "vocal#1.wav", "Audio Files", 44100, 1)]
    regions = [
        (6760, 7, 0, 771750, "beat.7"),          # 17,5 s = 7 maten op 96 BPM
        (6760, 9, 771750, 55125, "beat.9"),
        (6912, 2, 1000, 44100, "vocal#1.2"),
        (6912, 3, 0, 22050, "ongebruikt"),        # staat niet op de tijdlijn
    ]
    placements = [
        (34560, 1, 6760, 7),                      # maat 1 van het project
        (34560 + 7 * BAR, 1, 6760, 9),
        (34560 + 4 * BAR, 5, 6912, 2),
        (34560 + 4 * BAR, 5, 6912, 2),            # dubbel event telt één keer
        (34560, 3, 9999, 1),                      # onbekend bestand: weg
    ]
    return project_data(files, regions, placements)


class ArrangementTests(unittest.TestCase):
    def test_regions_files_tempo_and_positions(self):
        arrangement = logic_arrange.read_arrangement(beat_project())
        self.assertEqual(arrangement["tempo"], 96.0)
        self.assertEqual(arrangement["ppq"], 960)
        self.assertEqual(sorted(arrangement["files"]), [6760, 6912])
        self.assertEqual(arrangement["files"][6912]["channels"], 1)
        self.assertEqual(arrangement["files"][6760]["sample_rate"], 44100)
        self.assertEqual(arrangement["files"][6760]["folder"], "Audio Files")
        regions = arrangement["regions"]
        self.assertEqual(len(regions), 3)
        first = regions[0]
        self.assertEqual((first["track"], first["position"], first["offset"], first["length"]),
                         (1, 34560, 0, 771750))
        vocal = next(r for r in regions if r["track"] == 5)
        self.assertEqual(vocal["offset"], 1000)
        self.assertEqual(vocal["name"], "vocal#1.2")

    def test_garbage_is_not_an_arrangement(self):
        self.assertEqual(logic_arrange.read_arrangement(b"\x00" * 100)["regions"], [])
        self.assertEqual(logic_arrange.read_arrangement(b"")["regions"], [])

    def test_files_are_found_next_to_the_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "Song")
            os.makedirs(os.path.join(folder, "Audio Files"))
            path = os.path.join(folder, "Audio Files", "beat.wav")
            with wave.open(path, "wb") as w:
                w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100); w.writeframes(b"\x00" * 400)
            bundle = write_project(folder, "Song", beat_project())
            arrangement = logic_arrange.read_bundle(bundle)
            found = logic_arrange.resolve_file(arrangement["files"][6760], bundle)
            self.assertEqual(os.path.realpath(found), os.path.realpath(path))
            self.assertIsNone(logic_arrange.resolve_file(arrangement["files"][6912], bundle))
            known = {"vocal#1.wav": path}
            self.assertEqual(logic_arrange.resolve_file(arrangement["files"][6912], bundle, known), path)


class MixerTests(unittest.TestCase):
    def test_tracks_get_name_fader_and_pan_from_their_channel_strip(self):
        mixer = (strip(300, "BEAT", 1) + strip(304, "uw", 7)
                 + channel(1, 90 * 10 ** (-6 / 40)) + channel(7, 90.0, pan=0))
        data = project_data(
            files=[(1, "beat.wav", "Audio Files", 44100, 2), (2, "vox.wav", "Audio Files", 44100, 1)],
            regions=[(1, 1, 0, 1000, "beat"), (2, 1, 0, 1000, "vox"), (2, 2, 0, 500, "vox 2")],
            placements=[(34560, 1, 1, 1, 300), (34560, 4, 2, 1, 304), (34560, 9, 2, 2, 999)],
            mixer=mixer,
        )
        tracks = logic_arrange.read_arrangement(data)["tracks"]
        self.assertEqual(tracks[1]["name"], "BEAT")
        self.assertAlmostEqual(tracks[1]["volume_db"], -6.0, places=1)
        self.assertEqual((tracks[4]["name"], tracks[4]["pan"], tracks[4]["volume_db"]), ("uw", 0, 0.0))
        self.assertTrue(tracks[4]["mixer"])
        # Een strook die niet bestaat: geen mixer, gewoon vol niveau.
        self.assertEqual(tracks[9]["name"], "Track 9")
        self.assertFalse(tracks[9]["mixer"])
