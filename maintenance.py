"""Onderhoud: de index naast de schijf leggen, met veilige reparaties.

De controle leest alleen: projectbestanden, renderkoppelingen, opgeloste
samplepaden, de exportmap, de ingestelde sample- en pluginmappen en de
prullenbak worden met de schijf vergeleken. Een reparatie raakt hoogstens de
index of de instellingen; geen enkel bestand van de gebruiker wordt verplaatst
of verwijderd. De enige schrijfacties zijn het aanmaken van de geconfigureerde
exportmap en het opruimen van lege prullenbakmanifesten.

Een map die niet bereikbaar is (een externe schijf die even weg is) telt niet
als een verdwenen project of een verlopen sample: anders zou één klik met een
losgekoppelde schijf de halve index wissen. Zulke mappen staan apart in het
rapport en hebben geen reparatie.
"""

import os
import time

import cleanup
import indexer


def _inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath([os.path.realpath(path),
                                   os.path.realpath(folder)]) == os.path.realpath(folder)
    except ValueError:  # verschillende schijven (Windows)
        return False


def _offline_root(path: str, roots) -> str:
    """De niet-bereikbare root waar dit pad onder valt, of ""."""
    for root in roots or []:
        if root and _inside(path, root):
            return root
    return ""


def _parent_available(path: str) -> bool:
    """Kan een ontbrekende map hier echt weg zijn, of is de schijf losgekoppeld?

    Alleen als de map erboven bestaat mag de app iets aanmaken of uit de
    instellingen halen. ``/Volumes/Schijf`` zelf is een mountpunt: dat maak je
    niet even aan, want dan verbergt een lege map de niet-aangesloten schijf.
    """
    parent = os.path.dirname(os.path.normpath(path))
    if not parent or not os.path.isdir(parent):
        return False
    normal = os.path.normpath(path)
    # A mount point itself is never created over: that would hide an unplugged
    # disk behind an empty folder. Cover the usual macOS and Linux layouts.
    for prefix, depth in (("/Volumes/", 1), ("/mnt/", 1), ("/media/", 2)):
        if normal.startswith(prefix):
            rest = normal[len(prefix):].strip("/")
            if rest and len(rest.split("/")) <= depth:
                return False
    return True


def _can_create(path: str) -> bool:
    """May the app create this exact folder, without touching anything else?"""
    parent = os.path.dirname(os.path.normpath(path))
    return _parent_available(path) and os.path.isdir(parent) and os.access(parent, os.W_OK)


ROOT_KINDS = (("roots", "projects"), ("sample_roots", "samples"),
              ("plugin_dirs", "plugins"))


def _configured_roots(settings: dict, project_rows=()) -> list[tuple[str, str]]:
    """Every folder that has to be reachable, with what lives there.

    Settings and the project rows together are the source of truth; keeping
    this in one place means a plugin folder cannot be forgotten by the check.
    """
    entries, seen = [], set()
    for key, kind in ROOT_KINDS:
        for path in settings.get(key) or []:
            if path and path not in seen:
                entries.append((path, kind))
                seen.add(path)
    for row in project_rows or ():
        path = str(row["root"] or "")
        if path and path not in seen:
            entries.append((path, "projects"))
            seen.add(path)
    return entries


def _offline_paths(settings: dict, project_rows=()) -> list[str]:
    return [path for path, _kind in _configured_roots(settings, project_rows)
            if not os.path.isdir(path)]


def _path_offline(path: str, offline) -> bool:
    """Is a missing path absent because its folder or disk is not here now?

    A project file directly in a reachable project folder is really gone when
    it disappears. A file whose own folder is gone may sit on a detached disk
    or in a removed subtree; the index must not be rewritten in that case.
    """
    if not path:
        return True
    if offline and _offline_root(path, offline):
        return True
    return not _parent_available(path)


