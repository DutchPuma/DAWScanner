"""Project Revival: stille kanalen hoorbaar maken met synths of VST3-instrumenten."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .model import ChannelInfo, NoteEvent

DRUM_WORDS = (
    "kick",
    "bass drum",
    "snare",
    "clap",
    "hihat",
    "hi-hat",
    "hat",
    "cymbal",
    "tom",
    "rim",
    "shaker",
    "perc",
    "clave",
    "cowbell",
    "drum",
)
BASS_WORDS = ("bass", "sub", "boobass", "808")
PAD_WORDS = ("pad", "string", "choir", "atmos", "texture", "harmor")
PLUCK_WORDS = ("pluck", "guitar", "harp", "pizz")
KEYS_WORDS = ("piano", "keys", "key", "organ", "rhodes", "wurli", "epiano")
BELL_WORDS = ("bell", "mallet", "marimba", "vibe", "glass", "celesta")
LEAD_WORDS = ("lead", "saw", "flex", "sytrus", "3xosc", "3x osc", "gms", "square", "supersaw")

MAX_NOTE_SECONDS = 6.0
MIN_NOTE_SECONDS = 0.03


def _words(channel: ChannelInfo) -> str:
    return f"{channel.name} {channel.plugin_name or ''}".casefold()


def classify(channel: ChannelInfo) -> str:
    """Kiest een synthfamilie op basis van kanaal- en pluginnamen."""
    words = _words(channel)
    if any(word in words for word in DRUM_WORDS):
        return "drum"
    if "808" in words and "bass" not in words:
        return "drum" if "kick" in words or "drum" in words else "bass"
    if any(word in words for word in BASS_WORDS):
        return "bass"
    if any(word in words for word in PAD_WORDS):
        return "pad"
    if any(word in words for word in PLUCK_WORDS):
        return "pluck"
    if any(word in words for word in KEYS_WORDS):
        return "keys"
    if any(word in words for word in BELL_WORDS):
        return "bell"
    if any(word in words for word in LEAD_WORDS):
        return "lead"
    return "lead"


def drum_type(channel: ChannelInfo) -> str:
    words = _words(channel)
    if "kick" in words or "bass drum" in words or "808" in words:
        return "kick"
    if "snare" in words:
        return "snare"
    if "clap" in words:
        return "clap"
    if "open" in words and "hat" in words:
        return "openhat"
    if "hat" in words or "hihat" in words or "hi-hat" in words:
        return "hat"
    if "cymbal" in words or "ride" in words or "crash" in words:
        return "cymbal"
    if "tom" in words:
        return "tom"
    if "rim" in words:
        return "rim"
    if "shaker" in words:
        return "shaker"
    return "perc"


def family_label(channel: ChannelInfo) -> str:
    family = classify(channel)
    if family == "drum":
        return f"drum · {drum_type(channel)}"
    return f"synth · {family}"


def default_hold(channel: ChannelInfo) -> float:
    """Lengte voor step-sequencer-noten zonder expliciete duur."""
    family = classify(channel)
    if family == "drum":
        return 0.22
    return {
        "bass": 0.45,
        "pad": 1.2,
        "pluck": 0.3,
        "keys": 0.6,
        "bell": 0.9,
    }.get(family, 0.4)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _frequency(key: int, fine_cents: float = 0.0) -> float:
    key = max(0, min(127, int(key)))
    return 440.0 * 2.0 ** ((key - 69 + fine_cents / 100.0) / 12.0)


def _envelope(
    length: int,
    sample_rate: int,
    hold_seconds: float,
    attack: float,
    decay: float,
    sustain: float,
    release: float,
) -> np.ndarray:
    if length <= 0:
        return np.zeros(0, dtype=np.float32)
    attack_samples = max(1, int(attack * sample_rate))
    decay_samples = max(1, int(decay * sample_rate))
    hold_samples = min(length, max(1, int(hold_seconds * sample_rate)))
    attack_end = min(hold_samples, attack_samples)
    decay_end = min(hold_samples, attack_end + decay_samples)

    env = np.zeros(length, dtype=np.float64)
    if attack_end > 0:
        env[:attack_end] = np.linspace(0.0, 1.0, attack_end, endpoint=False)
    if decay_end > attack_end:
        env[attack_end:decay_end] = 1.0 + (sustain - 1.0) * np.linspace(
            0.0, 1.0, decay_end - attack_end, endpoint=False
        )
    if hold_samples > decay_end:
        env[decay_end:hold_samples] = sustain
    if length > hold_samples:
        release_samples = length - hold_samples
        release_level = float(env[hold_samples - 1]) if hold_samples > 0 else sustain
        env[hold_samples:] = release_level * np.linspace(1.0, 0.0, release_samples) ** 1.6
    fade = min(length, max(1, int(0.003 * sample_rate)))
    env[:fade] *= np.linspace(0.0, 1.0, fade)
    env[-fade:] *= np.linspace(1.0, 0.0, fade)
    return env.astype(np.float32)


def _oscillator(
    shape: str,
    frequency: float,
    length: int,
    sample_rate: int,
    cutoff: float,
    detune_cents: float = 0.0,
) -> np.ndarray:
    if length <= 0:
        return np.zeros(0, dtype=np.float32)
    frequency = max(8.0, float(frequency))
    frequency *= 2.0 ** (detune_cents / 1200.0)
    time = np.arange(length, dtype=np.float64) / sample_rate
    phase = 2.0 * math.pi * frequency * time
    harmonics = max(1, min(48, int(cutoff / frequency) if cutoff > 0 else 1))
    output = np.zeros(length, dtype=np.float64)
    if shape == "sine":
        output = np.sin(phase)
    elif shape == "triangle":
        for harmonic in range(1, harmonics + 1, 2):
            sign = 1.0 if (harmonic // 2) % 2 == 0 else -1.0
            output += sign * np.sin(phase * harmonic) / (harmonic * harmonic)
    elif shape == "square":
        for harmonic in range(1, harmonics + 1, 2):
            output += np.sin(phase * harmonic) / harmonic
    else:  # saw
        for harmonic in range(1, harmonics + 1):
            output += ((-1.0) ** (harmonic + 1)) * np.sin(phase * harmonic) / harmonic
    peak = float(np.max(np.abs(output))) if output.size else 0.0
    if peak > 1e-12:
        output /= peak
    return output.astype(np.float32)


def _bell_partials(frequency: float, length: int, sample_rate: int) -> np.ndarray:
    time = np.arange(length, dtype=np.float64) / sample_rate
    output = np.zeros(length, dtype=np.float64)
    partials = ((1.0, 0.8), (2.01, 0.35), (2.76, 0.3), (4.07, 0.18), (5.43, 0.12))
    for ratio, gain in partials:
        output += gain * np.sin(2.0 * math.pi * frequency * ratio * time)
    peak = float(np.max(np.abs(output))) if output.size else 0.0
    if peak > 1e-12:
        output /= peak
    return output.astype(np.float32)


def _width_mix(left: np.ndarray, right: np.ndarray, width: float) -> np.ndarray:
    mono = 0.5 * (left + right)
    side = 0.5 * (left - right) * _clamp(width, 0.0, 1.0)
    return np.column_stack([mono + side, mono - side]).astype(np.float32)


def _synth_family(
    family: str,
    frequency: float,
    hold_seconds: float,
    sample_rate: int,
    seed: int,
) -> np.ndarray:
    if family == "bass":
        attack, decay, sustain, release = 0.005, 0.16, 0.58, 0.12
        cutoff, shape, width = 950.0, "saw", 0.08
    elif family == "pad":
        attack, decay, sustain, release = 0.35, 0.55, 0.78, 0.85
        cutoff, shape, width = 2600.0, "saw", 0.55
    elif family == "pluck":
        attack, decay, sustain, release = 0.002, 0.16, 0.0, 0.22
        cutoff, shape, width = 3200.0, "triangle", 0.12
    elif family == "keys":
        attack, decay, sustain, release = 0.004, 0.35, 0.32, 0.28
        cutoff, shape, width = 3600.0, "sine", 0.2
    elif family == "bell":
        attack, decay, sustain, release = 0.002, 1.2, 0.0, 0.7
        cutoff, shape, width = 7000.0, "sine", 0.28
    else:  # lead
        attack, decay, sustain, release = 0.008, 0.2, 0.62, 0.24
        cutoff, shape, width = 4200.0, "saw", 0.3

    total = hold_seconds + release
    length = max(1, int(total * sample_rate))
    if family == "bell":
        base = _bell_partials(frequency, length, sample_rate)
        left = base
        right = base
    else:
        left = _oscillator(shape, frequency, length, sample_rate, cutoff, -7.0)
        right = _oscillator(shape, frequency, length, sample_rate, cutoff, 7.0)
        if family in ("bass", "lead", "keys"):
            sub = _oscillator("sine", frequency * 0.5, length, sample_rate, 800.0)
            left = 0.78 * left + 0.22 * sub
            right = 0.78 * right + 0.22 * sub
        if family == "lead":
            square = _oscillator("square", frequency, length, sample_rate, cutoff * 0.8)
            left = 0.8 * left + 0.2 * square
            right = 0.8 * right + 0.2 * square
        if family == "pad":
            fifth_l = _oscillator("saw", frequency * 1.5, length, sample_rate, cutoff * 0.8, -4.0)
            fifth_r = _oscillator("saw", frequency * 1.5, length, sample_rate, cutoff * 0.8, 4.0)
            left = 0.75 * left + 0.25 * fifth_l
            right = 0.75 * right + 0.25 * fifth_r

    env = _envelope(length, sample_rate, hold_seconds, attack, decay, sustain, release)
    audio = _width_mix(left * env, right * env, width)
    if family == "pluck":
        # Een korte klik maakt plucks ook op kleine speakers hoorbaar.
        rng = np.random.default_rng(seed)
        click = rng.normal(0.0, 1.0, min(length, int(0.006 * sample_rate))).astype(np.float32)
        fade = np.linspace(1.0, 0.0, len(click), dtype=np.float32) ** 2
        audio[: len(click)] += (click * fade * 0.18)[:, None]
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 1e-9:
        audio *= 0.78 / peak
    return audio


def _drum_note(
    channel: ChannelInfo,
    key: int,
    hold_seconds: float,
    sample_rate: int,
    seed: int,
) -> np.ndarray:
    kind = drum_type(channel)
    is_808 = "808" in _words(channel)
    pitch = _clamp(2.0 ** ((key - 60) / 12.0), 0.45, 2.2)
    if kind == "kick":
        minimum = 0.8 if is_808 else 0.35
        duration = max(minimum, min(1.4, hold_seconds + 0.25))
    elif kind == "openhat":
        duration = 0.42
    else:
        duration = max(0.1, min(0.7, hold_seconds + 0.12))
    duration = max(0.08, min(1.6, duration))
    length = int(duration * sample_rate)
    time = np.arange(length, dtype=np.float64) / sample_rate
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 1.0, length)

    if kind == "kick":
        end_frequency = 48.0 * pitch
        start_frequency = 185.0 * pitch
        frequency = end_frequency + (start_frequency - end_frequency) * np.exp(-time * 26.0)
        phase = 2.0 * math.pi * np.cumsum(frequency) / sample_rate
        decay = 1.8 if is_808 else 5.5
        body = np.sin(phase) * np.exp(-time * decay)
        click = noise * np.exp(-time * 95.0) * 0.24
        mono = body + click
    elif kind == "snare":
        high = np.diff(noise, prepend=0.0)
        mono = high * np.exp(-time * 26.0) * 0.5
        mono += np.sin(2.0 * math.pi * 185.0 * pitch * time) * np.exp(-time * 32.0) * 0.45
    elif kind == "clap":
        mono = np.zeros(length, dtype=np.float64)
        for offset in (0.0, 0.011, 0.023, 0.036):
            shift = int(offset * sample_rate)
            if shift >= length:
                continue
            burst = noise[shift:] * np.exp(-np.arange(length - shift) / (0.018 * sample_rate))
            mono[shift:] += burst
        mono *= 0.55
    elif kind in ("hat", "openhat", "cymbal"):
        high = np.diff(np.diff(noise, prepend=0.0), prepend=0.0)
        decay = 7.0 if kind == "hat" else 2.4 if kind == "openhat" else 1.2
        mono = high * np.exp(-time * decay) * 0.5
    elif kind == "tom":
        frequency = (120.0 + 70.0 * np.exp(-time * 18.0)) * pitch
        phase = 2.0 * math.pi * np.cumsum(frequency) / sample_rate
        mono = np.sin(phase) * np.exp(-time * 9.0)
    elif kind == "rim":
        mono = (
            np.sin(2.0 * math.pi * 780.0 * pitch * time) * np.exp(-time * 70.0)
            + noise * np.exp(-time * 110.0) * 0.3
        )
    elif kind == "shaker":
        high = np.diff(noise, prepend=0.0)
        mono = high * np.exp(-time * 45.0) * 0.45
    else:  # perc
        frequency = (220.0 + 120.0 * np.exp(-time * 20.0)) * pitch
        phase = 2.0 * math.pi * np.cumsum(frequency) / sample_rate
        mono = np.sin(phase) * np.exp(-time * 16.0) * 0.8
        mono += noise * np.exp(-time * 60.0) * 0.15

    mono = np.nan_to_num(mono, copy=False)
    peak = float(np.max(np.abs(mono))) if len(mono) else 0.0
    if peak > 1e-9:
        mono /= peak
    width = 0.08 if kind in ("kick", "snare", "tom") else 0.25
    return _width_mix(mono * 0.85, mono * 0.85, width)


def render_note(
    channel: ChannelInfo,
    note: NoteEvent,
    hold_seconds: float,
    sample_rate: int,
    seed: int = 0,
) -> np.ndarray:
    """Rendert één noot met de ingebouwde synth of drumsynth."""
    hold_seconds = _clamp(float(hold_seconds), MIN_NOTE_SECONDS, MAX_NOTE_SECONDS)
    key = max(0, min(127, int(note.key)))
    if classify(channel) == "drum":
        return _drum_note(channel, key, hold_seconds, sample_rate, seed)
    frequency = _frequency(key, channel.fine_tune)
    return _synth_family(classify(channel), frequency, hold_seconds, sample_rate, seed)


def _as_stereo(audio: Any, sample_rate: int) -> np.ndarray:
    data = np.asarray(audio, dtype=np.float32)
    if data.ndim == 1:
        data = np.column_stack([data, data])
    if data.ndim != 2:
        return np.zeros((0, 2), dtype=np.float32)
    if data.shape[0] == 2 and data.shape[1] != 2:
        data = data.T
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    data = np.nan_to_num(data, copy=False)
    fade = min(len(data), max(1, int(0.002 * sample_rate)))
    if fade > 1:
        data[:fade] *= np.linspace(0.0, 1.0, fade)[:, None]
        data[-fade:] *= np.linspace(1.0, 0.0, fade)[:, None]
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    if peak > 1.0:
        data *= 0.999 / peak
    return np.ascontiguousarray(data)


def render_vst_instrument(
    plugin: Any,
    note: NoteEvent,
    hold_seconds: float,
    sample_rate: int,
    release_seconds: float = 0.5,
) -> np.ndarray:
    """Laat een geladen VST3-instrument één noot spelen via Pedalboard."""
    hold_seconds = _clamp(float(hold_seconds), MIN_NOTE_SECONDS, MAX_NOTE_SECONDS)
    key = max(0, min(127, int(note.key)))
    velocity = max(1, min(127, int(round(note.velocity * 1.27))))
    gate = max(0.02, hold_seconds)
    total = gate + max(0.05, release_seconds)
    reset = getattr(plugin, "reset", None)
    if callable(reset):
        reset()
    messages = [
        (bytes([0x90, key, velocity]), 0.0),
        (bytes([0x80, key, 0]), gate),
    ]
    audio = plugin(
        messages,
        duration=total,
        sample_rate=sample_rate,
        num_channels=2,
    )
    data = _as_stereo(audio, sample_rate)
    if len(data) == 0:
        raise RuntimeError("The VST3 instrument returned no audio.")
    return data
