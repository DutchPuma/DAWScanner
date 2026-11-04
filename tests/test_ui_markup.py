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


if __name__ == "__main__":
    unittest.main()
