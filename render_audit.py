"""Render-audit: haal elk project uit de index door de engine en verzamel de fouten.

Twee rondes:

* ``parse``  — lees elk project in (pyflp + importer). Snel; vangt fouten als
  ``StringError`` en kapotte events.
* ``render`` — render elk project zoals de app dat doet, in een eigen proces
  met een tijdslimiet. Langzaam, dus hervatbaar: wat al gedaan is, slaat hij over.

De uitkomst komt in ``.logs/render-audit/``: ``results.jsonl`` (één regel per
project en ronde) en ``report.md`` (fouten gegroepeerd per soort en plek in de
code, met voorbeeldprojecten). Er wordt niets aan je projecten veranderd; de
renders gaan naar een tijdelijke map die daarna weg is.

    python3 render_audit.py                 # beide rondes, alle projecten
    python3 render_audit.py --phase parse   # alleen inlezen
    python3 render_audit.py --limit 50      # proefrit
    python3 render_audit.py --report        # alleen het rapport opnieuw maken
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import select
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, ".logs", "render-audit")


# ----------------------------------------------------------------- projecten
def load_projects(db_path: str, kinds: tuple[str, ...]) -> list[dict]:
    sys.path.insert(0, HERE)
    import indexer

    marks = ",".join("?" for _ in kinds)
    with indexer.session(db_path) as conn:
        rows = conn.execute(
            f"SELECT p.id, p.path, p.kind, p.mtime, p.name FROM projects p "
            f"WHERE p.kind IN ({marks}) AND NOT {indexer.AUTOSAVE_SQL} "
            f"ORDER BY p.mtime DESC",
            kinds,
        ).fetchall()
    # Dezelfde inhoud op twee plekken telt één keer (zoals in de lijst).
    seen, projects = set(), []
    with indexer.session(db_path) as conn:
        keys = {row[0]: row[1] for row in conn.execute(
            f"SELECT p.id, {indexer.DEDUPE_KEY} FROM projects p")}
    for row in rows:
        key = keys.get(row["id"], row["path"])
        if key in seen:
            continue
        seen.add(key)
        projects.append(dict(row))
    return projects


def sample_map(db_path: str, project: dict, caches: dict) -> dict:
    """Dezelfde samplekaart die de app aan de engine geeft."""
    try:
        import indexer
        import player

        with indexer.session(db_path) as conn:
            if project["kind"] == "logic":
                return {os.path.basename(path).casefold(): path for path in
                        player.logic_file_map(conn, project, caches.setdefault("logic", player.LogicCache())).values()}
            return dict(caches.setdefault("paths", player.SamplePaths()).get(
                conn, project, caches.setdefault("songs", player.SongCache())))
    except Exception:  # noqa: BLE001 - zonder kaart zoekt de engine zelf
        return {}


# ----------------------------------------------------------------- foutplek
FRAME = re.compile(r'File "([^"]+)", line (\d+), in (\S+)')


def location(trace: str) -> str:
    """De diepste regel in onze code of in pyflp: daar ging het mis."""
    frames = FRAME.findall(trace or "")
    if not frames:
        return "?"
    def short(path: str) -> str:
        path = path.replace("\\", "/")
        for marker in ("/engine/", "/pyflp/", "/construct/", "/pedalboard/"):
            if marker in path:
                return marker.strip("/") + "/" + path.split(marker, 1)[1]
        return os.path.basename(path)
    ours = [f for f in frames if "/engine/" in f[0].replace("\\", "/") or "/pyflp/" in f[0].replace("\\", "/")]
    file, line, func = (ours or frames)[-1]
    deepest = frames[-1]
    where = f"{short(file)}:{line} ({func})"
    if deepest != (file, line, func):
        where += f" → {short(deepest[0])}:{deepest[1]}"
    return where


def normalise(message: str) -> str:
    """Getallen en namen weg, zodat dezelfde fout uit twee projecten één groep is."""
    message = re.sub(r"b'[^']*'|b\"[^\"]*\"", "b'…'", message)
    message = re.sub(r"'[^']{12,}'", "'…'", message)
    return re.sub(r"\d+", "N", message)[:160]


# ----------------------------------------------------------------- ronde 1: inlezen
def parse_worker(list_file: str) -> None:
    """Draait in een eigen proces; meldt per project start en uitslag."""
    sys.path.insert(0, HERE)
    with open(list_file, encoding="utf-8") as handle:
        paths = json.load(handle)
    from engine.importer import load_song

    for path in paths:
        print(json.dumps({"start": path}), flush=True)
        started = time.perf_counter()
        result = {"path": path, "phase": "parse"}
        try:
            if path.rstrip("/\\").lower().endswith(".logicx"):
                from engine import logic_render  # noqa: F401 - alleen kijken of het laadt
                result.update(ok=True, note="logic: parse via render")
            else:
                song = load_song(path)
                missing = sum(1 for c in song.channels if getattr(c, "sample_path", None)
                              and not os.path.isfile(c.sample_path))
                result.update(ok=True, channels=len(song.channels), clips=len(song.clips),
                              patterns=len(song.patterns), inserts=len(song.inserts),
                              vst=sorted({e.name for i in song.inserts for e in i.effects if e.is_vst})[:30],
                              samples_missing=missing,
                              warnings=[w.text for w in song.warnings][:10])
        except Exception as exc:  # noqa: BLE001
            result.update(ok=False, error=f"{type(exc).__name__}: {exc}"[:500],
                          trace=traceback.format_exc()[-6000:])
        result["seconds"] = round(time.perf_counter() - started, 2)
        print(json.dumps(result, ensure_ascii=False, default=str), flush=True)


def run_parse(projects: list[dict], timeout: float, write) -> None:
    todo = [p["path"] for p in projects]
    meta = {p["path"]: p for p in projects}
    while todo:
        handle, list_file = tempfile.mkstemp(suffix=".json")
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(todo, fh)
        proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--worker", list_file],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                encoding="utf-8", errors="replace", cwd=HERE)
        current, deadline = None, time.time() + timeout
        try:
            while True:
                ready, _, _ = select.select([proc.stdout], [], [], 1.0)
                if ready:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    try:
                        data = json.loads(line)
                    except ValueError:
                        continue
                    if "start" in data:
                        current, deadline = data["start"], time.time() + timeout
                        continue
                    write({**data, **_meta(meta.get(data["path"]))})
                    todo.remove(data["path"])
                    current = None
                elif current and time.time() > deadline:
                    proc.kill()
                    write({"path": current, "phase": "parse", "ok": False,
                           "error": f"Timeout: reading took more than {int(timeout)} s", "trace": "",
                           **_meta(meta.get(current))})
                    todo.remove(current)
                    current = None
                    break
            proc.wait(timeout=5)
            if current and current in todo:  # het proces viel om midden in dit project
                write({"path": current, "phase": "parse", "ok": False,
                       "error": f"Crash: the parser process died (exit {proc.returncode})", "trace": "",
                       **_meta(meta.get(current))})
                todo.remove(current)
        finally:
            if proc.poll() is None:
                proc.kill()
            os.remove(list_file)


# ----------------------------------------------------------------- ronde 2: renderen
def run_render(projects: list[dict], db_path: str, timeout: float, plugins: bool, write) -> None:
    import render_jobs

    caches: dict = {}
    temp = tempfile.mkdtemp(prefix="dawscanner-audit-")
    total = len(projects)
    for number, project in enumerate(projects, 1):
        out = os.path.join(temp, "render.wav")
        handle, samples_file = tempfile.mkstemp(suffix=".json", dir=temp)
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump({str(k): v for k, v in sample_map(db_path, project, caches).items()}, fh)
        command = render_jobs.engine_command(project["path"], out, samples_file,
                                             mixer=project["kind"] == "logic", plugins=plugins)
        started = time.perf_counter()
        result = {"path": project["path"], "phase": "render", "plugins": plugins, **_meta(project)}
        print(f"[{number}/{total}] {project['name']}", flush=True)
        try:
            done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=timeout, cwd=HERE)
            last = None
            for line in done.stdout.splitlines():
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if "ok" in data:
                    last = data
            if last and last.get("ok"):
                result.update(ok=True, warnings=last.get("warnings", [])[:10],
                              duration=last.get("duration"))
            elif last:
                result.update(ok=False, error=str(last.get("error"))[:500], trace=str(last.get("trace") or "")[-6000:])
            elif done.returncode < 0:
                result.update(ok=False, error=f"Crash: the render process was killed (signal {-done.returncode})",
                              trace=done.stderr[-3000:])
            else:
                result.update(ok=False, error=f"Crash: no result (exit {done.returncode})",
                              trace=(done.stderr or done.stdout)[-3000:])
        except subprocess.TimeoutExpired as exc:
            # Waar de render bleef hangen: het laatste voortgangsbericht.
            stage = ""
            partial = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            for line in partial.splitlines():
                try:
                    stage = json.loads(line).get("message") or stage
                except (ValueError, AttributeError):
                    continue
            result.update(ok=False, error=f"Timeout: rendering took more than {int(timeout)} s"
                          + (f" (last step: {stage})" if stage else ""), trace="")
        result["seconds"] = round(time.perf_counter() - started, 2)
        write(result)
        for name in os.listdir(temp):
            try:
                os.remove(os.path.join(temp, name))
            except OSError:
                pass
    try:
        os.rmdir(temp)
    except OSError:
        pass


def _meta(project: dict | None) -> dict:
    if not project:
        return {}
    return {"id": project["id"], "name": project["name"], "kind": project["kind"], "mtime": project["mtime"]}


# ----------------------------------------------------------------- rapport
def read_results(path: str) -> dict:
    """Laatste uitslag per (ronde, project)."""
    latest: dict = {}
    if not os.path.isfile(path):
        return latest
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                data = json.loads(line)
            except ValueError:
                continue
            latest[(data.get("phase"), data.get("path"))] = data
    return latest


def write_report(results: dict, path: str) -> str:
    lines = ["# Render-audit", "", f"Gemaakt: {time.strftime('%Y-%m-%d %H:%M')}", ""]
    for phase, title in (("parse", "Ronde 1 — inlezen"), ("render", "Ronde 2 — renderen")):
        items = [r for (p, _), r in results.items() if p == phase]
        if not items:
            continue
        ok = sum(1 for r in items if r.get("ok"))
        lines += [f"## {title}", "", f"**{ok} van {len(items)} gelukt** ({100 * ok / len(items):.0f}%).", ""]
        groups = collections.defaultdict(list)
        for r in items:
            if r.get("ok"):
                continue
            kind = (r.get("error") or "?").split(":", 1)[0]
            groups[(kind, location(r.get("trace", "")), normalise(r.get("error") or ""))].append(r)
        if groups:
            lines += ["| Aantal | Fout | Plek in de code |", "|---:|---|---|"]
            for (kind, where, message), rows in sorted(groups.items(), key=lambda g: -len(g[1])):
                lines.append(f"| {len(rows)} | `{message.replace('|', '/')}` | `{where}` |")
            lines.append("")
            for (kind, where, message), rows in sorted(groups.items(), key=lambda g: -len(g[1])):
                lines += [f"### {kind} — {len(rows)}×", "", f"`{where}`", "", "Voorbeelden:"]
                for r in rows[:8]:
                    lines.append(f"- {r.get('name') or os.path.basename(r['path'])} — `{(r.get('error') or '')[:140]}`")
                example = next((r.get("trace") for r in rows if r.get("trace")), "")
                if example:
                    lines += ["", "```", example.strip()[-2500:], "```"]
                lines.append("")
        if phase == "render":
            slow = sorted((r for r in items if r.get("ok")), key=lambda r: -(r.get("seconds") or 0))[:10]
            if slow:
                lines += ["### Traagste renders", ""]
                lines += [f"- {r.get('name')} — {r.get('seconds')} s" for r in slow]
                lines.append("")
            warnings = collections.Counter(normalise(w) for r in items for w in (r.get("warnings") or []))
            if warnings:
                lines += ["### Meest voorkomende waarschuwingen", ""]
                lines += [f"- {n}× {w}" for w, n in warnings.most_common(15)]
                lines.append("")
    text = "\n".join(lines) + "\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return text


# ----------------------------------------------------------------- start
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--db", default="", help="pad naar de index (standaard die van de app)")
    parser.add_argument("--phase", choices=("parse", "render", "all"), default="all")
    parser.add_argument("--kind", choices=("flp", "logic", "all"), default="all")
    parser.add_argument("--limit", type=int, default=0, help="alleen de eerste N projecten (nieuwste eerst)")
    parser.add_argument("--timeout", type=float, default=240, help="seconden per render")
    parser.add_argument("--no-plugins", action="store_true", help="renderen zonder de plugins van deze computer")
    parser.add_argument("--fresh", action="store_true", help="opnieuw beginnen in plaats van hervatten")
    parser.add_argument("--retry-failed", action="store_true", help="wat de vorige keer mislukte opnieuw proberen")
    parser.add_argument("--report", action="store_true", help="alleen het rapport opnieuw maken")
    parser.add_argument("--worker", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker:
        parse_worker(args.worker)
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)
    results_path = os.path.join(OUT_DIR, "results.jsonl")
    report_path = os.path.join(OUT_DIR, "report.md")
    if args.report:
        write_report(read_results(results_path), report_path)
        print(f"Rapport: {report_path}")
        return 0
    if args.fresh and os.path.exists(results_path):
        os.remove(results_path)

    sys.path.insert(0, HERE)
    import indexer

    db_path = args.db or indexer.default_db_path()
    if not os.path.isfile(db_path):
        print(f"Geen index gevonden op {db_path}. Open DAWScanner eerst en laat hem scannen.", file=sys.stderr)
        return 2
    kinds = ("flp", "logic") if args.kind == "all" else (args.kind,)
    projects = [p for p in load_projects(db_path, kinds) if os.path.exists(p["path"])]
    if args.limit:
        projects = projects[:args.limit]
    done = read_results(results_path)

    def write(result: dict) -> None:
        with open(results_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(result, ensure_ascii=False, default=str) + "\n")

    def pending(phase: str) -> list[dict]:
        # Hervatten: een project dat sinds de vorige keer niet veranderde, staat er al.
        def again(project: dict) -> bool:
            previous = done.get((phase, project["path"]))
            if not previous or previous.get("mtime") != project["mtime"]:
                return True
            return args.retry_failed and not previous.get("ok")
        return [p for p in projects if again(p)]

    print(f"{len(projects)} projecten in de index ({db_path}).")
    if args.phase in ("parse", "all"):
        todo = pending("parse")
        print(f"Ronde 1 — inlezen: {len(todo)} te doen.", flush=True)
        run_parse(todo, 60, write)
        write_report(read_results(results_path), report_path)
    if args.phase in ("render", "all"):
        parsed = read_results(results_path)
        # Wat al bij het inlezen stukgaat, faalt bij renderen op dezelfde plek.
        todo = [p for p in pending("render")
                if (parsed.get(("parse", p["path"])) or {}).get("ok", True)]
        print(f"Ronde 2 — renderen: {len(todo)} te doen (max {int(args.timeout)} s per project).", flush=True)
        try:
            run_render(todo, db_path, args.timeout, not args.no_plugins, write)
        except KeyboardInterrupt:
            print("\nGestopt. Start opnieuw om verder te gaan waar je was.")
        write_report(read_results(results_path), report_path)
    print(f"Klaar. Rapport: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
