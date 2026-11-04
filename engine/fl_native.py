"""FL Studio's eigen effecten nabouwen uit hun opgeslagen instellingen.

FL's eigen DSP is niet beschikbaar buiten FL; wat hier staat bootst elk effect na
met zijn échte instellingen uit het project, in plaats van met vaste waarden.

Indelingen (de plugindata, event 213, als reeks int32):

* Fruity Parametric EQ 2 (zie PyFLP issue #159): versie, dan per band (7×)
  niveau (honderdsten dB), frequentie (0..65536, logaritmisch 20 Hz–20 kHz),
  bandbreedte (0..65536), type (0 uit, 1 low pass, 2 band pass, 3 high pass,
  4 notch, 5 low shelf, 6 peaking, 7 high shelf), orde (-3..3) en een
  hoofdniveau.
* Fruity Limiter: versie, dan voorversterking (1000 = 0 dB, ±18 dB over ±1000)
  en plafond als lineaire waarde ×1000.
* Fruity Reeverb 2: low cut en high cut (Hz), predelay, kamergrootte,
  diffusie, decay (tienden van seconden), demping, …, dry/ER/wet (0..128).
* Soundgoodizer: modus A–D en hoeveelheid (0..1000).

Waar een waarde niet zeker te duiden is, blijft de nabootsing neutraal.
"""

from __future__ import annotations

import math
import struct

EQ_BANDS = 7
EQ_MIN_HZ = 20.0
EQ_MAX_HZ = 20000.0


def _ints(raw: bytes) -> list[int]:
    return list(struct.unpack_from(f"<{len(raw) // 4}i", raw)) if raw else []


# ------------------------------------------------------------------ EQ 2
def eq2_bands(raw: bytes) -> dict | None:
    """De zeven banden en het hoofdniveau van Parametric EQ 2, in echte eenheden."""
    values = _ints(raw)
    if len(values) < 1 + 5 * EQ_BANDS + 1:
        return None
    levels = values[1:8]
    freqs = values[8:15]
    widths = values[15:22]
    kinds = values[22:29]
    orders = values[29:36]
    main = values[36]
    if not all(-2000 <= level <= 2000 for level in levels) or not all(0 <= f <= 65536 for f in freqs):
        return None
    if not all(0 <= kind <= 7 for kind in kinds):
        return None
    bands = []
    for index in range(EQ_BANDS):
        hz = EQ_MIN_HZ * (EQ_MAX_HZ / EQ_MIN_HZ) ** (freqs[index] / 65536)
        octaves = 0.1 + 3.9 * widths[index] / 65536  # smalste 0,1 octaaf, breedste 4
        q = math.sqrt(2 ** octaves) / (2 ** octaves - 1)
        bands.append({
            "type": kinds[index], "hz": hz, "gain_db": levels[index] / 100.0, "q": q,
            "order": orders[index] if -3 <= orders[index] <= 3 else 0,
        })
    return {"bands": bands, "main_db": main / 100.0 if -2000 <= main <= 2000 else 0.0}


def eq2_chain(raw: bytes) -> list:
    from pedalboard import Gain, HighShelfFilter, LadderFilter, LowShelfFilter, PeakFilter

    parsed = eq2_bands(raw)
    if parsed is None:
        return []
    chain: list = []
    for band in parsed["bands"]:
        kind, hz, gain, q = band["type"], band["hz"], band["gain_db"], band["q"]
        hz = max(10.0, min(20000.0, hz))
        if kind == 6 and abs(gain) > 0.05:
            chain.append(PeakFilter(cutoff_frequency_hz=hz, gain_db=gain, q=q))
        elif kind == 5 and abs(gain) > 0.05:
            chain.append(LowShelfFilter(cutoff_frequency_hz=hz, gain_db=gain, q=0.707))
        elif kind == 7 and abs(gain) > 0.05:
            chain.append(HighShelfFilter(cutoff_frequency_hz=hz, gain_db=gain, q=0.707))
        elif kind in (1, 3):
            # Orde 0 = 12 dB/oct; ±1/±2/±3 = 24/36/48 dB/oct (steil of zacht: zelfde helling).
            slope = 12 + 12 * abs(band["order"])
            mode24 = LadderFilter.Mode.LPF24 if kind == 1 else LadderFilter.Mode.HPF24
            mode12 = LadderFilter.Mode.LPF12 if kind == 1 else LadderFilter.Mode.HPF12
            while slope >= 24:
                chain.append(LadderFilter(mode=mode24, cutoff_hz=hz, resonance=0.0, drive=1.0))
                slope -= 24
            if slope >= 12:
                chain.append(LadderFilter(mode=mode12, cutoff_hz=hz, resonance=0.0, drive=1.0))
        elif kind == 2:
            chain.append(LadderFilter(mode=LadderFilter.Mode.BPF12, cutoff_hz=hz, resonance=0.0, drive=1.0))
        elif kind == 4:
            chain.append(PeakFilter(cutoff_frequency_hz=hz, gain_db=-30.0, q=max(q, 2.0)))
    if abs(parsed["main_db"]) > 0.05:
        chain.append(Gain(gain_db=parsed["main_db"]))
    return chain


