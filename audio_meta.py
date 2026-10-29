"""Speelduur van audiobestanden, zonder externe tools of dependencies.

Alleen de kop van een bestand wordt gelezen, dus dit werkt ook over een
netwerkshare zonder een heel nummer over te halen:

* WAV: de fmt- en data-chunk geven de duur exact.
* MP3: een Xing/Info- of VBRI-kop geeft het aantal frames; zonder zo'n kop
  wordt de duur geschat uit de bitrate van het eerste frame en de bestandsgrootte.

Bestanden waarvan de kop niet klopt (corrupt, of een andere codec in een
.wav-wrapper) geven None: dan is de lengte onbekend en telt het bestand niet
mee met de lengtefilter.
"""

from __future__ import annotations

import os

# Bitrate-tabellen per (MPEG-versie, layer); index 0 en 15 zijn ongeldig.
BITRATES = {
    (1, 1): [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
    (1, 2): [0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
    (1, 3): [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    (2, 1): [0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
    (2, 2): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
    (2, 3): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
SAMPLE_RATES = {
    1: [44100, 48000, 32000],
    2: [22050, 24000, 16000],
    25: [11025, 12000, 8000],
}
WAV_EXTS = {".wav", ".wave"}
MP3_EXTS = {".mp3"}
SUPPORTED_EXTS = WAV_EXTS | MP3_EXTS


def _frame_info(header: bytes) -> dict | None:
    """Lees één MPEG-audioframe-kop; None als dit geen geldige kop is."""
    if len(header) < 4 or header[0] != 0xFF or (header[1] & 0xE0) != 0xE0:
        return None
    version_bits = (header[1] >> 3) & 0x03
    layer_bits = (header[1] >> 1) & 0x03
    if version_bits == 1 or layer_bits == 0:
        return None
    version = {0: 25, 2: 2, 3: 1}[version_bits]
    layer = {1: 3, 2: 2, 3: 1}[layer_bits]
    bitrate_index = (header[2] >> 4) & 0x0F
    rate_index = (header[2] >> 2) & 0x03
    padding = (header[2] >> 1) & 0x01
    if bitrate_index in (0, 15) or rate_index == 3:
        return None
    bitrate = BITRATES[(1 if version == 1 else 2, layer)][bitrate_index] * 1000
    rate = SAMPLE_RATES[version][rate_index]
    if not bitrate or not rate:
        return None
    if layer == 1:
        samples = 384
    elif layer == 2:
        samples = 1152
    else:
        samples = 1152 if version == 1 else 576
    length = int((samples / 8 * bitrate) / rate) + padding
    return {
        "version": version,
        "layer": layer,
        "bitrate": bitrate,
        "rate": rate,
        "samples": samples,
        "mono": (header[3] >> 6) == 3,
        "length": max(length, 4),
    }


def _find_frame(buf: bytes) -> int | None:
    """Zoek de eerste frame-kop die door een tweede frame gevolgd wordt."""
    start = 0
    while True:
        index = buf.find(b"\xff", start)
        if index < 0 or index + 4 > len(buf):
            return None
        info = _frame_info(buf[index:index + 4])
        if info is not None:
            nxt = index + info["length"]
            if nxt + 4 > len(buf) or _frame_info(buf[nxt:nxt + 4]) is not None:
                return index
        start = index + 1


def _wav_duration(path: str, size: int | None = None) -> float | None:
    try:
        total = size if size is not None else os.path.getsize(path)
    except OSError:
        return None
    try:
        with open(path, "rb") as fh:
            head = fh.read(12)
            if len(head) < 12 or head[:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
                return None
            byte_rate = None
            data_size = None
            data_offset = None
            pos = 12
            for _ in range(256):
                fh.seek(pos)
                chunk = fh.read(8)
                if len(chunk) < 8:
                    break
                chunk_id = chunk[:4]
                chunk_size = int.from_bytes(chunk[4:8], "little")
                if chunk_id == b"fmt ":
                    body = fh.read(min(chunk_size, 40))
                    if len(body) >= 12:
                        byte_rate = int.from_bytes(body[8:12], "little")
                    if byte_rate in (None, 0) and len(body) >= 16:
                        channels = int.from_bytes(body[2:4], "little")
                        rate = int.from_bytes(body[4:8], "little")
                        bits = int.from_bytes(body[14:16], "little")
                        byte_rate = channels * rate * max(bits, 8) // 8
                elif chunk_id == b"data":
                    data_offset = pos + 8
                    data_size = chunk_size
                    break
                pos += 8 + chunk_size + (chunk_size & 1)
            if not byte_rate:
                return None
            if data_offset is None:
                if total <= 44:
                    return None
                return (total - 44) / byte_rate
            if data_size in (0, 0xFFFFFFFF):
                data_size = max(0, total - data_offset)
            if data_size <= 0:
                return None
            return data_size / byte_rate
    except OSError:
        return None


def _mp3_duration(path: str, size: int | None = None) -> float | None:
    try:
        total = size if size is not None else os.path.getsize(path)
    except OSError:
        return None
    try:
        with open(path, "rb") as fh:
            head = fh.read(10)
            start = 0
            if len(head) == 10 and head[:3] == b"ID3":
                tag_size = (
                    ((head[6] & 0x7F) << 21)
                    | ((head[7] & 0x7F) << 14)
                    | ((head[8] & 0x7F) << 7)
                    | (head[9] & 0x7F)
                )
                start = 10 + tag_size
                if head[5] & 0x10:
                    start += 10
            if start >= total:
                return None
            fh.seek(start)
            buf = fh.read(8192)
    except OSError:
        return None
    offset = _find_frame(buf)
    if offset is None:
        return None
    info = _frame_info(buf[offset:offset + 4])
    if info is None:
        return None
    # Xing/Info staat na de kop en de side-info van het eerste frame.
    side = (17 if info["mono"] else 32) if info["version"] == 1 else (9 if info["mono"] else 17)
    tag_at = offset + 4 + side
    tag = buf[tag_at:tag_at + 4]
    if tag in (b"Xing", b"Info"):
        flags = int.from_bytes(buf[tag_at + 4:tag_at + 8], "big")
        frames = int.from_bytes(buf[tag_at + 8:tag_at + 12], "big") if flags & 0x01 else 0
        if frames:
            return frames * info["samples"] / info["rate"]
    vbri_at = offset + 4 + 32
    if buf[vbri_at:vbri_at + 4] == b"VBRI":
        frames = int.from_bytes(buf[vbri_at + 14:vbri_at + 18], "big")
        if frames:
            return frames * info["samples"] / info["rate"]
    audio_bytes = max(0, total - start)
    if not audio_bytes:
        return None
    return audio_bytes * 8 / info["bitrate"]


def measure(path: str, size: int | None = None) -> tuple[float | None, str | None]:
    """Geef (duur in seconden, formaat) voor een wav- of mp3-bestand."""
    ext = os.path.splitext(path)[1].lower()
    if ext in WAV_EXTS:
        return _wav_duration(path, size), "wav"
    if ext in MP3_EXTS:
        return _mp3_duration(path, size), "mp3"
    return None, ext.lstrip(".") or None
