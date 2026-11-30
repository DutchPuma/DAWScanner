import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import window


class FakeWebview(types.SimpleNamespace):
    """Doet zich voor als pywebview en onthoudt wat er gevraagd is."""

    def __init__(self):
        super().__init__()
        self.created = []
        self.started = 0
        self.window = mock.Mock(name="window")

        def create_window(*args, **kwargs):
            self.created.append((args, kwargs))
            return self.window

        def start(*args, **kwargs):
            self.started += 1

        self.create_window = create_window
        self.start = start


class SupportTests(unittest.TestCase):
    def test_macos_and_windows_have_a_window(self):
        # Op Windows levert WebView2 het webdeel; ontbreekt dat, dan zegt
        # pywebview zelf nee en valt de app terug op de browser.
        self.assertTrue(window.supported("darwin"))
        self.assertTrue(window.supported("win32"))

    def test_linux_has_a_window_of_its_own(self):
        # Niet via pywebview maar via Gtk 3 en WebKitGTK, die de distributie
        # zelf levert; daarom staat Linux er nu bij.
        self.assertTrue(window.supported("linux"))

    def test_available_needs_both_a_platform_and_the_package(self):
        fake = FakeWebview()
        with mock.patch.object(window, "load_webview", return_value=fake):
            self.assertTrue(window.available("darwin"))
            self.assertTrue(window.available("win32"))
            # Op Linux is pywebview niet de vraag: daar telt de GTK-stack.
            with mock.patch.object(window, "_gtk", return_value=None):
                self.assertFalse(window.available("linux"))
        with mock.patch.object(window, "load_webview", return_value=None):
            self.assertFalse(window.available("darwin"))

    def test_a_broken_install_counts_as_missing(self):
        with mock.patch.dict("sys.modules", {"webview": None}):
            self.assertIsNone(window.load_webview())


class ProblemTests(unittest.TestCase):
    """Wanneer is ‘geen venster’ een reden om te stoppen in plaats van te vallen?"""

    def test_a_working_mac_has_no_problem(self):
        with mock.patch.object(window, "load_webview", return_value=FakeWebview()):
            self.assertIsNone(window.problem("darwin"))

    def test_without_pywebview_there_is_no_window(self):
        with mock.patch.object(window, "load_webview", return_value=None):
            self.assertIn("pywebview", window.problem("darwin"))

    def test_linux_without_pygobject_names_the_package(self):
        with mock.patch.object(window, "_gi", return_value=None):
            self.assertIn("python3-gi", window.linux_problem())

    def test_a_linux_box_without_a_display_is_named(self):
        with mock.patch.object(window, "linux_problem",
                               return_value="there is no display to open a window on"):
            self.assertIn("display", window.problem("linux"))

    def test_a_complete_linux_has_no_problem(self):
        with mock.patch.object(window, "linux_problem", return_value=None):
            self.assertIsNone(window.problem("linux"))

    def test_a_windows_pc_without_webview2_is_named(self):
        # Zonder WebView2 blijft alleen Internet Explorer over, en daar draait
        # deze interface niet op; dat is een fout en geen venster.
        with mock.patch.object(window, "load_webview", return_value=FakeWebview()), \
                mock.patch.object(window, "dotnet_release", return_value=533320), \
                mock.patch.object(window, "webview2_build", return_value=None):
            problem = window.problem("win32")
        self.assertIn("WebView2 is not installed", problem)

    def test_a_webview2_that_is_too_old_is_named(self):
        with mock.patch.object(window, "load_webview", return_value=FakeWebview()), \
                mock.patch.object(window, "dotnet_release", return_value=533320), \
                mock.patch.object(window, "webview2_build", return_value="80.0.1.0"):
            problem = window.problem("win32")
        self.assertIn("too old", problem)
        self.assertIn("80.0.1.0", problem)

    def test_a_missing_dotnet_is_named(self):
        with mock.patch.object(window, "load_webview", return_value=FakeWebview()), \
                mock.patch.object(window, "dotnet_release", return_value=None):
            self.assertIn(".NET", window.problem("win32"))

    def test_edge_is_good_enough(self):
        with mock.patch.object(window, "load_webview", return_value=FakeWebview()), \
                mock.patch.object(window, "dotnet_release", return_value=533320), \
                mock.patch.object(window, "webview2_build", return_value="120.0.2210.144"):
            self.assertIsNone(window.problem("win32"))