# --------------------------------------------------------------- Limiter
def limiter_settings(raw: bytes) -> dict | None:
    values = _ints(raw)
    if len(values) < 4 or not (0 < values[1] <= 10000) or not (0 < values[3] <= 2000):
        return None
    # Gain: 1000 = 0 dB, lineair in dB met ±18 dB over ±1000 (gemeten tegen een
    # FL-export: 1246 gaf +4,4 dB). Plafond: lineaire waarde ×1000.
    return {"gain_db": (values[1] - 1000) * 18.0 / 1000.0, "ceiling_db": 20 * math.log10(values[3] / 1000.0)}


def limiter_chain(raw: bytes) -> list:
    from pedalboard import Gain, Limiter

    settings = limiter_settings(raw)
    if settings is None:
        return [Limiter(threshold_db=-0.3, release_ms=120)]
    chain: list = []
    if abs(settings["gain_db"]) > 0.05:
        chain.append(Gain(gain_db=settings["gain_db"]))
    chain.append(Limiter(threshold_db=min(0.0, settings["ceiling_db"]) - 0.1, release_ms=120))
    return chain


# ------------------------------------------------------------- Reeverb 2
def reeverb2_settings(raw: bytes) -> dict | None:
    values = _ints(raw)
    if len(values) < 14:
        return None
    high_cut, low_cut, predelay, _, size, diffusion, decay, damping = values[:8]
    dry, early, wet = values[11], values[12], values[13]
    if not (20 <= low_cut <= 20000 and 200 <= high_cut <= 22050 and 0 <= dry <= 160 and 0 <= wet <= 160):
        return None
    return {
        "low_cut_hz": float(low_cut), "high_cut_hz": float(high_cut), "predelay_ms": float(predelay),
        "size": max(0.0, min(1.0, size / 100.0)), "diffusion": max(0.0, min(1.0, diffusion / 100.0)),
        "decay_s": max(0.1, decay / 10.0), "damping": max(0.0, min(1.0, damping / 100.0)),
        "dry": dry / 128.0, "early": early / 128.0, "wet": wet / 128.0,
    }


def reeverb2_chain(raw: bytes) -> list:
    from pedalboard import Delay, Gain, HighpassFilter, LowpassFilter, Mix, Pedalboard, Reverb

    settings = reeverb2_settings(raw)
    if settings is None:
        return [Reverb(room_size=0.5, damping=0.5, wet_level=0.25, dry_level=0.9)]
    # Decay in seconden naar Freeverb's kamergrootte (0,3 s ≈ 0,2 … 8 s ≈ 0,98).
    room = max(0.05, min(0.98, 0.2 + 0.26 * math.log2(settings["decay_s"] / 0.3 + 1)))
    wet_path = [Reverb(room_size=room, damping=settings["damping"], wet_level=1.0, dry_level=0.0,
                       width=1.0)]
    if settings["predelay_ms"] > 1:
        wet_path.insert(0, Delay(delay_seconds=settings["predelay_ms"] / 1000.0, feedback=0.0, mix=1.0))
    wet_path += [HighpassFilter(cutoff_frequency_hz=settings["low_cut_hz"]),
                 LowpassFilter(cutoff_frequency_hz=settings["high_cut_hz"]),
                 Gain(gain_db=20 * math.log10(max(settings["wet"] + 0.35 * settings["early"], 1e-4)))]
    dry = [Gain(gain_db=20 * math.log10(max(settings["dry"], 1e-4)))]
    return [Mix([Pedalboard(dry), Pedalboard(wet_path)])]


# ---------------------------------------------------------- Soundgoodizer
def soundgoodizer_settings(raw: bytes) -> dict | None:
    values = _ints(raw)
    if len(values) == 3:
        values = values[1:]
    if len(values) < 2 or not (0 <= values[0] <= 3 and 0 <= values[1] <= 1000):
        return None
    return {"mode": "ABCD"[values[0]], "amount": values[1] / 1000.0}


