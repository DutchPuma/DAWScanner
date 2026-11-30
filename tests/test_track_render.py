"""Losse sporen: welke er zijn, en een solo-kopie waarin alleen dat spoor klinkt."""

import os
import tempfile
import unittest
from unittest import mock

import flp_parse
import render_jobs
import track_render
from tests.flp_builder import song_blob

RECORDING = "puma - ready_2025-01-04 23-45-17_Insert 1"


def project():
    """Kick op de master, vocals op 2 (via bus 10), beat op 3, en een leeg 4."""
    return song_blob(
        channels=[
            {"iid": 0, "name": "Kick", "sample": "kick.wav", "insert": 0, "enabled": True},
            {"iid": 1, "name": RECORDING, "sample": "v1.wav", "insert": 2, "enabled": True},
            {"iid": 2, "name": RECORDING.replace("45-17", "46-00"), "sample": "v2.wav", "insert": 2, "enabled": True},
            {"iid": 3, "name": "Beat", "sample": "beat.wav", "insert": 3, "enabled": True},
        ],
        playlist=[{"position": 0, "length": 96, "channel": 1, "track": 0},
                  {"position": 0, "length": 96, "channel": 3, "track": 1}],
        mixer=[{"index": 0, "routes": []},
               {"index": 1, "routes": [0]},
               {"index": 2, "routes": [10], "effects": ((0, "Fruity Limiter"),)},
               {"index": 3, "routes": [0], "name": "Beat bus"},
               {"index": 4, "routes": [0]}]
              + [{"index": i, "routes": [0]} for i in range(5, 10)]
              + [{"index": 10, "routes": [0], "name": "Vocal bus"}],
    )


def enabled_channels(path):
    """Kanaal -> aan/uit, zoals de aan-byte in het bestand staat."""
    import struct
    with open(path, "rb") as handle:
        data = handle.read()
    result, channel = {}, None
    for event, start, size in track_render._events(data):
        if event == track_render.EVENT_INSERT_FLAGS:
            break
        if event == track_render.EVENT_CHANNEL and size == 2:
            channel = struct.unpack_from("<H", data, start)[0]
        elif event == track_render.EVENT_CHANNEL_ENABLED and size == 1 and channel is not None:
            result[channel] = bool(data[start])
    return result


class TrackListTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.flp = os.path.join(self.tmp.name, "song.flp")
        with open(self.flp, "wb") as handle:
            handle.write(project())

    def test_insert_names_are_read(self):
        inserts = flp_parse.parse_flp_song(self.flp)["mixer"]["inserts"]
        self.assertEqual(inserts[3]["name"], "Beat bus")
        self.assertEqual(inserts[10]["name"], "Vocal bus")

    def test_tracks_are_the_inserts_with_channels(self):
        tracks = track_render.list_tracks(self.flp)
        self.assertEqual([t["iid"] for t in tracks], [2, 3])  # master-kanalen zijn geen spoor
        self.assertEqual(tracks[0]["name"], "Recordings (Insert 2)")
        self.assertEqual(tracks[1]["name"], "Beat bus")  # je eigen naam wint
        self.assertEqual(tracks[0]["effects"], ["Fruity Limiter"])

    def test_file_names_sort_and_are_safe(self):
        self.assertEqual(track_render.track_file_name(2, 'Vox: "lead"/dub'), "02 Vox- -lead--dub.wav")

    def test_the_route_to_the_master_stays_audible(self):
        song = flp_parse.parse_flp_song(self.flp)
        self.assertEqual(track_render.audible_inserts(song, 2), {0, 2, 10})
        self.assertEqual(track_render.audible_inserts(song, 3), {0, 3})

    def test_a_solo_copy_only_switches_the_other_channels_off(self):
        copy = os.path.join(self.tmp.name, "solo.flp")
        info = track_render.solo_copy(self.flp, copy, 2)
        self.assertEqual(enabled_channels(copy), {1: True, 2: True, 0: False, 3: False})
        self.assertEqual(info["muted_channels"], 2)  # de kick (master) en de beat (insert 3)
        self.assertEqual(info["audible"], [0, 2, 10])
        # De mixer blijft precies zoals hij was: daar rendert FL anders niets of stilte.
        self.assertEqual(flp_parse.parse_flp_song(copy)["mixer"], flp_parse.parse_flp_song(self.flp)["mixer"])
        with open(self.flp, "rb") as handle:
            original = handle.read()
        with open(copy, "rb") as handle:
            changed = handle.read()
        self.assertEqual(len(original), len(changed))
        self.assertEqual(sum(1 for x, y in zip(original, changed) if x != y), 2)
        self.assertEqual(original, project())  # het origineel bleef zoals het was

    def test_not_an_flp_is_refused(self):
        bad = os.path.join(self.tmp.name, "bad.flp")
        with open(bad, "wb") as handle:
            handle.write(b"nope")
        with self.assertRaises(track_render.TrackError):
            track_render.solo_copy(bad, os.path.join(self.tmp.name, "x.flp"), 2)


