"""Wachtrij voor renders met de ingebouwde engine (``engine/``).

Elke render draait in een eigen proces: een VST die crasht of blijft hangen
neemt alleen dat proces mee, niet de server. Er draait er één tegelijk; het
renderen gebruikt al alle kernen die numpy en de plugins willen hebben.

Een klaar resultaat komt in ``<indexmap>/renders`` en wordt als render aan het
project gekoppeld, tenzij je zelf al een andere render had gekoppeld.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque

import daw_render
import audio_check
import track_render
import resources

ENGINE_MODULES = ("numpy", "pyflp", "pedalboard", "soundfile")
JOB_TIMEOUT = 20 * 60  # seconden; een heel album van FL-projecten blijft daar ruim onder
HERE = os.path.dirname(os.path.abspath(__file__))


# De omgeving van ``Install Engine``: een checkout die met de systeem-Python
# draait heeft de engine-pakketten daar staan.
ENGINE_VENV = os.path.join(
    HERE, "packaging", ".venv", *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python3"))
)
_MISSING: dict[str, list[str]] = {}


def _missing_in(python: str) -> list[str]:
    """Welke engine-pakketten deze Python mist (lege lijst = klaar).

    Voor de eigen interpreter kost dat niets; een andere Python wordt één keer
    getest en daarna onthouden.
    """
    # abspath, geen realpath: een venv-python is een symlink naar dezelfde binary.
    if os.path.abspath(python) == os.path.abspath(sys.executable):
        return [name for name in ENGINE_MODULES if importlib.util.find_spec(name) is None]
    if python not in _MISSING:
        code = "import importlib.util,sys;print(','.join(m for m in sys.argv[1:] if importlib.util.find_spec(m) is None))"
        try:
            done = subprocess.run(
                [python, "-c", code, *ENGINE_MODULES],
                capture_output=True, text=True, timeout=120,
            )
            found = done.stdout.strip()
            _MISSING[python] = (found.split(",") if found else []) if done.returncode == 0 else list(ENGINE_MODULES)
        except (OSError, subprocess.SubprocessError):
            _MISSING[python] = list(ENGINE_MODULES)
    return _MISSING[python]


def engine_python() -> str:
    """De Python waarmee de engine draait.

    In een pakket is dat de app zelf. Start je de server met een Python zonder
    de engine-pakketten, dan neemt hij de omgeving van ``Install Engine``
    (``packaging/.venv``) als die er is, in plaats van te weigeren.
    """
    if resources.is_frozen() or not _missing_in(sys.executable):
        return sys.executable
    if os.path.isfile(ENGINE_VENV) and not _missing_in(ENGINE_VENV):
        return ENGINE_VENV
    return sys.executable


def engine_problem() -> str | None:
    """Waarom de engine niet kan draaien, of None als hij er klaar voor is."""
    if resources.is_frozen():
        return None  # in het pakket zit alles ingebouwd
    missing = _missing_in(engine_python())
    if not missing:
        return None
    install = "pip install -r requirements-engine.txt"
    if os.path.isfile(ENGINE_VENV):
        install = os.path.relpath(ENGINE_VENV, HERE) + " -m pip install -r requirements-engine.txt"
    return "The render engine needs " + ", ".join(missing) + f". Install them with: {install}"


MIXES = {"instrumental": "Instrumental", "acapella": "Acapella"}


def slow_plugins_path(db_path: str) -> str:
    """Welke plugins de engine overslaat omdat ze eerder hingen of te traag waren."""
    return os.path.join(render_dir(db_path), "slow-plugins.json")


def mix_target(db_path: str, project: dict, mix: str) -> str:
    """Het bestand van een Instrumental of Acapella in de eigen map van DAWScanner."""
    return os.path.join(render_dir(db_path), f"{project['id']}-{mix}.wav")


def tracks_target(db_path: str, project: dict, effects: bool) -> str:
    """De map met losse sporen van dit project: rauw of met alle effecten (via FL)."""
    return os.path.join(render_dir(db_path), f"{project['id']}-tracks-{'fx' if effects else 'raw'}")


def _fresh_tracks_dir(folder: str) -> None:
    """Een nieuwe keuze vervangt de vorige: alleen de wavs in de eigen map van DAWScanner gaan weg."""
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        if name.lower().endswith(".wav"):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


def stems_target(db_path: str, project: dict) -> str:
    """De map met de sporen van dit project: per insert een natte en een droge FLAC."""
    key = (f"{project['path']}|{project.get('mtime')}|{project.get('size')}|stems|engine{ENGINE_VERSION}")
    digest = hashlib.sha1(key.encode("utf-8", "surrogatepass")).hexdigest()[:10]
    return os.path.join(render_dir(db_path), f"{project['id']}-{digest}-stems")


def engine_command(flp: str, out: str, samples_file: str, mixer: bool = False, plugins: bool = True,
                   stems: bool = False, raw: bool = False, tracks: list[int] | None = None) -> list[str]:
    """Het commando voor één render; in een pakket start de app zichzelf met --render."""
    args = ["--flp", flp, "--out", out, "--samples", samples_file]
    if tracks:
        args += ["--tracks", ",".join(str(int(iid)) for iid in tracks)]
    if stems:
        args.append("--stems")
    if raw:
        args.append("--raw")
    if mixer:
        args.append("--mixer")
    if not plugins:
        args.append("--no-plugins")
    if resources.is_frozen():
        return [sys.executable, "--render", *args]
    return [engine_python(), "-m", "engine.cli", *args]


def render_dir(db_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), "renders")


# Hoger zetten als de engine anders gaat klinken (routing, effecten): dan krijgt
# elk project een nieuwe render zodra hij weer afgespeeld wordt.
ENGINE_VERSION = 3


def render_target(db_path: str, project: dict, mixer: bool = False, plugins: bool = True,
                  raw: bool = False, daw: bool = False) -> str:
    """Vaste bestandsnaam per projectversie: een gewijzigd project krijgt een nieuwe render."""
    if daw:
        # Door FL zelf gerenderd: hangt niet af van de versie van onze engine.
        key = f"{project['path']}|{project.get('mtime')}|{project.get('size')}|fl"
    else:
        key = (f"{project['path']}|{project.get('mtime')}|{project.get('size')}" + ("|mixer" if mixer else "")
               + ("" if plugins else "|noplugins") + ("|raw" if raw else "") + f"|engine{ENGINE_VERSION}")
    digest = hashlib.sha1(key.encode("utf-8", "surrogatepass")).hexdigest()[:10]
    return os.path.join(render_dir(db_path), f"{project['id']}-{digest}.wav")


def info_path(render: str) -> str:
    """Naast elke render: welke plugins en meldingen erbij hoorden."""
    return os.path.splitext(render)[0] + ".json"


def render_info(db_path: str, render: str | None) -> dict | None:
    if not render or not is_engine_render(db_path, render):
        return None
    try:
        with open(info_path(render), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def is_engine_render(db_path: str, path: str | None) -> bool:
    if not path:
        return False
    folder = os.path.abspath(render_dir(db_path)) + os.sep
    return os.path.abspath(path).startswith(folder)


STOP_GRACE = 5.0


def _stop_process(proc, grace: float = STOP_GRACE) -> None:
    """Beëindig een render; wat niet op SIGTERM reageert krijgt SIGKILL.

    ``terminate()`` alleen laat een engine die zijn signaal negeert doorwerken
    terwijl de wachtrij denkt dat hij gestopt is. Na ``grace`` seconden volgt
    daarom ``kill()``, net als bij de scanner.
    """
    try:
        proc.terminate()
    except OSError:
        return

    def enforce() -> None:
        deadline = time.time() + grace
        while time.time() < deadline:
            if proc.poll() is not None:
                return
            time.sleep(0.1)
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    threading.Thread(target=enforce, name="render-stop", daemon=True).start()


class RenderQueue:
    """Eén renderproces tegelijk, met een wachtrij en een status per project.

    ``load_project(id)`` geeft het projectrecord (dict) of None;
    ``sample_map(project)`` geeft {kanaal-iid: pad}; ``on_done(id, path)`` koppelt
    het resultaat. Die drie komen van de server, zodat dit bestand niets van de
    database hoeft te weten.
    """

    def __init__(self, db_path: str, load_project, sample_map, on_done) -> None:
        self.db_path = db_path
        self._load_project = load_project
        self._sample_map = sample_map
        self._on_done = on_done
        self.plugin_dirs = lambda: []  # extra pluginmappen uit Instellingen
        self.dest_dir = lambda: ""  # de map voor je renders uit de renderstudio ("" = geen kopie)
        self._lock = threading.Lock()
        self._queue: deque[int] = deque()
        self._jobs: dict[int, dict] = {}
        self._options: dict[int, dict] = {}
        self._current: int | None = None
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._stop = False

    # ------------------------------------------------------------ publiek
    def last_options(self, project_id: int) -> dict | None:
        """De keuzes van de laatste render van dit project, voor "opnieuw"."""
        with self._lock:
            options = self._options.get(int(project_id))
            return dict(options) if options else None

    def enqueue(self, project_ids, force: bool = False, options: dict | None = None) -> int:
        added = 0
        with self._lock:
            for project_id in project_ids:
                project_id = int(project_id)
                if options is not None:
                    self._options[project_id] = dict(options)
                if project_id == self._current or project_id in self._queue:
                    continue
                job = self._jobs.get(project_id)
                if job and job["state"] == "done" and not force:
                    continue
                self._queue.append(project_id)
                self._jobs[project_id] = {"state": "queued", "progress": 0, "message": "Waiting", "error": None}
                added += 1
            self._stop = False
            if added and (self._thread is None or not self._thread.is_alive()):
                self._thread = threading.Thread(target=self._run, name="render-queue", daemon=True)
                self._thread.start()
        return added

    def stop(self) -> None:
        """Leeg de wachtrij en breek de lopende render af."""
        with self._lock:
            for project_id in self._queue:
                self._jobs.pop(project_id, None)
            self._queue.clear()
            self._stop = True
            proc = self._proc
        if proc is not None and proc.poll() is None:
            _stop_process(proc)

    def status(self, project_id: int | None = None) -> dict:
        with self._lock:
            if project_id is not None:
                job = self._jobs.get(int(project_id))
                return dict(job) if job else {"state": "idle"}
            done = sum(1 for job in self._jobs.values() if job["state"] == "done")
            failed = sum(1 for job in self._jobs.values() if job["state"] == "failed")
            current = dict(self._jobs.get(self._current, {})) if self._current is not None else None
            # Hoe lang een render hier gemiddeld duurt, en hoeveel er nog komt:
            # zo kan de balk zeggen "nog ± 4 min" in plaats van alleen een balk.
            finished = [job["seconds"] for job in self._jobs.values()
                        if job["state"] == "done" and job.get("seconds")]
            average = round(sum(finished) / len(finished), 1) if finished else None
            eta = None
            if current and current.get("started") and (current.get("progress") or 0) >= 3:
                elapsed = time.time() - float(current["started"])
                eta = round(max(0.0, elapsed / (max(1, current["progress"]) / 100) - elapsed), 1)
            # De wachtrij bevat alleen wat nog moet; de lopende render zit in
            # current. Elk wachtend project kost ongeveer een gemiddelde render.
            remaining = (eta or average or 0) + (average or 0) * max(0, len(self._queue)) if (eta or average) else None
            return {
                "running": self._current is not None,
                "current": self._current,
                "current_job": current,
                "queued": len(self._queue),
                "done": done,
                "failed": failed,
                "eta": eta,
                "average": average,
                "remaining": round(remaining, 1) if remaining else None,
                "jobs": {str(pid): dict(job) for pid, job in list(self._jobs.items())[-200:]},
            }

    # ------------------------------------------------------------ werker
    def _update(self, project_id: int, **fields) -> None:
        with self._lock:
            job = self._jobs.setdefault(project_id, {})
            job.update(fields)

    def _log_failure(self, project_id: int, project: dict, error: str, trace: str) -> None:
        """Zet de volledige fout van de engine in render-errors.log naast de index.

        In de wachtrij past maar één regel ("KeyError: 7232"); daar is niet uit
        op te maken wáár het misging. Het logboek houdt de laatste ~200 kB.
        """
        try:
            folder = os.path.dirname(os.path.abspath(self.db_path))
            path = os.path.join(folder, "render-errors.log")
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            entry = f"=== {stamp} {project.get('path', '')}\n{error}\n{trace.rstrip()}\n\n"
            old = ""
            if os.path.isfile(path) and os.path.getsize(path) > 200_000:
                with open(path, encoding="utf-8", errors="replace") as handle:
                    old = handle.read()[-100_000:]
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(old)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(entry)
        except OSError:
            pass
        with self._lock:
            job = self._jobs.get(project_id)
            if job is not None and trace:
                job["trace"] = trace[-4000:]

    def _run(self) -> None:
        while True:
            with self._lock:
                if self._stop or not self._queue:
                    self._current = None
                    return
                project_id = self._queue.popleft()
                self._current = project_id
            try:
                self._render_one(project_id)
                self._check(project_id)
                self._deliver(project_id)
            except Exception as exc:  # noqa: BLE001 - de wachtrij moet doorlopen
                self._update(project_id, state="failed", error=f"{type(exc).__name__}: {exc}")
            finally:
                with self._lock:
                    self._current = None
                    self._proc = None

    def _render_one(self, project_id: int) -> None:
        project = self._load_project(project_id)
        if project is None:
            self._update(project_id, state="failed", error="project not found")
            return
        if project.get("kind", "flp") not in ("flp", "logic"):
            self._update(project_id, state="failed", error="only FL Studio and Logic projects can be rendered")
            return
        with self._lock:
            options = self._options.get(project_id, {})
        wanted = options.get("tracks")
        if options.get("mix") in MIXES:
            self._render_mix_fl(project_id, project, options)
            return
        if wanted and project.get("kind") != "flp":
            self._update(project_id, state="failed", error="separate tracks are only available for FL Studio projects")
            return
        if wanted == "playing":
            # Een wachtrij van projecten: per project de sporen die in het nummer
            # spelen, min de sporen die je standaard uitzet.
            try:
                listed = track_render.list_tracks(project["path"])
            except Exception as exc:  # noqa: BLE001 - één project mag de wachtrij niet stoppen
                self._update(project_id, state="failed", error=f"the mixer could not be read: {exc}")
                return
            skip = {int(number) for number in options.get("skip") or []}
            track_list = [int(item["iid"]) for item in listed if item.get("playing") and int(item["iid"]) not in skip]
            if not track_list:
                self._update(project_id, state="failed",
                             error="no track left to render: none plays in the song, or every one is left out")
                return
        else:
            track_list = [int(iid) for iid in wanted or [] if str(iid).lstrip("-").isdigit()]
        if track_list and options.get("effects"):
            self._render_tracks_fl(project_id, project, track_list)
            return
        if options.get("daw"):
            self._render_daw(project_id, project)
            return
        problem = engine_problem()
        if problem:
            self._update(project_id, state="failed", error=problem)
            return
        # Sporen: per insert een natte en een droge FLAC in een eigen map. Dat
        # kan alleen voor FL Studio-projecten; Logic gaat via de gewone render.
        stems = bool(options.get("stems"))
        if stems and project.get("kind") != "flp":
            self._update(project_id, state="failed", error="stems are only available for FL Studio projects")
            return
        # Logic: met de mixer (fader en pan) tenzij er om de kale tijdlijn gevraagd is.
        mixer = project.get("kind") == "logic" and options.get("mixer", True)
        use_plugins = bool(options.get("plugins", True))
        # Rauw: geen effecten. Bij FL zet de engine alles uit (--raw); bij Logic
        # betekent het fader en pan, zonder plugins.
        raw = bool(options.get("raw")) and not stems
        if raw and project.get("kind") == "logic":
            mixer, use_plugins, raw = True, False, False
        elif raw:
            use_plugins = True  # instrumenten maken het geluid; effecten gaan via --raw uit
        if track_list:
            stems = raw = False
            out = tracks_target(self.db_path, project, effects=False)
            _fresh_tracks_dir(out)
        else:
            out = (stems_target(self.db_path, project) if stems
                   else render_target(self.db_path, project, mixer, use_plugins, raw=raw))
        if stems:
            os.makedirs(out, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(out), exist_ok=True)
        self._update(project_id, state="running", progress=0, message="Starting", started=time.time())

        handle, samples_file = tempfile.mkstemp(prefix="dawscanner-samples-", suffix=".json")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as fh:
                json.dump({str(k): v for k, v in (self._sample_map(project) or {}).items()}, fh)
            extra = {"mixer": True} if mixer else {}
            if not use_plugins:
                extra["plugins"] = False
            if stems:
                extra["stems"] = True
            if raw:
                extra["raw"] = True
            if track_list:
                extra["tracks"] = track_list
            command = engine_command(project["path"], out, samples_file, **extra)
            env = dict(os.environ)
            dirs = [d for d in (self.plugin_dirs() or []) if d]
            if dirs:
                env["DAWSCANNER_PLUGIN_DIRS"] = os.pathsep.join(dirs)
            # Plugins die eerder hingen of te traag waren: de engine slaat ze meteen over.
            env["DAWSCANNER_SLOW_PLUGINS"] = slow_plugins_path(self.db_path)
            proc = subprocess.Popen(
                command,
                env=env,
                cwd=HERE if not resources.is_frozen() else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            with self._lock:
                self._proc = proc
            timer = threading.Timer(JOB_TIMEOUT, proc.kill)
            timer.start()
            result: dict | None = None
            tail: list[str] = []
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except ValueError:
                        tail = (tail + [line])[-6:]
                        continue
                    if "progress" in data:
                        self._update(project_id, progress=int(data["progress"]), message=str(data.get("message", "")))
                    if "ok" in data:
                        result = data
                proc.wait()
            finally:
                timer.cancel()
                # Engine-uitvoer sluiten: anders ruimt Python de pijp pas op bij
                # het garbage collecten en meldt hij een ResourceWarning.
                if proc.stdout is not None:
                    proc.stdout.close()
        finally:
            try:
                os.remove(samples_file)
            except OSError:
                pass

        if self._stop:
            # Gestopt is niet mislukt: de balk hoort geen "1 render failed" met
            # een Retry-knop te tonen voor werk dat je zelf stopte.
            self._update(project_id, state="stopped", error="Stopped")
            return
        ready = (os.path.isdir(out) and bool(os.listdir(out))) if (stems or track_list) else os.path.isfile(out)
        if result and result.get("ok") and ready and track_list:
            self._update(project_id, state="done", progress=100,
                         message=f"{len(result.get('files') or [])} tracks written (raw)",
                         path=out, seconds=result.get("seconds"), files=result.get("files", []),
                         warnings=result.get("warnings", []), tracks_dir=True)
            return
        if result and result.get("ok") and ready:
            if stems:
                # Een map sporen is geen render om af te spelen: hij wordt niet
                # aan het project gekoppeld, alleen aan de wachtrij gemeld.
                self._update(
                    project_id, state="done", progress=100, message="Stems written",
                    path=out, seconds=result.get("seconds"), tracks=result.get("tracks"),
                    warnings=result.get("warnings", []), stems=True,
                )
                return
            try:
                with open(info_path(out), "w", encoding="utf-8") as handle:
                    json.dump({"plugins": result.get("plugins", []), "warnings": result.get("warnings", []),
                               "mixer": mixer, "with_plugins": use_plugins, "seconds": result.get("seconds"),
                               "engine": ENGINE_VERSION, "raw": raw},
                              handle, ensure_ascii=False)
            except OSError:
                pass
            self._on_done(project_id, out)
            self._update(
                project_id, state="done", progress=100, message="Rendered",
                path=out, duration=result.get("duration"), seconds=result.get("seconds"),
                warnings=result.get("warnings", []), plugins=result.get("plugins", []),
            )
            return
        if result and result.get("error"):
            error = result["error"]
            self._log_failure(project_id, project, error, str(result.get("trace") or ""))
        elif proc.returncode and proc.returncode < 0:
            error = "the render process was stopped (a plugin may have crashed or hung)"
        else:
            error = "the render process ended without a result" + (f": {tail[-1]}" if tail else "")
        self._update(project_id, state="failed", error=error)


    def _check(self, project_id: int) -> None:
        """Nakijken wat klaar is: stil, clipt, heel kort? Komt als ``checks`` bij de job.

        Een controle die zelf faalt mag de render niet laten mislukken.
        """
        with self._lock:
            job = dict(self._jobs.get(project_id) or {})
        if job.get("state") != "done" or not job.get("path"):
            return
        try:
            found = audio_check.check_output(job["path"])
        except Exception:  # noqa: BLE001 - nakijken is een extra, geen voorwaarde
            return
        self._update(project_id, checks=found)

    def _deliver(self, project_id: int) -> None:
        """Zet een kopie van wat klaar is in de map die je koos, met een leesbare naam.

        De render in de eigen map van DAWScanner blijft staan: de speler en het
        projectpaneel gebruiken die. Een bestaand bestand wordt nooit
        overschreven; dan krijgt de kopie " (2)" erachter.
        """
        try:
            dest = str(self.dest_dir() or "")
        except Exception:  # noqa: BLE001 - geen instelling is geen kopie
            dest = ""
        if not dest:
            return
        with self._lock:
            job = dict(self._jobs.get(project_id) or {})
            options = dict(self._options.get(project_id) or {})
        source = job.get("path") or ""
        if job.get("state") != "done" or not source or not os.path.exists(source):
            return
        warnings = list(job.get("warnings") or [])
        if not os.path.isdir(dest):
            self._update(project_id, warnings=warnings + [f"Not copied: the folder {dest} is not there (any more)"])
            return
        project = self._load_project(project_id) or {}
        name = f"{_safe_name(project_title(project))} - {delivery_label(options, project, job)}"
        try:
            if os.path.isdir(source):
                target = _unique_path(os.path.join(dest, name))
                shutil.copytree(source, target)
            else:
                target = _unique_path(os.path.join(dest, name), os.path.splitext(source)[1] or ".wav")
                shutil.copy2(source, target)
        except OSError as exc:
            self._update(project_id, warnings=warnings + [f"Not copied to {dest}: {exc}"])
            return
        self._update(project_id, delivered=target)

    def _render_tracks_fl(self, project_id: int, project: dict, tracks: list[int]) -> None:
        """Losse sporen met alle effecten: FL rendert per spoor een solo-kopie."""
        out = tracks_target(self.db_path, project, effects=True)
        _fresh_tracks_dir(out)
        self._update(project_id, state="running", progress=0, message="Starting FL Studio", started=time.time())
        try:
            result = track_render.render_with_fl(
                project["path"], out, tracks,
                progress=lambda value, message: self._update(project_id, progress=int(value), message=message),
                should_stop=lambda: self._stop,
            )
        except (daw_render.DawError, track_render.TrackError) as exc:
            self._update(project_id, state="failed", error=str(exc))
            return
        except OSError as exc:
            self._update(project_id, state="failed", error=f"FL Studio could not render: {exc}")
            return
        self._update(project_id, state="done", progress=100,
                     message=f"{len(result['files'])} tracks written in {result.get('app')}",
                     path=out, seconds=result.get("seconds"), files=result["files"], warnings=[],
                     tracks_dir=True, source="fl")

    def _render_mix_fl(self, project_id: int, project: dict, options: dict) -> None:
        """Instrumental of Acapella: de gekozen sporen samen, met effecten, via FL."""
        mix = options["mix"]
        if project.get("kind") != "flp":
            self._update(project_id, state="failed", error=f"{MIXES[mix]} is only available for FL Studio projects")
            return
        wanted = options.get("tracks")
        if wanted == "auto" or not wanted:
            # Een wachtrij: per project de zangsporen op naam herkennen.
            try:
                listed = track_render.list_tracks(project["path"])
            except Exception as exc:  # noqa: BLE001 - één project mag de wachtrij niet stoppen
                self._update(project_id, state="failed", error=f"the mixer could not be read: {exc}")
                return
            track_list = track_render.mix_tracks(listed, mix)
            if not track_list:
                self._update(project_id, state="failed", error=(
                    "no vocal track found by name — pick the vocal tracks yourself" if mix == "acapella"
                    else "no track left without vocals"))
                return
        else:
            track_list = [int(iid) for iid in wanted if str(iid).isdigit()]
        out = mix_target(self.db_path, project, mix)
        self._update(project_id, state="running", progress=0, message="Starting FL Studio", started=time.time())
        try:
            result = track_render.render_mix_with_fl(
                project["path"], out, track_list,
                progress=lambda value, message: self._update(project_id, progress=int(value), message=message),
                should_stop=lambda: self._stop,
            )
        except (daw_render.DawError, track_render.TrackError) as exc:
            self._update(project_id, state="failed", error=str(exc))
            return
        except OSError as exc:
            self._update(project_id, state="failed", error=f"FL Studio could not render: {exc}")
            return
        self._update(project_id, state="done", progress=100,
                     message=f"{MIXES[mix]} rendered in {result.get('app')} ({len(track_list)} tracks)",
                     path=out, seconds=result.get("seconds"), warnings=[], mix=mix, source="fl")

    def _render_daw(self, project_id: int, project: dict) -> None:
        """Volledige render: FL Studio zelf, met alle effecten en plugins."""
        if project.get("kind") != "flp":
            self._update(project_id, state="failed",
                         error="A full render goes through FL Studio; Logic Pro cannot render from the command line.")
            return
        out = render_target(self.db_path, project, daw=True)
        self._update(project_id, state="running", progress=0, message="Starting FL Studio", started=time.time())
        try:
            result = daw_render.render(
                project["path"], out,
                progress=lambda value, message: self._update(project_id, progress=int(value), message=message),
                should_stop=lambda: self._stop,
            )
        except daw_render.DawError as exc:
            self._update(project_id, state="failed", error=str(exc))
            return
        except OSError as exc:
            self._update(project_id, state="failed", error=f"FL Studio could not render: {exc}")
            return
        try:
            with open(info_path(out), "w", encoding="utf-8") as handle:
                json.dump({"source": "fl", "app": result.get("app"), "seconds": result.get("seconds"),
                           "plugins": [], "warnings": []}, handle, ensure_ascii=False)
        except OSError:
            pass
        self._on_done(project_id, out)
        self._update(project_id, state="done", progress=100, message=f"Rendered in {result.get('app')}",
                     path=out, seconds=result.get("seconds"), warnings=[], plugins=[], source="fl")


def effects_target(db_path: str, project: dict) -> str:
    """De render met alles erop (effecten, plugins, mixer) die de speler overal gebruikt."""
    return render_target(db_path, project, mixer=project.get("kind") == "logic", plugins=True)


def fresh_export(project: dict) -> str | None:
    """Een export die naast een FL-project staat en niet ouder is dan het project.

    Die klinkt precies zoals FL hem maakte, dus die gaat voor een eigen render.
    """
    preview = project.get("preview")
    if project.get("kind", "flp") != "flp" or not preview or not os.path.isfile(preview):
        return None
    try:
        exported = os.path.getmtime(preview)
    except OSError:
        return None
    return preview if exported >= float(project.get("mtime") or 0) - 60 else None


def project_title(project: dict) -> str:
    """De naam van een project zoals de gebruiker hem kent: titel, anders de bestandsnaam."""
    title = str(project.get("title") or "").strip()
    if title:
        return title
    name = str(project.get("name") or os.path.basename(str(project.get("path") or "")) or "Project")
    return os.path.splitext(name)[0]


def delivery_label(options: dict, project: dict, job: dict) -> str:
    """Wat er gerenderd is, kort, voor de naam van de kopie."""
    if options.get("mix") in MIXES:
        return MIXES[options["mix"]]
    if options.get("tracks"):
        return "tracks (with effects)" if options.get("effects") else "tracks (raw)"
    if job.get("stems") or options.get("stems"):
        return "stems"
    if options.get("daw"):
        return "with effects"
    if project.get("kind") == "logic":
        if options.get("mixer") is False:
            return "bare regions"
        return "with plugins" if options.get("plugins", True) else "without plugins"
    return "raw" if options.get("raw", True) else "render"


def _safe_name(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", str(text)).strip(" .-")
    return (cleaned or "Project")[:120]


def _unique_path(base: str, ext: str = "") -> str:
    """``base + ext``, of met " (2)", " (3)" … als er al iets met die naam staat."""
    if not os.path.exists(base + ext):
        return base + ext
    number = 2
    while os.path.exists(f"{base} ({number}){ext}"):
        number += 1
    return f"{base} ({number}){ext}"
