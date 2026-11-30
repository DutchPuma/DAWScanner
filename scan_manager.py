"""Los scanproces, zodat een scan blijft doorlopen als de browser of server stopt.

De web-UI start via ``ScanManager.start()`` een apart Python-proces met een
eigen sessie (``start_new_session``). Dat proces schrijft zijn voortgang naar
``<index.db>.scan.json``; de server leest alleen dat bestand. Sluit je de
browser (of stopt de server), dan loopt het scanproces door en blijven de
resultaten in de SQLite-index staan.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time

import indexer
import resources

STATUS_SUFFIX = ".scan.json"
LOG_SUFFIX = ".scan.log"
WORKER_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scan_manager.py")
# Welke optie bij welk onderdeel hoort; "scan" doet alles en heeft er geen.
KIND_FLAGS = {
    "sizes": "--sizes",
    "audio": "--audio",
    "compact": "--compact",
    "queries": "--queries",
}


def worker_command(db_path: str, kind: str = "scan") -> list[str]:
    """Het commando waarmee het losse scanproces start.

    Los van een pakket is dat dit script zelf, met dezelfde interpreter. In een
    pakket bestaat het script niet meer als bestand: dan start het uitvoerbare
    bestand zichzelf opnieuw met ``--worker``, en ``server.py`` stuurt die optie
    door naar dit bestand.
    """
    if resources.is_frozen():
        command = [sys.executable, "--worker", "--db", db_path]
    else:
        command = [sys.executable, WORKER_SCRIPT, "--worker", "--db", db_path]
    flag = KIND_FLAGS.get(kind)
    if flag:
        command.append(flag)
    return command


def worker_cwd() -> str:
    """De map waarin het scanproces start.

    Buiten een pakket is dat de map van de broncode, zodat ``import indexer``
    blijft werken; in een pakket levert dat niets op en neemt de map van het
    uitvoerbare bestand zijn plaats in.
    """
    if resources.is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(WORKER_SCRIPT)

# Een lopende scan stopt op eigen kracht: het proces krijgt SIGTERM, zet zijn
# stopvlag en rondt de map af waar hij mee bezig is. Reageert hij niet (een
# hangende share), dan wordt het proces na STOP_GRACE alsnog beëindigd; wat al
# in de index staat blijft staan, want SQLite draait de halve transactie terug.
STOP_GRACE = 6.0

IDLE_STATE = {
    "kind": None,
    "running": False,
    "stopping": False,
    "phase": "idle",
    "current": "",
    "dirs_seen": 0,
    "files_seen": 0,
    "projects_seen": 0,
    "projects_parsed": 0,
    "projects_total": 0,
    "root_errors": [],
    "missing_roots": [],
    "saved_bytes": 0,
    "started_at": None,
    "finished_at": None,
    "error": None,
    "pid": None,
    "pid_start": None,
    "updated_at": None,
}


def compact_errors(entries) -> list[str]:
    """Groepeer oude leesfouten per reden.

    Statussen van vóór de groepering kunnen duizenden identieke regels bevatten
    (één per bestand op een half bereikbare share). Bij het lezen worden ze
    samengevat, zodat de UI en de pol niet met die berg blijven zitten.
    """
    log = indexer.ErrorLog()
    for entry in entries or []:
        text = str(entry)
        path, separator, reason = text.rpartition(": ")
        if separator and path:
            log.add(path, reason)
        else:
            log.add("", text)
    return log.entries()


def status_path(db_path: str) -> str:
    return os.path.abspath(db_path) + STATUS_SUFFIX


def log_path(db_path: str) -> str:
    return os.path.abspath(db_path) + LOG_SUFFIX


def _read_status(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    state = dict(IDLE_STATE)
    state.update(data)
    return state


def _write_status(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, path)


def _proc_details(pid: int) -> tuple[str, float] | None:
    """State en starttijd (in kloktikken) van een proces, via /proc."""
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
    except OSError:
        return None
    rest = raw.rsplit(")", 1)[-1].split()
    try:
        return rest[0], float(rest[19])
    except (IndexError, ValueError):
        return None


def pid_start_time(pid: int) -> float | None:
    details = _proc_details(pid)
    return details[1] if details else None


def pid_matches(pid: int | None, start: float | None = None) -> bool:
    """Leeft dit proces (en is het niet toevallig een ander proces met dezelfde pid)?"""
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        return False
    details = _proc_details(int(pid))
    if details is None:
        return True  # geen /proc: vertrouw op kill(0)
    state, actual_start = details
    if state == "Z":
        return False
    if start is not None and abs(actual_start - float(start)) > 0.01:
        return False
    return True


class ScanManager:
    """Start en volg het losse scanproces voor één index-database."""

    def __init__(self, db_path: str):
        self.db_path = os.path.abspath(db_path)
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        # Onthoud dat wij om een stop vroegen: het workerproces schrijft zijn
        # eigen status en zou die vlag anders weer even kunnen overschrijven.
        self._stopping_pid: int | None = None

    def status(self) -> dict:
        if self._proc is not None:
            self._proc.poll()
        data = _read_status(status_path(self.db_path))
        if data is None:
            return dict(IDLE_STATE)

        if not data.get("running"):
            compacted = compact_errors(data.get("root_errors"))
            if compacted != list(data.get("root_errors") or []):
                data["root_errors"] = compacted
                _write_status(status_path(self.db_path), data)

        if not data.get("running"):
            self._stopping_pid = None
        elif self._stopping_pid and data.get("pid") == self._stopping_pid:
            data["stopping"] = True

        if data.get("running"):
            pid = data.get("pid")
            if pid:
                if not pid_matches(pid, data.get("pid_start")):
                    stopped = bool(data.get("stopping"))
                    data.update(
                        running=False,
                        stopping=False,
                        phase="stopped" if stopped else "interrupted",
                        current="",
                        error=None if stopped else (
                            "The scan process stopped unexpectedly. Start the scan again."
                        ),
                        finished_at=data.get("updated_at") or time.time(),
                    )
                    _write_status(status_path(self.db_path), data)
            elif time.time() - float(data.get("updated_at") or 0) > 10:
                data.update(
                    running=False,
                    stopping=False,
                    phase="error",
                    error="The scan process did not start. See the scan log.",
                    finished_at=time.time(),
                )
                _write_status(status_path(self.db_path), data)
        return data

    def start(self, kind: str = "scan") -> bool:
        """Start een scan, of met kind="sizes"/"audio" alleen dat onderdeel."""
        if kind not in ("scan", "sizes", "audio", "compact", "queries"):
            raise ValueError("unknown job type")
        with self._lock:
            if self.status()["running"]:
                return False

            now = time.time()
            initial = dict(IDLE_STATE)
            initial.update(
                kind=kind,
                running=True,
                phase="starting",
                started_at=now,
                updated_at=now,
                root_errors=[],
            )
            _write_status(status_path(self.db_path), initial)

            log = subprocess.DEVNULL
            try:
                log = open(log_path(self.db_path), "ab", buffering=0)
            except OSError:
                pass
            try:
                self._proc = subprocess.Popen(
                    worker_command(self.db_path, kind),
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    cwd=worker_cwd(),
                    start_new_session=True,
                    close_fds=True,
                )
            except OSError as exc:
                initial.update(
                    running=False,
                    phase="error",
                    error=f"Starting the scan process failed: {exc}",
                    finished_at=time.time(),
                )
                _write_status(status_path(self.db_path), initial)
                return False
            finally:
                if log is not subprocess.DEVNULL:
                    log.close()

            # De worker kan al klaar zijn met een razendsnelle scan; voeg alleen
            # de pid toe als hij zijn eigen status nog niet heeft geschreven.
            current = _read_status(status_path(self.db_path)) or initial
            if not current.get("pid"):
                current.update(
                    pid=self._proc.pid,
                    pid_start=pid_start_time(self._proc.pid),
                    updated_at=time.time(),
                )
                _write_status(status_path(self.db_path), current)

            # Wacht kort tot het workerproces zijn eigen voortgang heeft gemeld.
            deadline = time.time() + 2.0
            while time.time() < deadline:
                if self._proc.poll() is not None:
                    break
                state = _read_status(status_path(self.db_path)) or {}
                if state.get("running") and state.get("phase") not in (None, "starting"):
                    break
                time.sleep(0.05)
            return True

    def stop(self) -> bool:
        """Breek de lopende scan af; wat al gevonden is blijft in de index."""
        with self._lock:
            state = self.status()
            if not state.get("running") or state.get("stopping"):
                return False
            state.update(stopping=True, updated_at=time.time())
            _write_status(status_path(self.db_path), state)
            pid = state.get("pid")
            start = state.get("pid_start")
            if pid:
                self._stopping_pid = int(pid)
            if not pid_matches(pid, start):
                return True
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                return True
            threading.Thread(
                target=self._enforce_stop,
                args=(int(pid), start),
                name="scan-stop",
                daemon=True,
            ).start()
            return True

    @staticmethod
    def _enforce_stop(pid: int, start: float | None) -> None:
        """Beëindig een scan die niet op de stopvlag reageert."""
        deadline = time.time() + STOP_GRACE
        while time.time() < deadline:
            if not pid_matches(pid, start):
                return
            time.sleep(0.1)
        if not pid_matches(pid, start):
            return
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


# -- worker ----------------------------------------------------------------


def install_stop_handler(stop: threading.Event) -> None:
    """Laat SIGTERM de stopvlag zetten in plaats van het proces te doden."""

    def handler(signum, frame):  # noqa: ARG001 - signaalgegevens zijn niet nodig
        stop.set()

    for name in ("SIGTERM", "SIGINT"):
        number = getattr(signal, name, None)
        if number is None:
            continue
        try:
            signal.signal(number, handler)
        except (OSError, ValueError):  # geen hoofdthread of geen signaal
            pass


def run_sizes_worker(db_path: str, stop: threading.Event | None = None) -> None:
    """Los proces dat alleen mapgroottes meet."""
    db_path = os.path.abspath(db_path)
    stop = stop or threading.Event()
    pid = os.getpid()
    started = pid_start_time(pid)
    state = dict(IDLE_STATE)
    state.update(
        kind="sizes",
        running=True,
        phase="starting",
        started_at=time.time(),
        updated_at=time.time(),
    )
    last_write = [0.0]

    def snapshot() -> dict:
        data = dict(state)
        data.update(pid=pid, pid_start=started, kind="sizes", updated_at=time.time())
        return data

    def write() -> None:
        _write_status(status_path(db_path), snapshot())

    def update(**kwargs) -> None:
        state.update(kwargs)
        now = time.time()
        if now - last_write[0] >= 0.3:
            last_write[0] = now
            write()

    write()
    try:
        result = indexer.collect_folder_sizes(db_path, update=update, cancelled=stop.is_set)
        state.update(
            running=False,
            phase="stopped" if stop.is_set() else "done",
            current="",
            finished_at=time.time(),
            root_errors=list(result.get("errors") or []),
            missing_roots=list(result.get("missing_roots") or []),
            error=None,
        )
    except Exception as exc:  # noqa: BLE001 - gemeld via de status
        state.update(
            running=False,
            phase="error",
            current="",
            finished_at=time.time(),
            error=f"{exc.__class__.__name__}: {exc}",
        )
    # De mapgroottes staan er nu in; verse statistieken houden het bladeren door
    # de mappenlijst snel. Duurt ongeveer een seconde.
    indexer.optimize_stats(db_path)
    write()


def run_audio_worker(db_path: str, stop: threading.Event | None = None) -> None:
    """Los proces dat mp3- en wav-bestanden indexeert, met hun lengte."""
    db_path = os.path.abspath(db_path)
    stop = stop or threading.Event()
    pid = os.getpid()
    started = pid_start_time(pid)
    state = dict(IDLE_STATE)
    state.update(
        kind="audio",
        running=True,
        phase="starting",
        started_at=time.time(),
        updated_at=time.time(),
    )
    last_write = [0.0]

    def snapshot() -> dict:
        data = dict(state)
        data.update(pid=pid, pid_start=started, kind="audio", updated_at=time.time())
        return data

    def write() -> None:
        _write_status(status_path(db_path), snapshot())

    def update(**kwargs) -> None:
        state.update(kwargs)
        now = time.time()
        if now - last_write[0] >= 0.3:
            last_write[0] = now
            write()

    write()
    try:
        result = indexer.collect_audio(db_path, update=update, cancelled=stop.is_set)
        state.update(
            running=False,
            phase="stopped" if stop.is_set() else "done",
            current="",
            finished_at=time.time(),
            root_errors=list(result.get("errors") or []),
            missing_roots=list(result.get("missing_roots") or []),
            error=None,
        )
    except Exception as exc:  # noqa: BLE001 - gemeld via de status
        state.update(
            running=False,
            phase="error",
            current="",
            finished_at=time.time(),
            error=f"{exc.__class__.__name__}: {exc}",
        )
    indexer.optimize_stats(db_path)
    write()


def run_queries_worker(db_path: str, stop: threading.Event | None = None) -> None:
    """Los proces dat zoekmappen (?kick, ?808 bass) in de mappen zoekt."""
    db_path = os.path.abspath(db_path)
    stop = stop or threading.Event()
    pid = os.getpid()
    started = pid_start_time(pid)
    state = dict(IDLE_STATE)
    state.update(
        kind="queries",
        running=True,
        phase="scanning search folders",
        started_at=time.time(),
        updated_at=time.time(),
    )
    last_write = [0.0]

    def snapshot() -> dict:
        data = dict(state)
        data.update(pid=pid, pid_start=started, kind="queries", updated_at=time.time())
        return data

    def write() -> None:
        _write_status(status_path(db_path), snapshot())

    def update(**kwargs) -> None:
        state.update(kwargs)
        now = time.time()
        if now - last_write[0] >= 0.3:
            last_write[0] = now
            write()

    write()
    try:
        result = indexer.collect_sound_queries(db_path, update=update, cancelled=stop.is_set)
        state.update(
            running=False,
            phase="stopped" if stop.is_set() else "done",
            current="",
            finished_at=time.time(),
            projects_seen=int(result.get("queries") or 0),
            root_errors=list(result.get("errors") or []),
            missing_roots=list(result.get("missing_roots") or []),
            error=None,
        )
    except Exception as exc:  # noqa: BLE001 - gemeld via de status
        state.update(
            running=False,
            phase="error",
            current="",
            finished_at=time.time(),
            error=f"{exc.__class__.__name__}: {exc}",
        )
    indexer.optimize_stats(db_path)
    write()


def run_compact_worker(db_path: str) -> None:
    """Los proces dat de index opnieuw opbouwt en zo ruimte terugwint."""
    db_path = os.path.abspath(db_path)
    pid = os.getpid()
    started = pid_start_time(pid)
    state = dict(IDLE_STATE)
    state.update(
        kind="compact",
        running=True,
        phase="compacting index",
        started_at=time.time(),
        updated_at=time.time(),
    )

    def snapshot() -> dict:
        data = dict(state)
        data.update(pid=pid, pid_start=started, kind="compact", updated_at=time.time())
        return data

    _write_status(status_path(db_path), snapshot())
    try:
        result = indexer.compact_index(db_path)
        state.update(
            running=False,
            phase="done",
            current="",
            finished_at=time.time(),
            saved_bytes=max(0, result["before"] - result["after"]),
            error=None,
        )
    except Exception as exc:  # noqa: BLE001 - gemeld via de status
        state.update(
            running=False,
            phase="error",
            current="",
            finished_at=time.time(),
            error=f"{exc.__class__.__name__}: {exc}",
        )
    indexer.optimize_stats(db_path)
    _write_status(status_path(db_path), snapshot())


def run_worker(db_path: str, kind: str = "scan", stop: threading.Event | None = None) -> None:
    stop = stop or threading.Event()
    if kind == "sizes":
        return run_sizes_worker(db_path, stop)
    if kind == "audio":
        return run_audio_worker(db_path, stop)
    if kind == "compact":
        return run_compact_worker(db_path)
    if kind == "queries":
        return run_queries_worker(db_path, stop)
    db_path = os.path.abspath(db_path)
    scanner = indexer.DAWScanner(db_path)
    pid = os.getpid()
    started = pid_start_time(pid)

    def snapshot() -> dict:
        data = scanner.status()
        if stop.is_set() and data["running"]:
            # De manager schreef de stop al in het statusbestand; houd dat vast
            # tot het proces zelf klaar is, ook als de scanner nog even doorleest.
            data["stopping"] = True
        data.update(
            pid=pid,
            pid_start=started,
            updated_at=time.time(),
        )
        return data

    scanner.start()
    try:
        while True:
            state = snapshot()
            _write_status(status_path(db_path), state)
            if not state["running"]:
                break
            if stop.is_set():
                scanner.stop()
            time.sleep(0.4)
    finally:
        # De scan heeft duizenden rijen veranderd; nieuwe statistieken zorgen
        # ervoor dat het bladeren erna de juiste plannen kiest. Dit gebeurt nog
        # vóór de eindstatus, zodat er geen tweede scan naast kan starten.
        indexer.optimize_stats(db_path)
        _write_status(status_path(db_path), snapshot())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DAWScanner - los scanproces")
    parser.add_argument("--worker", action="store_true", help="run the scan process")
    parser.add_argument("--sizes", action="store_true", help="measure folder sizes only")
    parser.add_argument("--audio", action="store_true", help="index mp3 and wav files")
    parser.add_argument("--compact", action="store_true", help="rebuild the index")
    parser.add_argument("--queries", action="store_true", help="use folders starting with ? as a search term")
    parser.add_argument("--db", required=True, help="path to the SQLite index")
    args = parser.parse_args(argv)
    if not args.worker:
        parser.print_help()
        return 2
    if args.sizes:
        kind = "sizes"
    elif args.audio:
        kind = "audio"
    elif args.compact:
        kind = "compact"
    elif args.queries:
        kind = "queries"
    else:
        kind = "scan"
    stop = threading.Event()
    install_stop_handler(stop)
    run_worker(args.db, kind, stop)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
