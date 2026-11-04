"""Echte plugins via Pedalboard: alleen op een computer waar de engine en plugins staan.

Op een Mac zijn er altijd Apples eigen Audio Units; daarmee wordt gecontroleerd
dat een opgeslagen toestand (zoals Logic hem bewaart) terugkomt. Staat er een
VST3, dan wordt JUCE's verpakking nagebouwd en vergeleken met wat de plugin
zelf aflevert.
"""

import plistlib
import unittest

try:
    import pedalboard  # noqa: F401

    from engine import plugins as P
except Exception:  # noqa: BLE001
    P = None


def _numeric_parameters(plugin):
    """Doorlopende parameters (geen bypass of keuzelijst), waar 0,73 ook 0,73 blijft."""
    rows = []
    for name, parameter in getattr(plugin, "parameters", {}).items():
        try:
            float(parameter.raw_value)
        except Exception:
            continue
        steps = getattr(parameter, "num_steps", 1 << 30) or 1 << 30
        if steps < 100 or "bypass" in name.lower():
            continue
        rows.append((name, parameter))
    return rows


@unittest.skipIf(P is None, "de render-engine (pedalboard) staat niet op deze computer")
class RealPluginTests(unittest.TestCase):
    def loaded(self, fmt, instrument=False):
        tried = 0
        for item in P.scan():
            if item.format != fmt or item.instrument != instrument:
                continue
            tried += 1
            if tried > 8:
                break
            try:
                plugin = P.load(item, instance_key=f"test-{id(self)}-{item.path}-{item.load_name}")
            except Exception:  # noqa: BLE001
                continue
            if len(_numeric_parameters(plugin)) >= 2:
                return item, plugin
        return None, None

    def changed_copy(self, item, plugin):
        """Zet een parameter om, en geeft de toestand + een verse instance van dezelfde plugin."""
        name, parameter = _numeric_parameters(plugin)[0]
        parameter.raw_value = 0.73 if abs(float(parameter.raw_value) - 0.73) > 0.05 else 0.21
        wanted = float(parameter.raw_value)
        state = plugin.raw_state
        fresh = P.load(item, instance_key=f"fresh-{id(self)}")
        return state, fresh, name, wanted

    def test_audio_unit_state_comes_back(self):
        item, plugin = self.loaded("au")
        if plugin is None:
            self.skipTest("no Audio Unit could be loaded")
        state, fresh, name, wanted = self.changed_copy(item, plugin)
        # Zoals Logic hem bewaart: de ClassInfo-plist.
        self.assertTrue(state.startswith(b"<?xml") or state.startswith(b"bplist"), state[:20])
        plistlib.loads(state)
        label = P.restore_state(fresh, P.state_candidates(state, "au", item.au_codes))
        self.assertIsNotNone(label, f"{item.name}: state not restored")
        self.assertAlmostEqual(float(fresh.parameters[name].raw_value), wanted, places=2)

    def test_vst3_wrapping_matches_juce(self):
        item, plugin = self.loaded("vst3")
        if plugin is None:
            self.skipTest("no VST3 could be loaded")
        state, fresh, name, wanted = self.changed_copy(item, plugin)
        parts = P.vst3_parts(state)
        self.assertIn("IComponent", parts, f"{item.name}: unexpected state {state[:40]!r}")
        rebuilt = P.vst3_state(parts["IComponent"], parts.get("IEditController"))
        self.assertEqual(P.vst3_parts(rebuilt), parts)
        # Een DAW die alleen de componenttoestand bewaart (zoals een VST3-preset): ook dat moet lukken.
        label = P.restore_state(fresh, P.state_candidates(parts["IComponent"], "vst3"))
        self.assertIsNotNone(label, f"{item.name}: component state not restored")
        self.assertAlmostEqual(float(fresh.parameters[name].raw_value), wanted, places=2)


if __name__ == "__main__":
    unittest.main()
