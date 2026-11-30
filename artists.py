"""Een profiel per artiest: wat hij kreeg, wat hij koos en wat bij hem past.

De gegevens komen uit de feedback van de luisterpagina (``feedback.py``):

* ``artist_sent``  — welke beats in een pack zaten dat hij beantwoordde;
* ``artist_picks`` — zijn oordeel per beat (want / maybe / pass).

Daaruit volgt zijn smaak: het tempo (middelste helft van wat hij wilde), de
toonsoorten en of hij vaker mineur of majeur kiest, en zijn categorieën. De
voorstellen zijn beats met een render die hij nog niet kreeg, gesorteerd op
hoe goed ze daarbij passen. Alles blijft op deze computer.
"""

from __future__ import annotations

import sqlite3
import statistics
import time

MAX_SUGGESTIONS = 24


def record(conn: sqlite3.Connection, artist: str, pack: str, sent_ids, picks: dict[int, str]) -> None:
    """Bij het inlezen van feedback: wat hij kreeg en wat hij koos."""
    now = time.time()
    conn.executemany(
        "INSERT OR IGNORE INTO artist_sent(artist, project_id, pack, sent_at) VALUES(?, ?, ?, ?)",
        [(artist, int(pid), pack, now) for pid in sent_ids],
    )
    for project_id, verdict in picks.items():
        if verdict:
            conn.execute(
                "INSERT INTO artist_picks(artist, project_id, verdict, updated_at) VALUES(?, ?, ?, ?) "
                "ON CONFLICT(artist, project_id) DO UPDATE SET verdict = excluded.verdict, "
                "updated_at = excluded.updated_at",
                (artist, int(project_id), verdict, now),
            )
        else:
            conn.execute("DELETE FROM artist_picks WHERE artist = ? AND project_id = ?", (artist, int(project_id)))


def list_artists(conn: sqlite3.Connection) -> list[dict]:
    """Elke artiest die ooit feedback gaf, met zijn tellingen; laatst actief eerst."""
    rows = conn.execute(
        "SELECT s.artist AS name, COUNT(DISTINCT s.project_id) AS sent, "
        "  (SELECT COUNT(*) FROM artist_picks p WHERE p.artist = s.artist AND p.verdict = 'want') AS want, "
        "  (SELECT COUNT(*) FROM artist_picks p WHERE p.artist = s.artist AND p.verdict = 'maybe') AS maybe, "
        "  (SELECT COUNT(*) FROM artist_picks p WHERE p.artist = s.artist AND p.verdict = 'pass') AS pass, "
        "  MAX(s.sent_at) AS last "
        "FROM artist_sent s GROUP BY s.artist COLLATE NOCASE ORDER BY last DESC"
    ).fetchall()
    return [dict(row) for row in rows]


def _tempo(row) -> float | None:
    value = row["tempo"] or row["audio_bpm"]
    try:
        return float(value) if value else None
    except (TypeError, ValueError):
        return None


def _mode(key: str | None) -> str:
    return "minor" if str(key or "").endswith("minor") else "major" if key else ""


def _key_distance(a: str, b: str) -> int:
    """0 = dezelfde toonsoort, 1 = de relatieve (Am ↔ C) of zelfde grondtoon, 2 = anders."""
    if not a or not b:
        return 2
    if a == b:
        return 0
    names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
    alias = {"Db": "C#", "Ab": "G#", "D#": "Eb", "A#": "Bb", "Gb": "F#"}

    def split(key):
        tonic, _, mode = key.partition(" ")
        return names.index(alias.get(tonic, tonic)) if alias.get(tonic, tonic) in names else -1, mode

    (ta, ma), (tb, mb) = split(a), split(b)
    if ta < 0 or tb < 0:
        return 2
    if ta == tb:
        return 1
    # Relatief: A mineur hoort bij C majeur (drie halve tonen hoger).
    if ma == "minor" and mb == "major" and (ta + 3) % 12 == tb:
        return 1
    if ma == "major" and mb == "minor" and (tb + 3) % 12 == ta:
        return 1
    return 2


