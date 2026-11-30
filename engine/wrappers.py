"""Plugin-wrappers rechtstreeks uit een FLP lezen (los van pyflp).

FL Studio 25 schrijft een nieuwe wrapper-marker (12) en zet de interne naam van
een wrapper-slot op een andere plek; pyflp 2.2 ziet zo'n slot dan niet als
plugin. Hier worden de wrappers zelf gelezen en op naam en volgorde aan de
slots gekoppeld.
"""

from __future__ import annotations

from pathlib import Path

WRAPPER_MARKERS = (8, 10, 12)  # 12: FL Studio 25 (Mac), die pyflp 2.2 niet kent


def parse_wrapper(payload: bytes) -> dict | None:
    """De plugin-wrapper van FL (event 213): naam, pad, maker, GUID/AU-codes en preset.

    Indeling: u32 marker, dan blokken (u32 id, u64 lengte, data). 52 is de GUID:
    bij een Audio Unit staan daar fabrikant, type en subtype (elk omgekeerd).
    """
    import struct

    if len(payload) < 16 or struct.unpack_from("<I", payload, 0)[0] not in WRAPPER_MARKERS:
        return None
    pos, fields = 4, {}
    while pos + 12 <= len(payload):
        ident, size = struct.unpack_from("<IQ", payload, pos)
        pos += 12
        if size > len(payload) - pos:
            return None
        fields[ident] = payload[pos:pos + size]
        pos += size
    name = fields.get(54, b"").decode("utf-8", "replace").strip("\x00 ")
    if not name:
        return None
    guid = fields.get(52, b"")
    au_codes = None
    if len(guid) >= 12:
        parts = [guid[i:i + 4][::-1] for i in (4, 8, 0)]  # type, subtype, fabrikant
        if parts[0] in (b"aufx", b"aumf", b"aumu", b"aumi", b"augn") and all(
                all(32 <= c < 127 for c in part) for part in parts):
            au_codes = tuple(part.decode("latin-1") for part in parts)
    return {
        "name": name,
        "path": fields.get(55, b"").decode("utf-8", "replace").strip("\x00 "),
        "vendor": fields.get(56, b"").decode("utf-8", "replace").strip("\x00 "),
        "state": bytes(fields.get(53, b"")),
        "au_codes": au_codes,
    }


def file_wrappers(path: str | Path) -> list[dict]:
    """Alle plugin-wrappers in het bestand, in volgorde (los van pyflp gelezen)."""
    try:
        import flp_parse
    except ImportError:  # in een pakket zonder de dawscanner-modules
        return []
    try:
        data = Path(path).read_bytes()
        _, _, _, start, end = flp_parse._open_song(data)
        return [info for event_id, payload in flp_parse._read_events(data, start, end)
                if event_id == 213 and (info := parse_wrapper(payload))]
    except Exception:  # noqa: BLE001 - dan alleen wat pyflp zelf vond
        return []


WRAPPER_NAMES = ("fruity wrapper", "wrapper")


def file_slots(path: str | Path) -> list[dict]:
    """De effectslots van de mixer zoals FL ze schrijft, los van pyflp.

    Per slot: 201 (interne naam), 212 (insert en slot), soms 203 (eigen naam),
    213 (plugindata) en tot slot 98 (slotnummer). Alleen blokken met een 212
    horen bij de mixer; kanaalplugins hebben die niet.
    """
    try:
        import flp_parse
    except ImportError:
        return []
    import struct

    slots: list[dict] = []
    block: dict = {}
    try:
        data = Path(path).read_bytes()
        _, _, _, start, end = flp_parse._open_song(data)
        for event_id, payload in flp_parse._read_events(data, start, end):
            if event_id == 201:
                block = {"internal": flp_parse._decode_text(payload)}
            elif event_id == 212 and len(payload) >= 8:
                insert, slot = struct.unpack_from("<2i", payload, 0)
                block["insert"], block["slot"] = insert, slot
            elif event_id == 203 and "insert" in block:
                block["name"] = flp_parse._decode_text(payload)
            elif event_id == 213 and "insert" in block:
                block["wrapper"] = parse_wrapper(payload)
                block["data"] = bytes(payload)
            elif event_id == 98 and "insert" in block:
                if block.get("internal"):  # een leeg slot of een losse verwijzing telt niet
                    slots.append(block)
                block = {}
    except Exception:  # noqa: BLE001 - dan alleen wat pyflp zelf vond
        return []
    return slots


def rebuild_effects(inserts: list, slots: list[dict]) -> int:
    """FL 25 schrijft het slotnummer (98) achter een slot in plaats van ervoor;
    pyflp 2.2 deelt de slots daardoor één op verschoven in (een limiter wordt
    "Auto-Tune Pro", een wrapper wordt niet herkend). Bouw de effectketen van
    elk insert opnieuw op uit de echte volgorde. Geeft het aantal slots."""
    from .model import EffectInfo

    by_insert: dict[int, list[dict]] = {}
    for block in slots:
        by_insert.setdefault(block["insert"], []).append(block)
    count = 0
    for insert in inserts:
        blocks = sorted(by_insert.get(insert.iid, []), key=lambda block: block["slot"])
        if not blocks:
            continue
        old = list(insert.effects)
        enabled = {effect.index: effect.enabled for effect in old}
        effects = []
        for block in blocks:
            internal = (block.get("internal") or "").strip()
            wrapper = block.get("wrapper")
            name = (block.get("name") or "").strip()
            on = enabled.get(block["slot"], True)
            if wrapper or internal.casefold() in WRAPPER_NAMES:
                info = wrapper or {}
                effects.append(EffectInfo(
                    index=block["slot"], name=info.get("name") or name or internal, internal_name="Fruity Wrapper",
                    kind="vst", enabled=on, vst_name=info.get("name") or name, vst_vendor=info.get("vendor", ""),
                    vst_path=info.get("path", ""), vst_state=info.get("state", b""), au_codes=info.get("au_codes")))
            else:
                same = next((effect for effect in old if not effect.is_vst
                             and (effect.internal_name or "").casefold() == internal.casefold()), None)
                if same is not None:
                    old.remove(same)
                    effect = same
                    effect.index = block["slot"]
                    effect.name = name or internal
                    effect.enabled = on
                else:
                    effect = EffectInfo(index=block["slot"], name=name or internal, internal_name=internal,
                                        kind="native" if internal else "unknown", enabled=on)
                if block.get("data"):
                    effect.params["raw"] = block["data"]
                effects.append(effect)
            count += 1
        insert.effects = effects
    return count