class TrackRenderWithFlTests(unittest.TestCase):
    def test_each_track_is_rendered_from_its_own_solo_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            flp = os.path.join(tmp, "song.flp")
            with open(flp, "wb") as handle:
                handle.write(project())
            seen = []

            def fake_render(copy, out, fl=None, progress=None, should_stop=None):
                seen.append(sorted(i for i, on in enabled_channels(copy).items() if on))
                with open(out, "wb") as handle:
                    handle.write(b"RIFF")
                progress(100, "Done")
                return {"ok": True}

            import daw_render
            with mock.patch.object(daw_render, "find_fl_studio", return_value={"name": "FL Studio 2025"}), \
                    mock.patch.object(daw_render, "render", side_effect=fake_render):
                result = track_render.render_with_fl(flp, os.path.join(tmp, "out"), [2, 3])
            self.assertEqual(seen, [[1, 2], [3]])
            self.assertEqual(result["files"], ["02 Recordings (Insert 2).wav", "03 Beat bus.wav"])
            self.assertEqual(sorted(os.listdir(os.path.join(tmp, "out"))), result["files"])


class MixTests(unittest.TestCase):
    """Instrumental en Acapella: meerdere sporen samen in één render."""

    def test_vocal_tracks_are_recognised_by_name(self):
        for name in ("Lead Vox", "Vocals", "ADLIBS", "BGV 2", "Ad-lib", "vox_dbl", "Rap", "Harmony"):
            self.assertTrue(track_render.is_vocal(name), name)
        for name in ("Synth Lead", "Hook Melody", "Kick", "808", "Pad", "Voxel Pad"):
            self.assertFalse(track_render.is_vocal(name), name)
        self.assertTrue(track_render.is_vocal("Insert 4", ["Puma vocal take 3"]))

    def test_instrumental_and_acapella_split_the_playing_tracks(self):
        tracks = [{"iid": 1, "playing": True, "vocal": False}, {"iid": 2, "playing": True, "vocal": True},
                  {"iid": 3, "playing": False, "vocal": True}, {"iid": 4, "playing": True, "vocal": False}]
        self.assertEqual(track_render.mix_tracks(tracks, "instrumental"), [1, 4])
        self.assertEqual(track_render.mix_tracks(tracks, "acapella"), [2])

    def test_a_mix_copy_keeps_every_chosen_track(self):
        with tempfile.TemporaryDirectory() as tmp:
            flp = os.path.join(tmp, "song.flp")
            with open(flp, "wb") as handle:
                handle.write(project())
            copy = os.path.join(tmp, "mix.flp")
            info = track_render.solo_copy(flp, copy, {2, 3})
            self.assertEqual(enabled_channels(copy), {1: True, 2: True, 3: True, 0: False})
            self.assertEqual(info["audible"], [0, 2, 3, 10])

    def test_a_mix_is_one_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            flp = os.path.join(tmp, "song.flp")
            with open(flp, "wb") as handle:
                handle.write(project())
            seen = []

            def fake_render(copy, out, fl=None, progress=None, should_stop=None):
                seen.append(sorted(i for i, on in enabled_channels(copy).items() if on))
                with open(out, "wb") as handle:
                    handle.write(b"RIFF")
                return {"ok": True}

            import daw_render
            out = os.path.join(tmp, "out", "mix.wav")
            with mock.patch.object(daw_render, "find_fl_studio", return_value={"name": "FL Studio 2025"}), \
                    mock.patch.object(daw_render, "render", side_effect=fake_render):
                result = track_render.render_mix_with_fl(flp, out, [2, 3])
            self.assertEqual(seen, [[1, 2, 3]])
            self.assertTrue(os.path.exists(out))
            self.assertEqual(result["path"], out)


