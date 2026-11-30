import os
import tempfile
import unittest
import zipfile
from unittest import mock

import delivery


def write(path, data=b"data"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.export = os.path.join(self.tmp.name, "export")
        os.makedirs(self.export)
        self.flp = write(
            os.path.join(self.tmp.name, "FL", "puma - ready.flp"), b"FLhd" + b"\x00" * 400
        )
        self.render = write(
            os.path.join(self.tmp.name, "FL", "puma - ready.mp3"), b"ID3" + b"\x00" * 200
        )
        self.kick = write(
            os.path.join(self.tmp.name, "Samples", "Drums", "kick.wav"), b"RIFF" + b"\x00" * 100
        )
        self.kick_twin = write(
            os.path.join(self.tmp.name, "Samples", "Percs", "kick.wav"), b"RIFF" + b"\x00" * 50
        )
        self.gone = os.path.join(self.tmp.name, "Samples", "weg.wav")
        self.project = {
            "id": 7,
            "kind": "flp",
            "name": "puma - ready.flp",
            "title": "Puma: Ready?",
            "path": self.flp,
            "linked_render": None,
            "preview": self.render,
            "samples_total": 2,
            "samples": [
                {"raw": "kick.wav", "status": "ok", "resolved": self.kick},
                {"raw": "kick.wav", "status": "ok", "resolved": self.kick_twin},
                {"raw": "weg.wav", "status": "ok", "resolved": self.gone},
                {"raw": "factory.wav", "status": "factory", "resolved": None},
            ],
        }

    def names(self, path):
        with zipfile.ZipFile(path) as archive:
            return [name for name in archive.namelist() if name != delivery.MANIFEST]

    def test_the_project_the_render_and_the_samples_go_in(self):
        result = delivery.build(self.project, ["project", "render", "samples"], self.export)

        self.assertEqual(
            self.names(result["path"]),
            ["puma - ready.flp", "puma - ready.mp3", "Samples/kick.wav", "Samples/Percs/kick.wav"],
        )
        self.assertEqual(result["files"], 4)
        self.assertEqual(result["name"], "Puma Ready.zip")
        self.assertEqual(os.path.dirname(result["path"]), self.export)
        self.assertEqual(result["bytes"], os.path.getsize(result["path"]))

    def test_only_the_ticked_parts_go_in(self):
        result = delivery.build(self.project, ["project"], self.export)
        self.assertEqual(self.names(result["path"]), ["puma - ready.flp"])
        result = delivery.build(self.project, ["render"], self.export, name="alleen-render.zip")
        self.assertEqual(self.names(result["path"]), ["puma - ready.mp3"])

    def test_a_file_that_is_no_longer_there_is_reported_and_skipped(self):
        planned = delivery.plan(self.project, ["project", "render", "samples"])

        self.assertEqual([item["reason"] for item in planned["skipped"]], ["not on this disk"])
        self.assertIn(self.gone, planned["skipped"][0]["path"])
        result = delivery.build(self.project, ["project", "samples"], self.export)
        self.assertNotIn("weg.wav", self.names(result["path"]))

    def test_two_samples_with_the_same_name_do_not_overwrite_each_other(self):
        result = delivery.build(self.project, ["samples"], self.export)
        self.assertEqual(self.names(result["path"]), ["Samples/kick.wav", "Samples/Percs/kick.wav"])
        with zipfile.ZipFile(result["path"]) as archive:
            self.assertGreater(archive.getinfo("Samples/kick.wav").file_size,
                               archive.getinfo("Samples/Percs/kick.wav").file_size)

    def test_audio_is_stored_and_the_rest_is_deflated(self):
        result = delivery.build(self.project, ["project", "render"], self.export)
        with zipfile.ZipFile(result["path"]) as archive:
            self.assertEqual(archive.getinfo("puma - ready.mp3").compress_type,
                             zipfile.ZIP_STORED)
            self.assertEqual(archive.getinfo("puma - ready.flp").compress_type,
                             zipfile.ZIP_DEFLATED)

    def test_logic_caf_audio_is_stored_too(self):
        # Logic neemt opnames op als .caf. Die zijn al gecomprimeerd; nog eens
        # deflate-en maakt het zippen alleen maar traag.
        caf = write(os.path.join(self.tmp.name, "Song.logicx", "Audio Files", "take.caf"),
                    b"caff" + b"\x00" * 500)
        project = dict(self.project, kind="logic", samples=[
            {"raw": "take.caf", "status": "ok", "resolved": caf},
        ])

        result = delivery.build(project, ["samples"], self.export)

        self.assertEqual(self.names(result["path"]), ["Audio Files/take.caf"])
        with zipfile.ZipFile(result["path"]) as archive:
            self.assertEqual(archive.getinfo("Audio Files/take.caf").compress_type,
                             zipfile.ZIP_STORED)

    def test_a_logic_bundle_keeps_its_folder(self):
        bundle = os.path.join(self.tmp.name, "Song.logicx")
        write(os.path.join(bundle, "MetaData"), b"\x00" * 20)
        write(os.path.join(bundle, "Alternatives", "000", "ProjectData"), b"\x00" * 30)
        project = dict(self.project, kind="logic", name="Song.logicx", title=None,
                       path=bundle, preview=None, samples=[])

        result = delivery.build(project, ["project"], self.export)

        self.assertEqual(result["name"], "Song.zip")
        self.assertEqual(
            self.names(result["path"]),
            ["Song.logicx/MetaData", "Song.logicx/Alternatives/000/ProjectData"],
        )

    def test_the_same_file_is_only_added_once(self):
        project = dict(self.project, preview=None, linked_render=self.kick)
        result = delivery.build(project, ["render", "samples"], self.export)
        names = self.names(result["path"])
        # De render is kick.wav; dezelfde kick als sample gaat niet nog eens mee,
        # alleen de andere kick (Percs) wel.
        self.assertEqual(names, ["kick.wav", "Samples/kick.wav"])

    def test_nothing_to_put_in_the_zip_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            delivery.build(self.project, [], self.export)
        self.assertIn("nothing", str(caught.exception))
        gone = {"id": 1, "kind": "flp", "name": "weg.flp", "path": self.gone, "samples": []}
        with self.assertRaises(ValueError):
            delivery.build(gone, ["project", "samples"], self.export)
        self.assertEqual(os.listdir(self.export), [])

    def test_a_missing_or_empty_export_folder_is_refused(self):
        with self.assertRaises(ValueError):
            delivery.build(self.project, ["project"], "")
        with self.assertRaises(ValueError):
            delivery.build(self.project, ["project"], os.path.join(self.tmp.name, "bestaat-niet"))

    def test_a_zip_that_does_not_fit_is_refused_before_writing(self):
        with mock.patch("delivery.shutil.disk_usage") as usage:
            usage.return_value = type("Usage", (), {"total": 10, "used": 10, "free": 1})()
            with self.assertRaises(ValueError) as caught:
                delivery.build(self.project, ["project", "render"], self.export)
        self.assertIn("not enough room", str(caught.exception))
        self.assertEqual(os.listdir(self.export), [])

    def test_a_failed_build_leaves_no_half_zip_behind(self):
        with mock.patch("delivery.os.replace", side_effect=OSError("no room")):
            with self.assertRaises(OSError):
                delivery.build(self.project, ["project"], self.export)

        self.assertEqual(os.listdir(self.export), [])

    def test_a_zip_name_survives_odd_titles(self):
        self.assertEqual(delivery.zip_name(self.project), "Puma Ready.zip")
        self.assertEqual(
            delivery.zip_name({"name": "gewoon.flp"}), "gewoon.zip"
        )
        self.assertEqual(
            delivery.zip_name({"title": 'A/B:C*?"<>| ' + "x" * 300}).endswith(".zip"), True
        )
        self.assertNotIn("/", delivery.zip_name({"title": "A/B"}))

    def test_plan_tells_what_would_go_in(self):
        planned = delivery.plan(self.project, ["project", "render"])
        self.assertEqual([item["arcname"] for item in planned["files"]],
                         ["puma - ready.flp", "puma - ready.mp3"])
        self.assertEqual(planned["contents"], ["project", "render"])
        self.assertEqual(planned["bytes"], sum(item["size"] for item in planned["files"]))


if __name__ == "__main__":
    unittest.main()


class BeatpackTests(unittest.TestCase):
    """Beatpack: alleen de renders, met de BPM in de naam, in één zip."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.export = os.path.join(self.tmp.name, "export")
        os.makedirs(self.export)
        self.a = write(os.path.join(self.tmp.name, "A", "a.wav"), b"RIFF" + b"\x00" * 64)
        self.b = write(os.path.join(self.tmp.name, "B", "b.mp3"), b"ID3" + b"\x00" * 64)

    def test_the_renders_go_in_with_their_bpm(self):
        projects = [
            {"id": 1, "title": "Draai", "tempo": 140.0, "preview": self.a, "path": "/x/a.flp"},
            {"id": 2, "title": "Night: Drive?", "tempo": 92.5, "linked_render": self.b, "path": "/x/b.flp",
             "musical_key": "C# minor"},
            {"id": 3, "title": "Draai", "tempo": 140.0, "preview": self.a, "path": "/x/c.flp"},
            {"id": 4, "title": "No audio", "tempo": 120.0, "path": "/x/d.flp"},
        ]
        result = delivery.build_beatpack(projects, self.export, "Puma beats")
        self.assertEqual(result["name"], "Puma beats.zip")
        with zipfile.ZipFile(result["path"]) as archive:
            self.assertEqual(sorted(archive.namelist()),
                             ["Draai - 140bpm (2).wav", "Draai - 140bpm.wav", "Night Drive - 92.5bpm - C#m.mp3"])
        self.assertEqual(result["files"], 3)
        self.assertEqual([item["title"] for item in result["skipped"]], ["No audio"])
        # Een tweede pack met dezelfde naam overschrijft niets.
        again = delivery.build_beatpack(projects[:1], self.export, "Puma beats")
        self.assertEqual(again["name"], "Puma beats (2).zip")
        self.assertFalse(any(name.endswith(".part") for name in os.listdir(self.export)))

    def test_nothing_to_pack_is_a_clear_error(self):
        with self.assertRaisesRegex(ValueError, "has a render"):
            delivery.build_beatpack([{"id": 1, "title": "x", "path": "/x/x.flp"}], self.export)
        with self.assertRaisesRegex(ValueError, "export folder"):
            delivery.build_beatpack([], "")
