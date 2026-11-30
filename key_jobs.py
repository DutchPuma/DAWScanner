"""Toonsoorten bepalen op de achtergrond, in een eigen proces.

De analyse zelf staat in ``engine/keys.py`` (numpy). Die draait niet in de
server maar in het engineproces, net als een render: zo blijft de server licht
en kan een raar audiobestand hooguit dat proces laten struikelen.

Eén proces per ronde: de lijst met audio gaat als JSON-bestand mee, elke regel
die terugkomt is één project en wordt meteen opgeslagen. Wat er al is (de
toonsoort voor precies deze render) wordt niet opnieuw gedaan.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time

import indexer
import render_jobs
import resources

BATCH = 400          # zoveel bestanden per ronde; daarna kijkt de taak opnieuw
ROUND_TIMEOUT = 30 * 60


def key_command(list_file: str) -> list[str]:
    if resources.is_frozen():
        import sys

        return [sys.executable, "--render", "--keys", list_file]
    return [render_jobs.engine_python(), "-m", "engine.keys", list_file]


class KeyJob:
    """``start()`` zoekt wat nog geen toonsoort heeft en loopt dat door."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen | None = None
        self._only: set[int] | None = None
        self.state = {"running": False, "done": 0, "total": 0, "found": 0, "error": None, "finished_at": None}

    def status(self) -> dict:
        with self._lock:
            return dict(self.state)

    def start(self, project_ids: list[int] | None = None) -> bool:
        """Begin (of zet een project vooraan als er al een ronde loopt)."""
        if render_jobs.engine_problem():
            with self._lock:
                self.state["error"] = "the render engine is not installed"
            return False
        with self._lock:
            if self._thread and self._thread.is_alive():
                return False
            self._only = set(project_ids) if project_ids else None
            self.state.update(running=True, done=0, total=0, found=0, error=None)
            self._thread = threading.Thread(target=self._run, name="keys", daemon=True)
            self._thread.start()
        return True

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
        if proc and proc.poll() is None:
            proc.terminate()

    def _run(self) -> None:
        try:
            while True:
                conn = indexer.connect(self.db_path)
                try:
                    todo = [dict(item, id=f"p:{item['id']}") for item in indexer.projects_needing_key(conn, limit=BATCH)]
                    if self._only is None:
                        # Losse audio (bounces, ontvangen muziek) gaat mee in dezelfde ronde.
                        todo += [dict(item, id=f"t:{item['id']}")
                                 for item in indexer.tracks_needing_analysis(conn, limit=BATCH)]
                finally:
                    conn.close()
                if self._only is not None:
                    todo = [item for item in todo if int(item["id"][2:]) in self._only]
                if not todo:
                    break
                with self._lock:
                    self.state["total"] += len(todo)
                if not self._round(todo) or self._only is not None:
                    break
        except Exception as exc:  # noqa: BLE001 - de server moet blijven draaien
            with self._lock:
                self.state["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            with self._lock:
                self.state.update(running=False, finished_at=time.time())
                self._proc = None

    def _round(self, todo: list[dict]) -> bool:
        mtimes = {item["id"]: item["mtime"] for item in todo}
        handle, list_file = tempfile.mkstemp(prefix="dawscanner-keys-", suffix=".json")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as fh:
                json.dump([{"id": item["id"], "path": item["path"]} for item in todo], fh)
            proc = subprocess.Popen(key_command(list_file), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, encoding="utf-8", errors="replace",
                                    cwd=render_jobs.HERE if not resources.is_frozen() else None)
            with self._lock:
                self._proc = proc
            timer = threading.Timer(ROUND_TIMEOUT, proc.kill)
            timer.start()
            seen = 0
            conn = indexer.connect(self.db_path)
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    try:
                        result = json.loads(line)
                    except ValueError:
                        continue
                    project_id = result.get("id")
                    if project_id not in mtimes:
                        continue
                    seen += 1
                    kind, _, number = str(project_id).partition(":")
                    with conn:
                        if kind == "t":
                            indexer.set_track_analysis(conn, int(number), result.get("key"), result.get("bpm"),
                                                       mtimes[project_id])
                        else:
                            indexer.set_project_key(conn, int(number), result.get("key"), mtimes[project_id],
                                                    bpm=result.get("bpm"))
                    with self._lock:
                        self.state["done"] += 1
                        if result.get("key"):
                            self.state["found"] += 1
            finally:
                conn.close()
                timer.cancel()
                proc.wait()
                if proc.stdout is not None:
                    proc.stdout.close()
            return seen > 0
        finally:
            try:
                os.remove(list_file)
            except OSError:
                pass
