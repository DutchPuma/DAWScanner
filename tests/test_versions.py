import unittest

import indexer


class VersionNameTests(unittest.TestCase):
    """De naamnormalisatie bepaalt welke bestanden bij elkaar horen."""

    def same(self, first, second):
        self.assertEqual(indexer.normalised_version_name(first),
                         indexer.normalised_version_name(second))

    def test_strips_the_usual_version_tails(self):
        self.same("Beat.flp", "Beat_v3.flp")
        self.same("Beat.flp", "Beat final.flp")
        self.same("Beat.flp", "Beat_final2.flp")
        self.same("Beat.flp", "Beat (1).flp")
        self.same("Beat.flp", "Beat [2].flp")
        self.same("Beat.flp", "Beat copy.flp")
        self.same("Beat.flp", "Beat 2024-05-01.flp")
        self.same("Beat.flp", "Beat_master.flp")

    def test_keeps_different_songs_apart(self):
        self.assertNotEqual(indexer.normalised_version_name("Beat.flp"),
                            indexer.normalised_version_name("Beat 2 bar intro.flp"))
        self.assertNotEqual(indexer.normalised_version_name("Zouk.flp"),
                            indexer.normalised_version_name("Zouk bass.flp"))

    def test_ignores_separators_and_case(self):
        self.same("My Track.flp", "my_track.flp")
        self.same("My Track.flp", "MY-TRACK.flp")

    def test_logic_bundles_use_the_bundle_name(self):
        self.same("Song.logicx", "Song_v2.logicx")


if __name__ == "__main__":
    unittest.main()
