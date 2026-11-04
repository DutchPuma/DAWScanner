"""Effectketens bouwen: native FL-effects benaderen, VST3's en Audio Units echt laden."""

from __future__ import annotations

import math
from dataclasses import dataclass

from pedalboard import (
    Chorus,
    Clipping,
    Compressor,
    Delay,
    Distortion,
    Gain,
    HighShelfFilter,
    Limiter,
    LowShelfFilter,
    Pedalboard,
    PeakFilter,
    Phaser,
    Plugin,
    Reverb,
)

from . import fl_native
from . import plugins as P
from . import vst
from .model import EffectInfo, InsertInfo

_EQ_ANCHORS = ((0, 10.0), (5777, 90.0), (33145, 1500.0), (55825, 8000.0), (65536, 16000.0))


@dataclass
class InsertChain:
    """Een effectketen plus de vertraging die de plugins samen overlaten.

    Pedalboard zelf is geen Pedalboard meer, maar gedraagt zich zo: ``len()``
    en aanroepen werken hetzelfde. ``latency`` is het aantal samples dat de
    uitvoer nog verschoven is; de renderer haalt dat eraf.
    """

    board: Pedalboard
    latency: int = 0

    def __len__(self) -> int:
        return len(self.board)

    def __call__(self, *args, **kwargs):
        return self.board(*args, **kwargs)


def _latency_detail(reported: int, residual: int, sample_rate: int = 44100) -> str:
    """Eén zin over de vertraging van een plugin, voor het renderrapport."""

    def ms(samples: int) -> str:
        return f"{abs(samples) / sample_rate * 1000:.1f} ms"

    if residual > 0:
        return f"It still has {ms(residual)} of delay left; the render shifts that back."
    if residual < 0:
        return f"It ends up {ms(residual)} early; the render waits for it."
    if reported:
        return f"It reports {ms(reported)} of latency; the render compensates for it."
    return ""


@dataclass
class EffectStatus:
    state: str  # approx | unsupported | loaded | missing | bypassed | error | send
    detail: str = ""

    @property
    def label(self) -> str:
        return {
            "approx": "approximated",
            "settings": "own settings",
            "unsupported": "not supported",
            "loaded": "plugin loaded",
            "missing": "plugin not installed",
            "bypassed": "uit",
            "error": "fout",
            "send": "send",
            "native": "native",
        }.get(self.state, self.state)


def eq_frequency(value: int, fallback: float) -> float:
    x = max(0.0, min(65536.0, float(value or 0)))
    if not value:
        return fallback
    for (x0, f0), (x1, f1) in zip(_EQ_ANCHORS, _EQ_ANCHORS[1:]):
        if x0 <= x <= x1:
            ratio = (x - x0) / (x1 - x0)
            return float(math.exp(math.log(f0) + ratio * (math.log(f1) - math.log(f0))))
    return fallback


def eq_value(frequency: float, fallback: int) -> int:
    """Zet een frequentie om naar FL's 0..65536 mixer-EQ-waarde."""
    frequency = max(1.0, float(frequency))
    if frequency <= _EQ_ANCHORS[0][1]:
        return _EQ_ANCHORS[0][0]
    for (x0, f0), (x1, f1) in zip(_EQ_ANCHORS, _EQ_ANCHORS[1:]):
        if f0 <= frequency <= f1:
            ratio = (math.log(frequency) - math.log(f0)) / (math.log(f1) - math.log(f0))
            return int(round(x0 + ratio * (x1 - x0)))
    return _EQ_ANCHORS[-1][0] if frequency >= _EQ_ANCHORS[-1][1] else fallback


def _gain_from_balance(value: object) -> float:
    try:
        raw = float(value)  # 256 = 0 dB, 320 = +5.6 dB
    except (TypeError, ValueError):
        return 1.0
    return max(0.0, min(1.9, (raw / 256.0) ** 2.87)) if raw else 0.0


