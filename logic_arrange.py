"""De tijdlijn van een Logic Pro-project: welke opname waar staat.

Logic's ``ProjectData`` is ongedocumenteerd. Wat hier gelezen wordt is
uitgezocht op echte projecten (Logic Pro X 10.7) en gecontroleerd tegen het
venster-screenshot dat Logic in de bundel bewaart:

* Het bestand bestaat uit chunks na een kop van 0x18 bytes. Elke chunk heeft
  een kop van 36 bytes: een omgekeerde tag van 4 tekens ("lFuA" = AuFl), 24
  bytes velden en een lengte (8 bytes, little-endian). In de velden staat op
  +6 de ID van het object en op +10 een volgnummer.
* ``AuFl`` is een audiobestand: ID in de kop, naam als UTF-16 (lengte op +8,
  tekst vanaf +10), daarna de map (134 bytes na de markering "LFUA") en het
  formaat (EVAW/FFIA) met 0x14 bytes verder de samplerate (u32) en op 0x18 het
  aantal kanalen.
* ``AuRg`` is een regio in een audiobestand: kop = bestand-ID + regionummer,
  inhoud: beginpunt in het bestand (+6, 6 bytes) en lengte (+22, 6 bytes),
  allebei in samples, en de naam (+0x4a lengte, +0x4c tekst).
* De tijdlijn staat in ``EvSq``-reeksen van 16-byte events. Een regio op de
  tijdlijn is drie events: type 0x24 met de positie in ticks (960 per kwart),
  een verwijzing met het spoornummer (+4) en markering 0x89, en een record met
  markering 0xbc dat regionummer (+8) en bestand-ID (+12) draagt.

* De verwijzing (eerste 4 bytes) wijst naar een kanaalstrook (``Envi``, kop
  ``c0 06``): naam als u16-lengte op 0x9e en tekst vanaf 0xa0, direct gevolgd
  op de eerstvolgende even plek door het nummer van het audiokanaal (Audio 1 = 1).
* ``AuCO`` met type 0x40 is audiokanaal N (+6, vanaf 0): fader als u32 op
  0x74 (/2^24, 90 = 0 dB, dB = 40·log10(v/90)) en pan op 0x59 (0–127, 64 =
  midden). Gecontroleerd: ronde dB-waarden en dubbels die links/rechts staan.

* ``AuCU`` met kop ``08 01`` is een insertslot op de mixerstrook met dezelfde
  index (+10 in de chunkkop) als de ``AuCO``: zie :func:`_plugin`.

Mutes, fades, sends en software-instrumenten (MIDI) zijn niet ontcijferd;
die laat deze module weg in plaats van te gokken.
"""

from __future__ import annotations

import math
import os

import logic_parse

PPQ = 960
CHUNK_START = 0x18
CHUNK_HEAD = 36
AUDIO_FORMATS = (b"EVAW", b"FFIA", b"CFIA", b"FFAC")  # WAVE, AIFF, AIFC, CAFF (omgekeerd)


def _chunks(data: bytes):
    pos = CHUNK_START
    while pos + CHUNK_HEAD <= len(data):
        length = int.from_bytes(data[pos + 28:pos + 36], "little")
        if pos + CHUNK_HEAD + length > len(data):
            return
        tag = data[pos:pos + 4][::-1].decode("latin1", "replace")
        yield tag, data[pos + 4:pos + 28], data[pos + CHUNK_HEAD:pos + CHUNK_HEAD + length]
        pos += CHUNK_HEAD + length


def _audio_file(payload: bytes) -> dict | None:
    if len(payload) < 12:
        return None
    count = int.from_bytes(payload[8:10], "little")
    end = 10 + 2 * count
    if count <= 0 or end > len(payload):
        return None
    name = payload[10:end].decode("utf-16-le", "replace").strip("\x00").strip()
    folder = ""
    marker = payload.find(b"LFUA", end - 1)
    if marker >= 0 and marker + 4 + 134 < len(payload):
        raw = payload[marker + 4 + 134:marker + 4 + 134 + 512]
        folder = raw.split(b"\x00", 1)[0].decode("utf-8", "replace").strip()
    rate = channels = None
    for fmt in AUDIO_FORMATS:
        at = payload.find(fmt)
        if at >= 0 and at + 0x18 <= len(payload):
            value = int.from_bytes(payload[at + 0x14:at + 0x18], "little")
            rate = value if 8000 <= value <= 768000 else None
            if at + 0x19 <= len(payload) and payload[at + 0x18] in (1, 2):
                channels = payload[at + 0x18]
            break
    return {"name": name, "folder": folder, "sample_rate": rate, "channels": channels}


def _region(payload: bytes) -> dict | None:
    if len(payload) < 0x4c:
        return None
    offset = int.from_bytes(payload[6:12], "little")
    length = int.from_bytes(payload[22:28], "little")
    count = int.from_bytes(payload[0x4a:0x4c], "little")
    name = payload[0x4c:0x4c + count].decode("utf-8", "replace") if 0 < count < 256 else ""
    if length <= 0:
        return None
    return {"offset": offset, "length": length, "name": name}


