"""Een render nakijken voordat je hem verstuurt: stil, clipt hij, of is hij heel kort?

Alleen de standaardbibliotheek: een wav (PCM 16/24/32-bit of 32-bit float)
wordt rechtstreeks gelezen. Voor snelheid kijkt de controle naar blokken
verspreid over het hele bestand in plaats van naar elke sample; dat is genoeg
om een lege acapella, een kapotte render of hard clippen te vangen.

Wat niet te lezen is (mp3, een raar wav-formaat) geeft ``None``: geen
controle, ook geen valse waarschuwing.
"""

from __future__ import annotations

import array
import math
import os
import struct
import sys

SILENT_DB = -60.0        # piek onder -60 dBFS: in de praktijk stil
CLIP_LEVEL = 0.999       # |sample| op of boven dit niveau telt als clip
CLIP_SHARE = 0.001       # meer dan 0,1% van de samples op het plafond: hoorbaar clippen
SHORT_SECONDS = 3.0      # korter dan dit is geen nummer
BLOCKS = 64              # aantal stukken verspreid over het bestand
BLOCK_FRAMES = 4096      # frames per stuk


def _chunks(handle):
    """De chunks van een RIFF/WAVE-bestand: (id, start, grootte)."""
    header = handle.read(12)
    if len(header) < 12 or header[:4] not in (b"RIFF", b"RF64") or header[8:12] != b"WAVE":
        return
    while True:
        head = handle.read(8)
        if len(head) < 8:
            return
        cid, size = head[:4], struct.unpack("<I", head[4:])[0]
        start = handle.tell()
        yield cid, start, size
        handle.seek(start + size + (size & 1))


def _samples(raw: bytes, bits: int, fmt: int):
    """Bytes naar een rij getallen tussen -1 en 1 (als array, snel in C)."""
    if fmt == 3 and bits == 32:
        values = array.array("f", raw[: len(raw) - len(raw) % 4])
        scale = 1.0
    elif bits == 16:
        values = array.array("h", raw[: len(raw) - len(raw) % 2])
        scale = 32768.0
    elif bits == 24:
        usable = raw[: len(raw) - len(raw) % 3]
        # De bovenste twee bytes van elke 24-bit sample zijn een 16-bit sample.
        top = bytearray(len(usable) // 3 * 2)
        top[0::2] = usable[1::3]
        top[1::2] = usable[2::3]
        values = array.array("h", bytes(top))
        scale = 32768.0
    elif bits == 32 and fmt == 1:
        values = array.array("i", raw[: len(raw) - len(raw) % 4])
        scale = 2147483648.0
    else:
        return None, 1.0
    if sys.byteorder != "little":
        values.byteswap()
    return values, scale


def analyze(path: str) -> dict | None:
    """``{"seconds", "peak_db", "rms_db", "clip_share"}`` of None als het geen leesbare wav is."""
    if not str(path).lower().endswith((".wav", ".wave")) or not os.path.isfile(path):
        return None
    try:
        with open(path, "rb") as handle:
            fmt = channels = rate = bits = None
            data_start = data_size = None
            for cid, start, size in _chunks(handle):
                if cid == b"fmt " and size >= 16:
                    handle.seek(start)
                    fmt, channels, rate, _, _, bits = struct.unpack("<HHIIHH", handle.read(16))
                    if fmt == 0xFFFE and size >= 26:  # WAVE_FORMAT_EXTENSIBLE: het echte formaat staat verderop
                        handle.seek(start + 24)
                        fmt = struct.unpack("<H", handle.read(2))[0]
                elif cid == b"data":
                    data_start, data_size = start, size
                    break
            if not (fmt and channels and rate and bits and data_start is not None):
                return None
            frame = channels * bits // 8
            if frame <= 0:
                return None
            data_size = min(data_size, max(0, os.path.getsize(path) - data_start))
            frames = data_size // frame
            seconds = frames / rate
            if frames == 0:
                return {"seconds": 0.0, "peak_db": None, "rms_db": None, "clip_share": 0.0}
            peak = 0.0
            squares = 0.0
            count = 0
            clipped = 0
            block = min(BLOCK_FRAMES, frames)
            starts = sorted({int(i * (frames - block) / max(1, BLOCKS - 1)) for i in range(BLOCKS)})
            for first in starts:
                handle.seek(data_start + first * frame)
                values, scale = _samples(handle.read(block * frame), bits, fmt)
                if values is None:
                    return None
                if not len(values):
                    continue
                high = max(abs(max(values)), abs(min(values))) / scale
                peak = max(peak, high)
                limit = CLIP_LEVEL * scale
                if high >= CLIP_LEVEL:
                    clipped += sum(1 for value in values if abs(value) >= limit)
                step = values[::8]  # elke achtste: genoeg voor een gemiddeld niveau
                squares += sum(value * value for value in step) / (scale * scale)
                count += len(step)
            total = len(starts) * block * channels
    except (OSError, struct.error, ValueError):
        return None

    def db(value: float) -> float | None:
        return round(20 * math.log10(value), 1) if value > 0 else None

    rms = math.sqrt(squares / count) if count else 0.0
    return {
        "seconds": round(seconds, 2),
        "peak_db": db(peak),
        "rms_db": db(rms),
        "clip_share": round(clipped / total, 5) if total else 0.0,
    }


def problems(path: str, label: str | None = None) -> list[str]:
    """Wat je moet weten voordat je deze render verstuurt, in gewone zinnen."""
    info = analyze(path)
    if info is None:
        return []
    name = label or os.path.basename(path)
    found = []
    if info["peak_db"] is None or info["peak_db"] < SILENT_DB:
        found.append(f"{name} is silent")
    elif info["clip_share"] > CLIP_SHARE:
        found.append(f"{name} clips ({info['clip_share'] * 100:.1f}% of the samples at full level)")
    if 0 < info["seconds"] < SHORT_SECONDS:
        found.append(f"{name} is only {info['seconds']:.1f} s long")
    return found


def check_output(path: str) -> list[str]:
    """Een render nakijken: één bestand, of elke wav in een map (losse sporen, stems)."""
    if not path:
        return []
    if os.path.isdir(path):
        found = []
        silent = []
        for name in sorted(os.listdir(path)):
            full = os.path.join(path, name)
            for problem in problems(full):
                # Losse sporen: een stil spoor is normaal (een spoor zonder geluid op
                # dat stuk); alleen als ALLES stil is, is er iets mis.
                (silent if problem.endswith("is silent") else found).append(problem)
        wavs = [n for n in os.listdir(path) if n.lower().endswith((".wav", ".wave"))]
        if wavs and len(silent) == len(wavs):
            found.insert(0, "every file in this render is silent")
        elif silent:
            found.append(f"{len(silent)} of {len(wavs)} files are silent")
        return found
    return problems(path)
