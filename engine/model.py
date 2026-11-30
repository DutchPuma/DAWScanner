"""Datamodel van een ingelezen FL Studio-project."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable


@dataclass
class NoteEvent:
    channel: int
    key: int  # FL-toetsnummer, 60 = C5
    start: int  # ticks, relatief aan het patroon
    length: int  # ticks, 0 = step-sequencer-noot
    velocity: int = 100
    pan: int = 64
    slide: bool = False


@dataclass
class PatternInfo:
    iid: int
    name: str
    length: int
    notes: list[NoteEvent] = field(default_factory=list)


@dataclass
class ChannelInfo:
    iid: int
    name: str
    kind: str  # sampler | instrument | automation | layer | onbekend
    insert: int = 0
    volume: int = 10000
    pan: int = 6400
    root_key: int = 60
    fine_tune: int = 0
    enabled: bool = True
    sample_path: str | None = None
    plugin_name: str | None = None
    plugin_path: str = ""
    plugin_vendor: str = ""
    plugin_is_vst: bool = False
    plugin_state: bytes = b""
    normalize: bool = False  # FL: "Normalize" in de samplebewerkingen van het kanaal
    invert: bool = False  # FL: polariteit omgekeerd
    sample_file: str | None = None
    sample_error: str | None = None
    note_count: int = 0
    clip_count: int = 0
    revive: bool = False

    @property
    def is_renderable(self) -> bool:
        return self.kind in ("sampler", "instrument") and bool(self.sample_path)

    @property
    def is_generator(self) -> bool:
        """Een synth-kanaal zonder eigen sample, zoals FLEX of 3xOsc."""
        return self.kind == "instrument" and not self.sample_path

    @property
    def can_revive(self) -> bool:
        """Of dit kanaal met noten via Project Revival hoorbaar kan worden."""
        if not self.enabled or self.note_count <= 0:
            return False
        if self.is_generator:
            return True
        return bool(self.sample_path and not self.sample_file and self.sample_error)


@dataclass
class EffectInfo:
    index: int
    name: str
    internal_name: str = ""
    kind: str = "native"  # native | vst | unknown
    enabled: bool = True
    vst_name: str = ""
    vst_vendor: str = ""
    vst_path: str = ""
    vst_path_override: str = ""
    vst_state: bytes = b""
    au_codes: tuple[str, str, str] | None = None  # (type, subtype, fabrikant) als FL een Audio Unit gebruikte
    params: dict[str, object] = field(default_factory=dict)
    added: bool = False

    @property
    def is_vst(self) -> bool:
        return self.kind == "vst"

    @property
    def display_name(self) -> str:
        if self.is_vst:
            return self.vst_name or self.name or "VST3"
        return self.name or self.internal_name or "Effect"


@dataclass
class InsertInfo:
    iid: int
    name: str
    volume: int = 12800
    pan: int = 6400
    solo: bool = False
    enabled: bool = True
    bypassed: bool = False
    effects: list[EffectInfo] = field(default_factory=list)
    low_gain: int = 0
    mid_gain: int = 0
    high_gain: int = 0
    low_freq: int = 5777
    mid_freq: int = 33145
    high_freq: int = 55825
    # Waar het insert naartoe gaat: {doel-insert: sendniveau zoals een fader
    # (12800 = 0 dB)}. None = onbekend (dan naar de master, zoals vroeger);
    # leeg = nergens heen (in FL dan stil).
    routes: dict[int, int] | None = None

    @property
    def is_master(self) -> bool:
        return self.iid == 0

    @property
    def eq_is_flat(self) -> bool:
        return self.low_gain == 0 and self.mid_gain == 0 and self.high_gain == 0


@dataclass
class Clip:
    pattern: int = 0
    start: int = 0
    length: int = 0
    offset: int = 0  # patroonclips: ticks vanaf het begin van het patroon
    channel: int = -1  # >= 0 betekent een audioclip van dat kanaal
    # Audioclips: waar in de opname de clip begint, in seconden. FL bewaart dat
    # in milliseconden, niet in ticks (een stuk uit het midden van een take).
    offset_seconds: float = 0.0

    @property
    def is_audio(self) -> bool:
        return self.channel >= 0


@dataclass
class Warning:
    text: str
    severity: str = "warning"  # info | warning | error
    category: str = ""


@dataclass
class Song:
    path: str
    title: str
    bpm: float
    ppq: int
    version: str
    channels: list[ChannelInfo] = field(default_factory=list)
    inserts: list[InsertInfo] = field(default_factory=list)
    patterns: list[PatternInfo] = field(default_factory=list)
    clips: list[Clip] = field(default_factory=list)
    warnings: list[Warning] = field(default_factory=list)
    arrangement_name: str = ""

    # De renderer zoekt per noot het kanaal op; bij duizenden playlistblokken
    # maakte een lineaire zoektocht door 200+ kanalen een render minutenlang.
    # De lijst wordt in een dict onthouden zolang hij niet van lengte verandert.
    def _lookup(self, name: str, items: list, iid: int):
        cache = self.__dict__.setdefault("_lookup_cache", {})
        entry = cache.get(name)
        if entry is None or entry[0] is not items or entry[1] != len(items):
            index: dict = {}
            for item in items:
                index.setdefault(item.iid, item)  # de eerste wint, zoals voorheen
            entry = (items, len(items), index)
            cache[name] = entry
        return entry[2].get(iid)

    def channel(self, iid: int) -> ChannelInfo | None:
        return self._lookup("channels", self.channels, iid)

    def insert(self, iid: int) -> InsertInfo | None:
        return self._lookup("inserts", self.inserts, iid)

    def pattern(self, iid: int) -> PatternInfo | None:
        return self._lookup("patterns", self.patterns, iid)

    @property
    def master(self) -> InsertInfo:
        master = self.insert(0)
        if master is None:
            master = InsertInfo(iid=0, name="Master")
            self.inserts.insert(0, master)
        return master

    def iter_notes(self) -> Iterable[tuple[Clip, NoteEvent]]:
        for clip in self.clips:
            pattern = self.pattern(clip.pattern)
            if pattern is None:
                continue
            for note in pattern.notes:
                yield clip, note

    @property
    def end_tick(self) -> int:
        end = 0
        for clip in self.clips:
            end = max(end, clip.start + clip.length)
        if end == 0:
            for pattern in self.patterns:
                end = max(end, pattern.length)
                for note in pattern.notes:
                    end = max(end, note.start + max(note.length, 1))
        return max(end, self.ppq)

    def tick_seconds(self) -> float:
        return 60.0 / max(self.bpm, 1.0) / max(self.ppq, 1)

    @property
    def duration_seconds(self) -> float:
        return self.end_tick * self.tick_seconds()

    def all_effects(self) -> Iterable[tuple[InsertInfo, EffectInfo]]:
        for insert in self.inserts:
            for effect in insert.effects:
                yield insert, effect

    @property
    def uses_vst(self) -> bool:
        return any(effect.is_vst for _, effect in self.all_effects())

    @property
    def has_audio(self) -> bool:
        return any(ch.is_renderable or ch.can_revive for ch in self.channels)


def audio_clip_offset(offsets) -> float:
    """Startpunt van een audioclip in de opname, in seconden.

    FL bewaart het begin (en eind) van een getrimde audioclip als float in
    milliseconden; -1 of onzin betekent "vanaf het begin". Eerder werd dit als
    ticks gelezen: een clip die op 21 s in de take begon, speelde dan vanaf
    ~150 s (of niets), en zo verdwenen hele vocal-sporen uit de sessie.
    """
    try:
        start = float(offsets[0])
    except (TypeError, ValueError, IndexError):
        return 0.0
    if not math.isfinite(start) or start <= 0 or start > 86_400_000:
        return 0.0
    return start / 1000.0
