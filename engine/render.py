"""Offline audio-engine voor FLP-projecten."""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import guard
from . import plugins as P
from . import routing as R
from .effects import EffectStatus, InsertChain, build_insert_chain
from .model import ChannelInfo, Song, Warning
from .revival import default_hold, family_label, render_note, render_vst_instrument
from .routing import fader_gain
from .samples import SampleLibrary, is_audio_file, resolve_project_sample
from .vst import load_instrument

SAMPLE_RATE = 44100
TAIL_SECONDS = 4.0
MAX_STEM_BYTES = 1_200_000_000

Progress = Callable[[int, str], None]




def channel_gain(value: int) -> float:
    value = max(0, min(12800, int(value if value is not None else 10000)))
    if value == 0:
        return 0.0
    return float(min(1.9, (value / 10000.0) ** 2.4))


def pan_gains(pan: int, centre: int = 6400) -> tuple[float, float]:
    """Equal-power pan voor noten en kanalen, met het midden op 0 dB zoals in FL.

    Gemeten tegen een export uit FL Studio 2025: een kanaal in het midden klinkt
    op vol niveau (niet -3 dB); helemaal opzij is die kant +3 dB.
    """
    centre = max(1, centre)
    position = max(-1.0, min(1.0, (pan - centre) / centre))
    angle = (position + 1.0) * math.pi / 4.0
    return math.cos(angle) * math.sqrt(2.0), math.sin(angle) * math.sqrt(2.0)


def balance_gains(pan: int, centre: int = 6400) -> tuple[float, float]:
    """Balans-pan voor mixerfaders: midden blijft 0 dB (1.0 / 1.0)."""
    centre = max(1, centre)
    position = max(-1.0, min(1.0, (pan - centre) / centre))
    if position < 0:
        return 1.0, 1.0 + position
    return 1.0 - position, 1.0


def apply_sample_fx(audio: np.ndarray, channel: ChannelInfo) -> np.ndarray:
    """FL's samplebewerkingen van het kanaal: Normalize (piek naar 0 dB) en omgekeerde polariteit.

    Een kopie: de samplebibliotheek deelt hetzelfde bestand met andere kanalen.
    """
    if not (channel.normalize or channel.invert) or audio.size == 0:
        return audio
    out = np.array(audio, dtype=np.float32, copy=True)
    if channel.normalize:
        peak = float(np.max(np.abs(out)))
        if peak > 1e-6:
            out *= 1.0 / peak
    if channel.invert:
        out *= -1.0
    return out


def note_pan(note_pan_value: int, channel_pan: int) -> int:
    """Combineert nootpan (0..128) en kanaalpan (0..12800)."""
    note = (note_pan_value - 64) / 64.0
    channel = (channel_pan - 6400) / 6400.0
    position = max(-1.0, min(1.0, note + channel))
    return int(round(6400 + position * 6400))


StemSink = Callable[[int, np.ndarray, np.ndarray, dict], None]


def _clean_name(path: str) -> str:
    return str(path).strip().strip('"').replace("\\", "/")


@dataclass
class RenderResult:
    mix: np.ndarray
    stems: dict[int, np.ndarray]
    master_chain: InsertChain | None
    sample_rate: int
    duration: float
    effect_status: dict[tuple[int, int], EffectStatus]
    warnings: list[Warning]
    render_seconds: float
    live_mix: bool
    peak: float = 0.0
    sample_files: dict[int, str] = field(default_factory=dict)
    sample_errors: dict[int, str] = field(default_factory=dict)
    has_audio: bool = True
    revived: dict[int, str] = field(default_factory=dict)
    plugins: list[dict] = field(default_factory=list)


@dataclass
class _NoteJob:
    start_sample: int
    gate_samples: int | None
    audio: np.ndarray
    ratio: float
    left: float
    right: float


