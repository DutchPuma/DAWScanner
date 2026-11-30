"""De knowledge graph mag niet liegen: hij moet bij de code passen.

Deze test bouwt de graph opnieuw in een tijdelijke map en vergelijkt hem met de
versie die in de repo staat. Wijkt er iets af, dan is `graph.json` (of
`KNOWLEDGE_GRAPH.md`) verouderd en faalt de test met de vraag om hem te
verversen.

Dat is strenger dan naar mtimes kijken: een verse checkout zet alle tijden op
nu, en een bestand aanraken verandert de code niet. Een inhoudsvergelijking
faalt precies wanneer de graph de code niet meer beschrijft — ook als iemand
hem met de hand heeft aangepast.

Verversen: ``python3 knowledge-graph/scan_graph.py``
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GRAPH_DIR = os.path.join(ROOT, "knowledge-graph")
GRAPH_TOOL = os.path.join(GRAPH_DIR, "scan_graph.py")
COMMITTED_JSON = os.path.join(GRAPH_DIR, "graph.json")
COMMITTED_MD = os.path.join(GRAPH_DIR, "KNOWLEDGE_GRAPH.md")

# Velden die per run verschillen en dus niet meetellen in de vergelijking.
VOLATILE_META = ("generated_at", "python")


def read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def read_text(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def strip_volatile(graph):
    graph = json.loads(json.dumps(graph))
    meta = graph.get("meta", {})
    for key in VOLATILE_META:
        meta.pop(key, None)
    return graph


def strip_timestamp(markdown):
    """De regel met de generatiedatum telt niet mee."""
    return "\n".join(
        line for line in markdown.splitlines()
        if not line.startswith("> Automatisch gegenereerd")
    )


def differences(current, fresh):
    """Korte, leesbare samenvatting van wat er afwijkt."""
    old_nodes = {node["id"] for node in current.get("nodes", [])}
    new_nodes = {node["id"] for node in fresh.get("nodes", [])}
    old_edges = {(edge["source"], edge["target"], edge["kind"])
                 for edge in current.get("edges", [])}
    new_edges = {(edge["source"], edge["target"], edge["kind"])
                 for edge in fresh.get("edges", [])}
    lines = []
    for label, items in (
        ("nieuw in de code", sorted(new_nodes - old_nodes)),
        ("weg uit de code", sorted(old_nodes - new_nodes)),
    ):
        if items:
            lines.append("%s: %s%s" % (label, ", ".join(items[:8]),
                                       " (+%d)" % (len(items) - 8) if len(items) > 8 else ""))
    for label, items in (
        ("nieuwe randen", sorted(new_edges - old_edges)),
        ("verdwenen randen", sorted(old_edges - new_edges)),
    ):
        if items:
            shown = ", ".join("%s -> %s (%s)" % item for item in items[:5])
            lines.append("%s: %s%s" % (label, shown,
                                       " (+%d)" % (len(items) - 5) if len(items) > 5 else ""))
    if not lines:
        lines.append("de cijfers verschillen, maar geen knoop of rand: "
                     "waarschijnlijk een docstring, regelnummer of telling")
    return lines


class KnowledgeGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(GRAPH_TOOL):
            raise unittest.SkipTest("knowledge-graph/scan_graph.py ontbreekt")
        cls._tmp = tempfile.TemporaryDirectory()
        command = [sys.executable, GRAPH_TOOL, "--root", ROOT, "--out", cls._tmp.name, "--quiet"]
        result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=300)
        cls.build_output = result.stdout.decode("utf-8", "replace")
        cls.build_ok = result.returncode == 0

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_scanner_runs(self):
        self.assertTrue(self.build_ok, "scan_graph.py faalde:\n%s" % self.build_output)

    def test_graph_json_is_current(self):
        """graph.json moet exact zijn wat de scanner nu zou maken."""
        self.assertTrue(self.build_ok, "scan_graph.py faalde:\n%s" % self.build_output)
        if not os.path.exists(COMMITTED_JSON):
            self.fail("knowledge-graph/graph.json ontbreekt; draai "
                      "`python3 knowledge-graph/scan_graph.py` en commit het resultaat.")
        fresh = strip_volatile(read_json(os.path.join(self._tmp.name, "graph.json")))
        current = strip_volatile(read_json(COMMITTED_JSON))
        if current == fresh:
            return
        self.fail(
            "De knowledge graph is verouderd; hij beschrijft de code niet meer.\n"
            "Draai `python3 knowledge-graph/scan_graph.py` (of de Refresh-knop) en commit "
            "graph.json + KNOWLEDGE_GRAPH.md.\n\nWat er afwijkt:\n  "
            + "\n  ".join(differences(current, fresh))
        )

    def test_markdown_is_current(self):
        """KNOWLEDGE_GRAPH.md moet bij dezelfde code horen als graph.json."""
        self.assertTrue(self.build_ok, "scan_graph.py faalde:\n%s" % self.build_output)
        if not os.path.exists(COMMITTED_MD):
            self.fail("knowledge-graph/KNOWLEDGE_GRAPH.md ontbreekt; draai "
                      "`python3 knowledge-graph/scan_graph.py`.")
        fresh = strip_timestamp(read_text(os.path.join(self._tmp.name, "KNOWLEDGE_GRAPH.md")))
        current = strip_timestamp(read_text(COMMITTED_MD))
        if current == fresh:
            return
        fresh_lines = fresh.splitlines()
        current_lines = current.splitlines()
        first = next((index for index, (a, b) in enumerate(zip(current_lines, fresh_lines))
                      if a != b), min(len(current_lines), len(fresh_lines)))
        self.fail(
            "KNOWLEDGE_GRAPH.md is verouderd; draai `python3 knowledge-graph/scan_graph.py`.\n"
            "Eerste verschil op regel %d:\n  in de repo: %s\n  nu:         %s"
            % (first + 1,
               current_lines[first] if first < len(current_lines) else "(einde)",
               fresh_lines[first] if first < len(fresh_lines) else "(einde)")
        )

    def test_decisions_point_at_existing_files(self):
        """Een beslissing die een verdwenen module noemt, maakt de graph onwaar."""
        data = read_json(os.path.join(GRAPH_DIR, "decisions.json"))
        decisions = data.get("decisions", []) if isinstance(data, dict) else data
        missing = []
        for decision in decisions:
            for module in decision.get("modules", []):
                if not os.path.exists(os.path.join(ROOT, module)):
                    missing.append("%s -> %s" % (decision.get("id", "?"), module))
        self.assertEqual(missing, [], "decisions.json noemt bestanden die niet bestaan: "
                                      + ", ".join(missing))

    def test_architecture_points_at_existing_files(self):
        """Hetzelfde voor de processen in architecture.json."""
        data = read_json(os.path.join(GRAPH_DIR, "architecture.json"))
        missing = []
        for process in data.get("processes", []):
            for module in process.get("modules", []):
                if not os.path.exists(os.path.join(ROOT, module)):
                    missing.append("%s -> %s" % (process.get("id", "?"), module))
        self.assertEqual(missing, [], "architecture.json noemt bestanden die niet bestaan: "
                                      + ", ".join(missing))


if __name__ == "__main__":
    unittest.main()
