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

import json
import os
import re
import shutil
import threading
import time
import zipfile

# Wat een andere DAWScanner uit de zip leest; zonder dit bestand is het gewoon een zip.
MANIFEST = "dawscanner-share.json"
MANIFEST_FORMAT = 1

# Welke onderdelen kun je per project aanvinken.
CONTENTS = ("project", "render", "samples")

# Audio is al samengedrukt; nog eens deflate-en kost alleen tijd. Logic
# bewaart opnames als .caf in de bundel, dus die hoort hier ook bij: anders
# duurt het zippen en uitpakken van een Logic-project onnodig lang.
STORED_EXTS = {
    ".wav", ".wave", ".aiff", ".aif", ".aifc", ".caf", ".caff", ".w64", ".rf64",
    ".au", ".snd", ".sd2", ".mp3", ".mp2", ".flac", ".ogg", ".oga",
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
    folder, base = os.path.split(arcname)
    stem, ext = os.path.splitext(arcname)
    if path:
        parent = os.path.basename(os.path.dirname(path))
        if parent:
            candidate = "/".join(part for part in (folder, parent, base) if part)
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
    sample_map: dict[str, str] = {}
    if "samples" in wanted:
        # FL zoekt ze in Samples/ naast het project (DAWScanner kijkt daar eerst);
        # Logic in "Audio Files" naast de bundel, waar Logic ze zelf ook zet.
        folder = "Audio Files" if project.get("kind") == "logic" else "Samples"
        for sample in project.get("samples") or []:
            resolved = sample.get("resolved")
            if not resolved:
                continue
            before = len(files)
            add(f"{folder}/" + os.path.basename(str(resolved).replace("\\", "/")), resolved)
            if len(files) > before and sample.get("raw"):
                sample_map[str(sample["raw"])] = files[-1]["arcname"]

    return {"files": files, "skipped": skipped, "bytes": total, "contents": wanted,
            "sample_map": sample_map}


def manifest(project: dict, planned: dict, sender: str = "", message: str = "") -> dict:
    """De begeleidende brief voor een andere DAWScanner: wat het is en van wie."""
    def arc_of(path) -> str | None:
        for item in planned["files"]:
            if item["path"] == path:
                return item["arcname"]
        return None

    project_path = str(project.get("path") or "")
    render = project.get("linked_render") or project.get("preview")
    label = project.get("label") or None
    return {
        "format": MANIFEST_FORMAT,
        "app": "DAWScanner",
        "kind": project.get("kind") or "flp",
        "title": project_label(project),
        "project": os.path.basename(project_path.rstrip("/\\")) if "project" in planned["contents"] else None,
        "render": arc_of(render) if render else None,
        "tempo": project.get("tempo"),
        "key": (project.get("extra") or {}).get("key") if isinstance(project.get("extra"), dict) else None,
        "label": {"name": label.get("name"), "color": label.get("color")} if isinstance(label, dict) else None,
        "samples": planned.get("sample_map", {}),
        "from": str(sender or "").strip()[:80] or None,
        "message": str(message or "").strip()[:2000] or None,
        "created": int(time.time()),
    }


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


EXPORT_SCAN_TIMEOUT = 2.0
_EXPORT_CACHE: dict[str, tuple[float, list[dict], str]] = {}
_EXPORT_BUSY: set[str] = set()
_EXPORT_LOCK = threading.Lock()


def _scan_exports(folder: str) -> tuple[list[dict], str]:
    if not os.path.isdir(folder):
        return [], "missing"
    items = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if not entry.name.lower().endswith(".zip"):
                continue
            try:
                if not entry.is_file():
                    continue
                info = entry.stat()
            except OSError:
                continue
            items.append({
                "name": entry.name,
                "path": entry.path,
                "dir": folder,
                "bytes": info.st_size,
                "mtime": info.st_mtime,
            })
    items.sort(key=lambda item: item["mtime"], reverse=True)
    return items, "ok"


def export_target(export_dir: str) -> str:
    folder = str(export_dir or "").strip()
    return os.path.abspath(os.path.expanduser(folder)) if folder else ""


def exports_status(export_dir: str) -> str:
    """Hoe de laatste lezing van de exportmap afliep: ok, missing, error of timeout."""
    target = export_target(export_dir)
    if not target:
        return ""
    with _EXPORT_LOCK:
        cached = _EXPORT_CACHE.get(target)
        if cached:
            return cached[2]
        return "busy" if target in _EXPORT_BUSY else ""


def exports(export_dir: str, limit: int = 100) -> list[dict]:
    """De zips die in de exportmap klaarstaan, nieuwste eerst.

    Alleen wat er echt staat: een zip die je later opruimt verdwijnt ook uit de
    lijst. Het manifest wordt niet gelezen — dat zou elke keer een groot zip
    moeten openen; de naam en de datum zeggen genoeg.

    Een map op een netwerkschijf of een map waar macOS nog toestemming voor
    vraagt, kan een ``scandir`` lang laten wachten. Daarom leest een aparte
    thread de map en wacht het antwoord hooguit twee seconden; liever een lege
    lijst dan een pagina die blijft hangen. De uitkomst blijft kort bewaard,
    zodat niet elke keer een nieuwe thread blijft wachten.
    """
    target = export_target(export_dir)
    if not target:
        return []
    now = time.time()
    with _EXPORT_LOCK:
        cached = _EXPORT_CACHE.get(target)
        if cached and now - cached[0] < 15:
            return cached[1][:limit]
        if target in _EXPORT_BUSY:
            return []
        _EXPORT_BUSY.add(target)
    result: list[dict] = []
    done = threading.Event()

    def read() -> None:
        nonlocal result
        status = "error"
        try:
            result, status = _scan_exports(target)
        except OSError:
            result, status = [], "error"
        finally:
            with _EXPORT_LOCK:
                _EXPORT_BUSY.discard(target)
                _EXPORT_CACHE[target] = (time.time(), result, status)
            done.set()

    threading.Thread(target=read, name="export-scan", daemon=True).start()
    done.wait(EXPORT_SCAN_TIMEOUT)
    if not done.is_set():
        with _EXPORT_LOCK:
            _EXPORT_CACHE[target] = (now, [], "timeout")
        return []
    return result[:limit]


def build(project: dict, contents, export_dir: str, name: str | None = None,
          sender: str = "", message: str = "") -> dict:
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
            if "project" in planned["contents"]:
                info = zipfile.ZipInfo(MANIFEST, date_time=time.localtime()[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, json.dumps(
                    manifest(project, planned, sender, message), ensure_ascii=False, indent=2))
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


# ------------------------------------------------------------------ beatpack
def beat_file_name(project: dict, extension: str) -> str:
    """``Titel - 140bpm.wav``: de BPM in de naam, zodat een artiest meteen ziet wat het is."""
    title = clean_name(project_label(project))
    tempo = project.get("tempo") or project.get("audio_bpm")
    try:
        bpm = float(tempo) if tempo else 0.0
    except (TypeError, ValueError):
        bpm = 0.0
    if bpm > 0:
        shown = f"{bpm:.1f}".rstrip("0").rstrip(".")
        title = f"{title} - {shown}bpm"
    key = short_key(project.get("musical_key") or _extra(project).get("key"))
    if key:
        title = f"{title} - {key}"
    return f"{title}{extension.lower()}"


def _extra(project: dict) -> dict:
    extra = project.get("extra")
    if isinstance(extra, dict):
        return extra
    try:
        return json.loads(extra or "{}") or {}
    except (TypeError, ValueError):
        return {}


def short_key(key: str | None) -> str:
    """"C# minor" → "C#m", "Eb major" → "Eb" (zoals engine/keys.short_name)."""
    tonic, _, mode = str(key or "").strip().partition(" ")
    if not tonic:
        return ""
    return f"{tonic}m" if mode.lower().startswith("min") else tonic


def build_beatpack(projects: list[dict], export_dir: str, name: str = "", token: str = "",
                   producer: str = "") -> dict:
    """Eén zip met de render van elk gekozen project: een beatpack om rond te sturen.

    Alleen de render (wav of mp3, zoals hij is) gaat mee, niet het project of
    de samples. Een project zonder render wordt overgeslagen en teruggemeld.
    Net als ``build``: eerst ``.part``, dan in één keer op zijn plek, en er
    wordt niets verplaatst of verwijderd.
    """
    raw_dir = str(export_dir or "").strip()
    if not raw_dir:
        raise ValueError("choose an export folder first")
    target_dir = os.path.abspath(os.path.expanduser(raw_dir))
    if not os.path.isdir(target_dir):
        raise ValueError("that export folder does not exist (any more)")
    files, skipped, seen = [], [], set()
    for project in projects:
        audio = project.get("linked_render") or project.get("preview") or ""
        if not audio or not os.path.isfile(audio):
            skipped.append({"id": project.get("id"), "title": project_label(project), "reason": "no render"})
            continue
        arcname = _unique(beat_file_name(project, os.path.splitext(audio)[1] or ".wav"), seen)
        seen.add(arcname)
        files.append({"path": audio, "arcname": arcname, "bytes": os.path.getsize(audio), "project": project})
    if not files:
        raise ValueError("none of these projects has a render yet: render them first")
    total = sum(item["bytes"] for item in files)
    try:
        free = shutil.disk_usage(target_dir).free
    except OSError:
        free = None
    if free is not None and total > free:
        raise ValueError(f"not enough room in the export folder: {fmt_bytes(total)} needed, {fmt_bytes(free)} free")
    base = clean_name(name or "Beatpack")
    dest = os.path.join(target_dir, f"{base}.zip")
    number = 2
    while os.path.exists(dest):
        dest = os.path.join(target_dir, f"{base} ({number}).zip")
        number += 1
    temp = f"{dest}.part"
    added = 0
    try:
        with zipfile.ZipFile(temp, "w", allowZip64=True) as archive:
            for item in files:
                info = zipfile.ZipInfo(item["arcname"], date_time=_zip_date(item["path"]))
                info.compress_type = zipfile.ZIP_STORED
                info.external_attr = 0o644 << 16
                try:
                    with open(item["path"], "rb") as source, archive.open(info, "w") as sink:
                        shutil.copyfileobj(source, sink, PORTION)
                except OSError:
                    skipped.append({"title": item["arcname"], "reason": "cannot read"})
                    continue
                added += 1
            if token:
                # De luisterpagina: de artiest kiest en stuurt een code terug (feedback.py).
                import feedback

                beats = []
                for item in files:
                    project = item["project"]
                    tempo = project.get("tempo") or project.get("audio_bpm")
                    beats.append({
                        "id": project.get("id"), "title": project_label(project), "file": item["arcname"],
                        "bpm": (f"{float(tempo):.1f}".rstrip("0").rstrip(".") if tempo else ""),
                        "key": short_key(project.get("musical_key") or _extra(project).get("key")),
                    })
                page = feedback.page_html({"pack": token, "name": name or "Beatpack", "from": producer, "beats": beats})
                info = zipfile.ZipInfo("Listen & pick.html", date_time=time.localtime()[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, page)
        os.replace(temp, dest)
    except BaseException:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise
    # Even nakijken wat er in zit: een stille of clippende beat wil je niet versturen.
    checks = []
    try:
        import audio_check
        for item in files:
            checks += audio_check.problems(item["path"], item["arcname"])
    except Exception:  # noqa: BLE001 - nakijken is een extra
        pass
    return {"path": dest, "name": os.path.basename(dest), "dir": target_dir,
            "bytes": os.path.getsize(dest), "files": added, "skipped": skipped, "checks": checks}
