"""Trage of hangende plugins overslaan in plaats van de hele render te laten vastlopen.

Een effectketen ging altijd in één keer over het hele nummer. Hing één plugin
(Auto-Tune Pro deed dat in 13 van de 19 vastgelopen renders), dan wachtte de
render tot de time-out en kwam er niets uit. Nu gaat elke externe plugin
(VST3/AU) apart en in stukken:

* het eerste stuk loopt in een eigen thread met een tijdslimiet: blijft de
  plugin hangen (een licentievenster, iLok), dan gaat het geluid er droog
  doorheen en rendert de rest gewoon verder;
* na een paar stukken weet DAWScanner hoe snel de plugin is; zou hij het hele
  nummer langer dan ``PLUGIN_BUDGET`` seconden bezig houden, dan wordt hij
  overgeslagen;
* wat overgeslagen is, komt in de waarschuwingen van de render en wordt
  onthouden (``DAWSCANNER_SLOW_PLUGINS``), zodat de volgende render hem meteen
  overslaat in plaats van opnieuw te wachten.

Ingebouwde effecten (EQ, compressor van pedalboard) zijn snel en gaan zoals
altijd in één keer.
"""

from __future__ import annotations

import json
import os
import threading
import time

CHUNK_SECONDS = 2.0
FIRST_TIMEOUT = 25.0     # seconden voor het eerste stuk (laden, licentie, init)
PLUGIN_BUDGET = 90.0     # seconden die één plugin over het hele nummer mag doen
EXTERNAL_TYPES = ("VST3Plugin", "AudioUnitPlugin", "ExternalPlugin", "_VST3Plugin", "_AudioUnitPlugin")

SKIPPED: list[dict] = []
_slow: set[str] | None = None


def _memory_path() -> str:
    return os.environ.get("DAWSCANNER_SLOW_PLUGINS", "")


def _known_slow() -> set[str]:
    global _slow
    if _slow is None:
        _slow = set()
        path = _memory_path()
        if path and os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as handle:
                    _slow = {str(name).casefold() for name in json.load(handle) or []}
            except (OSError, ValueError):
                _slow = set()
    return _slow


def _remember(name: str) -> None:
    slow = _known_slow()
    slow.add(name.casefold())
    path = _memory_path()
    if not path:
        return
    try:
        temp = f"{path}.part"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(sorted(slow), handle)
        os.replace(temp, path)
    except OSError:
        pass


def is_external(plugin) -> bool:
    return type(plugin).__name__ in EXTERNAL_TYPES


def plugin_name(plugin) -> str:
    return str(getattr(plugin, "name", "") or type(plugin).__name__)


def _skip(name: str, reason: str, remember: bool = True) -> None:
    SKIPPED.append({"name": name, "reason": reason})
    if remember:
        _remember(name)


def run_board(board, audio, sample_rate: int, reset: bool = True):
    """Zoals ``board(audio, sample_rate, reset=reset)``, maar met de bewaking per externe plugin."""
    try:
        plugins = list(board)
    except TypeError:
        return board(audio, sample_rate, reset=reset)
    if not any(is_external(plugin) or type(plugin).__name__ == "Pedalboard" for plugin in plugins):
        return board(audio, sample_rate, reset=reset)
    data = audio
    for plugin in plugins:
        if is_external(plugin):
            data = run_guarded(plugin, data, sample_rate)
        elif type(plugin).__name__ == "Pedalboard":
            data = run_board(plugin, data, sample_rate, reset=reset)  # een keten in de keten
        else:
            data = plugin(data, sample_rate, reset=reset)
    return data


def run_guarded(plugin, audio, sample_rate: int):
    """Eén externe plugin in stukken; bij hangen of te traag: het geluid droog door."""
    import numpy as np

    name = plugin_name(plugin)
    if name.casefold() in _known_slow():
        _skip(name, "earlier", remember=False)
        return audio
    total = audio.shape[-1]
    chunk = max(1, int(CHUNK_SECONDS * sample_rate))
    started = time.monotonic()

    first = audio[..., :chunk]
    box: dict = {}

    def work() -> None:
        try:
            box["out"] = plugin(first, sample_rate, reset=True)
        except Exception as exc:  # noqa: BLE001 - een kapotte plugin mag de render niet stoppen
            box["error"] = exc

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(FIRST_TIMEOUT)
    if thread.is_alive():
        _skip(name, "hang")
        return audio
    if "error" in box:
        _skip(name, "error", remember=False)
        return audio
    pieces = [np.asarray(box["out"], dtype=np.float32)]
    done = first.shape[-1]
    while done < total:
        piece = audio[..., done:done + chunk]
        try:
            pieces.append(np.asarray(plugin(piece, sample_rate, reset=False), dtype=np.float32))
        except Exception:  # noqa: BLE001
            _skip(name, "error", remember=False)
            return audio
        done += piece.shape[-1]
        elapsed = time.monotonic() - started
        if done >= 2 * chunk and elapsed / done * total > PLUGIN_BUDGET:
            _skip(name, "slow")
            return audio
    return np.concatenate(pieces, axis=-1)


def warnings() -> list[str]:
    """De overgeslagen plugins als zinnen voor het renderrapport (één per plugin)."""
    seen: dict[str, str] = {}
    for item in SKIPPED:
        seen.setdefault(item["name"], item["reason"])
    text = {
        "hang": "did not respond and was skipped; the render continued without it",
        "slow": "was too slow for this render and was skipped",
        "error": "gave an error and was skipped",
        "earlier": "was skipped (too slow or stuck in an earlier render)",
    }
    return [f"{name} {text.get(reason, 'was skipped')}." for name, reason in seen.items()]
