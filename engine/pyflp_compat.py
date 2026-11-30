"""PyFLP gebruikt een lege basis-enum die op Python 3.12 niet meer op te vragen is.

De parser doet ``EventEnum(id)`` om een event-id naar het juiste subtype te
vertalen. Python 3.12 laat dat niet meer toe wanneer de basis-enum zelf geen
leden heeft. Deze patch leidt zo'n opvraging langs de bestaande ``_missing_``-
resolver, zodat pyflp ook op 3.12 werkt.
"""

from __future__ import annotations

import pyflp  # noqa: F401  (laadt alle event-subenums)
from pyflp._events import EventEnum

_patched = False
_playlist_patched = False
_strings_patched = False
_tracks_patched = False


def _patch_tracks() -> None:
    """Een playlistblok dat naar een verdwenen patroon of kanaal wijst, overslaan.

    PyFLP bouwt de hele arrangement in één keer en stopt bij het eerste blok
    waarvan het patroon- of kanaalnummer niet (meer) bestaat: ``KeyError: 7232``.
    Dan viel het hele project om. Nu wordt zo'n blok overgeslagen en onthoudt de
    arrangement welke nummers het waren (``_dawscanner_missing``), zodat de importer
    er een waarschuwing van kan maken.
    """
    global _tracks_patched
    if _tracks_patched:
        return
    from typing import cast

    from pyflp.arrangement import (
        Arrangement, ArrangementID, ChannelPLItem, PatternPLItem, PlaylistEvent, Track, TrackID,
    )
    from pyflp.types import FLVersion

    def tracks(self):
        pl_evt = None
        max_idx = 499 if self._kw["version"] >= FLVersion(12, 9, 1) else 198
        channels = {channel.iid: channel for channel in self._kw["channels"]}
        patterns = {pattern.iid: pattern for pattern in self._kw["patterns"]}
        missing = self.__dict__.setdefault("_dawscanner_missing", [])
        if ArrangementID.Playlist in self.events.ids:
            pl_evt = cast(PlaylistEvent, self.events.first(ArrangementID.Playlist))
        for track_idx, ed in enumerate(self.events.divide(TrackID.Data, *TrackID)):
            if pl_evt is None:
                yield Track(ed, items=[])
                continue
            items = []
            for i, item in enumerate(pl_evt):
                if max_idx - item["track_rvidx"] != track_idx:
                    continue
                if item["item_index"] <= item["pattern_base"]:
                    channel = channels.get(item["item_index"])
                    if channel is None:
                        missing.append(("channel", int(item["item_index"]), int(item["pattern_base"])))
                        continue
                    items.append(ChannelPLItem(item, i, pl_evt, channel=channel))
                else:
                    num = item["item_index"] - item["pattern_base"]
                    pattern = patterns.get(num)
                    if pattern is None:
                        missing.append(("pattern", int(num), int(item["pattern_base"])))
                        continue
                    items.append(PatternPLItem(item, i, pl_evt, pattern=pattern))
            yield Track(ed, items=items)

    Arrangement.tracks = property(tracks)  # type: ignore[assignment]
    _tracks_patched = True


def lenient_decode(data: bytes, encoding: str) -> str:
    """Tekst uit een FLP die niet netjes in de opgegeven codering staat.

    FL op Windows schrijft pluginnamen en -paden soms in de Windows-codetabel
    (een é of ë als één byte) waar PyFLP UTF-8 verwacht, en een UTF-16-veld kan
    een oneven aantal bytes hebben. Eén zo'n naam liet de hele render vallen
    ("StringError: cannot use encoding 'utf8'"). Nu: eerst de echte codering,
    dan de Windows-codetabel, en anders vervangtekens.
    """
    try:
        return data.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        pass
    if encoding.replace("-", "").replace("_", "").lower() in ("utf8", "ascii"):
        try:
            return data.decode("cp1252")
        except UnicodeDecodeError:
            pass
    try:
        return data.decode(encoding, errors="replace")
    except LookupError:
        return data.decode("latin-1")


def _patch_strings() -> None:
    """Laat construct (de parser onder PyFLP) niet struikelen over een vreemde naam."""
    global _strings_patched
    if _strings_patched:
        return
    import construct

    def _decode(self, obj, context, path):
        if isinstance(obj, (bytes, bytearray)):
            return lenient_decode(bytes(obj), self.encoding)
        return obj.decode(self.encoding)

    construct.core.StringEncoded._decode = _decode  # type: ignore[method-assign]
    _strings_patched = True


def _patch_playlist() -> None:
    """FL Studio 2025 schrijft playlistitems van 80 bytes in plaats van 32/60.

    De eerste 32 bytes hebben dezelfde indeling als het oude formaat; de rest
    bevat nieuwe velden. PyFLP kent alleen 32 en 60 en laat het hele event
    anders ongelezen. We lezen de bekende prefix van elk item en geven die aan
    de bestaande parser, zodat afspelen en de arrangementweergave blijven werken.
    """
    global _playlist_patched
    if _playlist_patched:
        return

    from pyflp.arrangement import PlaylistEvent

    original_init = PlaylistEvent.__init__
    item_struct = PlaylistEvent.STRUCT.subcon

    def parse_items(data: bytes) -> list[object]:
        items = []
        for offset in range(0, len(data), 80):
            items.append(item_struct.parse(data[offset:offset + 32], new=False))
        return items

    def plausible(items: list[object]) -> bool:
        if not items:
            return False
        for item in items:
            if not 0 <= int(item["track_rvidx"]) <= 499:
                return False
            if not 0 <= int(item["position"]) < 100_000_000:
                return False
            if int(item["length"]) < 0 or int(item["item_index"]) < 0:
                return False
        return True

    def init(self, id, data, **kwds):
        if len(data) >= 80 and len(data) % 80 == 0:
            try:
                if plausible(parse_items(bytes(data))):
                    data = b"".join(
                        data[offset:offset + 32] for offset in range(0, len(data), 80)
                    )
            except Exception:
                pass
        original_init(self, id, data, **kwds)

    PlaylistEvent.__init__ = init  # type: ignore[method-assign]
    _playlist_patched = True


def patch() -> None:
    global _patched
    _patch_strings()
    _patch_tracks()
    _patch_playlist()
    if _patched or EventEnum._member_map_:
        return

    meta = type(EventEnum)
    original_call = meta.__call__

    def call(cls, value, *args, **kwargs):
        if not cls._member_map_ and not args and not kwargs:
            member = cls._missing_(value)
            if member is None:
                raise ValueError(f"{value!r} is not a valid {cls.__name__}")
            return member
        return original_call(cls, value, *args, **kwargs)

    meta.__call__ = call  # type: ignore[method-assign]
    _patched = True
