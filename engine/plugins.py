"""Plugins van deze computer vinden, laden en op hun opgeslagen preset zetten.

Pedalboard laadt VST3 (elk systeem) en Audio Units (alleen macOS). Een project
noemt zijn plugins op naam, soms met een pad of (Logic) met de drie codes van
een Audio Unit; dit bestand zoekt daar het geïnstalleerde bestand bij.

Presets
-------
Een DAW bewaart de toestand van een plugin als een blob in zijn eigen formaat.
Pedalboard zet een toestand terug via ``raw_state``, dat voor elk formaat iets
anders verwacht:

* Audio Unit: een property list ("ClassInfo"), precies wat Logic bewaart.
  Plugins gebouwd met JUCE zetten hun eigen toestand onder ``jucePluginState``.
* VST3: JUCE's eigen verpakking (magic ``VC2!`` + XML met de component- en
  controllertoestand in JUCE's base64).

Omdat het formaat van FL Studio niet beschreven is, probeert
:func:`restore_state` een handvol verpakkingen en houdt de eerste waarbij de
plugin echt van instelling verandert. Lukt geen enkele, dan blijft de plugin op
zijn standaardklank en meldt de render dat.
"""

from __future__ import annotations

import hashlib
import os
import plistlib
import re
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

_LOCK = threading.Lock()
_SCAN: list["PluginFile"] | None = None
_CACHE: dict[str, object] = {}

JUCE_XML_MAGIC = 0x21324356  # "VC2!"
_JUCE_B64 = ".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+"
_JUCE_B64_INDEX = {char: index for index, char in enumerate(_JUCE_B64)}


# --------------------------------------------------------------------- vinden
@dataclass
class PluginFile:
    path: str
    name: str  # zoals de plugin zich noemt ("Pro-Q 3")
    format: str  # "vst3" | "au"
    vendor: str = ""
    load_name: str = ""  # naam voor load_plugin(plugin_name=...) bij een bundel met meer plugins
    au_codes: tuple[str, str, str] | None = None  # (type, subtype, fabrikant)
    instrument: bool = False
    normalised: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        if not self.normalised:
            self.normalised = normalise_name(self.name)

    def as_dict(self) -> dict:
        return {
            "name": self.name, "vendor": self.vendor, "format": self.format, "path": self.path,
            "instrument": self.instrument,
        }


def normalise_name(value: str) -> str:
    value = re.sub(r"\s*\((64|32)[- ]?bit\)", " ", value or "", flags=re.IGNORECASE)
    value = re.sub(r"\.(vst3|component|vst|dll|clap)$", "", value.replace("\\", "/").split("/")[-1], flags=re.I)
    value = re.sub(r"^(ff|fabfilter)\s+", "", value, flags=re.I)  # "FF Pro-Q 2" = "Pro-Q 2"
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def vst3_directories() -> list[Path]:
    home = Path.home()
    found: list[Path] = []
    if sys.platform == "darwin":
        found += [home / "Library/Audio/Plug-Ins/VST3", Path("/Library/Audio/Plug-Ins/VST3")]
    elif sys.platform.startswith("win"):
        for variable in ("COMMONPROGRAMFILES", "PROGRAMFILES", "PROGRAMFILES(X86)"):
            base = os.environ.get(variable)
            if base:
                found.append(Path(base) / "Common Files" / "VST3" if "COMMON" not in variable else Path(base) / "VST3")
    else:
        found += [home / ".vst3", home / ".local/lib/vst3", Path("/usr/lib/vst3"), Path("/usr/local/lib/vst3"),
                  Path("/usr/lib/x86_64-linux-gnu/vst3")]
    for extra in os.environ.get("VST3_PATH", "").split(os.pathsep) + extra_directories():
        if extra:
            found.append(Path(extra))
    return _unique_dirs(found)


def vst2_directories() -> list[Path]:
    """VST2 kan Pedalboard niet laden; alleen om te kunnen zeggen waarom een plugin ontbreekt."""
    home = Path.home()
    found: list[Path] = []
    if sys.platform == "darwin":
        found += [home / "Library/Audio/Plug-Ins/VST", Path("/Library/Audio/Plug-Ins/VST")]
    elif sys.platform.startswith("win"):
        for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
            base = os.environ.get(variable)
            if base:
                found += [Path(base) / "VSTPlugins", Path(base) / "Steinberg" / "VSTPlugins",
                          Path(base) / "Common Files" / "VST2"]
    found += [Path(extra) for extra in extra_directories()]
    return _unique_dirs(found)


EXTRA_DIRS: list[str] = []  # door de server gezet uit Instellingen


def extra_directories() -> list[str]:
    """Extra pluginmappen uit Instellingen (het renderproces krijgt ze als DAWSCANNER_PLUGIN_DIRS)."""
    from_env = [d for d in os.environ.get("DAWSCANNER_PLUGIN_DIRS", "").split(os.pathsep) if d.strip()]
    return list(dict.fromkeys([*EXTRA_DIRS, *from_env]))


def _unique_dirs(found: list[Path]) -> list[Path]:
    out: list[Path] = []
    for directory in found:
        if directory.is_dir() and directory not in out:
            out.append(directory)
    return out


