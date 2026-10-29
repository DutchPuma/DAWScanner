"""Microsoft Edge WebView2 installeren als het ontbreekt.

pywebview tekent het venster op Windows met WebView2; zonder dat blijft alleen de
oude engine van Internet Explorer over, en daar draait deze interface niet op.
De app haalt daarom de bootstrapper van Microsoft zelf op en draait die, in
plaats van de gebruiker naar een website te sturen. Vooraf wordt het gevraagd:
software installeren hoort een keuze te zijn. De installer van Microsoft vraagt
zelf om beheerdersrechten, dus de app hoeft die niet te hebben.

De download komt van de vaste verwijzing van Microsoft over https en wordt op
grootte gecontroleerd — een foutpagina of een omgeleid bestand is te klein of te
groot. De SHA-256 van wat er is uitgevoerd gaat mee naar het log, zodat achteraf
te controleren is welk bestand er precies langs kwam.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request

import window

# De Evergreen-bootstrapper van Microsoft: klein, haalt zelf de runtime op en
# werkt het bestaande WebView2 bij. Zelfde verwijzing als op de downloadpagina.
BOOTSTRAPPER_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
INSTALLER_NAME = "MicrosoftEdgeWebView2Setup.exe"

# De bootstrapper is een paar MB. Alles buiten deze grenzen is geen installer.
MIN_DOWNLOAD = 100_000
MAX_DOWNLOAD = 12 * 2**20
TIMEOUT = 120
INSTALL_TIMEOUT = 900


class WebView2Error(Exception):
    """Het ophalen van de installer lukte niet."""


def available(platform: str | None = None) -> bool:
    """WebView2 bestaat alleen op Windows."""
    return (platform or sys.platform) == "win32"


def download(destination: str, opener=None) -> str:
    """Haal de bootstrapper op naar ``destination`` en geef dat pad terug."""
    fetch = opener or urllib.request.urlopen
    request = urllib.request.Request(BOOTSTRAPPER_URL, headers={"User-Agent": "FLP Scanner"})
    total = 0
    with fetch(request, timeout=TIMEOUT) as response, open(destination, "wb") as handle:
        while True:
            block = response.read(64 * 1024)
            if not block:
                break
            total += len(block)
            if total > MAX_DOWNLOAD:
                raise WebView2Error("the download grew far past the size of the installer")
            handle.write(block)
    if total < MIN_DOWNLOAD:
        raise WebView2Error(f"the download was only {total} bytes, so it is not the installer")
    return destination


def digest(path: str) -> str:
    """De SHA-256 van een bestand, voor in het log."""
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(2**20), b""):
            hasher.update(block)
    return hasher.hexdigest()


def run_installer(path: str, runner=None) -> int:
    """Draai de bootstrapper stil; geeft zijn exitcode terug.

    ``/silent`` onderdrukt de vensters van de installer, ``/install`` is de
    opdracht zelf. Zonder die twee opent hij een wizard en blijft de app
    wachten op iets wat de gebruiker niet ziet.
    """
    run = runner or subprocess.run
    result = run([path, "/silent", "/install"], capture_output=True, timeout=INSTALL_TIMEOUT)
    return getattr(result, "returncode", 0)


def install(directory: str | None = None, opener=None, runner=None,
            platform: str | None = None) -> dict:
    """Haal de installer op, installeer WebView2 en zeg wat er gebeurde.

    Het resultaat is een woordenboek met ``ok``, ``detail``, ``path`` en
    ``sha256``. ``detail`` is een zin die zo in het log en in het foutrapport
    kan: geen “mislukt” maar wat er dan wel gebeurde.
    """
    platform = platform or sys.platform
    if not available(platform):
        return {"ok": False, "detail": "WebView2 is a Windows runtime", "path": None,
                "sha256": None}
    own_folder = directory is None
    folder = directory or tempfile.mkdtemp(prefix="flp-scanner-webview2-")
    target = os.path.join(folder, INSTALLER_NAME)
    try:
        download(target, opener=opener)
    except (OSError, WebView2Error) as exc:
        return {"ok": False, "detail": f"downloading the installer failed: {exc}",
                "path": None, "sha256": None}

    checksum = digest(target)
    try:
        code = run_installer(target, runner=runner)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "detail": f"the installer did not run: {exc}",
                "path": target, "sha256": checksum}

    build = window.webview2_build()
    if build:
        if own_folder:  # alleen opruimen wat we zelf hebben aangemaakt
            shutil.rmtree(folder, ignore_errors=True)
        return {"ok": True, "detail": f"WebView2 {build} is installed", "path": target,
                "sha256": checksum}
    return {
        "ok": False,
        "detail": (
            f"the installer finished with code {code}, but WebView2 is still not "
            f"in the registry (installer kept at {target})"
        ),
        "path": target,
        "sha256": checksum,
    }
