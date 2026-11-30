"""Toonsoort: de analyse in de engine, de opslag in de index en de achtergrondtaak."""

import json
import os
import struct
import sys
import tempfile
import time
import unittest
import wave
from unittest import mock

import indexer
import key_jobs

try:
    import numpy as np

    from engine import keys
except Exception:  # noqa: BLE001
    keys = None

SR = 22050


def progression(chords, reps=3):
    def note(m):
        return 440 * 2 ** ((m - 69) / 12)

    parts = []
    t = np.arange(int(SR * 1.5)) / SR
    for _ in range(reps):
        for chord in chords:
            s = np.zeros_like(t)
            for m in chord:
                for h, a in ((1, 1), (2, .5), (3, .3)):
                    s += a * np.sin(2 * np.pi * note(m) * h * t)
            # Een baslijn op de grondtoon, zoals een 808.
            s += 1.2 * np.sin(2 * np.pi * note(chord[0] - 24 if chord[0] >= 60 else chord[0] - 12) * t)
            parts.append(s)
    return np.concatenate(parts)


@unittest.skipIf(keys is None, "numpy staat niet op deze computer")
class DetectTests(unittest.TestCase):
    C, F, G = [60, 64, 67], [53, 57, 60], [55, 59, 62]
    Am, Dm, E = [57, 60, 64], [50, 53, 57], [52, 56, 59]

    def key_of(self, chords):
        signal = progression(chords)
        return keys.best_key(keys.chroma(signal, SR), keys.chroma(signal, SR, *keys.BASS_HZ))["key"]

    def test_major_and_minor_progressions(self):
        self.assertEqual(self.key_of([self.C, self.F, self.G, self.C]), "C major")
        self.assertEqual(self.key_of([self.Am, self.Dm, self.E, self.Am]), "A minor")
        up = lambda chord, n: [m + n for m in chord]  # noqa: E731
        self.assertEqual(self.key_of([up(self.Am, 9), up(self.Dm, 9), up(self.E, 9), up(self.Am, 9)]), "F# minor")
        self.assertEqual(self.key_of([up(self.Am, 4), up(self.Dm, 4), up(self.E, 4), up(self.Am, 4)]), "C# minor")
        # Zoals muzikanten het schrijven: Ab, niet G#.
        self.assertEqual(self.key_of([up(self.C, 8), up(self.F, 8), up(self.G, 8), up(self.C, 8)]), "Ab major")

    def test_noise_has_no_key(self):
        noise = np.random.default_rng(1).normal(size=SR * 20)
        self.assertIsNone(keys.best_key(keys.chroma(noise, SR), keys.chroma(noise, SR, *keys.BASS_HZ))["key"])
        self.assertEqual(keys.short_name("C# minor"), "C#m")
        self.assertEqual(keys.short_name("Eb major"), "Eb")

    def test_a_wav_is_read_without_soundfile(self):
        signal = progression([self.Am, self.Dm, self.E, self.Am])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.wav")
            with wave.open(path, "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(SR)
                handle.writeframes((signal / np.abs(signal).max() * 20000).astype("<i2").tobytes())
            with mock.patch.dict(sys.modules, {"soundfile": None}):
                self.assertEqual(keys.detect(path)["key"], "A minor")
            self.assertIn("error", keys.detect(os.path.join(tmp, "missing.wav")))


class KeyIndexTests(unittest.TestCase):
    def test_key_names_are_normalised(self):
        for text, want in (("am", "A minor"), ("A minor", "A minor"), ("F#m", "F# minor"), ("ebmaj", "Eb major"),
                           ("D#", "Eb major"), ("dbm", "C# minor"), ("C", "C major"), ("H", ""), ("", "")):
            self.assertEqual(indexer.normalise_key(text), want, text)

    def test_projects_needing_a_key_and_the_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "i.db")
            indexer.init_db(db)
            render = os.path.join(tmp, "a.wav")
            with open(render, "wb") as handle:
                handle.write(b"RIFF")
            with indexer.connect(db) as conn:
                for name, preview in (("a.flp", render), ("b.flp", None)):
                    conn.execute("INSERT INTO projects(path, kind, root, name, dir, size, mtime, preview) "
                                 "VALUES(?, 'flp', ?, ?, ?, 1, 1, ?)", (os.path.join(tmp, name), tmp, name, tmp, preview))
                conn.commit()
                todo = indexer.projects_needing_key(conn)
                self.assertEqual([item["path"] for item in todo], [render])
                indexer.set_project_key(conn, todo[0]["id"], "A minor", todo[0]["mtime"])
                conn.commit()
                self.assertEqual(indexer.projects_needing_key(conn), [])
                self.assertEqual(indexer.query_projects(conn, {"key": "Am"})["total"], 1)
                self.assertEqual(indexer.query_projects(conn, {"key": "C"})["total"], 0)
                # Een nieuwere render wordt opnieuw bekeken.
                os.utime(render, (time.time() + 10, time.time() + 10))
                self.assertEqual(len(indexer.projects_needing_key(conn)), 1)