def au_directories() -> list[Path]:
    home = Path.home()
    found: list[Path] = []
    if sys.platform == "darwin":
        # Niet /System/Library/Components: Apples eigen AU's (AUDelay, AUDynamicsProcessor)
        # blijven hangen als ze buiten een app geladen worden.
        found += [home / "Library/Audio/Plug-Ins/Components", Path("/Library/Audio/Plug-Ins/Components")]
    for extra in os.environ.get("AU_PATH", "").split(os.pathsep) + extra_directories():
        if extra:
            found.append(Path(extra))
    return _unique_dirs(found)


def _fourcc(value) -> str:
    if isinstance(value, int):
        return value.to_bytes(4, "big").decode("latin-1")
    return str(value or "")[:4]


def _vst3_entries(bundle: Path) -> list[PluginFile]:
    name = bundle.stem
    vendor = ""
    instrument = False
    module = bundle / "Contents" / "Resources" / "moduleinfo.json"
    if module.is_file():
        try:
            import json

            data = json.loads(module.read_text("utf-8", "replace"))
            vendor = str((data.get("Factory Info") or {}).get("Vendor") or vendor)
            classes = [c for c in data.get("Classes", []) if c.get("Category") == "Audio Module Class"]
            instrument = any("Instrument" in str(c.get("Sub Categories", "")) for c in classes)
        except Exception:
            pass
    return [PluginFile(str(bundle), name, "vst3", vendor=vendor, instrument=instrument)]


def _vst2_entries(bundle: Path) -> list[PluginFile]:
    return [PluginFile(str(bundle), bundle.stem, "vst2")]


def _au_entries(bundle: Path) -> list[PluginFile]:
    info = bundle / "Contents" / "Info.plist"
    try:
        with info.open("rb") as handle:
            data = plistlib.load(handle)
    except Exception:
        return [PluginFile(str(bundle), bundle.stem, "au")]
    entries: list[PluginFile] = []
    for component in data.get("AudioComponents") or []:
        full = str(component.get("name") or bundle.stem)
        vendor, _, short = full.partition(": ")
        if not short:
            vendor, short = "", full
        kind = _fourcc(component.get("type"))
        codes = (kind, _fourcc(component.get("subtype")), _fourcc(component.get("manufacturer")))
        entries.append(PluginFile(
            str(bundle), short.strip(), "au", vendor=vendor.strip(), load_name=full,
            au_codes=codes, instrument=kind in ("aumu", "augn"),
        ))
    return entries or [PluginFile(str(bundle), bundle.stem, "au")]


def scan(refresh: bool = False) -> list[PluginFile]:
    """Alle VST3- en AU-plugins op deze computer (op naam gesorteerd)."""
    global _SCAN
    with _LOCK:
        if _SCAN is not None and not refresh:
            return list(_SCAN)
        found: list[PluginFile] = []
        seen: set[str] = set()
        for suffix, directories, reader in ((".vst3", vst3_directories(), _vst3_entries),
                                            (".component", au_directories(), _au_entries),
                                            (".vst", vst2_directories(), _vst2_entries),
                                            (".dll", vst2_directories() if sys.platform.startswith("win") else [],
                                             _vst2_entries)):
            for directory in directories:
                try:
                    candidates = list(directory.rglob(f"*{suffix}"))
                except OSError:
                    continue
                for entry in candidates:
                    try:
                        resolved = str(entry.resolve())
                    except OSError:
                        continue
                    if resolved in seen or entry.suffix.lower() != suffix:
                        continue
                    seen.add(resolved)
                    found.extend(reader(entry))
        found.sort(key=lambda item: (item.name.casefold(), item.format))
        _SCAN = found
        return list(found)


def find(
    names: list[str],
    path: str = "",
    au_codes: tuple[str, str, str] | None = None,
    prefer: tuple[str, ...] = ("vst3", "au"),
    instrument: bool | None = None,
) -> list[PluginFile]:
    """Geïnstalleerde plugins die bij een projectslot passen, beste eerst (zonder VST2).

    Volgorde: dezelfde AU-codes, hetzelfde bestand, dezelfde naam (in de
    volgorde van ``prefer``), dan een naam die de andere bevat.
    """
    plugins = [item for item in scan() if item.format != "vst2"]
    results: list[PluginFile] = []

    def add(item: PluginFile) -> None:
        if item not in results and (instrument is None or item.instrument == instrument or item.format == "vst3"):
            results.append(item)

    if au_codes:
        for item in plugins:
            if item.au_codes == tuple(au_codes):
                add(item)
    if path:
        stored = path.replace("\\", "/").rstrip("/")
        for item in plugins:
            if item.path.rstrip("/") == stored:
                add(item)
        names = [*names, stored.split("/")[-1]]
    wanted = [normalise_name(n) for n in names if n]
    wanted = [w for w in dict.fromkeys(wanted) if w]
    rank = {fmt: index for index, fmt in enumerate(prefer)}
    exact = [p for p in plugins if p.normalised in wanted]
    exact.sort(key=lambda p: (wanted.index(p.normalised), rank.get(p.format, 9)))
    for item in exact:
        add(item)
    loose = [p for p in plugins if p not in exact and any(
        len(w) >= 4 and len(p.normalised) >= 4 and (w in p.normalised or p.normalised in w) for w in wanted)]
    loose.sort(key=lambda p: (abs(len(p.normalised) - len(wanted[0])) if wanted else 0, rank.get(p.format, 9)))
    for item in loose:
        add(item)
    return results


