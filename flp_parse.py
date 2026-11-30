"""Best-effort reader for FL Studio project files (.flp).

The FLP format is reverse engineered, not officially documented. This module
extracts the fields the scanner needs without any third-party dependency:

* project title, author, genre, comments, URL
* tempo, PPQ, channel count, FL Studio version
* generator / plugin names (incl. VST DLL names found in the event stream)
* referenced sample paths

It never raises for malformed input; parse_flp() returns ``ok: False`` plus an
``error`` message instead, so the indexer can keep scanning the rest.
"""

from __future__ import annotations

import math
import os
import re
import struct

# Event ids used here (see PyFLP's format notes / FLParser enums).
EVENT_VERSION = 199          # ASCII string, e.g. "20.8.4.2576"
EVENT_TEMPO = 156            # uint32, BPM * 1000
EVENT_TEMPO_COARSE = 66      # uint16, whole BPM (older files)
EVENT_TEMPO_FINE = 93        # uint16, thousandths added to coarse tempo
EVENT_TITLE = 194
EVENT_COMMENTS = 195
EVENT_URL = 197
EVENT_SAMPLE_PATH = 196
EVENT_GENERATOR_NAME = 201
EVENT_PLUGIN_NAME = 203
EVENT_GENRE = 206
EVENT_AUTHOR = 207
EVENT_TIME_SIGNATURE = 205

# Song structure (see PyFLP's format notes).
EVENT_CHANNEL = 64            # uint16, channel (rack) IID; starts a channel block
EVENT_PATTERN = 65            # uint16, pattern IID; starts/repeats a pattern block
EVENT_CHANNEL_NAME = 192
EVENT_PATTERN_NAME = 193
EVENT_CHANNEL_ROOT = 135      # uint32, root note (default 60 = C5)
# Channel parameters (sampler): byte 80 is "Normalize", byte 81 "Reverse polarity"
# (the precomputed effects in the channel's sample settings).
EVENT_CHANNEL_PARAMS = 215
PARAMS_NORMALIZE = 80
PARAMS_INVERT = 81
EVENT_CHANNEL_FINE = 142      # int32, fine tune in cents
EVENT_CHANNEL_LEVELS = 219    # int32 pan + uint32 volume + ...
EVENT_PATTERN_NOTES = 224     # list of 24-byte note records (FL <=20 and FL 25+)
EVENT_PATTERN_NOTES_LEGACY = 208  # same records, FL 21 - 24
EVENT_PLAYLIST = 233          # list of 32-, 60- or 80-byte playlist items
EVENT_TRACK_DATA = 238        # playlist track: starts with uint32 track number (1-based)
EVENT_TRACK_NAME = 239        # UTF-16: the name you gave that playlist track

# Mixer. FL keeps the whole mixer in three parts: one big parameter event with
# 12-byte records per insert (volume, pan, EQ), a block per insert with its
# effect slots, and per channel a byte saying which insert it plays through.
EVENT_CHANNEL_INSERT = 22     # int8: channel -> insert (-1 current, 0 master, 1..)
# FL Studio 25 no longer writes event 22; the channel's mixer insert is a uint16 in
# event 104 instead (checked against a 2025 project: vocals on 2-5/10, drums on 1).
EVENT_CHANNEL_INSERT_FL25 = 104
EVENT_MIXER_PARAMS = 225      # 12-byte records: volume / pan / EQ per insert
EVENT_INSERT_SLOT = 98        # uint16 slot index inside an insert block (documentation)
EVENT_INSERT_PLUGIN = 212     # int32 insert + int32 slot (+ flags) per plugin
EVENT_INSERT_NAME = 204       # UTF-16: the name you gave a mixer insert
EVENT_INSERT_FLAGS = 236      # 12 bytes: 4 unused, int32 flags, 4 unused
EVENT_INSERT_ROUTING = 235    # bytes: one per target insert (0 = master); 1 = routed there
MIXER_RECORD_SIZE = 12
MIXER_SLOT_ENABLED = 0
MIXER_SLOT_MIX = 1
MIXER_VOLUME = 192
MIXER_PAN = 193
MIXER_SEPARATION = 194
MIXER_EQ_GAIN = (208, 209, 210)
MIXER_EQ_FREQ = (216, 217, 218)
MIXER_EQ_Q = (224, 225, 226)
# Sendniveau van een route: parameter 64 + doel-insert, waarde zoals een fader
# (12800 = 0 dB). FL schrijft hem alleen als hij niet op 0 dB staat; 0 is
# "alleen sidechain" (geen geluid).
MIXER_ROUTE_LEVEL_FIRST = 64
MIXER_ROUTE_LEVEL_LAST = 64 + 127
MIXER_KNOWN = {
    MIXER_SLOT_ENABLED, MIXER_SLOT_MIX, MIXER_VOLUME, MIXER_PAN, MIXER_SEPARATION,
    *MIXER_EQ_GAIN, *MIXER_EQ_FREQ, *MIXER_EQ_Q,
    *range(MIXER_ROUTE_LEVEL_FIRST, MIXER_ROUTE_LEVEL_LAST + 1),
}
MIXER_MAX_INSERTS = 128
WRAPPER_NAMES = {"fruity wrapper", "vst2", "vst3", "vst"}
INSERT_FLAG_ENABLE_EFFECTS = 1 << 2
INSERT_FLAG_ENABLED = 1 << 3
INSERT_FLAG_SOLO = 1 << 12

