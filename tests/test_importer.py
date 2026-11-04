"""Getallen uit pyflp: één NaN mag een heel project niet onleesbaar maken."""

import unittest
from types import SimpleNamespace
from unittest import mock

try:
    from engine import importer
except Exception:  # noqa: BLE001 - pyflp is niet in elke testomgeving geïnstalleerd
    importer = None


@unittest.skipIf(importer is None, "pyflp is not installed")
class IntTests(unittest.TestCase):
    def test_rubbish_falls_back(self):
        for value in (float("nan"), float("inf"), float("-inf"), None, "x", (), {}):
            self.assertEqual(importer._int(value, 7), 7, value)

    def test_numbers_are_rounded(self):
        self.assertEqual(importer._int(12.6), 13)
        self.assertEqual(importer._int("42"), 42)
        self.assertEqual(importer._int(-3, 0), -3)


class _ClipItem:
    muted = False
    pattern = SimpleNamespace(iid=3)
    length = 16
    offsets = (float("nan"), 0)
    position = 0


class _Arrangement:
    name = "Arrangement"
    tracks = [[_ClipItem()]]


class _Arrangements:
    current = _Arrangement()


class _Project:
    arrangements = _Arrangements()


@unittest.skipIf(importer is None, "pyflp is not installed")
class NanClipTests(unittest.TestCase):
    def test_nan_offset_does_not_stop_the_import(self):
        with mock.patch.object(importer, "PatternPLItem", _ClipItem):
            clips, name = importer._read_clips(_Project(), [], [])
        self.assertEqual(name, "Arrangement")
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0].start, 0)
        self.assertEqual(clips[0].offset, 0)
        self.assertEqual(clips[0].length, 16)


if __name__ == "__main__":
    unittest.main()