def only_vst2(names: list[str]) -> bool:
    """Staat deze plugin hier alleen als VST2 (die een render niet kan laden)?"""
    wanted = {normalise_name(n) for n in names if n}
    return any(item.format == "vst2" and item.normalised in wanted for item in scan())


# ------------------------------------------------------------ gezondheidscheck
HEALTH_VERSION = 2  # hoger zetten als de manier van laden verandert: dan wordt alles opnieuw getest
PROBE_TIMEOUT = 45  # seconden
# Grote samplers laden hun bibliotheek bij het openen; die krijgen meer tijd.
SLOW_PLUGINS = ("kontakt", "omnisphere", "keyscape", "trilian", "spitfire", "bbc symphony",
                "superior drummer", "ezdrummer", "addictive drums", "opus", "halion", "vienna")
SLOW_PROBE_TIMEOUT = 180
RETRY_TIMEOUT_AFTER = 24 * 3600  # een plugin die te traag was: na een dag opnieuw proberen


def probe_timeout(item: PluginFile) -> int:
    name = f"{item.name} {item.load_name or ''}".casefold()
    return SLOW_PROBE_TIMEOUT if any(slow in name for slow in SLOW_PLUGINS) else PROBE_TIMEOUT
_HEALTH: dict[str, dict] | None = None


def _health_path() -> Path:
    base = os.environ.get("DAWSCANNER_CACHE_DIR")
    if base:
        return Path(base) / "plugin-health.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "DAWScanner" / "plugin-health.json"
    return Path.home() / ".cache" / "scanner" / "plugin-health.json"


def _health_key(item: PluginFile) -> str:
    try:
        stamp = int(os.stat(item.path).st_mtime)
    except OSError:
        stamp = 0
    return f"v{HEALTH_VERSION}|{item.path}|{item.load_name}|{stamp}"


def probe_command(item: PluginFile) -> list[str]:
    args = ["--probe-plugin", item.path]
    if item.load_name:
        args += ["--plugin-name", item.load_name]
    if getattr(sys, "frozen", False):
        return [sys.executable, "--render", *args]
    return [sys.executable, "-m", "engine.cli", *args]


def health(item: PluginFile) -> dict:
    """Laadt deze plugin goed? Eén keer per pluginversie getest in een los proces.

    Een plugin die bij het laden blijft hangen (een activatievenster, een
    licentiecheck) of crasht, zou anders de hele render meenemen. Het
    resultaat wordt bewaard, zodat de volgende render niet opnieuw wacht.
    """
    import json
    import subprocess

    global _HEALTH
    if os.environ.get("DAWSCANNER_PLUGIN_PROBE", "1") == "0":
        return {"ok": True}
    path = _health_path()
    key = _health_key(item)
    with _LOCK:
        if _HEALTH is None:
            try:
                _HEALTH = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                _HEALTH = {}
        known = _HEALTH.get(key)
    if known is not None:
        # Te traag geweest: na een dag opnieuw (en een oude meting zonder tijd meteen).
        slow = "does not finish loading" in str(known.get("error") or "")
        if not slow or time.time() - known.get("at", 0) < RETRY_TIMEOUT_AFTER:
            return known
    result: dict
    limit = probe_timeout(item)
    try:
        done = subprocess.run(probe_command(item), capture_output=True, text=True, timeout=limit,
                              cwd=str(Path(__file__).resolve().parent.parent) if not getattr(sys, "frozen", False) else None)
        lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
        data = json.loads(lines[-1]) if lines else {}
        if data.get("ok"):
            result = {"ok": True, "instrument": bool(data.get("instrument"))}
        else:
            result = {"ok": False, "error": str(data.get("error") or f"exit code {done.returncode}")[:200]}
    except subprocess.TimeoutExpired:
        result = {"ok": False, "slow": True, "at": time.time(),
                  "error": f"does not finish loading within {limit} s "
                           "(maybe it waits for an activation or licence window); tried again tomorrow"}
    except (OSError, ValueError) as exc:
        result = {"ok": False, "error": str(exc)[:200]}
    with _LOCK:
        _HEALTH[key] = result
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(_HEALTH, indent=0), "utf-8")
        except OSError:
            pass
    return result


def known_health(item: PluginFile) -> dict | None:
    """Het bewaarde testresultaat van deze plugin, zonder te testen."""
    import json

    global _HEALTH
    with _LOCK:
        if _HEALTH is None:
            try:
                _HEALTH = json.loads(_health_path().read_text("utf-8"))
            except (OSError, ValueError):
                _HEALTH = {}
        return _HEALTH.get(_health_key(item))