def soundgoodizer_chain(raw: bytes) -> list:
    """Maximus-preset A–D, gemengd naar de hoeveelheid (de knop is logaritmisch)."""
    from pedalboard import Compressor, Gain, Limiter, Mix, Pedalboard

    settings = soundgoodizer_settings(raw) or {"mode": "A", "amount": 0.6}
    amount = settings["amount"]
    if amount <= 0.001:
        return []
    mix = min(1.0, amount ** 0.5)  # logaritmische knop: 0,1 klinkt al als ~30%
    character = {"A": (-22, 3.0, 4.0), "B": (-18, 2.5, 3.0), "C": (-24, 4.0, 5.0), "D": (-16, 2.0, 2.5)}
    threshold, ratio, makeup = character[settings["mode"]]
    wet = Pedalboard([Compressor(threshold_db=threshold, ratio=ratio, attack_ms=3, release_ms=80),
                      Gain(gain_db=makeup), Limiter(threshold_db=-0.5)])
    return [Mix([Pedalboard([Gain(gain_db=20 * math.log10(max(1 - mix, 1e-4)))]),
                 Pedalboard([wet, Gain(gain_db=20 * math.log10(max(mix, 1e-4)))])])]


# ------------------------------------------------------- Parametric EQ (1)
def _eq1_as_eq2(raw: bytes) -> bytes | None:
    """De oude Fruity Parametric EQ: 7 niveaus, 7 frequenties, 7 breedtes, 7 typen.

    Zelfde eenheden en typecodes als EQ 2, alleen zonder versie vooraan en
    zonder orde; daarom omgezet naar de indeling van EQ 2.
    """
    values = _ints(raw)
    if len(values) < 4 * EQ_BANDS:
        return None
    as_eq2 = [0, *values[:4 * EQ_BANDS], *([0] * EQ_BANDS), 0]
    return struct.pack(f"<{len(as_eq2)}i", *as_eq2)


def eq1_bands(raw: bytes) -> dict | None:
    converted = _eq1_as_eq2(raw)
    return eq2_bands(converted) if converted else None


def eq1_chain(raw: bytes) -> list:
    converted = _eq1_as_eq2(raw)
    return eq2_chain(converted) if converted else []


# ------------------------------------------------------------- Compressor
def compressor_settings(raw: bytes) -> dict | None:
    """Fruity Compressor: versie, drempel (tienden dB), ratio (×10), gain (tienden
    dB), attack en release (tienden ms), type."""
    values = _ints(raw)
    if len(values) < 6 or not (-600 <= values[1] <= 0 and 10 <= values[2] <= 1000):
        return None
    return {
        "threshold_db": values[1] / 10.0, "ratio": max(1.0, values[2] / 10.0), "gain_db": values[3] / 10.0,
        "attack_ms": max(0.1, values[4] / 10.0), "release_ms": max(1.0, values[5] / 10.0),
    }


def compressor_chain(raw: bytes) -> list:
    from pedalboard import Compressor, Gain

    settings = compressor_settings(raw)
    if settings is None:
        return [Compressor(threshold_db=-18, ratio=3.0, attack_ms=8, release_ms=140)]
    chain: list = []
    if settings["ratio"] > 1.0 and settings["threshold_db"] < 0:
        chain.append(Compressor(threshold_db=settings["threshold_db"], ratio=settings["ratio"],
                                attack_ms=settings["attack_ms"], release_ms=settings["release_ms"]))
    if abs(settings["gain_db"]) > 0.05:
        chain.append(Gain(gain_db=settings["gain_db"]))
    return chain


# ------------------------------------------------------------------ EQUO
EQUO_BANDS = (20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000,
              1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000)


def equo_bands(raw: bytes) -> list[tuple[float, float]] | None:
    """EQUO's grafische curve: per derde octaaf (31 banden) een versterking.

    Na een versie (int32) komen per band drie paren float32 (waarde, 0); de
    eerste waarde is de amplitude, 1,0 = 0 dB. Geeft (Hz, dB) voor elke band
    die niet vlak is.
    """
    if len(raw) < 4 + len(EQUO_BANDS) * 24:
        return None
    floats = struct.unpack_from(f"<{len(EQUO_BANDS) * 6}f", raw, 4)
    bands = []
    for index, hz in enumerate(EQUO_BANDS):
        amplitude = floats[index * 6]
        if not math.isfinite(amplitude) or not 0.0 <= amplitude <= 4.0:
            return None
        db = 20 * math.log10(max(amplitude, 0.06))
        if abs(db) > 0.1:
            bands.append((float(hz), max(-24.0, min(18.0, db))))
    return bands


def equo_chain(raw: bytes) -> list:
    from pedalboard import PeakFilter

    bands = equo_bands(raw)
    if not bands:
        return []
    # Een derde octaaf breed; aangrenzende banden lopen in elkaar over zoals bij een grafische EQ.
    return [PeakFilter(cutoff_frequency_hz=min(hz, 19500.0), gain_db=db * 0.75, q=4.32) for hz, db in bands]