class KeyJobTests(unittest.TestCase):
    def test_the_job_stores_what_the_engine_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "i.db")
            indexer.init_db(db)
            render = os.path.join(tmp, "a.wav")
            with open(render, "wb") as handle:
                handle.write(b"RIFF")
            with indexer.connect(db) as conn:
                conn.execute("INSERT INTO projects(path, kind, root, name, dir, size, mtime, preview) "
                             "VALUES(?, 'flp', ?, 'a.flp', ?, 1, 1, ?)", (os.path.join(tmp, "a.flp"), tmp, tmp, render))
                conn.commit()
                # Een losse bounce in Muziek: die krijgt BPM en toonsoort ook.
                bounce = os.path.join(tmp, "bounce.wav")
                with open(bounce, "wb") as handle:
                    handle.write(b"RIFF")
                track = indexer.music_add_track(conn, bounce)["id"]
                conn.commit()
            fake = os.path.join(tmp, "fake_engine.py")
            with open(fake, "w") as handle:
                handle.write("import json,sys\nfor item in json.load(open(sys.argv[1])):\n"
                             "    print(json.dumps({'id': item['id'], 'key': 'G minor', 'confidence': 0.1, 'bpm': 142.0}))\n")
            job = key_jobs.KeyJob(db)
            with mock.patch.object(key_jobs, "key_command", lambda list_file: [sys.executable, fake, list_file]), \
                    mock.patch.object(key_jobs.render_jobs, "engine_problem", return_value=None):
                self.assertTrue(job.start())
                job._thread.join(10)
            status = job.status()
            self.assertFalse(status["running"])
            self.assertEqual((status["done"], status["found"]), (2, 2))
            with indexer.connect(db) as conn:
                self.assertEqual(tuple(conn.execute("SELECT musical_key, audio_bpm FROM projects").fetchone()),
                                 ("G minor", 142.0))
                self.assertEqual(tuple(conn.execute("SELECT musical_key, bpm FROM music_tracks WHERE id = ?",
                                                    (track,)).fetchone()), ("G minor", 142.0))
                # Het tempo uit de render telt mee bij bpm:>140, want het project had er zelf geen.
                self.assertEqual(indexer.query_projects(conn, {"bpm_min": "140"})["total"], 1)
                self.assertEqual(indexer.tracks_needing_analysis(conn), [])

    def test_no_engine_no_job(self):
        job = key_jobs.KeyJob(":memory:")
        with mock.patch.object(key_jobs.render_jobs, "engine_problem", return_value="no numpy"):
            self.assertFalse(job.start())


def drums(bpm, style="basic", bars=12, seed=0):
    """Een simpel drumpatroon: kick, snare en hihats op een vast tempo."""
    rng = np.random.default_rng(seed)
    rate = 22050
    beat = 60 / bpm
    out = np.zeros(int(rate * beat * 4 * bars) + rate)

    def place(at, kind):
        start = int(at * rate)
        size = min(int(0.3 * rate), out.size - start)
        if size <= 0:
            return
        t = np.arange(size) / rate
        if kind == "kick":
            hit = np.sin(2 * np.pi * (50 + 80 * np.exp(-t * 30)) * t) * np.exp(-t * 8)
        elif kind == "snare":
            hit = rng.normal(size=size) * np.exp(-t * 25) * 0.6
        else:
            hit = rng.normal(size=size) * np.exp(-t * 80) * 0.25
        out[start:start + size] += hit

    for bar in range(bars):
        first = bar * 4 * beat
        kicks, snares, hats = ((0, 2), (1, 3), [h / 2 for h in range(8)]) if style == "basic" else \
            ((0, 0.75, 2.5), (2,), [h / 4 for h in range(16)])
        for k in kicks:
            place(first + k * beat, "kick")
        for s_ in snares:
            place(first + s_ * beat, "snare")
        for h in hats:
            place(first + h * beat, "hat")
    return out / np.abs(out).max(), rate


@unittest.skipIf(keys is None, "numpy staat niet op deze computer")
class TempoTests(unittest.TestCase):
    def test_common_tempos_are_found(self):
        from engine import tempo

        for bpm, style in ((90, "basic"), (128, "basic"), (140, "trap"), (142, "trap"), (100, "basic")):
            signal, rate = drums(bpm, style)
            found = tempo.detect(signal, rate)["bpm"]
            self.assertIsNotNone(found, bpm)
            self.assertAlmostEqual(found, bpm, delta=1, msg=f"{bpm} {style}")

    def test_no_beat_no_tempo(self):
        from engine import tempo

        rate = 22050
        self.assertIsNone(tempo.detect(np.random.default_rng(3).normal(size=rate * 30) * 0.1, rate)["bpm"])
        self.assertIsNone(tempo.detect(np.sin(2 * np.pi * 220 * np.arange(rate * 30) / rate) * 0.3, rate)["bpm"])
        self.assertIsNone(tempo.detect(np.zeros(rate * 20), rate)["bpm"])