def _tempo(payload: bytes) -> float | None:
    for offset in range(0, len(payload) - 32 + 1, 16):
        if payload[offset] == 0x60:
            value = int.from_bytes(payload[offset + 16:offset + 20], "little") / 10000
            if 20 <= value <= 1000:
                return round(value, 3)
    return None


def _strip(payload: bytes) -> tuple[str, int] | None:
    """Naam en audiokanaal van een kanaalstrook in de mixer, of None."""
    if len(payload) < 0xA2 or payload[:2] != b"\xc0\x06":
        return None
    count = int.from_bytes(payload[0x9E:0xA0], "little")
    index_at = 0xA0 + count + (count & 1)  # naam opgevuld tot een even lengte
    if not 0 < count < 64 or index_at >= len(payload):
        return None
    raw = payload[0xA0:0xA0 + count]
    if not all(32 <= c < 127 or c >= 0x80 for c in raw):
        return None
    return raw.decode("utf-8", "replace").strip(), payload[index_at]


def _channel(payload: bytes) -> tuple[int, float | None, int] | None:
    """(kanaalnummer, fader in dB of None bij -oneindig, pan 0-127) van een audiokanaal."""
    if len(payload) < 0x78 or payload[4] != 0x40 or payload[0x3D:0x42] != b"Audio":
        return None
    number = int.from_bytes(payload[6:8], "little") + 1
    level = int.from_bytes(payload[0x74:0x78], "little") / 2 ** 24
    if int(level) != payload[0x55] or level > 127.5:
        return None  # onbekende indeling: liever niets dan een verkeerde fader
    volume = round(40 * math.log10(level / 90), 2) if level > 0 else None
    pan = payload[0x59]
    return number, volume, pan if pan <= 127 else 64


def _plugin(payload: bytes) -> dict | None:
    """Eén insertslot (``AuCU`` met kop 08 01): Audio Unit met preset, of Logic's eigen plugin.

    Indeling (uitgezocht op Logic 10.7/11): slotnummer u16 op +6, bij een
    Audio Unit de naam (12 bytes) op 0x78 en de drie codes omgekeerd op
    0x84 (fabrikant), 0x88 (type) en 0x8c (subtype). De preset staat erachter
    als property list: dezelfde ClassInfo die een Audio Unit zelf aflevert.
    Logic's eigen plugins (Channel EQ, Compressor, ChromaVerb …) hebben geen
    codes, alleen een presetnaam vanaf +14.
    """
    if len(payload) < 0x20 or payload[:4] != b"\x08\x01\x00\x00":
        return None
    slot = int.from_bytes(payload[6:8], "little")
    codes = None
    if len(payload) >= 0x90:
        raw = [payload[at:at + 4][::-1] for at in (0x88, 0x8C, 0x84)]
        if raw[0] in (b"aufx", b"aumf", b"aumu", b"aumi", b"augn") and all(
                all(32 <= c < 127 for c in part) for part in raw):
            codes = tuple(part.decode("latin-1") for part in raw)
    if codes is None:
        preset = payload[14:46].split(b"\x00", 1)[0].decode("utf-8", "replace").strip()
        return {"slot": slot, "builtin": True, "preset": preset}
    name = payload[0x78:0x84].split(b"\x00", 1)[0].decode("utf-8", "replace").strip()
    state = b""
    for marker, end in ((b"<?xml", b"</plist>"), (b"bplist00", None)):
        start = payload.find(marker, 0x90)
        if start < 0:
            continue
        if end is None:
            state = payload[start:]
        else:
            stop = payload.find(end, start)
            state = payload[start:stop + len(end)] if stop > 0 else b""
        break
    preset = payload[14:46].split(b"\x00", 1)[0].decode("utf-8", "replace").strip()
    return {"slot": slot, "builtin": False, "name": name, "codes": codes, "state": state,
            "preset": preset if preset and all(32 <= ord(c) < 127 for c in preset) else ""}


