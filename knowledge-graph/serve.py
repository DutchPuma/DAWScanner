#!/usr/bin/env python3
"""Serveert de knowledge-graph viewer en de Refresh-knop.

    python3 knowledge-graph/serve.py            # http://127.0.0.1:8790
    python3 knowledge-graph/serve.py --open     # en open de browser meteen
    python3 knowledge-graph/serve.py --port 9000

Alleen loopback: net als de app zelf luistert dit op 127.0.0.1, want de
Refresh-knop start een proces. ``POST /api/refresh`` draait
``scan_graph.py`` opnieuw en geeft de nieuwe cijfers terug; de viewer haalt
daarna ``graph.json`` opnieuw op. Geen dependencies, geen buildstap.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GRAPH_TOOL = os.path.join(HERE, "scan_graph.py")
DEFAULT_PORT = 8790
STATIC = {
    "/": ("viewer.html", "text/html; charset=utf-8"),
    "/index.html": ("viewer.html", "text/html; charset=utf-8"),
    "/graph.json": ("graph.json", "application/json; charset=utf-8"),
    "/KNOWLEDGE_GRAPH.md": ("KNOWLEDGE_GRAPH.md", "text/markdown; charset=utf-8"),
    "/decisions.json": ("decisions.json", "application/json; charset=utf-8"),
    "/architecture.json": ("architecture.json", "application/json; charset=utf-8"),
}
WATCH_DIRS = ("", "engine", "web", "tests")
WATCH_SUFFIXES = (".py", ".js", ".css", ".html", ".json")
BUILD_LOCK = threading.Lock()


def newest_source_mtime():
    """Het jongste bronbestand dat de graph zou moeten volgen."""
    newest = 0.0
    for folder in WATCH_DIRS:
        base = os.path.join(ROOT, folder) if folder else ROOT
        if not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            path = os.path.join(base, name)
            if not os.path.isfile(path) or not name.endswith(WATCH_SUFFIXES):
                continue
            if name.startswith("."):
                continue
            newest = max(newest, os.path.getmtime(path))
    return newest


def graph_mtime():
    path = os.path.join(HERE, "graph.json")
    return os.path.getmtime(path) if os.path.exists(path) else 0.0


def python_for_scan():
    """Een interpreter die de code aankan; het liefst 3.10 of nieuwer."""
    candidates = [sys.executable, "python3.12", "python3.11", "python3.10", "python3"]
    for candidate in candidates:
        if not candidate:
            continue
        try:
            result = subprocess.run(
                [candidate, "-c", "import sys; print(sys.version_info[:2] >= (3, 10))"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if result.stdout.strip() == b"True":
            return candidate
    return sys.executable


def run_scan():
    """Draait scan_graph.py opnieuw; geeft (ok, stats, warnings, duur, fout)."""
    started = time.time()
    command = [python_for_scan(), GRAPH_TOOL, "--quiet"]
    try:
        result = subprocess.run(
            command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=300, check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return False, None, [], round(time.time() - started, 2), str(error)
    seconds = round(time.time() - started, 2)
    if result.returncode != 0:
        output = result.stdout.decode("utf-8", "replace").strip().splitlines()
        return False, None, [], seconds, " | ".join(output[-4:]) or "scan_graph.py faalde"
    try:
        with open(os.path.join(HERE, "graph.json"), "r", encoding="utf-8") as handle:
            graph = json.load(handle)
    except (OSError, ValueError) as error:
        return False, None, [], seconds, "graph.json onleesbaar: %s" % error
    return True, graph.get("stats"), graph.get("meta", {}).get("warnings", []), seconds, None


def is_loopback(address):
    return str(address).split(":")[-1].strip("[]") in ("127.0.0.1", "::1", "localhost")


class Handler(BaseHTTPRequestHandler):
    server_version = "DAWScannerGraph/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if self.path.startswith("/api/"):
            sys.stderr.write("  %s %s\n" % (self.command, self.path))

    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, payload, status=200):
        self._send(status, json.dumps(payload), "application/json; charset=utf-8")

    def _same_origin(self):
        origin = self.headers.get("Origin") or ""
        if not origin:
            return True  # curl of een lokaal script zonder Origin
        host = self.headers.get("Host") or ""
        return origin.split("://")[-1] == host

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/status":
            return self._status()
        entry = STATIC.get(path)
        if entry is None:
            return self._json({"error": "not found"}, 404)
        name, content_type = entry
        full = os.path.join(HERE, name)
        if not os.path.exists(full):
            hint = ("Draai eerst `python3 knowledge-graph/scan_graph.py`."
                    if name in ("graph.json", "KNOWLEDGE_GRAPH.md") else "Bestand ontbreekt.")
            return self._send(404, hint, "text/plain; charset=utf-8")
        with open(full, "rb") as handle:
            body = handle.read()
        self._send(200, body, content_type)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        path = self.path.split("?")[0]
        if path != "/api/refresh":
            return self._json({"error": "not found"}, 404)
        if not is_loopback(self.client_address[0]):
            return self._json({"error": "alleen vanaf deze machine"}, 403)
        if not self._same_origin():
            return self._json({"error": "verzoek van een andere site geweigerd"}, 403)
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        if not BUILD_LOCK.acquire(blocking=False):
            return self._json({"error": "er loopt al een verversing"}, 409)
        try:
            ok, stats, warnings, seconds, error = run_scan()
        finally:
            BUILD_LOCK.release()
        if not ok:
            return self._json({"ok": False, "error": error}, 500)
        self._json({"ok": True, "stats": stats, "warnings": warnings,
                    "seconds": seconds, "refreshed_at": time.time()})

    def _status(self):
        source = newest_source_mtime()
        built = graph_mtime()
        self._json({
            "graph_mtime": built,
            "source_mtime": source,
            "stale": bool(built and source > built + 1),
            "has_graph": bool(built),
        })


def main(argv=None):
    parser = argparse.ArgumentParser(description="Viewer + Refresh voor de DAWScanner knowledge graph.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="open de browser")
    args = parser.parse_args(argv)

    if not os.path.exists(os.path.join(HERE, "graph.json")):
        print("graph.json ontbreekt; eerst scannen…")
        ok, _stats, _warnings, _seconds, error = run_scan()
        if not ok:
            print("scan faalde: %s" % error)
            return 1

    server = None
    for offset in range(10):
        try:
            server = ThreadingHTTPServer((args.host, args.port + offset), Handler)
            break
        except OSError:
            continue
    if server is None:
        print("geen vrije poort vanaf %d; gebruik --port" % args.port)
        return 1
    url = "http://%s:%d/" % (args.host, server.server_address[1])
    print("knowledge graph op %s  (Ctrl+C om te stoppen)" % url)
    print("  refresh: POST %sapi/refresh" % url)
    if args.open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\ngestopt")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
