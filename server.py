#!/usr/bin/env python3
"""DAWScanner - local web app around the SQLite project index.

Usage:
    python3 server.py                 # http://127.0.0.1:8765
    python3 server.py --port 9000 --open
"""

from __future__ import annotations

import argparse
import errno
import gzip
import hashlib
import ipaddress
import json
import mimetypes
import os
import shutil

import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

# De app gebruikt `X | Y` in functiesignaturen; op Python 3.9 stopt dat met een
# onduidelijke TypeError diep in een module. Liever meteen zeggen wat er nodig is.
if sys.version_info < (3, 10):
    raise SystemExit(
        "DAWScanner needs Python 3.10 or newer; this is Python %d.%d. "
        "Start it with python3.12 server.py." % sys.version_info[:2]
    )

import access
import albums
import releases
import backup
import cleanup
import maintenance
import daw_render
import delivery
import diagnostics
import inbox
import indexer
import peers
import places
import player
import artists
import audio_check
import feedback
import key_jobs
import render_jobs
import track_render
import resources
import session_export
import webview2
import window
from scan_manager import ScanManager


def _contact_id(payload: dict | None) -> int:
    """Het id van een contact uit de aanvraag, of een nette fout."""
    try:
        return int((payload or {}).get("id"))
    except (TypeError, ValueError):
        raise ValueError("that is not a contact") from None


# Meer dan dit pingen we niet in één keer: het contactenboekje is een lijstje
# namen, geen netwerkscanner.
MAX_CONTACT_PROBES = 24


def _flag(params: dict | None, key: str) -> bool:
    return str((params or {}).get(key) or "") in ("1", "true")

# In een pakket staat de web-UI niet naast de broncode maar in de uitgepakte
# map; resources.resource() wijst in beide gevallen de juiste map aan.
WEB_DIR = resources.resource("web")

PICKER_TITLE = "Choose a project folder"
FILE_PICKER_TITLE = "Choose a render (mp3 or wav)"
AUDIO_PICKER_TYPES = ("wav", "mp3", "aiff", "flac", "m4a", "ogg")
AUDIO_FILE_FILTER = " ".join(f"*.{ext}" for ext in AUDIO_PICKER_TYPES)
MUSIC_PICKER_TYPES = ("mp3", "wav", "wave", "aiff", "aif", "aifc", "flac", "m4a", "ogg", "opus", "caf")
MUSIC_IMAGE_PICKER_TYPES = ("png", "jpg", "jpeg", "webp", "gif")
MUSIC_VIDEO_PICKER_TYPES = ("mp4", "mov", "m4v", "webm")
ALBUM_PICKER_TITLE = "Add music to your album"
ALBUM_ZIP_PICKER_TITLE = "Open a shared music album (.zip)"
COVER_PICKER_TITLE = "Choose an album cover"
VIDEO_PICKER_TITLE = "Choose video footage for this album"


RELEASE_AUDIO_SUFFIXES = set(MUSIC_PICKER_TYPES)


def is_release_audio_copy(name: str) -> bool:
    """Draagt dit bestand de naam die een release-export zelf maakt?"""
    stem, dot, suffix = name.rpartition(".")
    if not dot or suffix.casefold() not in RELEASE_AUDIO_SUFFIXES:
        return False
    number, dash, rest = stem.partition(" - ")
    return bool(dash) and number.isdigit() and len(number) >= 2 and bool(rest.strip())


def remove_stale_release_audio(folder: str, keep: set[str]) -> int:
    """Ruim trackkopieën op die deze export niet meer schrijft.

    Alleen bestanden met het patroon dat de export zelf gebruikt (``01 - Titel``);
    iets anders in ``audio/`` blijft staan. Zo blijft er na het weghalen van een
    nummer geen oude track in de uploadmap liggen die de distributeur nog ziet.
    """
    removed = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    # APFS is standaard hoofdletterongevoelig: na een titelwijziging die alleen
    # de hoofdletters raakt, houdt copy2 de oude bestandsnaam en zou een exacte
    # vergelijking net de zojuist geschreven kopie wissen.
    keep_folded = {item.casefold() for item in keep}
    for name in names:
        if name.casefold() in keep_folded or not is_release_audio_copy(name):
            continue
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        try:
            os.remove(path)
        except OSError:
            continue
        removed += 1
    return removed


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


# Logic bewaart audio niet altijd in de bundel. Bij "Organiseer in map" staan
# de opnames in een map "Audio Files" naast de .logicx, en bounces gaan
# standaard naar "Bounces" in die projectmap.
LOGIC_SIDE_FOLDERS = ("Bounces", "Audio Files")


def _audio_in(folder: str, limit: int) -> list[str]:
    found: list[str] = []
    if not os.path.isdir(folder):
        return found
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if not name.startswith(".") and os.path.splitext(name)[1].lower() in indexer.AUDIO_EXTS:
                found.append(os.path.join(dirpath, name))
        if len(found) >= limit:
            break
    found.sort()
    return found[:limit]


def bundle_audio_roots(bundle: str) -> list[str]:
    """De mappen waar audio van dit Logic-project mag staan (voor de padcontrole)."""
    parent = os.path.dirname(os.path.abspath(bundle))
    return [os.path.abspath(bundle)] + [os.path.join(parent, name) for name in LOGIC_SIDE_FOLDERS]


def bundle_audio_sources(bundle: str) -> list[tuple[str, str]]:
    """(pad, soort) van de audio bij een Logic-project: bounces eerst.

    Soort is "bounce" (een mixdown uit Bounces) of "recording" (opnames uit de
    bundel of uit Audio Files naast de bundel). Bounces met de projectnaam
    staan vooraan, nieuwste eerst.
    """
    parent = os.path.dirname(os.path.abspath(bundle))
    stem = os.path.splitext(os.path.basename(bundle.rstrip(os.sep)))[0].casefold()
    bounces = _audio_in(os.path.join(parent, "Bounces"), BUNDLE_AUDIO_LIMIT)

    def bounce_key(path: str) -> tuple:
        named = os.path.basename(path).casefold().startswith(stem)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = 0.0
        return (0 if named else 1, -mtime, path)

    bounces.sort(key=bounce_key)
    sources = [(path, "bounce") for path in bounces]
    for folder in (os.path.join(bundle, "Media"), os.path.join(parent, "Audio Files")):
        room = BUNDLE_AUDIO_LIMIT - len(sources)
        if room <= 0:
            break
        sources += [(path, "recording") for path in _audio_in(folder, room)]
    return sources[:BUNDLE_AUDIO_LIMIT]


def bundle_audio_files(bundle: str) -> list[str]:
    """Alle audiobestanden bij een Logic-project, in de volgorde van de lijst."""
    return [path for path, _kind in bundle_audio_sources(bundle)]


LIVE_AUDIO_LIMIT = 24


def _audio_beside(folder: str, limit: int) -> list[str]:
    """Alleen de audio die direct in deze map ligt (geen samples eronder)."""
    found: list[str] = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return found
    for name in names:
        if name.startswith("."):
            continue
        full = os.path.join(folder, name)
        if not os.path.isfile(full):
            continue
        if os.path.splitext(name)[1].lower() not in indexer.AUDIO_EXTS:
            continue
        found.append(full)
        if len(found) >= limit:
            break
    return found


def live_audio_sources(path: str, samples: list[str] | None = None) -> list[tuple[str, str]]:
    """Wat iemand live te horen krijgt bij dit project.

    Eerst de mixdowns (die met de projectnaam vooraan), dan de opnames ernaast.
    Ligt er niets naast het project, dan vallen we terug op de samples die de
    index bij dit project kent: een project zonder render is anders helemaal
    niet te beluisteren. Meer dan LIVE_AUDIO_LIMIT gaat er nooit over de lijn.
    """
    target = os.path.abspath(str(path or ""))
    parent = os.path.dirname(target.rstrip(os.sep))
    stem = os.path.splitext(os.path.basename(target.rstrip(os.sep)))[0].casefold()
    bounces = _audio_in(os.path.join(parent, "Bounces"), LIVE_AUDIO_LIMIT)

    def bounce_key(candidate: str) -> tuple:
        named = os.path.basename(candidate).casefold().startswith(stem)
        try:
            mtime = os.path.getmtime(candidate)
        except OSError:
            mtime = 0.0
        return (0 if named else 1, -mtime, candidate)

    bounces.sort(key=bounce_key)
    sources: list[tuple[str, str]] = [(candidate, "bounce") for candidate in bounces]
    remaining = LIVE_AUDIO_LIMIT - len(sources)
    if remaining > 0:
        sources += [(candidate, "render")
                    for candidate in _audio_beside(parent, remaining)]
    remaining = LIVE_AUDIO_LIMIT - len(sources)
    if remaining > 0:
        sources += [(candidate, "recording")
                    for candidate in _audio_in(os.path.join(parent, "Audio Files"), remaining)]
    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for candidate, kind in sources:
        real = os.path.realpath(candidate)
        if real in seen:
            continue
        seen.add(real)
        unique.append((real, kind))
    if not unique:
        unique = [(os.path.realpath(candidate), "sample")
                  for candidate in (samples or [])][:LIVE_AUDIO_LIMIT]
    return unique[:LIVE_AUDIO_LIMIT]


def live_sample_sources(db_path: str, path: str,
                        limit: int = LIVE_AUDIO_LIMIT) -> list[str]:
    """De samples die de index bij dit project vond en die er nog zijn."""
    target = os.path.abspath(str(path or ""))
    try:
        with indexer.session(db_path) as conn:
            rows = conn.execute(
                "SELECT p.path AS resolved FROM samples s "
                "JOIN sample_paths p ON p.id = s.path_id "
                "JOIN projects pr ON pr.id = s.project_id "
                "WHERE pr.path = ? AND p.path IS NOT NULL ORDER BY p.path",
                (target,),
            ).fetchall()
    except (sqlite3.Error, OSError):
        return []
    found: list[str] = []
    seen: set[str] = set()
    for row in rows:
        candidate = os.path.realpath(str(row["resolved"] or ""))
        if not candidate or candidate in seen or not os.path.isfile(candidate):
            continue
        if os.path.splitext(candidate)[1].lower() not in indexer.AUDIO_EXTS:
            continue
        seen.add(candidate)
        found.append(candidate)
        if len(found) >= limit:
            break
    return found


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


WETRANSFER_URL = "https://wetransfer.com/"


def open_sound_settings() -> bool:
    """Open de geluidsinstellingen van het systeem (in- en uitgang kiezen)."""
    if sys.platform == "darwin":
        command = ["open", "x-apple.systempreferences:com.apple.Sound-Settings.extension"]
    elif sys.platform.startswith("win"):
        command = ["cmd", "/c", "start", "", "ms-settings:sound"]
    elif shutil.which("gnome-control-center"):
        command = ["gnome-control-center", "sound"]
    else:
        return False
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True


def socket_hostname() -> str:
    import socket
    try:
        return socket.gethostname()
    except OSError:
        return ""


