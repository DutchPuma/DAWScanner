"""Modus X: cleaning up unused audio.

An audio-clip channel whose file is not placed on the timeline in any
arrangement is a candidate. Nothing is deleted: every file goes to a temporary
trash folder with a manifest first, so you can listen to it and put it back.

The rules are deliberately strict. A file counts as used as soon as:

- a channel with that file sits in an arrangement (all playlist tabs),
- the same file also sits in a sampler, generator or other channel,
- another indexed project uses the same file,
- the file lives outside the project's own folder (so a shared sample library
  always stays put).

The last two are never silent: the analysis counts what it left alone for each
reason, and the page reports those numbers.

The result of the last analysis is kept in the index (``cleanup_items`` plus a
few ``meta`` keys), so it survives a restart of the app; only a new analysis
replaces it. Returning files from the trash makes the stored result outdated,
which the page shows as such.
"""

import json
import os
import re
import secrets
import shutil
import time

import audio_meta
import flp_parse
import indexer

TRASH_DIR = "trash"
AUDIO_EXTENSIONS = {
    ".wav", ".wave", ".mp3", ".aif", ".aiff", ".flac",
    ".ogg", ".oga", ".m4a", ".aac", ".opus", ".wv",
}
BATCH_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
SKIP_SHARED = "shared"
SKIP_OUTSIDE = "outside"


class CleanupError(ValueError):
    """A move or restore cannot be carried out safely."""


# -- analysis --------------------------------------------------------------

def _sample_rows(conn, project_id: int) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT n.raw AS raw, s.status AS status, p.path AS resolved "
        "FROM samples s JOIN sample_names n ON n.id = s.name_id "
        "LEFT JOIN sample_paths p ON p.id = s.path_id "
        "WHERE s.project_id = ?",
        (project_id,),
    )
    return {row["raw"].casefold(): dict(row) for row in rows}


def _inside(path: str, directory: str) -> bool:
    try:
        return os.path.commonpath([path, directory]) == directory
    except ValueError:  # different drives (Windows)
        return False


def _inside_any(path: str, roots) -> bool:
    """Valt dit pad binnen een van de mappen die DAWScanner mag beschrijven?"""
    real = os.path.realpath(path)
    return any(
        _inside(real, os.path.realpath(str(root)))
        for root in roots or [] if str(root).strip()
    )


def _used_elsewhere(conn, path: str, project_id: int) -> bool:
    row = conn.execute(
        "SELECT 1 FROM samples s JOIN sample_paths sp ON sp.id = s.path_id "
        "WHERE s.project_id != ? AND (sp.path = ? OR sp.path = ?) LIMIT 1",
        (project_id, path, os.path.realpath(path)),
    ).fetchone()
    return row is not None


def find_unused(conn, project_ids=None, progress=None, cancelled=None) -> dict:
    """Find the audio clips per project that are nowhere on the timeline.

    ``progress(done, total, name)`` is called after every project;
    ``cancelled()`` stops early. The result holds the candidates, the projects
    that could not be read, the number of projects looked at, and how many files
    were left alone because they are shared or live outside the project folder.
    """
    where = ["p.kind = 'flp'", "p.error IS NULL", f"NOT {indexer.AUTOSAVE_SQL}"]
    args: list = []
    ids = [int(value) for value in (project_ids or []) if str(value).isdigit()]
    if ids:
        where.append(f"p.id IN ({', '.join('?' * len(ids))})")
        args.extend(ids)
    projects = conn.execute(
        "SELECT p.id, p.path, p.dir, p.name, p.mtime FROM projects p "
        f"WHERE {' AND '.join(where)} ORDER BY p.name COLLATE NOCASE",
        args,
    ).fetchall()

    items: list[dict] = []
    errors: list[dict] = []
    skipped = {SKIP_SHARED: 0, SKIP_OUTSIDE: 0}
    total = len(projects)
    for index, project in enumerate(projects):
        if cancelled and cancelled():
            break
        song = flp_parse.parse_flp_song(project["path"])
        if not song["ok"]:
            errors.append({
                "project_id": project["id"],
                "name": project["name"],
                "error": song["error"] or "unknown error",
            })
        else:
            found, left_alone = _project_candidates(conn, project, song)
            items.extend(found)
            for reason, count in left_alone.items():
                skipped[reason] += count
        if progress:
            progress(index + 1, total, project["name"])
    items.sort(key=lambda item: (-item["size"], item["project"].casefold(), item["name"]))
    return {
        "items": items,
        "errors": errors,
        "projects": total,
        "skipped": skipped,
        "analyzed_at": time.time(),
    }


