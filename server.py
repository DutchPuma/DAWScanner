#!/usr/bin/env python3
"""FLP Scanner - local web app around the SQLite project index.

Usage:
    python3 server.py                 # http://127.0.0.1:8765
    python3 server.py --port 9000 --open
"""

from __future__ import annotations

import argparse
import errno
import ipaddress
import json
import mimetypes
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import access
import backup
import cleanup
import delivery
import indexer
import places
import player
import resources
import webview2
import window
from scan_manager import ScanManager


def _flag(params: dict | None, key: str) -> bool:
    return str((params or {}).get(key) or "") in ("1", "true")

# In een pakket staat de web-UI niet naast de broncode maar in de uitgepakte
# map; resources.resource() wijst in beide gevallen de juiste map aan.
WEB_DIR = resources.resource("web")

PICKER_TITLE = "Choose a project folder"
FILE_PICKER_TITLE = "Choose a render (mp3 or wav)"
AUDIO_PICKER_TYPES = ("wav", "mp3", "aiff", "flac", "m4a", "ogg")
AUDIO_FILE_FILTER = " ".join(f"*.{ext}" for ext in AUDIO_PICKER_TYPES)


class PickerError(Exception):
    """De mappenkiezer kon niet worden gebruikt."""


class PickerUnavailable(PickerError):
    """Er is geen grafische mappenkiezer op deze machine."""


class PickerBusy(PickerError):
    """Er staat al een mappenkiezer open."""


BUNDLE_AUDIO_LIMIT = 300

# Tijdens een scan polt de UI elke 0,8 s. De totalen hoeven niet per pol uit de
# database te komen; een paar seconden oud is onzichtbaar in de interface.
STATS_CACHE_TTL = 2.0
RECONNECT_TIMEOUT = 25


def path_readable(path: str) -> bool:
    """True als de map bestaat en we hem kunnen openen."""
    try:
        if not os.path.isdir(path):
            return False
        with os.scandir(path) as entries:
            next(entries, None)
        return True
    except OSError:
        return False


