"""Samples uit FL Studio's eigen bibliotheek, kanaalpresets en snelle opzoeking."""

import os
import tempfile
import unittest
from unittest import mock

import indexer


class FactorySampleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        kick = os.path.join(self.tmp.name, "Data", "Patches", "Packs", "Drums", "Kicks", "FL Kick 1.wav")
        os.makedirs(os.path.dirname(kick))
        with open(kick, "wb") as handle:
            handle.write(b"RIFF")
        self.kick = kick
        patcher = mock.patch.dict(os.environ, {"DAWSCANNER_FL_FACTORY": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_factory_sample_is_found_in_the_fl_installation(self):
        raw = r"%FLStudioFactoryData%\Data\Patches\Packs\Drums\Kicks\FL Kick 1.wav"
        self.assertEqual(indexer.factory_sample_path(raw), os.path.normpath(self.kick))
        self.assertEqual(indexer.resolve_sample(raw, "/x", [], {}), ("ok", os.path.normpath(self.kick)))

    def test_a_factory_sample_that_is_not_installed_stays_factory(self):
        raw = r"%FLStudioFactoryData%\Data\Patches\Packs\Drums\Kicks\Gone.wav"
        self.assertEqual(indexer.resolve_sample(raw, "/x", [], {}), ("factory", None))

    def test_the_engine_finds_it_too(self):
        try:
            from engine import samples
        except ImportError:
            self.skipTest("numpy is not installed")
        found = samples.resolve_sample(r"%FLStudioFactoryData%/Data/Patches/Packs/Drums/Kicks/FL Kick 1.wav", "/x")
        self.assertEqual(str(found), os.path.normpath(self.kick))
        self.assertFalse(samples.is_audio_file("Channels/Unsorted/808 Kick.fst"))
        self.assertTrue(samples.is_audio_file("808 Kick.WAV"))


class SongLookupTests(unittest.TestCase):
    def test_lookups_follow_the_lists(self):
        try:
            from engine.model import Song
        except ImportError:
            self.skipTest("the engine model needs numpy")
        from types import SimpleNamespace as NS

        song = Song.__new__(Song)
        song.channels = [NS(iid=3), NS(iid=1), NS(iid=3)]
        song.inserts = [NS(iid=0)]
        song.patterns = []
        self.assertIs(song.channel(3), song.channels[0])  # de eerste wint, zoals voorheen
        self.assertIsNone(song.channel(9))
        song.channels.append(NS(iid=9))
        self.assertIs(song.channel(9), song.channels[-1])  # een langere lijst wordt opnieuw gelezen
        self.assertIsNone(song.pattern(1))


if __name__ == "__main__":
    unittest.main()
