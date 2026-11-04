"""De mixer-routing van FL: bussen, sends, sidechain en inserts die nergens heen gaan."""

import unittest

from engine import routing as R
from engine.model import InsertInfo


def mixer(**routes):
    """mixer(i2={11: 12800}) -> inserts 0..12 met die routes (de rest naar de master)."""
    inserts = [InsertInfo(iid=i, name="Master" if i == 0 else f"Insert {i}") for i in range(13)]
    for key, value in routes.items():
        inserts[int(key[1:])].routes = value
    return inserts


class RoutingTests(unittest.TestCase):
    def test_unknown_routing_goes_to_the_master(self):
        insert = InsertInfo(iid=3, name="Insert 3")
        self.assertEqual(R.targets(insert), {0: 1.0})
        self.assertEqual(R.main_target(insert), 0)
        self.assertTrue(R.is_simple(mixer()))

    def test_buses_render_after_what_flows_into_them(self):
        inserts = mixer(i2={11: 12800}, i3={11: 12800}, i11={12: 12800}, i12={0: 12800})
        order = R.plan(inserts, {2, 3})
        self.assertEqual(order, [2, 3, 11, 12])
        self.assertFalse(R.is_simple(inserts))
        self.assertEqual(R.main_target(inserts[2]), 11)

    def test_sends_sidechain_and_silence(self):
        inserts = mixer(i1={}, i4={0: 12800, 5: 6400}, i6={0: 12800, 4: 0})
        self.assertIsNone(R.main_target(inserts[1]))  # nergens heen
        self.assertEqual(R.targets(inserts[1]), {})
        self.assertEqual(R.main_target(inserts[4]), 0)  # de master wint, de bus is een send
        self.assertAlmostEqual(R.targets(inserts[4])[5], R.fader_gain(6400))
        self.assertEqual(R.targets(inserts[6]), {0: 1.0})  # niveau 0 = alleen sidechain

    def test_a_loop_does_not_hang(self):
        inserts = mixer(i2={3: 12800}, i3={2: 12800})
        self.assertEqual(sorted(R.plan(inserts, {2})), [2, 3])

    def test_solo_keeps_the_path_open(self):
        inserts = mixer(i2={11: 12800})
        inserts[2].solo = True
        heard = R.audible(inserts)
        self.assertIn(2, heard)
        self.assertIn(11, heard)  # de bus waar de solo doorheen gaat
        self.assertIn(0, heard)
        self.assertNotIn(5, heard)

    def test_routes_from_the_file_land_on_the_model(self):
        from engine.wrappers import apply_routes

        inserts = mixer()
        found = apply_routes(inserts, {
            0: {"routes": []}, 1: {"routes": []}, 2: {"routes": [11]},
            3: {"routes": [0, 11], "send_levels": {11: 6400}}, 4: {"routes": [0]},
            5: {"routes": [0, 99, 5]},  # een onbekend doel en zichzelf vallen weg
        })
        self.assertEqual(found, 3)
        self.assertIsNone(inserts[0].routes)
        self.assertEqual(inserts[1].routes, {})
        self.assertEqual(inserts[2].routes, {11: 12800})
        self.assertEqual(inserts[3].routes, {0: 12800, 11: 6400})
        self.assertEqual(inserts[5].routes, {0: 12800})
        self.assertIsNone(inserts[6].routes)


if __name__ == "__main__":
    unittest.main()
