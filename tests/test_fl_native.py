"""FL's eigen effecten: instellingen uit de plugindata lezen (zonder pedalboard)."""

import struct
import unittest

from engine import fl_native as N


def ints(*values):
    return struct.pack(f"<{len(values)}i", *values)


class Eq2Tests(unittest.TestCase):
    RAW = ints(8, -1789, 0, -543, -467, 0, 0, 0,
               13771, 18204, 20046, 27200, 40050, 47332, 54613,
               40124, 25412, 0, 0, 25412, 25412, 40124,
               5, 6, 6, 6, 6, 6, 7,
               0, 0, 0, 0, 0, 0, 0,
               0)

    def test_bands_in_real_units(self):
        parsed = N.eq2_bands(self.RAW)
        low, _, mud, box = parsed["bands"][:4]
        self.assertEqual(low["type"], 5)
        self.assertAlmostEqual(low["gain_db"], -17.89)
        self.assertAlmostEqual(low["hz"], 85.4, delta=0.5)
        self.assertAlmostEqual(mud["gain_db"], -5.43)
        self.assertGreater(mud["q"], box["q"] - 0.01)
        self.assertEqual(parsed["bands"][6]["type"], 7)
        # De hele band van 0 tot 65536 is 20 Hz tot 20 kHz.
        self.assertAlmostEqual(N.EQ_MIN_HZ * (N.EQ_MAX_HZ / N.EQ_MIN_HZ) ** 0.5, 632.5, delta=0.5)

    def test_rubbish_is_not_an_eq(self):
        self.assertIsNone(N.eq2_bands(ints(8, 99999, 0)))
        self.assertIsNone(N.eq2_bands(b""))


class OtherEffectTests(unittest.TestCase):
    def test_limiter_gain_and_ceiling(self):
        settings = N.limiter_settings(ints(7, 1246, 1000, 1000, 1115, 3))
        self.assertAlmostEqual(settings["gain_db"], 4.43, places=2)
        self.assertAlmostEqual(settings["ceiling_db"], 0.0)

    def test_reeverb2(self):
        settings = N.reeverb2_settings(ints(10001, 261, 5, 0, 50, 100, 15, 40, 100, 500, 0, 128, 64, 30, 684, 0))
        self.assertEqual((settings["low_cut_hz"], settings["high_cut_hz"]), (261.0, 10001.0))
        self.assertAlmostEqual(settings["decay_s"], 1.5)
        self.assertAlmostEqual(settings["dry"], 1.0)
        self.assertAlmostEqual(settings["wet"], 30 / 128)

    def test_soundgoodizer(self):
        self.assertEqual(N.soundgoodizer_settings(ints(3, 0, 105)), {"mode": "A", "amount": 0.105})
        self.assertEqual(N.soundgoodizer_settings(ints(2, 600))["mode"], "C")

    def test_compressor_in_real_units(self):
        # Zo stond hij in een van je projecten: -8,3 dB, 2,8:1, +3,9 dB, 15 ms / 20 ms.
        settings = N.compressor_settings(struct.pack("<8i", 2, -83, 28, 39, 150, 200, 0, 1))
        self.assertEqual(settings, {"threshold_db": -8.3, "ratio": 2.8, "gain_db": 3.9,
                                    "attack_ms": 15.0, "release_ms": 20.0})
        self.assertIsNone(N.compressor_settings(struct.pack("<8i", 2, 500, 28, 39, 150, 200, 0, 1)))

    def test_old_parametric_eq_reads_like_eq2(self):
        levels = [-1800, 0, 0, 0, 0, -680, 0]
        freqs = [0, 13024, 19904, 33145, 42327, 49307, 55825]
        widths = [17500] * 7
        kinds = [5, 6, 6, 6, 6, 6, 7]
        bands = N.eq1_bands(struct.pack("<29i", *levels, *freqs, *widths, *kinds, 128))["bands"]
        self.assertEqual([b["type"] for b in bands], kinds)
        self.assertAlmostEqual(bands[0]["gain_db"], -18.0)
        self.assertAlmostEqual(bands[0]["hz"], 20.0)
        self.assertAlmostEqual(bands[5]["gain_db"], -6.8)

    def test_equo_graph_curve(self):
        floats = []
        for index in range(31):
            amplitude = 2.0 if index == 4 else 0.5 if index == 20 else 1.0
            floats += [amplitude, 0.0, 1.0, 0.0, 1.0, 0.0]
        raw = struct.pack("<i", 4) + struct.pack(f"<{len(floats)}f", *floats) + bytes(400)
        bands = N.equo_bands(raw)
        self.assertEqual([hz for hz, _db in bands], [50.0, 2000.0])
        self.assertAlmostEqual(bands[0][1], 6.02, places=1)
        self.assertAlmostEqual(bands[1][1], -6.02, places=1)
        self.assertIsNone(N.equo_bands(b"\x04\x00\x00\x00"))

    def test_effects_that_do_nothing_by_default(self):
        shaper = N.BUILDERS["fruity stereo shaper"]
        self.assertEqual(shaper(struct.pack("<9i", 0, 0, 12800, 12800, 0, 2416, 0, 0, 1)), [])
        self.assertIsNone(shaper(struct.pack("<9i", 3000, 0, 12800, 12800, 0, 2416, 0, 0, 1)))
        self.assertTrue(N.is_approximate("Fruity Chorus"))
        self.assertFalse(N.is_approximate("Fruity Compressor"))

    def test_unknown_effects_are_left_alone(self):
        self.assertIsNone(N.chain_for("Fruity Delay 3", ints(1, 2, 3)))
        self.assertIsNone(N.chain_for("Fruity Limiter", b""))


if __name__ == "__main__":
    unittest.main()


class SampleSettingsTests(unittest.TestCase):
    """FL's samplebewerkingen per kanaal (Normalize, polariteit) komen mee."""

    def test_normalize_flags_are_read(self):
        import os

        import flp_parse
        from engine.wrappers import file_channel_flags

        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "testflp", "puma - ready.flp")
        if not os.path.isfile(path):
            self.skipTest("test project missing")
        song = flp_parse.parse_flp_song(path)
        channels = song["channels"].values() if isinstance(song["channels"], dict) else song["channels"]
        normalized = [c for c in channels if c.get("normalize")]
        self.assertEqual(len(normalized), 126)  # de opgenomen vocals
        self.assertFalse(next(c for c in channels if c["iid"] == 0)["normalize"])  # 808 Kick
        flags = file_channel_flags(path)
        self.assertTrue(flags[7]["normalize"])
        # FL 25 bewaart de mixerroute in event 104: vocals op 2–5 en 10, drums op 1.
        self.assertEqual(flags[7]["insert"], 2)
        self.assertEqual(flags[0]["insert"], 1)
        self.assertEqual(next(c for c in channels if c["iid"] == 7)["insert"], 2)
        self.assertFalse(flags[0]["normalize"])

    def test_player_hands_the_flag_to_the_browser(self):
        import player

        row = player._channel_payload(1, {"iid": 7, "name": "Vox", "kind": "sampler", "sample": "a.wav", "volume": 1.0,
                                          "pan": 0.0, "root": 60, "fine": 0, "normalize": True, "invert": False},
                                      {"status": "ok", "resolved": "/x/a.wav"}, "?v=1")
        self.assertTrue(row["normalize"])
        self.assertFalse(row["invert"])
