import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def read(name: str) -> str:
    with open(os.path.join(WEB, name), encoding="utf-8") as handle:
        return handle.read()


class MarkupTests(unittest.TestCase):
    """De pagina zoekt elementen op met $("id") en getElementById("id").

    Staat zo'n id nergens, dan is het resultaat null en valt de fout pas op
    wanneer iemand die pagina opent — vaak in een klikhandler die dan stil
    niets doet. Deze test vangt dat bij het draaien van de suite.
    """

    def setUp(self):
        self.html = read("index.html")
        names = sorted(name for name in os.listdir(WEB) if name.endswith(".js"))
        self.scripts = "\n".join(read(name) for name in names)

    def defined_ids(self) -> set[str]:
        ids = set(re.findall(r'\bid="([A-Za-z][A-Za-z0-9_-]*)"', self.html))
        # Een element dat de code zelf maakt, krijgt zijn id via `.id = "…"`.
        pattern = r'\bid="([A-Za-z][A-Za-z0-9_-]*)"|\.id\s*=\s*"([A-Za-z][A-Za-z0-9_-]*)"'
        for found in re.findall(pattern, self.scripts):
            ids.add(found[0] or found[1])
        return ids

    def referenced_ids(self) -> set[str]:
        refs = set(re.findall(r'\$\("([A-Za-z][A-Za-z0-9_-]*)"\)', self.scripts))
        refs |= set(re.findall(r'getElementById\("([A-Za-z][A-Za-z0-9_-]*)"\)', self.scripts))
        return refs

    def test_every_id_the_scripts_look_up_exists(self):
        missing = sorted(self.referenced_ids() - self.defined_ids())
        self.assertEqual(missing, [], f"the scripts look up ids no page has: {missing}")

    def test_the_dutch_dictionary_is_loaded_before_the_app(self):
        self.assertLess(self.html.index("nl.js"), self.html.index("app.js"))

    def test_the_welcome_screen_has_its_controls_and_starts_before_the_app(self):
        for name in ("bootScreen", "bootStart", "bootSkip", "welcomeReplayBtn"):
            self.assertIn(f'id="{name}"', self.html)
        self.assertLess(self.html.index("boot.js"), self.html.index("app.js"))

    def test_boot_layout_contract_stays_locked(self):
        """De footer mag niet over de kaarten vallen en het scherm scrolt niet."""
        css = read("style.css")
        start = css.index("/* ---------------------------------------------------------------- startscherm")
        block = css[start:]
        main = re.search(r"\.boot-main\s*\{(.*?)\}", block, re.S)
        foot = re.search(r"\.boot-foot\s*\{(.*?)\}", block, re.S)
        screen = re.search(r"\.boot-screen\s*\{(.*?)\}", block, re.S)
        self.assertIsNotNone(main)
        self.assertIsNotNone(foot)
        self.assertIsNotNone(screen)
        self.assertIn("overflow: hidden", main.group(1))
        self.assertNotIn("overflow-y: auto", main.group(1))
        self.assertIn("overflow: hidden", screen.group(1))
        self.assertIn("position: static", foot.group(1))
        self.assertNotIn("position: fixed", foot.group(1))
        self.assertNotIn("118px", block)
        self.assertNotIn("--boot-line", block)
        mobile_start = block.index("@media (max-width: 620px)")
        brace = block.index("{", mobile_start)
        depth = 0
        mobile_end = len(block)
        for index in range(brace, len(block)):
            if block[index] == "{":
                depth += 1
            elif block[index] == "}":
                depth -= 1
                if depth == 0:
                    mobile_end = index + 1
                    break
        mobile = block[mobile_start:mobile_end]
        self.assertEqual(len(re.findall(r"\.boot-foot\s*\{", mobile)), 1)
        self.assertIn('class="boot-main" tabindex="0"', self.html)

    def test_the_hud_panels_name_their_final_destinations(self):
        """De vier panelen zijn losse knoppen, elk met hun eigen pagina."""
        for target in ("all", "releases", "review", "albums"):
            self.assertIn(f'data-boot-target="{target}"', self.html)
        for label in ("Library", "Release agenda", "Review", "Album"):
            self.assertIn(f'<span class="boot-panel-head">{label}', self.html)
        self.assertEqual(self.html.count('class="boot-panel '), 4)
        for hook in ("bootDate", "bootTime", "boot-wires"):
            self.assertIn(hook, self.html)
        self.assertIn('data-boot-value="projects"', self.html)
        self.assertIn('data-boot-dial="indexed"', self.html)
        self.assertIn("data-boot-agenda", self.html)
        self.assertIn('data-boot-value="agenda-next"', self.html)
        self.assertIn("data-boot-grades", self.html)
        self.assertIn("data-boot-albums", self.html)
        self.assertIn('<span class="boot-disc-mark">DS</span>', self.html)
        self.assertIn('id="bootTitle"', self.html)
        self.assertIn(">Guided tour</button>", self.html)
        self.assertIn("focusableControls", read("boot.js"))
        boot = read("boot.js")
        for hook in ("/api/projects", "/api/state", "/api/release/agenda", "/api/albums", "/api/labels"):
            self.assertIn(hook, boot)
        for builder in ("renderAgenda", "renderReview", "renderAlbum"):
            self.assertIn(builder, boot)
        self.assertIn("stopHud", boot)

    def test_the_hud_bends_towards_the_ring(self):
        """Panelen buigen in 3D naar het logo; er hangt geen glasplaat onder."""
        css = read("style.css")
        start = css.index("/* ---------------------------------------------------------------- startscherm")
        block = css[start:]
        stage = re.search(r"\.boot-stage\s*\{(.*?)\}", block, re.S)
        self.assertIsNotNone(stage)
        self.assertIn("perspective: 1600px", stage.group(1))
        self.assertIn("aspect-ratio: 1400 / 620", stage.group(1))
        # De breedte is ook aan de hoogte gebonden zodat het HUD op lage
        # vensters krimpt in plaats van te scrollen.
        self.assertIn("width: min(92vw, 1400px, 120vh)", stage.group(1))
        self.assertIn("rotateY(14deg)", block)
        self.assertIn("rotateY(-14deg)", block)
        self.assertIn("transform-origin: right center", block)
        self.assertIn("transform-origin: left center", block)
        for anchor in ("left: 0; top: 3%", "left: 0; bottom: 3%", "right: 0; top: 3%", "right: 0; bottom: 3%"):
            self.assertIn(anchor, block)
        self.assertIn("--arc-x", block)
        self.assertIn('class="boot-arcs"', self.html)
        self.assertIn("arcSpan", read("boot.js"))
        self.assertLess(self.html.index('class="boot-panel boot-panel-album"'), self.html.index('class="boot-foot"'))
        # Het glasplaatje onder de HUD is weg, met de spiegel die erop lag.
        for gone in ("boot-platform", "boot-podium", "boot-reflection"):
            self.assertNotIn(gone, self.html)
            self.assertNotIn(gone, block)
        boot = read("boot.js")
        self.assertNotIn("buildReflection", boot)
        self.assertNotIn("boot-mirror", boot)

    def test_boot_motion_and_focus_contract(self):
        css = read("style.css")
        start = css.index("/* ---------------------------------------------------------------- startscherm")
        block = css[start:]
        wave = re.search(r"@keyframes\s+bootWave\s*\{(.*?)\}", block, re.S)
        self.assertIsNotNone(wave)
        self.assertIn("transform", wave.group(1))
        self.assertIn("scaleY", wave.group(1))
        self.assertNotIn("height", wave.group(1))
        boot = read("boot.js")
        self.assertIn("setBackgroundInert", boot)
        self.assertIn("focusAnyVisibleControl", boot)
        self.assertIn("clearTimeout(focusTimer)", boot)


if __name__ == "__main__":
    unittest.main()