def forget_health() -> None:
    """Na een update of activatie van plugins: alles opnieuw testen."""
    global _HEALTH
    with _LOCK:
        _HEALTH = {}
        try:
            _health_path().unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------- laden
def _names_in_error(message: str) -> list[str]:
    """Pedalboard noemt bij een bundel met meer plugins de namen die het wel kent."""
    tail = message.split("provide one of", 1)[-1] if "provide one of" in message else message
    return [name for name in re.findall(r'"([^"]+)"', tail)]


def open_plugin(path: str, name: str = "") -> object:
    """``load_plugin`` met een naam zoals hij in de Info.plist staat.

    Pedalboard noemt de plugins in een bundel soms anders ("Guitar Rig 7 FX"
    in plaats van "Native Instruments: Guitar Rig 7 FX"); dan wordt de naam
    gekozen die het best past.
    """
    from pedalboard import load_plugin

    if not name:
        return load_plugin(path)
    try:
        return load_plugin(path, plugin_name=name)
    except Exception as exc:  # noqa: BLE001
        options: list[str] = []
        try:
            from pedalboard import AudioUnitPlugin

            options = list(AudioUnitPlugin.get_plugin_names_for_file(path))
        except Exception:  # noqa: BLE001
            options = _names_in_error(str(exc))
        short = name.split(": ", 1)[-1]
        wanted = normalise_name(short)
        ranked = sorted(options, key=lambda option: (
            normalise_name(option.split(": ", 1)[-1]) != wanted,
            wanted not in normalise_name(option),
            len(option)))
        for option in ranked:
            if option == name:
                continue
            if wanted in normalise_name(option) or normalise_name(option.split(": ", 1)[-1]) == wanted:
                return load_plugin(path, plugin_name=option)
        if len(options) <= 1:
            return load_plugin(path)
        raise


def load(item: PluginFile, instance_key: str = "") -> object:
    """Een nieuwe (of voor deze instance bewaarde) Pedalboard-plugin."""
    key = f"{item.path}::{item.load_name}::{instance_key}"
    with _LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            return cached
    checked = health(item)
    if not checked.get("ok"):
        raise RuntimeError(f"{item.name} {checked.get('error') or 'could not be loaded'}; it is left out.")
    with _LOCK:
        try:
            plugin = open_plugin(item.path, item.load_name)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"{item.name} could not be loaded: {exc}") from exc
        _CACHE[key] = plugin
        return plugin


# ------------------------------------------------------------ vertraging (PDC)
LATENCY_CLICK = 256            # waar de klik in de testbuffer staat
LATENCY_MIN = 24               # minder dan dit is geen meetbare vertraging
LATENCY_MAX_MS = 30.0          # langer is galm of delay, geen pluginvertraging
LATENCY_CREST = 20.0           # een losse klik heeft een hoge piek; een staart niet


def reported_latency(plugin: object) -> int:
    """Hoeveel samples de plugin zelf meldt te vertragen (0 als hij niets meldt)."""
    try:
        value = int(getattr(plugin, "reported_latency_samples", 0) or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, min(1 << 20, value))