def _project_exists(path: str, kind: str) -> bool:
    """A Logic project is a bundle directory; an FL project is one file."""
    if str(kind or "").lower() == "logic":
        return os.path.isdir(path) or os.path.isfile(path)
    return os.path.isfile(path)


def _render_offline(path: str, offline) -> bool:
    return _path_offline(path, offline)


def _render_path(project: dict, field: str) -> str:
    value = str(project.get(field) or "").strip()
    if not value:
        return ""
    if os.path.isabs(value):
        return value
    return os.path.join(str(project.get("dir") or ""), value)


def _render_problem(path: str) -> str:
    """Waarom een gekoppelde render niet bruikbaar is, of ""."""
    if not path:
        return ""
    if not os.path.exists(path):
        return "the file is gone"
    if os.path.isdir(path):
        return "it is a folder, not a file"
    if not os.path.isfile(path):
        return "it is not a file"
    try:
        size = os.path.getsize(path)
    except OSError:
        return "the file cannot be read"
    if size <= 0:
        return "the file is empty"
    if not os.access(path, os.R_OK):
        return "the file cannot be read"
    return ""


def _export_state(path: str) -> dict:
    if not path:
        return {"path": "", "state": "unset", "writable": False, "creatable": False}
    if not os.path.exists(path):
        return {"path": path, "state": "missing", "writable": False,
                "creatable": _can_create(path)}
    if not os.path.isdir(path):
        return {"path": path, "state": "not_a_folder", "writable": False,
                "creatable": False}
    writable = os.access(path, os.W_OK)
    return {"path": path, "state": "ok" if writable else "read_only",
            "writable": writable, "creatable": False}


def _trash_report(db_path: str) -> dict:
    batches = cleanup.list_trash(db_path)
    broken = []
    skipped = []
    empty = []
    for batch in batches:
        if not batch.get("count"):
            empty.append({"id": batch["id"], "created_at": batch.get("created_at")})
        for item in batch.get("items", []):
            if item.get("restored"):
                continue
            if not item.get("exists"):
                broken.append({"batch": batch["id"], "id": item.get("id"),
                               "name": item.get("name") or "",
                               "original": item.get("original") or ""})
        for entry in batch.get("skipped") or []:
            path = str(entry.get("path") or "")
            if path and not os.path.isfile(path):
                skipped.append({"batch": batch["id"], "name": entry.get("name") or "",
                                "path": path})
    root = cleanup.trash_root(db_path)
    orphans = []
    if os.path.isdir(root):
        for name in sorted(os.listdir(root)):
            folder = os.path.join(root, name)
            if not os.path.isdir(folder) or os.path.isfile(os.path.join(folder, "manifest.json")):
                continue
            try:
                entries = len(os.listdir(folder))
            except OSError:
                entries = 0
            orphans.append({"name": name, "path": folder, "entries": entries})
    totals = cleanup.trash_totals(batches)
    return {
        "root": root,
        "totals": totals,
        "broken": broken,
        "skipped": skipped,
        "empty": empty,
        "orphans": orphans,
        "issues": len(broken) + len(skipped) + len(empty),
    }


