"""De toonsoort van een render schatten: "C# minor", "F major".

Hoe: het geluid in stukken (een STFT met numpy), elke frequentie naar zijn
toon (C, C#, … B), opgeteld over het hele nummer: een chromagram. Dat profiel
wordt vergeleken met de bekende toonsoortprofielen van Krumhansl en Kessler
voor alle 24 toonsoorten; de beste is het antwoord. De afstand tot de
tweede-beste is de zekerheid: een nummer dat tussen twee toonsoorten zweeft
(of alleen drums heeft) krijgt een lage zekerheid en dan toont DAWScanner niets.

Geen nieuwe dependency: numpy zit al in de engine. Een wav wordt zonder
soundfile gelezen als die er niet is; mp3 en flac gaan via soundfile.
"""

from __future__ import annotations

import json
import math
import struct
import sys

# Zoals muzikanten ze schrijven: Eb en Bb majeur, maar C# en F# mineur.
MAJOR_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MINOR_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
# Krumhansl–Kessler (1982): hoe "thuis" elke toon klinkt in een grote of kleine toonsoort.
MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
MIN_CONFIDENCE = 0.02     # verschil in correlatie tussen beste en tweede-beste
MIN_SCORE = 0.6           # onder deze correlatie lijkt het op geen enkele toonsoort (ruis, alleen drums)
MAX_SECONDS = 240         # de eerste 4 minuten zeggen genoeg
FFT = 8192
HOP = 4096
LOW_HZ, HIGH_HZ = 55.0, 4200.0
BASS_HZ = (40.0, 260.0)   # de bas speelt meestal de grondtoon van het akkoord
BASS_WEIGHT = 0.3         # hoe zwaar de bas meetelt bij het kiezen van de grondtoon


def short_name(key: str | None) -> str:
    """"C# minor" → "C#m", "Eb major" → "Eb"."""
    if not key:
        return ""
    tonic, _, mode = key.partition(" ")
    return f"{tonic}m" if mode == "minor" else tonic


def chroma(mono, sample_rate: int, low: float = LOW_HZ, high: float = HIGH_HZ):
    """Het chromagram (12 getallen) van een mono-signaal, tussen ``low`` en ``high`` Hz."""
    import numpy as np

    mono = np.asarray(mono, dtype=np.float32)
    if mono.size < FFT:
        return np.zeros(12)
    window = np.hanning(FFT).astype(np.float32)
    freqs = np.fft.rfftfreq(FFT, 1.0 / sample_rate)
    usable = (freqs >= low) & (freqs <= high)
    pitch = np.zeros(freqs.shape, dtype=int)
    pitch[usable] = np.round(69 + 12 * np.log2(freqs[usable] / 440.0)).astype(int) % 12
    totals = np.zeros(12)
    starts = np.arange(0, mono.size - FFT, HOP)
    for first in range(0, len(starts), 256):
        block = np.stack([mono[s:s + FFT] for s in starts[first:first + 256]]) * window
        spectrum = np.abs(np.fft.rfft(block, axis=1))
        # Per frame normaliseren: een harde kick of een luid refrein telt niet zwaarder.
        spectrum /= spectrum.max(axis=1, keepdims=True) + 1e-9
        energy = np.sqrt(spectrum[:, usable]).sum(axis=0)
        totals += np.bincount(pitch[usable], weights=energy, minlength=12)
    return totals


def best_key(profile, bass=None) -> dict:
    """De toonsoort die het best bij een chromagram past, met de zekerheid.

    ``bass``: het chromagram van alleen de lage tonen. De boventonen van de
    grondtoon maken de kwint vaak even sterk als de grondtoon zelf (Eb ↔ Bb);
    de bas speelt meestal de grondtoon en beslist dan.
    """
    import numpy as np

    profile = np.asarray(profile, dtype=float)
    if not profile.any():
        return {"key": None, "confidence": 0.0}
    share = np.zeros(12)
    if bass is not None and np.asarray(bass).sum() > 0:
        share = np.asarray(bass, dtype=float) / float(np.asarray(bass).sum())
    scores = []
    for tonic in range(12):
        rolled = np.roll(profile, -tonic)
        for mode, template in (("major", MAJOR), ("minor", MINOR)):
            names = MAJOR_NAMES if mode == "major" else MINOR_NAMES
            score = float(np.corrcoef(rolled, template)[0, 1]) + BASS_WEIGHT * float(share[tonic])
            scores.append((score, f"{names[tonic]} {mode}"))
    scores.sort(reverse=True)
    confidence = round(scores[0][0] - scores[1][0], 4)
    sure = confidence >= MIN_CONFIDENCE and scores[0][0] >= MIN_SCORE
    return {"key": scores[0][1] if sure else None, "confidence": confidence,
            "score": round(scores[0][0], 4)}


