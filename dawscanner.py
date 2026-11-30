#!/usr/bin/env python3
"""Command line for DAWScanner.

Searching and counting read the index directly, so they work without the app
running. Starting a render goes through the running app (``http://127.0.0.1:8765``
by default), because only the server starts processes.

    python3 dawscanner.py search "bpm:>120 cat:Techno"
    python3 dawscanner.py search --bpm-min 120 --category Techno --json
    python3 dawscanner.py stats
    python3 dawscanner.py samples "kick.wav"
    python3 dawscanner.py unused --limit 20
    python3 dawscanner.py render 123
    python3 dawscanner.py render 123 --stems
    python3 dawscanner.py status
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

import indexer

DEFAULT_URL = "http://127.0.0.1:8765"
TOKEN = re.compile(r"(\w+):(\"[^\"]*\"|\S+)")


def parse_query(text: str) -> tuple[str, dict]:
    """Split ``bpm:>120 cat:Techno club`` into filters and free search text.

    Dezelfde sleutels als in de zoekbalk van de app; onbekende sleutels blijven
    gewone zoektekst, zodat je niets hoeft te onthouden.
    """
    params: dict = {}
    words = []
    position = 0
    for match in TOKEN.finditer(text or ""):
        words.append(text[position:match.start()])
        key, value = match.group(1).lower(), match.group(2).strip('"')
        position = match.end()
        if key == "bpm":
            if value.startswith(">"):
                params["bpm_min"] = value[1:]
            elif value.startswith("<"):
                params["bpm_max"] = value[1:]
            elif "-" in value:
                low, _, high = value.partition("-")
                params["bpm_min"], params["bpm_max"] = low, high
            else:
                params["bpm_min"] = params["bpm_max"] = value
        elif key in ("cat", "category"):
            params["category"] = value
        elif key == "plugin":
            params["plugin"] = value
        elif key == "label":
            params["label"] = value
        elif key == "missing":
            params["missing"] = "1" if value.lower() in ("yes", "1", "true") else "0"
        elif key in ("fav", "favorite"):
            params["favorite"] = "1" if value.lower() in ("yes", "1", "true") else "0"
        elif key == "plays":
            params["plays"] = value
        else:
            words.append(match.group(0))
    words.append((text or "")[position:])
    return " ".join(" ".join(words).split()), params


def search(db: str, text: str = "", extra: dict | None = None, limit: int = 25) -> dict:
    free, parsed = parse_query(text)
    params = {**parsed, **(extra or {})}
    if free:
        params["q"] = free
    params = {key: value for key, value in params.items() if value not in (None, "")}
    params["page_size"] = str(max(1, min(200, limit)))
    with indexer.session(db) as conn:
        return indexer.query_projects(conn, params)


def stats(db: str) -> dict:
    with indexer.session(db) as conn:
        total = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        unique = conn.execute(
            "SELECT COUNT(DISTINCT COALESCE(hash, 'id:' || id)) FROM projects"
        ).fetchone()[0]
        favorites = conn.execute("SELECT COUNT(*) FROM projects WHERE favorite = 1").fetchone()[0]
        missing = conn.execute("SELECT COUNT(*) FROM projects WHERE samples_missing > 0").fetchone()[0]
        unlabelled = conn.execute("SELECT COUNT(*) FROM projects WHERE label_id IS NULL").fetchone()[0]
        renders = conn.execute(
            "SELECT COUNT(*) FROM projects WHERE preview IS NOT NULL OR linked_render IS NOT NULL"
        ).fetchone()[0]
        audio_total, audio_size = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(size), 0) FROM audio_files"
        ).fetchone()
        labels = conn.execute(
            "SELECT l.name AS name, COUNT(p.id) AS count FROM labels l "
            "LEFT JOIN projects p ON p.label_id = l.id GROUP BY l.id "
            "ORDER BY count DESC, l.name COLLATE NOCASE"
        ).fetchall()
    return {
        "projects": total,
        "unique": unique,
        "favorites": favorites,
        "missing_samples": missing,
        "unjudged": unlabelled,
        "with_render": renders,
        "audio_files": audio_total,
        "audio_size": audio_size,
        "labels": [dict(row) for row in labels],
    }


def sample_usage(db: str, name: str, limit: int = 50) -> list[dict]:
    """Welke projecten gebruiken dit sample (op bestandsnaam of pad)."""
    with indexer.session(db) as conn:
        return indexer.sample_usage(conn, name, limit)


def unused_samples(db: str, limit: int = 50) -> list[dict]:
    """Geïndexeerde audio die geen enkel project als sample of render gebruikt."""
    with indexer.session(db) as conn:
        return indexer.unused_samples(conn, limit)


def render(project_id: int, base: str = DEFAULT_URL, stems: bool = False) -> dict:
    route = "stems" if stems else "render-audio"
    request = urllib.request.Request(
        f"{base.rstrip('/')}/api/projects/{int(project_id)}/{route}",
        data=b"{}",
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read() or b"{}")


def render_status(base: str = DEFAULT_URL) -> dict:
    with urllib.request.urlopen(f"{base.rstrip('/')}/api/renders", timeout=30) as response:
        return json.loads(response.read() or b"{}")


def _print_rows(rows: list[dict], columns: tuple[str, ...]) -> None:
    for row in rows:
        print("  ".join(str(row.get(column) or "") for column in columns).rstrip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dawscanner", description="Search the DAWScanner index and start renders.")
    parser.add_argument("--db", default=indexer.default_db_path(), help="pad naar index.db")
    parser.add_argument("--url", default=DEFAULT_URL, help="adres van de draaiende app")
    sub = parser.add_subparsers(dest="command", required=True)

    find = sub.add_parser("search", help="zoek projecten")
    find.add_argument("query", nargs="*", help='zoektekst, bijvoorbeeld "bpm:>120 cat:Techno"')
    find.add_argument("--bpm-min", dest="bpm_min")
    find.add_argument("--bpm-max", dest="bpm_max")
    find.add_argument("--category")
    find.add_argument("--plugin")
    find.add_argument("--favorite", action="store_true")
    find.add_argument("--missing", action="store_true")
    find.add_argument("--limit", type=int, default=25)
    find.add_argument("--json", action="store_true")

    sub.add_parser("stats", help="tel de index").add_argument("--json", action="store_true")

    used = sub.add_parser("samples", help="waar komt dit sample voor?")
    used.add_argument("name")
    used.add_argument("--limit", type=int, default=50)
    used.add_argument("--json", action="store_true")

    unused = sub.add_parser("unused", help="audio die geen project gebruikt")
    unused.add_argument("--limit", type=int, default=50)
    unused.add_argument("--json", action="store_true")

    start = sub.add_parser("render", help="zet een render in de wachtrij")
    start.add_argument("project_id", type=int)
    start.add_argument("--stems", action="store_true", help="schrijf per insert een natte en droge FLAC")
    start.add_argument("--json", action="store_true")

    sub.add_parser("status", help="de renderwachtrij").add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "search":
            extra = {
                "bpm_min": args.bpm_min, "bpm_max": args.bpm_max, "category": args.category,
                "plugin": args.plugin, "favorite": "1" if args.favorite else None,
                "missing": "1" if args.missing else None,
            }
            result = search(args.db, " ".join(args.query), extra, args.limit)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
            else:
                _print_rows(result["items"], ("id", "tempo", "name", "path"))
                print(f"{result['total']} project{'s' if result['total'] != 1 else ''}")
            return 0
        if args.command == "stats":
            data = stats(args.db)
            if args.json:
                print(json.dumps(data, ensure_ascii=False, indent=1))
            else:
                for key in ("projects", "unique", "favorites", "with_render", "missing_samples",
                            "unjudged", "audio_files"):
                    print(f"{key.replace('_', ' ')}: {data[key]}")
                for label in data["labels"]:
                    print(f"  {label['name']}: {label['count']}")
            return 0
        if args.command == "samples":
            rows = sample_usage(args.db, args.name, args.limit)
            if args.json:
                print(json.dumps(rows, ensure_ascii=False, indent=1))
            else:
                _print_rows(rows, ("id", "name", "path"))
                print(f"{len(rows)} project{'s' if len(rows) != 1 else ''}")
            return 0
        if args.command == "unused":
            rows = unused_samples(args.db, args.limit)
            if args.json:
                print(json.dumps(rows, ensure_ascii=False, indent=1))
            else:
                _print_rows(rows, ("size", "name", "path"))
                print(f"{len(rows)} file{'s' if len(rows) != 1 else ''}")
            return 0
        if args.command == "render":
            data = render(args.project_id, args.url, stems=args.stems)
            print(json.dumps(data, ensure_ascii=False, indent=1) if args.json else
                  ("Stems queued." if args.stems else "Render queued."))
            return 0
        if args.command == "status":
            data = render_status(args.url)
            if args.json:
                print(json.dumps(data, ensure_ascii=False, indent=1))
            else:
                print(f"running: {data.get('current')}  queued: {data.get('queued')}  "
                      f"done: {data.get('done')}  failed: {data.get('failed')}")
            return 0
    except urllib.error.URLError as exc:
        print(f"No answer from the app at {args.url}: {exc.reason}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
