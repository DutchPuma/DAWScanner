"""Project player: turn an .flp into data the browser can play.

The FL Studio file format stores notes, channel settings and the playlist
arrangement, but not the audio of synths or VSTs. This module combines the
song structure with the sample paths the scanner already resolved, so the UI
can play the sample-based channels in time. Everything else stays silent.
"""

from __future__ import annotations

import math
import os
import threading
from collections import OrderedDict

import flp_parse

CACHE_SIZE = 4
PAYLOAD_CACHE_SIZE = 8
TAIL_SECONDS = 1.2
MAX_DURATION = 30 * 60

# FL stores a mixer fader as 0..12800 with 12800 at 0 dB, and pan as
# -6400..6400 with 0 in the middle. Both are linear in amplitude.
MIXER_UNITY = 12800.0
MIXER_PAN_UNITY = 6400.0
MIXER_ROWS = 16


class PlayerError(Exception):
    """The project cannot be played back."""


class SongCache:
    """Small LRU cache of parsed songs, keyed by path and invalidated by mtime."""

    def __init__(self, size: int = CACHE_SIZE):
        self._size = size
        self._lock = threading.Lock()
        self._items: OrderedDict[str, tuple[float, int, dict]] = OrderedDict()

    def get(self, path: str) -> dict:
        try:
            stat = os.stat(path)
        except OSError as exc:
            raise PlayerError(f"project file not found: {exc.strerror or exc}") from exc
        with self._lock:
            hit = self._items.get(path)
            if hit and hit[0] == stat.st_mtime and hit[1] == stat.st_size:
                self._items.move_to_end(path)
                return hit[2]
        song = flp_parse.parse_flp_song(path)
        if not song["ok"]:
            raise PlayerError(song["error"] or "unreadable FLP file")
        with self._lock:
            self._items[path] = (stat.st_mtime, stat.st_size, song)
            self._items.move_to_end(path)
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return song

    def forget(self, path: str) -> None:
        with self._lock:
            self._items.pop(path, None)


def _project_signature(project: dict) -> tuple:
    """Versie van een project volgens de index, zonder stat over de share."""
    return (project.get("path"), project.get("mtime"), project.get("size"))


class PayloadCache:
    """Spelerspayload per project, zodat opnieuw openen geen schijfwerk kost.

    De index kent de mtime en grootte van het project al; de samples zelf
    worden in de sleutel meegenomen. Zo is een tweede bezoek aan hetzelfde
    project (lijst, beoordeling, detailpaneel) meteen klaar.
    """

    def __init__(self, size: int = PAYLOAD_CACHE_SIZE):
        self._size = size
        self._lock = threading.Lock()
        self._items: OrderedDict[int, tuple[tuple, dict]] = OrderedDict()

    def get(self, project_id: int, signature: tuple, build):
        with self._lock:
            hit = self._items.get(project_id)
            if hit and hit[0] == signature:
                self._items.move_to_end(project_id)
                return hit[1]
        payload = build()
        with self._lock:
            self._items[project_id] = (signature, payload)
            self._items.move_to_end(project_id)
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return payload

    def forget(self, project_id: int) -> None:
        with self._lock:
            self._items.pop(project_id, None)


class SamplePaths:
    """Kanaal-id → audiobestand per project, één keer opgezocht per versie.

    Zonder deze cache kost elk sampleverzoek een stat van het .flp-bestand en
    van het sample zelf; over een netwerkshare is dat seconden per kanaal.
    """

    def __init__(self, size: int = PAYLOAD_CACHE_SIZE):
        self._size = size
        self._lock = threading.Lock()
        self._items: OrderedDict[int, tuple[tuple, dict[int, str]]] = OrderedDict()

    def get(self, conn, project: dict, songs: SongCache) -> dict[int, str]:
        signature = _project_signature(project)
        with self._lock:
            hit = self._items.get(project["id"])
            if hit and hit[0] == signature:
                self._items.move_to_end(project["id"])
                return hit[1]
        song = songs.get(project["path"])
        rows = _sample_lookup(conn, project["id"])
        paths: dict[int, str] = {}
        for channel in song["channels"]:
            if not channel["sample"]:
                continue
            row = rows.get(channel["sample"].casefold())
            if row and row["status"] == "ok" and row["resolved"]:
                paths[channel["iid"]] = row["resolved"]
        with self._lock:
            self._items[project["id"]] = (signature, paths)
            self._items.move_to_end(project["id"])
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return paths

    def forget(self, project_id: int) -> None:
        with self._lock:
            self._items.pop(project_id, None)


