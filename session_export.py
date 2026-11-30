"""Een Reaper-sessie bouwen uit de sporen van de engine.

``engine.cli --stems`` schrijft per mixer-insert een natte en een droge FLAC
plus ``stems.json`` met tempo, fader, pan en de effectketen. Dit bestand zet
dat manifest om in een ``.rpp``: één bestand dat je in Reaper opent met alle
sporen op hun plek, op het juiste tempo en met de faders en pan uit het
project.

Er wordt niets aan de audio veranderd en niets verplaatst: de sporen blijven
in de map staan en het ``.rpp`` verwijst ernaar. Reaper leest zowel wav als
flac, dus de bestanden kunnen blijven zoals de engine ze schreef.
"""

from __future__ import annotations

import json
import os

MANIFEST = "stems.json"


def _quote(text: str) -> str:
    return str(text or "").replace("\\", "\\\\").replace('"', "'")


def _number(value, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def build_rpp(manifest: dict, folder: str) -> str:
    """De inhoud van een .rpp voor dit manifest; paden wijzen naar ``folder``."""
    tempo = _number(manifest.get("tempo"), 120.0) or 120.0
    lines = ['<REAPER_PROJECT 0.1 "DAWScanner" 0', f"  TEMPO {tempo:g} 4 4"]
    for track in manifest.get("tracks") or []:
        name = track.get("name") or os.path.basename(str(track.get("file") or "Track"))
        volume = _number(track.get("volume_db"))
        pan = max(-1.0, min(1.0, _number(track.get("pan"))))
        length = max(0.0, _number(track.get("length")))
        path = os.path.join(folder, str(track.get("file") or ""))
        lines.append("  <TRACK")
        lines.append(f'    NAME "{_quote(name)}"')
        lines.append(f"    VOLPAN {volume:.2f} {pan:.3f} -1 -1 1")
        if track.get("mute"):
            lines.append("    MUTESOLO 1 0 0")
        lines.append("    <ITEM")
        lines.append("      POSITION 0")
        lines.append(f"      LENGTH {length:.6f}")
        lines.append("      <SOURCE WAVE")
        lines.append(f'        FILE "{_quote(path)}"')
        lines.append("      >")
        lines.append("    >")
        lines.append("  >")
    lines.append(">")
    return "\n".join(lines) + "\n"


def read_manifest(folder: str) -> dict | None:
    path = os.path.join(folder, MANIFEST)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_session(stems_folder: str) -> dict:
    """Schrijf ``session.rpp`` naast de sporen en geef terug wat erin staat."""
    manifest = read_manifest(stems_folder)
    if manifest is None:
        raise ValueError("no stems.json in this folder yet — render the stems first")
    tracks = manifest.get("tracks") or []
    if not tracks:
        raise ValueError("the stems manifest has no tracks")
    out = os.path.join(stems_folder, "session.rpp")
    temp = out + ".part"
    with open(temp, "w", encoding="utf-8") as handle:
        handle.write(build_rpp(manifest, stems_folder))
    os.replace(temp, out)
    return {"path": out, "tracks": len(tracks), "tempo": manifest.get("tempo"),
            "duration": manifest.get("duration")}
