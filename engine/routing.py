"""De mixer-routing van FL Studio: welk insert naar welk ander insert gaat.

In FL gaat elk insert na zijn effecten, fader en pan naar één of meer andere
inserts (standaard alleen de master). Zo maak je een bus: drie vocal-inserts
naar insert 11, met daar een compressor en reverb. Een insert dat nergens heen
gaat, is in FL stil. Een route met niveau 0 is "alleen sidechain": geen geluid.

Hier staat alleen de logica (geen audio), zodat hij zonder render-engine te
testen is.
"""

from __future__ import annotations

from collections.abc import Iterable

DEFAULT_LEVEL = 12800  # een route op 0 dB


def fader_gain(value: int) -> float:
    """Mixerfader of sendniveau (0..16000, 12800 = 0 dB) naar lineaire gain."""
    value = max(0, min(16000, int(value or 0)))
    if value == 0:
        return 0.0
    return float(min(1.9, (value / 12800.0) ** 2.87))


def targets(insert) -> dict[int, float]:
    """Waar dit insert naartoe gaat, als {doel: gain}. Onbekend = de master op 0 dB."""
    if insert is None or insert.iid == 0:
        return {}
    routes = getattr(insert, "routes", None)
    if routes is None:
        return {0: 1.0}
    return {int(target): fader_gain(level) for target, level in routes.items() if fader_gain(level) > 0}


def main_target(insert) -> int | None:
    """De hoofdroute: de master als die erbij is, anders de luidste (dan de laagste) bus."""
    found = targets(insert)
    if not found:
        return None
    if 0 in found:
        return 0
    return min(found, key=lambda target: (-found[target], target))


def is_simple(inserts: Iterable) -> bool:
    """Gaat elk insert (alleen) naar de master, op 0 dB? Dan kan de mixer live mixen."""
    return all(targets(insert) == {0: 1.0} for insert in inserts if insert.iid != 0)


def plan(inserts: Iterable, used: set[int]) -> list[int]:
    """De volgorde om te renderen: elk insert vóór de inserts waar het naartoe gaat.

    Begint bij de inserts met geluid (``used``) en neemt alle bussen mee waar dat
    geluid langs komt. De master (0) komt niet in de lijst; die is altijd als
    laatste. Een lus (in FL niet mogelijk, maar een kapot bestand kan het) wordt
    doorbroken in plaats van eindeloos te rekenen.
    """
    by_iid = {insert.iid: insert for insert in inserts}
    reach: set[int] = set()
    todo = [iid for iid in used if iid != 0]
    while todo:
        iid = todo.pop()
        if iid in reach or iid not in by_iid:
            continue
        reach.add(iid)
        todo.extend(target for target in targets(by_iid[iid]) if target != 0)
    incoming = {iid: 0 for iid in reach}
    for iid in reach:
        for target in targets(by_iid[iid]):
            if target in incoming:
                incoming[target] += 1
    order: list[int] = []
    ready = sorted(iid for iid, count in incoming.items() if count == 0)
    while ready:
        iid = ready.pop(0)
        order.append(iid)
        for target in sorted(targets(by_iid[iid])):
            if target in incoming:
                incoming[target] -= 1
                if incoming[target] == 0:
                    ready.append(target)
        ready.sort()
    if len(order) < len(reach):  # lus: de rest in nummervolgorde
        order += sorted(reach - set(order))
    return order


def audible(inserts: Iterable) -> set[int]:
    """Welke inserts klinken bij solo: de solo's en alles wat erin of eruit stroomt."""
    inserts = list(inserts)
    soloed = {insert.iid for insert in inserts if insert.iid != 0 and insert.solo}
    every = {insert.iid for insert in inserts}
    if not soloed:
        return every
    forward = {insert.iid: set(targets(insert)) for insert in inserts}
    backward: dict[int, set[int]] = {}
    for source, found in forward.items():
        for target in found:
            backward.setdefault(target, set()).add(source)

    def walk(start: set[int], edges: dict[int, set[int]]) -> set[int]:
        seen, todo = set(start), list(start)
        while todo:
            for nxt in edges.get(todo.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return seen

    return walk(soloed, forward) | walk(soloed, backward) | {0}
