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
