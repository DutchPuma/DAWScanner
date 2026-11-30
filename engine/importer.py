"""Zet een .flp-bestand om naar het interne :mod:`flp_player.model`."""

from __future__ import annotations

import math
import warnings as pywarnings
from pathlib import Path
from typing import Any, Callable, TypeVar

import pyflp

from .pyflp_compat import patch as _patch_pyflp

_patch_pyflp()

from pyflp.arrangement import ChannelPLItem, PatternPLItem  # noqa: E402
from pyflp.channel import Automation, Instrument, Layer, Sampler
from pyflp.exceptions import ModelNotFound, NoModelsFound
from pyflp.mixer import MixerID, Slot, SlotID, _MixerParamsID  # noqa: PLC2701
from pyflp.plugin import PluginID, VSTPlugin

from .model import (
    ChannelInfo,
    Clip,
    EffectInfo,
    InsertInfo,
    NoteEvent,
    PatternInfo,
    Song,
    Warning,
    audio_clip_offset,
)
from .wrappers import (
    apply_mixer,
    apply_routes,
    attach_native_data,
    file_channel_flags,
    file_mixer,
    file_slots,
    rebuild_effects,
)

T = TypeVar("T")

def _safe(getter: Callable[[], T], default: T) -> T:
    """Leest een pyflp-eigenschap zonder te struikelen over oudere/afwijkende bestanden."""
    try:
        value = getter()
    except Exception:
        return default
    return default if value is None else value