def native_effect(effect: EffectInfo, bpm: float) -> tuple[Plugin | None, EffectStatus]:
    """Vertaalt een native FL-effect naar een Pedalboard-benadering."""
    # De slotnaam is leidend; interne namen kunnen in oudere FLP's afwijken.
    name = (effect.name or effect.internal_name).casefold()
    params = effect.params

    # Met de echte instellingen uit het project, als het effect bekend is.
    raw = params.get("raw")
    if isinstance(raw, (bytes, bytearray)) and raw:
        try:
            chain = fl_native.chain_for(effect.internal_name or effect.name, bytes(raw))
        except Exception:  # noqa: BLE001 - een vreemde blob: dan de oude benadering
            chain = None
        if chain is not None:
            if not chain:
                return None, EffectStatus("settings", "Does nothing with the project's settings.")
            plugin = chain[0] if len(chain) == 1 else Pedalboard(chain)
            if fl_native.is_approximate(effect.internal_name or effect.name):
                return plugin, EffectStatus("approx", "Rebuilt from the project's settings; the sound is an approximation.")
            return plugin, EffectStatus("settings", "Rebuilt with the project's own settings.")

    if "send" in name:
        return None, EffectStatus("send", "Send routing is not applied.")

    if "reverb" in name or "reeverb" in name:
        return (
            Reverb(room_size=0.55, damping=0.5, wet_level=0.26, dry_level=0.9, width=1.0),
            EffectStatus("approx", "Reverb met standaardinstellingen."),
        )

    if "delay" in name:
        seconds = max(0.03, min(1.5, 0.5 * 60.0 / max(bpm, 1.0)))
        return (
            Delay(delay_seconds=seconds, feedback=0.32, mix=0.28),
            EffectStatus("approx", "Delay met een halve tel en 32% feedback."),
        )

    if "parametric" in name or "eq 2" in name or "equalizer" in name:
        return None, EffectStatus("unsupported", "The EQ parameters cannot be read from the FLP.")

    if "filter" in name and "love" not in name:
        return None, EffectStatus("unsupported", "The filter parameters cannot be read from the FLP.")

    if "maximus" in name or "multiband" in name:
        return (
            Pedalboard([Compressor(threshold_db=-16, ratio=3.0), Limiter(threshold_db=-0.4)]),
            EffectStatus("approx", "Compressie + limiter."),
        )

    if "limiter" in name:
        return Limiter(threshold_db=-0.4, release_ms=120), EffectStatus("approx", "Limiter.")

    if "compressor" in name:
        return (
            Compressor(threshold_db=-18, ratio=3.0, attack_ms=8, release_ms=140),
            EffectStatus("approx", "Compressor met milde instellingen."),
        )

    if "soft clip" in name:
        return Clipping(threshold_db=-0.6), EffectStatus("approx", "Soft clipper.")

    if "fast dist" in name or "distructor" in name or "hardcore" in name:
        return Distortion(drive_db=12), EffectStatus("approx", "Distortion.")

    if "overdrive" in name:
        return Distortion(drive_db=18), EffectStatus("approx", "Overdrive.")

    if "soundgoodizer" in name:
        return (
            Pedalboard([Compressor(threshold_db=-20, ratio=2.5), Gain(gain_db=1.5)]),
            EffectStatus("approx", "Compressie met lichte make-up gain."),
        )

    if "chorus" in name:
        return Chorus(), EffectStatus("approx", "Chorus.")

    if "phaser" in name:
        return Phaser(), EffectStatus("approx", "Phaser.")

    if "flanger" in name:
        return (
            Chorus(rate_hz=0.4, depth=0.8, centre_delay_ms=2.0, feedback=0.5, mix=0.5),
            EffectStatus("approx", "Flanger-benadering."),
        )

    if "balance" in name:
        gain = _gain_from_balance(params.get("volume"))
        if abs(gain - 1.0) < 0.01:
            return None, EffectStatus("approx", "Balans staat neutraal.")
        return Gain(gain_db=20.0 * math.log10(max(gain, 1e-6))), EffectStatus(
            "approx", "Volume balance; pan is not applied."
        )

    if "stereo enhancer" in name or "stereo shaper" in name:
        return None, EffectStatus("unsupported", "Stereo width cannot be reproduced.")

    if "center" in name:
        return None, EffectStatus("unsupported", "Fruity Center is not reproduced.")

    return None, EffectStatus("unsupported", "There is no equivalent for this native effect.")


def build_insert_chain(
    insert: InsertInfo,
    bpm: float,
    statuses: dict[tuple[int, int], EffectStatus],
    report: list | None = None,
) -> InsertChain | None:
    """Bouwt de effectketen van één insert (inclusief de 3-bands mixer-EQ)."""
    plugins: list[Plugin] = []
    latency = 0

    for effect in insert.effects:
        key = (insert.iid, effect.index)
        if not effect.enabled:
            statuses[key] = EffectStatus("bypassed", "Effect staat uit.")
            continue
        if insert.bypassed:
            statuses[key] = EffectStatus("bypassed", "Insert staat in bypass.")
            continue

        if effect.is_vst:
            where = insert.name or f"Insert {insert.iid}"
            try:
                loaded = vst.load_effect(effect, instance_key=f"{insert.iid}:{effect.index}")
            except LookupError as exc:
                statuses[key] = EffectStatus("missing", str(exc))
                if report is not None:
                    report.append(P.PluginReport(where, effect.display_name, "missing", "", str(exc)))
                continue
            except Exception as exc:  # noqa: BLE001
                statuses[key] = EffectStatus("error", str(exc))
                if report is not None:
                    report.append(P.PluginReport(where, effect.display_name, "error", "", str(exc)[:200]))
                continue
            plugins.append(loaded.plugin)  # type: ignore[arg-type]
            reported = P.reported_latency(loaded.plugin)
            residual = P.measure_latency(loaded.plugin)
            latency += residual
            statuses[key] = EffectStatus("loaded", loaded.item.path)
            if report is not None:
                notes = [] if loaded.preset else ["The preset from the project could not be applied."]
                delay = _latency_detail(reported, residual)
                if delay:
                    notes.append(delay)
                report.append(P.PluginReport(
                    where, loaded.item.name, "preset" if loaded.preset else "default", loaded.item.format,
                    " ".join(notes)))
            continue

        plugin, status = native_effect(effect, bpm)
        statuses[key] = status
        if plugin is not None:
            plugins.append(plugin)
        if report is not None and status.state in ("settings", "approx", "unsupported"):
            report.append(P.PluginReport(
                insert.name or f"Insert {insert.iid}", effect.display_name,
                {"settings": "native", "approx": "approx", "unsupported": "unsupported"}[status.state],
                "fl", status.detail))

    if not insert.eq_is_flat:
        low = eq_frequency(insert.low_freq, 90.0)
        mid = eq_frequency(insert.mid_freq, 1500.0)
        high = eq_frequency(insert.high_freq, 8000.0)
        if insert.low_gain:
            plugins.append(LowShelfFilter(cutoff_frequency_hz=low, gain_db=insert.low_gain / 10.0))
        if insert.mid_gain:
            plugins.append(PeakFilter(cutoff_frequency_hz=mid, gain_db=insert.mid_gain / 10.0, q=1.0))
        if insert.high_gain:
            plugins.append(HighShelfFilter(cutoff_frequency_hz=high, gain_db=insert.high_gain / 10.0))

    return InsertChain(Pedalboard(plugins), latency) if plugins else None


def describe_status(status: EffectStatus) -> str:
    return status.label