def mount_share(uri: str) -> tuple[bool, str | None]:
    """Koppel een netwerkshare opnieuw via gio en geef (gelukt, fout)."""
    gio = shutil.which("gio")
    if not gio:
        return False, "gio was not found; mount the share through your file manager."
    try:
        result = subprocess.run(
            [gio, "mount", uri],
            capture_output=True,
            text=True,
            timeout=RECONNECT_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return False, "connecting took too long; check the share and your credentials."
    except OSError as exc:
        return False, f"connecting failed: {exc.strerror or exc}"
    if result.returncode != 0:
        lines = (result.stderr or result.stdout or "").strip().splitlines()
        detail = lines[0] if lines else f"gio returned error code {result.returncode}"
        return False, detail
    return True, None


def bundle_audio_files(bundle: str) -> list[str]:
    """Audiobestanden in de Media-map van een Logic-bundel, op pad gesorteerd."""
    media = os.path.join(bundle, "Media")
    if not os.path.isdir(media):
        return []
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(media):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if os.path.splitext(name)[1].lower() in indexer.AUDIO_EXTS:
                found.append(os.path.join(dirpath, name))
        if len(found) >= BUNDLE_AUDIO_LIMIT:
            break
    found.sort()
    return found[:BUNDLE_AUDIO_LIMIT]


class LaunchError(Exception):
    """Het bestand of de map kon niet worden geopend."""


class LaunchUnavailable(LaunchError):
    """Er is geen programma op deze machine om bestanden te openen."""


def launch_path(path: str, folder: bool = False) -> None:
    """Open een project in FL Studio of toon het in de bestandsbeheerder."""
    if not os.path.isfile(path):
        raise LaunchError("the file is no longer on this disk")
    target = os.path.dirname(path) if folder else path
    if not target or not os.path.exists(target):
        raise LaunchError("the folder no longer exists")
    if sys.platform.startswith("win"):
        try:
            if folder:
                subprocess.Popen(
                    ["explorer", "/select,", os.path.normpath(path)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                os.startfile(path)  # type: ignore[attr-defined]
        except OSError as exc:
            raise LaunchError(f"opening failed: {exc}") from exc
        return
    if sys.platform == "darwin":
        command = ["open", target]
    elif shutil.which("xdg-open"):
        command = [shutil.which("xdg-open"), target]  # type: ignore[list-item]
    elif shutil.which("gio"):
        command = [shutil.which("gio"), "open", target]  # type: ignore[list-item]
    else:
        raise LaunchUnavailable("no program found to open files (xdg-open or gio)")
    try:
        subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        raise LaunchError(f"opening failed: {exc}") from exc


def applescript_literal(value: str) -> str:
    """Een Python-string als AppleScript-string, met de aanhalingstekens erbij."""
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def mac_folder_command(title: str, start: str) -> list[str]:
    """osascript-aanroep die de Verkenner-mappenkiezer van macOS opent."""
    script = f"POSIX path of (choose folder with prompt {applescript_literal(title)}"
    if start:
        script += f" default location (POSIX file {applescript_literal(start)})"
    return ["osascript", "-e", script + ")"]


def mac_file_command(title: str) -> list[str]:
    """osascript-aanroep die de bestandskiezer van macOS opent, op audio gefilterd."""
    types = ", ".join(applescript_literal(ext) for ext in AUDIO_PICKER_TYPES)
    script = (
        f"POSIX path of (choose file with prompt {applescript_literal(title)} "
        f"of type {{{types}}})"
    )
    return ["osascript", "-e", script]


def platform_picker() -> str | None:
    """Welke bureaubladkiezer deze machine heeft: mac, zenity, kdialog of niets.

    macOS gebruikt osascript (dezelfde Verkenner-dialoog als de Finder); Linux
    heeft zenity of kdialog nodig.
    """
    if sys.platform == "darwin" and shutil.which("osascript"):
        return "mac"
    if shutil.which("zenity"):
        return "zenity"
    if shutil.which("kdialog"):
        return "kdialog"
    return None


def pick_folder_dialog(title: str = PICKER_TITLE, start: str | None = None) -> str | None:
    """Open de mappenkiezer van het bureaublad; None als je annuleert."""
    start = os.path.expanduser(str(start or "").strip())
    if start:
        start = os.path.abspath(start)
    if start and not os.path.isdir(start):
        start = os.path.dirname(start)
    if start and not os.path.isdir(start):
        start = ""
    picker = platform_picker()
    if picker == "mac":
        command = mac_folder_command(title, start)
    elif picker == "zenity":
        command = ["zenity", "--file-selection", "--directory", f"--title={title}"]
        if start:
            command.append(f"--filename={start.rstrip(os.sep) or os.sep}{os.sep}")
    elif picker == "kdialog":
        command = [
            "kdialog",
            "--getexistingdirectory",
            start or os.path.expanduser("~"),
            "--title",
            title,
        ]
    else:
        raise PickerUnavailable(
            "no folder picker found (macOS Finder or Linux zenity/kdialog); "
            "type the path yourself"
        )
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        raise PickerError("the folder picker did not respond") from None
    except OSError as exc:
        raise PickerError(f"starting the folder picker failed: {exc}") from exc
    if result.returncode != 0:
        if picker == "mac":
            # Annuleren is bij osascript ook exitcode 1, maar met -128 erin; een
            # echte AppleScript-fout mag niet als annulering wegvallen.
            stderr = result.stderr or ""
            if "-128" in stderr:
                return None
            message = "\n".join(
                line for line in stderr.splitlines() if line.strip()
            ).strip()
            raise PickerError(message or f"folder picker stopped with code {result.returncode}")
        if result.returncode in (1, -2, -15, 130, 143):
            return None
        message = "\n".join(
            line for line in (result.stderr or "").splitlines()
            if line.strip() and not line.startswith(("(zenity:", "(kdialog:", "GLib-"))
        ).strip()
        raise PickerError(message or f"folder picker stopped with code {result.returncode}")
    path = result.stdout.strip()
    if not path:
        return None
    if not os.path.isdir(path):
        raise PickerError("the chosen path is not a folder")
    return os.path.realpath(path)


def picker_available() -> bool:
    return platform_picker() is not None


def pick_file_dialog(title: str = FILE_PICKER_TITLE) -> str | None:
    """Open een native bestandskiezer voor audio; None als je annuleert."""
    picker = platform_picker()
    if picker == "mac":
        command = mac_file_command(title)
    elif picker == "zenity":
        command = [
            "zenity", "--file-selection", f"--title={title}",
            f"--file-filter=Audio | {AUDIO_FILE_FILTER}",
        ]
    elif picker == "kdialog":
        command = [
            "kdialog", "--getopenfilename", os.path.expanduser("~"),
            f"Audio ({AUDIO_FILE_FILTER})", "--title", title,
        ]
    else:
        raise PickerUnavailable(
            "no file picker found (macOS Finder or Linux zenity/kdialog); "
            "type the path yourself"
        )
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        raise PickerError("the file picker did not respond") from None
    except OSError as exc:
        raise PickerError(f"starting the file picker failed: {exc}") from exc
    if result.returncode != 0:
        if picker == "mac":
            stderr = result.stderr or ""
            if "-128" in stderr:
                return None
            message = "\n".join(line for line in stderr.splitlines() if line.strip()).strip()
            raise PickerError(message or f"file picker stopped with code {result.returncode}")
        if result.returncode == 1:
            return None
        message = (result.stderr or "").strip()
        raise PickerError(message or f"file picker stopped with code {result.returncode}")
    path = result.stdout.strip()
    if not path:
        return None
    if not os.path.isfile(path):
        raise PickerError("the chosen path is not a file")
    return os.path.realpath(path)


# Sommige sample-packs stoppen een Ogg Vorbis-stroom in een RIFF/WAVE-wrapper
# (fmt-tag 0x674F). Browsers weigeren die wrapper maar spelen de Ogg-stroom
# erin wel, dus die leveren we zonder de RIFF-kop.
WAV_OGG_TAG = 0x674F
OGG_CRC_POLY = 0x04C11DB7
OGG_FALLBACK_SERIAL = 0x46504C50  # "FLP0"; FL schrijft serial 0, wat FFmpeg weigert.


def _ogg_crc_table() -> list[int]:
    table = []
    for index in range(256):
        value = index << 24
        for _ in range(8):
            value = ((value << 1) ^ OGG_CRC_POLY) & 0xFFFFFFFF if value & 0x80000000 else (value << 1) & 0xFFFFFFFF
        table.append(value)
    return table


OGG_CRC_TABLE = _ogg_crc_table()


def _ogg_crc(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ OGG_CRC_TABLE[((crc >> 24) & 0xFF) ^ byte]
    return crc


def _fix_ogg_serial(data: bytes) -> bytes:
    """Replace Ogg serial 0 (browsers reject it) and fix the page checksums."""
    if len(data) < 27 or int.from_bytes(data[14:18], "little") != 0:
        return data
    out = bytearray(data)
    pos = 0
    while pos + 27 <= len(out) and out[pos:pos + 4] == b"OggS":
        segments = out[pos + 26]
        total = 27 + segments + sum(out[pos + 27:pos + 27 + segments])
        if pos + total > len(out):
            break
        out[pos + 14:pos + 18] = OGG_FALLBACK_SERIAL.to_bytes(4, "little")
        out[pos + 22:pos + 26] = b"\x00\x00\x00\x00"
        crc = _ogg_crc(bytes(out[pos:pos + total]))
        out[pos + 22:pos + 26] = crc.to_bytes(4, "little")
        pos += total
    return bytes(out)


def _trim_ogg(data: bytes) -> bytes:
    """Cut an Ogg stream after its last complete page (drop trailing padding)."""
    pos = 0
    while pos + 27 <= len(data) and data[pos:pos + 4] == b"OggS":
        segments = data[pos + 26]
        table = data[pos + 27:pos + 27 + segments]
        if len(table) < segments:
            break
        total = 27 + segments + sum(table)
        if pos + total > len(data):
            break
        pos += total
    return data[:pos] if pos else data


def ogg_payload(path: str) -> bytes | None:
    """Return the Ogg stream inside a RIFF/WAVE wrapper, or None."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(64)
            if len(head) < 24 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
                return None
            if int.from_bytes(head[20:22], "little") != WAV_OGG_TAG:
                return None
            start = head.find(b"OggS")
            if start < 0:
                return None
            return _fix_ogg_serial(_trim_ogg(head[start:] + fh.read()))
    except OSError:
        return None


def is_loopback(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback


class App:
    def __init__(self, db_path: str, web_dir: str = WEB_DIR):
        self.db_path = db_path
        self.web_dir = web_dir
        self.scanner = ScanManager(db_path)
        self._stats_lock = threading.Lock()
        self._stats_cache: dict | None = None
        self._facets_cache: dict | None = None
        self._scan_running = False
        self.songs = player.SongCache()
        self.payloads = player.PayloadCache()
        self.sample_paths = player.SamplePaths()
        self._picker_lock = threading.Lock()
        self._cleanup_lock = threading.Lock()
        self._cleanup_state = {
            "running": False,
            "done": 0,
            "total": 0,
            "current": "",
            "items": [],
            "errors": [],
            "skipped": {"shared": 0, "outside": 0},
            "analyzed_at": None,
            "stale": False,
        }
        self.backup_job = backup.AutoBackup(db_path)
        indexer.init_db(db_path)
        self.load_cleanup()

    def session(self):
        return indexer.session(self.db_path)

    # -- API ---------------------------------------------------------------
    def _stats(self, conn, hide_autosaves: bool) -> tuple[dict, dict]:
        """Hergebruik de totalen een paar seconden; optellen kost tientallen ms.

        De UI polt elke 0,8 s zolang er gescand wordt, en elke keer opnieuw
        optellen over alle projecten is dan pure verspilling. Elke wijziging
        via de app (stem, favoriet, instellingen, scanstart) gooit de cache
        meteen leeg via ``invalidate_stats``, dus die loopt nooit achter.
        """
        hide = bool(hide_autosaves)
        now = time.monotonic()
        with self._stats_lock:
            cached = self._stats_cache
        if cached and cached["hide"] == hide and now - cached["at"] < STATS_CACHE_TTL:
            return cached["stats"], cached["audio"]
        stats = indexer.get_stats(conn, hide_autosaves)
        audio = indexer.audio_summary(conn)
        with self._stats_lock:
            self._stats_cache = {
                "hide": hide, "at": now, "stats": stats, "audio": audio,
            }
        return stats, audio

    def invalidate_stats(self) -> None:
        """Na een wijziging moeten de totalen én de facetten vers geteld worden."""
        with self._stats_lock:
            self._stats_cache = None
            self._facets_cache = None

    def state(self, params: dict | None = None) -> dict:
        hide_autosaves = _flag(params, "hide_autosaves")
        scan = self.scanner.status()
        # De laatste telling kan van vlak vóór het einde van de scan zijn; dan
        # hoort het eindresultaat niet uit die cache te komen.
        if self._scan_running and not scan["running"]:
            self.invalidate_stats()
        self._scan_running = bool(scan["running"])
        with self.session() as conn:
            settings = indexer.get_settings(conn)
            stats, audio = self._stats(conn, hide_autosaves)
        index_path = os.path.abspath(self.db_path)
        try:
            index_size = os.path.getsize(index_path)
        except OSError:
            index_size = 0
        return {
            "scan": scan,
            "stats": stats,
            "audio": audio,
            "roots": settings["roots"],
            "sample_roots": settings["sample_roots"],
            "mappings": settings["mappings"],
            "index_samples": settings["index_samples"],
            "scan_speed": settings["scan_speed"],
            "export_dir": settings["export_dir"],
            "onboarded": bool(settings.get("onboarded")),
            "native_picker": picker_available(),
            "index": {"path": index_path, "size": index_size},
        }

    def facets(self, params: dict | None = None) -> dict:
        with self.session() as conn:
            return self._facets(conn, _flag(params, "hide_autosaves"))

    def _facets(self, conn, hide_autosaves: bool) -> dict:
        """Hergebruik de facetten net als de totalen een paar seconden.

        De UI vraagt ze elke 0,8 s op zolang er gescand wordt, terwijl de
        categorie- en plugintellingen over alle projecten gaan. Elke wijziging
        via de app gooit de cache leeg via ``invalidate_stats``, en het einde
        van een scan doet dat ook, dus hij loopt nooit achter.
        """
        hide = bool(hide_autosaves)
        now = time.monotonic()
        with self._stats_lock:
            cached = self._facets_cache
        if cached and cached["hide"] == hide and now - cached["at"] < STATS_CACHE_TTL:
            return cached["facets"]
        facets = indexer.get_facets(conn, hide_autosaves)
        with self._stats_lock:
            self._facets_cache = {"hide": hide, "at": now, "facets": facets}
        return facets

    def projects(self, params: dict) -> dict:
        with self.session() as conn:
            return indexer.query_projects(conn, params)

    def duplicates(self, params: dict) -> dict:
        with self.session() as conn:
            return indexer.get_duplicate_groups(conn, params)

    def random_project(self, params: dict) -> dict | None:
        with self.session() as conn:
            return indexer.random_project(conn, params)

    def project(self, project_id: int) -> dict | None:
        with self.session() as conn:
            return indexer.get_project(conn, project_id)

    def open_project(self, project_id: int) -> dict | None:
        return indexer.increment_open(self.db_path, project_id)

    def link_render(self, project_id: int, payload: dict) -> dict | None:
        path = payload.get("path")
        if path is not None:
            path = str(path).strip() or None
        return indexer.set_render_link(self.db_path, project_id, path)

    def player_payload(self, project_id: int) -> dict | None:
        with self.session() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            project = dict(row)
            if project.get("kind", "flp") != "flp":
                raise player.PlayerError(
                    "This is a Logic project; the FLP player cannot read it. "
                    "Play the render next to the project."
                )
            if project["error"]:
                raise player.PlayerError(f"project has a read error: {project['error']}")
            return player.build_payload(conn, project, self.songs, self.payloads)

    def bundle_audio(self, project_id: int) -> dict | None:
        """De audiobestanden in een Logic-bundel, met een URL per bestand."""
        with self.session() as conn:
            row = conn.execute(
                "SELECT id, path, kind FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        if row is None or row["kind"] != "logic":
            return None
        files = bundle_audio_files(row["path"])
        return {
            "total": len(files),
            "files": [
                {
                    "name": os.path.relpath(path, row["path"]),
                    "url": f"/api/projects/{project_id}/bundle/{index}",
                }
                for index, path in enumerate(files)
            ],
        }

    def bundle_audio_path(self, project_id: int, index: int) -> str | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT id, path, kind FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        if row is None or row["kind"] != "logic":
            return None
        files = bundle_audio_files(row["path"])
        if not 0 <= index < len(files):
            return None
        bundle = os.path.realpath(row["path"])
        path = os.path.realpath(files[index])
        if os.path.commonpath([bundle, path]) != bundle:
            return None
        return path

    def sample(self, project_id: int, channel_iid: int) -> str | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT id, path, error, mtime, size FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if row is None:
                return None
            return self.sample_paths.get(conn, dict(row), self.songs).get(channel_iid)

    def favorite(self, project_id: int, payload: dict) -> dict | None:
        value = payload.get("value")
        if value is not None:
            value = bool(value)
        result = indexer.toggle_favorite(self.db_path, project_id, value)
        if result is None:
            return None
        return {"id": project_id, "favorite": result}

    def lists(self) -> dict:
        with self.session() as conn:
            return {"lists": indexer.list_lists(conn)}

    def create_list(self, payload: dict) -> dict:
        with self.session() as conn:
            result = indexer.create_list(conn, str(payload.get("name") or ""))
            project_id = payload.get("project_id")
            if project_id is not None:
                indexer.update_list_items(conn, result["id"], [project_id], "add")
            result["lists"] = indexer.list_lists(conn)
        self.invalidate_stats()
        return result

    def delete_list(self, list_id: int) -> bool:
        with self.session() as conn:
            deleted = indexer.delete_list(conn, list_id)
        self.invalidate_stats()
        return deleted

    def list_items(self, list_id: int, payload: dict) -> dict:
        raw = payload.get("project_ids")
        if raw is None:
            raw = [payload["project_id"]] if payload.get("project_id") is not None else []
        elif not isinstance(raw, list):
            raw = [raw]
        with self.session() as conn:
            result = indexer.update_list_items(
                conn, list_id, raw, str(payload.get("action") or "add")
            )
        self.invalidate_stats()
        return result

    def labels(self, params: dict | None = None) -> dict:
        with self.session() as conn:
            return indexer.list_labels(conn, _flag(params, "hide_autosaves"))

    def create_label(self, payload: dict) -> dict:
        with self.session() as conn:
            return indexer.create_label(conn, payload)

    def update_label(self, label_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            return indexer.update_label(conn, label_id, payload)

    def delete_label(self, label_id: int) -> bool:
        with self.session() as conn:
            return indexer.delete_label(conn, label_id)

    def contacts(self) -> dict:
        with self.session() as conn:
            return indexer.list_contacts(conn)

    def create_contact(self, payload: dict) -> dict:
        with self.session() as conn:
            return indexer.create_contact(conn, payload)

    def update_contact(self, contact_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            return indexer.update_contact(conn, contact_id, payload)

    def delete_contact(self, contact_id: int) -> bool:
        with self.session() as conn:
            return indexer.delete_contact(conn, contact_id)

    def contacts_vcard(self, contact_id: int | None = None) -> tuple[str, str] | None:
        """Eén kaart, of alle kaarten in één bestand voor je telefoon."""
        with self.session() as conn:
            data = indexer.list_contacts(conn)["contacts"]
        if contact_id is None:
            return indexer.vcards_text(data), "scanur-contacts.vcf"
        match = [contact for contact in data if contact["id"] == contact_id]
        if not match:
            return None
        stem = delivery.clean_name(match[0]["name"]) or f"contact-{contact_id}"
        return indexer.vcards_text(match), f"{stem}.vcf"

    def export_project(self, project_id: int, payload: dict) -> dict | None:
        """Zip dit project naar de vaste exportmap, klaar voor WeTransfer."""
        with self.session() as conn:
            project = indexer.get_project(conn, project_id)
            export_dir = indexer.get_settings(conn)["export_dir"]
        if project is None:
            return None
        if not export_dir:
            raise ValueError(
                "choose an export folder first (Settings → Export folder)"
            )
        result = delivery.build(project, payload.get("contents"), export_dir)
        return {"id": project_id, **result}

    def project_label(self, project_id: int, payload: dict) -> dict | None:
        label_id = payload.get("label_id")
        if label_id is not None:
            try:
                label_id = int(label_id)
            except (TypeError, ValueError):
                raise ValueError("invalid label") from None
        return indexer.set_project_label(self.db_path, project_id, label_id)

    def projects_label(self, payload: dict) -> dict:
        label_id = payload.get("label_id")
        if label_id is not None:
            try:
                label_id = int(label_id)
            except (TypeError, ValueError):
                raise ValueError("invalid label") from None
        updated = indexer.set_projects_label(self.db_path, payload.get("ids"), label_id)
        return {"updated": updated}

    def projects_favorite(self, payload: dict) -> dict:
        value = payload.get("value")
        updated = indexer.set_projects_favorite(
            self.db_path, payload.get("ids"), bool(value) if value is not None else True
        )
        return {"updated": updated}

    def launch_project(self, project_id: int, payload: dict) -> dict | None:
        target = str(payload.get("target") or "file")
        if target not in ("file", "folder"):
            raise ValueError("unknown target")
        with self.session() as conn:
            row = conn.execute("SELECT path FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        launch_path(row["path"], target == "folder")
        return {"id": project_id, "target": target}

    def folder_label(self, payload: dict) -> dict | None:
        path = str(payload.get("path") or "").strip()
        if not path:
            raise ValueError("a path is required")
        label_id = payload.get("label_id")
        if label_id is not None:
            try:
                label_id = int(label_id)
            except (TypeError, ValueError):
                raise ValueError("invalid label") from None
        updated = indexer.set_folder_label(self.db_path, path, label_id)
        if updated is None:
            return None
        return {"path": path, "updated": updated}

    def folders(self, params: dict) -> dict:
        with self.session() as conn:
            return indexer.get_project_folders(conn, params)

    def albums(self, params: dict) -> dict:
        with self.session() as conn:
            return indexer.query_albums(conn, params)

    # -- mode X: unused audio ----------------------------------------------
    def cleanup_page(self) -> dict:
        with self._cleanup_lock:
            state = dict(self._cleanup_state)
            state["items"] = list(state["items"])
            state["errors"] = list(state["errors"])
            state["skipped"] = dict(state["skipped"])
        trash = cleanup.list_trash(self.db_path)
        state["trash"] = trash
        state["trash_totals"] = cleanup.trash_totals(trash)
        state["summary"] = {
            "count": len(state["items"]),
            "bytes": sum(item["size"] for item in state["items"]),
            "projects": state["total"],
            "error_count": len(state["errors"]),
            "skipped": state["skipped"],
            "analyzed_at": state["analyzed_at"],
            "stale": state["stale"],
        }
        return state

    def load_cleanup(self) -> None:
        """Bring the stored analysis back after a restart.

        The list of unused audio lives in the index, so closing the app does not
        mean analysing everything again.
        """
        try:
            with self.session() as conn:
                saved = cleanup.load_analysis(conn)
        except sqlite3.Error:
            return
        with self._cleanup_lock:
            self._cleanup_state.update({
                "items": saved["items"],
                "errors": saved["errors"],
                "skipped": saved["skipped"],
                "analyzed_at": saved["analyzed_at"],
                "stale": saved["stale"],
                "done": saved["projects"],
                "total": saved["projects"],
            })

    def start_cleanup(self) -> bool:
        with self._cleanup_lock:
            if self._cleanup_state["running"]:
                return False
            self._cleanup_state.update({
                "running": True, "done": 0, "total": 0, "current": "",
                "stale": False,
            })
        threading.Thread(target=self._run_cleanup, daemon=True).start()
        return True

    def _run_cleanup(self) -> None:
        """Analyse in its own thread: reading .flp files must not block the UI.

        The result is written to the index as well, so the page keeps showing it
        after a restart.
        """
        def progress(done: int, total: int, name: str) -> None:
            with self._cleanup_lock:
                self._cleanup_state.update(done=done, total=total, current=name)

        error = None
        result = None
        try:
            with self.session() as conn:
                result = cleanup.find_unused(conn, progress=progress)
                cleanup.save_analysis(conn, result)
        except (sqlite3.Error, OSError) as exc:
            error = str(exc)
        with self._cleanup_lock:
            if result is not None:
                self._cleanup_state["items"] = result["items"]
                self._cleanup_state["errors"] = result["errors"]
                self._cleanup_state["skipped"] = result["skipped"]
                self._cleanup_state["analyzed_at"] = result["analyzed_at"]
                self._cleanup_state["done"] = result["projects"]
                self._cleanup_state["total"] = result["projects"]
            if error:
                self._cleanup_state["errors"] = [{"name": "", "error": error}]
            self._cleanup_state["running"] = False
            self._cleanup_state["current"] = ""

    def trash_audio(self, payload: dict) -> dict:
        """Move the selection, but only what is unused right now.

        The stored analysis is a snapshot; before a single file moves, the
        projects it came from are read again. A file that is on the timeline by
        now is refused, and files that are already gone are reported instead of
        being counted as moved.
        """
        raw_items = payload.get("items")
        if not isinstance(raw_items, list) or not raw_items:
            raise ValueError("pick at least one file")
        wanted = set()
        for raw in raw_items[:500]:
            if not isinstance(raw, dict):
                continue
            try:
                wanted.add((int(raw.get("project_id")), int(raw.get("channel")),
                            str(raw.get("path") or "")))
            except (TypeError, ValueError):
                continue
        if not wanted:
            raise ValueError("no valid selection")
        project_ids = {key[0] for key in wanted}
        with self.session() as conn:
            current = cleanup.find_unused(conn, project_ids=project_ids)
        still = {
            (item["project_id"], item["channel"], item["path"]): item
            for item in current["items"]
        }
        chosen = [still[key] for key in wanted if key in still]
        if not chosen:
            raise ValueError(
                "these files are used or moved in the meantime; run the analysis again"
            )
        manifest = cleanup.move_to_trash(self.db_path, chosen)
        failed = [entry for entry in manifest["items"] if entry.get("error")]
        moved_paths = {
            entry["original"] for entry in manifest["items"] if not entry.get("error")
        }
        if moved_paths:
            try:
                with self.session() as conn:
                    cleanup.drop_items(conn, moved_paths)
            except sqlite3.Error:
                pass
        with self._cleanup_lock:
            self._cleanup_state["items"] = [
                item for item in self._cleanup_state["items"]
                if item["path"] not in moved_paths
            ]
        trash = cleanup.list_trash(self.db_path)
        return {
            "moved": len(moved_paths),
            "batch": manifest["id"],
            "skipped": len(wanted) - len(chosen) + len(manifest.get("skipped") or []),
            "gone": manifest.get("skipped") or [],
            "failed": failed,
            "trash": trash,
            "trash_totals": cleanup.trash_totals(trash),
        }

    def restore_trash(self, payload: dict) -> dict:
        batch = str(payload.get("batch") or "")
        result = cleanup.restore(self.db_path, batch, payload.get("items"))
        # Restored files belong in the analysis again, so the stored result is
        # no longer to be trusted until the next round.
        if result["restored"]:
            try:
                with self.session() as conn:
                    cleanup.mark_stale(conn)
            except sqlite3.Error:
                pass
            with self._cleanup_lock:
                self._cleanup_state["stale"] = True
        trash = cleanup.list_trash(self.db_path)
        return {**result, "trash": trash, "trash_totals": cleanup.trash_totals(trash)}

    def purge_trash(self, payload: dict) -> dict:
        batch = str(payload.get("batch") or "")
        result = cleanup.purge(self.db_path, batch, payload.get("items"))
        trash = cleanup.list_trash(self.db_path)
        return {**result, "trash": trash, "trash_totals": cleanup.trash_totals(trash)}

    def empty_trash(self) -> dict:
        """Delete everything that is waiting in the trash."""
        result = cleanup.purge_all(self.db_path)
        trash = cleanup.list_trash(self.db_path)
        return {**result, "trash": trash, "trash_totals": cleanup.trash_totals(trash)}

    def trash_audio_path(self, batch: str, item_id: int) -> str | None:
        try:
            return cleanup.batch_audio_file(self.db_path, batch, item_id)
        except cleanup.CleanupError:
            return None

    def stop_scan(self) -> bool:
        """Breek de lopende scan af; wat al gevonden is blijft in de index."""
        return self.scanner.stop()

    def start_sizes(self) -> bool:
        return self.scanner.start("sizes")

    def start_audio(self) -> bool:
        return self.scanner.start("audio")

    def start_compact(self) -> bool:
        return self.scanner.start("compact")

    def start_queries(self) -> bool:
        return self.scanner.start("queries")

    def sounds(self) -> dict:
        with self.session() as conn:
            data = indexer.sound_queries_overview(conn)
        for term in data["terms"]:
            for item in term["items"]:
                item["url"] = f"/api/audio-files/{item['id']}"
        return data

    def sound_matches(self, params: dict) -> dict:
        term = str((params or {}).get("term") or "").strip()
        try:
            page = max(0, int((params or {}).get("page") or 0))
        except (TypeError, ValueError):
            page = 0
        with self.session() as conn:
            data = indexer.query_sound_matches(conn, term, page)
        for item in data["items"]:
            item["url"] = f"/api/audio-files/{item['id']}"
        return data

    def missing_samples(self, params: dict | None = None) -> dict:
        """Ontbrekende samples per bestandsnaam, voor het koppelvenster."""
        query = str((params or {}).get("q") or "")
        with self.session() as conn:
            data = indexer.missing_samples(conn, query)
        return data

    def link_sample(self, payload: dict) -> dict:
        """Wijs één ontbrekende samplenaam, of elke naam in een map, toe."""
        name = str(payload.get("name") or "").strip()
        folder = str(payload.get("folder") or "")
        with self.session() as conn:
            if name:
                result = indexer.link_sample_folder(conn, name, folder)
            else:
                result = indexer.link_sample_folder_all(conn, folder)
        self.invalidate_stats()
        return result

    def backups(self) -> dict:
        return {
            "folder": backup.backup_folder(self.db_path),
            "backups": backup.list_backups(self.db_path),
            "keep": self.backup_job.keep,
            "interval_hours": self.backup_job.interval_hours,
            "error": self.backup_job.last_error,
        }

    def backup_now(self) -> dict:
        result = self.backup_job.run_now()
        if result is None:
            raise ValueError(self.backup_job.last_error or "the index could not be copied")
        return {**result, "backups": backup.list_backups(self.db_path),
                "keep": self.backup_job.keep,
                "interval_hours": self.backup_job.interval_hours, "error": None}

    def export_backup(self) -> dict:
        with self.session() as conn:
            return indexer.export_backup(conn)

    def import_backup(self, payload: dict) -> dict:
        with self.session() as conn:
            result = indexer.import_backup(conn, payload)
            conn.commit()
        self.invalidate_stats()
        return result

    def audio_files(self, params: dict | None = None) -> dict:
        with self.session() as conn:
            data = indexer.query_audio(conn, params or {})
        for item in data["items"]:
            item["url"] = f"/api/audio-files/{item['id']}"
        return data

    def audio_file_path(self, audio_id: int) -> str | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT path FROM audio_files WHERE id = ?", (audio_id,)
            ).fetchone()
        if row is None or not os.path.isfile(row["path"]):
            return None
        return row["path"]

    def settings(self) -> dict:
        with self.session() as conn:
            return indexer.get_settings(conn)

    def save_settings(self, payload: dict) -> dict:
        with self.session() as conn:
            return indexer.save_settings(conn, payload)

    def check_access(self, payload: dict) -> dict:
        """Controleer of de gekozen schijven leesbaar zijn voordat er wordt gescand."""
        paths = payload.get("paths")
        if not isinstance(paths, list):
            raise ValueError("paths must be a list of paths")
        results = []
        for raw in paths[:20]:
            raw = str(raw or "").strip()
            if not raw:
                continue
            path = os.path.abspath(os.path.expanduser(raw))
            item = {"path": path, "readable": False, "error": None}
            if not os.path.exists(path):
                item["error"] = "This disk or folder does not exist (any more)."
            elif not os.path.isdir(path):
                item["error"] = "This is not a folder."
            elif not os.access(path, os.R_OK | os.X_OK):
                item["error"] = "No read permission on this disk or folder."
            else:
                try:
                    with os.scandir(path) as entries:
                        next(entries, None)
                    item["readable"] = True
                except PermissionError:
                    item["error"] = "No read permission on this disk or folder."
                except OSError as exc:
                    item["error"] = f"Disk or folder could not be read: {exc.strerror or exc}"
            results.append(item)
        return {
            "ok": all(item["readable"] for item in results),
            "paths": results,
        }

    def access_report(self, payload: dict | None = None) -> dict:
        """Wat de app nodig heeft en of hij er ook bij kan.

        De UI stuurt de waarden uit het formulier mee, zodat de stand klopt
        terwijl je nog niets hebt opgeslagen. Zonder waarden gelden de bewaarde
        instellingen.
        """
        payload = payload or {}
        with self.session() as conn:
            saved = indexer.get_settings(conn)
        return access.report(
            roots=payload.get("roots", saved["roots"]),
            sample_roots=payload.get("sample_roots", saved["sample_roots"]),
            export_dir=payload.get("export_dir", saved["export_dir"]),
        )

    def open_access_settings(self, payload: dict | None = None) -> dict:
        """Open het systeempaneel waar een geweigerde map alsnog toegestaan wordt."""
        item = str((payload or {}).get("item") or "")
        return {"opened": access.open_pane(item), "item": item}

    def ask_system_folders(self) -> dict:
        """Laat macOS vragen om de standaardmappen, zodat de app in de lijst komt."""
        return access.ask_system_folders()

    def reconnect(self) -> dict:
        """Koppel niet-gemounte roots opnieuw en meld wat er nu bereikbaar is."""
        with self.session() as conn:
            roots = indexer.get_settings(conn)["roots"]
        results = []
        for root in roots:
            item = {
                "path": root,
                "mounted": path_readable(root),
                "attempted": False,
                "uri": None,
                "error": None,
            }
            if not item["mounted"]:
                uri = places.gvfs_mount_uri(root)
                if uri is None:
                    item["error"] = (
                        "This disk cannot be mounted automatically. "
                        "Mount it in your file manager and try again."
                    )
                else:
                    item["uri"] = uri
                    item["attempted"] = True
                    mounted, error = mount_share(uri)
                    if mounted:
                        deadline = time.time() + 5
                        while time.time() < deadline and not path_readable(root):
                            time.sleep(0.2)
                        item["mounted"] = path_readable(root)
                        if not item["mounted"]:
                            item["error"] = (
                                "The share is mounted, but this path cannot be reached. "
                                "Check whether the folder still exists."
                            )
                    else:
                        item["error"] = error
            results.append(item)
        return {"ok": all(item["mounted"] for item in results), "paths": results}

    def pick_folder(self, start: str | None = None) -> str | None:
        if not self._picker_lock.acquire(blocking=False):
            raise PickerBusy("a folder picker is already open")
        try:
            return pick_folder_dialog(start=start)
        finally:
            self._picker_lock.release()

    def pick_audio_file(self) -> str | None:
        if not self._picker_lock.acquire(blocking=False):
            raise PickerBusy("a file picker is already open")
        try:
            return pick_file_dialog()
        finally:
            self._picker_lock.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "FLPScanner/1.0"
    protocol_version = "HTTP/1.1"

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    # -- helpers -----------------------------------------------------------
    def log_message(self, fmt: str, *args) -> None:
        # In een vensterloos pakket is sys.stderr leeg; dan valt er niets te
        # schrijven en mag een verzoek daar niet op stuklopen.
        stream = sys.stderr
        if stream is None or not self.path.startswith("/api/"):
            return
        stream.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send_json(self, data, status: int = 200, extra_headers: dict | None = None) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._send_json({"error": message}, status=status)

    def _send_vcard(self, text: str, filename: str) -> None:
        """Een .vcf als download, zodat de telefoon hem als kaart herkent."""
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/vcard; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host") or ""
        return urlparse(origin).netloc.lower() == host.lower()

    def _pick_folder(self, payload: dict | None = None) -> None:
        if not is_loopback(self.client_address[0]):
            return self._error(403, "the folder picker only works on this machine")
        if not self._same_origin():
            return self._error(403, "request from another site refused")
        try:
            start = str((payload or {}).get("path") or "").strip() or None
            path = self.app.pick_folder(start=start)
        except PickerBusy as exc:
            return self._error(409, str(exc))
        except PickerUnavailable as exc:
            return self._error(501, str(exc))
        except PickerError as exc:
            return self._error(500, str(exc))
        return self._send_json({"path": path})

    def _pick_audio(self) -> None:
        if not is_loopback(self.client_address[0]):
            return self._error(403, "the file picker only works on this machine")
        if not self._same_origin():
            return self._error(403, "request from another site refused")
        try:
            path = self.app.pick_audio_file()
        except PickerBusy as exc:
            return self._error(409, str(exc))
        except PickerUnavailable as exc:
            return self._error(501, str(exc))
        except PickerError as exc:
            return self._error(500, str(exc))
        return self._send_json({"path": path})

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ValueError("invalid Content-Length")
        if length > 1_000_000:
            raise ValueError("request too large")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("invalid JSON")
        if not isinstance(data, dict):
            raise ValueError("JSON object expected")
        return data

    def _segments(self) -> list[str]:
        path = unquote(urlparse(self.path).path)
        return [part for part in path.split("/") if part]

    def _internal_error(self, exc: BaseException) -> None:
        """Onverwachte fout: meld hem in plaats van de verbinding dicht te gooien.

        Zonder dit vangnet sluit een fout die niet in de lijsten hieronder staat
        de socket zonder antwoord. De browser ziet dan een netwerkfout en de UI
        zegt “geen verbinding”, terwijl de app gewoon draait — en de echte fout
        is nergens terug te vinden. Liever een 500 met de naam van de fout.
        """
        traceback.print_exc()
        try:
            self._error(500, f"internal error: {type(exc).__name__}: {exc}")
        except Exception:
            # Er kan al een antwoord onderweg zijn; dan is er niets meer te redden.
            pass

    def do_HEAD(self) -> None:
        self.do_GET()

    # -- GET ---------------------------------------------------------------
    def do_GET(self) -> None:
        parts = self._segments()
        query = parse_qs(urlparse(self.path).query)
        params = {key: values[-1] for key, values in query.items()}
        try:
            if parts[:1] == ["api"]:
                if parts == ["api", "state"]:
                    return self._send_json(self.app.state(params))
                if parts == ["api", "facets"]:
                    return self._send_json(self.app.facets(params))
                if parts == ["api", "projects"]:
                    return self._send_json(self.app.projects(params))
                if parts == ["api", "duplicates"]:
                    return self._send_json(self.app.duplicates(params))
                if parts == ["api", "random"]:
                    project = self.app.random_project(params)
                    return self._send_json({"project": project})
                if parts == ["api", "labels"]:
                    return self._send_json(self.app.labels(params))
                if parts == ["api", "contacts"]:
                    return self._send_json(self.app.contacts())
                if parts == ["api", "contacts", "vcf"]:
                    card = self.app.contacts_vcard()
                    return self._send_vcard(*card)
                if (len(parts) == 4 and parts[1] == "contacts" and parts[2].isdigit()
                        and parts[3] == "vcf"):
                    card = self.app.contacts_vcard(int(parts[2]))
                    if card is None:
                        return self._error(404, "contact not found")
                    return self._send_vcard(*card)
                if parts == ["api", "folders"]:
                    return self._send_json(self.app.folders(params))
                if parts == ["api", "albums"]:
                    return self._send_json(self.app.albums(params))
                if parts == ["api", "audio-files"]:
                    return self._send_json(self.app.audio_files(params))
                if len(parts) == 3 and parts[1] == "audio-files" and parts[2].isdigit():
                    path = self.app.audio_file_path(int(parts[2]))
                    if not path:
                        return self._error(404, "audio file not found")
                    return self._serve_file(path, "audio file not found")
                if len(parts) == 3 and parts[1] == "projects" and parts[2].isdigit():
                    project = self.app.project(int(parts[2]))
                    if project is None:
                        return self._error(404, "project not found")
                    return self._send_json(project)
                if len(parts) == 3 and parts[1] == "audio" and parts[2].isdigit():
                    return self._serve_audio(int(parts[2]))
                if len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit() and parts[3] == "player":
                    payload = self.app.player_payload(int(parts[2]))
                    if payload is None:
                        return self._error(404, "project not found")
                    return self._send_json(payload)
                if (len(parts) == 5 and parts[1] == "projects" and parts[2].isdigit()
                        and parts[3] == "sample" and parts[4].isdigit()):
                    return self._serve_sample(int(parts[2]), int(parts[4]))
                if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                        and parts[3] == "bundle"):
                    payload = self.app.bundle_audio(int(parts[2]))
                    if payload is None:
                        return self._error(404, "not a Logic project")
                    return self._send_json(payload)
                if (len(parts) == 5 and parts[1] == "projects" and parts[2].isdigit()
                        and parts[3] == "bundle" and parts[4].isdigit()):
                    path = self.app.bundle_audio_path(int(parts[2]), int(parts[4]))
                    if not path:
                        return self._error(404, "audio file not found")
                    return self._serve_file(path, "audio file not found")
                if parts == ["api", "sounds"]:
                    return self._send_json(self.app.sounds())
                if parts == ["api", "samples", "missing"]:
                    return self._send_json(self.app.missing_samples(params))
                if parts == ["api", "lists"]:
                    return self._send_json(self.app.lists())
                if parts == ["api", "backups"]:
                    return self._send_json(self.app.backups())
                if parts == ["api", "cleanup"]:
                    return self._send_json(self.app.cleanup_page())
                if len(parts) == 4 and parts[1] == "trash" and parts[3].isdigit():
                    path = self.app.trash_audio_path(parts[2], int(parts[3]))
                    if not path:
                        return self._error(404, "file is no longer in the trash")
                    return self._serve_file(path, "file is no longer in the trash")
                if parts == ["api", "sounds", "matches"]:
                    return self._send_json(self.app.sound_matches(params))
                if parts == ["api", "backup"]:
                    filename = time.strftime("scanur-backup-%Y-%m-%d.json")
                    return self._send_json(
                        self.app.export_backup(),
                        extra_headers={
                            "Content-Disposition": f'attachment; filename="{filename}"'
                        },
                    )
                if parts == ["api", "settings"]:
                    return self._send_json(self.app.settings())
                if parts == ["api", "access"]:
                    return self._send_json(self.app.access_report())
                if parts == ["api", "browse"]:
                    try:
                        return self._send_json(places.browse(params.get("path", "")))
                    except ValueError as exc:
                        return self._error(400, str(exc))
                return self._error(404, "unknown API path")
            if parts == ["favicon.ico"]:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            return self._serve_static(parts)
        except player.PlayerError as exc:
            return self._error(422, str(exc))
        except (sqlite3.Error, OSError) as exc:
            return self._error(500, str(exc))
        except Exception as exc:  # laatste vangnet, zie _internal_error
            return self._internal_error(exc)

    # -- POST / PUT --------------------------------------------------------
    def do_POST(self) -> None:
        parts = self._segments()
        self.app.invalidate_stats()
        try:
            payload = self._read_json()
        except ValueError as exc:
            return self._error(400, str(exc))
        try:
            if parts == ["api", "scan"]:
                started = self.app.scanner.start()
                return self._send_json({"started": started, "scan": self.app.scanner.status()}, 202)
            if parts == ["api", "cleanup", "scan"]:
                if not self.app.start_cleanup():
                    return self._error(409, "the analysis is already running")
                return self._send_json({"started": True}, 202)
            if parts == ["api", "samples", "link"]:
                return self._send_json(self.app.link_sample(payload))
            if parts == ["api", "lists"]:
                return self._send_json(self.app.create_list(payload))
            if (len(parts) == 4 and parts[1] == "lists" and parts[2].isdigit()
                    and parts[3] == "items"):
                return self._send_json(self.app.list_items(int(parts[2]), payload))
            if parts == ["api", "backups"]:
                return self._send_json(self.app.backup_now())
            if parts == ["api", "cleanup", "trash"]:
                return self._send_json(self.app.trash_audio(payload))
            if parts == ["api", "cleanup", "restore"]:
                return self._send_json(self.app.restore_trash(payload))
            if parts == ["api", "cleanup", "purge"]:
                return self._send_json(self.app.purge_trash(payload))
            if parts == ["api", "cleanup", "empty"]:
                return self._send_json(self.app.empty_trash())
            if parts == ["api", "scan", "stop"]:
                stopping = self.app.stop_scan()
                return self._send_json(
                    {"stopping": stopping, "scan": self.app.scanner.status()},
                    202 if stopping else 409,
                )
            if parts == ["api", "projects", "label"]:
                return self._send_json(self.app.projects_label(payload))
            if parts == ["api", "projects", "favorite"]:
                return self._send_json(self.app.projects_favorite(payload))
            if len(parts) == 4 and parts[1] == "projects" and parts[3] == "render" and parts[2].isdigit():
                result = self.app.link_render(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if len(parts) == 4 and parts[1] == "projects" and parts[3] == "favorite" and parts[2].isdigit():
                result = self.app.favorite(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if len(parts) == 4 and parts[1] == "projects" and parts[3] == "label" and parts[2].isdigit():
                result = self.app.project_label(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if len(parts) == 4 and parts[1] == "projects" and parts[3] == "open" and parts[2].isdigit():
                project = self.app.open_project(int(parts[2]))
                if project is None:
                    return self._error(404, "project not found")
                return self._send_json(project)
            if len(parts) == 4 and parts[1] == "projects" and parts[3] == "launch" and parts[2].isdigit():
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "opening only works on this machine")
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                try:
                    result = self.app.launch_project(int(parts[2]), payload)
                except LaunchUnavailable as exc:
                    return self._error(501, str(exc))
                except LaunchError as exc:
                    return self._error(409, str(exc))
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if (len(parts) == 4 and parts[1] == "projects" and parts[3] == "export"
                    and parts[2].isdigit()):
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                result = self.app.export_project(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if parts == ["api", "labels"]:
                return self._send_json(self.app.create_label(payload), 201)
            if parts == ["api", "contacts"]:
                return self._send_json(self.app.create_contact(payload), 201)
            if parts == ["api", "folders", "label"]:
                result = self.app.folder_label(payload)
                if result is None:
                    return self._error(404, "no projects in this folder")
                return self._send_json(result)
            if parts == ["api", "folders", "sizes"]:
                started = self.app.start_sizes()
                if not started:
                    return self._error(409, "a scan is already running")
                return self._send_json({"started": True, "scan": self.app.scanner.status()}, 202)
            if parts == ["api", "audio", "scan"]:
                started = self.app.start_audio()
                if not started:
                    return self._error(409, "a scan is already running")
                return self._send_json({"started": True, "scan": self.app.scanner.status()}, 202)
            if parts == ["api", "sounds", "scan"]:
                started = self.app.start_queries()
                if not started:
                    return self._error(409, "a scan is already running")
                return self._send_json({"started": True, "scan": self.app.scanner.status()}, 202)
            if parts == ["api", "index", "compact"]:
                started = self.app.start_compact()
                if not started:
                    return self._error(409, "a scan is already running")
                return self._send_json({"started": True, "scan": self.app.scanner.status()}, 202)
            if parts == ["api", "backup"]:
                return self._send_json(self.app.import_backup(payload))
            if parts == ["api", "access"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "checking access only works on this machine")
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                return self._send_json(self.app.check_access(payload))
            if parts == ["api", "reconnect"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "reconnecting only works on this machine")
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                return self._send_json(self.app.reconnect())
            if parts == ["api", "access", "report"]:
                return self._send_json(self.app.access_report(payload))
            if parts == ["api", "access", "ask-macos"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "asking for folder access only works on this machine")
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                return self._send_json(self.app.ask_system_folders())
            if parts == ["api", "access", "open-settings"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "opening system settings only works on this machine")
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                try:
                    return self._send_json(self.app.open_access_settings(payload))
                except LookupError as exc:
                    return self._error(400, str(exc))
            if parts == ["api", "pick-folder"]:
                return self._pick_folder(payload)
            if parts == ["api", "pick-file"]:
                return self._pick_audio()
            return self._error(404, "unknown API path")
        except ValueError as exc:
            return self._error(400, str(exc))
        except (sqlite3.Error, OSError) as exc:
            return self._error(500, str(exc))

    def do_PATCH(self) -> None:
        parts = self._segments()
        self.app.invalidate_stats()
        known = len(parts) == 3 and parts[2].isdigit() and parts[1] in ("labels", "contacts")
        if not known:
            return self._error(404, "unknown API path")
        try:
            payload = self._read_json()
        except ValueError as exc:
            return self._error(400, str(exc))
        try:
            if parts[1] == "contacts":
                result = self.app.update_contact(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "contact not found")
                return self._send_json(result)
            result = self.app.update_label(int(parts[2]), payload)
            if result is None:
                return self._error(404, "label not found")
            return self._send_json(result)
        except ValueError as exc:
            return self._error(400, str(exc))
        except (sqlite3.Error, OSError) as exc:
            return self._error(500, str(exc))
        except Exception as exc:  # laatste vangnet, zie _internal_error
            return self._internal_error(exc)

    def do_DELETE(self) -> None:
        parts = self._segments()
        self.app.invalidate_stats()
        if not (len(parts) == 3 and parts[1] in ("labels", "lists", "contacts") and parts[2].isdigit()):
            return self._error(404, "unknown API path")
        try:
            if parts[1] == "lists":
                if not self.app.delete_list(int(parts[2])):
                    return self._error(404, "list not found")
                return self._send_json({"deleted": True})
            if parts[1] == "contacts":
                if not self.app.delete_contact(int(parts[2])):
                    return self._error(404, "contact not found")
                return self._send_json({"deleted": True})
            if not self.app.delete_label(int(parts[2])):
                return self._error(404, "label not found")
            return self._send_json({"deleted": True})
        except ValueError as exc:
            return self._error(400, str(exc))
        except (sqlite3.Error, OSError) as exc:
            return self._error(500, str(exc))
        except Exception as exc:  # laatste vangnet, zie _internal_error
            return self._internal_error(exc)

    def do_PUT(self) -> None:
        self.app.invalidate_stats()
        if self._segments() != ["api", "settings"]:
            return self._error(404, "unknown API path")
        try:
            payload = self._read_json()
            return self._send_json(self.app.save_settings(payload))
        except ValueError as exc:
            return self._error(400, str(exc))
        except (sqlite3.Error, OSError) as exc:
            return self._error(500, str(exc))
        except Exception as exc:  # laatste vangnet, zie _internal_error
            return self._internal_error(exc)

    # -- static files ------------------------------------------------------
    def _serve_static(self, parts: list[str]) -> None:
        relative = os.path.join(*parts) if parts else "index.html"
        base = os.path.realpath(self.app.web_dir)
        target = os.path.realpath(os.path.join(base, relative))
        if not (target == base or target.startswith(base + os.sep)) or not os.path.isfile(target):
            return self._error(404, "not found")
        content_type = mimetypes.guess_type(target)[0] or "application/octet-stream"
        try:
            with open(target, "rb") as fh:
                body = fh.read()
        except OSError as exc:
            return self._error(500, str(exc))
        self.send_response(200)
        self.send_header("Content-Type", content_type + ("; charset=utf-8" if content_type.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # -- audio with HTTP range support ------------------------------------
    def _serve_audio(self, project_id: int) -> None:
        with self.app.session() as conn:
            row = conn.execute(
                "SELECT COALESCE(linked_render, preview) AS preview, name FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
        if row is None or not row["preview"]:
            return self._error(404, "no preview for this project")
        return self._serve_file(row["preview"], "no preview for this project")

    def _serve_sample(self, project_id: int, channel_iid: int) -> None:
        path = self.app.sample(project_id, channel_iid)
        if not path:
            return self._error(404, "no sample for this channel")
        return self._serve_file(path, "sample file not found")

    def _serve_file(self, path: str, missing_message: str) -> None:
        # Eén keer openen en de kop uit diezelfde handle lezen: over een
        # netwerkshare scheelt dat een stat en een extra open per sample, wat
        # bij tientallen samples seconden is.
        try:
            source = open(path, "rb")
        except OSError:
            return self._error(404, missing_message)
        with source:
            body = None
            try:
                head = source.read(64)
                if (len(head) >= 24 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"
                        and int.from_bytes(head[20:22], "little") == WAV_OGG_TAG):
                    ogg_start = head.find(b"OggS")
                    if ogg_start >= 0:
                        body = _fix_ogg_serial(_trim_ogg(head[ogg_start:] + source.read()))
            except OSError:
                body = None
            if body is not None:
                size = len(body)
            else:
                try:
                    size = os.fstat(source.fileno()).st_size
                except OSError:
                    return self._error(404, missing_message)
            if size <= 0:
                return self._error(404, "audio file is empty")
            self._send_audio(source, body, size, path, missing_message)

    def _send_audio(self, source, body: bytes | None, size: int, path: str,
                    missing_message: str) -> None:
        content_type = "audio/ogg" if body is not None else (
            mimetypes.guess_type(path)[0] or "application/octet-stream"
        )
        start, end = 0, size - 1
        status = 200
        range_header = self.headers.get("Range")
        if range_header and range_header.startswith("bytes="):
            spec = range_header[len("bytes="):].split(",")[0].strip()
            try:
                first, _, last = spec.partition("-")
                if first:
                    start = int(first)
                    end = int(last) if last else size - 1
                elif last:
                    start = max(0, size - int(last))
                else:
                    raise ValueError
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                end = min(end, size - 1)
                status = 206
            except ValueError:
                start, end, status = 0, size - 1, 200

        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "private, max-age=300")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command == "HEAD":
            return
        if body is not None:
            try:
                self.wfile.write(body[start:end + 1])
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        try:
            source.seek(start)
            remaining = length
            while remaining > 0:
                chunk = source.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass


class ScannerServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, app: App):
        self.app = app
        super().__init__(address, handler)


def create_server(host: str, port: int, db_path: str, web_dir: str = WEB_DIR) -> ScannerServer:
    app = App(db_path, web_dir)
    return ScannerServer((host, port), Handler, app)


def candidate_ports(port: int, span: int = 10) -> list[int]:
    """De gevraagde poort en de eerstvolgende nummers erbij.

    Een pakket dat na een dubbelklik niets doet omdat de poort bezet is, is niet
    te begrijpen; daarom wijkt het uit naar het volgende nummer. Elke poort die
    het probeert wordt gemeld, zodat je nooit voor een verrassing staat.
    """
    if not 1 <= port <= 65535:
        return [port]
    return [port + step for step in range(span) if port + step <= 65535]


def existing_instance(host: str, port: int, db_path: str, timeout: float = 1.5) -> bool:
    """Draait deze app al op dit adres met dezelfde index?

    Twee keer op het pakket klikken mag geen tweede server naast de eerste
    zetten: die twee zouden dezelfde index openen, en de instellingen van de UI
    horen bij het adres, dus de tweede zou met een lege interface beginnen. In
    plaats daarvan gaat de browser naar het exemplaar dat er al is.

    Draait er wel deze app maar met een andere index — bijvoorbeeld de versie uit
    de map naast het pakket — dan is dat een ander exemplaar. Wijzen naar de
    verkeerde index is dan verkeerd en een tweede server op dezelfde poort kan
    niet, dus dan is het antwoord nee en wijkt dit exemplaar uit naar de volgende
    poort.
    """
    request = urllib.request.Request(f"http://{host}:{port}/api/state")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if getattr(response, "status", 200) != 200:
                return False
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(payload, dict) or "scan" not in payload:
        return False
    index = payload.get("index")
    if not isinstance(index, dict):
        return False
    mine = os.path.normpath(os.path.abspath(db_path))
    theirs = os.path.normpath(str(index.get("path") or ""))
    return bool(theirs) and theirs == mine


class InstanceRunning(Exception):
    """Er draait al een exemplaar van deze app voor dezelfde index."""

    def __init__(self, url: str):
        super().__init__(url)
        self.url = url


def open_server(host: str, port: int, db_path: str, span: int = 10) -> ScannerServer:
    """Open de server op de eerste poort die vrij is.

    Draait er al een exemplaar voor dezelfde index, dan komt er een
    :class:`InstanceRunning` uit met het adres ervan; de aanroeper hoeft dan nog
    alleen de browser daarheen te sturen. Is de poort door iets anders bezet, dan
    schuift een pakket door naar het volgende nummer en meldt dat; buiten een
    pakket blijft de fout staan, want dan wil je hem juist zien.
    """
    ports = candidate_ports(port, span)
    for index, candidate in enumerate(ports):
        if existing_instance(host, candidate, db_path):
            raise InstanceRunning(f"http://{host}:{candidate}/")
        try:
            return create_server(host, candidate, db_path)
        except OSError:
            if not resources.is_frozen():
                raise
            if index + 1 < len(ports):
                # Meteen zichtbaar: het programma draait hierna door en dan zou de
                # regel in de buffer van een pijp of logbestand blijven staan.
                print(f"Port {candidate} is taken, trying {ports[index + 1]}", flush=True)
    raise OSError(errno.EADDRINUSE, f"no free port between {ports[0]} and {ports[-1]}")


LOG_LIMIT = 2 * 2**20


def log_file() -> str:
    """Waar een pakket zijn uitvoer bewaart."""
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Logs")
    elif sys.platform == "win32":
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "flp-scanner")
    else:
        base = os.path.join(
            os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"),
            "flp-scanner",
        )
    return os.path.join(base, "FLP Scanner.log")


def keep_output(path: str | None = None) -> str | None:
    """Laat een pakket zijn uitvoer naar een logbestand schrijven.

    Een app die je met een dubbelklik start heeft geen terminal, dus alles wat
    Python naar stdout en stderr schrijft verdwijnt. Bij een fout is dat precies
    de informatie die je nodig hebt — een lege verbinding zonder uitleg is dan
    het gevolg. Alleen in een pakket, zodat een ontwikkelaar gewoon in de
    terminal blijft kijken.
    """
    if not getattr(sys, "frozen", False):
        return None
    target = path or log_file()
    try:
        folder = os.path.dirname(target)
        if folder:
            os.makedirs(folder, exist_ok=True)
        if os.path.exists(target) and os.path.getsize(target) > LOG_LIMIT:
            os.replace(target, target + ".old")
        handle = open(target, "a", buffering=1, encoding="utf-8", errors="replace")
    except OSError:
        return None
    os.dup2(handle.fileno(), 1)
    os.dup2(handle.fileno(), 2)
    # Een venster-app op Windows start zonder console: dan is sys.stdout leeg en
    # zou elke print() op None stuklopen. De file descriptors hierboven zijn wel
    # omgeleid, dus hang daar nieuwe tekststromen aan vast.
    for number, name in ((1, "stdout"), (2, "stderr")):
        stream = getattr(sys, name)
        if stream is None:
            try:
                setattr(sys, name, open(number, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False))
            except OSError:
                pass
        else:
            # Zonder console buffert Python in blokken, en dan staat juist de
            # regel die een fout uitlegt pas in het log als het programma al
            # gestopt is. Regel voor regel schrijven maakt het log bruikbaar.
            try:
                stream.reconfigure(line_buffering=True)
            except (AttributeError, ValueError, OSError):
                pass
    print(f"--- FLP Scanner started {time.strftime('%Y-%m-%d %H:%M:%S')} ---", flush=True)
    return target


def browser_wanted(open_flag: bool, no_open_flag: bool) -> bool:
    """Hoort deze start de browser te openen?

    Alleen als iemand erom vraagt. Een pakket opent zijn eigen venster; komt dat
    niet op gang, dan meldt de app dat met een rapport in plaats van terug te
    vallen op een tab — een app die zich als website gedraagt is niet wat je
    installeert. ``--no-open`` wint van ``--open``.
    """
    if no_open_flag:
        return False
    return bool(open_flag)


def window_wanted(window_flag: bool, no_window_flag: bool) -> bool:
    """Hoort deze start een eigen venster te openen?

    Een pakket wordt met een dubbelklik gestart en hoort dan als app te voelen,
    niet als een tab. Uit de map blijft dat aan ``--window`` hangen, zodat de
    ontwikkelaar gewoon in de browser kan blijven werken. ``--no-window`` wint
    van allebei, net als ``--no-open`` bij de browser.
    """
    if no_window_flag:
        return False
    return bool(window_flag) or resources.is_frozen()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FLP Scanner - index and search your FL Studio projects.")
    parser.add_argument("--host", default="127.0.0.1", help="bindadres (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="poort (default 8765)")
    parser.add_argument("--db", default=indexer.default_db_path(), help="path to the SQLite index")
    parser.add_argument("--open", action="store_true", help="open the browser automatically")
    parser.add_argument("--no-open", action="store_true", help="never open the browser")
    parser.add_argument("--window", action="store_true", help="open a window of its own instead of a browser tab")
    parser.add_argument("--no-window", action="store_true", help="never open a window of its own")
    args = parser.parse_args(argv)

    # Eerst de uitvoer veiligstellen: als er verderop iets misgaat, staat de
    # oorzaak in het logbestand in plaats van nergens.
    keep_output()

    # Een pakket opent een eigen venster; --open is een bewuste keuze voor de
    # browser en wint daarvan, ook in een pakket.
    wants_window = window_wanted(args.window, args.no_window) and not args.open
    if wants_window:
        why = window.problem()
        if why:
            why = offer_webview2(why)
        if why:
            if resources.is_frozen():
                # Een app hoort een app te zijn: geen stille terugval op een tab.
                report_window_failure(why)
                return 1
            print(f"No app window: {why}. Falling back to the browser.", flush=True)
            wants_window = False
    wants_browser = browser_wanted(args.open, args.no_open)

    try:
        server = open_server(args.host, args.port, args.db)
    except InstanceRunning as running:
        print(f"FLP Scanner already runs on {running.url}", flush=True)
        if wants_window:
            if show_window(running.url):
                return 0
            if resources.is_frozen():
                report_window_failure(
                    "the window for the running instance did not open", window_error()
                )
                return 1
        if wants_browser:
            open_in_browser(running.url)
        return 0
    except OSError as exc:
        print(f"Could not start the server: {exc}", file=sys.stderr)
        return 1

    server.app.backup_job.start()
    host, port = server.server_address[:2]
    url = f"http://{host}:{port}/"
    print(f"FLP Scanner is running on {url}")
    print(f"Index: {args.db}")

    if wants_window:
        # Het venster vraagt de hoofdthread (macOS-eis), dus de server draait
        # hiernaast. Zodra het venster dicht gaat, stopt de app mee: een
        # dubbelklik-app hoort niet als sluip-proces te blijven hangen.
        serving = threading.Thread(target=server.serve_forever, name="scanur-http", daemon=True)
        serving.start()
        if show_window(url):
            server.shutdown()
            serving.join(timeout=5)
            server.server_close()
            return 0
        # Geen venster. In een pakket is dat het einde: eerst het rapport, dan
        # stoppen — een tab is geen vervanging voor de app die je installeerde.
        server.shutdown()
        serving.join(timeout=5)
        if resources.is_frozen():
            report_window_failure("the window did not start", window_error())
            server.server_close()
            return 1
        # Buiten een pakket blijft de browser de gewone weg.
        wants_browser = True

    if wants_browser:
        open_in_browser(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        server.server_close()
    return 0


_window_error: BaseException | None = None


def window_error() -> BaseException | None:
    """De fout waardoor het laatst geopende venster niet op gang kwam."""
    return _window_error


def show_window(url: str) -> bool:
    """Open de pagina in een eigen venster; True als dat lukte.

    Elke fout telt als ‘geen venster’: een ontbrekend webdeel, maar ook een
    webdeel dat halverwege omvalt (WebView2 dat niet start, pythonnet dat zijn
    .NET niet vindt). De fout wordt bewaard, zodat het rapport verderop kan
    zeggen wát er misging in plaats van alleen dat het niet lukte.
    """
    global _window_error
    try:
        window.show(url)
    except Exception as exc:  # ook WindowUnavailable: geen venster is geen venster
        _window_error = exc
        print(f"No app window: {type(exc).__name__}: {exc}", flush=True)
        return False
    _window_error = None
    return True


WINDOW_FAILURE = "FLP Scanner could not open its own window"


def window_report(reason: str, details: dict | None = None,
                  error: BaseException | None = None) -> str:
    """Een blok met alles wat nodig is om een mislukt venster te verklaren.

    Niet “het lukte niet” maar: welk systeem, welke Python, welke versie van
    pywebview, welke engine er gekozen werd, welke WebView2 en welk .NET er
    staan, en de volledige fout met zijn spoor. Daarmee is een oplossing te
    bedenken zonder raden of navragen.
    """
    lines = ["", "=" * 72, WINDOW_FAILURE, "=" * 72, f"reason: {reason}"]
    for name, value in (details if details is not None else window.diagnose()).items():
        lines.append(f"{name}: {'(none)' if value is None else value}")
    if error is not None:
        lines.append("")
        lines.append(
            "".join(traceback.format_exception(type(error), error, error.__traceback__)).rstrip()
        )
    lines += [
        "",
        "The app needs its own window, so it did not open a browser tab instead.",
        f"log: {log_file()}",
        "Send this whole block to get this fixed.",
        "=" * 72,
    ]
    return "\n".join(lines)


WEBVIEW2_QUESTION = (
    "FLP Scanner shows its window with Microsoft Edge WebView2, and that is not "
    "installed on this PC.\n\n"
    "WebView2 is free, comes from Microsoft and takes about half a minute. "
    "Download and install it now?\n\n"
    "Choose No and the app stops here; nothing on this PC is changed."
)


def install_webview2() -> tuple[bool, str]:
    """Vraag of WebView2 geïnstalleerd mag worden en doe het.

    Alleen in een pakket: daar is de app het enige wat de gebruiker ziet. De
    installer van Microsoft vraagt zelf om beheerdersrechten, dus deze app
    hoeft die niet te hebben.
    """
    if not resources.is_frozen():
        print(
            "Microsoft Edge WebView2 is missing; install it from Microsoft, "
            "or the app has no window.",
            flush=True,
        )
        return False, ""
    if not window.ask(WINDOW_FAILURE, WEBVIEW2_QUESTION):
        print("The user chose not to install WebView2.", flush=True)
        return False, ""
    print("Installing Microsoft Edge WebView2...", flush=True)
    result = webview2.install()
    print(f"WebView2 install: {result['detail']} (sha256 {result['sha256']})", flush=True)
    return bool(result["ok"]), result["detail"]


def offer_webview2(reason: str) -> str:
    """Een ontbrekend WebView2 te lijf gaan; geeft de reden terug, bijgewerkt.

    Alleen als dat echt de reden is: staat WebView2 er wel maar is het te oud,
    of ontbreekt .NET, dan is installeren niet de oplossing en blijft de reden
    staan zoals hij was.
    """
    if not webview2.available() or window.webview2_build() is not None:
        return reason
    installed, detail = install_webview2()
    if installed:
        # Opnieuw kijken: meestal is er nu niets aan de hand, en anders zegt de
        # volgende reden precies wat er nog ontbreekt.
        return window.problem()
    if detail:
        return f"{reason} (installing it failed: {detail})"
    return reason


def report_window_failure(reason: str, error: BaseException | None = None) -> str:
    """Zet het rapport in het log en laat het zien nu het niet in een venster kan.

    Een venster-app heeft geen console, dus zonder deze melding zou een mislukte
    start eruitzien als “er gebeurt niets”.
    """
    text = window_report(reason, error=error)
    print(text, file=sys.stderr, flush=True)
    if resources.is_frozen():
        shown = text if len(text) < 1800 else text[:1790] + "..."
        window.alert(WINDOW_FAILURE, shown)
    return log_file()


def open_in_browser(url: str) -> None:
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()


if __name__ == "__main__":
    # In een pakket is er één uitvoerbaar bestand dat zowel de server als het
    # losse scanproces is: dat proces start hetzelfde bestand opnieuw met
    # --worker (zie scan_manager.worker_command) en komt hier binnen.
    if "--worker" in sys.argv[1:]:
        import scan_manager

        raise SystemExit(scan_manager.main())
    raise SystemExit(main())
