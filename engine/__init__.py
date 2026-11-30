"""Render-engine van DAWScanner: speelt een FLP offline af met mixer, effecten en VST3.

Overgenomen uit het losse project flp_player (zonder de PySide-interface). De
engine heeft numpy, pyflp, pedalboard en soundfile nodig; DAWScanner zelf niet.
Daarom wordt dit pakket alleen in het renderproces geïmporteerd
(``engine.cli``), nooit in de server: een plugin die crasht neemt zo alleen dat
proces mee.
"""

__version__ = "0.1.0"
