"""Direct een zip naar een andere DAWScanner sturen, over Tailscale.

Geen cloud en geen account: de ene DAWScanner stuurt de zip rechtstreeks naar de
andere over het Tailscale-netwerk (WireGuard versleutelt het verkeer). De
ontvanger luistert alleen op zijn eigen Tailscale-adres, nooit op alle
interfaces, en eist het geheim dat in de uitwisselcode zit. Zonder dat geheim
wordt er niets aangenomen.

De code die je uitwisselt ziet er zo uit::

    100.66.85.50:8791:9f3c...

Alleen een adres binnen Tailscale (100.64.0.0/10) of localhost wordt
geaccepteerd. De inhoud van de zip wordt niet hier uitgepakt maar door
:mod:`inbox` of :mod:`albums`, die elke naam controleren.
"""

from __future__ import annotations

import hmac
import http.client
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import traceback
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlparse

import albums
import delivery

DEFAULT_PORT = 8791
PORT_SPAN = 10
TOKEN_HEADER = "X-DAWScanner-Peer"
KIND_HEADER = "X-DAWScanner-Kind"
MAX_BYTES = 64 * 1024 ** 3
CHUNK = 1024 * 1024
PING_TIMEOUT = 5.0
REACH_TIMEOUT = 2.5
MISSES_BEFORE_STOP = 3
SEND_TIMEOUT = 60.0
TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
STATE_NAME = "tailscale.json"
# Live delen is luisteren, geen bibliotheek openzetten: een handvol tracks per
# project en een korte cache op de lijst bij de andere kant.
LIVE_FILES_LIMIT = 40
LIVE_CACHE_SECONDS = 5.0

_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
_HOSTNAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


class PeerError(ValueError):
    """Iets aan de code, het netwerk of de andere DAWScanner klopt niet."""


