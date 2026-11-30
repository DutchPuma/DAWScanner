"""Lees metadata uit een Logic Pro-project zonder Logic te openen.

Een modern Logic-project is een bundel: een map die eindigt op ``.logicx`` met
daarin ``Resources/ProjectInformation.plist`` en per alternatief een
``ProjectData``. Het binaire ``ProjectData`` bestaat uit chunks; de tempo-map
is een ``EvSq`` met events van 32 bytes die met ``0x60`` beginnen, met de BPM
als geheel getal × 10000 op +16.

Uit ``Alternatives/000/MetaData.plist`` komen verder toonsoort, maatsoort,
aantal sporen, samplerate en de lijst gebruikte audiobestanden; uit
``Resources/ProjectInformation.plist`` de Logic-versie. De rest van het binaire
formaat (spoornamen, regio-posities, pluginstate) is maar deels ontcijferd en
laten we met rust: liever niets tonen dan een gok.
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
TEMPO_KEYS = ("beatsperminute", "tempo", "bpm")
AUDIO_LIST_KEYS = ("audiofiles", "quicksamplerfiles", "playbackfiles")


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


def _int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def song_key(values: dict[str, object]) -> str | None:
    """"C major" / "A minor" uit SongKey en SongGenderKey."""
    key = values.get("songkey")
    if not isinstance(key, str) or not key.strip():
        return None
    gender = values.get("songgenderkey")
    mode = gender.strip().lower() if isinstance(gender, str) and gender.strip() else ""
    return f"{key.strip()} {mode}".strip()


def time_signature(values: dict[str, object]) -> str | None:
    top = _int(values.get("songsignaturenumerator"))
    bottom = _int(values.get("songsignaturedenominator"))
    if top and bottom and 0 < top <= 64 and bottom in (1, 2, 4, 8, 16, 32):
        return f"{top}/{bottom}"
    return None


def resolve_audio_file(entry: str, bundle: str) -> str:
    """Zoek een audiobestand uit MetaData.plist op; anders het pad zoals het er staat.

    Logic schrijft paden relatief aan de bundel ("Media/…"), relatief aan de
    projectmap ("Audio Files/…") of absoluut. Niet gevonden: het oorspronkelijke
    pad blijft staan, zodat de indexer het via je samplebibliotheken of een
    koppeling alsnog kan vinden.
    """
    raw = entry.strip()
    if not raw:
        return raw
    if os.path.isabs(raw) and os.path.isfile(raw):
        return raw
    parent = os.path.dirname(os.path.abspath(bundle))
    name = os.path.basename(raw.replace("\\", "/"))
    for candidate in (
        os.path.join(bundle, raw),
        os.path.join(parent, raw),
        os.path.join(bundle, "Media", "Audio Files", name),
        os.path.join(bundle, "Media", name),
        os.path.join(parent, "Audio Files", name),
    ):
        if os.path.isfile(candidate):
            return os.path.normpath(candidate)
    return raw


def audio_files(values: dict[str, object], bundle: str) -> list[str]:
    seen: set[str] = set()
    found: list[str] = []
    for key in AUDIO_LIST_KEYS:
        items = values.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, str) or not item.strip():
                continue
            resolved = resolve_audio_file(item, bundle)
            if resolved.casefold() in seen:
                continue
            seen.add(resolved.casefold())
            found.append(resolved)
    return found


def read_logic_project(path: str, is_bundle: bool) -> dict:
    """Wat DAWScanner van een Logic-project laat zien (onbekende velden blijven None)."""
    meta: dict[str, object] = {
        "title": None, "author": None, "genre": None, "tempo": None, "error": None,
        "key": None, "time_signature": None, "tracks": None, "sample_rate": None,
        "logic_version": None, "audio_files": [], "unused_audio": 0,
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

    meta["key"] = song_key(values)
    meta["time_signature"] = time_signature(values)
    tracks = _int(values.get("numberoftracks"))
    meta["tracks"] = tracks if tracks is not None and 0 <= tracks <= 10000 else None
    rate = _int(values.get("samplerate"))
    meta["sample_rate"] = rate if rate and 8000 <= rate <= 768000 else None
    version = values.get("lastsavedfrom")
    if isinstance(version, str) and version.strip():
        meta["logic_version"] = version.strip()[:40]
    meta["audio_files"] = audio_files(values, path)
    unused = values.get("unusedaudiofiles")
    meta["unused_audio"] = len(unused) if isinstance(unused, list) else 0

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
            meta["error"] = f"ProjectData unreadable: {exc.strerror or exc}"
    return meta
