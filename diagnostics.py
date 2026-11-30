"""Support: één rapport met versie, systeem, index en de laatste logregels.

Een pakket schrijft al zijn uitvoer naar één logbestand (zie
``server.keep_output``). Dit bestand maakt daar iets van dat een gebruiker kan
opslaan en opsturen, zonder dat hij in zijn bibliotheek hoeft te zoeken. Ook
fouten uit de interface komen hier terecht: die ziet niemand anders, want in
een venster-app is er geen console.

Geen logging-module en geen nieuwe afhankelijkheden: het logbestand is gewoon
tekst, en dit rapport is gewone tekst die je in een mail kunt plakken.
"""
from __future__ import annotations

import os
import platform
import plistlib
import sys
import threading
import time
from pathlib import Path

APP_NAME = "DAWScanner"
VERSION_FALLBACK = "dev"

# Hoeveel van het log er in een rapport gaat. Lang genoeg om een crash te
# laten zien, kort genoeg om te kunnen mailen.
TAIL_LINES = 200
TAIL_CHARS = 60_000
TAIL_READ_BYTES = 400_000

# Een kapotte interface-lus mag het log niet volschrijven.
UI_LIMIT = 30
UI_WINDOW = 60.0
UI_MESSAGE_CHARS = 300
UI_STACK_CHARS = 2_000
UI_URL_CHARS = 200

_ui_lock = threading.Lock()
_ui_errors: list[float] = []


def app_version() -> str:
    """Het versienummer van deze build.

    In een .app staat het in de Info.plist; PyInstaller zet het daar neer bij
    het bouwen (zie ``mkapp.py``). Een ontwikkelaar ziet ``dev``, en een test of
    een nightly kan het met ``DAWSCANNER_VERSION`` overschrijven.
    """
    override = os.environ.get("DAWSCANNER_VERSION", "").strip()
    if override:
        return override[:40]
    if getattr(sys, "frozen", False):
        try:
            exe = Path(sys.executable).resolve()
        except OSError:
            return VERSION_FALLBACK
        # Contents/MacOS/DAWScanner -> Contents/Info.plist
        for folder in list(exe.parents)[:4]:
            plist = folder / "Info.plist"
            if not plist.is_file():
                continue
            try:
                with plist.open("rb") as handle:
                    info = plistlib.load(handle)
            except (OSError, ValueError):
                return VERSION_FALLBACK
            version = str(info.get("CFBundleShortVersionString") or "").strip()
            return version[:40] or VERSION_FALLBACK
    return VERSION_FALLBACK


def _size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _stamp(epoch: float | None = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(epoch))


def system_report(db_path: str = "", log_path: str = "") -> str:
    """De vaste feiten: welke versie, welk systeem, welke index."""
    lines = [
        f"{APP_NAME} {app_version()}",
        f"built: {'packaged app' if getattr(sys, 'frozen', False) else 'development'}",
        f"platform: {platform.platform()}",
        f"machine: {platform.machine()}",
        f"python: {platform.python_version()}",
        f"time: {_stamp()}",
    ]
    if sys.platform == "darwin":
        mac = platform.mac_ver()[0]
        if mac:
            lines.append(f"macOS: {mac}")
    if db_path:
        absolute = os.path.abspath(db_path)
        lines.append(f"index: {absolute} ({_size(absolute)} bytes)")
    if log_path:
        lines.append(f"log: {log_path} ({_size(log_path)} bytes)")
    return "\n".join(lines)


def log_tail(log_path: str, max_lines: int = TAIL_LINES, max_chars: int = TAIL_CHARS) -> str:
    """De laatste regels van het log, of een eerlijke melding dat er niets is."""
    if not log_path:
        return "no log file: the app did not start with logging enabled."
    if not os.path.isfile(log_path):
        return (
            f"no log file yet at {log_path}.\n"
            "A packaged app writes one; a development start prints to the terminal."
        )
    try:
        with open(log_path, "rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            start = max(0, size - TAIL_READ_BYTES)
            handle.seek(start)
            if start:
                handle.readline()  # geen half afgebroken regel bovenaan
            raw = handle.read()
    except OSError as exc:
        return f"the log could not be read: {exc}"
    lines = raw.decode("utf-8", "replace").splitlines()[-max(1, max_lines):]
    text = "\n".join(lines).rstrip()
    if len(text) > max_chars:
        text = "…\n" + text[-max_chars:]
    return text or "the log is empty."


def report(db_path: str = "", log_path: str = "") -> str:
    """Het hele rapport: feiten, dan het log, dan wat de gebruiker moet doen."""
    return "\n".join([
        "=" * 72,
        f"{APP_NAME} support report",
        "=" * 72,
        system_report(db_path, log_path),
        "",
        f"--- log (last {TAIL_LINES} lines) ---",
        log_tail(log_path),
        "",
        "Save this file and send it along with what you were doing.",
        "It contains no project audio; paths may appear in the log.",
        "=" * 72,
    ])


def _clean(value: str, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def append_client_error(log_path: str, message: str, stack: str = "", url: str = "") -> bool:
    """Schrijf een fout uit de interface in hetzelfde log als de server.

    Geeft False als er te veel fouten binnen een minuut kwamen: een lus in de
    UI hoort het log niet te overspoelen. Faalt nooit met een uitzondering —
    het melden van een fout mag zelf nooit een fout opleveren.
    """
    if not log_path:
        return False
    now = time.time()
    with _ui_lock:
        _ui_errors[:] = [stamp for stamp in _ui_errors if now - stamp < UI_WINDOW]
        if len(_ui_errors) >= UI_LIMIT:
            return False
        _ui_errors.append(now)
    lines = [f"[{_stamp(now)}] ui: {_clean(message, UI_MESSAGE_CHARS)}"]
    if url:
        lines.append(f"  page: {_clean(url, UI_URL_CHARS)}")
    if stack:
        for line in str(stack).splitlines()[:20]:
            lines.append(f"  {line.strip()[:UI_STACK_CHARS]}")
    block = "\n".join(lines) + "\n"
    try:
        folder = os.path.dirname(log_path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(log_path, "a", encoding="utf-8", errors="replace") as handle:
            handle.write(block)
    except OSError:
        return False
    return True