def _duration(path: str, size: int) -> float | None:
    """Length in seconds, read from the file head; None when it is unknown."""
    duration, _format = audio_meta.measure(path, size)
    return duration


def _project_candidates(conn, project, song) -> tuple[list[dict], dict]:
    """Candidates of one project, based on a parsed song.

    Returns the candidates plus how many files were left alone because another
    project uses them or because they live outside the project folder.
    """
    samples = _sample_rows(conn, project["id"])
    resolved: dict[int, str] = {}
    for channel in song["channels"]:
        if not channel["sample"]:
            continue
        row = samples.get(channel["sample"].casefold())
        if row and row["status"] == "ok" and row["resolved"]:
            resolved[channel["iid"]] = row["resolved"]

    used_iids = set(song.get("used_channels") or [])
    # Group per file: one used channel keeps the whole file alive.
    files: dict[str, dict] = {}
    for channel in song["channels"]:
        path = resolved.get(channel["iid"])
        if not path:
            continue
        real = os.path.realpath(path)
        # The index stores the path as the scan resolved it; that is what we
        # compare against other projects, next to the real path for symlinks.
        entry = files.setdefault(real, {"used": False, "channels": [], "stored": path})
        entry["channels"].append(channel)
        if channel["iid"] in used_iids or channel["kind"] != "audio_clip":
            entry["used"] = True

    project_dir = os.path.realpath(project["dir"])
    result: list[dict] = []
    left_alone = {SKIP_SHARED: 0, SKIP_OUTSIDE: 0}
    for path, entry in files.items():
        if entry["used"]:
            continue
        if os.path.splitext(path)[1].lower() not in AUDIO_EXTENSIONS:
            continue
        channels = [ch for ch in entry["channels"] if ch["kind"] == "audio_clip"]
        if not channels:
            continue
        if not _inside(path, project_dir):
            left_alone[SKIP_OUTSIDE] += 1
            continue
        if _used_elsewhere(conn, entry["stored"], project["id"]):
            left_alone[SKIP_SHARED] += 1
            continue
        try:
            stat = os.stat(path)
        except OSError:
            continue
        result.append({
            "project_id": project["id"],
            "project": project["name"],
            "project_dir": project_dir,
            "channel": channels[0]["iid"],
            "channel_name": channels[0]["name"],
            "path": path,
            "name": os.path.basename(path),
            "ext": os.path.splitext(path)[1].lower(),
            "size": stat.st_size,
            "mtime": stat.st_mtime,
            "duration": _duration(path, stat.st_size),
        })
    return result, left_alone


# -- the stored analysis ---------------------------------------------------

META_KEYS = {
    "at": "cleanup_at",
    "projects": "cleanup_projects",
    "errors": "cleanup_errors",
    "skipped": "cleanup_skipped",
    "stale": "cleanup_stale",
}


def _meta_get(conn, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def _meta_set(conn, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def save_analysis(conn, result: dict, stale: bool = False) -> None:
    """Store an analysis result so it survives a restart of the app."""
    items = list(result.get("items") or [])
    skipped = result.get("skipped") or {}
    with conn:
        conn.execute("DELETE FROM cleanup_items")
        conn.executemany(
            "INSERT INTO cleanup_items "
            "(project_id, project, project_dir, channel, channel_name, path, name, ext, "
            " size, mtime, duration) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    int(item["project_id"]),
                    str(item.get("project") or ""),
                    str(item.get("project_dir") or ""),
                    int(item.get("channel") or 0),
                    str(item.get("channel_name") or ""),
                    str(item["path"]),
                    str(item.get("name") or ""),
                    str(item.get("ext") or ""),
                    int(item.get("size") or 0),
                    float(item.get("mtime") or 0),
                    item.get("duration"),
                )
                for item in items
            ],
        )
        _meta_set(conn, META_KEYS["at"], str(result.get("analyzed_at") or time.time()))
        _meta_set(conn, META_KEYS["projects"], str(int(result.get("projects") or 0)))
        _meta_set(conn, META_KEYS["errors"], json.dumps(result.get("errors") or []))
        _meta_set(conn, META_KEYS["skipped"], json.dumps({
            SKIP_SHARED: int(skipped.get(SKIP_SHARED) or 0),
            SKIP_OUTSIDE: int(skipped.get(SKIP_OUTSIDE) or 0),
        }))
        _meta_set(conn, META_KEYS["stale"], "1" if stale else "0")


