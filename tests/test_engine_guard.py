"""Hangende of trage plugins worden overgeslagen; de rest van de render gaat door."""

import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

try:
    import numpy as np

    from engine import guard
except Exception:  # noqa: BLE001
    guard = None


def external(name, behaviour):
    """Een nep-plugin waarvan de klasse heet zoals pedalboard's VST3Plugin."""
    cls = type("VST3Plugin", (), {"__call__": lambda self, audio, sr, reset=True: behaviour(self, audio)})
    plugin = cls()
    plugin.name = name
    return plugin


class Gain:
    def __call__(self, audio, sr, reset=True):
        return audio * 0.5


@unittest.skipIf(guard is None, "numpy staat niet op deze computer")
class GuardTests(unittest.TestCase):
    def setUp(self):
        guard.SKIPPED.clear()
        guard._slow = None
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.memory = os.path.join(self.tmp.name, "slow.json")
        patch = mock.patch.dict(os.environ, {"DAWSCANNER_SLOW_PLUGINS": self.memory})
        patch.start()
        self.addCleanup(patch.stop)
        self.audio = np.ones((2, 44100 * 10), dtype=np.float32)

    def test_a_good_plugin_processes_every_chunk(self):
        plugin = external("Doubler", lambda self, audio: audio * 2)
        out = guard.run_board([Gain(), plugin], self.audio, 44100)
        self.assertEqual(out.shape, self.audio.shape)
        self.assertTrue(np.allclose(out, 1.0))
        self.assertEqual(guard.SKIPPED, [])

    def test_a_hanging_plugin_is_skipped_and_remembered(self):
        stop = threading.Event()
        self.addCleanup(stop.set)
        plugin = external("Auto-Tune Pro", lambda self, audio: stop.wait(30) or audio)
        with mock.patch.object(guard, "FIRST_TIMEOUT", 0.2):
            out = guard.run_board([plugin, Gain()], self.audio, 44100)
        self.assertTrue(np.allclose(out, 0.5))  # droog door de plugin, de rest wel
        self.assertEqual(guard.SKIPPED[0], {"name": "Auto-Tune Pro", "reason": "hang"})
        with open(self.memory) as handle:
            self.assertEqual(json.load(handle), ["auto-tune pro"])
        self.assertIn("did not respond", guard.warnings()[0])
        # De volgende keer meteen overgeslagen, zonder te wachten.
        guard.SKIPPED.clear()
        guard._slow = None
        started = time.monotonic()
        guard.run_board([plugin], self.audio, 44100)
        self.assertLess(time.monotonic() - started, 0.1)
        self.assertEqual(guard.SKIPPED[0]["reason"], "earlier")

    def test_a_slow_plugin_is_skipped_after_a_few_chunks(self):
        plugin = external("Slow Verb", lambda self, audio: time.sleep(0.05) or audio)
        with mock.patch.object(guard, "PLUGIN_BUDGET", 0.05):
            out = guard.run_board([plugin], self.audio, 44100)
        self.assertIs(out, self.audio)
        self.assertEqual(guard.SKIPPED[0]["reason"], "slow")

    def test_an_error_is_skipped_but_not_remembered(self):
        def broken(self, audio):
            raise RuntimeError("no licence")

        guard.run_board([external("Broken", broken)], self.audio, 44100)
        self.assertEqual(guard.SKIPPED[0]["reason"], "error")
        self.assertFalse(os.path.exists(self.memory))

    def test_a_board_without_external_plugins_runs_as_before(self):
        class Board:
            def __call__(self, audio, sr, reset=True):
                return audio * 3

        out = guard.run_board(Board(), self.audio, 44100)
        self.assertTrue(np.allclose(out, 3.0))