def _int(value: Any, default: int = 0) -> int:
    """Een geheel getal uit pyflp, ook als het bestand NaN of oneindig bevat.

    FL bewaart sommige waarden (zoals het begin van een patternclip) als float;
    in beschadigde of nieuwe bestanden staat daar soms ``nan``. ``int(nan)``
    stopt de hele import, terwijl één onleesbaar veld geen project mag kosten.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return int(round(number))


def _db(value: int | None, divisor: float = 100.0) -> int:
    """Mixer-EQ-gain (centi-decibel) naar tienden van dB, begrensd op +-18 dB."""
    if not value:
        return 0
    return max(-180, min(180, _int(value / divisor * 10)))


def _channel_kind(channel: Any) -> str:
    if isinstance(channel, Sampler):
        return "sampler"
    if isinstance(channel, Instrument):
        return "instrument"
    if isinstance(channel, Automation):
        return "automation"
    if isinstance(channel, Layer):
        return "layer"
    return "onbekend"


def _channel_name(channel: Any) -> str:
    name = _safe(lambda: channel.display_name, "") or _safe(lambda: channel.name, "")
    return str(name).strip() or f"Kanaal {_safe(lambda: channel.iid, 0) + 1}"


def _read_channel(channel: Any) -> ChannelInfo:
    iid = _int(_safe(lambda: channel.iid, 0))
    kind = _channel_kind(channel)
    sample_path = _safe(lambda: channel.sample_path, None)
    plugin = _safe(lambda: channel.plugin, None)
    plugin_name = _safe(lambda: plugin.name, None) if plugin is not None else None
    plugin_path = _safe(lambda: plugin.plugin_path, "") if isinstance(plugin, VSTPlugin) else ""
    plugin_vendor = _safe(lambda: plugin.vendor, "") if isinstance(plugin, VSTPlugin) else ""
    plugin_state = _safe(lambda: plugin.state, b"") if isinstance(plugin, VSTPlugin) else b""

    return ChannelInfo(
        iid=iid,
        name=_channel_name(channel),
        kind=kind,
        insert=_int(_safe(lambda: channel.insert, 0)),
        volume=_int(_safe(lambda: channel.volume, 10000), 10000),
        pan=_int(_safe(lambda: channel.pan, 6400), 6400),
        root_key=_int(_safe(lambda: channel.keyboard.root_note, 60), 60),
        fine_tune=_int(_safe(lambda: channel.keyboard.fine_tune, 0)),
        enabled=bool(_safe(lambda: channel.enabled, True)),
        sample_path=str(sample_path) if sample_path else None,
        plugin_name=str(plugin_name) if plugin_name else None,
        plugin_path=str(plugin_path or ""),
        plugin_vendor=str(plugin_vendor or ""),
        plugin_is_vst=isinstance(plugin, VSTPlugin),
        plugin_state=bytes(plugin_state) if isinstance(plugin_state, (bytes, bytearray)) else b"",
    )


def _read_effect(slot: Any, enabled: bool | None = None) -> EffectInfo | None:
    name = _safe(lambda: slot.name, "") or ""
    internal = _safe(lambda: slot.internal_name, "") or ""
    plugin = _safe(lambda: slot.plugin, None)
    index = _int(_safe(lambda: slot.index, 0))

    if not name and plugin is None:
        return None

    params: dict[str, object] = {}
    if enabled is None:
        enabled = _safe(lambda: slot.enabled, True) is not False

    if isinstance(plugin, VSTPlugin):
        vst_name = str(_safe(lambda: plugin.name, "") or name or "VST3").strip()
        vendor = str(_safe(lambda: plugin.vendor, "") or "").strip()
        path = str(_safe(lambda: plugin.plugin_path, "") or "").strip()
        # FL bewaart de preset van een VST3 als bytes; Pedalboard kan die
        # met raw_state aan de plugin geven. Lukt dat niet, dan blijft de
        # plugin op zijn eigen defaultpreset staan.
        state = _safe(lambda: plugin.state, b"") or b""
        # Oudere FLP's markeren native effects soms als "Fruity Wrapper"
        # zonder pad of vendor; herken ze aan hun Image-Line-naam.
        native_prefixes = (
            "fruity", "fruit kick", "soundgoodizer", "maximus", "sytrus", "harmor",
            "harmless", "edison", "slicex", "gross beat", "vocodex", "boobass", "plucked",
        )
        if not path and (name or vst_name).casefold().startswith(native_prefixes):
            return EffectInfo(
                index=index,
                name=name or vst_name,
                internal_name=internal or vst_name,
                kind="native",
                enabled=enabled,
                params=params,
            )
        return EffectInfo(
            index=index,
            name=name or vst_name,
            internal_name=internal or "Fruity Wrapper",
            kind="vst",
            enabled=enabled,
            vst_name=vst_name,
            vst_vendor=vendor,
            vst_path=path,
            vst_state=bytes(state) if isinstance(state, (bytes, bytearray)) else b"",
        )

    # Enkele native effecten heeft pyflp wél uitgelezen; neem die waarden mee.
    if plugin is not None:
        for attr in ("volume", "pan", "dry", "send_to", "stereo_separation"):
            value = getattr(plugin, attr, None)
            if isinstance(value, (int, float)):
                params[attr] = value

    kind = "native" if internal or name else "unknown"
    return EffectInfo(
        index=index,
        name=name or internal,
        internal_name=internal,
        kind=kind,
        enabled=enabled,
        params=params,
    )


def _mixer_param_groups(mixer: Any) -> dict[int, dict[str, Any]]:
    """Lees de mixerparameters per track.

    FL Studio 2025 gebruikt in ``channel_data`` een globale track-id in de
    bovenste bits in plaats van het oude insertnummer. PyFLP maskeert die id
    met 7 bits, waardoor alle inserts vanaf track 64 hun fader, EQ en
    effectstatus verliezen. Door de id zelf te gebruiken blijven die waarden
    beschikbaar.
    """
    try:
        event = mixer.events.first(MixerID.Params)
    except (KeyError, AttributeError):
        return {}

    groups: dict[int, dict[str, Any]] = {}
    for item in event.data:
        try:
            channel_data = int(item["channel_data"])
            param_id = item["id"]
        except (KeyError, TypeError, ValueError):
            continue
        track = channel_data >> 6
        slot = channel_data & 0x3F
        group = groups.setdefault(track, {"slots": {}, "own": {}})
        if param_id in (_MixerParamsID.SlotEnabled, _MixerParamsID.SlotMix):
            group["slots"].setdefault(slot, {})[param_id] = item
        else:
            group["own"][param_id] = item
    return groups


def _param(group: dict[str, Any], param_id: int, default: int) -> int:
    item = group.get("own", {}).get(param_id)
    if item is None:
        return default
    try:
        return int(item["msg"])
    except (KeyError, TypeError, ValueError):
        return default


def _insert_slots(insert: Any, group: dict[str, Any]) -> list[tuple[Any, bool]]:
    """Lees de effectslots zonder PyFLP's aanname over insertnummers.

    ``Insert.__iter__`` verwacht dat de mixergroep bij het insertnummer hoort.
    Voor FL 2025 is dat niet zo; de slotevents zelf zijn wel bruikbaar.
    """
    slots: list[tuple[Any, bool]] = []
    try:
        divisions = insert.events.divide(SlotID.Index, *SlotID, *PluginID)
    except Exception:
        return slots
    for index, events in enumerate(divisions):
        try:
            slot = Slot(events, params=[])
        except Exception:
            continue
        slot_params = group.get("slots", {}).get(index, {})
        enabled_item = slot_params.get(_MixerParamsID.SlotEnabled)
        enabled = True
        if enabled_item is not None:
            try:
                enabled = int(enabled_item["msg"]) != 0
            except (KeyError, TypeError, ValueError):
                pass
        slots.append((slot, enabled))
    return slots


def _read_inserts(project: Any, warnings: list[Warning]) -> list[InsertInfo]:
    inserts: list[InsertInfo] = []
    try:
        mixer = project.mixer
        raw_inserts = list(mixer)
    except (NoModelsFound, ModelNotFound):
        return [InsertInfo(iid=0, name="Master")]

    groups = _mixer_param_groups(mixer)
    version_major = _int(getattr(getattr(project, "version", None), "major", 0))
    # FL Studio 2025 bewaart geen "current"-insert meer vooraan: de eerste
    # subtree is de master. Bij oudere projecten is de eerste subtree juist
    # de "current"-verwijzing en moet die overgeslagen worden.
    modern = version_major >= 25 and len(raw_inserts) > 1

    if modern:
        actual = list(enumerate(raw_inserts))
        regular_tracks = sorted(track for track in groups if track >= 64)
        regular_iids = list(range(1, len(raw_inserts)))
        track_for = dict(zip(regular_iids, regular_tracks))
        used = set(regular_tracks)
        leftovers = [track for track in sorted(groups) if track != 0 and track not in used]
        track_for[0] = leftovers[-1] if leftovers else 0
    else:
        actual = [(_int(_safe(lambda ins=ins: ins.iid, 0)), ins) for ins in raw_inserts]
        track_for = {iid: iid for iid, _ in actual}

    for iid, insert in actual:
        if iid < 0:  # oude FLP's: "current" is een verwijzing, geen eigen kanaal
            continue
        group = groups.get(track_for.get(iid, iid), {})
        name = str(_safe(lambda: insert.name, "") or "").strip() or (
            "Master" if iid == 0 else f"Insert {iid}"
        )
        # FL slaat insertpan op als -6400..6400 (0 = midden); het model
        # gebruikt 0..12800, net als kanaalpan.
        raw_pan = max(-6400, min(6400, _param(group, _MixerParamsID.Pan, 0)))
        info = InsertInfo(
            iid=iid,
            name=name,
            volume=max(0, min(16000, _param(group, _MixerParamsID.Volume, 12800))),
            pan=raw_pan + 6400,
            solo=bool(_safe(lambda: insert.is_solo, False)),
            enabled=bool(_safe(lambda: insert.enabled, True)),
            bypassed=bool(_safe(lambda: insert.bypassed, False)),
        )

        low = _param(group, _MixerParamsID.LowGain, 0)
        mid = _param(group, _MixerParamsID.MidGain, 0)
        high = _param(group, _MixerParamsID.HighGain, 0)
        info.low_gain = _db(low)
        info.mid_gain = _db(mid)
        info.high_gain = _db(high)
        info.low_freq = _param(group, _MixerParamsID.LowFreq, 5777)
        info.mid_freq = _param(group, _MixerParamsID.MidFreq, 33145)
        info.high_freq = _param(group, _MixerParamsID.HighFreq, 55825)

        for slot, slot_enabled in _insert_slots(insert, group):
            effect = _read_effect(slot, slot_enabled)
            if effect is not None:
                info.effects.append(effect)
        info.effects.sort(key=lambda e: e.index)
        inserts.append(info)

    if not inserts:
        inserts = [InsertInfo(iid=0, name="Master")]

    inserts.sort(key=lambda i: i.iid)
    if inserts[0].iid != 0:
        inserts.insert(0, InsertInfo(iid=0, name="Master"))

    total_effects = sum(len(i.effects) for i in inserts)
    if total_effects:
        warnings.append(
            Warning(
                f"{total_effects} effect(s) read from the mixer."
                " Native FL effects are approximated; installed VST3s are loaded.",
                "info",
                "effecten",
            )
        )

    missing_vst = sum(1 for i in inserts for e in i.effects if e.is_vst)
    if missing_vst:
        warnings.append(
            Warning(
                f"{missing_vst} VST3 slot(s) found; plugins that are not installed stay silent.",
                "info",
                "vst",
            )
        )
    return inserts


def _read_patterns(project: Any) -> list[PatternInfo]:
    patterns: list[PatternInfo] = []
    try:
        for pattern in project.patterns:
            iid = _int(_safe(lambda: pattern.iid, len(patterns) + 1), len(patterns) + 1)
            info = PatternInfo(
                iid=iid,
                name=str(_safe(lambda: pattern.name, "") or "").strip() or f"Pattern {iid}",
                length=_int(_safe(lambda: pattern.length, 0)),
            )
            for note in _safe(lambda: list(pattern.notes), []):
                key = _int(_safe(lambda: note["key"], 60), 60)
                length = _int(_safe(lambda: note.length, 0))
                info.notes.append(
                    NoteEvent(
                        channel=_int(_safe(lambda: note.rack_channel, 0)),
                        key=key,
                        start=_int(_safe(lambda: note.position, 0)),
                        length=length,
                        velocity=_int(_safe(lambda: note.velocity, 100), 100),
                        pan=_int(_safe(lambda: note.pan, 64), 64),
                        slide=bool(_safe(lambda: note.slide, False)),
                    )
                )
            if not info.length:
                info.length = max(
                    (n.start + max(n.length, 1) for n in info.notes),
                    default=0,
                )
            if not info.length:
                info.length = project.ppq * 4 if project.ppq else 384
            patterns.append(info)
    except (NoModelsFound, ModelNotFound):
        pass
    return patterns


def _read_clips(
    project: Any, patterns: list[PatternInfo], warnings: list[Warning]
) -> tuple[list[Clip], str]:
    clips: list[Clip] = []
    arrangement_name = ""

    try:
        arrangements = project.arrangements
        try:
            arrangement = arrangements.current
        except (ModelNotFound, NoModelsFound):
            arrangement = None
        if arrangement is None:
            try:
                arrangement = next(iter(arrangements))
            except StopIteration:
                arrangement = None
        if arrangement is not None:
            arrangement_name = str(_safe(lambda: arrangement.name, "") or "Arrangement")
            for track in arrangement.tracks:
                for item in track:
                    if isinstance(item, PatternPLItem):
                        if _safe(lambda: item.muted, False):
                            continue
                        pattern = _safe(lambda: item.pattern, None)
                        if pattern is None:
                            continue
                        pattern_iid = _int(_safe(lambda: pattern.iid, 0))
                        length = _int(_safe(lambda: item.length, 0))
                        offset = max(0, _int(_safe(lambda: item.offsets[0], 0)))
                        if not length:
                            pattern_info = next((p for p in patterns if p.iid == pattern_iid), None)
                            length = pattern_info.length if pattern_info else 0
                        if length:
                            clips.append(
                                Clip(pattern=pattern_iid, start=_int(_safe(lambda: item.position, 0)),
                                     length=length, offset=offset)
                            )
                    elif isinstance(item, ChannelPLItem):
                        if _safe(lambda: item.muted, False):
                            continue
                        channel = _safe(lambda: item.channel, None)
                        channel_iid = _int(_safe(lambda: channel.iid, -1), -1)
                        length = _int(_safe(lambda: item.length, 0))
                        if channel_iid < 0 or length <= 0:
                            continue
                        clips.append(
                            Clip(
                                start=_int(_safe(lambda: item.position, 0)),
                                length=length,
                                channel=channel_iid,
                                offset_seconds=audio_clip_offset(_safe(lambda: item.offsets, None)),
                            )
                        )
        missing = list(getattr(arrangement, "__dict__", {}).get("_dawscanner_missing", [])) if arrangement else []
        if missing:
            kinds = sorted({kind for kind, _, _ in missing})
            numbers = sorted({number for _, number, _ in missing})[:8]
            warnings.append(
                Warning(
                    f"{len(missing)} playlist block(s) point to a {' or '.join(kinds)} that no longer exists "
                    f"(number {', '.join(str(n) for n in numbers)}); those blocks are skipped.",
                    "warning",
                    "playlist",
                )
            )
    except (NoModelsFound, ModelNotFound, AttributeError, IndexError, KeyError):
        clips = []

    if clips:
        clips.sort(key=lambda c: c.start)
        return clips, arrangement_name

    # Geen (bruikbare) playlist: zet de patronen na elkaar neer.
    if patterns:
        cursor = 0
        for pattern in patterns:
            clips.append(Clip(pattern=pattern.iid, start=cursor, length=pattern.length))
            cursor += pattern.length
        warnings.append(
            Warning(
                "No playlist found; the patterns are played one after the other.",
                "warning",
                "playlist",
            )
        )
    return clips, arrangement_name or "No arrangement"


def load_song(path: str | Path) -> Song:
    """Leest een .flp-bestand in. Gooit een leesbare fout bij een ongeldig bestand."""
    path = Path(path)
    with pywarnings.catch_warnings():
        # Oudere FLP's hebben soms een afwijkende VST-wrapper; pyflp waarschuwt
        # daarover, maar kan het bestand verder prima lezen.
        pywarnings.filterwarnings(
            "ignore", message="VSTPluginEvent: Unknown marker.*", category=RuntimeWarning
        )
        project = pyflp.parse(str(path))

    warnings: list[Warning] = []
    bpm = _safe(lambda: float(project.tempo), 140.0)
    if not math.isfinite(bpm) or bpm <= 0:
        bpm = 140.0
    ppq = _int(_safe(lambda: project.ppq, 96), 96) or 96
    version = _safe(lambda: str(project.version), "onbekend")
    title = str(_safe(lambda: project.title, "") or path.stem)

    channels = [_read_channel(ch) for ch in _safe(lambda: list(project.channels), [])]
    channel_flags = file_channel_flags(path)
    for channel in channels:
        flags = channel_flags.get(channel.iid)
        if flags:
            channel.normalize = flags.get("normalize", False)
            channel.invert = flags.get("invert", False)
            if "insert" in flags:  # FL 25: de route staat niet meer waar pyflp hem zoekt
                channel.insert = flags["insert"]
    inserts = _read_inserts(project, warnings)
    slots = file_slots(path)
    mixer = file_mixer(path)
    if _int(getattr(getattr(project, "version", None), "major", 0)) >= 25:
        rebuild_effects(inserts, slots)
        apply_mixer(inserts, mixer, _db)
    else:
        attach_native_data(inserts, slots)
    apply_routes(inserts, mixer)
    patterns = _read_patterns(project)
    clips, arrangement_name = _read_clips(project, patterns, warnings)

    insert_ids = {insert.iid for insert in inserts}
    for channel in channels:
        if channel.insert == -1:
            channel.insert = 0
        if channel.insert not in insert_ids:
            channel.insert = 0

    note_counts: dict[int, int] = {}
    for pattern in patterns:
        for note in pattern.notes:
            note_counts[note.channel] = note_counts.get(note.channel, 0) + 1
    clip_counts: dict[int, int] = {}
    for clip in clips:
        if clip.is_audio:
            clip_counts[clip.channel] = clip_counts.get(clip.channel, 0) + 1
    for channel in channels:
        channel.note_count = note_counts.get(channel.iid, 0)
        channel.clip_count = clip_counts.get(channel.iid, 0)
        # Generators met noten worden standaard gereconstrueerd; missende samples
        # blijven opt-in zodat een echte samplefout zichtbaar blijft.
        if channel.is_generator and channel.note_count > 0:
            channel.revive = True

    active_generators: list[str] = []
    silent_generators: list[str] = []
    automation: list[str] = []
    for channel in channels:
        if channel.is_generator:
            name = channel.plugin_name or channel.name
            if channel.note_count > 0:
                active_generators.append(name)
            else:
                silent_generators.append(name)
        elif channel.kind == "automation":
            automation.append(channel.name)

    if active_generators:
        unique = sorted(set(active_generators))
        preview = ", ".join(unique[:4]) + ("..." if len(unique) > 4 else "")
        warnings.append(
            Warning(
                f"{len(active_generators)} generator(s) with notes are rebuilt with "
                f"Project Revival: {preview}.",
                "info",
                "generator",
            )
        )
    if silent_generators:
        unique = sorted(set(silent_generators))
        preview = ", ".join(unique[:4]) + ("..." if len(unique) > 4 else "")
        warnings.append(
            Warning(
                f"No notes found for generator(s): {preview}. There is nothing to "
                "rebuild until those channels have a pattern or audio clip.",
                "warning",
                "generator",
            )
        )
    if automation:
        preview = ", ".join(automation[:4]) + ("..." if len(automation) > 4 else "")
        warnings.append(
            Warning(
                f"{len(automation)} automation channel(s) are not played: {preview}.",
                "warning",
                "generator",
            )
        )

    if not any(ch.is_renderable or ch.can_revive for ch in channels):
        warnings.append(
            Warning(
                "No channels that make sound. Choose a project with samples or "
                "notes, or link the samples.",
                "error",
                "samples",
            )
        )

    if any(e.kind == "native" for insert in inserts for e in insert.effects):
        warnings.append(
            Warning(
                "Native FL effects are approximated with equivalent effects; presets and "
                "plugin parameters cannot always be read.",
                "info",
                "effecten",
            )
        )

    song = Song(
        path=str(path),
        title=title,
        bpm=bpm,
        ppq=ppq,
        version=str(version),
        channels=channels,
        inserts=inserts,
        patterns=patterns,
        clips=clips,
        warnings=warnings,
        arrangement_name=arrangement_name,
    )
    return song