def load_analysis(conn) -> dict:
    """The stored analysis, or an empty result when the index holds none."""
    rows = conn.execute(
        "SELECT project_id, project, project_dir, channel, channel_name, path, name, "
        "       ext, size, mtime, duration FROM cleanup_items "
        "ORDER BY size DESC, project COLLATE NOCASE, name COLLATE NOCASE"
    ).fetchall()
    items = [
        {
            "project_id": row["project_id"],
            "project": row["project"],
            "project_dir": row["project_dir"],
            "channel": row["channel"],
            "channel_name": row["channel_name"],
            "path": row["path"],
            "name": row["name"],
            "ext": row["ext"],
            "size": row["size"],
            "mtime": row["mtime"],
            "duration": row["duration"],
        }
        for row in rows
    ]
    raw_errors = _meta_get(conn, META_KEYS["errors"])
    try:
        errors = json.loads(raw_errors) if raw_errors else []
    except ValueError:
        errors = []
    raw_skipped = _meta_get(conn, META_KEYS["skipped"])
    try:
        skipped = json.loads(raw_skipped) if raw_skipped else {}
    except ValueError:
        skipped = {}
    raw_at = _meta_get(conn, META_KEYS["at"])
    return {
        "items": items,
        "errors": errors if isinstance(errors, list) else [],
        "projects": int(_meta_get(conn, META_KEYS["projects"]) or 0),
        "skipped": {
            SKIP_SHARED: int((skipped or {}).get(SKIP_SHARED) or 0),
            SKIP_OUTSIDE: int((skipped or {}).get(SKIP_OUTSIDE) or 0),
        },
        "analyzed_at": float(raw_at) if raw_at else None,
        "stale": _meta_get(conn, META_KEYS["stale"]) == "1",
    }


def drop_items(conn, paths) -> int:
    """Remove moved files from the stored analysis.

    Returns how many rows were removed. The stored list stays valid for
    everything that is still there: those files were unused at analysis time and
    nothing about them changed.
    """
    wanted = [str(path) for path in (paths or []) if path]
    if not wanted:
        return 0
    removed = 0
    with conn:
        for start in range(0, len(wanted), 400):
            chunk = wanted[start:start + 400]
            cursor = conn.execute(
                f"DELETE FROM cleanup_items WHERE path IN ({', '.join('?' * len(chunk))})",
                chunk,
            )
            removed += cursor.rowcount or 0
    return removed


def mark_stale(conn, stale: bool = True) -> None:
    """Flag the stored analysis as outdated (after files came back)."""
    with conn:
        _meta_set(conn, META_KEYS["stale"], "1" if stale else "0")


def clear_analysis(conn) -> None:
    with conn:
        conn.execute("DELETE FROM cleanup_items")
        for key in META_KEYS.values():
            conn.execute("DELETE FROM meta WHERE key = ?", (key,))


# -- trash -----------------------------------------------------------------

def trash_root(db_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), TRASH_DIR)


def _manifest_path(folder: str) -> str:
    return os.path.join(folder, "manifest.json")


def _write_manifest(folder: str, manifest: dict) -> None:
    path = _manifest_path(folder)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    os.replace(temp, path)


