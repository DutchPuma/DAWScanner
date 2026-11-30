"""Het tempo (BPM) van een audiobestand schatten.

Voor audio zonder projectbestand: bounces in Muziekalbums, ontvangen muziek,
of een project waarin FL geen tempo bewaarde. Hoe:

1. het geluid naar ~11 kHz mono, in korte stukjes (een STFT met numpy);
2. per stukje hoeveel er "bij komt" (spectral flux): dat zijn de klappen van
   kick, snare en hihat — de onset-curve;
3. de autocorrelatie van die curve: na hoeveel tijd herhaalt het patroon zich;
4. de sterkste herhaling tussen 60 en 200 BPM, met een lichte voorkeur voor
   rond de 120 (een detector twijfelt altijd tussen half en dubbel tempo:
   90 of 180, 70 of 140; deze voorkeur kiest wat een producer zou zeggen).

Een nummer zonder duidelijke maat (ambient, alleen een pad) krijgt geen
tempo: liever leeg dan een verzonnen getal.
"""

from __future__ import annotations

TARGET_RATE = 11025
FFT = 1024
HOP = 128
LOW_BPM, HIGH_BPM = 60.0, 200.0
PRIOR_CENTER = 120.0
PRIOR_OCTAVES = 0.9      # breedte van de voorkeur, in octaven
MIN_CONFIDENCE = 1.6     # piek t.o.v. het gemiddelde van de autocorrelatie
MIN_PEAK = 0.2           # zo sterk moet het patroon zich minstens herhalen (ruis: ~0,05)
MIN_ONSETS = 0.5         # gemiddelde klap-sterkte; een aangehouden pad of stilte haalt dit niet
MAX_SECONDS = 120        # twee minuten zeggen genoeg over het tempo


def onset_curve(mono, sample_rate: int):
    """De onset-curve (één waarde per hop) en het aantal waarden per seconde."""
    import numpy as np

    mono = np.asarray(mono, dtype=np.float32)
    factor = max(1, int(round(sample_rate / TARGET_RATE)))
    if factor > 1:
        usable = mono[: mono.size // factor * factor]
        mono = usable.reshape(-1, factor).mean(axis=1)
    rate = sample_rate / factor
    mono = mono[: int(rate * MAX_SECONDS)]
    if mono.size < FFT * 4:
        return np.zeros(0), rate / HOP
    window = np.hanning(FFT).astype(np.float32)
    count = 1 + (mono.size - FFT) // HOP
    flux = np.zeros(count, dtype=np.float32)
    previous = None
    for first in range(0, count, 512):
        idx = np.arange(first, min(count, first + 512))
        frames = np.stack([mono[i * HOP:i * HOP + FFT] for i in idx]) * window
        spectrum = np.log1p(np.abs(np.fft.rfft(frames, axis=1)) * 10)
        if previous is not None:
            spectrum_full = np.vstack([previous[None, :], spectrum])
        else:
            spectrum_full = np.vstack([spectrum[:1], spectrum])
        rise = np.diff(spectrum_full, axis=0)
        flux[idx] = np.maximum(rise, 0).sum(axis=1)
        previous = spectrum[-1]
    # Het langzame niveau eraf: alleen de klappen blijven over.
    width = 16
    kernel = np.ones(width) / width
    local = np.convolve(flux, kernel, mode="same")
    curve = np.maximum(flux - local, 0)
    return curve, rate / HOP


def best_tempo(curve, frames_per_second: float) -> dict:
    """Het tempo uit een onset-curve: ``{"bpm": 140.0 | None, "confidence": 2.3}``."""
    import numpy as np

    curve = np.asarray(curve, dtype=np.float64)
    if curve.size < frames_per_second * 6 or curve.mean() < MIN_ONSETS:
        return {"bpm": None, "confidence": 0.0}
    curve = curve - curve.mean()
    size = 1 << int(np.ceil(np.log2(curve.size * 2)))
    spectrum = np.fft.rfft(curve, size)
    acf = np.fft.irfft(spectrum * np.conj(spectrum), size)[: curve.size]
    if acf[0] <= 0:
        return {"bpm": None, "confidence": 0.0}
    acf /= acf[0]
    low_lag = int(np.floor(60.0 * frames_per_second / HIGH_BPM))
    high_lag = int(np.ceil(60.0 * frames_per_second / LOW_BPM))
    lags = np.arange(max(1, low_lag), min(high_lag, acf.size - 1))
    if lags.size < 3:
        return {"bpm": None, "confidence": 0.0}
    values = acf[lags]
    # Een echte tel herhaalt zich ook na 2 tellen en na een maat (4 tellen);
    # een toevallige afstand tussen kicks (bijv. 1¼ tel in trap) niet.
    def at(multiple):
        index = np.minimum(lags * multiple, acf.size - 1)
        return np.maximum(acf[index], 0)

    comb = np.maximum(values, 0) + 0.5 * at(2) + 0.5 * at(4)
    bpms = 60.0 * frames_per_second / lags
    prior = np.exp(-0.5 * (np.log2(bpms / PRIOR_CENTER) / PRIOR_OCTAVES) ** 2)
    weighted = comb * prior
    best = int(np.argmax(weighted))
    # De kam hierboven trekt naar het snellere tempo (8sten hihats herhalen
    # zich ook). Kies daarom tussen half, gelijk en dubbel op de herhaling zelf.
    def strength(lag_index: int) -> float:
        lag_value = lags[lag_index]
        around = acf[max(1, lag_value - 1):lag_value + 2]
        return float(np.max(around)) * float(prior[lag_index])

    options = [best]
    for factor in (0.5, 2.0):
        target = lags[best] * factor
        if lags[0] <= target <= lags[-1]:
            options.append(int(np.argmin(np.abs(lags - target))))
    best = max(options, key=strength)
    lag = float(lags[best])
    # Precieser dan één hop: een parabool door de piek en zijn buren.
    if 0 < best < values.size - 1:
        left, mid, right = values[best - 1], values[best], values[best + 1]
        bend = left - 2 * mid + right
        if bend < 0:
            lag += 0.5 * (left - right) / bend
    bpm = 60.0 * frames_per_second / lag
    spread = float(np.mean(np.maximum(values, 0))) + 1e-9
    confidence = round(float(values[best]) / spread, 2)
    if confidence < MIN_CONFIDENCE or values[best] < MIN_PEAK:
        return {"bpm": None, "confidence": confidence}
    return {"bpm": round(bpm * 2) / 2, "confidence": confidence}


def detect(mono, sample_rate: int) -> dict:
    curve, fps = onset_curve(mono, sample_rate)
    return best_tempo(curve, fps)
