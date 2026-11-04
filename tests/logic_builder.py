"""Bouwt een klein Logic-ProjectData volgens het formaat in logic_arrange.py.

Geen echte projecten in de tests: alleen de structuur die de lezer verwacht
(chunks met omgekeerde tags, AuFl/AuRg/EvSq), met bekende waarden.
"""

import plistlib
import os


def _head(object_id: int, sub: int = 0) -> bytes:
    return (b"\x01\x00\x0b\x00\x00\x00" + object_id.to_bytes(4, "little")
            + sub.to_bytes(4, "little") + b"\xff" * 4 + b"\x02\x00\x00\x00\x01\x00")


def _chunk(tag: str, head: bytes, payload: bytes) -> bytes:
    assert len(head) == 24
    return tag[::-1].encode("latin1") + head + len(payload).to_bytes(8, "little") + payload


def audio_file(object_id: int, name: str, folder: str = "Audio Files",
               rate: int = 44100, channels: int = 2) -> bytes:
    text = name.encode("utf-16-le")
    payload = (b"\xe8\x03\x00\x00\xe8\x03\x00\x00" + (len(name)).to_bytes(2, "little") + text
               + b"LFUA" + b"\x00" * 134 + folder.encode() + b"\x00" * 120
               + b"EVAW" + b"\x00" * 0x10 + rate.to_bytes(4, "little") + bytes([channels, 0])
               + b"\x00" * 40)
    return _chunk("AuFl", _head(object_id), payload)


def region(file_id: int, number: int, offset: int, length: int, name: str) -> bytes:
    payload = bytearray(0x4c + len(name) + 40)
    payload[6:12] = offset.to_bytes(6, "little")
    payload[22:28] = length.to_bytes(6, "little")
    payload[0x4a:0x4c] = len(name).to_bytes(2, "little")
    payload[0x4c:0x4c + len(name)] = name.encode()
    return _chunk("AuRg", _head(file_id, number), bytes(payload))


def placement(position: int, track: int, file_id: int, number: int, strip: int | None = None) -> bytes:
    first = b"\x24\x00\x00\x00" + position.to_bytes(4, "little") + b"\x00" * 8
    ref = (strip if strip is not None else 88 + 4 * track).to_bytes(4, "little") + track.to_bytes(2, "little") + b"\x00\x89" + b"\x00" * 8
    link = b"\xff\xff\xff\xff\x00\x00\x00\xbc" + number.to_bytes(4, "little") + file_id.to_bytes(4, "little")
    return first + ref + link


def strip(object_id: int, name: str, channel: int) -> bytes:
    """Kanaalstrook in de mixer (Envi): naam en het audiokanaal waar hij op zit."""
    payload = bytearray(450)
    payload[0:2] = b"\xc0\x06"
    raw = name.encode()
    payload[0x9E:0xA0] = len(raw).to_bytes(2, "little")
    payload[0xA0:0xA0 + len(raw)] = raw
    payload[0xA0 + len(raw) + (len(raw) & 1)] = channel
    return _chunk("Envi", _head(object_id), bytes(payload))


def channel(number: int, level: float, pan: int = 64) -> bytes:
    """Audiokanaal (AuCO): fader als MIDI-waarde (90 = 0 dB) en pan 0-127."""
    payload = bytearray(269)
    payload[4] = 0x40
    payload[6:8] = (number - 1).to_bytes(2, "little")
    payload[0x3C:0x3C + 8 + len(str(number))] = f" Audio {number}".encode()
    payload[0x55] = int(level)
    payload[0x59] = pan
    payload[0x74:0x78] = int(level * 2 ** 24).to_bytes(4, "little")
    return _chunk("AuCO", _head(0x24 + number - 1), bytes(payload))


def tempo_event(position: int, bpm: float) -> bytes:
    event = bytearray(32)
    event[0] = 0x60
    event[4:8] = position.to_bytes(4, "little")
    event[16:20] = int(round(bpm * 10000)).to_bytes(4, "little")
    return bytes(event)


def project_data(files, regions, placements, bpm: float = 96.0, mixer: bytes = b"") -> bytes:
    body = mixer + b"".join(audio_file(*f) for f in files)
    body += b"".join(region(*r) for r in regions)
    body += _chunk("EvSq", _head(0), tempo_event(38400, bpm))
    body += _chunk("EvSq", _head(4), b"".join(placement(*p) for p in placements) + b"\xf1" + b"\x00" * 15)
    return b"\x23\x47\xc0\xab" + b"\x00" * 20 + body


def write_project(folder: str, name: str, data: bytes, metadata: dict | None = None) -> str:
    bundle = os.path.join(folder, f"{name}.logicx")
    os.makedirs(os.path.join(bundle, "Alternatives", "000"), exist_ok=True)
    with open(os.path.join(bundle, "Alternatives", "000", "ProjectData"), "wb") as fh:
        fh.write(data)
    if metadata is not None:
        with open(os.path.join(bundle, "Alternatives", "000", "MetaData.plist"), "wb") as fh:
            plistlib.dump(metadata, fh)
    return bundle
