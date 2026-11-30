"""Het rapport van de render-audit: fouten per soort en plek in de code."""

import os
import tempfile
import unittest

import render_audit

TRACE = '''Traceback (most recent call last):
  File "/x/engine/cli.py", line 300, in main
    result = render(args.flp)
  File "/x/engine/render.py", line 276, in _jobs_for_insert
    audio = self.audio[channel.iid]
KeyError: 7232
'''


class RenderAuditTests(unittest.TestCase):
    def test_the_deepest_frame_in_our_code_is_the_location(self):
        self.assertEqual(render_audit.location(TRACE), "engine/render.py:276 (_jobs_for_insert)")
        self.assertEqual(render_audit.location(""), "?")

    def test_numbers_do_not_split_a_group(self):
        self.assertEqual(render_audit.normalise("KeyError: 7232"), render_audit.normalise("KeyError: 18"))

    def test_the_report_groups_failures(self):
        results = {
            ("render", "/a.flp"): {"phase": "render", "path": "/a.flp", "name": "a", "ok": False,
                                   "error": "KeyError: 7232", "trace": TRACE},
            ("render", "/b.flp"): {"phase": "render", "path": "/b.flp", "name": "b", "ok": False,
                                   "error": "KeyError: 18", "trace": TRACE.replace("7232", "18")},
            ("render", "/c.flp"): {"phase": "render", "path": "/c.flp", "name": "c", "ok": True, "seconds": 3},
        }
        with tempfile.TemporaryDirectory() as tmp:
            text = render_audit.write_report(results, os.path.join(tmp, "report.md"))
        self.assertIn("**1 van 3 gelukt**", text)
        self.assertIn("| 2 | `KeyError: N` | `engine/render.py:276 (_jobs_for_insert)` |", text)


if __name__ == "__main__":
    unittest.main()