def profile(conn: sqlite3.Connection, artist: str) -> dict | None:
    """Zijn keuzes, zijn smaak en de beats die daarbij passen."""
    known = conn.execute("SELECT artist FROM artist_sent WHERE artist = ? COLLATE NOCASE LIMIT 1",
                         (artist,)).fetchone()
    if known is None:
        return None
    name = known["artist"]
    rows = conn.execute(
        "SELECT p.id, p.title, p.name, p.tempo, p.audio_bpm, p.musical_key, p.category, p.preview, "
        "       p.linked_render, k.verdict, "
        "       (SELECT COUNT(*) FROM project_moments m WHERE m.project_id = p.id AND m.author = ?) AS notes "
        "FROM artist_sent s JOIN projects p ON p.id = s.project_id "
        "LEFT JOIN artist_picks k ON k.artist = s.artist AND k.project_id = s.project_id "
        "WHERE s.artist = ? GROUP BY p.id ORDER BY MAX(s.sent_at) DESC",
        (name, name),
    ).fetchall()
    picks = [{
        "id": row["id"], "title": row["title"] or row["name"], "verdict": row["verdict"] or "",
        "bpm": _tempo(row), "key": row["musical_key"] or "", "category": row["category"] or "",
        "notes": row["notes"],
    } for row in rows]
    wanted = [row for row in rows if row["verdict"] in ("want", "maybe")]
    taste = _taste(wanted)
    suggestions = _suggest(conn, name, taste)
    counts = {verdict: sum(1 for pick in picks if pick["verdict"] == verdict) for verdict in ("want", "maybe", "pass")}
    return {"name": name, "sent": len(picks), **counts, "picks": picks, "taste": taste, "suggestions": suggestions}


def _taste(wanted) -> dict:
    tempos = sorted(t for t in (_tempo(row) for row in wanted) if t)
    keys: dict[str, int] = {}
    categories: dict[str, int] = {}
    for row in wanted:
        if row["musical_key"]:
            keys[row["musical_key"]] = keys.get(row["musical_key"], 0) + 1
        if row["category"]:
            categories[row["category"]] = categories.get(row["category"], 0) + 1
    taste: dict = {"based_on": len(wanted), "bpm_low": None, "bpm_high": None, "bpm_mid": None,
                   "keys": sorted(keys, key=lambda k: -keys[k])[:4],
                   "categories": sorted(categories, key=lambda c: -categories[c])[:3], "mode": ""}
    if tempos:
        if len(tempos) >= 4:
            quarters = statistics.quantiles(tempos, n=4)
            low, high = quarters[0], quarters[2]
        else:
            low, high = min(tempos), max(tempos)
        taste.update(bpm_low=round(low), bpm_high=round(high), bpm_mid=round(statistics.median(tempos)))
    modes = [_mode(row["musical_key"]) for row in wanted if row["musical_key"]]
    if modes:
        minor = modes.count("minor") / len(modes)
        taste["mode"] = "minor" if minor >= 0.65 else "major" if minor <= 0.35 else ""
    return taste


def _suggest(conn: sqlite3.Connection, artist: str, taste: dict) -> list[dict]:
    """Beats met een render die hij nog niet kreeg, op hoe goed ze bij zijn smaak passen."""
    if not taste["based_on"]:
        return []
    rows = conn.execute(
        "SELECT p.id, p.title, p.name, p.tempo, p.audio_bpm, p.musical_key, p.category, p.mtime "
        "FROM projects p "
        "WHERE (p.linked_render IS NOT NULL OR p.preview IS NOT NULL) "
        "AND p.id NOT IN (SELECT project_id FROM artist_sent WHERE artist = ?) "
        "AND LOWER(p.name) NOT LIKE '%autosave%' "
        "ORDER BY p.mtime DESC LIMIT 4000",
        (artist,),
    ).fetchall()
    out = []
    mid = taste["bpm_mid"]
    for row in rows:
        score = 0.0
        reasons = []
        tempo = _tempo(row)
        if mid and tempo:
            low = (taste["bpm_low"] or mid) - 3
            high = (taste["bpm_high"] or mid) + 3
            if low <= tempo <= high:
                score += 3
                reasons.append(f"{round(tempo)} BPM")
            elif abs(tempo - mid) <= 12:
                score += 1
        key = row["musical_key"] or ""
        if key and taste["keys"]:
            best = min(_key_distance(key, liked) for liked in taste["keys"])
            score += {0: 2.5, 1: 1.5}.get(best, 0)
            if best <= 1:
                reasons.append(key.replace(" minor", "m").replace(" major", ""))
        if key and taste["mode"] and _mode(key) == taste["mode"]:
            score += 0.5
        if row["category"] and row["category"] in taste["categories"]:
            score += 1.5
            reasons.append(row["category"])
        if score >= 3:
            out.append({"id": row["id"], "title": row["title"] or row["name"], "bpm": tempo,
                        "key": key, "category": row["category"] or "", "score": round(score, 1),
                        "why": " · ".join(reasons)})
    out.sort(key=lambda item: (-item["score"], item["title"].casefold()))
    return out[:MAX_SUGGESTIONS]