def _read_manifest(folder: str) -> dict | None:
    try:
        with open(_manifest_path(folder), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _batch_folder(db_path: str, batch_id: str) -> str:
    if not isinstance(batch_id, str) or not BATCH_ID.match(batch_id):
        raise CleanupError("unknown trash folder")
    folder = os.path.join(trash_root(db_path), batch_id)
    if not os.path.isdir(folder):
        raise CleanupError("this trash folder no longer exists")
    return folder


def _free_destination(folder: str, name: str) -> str:
    target = os.path.join(folder, name)
    stem, extension = os.path.splitext(name)
    counter = 2
    while os.path.exists(target):
        target = os.path.join(folder, f"{stem} ({counter}){extension}")
        counter += 1
    return target


def move_to_trash(db_path: str, items, note: str = "") -> dict:
    """Move files into a new trash folder and write the manifest.

    Every item is a dict with ``path`` (the real file) and optionally
    ``project``, ``project_id``, ``channel`` and ``channel_name``. Nothing is
    overwritten: a name that is taken gets a number. Files that are no longer
    there are reported under ``skipped`` instead of being moved.
    """
    batch_id = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    folder = os.path.join(trash_root(db_path), batch_id)
    os.makedirs(folder, exist_ok=True)
    manifest = {
        "id": batch_id,
        "created_at": time.time(),
        "note": str(note or ""),
        "items": [],
        "skipped": [],
    }
    moved = 0
    for raw in items or []:
        path = os.path.realpath(str((raw or {}).get("path") or ""))
        if not path or not os.path.isfile(path):
            manifest["skipped"].append({
                "path": path,
                "name": os.path.basename(path) or str((raw or {}).get("name") or ""),
                "reason": "file is no longer there",
            })
            continue
        if _inside(path, trash_root(db_path)):
            manifest["skipped"].append({
                "path": path,
                "name": os.path.basename(path),
                "reason": "file is already in the trash",
            })
            continue
        entry = {
            "id": len(manifest["items"]) + 1,
            "name": os.path.basename(path),
            "original": path,
            "trashed": _free_destination(folder, os.path.basename(path)),
            "size": os.path.getsize(path),
            "project": str(raw.get("project") or ""),
            "project_id": raw.get("project_id"),
            "channel": raw.get("channel"),
            "channel_name": str(raw.get("channel_name") or ""),
            "moved_at": time.time(),
            "restored": False,
        }
        try:
            shutil.move(path, entry["trashed"])
        except OSError as exc:
            entry["error"] = f"move failed: {exc.strerror or exc}"
            manifest["items"].append(entry)
            _write_manifest(folder, manifest)
            continue
        manifest["items"].append(entry)
        moved += 1
        _write_manifest(folder, manifest)
    if not moved:
        shutil.rmtree(folder, ignore_errors=True)
    return manifest


def list_trash(db_path: str) -> list[dict]:
    root = trash_root(db_path)
    if not os.path.isdir(root):
        return []
    batches = []
    for name in sorted(os.listdir(root), reverse=True):
        folder = os.path.join(root, name)
        manifest = _read_manifest(folder) if os.path.isdir(folder) else None
        if not manifest:
            continue
        items = []
        raw_items = manifest.get("items")
        for entry in raw_items if isinstance(raw_items, list) else []:
            if not isinstance(entry, dict):
                continue
            entry = dict(entry)
            trashed = entry.get("trashed")
            entry["exists"] = isinstance(trashed, str) and bool(trashed) and os.path.exists(trashed)
            entry.pop("trashed", None)
            items.append(entry)
        raw_skipped = manifest.get("skipped")
        skipped = raw_skipped if isinstance(raw_skipped, list) else []
        batches.append({
            "id": manifest.get("id") or name,
            "created_at": manifest.get("created_at"),
            "note": manifest.get("note") or "",
            "items": items,
            "skipped": skipped,
            "count": sum(1 for item in items if not item.get("restored")),
            "bytes": sum(item.get("size", 0) for item in items if not item.get("restored")),
        })
    return batches


def trash_totals(batches) -> dict:
    """How many files and bytes are waiting in the trash right now."""
    files = 0
    size = 0
    for batch in batches or []:
        for item in batch.get("items", []):
            if item.get("restored"):
                continue
            files += 1
            size += int(item.get("size") or 0)
    return {"files": files, "bytes": size, "batches": len(list(batches or []))}


def batch_audio_file(db_path: str, batch_id: str, item_id: int) -> str | None:
    folder = _batch_folder(db_path, batch_id)
    manifest = _read_manifest(folder)
    if not manifest:
        return None
    for entry in manifest.get("items", []):
        if entry.get("id") == item_id and not entry.get("restored"):
            path = entry.get("trashed")
            if path and os.path.isfile(path):
                return path
    return None


def _wanted_ids(item_ids) -> set[int]:
    return {int(value) for value in (item_ids or []) if str(value).isdigit()}


def restore(db_path: str, batch_id: str, item_ids=None, allowed_roots=None) -> dict:
    """Put files back in their original spot.

    If a file is there again in the meantime it stays put and the item reports
    an error; nothing is ever overwritten. With ``allowed_roots`` a file may
    only go back to a path inside one of those folders: a damaged manifest must
    not be able to write anywhere else.
    """
    folder = _batch_folder(db_path, batch_id)
    manifest = _read_manifest(folder)
    if not manifest:
        raise CleanupError("the manifest of this trash folder is unreadable")
    wanted = _wanted_ids(item_ids)
    restored, failed = 0, []
    for entry in manifest.get("items", []):
        if entry.get("restored"):
            continue
        if wanted and entry.get("id") not in wanted:
            continue
        source = entry.get("trashed")
        target = entry.get("original")
        if not source or not target or not os.path.exists(source):
            failed.append({"id": entry.get("id"), "name": entry.get("name"),
                           "error": "file is no longer in the trash"})
            continue
        if not _inside(os.path.realpath(source), os.path.realpath(folder)):
            failed.append({"id": entry.get("id"), "name": entry.get("name"),
                           "error": "the manifest points outside this trash folder"})
            continue
        if allowed_roots is not None and not _inside_any(target, allowed_roots):
            failed.append({"id": entry.get("id"), "name": entry.get("name"),
                           "error": "outside the folders DAWScanner may write to"})
            continue
        if os.path.exists(target):
            failed.append({"id": entry.get("id"), "name": entry.get("name"),
                           "error": "a file is back at the original spot"})
            continue
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.move(source, target)
        except OSError as exc:
            failed.append({"id": entry.get("id"), "name": entry.get("name"),
                           "error": f"restore failed: {exc.strerror or exc}"})
            continue
        entry["restored"] = True
        entry["restored_at"] = time.time()
        restored += 1
        _write_manifest(folder, manifest)
    if all(entry.get("restored") for entry in manifest.get("items", [])):
        shutil.rmtree(folder, ignore_errors=True)
    return {"restored": restored, "failed": failed, "batch": batch_id}


def purge(db_path: str, batch_id: str, item_ids=None) -> dict:
    """Delete files from the trash for good."""
    folder = _batch_folder(db_path, batch_id)
    manifest = _read_manifest(folder)
    if not manifest:
        raise CleanupError("the manifest of this trash folder is unreadable")
    wanted = _wanted_ids(item_ids)
    removed, freed = 0, 0
    for entry in manifest.get("items", []):
        if entry.get("restored"):
            continue
        if wanted and entry.get("id") not in wanted:
            continue
        source = entry.get("trashed")
        if not source or not os.path.exists(source):
            continue
        if not _inside(os.path.realpath(source), os.path.realpath(folder)):
            continue
        size = entry.get("size") or 0
        try:
            os.remove(source)
        except OSError:
            continue
        entry["purged"] = True
        removed += 1
        freed += size
        _write_manifest(folder, manifest)
    if not any(os.path.exists(entry.get("trashed") or "") for entry in manifest.get("items", [])):
        shutil.rmtree(folder, ignore_errors=True)
    return {"removed": removed, "bytes": freed, "batch": batch_id}


def purge_all(db_path: str) -> dict:
    """Empty every trash folder, without touching anything outside it."""
    removed, freed, batches = 0, 0, 0
    for batch in list_trash(db_path):
        batch_id = batch["id"]
        if not batch["count"]:
            continue
        result = purge(db_path, batch_id)
        removed += result["removed"]
        freed += result["bytes"]
        batches += 1
    return {"removed": removed, "bytes": freed, "batches": batches}


def prune_broken(db_path: str) -> dict:
    """Ruim alleen de administratie van de prullenbak op.

    Een bestand dat niet meer in de prullenbak staat (weggehaald of al
    teruggezet) houdt anders voor altijd een regel vast. Deze functie haalt
    zulke regels uit het manifest en verwijdert een lege batchmap. Bestaande
    bestanden worden nooit aangeraakt; een map zonder manifest blijft staan.
    """
    root = trash_root(db_path)
    forgotten = tidied = batches_removed = orphans = 0
    if not os.path.isdir(root):
        return {"forgotten": 0, "tidied": 0, "batches_removed": 0, "orphans": 0}
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        if not os.path.isdir(folder):
            continue
        manifest = _read_manifest(folder)
        if not manifest:
            orphans += 1
            continue
        items, skipped = [], []
        raw_items = manifest.get("items")
        for entry in raw_items if isinstance(raw_items, list) else []:
            if not isinstance(entry, dict):
                forgotten += 1
                continue
            if entry.get("restored") or entry.get("purged"):
                tidied += 1
                continue
            trashed = entry.get("trashed")
            if not isinstance(trashed, str) or not trashed or not os.path.isfile(trashed):
                forgotten += 1
                continue
            items.append(entry)
        raw_skipped = manifest.get("skipped")
        for entry in raw_skipped if isinstance(raw_skipped, list) else []:
            if not isinstance(entry, dict):
                continue
            path = entry.get("path")
            if isinstance(path, str) and path and not os.path.isfile(path):
                forgotten += 1
                continue
            skipped.append(entry)
        if items or skipped:
            if items != manifest.get("items") or skipped != manifest.get("skipped"):
                manifest["items"] = items
                manifest["skipped"] = skipped
                _write_manifest(folder, manifest)
            continue
        try:
            os.remove(_manifest_path(folder))
        except OSError:
            continue
        try:
            os.rmdir(folder)
        except OSError:
            # Er staat nog iets anders in (van de gebruiker): laat de map staan.
            continue
        batches_removed += 1
    return {"forgotten": forgotten, "tidied": tidied,
            "batches_removed": batches_removed, "orphans": orphans}
