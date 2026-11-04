"""Pluginvertraging: meten met een klik en terugzetten in de mix.

Pedalboard haalt zelf de vertraging eruit die een plugin meldt. Deze tests
controleren de plugin die niets of te weinig meldt, en dat een galmstaart niet
als vertraging wordt gezien.
"""

import unittest
from unittest import mock

import numpy as np

try:
    import pedalboard  # noqa: F401

    from engine import plugins as P
    from engine.effects import InsertChain, build_insert_chain
    from engine.model import EffectInfo, InsertInfo
    from engine.render import Renderer
except Exception:  # noqa: BLE001
    P = None


class FakeBoard:
    """Vervangt Pedalboard in de tests: geen echte plugin nodig."""

    def __init__(self, plugins=None):
        self.plugins = list(plugins or [])

    def __len__(self):
        return len(self.plugins)

    def __call__(self, audio, sample_rate, reset=True):
        data = audio
        for plugin in self.plugins:
            data = plugin(data, sample_rate, reset=reset)
        return data


class Shift:
    """Een nep-plugin die zijn invoer precies N samples opschuift."""

    def __init__(self, delay: int, gain: float = 1.0) -> None:
        self.delay = int(delay)
        self.gain = gain
        self.reported_latency_samples = max(0, self.delay)

    def __call__(self, audio, sample_rate, reset=False):
        data = np.asarray(audio, dtype=np.float32)
        if data.ndim == 1:
            data = data[None, :]
        out = np.zeros_like(data)
        if self.delay > 0:
            out[:, self.delay:] = data[:, : data.shape[1] - self.delay]
        elif self.delay < 0:
            out[:, : self.delay] = data[:, -self.delay:]
        else:
            out[:] = data
        return out * self.gain


@unittest.skipIf(P is None, "de render-engine (pedalboard) staat niet op deze computer")
class MeasureLatencyTests(unittest.TestCase):
    def test_measures_a_shift_forward(self):
        self.assertEqual(P.measure_latency(Shift(128)), 128)

    def test_measures_a_shift_backward(self):
        self.assertEqual(P.measure_latency(Shift(-96)), -96)

    def test_zero_when_the_plugin_does_not_shift(self):
        self.assertEqual(P.measure_latency(Shift(0)), 0)

    def test_silence_is_not_a_delay(self):
        class Silent:
            reported_latency_samples = 0

            def __call__(self, audio, sample_rate, reset=False):
                return np.zeros_like(np.asarray(audio))

        self.assertEqual(P.measure_latency(Silent()), 0)

    def test_a_reverb_tail_is_not_latency(self):
        from pedalboard import Reverb

        plugin = Reverb(room_size=0.6, wet_level=1.0, dry_level=0.0)
        self.assertEqual(P.measure_latency(plugin), 0)

    def test_a_broken_plugin_does_not_stop_the_measurement(self):
        class Broken:
            reported_latency_samples = 0

            def __call__(self, audio, sample_rate, reset=False):
                raise RuntimeError("no audio")

        self.assertEqual(P.measure_latency(Broken()), 0)

    def test_reported_latency_is_read(self):
        self.assertEqual(P.reported_latency(Shift(512)), 512)
        self.assertEqual(P.reported_latency(object()), 0)


@unittest.skipIf(P is None, "de render-engine (pedalboard) staat niet op deze computer")
class CompensateTests(unittest.TestCase):
    @staticmethod
    def impulse():
        audio = np.zeros((1000, 2), dtype=np.float32)
        audio[10] = 1.0
        return audio

    def test_the_chain_pulls_a_late_plugin_back(self):
        out = Renderer._process(InsertChain(FakeBoard([Shift(100)]), 100), self.impulse(), 44100)
        self.assertEqual(len(out), 1000)
        self.assertAlmostEqual(float(out[10, 0]), 1.0, places=5)
        self.assertAlmostEqual(float(out[110, 0]), 0.0, places=6)

    def test_the_chain_waits_for_an_early_plugin(self):
        audio = np.zeros((1000, 2), dtype=np.float32)
        audio[100] = 1.0
        out = Renderer._process(InsertChain(FakeBoard([Shift(-50)]), -50), audio, 44100)
        self.assertEqual(len(out), 1000)
        self.assertAlmostEqual(float(out[100, 0]), 1.0, places=5)

    def test_no_latency_leaves_the_audio_alone(self):
        out = Renderer._process(InsertChain(FakeBoard([Shift(0)]), 0), self.impulse(), 44100)
        self.assertAlmostEqual(float(out[10, 0]), 1.0, places=5)

    def test_a_plain_pedalboard_still_works(self):
        from pedalboard import Gain, Pedalboard

        out = Renderer._process(Pedalboard([Gain(gain_db=-6)]), self.impulse(), 44100)
        self.assertAlmostEqual(float(out[10, 0]), 0.5011872, places=5)


@unittest.skipIf(P is None, "de render-engine (pedalboard) staat niet op deze computer")
class BuildChainTests(unittest.TestCase):
    def test_latency_is_added_and_explained(self):
        loaded = P.Loaded(
            plugin=Shift(64),
            item=P.PluginFile(path="/plugins/Test.vst3", name="Test", format="vst3"),
            preset="state",
        )
        insert = InsertInfo(iid=1, name="Insert 1", effects=[
            EffectInfo(index=0, name="Test", internal_name="Fruity Wrapper", kind="vst", vst_name="Test"),
        ])
        statuses: dict = {}
        report: list = []
        with mock.patch("engine.effects.vst.load_effect", return_value=loaded), \
                mock.patch("engine.effects.Pedalboard", FakeBoard):
            chain = build_insert_chain(insert, 120.0, statuses, report)

        self.assertIsInstance(chain, InsertChain)
        self.assertEqual(chain.latency, 64)
        self.assertEqual(report[0].status, "preset")
        self.assertIn("delay", report[0].detail)

    def test_a_correctly_reporting_plugin_says_so(self):
        class Reported(Shift):
            def __init__(self):
                super().__init__(512)
                self.reported_latency_samples = 512

        loaded = P.Loaded(
            plugin=Reported(),
            item=P.PluginFile(path="/plugins/Test.vst3", name="Test", format="vst3"),
            preset="state",
        )
        insert = InsertInfo(iid=2, name="Insert 2", effects=[
            EffectInfo(index=0, name="Test", internal_name="Fruity Wrapper", kind="vst", vst_name="Test"),
        ])
        report: list = []
        with mock.patch("engine.effects.vst.load_effect", return_value=loaded), \
                mock.patch("engine.effects.Pedalboard", FakeBoard):
            chain = build_insert_chain(insert, 120.0, {}, report)

        # De nep-plugin compenseert niets; de meting ziet de 512 samples en
        # de keten zet ze terug. Het rapport zegt wat er gebeurde.
        self.assertEqual(chain.latency, 512)
        self.assertIn("delay", report[0].detail)

    def test_native_effects_do_not_measure_latency(self):
        insert = InsertInfo(iid=3, name="Insert 3", effects=[
            EffectInfo(index=0, name="Fruity Limiter", internal_name="Fruity Limiter", kind="native"),
        ])
        chain = build_insert_chain(insert, 120.0, {}, [])
        self.assertIsNotNone(chain)
        self.assertEqual(chain.latency, 0)


if __name__ == "__main__":
    unittest.main()