# FL Studio 25 gives this opcode a 3-byte payload although it lives in the
# 4-byte DWORD range. Treating it as 4 bytes desynchronises the whole stream.
EVENT_FL25_PATCH = 172
FL25_PATCH_SIZE = 3

NOTE_SIZE = 24
NOTE_STRUCT = struct.Struct("<IHHIHHBBBBBBBB")
MAX_NOTES = 25000

TEXT_EVENTS = {
    EVENT_TITLE,
    EVENT_COMMENTS,
    EVENT_URL,
    EVENT_SAMPLE_PATH,
    EVENT_GENERATOR_NAME,
    EVENT_PLUGIN_NAME,
    EVENT_GENRE,
    EVENT_AUTHOR,
    EVENT_TIME_SIGNATURE,
}

# Values that FLP stores through the plugin-name event but which are channel
# properties / UI options rather than plugins.
PLUGIN_NOISE = {
    "",
    "vst2",
    "vst3",
    "vst",
    "dxi",
    "dx",
    "au",
    "fruity wrapper",
    "wrapper",
    "sampler",
    "layer",
    "midi out",
    "midi",
    "audio clip",
    "automation clip",
    "automation",
    "pattern",
    "instrument track",
    "audio track",
    "iconified",
    "zip",
    "zipped",
    "colored",
    "selected",
    "enabled",
    "disabled",
    "locked",
    "grouped",
    "default",
    "none",
    "unsorted",
    "cut pattern",
    "cut itself",
    "loop",
    "loop active",
    "one shot",
    "keep on disk",
    "zero volume",
    "full volume",
    "100% l",
    "100% r",
    "mono",
    "stereo",
}

# Stock FL Studio plugins/effects and popular third-party names. A text event
# only becomes a "plugin" when it matches this list (or comes from a VST DLL
# path / generator-name event), which filters out the many UI strings that
# share the same event id.
KNOWN_PLUGINS = {name.lower() for name in [
    # Generators
    "3x osc", "beepmap", "boobass", "directwave", "fruity 7up", "fruity bassdrum",
    "fruity bleep", "fruity boo", "fruity clap", "fruity cymbal", "fruity dance",
    "fruity dx10", "fruity granulizer", "fruity hat", "fruity kick", "fruity keys",
    "fruity snare", "fruity slicer", "fruity tomod", "gms", "groove machine",
    "harmless", "harmor", "morphine", "owo", "packs", "plucked!", "poizone",
    "sakura", "simsynth", "slicex", "sytrus", "toxic biohazard", "transistor bass",
    "drumaxx", "drum synths", "effector", "fruity granulizer",
    # Mixer / effects
    "effector", "fruity balance", "fruity bass boost", "fruity blood overdrive",
    "fruity center", "fruity chorus", "fruity compressor", "fruity convolver",
    "fruity delay 2", "fruity delay 3", "fruity delay bank", "fruity fast dist",
    "fruity filter", "fruity flanger", "fruity formula controller", "fruity free filter",
    "fruity limiter", "fruity love philter", "fruity multiband compressor",
    "fruity notebook", "fruity notebook 2", "fruity parametric eq", "fruity parametric eq 2",
    "fruity peak controller", "fruity phase inverter", "fruity phaser", "fruity reeverb",
    "fruity reeverb 2", "fruity send", "fruity soft clipper", "fruity squeeze",
    "fruity stereo enhancer", "fruity stereo shaper", "fruity waveshaper",
    "fruity x-y controller", "maximus", "multiband delay", "newtime", "patcheraktive",
    "pitcher", "soundgoodizer", "spectroman", "stereo enhancer", "vocodex",
    "wavecandy", "wavetraveller", "fruity envelope controller", "fruity keyboard controller",
    "fruity db meter", "frequency splitter", "distructor", "hyper chorus",
    "juice pack", "lofi", "luxe verb", "shaper", "shaperbox", "slicer",
    # Third party (best effort)
    "serum", "sylenth1", "sylenth", "vital", "massive", "massive x", "nexus",
    "omnisphere", "kontakt", "battery", "absynth", "fm8", "pigments", "phase plant",
    "spire", "diva", "repro", "hive", "avenger", "electrax", "kickstart",
    "camelcrusher", "sausage fattener", "ott", "soundtoys", "decapitator",
    "echoboy", "little alterboy", "devil-loc", "filterfreak", "phasemistress",
    "panman", "radiator", "microshift", "tremolator", "crystallizer", "primaltap",
    "pro-q", "pro-q 2", "pro-q 3", "pro-q 4", "pro-c 2", "pro-l 2", "pro-r",
    "pro-mb", "pro-ds", "pro-g", "saturn", "saturn 2", "timeless", "timeless 3",
    "volcano", "volcano 3", "twin", "twin 3", "valhalla vintageverb", "valhallaroom",
    "valhalla supermassive", "valhalladelay", "valhallashimmer", "valhallaplate",
    "valhalla ubermod", "auto-tune", "autotune", "antares", "ozone", "neutron",
    "trash", "stutter edit", "iria", "vocalsynth", "trilian", "keyscape",
    "arcade", "portal", "thermal", "movement", "exhale", "signal", "analog strings",
    "analog brass", "substance", "rev", "rc-20", "effectrix", "looperator",
    "turnado", "bazille", "zebra", "zebrahz", "ace", "monark", "reaktor",
    "addictive keys", "lounge lizard", "predator", "arturia", "analog lab",
    "bias amp", "amplitube", "guitar rig", "superior drummer", "ezdrummer",
    "addictive drums", "swam", "play", "opus", "halion", "groove agent",
]}