class ChromiumReadyTests(unittest.TestCase):
    """Dezelfde eisen die pywebview zelf stelt, maar zonder zijn backend te laden."""

    def ready(self, build, release=533320):
        with mock.patch.object(window, "dotnet_release", return_value=release), \
                mock.patch.object(window, "webview2_build", return_value=build):
            return window.chromium_ready("win32")

    def test_edge_needs_both_dotnet_and_a_recent_webview2(self):
        self.assertTrue(self.ready("120.0.2210.144"))
        self.assertFalse(self.ready(None))
        self.assertFalse(self.ready("120.0.1.0", release=100))

    def test_the_oldest_webview2_counts_and_an_older_one_does_not(self):
        self.assertTrue(self.ready(window.MIN_WEBVIEW2))
        self.assertFalse(self.ready("80.0.1.0"))

    def test_other_systems_have_no_edge_backend(self):
        self.assertFalse(window.chromium_ready("darwin"))


class DiagnoseTests(unittest.TestCase):
    def test_the_report_carries_the_facts_a_fix_needs(self):
        with mock.patch.object(window, "load_webview", return_value=None):
            info = window.diagnose("linux")
        self.assertEqual(info["platform"], "linux")
        self.assertEqual(info["bits"], 64 if sys.maxsize > 2**32 else 32)
        self.assertIn("python", info)
        self.assertIsNone(info["pywebview"])
        self.assertFalse(info["packaged"])
        self.assertNotIn("webview2", info, "het Windows-register heeft hier geen zin")

    def test_on_windows_the_engine_and_webview2_are_included(self):
        with mock.patch.object(window, "load_webview", return_value=FakeWebview()), \
                mock.patch.object(window, "engine", return_value="mshtml"), \
                mock.patch.object(window, "webview2_build", return_value=None), \
                mock.patch.object(window, "dotnet_release", return_value=533320):
            info = window.diagnose("win32")
        self.assertEqual(info["engine"], "mshtml")
        self.assertIsNone(info["webview2"])
        self.assertEqual(info["dotnet"], 533320)


class AlertTests(unittest.TestCase):
    def test_a_question_counts_only_yes_as_yes(self):
        with mock.patch.object(window.sys, "platform", "darwin"), \
                mock.patch.object(window.subprocess, "run") as run:
            run.return_value = types.SimpleNamespace(returncode=0, stdout="Yes\n")
            self.assertTrue(window.ask("titel", "vraag"))
            self.assertIn('buttons {"No", "Yes"}', run.call_args[0][0][2])
            run.return_value = types.SimpleNamespace(returncode=0, stdout="No\n")
            self.assertFalse(window.ask("titel", "vraag"))

    def test_where_nothing_can_ask_the_answer_is_no(self):
        with mock.patch.object(window.sys, "platform", "linux"):
            self.assertFalse(window.ask("titel", "vraag"))

    def test_an_alert_goes_through_osascript(self):
        with mock.patch.object(window.sys, "platform", "darwin"), \
                mock.patch.object(window.subprocess, "run") as run:
            self.assertTrue(window.alert("titel", 'zeg "hoi"'))
        script = run.call_args[0][0][2]
        self.assertIn("display alert", script)
        self.assertIn('\\"hoi\\"', script)

    def test_where_there_is_no_way_to_show_it_the_answer_is_no(self):
        with mock.patch.object(window.sys, "platform", "linux"):
            self.assertFalse(window.alert("titel", "tekst"))


class FakeGtkWindow:
    """Onthoudt wat het venster allemaal gevraagd is."""

    def __init__(self):
        self.props = {}
        self.signals = {}

    def set_title(self, value):
        self.props["title"] = value

    def set_default_size(self, width, height):
        self.props["size"] = (width, height)

    def set_size_request(self, width, height):
        self.props["min"] = (width, height)

    def set_wmclass(self, name, wmclass):
        self.props["wmclass"] = (name, wmclass)

    def set_icon_from_file(self, path):
        self.props["icon"] = path

    def add(self, view):
        self.props["view"] = view

    def connect(self, signal, handler):
        self.signals[signal] = handler


class FakeView:
    def __init__(self):
        self.signals = {}

    def get_settings(self):
        return types.SimpleNamespace(set_enable_developer_extras=lambda value: None)

    def connect(self, signal, handler):
        self.signals[signal] = handler