def _read_wav(path: str):
    """Een PCM- of float-wav zonder soundfile: (mono, sample_rate) of None."""
    import numpy as np

    with open(path, "rb") as handle:
        head = handle.read(12)
        if head[:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
            return None
        fmt = channels = rate = bits = None
        while True:
            chunk = handle.read(8)
            if len(chunk) < 8:
                return None
            cid, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
            if cid == b"fmt ":
                data = handle.read(size)
                fmt, channels, rate, _, _, bits = struct.unpack("<HHIIHH", data[:16])
                if fmt == 0xFFFE and size >= 26:
                    fmt = struct.unpack("<H", data[24:26])[0]
                if size & 1:
                    handle.read(1)
            elif cid == b"data":
                if not (fmt and channels and rate and bits):
                    return None
                frames = min(size // (channels * bits // 8), rate * MAX_SECONDS)
                raw = handle.read(frames * channels * bits // 8)
                break
            else:
                handle.seek(size + (size & 1), 1)
    if fmt == 3 and bits == 32:
        audio = np.frombuffer(raw, dtype="<f4")
    elif bits == 16:
        audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    elif bits == 24:
        bytes3 = np.frombuffer(raw[: len(raw) // 3 * 3], dtype=np.uint8).reshape(-1, 3)
        audio = ((bytes3[:, 0].astype(np.int32) | (bytes3[:, 1].astype(np.int32) << 8)
                  | (bytes3[:, 2].astype(np.int32) << 16)) << 8 >> 8).astype(np.float32) / 8388608
    elif bits == 32:
        audio = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648
    else:
        return None
    audio = audio[: len(audio) // channels * channels].reshape(-1, channels).mean(axis=1)
    return audio, rate


def read_audio(path: str):
    """(mono, sample_rate) van de eerste minuten, of None als het niet te lezen is."""
    try:
        import soundfile as sf

        info = sf.info(path)
        data, rate = sf.read(path, dtype="float32", always_2d=True,
                             frames=int(info.samplerate * MAX_SECONDS))
        return data.mean(axis=1), rate
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 - dan misschien wel als losse wav
        pass
    if str(path).lower().endswith((".wav", ".wave")):
        try:
            return _read_wav(path)
        except (OSError, struct.error, ValueError):
            return None
    return None


def detect(path: str) -> dict:
    """``{"key": "C# minor" | None, "confidence": 0.07}`` voor een audiobestand."""
    loaded = read_audio(path)
    if loaded is None:
        return {"key": None, "confidence": 0.0, "error": "this audio file cannot be read"}
    mono, rate = loaded
    if mono.size < rate * 5:
        return {"key": None, "confidence": 0.0, "bpm": None, "error": "too short to tell the key"}
    result = best_key(chroma(mono, rate), chroma(mono, rate, *BASS_HZ))
    # Het tempo uit dezelfde audio: voor bounces en projecten zonder tempo.
    from . import tempo

    found = tempo.detect(mono, rate)
    result["bpm"] = found["bpm"]
    return result


def main(argv: list[str]) -> int:
    """``--keys lijst.json``: elke regel uit de lijst ``[{"id": 1, "path": …}]`` → één JSON-regel."""
    with open(argv[0], encoding="utf-8") as handle:
        items = json.load(handle)
    for item in items:
        try:
            result = detect(item["path"])
        except Exception as exc:  # noqa: BLE001 - één bestand mag de rest niet stoppen
            result = {"key": None, "confidence": 0.0, "error": f"{type(exc).__name__}: {exc}"}
        print(json.dumps({"id": item["id"], **result}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
