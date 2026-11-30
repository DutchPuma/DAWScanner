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

import os
import subprocess
import sys
from urllib.parse import urlparse

import resources

TITLE = "DAWScanner"
# De naam waaronder de app bij de systeemwereld bekendstaat: de programmanaam
# voor WebKit (zijn opslag komt daarmee in ~/.local/share/dawscanner) en de
# WM_CLASS die de .desktop met StartupWMClass verwacht.
APP_ID = "dawscanner"
LINUX = ("linux", "linux2")
GTK_VERSION = "3.0"
WEBKIT_VERSION = "4.1"

# Groot genoeg voor de tabel met alle kolommen, en nog te gebruiken op een
# 13-inch scherm. De minimusmaat houdt de kopbalk en de tabbalk bruikbaar.
WIDTH = 1280
HEIGHT = 860
MIN_SIZE = (900, 600)


class WindowUnavailable(Exception):
    """Er is geen webdeel om de pagina in te zetten."""


def supported(platform: str | None = None) -> bool:
    """Waar een eigen venster kan: macOS, Windows en Linux.

    Op macOS is dat WKWebView, dat in het systeem zelf zit. Op Windows is dat
    WebView2 (de engine van Edge), dat op elke Windows 10 en 11 met updates
    aanwezig is; pywebview gebruikt het via pythonnet. Ontbreekt WebView2 toch,
    dan weigert pywebview en valt de app terug op de browser — daarom vraagt
    :func:`available` ook naar het pakket en niet alleen naar het platform.

    Op Linux is het webdeel WebKitGTK, dat de distributie zelf levert
    (``gir1.2-webkit2-4.1``). Dat praat via PyGObject met Python; pywebview is
    daar niet nodig en zou er juist een extra installatie bij maken.
    """
    return (platform or sys.platform) in ("darwin", "win32", *LINUX)


def load_webview():
    """Het pywebview-pakket, of None als het er niet is."""
    try:
        import webview
    except Exception:  # een kapotte of ontbrekende installatie telt hetzelfde
        return None
    return webview


def _gi():
    """PyGObject, of None als het er niet is (ook een half kapotte telt zo)."""
    try:
        import gi
    except Exception:
        return None
    return gi


def _gtk():
    """Gtk 3, WebKit2 4.1 en GLib via PyGObject, of None als ze ontbreken."""
    gi = _gi()
    if gi is None:
        return None
    try:
        gi.require_version("Gtk", GTK_VERSION)
        gi.require_version("WebKit2", WEBKIT_VERSION)
        from gi.repository import GLib, Gtk, WebKit2
    except Exception:  # ontbrekende typelib of een versie die er niet is
        return None
    return Gtk, WebKit2, GLib


def _has_display() -> bool:
    """Is er een scherm om een venster op te zetten?"""
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def linux_problem() -> str | None:
    """Waarom Linux hier geen venster kan geven, of None als het kan.

    Per ontbrekend stuk een eigen regel met het pakket erbij, zodat de melding
    zegt wat je moet installeren in plaats van alleen dat het niet lukte.
    """
    gi = _gi()
    if gi is None:
        return ("PyGObject is not installed (apt install python3-gi "
                "gir1.2-gtk-3.0 gir1.2-webkit2-4.1)")
    for namespace, version, package in (
        ("Gtk", GTK_VERSION, "gir1.2-gtk-3.0"),
        ("WebKit2", WEBKIT_VERSION, "gir1.2-webkit2-4.1"),
    ):
        try:
            gi.require_version(namespace, version)
            module = __import__("gi.repository", fromlist=[namespace])
            getattr(module, namespace)
        except Exception:  # ValueError, ImportError of een kapotte typelib
            return f"the {namespace} {version} bindings are not installed (apt install {package})"
    if not _has_display():
        return "there is no display to open a window on"
    return None


def available(platform: str | None = None) -> bool:
    platform = platform or sys.platform
    if not supported(platform):
        return False
    if platform in LINUX:
        return _gtk() is not None and _has_display()
    return load_webview() is not None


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
    if platform in LINUX:
        return linux_problem()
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


