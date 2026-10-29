"""Welke toegang de app nodig heeft, en of hij die ook echt heeft.

Bij de eerste start vraagt de app om de map met projecten. Op macOS vraagt het
systeem in dezelfde beweging om toegang tot die schijf, en het bewaart dat
antwoord. Wie daar per ongeluk Nee zegt, krijgt die vraag nooit terug: het
venster van macOS komt één keer. Daarom laat de instellingen zien wat de app
nodig heeft, wat de stand is, en hoe je het alsnog goedzet.

De stand wordt gemeten, niet onthouden. Van elke map wordt het eerste mapitem
gelezen — precies wat de scanner doet — en voor de exportmap wordt er een
tijdelijk bestand in geschreven dat meteen weer weg is. Wat het systeem weigert
geeft PermissionError, en dat verschil is nu juist wat de gebruiker wil zien.

Eén ding kan de app niet eerlijk meten: of macOS de vraag al dan niet gesteld
heeft. Een geweigerde map en een map waar nog niemand naar gekeken heeft zien er
vanaf deze kant hetzelfde uit. Daarom zegt de melding wat je moet doen, in
plaats van te doen alsof ze het verschil kent.
"""

from __future__ import annotations

import errno
import os
import subprocess
import sys
import tempfile

MAX_PATHS = 40

READ = "read"
WRITE = "write"

# De mappen waar macOS zelf een vraag over stelt. Een app komt pas in de lijst
# "Bestanden en mappen" te staan nadat het systeem hem iets gevraagd heeft;
# er is geen knop om jezelf aan die lijst toe te voegen. Deze drie zijn de
# gebruikelijke plek voor muziek, projecten en exports.
ASK_FOLDERS = ("Desktop", "Documents", "Downloads")

# Wat een map kan overkomen, van goed naar erg. De ergste bepaalt wat de regel
# als geheel laat zien; de losse mappen houden hun eigen stand.
_SEVERITY = {
    "ok": 0,
    "empty": 1,
    "missing": 2,
    "not-folder": 2,
    "readonly": 3,
    "denied": 4,
    "error": 4,
}

# De panelen die de gebruiker zelf moet openen als macOS niet meer vraagt. De
# ankerpunten bestaan op macOS 13 en 14 als vaste namen in de privacy-extensie
# van Systeeminstellingen; zonder dat anker opent het algemene paneel, en dan
# staat de lijst alsnog één klik verder.
_PANES = {
    "macos-folders": "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders",
    "macos-allfiles": "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
}


def expand(path: str) -> str:
    """Volledig pad, met ~ en een relatief pad erin opgelost."""
    return os.path.abspath(os.path.expanduser(str(path).strip()))


def probe(path: str, need: str = READ) -> dict:
    """Kan de app bij deze map? Leest (en schrijft) echt, in plaats van te gokken."""
    shown = str(path or "").strip()
    if not shown:
        return {"path": "", "state": "empty", "detail": "No folder chosen yet."}
    full = expand(shown)
    item = {"path": full, "state": "ok", "detail": ""}
    if not os.path.exists(full):
        item.update(state="missing", detail="This folder or disk is not there (any more).")
        return item
    if not os.path.isdir(full):
        item.update(state="not-folder", detail="This is a file, not a folder.")
        return item
    try:
        with os.scandir(full) as entries:
            next(entries, None)
    except PermissionError:
        item.update(state="denied", detail="No access to this folder.")
        return item
    except OSError as exc:
        item.update(state="error", detail=f"The folder cannot be read: {exc.strerror or exc}")
        return item
    if need == WRITE:
        _probe_write(full, item)
    return item


def _probe_write(folder: str, item: dict) -> None:
    """Schrijft een leeg bestand en haalt het meteen weg.

    ``os.access`` vraagt het systeem wat het zou toestaan; dat antwoord is op
    macOS niet betrouwbaar bij mappen waar de gebruiker nog niet mee akkoord
    ging. Eén tijdelijk bestand van nul bytes is het enige bewijs dat telt.
    """
    try:
        handle, temp = tempfile.mkstemp(prefix=".flp-scanner-access-", dir=folder)
    except PermissionError:
        item.update(state="denied", detail="The app may look in this folder, but not write in it.")
        return
    except OSError as exc:
        if exc.errno == errno.EROFS:
            item.update(state="readonly", detail="This disk is read-only.")
        else:
            item.update(
                state="error",
                detail=f"Writing in this folder failed: {exc.strerror or exc}",
            )
        return
    os.close(handle)
    try:
        os.unlink(temp)
    except OSError:
        pass


def _clean(paths) -> list[str]:
    """Ontdubbel en ruim lege regels op, met een maximum zoals de scanner die kent.

    Een string wordt als één pad gelezen: wie per ongeluk ``roots="pad"`` stuurt
    hoort niet elk teken als los pad terug te zien.
    """
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, (list, tuple)):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in paths:
        if not isinstance(raw, str):
            continue
        text = raw.strip()
        if not text:
            continue
        key = expand(text)
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= MAX_PATHS:
            break
    return out


