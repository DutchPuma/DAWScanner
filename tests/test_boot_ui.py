import os
import tempfile
import threading
import unittest

from server import create_server

try:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import Select, WebDriverWait
except ImportError:  # De suite moet ook zonder optionele browser-tooling draaien.
    webdriver = None
    Options = By = EC = Select = WebDriverWait = Keys = None


@unittest.skipUnless(webdriver, "selenium is not installed")
class BrowserUiTests(unittest.TestCase):
    """De echte eerste start en de visuele laag, op een echte viewport.

    De markup-test controleert alleen of ids bestaan. Deze test opent de app in
    Chromium en controleert wat daaruit niet volgt: de eerste start, de footer
    op een lage viewport, focus na replay en de theme/effect-instellingen.
    """

    @staticmethod
    def _stop_server(server, thread):
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.server = create_server("127.0.0.1", 0, os.path.join(cls.tmp.name, "index.db"))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.addClassCleanup(cls._stop_server, cls.server, cls.thread)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"

        options = Options()
        options.add_argument("--headless=new")
        options.add_argument("--disable-gpu")
        options.add_argument("--no-sandbox")
        options.add_argument("--window-size=800,800")
        try:
            cls.driver = webdriver.Chrome(options=options)
        except Exception as error:  # Geen Chrome of driver op deze machine.
            raise unittest.SkipTest(f"chromium is not available: {error}") from error
        cls.addClassCleanup(cls.driver.quit)
        cls.driver.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride",
            {"width": 800, "height": 600, "deviceScaleFactor": 1, "mobile": False},
        )

    def setUp(self):
        self.driver.get(self.url)
        self.driver.execute_script("localStorage.clear()")
        self.driver.refresh()
        WebDriverWait(self.driver, 8).until(
            EC.visibility_of_element_located((By.ID, "bootScreen"))
        )

    def tearDown(self):
        try:
            self.driver.execute_script(
                "if (window.dawscannerBoot) window.dawscannerBoot.close();"
            )
        except Exception:
            pass

    def wait_for_focus(self, element_id):
        WebDriverWait(self.driver, 3).until(
            lambda driver: driver.execute_script("return document.activeElement.id") == element_id
        )

    def test_first_start_shows_the_welcome_screen(self):
        self.assertTrue(self.driver.find_element(By.ID, "bootScreen").is_displayed())
        self.assertTrue(self.driver.find_element(By.ID, "bootStart").text.strip())
        WebDriverWait(self.driver, 3).until(
            lambda driver: driver.execute_script("return document.activeElement.id") == "bootStart"
        )
        self.assertTrue(
            self.driver.execute_script("return document.querySelector('.layout').inert")
        )
        background = self.driver.execute_script(
            """
            return [...document.body.children]
              .filter((element) => element.id !== 'bootScreen' && element.tagName !== 'SCRIPT')
              .map((element) => ({ tag: element.tagName, id: element.id, inert: element.inert }));
            """
        )
        self.assertTrue(background)
        self.assertTrue(all(element["inert"] for element in background), background)
        extra_inert = self.driver.execute_script(
            """
            const extra = document.createElement('button');
            extra.id = 'bootBackgroundProbe';
            document.body.appendChild(extra);
            return new Promise((resolve) => setTimeout(() => {
              const result = extra.inert;
              extra.remove();
              resolve(result);
            }, 0));
            """
        )
        self.assertTrue(extra_inert)
        self.driver.find_element(By.ID, "bootSkip").click()
        WebDriverWait(self.driver, 3).until(
            EC.invisibility_of_element_located((By.ID, "bootScreen"))
        )
        self.wait_for_focus("settingsBtn")
        self.assertFalse(
            self.driver.execute_script("return document.querySelector('.layout').inert")
        )

    def test_close_falls_back_when_named_controls_are_unavailable(self):
        self.driver.execute_script(
            "document.getElementById('settingsBtn').style.display = 'none';"
            "document.getElementById('homeBtn').style.display = 'none';"
        )
        self.driver.find_element(By.ID, "bootSkip").click()
        WebDriverWait(self.driver, 3).until(
            EC.invisibility_of_element_located((By.ID, "bootScreen"))
        )
        active = self.driver.execute_script(
            """
            const element = document.activeElement;
            return {
              id: element.id || element.tagName,
              visible: element.getClientRects().length > 0,
              disabled: Boolean(element.disabled),
            };
            """
        )
        self.assertNotEqual(active["id"], "bootStart")
        self.assertTrue(active["visible"], active)
        self.assertFalse(active["disabled"], active)

    def test_close_rejects_a_disabled_return_target(self):
        self.driver.execute_script("window.dawscannerBoot.close()")
        self.driver.execute_script(
            "document.getElementById('settingsBtn').disabled = true;"
            "window.dawscannerBoot.show(document.getElementById('settingsBtn'));"
        )
        self.driver.execute_script("window.dawscannerBoot.close()")
        active = self.driver.execute_script(
            """
            const element = document.activeElement;
            return {
              id: element.id || element.tagName,
              visible: element.getClientRects().length > 0,
              disabled: Boolean(element.disabled),
            };
            """
        )
        self.assertNotEqual(active["id"], "bootStart")
        self.assertTrue(active["visible"], active)
        self.assertFalse(active["disabled"], active)

    def test_800x600_footer_does_not_cover_the_last_card(self):
        state = self.driver.execute_script(
            """
            const screen = document.getElementById('bootScreen');
            const main = document.querySelector('.boot-main');
            const foot = document.querySelector('.boot-foot');
            const last = document.querySelector('.n-share');
            main.scrollTop = main.scrollHeight;
            const mainRect = main.getBoundingClientRect();
            const footRect = foot.getBoundingClientRect();
            const lastRect = last.getBoundingClientRect();
            return {
              viewport: [innerWidth, innerHeight],
              screenOverflow: getComputedStyle(screen).overflow,
              mainOverflow: getComputedStyle(main).overflowY,
              footPosition: getComputedStyle(foot).position,
              mainScroll: main.scrollHeight,
              mainClient: main.clientHeight,
              mainBottom: mainRect.bottom,
              footTop: footRect.top,
              lastBottom: lastRect.bottom,
            };
            """
        )
        self.assertEqual(state["viewport"], [800, 600])
        self.assertEqual(state["screenOverflow"], "hidden")
        self.assertEqual(state["mainOverflow"], "auto")
        self.assertEqual(state["footPosition"], "static")
        self.assertGreater(state["mainScroll"], state["mainClient"])
        self.assertLessEqual(state["lastBottom"], state["footTop"] + 1)
        self.assertLessEqual(state["lastBottom"], state["mainBottom"] + 1)

    def test_keyboard_can_scroll_the_details(self):
        main = self.driver.find_element(By.CSS_SELECTOR, ".boot-main")
        self.driver.execute_script("arguments[0].focus()", main)
        before = self.driver.execute_script("return arguments[0].scrollTop", main)
        main.send_keys(Keys.PAGE_DOWN)
        WebDriverWait(self.driver, 3).until(
            lambda driver: driver.execute_script("return arguments[0].scrollTop", main) > before
        )
        main.send_keys(Keys.TAB)
        self.wait_for_focus("bootStart")

    def test_escape_returns_focus_to_settings(self):
        self.driver.find_element(By.ID, "bootStart").send_keys(Keys.ESCAPE)
        WebDriverWait(self.driver, 3).until(
            EC.invisibility_of_element_located((By.ID, "bootScreen"))
        )
        self.wait_for_focus("settingsBtn")

    def test_replay_returns_focus_to_settings(self):
        self.driver.find_element(By.ID, "bootSkip").click()
        WebDriverWait(self.driver, 3).until(
            EC.invisibility_of_element_located((By.ID, "bootScreen"))
        )
        self.driver.execute_script("openSettings('appearance')")
        replay = WebDriverWait(self.driver, 3).until(
            EC.element_to_be_clickable((By.ID, "welcomeReplayBtn"))
        )
        replay.click()
        WebDriverWait(self.driver, 3).until(
            EC.visibility_of_element_located((By.ID, "bootScreen"))
        )
        self.assertTrue(
            self.driver.execute_script("return document.querySelector('.topbar').inert")
        )
        self.driver.find_element(By.ID, "bootSkip").click()
        self.wait_for_focus("settingsBtn")
        self.assertTrue(self.driver.find_element(By.ID, "settingsBtn").is_displayed())

    def test_sound_core_look_and_effect_levels_are_adjustable(self):
        self.driver.find_element(By.ID, "bootSkip").click()
        WebDriverWait(self.driver, 3).until(
            EC.invisibility_of_element_located((By.ID, "bootScreen"))
        )
        defaults = self.driver.execute_script(
            """
            return {
              theme: document.documentElement.dataset.theme,
              surface: document.documentElement.dataset.surface,
              effects: document.documentElement.dataset.effects,
              current: window.DAWScannerThemes.current().id,
              chosenSurface: window.DAWScannerThemes.surface(),
              surfaces: window.DAWScannerThemes.SURFACES.map((item) => item.id),
            };
            """
        )
        self.assertEqual(defaults["theme"], "soundcore")
        self.assertEqual(defaults["surface"], "core")
        self.assertEqual(defaults["current"], "soundcore")
        self.assertEqual(defaults["chosenSurface"], "core")
        self.assertIn("core", defaults["surfaces"])
        preferred = self.driver.execute_script(
            "return matchMedia('(prefers-reduced-motion: reduce)').matches ? 'reduced' : 'full'"
        )
        self.assertEqual(defaults["effects"], preferred)

        self.driver.execute_script("openSettings('appearance')")
        select = Select(
            WebDriverWait(self.driver, 3).until(
                EC.visibility_of_element_located((By.ID, "effectsInput"))
            )
        )
        self.assertEqual(
            select.first_selected_option.get_attribute("value"), preferred
        )

        # Kies eerst Full: op een machine met Reduce Motion staat de beginstand
        # al op Reduced en dan zou de volgende keuze geen change-event geven.
        select.select_by_value("full")
        WebDriverWait(self.driver, 3).until(
            lambda driver: driver.execute_script(
                "return document.documentElement.dataset.effects"
            )
            == "full"
        )
        if preferred == "full":
            self.assertEqual(
                self.driver.execute_script(
                    "return getComputedStyle(document.querySelector('.boot-wires path')).animationName"
                ),
                "bootFlow",
            )

        select.select_by_value("reduced")
        WebDriverWait(self.driver, 3).until(
            lambda driver: driver.execute_script(
                "return document.documentElement.dataset.effects"
            )
            == "reduced"
        )
        reduced = self.driver.execute_script(
            """
            const style = getComputedStyle(document.querySelector('.topbar'));
            const music = document.querySelector('.music-playerbar');
            const scrim = document.querySelector('.scrim');
            const wire = document.querySelector('.boot-wires path');
            return {
              filter: style.backdropFilter,
              musicFilter: music ? getComputedStyle(music).backdropFilter : '',
              scrimFilter: scrim ? getComputedStyle(scrim).backdropFilter : '',
              wireAnimation: wire ? getComputedStyle(wire).animationName : '',
              stored: localStorage.getItem('dawscanner.effects'),
            };
            """
        )
        self.assertEqual(reduced["filter"], "none")
        self.assertEqual(reduced["musicFilter"], "none")
        self.assertEqual(reduced["scrimFilter"], "none")
        self.assertEqual(reduced["wireAnimation"], "none")
        self.assertEqual(reduced["stored"], "reduced")

        select.select_by_value("off")
        WebDriverWait(self.driver, 3).until(
            lambda driver: driver.execute_script(
                "return document.documentElement.dataset.effects"
            )
            == "off"
        )
        flat = self.driver.execute_script(
            """
            const style = getComputedStyle(document.body);
            const bar = getComputedStyle(document.querySelector('.topbar'));
            document.getElementById('scanbar').classList.add('indeterminate');
            const scan = document.querySelector('.scan-track i');
            return {
              image: style.backgroundImage,
              filter: bar.backdropFilter,
              scanAnimation: scan ? getComputedStyle(scan).animationName : '',
              brandShadow: getComputedStyle(document.querySelector('.brand-mark')).boxShadow,
            };
            """
        )
        self.assertEqual(flat["image"], "none")
        self.assertEqual(flat["filter"], "none")
        self.assertNotEqual(flat["scanAnimation"], "none")
        self.assertEqual(flat["brandShadow"], "none")

        select.select_by_value("full")
        WebDriverWait(self.driver, 3).until(
            lambda driver: driver.execute_script(
                "return document.documentElement.dataset.effects"
            )
            == "full"
        )
        self.assertNotEqual(
            self.driver.execute_script(
                "return getComputedStyle(document.querySelector('.topbar')).backdropFilter"
            ),
            "none",
        )

        select.select_by_value("off")
        WebDriverWait(self.driver, 3).until(
            lambda driver: driver.execute_script(
                "return document.documentElement.dataset.effects"
            )
            == "off"
        )
        self.driver.refresh()
        WebDriverWait(self.driver, 8).until(
            lambda driver: driver.execute_script(
                "return document.documentElement.dataset.effects"
            )
            == "off"
        )
        self.assertEqual(
            self.driver.execute_script("return document.documentElement.dataset.effects"),
            "off",
        )

    def test_an_existing_theme_and_surface_are_not_overwritten(self):
        self.driver.find_element(By.ID, "bootSkip").click()
        WebDriverWait(self.driver, 3).until(
            EC.invisibility_of_element_located((By.ID, "bootScreen"))
        )
        self.driver.execute_script(
            """
            const themes = window.DAWScannerThemes;
            themes.apply(themes.BUILTIN.find((theme) => theme.id === 'middernacht'));
            themes.setSurface('vlak');
            """
        )
        self.driver.refresh()
        WebDriverWait(self.driver, 8).until(
            lambda driver: driver.execute_script(
                "return document.documentElement.dataset.theme"
            )
            == "middernacht"
        )
        chosen = self.driver.execute_script(
            """
            return {
              theme: document.documentElement.dataset.theme,
              surface: document.documentElement.dataset.surface,
            };
            """
        )
        self.assertEqual(chosen, {"theme": "middernacht", "surface": "vlak"})


if __name__ == "__main__":
    unittest.main()