def app_icon() -> str | None:
    """Het icoon van de app, waar het ook staat: pakket, map of bundel."""
    candidates = []
    if sys.platform in LINUX:
        candidates.append("/usr/share/pixmaps/dawscanner.png")
    candidates += [
        os.path.join(resources.base_dir(), "dawscanner.png"),
        os.path.join(resources.base_dir(), "packaging", "icon-1024.png"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _gtk_ready(Gtk) -> bool:
    """Kan GTK hier een scherm openen?

    Zonder DISPLAY zegt de omgeving van alles ja en valt ``Gtk.main()`` daarna
    om; dit is de vraag die dat vóór blijft.
    """
    try:
        result = Gtk.init_check()
    except Exception:
        return False
    if isinstance(result, tuple):
        return bool(result[0])
    return bool(result)


def _gtk_context(WebKit2, GLib):
    """Een WebKit-context met een eigen opslagmap voor deze app, of None.

    Zonder eigen map belandt localStorage onder de naam van het programma, en
    is je thema en je laatste pagina na elke start weer weg. De map staat naast
    de index: bij de gebruiker, niet in het pakket.
    """
    try:
        data = os.path.join(GLib.get_user_data_dir(), APP_ID, "webkit")
        cache = os.path.join(GLib.get_user_cache_dir(), APP_ID, "webkit")
        os.makedirs(data, exist_ok=True)
        os.makedirs(cache, exist_ok=True)
        manager = WebKit2.WebsiteDataManager(
            base_data_directory=data, base_cache_directory=cache
        )
        return WebKit2.WebContext(website_data_manager=manager)
    except Exception:  # een WebKit zonder deze constructor: dan de standaardcontext
        return None


def _allow_local_permission(view, request) -> bool:
    """Microfoon en media alleen voor de eigen pagina, net als op macOS."""
    try:
        host = urlparse(str(view.get_uri() or "")).hostname or ""
    except Exception:
        host = ""
    try:
        if host in LOCAL_HOSTS:
            request.allow()
        else:
            request.deny()
    except Exception:
        pass
    return True


def _gtk_window(url: str, title: str = TITLE, parts=None):
    """Bouwt het venster met de webview erin; geeft ``(window, view)`` terug."""
    Gtk, WebKit2, GLib = parts or _gtk() or (None, None, None)
    if Gtk is None:
        raise WindowUnavailable(linux_problem() or "GTK is not available")
    try:
        GLib.set_prgname(APP_ID)
        GLib.set_application_name(TITLE)
    except Exception:  # alleen de naam op het scherm; geen reden om te stoppen
        pass
    context = _gtk_context(WebKit2, GLib)
    view = (WebKit2.WebView.new_with_context(context) if context is not None
            else WebKit2.WebView())
    try:
        view.get_settings().set_enable_developer_extras(False)
    except Exception:
        pass
    window = Gtk.Window()
    window.set_title(title)
    window.set_default_size(WIDTH, HEIGHT)
    window.set_size_request(*MIN_SIZE)
    # Dezelfde WM_CLASS die in dawscanner.desktop als StartupWMClass staat, zodat
    # de taakbalk en de dock dit venster bij het menu-item vinden.
    try:
        window.set_wmclass(APP_ID, TITLE)
    except Exception:
        pass
    icon = app_icon()
    if icon:
        try:
            window.set_icon_from_file(icon)
        except Exception:
            pass
    window.add(view)
    window.connect("destroy", Gtk.main_quit)
    view.connect("permission-request", _allow_local_permission)
    return window, view


def _show_gtk(url: str, title: str = TITLE):
    """Open de pagina in een GTK-venster en wacht tot het weer dicht is."""
    parts = _gtk()
    if parts is None:
        raise WindowUnavailable(linux_problem() or "GTK is not available")
    Gtk = parts[0]
    if not _gtk_ready(Gtk):
        raise WindowUnavailable(linux_problem() or "there is no display to open a window on")
    window, view = _gtk_window(url, title, parts)
    window.show_all()
    view.load_uri(url)
    Gtk.main()
    return window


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
    if platform in LINUX:
        info["engine"] = "gtk3-webkit2" if _gtk() is not None else None
        info["gtk"] = _gtk_version()
    return info


def _gtk_version() -> str | None:
    """De versie van de GTK waarmee een venster zou openen, of None."""
    gi = _gi()
    if gi is None:
        return None
    try:
        gi.require_version("Gtk", GTK_VERSION)
        from gi.repository import Gtk
    except Exception:
        return None
    return ".".join(str(part) for part in (
        Gtk.get_major_version(), Gtk.get_minor_version(), Gtk.get_micro_version()
    ))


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


LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def allow_local_microphone() -> bool:
    """Laat het venster de microfoon gebruiken, alleen voor DAWScanner zelf (127.0.0.1).

    pywebview beantwoordt de vraag van WebKit om microfoontoegang niet; dan
    werkt opnemen in een sessie niet. We voegen het antwoord toe aan pywebview's
    UI-delegate: toestaan voor de eigen pagina, weigeren voor al het andere.
    macOS vraagt daarna zelf nog één keer (Info.plist: NSMicrophoneUsageDescription).
    """
    if sys.platform != "darwin":
        return False
    try:
        from webview.platforms import cocoa  # type: ignore
    except Exception:  # noqa: BLE001 - geen cocoa: dan ook geen venster hier
        return False
    base = cocoa.BrowserView.BrowserDelegate
    if getattr(base, "dawscanner_microphone", False):
        return True

    class DAWScannerBrowserDelegate(base):  # type: ignore[misc, valid-type]
        dawscanner_microphone = True

        def webView_requestMediaCapturePermissionForOrigin_initiatedByFrame_type_decisionHandler_(
            self, webview, origin, frame, kind, handler
        ):
            try:
                host = str(origin.host() or "")
            except Exception:  # noqa: BLE001
                host = ""
            # WKPermissionDecision: 0 = vragen, 1 = toestaan, 2 = weigeren
            handler(1 if host in LOCAL_HOSTS else 2)

    cocoa.BrowserView.BrowserDelegate = DAWScannerBrowserDelegate
    return True


def show(url: str, title: str = TITLE, loader=None):
    """Open de pagina in een eigen venster en wacht tot het weer dicht is."""
    if sys.platform in LINUX:
        return _show_gtk(url, title)
    webview = (loader or load_webview)()
    if webview is None:
        raise WindowUnavailable("pywebview is not installed")
    try:
        allow_local_microphone()
    except Exception:  # noqa: BLE001 - zonder microfoon werkt de rest gewoon
        pass
    window = webview.create_window(
        title,
        url,
        width=WIDTH,
        height=HEIGHT,
        min_size=MIN_SIZE,
    )
    webview.start()
    return window