def measure_latency(plugin: object, sample_rate: int = 44100) -> int:
    """Meet de vertraging die een plugin nog overhoudt, in samples.

    Pedalboard haalt de vertraging er zelf uit die een plugin *meldt*
    (``reported_latency_samples``). Plugins die niets of te weinig melden
    blijven echter verschoven; deze meting stuurt er één klik door en kijkt
    waar de piek terugkomt. Negatief betekent: de uitvoer komt te vroeg.

    Galm, delay en andere effecten met een eigen staart geven 0; die horen zo
    te klinken en mogen niet worden verschoven. Een plugin die niet wil
    verwerken of niets teruggeeft telt ook als 0.
    """
    import numpy as np

    length = max(2048, int(sample_rate * 0.4))
    click = min(LATENCY_CLICK, length // 4)
    probe = np.zeros((2, length), dtype=np.float32)
    probe[:, click] = 1.0
    try:
        output = plugin(probe, sample_rate, reset=True)
    except Exception:  # noqa: BLE001 - een plugin die niet meetbaar is, telt als 0
        return 0
    data = np.asarray(output, dtype=np.float32)
    if data.ndim == 1:
        data = data[None, :]
    if data.ndim != 2 or data.size == 0:
        return 0
    if data.shape[0] > data.shape[1]:
        data = data.T
    data = np.nan_to_num(data[:2])
    envelope = np.max(np.abs(data), axis=0)
    if envelope.size == 0:
        return 0
    peak = float(envelope.max())
    if peak < 1e-4:
        return 0
    rms = float(np.sqrt(np.mean(envelope.astype(np.float64) ** 2)))
    # Een galmstaart of delay heeft veel energie na de klik; een verschoven
    # klik blijft één scherpe piek. Zo wordt een effect met staart niet
    # aangezien voor een plugin met vertraging.
    if peak < LATENCY_CREST * rms:
        return 0
    lag = int(np.argmax(envelope)) - click
    if abs(lag) < LATENCY_MIN:
        return 0
    if abs(lag) > int(sample_rate * LATENCY_MAX_MS / 1000.0):
        return 0
    return lag


# ------------------------------------------------------------- JUCE-formaten
def juce_base64_encode(data: bytes) -> str:
    """MemoryBlock::toBase64Encoding: "<lengte>." + 6-bitsgroepen, laagste bit eerst.

    Per 3 bytes (24 bits, little-endian) zijn dat precies 4 tekens.
    """
    chars = ((len(data) * 8) + 5) // 6
    padded = data + b"\x00" * (-len(data) % 3)
    out: list[str] = []
    table = _JUCE_B64
    for pos in range(0, len(padded), 3):
        value = padded[pos] | (padded[pos + 1] << 8) | (padded[pos + 2] << 16)
        out.append(table[value & 63] + table[(value >> 6) & 63] + table[(value >> 12) & 63] + table[(value >> 18) & 63])
    return f"{len(data)}." + "".join(out)[:chars]


def juce_base64_decode(text: str) -> bytes:
    text = text.strip()
    size_text, dot, body = text.partition(".")
    if not dot or not size_text.isdigit():
        raise ValueError("not JUCE base64")
    size = int(size_text)
    body = body + "." * (-len(body) % 4)
    index = _JUCE_B64_INDEX
    out = bytearray()
    for pos in range(0, len(body), 4):
        value = (index[body[pos]] | (index[body[pos + 1]] << 6) | (index[body[pos + 2]] << 12)
                 | (index[body[pos + 3]] << 18))
        out += bytes((value & 255, (value >> 8) & 255, (value >> 16) & 255))
    if len(out) < size:
        raise ValueError("JUCE base64 too short")
    return bytes(out[:size])


def juce_xml_to_binary(xml: str) -> bytes:
    raw = xml.encode("utf-8")
    return struct.pack("<II", JUCE_XML_MAGIC, len(raw)) + raw + b"\x00"


def juce_xml_from_binary(data: bytes) -> str | None:
    if len(data) > 8 and struct.unpack_from("<I", data, 0)[0] == JUCE_XML_MAGIC:
        length = struct.unpack_from("<I", data, 4)[0]
        return data[8:8 + min(len(data) - 8, length)].decode("utf-8", "replace").rstrip("\x00")
    return None


def vst3_state(component: bytes, controller: bytes | None = None) -> bytes:
    """De toestand zoals JUCE's VST3-host hem terug wil krijgen."""
    parts = [f"<IComponent>{juce_base64_encode(component)}</IComponent>"]
    if controller:
        parts.append(f"<IEditController>{juce_base64_encode(controller)}</IEditController>")
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<VST3PluginState>' + "".join(parts) + "</VST3PluginState>"
    return juce_xml_to_binary(xml)


def vst3_parts(state: bytes) -> dict[str, bytes]:
    """Component- en controllertoestand uit JUCE's VST3-verpakking."""
    xml = juce_xml_from_binary(state)
    parts: dict[str, bytes] = {}
    if not xml:
        return parts
    for name in ("IComponent", "IEditController"):
        match = re.search(rf"<{name}>([^<]*)</{name}>", xml)
        if match:
            try:
                parts[name] = juce_base64_decode(match.group(1))
            except (ValueError, KeyError):
                pass
    return parts


def au_class_info(codes: tuple[str, str, str], blob: bytes, key: str = "jucePluginState") -> bytes:
    """Een ClassInfo-plist voor een Audio Unit, met de blob onder ``key``."""
    def code(text: str) -> int:
        return int.from_bytes(text.encode("latin-1")[:4].ljust(4, b" "), "big")

    info = {"type": code(codes[0]), "subtype": code(codes[1]), "manufacturer": code(codes[2]),
            "version": 0, "name": "", key: blob}
    return plistlib.dumps(info, fmt=plistlib.FMT_XML)


# ------------------------------------------------------- preset terugzetten
def _embedded_plist(blob: bytes) -> bytes | None:
    for marker, end in ((b"<?xml", b"</plist>"), (b"bplist00", None)):
        start = blob.find(marker)
        if start < 0:
            continue
        if end:
            stop = blob.find(end, start)
            if stop > 0:
                return blob[start:stop + len(end)]
        else:
            return blob[start:]
    return None


def _fxp_chunk(blob: bytes) -> bytes | None:
    """Het opaque deel van een .fxp/.fxb ("CcnK" ... "FPCh"/"FBCh")."""
    at = blob.find(b"CcnK")
    if at < 0 or at + 60 > len(blob):
        return None
    magic = blob[at + 8:at + 12]
    if magic == b"FPCh" and at + 60 <= len(blob):
        size = struct.unpack_from(">I", blob, at + 56)[0]
        return blob[at + 60:at + 60 + size] or None
    if magic == b"FBCh" and at + 160 <= len(blob):
        size = struct.unpack_from(">I", blob, at + 156)[0]
        return blob[at + 160:at + 160 + size] or None
    return None


def _length_prefixed(blob: bytes) -> list[list[bytes]]:
    """Mogelijke indelingen als reeks blokken met een lengte (u32 of u64) ervoor."""
    found: list[list[bytes]] = []
    for skip in (0, 4, 8, 12, 16, 20, 24):
        for width, fmt in ((4, "<I"), (8, "<Q")):
            pos, blocks = skip, []
            while pos + width <= len(blob) and len(blocks) < 4:
                size = struct.unpack_from(fmt, blob, pos)[0]
                if size <= 0 or pos + width + size > len(blob):
                    break
                blocks.append(blob[pos + width:pos + width + size])
                pos += width + size
            if blocks and pos == len(blob):
                found.append(blocks)
    return found


def state_candidates(blob: bytes, fmt: str, au_codes: tuple[str, str, str] | None = None) -> list[tuple[str, bytes]]:
    """Verpakkingen van een projectblob die deze plugin zou kunnen lezen, waarschijnlijkste eerst."""
    if not blob:
        return []
    inner: list[tuple[str, bytes]] = [("raw", blob)]
    # Een AU-preset (ClassInfo-plist, zoals Logic bewaart) voor een VST3: de blobs erin.
    embedded = _embedded_plist(blob) if fmt != "au" else None
    if embedded:
        try:
            info = plistlib.loads(embedded)
        except Exception:
            info = {}
        if isinstance(info, dict):
            values = [(key, bytes(value)) for key, value in info.items() if isinstance(value, (bytes, bytearray))]
            values.sort(key=lambda kv: (kv[0] not in ("jucePluginState", "vstdata"), -len(kv[1])))
            inner = [(f"plist-{key}", value) for key, value in values if value] + inner
    chunk = _fxp_chunk(blob)
    if chunk:
        inner.append(("fxp", chunk))
    for blocks in _length_prefixed(blob):
        for index, block in enumerate(blocks):
            if len(block) >= 8:
                inner.append((f"block{index}", block))
    juce = blob.find(struct.pack("<I", JUCE_XML_MAGIC))
    if juce > 0:
        inner.append(("juce", blob[juce:]))

    out: list[tuple[str, bytes]] = []
    if fmt == "au":
        plist = _embedded_plist(blob)
        if plist:
            out.append(("plist", plist))
        if au_codes:
            for label, data in inner:
                out.append((f"au-juce-{label}", au_class_info(au_codes, data)))
                out.append((f"au-data-{label}", au_class_info(au_codes, data, "data")))
    else:
        for label, data in inner:
            if juce_xml_from_binary(data):
                out.append((label, data))
        for blocks in _length_prefixed(blob):
            if len(blocks) >= 2:
                out.append(("vst3-pair", vst3_state(blocks[0], blocks[1])))
        for label, data in inner:
            out.append((f"vst3-{label}", vst3_state(data)))
    unique: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    for label, data in out:
        digest = hashlib.sha1(data).hexdigest()
        if digest not in seen:
            seen.add(digest)
            unique.append((label, data))
    return unique[:24]


# ------------------------------------------------- van het ene formaat naar het andere
def _au_parameter_dump(data: bytes) -> dict[int, float]:
    """Apples standaard AU-parameteropslag ("data" in ClassInfo), big-endian.

    Per blok: scope, element, aantal, dan (id, float) per parameter. Alleen de
    globale scope (0, element 0) telt.
    """
    values: dict[int, float] = {}
    pos = 0
    while pos + 12 <= len(data):
        scope, element, count = struct.unpack_from(">III", data, pos)
        pos += 12
        if scope > 8 or count > 10000 or pos + 8 * count > len(data):
            break
        for _ in range(count):
            ident, value = struct.unpack_from(">If", data, pos)
            pos += 8
            if scope == 0 and element == 0:
                values[ident] = value
    return values


def _fabfilter_from_au(info: dict, current: bytes) -> list[tuple[str, bytes]]:
    """FabFilter bewaart als AU en als VST3 bijna hetzelfde; maak er een VST3-componenttoestand van.

    * Nieuwere plugins (Pro-Q 3): ``FabFilterPluginState`` is dezelfde ``FFBS``-blob.
    * Oudere (Pro-C 2, Pro-DS): de AU bewaart Apples parameterlijst; de VST3 een
      ``FabF``-blob met de presetnaam en dezelfde waarden als floats, op volgorde van id.
    """
    out: list[tuple[str, bytes]] = []
    blob = info.get("FabFilterPluginState")
    if isinstance(blob, (bytes, bytearray)) and blob:
        blob = bytes(blob)
        if blob[:4] == current[:4] == b"FFBS" and len(blob) >= 12 and len(current) >= 12:
            # Kop + waarden ("FFBS", versie, aantal, floats) zijn gelijk; wat erachter staat
            # verschilt per formaat, dus de staart van de VST3 zelf erachter.
            count = struct.unpack_from("<I", blob, 8)[0]
            end = 12 + 4 * count
            if count == struct.unpack_from("<I", current, 8)[0] and end <= min(len(blob), len(current)):
                out.append(("ff-values", blob[:end] + current[end:]))
        out.append(("ff-state", blob))
        if current and len(current) != len(blob):
            out.append(("ff-state-fit", blob[:len(current)] + current[len(blob):]))
    data = info.get("data")
    if isinstance(data, (bytes, bytearray)) and current[:4] == b"FabF" and len(current) >= 16:
        values = _au_parameter_dump(bytes(data))
        version, name_len = struct.unpack_from("<II", current, 4)
        head_end = 12 + name_len
        if values and head_end + 8 <= len(current):
            _, count = struct.unpack_from("<II", current, head_end)
            floats = list(struct.unpack_from(f"<{count}f", current, head_end + 8)) if \
                head_end + 8 + 4 * count <= len(current) else []
            if floats:
                for ident, value in values.items():
                    if 0 <= ident < len(floats):
                        floats[ident] = value
                name = str(info.get("name") or "").encode("utf-8")[:255]
                body = (b"FabF" + struct.pack("<II", version, len(name)) + name + current[head_end:head_end + 4]
                        + struct.pack("<I", count) + struct.pack(f"<{count}f", *floats)
                        + current[head_end + 8 + 4 * count:])
                out.append(("ff-params", body))
    return out


def cross_format_candidates(state: bytes, plugin: object, fmt: str) -> list[tuple[str, bytes]]:
    """Extra verpakkingen die de huidige toestand van de plugin als mal gebruiken (AU-preset op een VST3)."""
    embedded = _embedded_plist(state) if fmt == "vst3" else None
    if not embedded:
        return []
    try:
        info = plistlib.loads(embedded)
        current_state = plugin.raw_state  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(info, dict):
        return []
    parts = vst3_parts(current_state)
    component = parts.get("IComponent", b"")
    controller = parts.get("IEditController")
    out: list[tuple[str, bytes]] = []
    if int(info.get("manufacturer") or 0) == int.from_bytes(b"FabF", "big"):
        for label, body in _fabfilter_from_au(info, component):
            out.append((label, vst3_state(body, controller)))
            out.append((label + "-nocontroller", vst3_state(body)))
    return out


def all_candidates(state: bytes, plugin: object, item: PluginFile) -> list[tuple[str, bytes]]:
    """Alle verpakkingen van een projectpreset voor deze plugin, in vaste volgorde."""
    return cross_format_candidates(state, plugin, item.format) + state_candidates(state, item.format, item.au_codes)


def state_probe_command(item: PluginFile, state_file: str, skip: list[str]) -> list[str]:
    args = ["--probe-state", item.path, "--state-file", state_file, "--format", item.format]
    if item.load_name:
        args += ["--plugin-name", item.load_name]
    if item.au_codes:
        args += ["--au-codes", ",".join(item.au_codes)]
    if skip:
        args += ["--skip", "\t".join(skip)]
    if getattr(sys, "frozen", False):
        return [sys.executable, "--render", *args]
    return [sys.executable, "-m", "engine.cli", *args]


def safe_state_label(item: PluginFile, state: bytes) -> str | None:
    """Welke verpakking van deze preset de plugin aanneemt, getest in een los proces.

    Crasht de plugin op een verpakking, dan wordt die overgeslagen en de rest
    opnieuw geprobeerd. De uitkomst wordt bewaard per plugin en preset.
    """
    import json
    import subprocess
    import tempfile

    global _HEALTH
    key = f"state|{_health_key(item)}|{hashlib.sha1(state).hexdigest()}"
    with _LOCK:
        if _HEALTH is None:
            try:
                _HEALTH = json.loads(_health_path().read_text("utf-8"))
            except (OSError, ValueError):
                _HEALTH = {}
        if key in _HEALTH:
            return _HEALTH[key].get("label")
    skip: list[str] = []
    label = None
    handle, state_file = tempfile.mkstemp(prefix="dawscanner-state-", suffix=".bin")
    try:
        with os.fdopen(handle, "wb") as fh:
            fh.write(state)
        for _ in range(8):
            try:
                done = subprocess.run(
                    state_probe_command(item, state_file, skip), capture_output=True, text=True,
                    timeout=probe_timeout(item) * 2,
                    cwd=str(Path(__file__).resolve().parent.parent) if not getattr(sys, "frozen", False) else None)
            except subprocess.TimeoutExpired:
                break
            tried = [line[4:].strip() for line in done.stdout.splitlines() if line.startswith("TRY ")]
            results = [line for line in done.stdout.splitlines() if line.startswith("{")]
            if results:
                try:
                    label = json.loads(results[-1]).get("label")
                except ValueError:
                    label = None
                break
            if not tried:
                break
            skip.append(tried[-1])  # deze verpakking liet de plugin crashen
    finally:
        try:
            os.remove(state_file)
        except OSError:
            pass
    with _LOCK:
        _HEALTH[key] = {"label": label, "crashed": skip}
        try:
            _health_path().parent.mkdir(parents=True, exist_ok=True)
            _health_path().write_text(json.dumps(_HEALTH, indent=0), "utf-8")
        except OSError:
            pass
    return label


@dataclass
class Loaded:
    plugin: object
    item: PluginFile
    preset: str | None  # label van de verpakking die werkte, of None = standaardklank


def load_with_state(
    matches: list[PluginFile], state: bytes, instance_key: str, want_instrument: bool | None,
) -> Loaded:
    """De eerste passende plugin die laadt, op de preset uit het project.

    Lukt de preset in het ene formaat niet (AU-preset op een VST3 of andersom),
    dan wordt eerst het volgende formaat geprobeerd; pas daarna de standaardklank.
    """
    errors: list[str] = []
    fallback: Loaded | None = None
    for item in matches[:4]:
        try:
            plugin = load(item, instance_key=instance_key)
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))
            continue
        if want_instrument is not None and bool(getattr(plugin, "is_instrument", False)) != want_instrument:
            kind = "an instrument" if want_instrument else "an effect"
            errors.append(f"{item.name} ({item.format}) is not {kind}.")
            continue
        candidates = all_candidates(state, plugin, item) if state else []
        label = None
        if candidates:
            if os.environ.get("DAWSCANNER_PLUGIN_PROBE", "1") == "0":
                label = restore_state(plugin, candidates)
            else:
                # Een verkeerde blob kan een plugin laten crashen: eerst in een los proces
                # uitzoeken welke verpakking werkt, dan alleen die hier zetten.
                label = safe_state_label(item, state)
                chosen = dict(candidates).get(label) if label else None
                if chosen is not None:
                    try:
                        plugin.raw_state = chosen  # type: ignore[attr-defined]
                    except Exception:  # noqa: BLE001
                        label = None
                else:
                    label = None
        loaded = Loaded(plugin, item, label)
        if label or not state:
            return loaded
        fallback = fallback or loaded
    if fallback is not None:
        return fallback
    raise RuntimeError(errors[0] if errors else "The plugin could not be loaded.")