def attach_native_data(inserts: list, slots: list[dict]) -> int:
    """Oudere FL-versies: pyflp deelt de slots goed in, maar leest de instellingen
    van de meeste eigen effecten niet. Geef elk effect de ruwe plugindata van
    zijn slot (zelfde insert, slotnummer en interne naam)."""
    by_place = {(block["insert"], block["slot"]): block for block in slots}
    count = 0
    for insert in inserts:
        for effect in insert.effects:
            block = by_place.get((insert.iid, effect.index))
            if not block or not block.get("data") or effect.is_vst:
                continue
            if (block.get("internal") or "").casefold() != (effect.internal_name or "").casefold():
                continue
            effect.params["raw"] = block["data"]
            count += 1
    return count


def file_channel_flags(path: str | Path) -> dict[int, dict]:
    """Per kanaal FL's samplebewerkingen die het geluid veranderen: Normalize en omgekeerde polariteit."""
    try:
        import flp_parse
    except ImportError:
        return {}
    flags: dict[int, dict] = {}
    try:
        data = Path(path).read_bytes()
        _, _, _, start, end = flp_parse._open_song(data)
        current = None
        version = None
        for event_id, payload in flp_parse._read_events(data, start, end):
            if event_id == flp_parse.EVENT_VERSION:
                version = payload.rstrip(b"\x00").decode("latin-1", "replace").strip()
            elif event_id == flp_parse.EVENT_CHANNEL and len(payload) == 2:
                current = int.from_bytes(payload, "little")
            elif (event_id == flp_parse.EVENT_CHANNEL_INSERT_FL25 and current is not None and len(payload) == 2
                  and flp_parse._version_major(version) >= 25):
                flags.setdefault(current, {"normalize": False, "invert": False})["insert"] = \
                    int.from_bytes(payload, "little")
            elif event_id == flp_parse.EVENT_CHANNEL_PARAMS and current is not None \
                    and len(payload) > flp_parse.PARAMS_INVERT:
                entry = flags.setdefault(current, {})
                entry["normalize"] = payload[flp_parse.PARAMS_NORMALIZE] == 1
                entry["invert"] = payload[flp_parse.PARAMS_INVERT] == 1
    except Exception:  # noqa: BLE001
        return {}
    return flags


def file_mixer(path: str | Path) -> dict[int, dict]:
    """Fader, pan en 3-bands EQ per insert zoals de scanner ze leest (klopt ook voor FL 25)."""
    try:
        import flp_parse

        song = flp_parse.parse_flp_song(path)
    except Exception:  # noqa: BLE001
        return {}
    mixer = song.get("mixer") or {}
    return dict(mixer.get("inserts") or {})


def apply_mixer(inserts: list, mixer: dict[int, dict], db) -> int:
    """Zet fader, pan en EQ van elk insert op de waarden uit het bestand.

    pyflp 2.2 koppelt bij FL 25 de mixerparameters aan het verkeerde insert
    (de pan van insert 2 kwam op insert 4 terecht, de lage EQ van de beat
    ontbrak). ``db`` rekent een ruwe EQ-waarde om naar het model.
    """
    count = 0
    for insert in inserts:
        entry = mixer.get(insert.iid)
        if not entry:
            continue
        if entry.get("volume") is not None:
            insert.volume = max(0, min(16000, int(entry["volume"])))
        if entry.get("pan") is not None:
            insert.pan = max(-6400, min(6400, int(entry["pan"]))) + 6400
        gains = entry.get("eq_gain")
        if gains:
            insert.low_gain, insert.mid_gain, insert.high_gain = (db(value) for value in gains)
        freqs = entry.get("eq_freq")
        if freqs:
            insert.low_freq, insert.mid_freq, insert.high_freq = freqs
        count += 1
    return count


def apply_routes(inserts: list, mixer: dict[int, dict]) -> int:
    """Zet de routing tussen inserts (event 235) en de sendniveaus op het model.

    Zonder routing in het bestand blijft ``routes`` None: dan gaat alles naar
    de master, zoals voorheen. Geeft het aantal inserts dat niet (alleen) naar
    de master gaat.
    """
    by_iid = {insert.iid: insert for insert in inserts}
    special = 0
    for iid, entry in mixer.items():
        insert = by_iid.get(iid)
        if insert is None or insert.is_master or entry.get("routes") is None:
            continue
        levels = entry.get("send_levels") or {}
        insert.routes = {
            int(target): int(levels.get(target, 12800))
            for target in entry["routes"]
            if target != iid and target in by_iid
        }
        if set(insert.routes) != {0}:
            special += 1
    return special

