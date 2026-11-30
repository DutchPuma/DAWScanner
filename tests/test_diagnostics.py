import http.client
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

import diagnostics
from server import create_server


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "DAWScanner.log")
        self.db = os.path.join(self.tmp.name, "index.db")

    def test_version_can_be_overridden_for_a_build(self):
        with mock.patch.dict(os.environ, {"DAWSCANNER_VERSION": "9.9.9"}):
            self.assertEqual(diagnostics.app_version(), "9.9.9")
        with mock.patch.dict(os.environ, {"DAWSCANNER_VERSION": ""}):
            self.assertEqual(diagnostics.app_version(), "dev")

    def test_the_tail_keeps_the_last_lines(self):
        with open(self.log, "w", encoding="utf-8") as handle:
            for number in range(120):
                handle.write(f"line {number}\n")
        tail = diagnostics.log_tail(self.log, max_lines=10)
        self.assertEqual(len(tail.splitlines()), 10)
        self.assertIn("line 119", tail)
        self.assertNotIn("line 109", tail)

    def test_a_missing_log_is_explained_instead_of_failing(self):
        text = diagnostics.log_tail(os.path.join(self.tmp.name, "nope.log"))
        self.assertIn("no log file yet", text)
        self.assertIn("nope.log", text)

    def test_the_report_names_the_version_the_system_and_the_log(self):
        with open(self.log, "w", encoding="utf-8") as handle:
            handle.write("Traceback (most recent call last):\n  boom\n")
        with mock.patch.dict(os.environ, {"DAWSCANNER_VERSION": "1.2.3"}):
            text = diagnostics.report(self.db, self.log)
        self.assertIn("DAWScanner 1.2.3", text)
        self.assertIn("platform: ", text)
        self.assertIn("Traceback", text)
        self.assertIn(self.log, text)
        self.assertIn("support report", text)

    def test_ui_errors_land_in_the_log_and_are_capped(self):
        diagnostics._ui_errors.clear()
        self.addCleanup(diagnostics._ui_errors.clear)
        self.assertTrue(diagnostics.append_client_error(
            self.log, "TypeError: x\n  in y", "at foo (app.js:1)", "/index.html",
        ))
        text = self.read()
        self.assertIn("ui: TypeError: x in y", text)
        self.assertIn("page: /index.html", text)
        self.assertIn("at foo", text)
        # De eerste fout telt al mee; daarna mag het log vol zitten.
        for number in range(diagnostics.UI_LIMIT - 1):
            self.assertTrue(diagnostics.append_client_error(self.log, f"error {number}"))
        self.assertFalse(diagnostics.append_client_error(self.log, "one too many"))

    def test_a_giant_ui_message_is_truncated(self):
        diagnostics._ui_errors.clear()
        self.addCleanup(diagnostics._ui_errors.clear)
        diagnostics.append_client_error(self.log, "x" * 5000)
        longest = max(len(line) for line in self.read().splitlines())
        self.assertLessEqual(longest, diagnostics.UI_MESSAGE_CHARS + 40)

    def read(self) -> str:
        with open(self.log, encoding="utf-8") as handle:
            return handle.read()


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "DAWScanner.log")
        self.server = create_server("127.0.0.1", 0, os.path.join(self.tmp.name, "index.db"))
        self.server.app.log_path = self.log
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read()
        result = (response.status, data, dict(response.getheaders()))
        conn.close()
        return result

    def test_the_diagnostics_include_the_log(self):
        with open(self.log, "w", encoding="utf-8") as handle:
            handle.write("hallo uit het log\n")
        status, body, _ = self.call("GET", "/api/diagnostics")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("version", data)
        self.assertEqual(data["log"], self.log)
        self.assertIn("hallo uit het log", data["report"])
        self.assertIn("platform: ", data["report"])

    def test_the_report_downloads_as_a_text_file(self):
        status, body, headers = self.call("GET", "/api/diagnostics/report")
        self.assertEqual(status, 200)
        self.assertIn("text/plain", headers.get("Content-Type", ""))
        self.assertIn("dawscanner-report-", headers.get("Content-Disposition", ""))
        self.assertIn(b"DAWScanner support report", body)

    def test_a_ui_error_is_written_to_the_same_log(self):
        status, body, _ = self.call("POST", "/api/client-log", {
            "message": "ReferenceError: dinges is not defined",
            "stack": "at run (app.js:12)",
            "url": "/index.html",
        })
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["stored"])
        with open(self.log, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("ui: ReferenceError: dinges is not defined", text)
        self.assertIn("app.js:12", text)

    def test_an_empty_ui_error_is_refused(self):
        status, _, _ = self.call("POST", "/api/client-log", {"message": "   "})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
