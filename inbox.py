"""Een gedeeld project ontvangen: een DAWScanner-zip uitpakken in de ontvangstmap.

Het pakket komt van iemand anders, dus elke naam in de zip wordt gecontroleerd
voordat er iets op schijf komt: geen absolute paden, geen ``..``, geen
symlinks, en een plafond op het aantal bestanden en de uitgepakte grootte.
Er wordt nooit iets overschreven; een tweede keer hetzelfde project krijgt
een nieuwe map ("Titel 2").
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import zipfile

import delivery

MAX_FILES = 20000
MAX_BYTES = 64 * 1024 ** 3  # uitgepakt; een album met stems blijft daar ruim onder
PROJECT_EXTS = (".flp", ".logicx")


class ReceiveError(ValueError):
    pass


def default_inbox() -> str:
    return os.path.join(os.path.expanduser("~"), "Music", "DAWScanner Received")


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


def _read_manifest(archive: zipfile.ZipFile) -> dict:
    try:
        raw = archive.read(delivery.MANIFEST)
    except KeyError:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _unique_folder(parent: str, title: str) -> str:
    base = delivery.clean_name(title)
    candidate = os.path.join(parent, base)
    index = 2
    while os.path.exists(candidate):
        candidate = os.path.join(parent, f"{base} {index}")
        index += 1
    return candidate


def find_project(folder: str, manifest: dict) -> str | None:
    """Het projectbestand in een uitgepakt pakket."""
    named = manifest.get("project")
    if isinstance(named, str) and named:
        candidate = os.path.join(folder, os.path.basename(named))
        if os.path.exists(candidate):
            return candidate
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith(PROJECT_EXTS):
            return os.path.join(folder, name)
    return None


def receive(zip_path: str, inbox: str) -> dict:
    """Pak ``zip_path`` uit in een nieuwe map onder ``inbox``."""
    if not os.path.isfile(zip_path):
        raise ReceiveError("that file does not exist")
    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ReceiveError(f"this is not a zip DAWScanner can open ({exc})") from None
    with archive:
        manifest = _read_manifest(archive)
        entries = []
        total = 0
        for info in archive.infolist():
            if info.is_dir() or info.filename == delivery.MANIFEST:
                continue
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ReceiveError("the zip contains a link; it was not opened")
            target = _safe_name(info.filename)
            if target is None:
                raise ReceiveError("the zip contains a path outside its own folder; it was not opened")
            if target == "":
                continue
            entries.append((info, target))
            total += info.file_size
        if not entries:
            raise ReceiveError("the zip is empty")
        if len(entries) > MAX_FILES or total > MAX_BYTES:
            raise ReceiveError("the zip is too big to open safely")
        names = [target for _, target in entries]
        if not any(n.split(os.sep)[0].lower().endswith(PROJECT_EXTS) for n in names):
            raise ReceiveError(
                "there is no FL Studio or Logic project in this zip; for a music album "
                "use Music albums → Open received…"
            )

        os.makedirs(inbox, exist_ok=True)
        try:
            free = shutil.disk_usage(inbox).free
        except OSError:
            free = None
        if free is not None and total > free:
            raise ReceiveError(f"not enough room: {delivery.fmt_bytes(total)} needed")
        title = str(manifest.get("title") or os.path.splitext(os.path.basename(zip_path))[0])
        folder = _unique_folder(inbox, title)
        temp = folder + ".part"
        shutil.rmtree(temp, ignore_errors=True)
        try:
            for info, target in entries:
                path = os.path.join(temp, target)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with archive.open(info) as source, open(path, "xb") as sink:
                    shutil.copyfileobj(source, sink, delivery.PORTION)
            if manifest:
                with open(os.path.join(temp, delivery.MANIFEST), "w", encoding="utf-8") as fh:
                    json.dump(manifest, fh, ensure_ascii=False, indent=2)
            os.replace(temp, folder)
        except BaseException:
            shutil.rmtree(temp, ignore_errors=True)
            raise
    project = find_project(folder, manifest)
    return {
        "folder": folder,
        "project": project,
        "title": title,
        "kind": manifest.get("kind") or ("logic" if project and project.endswith(".logicx") else "flp"),
        "from": manifest.get("from"),
        "message": manifest.get("message"),
        "label": manifest.get("label"),
        "files": len(entries),
        "bytes": total,
    }


def shared_info(project_path: str) -> dict | None:
    """Van wie een ontvangen project komt, als het uit een DAWScanner-pakket komt."""
    folder = os.path.dirname(os.path.abspath(project_path.rstrip("/\\")))
    path = os.path.join(folder, delivery.MANIFEST)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return {key: data.get(key) for key in ("from", "message", "created", "title", "label")}