def read_arrangement(data: bytes) -> dict:
    """Bestanden, regio's en hun plaats op de tijdlijn uit een ProjectData-blob."""
    files: dict[int, dict] = {}
    regions: dict[tuple[int, int], dict] = {}
    sequences: list[bytes] = []
    strips: dict[int, tuple[str, int]] = {}
    channels: dict[int, tuple[float | None, int]] = {}
    tempo = None
    audio_strips: dict[int, int] = {}  # audiokanaal -> mixerindex
    inserts: dict[int, list[dict]] = {}  # mixerindex -> slots
    for tag, head, payload in _chunks(data):
        object_id = int.from_bytes(head[6:10], "little")
        if tag == "AuCU":
            info = _plugin(payload)
            if info:
                inserts.setdefault(int.from_bytes(head[10:14], "little"), []).append(info)
            continue
        if tag == "AuCO" and len(payload) > 8 and payload[4] == 0x40:
            audio_strips[int.from_bytes(payload[6:8], "little") + 1] = int.from_bytes(head[10:14], "little")
        if tag == "AuFl":
            info = _audio_file(payload)
            if info:
                files[object_id] = info
        elif tag == "AuRg":
            info = _region(payload)
            if info:
                regions[(object_id, int.from_bytes(head[10:14], "little"))] = info
        elif tag == "Envi":
            info = _strip(payload)
            if info:
                strips[object_id] = info
        elif tag == "AuCO":
            info = _channel(payload)
            if info:
                channels[info[0]] = (info[1], info[2])
        elif tag == "EvSq":
            sequences.append(payload)
            if tempo is None:
                tempo = _tempo(payload)

    placed: list[dict] = []
    seen: set[tuple] = set()
    for payload in sequences:
        events = [payload[i:i + 16] for i in range(0, len(payload) - 15, 16)]
        for index in range(len(events) - 2):
            first, ref, link = events[index], events[index + 1], events[index + 2]
            if first[0] != 0x24 or ref[7] != 0x89 or link[7] != 0xBC:
                continue
            file_id = int.from_bytes(link[12:16], "little")
            region_no = int.from_bytes(link[8:12], "little")
            region = regions.get((file_id, region_no))
            if region is None or file_id not in files:
                continue
            position = int.from_bytes(first[4:8], "little")
            track = int.from_bytes(ref[4:6], "little")
            strip = int.from_bytes(ref[0:4], "little")
            key = (track, position, file_id, region_no)
            if key in seen:
                continue
            seen.add(key)
            placed.append({
                "track": track,
                "strip": strip,
                "position": position,
                "file": file_id,
                "region": region_no,
                "offset": region["offset"],
                "length": region["length"],
                "name": region["name"] or files[file_id]["name"],
            })
    placed.sort(key=lambda item: (item["position"], item["track"]))
    used = {item["file"] for item in placed}
    tracks: dict[int, dict] = {}
    for item in placed:
        if item["track"] in tracks:
            continue
        name, number = strips.get(item["strip"], ("", 0))
        volume, pan = channels.get(number, (0.0, 64)) if number else (0.0, 64)
        tracks[item["track"]] = {
            "name": name or f"Track {item['track']}",
            "channel": number or None,
            "volume_db": volume,
            "pan": pan,
            "mixer": bool(number and number in channels),
            "plugins": _strip_plugins(inserts.get(audio_strips.get(number, -1), [])) if number else [],
        }
    used_strips = {audio_strips.get(t["channel"]) for t in tracks.values() if t["channel"]}
    other = sum(
        1 for index, slots in inserts.items() if index not in used_strips and index not in audio_strips.values()
        for slot in _strip_plugins(slots))
    return {
        "tracks": tracks,
        "bus_plugins": other,
        "tempo": tempo,
        "ppq": PPQ,
        "files": {file_id: files[file_id] for file_id in used},
        "regions": placed,
    }


def _strip_plugins(slots: list[dict]) -> list[dict]:
    """De bruikbare slots van één kanaal op volgorde: Audio Units met preset en Logic's eigen plugins."""
    useful = [slot for slot in slots if slot["builtin"] or slot.get("state")]
    return sorted(useful, key=lambda slot: slot["slot"])


def project_data_path(bundle: str) -> str | None:
    for parts in logic_parse.PROJECT_DATA_PATHS:
        path = os.path.join(bundle, *parts)
        if os.path.isfile(path):
            return path
    return None


def resolve_file(info: dict, bundle: str, known: dict[str, str] | None = None) -> str | None:
    """Zoek een audiobestand op schijf: eerst wat DAWScanner al kent, dan rond het project."""
    name = info["name"]
    if known:
        hit = known.get(name.casefold())
        if hit and os.path.isfile(hit):
            return hit
    parent = os.path.dirname(os.path.abspath(bundle))
    folder = info.get("folder") or ""
    candidates = []
    if folder:
        if os.path.isabs(folder):
            candidates.append(os.path.join(folder, name))
        candidates.append(os.path.join(parent, folder, name))
        candidates.append(os.path.join("/", folder, name))
    candidates += [
        os.path.join(parent, "Audio Files", name),
        os.path.join(bundle, "Media", "Audio Files", name),
        os.path.join(bundle, "Media", name),
        os.path.join(parent, name),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return os.path.normpath(candidate)
    return None


def read_bundle(bundle: str) -> dict | None:
    """read_arrangement voor een .logicx-bundel, of None als er niets te lezen valt."""
    path = project_data_path(bundle)
    if not path:
        return None
    try:
        with open(path, "rb") as handle:
            data = handle.read(logic_parse.MAX_PROJECT_DATA)
    except OSError:
        return None
    return read_arrangement(data)
