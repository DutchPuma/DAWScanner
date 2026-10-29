"""Lees metadata uit een Logic Pro-project zonder Logic te openen.

Een modern Logic-project is een bundel: een map die eindigt op ``.logicx`` met
daarin ``Resources/ProjectInformation.plist`` en per alternatief een
``ProjectData``. Het binaire ``ProjectData`` bestaat uit chunks; de tempo-map
is een ``EvSq`` met events van 32 bytes die met ``0x60`` beginnen, met de BPM
als geheel getal × 10000 op +16.

De rest van Logic's formaat (sporen, plugins, regio's) laten we met rust: dit
leest alleen wat de app nodig heeft om een project te kunnen tonen en de
render ernaast af te spelen.
"""

from __future__ import annotations

import os
import plistlib

MAX_PROJECT_DATA = 64 * 1024 * 1024

# Waar Logic zijn projectinformatie bewaart, in volgorde van belangrijkheid.
PLIST_PATHS = (
    ("Resources", "ProjectInformation.plist"),
    ("Alternatives", "000", "MetaData.plist"),
    ("MetaData.plist",),
)
PROJECT_DATA_PATHS = (
    ("Alternatives", "000", "ProjectData"),
    ("ProjectData",),
)

TITLE_KEYS = ("title", "songtitle", "song title", "projectname", "project name", "name")
AUTHOR_KEYS = ("artist", "artistname", "artist name", "composer", "composername",
               "composer name", "author", "songwriter")
GENRE_KEYS = ("genre", "style")
TEMPO_KEYS = ("tempo", "bpm")


def _first_existing(bundle: str, parts: tuple[str, ...]) -> str | None:
    path = os.path.join(bundle, *parts)
    return path if os.path.isfile(path) else None


def _walk_plist(value, out: dict[str, object]) -> None:
    """Verzamel sleutel → waarde, ook uit geneste woordenboeken."""
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                out.setdefault(key.casefold(), item)
            _walk_plist(item, out)
    elif isinstance(value, list):
        for item in value:
            _walk_plist(item, out)


def _plist_values(path: str) -> dict[str, object]:
    try:
        with open(path, "rb") as fh:
            data = plistlib.load(fh)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return {}
    values: dict[str, object] = {}
    _walk_plist(data, values)
    return values


def _text(values: dict[str, object], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = values.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (int, float)) and key in TEMPO_KEYS:
            return str(value)
    return None


def _number(values: dict[str, object], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = values.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value.replace(",", "."))
            except ValueError:
                continue
    return None


def _chunks(data: bytes):
    """Loop de chunks van ProjectData langs; stop zodra de lengtes kloppen noch."""
    pos = 0x18
    while pos + 36 <= len(data):
        length = int.from_bytes(data[pos + 28:pos + 36], "little")
        if length < 0 or pos + 36 + length > len(data):
            return
        tag = data[pos:pos + 4][::-1].decode("latin1", "replace")
        yield tag, data[pos + 36:pos + 36 + length]
        pos += 36 + length


def tempo_from_projectdata(data: bytes) -> float | None:
    """BPM uit de tempo-map van een ProjectData-bestand."""
    for tag, payload in _chunks(data):
        if tag != "EvSq":
            continue
        for offset in range(0, len(payload) - 32 + 1, 32):
            if payload[offset] != 0x60:
                continue
            value = int.from_bytes(payload[offset + 16:offset + 20], "little") / 10000
            if 20 <= value <= 1000:
                return round(value, 3)
    return None


def read_logic_project(path: str, is_bundle: bool) -> dict:
    """Titel, auteur, genre en tempo van een Logic-project (of None)."""
    meta: dict[str, object] = {
        "title": None, "author": None, "genre": None, "tempo": None, "error": None,
    }
    if not is_bundle:
        # Een los .logic-bestand heeft geen leesbare metadata; de app gebruikt
        # de bestandsnaam als titel en toont de render ernaast.
        return meta

    values: dict[str, object] = {}
    for parts in PLIST_PATHS:
        full = _first_existing(path, parts)
        if full is None:
            continue
        values.update(_plist_values(full))

    meta["title"] = _text(values, TITLE_KEYS)
    meta["author"] = _text(values, AUTHOR_KEYS)
    meta["genre"] = _text(values, GENRE_KEYS)
    tempo = _number(values, TEMPO_KEYS)
    if tempo is not None and 20 <= tempo <= 1000:
        meta["tempo"] = round(tempo, 3)

    project_data = None
    for parts in PROJECT_DATA_PATHS:
        project_data = _first_existing(path, parts)
        if project_data:
            break
    if project_data:
        try:
            if meta["tempo"] is None:
                with open(project_data, "rb") as fh:
                    raw = fh.read(MAX_PROJECT_DATA)
                meta["tempo"] = tempo_from_projectdata(raw)
        except OSError as exc:
            meta["error"] = f"ProjectData onleesbaar: {exc.strerror or exc}"
    return meta