def _seconds(ticks: float, ppq: int, bpm: float) -> float:
    return (ticks / max(1, ppq)) * (60.0 / max(1.0, bpm))


def _sample_lookup(conn, project_id: int) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT n.raw AS raw, s.status AS status, p.path AS resolved "
        "FROM samples s JOIN sample_names n ON n.id = s.name_id "
        "LEFT JOIN sample_paths p ON p.id = s.path_id "
        "WHERE s.project_id = ?",
        (project_id,),
    )
    return {row["raw"].casefold(): dict(row) for row in rows}


def _channel_payload(project_id: int, channel: dict, sample: dict | None, version: str) -> dict:
    resolved = sample["resolved"] if sample else None
    status = sample["status"] if sample else ("missing" if channel["sample"] else "none")
    # Geen stat per sample: de index heeft de status al bepaald. Bestaat het
    # bestand niet meer, dan meldt het sampleverzoek dat zelf.
    playable = bool(status == "ok" and resolved)
    return {
        "iid": channel["iid"],
        "name": channel["name"],
        "kind": channel["kind"],
        # Mixer insert from the project file; None when it is not stored.
        "insert": channel.get("insert"),
        "sample": os.path.basename(channel["sample"].replace("\\", "/")) if channel["sample"] else None,
        "status": status,
        "audio_url": (
            f"/api/projects/{project_id}/sample/{channel['iid']}{version}"
            if playable else None
        ),
        "gain": round(channel["volume"], 3),
        "pan": round(channel["pan"], 3),
        "root": channel["root"],
        "fine": channel["fine"],
    }


def _mixer_gain(entry: dict | None) -> float | None:
    """Fader value of one insert as an amplitude factor (None when unread)."""
    if not entry:
        return None
    volume = entry.get("volume")
    if volume is None:
        return None
    return max(0.0, float(volume)) / MIXER_UNITY


def _mixer_row(index: int, entry: dict | None) -> dict:
    entry = entry or {}
    gain = _mixer_gain(entry)
    pan = entry.get("pan")
    effects = [
        {"slot": int(item.get("slot") or 0), "name": item.get("name") or "Unknown plugin"}
        for item in entry.get("effects") or []
    ]
    return {
        "index": index,
        "db": None if not gain else round(20.0 * math.log10(gain), 1),
        "muted": gain == 0,
        "pan": None if pan is None else round(pan / MIXER_PAN_UNITY, 2),
        "solo": bool(entry.get("solo")),
        "effects": effects,
    }


def _mixer_payload(inserts: dict, routed: bool) -> dict | None:
    """Mixer summary for the player: the master plus the inserts that differ."""
    if not inserts:
        return None
    rows = []
    for index in sorted(inserts):
        if index == 0:
            continue
        entry = inserts[index]
        if (
            not entry.get("effects")
            and entry.get("volume") in (None, int(MIXER_UNITY))
            and entry.get("pan") in (None, 0)
            and not entry.get("solo")
        ):
            continue
        rows.append(_mixer_row(index, entry))
    return {
        "routed": routed,
        "master": _mixer_row(0, inserts.get(0)),
        "inserts": rows[:MIXER_ROWS],
        # All inserts worth choosing, including the ones the list cuts off: the
        # player lets you send every channel through one of them.
        "choices": [
            {"index": row["index"], "db": row["db"], "pan": row["pan"], "muted": row["muted"]}
            for row in rows
        ],
        "hidden": max(0, len(rows) - MIXER_ROWS),
    }


def build_payload(
    conn, project: dict, cache: SongCache, payloads: PayloadCache | None = None
) -> dict:
    """Build the JSON payload for the player in the detail pane."""
    samples = _sample_lookup(conn, project["id"])
    if payloads is None:
        return _build_payload(project, samples, cache)
    signature = _project_signature(project) + (
        tuple(sorted(
            (raw, row["status"], row["resolved"] or "") for raw, row in samples.items()
        )),
    )
    return payloads.get(
        project["id"], signature, lambda: _build_payload(project, samples, cache)
    )