def open_external(url: str) -> None:
    """Open een adres in de gewone browser (niet in het DAWScanner-venster)."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            return
        if not webbrowser.open(url):
            raise LaunchUnavailable("no browser found")
    except OSError as exc:
        raise LaunchError(f"opening the browser failed: {exc}") from exc


def open_folder(path: str) -> None:
    """Open een map in de Finder/Verkenner."""
    if not os.path.isdir(path):
        raise LaunchError("the folder no longer exists")
    if sys.platform == "darwin":
        command = ["open", path]
    elif sys.platform.startswith("win"):
        command = ["explorer", os.path.normpath(path)]
    elif shutil.which("xdg-open"):
        command = [shutil.which("xdg-open"), path]  # type: ignore[list-item]
    else:
        raise LaunchUnavailable("no file manager found")
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as exc:
        raise LaunchError(f"opening the folder failed: {exc}") from exc


def reveal_file(path: str) -> None:
    """Toon een bestand geselecteerd in de Finder/Verkenner."""
    if sys.platform == "darwin":
        command = ["open", "-R", path]
    elif sys.platform.startswith("win"):
        command = ["explorer", "/select,", os.path.normpath(path)]
    else:
        launch_path(path, folder=True)
        return
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as exc:
        raise LaunchError(f"showing the file failed: {exc}") from exc


def applescript_literal(value: str) -> str:
    """Een Python-string als AppleScript-string, met de aanhalingstekens erbij."""
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def looks_like_email(value: str) -> bool:
    """Genoeg controle om een typefout te vangen; de echte controle doet de mailserver."""
    text = str(value or "").strip()
    if text.count("@") != 1 or any(ch.isspace() for ch in text):
        return False
    local, _, domain = text.partition("@")
    return bool(local) and "." in domain and not domain.startswith(".") and not domain.endswith(".")


def copy_to_clipboard(text: str) -> bool:
    """Zet tekst op het systeemklembord, zodat hij in WeTransfer geplakt kan worden."""
    value = str(text or "").strip()
    if not value:
        return False
    command: list[str] | None = None
    if sys.platform == "darwin" and shutil.which("pbcopy"):
        command = ["pbcopy"]
    elif sys.platform.startswith("win"):
        command = ["clip"]
    elif shutil.which("wl-copy"):
        command = ["wl-copy"]
    elif shutil.which("xclip"):
        command = ["xclip", "-selection", "clipboard"]
    elif shutil.which("xsel"):
        command = ["xsel", "--clipboard", "--input"]
    if command is None:
        return False
    try:
        subprocess.run(
            command, input=value.encode("utf-8"), check=True, timeout=3,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def _wetransfer_fill_email(email: str) -> bool:
    """Vul, waar de browser dat toestaat, het veld Email to in WeTransfer in.

    Safari en Chrome kunnen alleen via Apple Events in een pagina schrijven als
    de gebruiker dat in hun Ontwikkel-menu heeft aangezet. Lukt het niet, dan
    blijft de mail op het klembord staan en plakt de gebruiker hem zelf. De
    hostnaamcheck zorgt dat dit nooit in een andere pagina typt.
    """
    if sys.platform != "darwin" or not shutil.which("osascript"):
        return False
    script = (
        "(function(){"
        "if(!/(^|\\.)wetransfer\\.com$/.test(location.hostname))return false;"
        "const email=" + json.dumps(email) + ";"
        "const fields=Array.from(document.querySelectorAll('input'));"
        "const input=fields.find(function(el){"
        "const text=((el.getAttribute('aria-label')||'')+' '+(el.placeholder||'')+' '"
        "+(el.name||'')+' '+(el.id||'')).toLowerCase();"
        "return /(email\\s*to|recipient|ontvanger)/.test(text)"
        "&&!/(your email|from)/.test(text);});"
        "if(!input)return false;"
        "const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;"
        "setter.call(input,email);"
        "input.dispatchEvent(new Event('input',{bubbles:true}));"
        "input.dispatchEvent(new Event('change',{bubbles:true}));"
        "input.focus();return true;})()"
    )
    quoted = applescript_literal(script)
    attempts = (
        f'tell application "Safari" to do JavaScript {quoted} in current tab of front window',
        f'tell application "Google Chrome" to execute front window\'s active tab javascript {quoted}',
    )
    for attempt in attempts:
        try:
            result = subprocess.run(
                ["osascript", "-e", attempt], capture_output=True, text=True, timeout=3,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0 and result.stdout.strip().lower() in ("true", "1"):
            return True
    return False


def mac_folder_command(title: str, start: str) -> list[str]:
    """osascript-aanroep die de Verkenner-mappenkiezer van macOS opent."""
    script = f"POSIX path of (choose folder with prompt {applescript_literal(title)}"
    if start:
        script += f" default location (POSIX file {applescript_literal(start)})"
    return ["osascript", "-e", script + ")"]


ZIP_PICKER_TITLE = "Open a shared DAWScanner project (.zip)"


def mac_file_command(title: str, types: tuple[str, ...] = AUDIO_PICKER_TYPES) -> list[str]:
    """osascript-aanroep die de bestandskiezer van macOS opent, op type gefilterd."""
    types = ", ".join(applescript_literal(ext) for ext in types)
    script = (
        f"POSIX path of (choose file with prompt {applescript_literal(title)} "
        f"of type {{{types}}})"
    )
    return ["osascript", "-e", script]


def mac_files_command(title: str, types: tuple[str, ...] = MUSIC_PICKER_TYPES) -> list[str]:
    """osascript-aanroep die meerdere bestanden tegelijk laat kiezen."""
    types = ", ".join(applescript_literal(ext) for ext in types)
    script = (
        f"set chosen to (choose file with prompt {applescript_literal(title)} "
        f"of type {{{types}}} with multiple selections allowed)\n"
        'set output to ""\n'
        "repeat with picked in chosen\n"
        "set output to output & (POSIX path of picked) & linefeed\n"
        "end repeat\n"
        "return output"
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


def pick_file_dialog(title: str = FILE_PICKER_TITLE,
                     types: tuple[str, ...] = AUDIO_PICKER_TYPES, kind: str = "Audio") -> str | None:
    """Open een native bestandskiezer (standaard voor audio); None als je annuleert."""
    picker = platform_picker()
    pattern = " ".join(f"*.{ext}" for ext in types)
    if picker == "mac":
        command = mac_file_command(title, types)
    elif picker == "zenity":
        command = [
            "zenity", "--file-selection", f"--title={title}",
            f"--file-filter={kind} | {pattern}",
        ]
    elif picker == "kdialog":
        command = [
            "kdialog", "--getopenfilename", os.path.expanduser("~"),
            f"{kind} ({pattern})", "--title", title,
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


def pick_files_dialog(title: str = ALBUM_PICKER_TITLE,
                      types: tuple[str, ...] = MUSIC_PICKER_TYPES,
                      kind: str = "Audio") -> list[str] | None:
    """Open een native bestandskiezer voor meerdere bestanden; None bij annuleren."""
    picker = platform_picker()
    pattern = " ".join(f"*.{ext}" for ext in types)
    if picker == "mac":
        command = mac_files_command(title, types)
    elif picker == "zenity":
        command = [
            "zenity", "--file-selection", "--multiple", "--separator=\n",
            f"--title={title}", f"--file-filter={kind} | {pattern}",
        ]
    elif picker == "kdialog":
        command = [
            "kdialog", "--getopenfilename", os.path.expanduser("~"),
            f"{kind} ({pattern})", "--multiple", "--separator", "\n",
            "--title", title,
        ]
    else:
        raise PickerUnavailable(
            "no file picker found (macOS Finder or Linux zenity/kdialog)"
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
    paths = []
    for line in (result.stdout or "").splitlines():
        path = line.strip()
        if not path or not os.path.isfile(path):
            continue
        if os.path.splitext(path)[1].lower().lstrip(".") not in types:
            continue
        paths.append(os.path.realpath(path))
    return paths or None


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



# FL Studio's eigen plugins: die speelt de engine benaderd na, ze hoeven niet geïnstalleerd te zijn.
FL_NATIVE_PREFIXES = (
    "fruity", "fruit kick", "soundgoodizer", "maximus", "sytrus", "harmor", "harmless", "edison", "slicex",
    "gross beat", "vocodex", "boobass", "plucked", "3x osc", "3xosc", "flex", "fpc", "directwave", "sakura",
    "transistor bass", "toxic biohazard", "poizone", "morphine", "ogun", "sawer", "autogun", "drumaxx",
    "drumpad", "groove machine", "kepler", "minisynth", "pitcher", "newtone", "newtime", "patcher", "layer",
    "audio clip", "sampler", "parametric eq", "luxeverb", "convolver", "vintage chorus", "vintage phaser",
    "frequency shifter", "frequency splitter", "transient processor", "multiband", "limiter", "compressor",
    "delay", "reeverb", "spreader", "pitch shifter", "fl keys", "fl slayer", "fl studio mobile",
)

class App:
    def __init__(self, db_path: str, web_dir: str = WEB_DIR):
        self.db_path = db_path
        self.web_dir = web_dir
        self.log_path = log_file()
        self.peer_jobs: dict[str, dict] = {}
        self._peer_lock = threading.Lock()
        self.scanner = ScanManager(db_path)
        self._stats_lock = threading.Lock()
        self._stats_cache: dict | None = None
        self._facets_cache: dict | None = None
        self._scan_running = False
        self.songs = player.SongCache()
        self.payloads = player.PayloadCache()
        self.sample_paths = player.SamplePaths()
        self.logic_songs = player.LogicCache()
        self.renders = render_jobs.RenderQueue(
            db_path, self._render_project, self._render_samples, self._render_done
        )
        self.keys = key_jobs.KeyJob(db_path)
        self.renders.plugin_dirs = self._plugin_dirs
        self.renders.dest_dir = self._render_dest
        self._picker_lock = threading.Lock()
        self._cleanup_lock = threading.Lock()
        self._cleanup_operation = threading.Lock()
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
        self._maintenance_lock = threading.Lock()
        self._maintenance_operation = threading.Lock()
        self._trash_lock = threading.Lock()
        self._maintenance_state = {
            "running": False,
            "progress": {"done": 0, "total": 0, "phase": ""},
            "checked_at": None,
            "duration": None,
            "error": None,
            "report": None,
        }
        self.backup_job = backup.AutoBackup(db_path)
        self.peers = peers.PeerShare(
            db_path, self._receive_shared_zip, self._receive_album_zip,
            display_name=self._peer_display_name,
            index_provider=self._peer_index_projects,
        )
        indexer.init_db(db_path)
        self.load_cleanup()

    def session(self):
        return indexer.session(self.db_path)

    # -- renderen met de ingebouwde engine ---------------------------------
    def _render_project(self, project_id: int) -> dict | None:
        with self.session() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return dict(row) if row else None

    def _render_samples(self, project: dict) -> dict:
        """De samplepaden die DAWScanner al vond of koppelde, per kanaal.

        Voor Logic: {bestandsnaam: pad} van de audiobestanden op de tijdlijn.
        """
        try:
            with self.session() as conn:
                if project.get("kind") == "logic":
                    return {
                        os.path.basename(path).casefold(): path
                        for path in player.logic_file_map(conn, project, self.logic_songs).values()
                    }
                return dict(self.sample_paths.get(conn, project, self.songs))
        except Exception:  # noqa: BLE001 - zonder kaart rendert de engine zelf
            return {}

    def _render_done(self, project_id: int, path: str) -> None:
        """Koppel een verse render, tenzij je zelf een andere render koppelde."""
        with self.session() as conn:
            row = conn.execute(
                "SELECT linked_render FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        if row is None:
            return
        old = row["linked_render"]
        if old and not render_jobs.is_engine_render(self.db_path, old):
            return
        indexer.set_render_link(self.db_path, project_id, path)
        # Een nieuwe render: meteen de toonsoort (in een eigen proces).
        try:
            self.keys.start([project_id])
        except Exception:  # noqa: BLE001 - de toonsoort is een extra
            pass
        if old and old != path and render_jobs.is_engine_render(self.db_path, old):
            for stale in (old, render_jobs.info_path(old)):
                try:
                    os.remove(stale)
                except OSError:
                    pass
        self.invalidate_stats()

    def _render_dest(self) -> str:
        """De map die je in de renderstudio koos voor je renders, of ""."""
        try:
            with self.session() as conn:
                return str(indexer.get_settings(conn).get("render_dest") or "")
        except Exception:  # noqa: BLE001
            return ""

    def _plugin_dirs(self) -> list[str]:
        try:
            with self.session() as conn:
                return list(indexer.get_settings(conn).get("plugin_dirs") or [])
        except Exception:  # noqa: BLE001
            return []

    def installed_plugins(self, refresh: bool = False) -> dict:
        """De VST3- en AU-plugins op deze computer, zoals de render ze vindt."""
        from engine import plugins as engine_plugins  # alleen bestanden lezen, geen pedalboard

        dirs = self._plugin_dirs()
        if dirs != engine_plugins.EXTRA_DIRS:
            engine_plugins.EXTRA_DIRS[:] = dirs
            refresh = True
        if refresh:
            engine_plugins.forget_health()  # net geactiveerd of bijgewerkt: opnieuw testen
        items = [item for item in engine_plugins.scan(refresh=refresh) if item.format != "vst2"]
        vst2 = sum(1 for item in engine_plugins.scan() if item.format == "vst2")
        folders = [str(d) for d in engine_plugins.vst3_directories() + engine_plugins.au_directories()]
        return {
            "plugins": [{**item.as_dict(), "problem": (engine_plugins.known_health(item) or {}).get("error", "")}
                        for item in items if "/System/Library/" not in item.path],
            "system": sum(1 for item in items if "/System/Library/" in item.path),
            "folders": folders,
            "vst3": sum(1 for item in items if item.format == "vst3"),
            "au": sum(1 for item in items if item.format == "au" and "/System/Library/" not in item.path),
            "vst2": vst2,
            "extra_dirs": dirs,
        }

    def plugin_status(self, names: list[str]) -> list[dict]:
        """Per plugin uit een project: staat hij op deze computer, en in welk formaat."""
        from engine import plugins as engine_plugins

        dirs = self._plugin_dirs()
        if dirs != engine_plugins.EXTRA_DIRS:
            engine_plugins.EXTRA_DIRS[:] = dirs
            engine_plugins.scan(refresh=True)
        rows = []
        for name in names:
            native = name.casefold().startswith(FL_NATIVE_PREFIXES)
            matches = [] if native else engine_plugins.find([name])
            rows.append({"name": name, "installed": bool(matches), "native": native,
                         "formats": sorted({m.format for m in matches[:3]})})
        return rows

    def render_status(self) -> dict:
        problem = render_jobs.engine_problem()
        status = {"available": problem is None, "problem": problem, **self.renders.status()}
        fl = self._fl_studio()
        status["fl_studio"] = fl["name"] if fl else None
        status["titles"] = self._render_titles(status.get("jobs") or {})
        return status

    def _render_titles(self, jobs: dict) -> dict:
        """Namen bij de jobs in de wachtrij, zodat het paneel geen id's toont."""
        ids = sorted({int(key) for key in jobs if str(key).isdigit()})
        if not ids:
            return {}
        marks = ",".join("?" for _ in ids)
        with self.session() as conn:
            rows = conn.execute(
                f"SELECT id, title, name FROM projects WHERE id IN ({marks})", ids
            ).fetchall()
        return {str(row[0]): row[1] or row[2] for row in rows}

    _fl_cache: tuple[float, dict | None] = (0.0, None)

    def _fl_studio(self) -> dict | None:
        """FL Studio op deze computer (een minuut onthouden: de status wordt vaak gevraagd)."""
        stamp, found = App._fl_cache
        if time.time() - stamp > 60:
            found = daw_render.find_fl_studio()
            App._fl_cache = (time.time(), found)
        return found

    def project_tracks(self, project_id: int) -> dict | None:
        """De mixer-sporen van een FL-project om los te renderen."""
        project = self._render_project(project_id)
        if project is None:
            return None
        if project.get("kind") != "flp":
            return {"tracks": [], "fl_studio": None,
                    "reason": "Separate tracks are only available for FL Studio projects."}
        try:
            tracks = track_render.list_tracks(project["path"])
        except track_render.TrackError as exc:
            raise ValueError(str(exc)) from None
        fl = self._fl_studio()
        return {"tracks": tracks, "fl_studio": fl["name"] if fl else None,
                "engine": render_jobs.engine_problem() is None}

    def reveal_render(self, project_id: int) -> dict:
        """Toon de map met losse sporen (of de render) van een job in Finder/Verkenner."""
        job = self.renders.status(project_id)
        # Eerst de kopie in je eigen map (die DAWScanner er zelf neerzette), anders
        # de render in de eigen map van DAWScanner. Nooit een pad van buitenaf.
        delivered = job.get("delivered") or ""
        if delivered and os.path.exists(delivered):
            real = os.path.realpath(delivered)
            reveal_file(real)
            return {"revealed": True, "path": real}
        path = job.get("path") or ""
        root = os.path.realpath(render_jobs.render_dir(self.db_path))
        real = os.path.realpath(path) if path else ""
        if not real or not (real == root or real.startswith(root + os.sep)) or not os.path.exists(real):
            raise ValueError("there is nothing to show for this render")
        reveal_file(real)
        return {"revealed": True, "path": real}

    def render_project(self, project_id: int, payload: dict) -> dict | None:
        project = self._render_project(project_id)
        if project is None:
            return None
        mix = str(payload.get("mix") or "")
        if mix:
            # Instrumental of Acapella: gekozen sporen samen, met effecten, via FL.
            if mix not in render_jobs.MIXES:
                raise ValueError("unknown mix")
            if project.get("kind") != "flp":
                raise ValueError(f"{render_jobs.MIXES[mix]} is only available for FL Studio projects.")
            if self._fl_studio() is None:
                raise ValueError("FL Studio is not installed on this computer, so a render with effects is not possible.")
            raw = payload.get("tracks")
            if raw in (None, "", "auto"):
                tracks = "auto"
            elif isinstance(raw, list):
                tracks = sorted({int(iid) for iid in raw if str(iid).isdigit() and int(iid) > 0})[:64]
                if not tracks:
                    raise ValueError("choose at least one track")
            else:
                raise ValueError("tracks must be a list of mixer tracks, or \"auto\"")
            self.renders.enqueue([project_id], force=True, options={"mix": mix, "tracks": tracks, "effects": True})
            return self.render_status()
        if payload.get("tracks"):
            # Losse sporen, elk solo: rauw met de engine, of met alle effecten via FL.
            if project.get("kind") != "flp":
                raise ValueError("Separate tracks are only available for FL Studio projects.")
            if payload["tracks"] == "playing":
                # Elk spoor dat in het nummer speelt, behalve wat je standaard uitzet;
                # de mixer wordt pas gelezen als het project aan de beurt is.
                tracks = "playing"
            else:
                if not isinstance(payload["tracks"], list):
                    raise ValueError("tracks must be a list of mixer tracks, or \"playing\"")
                tracks = sorted({int(iid) for iid in payload["tracks"] if str(iid).isdigit() and int(iid) > 0})[:64]
                if not tracks:
                    raise ValueError("choose at least one track")
            skip = indexer.clean_track_numbers(payload.get("skip") if isinstance(payload.get("skip"), list) else [])
            effects = bool(payload.get("effects"))
            if effects and self._fl_studio() is None:
                raise ValueError("FL Studio is not installed on this computer, so a render with effects is not possible.")
            if not effects:
                problem = render_jobs.engine_problem()
                if problem:
                    raise ValueError(problem)
            self.renders.enqueue([project_id], force=True, options={"tracks": tracks, "effects": effects, "skip": skip})
            return self.render_status()
        if payload.get("daw"):
            # Volledig via FL Studio: de engine is daarvoor niet nodig.
            if project.get("kind") != "flp":
                raise ValueError("A full render goes through FL Studio; Logic Pro cannot render from the command line.")
            if self._fl_studio() is None:
                raise ValueError("FL Studio is not installed on this computer, so a full render is not possible.")
            self.renders.enqueue([project_id], force=True, options={"daw": True})
            return self.render_status()
        problem = render_jobs.engine_problem()
        if problem:
            raise ValueError(problem)
        options = {key: bool(payload[key]) for key in ("mixer", "plugins", "stems", "raw") if key in payload} or None
        if options is None and payload.get("keep"):
            # Opnieuw na een mislukte render: dezelfde keuzes als de vorige keer.
            # Zonder dit werd een render met effecten of losse sporen bij een
            # retry stilletjes een ruwe mix.
            options = self.renders.last_options(project_id)
        self.renders.enqueue([project_id], force=bool(payload.get("force")), options=options)
        return self.render_status()

    def effects_audio(self, project_id: int, start: bool = False) -> dict | None:
        """Het geluid met alle effecten voor de speler: klaar, bezig of nog te maken.

        Zo klinkt een project in de lijst, Shuffle en Beoordelen net als in een
        sessie: door de mixer, de effecten en de plugins. Een export uit FL die
        naast het project staat en niet ouder is, gaat voor.
        """
        project = self._render_project(project_id)
        if project is None:
            return None
        export = render_jobs.fresh_export(project)
        if export:
            return {"state": "ready", "source": "export", "name": os.path.basename(export),
                    "url": f"/api/projects/{project_id}/effects-audio?v={int(os.path.getmtime(export))}"}
        full = render_jobs.render_target(self.db_path, project, daw=True)
        if os.path.isfile(full):
            return {"state": "ready", "source": "fl",
                    "url": f"/api/projects/{project_id}/effects-audio?v={int(os.path.getmtime(full))}"}
        target = render_jobs.effects_target(self.db_path, project)
        if os.path.isfile(target):
            return {"state": "ready", "source": "engine",
                    "url": f"/api/projects/{project_id}/effects-audio?v={int(os.path.getmtime(target))}"}
        # Met alle effecten rendert FL Studio zelf; zonder FL (of voor Logic)
        # benadert de engine het met de plugins van deze computer.
        use_fl = project.get("kind") == "flp" and self._fl_studio() is not None
        problem = None if use_fl else render_jobs.engine_problem()
        if problem:
            return {"state": "unavailable", "error": problem}
        job = self.renders.status(project_id)
        if start and job.get("state") not in ("queued", "running"):
            self.renders.enqueue([project_id], force=True, options={"daw": True} if use_fl else {"plugins": True})
            job = self.renders.status(project_id)
        state = job.get("state") or "idle"
        return {"state": state if state in ("queued", "running", "failed") else "none",
                "progress": job.get("progress") or 0, "message": job.get("message") or "",
                "error": job.get("error")}

    def effects_audio_path(self, project_id: int) -> str | None:
        project = self._render_project(project_id)
        if project is None:
            return None
        export = render_jobs.fresh_export(project)
        if export:
            return export
        full = render_jobs.render_target(self.db_path, project, daw=True)
        if os.path.isfile(full):
            return full
        target = render_jobs.effects_target(self.db_path, project)
        return target if os.path.isfile(target) else None

    # -- inzicht, golfvormen en dezelfde mix droog en nat --------------------
    def insights(self) -> dict:
        """Cijfers over de hele bibliotheek voor het dashboard."""
        with self.session() as conn:
            return indexer.insights(conn)

    @staticmethod
    def _limit(params: dict, fallback: int = 50) -> int:
        try:
            value = int((params or {}).get("limit") or fallback)
        except (TypeError, ValueError):
            value = fallback
        return max(1, min(200, value))

    def sample_usage(self, params: dict) -> dict:
        """In welke projecten dit sample zit."""
        name = str((params or {}).get("name") or "").strip()
        with self.session() as conn:
            return {"name": name, "items": indexer.sample_usage(conn, name, self._limit(params))}

    def project_ab(self, project_id: int) -> dict | None:
        """Welke versies van dit project er zijn om naast elkaar te horen."""
        project = self._render_project(project_id)
        if project is None:
            return None
        variants = []
        export = render_jobs.fresh_export(project)
        if export:
            variants.append({"id": "export", "label": "Export beside the project",
                             "name": os.path.basename(export),
                             "url": f"/api/projects/{project_id}/ab-audio?variant=export"})
        dry = render_jobs.render_target(self.db_path, project, plugins=False)
        if os.path.isfile(dry):
            variants.append({"id": "dry", "label": "Mixer, no effects",
                             "name": os.path.basename(dry),
                             "url": f"/api/projects/{project_id}/ab-audio?variant=dry"})
        wet = self.effects_audio_path(project_id)
        if wet:
            variants.append({"id": "wet", "label": "With effects",
                             "name": os.path.basename(wet),
                             "url": f"/api/projects/{project_id}/ab-audio?variant=wet"})
        return {"project": {"id": project_id, "name": project.get("title") or project.get("name")},
                "variants": variants}

    def ab_audio_path(self, project_id: int, variant: str = "wet") -> str | None:
        project = self._render_project(project_id)
        if project is None:
            return None
        if variant == "export":
            return render_jobs.fresh_export(project)
        if variant == "dry":
            target = render_jobs.render_target(self.db_path, project, plugins=False)
            return target if os.path.isfile(target) else None
        return self.effects_audio_path(project_id)

    def render_waveform(self, project_id: int) -> dict | None:
        """De golfvorm van het geluid dat de speler gebruikt, uit de cache."""
        project = self._render_project(project_id)
        if project is None:
            return None
        path = project.get("linked_render") or project.get("preview")
        if not path or not os.path.isfile(path):
            return {"url": None, "name": None, "peaks": None, "duration": None}
        with self.session() as conn:
            stored = indexer.stored_peaks(conn, path)
        return {"url": f"/api/audio/{project_id}", "name": os.path.basename(path),
                "peaks": (stored or {}).get("peaks"), "duration": (stored or {}).get("duration")}

    def save_waveform(self, project_id: int, payload: dict) -> dict | None:
        """Bewaar de golfvorm die de browser uit de render haalde."""
        project = self._render_project(project_id)
        if project is None:
            return None
        path = project.get("linked_render") or project.get("preview")
        if not path or not os.path.isfile(path):
            raise ValueError("this project has no audio yet")
        return indexer.save_peaks(self.db_path, path, payload.get("peaks"), payload.get("duration"))

    def export_session(self, project_id: int) -> dict | None:
        """Zet de gerenderde sporen om in een Reaper-sessie."""
        project = self._render_project(project_id)
        if project is None:
            return None
        folder = render_jobs.stems_target(self.db_path, project)
        if not os.path.isdir(folder):
            raise ValueError("render the stems first: that makes the tracks for the session")
        return session_export.write_session(folder)

    def render_batch(self, payload: dict) -> dict:
        """Zet FL-projecten in de wachtrij: een selectie, of de hele huidige lijst.

        Zonder ``ids`` loopt de batch over dezelfde query als de lijst op het
        scherm, dus over alle pagina's van de filter. ``force`` doet ook de
        projecten opnieuw die al een render hebben; zonder dat slaat de batch
        ze over, want renderen kost tijd en het geluid is er al.
        """
        # Via FL Studio is de eigen engine niet nodig; rauw (of opnieuw) wel.
        if not payload.get("daw"):
            problem = render_jobs.engine_problem()
            if problem:
                raise ValueError(problem)
        elif self._fl_studio() is None:
            raise ValueError("FL Studio is not installed on this computer, so a full render is not possible.")
        force = bool(payload.get("force"))
        chosen = [int(value) for value in (payload.get("ids") or []) if str(value).isdigit()]
        ids: list[int] = []
        if chosen:
            marks = ",".join("?" for _ in chosen)
            with self.session() as conn:
                rows = conn.execute(
                    f"SELECT id, kind FROM projects WHERE id IN ({marks})", chosen
                ).fetchall()
            # Alleen projecten die de engine aankan; de rest zou meteen falen.
            ids = [int(row[0]) for row in rows if (row[1] or "flp") in ("flp", "logic")]
        else:
            params = {str(k): str(v) for k, v in (payload.get("params") or {}).items() if v is not None}
            with self.session() as conn:
                page = 0
                while True:
                    params.update({"page": str(page), "page_size": "200"})
                    data = indexer.query_projects(conn, params)
                    for item in data["items"]:
                        if item.get("kind", "flp") not in ("flp", "logic") or item.get("error"):
                            continue
                        if not force and item.get("preview_url"):
                            continue
                        ids.append(int(item["id"]))
                    page += 1
                    if page * data["page_size"] >= data["total"] or not data["items"]:
                        break
        # De ingebouwde render is rauw; met alle effecten gaat via FL Studio.
        options = {"daw": True} if (payload or {}).get("daw") else {"raw": True}
        if (payload or {}).get("keep"):
            # Opnieuw proberen: elke job houdt de manier waarop hij eerst liep
            # (rauw of via FL), in plaats van alles rauw te maken.
            options = None
        added = self.renders.enqueue(ids, force=force, options=options)
        return {"added": added, **self.render_status()}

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
            music = indexer.music_counts(conn)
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
            "plugin_dirs": settings.get("plugin_dirs", []),
            "sample_roots": settings["sample_roots"],
            "mappings": settings["mappings"],
            "index_samples": settings["index_samples"],
            "auto_preview": settings.get("auto_preview", True),
            "scan_speed": settings["scan_speed"],
            "export_dir": settings["export_dir"],
            "share_name": settings["share_name"],
            "share_allow_edit": settings["share_allow_edit"],
            "send_email": settings["send_email"],
            "tour_done": settings["tour_done"],
            "manual_favorites": settings.get("manual_favorites", []),
            "render_dest": settings.get("render_dest", ""),
            "render_skip_tracks": settings.get("render_skip_tracks", []),
            "render_dir": render_jobs.render_dir(self.db_path),
            "language": settings["language"],
            "onboarded": bool(settings.get("onboarded")),
            "native_picker": picker_available(),
            "music": music,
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

    def trash_duplicates(self, payload: dict) -> dict:
        """Kopieën naar de prullenbak van Modus X, met manifest en terugzetten.

        Alleen een pad dat nog steeds een duplicaat is telt mee: staat het
        bestand er alleen nog, dan blijft het staan in plaats van te verdwijnen.
        """
        wanted = [str(path) for path in (payload.get("paths") or [])][:500]
        if not wanted:
            raise ValueError("choose at least one copy")
        items = []
        with self.session() as conn:
            for path in wanted:
                row = conn.execute(
                    "SELECT id, path, name, hash FROM projects WHERE path = ?", (path,)
                ).fetchone()
                if row is None or not row["hash"]:
                    continue
                copies = conn.execute(
                    "SELECT COUNT(*) FROM projects WHERE hash = ?", (row["hash"],)
                ).fetchone()[0]
                if copies < 2:
                    continue
                items.append({"path": row["path"], "project": row["name"], "project_id": row["id"]})
        if not items:
            raise ValueError("these copies are not duplicates any more")
        result = cleanup.move_to_trash(self.db_path, items, note="duplicates")
        moved = [item for item in result.get("items") or [] if not item.get("error")]
        # De bestanden staan in de prullenbak met hun oorspronkelijke pad in het
        # manifest; de index volgt meteen, anders blijft de groep staan tot de
        # volgende scan en lijkt het opruimen niet gebeurd. Vergelijk op het pad
        # uit de index: op macOS is /var een link naar /private/var, dus het
        # realpath uit de prullenbak is niet altijd hetzelfde string.
        if moved:
            with self.session() as conn, conn:
                for item in items:
                    if os.path.exists(item["path"]):
                        continue
                    conn.execute("DELETE FROM cleanup_items WHERE path = ?", (item["path"],))
                    conn.execute("DELETE FROM projects WHERE path = ?", (item["path"],))
        if not moved:
            reason = (result.get("skipped") or [{}])[0].get("reason") or "nothing could be moved"
            raise ValueError(reason)
        return {"moved": len(moved), "skipped": result.get("skipped") or [],
                "batch": result.get("id")}

    def random_project(self, params: dict) -> dict | None:
        with self.session() as conn:
            return indexer.random_project(conn, params)

    def project(self, project_id: int) -> dict | None:
        with self.session() as conn:
            project = indexer.get_project(conn, project_id)
        if project is not None:
            project["shared"] = inbox.shared_info(project["path"])
            project["render_info"] = render_jobs.render_info(self.db_path, project.get("linked_render"))
            # De render die je zou versturen even nakijken (een paar ms): stil, clipt, kort?
            try:
                project["render_check"] = audio_check.problems(project.get("linked_render") or project.get("preview") or "")
            except Exception:  # noqa: BLE001 - nakijken mag het paneel niet breken
                project["render_check"] = []
            with self.session() as conn:
                project["note"] = indexer.project_note(conn, project_id)
                project["moments"] = indexer.project_moments(conn, project_id)
                project["credits"] = indexer.project_credits(conn, project_id)
                project["tags"] = indexer.project_tags(conn, project_id)
            try:
                project["plugin_status"] = self.plugin_status(project.get("plugins") or [])
            except Exception:  # noqa: BLE001 - een rare pluginmap mag het detailpaneel niet breken
                project["plugin_status"] = []
        return project

    def project_exists(self, project_id: int) -> bool:
        with self.session() as conn:
            return conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is not None

    def set_note(self, project_id: int, payload: dict) -> dict | None:
        if not self.project_exists(project_id):
            return None
        return indexer.set_project_note(self.db_path, project_id, payload.get("body"))

    def set_tags(self, project_id: int, payload: dict) -> dict | None:
        if not self.project_exists(project_id):
            return None
        return {"tags": indexer.set_project_tags(self.db_path, project_id, payload.get("tags") or [])}

    def open_project(self, project_id: int) -> dict | None:
        opened = indexer.increment_open(self.db_path, project_id)
        if opened is None:
            return None
        # De teller alleen is te mager: het detailpaneel tekent notities, tags,
        # credits en momenten uit dit antwoord. Zonder die velden leek een
        # opgeslagen notitie leeg en wist "Save note" hem bij de volgende klik.
        project = self.project(project_id) or opened
        for key in ("prompt_reason", "opens_since"):
            if key in opened:
                project[key] = opened[key]
        return project

    def link_render(self, project_id: int, payload: dict) -> dict | None:
        path = payload.get("path")
        if path is not None:
            path = str(path).strip() or None
        updated = indexer.set_render_link(self.db_path, project_id, path)
        if updated is None:
            return None
        # Ook hier het volledige project: het paneel blijft open en hoort zijn
        # notitie en credits te houden na het koppelen van een render.
        return self.project(project_id) or updated

    def player_payload(self, project_id: int) -> dict | None:
        with self.session() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            project = dict(row)
            if project.get("kind", "flp") == "logic":
                return player.build_logic_payload(conn, project, self.logic_songs)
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
        sources = bundle_audio_sources(row["path"])
        bundle = os.path.abspath(row["path"])
        parent = os.path.dirname(bundle)

        def shown(path: str) -> str:
            # Binnen de bundel relatief aan de bundel, erbuiten aan de projectmap.
            inside = os.path.commonpath([bundle, os.path.abspath(path)]) == bundle
            return os.path.relpath(path, bundle if inside else parent)

        return {
            "total": len(sources),
            "bounces": sum(1 for _path, kind in sources if kind == "bounce"),
            "files": [
                {
                    "name": shown(path),
                    "kind": kind,
                    "url": f"/api/projects/{project_id}/bundle/{index}",
                }
                for index, (path, kind) in enumerate(sources)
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
        path = os.path.realpath(files[index])
        for root in bundle_audio_roots(row["path"]):
            root = os.path.realpath(root)
            if os.path.commonpath([root, path]) == root:
                return path
        return None

    def sample(self, project_id: int, channel_iid: int) -> str | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT id, path, kind, error, mtime, size FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if row is None:
                return None
            if row["kind"] == "logic":
                try:
                    return player.logic_file_map(conn, dict(row), self.logic_songs).get(channel_iid)
                except player.PlayerError:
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
            return indexer.vcards_text(data), "dawscanner-contacts.vcf"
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
        with self.session() as conn:
            sender = indexer.get_settings(conn)["share_name"]
        result = delivery.build(project, payload.get("contents"), export_dir,
                                sender=sender, message=str(payload.get("message") or ""))
        return {"id": project_id, **result}

    def export_beatpack(self, payload: dict) -> dict:
        """De renders van de gekozen projecten in één zip, met de BPM in de naam."""
        ids = []
        for raw in (payload.get("ids") or [])[:300]:
            try:
                ids.append(int(raw))
            except (TypeError, ValueError):
                continue
        if not ids:
            raise ValueError("choose one or more projects")
        with self.session() as conn:
            settings = indexer.get_settings(conn)
            projects = [p for p in (indexer.get_project(conn, pid) for pid in ids) if p is not None]
        if not settings["export_dir"]:
            raise ValueError("choose an export folder first (Settings → Export folder)")
        name = " ".join(str(payload.get("name") or "").split())[:80] or "Beatpack"
        token = feedback.new_token()
        result = delivery.build_beatpack(projects, settings["export_dir"], name, token=token,
                                         producer=settings.get("share_name") or "")
        # Onthouden welke beats erin zaten: alleen feedback op dit pack wordt ingelezen.
        with self.session() as conn, conn:
            packed = [p["id"] for p in projects if p.get("linked_render") or p.get("preview")]
            feedback.remember_pack(conn, token, name, packed)
        return result

    def import_feedback(self, payload: dict) -> dict:
        """Een feedbackcode van een artiest: tags en momenten bij de juiste beats."""
        with self.session() as conn:
            result = feedback.apply(conn, self.db_path, str(payload.get("code") or ""))
        self.invalidate_stats()
        return result

    def project_versions(self, project_id: int) -> dict | None:
        """De andere versies van hetzelfde project in dezelfde map."""
        with self.session() as conn:
            return indexer.project_versions(conn, project_id)

    def export_release(self, payload: dict) -> dict:
        """Een release-map met catalogus, luisterpagina en (op verzoek) de audio.

        De metadata landt in een eigen map onder je exportmap. Met
        ``copy_audio`` komen de renders er als genummerde bestanden bij te staan,
        zodat de uploadpagina van de distributeur meteen iets heeft om te
        kiezen; de originelen blijven staan waar ze staan.
        """
        import csv
        import html as htmllib
        from urllib.parse import quote

        ids = []
        for raw in (payload.get("project_ids") or [])[:500]:
            try:
                ids.append(int(raw))
            except (TypeError, ValueError):
                continue
        name = " ".join(str(payload.get("name") or "").split())[:60] or "release"
        distributor = str(payload.get("distributor") or "").strip().lower()
        release_date = str(payload.get("release_date") or "").strip()
        plan = None
        if distributor or release_date:
            if not distributor:
                raise ValueError("choose a distributor")
            if not release_date:
                raise ValueError("choose a release date")
            plan = releases.plan(distributor, release_date)
        with self.session() as conn:
            settings = indexer.get_settings(conn)
            labels = {row["id"]: row["name"]
                      for row in conn.execute("SELECT id, name FROM labels")}
            # Een release bestaat uit bounces én projecten, in de volgorde die je
            # zelf bepaalde. Zonder release-ID werken een los album en een losse
            # selectie in de lijst ook, zodat exporteren blijft werken zoals het was.
            planned = None
            if payload.get("release_id"):
                try:
                    planned = indexer.release_plan(conn, int(payload["release_id"]))
                except (TypeError, ValueError):
                    planned = None
                if planned is None:
                    raise ValueError("that release is not in the agenda (any more)")
            entries = []
            if planned is not None:
                if not str(payload.get("name") or "").strip():
                    name = planned["name"][:60]
                for item in planned["items"]:
                    if item["kind"] == "project" and item.get("project_id"):
                        project = indexer.get_project(conn, int(item["project_id"]))
                        if project is not None:
                            # Precies de splits die de releasekaart telt; de
                            # kaart toont geen projectcredits als een item die
                            # nog niet heeft, dus de sheet ook niet.
                            project["credits"] = item.get("splits") or []
                            entries.append({"project": project, "track": None,
                                            "title": item["title"]})
                    elif item["kind"] == "audio":
                        entries.append({"project": None,
                                        "track": {"title": item["title"],
                                                  "path": item["path"], "mtime": None},
                                        "title": item["title"],
                                        # Ook een bounce heeft splits op de kaart;
                                        # de sheet moet dezelfde regels tellen.
                                        "credits": item.get("splits") or []})
            elif payload.get("album_id"):
                try:
                    album = indexer.music_album(conn, int(payload["album_id"]))
                except (TypeError, ValueError):
                    album = None
                if album is None:
                    raise ValueError("that album is not in your music (any more)")
                if not str(payload.get("name") or "").strip():
                    name = album["name"][:60]
                for track in album["tracks"]:
                    entries.append({"project": None, "track": track,
                                    "title": track["title"] or track["name"]})
            else:
                for pid in ids:
                    project = indexer.get_project(conn, pid)
                    if project is not None:
                        project["credits"] = indexer.project_credits(conn, pid)["credits"]
                        entries.append({"project": project, "track": None, "title": ""})
        if not entries:
            raise ValueError("there is nothing to export yet")
        export_dir = settings.get("export_dir") or ""
        if not export_dir or not os.path.isdir(export_dir):
            raise ValueError("choose an export folder first (Settings → Sharing)")
        folder = os.path.join(os.path.realpath(export_dir),
                              f"release-{delivery.clean_name(name)}")
        os.makedirs(folder, exist_ok=True)

        def render_path(project: dict) -> str:
            render = project.get("linked_render") or project.get("preview") or ""
            if not render:
                return ""
            path = render if os.path.isabs(render) else os.path.join(project["dir"], render)
            return path if os.path.isfile(path) else ""

        copy_audio = payload.get("copy_audio") is True or _flag(payload, "copy_audio")
        audio_dir = os.path.join(folder, "audio")
        copied = 0
        audio_bytes = 0
        without_render = 0
        audio_errors: list[dict] = []
        used_audio_names: set[str] = set()
        rows = []
        for index, entry in enumerate(entries, start=1):
            project = entry.get("project")
            track = entry.get("track") or {}
            if project:
                render = render_path(project)
                title = project.get("title") or project.get("name") or f"track {index}"
                row = {
                    "title": title,
                    "bpm": project.get("tempo") or "",
                    "kind": "Logic Pro" if project.get("kind") == "logic" else "FL Studio",
                    "category": project.get("category") or "",
                    "genre": project.get("genre") or "",
                    "label": labels.get(project.get("label_id"), ""),
                    "samples": project.get("samples_total") or 0,
                    "missing": project.get("samples_missing") or 0,
                    "modified": project.get("mtime") or 0,
                    "path": project.get("path") or "",
                }
            else:
                source = track.get("path") or ""
                render = source if source and os.path.isfile(source) else ""
                title = (entry.get("title") or track.get("title") or track.get("name")
                         or f"track {index}")
                row = {
                    "title": title,
                    "bpm": "",
                    "kind": "Audio",
                    "category": "",
                    "genre": "",
                    "label": "",
                    "samples": 0,
                    "missing": 0,
                    "modified": track.get("mtime") or 0,
                    "path": source,
                }
            audio = ""
            if not render:
                without_render += 1
            elif copy_audio:
                stem = f"{index:02d} - {delivery.clean_name(str(title))}"
                extension = os.path.splitext(render)[1]
                filename = f"{stem}{extension}"
                suffix = 2
                while filename in used_audio_names:
                    filename = f"{stem} ({suffix}){extension}"
                    suffix += 1
                used_audio_names.add(filename)
                temp = os.path.join(audio_dir, f".{os.getpid()}-{filename}.part")
                try:
                    os.makedirs(audio_dir, exist_ok=True)
                    # APFS is hoofdletterongevoelig: schrijf eerst naar een
                    # tijdelijke naam en ruim de oude spelling op, zodat een
                    # titelwijziging die alleen de hoofdletters raakt de nieuwe
                    # naam in audio/ zet en niet de oude laat staan.
                    shutil.copy2(render, temp)
                    for other in os.listdir(audio_dir):
                        if other != filename and other.casefold() == filename.casefold():
                            try:
                                os.remove(os.path.join(audio_dir, other))
                            except OSError:
                                pass
                    os.replace(temp, os.path.join(audio_dir, filename))
                    audio = f"audio/{filename}"
                    copied += 1
                    try:
                        audio_bytes += os.path.getsize(os.path.join(audio_dir, filename))
                    except OSError:
                        pass
                except OSError as exc:
                    audio_errors.append({"path": render, "reason": str(exc)})
                    try:
                        os.remove(temp)
                    except OSError:
                        pass
            row["audio"] = audio
            row["render"] = render
            rows.append(row)
        # Een her-export mag geen oude trackkopieën laten staan; alleen wat deze
        # ronde geschreven is (of door de gebruiker zelf in audio/ is gezet) blijft.
        # Ook een catalogus-export zonder kopieën laat geen oude tracks staan:
        # wat niet in deze export zit, is van een vorige ronde.
        removed_audio = remove_stale_release_audio(audio_dir, used_audio_names)
        columns = ("title", "bpm", "kind", "category", "genre", "label",
                   "samples", "missing", "modified", "audio", "render", "path")
        csv_path = os.path.join(folder, "catalog.csv")
        with open(csv_path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(columns), extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        json_path = os.path.join(folder, "catalog.json")
        with open(json_path, "w", encoding="utf-8") as handle:
            json.dump({"name": name, "count": len(rows),
                       "exported_at": time.time(), "projects": rows},
                      handle, ensure_ascii=False, indent=2)
        page = os.path.join(folder, "catalog.html")
        escape = htmllib.escape
        items = []
        for row in rows:
            if row["audio"]:
                audio = (f'<audio controls preload="none" src="{escape(quote(row["audio"]))}"></audio>')
            elif row["render"]:
                audio = (f'<audio controls preload="none" src="file://{escape(row["render"])}"></audio>')
            else:
                audio = '<span class="none">no render</span>'
            items.append(
                "<tr>"
                f'<td><b>{escape(str(row["title"]))}</b><br><small>{escape(row["path"])}</small></td>'
                f'<td>{escape(str(row["bpm"]))}</td>'
                f'<td>{escape(row["kind"])}</td>'
                f'<td>{escape(row["label"])}</td>'
                f'<td>{row["samples"]}'
                + (f' <span class="warn">{row["missing"]} missing</span>' if row["missing"] else "")
                + f'</td><td>{audio}</td></tr>'
            )
        with open(page, "w", encoding="utf-8") as handle:
            handle.write(
                "<!doctype html><meta charset=\"utf-8\">"
                f"<title>{escape(name)}</title>"
                "<style>body{font:14px/1.5 system-ui,sans-serif;margin:32px;background:#111;color:#eee}"
                "table{border-collapse:collapse;width:100%}td,th{padding:8px;border-bottom:1px solid #333;"
                "text-align:left;vertical-align:top}small{color:#888}.warn{color:#e0a030}"
                ".none{color:#777}</style>"
                f"<h1>{escape(name)}</h1><p>{len(rows)} projects · exported by DAWScanner</p>"
                "<table><thead><tr><th>Project</th><th>BPM</th><th>Kind</th><th>Label</th>"
                "<th>Samples</th><th>Render</th></tr></thead><tbody>"
                + "".join(items) + "</tbody></table>"
                '<p><small>Players use the audio/ copies when they are there; otherwise they '
                "point at the renders on this computer. Your originals were not moved.</small></p>"
            )
        sheet_projects = [entry["project"] if entry.get("project")
                          else {"title": entry.get("title") or "", "kind": "audio",
                                "credits": entry.get("credits") or []}
                          for entry in entries]
        sheet_path = releases.write_sheet(folder, name, plan, sheet_projects)
        files = [csv_path, json_path, page, sheet_path]
        if plan is not None:
            release_path = os.path.join(folder, "release.json")
            with open(release_path, "w", encoding="utf-8") as handle:
                json.dump({"name": name, "created": time.time(),
                           "distributor": plan, "projects": rows},
                          handle, ensure_ascii=False, indent=2)
            files.append(release_path)
        return {"ok": True, "folder": folder, "count": len(rows), "files": files,
                "distributor": plan, "copied": copied, "removed_audio": removed_audio,
                "audio_bytes": audio_bytes, "without_render": without_render,
                "audio_errors": audio_errors}

    def _release_item(self, item: dict) -> dict:
        """Voeg de deadline en trackstatus toe zonder de planning zelf te wijzigen."""
        item = dict(item)
        plan = None
        warnings = []
        try:
            plan = releases.plan(item["distributor"], item["release_date"])
        except releases.ReleaseError as exc:
            warnings.append(str(exc))
        item["plan"] = plan
        item["deadline"] = plan["deadline"] if plan else ""
        item["days_left"] = plan["days_left"] if plan else None
        item["warnings"] = warnings + (plan["warnings"] if plan else [])
        item["distributor_name"] = plan["name"] if plan else item["distributor"]
        return item

    def release_agenda(self) -> dict:
        with self.session() as conn:
            items = indexer.release_plans(conn)
        return {"items": [self._release_item(item) for item in items]}

    def create_release_plan(self, payload: dict) -> dict:
        releases.plan(payload.get("distributor"), payload.get("release_date"))
        with self.session() as conn:
            item = indexer.create_release_plan(conn, payload)
        return self._release_item(item)

    def update_release_plan(self, release_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            current = indexer.release_plan(conn, release_id)
            if current is None:
                return None
            releases.plan(payload.get("distributor", current["distributor"]),
                          payload.get("release_date", current["release_date"]))
            item = indexer.update_release_plan(conn, release_id, payload)
        return self._release_item(item) if item else None

    def release_cover_path(self, release_id: int) -> str | None:
        with self.session() as conn:
            return indexer.release_cover_path(conn, release_id)

    def set_release_cover(self, release_id: int, payload: dict) -> dict | None:
        """Koppel een hoes aan een release (kiezer of pad), of haal hem weg."""
        payload = payload or {}
        if payload.get("clear"):
            path = None
        else:
            path = str(payload.get("path") or "").strip()
            if path:
                path = os.path.expanduser(path)
            else:
                if not self._picker_lock.acquire(blocking=False):
                    raise PickerBusy("a file picker is already open")
                try:
                    path = pick_file_dialog(COVER_PICKER_TITLE, MUSIC_IMAGE_PICKER_TYPES, "Image") or ""
                finally:
                    self._picker_lock.release()
                if not path:
                    return {"cancelled": True}
        with self.session() as conn:
            item = indexer.set_release_cover(conn, release_id, path)
        if item is None:
            return None
        return {"cancelled": False, "release": self._release_item(item)}

    def delete_release_plan(self, release_id: int) -> bool:
        with self.session() as conn:
            return indexer.delete_release_plan(conn, release_id)

    def add_release_item(self, release_id: int, payload: dict) -> dict | None:
        """Zet een project of een bounce op een geplande release."""
        with self.session() as conn:
            return indexer.add_release_item(conn, release_id, payload)

    def update_release_item(self, release_id: int, item_id: int, payload: dict) -> dict | None:
        """Verzet de fase van een nummer of schuif het in de tracklist."""
        with self.session() as conn:
            return indexer.update_release_item(conn, release_id, item_id, payload)

    def remove_release_item(self, release_id: int, item_id: int) -> dict | None:
        with self.session() as conn:
            return indexer.remove_release_item(conn, release_id, item_id)

    def replace_release_splits(self, release_id: int, item_id: int,
                               payload: dict) -> dict | None:
        """De makers en aandelen van één nummer in één keer opslaan."""
        with self.session() as conn:
            return indexer.replace_release_splits(conn, release_id, item_id, payload)

    def release_profiles(self) -> dict:
        """De distributeurs en de BumaStemra-uitleg voor de release-dialoog."""
        return releases.profiles()

    def open_release_link(self, payload: dict) -> dict:
        """Open de uploadpagina van een distributeur (of BumaStemra) in de browser.

        Alleen adressen uit het profielbestand komen hierlangs; een pad uit de
        aanvraag wordt nooit als URL geopend.
        """
        slug = str(payload.get("distributor") or "").strip().lower()
        if slug in ("buma", "bumastemra"):
            name, url = releases.BUMA["name"], releases.BUMA["works_url"]
        else:
            profile = releases.profile(slug)
            if profile is None:
                raise ValueError("choose a distributor")
            name, url = profile["name"], profile["url"]
        open_external(url)
        return {"ok": True, "name": name, "url": url}

    def export_zip_path(self, payload: dict) -> str:
        """Een bestaand zip-bestand direct in de ingestelde exportmap.

        Zowel WeTransfer, de Finder als de Tailscale-verzending gebruiken deze
        controle, zodat geen van die knoppen een willekeurig pad op de computer
        kan openen of versturen.
        """
        with self.session() as conn:
            export_dir = indexer.get_settings(conn)["export_dir"]
        path = os.path.realpath(os.path.expanduser(str(payload.get("path") or "")))
        folder = os.path.realpath(export_dir) if export_dir else ""
        if (not folder or not path.lower().endswith(".zip")
                or os.path.dirname(path) != folder or not os.path.isfile(path)):
            raise ValueError("make the zip first; it is not in the export folder (any more)")
        return path

    def send_with_wetransfer(self, payload: dict) -> dict:
        """WeTransfer openen met het adres van de ontvanger klaar op het klembord.

        De browser mag een bestandsveld niet zelf vullen; daarom staat de zip in
        de Finder geselecteerd en kan hij direct naar de pagina gesleept worden.
        Waar Safari of Chrome het toestaat, vult DAWScanner ook het "Email to"-veld
        alvast in.
        """
        path = self.export_zip_path(payload)
        email = str(payload.get("email") or "").strip()
        if not looks_like_email(email):
            raise ValueError("enter the email address where WeTransfer should send it")
        open_external(WETRANSFER_URL)
        reveal_file(path)
        filled = False
        if sys.platform == "darwin":
            time.sleep(0.8)
            filled = _wetransfer_fill_email(email)
        copied = copy_to_clipboard(email)
        return {"ok": True, "path": path, "url": WETRANSFER_URL, "email": email,
                "filled": filled, "copied": copied}

    def reveal_export(self, payload: dict) -> dict:
        """Laat een zip uit de exportmap in de Finder/Verkenner zien."""
        path = self.export_zip_path(payload)
        reveal_file(path)
        return {"ok": True, "path": path}

    def reveal_export_folder(self) -> dict:
        """Open de exportmap zelf, waar de zips klaarstaan."""
        with self.session() as conn:
            export_dir = indexer.get_settings(conn)["export_dir"]
        if not export_dir or not os.path.isdir(export_dir):
            raise ValueError("choose an export folder first (Settings → Sharing)")
        open_folder(export_dir)
        return {"ok": True, "path": export_dir}

    def open_render_folder(self) -> dict:
        """Open de map waar je renders heen gaan: je eigen keuze, anders de eigen map van DAWScanner."""
        folder = self._render_dest() or render_jobs.render_dir(self.db_path)
        os.makedirs(folder, exist_ok=True)
        if not os.path.isdir(folder):
            raise ValueError("that folder for your renders does not exist")
        open_folder(folder)
        return {"ok": True, "path": folder}

    def reveal_release_folder(self, payload: dict) -> dict:
        """Open de releasemap die net is geschreven.

        Alleen een map die direct onder de ingestelde exportmap ligt; een pad uit
        de aanvraag wordt nooit zomaar geopend.
        """
        with self.session() as conn:
            export_dir = indexer.get_settings(conn)["export_dir"]
        root = os.path.realpath(export_dir) if export_dir else ""
        folder = os.path.realpath(str(payload.get("folder") or ""))
        if (not root or not os.path.isdir(root) or not os.path.isdir(folder)
                or os.path.dirname(folder) != root):
            raise ValueError("that is not a release folder in your export folder")
        open_folder(folder)
        return {"ok": True, "folder": folder}

    # -- muziekalbums en gedeelde muziek -----------------------------------
    def music_page(self, params: dict | None = None) -> dict:
        """De albums, de ontvangen pakketten en alles wat je ooit toevoegde."""
        params = params or {}
        with self.session() as conn:
            album_list = indexer.music_albums(conn)
            pack_list = indexer.music_packs(conn)
            counts = indexer.music_counts(conn)
            library = indexer.music_library(conn)
            inbox_dir = indexer.get_settings(conn)["inbox_dir"] or inbox.default_inbox()
            album = None
            pack = None
            raw_album = str(params.get("album") or "").strip()
            if raw_album.isdigit():
                album = indexer.music_album(conn, int(raw_album))
            raw_pack = str(params.get("pack") or "").strip()
            if raw_pack.isdigit():
                pack = indexer.music_pack(conn, int(raw_pack))
            if album is None and album_list:
                album = indexer.music_album(conn, album_list[0]["id"])
            if pack is None and pack_list:
                pack = indexer.music_pack(conn, pack_list[0]["id"])
        return {
            "albums": album_list, "album": album, "packs": pack_list, "pack": pack,
            "library": library, "counts": counts, "inbox": inbox_dir,
        }

    def create_music_album(self, payload: dict) -> dict:
        with self.session() as conn:
            return indexer.create_music_album(conn, payload)

    def update_music_album(self, album_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            return indexer.update_music_album(conn, album_id, payload)

    def delete_music_album(self, album_id: int) -> dict | None:
        """Verwijder het album en ruim ontvangen audio op die nergens meer bij hoort.

        Een album heeft geen eigen map, maar de tracks kunnen uit ontvangen
        pakketten komen. Na het verwijderen wordt daarom alleen de map van die
        tracks opgeruimd; wat nog door een ander album of pakket gebruikt wordt
        blijft staan.
        """
        root = os.path.join(self.inbox_dir(), "Albums")
        with self.session() as conn:
            album = indexer.music_album(conn, album_id)
            if album is None:
                return None
            folders = sorted({
                os.path.dirname(str(track.get("path") or ""))
                for track in album.get("tracks") or [] if track.get("path")
            })
            if not indexer.delete_music_album(conn, album_id):
                return None
            counts = {"removed": 0, "folders": 0}
            for folder in folders:
                part = indexer.prune_shared_audio(conn, root, folder)
                counts["removed"] += part["removed"]
                counts["folders"] += part["folders"]
            return {"deleted": True, **counts}

    def add_music_tracks(self, album_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            return indexer.add_tracks_to_album(conn, album_id, payload.get("track_ids") or [])

    def remove_music_track(self, album_id: int, track_id: int) -> dict | None:
        with self.session() as conn:
            return indexer.remove_track_from_album(conn, album_id, track_id)

    def move_music_track(self, album_id: int, payload: dict) -> dict | None:
        try:
            track_id = int(payload.get("track_id"))
            delta = 1 if int(payload.get("delta", 0)) > 0 else -1
        except (TypeError, ValueError):
            raise ValueError("that is not a track") from None
        with self.session() as conn:
            return indexer.move_album_track(conn, album_id, track_id, delta)

    def pick_music_for_album(self, album_id: int) -> dict | None:
        """Kies meerdere audiobestanden en zet ze achteraan dit album."""
        with self.session() as conn:
            if indexer.music_album(conn, album_id) is None:
                return None
        if not self._picker_lock.acquire(blocking=False):
            raise PickerBusy("a file picker is already open")
        try:
            paths = pick_files_dialog(ALBUM_PICKER_TITLE, MUSIC_PICKER_TYPES, "Audio")
        finally:
            self._picker_lock.release()
        if not paths:
            return {"cancelled": True}
        added = []
        errors = []
        with self.session() as conn:
            for path in paths:
                try:
                    added.append(indexer.music_add_track(conn, path)["id"])
                except ValueError as exc:
                    errors.append(str(exc))
            album = indexer.add_tracks_to_album(conn, album_id, added)
        if added:
            self._analyse_later()
        return {"cancelled": False, "added": len(added), "errors": errors, "album": album}

    def _analyse_later(self) -> None:
        """Nieuwe muziek: BPM en toonsoort op de achtergrond (een eigen proces)."""
        try:
            self.keys.start()
        except Exception:  # noqa: BLE001 - de analyse is een extra
            pass

    def share_music_album(self, album_id: int, payload: dict) -> dict | None:
        """Zip het album naar de exportmap, klaar voor WeTransfer."""
        with self.session() as conn:
            album = indexer.music_album(conn, album_id)
            settings = indexer.get_settings(conn)
        if album is None:
            return None
        # De afzender kiest het per keer; zonder keuze geldt de standaard uit
        # Instellingen → Delen.
        allow_edit = bool(payload.get("allow_edit", settings["share_allow_edit"]))
        result = albums.build(
            album, settings["export_dir"], sender=settings["share_name"],
            message=str(payload.get("message") or ""), allow_edit=allow_edit,
        )
        return {"id": album_id, **result}

    def receive_music_album(self, payload: dict) -> dict | None:
        """Pak een ontvangen muziekzip uit als pakket onder Gedeeld met jou.

        Het wordt expres geen album: je luistert eerst, en bepaalt zelf of je
        de nummers in een bestaand album zet of er een nieuw album van maakt.
        """
        path = str(payload.get("path") or "").strip()
        if not path:
            if not self._picker_lock.acquire(blocking=False):
                raise PickerBusy("a file picker is already open")
            try:
                path = pick_file_dialog(ALBUM_ZIP_PICKER_TITLE, ("zip",), "Zip") or ""
            finally:
                self._picker_lock.release()
            if not path:
                return None
        return self._receive_album_zip(os.path.expanduser(path))

    def _receive_album_zip(self, zip_path: str) -> dict:
        """Pak een ontvangen muziekzip uit en zet hem als pakket in de index.

        Dezelfde weg voor een zip die je zelf opent en voor een pakket dat een
        andere DAWScanner over Tailscale stuurt; die roept dit rechtstreeks aan.
        """
        result = albums.receive(zip_path, os.path.join(self.inbox_dir(), "Albums"))
        with self.session() as conn:
            pack = indexer.create_music_pack(conn, {
                "name": result["name"], "artist": result["artist"], "note": result["note"],
                "from_name": result["from"], "folder": result["folder"],
                "allow_edit": result.get("allow_edit"),
                "created_at": result["created"],
            })
            track_ids = []
            for track in result["tracks"]:
                track_ids.append(indexer.music_add_track(
                    conn, track["path"], track["title"], track["artist"])["id"])
            result["pack"] = indexer.add_tracks_to_pack(conn, pack["id"], track_ids)
            result["counts"] = indexer.music_counts(conn)
        self.invalidate_stats()
        self._analyse_later()
        return result

    def create_album_from_pack(self, pack_id: int) -> dict | None:
        """Maak in één keer een album van alles wat iemand je stuurde."""
        with self.session() as conn:
            pack = indexer.music_pack(conn, pack_id)
            if pack is None:
                return None
            album = indexer.create_music_album(conn, {
                "name": pack["name"], "artist": pack["artist"], "note": pack["note"],
                "from_name": pack["from_name"],
            })
            album = indexer.add_tracks_to_album(
                conn, album["id"], [track["id"] for track in pack["tracks"]])
        return {"pack": pack, "album": album}

    def share_music_selection(self, payload: dict) -> dict:
        """Zip de nummers die je aanvinkte, zonder er eerst een album van te maken."""
        try:
            track_ids = [int(value) for value in (payload.get("track_ids") or [])]
        except (TypeError, ValueError):
            raise ValueError("that is not a track") from None
        if not track_ids:
            raise ValueError("select at least one song")
        with self.session() as conn:
            settings = indexer.get_settings(conn)
            tracks = []
            for track_id in track_ids:
                track = indexer.music_track(conn, track_id)
                if track is not None:
                    tracks.append(track)
        if not tracks:
            raise ValueError("those songs are not in your music (any more)")
        name = str(payload.get("name") or "").strip()[:120] or "Selection"
        artist = str(payload.get("artist") or "").strip()[:160] or settings["share_name"]
        allow_edit = bool(payload.get("allow_edit", settings["share_allow_edit"]))
        return albums.build(
            {
                "name": name, "artist": artist,
                "note": str(payload.get("note") or ""),
                "tracks": tracks,
            },
            settings["export_dir"], sender=settings["share_name"],
            message=str(payload.get("message") or ""), allow_edit=allow_edit,
        )

    def reveal_music_pack(self, pack_id: int) -> dict | None:
        with self.session() as conn:
            pack = indexer.music_pack(conn, pack_id)
        if pack is None:
            return None
        folder = pack.get("folder") or ""
        if not folder or not os.path.isdir(folder):
            raise ValueError("that folder is not on this disk (any more)")
        reveal_file(folder)
        return {"id": pack_id, "path": folder}

    def forget_music_pack(self, pack_id: int) -> dict | None:
        """Haal een gedeeld album uit de index én van deze computer.

        De uitgepakte audio in de ontvangstmap verdwijnt mee, behalve wat je
        zelf al in een album hebt gezet.
        """
        root = os.path.join(self.inbox_dir(), "Albums")
        with self.session() as conn:
            pack = indexer.music_pack(conn, pack_id)
            folder = str((pack or {}).get("folder") or "")
            if not indexer.delete_music_pack(conn, pack_id):
                return None
            return {"deleted": True, **indexer.prune_shared_audio(conn, root, folder)}

    # Een ontvangen album aanpassen mag alleen als de afzender het toestond;
    # de indexer weigert het anders met een PermissionError.
    def update_music_pack(self, pack_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            return indexer.update_music_pack(conn, pack_id, payload)

    def move_music_pack_track(self, pack_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            return indexer.move_pack_track(conn, pack_id, payload)

    def remove_music_pack_track(self, pack_id: int, track_id: int) -> dict | None:
        with self.session() as conn:
            return indexer.remove_track_from_pack(conn, pack_id, track_id)

    def music_audio_path(self, track_id: int) -> str | None:
        with self.session() as conn:
            track = indexer.music_track(conn, track_id)
        return track["path"] if track else None

    # -- materiaal bij een album: hoes, video's, notities, whiteboard ------
    def add_music_assets(self, album_id: int, payload: dict) -> dict | None:
        """Kies een hoes of video's en hang ze aan het album.

        De bestanden worden niet gekopieerd: het album onthoudt waar ze staan,
        net als bij een track.
        """
        payload = payload or {}
        kind = str(payload.get("kind") or "cover").strip().lower()
        if kind not in ("cover", "video"):
            raise ValueError("choose a cover image or a video")
        raw_path = str(payload.get("path") or "").strip()
        if raw_path:
            paths = [os.path.expanduser(raw_path)]
        else:
            if not self._picker_lock.acquire(blocking=False):
                raise PickerBusy("a file picker is already open")
            try:
                if kind == "cover":
                    paths = pick_file_dialog(COVER_PICKER_TITLE, MUSIC_IMAGE_PICKER_TYPES, "Image") or []
                else:
                    paths = pick_files_dialog(VIDEO_PICKER_TITLE, MUSIC_VIDEO_PICKER_TYPES, "Video") or []
            finally:
                self._picker_lock.release()
            if not paths:
                return {"cancelled": True}
        album = None
        errors: list[str] = []
        added = 0
        with self.session() as conn:
            if indexer.music_album(conn, album_id) is None:
                return None
            for path in paths:
                try:
                    album = indexer.music_add_asset(conn, album_id, kind, path)
                    added += 1
                except ValueError as exc:
                    errors.append(str(exc))
        if not added:
            raise ValueError(errors[0] if errors else "that file could not be added")
        return {"cancelled": False, "added": added, "errors": errors, "album": album}

    def remove_music_asset(self, album_id: int, asset_id: int) -> dict | None:
        with self.session() as conn:
            return indexer.music_remove_asset(conn, album_id, asset_id)

    def music_asset_path(self, asset_id: int) -> str | None:
        with self.session() as conn:
            asset = indexer.music_asset(conn, asset_id)
        if asset is None or not asset.get("exists"):
            return None
        return asset["path"]

    def add_music_note(self, album_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            return indexer.music_add_note(conn, album_id, str(payload.get("body") or ""))

    def update_music_note(self, note_id: int, payload: dict) -> dict | None:
        with self.session() as conn:
            return indexer.music_update_note(conn, note_id, str(payload.get("body") or ""))

    def delete_music_note(self, note_id: int) -> dict | None:
        with self.session() as conn:
            return indexer.music_delete_note(conn, note_id)

    def save_music_board(self, album_id: int, payload: dict) -> dict | None:
        board = (payload or {}).get("board", payload)
        with self.session() as conn:
            return indexer.music_save_board(conn, album_id, board)

    def search_music(self, params: dict | None = None) -> dict:
        """Zoek audio op naam, in je muziekkraam en in de audio-index."""
        term = str((params or {}).get("q") or "")
        with self.session() as conn:
            return indexer.music_search(conn, term)

    def add_music_file(self, album_id: int, payload: dict) -> dict | None:
        """Zet een gevonden audiobestand uit de index in een album."""
        payload = payload or {}
        path = str(payload.get("path") or "").strip()
        with self.session() as conn:
            if indexer.music_album(conn, album_id) is None:
                return None
            if not path:
                audio_id = payload.get("audio_id")
                try:
                    audio_id = int(audio_id)
                except (TypeError, ValueError):
                    raise ValueError("choose an audio file") from None
                row = conn.execute(
                    "SELECT path FROM audio_files WHERE id = ?", (audio_id,)
                ).fetchone()
                if row is None:
                    raise ValueError("that audio file is not in the index (any more)")
                path = row["path"]
            track = indexer.music_add_track(conn, path)
            album = indexer.add_tracks_to_album(conn, album_id, [track["id"]])
        self._analyse_later()
        return album

    # -- direct delen via Tailscale ----------------------------------------
    def _peer_display_name(self) -> str:
        with self.session() as conn:
            return str(indexer.get_settings(conn)["share_name"] or "").strip()

    def peer_contacts(self) -> list[dict]:
        """De contacten waar een Tailscale-code bij staat.

        Eén adresboek voor alles: de kaart die je voor leveringen gebruikt,
        wijst ook de weg naar de andere DAWScanner.
        """
        with self.session() as conn:
            return indexer.contacts_with_peer(conn)

    def _peer_status(self) -> dict:
        """De stand van de ontvanger plus het contactenboekje erbij.

        De pagina pollt dit adres toch al, dus de contacten liften mee in
        plaats van een tweede verzoek per keer.
        """
        status = self.peers.status()
        status["contacts"] = self.peer_contacts()
        return status

    def peer_status(self) -> dict:
        return self._peer_status()

    def _peer_index_projects(self) -> list[dict]:
        """Wat deze DAWScanner over zijn eigen bibliotheek laat zien."""
        with self.session() as conn:
            return indexer.peer_index_rows(conn)

    def peer_catalog(self) -> dict:
        """De bibliotheek van de verbonden DAWScanner, zonder iets te bewaren.

        Elk project zegt erbij of het al in je eigen synced-lijst staat.
        """
        data = self.peers.pull_index()
        with self.session() as conn:
            synced = set(indexer.peer_synced_fingerprints(conn, data["name"]))
        projects = [{**item, "synced": str(item.get("fingerprint") or "") in synced}
                    for item in data["projects"] if isinstance(item, dict)]
        return {"name": data["name"], "projects": projects}

    def peer_sync(self, payload: dict | None = None) -> dict:
        """Bewaar de projecten die je uit de catalogus koos.

        Zonder keuze gebeurt er niets; ``all`` bewaart alles wat de andere
        DAWScanner heeft. Wat al in de lijst stond blijft staan.
        """
        data = self.peers.pull_index()
        payload = payload or {}
        if payload.get("all"):
            stored = indexer.replace_peer_projects(self.db_path, data["name"], data["projects"])
            return {**stored, "name": data["name"], "mode": "all"}
        chosen = [str(value) for value in payload.get("fingerprints") or [] if str(value)]
        if not chosen:
            raise ValueError("select the projects you want to sync")
        stored = indexer.save_peer_projects(self.db_path, data["name"], data["projects"], chosen)
        return {**stored, "name": data["name"], "mode": "selection"}

    def peer_forget_projects(self, payload: dict) -> dict:
        """Haal projecten uit de synced-lijst; de projecten zelf blijven bestaan."""
        payload = payload or {}
        if payload.get("all"):
            removed = indexer.remove_peer_projects(self.db_path)
        else:
            chosen = [str(value) for value in payload.get("fingerprints") or [] if str(value)]
            if not chosen:
                raise ValueError("choose what to remove")
            removed = indexer.remove_peer_projects(self.db_path, chosen)
        with self.session() as conn:
            left = len(indexer.peer_projects(conn))
        return {"removed": removed, "left": left}

    def peer_projects(self, params: dict) -> dict:
        query = str((params or {}).get("q") or "").strip()
        with self.session() as conn:
            return {"items": indexer.peer_projects(conn, query), "query": query}

    def peer_connect(self, payload: dict) -> dict:
        code = str(payload.get("code") or "").strip()
        if not code:
            raise ValueError("paste the code from the other producer")
        status = self.peers.connect(code)
        self._remember_contact(code, (status.get("peer") or {}).get("name"))
        return self._peer_status()

    def _remember_contact(self, code: str, name: str = "") -> None:
        """Onthoud waar je mee verbond, zodat het de volgende keer één klik is."""
        try:
            host, port, token = peers.parse_code(code)
        except peers.PeerError:
            return
        stored = f"{host}:{port}:{token}"
        label = str(name or "").strip()[:80] or host
        with self.session() as conn:
            if indexer.contact_for_peer(conn, stored) is not None:
                return
            # Staat de persoon al in het boek zonder code, dan vullen we die
            # kaart aan in plaats van een tweede keer dezelfde naam te zetten.
            match = indexer.contact_by_name(conn, label)
            if match is not None and not match.get("peer"):
                indexer.set_contact_peer(conn, match["id"], stored)
            else:
                indexer.create_contact(conn, {"name": label, "tailscale": stored})

    def peer_contact_save(self, payload: dict) -> dict:
        """Zet een code met een eigen naam in het contactenboekje (zonder te pingen)."""
        code = str(payload.get("code") or "").strip()
        if not code:
            raise ValueError("paste the code from the other producer")
        host, port, token = peers.parse_code(code)
        stored = f"{host}:{port}:{token}"
        name = str(payload.get("name") or "").strip()[:80] or host
        with self.session() as conn:
            existing = indexer.contact_for_peer(conn, stored)
            if existing is not None:
                indexer.update_contact(conn, existing["id"], {"name": name})
            else:
                indexer.create_contact(conn, {"name": name, "tailscale": stored})
        return self._peer_status()

    def peer_contact_forget(self, payload: dict) -> dict:
        """Haal de Tailscale-code van een kaart; de kaart zelf blijft staan.

        De code gaat mee terug in het antwoord, zodat de pagina hem met één klik
        terug kan zetten ("Undo"). Hij stond toch al op deze computer.
        """
        contact_id = _contact_id(payload)
        with self.session() as conn:
            contact = indexer.get_contact(conn, contact_id)
            code = indexer.contact_peer_code(conn, contact_id)
            if contact is None or not indexer.set_contact_peer(conn, contact_id, ""):
                raise ValueError("that contact is gone")
        status = self._peer_status()
        status["removed"] = {"id": contact_id, "name": contact["name"],
                             "code": code or ""}
        return status

    def peer_contact_connect(self, payload: dict) -> dict:
        """Verbind met een contact uit het boekje, zonder dat je de code nog hebt."""
        contact_id = _contact_id(payload)
        with self.session() as conn:
            code = indexer.contact_peer_code(conn, contact_id)
        if not code:
            raise ValueError("that contact has no Tailscale code")
        self.peers.connect(code)
        with self.session() as conn:
            indexer.set_contact_peer(conn, contact_id, code)
        return self._peer_status()

    def peer_forget(self) -> dict:
        self.peers.forget()
        return self._peer_status()

    def peer_send(self, payload: dict) -> dict:
        """Stuur een zip, een album of een project naar een andere DAWScanner."""
        self._connect_contact_for_send(payload)
        if payload.get("async"):
            return self.start_peer_send(payload)
        path, kind, title = self._peer_send_target(payload)
        sent = self.peers.send(path, kind=kind)
        if title:
            sent["title"] = title
        return sent

    def peer_contact_rename(self, payload: dict) -> dict:
        """Een contact een andere naam geven; de code blijft gewoon staan."""
        contact_id = _contact_id(payload)
        name = " ".join(str(payload.get("name") or "").split())[:80]
        if not name:
            raise ValueError("give that contact a name")
        with self.session() as conn:
            if indexer.update_contact(conn, contact_id, {"name": name}) is None:
                raise ValueError("that contact is gone")
        return self._peer_status()

    def peer_contacts_reachable(self, payload: dict) -> dict:
        """Per contact uit het boekje: antwoordt die DAWScanner nu echt?

        De kiezer toont een rondje per persoon. Dit vraagt het voor de hele
        lijst in één keer, met een korte time-out en een klein beetje parallel,
        zodat een lange lijst niet één voor één hoeft te wachten.
        """
        raw = payload.get("ids")
        ids: list[int] = []
        for item in raw if isinstance(raw, list) else []:
            try:
                ids.append(int(item))
            except (TypeError, ValueError):
                continue
        ids = ids[:MAX_CONTACT_PROBES]
        # "fresh": nu echt kijken in plaats van het antwoord van zo-even gebruiken.
        max_age = 0.0 if payload.get("fresh") else 20.0
        with self.session() as conn:
            codes = {contact_id: indexer.contact_peer_code(conn, contact_id)
                     for contact_id in ids}
        result: dict[str, dict] = {}
        pending = {contact_id: code for contact_id, code in codes.items() if code}
        if pending:
            with ThreadPoolExecutor(max_workers=min(6, len(pending))) as pool:
                jobs = {contact_id: pool.submit(self.peers.reachable_code, code, max_age)
                        for contact_id, code in pending.items()}
                for contact_id, job in jobs.items():
                    try:
                        result[str(contact_id)] = job.result()
                    except Exception:  # noqa: BLE001 - één kontakt mag de rest niet stoppen
                        result[str(contact_id)] = {"reachable": False,
                                                   "reason": "the check failed"}
        for contact_id in ids:
            result.setdefault(str(contact_id), {"reachable": False,
                                               "reason": "no Tailscale code yet"})
        return {"contacts": result}

    def _connect_contact_for_send(self, payload: dict) -> None:
        """Sturen naar iemand uit het contactenboekje: verbind eerst met zijn code.

        Zo hoef je niet eerst naar Gedeelde projecten om te verbinden: de code
        die je ooit bewaarde is genoeg. Zonder code blijft de bestaande
        verbinding staan en gaat de zip daarheen.
        """
        raw = payload.get("contact_id")
        if raw in (None, ""):
            return
        try:
            contact_id = int(raw)
        except (TypeError, ValueError):
            raise ValueError("that is not a contact") from None
        with self.session() as conn:
            code = indexer.contact_peer_code(conn, contact_id)
            if code:
                # Opnieuw bewaren stempelt het contact als "nu gebruikt", zodat
                # de mensen met wie je werkt bovenaan het boekje staan.
                indexer.set_contact_peer(conn, contact_id, code)
        if not code:
            raise ValueError("that contact has no Tailscale code (any more)")
        self.peers.connect(code)

    def peer_reachable(self) -> dict:
        return self.peers.peer_reachable()

    # -- live luisteren: geen zip, wel dezelfde lijn ----------------------
    def live_share(self, payload: dict) -> dict:
        """Zet de audio van één project live; de andere kant hoeft niets te halen."""
        path = str(payload.get("path") or "").strip()
        if not path:
            raise ValueError("which project do you want to share live?")
        if not os.path.exists(path):
            raise ValueError("that project is not on this disk (any more)")
        sources = live_audio_sources(path, live_sample_sources(self.db_path, path))
        if not sources:
            raise ValueError(
                "there is no audio to share live: this project has no render next "
                "to it and the index found no sample files that still exist"
            )
        clean = str(path).rstrip("/\\")
        project = {
            "title": os.path.splitext(os.path.basename(clean))[0],
            "name": os.path.basename(clean),
            "kind": "logic" if clean.lower().endswith(".logicx") else "flp",
        }
        self.peers.live_add(project, [{"path": file, "kind": kind}
                                     for file, kind in sources])
        return self.live_status()

    def live_stop(self, payload: dict) -> dict:
        share_id = str(payload.get("id") or "").strip()
        if not share_id:
            raise ValueError("which share do you want to stop?")
        if not self.peers.live_remove(share_id):
            raise ValueError("that project is not shared live (any more)")
        return self.live_status()

    def live_status(self) -> dict:
        """Wat je zelf deelt, en wat de andere DAWScanner deelt."""
        return {"mine": self.peers.live_list(), "peer": self.peers.live_remote()}

    def _peer_send_target(self, payload: dict) -> tuple[str, str, str]:
        """Welke zip gaat er weg, als wat, en onder welke titel?"""
        title = ""
        kind = str(payload.get("kind") or "")
        album_id = payload.get("album_id")
        project_id = payload.get("project_id")
        if project_id is not None:
            try:
                project_id = int(project_id)
            except (TypeError, ValueError):
                raise ValueError("that is not a project") from None
            with self.session() as conn:
                project = indexer.get_project(conn, project_id)
            if project is None:
                raise ValueError("project not found")
            # Zelfde standaard als het klaarzetten in de projectkaart: het
            # projectbestand en de render, niet de hele samplemap erbij.
            contents = payload.get("contents") or ["project", "render"]
            exported = self.export_project(project_id, {
                "contents": contents, "message": str(payload.get("message") or ""),
            })
            if exported is None:
                raise ValueError("project not found")
            path = exported["path"]
            title = str(project.get("title") or project.get("name") or exported["name"])
            kind = kind or str(project.get("kind") or "")
        elif album_id is not None:
            try:
                album_id = int(album_id)
            except (TypeError, ValueError):
                raise ValueError("that is not an album") from None
            with self.session() as conn:
                album = indexer.music_album(conn, album_id)
            if album is None:
                raise ValueError("album not found")
            # Dezelfde payload, zodat een gekozen "mag aanpassen" meegaat in
            # de zip die nu over Tailscale vertrekt.
            result = self.share_music_album(album_id, payload)
            if result is None:
                raise ValueError("album not found")
            path = result["path"]
            title = str(album.get("name") or result["name"])
            kind = kind or "album"
        else:
            path = self.export_zip_path(payload)
        return path, kind, title

    # -- een verzending op de achtergrond, met voortgang en een stopknop ----
    def start_peer_send(self, payload: dict) -> dict:
        peer = self.peers.connected_peer()
        if peer is None:
            raise ValueError("connect a DAWScanner first (paste their code under Direct via Tailscale)")
        path, kind, title = self._peer_send_target(payload)
        try:
            total = os.path.getsize(path)
        except OSError:
            total = 0
        job = {
            "id": os.urandom(6).hex(),
            "state": "sending",
            "sent": 0,
            "total": total,
            "name": os.path.basename(path),
            "title": title,
            "peer": str(peer.get("name") or "the other DAWScanner"),
            "error": "",
            "result": None,
            "cancel": threading.Event(),
            "at": time.time(),
        }
        with self._peer_lock:
            if any(other["state"] in ("sending", "cancelling")
                   for other in self.peer_jobs.values()):
                raise ValueError("a send is already running; wait for it or cancel it")
            self.peer_jobs[job["id"]] = job
            self._forget_old_peer_jobs()
        threading.Thread(target=self._run_peer_send, args=(job, path, kind),
                         name="dawscanner-peer-send", daemon=True).start()
        return self._peer_job_json(job)

    def _forget_old_peer_jobs(self) -> None:
        """Alleen de laatste paar afgeronde verzendingen blijven staan."""
        finished = [job for job in self.peer_jobs.values()
                    if job["state"] not in ("sending", "cancelling")]
        for job in finished[:-5]:
            self.peer_jobs.pop(job["id"], None)

    def _peer_job_json(self, job: dict) -> dict:
        total = int(job["total"] or 0)
        sent = int(job["sent"] or 0)
        return {
            "id": job["id"],
            "state": job["state"],
            "sent": sent,
            "total": total,
            "progress": round(sent / total, 3) if total else 0.0,
            "name": job["name"],
            "peer": job["peer"],
            "title": job["title"],
            "error": job["error"],
            "result": job["result"] or None,
        }

    def peer_job(self, job_id: str) -> dict:
        with self._peer_lock:
            job = self.peer_jobs.get(str(job_id))
            if job is None:
                raise ValueError("that send is not running (any more)")
            return self._peer_job_json(job)

    def cancel_peer_send(self, job_id: str) -> dict:
        with self._peer_lock:
            job = self.peer_jobs.get(str(job_id))
            if job is None:
                raise ValueError("that send is not running (any more)")
            if job["state"] == "sending":
                job["state"] = "cancelling"
                job["cancel"].set()
            return self._peer_job_json(job)

    def _run_peer_send(self, job: dict, path: str, kind: str) -> None:
        def progress(sent: int, total: int) -> None:
            job["sent"] = sent
            if total:
                job["total"] = total

        try:
            job["result"] = self.peers.send(path, kind=kind, progress=progress,
                                            cancel=job["cancel"])
            job["state"] = "done"
            job["sent"] = job["total"] or job["sent"]
        except Exception as exc:  # noqa: BLE001 - de kaart moet altijd een eindstand hebben
            if job["cancel"].is_set():
                job["state"] = "cancelled"
                job["error"] = ""
            elif isinstance(exc, ValueError):
                job["state"] = "error"
                job["error"] = str(exc)
            else:
                traceback.print_exc()
                job["state"] = "error"
                job["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            job["finished"] = time.time()

    # -- support: één rapport met alles wat een fout verklaart -------------- 
    def diagnostics(self) -> dict:
        """Versie, systeem, index en de laatste logregels in één antwoord."""
        log = self.log_path or ""
        return {
            "version": diagnostics.app_version(),
            "db": self.db_path,
            "log": log,
            "system": diagnostics.system_report(self.db_path, log),
            "report": diagnostics.report(self.db_path, log),
        }

    def diagnostics_report(self) -> str:
        log = self.log_path or ""
        return diagnostics.report(self.db_path, log)

    def log_client_error(self, payload: dict) -> dict:
        """Een fout uit de interface in hetzelfde log als de server schrijven.

        In een venster-app is er geen console, dus dit is het enige spoor van
        een fout die alleen in de browser optreedt.
        """
        message = str(payload.get("message") or "").strip()
        if not message:
            raise ValueError("a message is needed")
        stored = diagnostics.append_client_error(
            self.log_path or "", message,
            stack=str(payload.get("stack") or ""),
            url=str(payload.get("url") or ""),
        )
        return {"stored": stored}

    # -- gedeelde projecten: ontvangen en verzonden -------------------------
    def shared_overview(self) -> dict:
        """Wat je ontving van anderen en welke zips je zelf klaarmaakte.

        Ontvangen: projecten in de ontvangstmap, met de gegevens uit het
        manifest van de zip (van wie, wanneer, welke notitie). Verzonden: de
        zips in de exportmap, nieuwste eerst. Beide mappen zijn gewone mappen
        op schijf; er gaat niets door een cloud.
        """
        with self.session() as conn:
            settings = indexer.get_settings(conn)
            inbox_dir = settings["inbox_dir"] or inbox.default_inbox()
            rows = indexer.projects_under(conn, inbox_dir)
            # Het label van een ontvangen project, zodat je het hier ook kunt
            # indelen zonder eerst naar de hoofdlijst te gaan.
            labels = {mark["id"]: {"id": mark["id"], "name": mark["name"], "color": mark["color"]}
                      for mark in conn.execute("SELECT id, name, color FROM labels")}
            ids = [row["id"] for row in rows]
            label_of: dict[int, dict | None] = {}
            opens_of: dict[int, int] = {}
            if ids:
                marks = ",".join("?" for _ in ids)
                extra = {mark["id"]: mark for mark in conn.execute(
                    f"SELECT id, label_id, opens FROM projects WHERE id IN ({marks})", ids)}
                label_of = {pid: labels.get(mark["label_id"]) for pid, mark in extra.items()}
                opens_of = {pid: mark["opens"] or 0 for pid, mark in extra.items()}
        received = []
        for row in rows:
            info = inbox.shared_info(row["path"]) or {}
            received.append({
                "id": row["id"],
                "title": delivery.project_label(row),
                "name": row["name"],
                "kind": row["kind"] or "flp",
                "path": row["path"],
                "folder": os.path.dirname(row["path"].rstrip("/\\")),
                "mtime": row["mtime"],
                "has_render": bool(row["linked_render"] or row["preview"]),
                "from": info.get("from") or "",
                "message": info.get("message") or "",
                "shared_at": info.get("created") or "",
                "label": label_of.get(row["id"]),
                "opens": opens_of.get(row["id"], 0),
            })
        received.sort(key=lambda item: item["mtime"] or 0, reverse=True)
        sent = delivery.exports(settings["export_dir"])
        return {
            "inbox": inbox_dir,
            "export_dir": settings["export_dir"],
            "received": received,
            "sent": sent,
            "export_status": delivery.exports_status(settings["export_dir"]),
        }

    def language(self, accept_language: str = "") -> str:
        """De taal van de interface: wat je in Instellingen koos, anders die van je systeem."""
        with self.session() as conn:
            chosen = indexer.get_settings(conn)["language"]
        if chosen:
            return chosen
        first = (accept_language.split(",")[0] or "").strip().lower()
        return "nl" if first.startswith("nl") else "en"

    def localize_index(self, body: bytes, accept_language: str = "") -> bytes:
        """Zet de taal al in de pagina, zodat er bij het laden niets van taal wisselt."""
        lang = self.language(accept_language)
        return body.replace(b'<html lang="en">', f'<html lang="{lang}">'.encode(), 1)

    def inbox_dir(self) -> str:
        with self.session() as conn:
            return indexer.get_settings(conn)["inbox_dir"] or inbox.default_inbox()

    def receive_share(self, payload: dict) -> dict | None:
        """Pak een gedeeld project uit, zet de ontvangstmap in de index en scan.

        Geeft None als de bestandskiezer geannuleerd werd.
        """
        path = str(payload.get("path") or "").strip()
        if not path:
            if not self._picker_lock.acquire(blocking=False):
                raise PickerBusy("a file picker is already open")
            try:
                path = pick_file_dialog(ZIP_PICKER_TITLE, ("zip",), "Zip") or ""
            finally:
                self._picker_lock.release()
            if not path:
                return None
        return self._receive_shared_zip(os.path.expanduser(path))

    def _receive_shared_zip(self, zip_path: str) -> dict:
        """Pak een ontvangen projectzip uit, zet de ontvangstmap in de index en scan.

        Dezelfde weg voor een zip die je zelf opent en voor een project dat een
        andere DAWScanner over Tailscale stuurt.
        """
        target = self.inbox_dir()
        result = inbox.receive(zip_path, target)
        with self.session() as conn:
            settings = indexer.get_settings(conn)
            real = os.path.realpath(target)
            covered = any(
                real == os.path.realpath(root) or real.startswith(os.path.realpath(root).rstrip(os.sep) + os.sep)
                for root in settings["roots"]
            )
            if not covered:
                indexer.save_settings(conn, {"roots": settings["roots"] + [target]})
        result["scan_started"] = self.scanner.start("scan")
        result["inbox"] = target
        self.invalidate_stats()
        return result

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
        if target not in ("file", "folder", "reveal"):
            raise ValueError("unknown target")
        with self.session() as conn:
            row = conn.execute("SELECT path FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        if target == "reveal":
            # Het pad uit de index, nooit een pad van buitenaf: het bestand
            # geselecteerd in Finder/Verkenner, of een melding als het weg is.
            if not os.path.exists(row["path"]):
                raise LaunchError("the project is no longer at this location")
            reveal_file(row["path"])
            return {"id": project_id, "target": target}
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

    # -- maintenance: the index next to the disk ----------------------------
    def maintenance_page(self) -> dict:
        with self._maintenance_lock:
            return dict(self._maintenance_state)

    def start_maintenance(self) -> bool:
        if not self._maintenance_operation.acquire(blocking=False):
            return False
        with self._maintenance_lock:
            if self._maintenance_state["running"]:
                self._maintenance_operation.release()
                return False
            self._maintenance_state.update({
                "running": True,
                "error": None,
                "progress": {"done": 0, "total": 0, "phase": "projects"},
            })
        try:
            threading.Thread(target=self._run_maintenance, daemon=True).start()
        except RuntimeError as exc:
            self._maintenance_operation.release()
            with self._maintenance_lock:
                self._maintenance_state.update({"running": False, "error": str(exc)})
            return False
        return True

    def _maintenance_progress(self, done: int, total: int, phase: str) -> None:
        with self._maintenance_lock:
            self._maintenance_state["progress"] = {
                "done": done, "total": total, "phase": phase,
            }

    def _run_maintenance(self) -> None:
        try:
            try:
                with self.session() as conn:
                    report = maintenance.check(conn, self.db_path, self._maintenance_progress)
            except Exception as exc:  # noqa: BLE001 - de pagina toont de fout
                with self._maintenance_lock:
                    self._maintenance_state.update({
                        "running": False, "error": str(exc) or "the check failed",
                    })
                return
            with self._maintenance_lock:
                self._maintenance_state.update({
                    "running": False,
                    "error": None,
                    "report": report,
                    "checked_at": report["checked_at"],
                    "duration": report["duration"],
                    "progress": {"done": 0, "total": 0, "phase": "done"},
                })
        finally:
            self._maintenance_operation.release()

    def repair_maintenance(self, payload: dict) -> dict:
        # Een controle en een reparatie mogen elkaar nooit kruisen: de check
        # leest de schijf en de index, de reparatie schrijft ze.
        if not self._maintenance_operation.acquire(blocking=False):
            raise ValueError("another maintenance action is running")
        try:
            with self._maintenance_lock:
                if self._maintenance_state["running"]:
                    raise ValueError("the maintenance check is still running")
            action = str(payload.get("action") or "")
            # Een lopende opruimanalyse schrijft straks alle cleanup_items
            # opnieuw; een project vergeten tijdens die analyse zou dus weer
            # terugkomen. Daarom delen ze één operationele grens.
            cleanup_guard = action == "forget_projects"
            if cleanup_guard and not self._cleanup_operation.acquire(blocking=False):
                raise ValueError("the cleanup analysis is still running")
            try:
                if action == "clean_trash":
                    with self._trash_lock:
                        with self.session() as conn:
                            result = maintenance.repair(conn, self.db_path, action, payload)
                else:
                    with self.session() as conn:
                        result = maintenance.repair(conn, self.db_path, action, payload)
            finally:
                if cleanup_guard:
                    self._cleanup_operation.release()
            if action == "forget_projects" and result.get("project_ids"):
                gone = set(result["project_ids"])
                with self._cleanup_lock:
                    self._cleanup_state["items"] = [
                        item for item in self._cleanup_state["items"]
                        if item.get("project_id") not in gone
                    ]
            self.invalidate_stats()
            return result
        finally:
            self._maintenance_operation.release()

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
        if not self._cleanup_operation.acquire(blocking=False):
            return False
        with self._cleanup_lock:
            if self._cleanup_state["running"]:
                self._cleanup_operation.release()
                return False
            self._cleanup_state.update({
                "running": True, "done": 0, "total": 0, "current": "",
                "stale": False,
            })
        try:
            threading.Thread(target=self._run_cleanup, daemon=True).start()
        except RuntimeError:
            self._cleanup_operation.release()
            with self._cleanup_lock:
                self._cleanup_state["running"] = False
            return False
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
        finally:
            self._cleanup_operation.release()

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
        with self._trash_lock:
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
        roots: list[str] = []
        try:
            with self.session() as conn:
                settings = indexer.get_settings(conn)
                roots.extend(settings.get("roots") or [])
                roots.extend(settings.get("sample_roots") or [])
                for entry in cleanup.list_trash(self.db_path):
                    if entry.get("id") != batch:
                        continue
                    for item in entry.get("items") or []:
                        try:
                            project_id = int(item.get("project_id"))
                        except (TypeError, ValueError):
                            continue
                        row = conn.execute(
                            "SELECT dir FROM projects WHERE id = ?", (project_id,)
                        ).fetchone()
                        if row and row["dir"]:
                            roots.append(str(row["dir"]))
        except (sqlite3.Error, ValueError):
            pass
        with self._trash_lock:
            result = cleanup.restore(self.db_path, batch, payload.get("items"),
                                     allowed_roots=roots)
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
        with self._trash_lock:
            result = cleanup.purge(self.db_path, batch, payload.get("items"))
        trash = cleanup.list_trash(self.db_path)
        return {**result, "trash": trash, "trash_totals": cleanup.trash_totals(trash)}

    def empty_trash(self) -> dict:
        """Delete everything that is waiting in the trash."""
        with self._trash_lock:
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
        try:
            page_size = int((params or {}).get("page_size") or indexer.PAGE_SIZE)
        except (TypeError, ValueError):
            page_size = indexer.PAGE_SIZE
        # "Show all" haalt de lijst in brokken op; één brok is nooit groter dan
        # duizend, zodat een term die duizenden samples raakt de pagina niet laat
        # hangen en de teller klopt.
        page_size = max(1, min(page_size, 1000))
        with self.session() as conn:
            data = indexer.query_sound_matches(conn, term, page, page_size)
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

    def slow_plugins(self) -> dict:
        """Plugins die de engine overslaat omdat ze eerder hingen of te traag waren."""
        path = render_jobs.slow_plugins_path(self.db_path)
        try:
            with open(path, encoding="utf-8") as handle:
                names = [str(name) for name in json.load(handle) or []]
        except (OSError, ValueError):
            names = []
        return {"plugins": sorted(names)}

    def forget_slow_plugins(self, payload: dict) -> dict:
        """Een plugin (of alle) weer een kans geven bij de volgende render."""
        path = render_jobs.slow_plugins_path(self.db_path)
        name = str(payload.get("name") or "").casefold()
        names = [item for item in self.slow_plugins()["plugins"] if name and item != name]
        try:
            if names:
                with open(path + ".part", "w", encoding="utf-8") as handle:
                    json.dump(names, handle)
                os.replace(path + ".part", path)
            elif os.path.exists(path):
                os.remove(path)
        except OSError as exc:
            raise ValueError(f"could not save the list: {exc}") from None
        return {"plugins": names}

    def link_samples_auto(self) -> dict:
        """Ontbrekende samples zelf zoeken in de gebruikelijke mappen en koppelen."""
        with self.session() as conn:
            folders = indexer.sample_search_folders(indexer.get_settings(conn))
            if not folders:
                raise ValueError("no folder to search in: add a sample folder under Settings → Folders")
            result = indexer.link_samples_auto(conn, folders)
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
    server_version = "DAWScanner/1.0"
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

    def _send_text(self, text: str, filename: str) -> None:
        """Een tekstbestand als download, bijvoorbeeld het supportrapport."""
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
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

    # -- verzoekcontrole -------------------------------------------------------
    # De server luistert op een vaste poort op deze Mac. Elke webpagina die je
    # in een browser open hebt, kan daar verzoeken naartoe sturen. Een POST met
    # Content-Type text/plain gaat zonder CORS-preflight de deur door, dus
    # zonder deze controles kon een willekeurige site de prullenbak legen.
    def _host_allowed(self) -> bool:
        """Weer DNS-rebinding: alleen een IP-adres, localhost of een .local-naam.

        Bij rebinding wijst de domeinnaam van de aanvaller ineens naar
        127.0.0.1; de browser stuurt dan nog steeds die naam als Host mee.
        """
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return True  # geen Host-header: geen browser
        name = urlparse("//" + host).hostname or ""
        if name == "localhost" or name.endswith((".localhost", ".local")):
            return True
        try:
            ipaddress.ip_address(name)
        except ValueError:
            return False
        return True

    def _refuse_request(self, write: bool) -> bool:
        """Stuur een weigering als het verzoek niet van DAWScanner zelf komt.

        Geeft True terug als er al geantwoord is. Een browser zet bij elke
        POST, PUT, PATCH en DELETE vanaf een andere site een Origin-header;
        clients zonder browser (tests, curl) laten hem weg en mogen door.
        """
        if not self._host_allowed():
            self.close_connection = True
            self._error(403, "unknown host name")
            return True
        if not write:
            return False
        origin = self.headers.get("Origin")
        site = (self.headers.get("Sec-Fetch-Site") or "").lower()
        if (origin is not None and not self._same_origin()) or (
            origin is None and site in ("cross-site", "same-site")
        ):
            self.close_connection = True
            self._error(403, "requests from other websites are refused")
            return True
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        upload = (self.headers.get("X-DAWScanner-Upload") == "1"
                  and kind in ("application/octet-stream", "audio/wav", "audio/x-wav"))
        if length > 0 and kind != "application/json" and not upload:
            self.close_connection = True
            self._error(415, "send the body as application/json")
            return True
        return False

    def do_HEAD(self) -> None:
        self.do_GET()

    # -- GET ---------------------------------------------------------------
    def do_GET(self) -> None:
        if self._refuse_request(write=False):
            return
        parts = self._segments()
        query = parse_qs(urlparse(self.path).query)
        params = {key: values[-1] for key, values in query.items()}
        try:
            if parts[:1] == ["api"]:
                if parts == ["api", "state"]:
                    return self._send_json(self.app.state(params))
                if parts == ["api", "artists"]:
                    with self.app.session() as conn:
                        return self._send_json({"artists": artists.list_artists(conn)})
                if len(parts) == 3 and parts[:2] == ["api", "artists"]:
                    with self.app.session() as conn:
                        found = artists.profile(conn, parts[2])
                    if found is None:
                        return self._error(404, "no feedback from that artist yet")
                    return self._send_json(found)
                if parts == ["api", "keys"]:
                    return self._send_json(self.app.keys.status())
                if parts == ["api", "renders", "slow-plugins"]:
                    return self._send_json(self.app.slow_plugins())
                if parts == ["api", "renders"]:
                    return self._send_json(self.app.render_status())
                if parts == ["api", "plugins"]:
                    return self._send_json(self.app.installed_plugins(params.get("refresh") == "1"))
                if parts == ["api", "shared"]:
                    return self._send_json(self.app.shared_overview())
                if parts == ["api", "peers", "projects"]:
                    return self._send_json(self.app.peer_projects(params))
                if parts == ["api", "peers", "catalog"]:
                    try:
                        return self._send_json(self.app.peer_catalog())
                    except ValueError as exc:
                        return self._error(400, str(exc))
                if parts == ["api", "peers", "reachable"]:
                    return self._send_json(self.app.peer_reachable())
                if len(parts) == 4 and parts[:3] == ["api", "peers", "send"]:
                    return self._send_json(self.app.peer_job(parts[3]))
                if parts == ["api", "peers"]:
                    return self._send_json(self.app.peer_status())
                if parts == ["api", "live"]:
                    if params.get("refresh") == "1":
                        return self._send_json({"mine": self.app.peers.live_list(),
                                                "peer": self.app.peers.live_remote(max_age=0)})
                    return self._send_json(self.app.live_status())
                if (len(parts) == 5 and parts[:2] == ["api", "live"]
                        and parts[3] == "audio" and parts[4].isdigit()):
                    return self._serve_live_audio(parts[2], int(parts[4]))
                if parts == ["api", "music"]:
                    return self._send_json(self.app.music_page(params))
                if parts == ["api", "music", "search"]:
                    return self._send_json(self.app.search_music(params))
                if (len(parts) == 5 and parts[1] == "music" and parts[2] == "assets"
                        and parts[3].isdigit() and parts[4] == "file"):
                    path = self.app.music_asset_path(int(parts[3]))
                    if not path:
                        return self._error(404, "album file not found")
                    return self._serve_file(path, "album file not found")
                if (len(parts) == 5 and parts[1] == "music" and parts[2] == "tracks"
                        and parts[3].isdigit() and parts[4] == "audio"):
                    path = self.app.music_audio_path(int(parts[3]))
                    if not path:
                        return self._error(404, "music track not found")
                    return self._serve_file(path, "music track not found")
                if parts == ["api", "facets"]:
                    return self._send_json(self.app.facets(params))
                if parts == ["api", "projects"]:
                    return self._send_json(self.app.projects(params))
                if parts == ["api", "duplicates"]:
                    return self._send_json(self.app.duplicates(params))
                if parts == ["api", "random"]:
                    project = self.app.random_project(params)
                    return self._send_json({"project": project})
                if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                        and parts[3] == "tracks"):
                    try:
                        result = self.app.project_tracks(int(parts[2]))
                    except ValueError as exc:
                        return self._error(400, str(exc))
                    if result is None:
                        return self._error(404, "project not found")
                    return self._send_json(result)
                if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                        and parts[3] == "versions"):
                    result = self.app.project_versions(int(parts[2]))
                    if result is None:
                        return self._error(404, "project not found")
                    return self._send_json(result)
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
                if parts == ["api", "release", "profiles"]:
                    return self._send_json(self.app.release_profiles())
                if parts == ["api", "release", "agenda"]:
                    return self._send_json(self.app.release_agenda())
                if (len(parts) == 5 and parts[:3] == ["api", "release", "agenda"]
                        and parts[3].isdigit() and parts[4] == "cover"):
                    path = self.app.release_cover_path(int(parts[3]))
                    if not path:
                        return self._error(404, "release cover not found")
                    return self._serve_file(path, "release cover not found")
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
                if len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit() and parts[3] == "effects-audio":
                    path = self.app.effects_audio_path(int(parts[2]))
                    if not path:
                        return self._error(404, "no render with effects yet")
                    return self._serve_file(path, "no render with effects yet")
                if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                        and parts[3] == "ab"):
                    result = self.app.project_ab(int(parts[2]))
                    if result is None:
                        return self._error(404, "project not found")
                    return self._send_json(result)
                if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                        and parts[3] == "ab-audio"):
                    path = self.app.ab_audio_path(int(parts[2]), params.get("variant") or "wet")
                    if not path:
                        return self._error(404, "that version has not been rendered yet")
                    return self._serve_file(path, "that version has not been rendered yet")
                if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                        and parts[3] == "peaks"):
                    result = self.app.render_waveform(int(parts[2]))
                    if result is None:
                        return self._error(404, "project not found")
                    return self._send_json(result)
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
                if parts == ["api", "insights"]:
                    return self._send_json(self.app.insights())
                if parts == ["api", "samples", "usage"]:
                    return self._send_json(self.app.sample_usage(params))
                if parts == ["api", "samples", "missing"]:
                    return self._send_json(self.app.missing_samples(params))
                if parts == ["api", "lists"]:
                    return self._send_json(self.app.lists())
                if parts == ["api", "backups"]:
                    return self._send_json(self.app.backups())
                if parts == ["api", "cleanup"]:
                    return self._send_json(self.app.cleanup_page())
                if parts == ["api", "maintenance"]:
                    return self._send_json(self.app.maintenance_page())
                if len(parts) == 4 and parts[1] == "trash" and parts[3].isdigit():
                    path = self.app.trash_audio_path(parts[2], int(parts[3]))
                    if not path:
                        return self._error(404, "file is no longer in the trash")
                    return self._serve_file(path, "file is no longer in the trash")
                if parts == ["api", "sounds", "matches"]:
                    return self._send_json(self.app.sound_matches(params))
                if parts == ["api", "backup"]:
                    filename = time.strftime("dawscanner-backup-%Y-%m-%d.json")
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
                if parts in (["api", "diagnostics"], ["api", "diagnostics", "report"]):
                    # Het rapport noemt paden uit je bibliotheek: alleen deze computer.
                    if not is_loopback(self.client_address[0]):
                        return self._error(403, "the support report is only for this machine")
                    if parts[-1] == "report":
                        filename = f"dawscanner-report-{time.strftime('%Y-%m-%d')}.txt"
                        return self._send_text(self.app.diagnostics_report(), filename)
                    return self._send_json(self.app.diagnostics())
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
        if self._refuse_request(write=True):
            return
        parts = self._segments()
        self.app.invalidate_stats()
        try:
            payload = self._read_json()
        except ValueError as exc:
            return self._error(400, str(exc))
        try:
            if parts == ["api", "system", "sound-settings"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "request from another site refused")
                return self._send_json({"opened": open_sound_settings()})
            if parts == ["api", "client-log"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "logging only works on this machine")
                return self._send_json(self.app.log_client_error(payload))
            if parts == ["api", "scan"]:
                started = self.app.scanner.start()
                return self._send_json({"started": started, "scan": self.app.scanner.status()}, 202)
            if parts == ["api", "cleanup", "scan"]:
                if not self.app.start_cleanup():
                    return self._error(409, "the analysis is already running")
                return self._send_json({"started": True}, 202)
            if parts == ["api", "maintenance", "check"]:
                if not self.app.start_maintenance():
                    return self._error(409, "the maintenance check is already running")
                return self._send_json({"started": True}, 202)
            if parts == ["api", "maintenance", "repair"]:
                try:
                    return self._send_json(self.app.repair_maintenance(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
                except OSError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "release", "agenda"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "planning only works on this machine")
                try:
                    return self._send_json(self.app.create_release_plan(payload), 201)
                except ValueError as exc:
                    return self._error(400, str(exc))
            if (len(parts) == 5 and parts[:3] == ["api", "release", "agenda"]
                    and parts[3].isdigit() and parts[4] == "items"):
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "planning only works on this machine")
                try:
                    result = self.app.add_release_item(int(parts[3]), payload)
                except ValueError as exc:
                    return self._error(400, str(exc))
                if result is None:
                    return self._error(404, "release not found")
                return self._send_json(result, 201)
            if (len(parts) == 7 and parts[:3] == ["api", "release", "agenda"]
                    and parts[3].isdigit() and parts[4] == "items" and parts[6] == "splits"):
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "planning only works on this machine")
                try:
                    result = self.app.replace_release_splits(int(parts[3]), int(parts[5]),
                                                             payload)
                except ValueError as exc:
                    return self._error(400, str(exc))
                if result is None:
                    return self._error(404, "release or track not found")
                return self._send_json(result)
            if (len(parts) == 5 and parts[:3] == ["api", "release", "agenda"]
                    and parts[3].isdigit() and parts[4] == "cover"):
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "the file picker only works on this machine")
                try:
                    result = self.app.set_release_cover(int(parts[3]), payload)
                except PickerBusy as exc:
                    return self._error(409, str(exc))
                except PickerUnavailable as exc:
                    return self._error(501, str(exc))
                except PickerError as exc:
                    return self._error(500, str(exc))
                except ValueError as exc:
                    return self._error(400, str(exc))
                if result is None:
                    return self._error(404, "release not found")
                return self._send_json(result)
            if parts == ["api", "release", "export"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "exporting only works on this machine")
                try:
                    return self._send_json(self.app.export_release(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
                except OSError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "release", "open"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "opening a browser only works on this machine")
                try:
                    return self._send_json(self.app.open_release_link(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
                except LaunchUnavailable as exc:
                    return self._error(503, str(exc))
                except LaunchError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "release", "reveal"]:
                if not is_loopback(self.client_address[0]):
                    return self._error(403, "opening a folder only works on this machine")
                try:
                    return self._send_json(self.app.reveal_release_folder(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
                except LaunchUnavailable as exc:
                    return self._error(503, str(exc))
                except LaunchError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "samples", "link"]:
                return self._send_json(self.app.link_sample(payload))
            if parts == ["api", "samples", "auto"]:
                return self._send_json(self.app.link_samples_auto())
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
            if parts == ["api", "renders", "batch"]:
                return self._send_json(self.app.render_batch(payload), 202)
            if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                    and parts[3] == "peaks"):
                try:
                    result = self.app.save_waveform(int(parts[2]), payload)
                except ValueError as exc:
                    return self._error(400, str(exc))
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                    and parts[3] == "session"):
                try:
                    result = self.app.export_session(int(parts[2]))
                except ValueError as exc:
                    return self._error(409, str(exc))
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if parts == ["api", "duplicates", "trash"]:
                try:
                    return self._send_json(self.app.trash_duplicates(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
            if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                    and parts[3] == "stems"):
                status = self.app.render_project(int(parts[2]), {**payload, "stems": True, "force": True})
                if status is None:
                    return self._error(404, "project not found")
                return self._send_json(status, 202)
            if (len(parts) == 4 and parts[1] == "renders" and parts[2].isdigit()
                    and parts[3] == "reveal"):
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "opening a folder only works on this machine")
                try:
                    return self._send_json(self.app.reveal_render(int(parts[2])))
                except ValueError as exc:
                    return self._error(400, str(exc))
                except LaunchError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "keys", "detect"]:
                started = self.app.keys.start()
                return self._send_json({"started": started, **self.app.keys.status()}, 202)
            if parts == ["api", "renders", "slow-plugins", "forget"]:
                return self._send_json(self.app.forget_slow_plugins(payload))
            if parts == ["api", "renders", "stop"]:
                self.app.renders.stop()
                return self._send_json(self.app.render_status())
            if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                    and parts[3] == "effects"):
                status = self.app.effects_audio(int(parts[2]), start=bool(payload.get("start", True)))
                if status is None:
                    return self._error(404, "project not found")
                return self._send_json(status)
            if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                    and parts[3] == "render-audio"):
                status = self.app.render_project(int(parts[2]), payload)
                if status is None:
                    return self._error(404, "project not found")
                return self._send_json(status, 202)
            if parts == ["api", "scan", "stop"]:
                stopping = self.app.stop_scan()
                return self._send_json(
                    {"stopping": stopping, "scan": self.app.scanner.status()},
                    202 if stopping else 409,
                )
            if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                    and parts[3] == "credits"):
                try:
                    with self.app.session() as conn:
                        result = indexer.replace_project_credits(conn, int(parts[2]), payload)
                except ValueError as exc:
                    return self._error(400, str(exc))
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                    and parts[3] == "moments"):
                try:
                    if payload.get("remove") is not None:
                        result = indexer.remove_project_moment(self.app.db_path, int(parts[2]), payload["remove"])
                    else:
                        result = indexer.add_project_moment(self.app.db_path, int(parts[2]),
                                                            payload.get("seconds"), payload.get("body"))
                except (TypeError, ValueError) as exc:
                    return self._error(400, str(exc))
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if (len(parts) == 4 and parts[1] == "projects" and parts[2].isdigit()
                    and parts[3] in ("note", "tags")):
                setter = self.app.set_note if parts[3] == "note" else self.app.set_tags
                result = setter(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if parts == ["api", "projects", "label"]:
                return self._send_json(self.app.projects_label(payload))
            if parts == ["api", "projects", "favorite"]:
                return self._send_json(self.app.projects_favorite(payload))
            if len(parts) == 4 and parts[1] == "projects" and parts[3] == "render" and parts[2].isdigit():
                result = self.app.link_render(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "project not found")
                return self._send_json(result)
            if len(parts) == 4 and parts[1] == "projects" and parts[3] == "key" and parts[2].isdigit():
                try:
                    result = indexer.set_manual_key(self.app.db_path, int(parts[2]), str(payload.get("key") or ""))
                except ValueError as exc:
                    return self._error(400, str(exc))
                if result is None:
                    return self._error(404, "project not found")
                if not result["key"]:
                    self.app.keys.start([int(parts[2])])  # weer automatisch: meteen opnieuw bepalen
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
            if parts == ["api", "wetransfer"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "request from another site refused")
                try:
                    return self._send_json(self.app.send_with_wetransfer(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
                except LaunchError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "feedback", "import"]:
                try:
                    return self._send_json(self.app.import_feedback(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
            if parts == ["api", "export", "beatpack"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "request from another site refused")
                try:
                    return self._send_json(self.app.export_beatpack(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
                except OSError as exc:
                    return self._error(500, f"the beatpack could not be written: {exc}")
            if parts == ["api", "export", "reveal"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "request from another site refused")
                try:
                    return self._send_json(self.app.reveal_export(payload))
                except LaunchError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "renders", "folder"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "request from another site refused")
                try:
                    return self._send_json(self.app.open_render_folder())
                except ValueError as exc:
                    return self._error(400, str(exc))
                except LaunchUnavailable as exc:
                    return self._error(501, str(exc))
                except LaunchError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "export", "folder"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "request from another site refused")
                try:
                    return self._send_json(self.app.reveal_export_folder())
                except LaunchUnavailable as exc:
                    return self._error(501, str(exc))
                except LaunchError as exc:
                    return self._error(500, str(exc))
            if parts == ["api", "music", "albums"]:
                return self._send_json(self.app.create_music_album(payload), 201)
            if len(parts) == 5 and parts[:3] == ["api", "music", "albums"] and parts[3].isdigit():
                album_id = int(parts[3])
                if parts[4] in ("add", "notes", "board", "assets"):
                    if not self._same_origin():
                        return self._error(403, "request from another site refused")
                if parts[4] == "add":
                    album = self.app.add_music_file(album_id, payload)
                    if album is None:
                        return self._error(404, "album not found")
                    return self._send_json(album)
                if parts[4] == "notes":
                    album = self.app.add_music_note(album_id, payload)
                    if album is None:
                        return self._error(404, "album not found")
                    return self._send_json(album)
                if parts[4] == "board":
                    result = self.app.save_music_board(album_id, payload)
                    if result is None:
                        return self._error(404, "album not found")
                    return self._send_json(result)
                if parts[4] == "assets":
                    if not payload.get("path") and (
                            not self._same_origin() or not is_loopback(self.client_address[0])):
                        return self._error(403, "the file picker only works on this machine")
                    try:
                        result = self.app.add_music_assets(album_id, payload)
                    except PickerBusy as exc:
                        return self._error(409, str(exc))
                    except PickerUnavailable as exc:
                        return self._error(501, str(exc))
                    except PickerError as exc:
                        return self._error(500, str(exc))
                    if result is None:
                        return self._error(404, "album not found")
                    return self._send_json(result)
            if (len(parts) == 5 and parts[1] == "music" and parts[2] == "albums"
                    and parts[3].isdigit() and parts[4] == "tracks"):
                album = self.app.add_music_tracks(int(parts[3]), payload)
                if album is None:
                    return self._error(404, "album not found")
                return self._send_json(album)
            if (len(parts) == 5 and parts[1] == "music" and parts[2] == "albums"
                    and parts[3].isdigit() and parts[4] == "move"):
                album = self.app.move_music_track(int(parts[3]), payload)
                if album is None:
                    return self._error(404, "album not found")
                return self._send_json(album)
            if (len(parts) == 5 and parts[1] == "music" and parts[2] == "albums"
                    and parts[3].isdigit() and parts[4] == "pick"):
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "the file picker only works on this machine")
                try:
                    result = self.app.pick_music_for_album(int(parts[3]))
                except PickerBusy as exc:
                    return self._error(409, str(exc))
                except PickerUnavailable as exc:
                    return self._error(501, str(exc))
                except PickerError as exc:
                    return self._error(500, str(exc))
                if result is None:
                    return self._error(404, "album not found")
                return self._send_json(result)
            if (len(parts) == 5 and parts[1] == "music" and parts[2] == "albums"
                    and parts[3].isdigit() and parts[4] == "export"):
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                result = self.app.share_music_album(int(parts[3]), payload)
                if result is None:
                    return self._error(404, "album not found")
                return self._send_json(result)
            if parts == ["api", "music", "import"]:
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                if not payload.get("path") and not is_loopback(self.client_address[0]):
                    return self._error(403, "the file picker only works on this machine")
                try:
                    result = self.app.receive_music_album(payload)
                except PickerBusy as exc:
                    return self._error(409, str(exc))
                except PickerUnavailable as exc:
                    return self._error(501, str(exc))
                except PickerError as exc:
                    return self._error(500, str(exc))
                return self._send_json(result or {"cancelled": True})
            if parts == ["api", "music", "share"]:
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                return self._send_json(self.app.share_music_selection(payload))
            if (len(parts) == 5 and parts[1] == "music" and parts[2] == "packs"
                    and parts[3].isdigit() and parts[4] == "album"):
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                result = self.app.create_album_from_pack(int(parts[3]))
                if result is None:
                    return self._error(404, "shared music not found")
                return self._send_json(result)
            if (len(parts) == 5 and parts[1] == "music" and parts[2] == "packs"
                    and parts[3].isdigit() and parts[4] == "reveal"):
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "opening only works on this machine")
                try:
                    result = self.app.reveal_music_pack(int(parts[3]))
                except LaunchUnavailable as exc:
                    return self._error(501, str(exc))
                except LaunchError as exc:
                    return self._error(500, str(exc))
                if result is None:
                    return self._error(404, "shared music not found")
                return self._send_json(result)
            if (len(parts) == 5 and parts[1] == "music" and parts[2] == "packs"
                    and parts[3].isdigit() and parts[4] == "move"):
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                try:
                    pack = self.app.move_music_pack_track(int(parts[3]), payload)
                except PermissionError as exc:
                    return self._error(403, str(exc))
                if pack is None:
                    return self._error(404, "shared music not found")
                return self._send_json(pack)
            if parts == ["api", "share", "receive"]:
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                if not payload.get("path") and not is_loopback(self.client_address[0]):
                    return self._error(403, "the file picker only works on this machine")
                try:
                    result = self.app.receive_share(payload)
                except PickerBusy as exc:
                    return self._error(409, str(exc))
                except PickerUnavailable as exc:
                    return self._error(501, str(exc))
                except PickerError as exc:
                    return self._error(500, str(exc))
                return self._send_json(result or {"cancelled": True})
            if len(parts) == 5 and parts[:3] == ["api", "peers", "send"] and parts[4] == "cancel":
                return self._send_json(self.app.cancel_peer_send(parts[3]))
            if parts[:3] == ["api", "peers", "contacts"] and len(parts) == 4:
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                action = parts[3]
                handlers = {
                    "save": self.app.peer_contact_save,
                    "forget": self.app.peer_contact_forget,
                    "connect": self.app.peer_contact_connect,
                    "rename": self.app.peer_contact_rename,
                    "reachable": self.app.peer_contacts_reachable,
                }
                if action not in handlers:
                    return self._error(404, "not found")
                try:
                    return self._send_json(handlers[action](payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
            if parts == ["api", "peers", "sync"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "syncing only works on this machine")
                try:
                    return self._send_json(self.app.peer_sync(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
            if parts == ["api", "peers", "forget-projects"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "syncing only works on this machine")
                try:
                    return self._send_json(self.app.peer_forget_projects(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
            if parts == ["api", "peers", "connect"]:
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                try:
                    return self._send_json(self.app.peer_connect(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
            if parts == ["api", "peers", "forget"]:
                if not self._same_origin():
                    return self._error(403, "request from another site refused")
                return self._send_json(self.app.peer_forget())
            if parts == ["api", "peers", "send"]:
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "sending only works on this machine")
                return self._send_json(self.app.peer_send(payload))
            if parts in (["api", "live", "share"], ["api", "live", "stop"]):
                if not self._same_origin() or not is_loopback(self.client_address[0]):
                    return self._error(403, "live sharing only works on this machine")
                try:
                    if parts[2] == "share":
                        return self._send_json(self.app.live_share(payload))
                    return self._send_json(self.app.live_stop(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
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
        if self._refuse_request(write=True):
            return
        parts = self._segments()
        self.app.invalidate_stats()
        known = (len(parts) == 3 and parts[2].isdigit() and parts[1] in ("labels", "contacts")) or (
            len(parts) == 4 and parts[1] == "music" and parts[2] == "albums"
            and parts[3].isdigit()
        ) or (
            len(parts) == 4 and parts[1] == "music" and parts[2] == "packs"
            and parts[3].isdigit()
        ) or (
            len(parts) == 4 and parts[1] == "music" and parts[2] == "notes"
            and parts[3].isdigit()
        ) or (
            len(parts) == 4 and parts[1] == "release" and parts[2] == "agenda"
            and parts[3].isdigit()
        ) or (
            len(parts) == 6 and parts[1] == "release" and parts[2] == "agenda"
            and parts[3].isdigit() and parts[4] == "items" and parts[5].isdigit()
        )
        if not known:
            return self._error(404, "unknown API path")
        try:
            payload = self._read_json()
        except ValueError as exc:
            return self._error(400, str(exc))
        try:
            if (len(parts) == 6 and parts[1] == "release" and parts[2] == "agenda"
                    and parts[4] == "items"):
                result = self.app.update_release_item(int(parts[3]), int(parts[5]), payload)
                if result is None:
                    return self._error(404, "release or track not found")
                return self._send_json(result)
            if len(parts) == 4 and parts[1] == "release" and parts[2] == "agenda":
                result = self.app.update_release_plan(int(parts[3]), payload)
                if result is None:
                    return self._error(404, "release not found")
                return self._send_json(result)
            if parts[1] == "music":
                if parts[2] == "notes":
                    result = self.app.update_music_note(int(parts[3]), payload)
                    if result is None:
                        return self._error(404, "note not found")
                    return self._send_json(result)
                if parts[2] == "packs":
                    try:
                        pack = self.app.update_music_pack(int(parts[3]), payload)
                    except PermissionError as exc:
                        return self._error(403, str(exc))
                    if pack is None:
                        return self._error(404, "shared music not found")
                    return self._send_json(pack)
                result = self.app.update_music_album(int(parts[3]), payload)
                if result is None:
                    return self._error(404, "album not found")
                return self._send_json(result)
            if parts[1] == "contacts":
                result = self.app.update_contact(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "contact not found")
                return self._send_json(result)
            if parts[1] == "labels":
                result = self.app.update_label(int(parts[2]), payload)
                if result is None:
                    return self._error(404, "label not found")
                return self._send_json(result)
            return self._error(404, "unknown API path")
        except ValueError as exc:
            return self._error(400, str(exc))
        except (sqlite3.Error, OSError) as exc:
            return self._error(500, str(exc))
        except Exception as exc:  # laatste vangnet, zie _internal_error
            return self._internal_error(exc)

    def do_DELETE(self) -> None:
        if self._refuse_request(write=True):
            return
        parts = self._segments()
        self.app.invalidate_stats()
        known = (
            len(parts) == 4 and parts[1] == "release" and parts[2] == "agenda"
            and parts[3].isdigit()) or (
            len(parts) == 6 and parts[1] == "release" and parts[2] == "agenda"
            and parts[3].isdigit() and parts[4] == "items" and parts[5].isdigit()) or (
            len(parts) == 3 and parts[1] in ("labels", "lists", "contacts")
            and parts[2].isdigit()) or (
            len(parts) == 4 and parts[1] == "music" and parts[2] == "albums"
            and parts[3].isdigit()) or (
            len(parts) == 4 and parts[1] == "music" and parts[2] == "packs"
            and parts[3].isdigit()) or (
            len(parts) == 4 and parts[1] == "music" and parts[2] == "notes"
            and parts[3].isdigit()) or (
            len(parts) == 6 and parts[1] == "music" and parts[2] == "packs"
            and parts[3].isdigit() and parts[4] == "tracks" and parts[5].isdigit()) or (
            len(parts) == 6 and parts[1] == "music" and parts[2] == "albums"
            and parts[3].isdigit() and parts[4] == "tracks" and parts[5].isdigit()) or (
            len(parts) == 6 and parts[1] == "music" and parts[2] == "albums"
            and parts[3].isdigit() and parts[4] == "assets" and parts[5].isdigit())
        if not known:
            return self._error(404, "unknown API path")
        try:
            if (len(parts) == 6 and parts[1] == "release" and parts[2] == "agenda"
                    and parts[4] == "items"):
                result = self.app.remove_release_item(int(parts[3]), int(parts[5]))
                if result is None:
                    return self._error(404, "release or track not found")
                return self._send_json(result)
            if len(parts) == 4 and parts[1] == "release" and parts[2] == "agenda":
                if not self.app.delete_release_plan(int(parts[3])):
                    return self._error(404, "release not found")
                return self._send_json({"deleted": True})
            if parts[1] == "music":
                if len(parts) == 6 and parts[2] == "packs":
                    try:
                        pack = self.app.remove_music_pack_track(int(parts[3]), int(parts[5]))
                    except PermissionError as exc:
                        return self._error(403, str(exc))
                    if pack is None:
                        return self._error(404, "shared music not found")
                    return self._send_json(pack)
                if len(parts) == 4 and parts[2] == "packs":
                    result = self.app.forget_music_pack(int(parts[3]))
                    if result is None:
                        return self._error(404, "shared music not found")
                    return self._send_json(result)
                if len(parts) == 4 and parts[2] == "notes":
                    album = self.app.delete_music_note(int(parts[3]))
                    if album is None:
                        return self._error(404, "note not found")
                    return self._send_json(album)
                if len(parts) == 6 and parts[4] == "assets":
                    album = self.app.remove_music_asset(int(parts[3]), int(parts[5]))
                    if album is None:
                        return self._error(404, "album not found")
                    return self._send_json(album)
                if len(parts) == 6:
                    album = self.app.remove_music_track(int(parts[3]), int(parts[5]))
                    if album is None:
                        return self._error(404, "album not found")
                    return self._send_json(album)
                result = self.app.delete_music_album(int(parts[3]))
                if result is None:
                    return self._error(404, "album not found")
                return self._send_json(result)
            if parts[1] == "lists":
                if not self.app.delete_list(int(parts[2])):
                    return self._error(404, "list not found")
                return self._send_json({"deleted": True})
            if parts[1] == "contacts":
                if not self.app.delete_contact(int(parts[2])):
                    return self._error(404, "contact not found")
                return self._send_json({"deleted": True})
            if parts[1] == "labels":
                if not self.app.delete_label(int(parts[2])):
                    return self._error(404, "label not found")
                return self._send_json({"deleted": True})
            return self._error(404, "unknown API path")
        except ValueError as exc:
            return self._error(400, str(exc))
        except (sqlite3.Error, OSError) as exc:
            return self._error(500, str(exc))
        except Exception as exc:  # laatste vangnet, zie _internal_error
            return self._internal_error(exc)

    def do_PUT(self) -> None:
        if self._refuse_request(write=True):
            return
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
        if os.path.basename(target) == "index.html":
            body = self.app.localize_index(body, self.headers.get("Accept-Language") or "")
        # De app-bestanden zijn samen ruim 1 MB. Met een ETag haalt de pagina ze
        # na de eerste keer alleen op als ze echt veranderd zijn (304), en
        # gecomprimeerd is het een kwart. no-cache blijft: na een update ziet de
        # pagina de nieuwe versie meteen.
        etag = '"' + hashlib.sha1(body).hexdigest()[:20] + '"'
        type_header = content_type + ("; charset=utf-8" if content_type.startswith("text/") else "")
        if etag in [tag.strip() for tag in (self.headers.get("If-None-Match") or "").split(",")]:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Vary", "Accept-Encoding, Accept-Language")
            self.end_headers()
            return
        encoding = ""
        compressible = content_type.startswith("text/") or content_type in (
            "application/javascript", "application/json", "image/svg+xml")
        if compressible and len(body) > 1024 and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            body = _gzip_cached(etag, body)
            encoding = "gzip"
        self.send_response(200)
        self.send_header("Content-Type", type_header)
        self.send_header("Content-Length", str(len(body)))
        if encoding:
            self.send_header("Content-Encoding", encoding)
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Vary", "Accept-Encoding, Accept-Language")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _serve_live_audio(self, share_id: str, index: int) -> None:
        """Geef een live track van de andere DAWScanner door.

        De pagina speelt van je eigen adres, dus de speler merkt niet dat de
        bytes bij iemand anders vandaan komen; Range gaat heen en weer mee,
        zodat spoelen blijft werken.
        """
        try:
            conn, response = self.app.peers.live_open(
                share_id, index, self.headers.get("Range") or "")
        except ValueError as exc:
            return self._error(404, str(exc))
        try:
            self.send_response(response.status)
            self.send_header("Content-Type",
                             response.getheader("Content-Type") or "application/octet-stream")
            length = response.getheader("Content-Length")
            if length:
                self.send_header("Content-Length", length)
            self.send_header("Accept-Ranges", "bytes")
            content_range = response.getheader("Content-Range")
            if content_range:
                self.send_header("Content-Range", content_range)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command == "HEAD":
                return
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            try:
                response.close()
            except Exception:  # noqa: BLE001 - opruimen mag niets breken
                pass
            finally:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass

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


class DAWScannerServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, app: App):
        self.app = app
        super().__init__(address, handler)


_GZIP_CACHE: dict[str, bytes] = {}
_GZIP_LOCK = threading.Lock()


def _gzip_cached(etag: str, body: bytes) -> bytes:
    """Comprimeer een app-bestand één keer per versie (de ETag is de versie)."""
    with _GZIP_LOCK:
        hit = _GZIP_CACHE.get(etag)
    if hit is not None:
        return hit
    packed = gzip.compress(body, compresslevel=6, mtime=0)
    with _GZIP_LOCK:
        if len(_GZIP_CACHE) > 64:
            _GZIP_CACHE.clear()
        _GZIP_CACHE[etag] = packed
    return packed


def create_server(host: str, port: int, db_path: str, web_dir: str = WEB_DIR) -> DAWScannerServer:
    app = App(db_path, web_dir)
    return DAWScannerServer((host, port), Handler, app)


def start_peer_share(app: App) -> None:
    """Start de Tailscale-ontvanger en meld alleen waar hij luistert, nooit de sleutel."""
    try:
        if not app.peers.start():
            print("Tailscale sharing is off; open Shared projects to retry.", flush=True)
            return
        status = app.peers.status()
        print(f"Tailscale sharing ready on {status['ip']}:{status['port']}", flush=True)
    except Exception:  # noqa: BLE001 - delen mag het starten van de app nooit stoppen
        traceback.print_exc()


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


def running_scanner_url(host: str, port: int, timeout: float = 1.5) -> str | None:
    """Het adres van een DAWScanner die hier al draait, met welke index dan ook.

    Start je het venster vanuit het menu terwijl de service al op 8765 luistert,
    dan zijn dat twee indexen en dus geen ‘zelfde exemplaar’ — maar wel dezelfde
    poort. Het venster hoort dan naar het draaiende exemplaar te kijken in
    plaats van te weigeren of een tweede server te beginnen.
    """
    request = urllib.request.Request(f"http://{host}:{port}/api/state")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(payload, dict) and "scan" in payload:
        return f"http://{host}:{port}/"
    return None


def open_server(host: str, port: int, db_path: str, span: int = 10) -> DAWScannerServer:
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
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "dawscanner")
    else:
        base = os.path.join(
            os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"),
            "dawscanner",
        )
    return os.path.join(base, "DAWScanner.log")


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
    print(f"--- DAWScanner started {time.strftime('%Y-%m-%d %H:%M:%S')} ---", flush=True)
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
    parser = argparse.ArgumentParser(description="DAWScanner - index and search your FL Studio projects.")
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
    window_reason = ""
    if wants_window:
        why = window.problem()
        if why:
            why = offer_webview2(why)
        if why:
            # Geen venster is geen reden om te stoppen: de pagina gaat dan naar
            # de browser, met de reden in het log. Een pakket dat zonder GTK is
            # geinstalleerd hoort te werken in plaats van te weigeren.
            window_reason = why
            print(f"No app window: {why}. Falling back to the browser.", flush=True)
            if resources.is_frozen():
                report_window_failure(why)
            wants_window = False
    wants_browser = browser_wanted(args.open, args.no_open) or (
        bool(window_reason) and not args.no_open
    )

    try:
        server = open_server(args.host, args.port, args.db)
    except InstanceRunning as running:
        print(f"DAWScanner already runs on {running.url}", flush=True)
        if wants_window and show_window(running.url):
            return 0
        if resources.is_frozen() and wants_window:
            report_window_failure(
                "the window for the running instance did not open", window_error()
            )
        if not args.no_open:
            open_in_browser(running.url)
        return 0
    except OSError as exc:
        # Staat er al een DAWScanner op deze poort — bijvoorbeeld de service — dan
        # is een tweede server niet nodig en een fout niet nodig: het venster
        # hoort naar het exemplaar te kijken dat er staat.
        other = (running_scanner_url(args.host, args.port)
                 if getattr(exc, "errno", None) == errno.EADDRINUSE else None)
        if other:
            print(f"DAWScanner already runs on {other}; showing that one.", flush=True)
            if wants_window and show_window(other):
                return 0
            if resources.is_frozen() and wants_window:
                report_window_failure(
                    "the window for the running instance did not open", window_error()
                )
            if not args.no_open:
                open_in_browser(other)
            return 0
        print(f"Could not start the server: {exc}", file=sys.stderr)
        return 1

    server.app.backup_job.start()
    # Toonsoorten van renders die er nog geen hebben: rustig op de achtergrond,
    # even na het starten zodat het openen van de app er niet onder lijdt.
    keys_timer = threading.Timer(20, server.app.keys.start)
    keys_timer.daemon = True
    keys_timer.start()
    # De Tailscale-ontvanger start naast de app. Zonder Tailscale blijft hij
    # uit; de pagina vraagt het opnieuw zodra je Tailscale aanzet.
    threading.Thread(target=start_peer_share, args=(server.app,),
                     name="dawscanner-peer-start", daemon=True).start()
    host, port = server.server_address[:2]
    url = f"http://{host}:{port}/"
    print(f"DAWScanner is running on {url}")
    print(f"Index: {args.db}")

    if wants_window:
        # Het venster vraagt de hoofdthread (macOS-eis), dus de server draait
        # hiernaast. Zodra het venster dicht gaat, stopt de app mee: een
        # dubbelklik-app hoort niet als sluip-proces te blijven hangen.
        serving = threading.Thread(target=server.serve_forever, name="dawscanner-http", daemon=True)
        serving.start()
        if show_window(url):
            server.shutdown()
            serving.join(timeout=5)
            server.app.peers.stop()
            server.server_close()
            return 0
        # Het venster kwam niet op gang (WebKit die omvalt, een scherm dat
        # intussen weg is). De pagina gaat dan naar de browser, tenzij je met
        # --no-open uitdrukkelijk zei dat je die niet wilt.
        if resources.is_frozen():
            report_window_failure("the window did not start", window_error())
        wants_browser = not args.no_open

    if wants_browser:
        open_in_browser(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        server.app.peers.stop()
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


WINDOW_FAILURE = "DAWScanner could not open its own window"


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
    "DAWScanner shows its window with Microsoft Edge WebView2, and that is not "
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
    # Hetzelfde voor een render: het pakket start zichzelf met --render.
    if "--render" in sys.argv[1:]:
        from engine import cli as engine_cli

        raise SystemExit(engine_cli.main([a for a in sys.argv[1:] if a != "--render"]))
    raise SystemExit(main())
