"""Muziekalbums als één zip delen en ontvangen.

Een album is een lijst nummers: mp3's, wav's, aiff's, demo's en bounces. Dit
bestand maakt daar één zip van voor WeTransfer, met een klein manifest erin
zodat een andere DAWScanner de titels, artiest en volgorde terugziet. Andersom
pakt :func:`receive` zo'n zip weer uit.

Net als bij een gedeeld project komt de zip van iemand anders: elke naam wordt
gecontroleerd (geen absolute paden, geen ``..``, geen symlinks), er is een
plafond op het aantal bestanden en de uitgepakte grootte, en er wordt nooit
iets overschreven. Een gewone zip met alleen audio wordt ook geaccepteerd, want
niet iedereen heeft DAWScanner.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import time
import zipfile

import delivery

MANIFEST = "dawscanner-album.json"
MANIFEST_FORMAT = 1
AUDIO_EXTS = {
    ".mp3", ".wav", ".wave", ".aiff", ".aif", ".aifc", ".flac",
    ".m4a", ".aac", ".ogg", ".oga", ".opus", ".caf",
}
MAX_FILES = 20000
MAX_BYTES = 64 * 1024 ** 3
PORTION = delivery.PORTION


class AlbumError(ValueError):
    pass


def zip_name(album: dict) -> str:
    name = delivery.clean_name(str(album.get("name") or "Album"))
    return f"{name} (album).zip"


def _clean_file_name(path: str) -> str:
    base = os.path.basename(str(path or "").replace("\\", "/"))
    stem, extension = os.path.splitext(base)
    extension = extension.lower()
    if extension not in AUDIO_EXTS:
        extension = ".wav"
    return delivery.clean_name(stem or "Track") + extension


def _unique(arcname: str, seen: set[str]) -> str:
    if arcname not in seen:
        return arcname
    stem, extension = os.path.splitext(arcname)
    index = 2
    while f"{stem} ({index}){extension}" in seen:
        index += 1
    return f"{stem} ({index}){extension}"


def build(album: dict, export_dir: str, sender: str = "", message: str = "",
          allow_edit: bool = False) -> dict:
    """Schrijf het album als één zip in de exportmap.

    Ontbrekende bestanden worden overgeslagen en teruggemeld; de rest gaat
    gewoon mee. De zip wordt eerst als ``.part`` geschreven, zodat er nooit
    een half album in de exportmap staat dat je per ongeluk verstuurt.
    """
    raw_dir = str(export_dir or "").strip()
    if not raw_dir:
        raise AlbumError("choose an export folder first (Settings → Sharing)")
    target_dir = os.path.abspath(os.path.expanduser(raw_dir))
    if not os.path.isdir(target_dir):
        raise AlbumError("that export folder does not exist (any more)")

    tracks = album.get("tracks") or []
    if not tracks:
        raise AlbumError("there is no music in this album yet")

    planned: list[dict] = []
    skipped: list[dict] = []
    seen: set[str] = set()
    total = 0
    for track in tracks:
        path = str(track.get("path") or "")
        if not path or not os.path.isfile(path):
            skipped.append({"name": track.get("name") or track.get("title") or "track",
                            "reason": "not on this disk"})
            continue
        try:
            size = os.path.getsize(path)
        except OSError:
            skipped.append({"name": os.path.basename(path), "reason": "cannot read"})
            continue
        arcname = _unique(_clean_file_name(path), seen)
        seen.add(arcname)
        planned.append({"arcname": arcname, "path": path, "size": size, "track": track})
        total += size
    if not planned:
        raise AlbumError("none of the tracks are on this disk (any more)")

    try:
        free = shutil.disk_usage(target_dir).free
    except OSError:
        free = None
    if free is not None and total > free:
        raise AlbumError(
            f"not enough room in the export folder: {delivery.fmt_bytes(total)} "
            f"needed, {delivery.fmt_bytes(free)} free"
        )

    dest = os.path.join(target_dir, zip_name(album))
    temp = f"{dest}.part"
    written: set[str] = set()
    try:
        with zipfile.ZipFile(temp, "w", allowZip64=True) as archive:
            for item in planned:
                info = zipfile.ZipInfo(item["arcname"], date_time=_zip_date(item["path"]))
                # Audio is al samengedrukt; opnieuw deflate-en kost alleen tijd.
                info.compress_type = zipfile.ZIP_STORED
                info.external_attr = 0o644 << 16
                try:
                    with open(item["path"], "rb") as source, archive.open(info, "w") as sink:
                        shutil.copyfileobj(source, sink, PORTION)
                except OSError:
                    skipped.append({"name": os.path.basename(item["path"]),
                                    "reason": "cannot read"})
                    continue
                written.add(item["arcname"])
            added = len(written)
            if not added:
                raise AlbumError("none of the tracks could be read")
            # Pas na het schrijven: een bestand dat halverwege verdween hoort
            # niet in het manifest te staan zonder in de zip te zitten.
            manifest = {
                "format": MANIFEST_FORMAT,
                "app": "DAWScanner",
                "type": "album",
                "title": str(album.get("name") or "Album")[:120],
                "artist": str(album.get("artist") or "")[:160],
                "note": str(album.get("note") or "")[:2000],
                "from": str(sender or "").strip()[:80] or None,
                # Of de ontvanger de tracklist mag aanpassen. Staat er niets,
                # dan is het luisteren alleen — dat is de veilige kant.
                "allow_edit": bool(allow_edit),
                "message": str(message or "").strip()[:2000] or None,
                "created": int(time.time()),
                "tracks": [
                    {
                        "file": item["arcname"],
                        "title": str(item["track"].get("title") or "")[:160],
                        "artist": str(item["track"].get("artist") or "")[:160],
                        "duration": item["track"].get("duration"),
                    }
                    for item in planned if item["arcname"] in written
                ],
            }
            info = zipfile.ZipInfo(MANIFEST, date_time=time.localtime()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, json.dumps(manifest, ensure_ascii=False, indent=2))
        os.replace(temp, dest)
    except BaseException:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise

    return {
        "path": dest,
        "name": os.path.basename(dest),
        "dir": target_dir,
        "bytes": os.path.getsize(dest),
        "files": added,
        "skipped": skipped,
    }


def _zip_date(path: str) -> tuple[int, int, int, int, int, int]:
    try:
        stamp = time.localtime(os.path.getmtime(path))[:6]
    except OSError:
        stamp = time.localtime()[:6]
    return (min(2107, max(1980, int(stamp[0]))), int(stamp[1]), int(stamp[2]),
            int(stamp[3]), int(stamp[4]), int(stamp[5]))


def _safe_name(name: str) -> str | None:
    """Het relatieve pad voor een zip-naam, of None als die naar buiten wil."""
    name = name.replace("\\", "/")
    if name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        return None
    parts = [part for part in name.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    if parts[0] == "__MACOSX" or parts[-1] == ".DS_Store":
        return ""
    return os.path.join(*parts)


def _unique_folder(parent: str, title: str) -> str:
    base = delivery.clean_name(title)
    candidate = os.path.join(parent, base)
    index = 2
    while os.path.exists(candidate):
        candidate = os.path.join(parent, f"{base} {index}")
        index += 1
    return candidate


def _read_manifest(archive: zipfile.ZipFile) -> dict:
    try:
        raw = archive.read(MANIFEST)
    except KeyError:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def receive(zip_path: str, inbox: str) -> dict:
    """Pak een albumzip uit in een nieuwe map onder ``inbox``.

    Een DAWScanner-album heeft een manifest met titels en de juiste volgorde; een
    gewone zip met audio wordt ook geaccepteerd en sorteert op bestandsnaam.
    """
    if not os.path.isfile(zip_path):
        raise AlbumError("that file does not exist")
    name = os.path.basename(zip_path)
    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise AlbumError(f"this is not a zip DAWScanner can open ({exc})") from None
    with archive:
        manifest = _read_manifest(archive)
        if manifest and manifest.get("type") != "album":
            raise AlbumError("this is a shared project, not a music album")
        if not manifest and any(info.filename == delivery.MANIFEST
                                for info in archive.infolist()):
            # Een DAWScanner-projectzip heeft wel een manifest, maar een ander:
            # die hoort op Shared projects, niet in een muziekalbum.
            raise AlbumError("this is a shared project, not a music album")
        entries: list[tuple[zipfile.ZipInfo, str]] = []
        total = 0
        for info in archive.infolist():
            if info.is_dir() or info.filename == MANIFEST:
                continue
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise AlbumError("the zip contains a link; it was not opened")
            target = _safe_name(info.filename)
            if target is None:
                raise AlbumError("the zip contains a path outside its own folder; it was not opened")
            if target == "":
                continue
            entries.append((info, target))
            total += info.file_size
        if not entries:
            raise AlbumError("the zip is empty")
        if len(entries) > MAX_FILES or total > MAX_BYTES:
            raise AlbumError("the zip is too big to open safely")
        audio = [(info, target) for info, target in entries
                 if os.path.splitext(target)[1].lower() in AUDIO_EXTS]
        if not audio:
            raise AlbumError("there is no music in this zip (mp3, wav, aiff, flac…)")

        os.makedirs(inbox, exist_ok=True)
        try:
            free = shutil.disk_usage(inbox).free
        except OSError:
            free = None
        if free is not None and total > free:
            raise AlbumError(f"not enough room: {delivery.fmt_bytes(total)} needed")

        title = str(manifest.get("title") or os.path.splitext(name)[0])[:120].strip() or "Album"
        folder = _unique_folder(inbox, title)
        temp = folder + ".part"
        shutil.rmtree(temp, ignore_errors=True)
        try:
            for info, target in entries:
                path = os.path.join(temp, target)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with archive.open(info) as source, open(path, "xb") as sink:
                    shutil.copyfileobj(source, sink, PORTION)
            if manifest:
                with open(os.path.join(temp, MANIFEST), "w", encoding="utf-8") as fh:
                    json.dump(manifest, fh, ensure_ascii=False, indent=2)
            os.replace(temp, folder)
        except BaseException:
            shutil.rmtree(temp, ignore_errors=True)
            raise

    manifest_tracks = manifest.get("tracks") if isinstance(manifest.get("tracks"), list) else []
    by_file = {}
    for entry in manifest_tracks:
        if isinstance(entry, dict) and isinstance(entry.get("file"), str):
            by_file[entry["file"].replace("\\", "/")] = entry
    tracks = []
    relative = [(info, target) for info, target in audio]
    relative.sort(key=lambda pair: pair[1])
    for info, target in relative:
        entry = by_file.get(target.replace(os.sep, "/")) or by_file.get(os.path.basename(target)) or {}
        track_title = (str(entry.get("title") or "").strip()
                       or os.path.splitext(os.path.basename(target))[0])
        artist = str(entry.get("artist") or manifest.get("artist") or "").strip()
        tracks.append({
            "path": os.path.join(folder, target),
            "name": os.path.basename(target),
            "title": track_title,
            "artist": artist,
        })
    if manifest_tracks:
        # De volgorde uit het manifest is de bedoeling; onbekende bestanden
        # (bijvoorbeeld een hoes) blijven eronder staan.
        order = {}
        for index, entry in enumerate(manifest_tracks):
            if isinstance(entry, dict) and isinstance(entry.get("file"), str):
                order.setdefault(entry["file"].replace("\\", "/"), index)
        tracks.sort(key=lambda track: order.get(
            os.path.relpath(track["path"], folder).replace(os.sep, "/"), len(order)))
    return {
        "folder": folder,
        "name": title,
        "artist": str(manifest.get("artist") or "")[:160],
        "note": str(manifest.get("note") or "")[:2000],
        "from": str(manifest.get("from") or "")[:80],
        "allow_edit": bool(manifest.get("allow_edit")),
        "message": str(manifest.get("message") or "")[:2000],
        "created": manifest.get("created") or "",
        "files": len(entries),
        "bytes": total,
        "tracks": tracks,
    }