def _tailscale_binary() -> str | None:
    candidates = [
        shutil.which("tailscale"),
        "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
        "/usr/local/bin/tailscale",
        "/opt/homebrew/bin/tailscale",
        r"C:\Program Files\Tailscale\tailscale.exe",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _local_tailscale_ip() -> str:
    """Val terug op de interfaces als de Tailscale-CLI niet bruikbaar is."""
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return ""
    for info in infos:
        address = info[4][0]
        try:
            if ipaddress.ip_address(address) in TAILSCALE_NET:
                return address
        except ValueError:
            continue
    return ""


def _tailscale_ip_from_interfaces() -> str:
    """Zoek het Tailscale-adres zonder de CLI te starten.

    De Mac-versie van de CLI praat via XPC met de GUI en weigert dat soms als
    hij niet uit de eigen app komt (“The Tailscale GUI failed to start”), wat in
    een pakket precies gebeurt. Een UDP-socket naar de Tailscale-DNS verstuurt
    niets, maar laat de kernel wel de route kiezen: het bronadres is dan ons
    eigen 100.x-adres. Zonder Tailscale komt daar een gewoon wifi-adres uit en
    dan klopt de controle alsnog dat het niet om Tailscale gaat.
    """
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return _local_tailscale_ip()
    try:
        probe.settimeout(0.5)
        probe.connect(("100.100.100.100", 53))
        address = str(probe.getsockname()[0])
    except OSError:
        return _local_tailscale_ip()
    finally:
        probe.close()
    if _is_tailscale(address):
        return address
    return _local_tailscale_ip()


def detect(timeout: float = 4.0) -> dict:
    """Is Tailscale op deze computer aan, en zo ja op welk adres?

    Geeft altijd een dict met ``ok`` en ``reason``; ``ip`` en ``name`` zijn leeg
    als het niet lukt. De CLI is de betrouwbaarste bron (die weet ook de naam
    die andere computers zien); zonder CLI kijken we naar de interfaces.
    """
    host = socket.gethostname().split(".")[0] or "DAWScanner"
    binary = _tailscale_binary()
    if binary:
        try:
            result = subprocess.run(
                [binary, "status", "--json"],
                capture_output=True, text=True, timeout=timeout,
            )
        except (OSError, subprocess.TimeoutExpired):
            result = None
        if result is not None and result.returncode == 0 and result.stdout.strip():
            try:
                payload = json.loads(result.stdout)
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                state = str(payload.get("BackendState") or "")
                node = payload.get("Self") if isinstance(payload.get("Self"), dict) else {}
                addresses = [str(value) for value in (node.get("TailscaleIPs") or [])]
                ip = next((value for value in addresses if _IPV4.match(value)
                           and _is_tailscale(value)), "")
                name = str(node.get("HostName") or "").strip()
                if not name:
                    name = str(node.get("DNSName") or "").rstrip(".").split(".")[0]
                name = name or host
                if state != "Running":
                    return {"ok": False, "ip": "", "name": name,
                            "reason": "Tailscale is not running on this computer"}
                if ip:
                    return {"ok": True, "ip": ip, "name": name, "reason": ""}
                return {"ok": False, "ip": "", "name": name,
                        "reason": "Tailscale has no IPv4 address yet"}
    ip = _tailscale_ip_from_interfaces()
    if ip:
        return {"ok": True, "ip": ip, "name": host, "reason": ""}
    return {"ok": False, "ip": "", "name": host,
            "reason": "Tailscale is not running on this computer"}


def _is_tailscale(value: str) -> bool:
    try:
        return ipaddress.ip_address(value) in TAILSCALE_NET
    except ValueError:
        return False


def parse_code(text: str) -> tuple[str, int, str]:
    """Lees ``adres:poort:geheim`` en controleer dat het een DAWScanner-code is."""
    code = str(text or "").strip()
    if code.startswith("dawscanner://"):
        code = code[len("dawscanner://"):]
    if code.startswith("//"):
        code = code[2:]
    parts = code.rsplit(":", 2)
    if len(parts) != 3:
        raise PeerError("That is not a DAWScanner code (it looks like 100.x.x.x:8791:abc123).")
    host, port_text, token = (part.strip() for part in parts)
    if not host or any(char in host for char in " /\\@?#"):
        raise PeerError("That is not a DAWScanner code (the address is missing or invalid).")
    if _IPV4.match(host):
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            raise PeerError("That is not a valid address.") from None
        if not (address in TAILSCALE_NET or address.is_loopback):
            raise PeerError("That address is not on Tailscale; only a 100.x address works.")
    elif not _HOSTNAME.match(host):
        raise PeerError("That is not a valid Tailscale name.")
    try:
        port = int(port_text)
    except ValueError:
        raise PeerError("That is not a DAWScanner code (the port is missing).") from None
    if not 1 <= port <= 65535:
        raise PeerError("That port number is not valid.")
    if len(token) < 16 or not re.match(r"^[A-Za-z0-9_-]+$", token):
        raise PeerError("That is not a DAWScanner code (the key is missing or too short).")
    return host, port, token


def state_path(db_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), STATE_NAME)