class TrackQueueTests(unittest.TestCase):
    def test_raw_tracks_ask_the_engine_for_these_inserts(self):
        command = render_jobs.engine_command("/p/a.flp", "/out", "/s.json", tracks=[2, 3])
        self.assertIn("--tracks", command)
        self.assertEqual(command[command.index("--tracks") + 1], "2,3")

    def test_tracks_with_effects_go_through_fl(self):
        with tempfile.TemporaryDirectory() as tmp:
            project_row = {"id": 5, "path": os.path.join(tmp, "a.flp"), "mtime": 1.0, "size": 1, "kind": "flp"}
            queue = render_jobs.RenderQueue(os.path.join(tmp, "i.db"), lambda pid: project_row,
                                            lambda p: {}, lambda pid, path: None)
            calls = []

            def fake(flp, out, tracks, progress=None, should_stop=None):
                calls.append((flp, tracks))
                return {"ok": True, "files": ["02 a.wav"], "app": "FL Studio 2025", "seconds": 1}

            with mock.patch.object(track_render, "render_with_fl", side_effect=fake):
                queue._options[5] = {"tracks": [2], "effects": True}
                queue._render_one(5)
            self.assertEqual(calls, [(project_row["path"], [2])])
            job = queue.status(5)
            self.assertEqual(job["state"], "done")
            self.assertTrue(job["tracks_dir"])
            self.assertTrue(job["path"].endswith("5-tracks-fx"))


class TrackApiTests(unittest.TestCase):
    def setUp(self):
        import indexer
        import server

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.flp = os.path.join(self.tmp.name, "song.flp")
        with open(self.flp, "wb") as handle:
            handle.write(project())
        self.app = server.App(os.path.join(self.tmp.name, "i.db"))
        with indexer.session(self.app.db_path) as conn:
            self.pid = conn.execute(
                "INSERT INTO projects(path, kind, root, name, dir, size, mtime) VALUES(?, 'flp', ?, 'song.flp', ?, 1, 1)",
                (self.flp, self.tmp.name, self.tmp.name)).lastrowid
            conn.commit()

    def test_the_track_list_says_whether_fl_studio_is_there(self):
        with mock.patch.object(type(self.app), "_fl_studio", return_value=None):
            data = self.app.project_tracks(self.pid)
        self.assertEqual([t["iid"] for t in data["tracks"]], [2, 3])
        self.assertIsNone(data["fl_studio"])
        self.assertIsNone(self.app.project_tracks(99999))

    def test_a_tracks_render_is_checked_and_queued(self):
        with mock.patch.object(type(self.app), "_fl_studio", return_value=None):
            with self.assertRaisesRegex(ValueError, "FL Studio is not installed"):
                self.app.render_project(self.pid, {"tracks": [2], "effects": True})
            with self.assertRaisesRegex(ValueError, "at least one track"):
                self.app.render_project(self.pid, {"tracks": ["x", 0]})
        with mock.patch("render_jobs.engine_problem", return_value=None), \
                mock.patch.object(self.app.renders, "enqueue") as enqueue:
            self.app.render_project(self.pid, {"tracks": [3, 2, 2], "effects": False})
        enqueue.assert_called_once_with([self.pid], force=True, options={"tracks": [2, 3], "effects": False, "skip": []})

    def test_a_mix_render_is_checked_and_queued(self):
        with self.assertRaisesRegex(ValueError, "unknown mix"):
            self.app.render_project(self.pid, {"mix": "karaoke"})
        with mock.patch.object(type(self.app), "_fl_studio", return_value=None):
            with self.assertRaisesRegex(ValueError, "FL Studio is not installed"):
                self.app.render_project(self.pid, {"mix": "instrumental"})
        with mock.patch.object(type(self.app), "_fl_studio", return_value={"name": "FL"}), \
                mock.patch.object(self.app.renders, "enqueue") as enqueue:
            self.app.render_project(self.pid, {"mix": "instrumental"})
            self.app.render_project(self.pid, {"mix": "acapella", "tracks": [3, 2, "x"]})
        self.assertEqual(enqueue.call_args_list[0].kwargs["options"],
                         {"mix": "instrumental", "tracks": "auto", "effects": True})
        self.assertEqual(enqueue.call_args_list[1].kwargs["options"],
                         {"mix": "acapella", "tracks": [2, 3], "effects": True})

    def test_only_scanners_own_render_folder_can_be_shown(self):
        import server

        self.app.renders._jobs[self.pid] = {"state": "done", "path": self.tmp.name}
        with mock.patch.object(server, "reveal_file") as reveal:
            with self.assertRaises(ValueError):
                self.app.reveal_render(self.pid)  # buiten de rendermap
            folder = render_jobs.tracks_target(self.app.db_path, {"id": self.pid}, effects=False)
            os.makedirs(folder)
            self.app.renders._jobs[self.pid] = {"state": "done", "path": folder}
            self.app.reveal_render(self.pid)
        reveal.assert_called_once()


if __name__ == "__main__":
    unittest.main()