def _build_payload(project: dict, samples: dict[str, dict], cache: SongCache) -> dict:
    song = cache.get(project["path"])
    ppq = int(song["ppq"] or project.get("ppq") or 96) or 96
    bpm = float(song["tempo"] or project.get("tempo") or 120.0)
    if not 20 <= bpm <= 1000:
        bpm = 120.0

    # Alleen de projectversie in de URL: dat ververst de browsercache zodra
    # het project opnieuw is opgeslagen, zonder een stat per sample.
    version = f"?v={int(float(project.get('mtime') or 0))}"
    channels = [
        _channel_payload(
            project["id"],
            channel,
            samples.get(channel["sample"].casefold()) if channel["sample"] else None,
            version,
        )
        for channel in song["channels"]
    ]
    by_iid = {channel["iid"]: channel for channel in channels}

    # Mixer: only the master fader and pan can be applied without knowing which
    # insert a channel plays through. When the project does store the routing,
    # every channel gets its insert's fader on top of its own volume.
    mixer_song = song.get("mixer") or {}
    inserts = mixer_song.get("inserts") or {}
    routed = bool(mixer_song.get("routing"))
    for channel in channels:
        # Insert 0 is the master; its fader is already applied to the whole mix.
        index = channel["insert"]
        entry = inserts.get(index) if index not in (None, 0) else None
        gain = _mixer_gain(entry)
        if gain is None or not entry:
            continue
        channel["gain"] = round(min(2.0, channel["gain"] * gain), 3)
        pan = entry.get("pan")
        if pan:
            channel["pan"] = round(
                max(-1.0, min(1.0, channel["pan"] + pan / MIXER_PAN_UNITY)), 3
            )
    master_gain = _mixer_gain(inserts.get(0))

    patterns = song["patterns"]
    by_pattern = {pattern["id"]: pattern for pattern in patterns}
    pattern_names = {
        pattern["id"]: (pattern["name"] or f"Patroon {pattern['id']}") for pattern in patterns
    }

    clips = []
    for clip in song["pattern_clips"]:
        if clip["pattern"] not in by_pattern:
            continue
        clips.append({
            "pos": clip["position"],
            "len": clip["length"],
            "pattern": clip["pattern"],
            "track": clip["track"],
            "name": pattern_names[clip["pattern"]],
        })

    audio_clips = []
    for clip in song["channel_clips"]:
        channel = by_iid.get(clip["channel"])
        if channel is None or not channel["audio_url"]:
            continue
        audio_clips.append({
            "pos": clip["position"],
            "len": clip["length"],
            "channel": clip["channel"],
            "track": clip["track"],
            "name": channel["name"],
            # Seconden in de opname waar deze clip begint (FL's trim).
            "start": round(float(clip.get("start") or 0.0), 4),
        })

    end_tick = 0
    for clip in clips + audio_clips:
        end_tick = max(end_tick, clip["pos"] + clip["len"])
    if not clips and not audio_clips:
        for pattern in patterns:
            for note in pattern["notes"]:
                end_tick = max(end_tick, note[0] + note[2])
    duration = round(min(MAX_DURATION, _seconds(end_tick, ppq, bpm) + TAIL_SECONDS), 2)

    playable = [channel for channel in channels if channel["audio_url"]]
    missing = [channel for channel in channels if channel["status"] == "missing"]
    silent = [channel for channel in channels if not channel["audio_url"]]

    warnings: list[str] = []
    if not patterns and not audio_clips:
        warnings.append("No notes or audio clips found; this project cannot be played.")
    if patterns and not clips and not audio_clips:
        warnings.append("No playlist arrangement; the player uses one pattern.")
    if silent:
        warnings.append(
            f"{len(silent)} {'channel stays' if len(silent) == 1 else 'channels stay'} "
            "silent (synth, VST or sample not found)."
        )
    if missing:
        warnings.append(f"{len(missing)} sample{'' if len(missing) == 1 else 's'} not found.")
    if song["truncated"]:
        warnings.append("This project has more notes than the player can handle; the rest was left out.")

    return {
        "bpm": round(bpm, 3),
        "ppq": ppq,
        "version": song["version"],
        "mode": "arrangement" if clips or audio_clips else "pattern",
        "duration": max(0.5, duration),
        "patterns": [
            {"id": pattern["id"], "name": pattern_names[pattern["id"]], "notes": pattern["notes"]}
            for pattern in patterns
        ],
        "clips": clips,
        "audio_clips": audio_clips,
        "channels": channels,
        "mixer": _mixer_payload(inserts, routed),
        "master_gain": round(min(2.0, master_gain if master_gain is not None else 1.0), 4),
        "stats": {
            "patterns": len(patterns),
            "notes": sum(len(pattern["notes"]) for pattern in patterns),
            "playable": len(playable),
            "silent": len(silent),
            "missing": len(missing),
        },
        "warnings": warnings,
        "truncated": song["truncated"],
    }


def sample_path(
    conn, project: dict, channel_iid: int, cache: SongCache,
    paths: SamplePaths | None = None,
) -> str | None:
    """Resolved audio path of one channel, or None when it cannot be played."""
    if paths is None:
        paths = SamplePaths()
    return paths.get(conn, project, cache).get(channel_iid)
