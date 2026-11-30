"""Build tiny but structurally valid FLP files for the test suite."""

from __future__ import annotations

import struct


def varint(value: int) -> bytes:
    out = bytearray()
    while True:
        chunk = value & 0x7F
        value >>= 7
        if value:
            out.append(chunk | 0x80)
        else:
            out.append(chunk)
            return bytes(out)


def event(event_id: int, payload: bytes = b"") -> bytes:
    if event_id < 64:
        expected = 1
    elif event_id < 128:
        expected = 2
    elif event_id < 192:
        expected = 4
    else:
        expected = None
    if expected is not None and len(payload) != expected:
        raise ValueError(f"event {event_id} verwacht {expected} bytes, kreeg {len(payload)}")
    head = bytes([event_id])
    if event_id >= 192:
        head += varint(len(payload))
    return head + payload


def text(value: str) -> bytes:
    return (value + "\x00").encode("utf-16-le")


def ascii_text(value: str) -> bytes:
    return value.encode("ascii") + b"\x00"


def build_flp(events: list[bytes], ppq: int = 96, channels: int = 3) -> bytes:
    payload = b"".join(events)
    header = struct.pack("<HHH", 0, channels, ppq)
    return b"FLhd" + struct.pack("<I", 6) + header + b"FLdt" + struct.pack("<I", len(payload)) + payload


def fl25_patch(value: bytes = b"\x01\x01\x00") -> bytes:
    """FL 25's opcode 172: id byte plus three raw bytes, without a size prefix."""
    return bytes([172]) + value


def note_blob(notes) -> bytes:
    """Pack (position, key, length, channel, velocity, pan) into note records."""
    out = bytearray()
    for position, key, length, channel, velocity, pan in notes:
        out += struct.pack(
            "<IHHIHHBBBBBBBB",
            position, 0, channel, length, key, 0,
            120, 0, 0, 0, pan, velocity, 128, 128,
        )
    return bytes(out)


def channel_events(
    iid: int,
    *,
    name: str | None = None,
    sample: str | None = None,
    generator: str | None = None,
    type_hint: str | None = None,
    root: int | None = None,
    fine: int | None = None,
    volume: int | None = None,
    pan: int | None = None,
    insert: int | None = None,
    enabled: bool | None = None,
    name_event: int = 192,
) -> list[bytes]:
    events = [event(64, struct.pack("<H", iid))]
    if enabled is not None:
        events.append(event(0, bytes([1 if enabled else 0])))
    if insert is not None:
        events.append(event(22, struct.pack("<b", insert)))
    if name is not None:
        events.append(event(name_event, text(name)))
    if sample is not None:
        events.append(event(196, text(sample)))
    if generator is not None:
        events.append(event(201, text(generator)))
    if type_hint is not None:
        events.append(event(203, text(type_hint)))
    if root is not None:
        events.append(event(135, struct.pack("<I", root)))
    if fine is not None:
        events.append(event(142, struct.pack("<i", fine)))
    if volume is not None or pan is not None:
        levels = struct.pack("<iI", 6400 if pan is None else pan, 10000 if volume is None else volume)
        events.append(event(219, levels))
    return events


def pattern_events(
    pattern_id: int, *, name: str | None = None, notes=(), note_event: int = 224
) -> list[bytes]:
    events = [event(65, struct.pack("<H", pattern_id))]
    if name is not None:
        events.append(event(193, text(name)))
    if notes:
        events.append(event(note_event, note_blob(notes)))
    return events


def mixer_events(inserts, *, base: int = 0, slots: int = 10) -> list[bytes]:
    """Mixer section: one block per insert plus the parameter event.

    ``inserts`` must be in insert order starting at 0 (FL writes the blocks
    that way) and looks like::

        {"index": 2, "volume": 6400, "pan": -3200,
         "effects": ((0, "Fruity Limiter"), (2, "Fruity Parametric EQ 2"))}

    ``base`` is the offset FL 25 adds to the packed insert/slot uint16.
    """
    events = []
    for insert in inserts:
        events.append(event(236, struct.pack("<3i", 0, insert.get("flags", 0x4C), 0)))
        if insert.get("name"):
            events.append(event(204, text(insert["name"])))
        for slot, name in insert.get("effects", ()):
            events.append(event(201, text(name)))
            events.append(event(212, struct.pack("<13i", insert["index"], slot, 2, *([0] * 10))))
        for slot, name in insert.get("vst_effects", ()):
            events.append(event(201, text("Fruity Wrapper")))
            events.append(event(212, struct.pack("<13i", insert["index"], slot, 2, *([0] * 10))))
            events.append(event(203, text(name)))
        if "routes" in insert:
            # Eén byte per doel-insert (0 = master); FL 25 laat de nullen aan het eind weg.
            targets = insert["routes"]
            size = (max(targets) + 1 if targets else 1) if insert.get("trimmed") else 127
            events.append(event(235, bytes(1 if i in targets else 0 for i in range(size))))

    payload = bytearray()

    def record(param: int, insert: int, slot: int, value: int) -> None:
        channel_data = base + insert * 64 + slot
        payload.extend(
            b"\x00" * 4 + bytes([param, 0x1F]) + struct.pack("<H", channel_data)
            + struct.pack("<i", value)
        )

    for insert in inserts:
        for slot in range(slots):
            record(0, insert["index"], slot, 1)
            record(1, insert["index"], slot, 12800)
    for insert in inserts:
        for target, level in insert.get("send_levels", {}).items():
            record(64 + target, insert["index"], 0, level)
    for insert in inserts:
        record(192, insert["index"], 0, insert.get("volume", 12800))
        record(193, insert["index"], 0, insert.get("pan", 0))
        record(194, insert["index"], 0, insert.get("separation", 0))
    events.append(event(225, bytes(payload)))
    return events


