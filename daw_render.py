"""Een volledige render door FL Studio zelf, met alle effecten en plugins.

De eigen engine van DAWScanner rendert rauw (zonder effecten). Wie het project wil horen
zoals het in FL klinkt — Auto-Tune, mixer, sends, alles — laat FL het doen. FL
kan dat vanaf de opdrachtregel (Image-Line, "Exporting Audio & MIDI"):

    macOS:   ".../FL Studio 2025.app/Contents/MacOS/OsxFL" -R -Ewav -F"<map>/"
    Windows: FL64.exe /R /Ewav "<project.flp>"

Op de Mac werkt het alleen zo: het programma in de app rechtstreeks starten,
met een *map* (getest met FL Studio 2025 op 5 nov 2026). Via ``open … --args``
negeert FL de opdracht en opent hij alleen zijn welkomstscherm.

DAWScanner rendert een *kopie* van het project, alleen in een eigen tijdelijke
map; de map van de gebruiker wordt niet aangeraakt. FL schrijft de wav naast
die kopie. Op de Mac blijft FL daarna openstaan: zodra de wav een paar
seconden niet meer groeit, sluit DAWScanner de FL die hij zelf startte.

Logic Pro heeft geen opdrachtregel om te renderen; daar blijft de engine.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

# Geen punt vooraan: een verborgen bestand (".naam.flp") laat FL op de Mac links
# liggen; hij opende dan alleen het welkomstscherm en renderde niets.
PREFIX = "dawscanner-render-"
DEFAULT_TIMEOUT = 30 * 60  # seconden; een lange track met zware plugins
OUTPUT_EXTS = (".wav", ".mp3", ".ogg", ".flac")


class DawError(RuntimeError):
    """Iets wat de gebruiker moet weten: FL ontbreekt, staat al open, geen wav."""


# ----------------------------------------------------------------- FL vinden
def _version_key(path: str) -> tuple:
    """"FL Studio 2025.app" > "FL Studio 21.app": op de getallen in de naam."""
    numbers = [int(n) for n in re.findall(r"\d+", os.path.basename(path.rstrip("/\\")))]
    return tuple(numbers) or (0,)


def find_fl_studio() -> dict | None:
    """De nieuwste FL Studio op deze computer, of None.

    ``DAWSCANNER_FL_APP`` wijst er een aan (een andere schijf, of een test).
    """
    override = os.environ.get("DAWSCANNER_FL_APP", "").strip()
    if override and os.path.exists(override):
        if override.lower().endswith(".app"):
            return {"platform": "mac", "app": override, "name": os.path.basename(override)[:-4]}
        return {"platform": "win" if os.name == "nt" else "other", "app": override,
                "name": os.path.basename(override)}
    if sys.platform == "darwin":
        apps = glob.glob("/Applications/FL Studio*.app") + glob.glob(
            os.path.expanduser("~/Applications/FL Studio*.app"))
        apps = [path for path in apps if os.path.isdir(path)]
        if apps:
            app = max(apps, key=_version_key)
            return {"platform": "mac", "app": app, "name": os.path.basename(app)[:-4]}
        return None
    if os.name == "nt":
        roots = []
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            roots += glob.glob(os.path.join(base, "Image-Line", "FL Studio*"))
        for root in sorted(roots, key=_version_key, reverse=True):
            for exe in ("FL64.exe", "FL.exe"):
                path = os.path.join(root, exe)
                if os.path.isfile(path):
                    return {"platform": "win", "app": path, "name": os.path.basename(root)}
    return None


def fl_running(fl: dict) -> bool:
    """Staat FL Studio al open? Dan negeert hij een nieuwe opdracht om te renderen."""
    try:
        if fl["platform"] == "mac":
            binary = os.path.join(fl["app"], "Contents", "MacOS")
            done = subprocess.run(["pgrep", "-f", binary], capture_output=True, text=True, timeout=10)
            return bool(done.stdout.strip())
        if fl["platform"] == "win":
            exe = os.path.basename(fl["app"])
            done = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"],
                                  capture_output=True, text=True, timeout=10)
            return exe.lower() in done.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False
    return False


def program(fl: dict) -> str:
    """Het uitvoerbare bestand: in een Mac-app het programma in Contents/MacOS."""
    if fl["platform"] != "mac":
        return fl["app"]
    folder = os.path.join(fl["app"], "Contents", "MacOS")
    if os.path.isfile(os.path.join(folder, "OsxFL")):
        return os.path.join(folder, "OsxFL")
    try:
        names = sorted(name for name in os.listdir(folder) if not name.startswith("."))
    except OSError:
        names = []
    return os.path.join(folder, names[0] if names else "OsxFL")


def render_command(fl: dict, flp: str) -> list[str]:
    """Het commando dat FL laat renderen.

    Mac: het programma zelf, met de map waar alleen de kopie in staat (een
    bestand of ``open --args`` negeert FL op de Mac). Windows: volgens de
    handleiding met het projectbestand.
    """
    if fl["platform"] == "mac":
        return [program(fl), "-R", "-Ewav", "-F" + os.path.dirname(os.path.abspath(flp)) + os.sep]
    return [fl["app"], "/R", "/Ewav", flp]


# ----------------------------------------------------------------- renderen
def _staging(flp: str) -> tuple[str, str]:
    """Een kopie van het project, alleen in een eigen tijdelijke map.

    FL rendert op de Mac een hele map, dus daar mag niets anders in staan. De
    map van de gebruiker blijft zo helemaal onaangeroerd. Samples staan in FL
    met een absoluut pad; die vindt FL vanuit elke map.
    """
    temp = tempfile.mkdtemp(prefix="dawscanner-fl-")
    target = os.path.join(temp, f"{PREFIX}{uuid.uuid4().hex[:10]}.flp")
    shutil.copy2(flp, target)
    return target, temp


def _outputs(staged: str) -> list[str]:
    """Wat FL in de tijdelijke map schreef: audio naast de kopie."""
    folder = os.path.dirname(staged)
    stem = os.path.splitext(staged)[0]
    named = [stem + ext for ext in OUTPUT_EXTS if os.path.isfile(stem + ext)]
    if named:
        return named
    try:
        return sorted(os.path.join(folder, name) for name in os.listdir(folder)
                      if name.lower().endswith(OUTPUT_EXTS))
    except OSError:
        return []


def _cleanup(staged: str, temp_dir: str) -> None:
    """Ruim alleen op wat DAWScanner zelf maakte: namen die met de eigen prefix beginnen."""
    stem = os.path.basename(os.path.splitext(staged)[0])
    folder = os.path.dirname(staged)
    if not stem.startswith(PREFIX):
        return
    for name in os.listdir(folder):
        if name.startswith(stem):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
    if temp_dir:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _stop(proc) -> None:
    """De FL die DAWScanner zelf startte netjes sluiten, en anders hard."""
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=15)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
            proc.wait(timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass


# Zo lang moet de wav gelijk blijven voordat hij als klaar geldt (FL op de Mac
# sluit zelf niet af na het renderen).
STABLE_SECONDS = 8.0
# FL schrijft eerst alleen de kop van de wav (44 bytes) en laadt dan nog plugins;
# pas met echte audio erin telt een stilstaand bestand als klaar. Blijft het
# na EMPTY_SECONDS bij alleen een kop, dan is de render mislukt.
MIN_AUDIO_BYTES = 4096
EMPTY_SECONDS = 180.0


def _to_pcm16(path: str) -> None:
    """FL schrijft 32-bit float; als 16-bit is hij half zo groot en speelt hij overal."""
    try:
        import soundfile as sf
    except ImportError:
        return
    try:
        data, rate = sf.read(path, dtype="float32", always_2d=True)
        temp = path + ".pcm16.wav"
        sf.write(temp, data.clip(-1.0, 1.0), rate, subtype="PCM_16", format="WAV")
        os.replace(temp, path)
    except Exception:  # noqa: BLE001 - de float-wav is ook gewoon bruikbaar
        pass


def render(flp: str, out_wav: str, fl: dict | None = None, timeout: float = DEFAULT_TIMEOUT,
           progress=None, should_stop=None) -> dict:
    """Laat FL Studio ``flp`` renderen en zet de wav op ``out_wav``.

    ``progress(percent, message)`` krijgt een paar tussenstanden (FL meldt zelf
    niets terug). ``should_stop()`` kan de render afbreken.
    """
    fl = fl or find_fl_studio()
    if fl is None:
        raise DawError("FL Studio is not installed on this computer, so a full render is not possible.")
    if not os.path.isfile(flp):
        raise DawError("The project file is not there (any more).")
    if fl_running(fl):
        raise DawError(f"Close {fl['name']} first: it only renders from the command line when it is not open yet.")
    report = progress or (lambda *_: None)
    started = time.time()
    staged, temp_dir = _staging(flp)
    # De foutuitvoer naar een bestand: een volle pijp zou FL laten wachten.
    errors = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
    try:
        report(5, f"Rendering in {fl['name']}")
        proc = subprocess.Popen(render_command(fl, staged), stdout=subprocess.DEVNULL, stderr=errors,
                                cwd=temp_dir)
        last_size, stable_since = -1, 0.0
        try:
            while proc.poll() is None:
                elapsed = time.time() - started
                if should_stop and should_stop():
                    raise DawError("stopped")
                if elapsed > timeout:
                    raise DawError(f"{fl['name']} did not finish within {int(timeout / 60)} minutes.")
                found = _outputs(staged)
                if found:
                    size = os.path.getsize(found[0])
                    if size != last_size:
                        last_size, stable_since = size, time.time()
                    elif size > MIN_AUDIO_BYTES and time.time() - stable_since >= STABLE_SECONDS:
                        break  # klaar; FL blijft op de Mac zelf openstaan
                    elif time.time() - stable_since >= EMPTY_SECONDS:
                        # Alleen een kop, en dat blijft zo. Een stil project geeft
                        # wel een volle wav (met nullen), dus dit is een mislukte render.
                        raise DawError(f"{fl['name']} started the render but wrote no audio.")
                    report(min(90, 50 + int(elapsed / 6)), f"Writing the audio in {fl['name']}")
                else:
                    # FL meldt geen voortgang; een rustig oplopende balk.
                    report(min(50, 5 + int(elapsed / 3)), f"Rendering in {fl['name']}")
                time.sleep(1)
        finally:
            _stop(proc)
        # Op Windows kan FL net na het afsluiten nog schrijven; heel even wachten.
        for _ in range(20):
            found = _outputs(staged)
            if found:
                break
            time.sleep(0.5)
        if not found:
            errors.seek(0)
            error = errors.read().strip()
            raise DawError(f"{fl['name']} closed without writing audio" + (f": {error[:200]}" if error else "."))
        _to_pcm16(found[0])
        os.makedirs(os.path.dirname(os.path.abspath(out_wav)), exist_ok=True)
        temp_out = out_wav + ".part"
        shutil.move(found[0], temp_out)
        os.replace(temp_out, out_wav)
        report(100, "Done")
        return {"ok": True, "path": out_wav, "seconds": round(time.time() - started, 1),
                "app": fl["name"], "source": "fl"}
    finally:
        errors.close()
        _cleanup(staged, temp_dir)
