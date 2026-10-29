import io
import os
import tempfile
import unittest
from unittest import mock

import webview2

PAYLOAD = b"MZ" + b"\x00" * 200_000


class FakeResponse(io.BytesIO):
    """Doet zich voor als het antwoord van urlopen."""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def opener_for(payload: bytes):
    def opener(request, timeout=None):
        return FakeResponse(payload)

    return opener


def failing_opener(request, timeout=None):
    raise OSError("no internet")


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "setup.exe")

    def test_the_installer_is_written_as_it_comes_in(self):
        webview2.download(self.path, opener=opener_for(PAYLOAD))
        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), PAYLOAD)

    def test_a_web_page_instead_of_an_installer_is_refused(self):
        with self.assertRaises(webview2.WebView2Error):
            webview2.download(self.path, opener=opener_for(b"<html>not found</html>"))

    def test_something_far_too_big_is_refused(self):
        big = b"MZ" + b"\x00" * (webview2.MAX_DOWNLOAD + 1)
        with self.assertRaises(webview2.WebView2Error):
            webview2.download(self.path, opener=opener_for(big))

    def test_the_checksum_is_the_one_we_can_compare_later(self):
        webview2.download(self.path, opener=opener_for(PAYLOAD))
        checksum = webview2.digest(self.path)
        self.assertEqual(len(checksum), 64)
        self.assertEqual(checksum, webview2.digest(self.path))


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def install(self, runner, build="120.0.2210.144", opener=None):
        with mock.patch.object(webview2.window, "webview2_build", return_value=build):
            return webview2.install(
                self.tmp.name,
                opener=opener or opener_for(PAYLOAD),
                runner=runner,
                platform="win32",
            )

    def test_a_successful_install_reports_the_version_and_the_checksum(self):
        runner = mock.Mock(return_value=mock.Mock(returncode=0))
        result = self.install(runner)

        self.assertTrue(result["ok"])
        self.assertIn("120.0.2210.144", result["detail"])
        self.assertEqual(len(result["sha256"]), 64)
        self.assertEqual(runner.call_args[0][0][1:], ["/silent", "/install"],
                         "de installer hoort stil te draaien, zonder wizard")

    def test_an_installer_that_did_nothing_says_which_code_it_gave(self):
        runner = mock.Mock(return_value=mock.Mock(returncode=1))
        result = self.install(runner, build=None)

        self.assertFalse(result["ok"])
        self.assertIn("code 1", result["detail"])
        self.assertIn("registry", result["detail"])

    def test_a_download_that_fails_stops_before_anything_runs(self):
        runner = mock.Mock()
        result = self.install(runner, opener=failing_opener)

        self.assertFalse(result["ok"])
        self.assertIn("no internet", result["detail"])
        self.assertFalse(runner.called, "zonder installer valt er niets te draaien")

    def test_elsewhere_there_is_nothing_to_install(self):
        result = webview2.install(platform="darwin")

        self.assertFalse(result["ok"])
        self.assertIn("Windows", result["detail"])

    def test_a_failed_install_keeps_the_download_for_inspection(self):
        runner = mock.Mock(return_value=mock.Mock(returncode=1))
        result = self.install(runner, build=None)

        self.assertTrue(os.path.isfile(result["path"]),
                        "na een mislukking is het gedownloade bestand het bewijs")


if __name__ == "__main__":
    unittest.main()
