"""Renderproces: één FLP of Logic-project naar één wav.

DAWScanner start dit als los proces (zie ``render_jobs.py``), zodat een plugin die
crasht of blijft hangen alleen dit proces meeneemt. Voortgang gaat als één
JSON-object per regel naar stdout; het laatste object is het resultaat.

    python -m engine.cli --flp song.flp --out song.wav [--samples map.json]

``--samples`` is een JSON-object ``{"<kanaal-iid>": "/pad/naar/sample.wav"}``:
de paden die DAWScanner al gevonden of gekoppeld heeft. Zo klinkt een project
waarvan de samples verhuisd zijn even goed als in de lijst.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import traceback


def emit(**data) -> None:
    print(json.dumps(data, ensure_ascii=False), flush=True)


def apply_sample_map(song, mapping: dict[str, str]) -> int:
    """Zet de door DAWScanner gevonden samplepaden op de kanalen. Geeft het aantal terug."""
    applied = 0
    for channel in song.channels:
        path = mapping.get(str(channel.iid))
        if path and os.path.isfile(path):
            channel.sample_path = path
            applied += 1
    return applied


def without_plugins(song) -> None:
    """Rendert zonder plugins van deze computer: VST-effecten uit, instrumenten via de ingebouwde synth."""
    for insert in song.inserts:
        for effect in insert.effects:
            if effect.is_vst:
                effect.enabled = False
    for channel in song.channels:
        channel.plugin_is_vst = False


def raw_mix(song) -> None:
    """De rauwe versie: alleen wat er opgenomen of gespeeld is, zonder effecten.

    Geen plugins en geen eigen effecten van FL op de inserts (ook geen EQ), en
    elk insert gaat rechtstreeks naar de master. Zo verdwijnt een vocal niet op
    een insert dat in FL nergens heen gaat. Volume en pan van kanalen en faders
    blijven, net als de instrumenten: die maken het geluid, het zijn geen effecten.
    """
    for insert in song.inserts:
        for effect in insert.effects:
            effect.enabled = False
        insert.low_gain = insert.mid_gain = insert.high_gain = 0
        if not insert.is_master:
            insert.routes = None


def _write_wav(np, sf, mix, sample_rate: int, out: str) -> None:
    mix = np.asarray(mix, dtype=np.float32)
    if mix.ndim == 1:
        mix = np.stack([mix, mix], axis=1)
    np.clip(mix, -1.0, 1.0, out=mix)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    # Eerst naar een tijdelijk bestand, dan hernoemen: de speler ziet nooit een
    # half geschreven wav.
    temp = out + ".part"
    sf.write(temp, mix, sample_rate, subtype="PCM_16", format="WAV")
    os.replace(temp, out)


def render(flp: str, out: str, samples: dict[str, str] | None = None, mixer: bool = False,
           plugins: bool = True, raw: bool = False) -> dict:
    # De zware imports pas hier: een ontbrekende module wordt zo een nette
    # foutmelding in plaats van een crash bij het starten.
    import numpy as np
    import soundfile as sf

    started = time.perf_counter()
    if flp.rstrip("/\\").lower().endswith(".logicx"):
        from .logic_render import render_logic

        done = render_logic(flp, samples, lambda value, message: emit(progress=value, message=message),
                            mixer=mixer, plugins=plugins)
        _write_wav(np, sf, done["mix"], done["sample_rate"], out)
        return {
            "ok": True, "path": out, "duration": done["duration"], "peak": done["peak"],
            "seconds": round(time.perf_counter() - started, 2),
            "samples_linked": done["regions"], "warnings": done["warnings"],
            "plugins": done.get("plugins", []),
        }
    from .importer import load_song
    from .render import Renderer

    emit(progress=1, message="Reading the project")
    song = load_song(flp)
    linked = apply_sample_map(song, samples or {})
    if raw:
        raw_mix(song)
    if not plugins:
        without_plugins(song)
    renderer = Renderer(song)
    result = renderer.render(lambda value, message: emit(progress=value, message=message))
    if not result.has_audio:
        warnings = [w.text for w in result.warnings][:8]
        raise RuntimeError(
            "Nothing to render: no channel has a usable sample or notes. "
            + (" ".join(warnings) if warnings else "")
        )

    _write_wav(np, sf, result.mix, result.sample_rate, out)

    return {
        "ok": True,
        "path": out,
        "duration": round(float(result.duration), 2),
        "peak": round(float(result.peak), 4),
        "seconds": round(time.perf_counter() - started, 2),
        "samples_linked": linked,
        "warnings": [w.text for w in result.warnings][:20],
        "plugins": result.plugins,
    }


RECORDING_NAME = re.compile(r"_\d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2}_.*$")
DEFAULT_CHANNEL_NAME = re.compile(r"(Kanaal|Channel|Canal|Kanal) \d+", re.IGNORECASE)


def stem_name(insert, channels: list) -> str:
    """Een herkenbare naam voor het spoor van een insert.

    Een insert die je zelf een naam gaf, houdt die. Anders de kanalen die er
    echt geluid op maken: één kanaal → zijn naam, meer → de eerste plus het
    aantal. Opnames van FL ("titel_2025-05-09 13-20-28_Insert 1") heten
    gewoon "Recordings".
    """
    own = (insert.name or "").strip()
    generic = not own or re.fullmatch(r"(Insert \d+|Master)", own)
    if not generic:
        return own
    names: list[str] = []
    for channel in channels:
        name = (channel.name or "").strip()
        sample = os.path.splitext(os.path.basename(getattr(channel, "sample_path", None) or ""))[0]
        if RECORDING_NAME.search(name) or RECORDING_NAME.search(sample):
            name = "Recordings"
        elif sample and (not name or DEFAULT_CHANNEL_NAME.fullmatch(name)):
            name = sample  # FL toont dan de samplenaam, niet "Kanaal 10"
        if name and name not in names:
            names.append(name)
    where = "Master" if insert.iid == 0 else f"Insert {insert.iid}"
    if not names:
        return where
    label = names[0] if len(names) == 1 else f"{names[0]} +{len(names) - 1}"
    return f"{label} ({where})"


def write_tracks(flp: str, out_dir: str, samples: dict[str, str] | None, tracks: list[int]) -> dict:
    """Gekozen mixer-inserts rauw en solo, elk als eigen wav (``02 Vocals (Insert 2).wav``).

    Rauw zoals de gewone ingebouwde render: geen effecten en geen EQ. Fader en
    pan van de insert zitten er wel in, zodat het spoor klinkt zoals het in de
    mix staat. Alle sporen komen uit één render; elk spoor gaat meteen naar schijf.
    """
    import numpy as np
    import soundfile as sf

    from .importer import load_song
    from .render import Renderer

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import track_render  # de app: dezelfde namen als in de keuzelijst

    started = time.perf_counter()
    emit(progress=1, message="Reading the project")
    song = load_song(flp)
    apply_sample_map(song, samples or {})
    raw_mix(song)
    wanted = {int(iid) for iid in tracks}
    names = {item["iid"]: item["name"] for item in track_render.list_tracks(flp)}
    os.makedirs(out_dir, exist_ok=True)
    renderer = Renderer(song)
    rate = int(renderer.sample_rate)
    written: dict[int, str] = {}

    def sink(iid: int, wet, dry, meta: dict) -> None:
        if iid not in wanted:
            return
        audio = np.asarray(dry, dtype=np.float32)
        if audio.ndim == 1:
            audio = np.stack([audio, audio], axis=1)
        gain = float(meta.get("volume", 1.0))
        pan = max(-1.0, min(1.0, (int(meta.get("pan", 6400)) - 6400) / 6400))
        audio = audio * gain * np.array([min(1.0, 1.0 - pan), min(1.0, 1.0 + pan)], dtype=np.float32)
        name = track_render.track_file_name(iid, names.get(iid) or f"Insert {iid}")
        path = os.path.join(out_dir, name)
        sf.write(path, np.clip(audio, -1.0, 1.0), rate, subtype="PCM_16", format="WAV")
        written[iid] = name

    result = renderer.render(lambda value, message: emit(progress=int(value * 0.95), message=message),
                             stem_sink=sink)
    # Een spoor zonder geluid geeft de renderer niet door; schrijf dan stilte,
    # zodat elk gekozen spoor er is en alle bestanden even lang zijn.
    length = max(1, int(round(float(result.duration) * rate)))
    for iid in sorted(wanted - set(written)):
        name = track_render.track_file_name(iid, names.get(iid) or f"Insert {iid}")
        sf.write(os.path.join(out_dir, name), np.zeros((length, 2), dtype=np.float32), rate,
                 subtype="PCM_16", format="WAV")
        written[iid] = name
    emit(progress=100, message="Done")
    return {"ok": True, "path": out_dir, "files": [written[iid] for iid in sorted(written)],
            "seconds": round(time.perf_counter() - started, 2),
            "warnings": [w.text for w in result.warnings][:20]}


def write_stems(flp: str, out_dir: str, samples: dict[str, str] | None = None) -> dict:
    """Een FL-project als sporen voor een sessie: per mixer-insert een FLAC.

    Per insert twee versies: met de effecten van de insert (``insert-NNN.flac``)
    en zonder (``insert-NNN-dry.flac``), zodat je in de sessie per spoor kunt
    kiezen. Fader en pan zitten er niet in (die worden volume en pan van het
    spoor). Lege inserts vallen weg. De sporen gaan meteen naar schijf, dus
    ook een groot project wordt per insert opgesplitst.
    """
    import math

    import numpy as np
    import soundfile as sf

    from .importer import load_song
    from .render import Renderer

    started = time.perf_counter()
    emit(progress=1, message="Reading the project")
    song = load_song(flp)
    apply_sample_map(song, samples or {})
    os.makedirs(out_dir, exist_ok=True)
    renderer = Renderer(song)
    tracks = []
    # Kanalen die echt spelen: noten in een patroon op de playlist, of audioclips.
    playing = {clip.channel for clip in song.clips if clip.is_audio}
    for clip in song.clips:
        pattern = None if clip.is_audio else song.pattern(clip.pattern)
        if pattern is not None:
            playing.update(note.channel for note in pattern.notes)
    rate = int(renderer.sample_rate)

    def save(audio, file: str) -> None:
        audio = np.clip(np.asarray(audio, dtype=np.float32), -1.0, 1.0)
        sf.write(os.path.join(out_dir, file), audio, rate, format="FLAC", subtype="PCM_16")

    def sink(iid: int, wet, dry, meta: dict) -> None:
        def silent(audio) -> bool:
            return not audio.size or float(np.max(np.abs(audio))) < 1e-4

        if silent(wet) and silent(dry):
            return
        insert = song.insert(iid) or song.master
        channels = [c for c in song.channels if c.insert == iid and c.iid in playing
                    and (c.iid in renderer.audio or c.iid in renderer.revival_kind)]
        gain = meta.get("volume", 1.0) if iid else 1.0
        # FLAC kapt alles boven 0 dBFS af. Opgetelde, genormaliseerde takes komen daar
        # makkelijk boven: dan beide versies even zacht en het verschil op de fader.
        peak = max(float(np.max(np.abs(wet))) if wet.size else 0.0, float(np.max(np.abs(dry))) if dry.size else 0.0)
        headroom = 0.98 / peak if peak > 0.98 else 1.0
        if headroom < 1.0:
            wet = wet * headroom
            dry = dry * headroom
            gain = gain / headroom
        file = f"insert-{iid:03d}.flac"
        save(wet, file)
        name = stem_name(insert, channels)
        via = meta.get("via") or []
        if via:
            name = f"{name} → {via[-1]}"
        effects = [e.name for e in insert.effects if e.enabled] if iid else []
        for bus_name in via:
            bus = next((i for i in song.inserts if (i.name or f"Insert {i.iid}") == bus_name), None)
            if bus is not None:
                effects += [e.name for e in bus.effects if e.enabled]
        item = {
            "file": file, "insert": iid, "name": name,
            "channels": [c.name for c in channels][:40],
            "effects": effects[:16], "via": via,
            "volume_db": round(min(12.0, 20 * math.log10(gain)), 2) if gain > 0 else -60.0,
            "pan": round(max(-1.0, min(1.0, (int(meta.get("pan", 6400)) - 6400) / 6400)), 3) if iid else 0.0,
            "mute": bool(meta.get("muted")) or not insert.enabled, "length": round(len(wet) / rate, 4),
        }
        if iid and not np.array_equal(wet, dry):
            item["dry_file"] = f"insert-{iid:03d}-dry.flac"
            save(dry, item["dry_file"])
        tracks.append(item)

    result = renderer.render(lambda value, message: emit(progress=int(value * 0.95), message=message),
                             stem_sink=sink)
    if not result.has_audio:
        raise RuntimeError("Nothing to render: no channel has a usable sample or notes.")
    if not tracks:
        save(result.mix, "mix.flac")
        tracks.append({"file": "mix.flac", "insert": 0, "name": "Mix", "channels": [], "effects": [],
                       "volume_db": 0.0, "pan": 0.0, "mute": False,
                       "length": round(len(result.mix) / rate, 4)})
    manifest = {
        "tempo": float(song.bpm), "sample_rate": rate, "duration": round(float(result.duration), 3),
        "tracks": tracks, "warnings": [w.text for w in result.warnings][:20],
        "whole_mix": tracks[0]["file"] == "mix.flac",
        "plugins": result.plugins,
        "seconds": round(time.perf_counter() - started, 2),
    }
    with open(os.path.join(out_dir, "stems.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    emit(progress=100, message="Done")
    return {"ok": True, "path": out_dir, "tracks": len(tracks), "seconds": manifest["seconds"],
            "warnings": manifest["warnings"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DAWScanner render engine")
    parser.add_argument("--flp", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--samples", default="", help="JSON-bestand met kanaal -> samplepad")
    parser.add_argument("--mixer", action="store_true", help="Logic: fader en pan per spoor toepassen")
    parser.add_argument("--stems", action="store_true", help="FL: per insert een FLAC in de map --out")
    parser.add_argument("--no-plugins", action="store_true", help="zonder de plugins van deze computer")
    parser.add_argument("--raw", action="store_true", help="rauw: geen effecten, elk insert naar de master")
    parser.add_argument("--tracks", default="", help="alleen deze inserts, elk solo als wav in de map --out (2,3,4)")
    parser.add_argument("--list-plugins", action="store_true", help="geïnstalleerde plugins als JSON")
    parser.add_argument("--probe-plugin", default="", help="test of deze plugin laadt (los proces)")
    parser.add_argument("--plugin-name", default="")
    parser.add_argument("--probe-state", default="", help="welke presetverpakking deze plugin aanneemt (los proces)")
    parser.add_argument("--state-file", default="")
    parser.add_argument("--format", default="")
    parser.add_argument("--au-codes", default="")
    parser.add_argument("--skip", default="")
    parser.add_argument("--keys", default="", help="toonsoort van elke audio in deze JSON-lijst")
    args, _ = parser.parse_known_args(argv)
    if args.keys:
        from . import keys

        return keys.main([args.keys])
    mapping: dict[str, str] = {}
    if args.samples:
        try:
            with open(args.samples, encoding="utf-8") as handle:
                mapping = {str(k): str(v) for k, v in json.load(handle).items()}
        except (OSError, ValueError):
            mapping = {}
    if args.probe_state:
        # Presetverpakkingen proberen in een eigen proces: elke poging staat eerst
        # op stdout, zodat de aanroeper bij een crash weet welke het was.
        try:
            from . import plugins as P

            plugin = P.open_plugin(args.probe_state, args.plugin_name)
            with open(args.state_file, "rb") as handle:
                state = handle.read()
            codes = tuple(args.au_codes.split(",")) if args.au_codes else None
            item = P.PluginFile(args.probe_state, "", args.format or "vst3", load_name=args.plugin_name,
                                au_codes=codes)  # type: ignore[arg-type]
            skip = set(filter(None, args.skip.split("\t")))
            candidates = [c for c in P.all_candidates(state, plugin, item) if c[0] not in skip]
            label = P.restore_state(plugin, candidates, on_try=lambda name: print(f"TRY {name}", flush=True))
            emit(ok=True, label=label)
        except Exception as exc:  # noqa: BLE001
            emit(ok=False, label=None, error=f"{type(exc).__name__}: {exc}")
        sys.stdout.flush()
        os._exit(0)
    if args.probe_plugin:
        # Eén plugin laden in een eigen proces (zie plugins.health): hangt of crasht hij, dan alleen dit proces.
        try:
            from .plugins import open_plugin

            plugin = open_plugin(args.probe_plugin, args.plugin_name)
            emit(ok=True, instrument=bool(getattr(plugin, "is_instrument", False)),
                 parameters=len(getattr(plugin, "parameters", {}) or {}))
        except Exception as exc:  # noqa: BLE001
            emit(ok=False, error=f"{type(exc).__name__}: {exc}")
        sys.stdout.flush()
        os._exit(0)  # sommige plugins blijven hangen bij het opruimen
    if args.list_plugins:
        try:
            from . import plugins as P

            emit(ok=True, plugins=[item.as_dict() for item in P.scan()])
        except Exception as exc:  # noqa: BLE001
            emit(ok=False, error=f"{type(exc).__name__}: {exc}")
            return 1
        return 0
    if not args.flp or not args.out:
        parser.error("--flp and --out are required")
    try:
        if args.tracks:
            wanted = [int(part) for part in args.tracks.split(",") if part.strip().isdigit()]
            result = write_tracks(args.flp, args.out, mapping, wanted)
        elif args.stems:
            result = write_stems(args.flp, args.out, mapping)
        else:
            result = render(args.flp, args.out, mapping, mixer=args.mixer, plugins=not args.no_plugins,
                            raw=args.raw)
    except ModuleNotFoundError as exc:
        emit(ok=False, error=f"The render engine is not installed ({exc.name} is missing).")
        return 3
    except Exception as exc:  # noqa: BLE001 - alles terug naar DAWScanner
        emit(ok=False, error=f"{type(exc).__name__}: {exc}", trace=traceback.format_exc(limit=-12))  # de diepste regels: daar zit de fout
        return 1
    emit(**result)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