def playlist_event(clips, record_size: int = 60) -> bytes:
    """clips: dicts with position, length, track and pattern or channel."""
    payload = bytearray()
    for clip in clips:
        index = clip["pattern"] + 20480 if "pattern" in clip else clip["channel"]
        record = struct.pack(
            "<IHHIHH",
            clip["position"], 20480, index, clip["length"], 499 - clip.get("track", 0), 0,
        )
        record += b"\x78\x00" + struct.pack("<H", 64) + b"\x40\x64\x80\x80"
        trim_start, trim_end = clip.get("trim", (0.0, 0.0))
        record += struct.pack("<ff", float(trim_start), float(trim_end))
        if record_size == 80:
            record += struct.pack("<I", clip.get("id", 0)) + b"\x00" * 28
            record += struct.pack("<d", 1.0) + b"\x00" * 8
        elif record_size == 60:
            record += b"\x00" * 28
        payload += record
    return event(233, bytes(payload))


def song_blob(
    *,
    title: str = "Speelbaar nummer",
    tempo: float = 128.0,
    version: str = "20.9.2.2963",
    ppq: int = 96,
    channels=(),
    patterns=(),
    playlist=None,
    playlists=None,
    note_event: int = 224,
    fl25: bool = False,
    mixer=None,
    mixer_base: int = 0,
    track_names=None,
) -> bytes:
    """Build a project with channels, patterns and a playlist for player tests.

    ``playlist`` is het arrangement voor de speler; ``playlists`` schrijft
    meerdere arrangementen (losse playlist-events), zoals FL's playlist-tabs.
    """
    events = [
        event(199, ascii_text(version)),
        event(156, struct.pack("<I", round(tempo * 1000))),
        event(194, text(title)),
    ]
    if fl25:
        events.append(fl25_patch())
    for pattern in patterns:
        events.extend(pattern_events(
            pattern["id"],
            name=pattern.get("name"),
            notes=pattern.get("notes", ()),
            note_event=note_event,
        ))
    for channel in channels:
        events.extend(channel_events(channel["iid"], **{
            key: channel[key] for key in
            ("name", "sample", "generator", "type_hint", "root", "fine", "volume", "pan",
             "insert", "enabled")
            if key in channel
        }, name_event=203 if fl25 else 192))
    major = 25 if fl25 else 21 if version.startswith(("21.", "22.", "23.", "24.")) else 20
    size = 80 if major >= 25 else 60 if major >= 21 else 32
    if playlist is not None:
        events.append(playlist_event(playlist, size))
    for extra in playlists or ():
        events.append(playlist_event(extra, size))
    # Playlist-sporen: een data-event per spoor (nummer 1-based), met een naam als die er is.
    for number, name in sorted((track_names or {}).items()):
        events.append(event(238, struct.pack("<I", number + 1) + bytes(66)))
        if name:
            events.append(event(239, text(name)))
    if mixer:
        events.extend(mixer_events(mixer, base=mixer_base))
    return build_flp(events, ppq=ppq, channels=len(channels))


def project_blob(
    *,
    title: str = "Test Track",
    tempo: float = 128.0,
    version: str = "20.9.2.2963",
    plugins: tuple[str, ...] = ("Serum",),
    samples: tuple[str, ...] = (),
    vst_dlls: tuple[str, ...] = (),
    author: str = "Tester",
    genre: str = "Techno",
    comments: str = "",
    extra_text_events: tuple[str, ...] = (),
) -> bytes:
    events = [
        event(199, ascii_text(version)),
        event(156, struct.pack("<I", round(tempo * 1000))),
        event(194, text(title)),
        event(207, text(author)) if author else b"",
        event(206, text(genre)) if genre else b"",
    ]
    if comments:
        events.append(event(195, text(comments)))
    for plugin in plugins:
        events.append(event(201, text(plugin)))
    for name in extra_text_events:
        events.append(event(203, text(name)))
    for path in samples:
        events.append(event(196, text(path)))
    for dll in vst_dlls:
        events.append(event(224, dll.encode("latin-1") + b"\x00"))
    return build_flp([item for item in events if item])
