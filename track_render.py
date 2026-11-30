"""Losse sporen renderen: elke gekozen mixer-insert solo, in één opdracht.

Twee manieren, net als bij een gewone render:

* **rauw** — de eigen engine (``engine.cli --tracks``): geen effecten, elke
  gekozen insert als eigen wav.
* **met alle effecten** — FL Studio zelf. FL kan vanaf de opdrachtregel alleen
  een heel project renderen, dus DAWScanner maakt per spoor een *kopie* van het
  project waarin alleen dat spoor klinkt: de andere inserts staan op mute, en
  kanalen die rechtstreeks naar de master gaan ook. Inserts waar het gekozen
  spoor naartoe loopt (een bus, de master) blijven aan, zodat de effecten op
  die weg meeklinken. Daarna rendert FL elke kopie (``daw_render``).

Het origineel wordt nooit veranderd: DAWScanner leest het, en schrijft alleen
kopieën in een eigen tijdelijke map. Mute is in een FLP een bit in een event van
vaste lengte, dus de kopie is byte voor byte gelijk aan het origineel behalve
die bits.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import tempfile
import time

import flp_parse

EVENT_CHANNEL = 64          # uint16: begint een kanaalblok
EVENT_CHANNEL_ENABLED = 0   # byte: 1 = kanaal aan, 0 = mute
EVENT_INSERT_FLAGS = 236    # 12 bytes, int32 vlaggen op offset 4: begint een insertblok
EVENT_CHANNEL_TYPE = 21      # byte: 0 sampler, 2 plugin, 3 layer, 4 instrument, 5 automatie
CHANNEL_TYPE_AUTOMATION = 5


class TrackError(RuntimeError):
    """Iets wat de gebruiker moet weten: geen sporen, kapot bestand."""


# ----------------------------------------------------------------- sporen
def list_tracks(path: str) -> list[dict]:
    """De mixer-inserts waar kanalen op zitten, als sporen om te kiezen.

    ``[{"iid": 2, "name": "Vocals (Insert 2)", "channels": [...], "effects": [...]}]``
    """
    song = flp_parse.parse_flp_song(path)
    if not song.get("ok"):
        raise TrackError(song.get("error") or "this project could not be read")
    inserts = ((song.get("mixer") or {}).get("inserts")) or {}
    # Kanalen die echt spelen (op de playlist of met noten in een patroon) eerst:
    # een template zet vaak ongebruikte "808 Clap"-kanalen op elk insert.
    used = set(song.get("used_channels") or [])
    for pattern in song.get("patterns") or []:
        used.update(int(note[3]) for note in pattern.get("notes") or [])
    per_insert: dict[int, list[str]] = {}
    playing: dict[int, list[str]] = {}
    for channel in song.get("channels") or []:
        iid = channel.get("insert")
        if iid is None or iid <= 0:
            continue  # rechtstreeks naar de master: geen eigen spoor
        name = str(channel.get("name") or f"Channel {channel.get('iid')}")
        per_insert.setdefault(int(iid), []).append(name)
        if int(channel["iid"]) in used:
            playing.setdefault(int(iid), []).append(name)
    tracks = []
    for iid in sorted(per_insert):
        entry = inserts.get(iid) or {}
        channels = playing.get(iid) or per_insert[iid]
        tracks.append({
            "iid": iid,
            "name": track_label(iid, entry.get("name"), channels),
            "channels": channels[:30],
            "channel_count": len(channels),
            "playing": bool(playing.get(iid)),
            "effects": [item.get("name") for item in entry.get("effects") or [] if item.get("name")][:10],
            "muted": entry.get("enabled") is False,
            "vocal": is_vocal(entry.get("name"), channels),
        })
    return tracks


# Zangsporen herkennen aan hun naam (spoor of kanaal). Bewust zonder "lead",
# "hook" of "verse": een synth-lead of een hook-melodie is geen zang.
VOCAL_NAME = re.compile(
    r"(?<![a-z])(vox|vocals?|voc|vokal|zang|adlibs?|ad[- ]?libs?|bgvs?|bvs?|backings?|"
    r"acapella|a[- ]?cappella|acap|raps?|harmon(?:y|ies)|dubs?|doubles?)(?![a-z])",
    re.IGNORECASE,
)


def is_vocal(name: str | None, channels: list[str] | None = None) -> bool:
    """Klinkt dit spoor als zang? Op de naam van het spoor of van een kanaal erop."""
    texts = [name or ""] + list(channels or [])
    return any(VOCAL_NAME.search(text.replace("_", " ")) for text in texts)


def mix_tracks(tracks: list[dict], mix: str) -> list[int]:
    """De sporen voor een Instrumental (alles behalve zang) of Acapella (alleen zang)."""
    playing = [t for t in tracks if t.get("playing")] or tracks
    vocal = [int(t["iid"]) for t in playing if t.get("vocal")]
    if mix == "acapella":
        return vocal
    return [int(t["iid"]) for t in playing if int(t["iid"]) not in set(vocal)]


RECORDING = re.compile(r"_\d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2}_.*$")


def track_label(iid: int, own: str | None, channels: list[str]) -> str:
    """Een herkenbare naam: de naam die je in FL gaf, anders de kanalen erop."""
    own = (own or "").strip()
    if own and not re.fullmatch(r"(Insert \d+|Master)", own):
        return own
    recordings = sum(1 for name in channels if RECORDING.search(name))
    if recordings and recordings * 2 >= len(channels):
        return f"Recordings (Insert {iid})"
    names: list[str] = []
    for name in channels:
        name = "Recordings" if RECORDING.search(name) else name
        if name not in names:
            names.append(name)
    if not names:
        return f"Insert {iid}"
    label = names[0] if len(names) == 1 else f"{names[0]} +{len(names) - 1}"
    return f"{label} (Insert {iid})"


def track_file_name(iid: int, name: str) -> str:
    """``02 Vocals (Insert 2).wav``: gesorteerd op insert, veilig als bestandsnaam."""
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", name).strip(" .") or f"Insert {iid}"
    return f"{iid:02d} {safe[:80]}.wav"


# ----------------------------------------------------------------- solo-kopie
def _events(data: bytes):
    """(event-id, begin van de payload, lengte) voor elk event in een FLP."""
    if data[:4] != b"FLhd":
        raise TrackError("this is not an FL Studio project")
    header = struct.unpack_from("<I", data, 4)[0]
    pos = 8 + header
    if data[pos:pos + 4] != b"FLdt":
        raise TrackError("the project has no data chunk")
    pos += 8
    end = len(data)
    while pos < end:
        event = data[pos]
        pos += 1
        if event < 64:
            size = 1
        elif event < 128:
            size = 2
        elif event < 192:
            size = 4
        else:
            size, shift = 0, 0
            while pos < end:
                byte = data[pos]
                pos += 1
                size |= (byte & 0x7F) << shift
                shift += 7
                if not byte & 0x80:
                    break
        if pos + size > end:
            break
        yield event, pos, size
        pos += size


def audible_inserts(song: dict, target: int) -> set[int]:
    """Het gekozen spoor plus alles waar het naartoe loopt (bussen, de master)."""
    inserts = ((song.get("mixer") or {}).get("inserts")) or {}
    keep, todo = {0}, [target]
    while todo:
        iid = todo.pop()
        if iid in keep and iid != target:
            continue
        keep.add(iid)
        routes = (inserts.get(iid) or {}).get("routes")
        for next_iid in ([0] if routes is None else routes):
            if next_iid not in keep:
                todo.append(next_iid)
    return keep


def solo_copy(source: str, target_path: str, insert) -> dict:
    """Schrijf een kopie van ``source`` waarin alleen de kanalen van ``insert`` klinken.

    ``insert`` is één insert of een verzameling: bij Instrumental en Acapella
    klinken meerdere sporen samen in één render.

    Elk ander kanaal gaat uit (de aan-byte van het kanaal). Aan de mixer komt
    DAWScanner niet: in FL 2025 getest laat een uitgezet insert FL niets schrijven
    (alleen een wav-kop), negeert FL de solo-knop bij een render vanaf de
    opdrachtregel, en gaf een fader op 0 een stille render van alles. Zo blijven
    ook de bussen en de master waar het spoor langs gaat gewoon werken.
    Automatieclips blijven aan, anders verandert het geluid van het spoor.
    """
    song = flp_parse.parse_flp_song(source)
    if not song.get("ok"):
        raise TrackError(song.get("error") or "this project could not be read")
    wanted = {int(insert)} if isinstance(insert, int) else {int(i) for i in insert}
    keep = set()
    for iid in wanted:
        keep |= audible_inserts(song, iid)
    others = {int(c["iid"]) for c in song.get("channels") or []
              if c.get("insert") is None or int(c.get("insert")) not in wanted}
    with open(source, "rb") as handle:
        data = bytearray(handle.read())
    # Eerst de soort van elk kanaal: automatie blijft aan.
    automation = set()
    channel = None
    for event, start, size in _events(bytes(data)):
        if event == EVENT_INSERT_FLAGS:
            break
        if event == EVENT_CHANNEL and size == 2:
            channel = struct.unpack_from("<H", data, start)[0]
        elif event == EVENT_CHANNEL_TYPE and size == 1 and data[start] == CHANNEL_TYPE_AUTOMATION:
            automation.add(channel)
    channel = None
    muted_channels = 0
    for event, start, size in _events(bytes(data)):
        if event == EVENT_INSERT_FLAGS:
            break  # de mixer: daar komt DAWScanner niet aan
        if event == EVENT_CHANNEL and size == 2:
            channel = struct.unpack_from("<H", data, start)[0]
        elif (event == EVENT_CHANNEL_ENABLED and size == 1 and channel in others
              and channel not in automation and data[start]):
            data[start] = 0
            muted_channels += 1
    os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
    with open(target_path, "wb") as handle:
        handle.write(data)
    return {"muted_channels": muted_channels, "audible": sorted(keep)}


# ----------------------------------------------------------------- via FL Studio
def render_mix_with_fl(flp: str, out_path: str, tracks: list[int], progress=None,
                       should_stop=None) -> dict:
    """Meerdere sporen samen in één render: een Instrumental of een Acapella."""
    import daw_render

    if not tracks:
        raise TrackError("no track to render")
    fl = daw_render.find_fl_studio()
    if fl is None:
        raise daw_render.DawError("FL Studio is not installed on this computer, so a render with effects is not possible.")
    temp = tempfile.mkdtemp(prefix="dawscanner-mix-")
    started = time.time()
    try:
        copy = os.path.join(temp, "mix.flp")
        solo_copy(flp, copy, set(tracks))
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        daw_render.render(copy, out_path, fl=fl, progress=progress, should_stop=should_stop)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return {"ok": True, "path": out_path, "seconds": round(time.time() - started, 1),
            "source": "fl", "app": fl["name"]}


def render_with_fl(flp: str, out_dir: str, tracks: list[int], progress=None, should_stop=None,
                   names: dict[int, str] | None = None) -> dict:
    """Elk gekozen spoor solo door FL Studio laten renderen, één voor één."""
    import daw_render

    report = progress or (lambda *_: None)
    names = names or {item["iid"]: item["name"] for item in list_tracks(flp)}
    fl = daw_render.find_fl_studio()
    if fl is None:
        raise daw_render.DawError("FL Studio is not installed on this computer, so a render with effects is not possible.")
    os.makedirs(out_dir, exist_ok=True)
    temp = tempfile.mkdtemp(prefix="dawscanner-tracks-")
    started = time.time()
    files = []
    try:
        for number, iid in enumerate(tracks, 1):
            if should_stop and should_stop():
                raise daw_render.DawError("stopped")
            name = names.get(iid) or f"Insert {iid}"
            base = int(100 * (number - 1) / len(tracks))
            span = 100 / len(tracks)
            copy = os.path.join(temp, f"track-{iid:03d}.flp")
            solo_copy(flp, copy, iid)
            out = os.path.join(out_dir, track_file_name(iid, name))

            def step(value, message, base=base, span=span, number=number, name=name):
                report(min(99, base + int(span * value / 100)),
                       f"Track {number} of {len(tracks)}: {name} — {message}")

            daw_render.render(copy, out, fl=fl, progress=step, should_stop=should_stop)
            files.append(os.path.basename(out))
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    report(100, "Done")
    return {"ok": True, "path": out_dir, "files": files, "seconds": round(time.time() - started, 1),
            "source": "fl", "app": fl["name"]}
