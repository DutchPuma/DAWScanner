"""Een Logic Pro-project offline mixen uit zijn audioregio's.

De tijdlijn komt uit ``logic_arrange`` (ontcijferd ProjectData). Elke regio wordt
uit zijn opname geknipt en op zijn plaats op zijn spoor gelegd. Met ``plugins``
gaat elk spoor door zijn Audio Units (met de preset uit het project), met
``mixer`` krijgt het zijn fader en pan. Logic's eigen plugins, sends en
software-instrumenten bestaan buiten Logic niet en worden overgeslagen; is de
som te luid, dan wordt de hele mix teruggeschaald in plaats van te clippen.
"""

from __future__ import annotations

import math
import os

SAMPLE_RATE = 44100
MAX_SECONDS = 30 * 60
TAIL_SECONDS = 1.0
PLUGIN_TAIL_SECONDS = 4.0  # galm en delay van een plugin klinken na de laatste regio door


def _resample(data, source_rate: int, target_rate: int):
    import numpy as np

    if source_rate == target_rate or len(data) == 0:
        return data
    length = max(1, int(round(len(data) * target_rate / source_rate)))
    old = np.linspace(0.0, 1.0, num=len(data), endpoint=False)
    new = np.linspace(0.0, 1.0, num=length, endpoint=False)
    return np.stack([np.interp(new, old, data[:, ch]) for ch in range(data.shape[1])], axis=1)


def track_gains(track: dict | None, source_channels: int) -> tuple[float, float]:
    """(links, rechts) voor een spoor: fader en pan uit Logic.

    Mono volgt Logic's standaard pan law (-3 dB, gecompenseerd: midden = 0 dB,
    helemaal opzij +3 dB aan die kant); stereo is een balansregelaar.
    """
    if not track or not track.get("mixer"):
        return 1.0, 1.0
    volume = track.get("volume_db")
    gain = 0.0 if volume is None else 10 ** (volume / 20)
    raw = track.get("pan", 64)
    pan = max(-1.0, min(1.0, (raw - 64) / (64 if raw < 64 else 63)))
    if source_channels == 1:
        angle = (pan + 1) * math.pi / 4
        return gain * math.sqrt(2) * math.cos(angle), gain * math.sqrt(2) * math.sin(angle)
    return gain * min(1.0, 1 - pan), gain * min(1.0, 1 + pan)


def track_chain(number: int, track: dict, report: list):
    """De Audio Units van één spoor, geladen en op hun preset gezet.

    Geeft een :class:`InsertChain` met de vertraging die de plugins samen
    overlaten, of None als het spoor geen laadbare plugins heeft.
    """
    from pedalboard import Pedalboard

    from . import plugins as P
    from .effects import InsertChain

    where = track.get("name") or f"Track {number}"
    chain = []
    latency = 0
    builtin = [slot for slot in track.get("plugins", []) if slot["builtin"]]
    if builtin:
        report.append(P.PluginReport(
            where, f"{len(builtin)} Logic plugin{'s' if len(builtin) != 1 else ''}", "unsupported", "logic",
            "Logic's own plugins (Channel EQ, Compressor, ChromaVerb …) only run inside Logic."))
    for slot in track.get("plugins", []):
        if slot["builtin"]:
            continue
        name = slot["name"]
        if slot["codes"][2] == "appl":
            report.append(P.PluginReport(where, name, "unsupported", "au",
                                         "Apple's own Audio Units only load inside an app like Logic."))
            continue
        matches = P.find([name], au_codes=tuple(slot["codes"]), prefer=("au", "vst3"))
        if not matches:
            report.append(P.PluginReport(where, name, "missing", "au", "Not installed on this computer."))
            continue
        try:
            loaded = P.load_with_state(matches, slot["state"], f"logic:{number}:{slot['slot']}", want_instrument=None)
        except Exception as exc:  # noqa: BLE001 - een kapotte plugin mag de render niet stoppen
            report.append(P.PluginReport(where, name, "error", "", str(exc)[:200]))
            continue
        residual = P.measure_latency(loaded.plugin)
        latency += residual
        detail = slot.get("preset") or ("" if loaded.preset else "The preset from the project could not be applied.")
        if residual:
            detail = f"{detail} It is {abs(residual) / SAMPLE_RATE * 1000:.1f} ms " \
                     f"{'late' if residual > 0 else 'early'}; the render corrects that.".strip()
        report.append(P.PluginReport(
            where, loaded.item.name, "preset" if loaded.preset else "default", loaded.item.format, detail))
        chain.append(loaded.plugin)
    return InsertChain(Pedalboard(chain), latency) if chain else None


def _process(chain, audio, sample_rate: int):
    import numpy as np

    if chain is None or len(chain) == 0:
        return audio
    try:
        processed = chain(audio.T.copy(), sample_rate, reset=True)
    except Exception:
        return audio
    processed = np.asarray(processed, dtype=np.float32)
    if processed.ndim == 1:
        processed = np.repeat(processed[None, :], 2, axis=0)
    if processed.shape[0] == 1:
        processed = np.repeat(processed, 2, axis=0)
    processed = np.nan_to_num(processed[:2].T)
    shift = int(getattr(chain, "latency", 0) or 0)
    if shift > 0:
        processed = processed[shift:]
    elif shift < 0:
        processed = np.concatenate([np.zeros((-shift, processed.shape[1]), dtype=np.float32), processed], axis=0)
    out = np.zeros_like(audio)
    n = min(len(out), len(processed))
    out[:n] = processed[:n]
    return out


