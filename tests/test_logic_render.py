"""De Logic-mix in de engine, met een nep-soundfile zodat numpy genoeg is."""

import os
import sys
import tempfile
import types
import unittest

try:
    import numpy as np
except ImportError:  # pragma: no cover - engine niet geïnstalleerd
    np = None

from tests.logic_builder import project_data, write_project


class _FakeSoundFile:
    data = {}

    def __init__(self, path):
        self._data = self.data[os.path.basename(path)]
        self.samplerate = 44100
        self.frames = len(self._data)
        self._pos = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def seek(self, pos):
        self._pos = pos

    def read(self, count, dtype="float32", always_2d=True):
        return self._data[self._pos:self._pos + count]


@unittest.skipIf(np is None, "numpy ontbreekt")
class LogicRenderTests(unittest.TestCase):
    def setUp(self):
        fake = types.ModuleType("soundfile")
        fake.SoundFile = _FakeSoundFile
        self._saved = sys.modules.get("soundfile")
        sys.modules["soundfile"] = fake
        self.addCleanup(self._restore)

    def _restore(self):
        if self._saved is None:
            sys.modules.pop("soundfile", None)
        else:
            sys.modules["soundfile"] = self._saved

    def test_regions_land_at_their_place_and_loud_sums_are_scaled(self):
        from engine.logic_render import render_logic

        beat = np.full((44100, 2), 0.6, dtype=np.float32)
        vocal = np.zeros((44100, 1), dtype=np.float32)
        vocal[1000:] = 0.7
        _FakeSoundFile.data = {"beat.wav": beat, "vocal.wav": vocal}
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "Song")
            os.makedirs(os.path.join(folder, "Audio Files"))
            for name in ("beat.wav", "vocal.wav"):
                open(os.path.join(folder, "Audio Files", name), "wb").close()
            data = project_data(
                files=[(1, "beat.wav", "Audio Files", 44100, 2), (2, "vocal.wav", "Audio Files", 44100, 1)],
                regions=[(1, 1, 0, 44100, "beat.1"), (2, 1, 1000, 22050, "vocal.1")],
                # vocal één kwart (0,5 s op 120 BPM) na de beat
                placements=[(34560, 1, 1, 1), (34560 + 960, 2, 2, 1)],
                bpm=120.0,
            )
            bundle = write_project(folder, "Song", data)
            done = render_logic(bundle)
        mix = done["mix"]
        self.assertEqual(done["regions"], 2)
        self.assertEqual(done["sample_rate"], 44100)
        # Voor de vocal: alleen de beat; daarna samen, teruggeschaald naar 0,98.
        self.assertAlmostEqual(float(mix[100, 0]) / float(mix[30000, 0]), 0.6 / 1.3, places=3)
        self.assertAlmostEqual(float(np.max(np.abs(mix))), 0.98, places=3)
        self.assertTrue(any("louder" in w for w in done["warnings"]))
        self.assertAlmostEqual(done["duration"], 2.0, places=1)

    def test_no_files_found_is_an_error(self):
        from engine.logic_render import render_logic

        with tempfile.TemporaryDirectory() as tmp:
            data = project_data(files=[(1, "weg.wav", "Audio Files", 44100, 2)],
                                regions=[(1, 1, 0, 100, "weg")], placements=[(34560, 1, 1, 1)])
            bundle = write_project(tmp, "Leeg", data)
            with self.assertRaises(RuntimeError):
                render_logic(bundle)


class TrackGainTests(unittest.TestCase):
    def test_pan_law_and_fader(self):
        from engine.logic_render import track_gains

        self.assertEqual(track_gains(None, 1), (1.0, 1.0))
        left, right = track_gains({"mixer": True, "volume_db": 0.0, "pan": 64}, 1)
        self.assertAlmostEqual(left, 1.0, places=2)
        self.assertAlmostEqual(right, 1.0, places=2)
        left, right = track_gains({"mixer": True, "volume_db": -6.0, "pan": 0}, 1)
        self.assertAlmostEqual(left, 10 ** (-6 / 20) * 2 ** 0.5, places=3)
        self.assertAlmostEqual(right, 0.0, places=3)
        left, right = track_gains({"mixer": True, "volume_db": 0.0, "pan": 127}, 2)
        self.assertEqual((left, right), (0.0, 1.0))
        self.assertEqual(track_gains({"mixer": True, "volume_db": None, "pan": 64}, 2), (0.0, 0.0))
