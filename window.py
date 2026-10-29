"""Het venster van de app: dezelfde pagina, maar in een eigen raam.

Zonder dit opent de app een tab in je browser. Het servertje draait dan wel,
maar het venster is van Safari of Chrome, met adresbalk, tabbladen en de rest
van het browservenster eromheen. Hier komt dezelfde pagina in een WKWebView te
staan — het webdeel dat macOS zelf aan boord heeft — zodat het een gewoon
app-venster is met een eigen Dock-icoon en een titelbalk.

pywebview is een extra, geen voorwaarde. Is het niet geïnstalleerd, of heeft het
platform geen bruikbaar webdeel, dan meldt :func:`show` dat met
:class:`WindowUnavailable` en valt de app terug op de browser in plaats van te
weigeren.
"""

from __future__ import annotations

import subprocess
import sys

import resources

TITLE = "FLP Scanner"

# Groot genoeg voor de tabel met alle kolommen, en nog te gebruiken op een
# 13-inch scherm. De minimusmaat houdt de kopbalk en de tabbalk bruikbaar.
WIDTH = 1280
HEIGHT = 860
MIN_SIZE = (900, 600)


class WindowUnavailable(Exception):
    """Er is geen webdeel om de pagina in te zetten."""


def supported(platform: str | None = None) -> bool:
    """Waar een webdeel zonder extra installatie klaarstaat: macOS en Windows.

    Op macOS is dat WKWebView, dat in het systeem zelf zit. Op Windows is dat
    WebView2 (de engine van Edge), dat op elke Windows 10 en 11 met updates
    aanwezig is; pywebview gebruikt het via pythonnet. Ontbreekt WebView2 toch,
    dan weigert pywebview en valt de app terug op de browser — daarom vraagt
    :func:`available` ook naar het pakket en niet alleen naar het platform.

    Linux blijft erbuiten: daar hangt pywebview aan GTK of Qt, en die staan er
    niet zonder meer op.
    """
    return (platform or sys.platform) in ("darwin", "win32")


def load_webview():
    """Het pywebview-pakket, of None als het er niet is."""
    try:
        import webview
    except Exception:  # een kapotte of ontbrekende installatie telt hetzelfde
        return None
    return webview


def available(platform: str | None = None) -> bool:
    return supported(platform) and load_webview() is not None


# Waar Windows bijhoudt wat er voor een venster nodig is. pywebview kijkt hier
# zelf ook naar; wij vragen het na zodat een foutrapport kan zeggen wat er
# ontbreekt in plaats van alleen dat het niet lukte.
WEBVIEW2_CLIENT = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"  # Edge WebView2 Runtime
DOTNET_KEY = r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full"
MIN_DOTNET_RELEASE = 394802  # .NET Framework 4.6.2, wat pywebview eist


def _registry_value(hive: str, path: str, name: str):
    """Een waarde uit het Windows-register, of None als hij er niet is."""
    try:
        import winreg
    except ImportError:  # alleen Windows heeft dit
        return None
    try:
        with winreg.OpenKey(getattr(winreg, hive), path) as key:
            value, _ = winreg.QueryValueEx(key, name)
    except OSError:
        return None
    return value


def webview2_build() -> str | None:
    """De versie van de WebView2-runtime zoals Edge hem registreert."""
    for hive in ("HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE"):
        for prefix in ("", "WOW6432Node\\"):
            value = _registry_value(
                hive, rf"SOFTWARE\{prefix}Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT}", "pv"
            )
            if value:
                return str(value)
    return None


def dotnet_release() -> int | None:
    """Het versienummer van .NET Framework 4.x, of None als het er niet is."""
    value = _registry_value("HKEY_LOCAL_MACHINE", DOTNET_KEY, "Release")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def engine(platform: str | None = None) -> str | None:
    """Welke engine pywebview hier zou gebruiken.

    Op Windows kiest pywebview dat tijdens het laden van zijn backend: Edge
    (``edgechromium``) als WebView2 en .NET er zijn, anders de oude engine van
    Internet Explorer (``mshtml``). Dat laatste is precies wat deze interface
    niet aankan, dus dit is het verschil tussen een app en een kapotte pagina.
    """
    if (platform or sys.platform) != "win32":
        return None
    try:
        from webview.platforms import winforms
    except Exception:
        return None
    return getattr(winforms, "renderer", None)


MIN_WEBVIEW2 = "86.0.622.0"  # wat pywebview minimaal nodig heeft