def render_logic(bundle: str, known: dict[str, str] | None = None, progress=None, mixer: bool = False,
                 plugins: bool = True) -> dict:
    """Mix van een .logicx-bundel. Geeft {'mix', 'sample_rate', 'duration', 'warnings', 'regions', 'plugins'}.

    Met ``mixer`` krijgt elk spoor zijn fader en pan uit Logic; zonder klinkt
    elke regio op vol niveau in het midden. Met ``plugins`` gaat elk spoor
    eerst door zijn Audio Units.
    """
    import numpy as np
    import soundfile as sf

    import logic_arrange

    from . import plugins as P

    report = progress or (lambda value, message: None)
    report(2, "Reading the Logic project")
    arrangement = logic_arrange.read_bundle(bundle)
    if arrangement is None or not arrangement["regions"]:
        raise RuntimeError(
            "No audio regions found on the timeline of this Logic project "
            "(projects with only software instruments cannot be rendered)."
        )
    bpm = float(arrangement["tempo"] or 120.0)
    ppq = arrangement["ppq"]
    regions = arrangement["regions"]
    origin = min(region["position"] for region in regions)

    def seconds(ticks: float) -> float:
        return ticks / ppq * 60.0 / bpm

    tracks = arrangement.get("tracks", {})
    paths = {
        file_id: logic_arrange.resolve_file(info, bundle, known)
        for file_id, info in arrangement["files"].items()
    }
    missing = sorted(arrangement["files"][fid]["name"] for fid, path in paths.items() if not path)

    end = 0.0
    for region in regions:
        if not paths.get(region["file"]):
            continue  # een ontbrekend bestand maakt de mix niet langer
        rate = arrangement["files"][region["file"]].get("sample_rate") or SAMPLE_RATE
        end = max(end, seconds(region["position"] - origin) + region["length"] / rate)
    end = min(end, MAX_SECONDS)
    has_units = plugins and any(not slot["builtin"] for t in tracks.values() for slot in t.get("plugins", []))
    tail = PLUGIN_TAIL_SECONDS if has_units else TAIL_SECONDS
    length = int((end + tail) * SAMPLE_RATE) + 1
    mix = np.zeros((length, 2), dtype=np.float32)

    by_track: dict[int, list[dict]] = {}
    for region in regions:
        by_track.setdefault(region["track"], []).append(region)

    plugin_report: list = []
    placed = 0
    done = 0
    for number, track_regions in by_track.items():
        track = tracks.get(number) or {}
        chain = None
        if plugins and track.get("plugins"):
            report(5 + int(85 * done / max(1, len(regions))), f"Loading plugins: {track.get('name') or number}")
            chain = track_chain(number, track, plugin_report)
        buffer = np.zeros((length, 2), dtype=np.float32)
        mono = True
        for region in track_regions:
            done += 1
            report(5 + int(85 * done / max(1, len(regions))), f"Placing {region['name']}")
            path = paths.get(region["file"])
            if not path:
                continue
            try:
                with sf.SoundFile(path) as handle:
                    rate = handle.samplerate
                    handle.seek(min(region["offset"], max(0, handle.frames - 1)))
                    data = handle.read(region["length"], dtype="float32", always_2d=True)
            except (RuntimeError, OSError, ValueError):
                missing.append(os.path.basename(path))
                continue
            mono = mono and data.shape[1] == 1
            if data.shape[1] == 1:
                data = np.repeat(data, 2, axis=1)
            elif data.shape[1] > 2:
                data = data[:, :2]
            data = _resample(data, rate, SAMPLE_RATE).astype(np.float32)
            start = int(round(seconds(region["position"] - origin) * SAMPLE_RATE))
            if start >= length:
                continue
            stop = min(length, start + len(data))
            buffer[start:stop] += data[: stop - start]
            placed += 1
        if chain is not None:
            report(5 + int(85 * done / max(1, len(regions))), f"Plugins on {track.get('name') or number}")
            buffer = _process(chain, buffer, SAMPLE_RATE)
        if mixer:
            left, right = track_gains(track, 1 if mono else 2)
            buffer[:, 0] *= left
            buffer[:, 1] *= right
        mix += buffer
        del buffer

    if not placed:
        raise RuntimeError(
            "None of the audio files of this Logic project were found on this computer."
        )
    warnings = []
    peak = float(np.max(np.abs(mix))) if len(mix) else 0.0
    if peak > 0.98:
        mix *= 0.98 / peak
        warnings.append("The regions together were louder than full scale; the mix was turned down to fit.")
        peak = 0.98
    if missing:
        warnings.append(f"{len(set(missing))} audio file(s) not found: {', '.join(sorted(set(missing))[:5])}")
    summary = P.describe(plugin_report) if plugins else None
    if summary:
        warnings.append(summary)
    if plugins and arrangement.get("bus_plugins"):
        warnings.append("Plugins on aux and bus channels are not used yet (sends are not read).")
    if mixer:
        missing_mixer = sum(1 for track in tracks.values() if not track.get("mixer"))
        if missing_mixer:
            warnings.append(f"{missing_mixer} track(s) without readable mixer settings play at full level.")
        warnings.append("Faders and pan from Logic are applied; software instruments are not.")
    elif not plugins:
        warnings.append("Track volume, pan, effects and software instruments are not applied.")
    report(100, "Done")
    return {
        "mix": mix,
        "sample_rate": SAMPLE_RATE,
        "duration": round(len(mix) / SAMPLE_RATE, 2),
        "peak": round(peak, 4),
        "warnings": warnings,
        "regions": placed,
        "plugins": P.merge_report(plugin_report),
    }