class FLPError(Exception):
    """Raised internally when a file is not a readable FLP."""


def _open_song(data: bytes) -> tuple[int, int, int, int, int]:
    """Validate the header chunks and return (format, channels, ppq, start, end)."""
    if len(data) < 22 or data[:4] != b"FLhd":
        raise FLPError("no FLhd header (not an FLP file?)")
    header_size = struct.unpack_from("<I", data, 4)[0]
    if header_size < 6 or header_size > 4096:
        raise FLPError(f"unexpected header length {header_size}")
    fmt, channels, ppq = struct.unpack_from("<HHH", data, 8)

    pos = 8 + header_size
    if data[pos:pos + 4] != b"FLdt":
        found = data.find(b"FLdt", pos, min(len(data), pos + 65536))
        if found < 0:
            raise FLPError("FLdt chunk not found")
        pos = found
    if pos + 8 > len(data):
        raise FLPError("truncated FLdt chunk (incomplete file?)")
    data_size = struct.unpack_from("<I", data, pos + 4)[0]
    start = pos + 8
    if start + data_size > len(data):
        raise FLPError("event section truncated (incomplete file?)")
    end = start + data_size
    if end <= start:
        raise FLPError("empty event section")
    return fmt, channels, ppq, start, end


def _read_events(data: bytes, start: int, end: int, force_fl25: bool = False):
    """Yield (event id, payload) pairs, with FL Studio's variable-length sizes.

    FL Studio 25 writes a 3-byte payload for event 172. The version event comes
    first in the stream, so the override is only enabled once a 25.x+ version
    has been seen (or when the caller asks for it after a failed attempt).
    """
    pos = start
    fl25 = force_fl25
    while pos < end:
        event_id = data[pos]
        pos += 1
        if event_id == EVENT_FL25_PATCH and fl25:
            length = FL25_PATCH_SIZE
        elif event_id < 64:
            length = 1
        elif event_id < 128:
            length = 2
        elif event_id < 192:
            length = 4
        else:
            length, pos = _read_varint(data, pos)
        if length < 0 or pos + length > end:
            raise FLPError("event runs past the event section")
        payload = data[pos:pos + length]
        pos += length
        if event_id == EVENT_VERSION and not fl25:
            raw = payload.rstrip(b"\x00").decode("latin-1").replace("\x00", "").strip()
            match = re.match(r"(\d+)\.", raw)
            if match and int(match.group(1)) >= 25:
                fl25 = True
        yield event_id, payload


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    value = 0
    shift = 0
    for _ in range(5):
        if pos >= len(buf):
            raise FLPError("truncated variable-length length")
        byte = buf[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
    raise FLPError("variable-length length too long")


def _decode_text(payload: bytes) -> str:
    if not payload:
        return ""
    try:
        text = payload.decode("utf-16-le")
    except UnicodeDecodeError:
        text = payload.decode("latin-1")
    text = text.rstrip("\x00").strip()
    if text and all((ch.isprintable() or ch in "\r\n\t") for ch in text):
        return text
    # UTF-16 decode of random bytes can succeed but produce junk; fall back to
    # a plain single-byte read when the result is clearly not text.
    fallback = payload.decode("latin-1").rstrip("\x00").strip()
    if fallback and all((ch.isprintable() or ch in "\r\n\t") for ch in fallback):
        return fallback
    return text


_RTF_CONTROL = re.compile(r"\\[a-zA-Z]+-?\d* ?")
_VST_REGEX = re.compile(rb"([^\\/:*?\"<>|\x00-\x1f]{1,80}?)\.(?:dll|vst3)", re.IGNORECASE)


def _clean_comment(text: str) -> str:
    """Strip the RTF markup FL Studio sometimes stores comments in."""
    if not text.lstrip().startswith("{\\rtf"):
        return text
    text = text.replace("\\par", "\n").replace("\\line", "\n")
    text = _RTF_CONTROL.sub("", text)
    text = text.replace("{", "").replace("}", "")
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _vst_names(data: bytes) -> list[str]:
    names: list[str] = []
    for match in _VST_REGEX.finditer(data):
        stem = match.group(1).decode("latin-1").strip()
        if not stem:
            continue
        # Some payloads glue a length byte to the stem ("Sylenth17"); trim
        # trailing digits only when the same name appears without them.
        names.append(stem)
    return names


def parse_flp(path: str | os.PathLike[str]) -> dict:
    """Parse one .flp file. Always returns a dict, never raises."""
    result: dict = {
        "ok": False,
        "error": None,
        "title": None,
        "author": None,
        "genre": None,
        "comments": None,
        "url": None,
        "time_signature": None,
        "version": None,
        "tempo": None,
        "ppq": None,
        "channels": None,
        "format": None,
        "plugins": [],
        "samples": [],
    }
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        result["error"] = f"cannot read file: {exc.strerror or exc}"
        return result

    try:
        fmt, channels, ppq, start, end = _open_song(data)
        result.update(format=fmt, channels=channels, ppq=ppq)

        values: dict[int, list[str]] = {}
        coarse_tempo = fine_tempo = None
        for event_id, payload in _read_events(data, start, end):
            length = len(payload)
            if event_id == EVENT_VERSION:
                raw = payload.rstrip(b"\x00")
                try:
                    result["version"] = raw.decode("ascii").strip() or None
                except UnicodeDecodeError:
                    result["version"] = raw.decode("latin-1", "replace").strip() or None
            elif event_id == EVENT_TEMPO:
                if length == 4:
                    raw_tempo = struct.unpack("<I", payload)[0]
                    bpm = raw_tempo / 1000.0
                    if 20 <= bpm <= 1000:
                        result["tempo"] = round(bpm, 3)
            elif event_id == EVENT_TEMPO_COARSE and length == 2:
                coarse_tempo = struct.unpack("<H", payload)[0]
            elif event_id == EVENT_TEMPO_FINE and length == 2:
                fine_tempo = struct.unpack("<H", payload)[0]
            elif event_id in TEXT_EVENTS:
                text = _decode_text(payload)
                if text:
                    values.setdefault(event_id, []).append(text)

        if result["tempo"] is None and coarse_tempo is not None:
            if 20 <= coarse_tempo <= 1000:
                result["tempo"] = round(coarse_tempo + (fine_tempo or 0) / 1000.0, 3)

        result["title"] = (values.get(EVENT_TITLE) or [None])[0]
        result["author"] = (values.get(EVENT_AUTHOR) or [None])[0]
        result["genre"] = (values.get(EVENT_GENRE) or [None])[0]
        result["url"] = (values.get(EVENT_URL) or [None])[0]
        result["time_signature"] = (values.get(EVENT_TIME_SIGNATURE) or [None])[0]
        comments = (values.get(EVENT_COMMENTS) or [None])[0]
        result["comments"] = _clean_comment(comments) if comments else None

        plugins: list[str] = []
        seen_plugins: set[str] = set()

        def add_plugin(name: str) -> None:
            name = " ".join(name.split())
            key = name.lower()
            if not name or key in PLUGIN_NOISE or key in seen_plugins:
                return
            seen_plugins.add(key)
            plugins.append(name)

        for name in values.get(EVENT_GENERATOR_NAME, []):
            add_plugin(name)
        for name in values.get(EVENT_PLUGIN_NAME, []):
            if name.lower() in KNOWN_PLUGINS:
                add_plugin(name)
        for name in _vst_names(data):
            candidate = name
            if name.lower() not in KNOWN_PLUGINS:
                # Trim a payload byte glued to the stem, e.g. "Sylenth17".
                cleaned = re.sub(r"(?<=[a-zA-Z])\d$", "", name)
                if cleaned.lower() in KNOWN_PLUGINS:
                    candidate = cleaned
            add_plugin(candidate)

        samples: list[str] = []
        seen_samples: set[str] = set()
        for raw in values.get(EVENT_SAMPLE_PATH, []):
            if raw and raw.lower() not in seen_samples:
                seen_samples.add(raw.lower())
                samples.append(raw)

        result["plugins"] = plugins[:60]
        result["samples"] = samples[:500]
        result["ok"] = True
        return result
    except (FLPError, struct.error, ValueError, IndexError) as exc:
        result["error"] = str(exc) or exc.__class__.__name__
        return result


def _new_channel(iid: int) -> dict:
    return {
        "iid": iid,
        # Mixer insert this channel plays through: -1 current, 0 master, 1..125.
        # None when the project file does not store the routing (FL 25).
        "insert": None,
        "name": "",
        "sample": "",
        "generator": "",
        "label": "",
        "type_hint": "",
        "root": 60,
        "fine": 0,
        "volume": 10000,
        "pan": 0.0,
        "normalize": False,
        "invert": False,
    }


def _looks_like_levels(payload: bytes) -> bool:
    if len(payload) < 8 or len(payload) % 4:
        return False
    pan, volume = struct.unpack_from("<iI", payload, 0)
    return -20000 <= pan <= 30000 and 0 <= volume <= 40000


def _channel_levels(channel: dict, payload: bytes) -> None:
    """int32 pan (0..12800, centre 6400) + uint32 volume (10000 = 100%).

    FL 20 and 25 use event 219 for this; FL 21-24 moved it to 203, so callers
    feed both and this function decides whether a payload really is a Levels
    struct (203 also carries channel names as UTF-16 text).
    """
    if not _looks_like_levels(payload):
        return
    pan, volume = struct.unpack_from("<iI", payload, 0)
    channel["pan"] = max(-1.0, min(1.0, (pan - 6400) / 6400.0))
    channel["volume"] = max(0, volume)


def _parse_mixer_params(payload: bytes) -> dict[int, dict]:
    """Read the mixer's parameter records into one dict per insert.

    Each 12-byte record holds a parameter id, a uint16 packing insert and slot,
    and an int32 value. FL 25 offsets that uint16 by 0x7000 where older versions
    start at zero, so the offset is taken from the lowest record of the file
    instead of from the version number.
    """
    records = []
    for offset in range(0, len(payload) - MIXER_RECORD_SIZE + 1, MIXER_RECORD_SIZE):
        chunk = payload[offset:offset + MIXER_RECORD_SIZE]
        param = chunk[4]
        if param not in MIXER_KNOWN:
            continue
        channel_data = struct.unpack_from("<H", chunk, 6)[0]
        value = struct.unpack_from("<i", chunk, 8)[0]
        records.append((param, channel_data, value))
    if not records:
        return {}

    base = min(channel_data for _param, channel_data, _value in records)
    # The event starts with a header record whose channel data is not an insert;
    # the volume records are always written for every insert, so they pin the
    # offset even when that header happens to be lower.
    volume_records = [data for param, data, _value in records if param == MIXER_VOLUME]
    if volume_records:
        base = min(volume_records)
    inserts: dict[int, dict] = {}
    for param, channel_data, value in records:
        insert, slot = divmod(channel_data - base, 64)
        if not 0 <= insert < MIXER_MAX_INSERTS:
            continue
        entry = inserts.setdefault(insert, {"slots": {}})
        if param == MIXER_SLOT_ENABLED:
            entry["slots"].setdefault(slot, {})["on"] = bool(value)
        elif param == MIXER_SLOT_MIX:
            entry["slots"].setdefault(slot, {})["mix"] = value
        elif param == MIXER_VOLUME:
            entry["volume"] = value
        elif param == MIXER_PAN:
            entry["pan"] = value
        elif param == MIXER_SEPARATION:
            entry["separation"] = value
        elif param in MIXER_EQ_GAIN:
            entry.setdefault("eq_gain", [0, 0, 0])[MIXER_EQ_GAIN.index(param)] = value
        elif param in MIXER_EQ_FREQ:
            entry.setdefault("eq_freq", [0, 0, 0])[MIXER_EQ_FREQ.index(param)] = value
        elif param in MIXER_EQ_Q:
            entry.setdefault("eq_q", [0, 0, 0])[MIXER_EQ_Q.index(param)] = value
        elif MIXER_ROUTE_LEVEL_FIRST <= param <= MIXER_ROUTE_LEVEL_LAST:
            entry.setdefault("send_levels", {})[param - MIXER_ROUTE_LEVEL_FIRST] = value
    return inserts


def _playlist_clips(payload: bytes, record_size: int | None = None):
    """Return per playlist item: position, base, index, length, track, start, end.

    The record grew from 32 (pre-FL 21) to 60 (FL 21-24) to 80 (FL 25) bytes.
    From FL 21 on, bytes 24-31 hold the clip's trim points inside the sample in
    milliseconds (two float32); -1 means the whole sample. Without them an
    audio clip always plays the first seconds of its recording.
    """
    if record_size and len(payload) % record_size == 0 and len(payload) >= record_size:
        size = record_size
    elif len(payload) % 80 == 0 and len(payload) >= 80:
        size = 80
    elif len(payload) % 60 == 0 and len(payload) >= 60:
        size = 60
    elif len(payload) % 32 == 0 and len(payload) >= 32:
        size = 32
    else:
        return []
    clips = []
    for offset in range(0, len(payload) - size + 1, size):
        position, base, index, length, track, _group = struct.unpack_from("<IHHIHH", payload, offset)
        start = end = 0.0
        if size >= 60:
            raw_start, raw_end = struct.unpack_from("<ff", payload, offset + 24)
            if (math.isfinite(raw_start) and math.isfinite(raw_end)
                    and 0 <= raw_start < raw_end <= 86_400_000):
                start, end = raw_start / 1000.0, raw_end / 1000.0
        clips.append((position, base, index, length, track, start, end))
    return clips


def _version_major(version: str | None) -> int:
    if not version:
        return 0
    try:
        return int(str(version).split(".")[0])
    except (TypeError, ValueError):
        return 0


def _collect_song(data: bytes, start: int, end: int, force_fl25: bool = False) -> dict:
    """Walk the event stream once and gather channels, patterns and playlist."""
    channels: dict[int, dict] = {}
    patterns: dict[int, dict] = {}
    playlists: list[list[tuple[int, int, int, int, int, float, float]]] = []
    current_channel: dict | None = None
    current_pattern: int | None = None
    version: str | None = None
    tempo = None
    coarse_tempo = fine_tempo = None
    truncated = False
    notes_seen = 0

    # Mixer: chains are collected per insert block, the rest comes from the
    # single parameter event at the end of the file.
    mixer_params: dict[int, dict] = {}
    insert_chains: dict[int, list[dict]] = {}
    insert_flags: dict[int, int] = {}
    insert_routes: dict[int, list[int]] = {}
    insert_names: dict[int, str] = {}
    insert_order: list[int] = []
    in_mixer = False
    current_track = 0
    track_names: dict[int, str] = {}
    pending_plugin: str | None = None
    last_slot_entry: dict | None = None

    for event_id, payload in _read_events(data, start, end, force_fl25):
        if event_id == EVENT_VERSION:
            version = payload.rstrip(b"\x00").decode("latin-1", "replace").strip() or None
        elif event_id == EVENT_TEMPO:
            if len(payload) == 4:
                bpm = struct.unpack("<I", payload)[0] / 1000.0
                if 20 <= bpm <= 1000:
                    tempo = round(bpm, 3)
        elif event_id == EVENT_TEMPO_COARSE and len(payload) == 2:
            coarse_tempo = struct.unpack("<H", payload)[0]
        elif event_id == EVENT_TEMPO_FINE and len(payload) == 2:
            fine_tempo = struct.unpack("<H", payload)[0]
        elif event_id == EVENT_CHANNEL:
            if len(payload) == 2:
                iid = struct.unpack("<H", payload)[0]
                current_channel = channels.setdefault(iid, _new_channel(iid))
        elif event_id == EVENT_PATTERN:
            if len(payload) == 2:
                pattern_id = struct.unpack("<H", payload)[0]
                current_pattern = pattern_id
                patterns.setdefault(pattern_id, {
                    "id": pattern_id, "name": "", "notes": [], "notes_alt": [],
                })
        elif event_id == EVENT_PATTERN_NAME and current_pattern is not None:
            name = _decode_text(payload)
            if name and not patterns[current_pattern]["name"]:
                patterns[current_pattern]["name"] = name
        elif event_id in (EVENT_PATTERN_NOTES, EVENT_PATTERN_NOTES_LEGACY) and current_pattern is not None:
            usable = len(payload) - (len(payload) % NOTE_SIZE)
            if usable <= 0:
                continue
            stream = "notes" if event_id == EVENT_PATTERN_NOTES else "notes_alt"
            target = patterns[current_pattern][stream]
            for offset in range(0, usable, NOTE_SIZE):
                if notes_seen >= MAX_NOTES:
                    truncated = True
                    break
                (position, _flags, rack, length, key, _group, fine_pitch,
                 _u1, _release, _midi, pan, velocity, _mod_x, _mod_y) = NOTE_STRUCT.unpack_from(payload, offset)
                if key > 131:
                    continue
                target.append([position, key, length, rack, velocity, pan, fine_pitch])
                notes_seen += 1
        elif (event_id == EVENT_CHANNEL_INSERT_FL25 and current_channel is not None and len(payload) == 2
              and _version_major(version) >= 25):
            insert = struct.unpack("<H", payload)[0]
            if insert < MIXER_MAX_INSERTS:
                current_channel["insert"] = insert
        elif event_id == EVENT_CHANNEL_INSERT and current_channel is not None and len(payload) == 1:
            insert = struct.unpack("<b", payload)[0]
            current_channel["insert"] = insert if 0 <= insert < MIXER_MAX_INSERTS else None
        elif event_id == EVENT_INSERT_FLAGS and len(payload) == 12:
            # Starts an insert block in the mixer section; blocks are written
            # in insert order, so the position is the insert index.
            in_mixer = True
            insert_index = len(insert_order)
            insert_order.append(insert_index)
            insert_flags[insert_index] = struct.unpack_from("<i", payload, 4)[0]
            pending_plugin = None
        elif in_mixer and event_id == EVENT_INSERT_NAME and insert_order:
            name = _decode_text(payload)
            if name:
                insert_names[insert_order[-1]] = name
        elif in_mixer and event_id == EVENT_INSERT_ROUTING and insert_order:
            # Per doel-insert één byte; FL 25 laat de nullen aan het eind weg.
            insert_routes.setdefault(insert_order[-1], [
                target for target, on in enumerate(payload[:MIXER_MAX_INSERTS]) if on])
        elif in_mixer and event_id in (EVENT_GENERATOR_NAME, EVENT_PLUGIN_NAME):
            name = _decode_text(payload)
            if name and event_id == EVENT_PLUGIN_NAME and last_slot_entry is not None \
                    and last_slot_entry["name"].lower() in WRAPPER_NAMES:
                # A VST's slot says "Fruity Wrapper" first; its own name follows.
                last_slot_entry["name"] = name
            elif name:
                pending_plugin = name
        elif in_mixer and event_id == EVENT_INSERT_PLUGIN and len(payload) >= 8:
            insert, slot = struct.unpack_from("<2i", payload, 0)
            if 0 <= insert < MIXER_MAX_INSERTS:
                last_slot_entry = {
                    "slot": slot,
                    "name": pending_plugin or "Unknown plugin",
                }
                insert_chains.setdefault(insert, []).append(last_slot_entry)
            pending_plugin = None
        elif event_id == EVENT_MIXER_PARAMS:
            mixer_params = _parse_mixer_params(payload)
        elif event_id == EVENT_CHANNEL_NAME and current_channel is not None:
            name = _decode_text(payload)
            if name:
                current_channel["name"] = name
        elif event_id == EVENT_SAMPLE_PATH and current_channel is not None:
            sample = _decode_text(payload)
            if sample:
                current_channel["sample"] = sample
        elif event_id == EVENT_GENERATOR_NAME and current_channel is not None:
            generator = _decode_text(payload)
            if generator and not current_channel["generator"]:
                current_channel["generator"] = generator
        elif event_id == EVENT_PLUGIN_NAME and current_channel is not None:
            label = _decode_text(payload)
            if label and len(label) <= 200 and not current_channel["label"]:
                current_channel["label"] = label
                current_channel["type_hint"] = label
            _channel_levels(current_channel, payload)
        elif event_id == EVENT_CHANNEL_ROOT and current_channel is not None and len(payload) == 4:
            root = struct.unpack("<I", payload)[0]
            if root <= 131:
                current_channel["root"] = root
        elif event_id == EVENT_CHANNEL_FINE and current_channel is not None and len(payload) == 4:
            current_channel["fine"] = struct.unpack("<i", payload)[0]
        elif event_id == EVENT_CHANNEL_LEVELS and current_channel is not None:
            _channel_levels(current_channel, payload)
        elif event_id == EVENT_CHANNEL_PARAMS and current_channel is not None and len(payload) > PARAMS_INVERT:
            current_channel["normalize"] = payload[PARAMS_NORMALIZE] == 1
            current_channel["invert"] = payload[PARAMS_INVERT] == 1
        elif event_id == EVENT_TRACK_DATA and len(payload) >= 4:
            current_track = struct.unpack_from("<I", payload, 0)[0]
        elif event_id == EVENT_TRACK_NAME and current_track:
            name = _decode_text(payload)
            # Elk arrangement heeft zijn eigen sporen; de eerste naam per spoor wint.
            if name and 1 <= current_track <= 500 and (current_track - 1) not in track_names:
                track_names[current_track - 1] = name[:80]
        elif event_id == EVENT_PLAYLIST:
            major = _version_major(version)
            record_size = 80 if major >= 25 else 60 if major >= 21 else 32 if major else None
            clips = _playlist_clips(payload, record_size)
            if clips:
                playlists.append(clips)

    if tempo is None and coarse_tempo is not None and 20 <= coarse_tempo <= 1000:
        tempo = round(coarse_tempo + (fine_tempo or 0) / 1000.0, 3)

    # FL 21-24 store the same note records under another opcode; keep whichever
    # stream actually holds the pattern's notes.
    for pattern in patterns.values():
        alternative = pattern.pop("notes_alt", [])
        if len(alternative) > len(pattern["notes"]):
            pattern["notes"] = alternative

    mixer_inserts: dict[int, dict] = {}
    for index in sorted(set(mixer_params) | set(insert_chains) | set(insert_flags) | set(insert_routes)):
        entry = dict(mixer_params.get(index) or {})
        if index in insert_names:
            entry["name"] = insert_names[index]
        entry.setdefault("slots", {})
        entry["effects"] = sorted(insert_chains.get(index, []), key=lambda item: item["slot"])
        if index in insert_routes:
            entry["routes"] = insert_routes[index]
        flags = insert_flags.get(index)
        if flags is not None:
            entry["enabled"] = bool(flags & INSERT_FLAG_ENABLED)
            entry["effects_enabled"] = bool(flags & INSERT_FLAG_ENABLE_EFFECTS)
            entry["solo"] = bool(flags & INSERT_FLAG_SOLO)
        mixer_inserts[index] = entry

    return {
        "version": version,
        "tempo": tempo,
        "channels": channels,
        "patterns": patterns,
        "playlists": playlists,
        "track_names": track_names,
        "truncated": truncated,
        "mixer": {
            "inserts": mixer_inserts,
            # FL 25 dropped the per-channel insert byte; older versions keep it.
            "routing": any(channel["insert"] is not None for channel in channels.values()),
        },
    }


def parse_flp_song(path: str | os.PathLike[str]) -> dict:
    """Read the parts of an .flp needed to play it back.

    Returns channels (with their sample and tuning), patterns with note records
    and the playlist arrangement. Like parse_flp() this never raises: on an
    unreadable file ``ok`` is False and ``error`` explains why.

    A note is a compact list: [position, key, length, channel, velocity, pan,
    fine pitch]. Positions and lengths are in FL Studio ticks (see ``ppq``).
    """
    result: dict = {
        "ok": False,
        "error": None,
        "version": None,
        "tempo": None,
        "ppq": None,
        "channels": [],
        "patterns": [],
        "pattern_clips": [],
        "channel_clips": [],
        "mixer": None,
        # Kanaal-id's die in minstens één arrangement op de tijdlijn staan.
        # Anders dan channel_clips (het volste arrangement, voor de speler)
        # telt dit alle playlist-tabs mee.
        "used_channels": [],
        # Namen van playlist-sporen (0 = bovenste spoor), alleen die je zelf gaf.
        "track_names": {},
        "truncated": False,
    }
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        result["error"] = f"cannot read file: {exc.strerror or exc}"
        return result

    try:
        _fmt, _header_channels, ppq, start, end = _open_song(data)
        result["ppq"] = ppq
        collected = _collect_song(data, start, end)
        # A save that starts with FL 25's odd 0xAC event before its version
        # banner needs the override from the first byte; retry in that case.
        if not collected["channels"] and not collected["patterns"]:
            forced = _collect_song(data, start, end, force_fl25=True)
            if len(forced["channels"]) + len(forced["patterns"]) > 0:
                collected = forced

        result["version"] = collected["version"]
        result["tempo"] = collected["tempo"]
        result["truncated"] = collected["truncated"]
        result["mixer"] = collected["mixer"]
        channels = collected["channels"]
        patterns = collected["patterns"]

        # Channels: a readable name and whether FL can actually make sound with
        # it here. Synths and VSTs have no audio in the project file.
        major = _version_major(collected["version"])
        for iid, channel in channels.items():
            hint = f"{channel['type_hint']} {channel['generator']} {channel['label']}".lower()
            sample = channel["sample"]
            if sample and "audio clip" in hint:
                channel["kind"] = "audio_clip"
            elif sample:
                channel["kind"] = "sampler"
            else:
                channel["kind"] = "generator"
            if not channel["name"]:
                generator = channel["generator"].strip()
                label = channel["label"].strip()
                generator_ok = bool(generator) and generator.lower() not in PLUGIN_NOISE
                label_ok = bool(label) and label.lower() not in PLUGIN_NOISE
                if label_ok and major >= 25:
                    # FL 25 stores the channel's display name in this event.
                    channel["name"] = label
                elif generator_ok:
                    channel["name"] = generator
                elif label_ok:
                    channel["name"] = label
                elif sample:
                    stem = os.path.splitext(os.path.basename(sample.replace("\\", "/")))[0]
                    channel["name"] = stem or f"Channel {iid}"
                else:
                    channel["name"] = f"Channel {iid}"
            channel["volume"] = max(0.0, min(2.0, channel["volume"] / 10000.0))
            result["channels"].append(channel)
        result["channels"].sort(key=lambda item: item["iid"])

        # Patterns in pattern-number order, without the empty leftovers FL keeps.
        result["patterns"] = [
            patterns[pid] for pid in sorted(patterns) if patterns[pid]["notes"]
        ]

        result["track_names"] = collected.get("track_names") or {}
        # One project can hold several arrangements; play the fullest one.
        playlists = collected["playlists"]
        used_channels = set()
        for playlist in playlists:
            for _position, base, index, length, _track, _start, _end in playlist:
                if length > 0 and index <= base:
                    used_channels.add(index)
        result["used_channels"] = sorted(used_channels)
        arrangement = max(playlists, key=len) if playlists else []
        for position, base, index, length, reversed_track, clip_start, clip_end in arrangement:
            if length <= 0:
                continue
            track = 499 - reversed_track if reversed_track <= 499 else max(0, 198 - reversed_track)
            if index > base:
                result["pattern_clips"].append({
                    "position": position,
                    "length": length,
                    "pattern": index - base,
                    "track": track,
                })
            else:
                result["channel_clips"].append({
                    "position": position,
                    "length": length,
                    "channel": index,
                    "track": track,
                    # Startpunt in de opname (seconden), zodat een uitgeknipt
                    # stuk uit het midden van een take ook echt daar begint.
                    "start": round(clip_start, 4),
                })

        result["ok"] = True
        return result
    except (FLPError, struct.error, ValueError, IndexError) as exc:
        result["error"] = str(exc) or exc.__class__.__name__
        result["channels"] = []
        result["patterns"] = []
        result["pattern_clips"] = []
        result["channel_clips"] = []
        return result