def _version_at_least(current: str, minimum: str) -> bool:
    """Is deze versie minstens zo hoog? Vergelijkt cijfer voor cijfer."""
    try:
        left = [int(part) for part in str(current).split(".")]
        right = [int(part) for part in str(minimum).split(".")]
    except ValueError:
        return False
    while len(left) < len(right):
        left.append(0)
    while len(right) < len(left):
        right.append(0)
    return left >= right


def chromium_ready(platform: str | None = None) -> bool:
    """Kan pywebview hier Edge gebruiken?

    Dezelfde eisen die pywebview zelf stelt: .NET Framework 4.6.2 of hoger en
    een WebView2 van 86.0.622.0 of nieuwer. Bewust uit het register gelezen in
    plaats van pywebviews eigen oordeel te vragen: dat oordeel valt bij het
    laden van zijn backend en staat dan vast. Zo kan de app eerst WebView2
    installeren en daarna pas laden, in dezelfde start.
    """
    if (platform or sys.platform) != "win32":
        return False
    if (dotnet_release() or 0) < MIN_DOTNET_RELEASE:
        return False
    build = webview2_build()
    return bool(build) and _version_at_least(build, MIN_WEBVIEW2)


def problem(platform: str | None = None) -> str | None:
    """Waarom hier geen eigen venster kan komen, of None als het kan."""
    platform = platform or sys.platform
    if not supported(platform):
        return f"this system has no app window ({platform})"
    if load_webview() is None:
        return "pywebview is not available"
    if platform == "win32":
        if (dotnet_release() or 0) < MIN_DOTNET_RELEASE:
            return "the .NET Framework 4.6.2 or newer is missing; pywebview needs it"
        build = webview2_build()
        if not build:
            return "Microsoft Edge WebView2 is not installed"
        if not _version_at_least(build, MIN_WEBVIEW2):
            return f"Microsoft Edge WebView2 is too old ({build}); {MIN_WEBVIEW2} or newer is needed"
    return None


def _pywebview_version(module) -> str | None:
    if module is None:
        return None
    try:
        from webview._version import __version__

        return __version__
    except Exception:
        return getattr(module, "__version__", None)


def diagnose(platform: str | None = None) -> dict:
    """Alles wat een foutrapport nodig heeft om dit te kunnen oplossen."""
    platform = platform or sys.platform
    module = load_webview()
    info = {
        "platform": platform,
        "python": sys.version.split()[0],
        "bits": 64 if sys.maxsize > 2**32 else 32,
        "packaged": resources.is_frozen(),
        "pywebview": _pywebview_version(module),
        "engine": engine(platform),
    }
    if platform == "win32":
        info["webview2"] = webview2_build()
        info["dotnet"] = dotnet_release()
    return info


def _applescript(value: str) -> str:
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def ask(title: str, text: str) -> bool:
    """Een ja/nee-vraag aan de gebruiker; False als er niets te vragen valt."""
    if sys.platform == "win32":
        try:
            import ctypes

            # 0x04 = ja/nee, 0x40 = informatief pictogram, 0x100 = vraagteken
            answer = ctypes.windll.user32.MessageBoxW(None, text, title, 0x04 | 0x40 | 0x100)
        except Exception:
            return False
        return answer == 6  # IDYES
    if sys.platform == "darwin":
        script = (
            "display alert " + _applescript(title) + " message " + _applescript(text)
            + ' buttons {"No", "Yes"} default button "Yes" as informational'
        )
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                check=False,
                capture_output=True,
                text=True,
                timeout=300,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return result.returncode == 0 and "Yes" in (result.stdout or "")
    return False


def alert(title: str, text: str) -> bool:
    """Laat een melding zien als er geen console is. True als dat lukte.

    Een venster-app zonder console kan niets laten vallen: zonder deze melding
    zou een mislukte start eruitzien als “er gebeurt niets”. Kladblok op de
    logbestand-regel is dan het enige aanknopingspunt.
    """
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)  # 0x10: fout
        except Exception:
            return False
        return True
    if sys.platform == "darwin":
        script = (
            "display alert " + _applescript(title)
            + " message " + _applescript(text) + " as critical"
        )
        try:
            subprocess.run(
                ["osascript", "-e", script],
                check=False,
                capture_output=True,
                timeout=300,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return True
    return False


def show(url: str, title: str = TITLE, loader=None):
    """Open de pagina in een eigen venster en wacht tot het weer dicht is."""
    webview = (loader or load_webview)()
    if webview is None:
        raise WindowUnavailable("pywebview is not installed")
    window = webview.create_window(
        title,
        url,
        width=WIDTH,
        height=HEIGHT,
        min_size=MIN_SIZE,
    )
    webview.start()
    return window
