#!/usr/bin/env python3
"""Bouw een installeerbaar pakket van Scanner: een .dmg voor macOS, een .exe voor Windows.

Gebruik:
    python3.12 mkapp.py                    # bouwt voor het systeem waarop je dit draait
    python3.12 mkapp.py --target windows   # op Windows: één .exe
    python3.12 mkapp.py --version 1.2      # versie in de .app en in de naam

macOS levert ``dist/Scanner.app`` en een schijfkopie met daarin de app en
een verwijzing naar Programma's, dus installeren is slepen. Vraagt de Python
waarmee je bouwt om beide architecturen (zoals de installatie van python.org),
dan wordt de app universal2: één .dmg voor Intel én Apple Silicon. Een M2 en een
M4 hebben dezelfde architectuur en gebruiken dus hetzelfde bestand.

Windows levert ``dist/Scanner-<bits>bit.exe``. PyInstaller bouwt niet over
platforms heen, dus die .exe moet op Windows gebouwd worden; 32-bits vraagt een
32-bits Python. Draai dit script daar twee keer, één keer met de 64-bits en één
keer met de 32-bits Python — de bits van de Python die het script draait komen in
de bestandsnaam.

PyInstaller wordt zo nodig in ``packaging/.venv`` gezet, zodat je eigen Python
schoon blijft.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

APP_NAME = "Scanner"
# De bundel-ID blijft de oude: macOS koppelt toestemmingen (Volledige schijftoegang,
# microfoon) aan deze ID; een nieuwe ID zou je die allemaal opnieuw laten geven.
BUNDLE_ID = "com.scanur.flpscanner"
DEFAULT_VERSION = "1.4.2"

HERE = Path(__file__).resolve().parent
ENTRY = HERE / "server.py"
WEB_DIR = HERE / "web"
PACKAGING = HERE / "packaging"
DIST = HERE / "dist"
WORK = HERE / "build"
# Alles wat alleen voor het ontwikkelen is, hoort niet in een pakket.
EXCLUDES = ("tests", "mkapp", "mkbundle", "unittest", "pytest", "PyInstaller", "packaging")


def ensure_builder() -> None:
    """Zorg dat PyInstaller er is, in een eigen omgeving.

    PyInstaller in de Python van het systeem zetten is onvriendelijk; daarom
    krijgt het bouwen een eigen omgeving in ``packaging/.venv``. Draait dit
    script daar al (of is PyInstaller al te importeren), dan gebeurt er niets.
    """
    engine_ready = all(
        importlib.util.find_spec(name) is not None
        for name in ("numpy", "pyflp", "pedalboard", "soundfile")
    )
    if importlib.util.find_spec("PyInstaller") is not None and engine_ready:
        return
    venv = PACKAGING / ".venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")
    if not python.exists():
        print(f"Bouwt een eigen omgeving in {venv}")
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    print("Zet PyInstaller in die omgeving")
    packages = ["pyinstaller", "-r", str(HERE / "requirements-engine.txt")]
    if sys.platform in ("darwin", "win32"):
        # Het venster van de app komt van pywebview. Op macOS levert WKWebView
        # het webdeel, op Windows WebView2 (Edge) via pythonnet; het pakket moet
        # er dus bij, anders opent de app alleen een browsertab.
        packages.append("pywebview")
    subprocess.run(
        [str(python), "-m", "pip", "install", "--upgrade", *packages],
        check=True,
    )
    # Opnieuw beginnen met dezelfde argumenten, nu vanuit die omgeving.
    os.execv(str(python), [str(python), str(Path(__file__).resolve()), *sys.argv[1:]])


def own_arch() -> str:
    """De architectuur waarop deze Python loopt."""
    machine = os.uname().machine if hasattr(os, "uname") else os.environ.get("PROCESSOR_ARCHITECTURE", "")
    if machine in ("arm64", "aarch64"):
        return "arm64"
    if machine in ("x86_64", "AMD64", "amd64"):
        return "x86_64"
    return machine or "unknown"


def python_archs() -> list[str]:
    """De architecturen in de Python waarmee we bouwen (macOS)."""
    try:
        result = subprocess.run(["lipo", "-archs", sys.executable], capture_output=True, text=True)
    except OSError:
        return [own_arch()]
    if result.returncode != 0:
        return [own_arch()]
    return result.stdout.split()


def target_arch() -> str | None:
    """Waarvoor macOS bouwt: universal2 als de Python beide architecturen heeft.

    ``universal2`` bevat Intel en Apple Silicon in één app. Heeft de Python maar
    één architectuur (bijvoorbeeld een installatie via Homebrew), dan bouwen we
    die ene; de app werkt dan alleen op die soort Mac.
    """
    # De render-engine brengt numpy en pedalboard mee; die worden per
    # architectuur geïnstalleerd, niet universal2. Een universal2-build faalt
    # dan in PyInstaller ("not a fat binary"). Daarom bouwen we voor de chip
    # van deze Mac, tenzij SCANNER_UNIVERSAL=1 erom vraagt (en de wheels dat
    # ook echt zijn).
    archs = python_archs()
    if os.environ.get("SCANNER_UNIVERSAL") == "1" and {"x86_64", "arm64"} <= set(archs):
        return "universal2"
    return own_arch()


def pyinstaller_args(name: str, windowed: bool, onefile: bool) -> list[str]:
    """De argumenten die voor beide platformen gelijk zijn."""
    folder_sep = os.pathsep  # ':' op macOS en Linux, ';' op Windows
    args = [
        "--name", name,
        "--noconfirm",
        "--clean",
        "--distpath", str(DIST),
        "--workpath", str(WORK),
        "--specpath", str(WORK),
        "--add-data", f"{WEB_DIR}{folder_sep}web",
    ]
    for module in EXCLUDES:
        args += ["--exclude-module", module]
    # De render-engine (engine/) draait in hetzelfde pakket, gestart met --render.
    # pedalboard en soundfile hebben eigen binaire bibliotheken (JUCE, libsndfile)
    # en pyflp laadt zijn event-klassen dynamisch: daarom alles meenemen.
    args += [
        "--hidden-import", "engine.cli",
        "--hidden-import", "engine.keys",
        "--hidden-import", "engine.tempo",
        "--collect-submodules", "engine",
        "--collect-all", "pedalboard",
        "--collect-all", "soundfile",
        "--collect-all", "_soundfile_data",
        "--collect-submodules", "pyflp",
    ]
    if sys.platform == "darwin":
        # pywebview laadt zijn backend tijdens het starten, dus PyInstaller ziet
        # die import niet vanzelf; zonder deze regels opent de app in een pakket
        # geen venster meer en valt hij terug op de browser.
        args += ["--collect-all", "webview", "--hidden-import", "webview.platforms.cocoa"]
    if sys.platform == "win32":
        # Op Windows is de backend WebView2 via pythonnet: dat laadt .NET en een
        # eigen brug-DLL tijdens het starten, dus ook hier moet alles mee in
        # plaats van wat PyInstaller uit de imports zou afleiden.
        args += [
            "--collect-all", "webview",
            "--collect-all", "pythonnet",
            "--collect-all", "clr_loader",
            "--hidden-import", "webview.platforms.winforms",
        ]
    args.append("--windowed" if windowed else "--console")
    args.append("--onefile" if onefile else "--onedir")
    return args


def run_pyinstaller(args: list[str]) -> None:
    # Het startpunt is server.py; dat bestand is ook het losse scanproces, want
    # het stuurt --worker door naar scan_manager (zie de onderkant van het bestand).
    command = [sys.executable, "-m", "PyInstaller", *args, str(ENTRY)]
    print("$ " + " ".join(command))
    # stdin=DEVNULL: gestart vanuit een app of hub zonder Terminal is er geen
    # geldig invoerkanaal, en dan crasht het hulpproces van PyInstaller met
    # "init_sys_streams: Bad file descriptor".
    subprocess.run(command, check=True, cwd=HERE, stdin=subprocess.DEVNULL)


def stamp_bundle_version(app: Path, version: str) -> None:
    """Zet het versienummer in de Info.plist van de .app.

    PyInstaller laat die op 0.0.0 staan; dan staat er in het Dock en in de
    Verkenner een verkeerd nummer.
    """
    path = app / "Contents" / "Info.plist"
    with open(path, "rb") as handle:
        info = plistlib.load(handle)
    info["CFBundleShortVersionString"] = version
    info["CFBundleVersion"] = version
    info["CFBundleName"] = APP_NAME
    # De app is ook een lokale server. Zonder deze regel zet macOS hem op de
    # achtergrond in App Nap, en dan doet een verzoek aan /api/insights er
    # tientallen seconden over terwijl dezelfde query los 0,4 s kost.
    info["NSAppSleepDisabled"] = True
    # Zonder deze zin stopt macOS de app zodra een sessie de microfoon vraagt.
    info["NSMicrophoneUsageDescription"] = (
        "Scanner records vocals and instruments in a session when you press Rec."
    )
    with open(path, "wb") as handle:
        plistlib.dump(info, handle)


def sign_identity() -> str | None:
    """De identiteit waarmee we ondertekenen, als de bouwer er een heeft.

    Zet ``SCANNER_SIGN_IDENTITY`` op bijvoorbeeld ``Developer ID Application:
    Jouw Naam (TEAMID)`` om met een echt Apple-certificaat te ondertekenen.
    Zonder die variabele ondertekenen we ad-hoc: geldig voor deze Mac, maar
    zonder naam die macOS herkent.
    """
    value = os.environ.get("SCANNER_SIGN_IDENTITY") or os.environ.get("SCANUR_SIGN_IDENTITY") or ""
    return value.strip() or None


def resign_bundle(app: Path) -> str:
    """Onderteken de bundel opnieuw, nu de Info.plist klopt.

    PyInstaller ondertekent de app zelf, maar doet dat vóór wij het
    versienummer in de Info.plist zetten. Daarmee is die handtekening meteen
    ongeldig: ``codesign --verify`` zegt “invalid Info.plist (plist or signature
    have been modified)”. macOS vertrouwt een app met een gebroken handtekening
    niet als app, en dan is hij in Systeeminstellingen niet toe te voegen aan
    Volledige schijftoegang en verschijnt hij niet bij Bestanden en mappen.
    Daarom: eerst de plist aanpassen, dan opnieuw ondertekenen.
    """
    identity = sign_identity() or "-"
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", identity, str(app)],
        check=True,
        capture_output=True,
    )
    check = subprocess.run(
        ["codesign", "--verify", "--strict", str(app)],
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        print(check.stderr.strip(), file=sys.stderr)
        raise SystemExit("de handtekening van de app klopt niet; bouw opnieuw vanaf een lege build/")
    return "ad-hoc" if identity == "-" else identity


def make_dmg(app: Path, dmg: Path) -> None:
    """Zet de app op een schijfkopie met een verwijzing naar Programma's.

    Slepen naar Programma's is zo één beweging; zonder die verwijzing moet je
    zelf een Finder-venster openen om de app weg te zetten.
    """
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        shutil.copytree(app, stage / app.name, symlinks=True)
        (stage / "Applications").symlink_to("/Applications")
        dmg.unlink(missing_ok=True)
        subprocess.run(
            [
                "hdiutil", "create",
                "-volname", APP_NAME,
                "-srcfolder", str(stage),
                "-ov", "-format", "UDZO", "-quiet",
                str(dmg),
            ],
            check=True,
        )
    print(f"dmg: {dmg} ({dmg.stat().st_size / 2**20:.1f} MB)")


def build_macos(version: str) -> int:
    icns = PACKAGING / "FLPScanner.icns"
    if not icns.exists():
        print(f"{icns} ontbreekt; draai eerst: python3.12 packaging/make_icon.py", file=sys.stderr)
        return 1

    arch = target_arch()
    args = pyinstaller_args(APP_NAME, windowed=True, onefile=False)
    args += ["--icon", str(icns), "--osx-bundle-identifier", BUNDLE_ID]
    if arch:
        args += ["--target-arch", arch]
    run_pyinstaller(args)

    app = DIST / f"{APP_NAME}.app"
    if not app.is_dir():
        print(f"geen .app gebouwd op {app}", file=sys.stderr)
        return 1
    stamp_bundle_version(app, version)
    # Pas hierna ondertekenen, zie resign_bundle: een aangepaste Info.plist
    # maakt de handtekening van PyInstaller ongeldig.
    signed = resign_bundle(app)
    # PyInstaller laat de map waaruit de .app is opgebouwd ook staan; die is
    # hetzelfde als de app zelf en zou in dist alleen verwarren.
    shutil.rmtree(DIST / APP_NAME, ignore_errors=True)

    binary = app / "Contents" / "MacOS" / APP_NAME
    archs = subprocess.run(["lipo", "-archs", str(binary)], capture_output=True, text=True).stdout.strip()
    label = "universal" if "arm64" in archs and "x86_64" in archs else (archs or arch or "onbekend")
    print(f"app: {app} ({archs or arch}), handtekening: {signed}")

    dmg = DIST / f"Scanner-macOS-{label}.dmg"
    make_dmg(app, dmg)
    if signed == "ad-hoc":
        print(
            "\nDe app is ad-hoc ondertekend: geldig op deze Mac (macOS ziet hem als app, dus "
            "hij is toe te voegen aan Volledige schijftoegang), maar zonder naam die een andere "
            "Mac vertrouwt. Komt hij via internet of AirDrop ergens anders binnen, dan houdt "
            "Gatekeeper hem tegen: rechtsklik op de app en kies Open, of\n"
            f"  xattr -dr com.apple.quarantine \"/Applications/{APP_NAME}.app\"\n"
            "Ondertekenen met een Developer ID? Zet SCANNER_SIGN_IDENTITY en bouw opnieuw."
        )
    return 0


def build_windows(version: str) -> int:
    ico = PACKAGING / "FLPScanner.ico"
    if not ico.exists():
        print(f"{ico} ontbreekt; draai eerst: python3.12 packaging/make_icon.py", file=sys.stderr)
        return 1

    bits = struct.calcsize("P") * 8
    name = f"Scanner-{bits}bit"
    args = pyinstaller_args(name, windowed=True, onefile=True)
    args += ["--icon", str(ico)]
    run_pyinstaller(args)

    exe = DIST / f"{name}.exe"
    if not exe.is_file():
        print(f"geen .exe gebouwd op {exe}", file=sys.stderr)
        return 1
    print(f"exe: {exe} ({exe.stat().st_size / 2**20:.1f} MB, {bits}-bits Python)")

    other = 32 if bits == 64 else 64
    print(
        f"\nVoor de {other}-bits versie: installeer Python {other}-bits en draai dit script "
        "opnieuw met die Python. PyInstaller kan niet over platforms of bitbreedtes heen "
        "bouwen, dus beide bestanden worden hier op Windows gemaakt."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bouw een pakket van Scanner.")
    parser.add_argument("--target", choices=("macos", "windows"), default=None,
                        help="waarvoor je bouwt (standaard: dit systeem)")
    parser.add_argument("--version", default=DEFAULT_VERSION, help=f"versienummer (standaard {DEFAULT_VERSION})")
    args = parser.parse_args(argv)

    target = args.target or ("macos" if sys.platform == "darwin" else "windows")
    if target == "macos" and sys.platform != "darwin":
        print("Een .dmg bouwen kan alleen op macOS.", file=sys.stderr)
        return 2
    if target == "windows" and not sys.platform.startswith("win"):
        print(
            "Een .exe bouwen kan alleen op Windows: PyInstaller neemt de Python van dit "
            "systeem mee en bouwt niet over platforms heen. Vanaf een Mac gaat het met "
            "een Windows-Python onder Wine; zie ‘De .exe bouwen’ in de README.",
            file=sys.stderr,
        )
        return 2
    if not ENTRY.is_file():
        print(f"startpunt ontbreekt: {ENTRY}", file=sys.stderr)
        return 2

    version = args.version.strip() or DEFAULT_VERSION
    ensure_builder()
    DIST.mkdir(exist_ok=True)
    return build_macos(version) if target == "macos" else build_windows(version)


if __name__ == "__main__":
    raise SystemExit(main())