def _snapshot(plugin: object) -> dict[str, float]:
    params = getattr(plugin, "parameters", None)
    values: dict[str, float] = {}
    if not isinstance(params, dict):
        return values
    for name, parameter in list(params.items())[:400]:
        try:
            values[name] = float(parameter.raw_value)
        except Exception:
            continue
    return values


def _changed(before: dict[str, float], after: dict[str, float]) -> int:
    return sum(1 for name, value in after.items() if abs(value - before.get(name, value)) > 1e-6)


def restore_state(plugin: object, candidates: list[tuple[str, bytes]], on_try=None) -> str | None:
    """Zet de eerste verpakking terug waarbij de plugin zichtbaar verandert.

    Geeft het label van die verpakking, of None (de plugin staat dan weer op
    zijn standaardinstelling).
    """
    if not candidates:
        return None
    try:
        default_state = plugin.raw_state  # type: ignore[attr-defined]
    except Exception:
        default_state = None
    before = _snapshot(plugin)
    for label, data in candidates:
        if on_try is not None:
            on_try(label)
        try:
            plugin.raw_state = data  # type: ignore[attr-defined]
        except Exception:
            continue
        after = _snapshot(plugin)
        try:
            now = plugin.raw_state  # type: ignore[attr-defined]
        except Exception:
            now = None
        state_moved = default_state is not None and now is not None and now != default_state
        if _changed(before, after) or (not before and state_moved):
            return label
        if default_state is not None:
            try:
                plugin.raw_state = default_state  # type: ignore[attr-defined]
            except Exception:
                pass
    return None