class LinuxWindowTests(unittest.TestCase):
    """Het venster op Linux: titel, maat, WM_CLASS en een eigen WebKit-map."""

    def build(self):
        created = {}

        class FakeGtk:
            @staticmethod
            def Window():
                created["window"] = FakeGtkWindow()
                return created["window"]

            @staticmethod
            def main_quit():
                created["quit"] = True

        class FakeWebKit2:
            @staticmethod
            def WebView():
                created["view"] = FakeView()
                return created["view"]

        glib = types.SimpleNamespace(
            set_prgname=lambda name: None, set_application_name=lambda name: None
        )
        with mock.patch.object(window, "_gtk_context", return_value=None), \
                mock.patch.object(window, "app_icon", return_value="/usr/share/pixmaps/dawscanner.png"):
            result = window._gtk_window("http://127.0.0.1:8765/", "DAWScanner",
                                        (FakeGtk, FakeWebKit2, glib))
        return result, created

    def test_the_window_has_the_title_dawscanner_and_the_size_we_asked_for(self):
        (gtk_window, view), created = self.build()
        self.assertIs(gtk_window, created["window"])
        self.assertIs(view, created["view"])
        self.assertEqual(created["window"].props["title"], "DAWScanner")
        self.assertEqual(created["window"].props["size"], (window.WIDTH, window.HEIGHT))
        self.assertEqual(created["window"].props["min"], window.MIN_SIZE)

    def test_the_wm_class_matches_the_desktop_entry(self):
        (_, _), created = self.build()
        self.assertEqual(created["window"].props["wmclass"], ("dawscanner", "DAWScanner"))

    def test_the_window_has_the_app_icon(self):
        (_, _), created = self.build()
        self.assertEqual(created["window"].props["icon"], "/usr/share/pixmaps/dawscanner.png")

    def test_the_webview_is_in_the_window_and_closing_it_quits(self):
        (gtk_window, view), created = self.build()
        self.assertIs(created["window"].props["view"], view)
        self.assertIn("destroy", created["window"].signals)
        self.assertIn("permission-request", view.signals)

    def test_webkit_gets_its_own_storage_folder(self):
        manager_calls = {}

        class FakeDataManager:
            def __init__(self, **kwargs):
                manager_calls.update(kwargs)

        class FakeContext:
            def __init__(self, **kwargs):
                manager_calls["context"] = kwargs

        webkit = types.SimpleNamespace(WebsiteDataManager=FakeDataManager, WebContext=FakeContext)
        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "data")
            cache = os.path.join(tmp, "cache")
            glib = types.SimpleNamespace(
                get_user_data_dir=lambda: data,
                get_user_cache_dir=lambda: cache,
            )
            window._gtk_context(webkit, glib)
            self.assertTrue(os.path.isdir(os.path.join(data, "dawscanner", "webkit")))
            self.assertTrue(os.path.isdir(os.path.join(cache, "dawscanner", "webkit")))
        self.assertEqual(manager_calls["base_data_directory"],
                         os.path.join(data, "dawscanner", "webkit"))

    def test_on_linux_show_dispatches_to_the_gtk_window(self):
        with mock.patch.object(window.sys, "platform", "linux"), \
                mock.patch.object(window, "_show_gtk", return_value="gtk-venster") as show_gtk:
            self.assertEqual(window.show("http://127.0.0.1:8765/"), "gtk-venster")
        show_gtk.assert_called_once()


class ShowTests(unittest.TestCase):
    def test_the_page_opens_in_a_window_of_its_own(self):
        fake = FakeWebview()
        result = window.show("http://127.0.0.1:8765/", loader=lambda: fake)
        self.assertIs(result, fake.window)
        args, kwargs = fake.created[0]
        self.assertEqual(args, (window.TITLE, "http://127.0.0.1:8765/"))
        self.assertEqual(kwargs["width"], window.WIDTH)
        self.assertEqual(kwargs["height"], window.HEIGHT)
        self.assertEqual(kwargs["min_size"], window.MIN_SIZE)
        self.assertEqual(fake.started, 1, "start() blokkeert tot het venster dicht is")

    def test_without_pywebview_it_says_so(self):
        with self.assertRaises(window.WindowUnavailable):
            window.show("http://127.0.0.1:8765/", loader=lambda: None)

    def test_the_title_can_be_changed(self):
        fake = FakeWebview()
        window.show("http://127.0.0.1:8765/", title="Eigen naam", loader=lambda: fake)
        self.assertEqual(fake.created[0][0][0], "Eigen naam")


if __name__ == "__main__":
    unittest.main()