def check(conn, db_path: str, progress=None) -> dict:
    """Vergelijk de index met de schijf. Schrijft niets."""
    started = time.time()
    settings = indexer.get_settings(conn)
    project_rows = conn.execute(
        "SELECT id, path, root, dir, title, name, kind, mtime, preview, linked_render "
        "FROM projects ORDER BY title COLLATE NOCASE, id"
    ).fetchall()
    configured_roots = _configured_roots(settings, project_rows)
    offline = [path for path, _kind in configured_roots if not os.path.isdir(path)]
    offline_folders: dict[str, dict] = {}

    def remember_offline(path: str, kind: str, projects: int = 0) -> None:
        """Remember one unavailable folder, without listing its children twice."""
        if not path:
            return
        key = os.path.normpath(path)
        for existing, entry in list(offline_folders.items()):
            if key == existing or key.startswith(existing + os.sep):
                if projects:
                    entry["projects"] = max(entry["projects"], projects)
                rank = {"renders": 0, "samples": 1, "plugins": 2, "projects": 3}
                if rank.get(kind, 0) > rank.get(entry["kind"], 0):
                    entry["kind"] = kind
                return
        for existing in list(offline_folders):
            if existing.startswith(key + os.sep):
                offline_folders.pop(existing)
        offline_folders[key] = {"path": path, "kind": kind, "projects": projects}

    for path, kind in configured_roots:
        if not os.path.isdir(path):
            remember_offline(path, kind)
    sample_rows = conn.execute(
        "SELECT sp.id AS path_id, sp.path AS path, COUNT(DISTINCT s.project_id) AS projects, "
        "       MIN(n.raw) AS raw "
        "FROM sample_paths sp JOIN samples s ON s.path_id = sp.id "
        "JOIN sample_names n ON n.id = s.name_id "
        "GROUP BY sp.id, sp.path ORDER BY sp.path COLLATE NOCASE"
    ).fetchall()
    total = len(project_rows) + len(sample_rows)
    done = 0
    phase = "projects"

    def tick(next_phase=None):
        nonlocal done, phase
        if next_phase:
            phase = next_phase
        done += 1
        if progress and (done == 1 or done % 25 == 0 or done >= total):
            progress(done, total, phase)

    missing_projects = []
    broken_renders = []
    offline_projects = 0
    offline_renders = 0
    for row in project_rows:
        root = str(row["root"] or "")
        if root and not os.path.isdir(root):
            offline_projects += 1
            remember_offline(root, "projects")
            tick()
            continue
        if not _project_exists(row["path"], row["kind"]):
            if _path_offline(row["path"], offline):
                offline_projects += 1
                remember_offline(os.path.dirname(os.path.normpath(row["path"])),
                                 "projects", 1)
                tick()
                continue
            missing_projects.append({
                "id": row["id"],
                "title": row["title"] or row["name"] or os.path.basename(row["path"]),
                "name": row["name"] or "",
                "path": row["path"],
                "root": root,
                "kind": row["kind"] or "flp",
                "mtime": row["mtime"],
            })
            tick()
            continue
        for field in ("linked_render", "preview"):
            path = _render_path(dict(row), field)
            if not path:
                continue
            problem = _render_problem(path)
            if not problem:
                continue
            if _render_offline(path, offline):
                offline_renders += 1
                remember_offline(os.path.dirname(os.path.normpath(path)), "renders")
                continue
            broken_renders.append({
                "project_id": row["id"],
                "title": row["title"] or row["name"] or os.path.basename(row["path"]),
                "project_path": row["path"],
                "field": field,
                "path": path,
                "reason": problem,
            })
        tick()

    stale_samples = []
    offline_samples = 0
    for row in sample_rows:
        path = str(row["path"] or "")
        if path and os.path.isfile(path):
            tick("samples")
            continue
        if path and _path_offline(path, offline):
            offline_samples += 1
            remember_offline(os.path.dirname(os.path.normpath(path)), "samples")
            tick("samples")
            continue
        stale_samples.append({
            "path_id": row["path_id"],
            "path": path,
            "name": row["raw"] or "",
            "projects": int(row["projects"] or 0),
        })
        tick("samples")

    settings_paths = []
    for key, label in (("sample_roots", "Sample folder"), ("plugin_dirs", "Plugin folder")):
        for path in settings.get(key) or []:
            if os.path.isdir(path):
                continue
            if _parent_available(path):
                settings_paths.append({"key": key, "label": label, "path": path})
    offline_roots = []
    for entry in sorted(offline_folders.values(), key=lambda item: item["path"].lower()):
        path, kind = entry["path"], entry["kind"]
        if os.path.isdir(path):
            continue
        if kind in ("samples", "plugins") and _parent_available(path):
            continue  # staat al bij de instellingen en is daar weg te halen
        offline_roots.append({
            "path": path,
            "kind": kind,
            "projects": entry["projects"] or sum(
                1 for row in project_rows if row["root"] == path),
        })

    export = _export_state(str(settings.get("export_dir") or ""))
    trash = _trash_report(db_path)
    counts = {
        "projects": len(missing_projects),
        "renders": len(broken_renders),
        "samples": len(stale_samples),
        "settings": len(settings_paths),
        "export": 0 if export["state"] in ("ok", "unset") else 1,
        "trash": trash["issues"],
        "offline_projects": offline_projects,
        "offline_renders": offline_renders,
        "offline_samples": offline_samples,
    }
    counts["total"] = sum(counts[key] for key in
                          ("projects", "renders", "samples", "settings", "export", "trash"))
    if progress:
        progress(max(done, total), total, "done")
    return {
        "checked_at": time.time(),
        "duration": round(time.time() - started, 2),
        "indexed_projects": len(project_rows),
        "counts": counts,
        "projects": missing_projects,
        "renders": broken_renders,
        "sample_paths": stale_samples,
        "settings_paths": settings_paths,
        "offline_roots": offline_roots,
        "export": export,
        "trash": trash,
    }


