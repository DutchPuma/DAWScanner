import os
import tempfile
import threading
import time
import unittest
from unittest import mock
import wave

import audio_meta
import indexer


def write_wav(path: str, seconds: float, rate: int = 8000) -> None:
    with wave.open(path, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(1)
        fh.setframerate(rate)
        fh.writeframes(b"\x80" * int(rate * seconds))


MP3_FRAME = 417  # 128 kbit/s, 44,1 kHz, MPEG1 layer III


def mp3_frame(count: int = 0) -> bytes:
    header = b"\xff\xfb\x90\xc0"
    body = b"\x00" * (MP3_FRAME - 4)
    return header + body


def write_mp3(path: str, frames: int = 300, id3: bytes = b"", xing_frames: int | None = None) -> None:
    first = bytearray(mp3_frame())
    if xing_frames is not None:
        tag = 4 + 17  # mono, MPEG1: kop + side-info
        first[tag:tag + 4] = b"Xing"
        first[tag + 4:tag + 8] = (1).to_bytes(4, "big")  # alleen een frameteller
        first[tag + 8:tag + 12] = xing_frames.to_bytes(4, "big")
    with open(path, "wb") as fh:
        fh.write(id3)
        fh.write(bytes(first))
        for _ in range(max(0, frames - 1)):
            fh.write(mp3_frame())


class AudioMetaTests(unittest.TestCase):
    def test_wav_duration_is_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "twee.wav")
            write_wav(path, 2.0)
            duration, fmt = audio_meta.measure(path)
        self.assertEqual(fmt, "wav")
        self.assertAlmostEqual(duration, 2.0, places=3)

    def test_mp3_duration_from_bitrate_without_xing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cbr.mp3")
            write_mp3(path, frames=300)
            duration, fmt = audio_meta.measure(path)
        self.assertEqual(fmt, "mp3")
        # 300 frames van 1152 samples bij 44,1 kHz.
        self.assertAlmostEqual(duration, 300 * 1152 / 44100, delta=0.1)

    def test_mp3_with_id3_and_xing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "vbr.mp3")
            id3 = b"ID3\x04\x00\x00" + bytes([0, 0, 0, 100]) + b"\x00" * 100
            write_mp3(path, frames=20, id3=id3, xing_frames=1000)
            duration, _ = audio_meta.measure(path)
        self.assertAlmostEqual(duration, 1000 * 1152 / 44100, places=3)

    def test_unreadable_header_has_no_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "stuk.mp3")
            with open(path, "wb") as fh:
                fh.write(b"dit is geen mp3")
            duration, fmt = audio_meta.measure(path)
        self.assertEqual(fmt, "mp3")
        self.assertIsNone(duration)

    def test_wav_without_data_chunk_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "kaal.wav")
            with open(path, "wb") as fh:
                fh.write(b"RIFF" + (4).to_bytes(4, "little") + b"WAVE")
            self.assertIsNone(audio_meta.measure(path)[0])


class AudioIndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Projects")
        os.makedirs(os.path.join(self.root, "Nummers"))
        self.db = os.path.join(self.tmp.name, "index.db")
        indexer.init_db(self.db)
        with indexer.connect(self.db) as conn:
            indexer.save_settings(conn, {"roots": [self.root]})
        write_wav(os.path.join(self.root, "Nummers", "kort.wav"), 5)
        write_wav(os.path.join(self.root, "Nummers", "lang.wav"), 95)
        write_mp3(os.path.join(self.root, "Nummers", "beat.mp3"), frames=300)

    def test_scan_measures_lengths_and_filters(self):
        result = indexer.collect_audio(self.db)
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["measured"], 3)

        with indexer.connect(self.db) as conn:
            data = indexer.query_audio(conn, {"min_duration": "90"})
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["name"], "lang.wav")
        self.assertAlmostEqual(data["items"][0]["duration"], 95, places=2)
        self.assertEqual(data["items"][0]["rel"], os.path.join("Nummers", "lang.wav"))
        self.assertEqual(data["summary"]["total"], 3)
        self.assertEqual(data["summary"]["known"], 3)
        self.assertEqual(data["summary"]["shorter"], 2)

        with indexer.connect(self.db) as conn:
            alles = indexer.query_audio(conn, {"min_duration": "0"})
        # Langste eerst; de mp3 is met 300 frames ongeveer 7,8 seconden.
        self.assertEqual([item["name"] for item in alles["items"]], ["lang.wav", "beat.mp3", "kort.wav"])

    def test_cancelled_scan_keeps_what_was_already_measured(self):
        calls = {"n": 0}

        def cancelled():
            calls["n"] += 1
            return calls["n"] > 1

        result = indexer.collect_audio(self.db, cancelled=cancelled)
        self.assertEqual(result["files"], 2)
        with indexer.connect(self.db) as conn:
            rows = conn.execute("SELECT name FROM audio_files").fetchall()
        self.assertEqual(len(rows), 2)

    def test_progress_comes_per_file_inside_one_folder(self):
        # Zonder deze meldingen bleef de balk op “starten” staan tot de hele map
        # klaar was, ook al waren er maar een paar bestanden.
        for index in range(3):
            write_wav(os.path.join(self.root, "Nummers", f"extra {index}.wav"), 3)
        updates: list[dict] = []

        result = indexer.collect_audio(
            self.db, update=lambda **kwargs: updates.append(kwargs)
        )
        self.assertEqual(result["files"], 6)
        self.assertEqual(updates[0]["phase"], "measuring audio")
        names = [os.path.basename(item["current"]) for item in updates if item.get("current")]
        for expected in (
            "kort.wav", "lang.wav", "beat.mp3", "extra 0.wav", "extra 1.wav", "extra 2.wav",
        ):
            self.assertIn(expected, names)
        counts = [item["files_seen"] for item in updates if item.get("current")]
        self.assertEqual(counts, sorted(counts), "de teller loopt per bestand op")

    def test_parallel_scan_reports_each_measured_file(self):
        names: list[str] = []

        def update(**kwargs):
            if kwargs.get("current"):
                names.append(os.path.basename(kwargs["current"]))

        result = indexer.collect_audio(self.db, speed=3, update=update)
        self.assertEqual(result["measured"], 3)
        for expected in ("kort.wav", "lang.wav", "beat.mp3"):
            self.assertIn(expected, names)

    def test_parallel_scan_measures_with_several_readers(self):
        threads = set()
        real = audio_meta.measure

        def slow(path, size=None):
            threads.add(threading.current_thread().name)
            time.sleep(0.05)
            return real(path, size)

        with mock.patch.object(indexer.audio_meta, "measure", side_effect=slow):
            result = indexer.collect_audio(self.db, speed=4)
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["measured"], 3)
        self.assertGreater(len(threads), 1, "snelheid 4 hoort meerdere lezers te gebruiken")
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.audio_summary(conn)["known"], 3)

    def test_second_scan_reuses_cached_durations(self):
        indexer.collect_audio(self.db)
        result = indexer.collect_audio(self.db)
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["measured"], 0)
        with indexer.connect(self.db) as conn:
            self.assertEqual(indexer.audio_summary(conn)["known"], 3)

    def test_missing_files_disappear_from_the_list(self):
        indexer.collect_audio(self.db)
        os.remove(os.path.join(self.root, "Nummers", "kort.wav"))
        indexer.collect_audio(self.db)
        with indexer.connect(self.db) as conn:
            names = [row["name"] for row in conn.execute("SELECT name FROM audio_files")]
        self.assertNotIn("kort.wav", names)
        self.assertIn("lang.wav", names)

    def test_render_link_wins_and_can_be_removed(self):
        flp = os.path.join(self.root, "Nummers", "Track.flp")
        with open(flp, "wb") as fh:
            fh.write(b"FLea" + b"\x00" * 32)
        with indexer.connect(self.db) as conn:
            conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime, category) "
                "VALUES(?, 'flp', ?, 'Track.flp', ?, 36, 0, 'Nummers')",
                (flp, self.root, os.path.dirname(flp)),
            )
            project_id = conn.execute(
                "SELECT id FROM projects WHERE path = ?", (flp,)
            ).fetchone()["id"]
            conn.commit()

        linked = os.path.join(self.root, "Nummers", "lang.wav")
        updated = indexer.set_render_link(self.db, project_id, linked)
        self.assertTrue(updated["linked_render"])
        self.assertEqual(updated["preview_url"], f"/api/audio/{project_id}")
        self.assertEqual(updated["render_name"], "lang.wav")

        cleared = indexer.set_render_link(self.db, project_id, None)
        self.assertIsNone(cleared["linked_render"])
        self.assertIsNone(cleared["preview_url"])

        with self.assertRaises(ValueError):
            indexer.set_render_link(self.db, project_id, flp)
        with self.assertRaises(ValueError):
            indexer.set_render_link(self.db, project_id, "/bestaat/niet.mp3")


if __name__ == "__main__":
    unittest.main()


class SampleLibraryAudioTests(unittest.TestCase):
    """Find sounds zoekt in de audio-index; de samplebibliotheken horen erin."""

    def test_sample_libraries_are_indexed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            projects = os.path.join(tmp, "Projects")
            library = os.path.join(tmp, "Samples")
            nested = os.path.join(projects, "Packs")
            for folder in (projects, library, nested):
                os.makedirs(folder, exist_ok=True)
            write_wav(os.path.join(projects, "bounce.wav"), 3)
            write_wav(os.path.join(library, "Kick Punchy.wav"), 1)
            write_wav(os.path.join(nested, "Kick Short.wav"), 1)
            db = os.path.join(tmp, "index.db")
            indexer.init_db(db)
            with indexer.connect(db) as conn:
                # Packs valt binnen de projectmap en mag niet dubbel tellen.
                indexer.save_settings(conn, {"roots": [projects], "sample_roots": [library, nested]})
            result = indexer.collect_audio(db)
            self.assertEqual(result["files"], 3)
            with indexer.connect(db) as conn:
                names = sorted(row[0] for row in conn.execute("SELECT name FROM audio_files"))
            self.assertEqual(names, ["Kick Punchy.wav", "Kick Short.wav", "bounce.wav"])
