"""Een project klaarzetten om te versturen: één zip in de exportmap.

De index weet al welke bestanden bij een project horen: het projectbestand
zelf, de render ernaast en de samples die erin gebruikt worden. Hier wordt
daar één zip van gemaakt, zodat je hem in één keer naar WeTransfer kunt
slepen. Er wordt alleen gelezen — niets wordt verplaatst of verwijderd — en
een bestand dat niet meer op schijf staat wordt overgeslagen en teruggemeld
in plaats van de hele zip te laten mislukken.

Voor Logic-projecten is het "projectbestand" een bundel (een map); die gaat
met inhoud en al mee, zodat hij aan de andere kant weer als bundel opent.
"""

import os
import re
import shutil
import time
import zipfile

# Welke onderdelen kun je per project aanvinken.
CONTENTS = ("project", "render", "samples")

# Audio is al samengedrukt; nog eens deflate-en kost alleen tijd.
STORED_EXTS = {
    ".wav", ".wave", ".aiff", ".aif", ".aifc", ".mp3", ".flac", ".ogg", ".oga",
    ".m4a", ".aac", ".opus", ".wma", ".mp4", ".mov", ".zip",
}

MAX_SAFE_NAME = 120
_ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
PORTION = 1024 * 1024


def clean_name(value: str) -> str:
    """Een bestandsnaam die op elke schijf mag staan.

    Tekens die nergens mogen verdwijnen in plaats van in underscores te
    veranderen, zodat “Puma: Ready?” een leesbare naam houdt.
    """
    name = _ILLEGAL.sub("", str(value or "")).strip().strip(".")
    name = " ".join(name.split())
    return name[:MAX_SAFE_NAME].strip() or "project"


def project_label(project: dict) -> str:
    """De naam die de zip krijgt: de titel uit het project, anders de bestandsnaam."""
    title = str(project.get("title") or "").strip()
    if title:
        return title
    path = str(project.get("path") or project.get("name") or "project")
    return os.path.splitext(os.path.basename(path.rstrip(os.sep)))[0] or "project"


def zip_name(project: dict) -> str:
    return f"{clean_name(project_label(project))}.zip"


def _unique(arcname: str, seen: set[str], path: str | None = None) -> str:
    """Twee samples met dezelfde naam mogen elkaar niet overschrijven."""
    if arcname not in seen:
        return arcname
    stem, ext = os.path.splitext(arcname)
    if path:
        parent = os.path.basename(os.path.dirname(path))
        if parent:
            candidate = f"{parent}/{stem}{ext}"
            if candidate not in seen:
                return candidate
    index = 2
    while f"{stem} ({index}){ext}" in seen:
        index += 1
    return f"{stem} ({index}){ext}"


def plan(project: dict, contents) -> dict:
    """Welke bestanden gaan mee, hoe groot dat is en wat er ontbreekt."""
    wanted = [kind for kind in CONTENTS if kind in set(contents or ())]
    files: list[dict] = []
    skipped: list[dict] = []
    seen_arc: set[str] = set()
    seen_src: set[str] = set()
    total = 0

    def add_single(arcname: str, path: str) -> None:
        nonlocal total
        try:
            real = os.path.realpath(path)
        except OSError:
            skipped.append({"path": path, "reason": "cannot read"})
            return
        if real in seen_src:
            return
        try:
            size = os.path.getsize(path)
        except OSError:
            skipped.append({"path": path, "reason": "cannot read"})
            return
        arcname = _unique(arcname, seen_arc, path)
        seen_src.add(real)
        seen_arc.add(arcname)
        files.append({"arcname": arcname, "path": path, "size": size})
        total += size

    def add(arcname: str, path) -> None:
        path = str(path or "")
        if not path:
            return
        if not os.path.exists(path):
            skipped.append({"path": path, "reason": "not on this disk"})
            return
        if os.path.isdir(path):
            # Een Logic-bundel: alles eronder, met de bundel als bovenste map.
            for base, _dirs, names in os.walk(path):
                for name in sorted(names):
                    full = os.path.join(base, name)
                    add_single(os.path.join(arcname, os.path.relpath(full, path)), full)
            return
        add_single(arcname, path)

    if "project" in wanted:
        add(os.path.basename(str(project.get("path") or "project")), project.get("path"))
    if "render" in wanted:
        render = project.get("linked_render") or project.get("preview")
        if render:
            add(os.path.basename(str(render)), render)
    if "samples" in wanted:
        for sample in project.get("samples") or []:
            resolved = sample.get("resolved")
            if not resolved:
                continue
            add(os.path.basename(str(resolved).replace("\\", "/")), resolved)

    return {"files": files, "skipped": skipped, "bytes": total, "contents": wanted}


def _zip_date(path: str) -> tuple[int, int, int, int, int, int]:
    """Zip slaat jaartallen vanaf 1980 op; alles daarvoor zou een fout geven."""
    try:
        stamp = time.localtime(os.path.getmtime(path))[:6]
    except OSError:
        stamp = time.localtime()[:6]
    year = min(2107, max(1980, int(stamp[0])))
    return (year, int(stamp[1]), int(stamp[2]), int(stamp[3]), int(stamp[4]), int(stamp[5]))


def fmt_bytes(size: int) -> str:
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def build(project: dict, contents, export_dir: str, name: str | None = None) -> dict:
    """Schrijf de zip en geef terug wat erin zit.

    De zip wordt eerst als ``.part`` geschreven en daarna in één keer op zijn
    plek gezet, zodat er nooit een half bestand in de exportmap staat dat je
    per ongeluk verstuurt.
    """
    raw_dir = str(export_dir or "").strip()
    if not raw_dir:
        raise ValueError("choose an export folder first")
    target_dir = os.path.abspath(os.path.expanduser(raw_dir))
    if not os.path.isdir(target_dir):
        raise ValueError("that export folder does not exist (any more)")

    planned = plan(project, contents)
    if not planned["files"]:
        raise ValueError("there is nothing to put in the zip")

    try:
        free = shutil.disk_usage(target_dir).free
    except OSError:
        free = None
    if free is not None and planned["bytes"] > free:
        raise ValueError(
            f"not enough room in the export folder: {fmt_bytes(planned['bytes'])} "
            f"needed, {fmt_bytes(free)} free"
        )

    dest = os.path.join(target_dir, name or zip_name(project))
    temp = f"{dest}.part"
    added = 0
    try:
        with zipfile.ZipFile(temp, "w", allowZip64=True) as archive:
            for item in planned["files"]:
                extension = os.path.splitext(item["path"])[1].lower()
                info = zipfile.ZipInfo(item["arcname"], date_time=_zip_date(item["path"]))
                info.compress_type = (
                    zipfile.ZIP_STORED if extension in STORED_EXTS else zipfile.ZIP_DEFLATED
                )
                info.external_attr = 0o644 << 16
                try:
                    with open(item["path"], "rb") as source, archive.open(info, "w") as sink:
                        shutil.copyfileobj(source, sink, PORTION)
                except OSError:
                    planned["skipped"].append(
                        {"path": item["path"], "reason": "cannot read"}
                    )
                    continue
                added += 1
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
        "skipped": planned["skipped"],
        "contents": planned["contents"],
    }