def group(
    group_id: str,
    title: str,
    field: str,
    need: str,
    paths,
    hint: str,
    required: bool = False,
) -> dict:
    """Eén regel in het paneel: wat het is, welke mappen erbij horen, en de stand."""
    items = [probe(path, need) for path in _clean(paths)]
    state = "empty"
    for item in items:
        if _SEVERITY[item["state"]] > _SEVERITY[state]:
            state = item["state"]
    if items and state == "empty":
        state = "ok"
    readable = sum(1 for item in items if item["state"] == "ok")
    return {
        "id": group_id,
        "title": title,
        "field": field,
        "need": need,
        "required": bool(required),
        "state": state,
        "ok_count": readable,
        "total": len(items),
        "paths": items,
        "hint": hint,
    }


def report(roots, sample_roots, export_dir, platform: str | None = None) -> dict:
    """Alles wat het paneel nodig heeft, in één keer gemeten."""
    platform = platform or sys.platform
    export = str(export_dir or "").strip()
    groups = [
        group(
            "projects",
            "Project folders",
            "rootsInput",
            READ,
            roots,
            "Where your FL Studio and Logic projects live. Without one readable "
            "folder there is nothing to scan.",
            required=True,
        ),
        group(
            "samples",
            "Sample libraries",
            "sampleRootsInput",
            READ,
            sample_roots,
            "Optional extra folders, so samples that live outside the project "
            "folder are still recognised.",
        ),
        group(
            "export",
            "Export folder",
            "exportDirInput",
            WRITE,
            [export] if export else [],
            "Where the zip of a project lands. The app has to be able to write "
            "here, otherwise the zip button stays quiet.",
        ),
    ]
    return {"platform": platform, "groups": groups, "system": system_item(platform)}


def ask_system_folders(platform: str | None = None) -> dict:
    """Laat macOS de vraag stellen, zodat de app in de lijst komt te staan.

    De lijst "Bestanden en mappen" vult zich met apps die het systeem al eens
    iets gevraagd heeft. Door deze mappen echt te openen komt die vraag, en
    daarna staat FLP Scanner er met een schakelaar per map — ook als je hem
    eerder hebt weggedrukt, want dit is een nieuwe vraag over een andere map.

    Wat de app ermee doet verandert niet: het is een leesprobe, en weigeren is
    een geldig antwoord.
    """
    platform = platform or sys.platform
    if platform != "darwin":
        return {
            "prompted": False,
            "platform": platform,
            "folders": [],
            "detail": "Only macOS asks about folders this way; elsewhere folder access follows the rights on the folder itself.",
        }
    home = os.path.expanduser("~")
    folders = [probe(os.path.join(home, name)) for name in ASK_FOLDERS]
    return {"prompted": True, "platform": platform, "folders": folders, "detail": ""}


def system_item(platform: str) -> dict:
    """Wat het besturingssysteem zelf bijhoudt, en wat de app daaraan kan doen."""
    if platform == "darwin":
        return {
            "id": "macos-folders",
            "title": "System permission",
            "detail": (
                "Files and Folders only lists apps that macOS has already asked "
                "about, and there is no button in that pane to add one. So if "
                "FLP Scanner is not in that list, macOS never had to ask: your "
                "folder sits somewhere macOS does not protect, and the app may "
                "read it without a question. Do not go looking for a switch that "
                "cannot be there. If a folder is still refused — a real "
                "permission problem — use Full Disk Access: that pane does have "
                "a + and you can add FLP Scanner from Applications there. To get "
                "FLP Scanner into the Files and Folders list itself, use the "
                "last button: it asks macOS about Desktop, Documents and "
                "Downloads, which is exactly what puts an app in that list."
            ),
            "actions": [
                {"id": "macos-folders", "label": "Files and Folders"},
                {"id": "macos-allfiles", "label": "Full Disk Access"},
            ],
        }
    if platform == "win32":
        return {
            "id": "windows-folders",
            "title": "System permission",
            "detail": (
                "Windows asks nothing extra for folders you can open yourself. "
                "Only if Controlled folder access in Windows Security is on and "
                "it blocks the export folder, allow FLP Scanner there and try "
                "the export again."
            ),
            "actions": [],
        }
    return {
        "id": "unix-folders",
        "title": "System permission",
        "detail": (
            "Folder access follows the permissions on the folder itself. If a "
            "folder is not readable here, check its rights with your file "
            "manager; the app reads exactly what your user may read."
        ),
        "actions": [],
    }


def open_pane(item_id: str, platform: str | None = None) -> bool:
    """Open het systeempaneel waar de gebruiker de weigering ongedaan maakt.

    Alleen op macOS, en alleen voor een paneel dat we kennen: een willekeurige
    URL openen op verzoek van een webpagina is precies wat je niet wil.
    """
    platform = platform or sys.platform
    url = _PANES.get(str(item_id or ""))
    if not url or platform != "darwin":
        raise LookupError("there is no system panel for this item on this computer")
    try:
        result = subprocess.run(
            ["open", url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0
