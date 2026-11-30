import math
import os
import struct
import tempfile
import unittest
import wave
from unittest import mock

import audio_check
import render_jobs


def write_wav(path, samples, rate=44100):
    with wave.open(path, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"".join(struct.pack("<hh", s, s) for s in samples))
    return path


def write_float(path, samples, rate=44100):
    data = b"".join(struct.pack("<ff", s, s) for s in samples)
    fmt = struct.pack("<HHIIHH", 3, 2, rate, rate * 8, 8, 32)
    with open(path, "wb") as handle:
        handle.write(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE" + b"fmt " + struct.pack("<I", 16)
                     + fmt + b"data" + struct.pack("<I", len(data)) + data)
    return path


class AudioCheckTests(unittest.TestCase):
    """De controle na een render: stil, clipt, of heel kort."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sine = [int(12000 * math.sin(i / 20)) for i in range(44100 * 5)]

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def test_a_normal_render_has_no_problems(self):
        info = audio_check.analyze(write_wav(self.path("ok.wav"), self.sine))
        self.assertAlmostEqual(info["seconds"], 5.0)
        self.assertAlmostEqual(info["peak_db"], -8.7, delta=0.3)
        self.assertEqual(audio_check.problems(self.path("ok.wav")), [])

    def test_silence_clipping_and_short_are_found(self):
        self.assertEqual(audio_check.problems(write_wav(self.path("s.wav"), [0] * 44100 * 5)), ["s.wav is silent"])
        clip = [32767 if (i // 30) % 2 else -32768 for i in range(44100 * 5)]
        self.assertIn("clips", audio_check.problems(write_wav(self.path("c.wav"), clip))[0])
        self.assertEqual(audio_check.problems(write_wav(self.path("k.wav"), self.sine[:44100]), "Beat"),
                         ["Beat is only 1.0 s long"])

    def test_float_wavs_are_read_and_mp3_is_left_alone(self):
        info = audio_check.analyze(write_float(self.path("f.wav"), [0.5 * math.sin(i / 20) for i in range(44100 * 4)]))
        self.assertAlmostEqual(info["peak_db"], -6.0, delta=0.3)
        mp3 = self.path("x.mp3")
        with open(mp3, "wb") as handle:
            handle.write(b"ID3" + b"\x00" * 100)
        self.assertIsNone(audio_check.analyze(mp3))
        self.assertEqual(audio_check.problems(mp3), [])

    def test_a_folder_of_tracks_only_warns_when_everything_is_silent(self):
        folder = self.path("tracks")
        os.makedirs(folder)
        write_wav(os.path.join(folder, "01 Beat.wav"), self.sine)
        write_wav(os.path.join(folder, "02 Pad.wav"), [0] * 44100 * 5)
        self.assertEqual(audio_check.check_output(folder), ["1 of 2 files are silent"])
        write_wav(os.path.join(folder, "01 Beat.wav"), [0] * 44100 * 5)
        self.assertEqual(audio_check.check_output(folder)[0], "every file in this render is silent")

    def test_the_queue_puts_the_checks_on_the_job(self):
        out = write_wav(self.path("render.wav"), [0] * 44100 * 5)
        queue = render_jobs.RenderQueue(self.path("i.db"), lambda _id: None, lambda _p: {}, lambda *_: None)
        queue._jobs[3] = {"state": "done", "path": out}
        queue._check(3)
        self.assertEqual(queue.status(3)["checks"], ["render.wav is silent"])
        queue._jobs[4] = {"state": "failed", "path": out}
        queue._check(4)
        self.assertNotIn("checks", queue.status(4))