class Renderer:
    def __init__(self, song: Song, sample_rate: int = SAMPLE_RATE) -> None:
        self.song = song
        self.sample_rate = sample_rate
        self.library = SampleLibrary(sample_rate)
        self.warnings: list[Warning] = []
        self.effect_status: dict[tuple[int, int], EffectStatus] = {}
        self.audio: dict[int, np.ndarray] = {}
        self.sample_files: dict[int, str] = {}
        self.sample_errors: dict[int, str] = {}
        self.revival_kind: dict[int, str] = {}
        self._instruments: dict[int, object] = {}
        self.plugin_report: list[P.PluginReport] = []
        self._warned: set[str] = set()

    # ------------------------------------------------------------------ utils
    def _warn(self, text: str, severity: str = "warning", category: str = "") -> None:
        if text in self._warned:
            return
        self._warned.add(text)
        self.warnings.append(Warning(text, severity, category))

    def _progress(self, progress: Progress | None, value: int, message: str) -> None:
        if progress is not None:
            progress(max(0, min(100, int(value))), message)

    def _load_samples(self, progress: Progress | None) -> None:
        base = Path(self.song.path).parent
        channels = [c for c in self.song.channels if c.kind in ("sampler", "instrument")]
        missing: list[str] = []
        for index, channel in enumerate(channels):
            self._progress(progress, 2 + int(16 * index / max(1, len(channels))), f"Loading sample: {channel.name}")
            if not channel.sample_path:
                continue
            if not is_audio_file(channel.sample_path):
                # FL bewaart soms een kanaalpreset (.fst) op de plek van de sample;
                # dat is geen geluid. Overslaan in plaats van een foutmelding.
                channel.sample_error = "not an audio file"
                self._warn(f"'{channel.name}' points to a channel preset "
                           f"({Path(_clean_name(channel.sample_path)).suffix}), not a sample; it is skipped.",
                           "info", "samples")
                continue
            path = resolve_project_sample(channel.sample_path, base, channel.name)
            if path is None:
                channel.sample_error = "not found"
                self.sample_errors[channel.iid] = "not found"
                missing.append(channel.name)
                continue
            try:
                self.audio[channel.iid] = apply_sample_fx(self.library.load(path), channel)
                channel.sample_file = str(path)
                channel.sample_error = None
                self.sample_files[channel.iid] = str(path)
            except Exception as exc:
                channel.sample_error = str(exc)
                self.sample_errors[channel.iid] = str(exc)
                self._warn(f"Sample '{path.name}' could not be loaded: {exc}", "error", "samples")

        if missing:
            names = ", ".join(missing[:4]) + ("..." if len(missing) > 4 else "")
            self._warn(
                f"{len(missing)} sample(s) not found ({names}). Put the samples next to the "
                "project or in a Samples folder, or add your sample library in Settings.",
                "warning",
                "samples",
            )

    # --------------------------------------------------------------- revival
    def _prepare_revival(self, progress: Progress | None = None) -> None:
        """Kiest per hersteld kanaal een VST3-instrument of de synth-fallback."""
        candidates = [
            channel for channel in self.song.channels
            if channel.revive and channel.can_revive
        ]
        for index, channel in enumerate(candidates):
            self._progress(
                progress,
                18 + int(4 * index / max(1, len(candidates))),
                f"Project Revival: {channel.name}",
            )
            engine = family_label(channel)
            if channel.plugin_is_vst:
                label = channel.plugin_name or channel.name
                try:
                    loaded = load_instrument(channel)
                except LookupError as exc:
                    self.plugin_report.append(P.PluginReport(
                        channel.name, label, "missing", "", f"{exc} A built-in synth stands in."))
                except Exception as exc:  # noqa: BLE001
                    self.plugin_report.append(P.PluginReport(
                        channel.name, label, "error", "", f"{str(exc)[:160]} A built-in synth stands in."))
                else:
                    self._instruments[channel.iid] = loaded.plugin
                    engine = f"{loaded.item.format.upper()} · {loaded.item.name}"
                    self.plugin_report.append(P.PluginReport(
                        channel.name, loaded.item.name, "preset" if loaded.preset else "default",
                        loaded.item.format,
                        "" if loaded.preset else "The preset from the project could not be applied."))
            self.revival_kind[channel.iid] = engine

        if self.revival_kind:
            names = []
            for iid, engine in self.revival_kind.items():
                channel = self.song.channel(iid)
                names.append(f"{channel.name if channel else iid} ({engine})")
            preview = ", ".join(names[:4]) + ("..." if len(names) > 4 else "")
            self._warn(
                f"Project Revival rebuilds {len(names)} channel(s): {preview}.",
                "info",
                "revival",
            )

    def _render_revival(
        self,
        channel: ChannelInfo,
        note,
        hold_seconds: float,
        seed: int,
    ) -> np.ndarray:
        instrument = self._instruments.get(channel.iid)
        if instrument is not None:
            try:
                return render_vst_instrument(
                    instrument, note, hold_seconds, self.sample_rate
                )
            except Exception as exc:
                self._instruments.pop(channel.iid, None)
                self.revival_kind[channel.iid] = family_label(channel)
                self._warn(
                    f"VST3 instrument for '{channel.name}' gave no usable audio "
                    f"({exc}); a built-in synth takes over.",
                    "warning",
                    "revival",
                )
        return render_note(channel, note, hold_seconds, self.sample_rate, seed)

    # ------------------------------------------------------------------ notes
    def _jobs_for_insert(self, insert_iid: int) -> list[_NoteJob]:
        jobs: list[_NoteJob] = []
        tick_seconds = self.song.tick_seconds()
        for clip in self.song.clips:
            if clip.is_audio:
                continue
            pattern = self.song.pattern(clip.pattern)
            if pattern is None or pattern.length <= 0:
                continue
            repeats = max(1, math.ceil((clip.offset + clip.length) / pattern.length))
            clip_end = clip.start + clip.length
            for repeat in range(repeats):
                base = clip.start - clip.offset + repeat * pattern.length
                for note in pattern.notes:
                    channel = self.song.channel(note.channel)
                    if channel is None or channel.insert != insert_iid:
                        continue
                    if channel.iid in self._instruments:
                        continue  # een echte instrumentplugin speelt het hele kanaal in één keer
                    has_sample = channel.iid in self.audio
                    reviving = channel.iid in self.revival_kind
                    if not has_sample and not reviving:
                        continue
                    start_tick = base + note.start
                    if start_tick < clip.start or start_tick >= clip_end:
                        continue
                    start_sample = max(0, int(round(start_tick * tick_seconds * self.sample_rate)))
                    left, right = pan_gains(note_pan(note.pan, channel.pan))
                    gain = channel_gain(channel.volume) * max(0.0, min(1.3, note.velocity / 100.0))

                    if has_sample:
                        audio = self.audio[channel.iid]
                        semitones = (note.key - channel.root_key) - channel.fine_tune / 100.0
                        ratio = float(2.0 ** (semitones / 12.0))
                        if ratio <= 0 or not math.isfinite(ratio):
                            continue
                        ratio = max(0.03125, min(32.0, ratio))
                        if note.length > 0:
                            end_tick = min(start_tick + note.length, clip_end)
                            gate = max(1, int(round((end_tick - start_tick) * tick_seconds * self.sample_rate)))
                        else:
                            gate = None
                    else:
                        if note.length > 0:
                            end_tick = min(start_tick + note.length, clip_end)
                            hold = max(0.03, (end_tick - start_tick) * tick_seconds)
                        else:
                            hold = default_hold(channel)
                        seed = channel.iid * 1_000_003 + start_sample + note.key
                        audio = self._render_revival(channel, note, hold, seed)
                        ratio = 1.0
                        gate = None

                    jobs.append(
                        _NoteJob(
                            start_sample=start_sample,
                            gate_samples=gate,
                            audio=audio,
                            ratio=ratio,
                            left=left * gain,
                            right=right * gain,
                        )
                    )
        return jobs

    def _midi_events(self, channel_iid: int) -> list[tuple[bytes, float]]:
        """Alle noten van één kanaal als MIDI (bericht, tijd in seconden)."""
        events: list[tuple[float, int, bytes]] = []
        tick_seconds = self.song.tick_seconds()
        channel = self.song.channel(channel_iid)
        for clip in self.song.clips:
            if clip.is_audio:
                continue
            pattern = self.song.pattern(clip.pattern)
            if pattern is None or pattern.length <= 0:
                continue
            repeats = max(1, math.ceil((clip.offset + clip.length) / pattern.length))
            clip_end = clip.start + clip.length
            for repeat in range(repeats):
                base = clip.start - clip.offset + repeat * pattern.length
                for note in pattern.notes:
                    if note.channel != channel_iid:
                        continue
                    start_tick = base + note.start
                    if start_tick < clip.start or start_tick >= clip_end:
                        continue
                    key = max(0, min(127, int(note.key)))
                    velocity = max(1, min(127, int(round(note.velocity * 1.27))))
                    if note.length > 0:
                        end_tick = min(start_tick + note.length, clip_end)
                        hold = max(0.02, (end_tick - start_tick) * tick_seconds)
                    else:
                        hold = default_hold(channel) if channel else 0.25
                    on = start_tick * tick_seconds
                    events.append((on, 1, bytes([0x90, key, velocity])))
                    events.append((on + hold, 0, bytes([0x80, key, 0])))
        events.sort(key=lambda item: (item[0], item[1]))
        return [(message, time) for time, _, message in events]

    def _instrument_stem(self, channel: ChannelInfo, total_samples: int) -> np.ndarray | None:
        """Het hele kanaal door zijn instrumentplugin, met kanaalvolume en -pan."""
        plugin = self._instruments.get(channel.iid)
        events = self._midi_events(channel.iid)
        if plugin is None or not events:
            return None
        try:
            audio = plugin(events, duration=total_samples / self.sample_rate, sample_rate=self.sample_rate,
                           num_channels=2, reset=True)
        except Exception as exc:  # noqa: BLE001
            self._warn(f"The instrument on '{channel.name}' gave no audio ({exc}).", "warning", "plugins")
            return None
        data = np.asarray(audio, dtype=np.float32)
        if data.ndim == 1:
            data = np.stack([data, data])
        if data.shape[0] == 1:
            data = np.repeat(data, 2, axis=0)
        data = np.nan_to_num(data[:2].T)
        out = np.zeros((total_samples, 2), dtype=np.float32)
        n = min(total_samples, len(data))
        left, right = pan_gains(channel.pan)
        gain = channel_gain(channel.volume)
        out[:n, 0] = data[:n, 0] * left * gain
        out[:n, 1] = data[:n, 1] * right * gain
        return out

    def _audio_clip_jobs(self, insert_iid: int) -> list[_NoteJob]:
        """Audioclips uit de playlist: het kanaalsample op zijn plek en lengte."""
        jobs: list[_NoteJob] = []
        tick_seconds = self.song.tick_seconds()
        for clip in self.song.clips:
            if not clip.is_audio:
                continue
            channel = self.song.channel(clip.channel)
            if channel is None or channel.iid not in self.audio:
                continue
            if channel.insert != insert_iid:
                continue
            start_sample = max(0, int(round(clip.start * tick_seconds * self.sample_rate)))
            gate = max(1, int(round(clip.length * tick_seconds * self.sample_rate)))
            audio = self.audio[channel.iid]
            offset = max(0, int(round(clip.offset_seconds * self.sample_rate)))
            if offset:
                audio = audio[offset:]
                if len(audio) == 0:
                    continue
            left, right = pan_gains(channel.pan)
            gain = channel_gain(channel.volume)
            jobs.append(
                _NoteJob(
                    start_sample=start_sample,
                    gate_samples=gate,
                    audio=audio,
                    ratio=1.0,
                    left=left * gain,
                    right=right * gain,
                )
            )
        return jobs

    def _render_jobs(self, stem: np.ndarray, jobs: Iterable[_NoteJob]) -> None:
        total = len(stem)
        for job in jobs:
            audio = job.audio
            source_length = len(audio)
            if source_length == 0:
                continue
            max_out = int(math.ceil(source_length / job.ratio))
            length = max_out if job.gate_samples is None else min(max_out, job.gate_samples)
            if length <= 0:
                continue
            if job.start_sample >= total:
                continue
            length = min(length, total - job.start_sample)
            if length <= 0:
                continue

            index = np.arange(length, dtype=np.float64) * job.ratio
            index = np.minimum(index, source_length - 1)
            lower = index.astype(np.int64)
            upper = np.minimum(lower + 1, source_length - 1)
            fraction = (index - lower)[:, None]
            block = audio[lower] * (1.0 - fraction) + audio[upper] * fraction

            attack = min(length, int(0.002 * self.sample_rate))
            if attack > 1:
                block[:attack] *= np.linspace(0.0, 1.0, attack, dtype=np.float32)[:, None]
            release = min(length, int(0.012 * self.sample_rate))
            if release > 1:
                block[-release:] *= np.linspace(1.0, 0.0, release, dtype=np.float32)[:, None]

            block[:, 0] *= job.left
            block[:, 1] *= job.right
            stem[job.start_sample:job.start_sample + length] += block.astype(np.float32, copy=False)

    # ----------------------------------------------------------------- chains
    @staticmethod
    def _process(chain: InsertChain | None, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        if chain is None or len(chain) == 0:
            return audio
        try:
            # Per externe plugin bewaakt: een hangende of te trage plugin (Auto-Tune)
            # wordt overgeslagen in plaats van de hele render te laten vastlopen.
            board = chain.board if isinstance(chain, InsertChain) else chain
            processed = guard.run_board(board, audio.T, sample_rate, reset=True)
        except Exception:
            return audio
        processed = np.asarray(processed, dtype=np.float32)
        if processed.ndim == 1:
            processed = np.repeat(processed[:, None], 2, axis=1)
        if processed.shape[0] == 2:
            processed = processed.T
        processed = np.nan_to_num(processed, copy=False)
        # De plugins die hun vertraging niet (of te weinig) melden, schuiven de
        # uitvoer op. Haal die verschuiving eraf, of wacht erop als de plugin
        # te veel meldde; zo blijft het spoor op zijn plek in de mix.
        shift = int(getattr(chain, "latency", 0) or 0)
        if shift > 0:
            processed = processed[shift:]
        elif shift < 0:
            lead = np.zeros((-shift, processed.shape[1]), dtype=np.float32)
            processed = np.concatenate([lead, processed], axis=0)
        if len(processed) < len(audio):
            padding = np.zeros((len(audio) - len(processed), processed.shape[1]), dtype=np.float32)
            processed = np.concatenate([processed, padding], axis=0)
        return np.ascontiguousarray(processed[: len(audio)])

    # ------------------------------------------------------------------ mixen
    def mix_stems(
        self,
        stems: dict[int, np.ndarray],
        master_chain: InsertChain | None,
    ) -> np.ndarray:
        song = self.song
        if not stems:
            return np.zeros((1, 2), dtype=np.float32)
        length = max(len(stem) for stem in stems.values())
        premaster = np.zeros((length, 2), dtype=np.float32)
        any_solo = any(insert.solo for insert in song.inserts if not insert.is_master)

        for iid, stem in stems.items():
            insert = song.insert(iid) or song.master
            if not insert.enabled:
                continue
            if iid != 0 and any_solo and not insert.solo:
                continue
            block = stem
            if len(block) < length:
                block = np.pad(block, ((0, length - len(block)), (0, 0)))
            if iid == 0:
                premaster += block
                continue
            gain = fader_gain(insert.volume)
            if gain <= 0:
                continue
            left, right = balance_gains(insert.pan)
            premaster[:, 0] += block[:, 0] * gain * left
            premaster[:, 1] += block[:, 1] * gain * right

        master = song.master
        if not master.enabled:
            return np.zeros_like(premaster)

        premaster = self._process(master_chain, premaster, self.sample_rate)
        gain = fader_gain(master.volume)
        left, right = balance_gains(master.pan)
        premaster[:, 0] *= gain * left
        premaster[:, 1] *= gain * right
        return self._finalise(premaster)

    @staticmethod
    def _finalise(audio: np.ndarray) -> np.ndarray:
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 1.0:
            audio *= 0.999 / peak
        return np.ascontiguousarray(audio, dtype=np.float32)

    # ------------------------------------------------------------------ routing
    def _post(self, audio: np.ndarray, insert, level: float = 1.0) -> np.ndarray:
        """Na de effecten: fader, pan en het sendniveau van een route (een kopie)."""
        gain = fader_gain(insert.volume) * level if insert.enabled else 0.0
        left, right = balance_gains(insert.pan)
        out = np.empty_like(audio)
        out[:, 0] = audio[:, 0] * gain * left
        out[:, 1] = audio[:, 1] * gain * right
        return out

    def _own_audio(self, iid: int, renderable: list, total_samples: int, progress, at: int) -> np.ndarray:
        """Wat de kanalen van dit insert zelf spelen, vóór de effecten."""
        stem = np.zeros((total_samples, 2), dtype=np.float32)
        self._progress(progress, at, f"Mixing channels (insert {iid})...")
        self._render_jobs(stem, self._jobs_for_insert(iid) + self._audio_clip_jobs(iid))
        for channel in renderable:
            if channel.insert == iid and channel.iid in self._instruments:
                self._progress(progress, at, f"Playing {channel.name}...")
                played = self._instrument_stem(channel, total_samples)
                if played is not None:
                    stem += played
        return stem

    def _mix_routed(self, renderable, used_inserts, chains, total_samples, live_mix, stems, progress, stem_sink):
        """Speel de mixer af zoals FL: elk insert door zijn effecten, fader en pan
        naar de inserts waar het heen gaat (bussen en sends), en dan de master.

        Met ``stem_sink`` gaat er per insert ook een spoor voor een sessie uit:
        een insert dat via een bus loopt, krijgt de effecten van die bus erbij
        (het spoor klinkt dan zoals in FL), en een bus houdt alleen zijn eigen
        kanalen en de sends die erop binnenkomen.
        """
        song = self.song
        by_iid = {insert.iid: insert for insert in song.inserts}
        master = song.master
        order = R.plan(song.inserts, set(used_inserts))
        hearing = R.audible(song.inserts)
        bus_in: dict[int, np.ndarray] = {}   # de echte mix: alles wat binnenkomt
        send_in: dict[int, np.ndarray] = {}  # voor sessies: alleen de sends
        own_master = None

        def add(store: dict, iid: int, audio: np.ndarray) -> None:
            if iid in store:
                store[iid] += audio
            else:
                store[iid] = audio.copy()

        for number, iid in enumerate(order):
            insert = by_iid.get(iid)
            if insert is None:
                continue
            at = 22 + int(46 * number / max(1, len(order)))
            own = self._own_audio(iid, renderable, total_samples, progress, at) if iid in used_inserts \
                else np.zeros((total_samples, 2), dtype=np.float32)
            incoming = bus_in.pop(iid, None)
            self._progress(progress, 22 + int(46 * (number + 0.7) / max(1, len(order))),
                           f"Applying effects: {insert.name}...")
            source = own if incoming is None else own + incoming
            wet = self._process(chains.get(iid), source.copy() if stem_sink else source, self.sample_rate)
            found = R.targets(insert)

            if stem_sink is not None:
                self._session_stem(insert, own, incoming, wet, send_in.pop(iid, None), chains, by_iid,
                                   stem_sink, add, send_in)
            if live_mix:
                stems[iid] = wet
            elif iid in hearing:
                for target, level in found.items():
                    add(bus_in, target, self._post(wet, insert, level))
            del wet, own, source

        if 0 in used_inserts:
            own_master = self._own_audio(0, renderable, total_samples, progress, 70)
            if stem_sink is not None:
                extra = send_in.pop(0, None)
                own_session = own_master if extra is None else own_master + extra
                stem_sink(0, own_session, own_session, {"volume": 1.0, "pan": 6400, "muted": False, "via": []})

        self._progress(progress, 75, "Rendering the master...")
        if live_mix:
            if own_master is not None:
                stems[0] = own_master
            return self.mix_stems(stems, chains.get(0)), chains.get(0)
        premaster = bus_in.pop(0, None)
        if premaster is None:
            premaster = np.zeros((total_samples, 2), dtype=np.float32)
        if own_master is not None:
            premaster += own_master
        mix = self._process(chains.get(0), premaster, self.sample_rate)
        gain = fader_gain(master.volume)
        left, right = balance_gains(master.pan)
        mix[:, 0] *= gain * left
        mix[:, 1] *= gain * right
        if not master.enabled:
            mix = np.zeros_like(mix)
        return self._finalise(mix), None

    def _session_stem(self, insert, own, incoming, wet_mix, sends, chains, by_iid, stem_sink, add, send_in):
        """Het sessiespoor van één insert: zijn kanalen door zijn effecten en
        zijn bussen, met de fader van het laatste insert voor de master als
        volume. Sends naar andere bussen gaan naar die bussen."""
        if incoming is None and sends is None:
            wet = wet_mix
        elif sends is None:
            wet = self._process(chains.get(insert.iid), own.copy(), self.sample_rate)
        else:
            wet = self._process(chains.get(insert.iid), own + sends, self.sample_rate)
        dry = own if sends is None else own + sends
        found = R.targets(insert)
        main = R.main_target(insert)
        for target, level in found.items():
            if target != main:
                add(send_in, target, self._post(wet, insert, level))
        meta = {"volume": fader_gain(insert.volume) if insert.enabled else 0.0, "pan": insert.pan,
                "muted": main is None or not insert.enabled, "via": []}
        last = insert
        seen = {insert.iid}
        while main not in (None, 0) and main not in seen and main in by_iid:
            bus = by_iid[main]
            seen.add(main)
            level = found[main]
            wet = self._process(chains.get(main), self._post(wet, last, level), self.sample_rate)
            dry = self._post(dry, last, level)
            meta["via"].append(bus.name or f"Insert {main}")
            last, found, main = bus, R.targets(bus), R.main_target(bus)
            meta = dict(meta, volume=fader_gain(bus.volume) if bus.enabled else 0.0, pan=bus.pan,
                        muted=meta["muted"] or main is None or not bus.enabled)
        stem_sink(insert.iid, wet, dry, meta)

    # ------------------------------------------------------------------ render
    def render(self, progress: Progress | None = None, stem_sink: StemSink | None = None) -> RenderResult:
        """Render het project.

        ``stem_sink(iid, wet, dry)`` krijgt per gebruikte insert de stem met en
        zonder de effecten van die insert (zonder fader en pan), meteen nadat hij
        klaar is. Zo kunnen sporen naar schijf, ook in een project dat te groot
        is om alle stems tegelijk in het geheugen te houden.
        """
        started = time.perf_counter()
        self._progress(progress, 1, "Preparing the project...")
        self._load_samples(progress)
        self._prepare_revival(progress)

        if not self.audio and not self.revival_kind:
            tick_seconds = self.song.tick_seconds()
            duration = min(2.0, max(0.5, self.song.end_tick * tick_seconds))
            total_samples = max(1, int(duration * self.sample_rate))
            self._warn(
                "No channel has a usable sample or notes for Project Revival. "
                "There is nothing to render; check the sample paths or link the samples.",
                "error",
                "samples",
            )
            self._progress(progress, 100, "Done")
            return RenderResult(
                mix=np.zeros((total_samples, 2), dtype=np.float32),
                stems={},
                master_chain=None,
                sample_rate=self.sample_rate,
                duration=duration,
                effect_status={},
                warnings=list(self.warnings),
                render_seconds=time.perf_counter() - started,
                live_mix=False,
                peak=0.0,
                sample_files=dict(self.sample_files),
                sample_errors=dict(self.sample_errors),
                has_audio=False,
                revived={},
            )

        tick_seconds = self.song.tick_seconds()
        duration = max(1.0, self.song.end_tick * tick_seconds + TAIL_SECONDS)
        max_seconds = 20 * 60
        if duration > max_seconds:
            self._warn(
                "The project is longer than 20 minutes; only the first 20 minutes are rendered.",
                "warning",
                "lengte",
            )
            duration = max_seconds
        total_samples = int(duration * self.sample_rate)

        renderable = [
            channel for channel in self.song.channels
            if channel.iid in self.audio or channel.iid in self.revival_kind
        ]
        used_inserts = {0}
        for channel in renderable:
            used_inserts.add(channel.insert)
        if not renderable:
            used_inserts = {0}

        self._progress(progress, 20, "Loading effect chains...")
        chains: dict[int, InsertChain | None] = {}
        for insert in self.song.inserts:
            if insert.iid in used_inserts or insert.effects or not insert.eq_is_flat:
                if any(effect.is_vst for effect in insert.effects):
                    # Plugins laden (en hun presets veilig proberen) kan een minuut duren.
                    names = ", ".join(e.name for e in insert.effects if e.is_vst)[:80]
                    self._progress(progress, 20, f"Loading plugins on {insert.name}: {names}")
                chains[insert.iid] = build_insert_chain(
                    insert, self.song.bpm, self.effect_status, self.plugin_report)
        summary = P.describe(self.plugin_report)
        if summary:
            self._warn(summary, "info", "plugins")
        for item in self.plugin_report:
            if item.status in ("missing", "error"):
                self._warn(f"{item.name} on '{item.where}': {item.detail or item.status}", "warning", "plugins")

        master = self.song.master
        master_has_vst = any(
            effect.is_vst and effect.enabled
            for effect in master.effects
        ) and not master.bypassed
        estimated = total_samples * 8 * max(1, len(used_inserts))
        simple = R.is_simple(self.song.inserts)
        live_mix = estimated <= MAX_STEM_BYTES and not master_has_vst and simple
        if not simple:
            buses = sorted({t for i in self.song.inserts if i.iid in used_inserts for t in R.targets(i) if t})
            if buses:
                self._warn("Routed through " + ", ".join(
                    (self.song.insert(t).name if self.song.insert(t) else f"Insert {t}") for t in buses[:6])
                    + " like in FL (buses and sends).", "info", "mixer")
            silent = [i.name for i in self.song.inserts
                      if i.iid in used_inserts and i.iid != 0 and i.routes == {}]
            if silent:
                self._warn(", ".join(silent[:5]) + (" is" if len(silent) == 1 else " are")
                           + " not routed to the master in FL, so it stays silent here too.", "info", "mixer")
        if not live_mix:
            reason = (
                "The master has a VST3 effect; the mixer works by rendering again."
                if master_has_vst
                else "The project uses buses or sends; the mixer works by rendering again."
                if not simple
                else "Large project: the mixer works by rendering again instead of mixing live."
            )
            self._warn(reason, "info", "prestaties")

        stems: dict[int, np.ndarray] = {}
        mix, master_chain = self._mix_routed(
            renderable, used_inserts, chains, total_samples, live_mix, stems, progress, stem_sink)

        if not renderable:
            self._warn(
                "No audio was rendered. Check the samples, notes and channel types.",
                "error",
                "samples",
            )

        for text in guard.warnings():
            self._warn(text, "warning", "plugins")

        peak = float(np.max(np.abs(mix))) if mix.size else 0.0
        self._progress(progress, 100, "Done")
        return RenderResult(
            mix=mix,
            stems=stems,
            master_chain=master_chain,
            sample_rate=self.sample_rate,
            duration=len(mix) / self.sample_rate,
            effect_status=dict(self.effect_status),
            warnings=list(self.warnings),
            render_seconds=time.perf_counter() - started,
            live_mix=live_mix,
            peak=peak,
            sample_files=dict(self.sample_files),
            sample_errors=dict(self.sample_errors),
            revived=dict(self.revival_kind),
            plugins=P.merge_report(self.plugin_report),
        )