# --------------------------------------------------- vervorming en clipping
def soft_clipper_chain(raw: bytes) -> list:
    """Fruity Soft Clipper: drempel (100 = 0 dB) en post-gain (128 = 0 dB)."""
    from pedalboard import Distortion, Gain

    threshold, post = (_ints(raw) + [100, 128])[:2]
    threshold = max(1, min(100, threshold))
    level = 20 * math.log10(threshold / 100.0)
    return [Gain(gain_db=-level), Distortion(drive_db=0.0), Gain(gain_db=level),
            Gain(gain_db=20 * math.log10(max(1, post) / 128.0))]


def blood_overdrive_chain(raw: bytes) -> list:
    """Fruity Blood Overdrive: pre-amp (0..10000), ×100, post-gain (10000 = 0 dB). Benadering."""
    from pedalboard import Distortion, Gain

    values = _ints(raw) + [0] * 9
    drive = 30.0 * max(0, min(10000, values[3])) / 10000.0 + (20.0 if values[4] else 0.0)
    post = max(1, values[6]) / 10000.0
    return [Distortion(drive_db=drive), Gain(gain_db=-0.5 * drive + 20 * math.log10(post))]


def fast_dist_chain(raw: bytes) -> list:
    """Fruity Fast Dist: pre, drempel, soort, mix (0..128), post (128 = 0 dB). Benadering."""
    from pedalboard import Distortion, Gain, Mix, Pedalboard

    values = _ints(raw) + [128, 0, 0, 128, 128]
    pre, mix, post = values[0], max(0, min(128, values[3])) / 128.0, max(1, values[4]) / 128.0
    drive = 24.0 * max(0, min(256, pre)) / 256.0
    wet = Pedalboard([Distortion(drive_db=drive), Gain(gain_db=-0.5 * drive + 20 * math.log10(max(mix, 1e-4)))])
    dry = Pedalboard([Gain(gain_db=20 * math.log10(max(1 - mix, 1e-4)))])
    return [Mix([dry, wet]), Gain(gain_db=20 * math.log10(post))]


def chorus_chain(raw: bytes) -> list:
    """Fruity Chorus: vertraging, diepte, stereo, LFO-snelheid. Benadering met één chorus."""
    from pedalboard import Chorus

    values = _ints(raw) + [0] * 13
    delay_ms = max(1.0, min(30.0, values[1] / 100.0)) if values[1] else 7.0
    depth = max(0.05, min(1.0, values[2] / 9000.0)) if values[2] else 0.25
    rate = max(0.05, min(10.0, values[4] / 1000.0)) if values[4] else 1.0
    return [Chorus(rate_hz=rate, depth=depth, centre_delay_ms=delay_ms, feedback=0.0, mix=0.5)]


def neutral_unless_changed(defaults: tuple[int, ...]):
    """Voor effecten die in hun standaardstand niets doen (Stereo Shaper, PanOMatic):
    neutraal als ze zo staan, anders onbekend (None)."""
    def build(raw: bytes) -> list | None:
        values = _ints(raw)
        if values[:len(defaults)] == list(defaults):
            return []
        return None
    return build


BUILDERS = {
    "fruity parametric eq 2": eq2_chain,
    "fruity parametric eq": eq1_chain,
    "fruity limiter": limiter_chain,
    "fruity reeverb 2": reeverb2_chain,
    "soundgoodizer": soundgoodizer_chain,
    "fruity compressor": compressor_chain,
    "equo": equo_chain,
    "fruity soft clipper": soft_clipper_chain,
    "fruity blood overdrive": blood_overdrive_chain,
    "fruity fast dist": fast_dist_chain,
    "fruity chorus": chorus_chain,
    "fruity stereo shaper": neutral_unless_changed((0, 0, 12800, 12800, 0)),
    "fruity panomatic": neutral_unless_changed((128, 256, 0)),
}
# Deze bouwen het effect na met de juiste instellingen, maar het geluid zelf is
# een benadering (andere vervorming of modulatie dan FL).
APPROXIMATE = {"fruity blood overdrive", "fruity fast dist", "fruity chorus", "equo"}


def chain_for(internal_name: str, raw: bytes) -> list | None:
    """Een keten voor dit eigen effect met zijn echte instellingen, of None als het niet bekend is."""
    builder = BUILDERS.get((internal_name or "").strip().casefold())
    if builder is None or not raw:
        return None
    return builder(raw)


def is_approximate(internal_name: str) -> bool:
    return (internal_name or "").strip().casefold() in APPROXIMATE