def _read_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(path: str, data: dict) -> None:
    """Schrijf het geheim in één keer weg en alleen voor deze gebruiker leesbaar."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temp = f"{path}.part"
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, path)
    finally:
        try:
            os.remove(temp)
        except OSError:
            pass


class _PeerServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    share: "PeerShare | None" = None


class _PeerHandler(BaseHTTPRequestHandler):
    server_version = "DAWScannerPeer/1.0"
    protocol_version = "HTTP/1.1"

    @property
    def share(self) -> "PeerShare":
        return self.server.share  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args) -> None:
        # Geen verzoeklog: de token staat in een header en hoort niet in een log.
        return

    def _json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def _token_ok(self) -> bool:
        given = str(self.headers.get(TOKEN_HEADER) or "")
        expected = self.share.token
        return bool(expected) and hmac.compare_digest(given, expected)

    def do_GET(self) -> None:  # noqa: N802 - naam van http.server
        """Wat er live gedeeld is, en de audio zelf.

        Alleen lezen, en alleen met het geheim uit de uitwisselcode: zonder dat
        geheim bestaat dit deel van de server niet voor je.
        """
        parts = [part for part in urlparse(self.path).path.strip("/").split("/") if part]
        if parts == ["api", "peer", "index"]:
            if not self._token_ok():
                return self._json({"error": "this DAWScanner does not accept that code"}, 403)
            return self._json(self.share.index_payload())
        if parts[:3] != ["api", "peer", "live"]:
            return self._json({"error": "not found"}, 404)
        if not self._token_ok():
            return self._json({"error": "this DAWScanner does not accept that code"}, 403)
        if len(parts) == 3:
            return self._json({"ok": True, "live": self.share.live_list()})
        record = self.share.live_get(parts[3])
        if record is None:
            return self._json({"error": "that project is not shared live (any more)"}, 404)
        if len(parts) == 4:
            return self._json({"ok": True, "share": self.share.live_card(record)})
        if len(parts) == 6 and parts[4] == "audio" and parts[5].isdigit():
            return self._audio(record, int(parts[5]))
        return self._json({"error": "not found"}, 404)

    def _audio(self, record: dict, index: int) -> None:
        """Eén track uit een live share, met Range zodat je kunt spoelen."""
        files = record.get("files") or []
        if not 0 <= index < len(files):
            return self._json({"error": "this share has no track like that"}, 404)
        path = str(files[index].get("path") or "")
        try:
            source = open(path, "rb")
        except OSError:
            return self._json({"error": "that file is not on this disk (any more)"}, 404)
        with source:
            try:
                size = os.fstat(source.fileno()).st_size
            except OSError:
                return self._json({"error": "that file cannot be read"}, 404)
            start, end, status = 0, size - 1, 200
            header = str(self.headers.get("Range") or "")
            if header.startswith("bytes="):
                spec = header[len("bytes="):].split(",")[0].strip()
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
            self.send_header("Content-Type",
                             mimetypes.guess_type(path)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                source.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = source.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_POST(self) -> None:  # noqa: N802 - naam van http.server
        path = urlparse(self.path).path
        if path not in ("/api/peer/ping", "/api/peer/receive"):
            return self._json({"error": "not found"}, 404)
        if not self._token_ok():
            return self._json({"error": "this DAWScanner does not accept that code"}, 403)
        if path == "/api/peer/ping":
            length = self.headers.get("Content-Length")
            if length and length != "0":
                try:
                    remaining = int(length)
                except ValueError:
                    remaining = 0
                while remaining > 0:
                    chunk = self.rfile.read(min(remaining, CHUNK))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            return self._json({"ok": True, "name": self.share.display_name(),
                               "version": 1})
        return self._receive()

    def _receive(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._json({"error": "invalid length"}, 400)
        if length <= 0:
            return self._json({"error": "there is no file in this request"}, 400)
        if length > MAX_BYTES:
            return self._json({"error": "this file is too big to accept"}, 413)
        handle, temp = tempfile.mkstemp(prefix="dawscanner-peer-", suffix=".zip")
        os.close(handle)
        try:
            remaining = length
            with open(temp, "wb") as sink:
                while remaining > 0:
                    chunk = self.rfile.read(min(remaining, CHUNK))
                    if not chunk:
                        return self._json({"error": "the file stopped halfway"}, 400)
                    sink.write(chunk)
                    remaining -= len(chunk)
            try:
                with open(temp, "rb") as probe:
                    if probe.read(2) != b"PK":
                        return self._json({"error": "this is not a zip DAWScanner can open"}, 400)
                kind = self._kind(temp)
                if kind == "album":
                    result = self.share.receive_album(temp)
                else:
                    result = self.share.receive_project(temp)
            except (ValueError, zipfile.BadZipFile) as exc:
                return self._json({"error": str(exc) or "this zip cannot be opened"}, 400)
            self.share.received += 1
            self.share.last = {
                "kind": kind,
                "title": str(result.get("title") or result.get("name") or "Shared"),
                "from": str(result.get("from") or ""),
                "at": int(time.time()),
            }
            return self._json({"ok": True, "kind": kind, **{
                key: result.get(key) for key in ("title", "name", "from", "folder", "pack", "counts")
                if result.get(key) is not None
            }})
        except Exception as exc:  # noqa: BLE001 - de andere kant moet een antwoord krijgen
            traceback.print_exc()
            return self._json({"error": f"internal error: {type(exc).__name__}: {exc}"}, 500)
        finally:
            try:
                os.remove(temp)
            except OSError:
                pass

    @staticmethod
    def _kind(path: str) -> str:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
        if albums.MANIFEST in names:
            return "album"
        if delivery.MANIFEST in names:
            return "project"
        for name in names:
            first = name.replace("\\", "/").split("/", 1)[0].lower()
            if first.endswith((".flp", ".logicx")):
                return "project"
        return "album"


class PeerShare:
    """De ontvanger op dit adres en de verbinding met de andere DAWScanner."""

    def __init__(self, db_path: str, receive_project, receive_album, display_name=None,
                 index_provider=None):
        self.db_path = db_path
        self.path = state_path(db_path)
        self._receive_project = receive_project
        self._receive_album = receive_album
        self._index_provider = index_provider
        self._display_name = display_name or (lambda: socket.gethostname().split(".")[0])
        self._lock = threading.RLock()
        self._server: _PeerServer | None = None
        self._thread: threading.Thread | None = None
        self._ip = ""
        self._port = 0
        self._reason = ""
        self._detected: tuple[float, dict] | None = None
        self.received = 0
        self.last: dict | None = None
        self._reach: tuple[float, dict] | None = None
        # Per bewaarde code het laatste antwoord, zodat de kiezer niet bij elk
        # openen van het venster opnieuw langs alle contacten pingt.
        self._contact_reach: dict[str, tuple[float, dict]] = {}
        self._misses = 0
        self._state = _read_state(self.path)
        # Wat je nu live deelt staat in het geheugen: sluit je de app, dan is
        # het weg. Een gedeelde map blijft een bewuste keuze van dit moment.
        self._live: dict[str, dict] = {}
        self._live_cache: tuple[float, dict] | None = None

    # -- eigen gegevens ----------------------------------------------------
    def index_payload(self) -> dict:
        """De catalogus van deze bibliotheek voor de andere DAWScanner.

        Alleen gegevens die de lijst nodig heeft; de bestanden en de paden
        blijven op deze computer.
        """
        try:
            projects = self._index_provider() if self._index_provider else []
        except Exception:  # noqa: BLE001 - een catalogus breekt nooit een verzoek
            projects = []
        return {"ok": True, "name": self.display_name(),
                "projects": projects if isinstance(projects, list) else [],
                "at": int(time.time())}

    def pull_index(self, timeout: float = 30.0) -> dict:
        """Haal de catalogus van de verbonden DAWScanner op."""
        peer = self._peer()
        if peer is None:
            raise PeerError("connect a DAWScanner first (paste their code under Direct via Tailscale)")
        code = str((self._state.get("peer") or {}).get("code") or "")
        host, port, token = parse_code(code)
        data = self._get(host, port, token, "/api/peer/index", timeout=timeout)
        projects = data.get("projects")
        return {"name": str(data.get("name") or peer["name"]),
                "projects": projects if isinstance(projects, list) else [],
                "at": int(data.get("at") or time.time())}

    def receive_project(self, zip_path: str) -> dict:
        return self._receive_project(zip_path)

    def receive_album(self, zip_path: str) -> dict:
        return self._receive_album(zip_path)

    # -- live delen: luisteren zonder zip ---------------------------------
    def live_add(self, project: dict, files) -> dict:
        """Zet de audio van één project klaar om live beluisterd te worden."""
        entries: list[dict] = []
        for item in files or []:
            raw = item.get("path") if isinstance(item, dict) else item
            path = os.path.realpath(os.path.expanduser(str(raw or "")))
            if not path or not os.path.isfile(path):
                continue
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            entries.append({
                "name": os.path.basename(path),
                "path": path,
                "kind": str(item.get("kind") or "render") if isinstance(item, dict) else "render",
                "bytes": size,
            })
            if len(entries) >= LIVE_FILES_LIMIT:
                break
        if not entries:
            raise PeerError("there is no audio next to this project to share live")
        title = str(project.get("title") or project.get("name") or "Project").strip()[:120]
        # Twee keer op "Share live" klikken zet geen tweede kaart neer.
        key = tuple(entry["path"] for entry in entries)
        with self._lock:
            for existing in self._live.values():
                if existing.get("key") == key:
                    return self.live_card(existing)
            share_id = secrets.token_hex(8)
            record = {
                "id": share_id,
                "title": title or "Project",
                "kind": str(project.get("kind") or "flp"),
                "tempo": project.get("tempo"),
                "files": entries,
                "key": key,
                "bytes": sum(entry["bytes"] for entry in entries),
                "created": int(time.time()),
            }
            self._live[share_id] = record
        return self.live_card(record)

    def live_card(self, record: dict) -> dict:
        """De openbare kant van een share: geen paden, geen sleutel."""
        return {
            "id": record["id"],
            "title": record["title"],
            "kind": record["kind"],
            "tempo": record.get("tempo"),
            "bytes": record["bytes"],
            "created": record["created"],
            "tracks": [{"name": item["name"], "kind": item["kind"], "bytes": item["bytes"]}
                       for item in record["files"]],
        }

    def live_get(self, share_id: str) -> dict | None:
        with self._lock:
            return self._live.get(str(share_id or ""))

    def live_list(self) -> list[dict]:
        with self._lock:
            records = list(self._live.values())
        records.sort(key=lambda record: record.get("created", 0), reverse=True)
        return [self.live_card(record) for record in records]

    def live_remove(self, share_id: str) -> bool:
        with self._lock:
            return self._live.pop(str(share_id or ""), None) is not None

    def live_clear(self) -> None:
        with self._lock:
            self._live.clear()
            self._live_cache = None

    @property
    def token(self) -> str:
        with self._lock:
            token = self._state.get("token")
            if not isinstance(token, str) or len(token) < 24:
                token = secrets.token_hex(24)
                self._state["token"] = token
                try:
                    _write_state(self.path, self._state)
                except OSError:
                    pass
            return token

    def display_name(self) -> str:
        try:
            name = str(self._display_name() or "").strip()
        except Exception:  # noqa: BLE001 - een naam mag nooit een verzoek breken
            name = ""
        return name[:80] or socket.gethostname().split(".")[0]

    def _info(self, fresh: bool = False) -> dict:
        with self._lock:
            cached = self._detected
            if not fresh and cached and time.time() - cached[0] < 10:
                return cached[1]
            info = detect()
            self._detected = (time.time(), info)
            return info

    # -- ontvangen ---------------------------------------------------------
    def start(self, host: str | None = None, port: int = DEFAULT_PORT) -> bool:
        """Open de ontvanger. Zonder ``host`` wordt het Tailscale-adres gezocht."""
        with self._lock:
            if self._server is not None:
                return True
            if host is None:
                info = self._info(fresh=True)
                if not info.get("ok"):
                    self._reason = str(info.get("reason") or "Tailscale is not running")
                    return False
                host = str(info["ip"])
            self._reason = ""
            last_error = ""
            if not port:
                tries = [0]
            else:
                # De vorige poort eerst: de code die je al met iemand deelde
                # blijft dan werken na een herstart. Is die bezet, dan schuift
                # de ontvanger op en verandert de code mee.
                tried = []
                saved = self._state.get("port")
                if isinstance(saved, int) and 1 <= saved <= 65535:
                    tried.append(saved)
                tried.extend(range(port, min(65536, port + PORT_SPAN)))
                tries = list(dict.fromkeys(tried))
            for candidate in tries:
                try:
                    server = _PeerServer((host, candidate), _PeerHandler)
                except OSError as exc:
                    last_error = str(exc)
                    continue
                server.share = self
                thread = threading.Thread(target=server.serve_forever,
                                          name="dawscanner-peer", daemon=True)
                thread.start()
                self._server = server
                self._thread = thread
                self._ip = host
                self._port = int(server.server_address[1])
                if self._state.get("port") != self._port:
                    self._state["port"] = self._port
                    try:
                        _write_state(self.path, self._state)
                    except OSError:
                        pass
                return True
            self._ip = ""
            self._port = 0
            self._reason = f"could not listen on {host}: {last_error or 'no free port'}"
            return False

    def stop(self) -> None:
        with self._lock:
            server, thread = self._server, self._thread
            self._server = None
            self._thread = None
            self._ip = ""
            self._port = 0
        if server is None:
            return
        try:
            server.shutdown()
        except Exception:  # noqa: BLE001
            pass
        server.server_close()
        if thread is not None:
            thread.join(timeout=3)

    def ensure(self, fresh: bool = False) -> dict:
        """Start of herstart de ontvanger als Tailscale (weer) beschikbaar is.

        Eén mislukte meting is nog geen uitgeschakelde Tailscale: de CLI antwoordt
        soms niet, en dan stopte de ontvanger meteen — de kaart knipperde tussen
        “aan” en “uit” en een verzending viel halverwege weg. Pas na een paar keer
        achter elkaar geloven we het en gaat de ontvanger dicht.
        """
        info = self._info(fresh=fresh)
        with self._lock:
            running = self._server is not None
        if not info.get("ok"):
            with self._lock:
                self._misses += 1
                misses = self._misses
            self._reason = str(info.get("reason") or "Tailscale is not running")
            if running and misses >= MISSES_BEFORE_STOP:
                self.stop()
        elif not running or self._ip != str(info["ip"]):
            with self._lock:
                self._misses = 0
            if running:
                self.stop()
            self.start(host=str(info["ip"]))
        else:
            with self._lock:
                self._misses = 0
        return info

    def _peer(self) -> dict | None:
        peer = self._state.get("peer")
        if not isinstance(peer, dict) or not peer.get("code"):
            return None
        return {"name": str(peer.get("name") or "the other DAWScanner"),
                "host": str(peer.get("host") or ""),
                "port": int(peer.get("port") or 0)}

    def status(self) -> dict:
        with self._lock:
            running = self._server is not None
        # Staat de ontvanger nog uit, dan elke keer echt kijken: dan pakt hij
        # Tailscale op zodra je het aanzet, zonder de app te herstarten.
        info = self.ensure(fresh=not running)
        with self._lock:
            server = self._server
            port = self._port
            ip = self._ip
        peer = self._peer()
        return {
            "available": server is not None,
            "reason": "" if server is not None else self._reason,
            "name": self.display_name(),
            "ip": ip,
            "port": port,
            "code": f"{ip}:{port}:{self.token}" if server is not None else "",
            "listening": server is not None,
            "peer": peer,
            "received": self.received,
            "last": self.last,
        }

    # -- verbinden en versturen -------------------------------------------
    def ping(self, code: str, timeout: float = PING_TIMEOUT) -> dict:
        host, port, token = parse_code(code)
        data = self._request(host, port, token, "/api/peer/ping", b"", timeout=timeout)
        name = str(data.get("name") or "the other DAWScanner")[:80]
        return {"name": name, "host": host, "port": port, "token": token}

    def connected_peer(self) -> dict | None:
        return self._peer()

    def peer_reachable(self, max_age: float = 10.0) -> dict:
        """Antwoordt de andere DAWScanner nu echt?

        De kaart zei altijd "connected" zolang er een code bewaard was, ook als
        de andere computer dicht was. Dit klopt op met een korte ping en
        onthoudt het antwoord even, zodat een pagina die pollt niet elke keer
        een time-out afwacht.
        """
        peer = self._peer()
        if peer is None:
            return {"reachable": False, "name": "", "host": "",
                    "reason": "no DAWScanner connected", "at": int(time.time())}
        with self._lock:
            cached = self._reach
            if cached and time.time() - cached[0] < max_age:
                return cached[1]
        code = str((self._state.get("peer") or {}).get("code") or "")
        try:
            found = self.ping(code, timeout=REACH_TIMEOUT)
            result = {"reachable": True, "name": found["name"], "host": peer["host"],
                      "reason": "", "at": int(time.time())}
        except PeerError as exc:
            result = {"reachable": False, "name": peer["name"], "host": peer["host"],
                      "reason": str(exc), "at": int(time.time())}
        with self._lock:
            self._reach = (time.time(), result)
        return result

    def reachable_code(self, code: str, max_age: float = 20.0) -> dict:
        """Antwoordt de DAWScanner achter deze bewaarde code nu echt?

        Hetzelfde als :meth:`peer_reachable`, maar voor een contact waarmee je
        niet verbonden bent: het boekje laat zo per persoon zien of zijn DAWScanner
        openstaat voordat je iets stuurt.
        """
        clean = str(code or "").strip()
        if not clean:
            return {"reachable": False, "name": "", "reason": "no code saved"}
        with self._lock:
            cached = self._contact_reach.get(clean)
            if cached and time.time() - cached[0] < max_age:
                return cached[1]
        try:
            found = self.ping(clean, timeout=REACH_TIMEOUT)
            result = {"reachable": True, "name": found["name"], "reason": ""}
        except PeerError as exc:
            result = {"reachable": False, "name": "", "reason": str(exc)}
        with self._lock:
            self._contact_reach[clean] = (time.time(), result)
        return result

    # -- live kijken naar de andere kant ---------------------------------
    def live_remote(self, max_age: float = LIVE_CACHE_SECONDS) -> dict:
        """Wat de verbonden DAWScanner live deelt.

        De pagina polt dit, dus het antwoord wordt heel even onthouden; met
        ``max_age=0`` vraag je het meteen opnieuw (na het intrekken van een
        share bijvoorbeeld).
        """
        peer = self._peer()
        if peer is None:
            return {"ok": False, "name": "", "items": [],
                    "reason": "no DAWScanner connected"}
        with self._lock:
            cached = self._live_cache
            if cached and max_age > 0 and time.time() - cached[0] < max_age:
                return cached[1]
        code = str((self._state.get("peer") or {}).get("code") or "")
        try:
            host, port, token = parse_code(code)
            data = self._get(host, port, token, "/api/peer/live", timeout=REACH_TIMEOUT + 2.5)
            items = data.get("live")
            result = {"ok": True, "name": peer["name"],
                      "items": items if isinstance(items, list) else [], "reason": ""}
        except PeerError as exc:
            result = {"ok": False, "name": peer["name"], "items": [], "reason": str(exc)}
        with self._lock:
            self._live_cache = (time.time(), result)
        return result

    def live_open(self, share_id: str, index: int, range_header: str = "",
                  timeout: float = 30.0):
        """Open één live track bij de andere DAWScanner.

        Geeft ``(connection, response)`` terug; de aanroeper leest en sluit
        beide. De aanvraag gaat met hetzelfde geheim als de rest.
        """
        peer = self._peer()
        if peer is None:
            raise PeerError("no DAWScanner is connected")
        code = str((self._state.get("peer") or {}).get("code") or "")
        host, port, token = parse_code(code)
        try:
            track = int(index)
        except (TypeError, ValueError):
            raise PeerError("that is not a track") from None
        path = f"/api/peer/live/{quote(str(share_id or ''))}/audio/{track}"
        headers = {TOKEN_HEADER: token}
        if range_header:
            headers["Range"] = range_header
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
        except ConnectionRefusedError:
            conn.close()
            raise PeerError(
                f"{host} refuses the connection. Is DAWScanner open there, with Tailscale on?"
            ) from None
        except socket.timeout:
            conn.close()
            raise PeerError("the other DAWScanner did not answer in time") from None
        except OSError as exc:
            conn.close()
            raise PeerError(f"could not reach {host}: {exc.strerror or exc}") from None
        if response.status not in (200, 206):
            raw = response.read()
            conn.close()
            message = ""
            try:
                data = json.loads(raw.decode("utf-8"))
                message = str(data.get("error") or "") if isinstance(data, dict) else ""
            except (UnicodeDecodeError, ValueError):
                message = ""
            raise PeerError(message or f"the other DAWScanner could not send this track (HTTP {response.status})")
        return conn, response

    def _get(self, host: str, port: int, token: str, path: str, timeout: float) -> dict:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            try:
                conn.request("GET", path, headers={TOKEN_HEADER: token})
                response = conn.getresponse()
                raw = response.read()
                status = response.status
            except ConnectionRefusedError:
                raise PeerError(
                    f"{host} refuses the connection. Is DAWScanner open there, with Tailscale on?"
                ) from None
            except socket.timeout:
                raise PeerError("the other DAWScanner did not answer in time") from None
            except OSError as exc:
                raise PeerError(f"could not reach {host}: {exc.strerror or exc}") from None
        finally:
            conn.close()
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise PeerError(f"the other DAWScanner answered strangely (HTTP {status})") from None
        if status != 200 or not isinstance(data, dict):
            message = data.get("error") if isinstance(data, dict) else ""
            raise PeerError(str(message or f"the other DAWScanner refused this request (HTTP {status})"))
        return data

    def connect(self, code: str) -> dict:
        found = self.ping(code)
        with self._lock:
            self._reach = None
            self._live_cache = None
            self._state["peer"] = {
                "code": str(code).strip(), "name": found["name"],
                "host": found["host"], "port": found["port"],
            }
            try:
                _write_state(self.path, self._state)
            except OSError as exc:
                raise PeerError(f"could not save the code: {exc}") from None
        return self.status()

    def forget(self) -> dict:
        with self._lock:
            self._reach = None
            self._live_cache = None
            self._state.pop("peer", None)
            try:
                _write_state(self.path, self._state)
            except OSError:
                pass
        return self.status()

    def send(self, zip_path: str, kind: str = "", progress=None, cancel=None) -> dict:
        """Stuur één zip naar de verbonden DAWScanner en geef zijn antwoord terug.

        ``progress(sent, total)`` wordt per blok aangeroepen en ``cancel`` is een
        ``threading.Event`` waarmee de verzending halverwege stopt.
        """
        peer = self._state.get("peer")
        if not isinstance(peer, dict) or not peer.get("code"):
            raise PeerError("connect a DAWScanner first (paste their code under Direct via Tailscale)")
        path = os.path.realpath(os.path.expanduser(str(zip_path or "")))
        if not os.path.isfile(path) or not path.lower().endswith(".zip"):
            raise PeerError("that zip is not on this disk (any more)")
        size = os.path.getsize(path)
        if size <= 0:
            raise PeerError("that zip is empty")
        if size > MAX_BYTES:
            raise PeerError(f"this zip is too big to send ({delivery.fmt_bytes(size)})")
        host, port, token = parse_code(str(peer.get("code") or ""))
        name = str(peer.get("name") or "the other DAWScanner")
        data = self._send_file(host, port, token, path, size, kind,
                               progress=progress, cancel=cancel)
        return {
            "peer": name,
            "name": os.path.basename(path),
            "bytes": size,
            "kind": data.get("kind") or kind or "project",
            "title": data.get("title") or data.get("name") or os.path.basename(path),
        }

    def _send_file(self, host: str, port: int, token: str, path: str,
                   size: int, kind: str, progress=None, cancel=None) -> dict:
        sent = 0
        conn = http.client.HTTPConnection(host, port, timeout=SEND_TIMEOUT)
        try:
            try:
                conn.putrequest("POST", "/api/peer/receive")
                conn.putheader(TOKEN_HEADER, token)
                conn.putheader("Content-Type", "application/zip")
                conn.putheader("Content-Length", str(size))
                if kind:
                    conn.putheader(KIND_HEADER, kind)
                conn.endheaders()
                with open(path, "rb") as source:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise PeerError("sending was cancelled")
                        chunk = source.read(CHUNK)
                        if not chunk:
                            break
                        conn.send(chunk)
                        sent += len(chunk)
                        if progress is not None:
                            progress(sent, size)
                response = conn.getresponse()
                raw = response.read()
                status = response.status
            except ConnectionRefusedError:
                raise PeerError(
                    f"{host} refuses the connection. Is DAWScanner open there, with Tailscale on?"
                ) from None
            except socket.timeout:
                raise PeerError("the other DAWScanner did not answer in time") from None
            except OSError as exc:
                raise PeerError(f"could not reach {host}: {exc.strerror or exc}") from None
        finally:
            conn.close()
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise PeerError(f"the other DAWScanner answered strangely (HTTP {status})") from None
        if status != 200 or not isinstance(data, dict) or not data.get("ok"):
            message = data.get("error") if isinstance(data, dict) else ""
            raise PeerError(str(message or f"the other DAWScanner refused this zip (HTTP {status})"))
        return data

    def _request(self, host: str, port: int, token: str, path: str,
                 body: bytes, timeout: float) -> dict:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            try:
                conn.request("POST", path, body=body, headers={
                    TOKEN_HEADER: token,
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(len(body)),
                })
                response = conn.getresponse()
                raw = response.read()
                status = response.status
            except ConnectionRefusedError:
                raise PeerError(
                    f"{host} refuses the connection. Is DAWScanner open there, with Tailscale on?"
                ) from None
            except socket.timeout:
                raise PeerError("the other DAWScanner did not answer in time") from None
            except OSError as exc:
                raise PeerError(f"could not reach {host}: {exc.strerror or exc}") from None
        finally:
            conn.close()
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise PeerError(f"the other DAWScanner answered strangely (HTTP {status})") from None
        if status != 200 or not isinstance(data, dict) or not data.get("ok"):
            message = data.get("error") if isinstance(data, dict) else ""
            raise PeerError(str(message or f"the other DAWScanner refused the connection (HTTP {status})"))
        return data