def _int_ids(values) -> list[int]:
    if not isinstance(values, (list, tuple, set)):
        return []
    return [int(value) for value in values if str(value).isdigit()]


def _forget_orphan_samples(conn) -> None:
    conn.execute("DELETE FROM sample_names WHERE id NOT IN (SELECT name_id FROM samples)")
    conn.execute(
        "DELETE FROM sample_paths WHERE id NOT IN "
        "(SELECT path_id FROM samples WHERE path_id IS NOT NULL)"
    )


def forget_projects(conn, payload: dict) -> dict:
    """Haal rijen van verdwenen projecten uit de index; de schijf blijft ongemoeid."""
    removed = skipped = 0
    removed_ids = []
    offline = _offline_paths(indexer.get_settings(conn))
    with conn:
        for project_id in _int_ids(payload.get("ids")):
            row = conn.execute("SELECT path, root, kind FROM projects WHERE id = ?",
                               (project_id,)).fetchone()
            if row is None:
                continue
            # Alleen als het bestand echt weg is én de projectmap bereikbaar is.
            if (_project_exists(row["path"], row["kind"])
                    or not os.path.isdir(row["root"] or "")
                    or _path_offline(row["path"], offline)):
                skipped += 1
                continue
            # De opruimanalyse heeft geen foreign key naar projects; zonder deze
            # regel blijft de pagina oude clips van dit project aanbieden.
            conn.execute("DELETE FROM cleanup_items WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            removed += 1
            removed_ids.append(project_id)
        if removed:
            _forget_orphan_samples(conn)
    return {"action": "forget_projects", "removed": removed, "skipped": skipped,
            "project_ids": removed_ids}


def unlink_renders(conn, payload: dict) -> dict:
    """Verbreek kapotte renderkoppelingen; het project en de bestanden blijven."""
    unlinked = 0
    fields = 0
    offline = _offline_paths(indexer.get_settings(conn))

    def broken(project: dict, field: str) -> bool:
        path = _render_path(project, field)
        return bool(project.get(field)) and bool(_render_problem(path)) \
            and not _render_offline(path, offline)

    with conn:
        for project_id in _int_ids(payload.get("ids")):
            row = conn.execute(
                "SELECT id, dir, root, preview, linked_render FROM projects WHERE id = ?",
                (project_id,)).fetchone()
            if row is None or not os.path.isdir(row["root"] or ""):
                continue
            project = dict(row)
            clear_preview = broken(project, "preview")
            clear_linked = broken(project, "linked_render")
            if not clear_preview and not clear_linked:
                continue
            if clear_preview:
                conn.execute(
                    "UPDATE projects SET preview = NULL, preview_mtime = NULL WHERE id = ?",
                    (project_id,))
                fields += 1
            if clear_linked:
                conn.execute("UPDATE projects SET linked_render = NULL WHERE id = ?",
                             (project_id,))
                fields += 1
            unlinked += 1
    return {"action": "unlink_renders", "unlinked": unlinked, "fields": fields}


def mark_sample_paths_missing(conn, payload: dict) -> dict:
    """Zet samples waarvan het opgeloste bestand weg is op ``missing``.

    De samplebestanden zelf worden niet aangeraakt; de bestaande
    "Fix samples"-route kan ze daarna opnieuw koppelen.
    """
    settings = indexer.get_settings(conn)
    offline = _offline_paths(settings)
    marked_samples = 0
    project_ids: set[int] = set()
    paths = 0
    with conn:
        for path_id in _int_ids(payload.get("path_ids")):
            row = conn.execute("SELECT path FROM sample_paths WHERE id = ?",
                               (path_id,)).fetchone()
            if row is None or os.path.isfile(row["path"]):
                continue
            if _path_offline(row["path"], offline):
                continue
            project_ids.update(
                item[0] for item in conn.execute(
                    "SELECT project_id FROM samples WHERE path_id = ?", (path_id,)))
            cursor = conn.execute(
                "UPDATE samples SET status = 'missing', path_id = NULL WHERE path_id = ?",
                (path_id,))
            marked_samples += cursor.rowcount or 0
            conn.execute("DELETE FROM sample_paths WHERE id = ?", (path_id,))
            paths += 1
        for project_id in project_ids:
            conn.execute(
                "UPDATE projects SET samples_missing = ("
                "SELECT COUNT(*) FROM samples WHERE project_id = ? AND status = 'missing'"
                ") WHERE id = ?", (project_id, project_id))
        if paths:
            _forget_orphan_samples(conn)
    return {"action": "mark_sample_paths_missing", "paths": paths,
            "samples": marked_samples, "projects": len(project_ids)}


def remove_setting_paths(conn, payload: dict) -> dict:
    """Haal een niet-bereikbare sample- of pluginmap uit de instellingen."""
    key = str(payload.get("key") or "")
    if key not in ("sample_roots", "plugin_dirs"):
        raise ValueError("that setting cannot be repaired here")
    settings = indexer.get_settings(conn)
    wanted = {str(path).strip() for path in payload.get("paths") or [] if str(path).strip()}
    keep, removed = [], []
    for path in settings.get(key) or []:
        if path in wanted and not os.path.isdir(path) and _parent_available(path):
            removed.append(path)
        else:
            keep.append(path)
    if removed:
        indexer.save_settings(conn, {key: keep})
    return {"action": "remove_setting_paths", "removed": len(removed),
            "paths": removed}


def create_export_dir(conn) -> dict:
    """Maak de geconfigureerde exportmap aan; niets anders wordt aangeraakt."""
    path = str(indexer.get_settings(conn).get("export_dir") or "")
    if not path:
        raise ValueError("choose an export folder first")
    if os.path.isdir(path):
        return {"action": "create_export_dir", "path": path, "created": False}
    if os.path.exists(path):
        raise ValueError("the export path is not a folder")
    if not _can_create(path):
        raise ValueError("the folder above the export folder is not reachable or writable")
    os.makedirs(path, exist_ok=True)
    return {"action": "create_export_dir", "path": path, "created": True}


def repair(conn, db_path: str, action: str, payload: dict) -> dict:
    """Voer één veilige reparatie uit. Onbekende acties worden geweigerd."""
    if action == "forget_projects":
        return forget_projects(conn, payload)
    if action == "unlink_renders":
        return unlink_renders(conn, payload)
    if action == "mark_sample_paths_missing":
        return mark_sample_paths_missing(conn, payload)
    if action == "remove_setting_paths":
        return remove_setting_paths(conn, payload)
    if action == "create_export_dir":
        return create_export_dir(conn)
    if action == "clean_trash":
        return {"action": "clean_trash", **cleanup.prune_broken(db_path)}
    raise ValueError("unknown maintenance action")