# ------------------------------------------------------------------- rapport
@dataclass
class PluginReport:
    """Wat er met één plugin in een render gebeurd is, voor de app."""

    where: str  # "Insert 3", "Kick", "Audio 4"
    name: str
    status: str  # preset | default | missing | error | unsupported | bypassed
    format: str = ""
    detail: str = ""

    def as_dict(self) -> dict:
        return {"where": self.where, "name": self.name, "status": self.status,
                "format": self.format, "detail": self.detail}


def merge_report(report: list[PluginReport]) -> list[dict]:
    """Gelijke regels (zelfde plek, plugin en uitkomst) samen, met een aantal."""
    merged: dict[tuple, dict] = {}
    for item in report:
        key = (item.where, item.name, item.status, item.format)
        if key in merged:
            merged[key]["count"] += 1
        else:
            merged[key] = {**item.as_dict(), "count": 1}
    return list(merged.values())


def describe(report: list[PluginReport]) -> str | None:
    """Eén zin over de plugins in een render, of None als er geen waren."""
    if not report:
        return None
    counts: dict[str, int] = {}
    for item in report:
        counts[item.status] = counts.get(item.status, 0) + 1
    parts = []
    if counts.get("preset"):
        parts.append(f"{counts['preset']} with their own settings")
    if counts.get("native"):
        parts.append(f"{counts['native']} FL effects with their own settings")
    if counts.get("approx"):
        parts.append(f"{counts['approx']} FL effects approximated")
    if counts.get("default"):
        parts.append(f"{counts['default']} on default settings")
    if counts.get("missing"):
        parts.append(f"{counts['missing']} not installed")
    if counts.get("unsupported"):
        parts.append(f"{counts['unsupported']} not available outside their DAW")
    if counts.get("error"):
        parts.append(f"{counts['error']} failed to load")
    return "Plugins: " + ", ".join(parts) + "." if parts else None
