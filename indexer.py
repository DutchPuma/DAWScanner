"""SQLite index, incremental scanner and query helpers for the FLP scanner."""

from __future__ import annotations

import calendar
import datetime
import functools
import hashlib
import json
import os
import re
import sqlite3
import stat as stat_module
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager

import audio_meta
import logic_parse
from flp_parse import parse_flp

PROJECT_EXT = ".flp"
LOGIC_EXT = ".logic"
LOGIC_BUNDLE_EXT = ".logicx"
SKIP_DIR_NAMES = {
    "node_modules",
    "__pycache__",
    "System Volume Information",
    "$RECYCLE.BIN",
}
SKIP_DIR_SUFFIXES = (
    ".app",
    ".framework",
    ".bundle",
    ".plugin",
    ".component",
    ".xcodeproj",
    ".xcassets",
    ".lproj",
    ".kext",
    ".appex",
    ".photoslibrary",
)
OS_VOLUME_DIRS = {
    "Applications", "Library", "System", "usr", "bin", "sbin", "etc",
    "private", "cores", "dev", "Volumes", "Network", "opt", "var", "tmp",
}
AUDIO_EXTS = {
    ".wav", ".wave", ".mp3", ".ogg", ".oga", ".flac", ".aiff", ".aif",
    ".m4a", ".aac", ".opus", ".wma", ".mp4",
}
# FL Studio bewaart samplepaden met een token ervoor. Alleen de factory-token
# wijst naar samples die niet op deze schijf staan; de gebruikersmap-token
# ("%FLStudioUserData%/Projects/…") wijst gewoon naar een echt bestand.
FACTORY_TOKENS = ("%flstudiofactorydata%",)
USER_DATA_TOKENS = ("%flstudiouserdata%", "%flstudiodata%")
# De audioscanner meet alleen de formaten waarvan de lengte betrouwbaar uit de
# kop te halen is.
AUDIO_SCAN_EXTS = {".mp3", ".wav"}
PAGE_SIZE = 50

DEFAULT_LABELS = (
    ("Done", "#3dd6a3"),
    ("Good", "#76a7ff"),
    ("Potential", "#ff9f1c"),
    ("Not good", "#ff6470"),
    ("Own beat good", "#a78bfa"),
    ("Own beat bad", "#e879b9"),
    # Voor bestanden die corrupt zijn of waar niets in staat en die je later
    # nog wilt bekijken.
    ("Revisit", "#9aa8bd"),
    ("FIREEE", "#ffce3d"),
)
# Een index van vóór de laatste aanvulling heeft deze eerste locaties al.
LEGACY_DEFAULT_LABELS = 4
# Mappen die automatisch naast een project ontstaan. Een project in
# ".../Mijn nummer/Backup" hoort bij ".../Mijn nummer".
BACKUP_DIR_PATTERN = re.compile(r"^(backups?|autosaves?)(\s*\(?\d+\)?)?$", re.IGNORECASE)
# Na deze signalen vraagt de app opnieuw om een beoordeling.
REASSESS_OPENS = 10
REASSESS_MONTHS = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS labels (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    color TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    created_at REAL
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL DEFAULT 'flp',
    root TEXT NOT NULL,
    name TEXT NOT NULL,
    dir TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    title TEXT,
    author TEXT,
    genre TEXT,
    comments TEXT,
    url TEXT,
    version TEXT,
    tempo REAL,
    ppq INTEGER,
    channels INTEGER,
    category TEXT,
    preview TEXT,
    preview_mtime REAL,
    linked_render TEXT,
    hash TEXT,
    favorite INTEGER NOT NULL DEFAULT 0,
    label_id INTEGER REFERENCES labels(id) ON DELETE SET NULL,
    labeled_at REAL,
    opens INTEGER NOT NULL DEFAULT 0,
    assessed_opens INTEGER NOT NULL DEFAULT 0,
    last_opened REAL,
    samples_total INTEGER NOT NULL DEFAULT 0,
    samples_missing INTEGER NOT NULL DEFAULT 0,
    scanned_at REAL,
    scan_seen INTEGER,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_projects_root ON projects(root);
CREATE INDEX IF NOT EXISTS idx_projects_category ON projects(category);
CREATE INDEX IF NOT EXISTS idx_projects_tempo ON projects(tempo);
CREATE INDEX IF NOT EXISTS idx_projects_hash ON projects(hash);
CREATE INDEX IF NOT EXISTS idx_projects_favorite ON projects(favorite);
CREATE INDEX IF NOT EXISTS idx_projects_mtime ON projects(mtime);

CREATE TABLE IF NOT EXISTS plugins (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY (project_id, name)
);
CREATE INDEX IF NOT EXISTS idx_plugins_name ON plugins(name);

-- Samplenamen en opgeloste paden staan één keer in hun eigen tabel; een
-- project verwijst ernaar. Zo blijven er korte rijen over in plaats van
-- honderdduizenden keren dezelfde lange paden.
CREATE TABLE IF NOT EXISTS sample_names (
    id INTEGER PRIMARY KEY,
    raw TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS sample_paths (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS samples (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name_id INTEGER NOT NULL REFERENCES sample_names(id),
    status TEXT NOT NULL,
    path_id INTEGER REFERENCES sample_paths(id),
    PRIMARY KEY (project_id, name_id)
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS folders (
    path TEXT PRIMARY KEY,
    root TEXT NOT NULL,
    size INTEGER NOT NULL DEFAULT 0,
    files INTEGER NOT NULL DEFAULT 0,
    audio_size INTEGER NOT NULL DEFAULT 0,
    audio_files INTEGER NOT NULL DEFAULT 0,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS idx_folders_root ON folders(root);

-- Mappen waarvan de naam met een vraagteken begint zijn zoekopdrachten:
-- "?kick" betekent: zoek alle geïndexeerde sounds met "kick" in de naam.
CREATE TABLE IF NOT EXISTS sound_queries (
    term TEXT PRIMARY KEY COLLATE NOCASE,
    dir TEXT NOT NULL,
    seen_at REAL
);

CREATE TABLE IF NOT EXISTS audio_files (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    root TEXT NOT NULL,
    dir TEXT NOT NULL,
    name TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    duration REAL,
    format TEXT,
    scanned_at REAL
);
CREATE INDEX IF NOT EXISTS idx_audio_files_duration ON audio_files(duration);
CREATE INDEX IF NOT EXISTS idx_audio_files_root ON audio_files(root);
CREATE INDEX IF NOT EXISTS idx_audio_files_mtime ON audio_files(mtime);

-- Modus X: the last analysis of unused audio clips. Stored here so the list
-- survives a restart of the app; a new analysis replaces it row by row.
CREATE TABLE IF NOT EXISTS cleanup_items (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL,
    project TEXT NOT NULL,
    project_dir TEXT NOT NULL,
    channel INTEGER,
    channel_name TEXT,
    path TEXT NOT NULL,
    name TEXT NOT NULL,
    ext TEXT,
    size INTEGER NOT NULL DEFAULT 0,
    mtime REAL,
    duration REAL
);
CREATE INDEX IF NOT EXISTS idx_cleanup_items_size ON cleanup_items(size);
CREATE INDEX IF NOT EXISTS idx_cleanup_items_path ON cleanup_items(path);

-- Lijsten: zelf samengestelde selecties ("kort houden", "nog bouncen").
-- Anders dan een label is een project in meerdere lijsten tegelijk te zetten
-- en verandert er niets aan het project zelf.
CREATE TABLE IF NOT EXISTS lists (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS list_items (
    list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    added_at REAL NOT NULL,
    PRIMARY KEY (list_id, project_id)
);
CREATE INDEX IF NOT EXISTS idx_list_items_project ON list_items(project_id);

-- Contactkaarten: de mensen aan wie je een project stuurt. Ze staan in de
-- index en niet in een browser, zodat ze met een back-up meegaan en op elke
-- machine die dezelfde index opent hetzelfde zijn. De .vcf-export maakt er
-- een kaart van die je telefoon in zijn adresboek zet.
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT,
    email TEXT,
    phone TEXT,
    org TEXT,
    note TEXT,
    created_at REAL,
    updated_at REAL
);
"""

# Een handmatig gekoppelde render gaat vóór de render die de scan naast het
# project vond; zo kun je een project van een render voorzien dat er geen heeft.
PREVIEW_SQL = "COALESCE(p.linked_render, p.preview)"

# De sleutel waarop de lijst één exemplaar per inhoud toont en waarop alle
# totalen tellen: het SHA-256 van het bestand, of een eigen sleutel voor een
# project zonder hash. ``_ensure_dedupe_key`` zet hiervoor een echte kolom met
# index neer — dezelfde waarde, maar de tellingen en de hoofdlijst hoeven dan
# niet per rij de expressie uit te rekenen. Kan de SQLite-versie geen generated
# column aan (ouder dan 3.31), dan blijft het bij de expressie: zelfde
# uitkomst, alleen langzamer.
DEDUPE_EXPR = "CASE WHEN hash IS NULL THEN 'id:' || id ELSE hash END"
DEDUPE_KEY = "COALESCE(p.hash, 'id:' || p.id)"

DEFAULT_SETTINGS = {
    "roots": [],
    "sample_roots": [],
    "mappings": [],
    "index_samples": True,
    "onboarded": False,
    "scan_speed": 1.0,
    # Eén vaste map waar de zip van een project terechtkomt, klaar om naar
    # WeTransfer te slepen. Leeg betekent: de zip-knop staat uit.
    "export_dir": "",
}

# Scansnelheid: onder 1 doet de scanner bewust rustiger aan (pauzes tussen
# bestanden) zodat de speler en de share lucht houden; boven 1 leest hij
# meerdere bestanden tegelijk. De waarde staat in de instellingen, zodat het
# losse scanproces hem kan lezen en een lopende scan hem kan bijstellen.
SCAN_SPEED_MIN = 0.25
SCAN_SPEED_MAX = 8.0
SCAN_SPEED_STEP = 0.25
SCAN_SPEED_DEFAULT = 1.0
MAX_SCAN_READERS = 8


def normalize_scan_speed(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return SCAN_SPEED_DEFAULT
    stepped = round(number / SCAN_SPEED_STEP) * SCAN_SPEED_STEP
    return round(max(SCAN_SPEED_MIN, min(SCAN_SPEED_MAX, stepped)), 2)


def scan_readers(speed) -> int:
    """Hoeveel bestanden de scanner tegelijk leest bij deze snelheid."""
    value = normalize_scan_speed(speed)
    if value <= 1:
        return 1
    return int(min(MAX_SCAN_READERS, max(1, round(value))))


def scan_pause(speed) -> float:
    """Pauze per bestand of map bij een snelheid onder 1 (seconden)."""
    value = normalize_scan_speed(speed)
    if value >= 1:
        return 0.0
    return min(0.25, (1.0 / value - 1.0) * 0.04)


class ScanPace:
    """De scansnelheid van één scan, met de mogelijkheid hem live bij te stellen.

    De UI schrijft de nieuwe waarde naar de instellingen; ``refresh`` leest
    die hooguit elke 1,5 seconde opnieuw, zodat een schuif tijdens een scan
    meteen merkbaar is zonder dat elke map een databasevraag kost.
    """

    def __init__(self, speed=SCAN_SPEED_DEFAULT, refresh=None):
        self._speed = normalize_scan_speed(speed)
        self._refresh = refresh
        self._last = 0.0

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def readers(self) -> int:
        return scan_readers(self._speed)

    @property
    def pause_seconds(self) -> float:
        return scan_pause(self._speed)

    def refresh(self, force: bool = False) -> None:
        if self._refresh is None:
            return
        now = time.monotonic()
        if not force and now - self._last < 1.5:
            return
        self._last = now
        try:
            self._speed = normalize_scan_speed(self._refresh())
        except Exception:  # noqa: BLE001 - een gemiste verversing mag een scan niet stoppen
            pass

    def pause(self) -> None:
        delay = self.pause_seconds
        if delay:
            time.sleep(delay)


def read_scan_speed(db_path: str):
    """Lees de ingestelde scansnelheid uit de index (voor het losse proces)."""
    with session(db_path) as conn:
        return get_settings(conn)["scan_speed"]


# --------------------------------------------------------------------------
# database helpers
# --------------------------------------------------------------------------

def default_db_path() -> str:
    """Waar de index staat als je er geen pad bij geeft.

    Op Windows is %LOCALAPPDATA% de plek voor gegevens van een programma; een
    map ``.local/share`` in de thuismap zou daar alleen maar sluipen. Op macOS en
    Linux blijft het ``~/.local/share``, zodat een bestaande index op zijn plek
    blijft staan.
    """
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "flp-scanner", "index.db")


def connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


@contextmanager
def session(db_path: str):
    """Open a connection and always close it (unlike sqlite3's own context manager)."""
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: str) -> None:
    with session(db_path) as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        _seed_labels(conn)
        conn.commit()


class IdCache:
    """Tekst naar id in een opzoektabel, met de bestaande waarden in het geheugen.

    Een scan schrijft honderdduizenden sampleverwijzingen; elke keer opzoeken in
    SQLite zou de scan merkbaar vertragen. Nieuwe waarden worden meteen
    toegevoegd, zodat de index altijd compleet blijft.
    """

    def __init__(self, conn: sqlite3.Connection, table: str, column: str):
        self._conn = conn
        self._table = table
        self._column = column
        self._ids: dict[str, int] = {
            row[0]: row[1] for row in conn.execute(f"SELECT {column}, id FROM {table}")
        }

    def get(self, value: str | None) -> int | None:
        if value is None:
            return None
        found = self._ids.get(value)
        if found is not None:
            return found
        cur = self._conn.execute(
            f"INSERT INTO {self._table}({self._column}) VALUES(?)", (value,)
        )
        self._ids[value] = cur.lastrowid
        return cur.lastrowid


def _migrate_samples(conn: sqlite3.Connection) -> None:
    """Zet de oude samples-tabel (met raw en resolved per rij) om naar ids.

    Alles gebeurt in één transactie: breekt de app halverwege af, dan blijft de
    oude tabel intact en probeert de volgende start het opnieuw.
    """
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(samples)")}
    if "raw" not in columns:
        return
    with conn:
        conn.execute("INSERT OR IGNORE INTO sample_names(raw) SELECT DISTINCT raw FROM samples")
        conn.execute(
            "INSERT OR IGNORE INTO sample_paths(path) SELECT DISTINCT resolved "
            "FROM samples WHERE resolved IS NOT NULL"
        )
        conn.execute(
            """CREATE TABLE samples_new (
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                name_id INTEGER NOT NULL REFERENCES sample_names(id),
                status TEXT NOT NULL,
                path_id INTEGER REFERENCES sample_paths(id),
                PRIMARY KEY (project_id, name_id)
            )"""
        )
        conn.execute(
            """INSERT INTO samples_new(project_id, name_id, status, path_id)
               SELECT s.project_id, n.id, s.status, p.id
               FROM samples s
               JOIN sample_names n ON n.raw = s.raw
               LEFT JOIN sample_paths p ON p.path = s.resolved"""
        )
        conn.execute("DROP TABLE samples")
        conn.execute("ALTER TABLE samples_new RENAME TO samples")


def _ensure_dedupe_key(conn: sqlite3.Connection) -> bool:
    """Zet de dedupe-sleutel als kolom neer zodat er een index op kan.

    De kolom is virtueel gegenereerd: hij wordt bij het schrijven uitgerekend
    en kan dus nooit uit de pas lopen met ``hash``. De index erop (met de
    kolommen die de totalen per inhoud nodig hebben) maakt van de tellingen en
    de hoofdlijst een index-scan in plaats van een volledige tabel doorlopen.
    """
    global DEDUPE_KEY
    columns = {row["name"] for row in conn.execute("PRAGMA table_xinfo(projects)")}
    if "dedupe_key" not in columns:
        try:
            conn.execute(
                "ALTER TABLE projects ADD COLUMN dedupe_key TEXT GENERATED ALWAYS AS "
                f"({DEDUPE_EXPR}) VIRTUAL"
            )
        except sqlite3.Error:
            return False
    try:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_projects_dedupe ON projects("
            "dedupe_key, size, favorite, samples_missing)"
        )
    except sqlite3.Error:
        return False
    DEDUPE_KEY = "p.dedupe_key"
    return True


def _migrate(conn: sqlite3.Connection) -> None:
    """Breng een index uit een oudere versie bij zonder data te verliezen."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(projects)")}
    additions = (
        ("kind", "TEXT NOT NULL DEFAULT 'flp'"),
        ("label_id", "INTEGER REFERENCES labels(id) ON DELETE SET NULL"),
        ("labeled_at", "REAL"),
        ("opens", "INTEGER NOT NULL DEFAULT 0"),
        ("assessed_opens", "INTEGER NOT NULL DEFAULT 0"),
        ("last_opened", "REAL"),
        ("linked_render", "TEXT"),
    )
    for name, ddl in additions:
        if name not in columns:
            conn.execute(f"ALTER TABLE projects ADD COLUMN {name} {ddl}")
    # Pas na de migratie: een bestaande index heeft de kolom nog niet als de
    # index in SCHEMA zou staan (CREATE TABLE IF NOT EXISTS doet dan niets).
    conn.execute("CREATE INDEX IF NOT EXISTS idx_projects_label ON projects(label_id)")
    _ensure_dedupe_key(conn)
    _migrate_samples(conn)
    # Zonder deze index kost “welke projecten missen dit bestand” een volledige
    # scan van alle samples per naam; met tienduizenden namen loopt dat vast.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_samples_name ON samples(name_id, status)")


def _seed_labels(conn: sqlite3.Connection) -> None:
    """Zorg dat de standaardlocaties bestaan.

    Een bestaande index krijgt locaties die later aan de standaardlijst zijn
    toegevoegd er eenmalig bij. Daarna worden ze nooit meer aangemaakt, zodat
    een hernoemde of verwijderde locatie niet bij elke start terugkomt.
    """
    total = len(DEFAULT_LABELS)
    row = conn.execute("SELECT value FROM meta WHERE key = 'labels_defaults'").fetchone()
    if row is not None:
        try:
            done = max(0, min(total, int(row["value"])))
        except (TypeError, ValueError):
            done = total
        if done >= total:
            return
    else:
        seeded = conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0] > 0
        done = LEGACY_DEFAULT_LABELS if seeded else 0
    existing = {row["name"].casefold() for row in conn.execute("SELECT name FROM labels")}
    now = time.time()
    for position in range(done, total):
        name, color = DEFAULT_LABELS[position]
        if name.casefold() in existing:
            continue
        conn.execute(
            "INSERT INTO labels(name, color, position, created_at) VALUES(?, ?, ?, ?)",
            (name, color, position, now),
        )
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('labels_defaults', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(total),),
    )


def clean_path(path: str) -> str:
    return os.path.abspath(os.path.expanduser(str(path).strip()))


def get_settings(conn: sqlite3.Connection) -> dict:
    settings = dict(DEFAULT_SETTINGS)
    settings["roots"] = []
    settings["sample_roots"] = []
    settings["mappings"] = []
    for row in conn.execute("SELECT key, value FROM settings"):
        try:
            settings[row["key"]] = json.loads(row["value"])
        except (TypeError, ValueError):
            continue
    for key in ("roots", "sample_roots", "mappings"):
        if not isinstance(settings.get(key), list):
            settings[key] = []
    settings["roots"] = [clean_path(p) for p in settings["roots"] if str(p).strip()]
    settings["sample_roots"] = [clean_path(p) for p in settings["sample_roots"] if str(p).strip()]
    cleaned = []
    for mapping in settings["mappings"]:
        if isinstance(mapping, dict) and mapping.get("from") and mapping.get("to"):
            cleaned.append({"from": str(mapping["from"]), "to": clean_path(mapping["to"])})
    settings["mappings"] = cleaned
    settings["index_samples"] = bool(settings.get("index_samples", True))
    settings["scan_speed"] = normalize_scan_speed(settings.get("scan_speed", SCAN_SPEED_DEFAULT))
    # Leeg blijft leeg: ``clean_path("")`` zou de huidige map worden.
    export_dir = str(settings.get("export_dir") or "").strip()
    settings["export_dir"] = clean_path(export_dir) if export_dir else ""
    # Een bestaande installatie met projectmappen is al ingesteld; zo blijft de
    # eenmalige toegangsvraag ook weg na een update van een oudere database.
    settings["onboarded"] = bool(settings.get("onboarded", False) or settings["roots"])
    return settings


def save_settings(conn: sqlite3.Connection, payload: dict) -> dict:
    current = get_settings(conn)
    if "roots" in payload:
        if not isinstance(payload["roots"], list):
            raise ValueError("roots must be a list of paths")
        current["roots"] = [clean_path(p) for p in payload["roots"] if str(p).strip()]
    if "sample_roots" in payload:
        if not isinstance(payload["sample_roots"], list):
            raise ValueError("sample_roots must be a list of paths")
        current["sample_roots"] = [clean_path(p) for p in payload["sample_roots"] if str(p).strip()]
    if "mappings" in payload:
        if not isinstance(payload["mappings"], list):
            raise ValueError("mappings must be a list")
        mappings = []
        for item in payload["mappings"]:
            if isinstance(item, dict) and str(item.get("from", "")).strip() and str(item.get("to", "")).strip():
                mappings.append({"from": str(item["from"]).strip(), "to": clean_path(item["to"])})
        current["mappings"] = mappings
    if "index_samples" in payload:
        current["index_samples"] = bool(payload["index_samples"])
    if "scan_speed" in payload:
        current["scan_speed"] = normalize_scan_speed(payload["scan_speed"])
    if "export_dir" in payload:
        raw = str(payload.get("export_dir") or "").strip()
        current["export_dir"] = clean_path(raw) if raw else ""
    if current["roots"]:
        current["onboarded"] = True
    for key, value in current.items():
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
    conn.commit()
    return current


# --------------------------------------------------------------------------
# locaties (gekleurde categorieën)
# --------------------------------------------------------------------------

COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


def _clean_label_name(value) -> str:
    name = str(value or "").strip()
    if not name:
        raise ValueError("a name is required")
    if len(name) > 40:
        raise ValueError("a name can be 40 characters at most")
    return name


def _clean_label_color(value) -> str:
    color = str(value or "").strip()
    if not COLOR_PATTERN.match(color):
        raise ValueError("a colour has to look like #rrggbb")
    return color.lower()


def _label_dict(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "color": row["color"]}


def list_labels(conn: sqlite3.Connection, hide_autosaves: bool = False) -> dict:
    extra = f" AND NOT {AUTOSAVE_SQL}" if hide_autosaves else ""
    rows = conn.execute(
        "SELECT id, name, color FROM labels ORDER BY position, id"
    ).fetchall()
    counts = {
        row["label_id"]: row["count"]
        for row in conn.execute(
            f"SELECT p.label_id AS label_id, COUNT(DISTINCT {DEDUPE_KEY}) AS count "
            f"FROM projects p WHERE p.label_id IS NOT NULL{extra} GROUP BY p.label_id"
        )
    }
    # Onbeoordeeld = inhoud waarvan geen enkele kopie een locatie heeft;
    # zo klopt het aantal met de lijst die per inhoud één exemplaar toont.
    where = f" WHERE NOT {AUTOSAVE_SQL}" if hide_autosaves else ""
    # Let op: hier bewust de expressie en niet de dedupe-kolom. Met de kolom
    # kiest SQLite een plan waarin elke rij apart wordt opgezocht; één keer de
    # tabel doorlopen is hier ruim twee keer zo snel (gemeten).
    unlabeled = conn.execute(
        "SELECT COUNT(*) FROM ("
        "  SELECT COALESCE(p.hash, 'id:' || p.id) AS content,"
        "         MAX(p.label_id IS NOT NULL) AS labeled"
        f"  FROM projects p{where} GROUP BY content HAVING labeled = 0"
        ")"
    ).fetchone()[0]
    return {
        "labels": [{**_label_dict(row), "count": counts.get(row["id"], 0)} for row in rows],
        "unlabeled": unlabeled,
    }


def create_label(conn: sqlite3.Connection, payload: dict) -> dict:
    name = _clean_label_name(payload.get("name"))
    color = _clean_label_color(payload.get("color") or "#8b97ab")
    position = conn.execute(
        "SELECT COALESCE(MAX(position), -1) + 1 FROM labels"
    ).fetchone()[0]
    try:
        cur = conn.execute(
            "INSERT INTO labels(name, color, position, created_at) VALUES(?, ?, ?, ?)",
            (name, color, position, time.time()),
        )
    except sqlite3.IntegrityError:
        raise ValueError("a label with this name already exists") from None
    conn.commit()
    return {"id": cur.lastrowid, "name": name, "color": color}


def update_label(conn: sqlite3.Connection, label_id: int, payload: dict) -> dict | None:
    row = conn.execute("SELECT id, name, color FROM labels WHERE id = ?", (label_id,)).fetchone()
    if row is None:
        return None
    name = _clean_label_name(payload["name"]) if "name" in payload else row["name"]
    color = _clean_label_color(payload["color"]) if "color" in payload else row["color"]
    try:
        conn.execute("UPDATE labels SET name = ?, color = ? WHERE id = ?", (name, color, label_id))
    except sqlite3.IntegrityError:
        raise ValueError("a label with this name already exists") from None
    conn.commit()
    return {"id": label_id, "name": name, "color": color}


def delete_label(conn: sqlite3.Connection, label_id: int) -> bool:
    remaining = conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0]
    if remaining <= 1:
        raise ValueError("at least one label has to stay")
    cur = conn.execute("DELETE FROM labels WHERE id = ?", (label_id,))
    conn.commit()
    return cur.rowcount > 0


def _label_from_id(conn: sqlite3.Connection, label_id: int | None) -> dict | None:
    if label_id is None:
        return None
    row = conn.execute("SELECT id, name, color FROM labels WHERE id = ?", (label_id,)).fetchone()
    return _label_dict(row) if row else None


def _months_before(timestamp: float, months: int) -> float:
    """Zelfde dag en tijd, N kalendermaanden eerder."""
    moment = datetime.datetime.fromtimestamp(timestamp)
    month = moment.month - months
    year = moment.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day).timestamp()


def assessment_reason(project: dict, now: float | None = None) -> str | None:
    """Waarom de registratievraag opnieuw moet verschijnen (of None)."""
    if project.get("label_id") is None:
        return "nieuw"
    opens_since = int(project.get("opens") or 0) - int(project.get("assessed_opens") or 0)
    if opens_since >= REASSESS_OPENS:
        return "opens"
    labeled_at = project.get("labeled_at")
    current = time.time() if now is None else now
    if not labeled_at or float(labeled_at) <= _months_before(current, REASSESS_MONTHS):
        return "stale"
    return None


def set_project_label(db_path: str, project_id: int, label_id: int | None) -> dict | None:
    with session(db_path) as conn:
        row = conn.execute("SELECT id, hash FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        if label_id is not None and _label_from_id(conn, label_id) is None:
            raise ValueError("label does not exist")
        # Alle kopieën van hetzelfde bestand horen bij hetzelfde project.
        stamp = time.time() if label_id is not None else None
        if row["hash"]:
            conn.execute(
                "UPDATE projects SET label_id = ?, labeled_at = ?, "
                "assessed_opens = COALESCE(opens, 0) WHERE hash = ?",
                (label_id, stamp, row["hash"]),
            )
        else:
            conn.execute(
                "UPDATE projects SET label_id = ?, labeled_at = ?, "
                "assessed_opens = COALESCE(opens, 0) WHERE id = ?",
                (label_id, stamp, project_id),
            )
        conn.commit()
        return {"id": project_id, "label": _label_from_id(conn, label_id)}


def _clean_project_ids(values) -> list[int]:
    if not isinstance(values, (list, tuple)):
        raise ValueError("ids must be a list")
    ids: list[int] = []
    for value in values:
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise ValueError("invalid project id") from None
        if number <= 0:
            raise ValueError("invalid project id")
        if number not in ids:
            ids.append(number)
    if not ids:
        raise ValueError("no projects given")
    if len(ids) > 500:
        raise ValueError("too many projects at once")
    return ids


def set_projects_label(db_path: str, project_ids, label_id: int | None) -> int:
    """Zet dezelfde locatie op meerdere projecten; kopieën volgen hun inhoud."""
    ids = _clean_project_ids(project_ids)
    with session(db_path) as conn:
        if label_id is not None and _label_from_id(conn, label_id) is None:
            raise ValueError("label does not exist")
        placeholders = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT id, hash FROM projects WHERE id IN ({placeholders})", ids
        ).fetchall()
        if not rows:
            return 0
        hashes = sorted({row["hash"] for row in rows if row["hash"]})
        loose = [row["id"] for row in rows if not row["hash"]]
        stamp = time.time() if label_id is not None else None
        if hashes:
            conn.executemany(
                "UPDATE projects SET label_id = ?, labeled_at = ?, "
                "assessed_opens = COALESCE(opens, 0) WHERE hash = ?",
                [(label_id, stamp, digest) for digest in hashes],
            )
        if loose:
            conn.executemany(
                "UPDATE projects SET label_id = ?, labeled_at = ?, "
                "assessed_opens = COALESCE(opens, 0) WHERE id = ?",
                [(label_id, stamp, project_id) for project_id in loose],
            )
        conn.commit()
        return len(rows)


def set_projects_favorite(db_path: str, project_ids, value: bool = True) -> int:
    """Zet favoriet aan of uit voor een selectie, in één keer."""
    ids = _clean_project_ids(project_ids)
    with session(db_path) as conn:
        placeholders = ",".join("?" * len(ids))
        cur = conn.execute(
            f"UPDATE projects SET favorite = ? WHERE id IN ({placeholders})",
            [1 if value else 0, *ids],
        )
        conn.commit()
        return cur.rowcount


def set_folder_label(db_path: str, folder_path: str, label_id: int | None) -> int | None:
    """Zet dezelfde locatie op alle projecten in een projectmap."""
    folder = os.path.normpath(str(folder_path or ""))
    if not folder:
        return None
    with session(db_path) as conn:
        if label_id is not None and _label_from_id(conn, label_id) is None:
            raise ValueError("label does not exist")
        ids = [
            row["id"]
            for row in conn.execute("SELECT id, dir FROM projects")
            if _project_folder(row["dir"]) == folder
        ]
        if not ids:
            return None
        placeholders = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT id, hash FROM projects WHERE id IN ({placeholders})", ids
        ).fetchall()
        hashes = [row["hash"] for row in rows if row["hash"]]
        loose = [row["id"] for row in rows if not row["hash"]]
        stamp = time.time() if label_id is not None else None
        if hashes:
            conn.executemany(
                "UPDATE projects SET label_id = ?, labeled_at = ?, "
                "assessed_opens = COALESCE(opens, 0) WHERE hash = ?",
                [(label_id, stamp, digest) for digest in hashes],
            )
        if loose:
            conn.executemany(
                "UPDATE projects SET label_id = ?, labeled_at = ?, "
                "assessed_opens = COALESCE(opens, 0) WHERE id = ?",
                [(label_id, stamp, project_id) for project_id in loose],
            )
        conn.commit()
        return len(ids)


# --------------------------------------------------------------------------
# query helpers used by the HTTP API
# --------------------------------------------------------------------------

def _attach_labels(conn: sqlite3.Connection, items: list[dict]) -> None:
    if not items:
        return
    ids = {item.get("label_id") for item in items if item.get("label_id") is not None}
    labels: dict[int, dict] = {}
    if ids:
        placeholders = ",".join("?" * len(ids))
        for row in conn.execute(
            f"SELECT id, name, color FROM labels WHERE id IN ({placeholders})", list(ids)
        ):
            labels[row["id"]] = _label_dict(row)
    for item in items:
        item["label"] = labels.get(item.get("label_id"))


def _attach_plugins(conn: sqlite3.Connection, items: list[dict]) -> None:
    if not items:
        return
    ids = [item["id"] for item in items]
    placeholders = ",".join("?" * len(ids))
    mapping: dict[int, list[str]] = {i: [] for i in ids}
    for row in conn.execute(
        f"SELECT project_id, name FROM plugins WHERE project_id IN ({placeholders}) "
        "ORDER BY name COLLATE NOCASE",
        ids,
    ):
        mapping[row["project_id"]].append(row["name"])
    for item in items:
        item["plugins"] = mapping.get(item["id"], [])


def get_stats(conn: sqlite3.Connection, hide_autosaves: bool = False) -> dict:
    where = f" WHERE NOT {AUTOSAVE_SQL}" if hide_autosaves else ""
    row = conn.execute(
        f"""
        SELECT COUNT(*) AS total,
               COALESCE(SUM(CASE WHEN error IS NOT NULL THEN 1 ELSE 0 END), 0) AS parse_errors,
               MAX(scanned_at) AS last_scan
        FROM projects p{where}
        """
    ).fetchone()
    # Tellingen voor de lijst: één rij per inhoud (het zichtbare exemplaar).
    content = conn.execute(
        f"""
        SELECT COUNT(*) AS content_count,
               COALESCE(SUM(size), 0) AS bytes,
               COALESCE(SUM(favorite), 0) AS favorites,
               COALESCE(SUM(samples_missing), 0) AS missing_samples,
               COALESCE(SUM(CASE WHEN samples_missing > 0 THEN 1 ELSE 0 END), 0) AS projects_missing
        FROM (
            SELECT {DEDUPE_KEY} AS content,
                   MAX(size) AS size,
                   MAX(favorite) AS favorite,
                   MAX(samples_missing) AS samples_missing
            FROM projects p{where} GROUP BY content
        )
        """
    ).fetchone()
    dup = conn.execute(
        """
        SELECT COUNT(*) AS groups,
               COALESCE(SUM(n), 0) AS copies,
               COALESCE(SUM(n - 1), 0) AS saved
        FROM (
            SELECT hash, COUNT(*) AS n FROM projects
            WHERE hash IS NOT NULL GROUP BY hash HAVING COUNT(*) > 1
        )
        """
    ).fetchone()
    return {
        "total": row["total"],
        "unique": content["content_count"],
        "bytes": content["bytes"],
        "favorites": content["favorites"],
        "missing_samples": content["missing_samples"],
        "projects_missing": content["projects_missing"],
        "parse_errors": row["parse_errors"],
        "duplicates": dup["copies"],
        "duplicate_groups": dup["groups"],
        "duplicate_saved": dup["saved"],
        "last_scan": row["last_scan"],
    }


def album_count(conn: sqlite3.Connection) -> int:
    """Aantal projectmappen (albums). Autosaves tellen nooit als album."""
    return conn.execute(
        f"SELECT COUNT(DISTINCT p.dir) FROM projects p WHERE NOT {AUTOSAVE_SQL}"
    ).fetchone()[0]


def get_facets(conn: sqlite3.Connection, hide_autosaves: bool = False) -> dict:
    # Tellingen per categorie/plugin over unieke inhoud, zodat ze kloppen met
    # de lijst die duplicate kopieën verbergt.
    extra = f" AND NOT {AUTOSAVE_SQL}" if hide_autosaves else ""
    categories = [
        {"name": row["category"], "count": row["count"]}
        for row in conn.execute(
            f"SELECT p.category AS category, COUNT(DISTINCT {DEDUPE_KEY}) AS count "
            f"FROM projects p WHERE p.category IS NOT NULL{extra} "
            "GROUP BY p.category ORDER BY count DESC, p.category COLLATE NOCASE"
        )
    ]
    plugins = [
        {"name": row["name"], "count": row["count"]}
        for row in conn.execute(
            f"SELECT pl.name, COUNT(DISTINCT {DEDUPE_KEY}) AS count "
            f"FROM plugins pl JOIN projects p ON p.id = pl.project_id{extra} "
            "GROUP BY pl.name ORDER BY count DESC, pl.name COLLATE NOCASE LIMIT 40"
        )
    ]
    return {
        "categories": categories,
        "plugins": plugins,
        "albums": album_count(conn),
        "collections": collection_counts(conn, hide_autosaves),
        "lists": list_lists(conn),
        "stats": get_stats(conn, hide_autosaves),
    }


# FL bewaart autosaves als "Song (autosaved at 15h50).flp" en in een
# Backup-map. Beide zijn geen echte projecten in de lijst.
AUTOSAVE_SQL = (
    "(LOWER(p.name) LIKE '%autosave%' "
    "OR LOWER(p.path) LIKE '%/backup%/%' OR LOWER(p.path) LIKE '%\\backup%\\%' "
    "OR LOWER(p.path) LIKE '%/autosave%/%' OR LOWER(p.path) LIKE '%\\autosave%\\%')"
)

# Collecties: vaste selecties over de bestaande index, geen eigen tabel. De
# regel staat hier één keer, zodat het getal naast de knop en de lijst erachter
# altijd dezelfde projecten bedoelen.
STALE_MONTHS = 6
UNRENDERED_SAMPLES = 20

COLLECTIONS = (
    {
        "id": "unheard",
        "name": "Never opened",
        "hint": "Projects you have not opened once since the scan.",
    },
    {
        "id": "stale",
        "name": "Quiet for half a year",
        "hint": "Opened before, but the last time was more than half a year ago.",
    },
    {
        "id": "unrendered",
        "name": "Many samples, no render",
        "hint": "Twenty or more samples and no render to listen to.",
    },
    {
        "id": "ready",
        "name": "Finished but unjudged",
        "hint": "A render is there and no samples are missing, but it has no label yet.",
    },
)


def _collection_clause(key: str) -> tuple[str, list] | None:
    """SQL-regel en argumenten voor één collectie; None bij een onbekende."""
    if key == "unheard":
        return "COALESCE(p.opens, 0) = 0", []
    if key == "stale":
        cutoff = _months_before(time.time(), STALE_MONTHS)
        return (
            "COALESCE(p.opens, 0) > 0 "
            "AND (p.last_opened IS NULL OR p.last_opened < ?)",
            [cutoff],
        )
    if key == "unrendered":
        return (
            f"COALESCE(p.samples_total, 0) >= {UNRENDERED_SAMPLES} "
            f"AND {PREVIEW_SQL} IS NULL",
            [],
        )
    if key == "ready":
        return (
            f"{PREVIEW_SQL} IS NOT NULL AND COALESCE(p.samples_missing, 0) = 0 "
            "AND p.label_id IS NULL",
            [],
        )
    return None


MAX_LIST_NAME = 60


def list_lists(conn: sqlite3.Connection) -> list[dict]:
    """Elke lijst met het aantal projecten erin."""
    rows = conn.execute(
        "SELECT l.id AS id, l.name AS name, l.created_at AS created_at, "
        "COUNT(li.project_id) AS count "
        "FROM lists l LEFT JOIN list_items li ON li.list_id = l.id "
        "GROUP BY l.id ORDER BY l.name COLLATE NOCASE"
    ).fetchall()
    return [dict(row) for row in rows]


def create_list(conn: sqlite3.Connection, name: str) -> dict:
    """Maak een lijst, of geef de bestaande met die naam terug."""
    clean = " ".join(str(name or "").split()).strip()[:MAX_LIST_NAME]
    if not clean:
        raise ValueError("give the list a name")
    row = conn.execute("SELECT id, name FROM lists WHERE name = ?", (clean,)).fetchone()
    if row is not None:
        return {"id": row["id"], "name": row["name"], "created": False}
    with conn:
        cursor = conn.execute(
            "INSERT INTO lists(name, created_at) VALUES(?, ?)", (clean, time.time())
        )
    return {"id": cursor.lastrowid, "name": clean, "created": True}


def delete_list(conn: sqlite3.Connection, list_id: int) -> bool:
    with conn:
        cursor = conn.execute("DELETE FROM lists WHERE id = ?", (list_id,))
    return cursor.rowcount > 0


def update_list_items(conn: sqlite3.Connection, list_id: int, project_ids: list[int],
                      action: str = "add") -> dict:
    """Zet projecten in een lijst, haal ze eruit, of wissel ze om."""
    if conn.execute("SELECT id FROM lists WHERE id = ?", (list_id,)).fetchone() is None:
        raise ValueError("that list does not exist")
    ids: list[int] = []
    for raw in project_ids[:500]:
        try:
            ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    action = action if action in ("add", "remove", "toggle") else "add"
    added: list[int] = []
    removed: list[int] = []
    with conn:
        now = time.time()
        for project_id in ids:
            exists = conn.execute(
                "SELECT 1 FROM list_items WHERE list_id = ? AND project_id = ?",
                (list_id, project_id),
            ).fetchone() is not None
            if action == "remove" or (action == "toggle" and exists):
                if exists:
                    conn.execute(
                        "DELETE FROM list_items WHERE list_id = ? AND project_id = ?",
                        (list_id, project_id),
                    )
                    removed.append(project_id)
                continue
            if exists:
                continue
            if conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
                continue
            conn.execute(
                "INSERT INTO list_items(list_id, project_id, added_at) VALUES(?, ?, ?)",
                (list_id, project_id, now),
            )
            added.append(project_id)
    count = conn.execute(
        "SELECT COUNT(*) FROM list_items WHERE list_id = ?", (list_id,)
    ).fetchone()[0]
    return {"id": list_id, "count": count, "added": added, "removed": removed}


# --------------------------------------------------------------------------
# contactkaarten
# --------------------------------------------------------------------------

CONTACT_FIELDS = ("name", "role", "email", "phone", "org", "note")
CONTACT_MAX = {"name": 80, "role": 60, "email": 120, "phone": 40, "org": 80, "note": 400}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_contact_field(key: str, value) -> str:
    text = " ".join(str(value if value is not None else "").split())
    if len(text) > CONTACT_MAX[key]:
        raise ValueError(f"{key} can be {CONTACT_MAX[key]} characters at most")
    return text


def _clean_contact(payload: dict, current: dict | None = None) -> dict:
    """Vul een kaart aan; een veld dat niet meekomt blijft zoals het was."""
    base = current or {}
    fields = {}
    for key in CONTACT_FIELDS:
        if key in payload:
            fields[key] = _clean_contact_field(key, payload[key])
        else:
            fields[key] = str(base.get(key) or "").strip()
    if not fields["name"]:
        raise ValueError("a name is required")
    if fields["email"] and not EMAIL_PATTERN.match(fields["email"]):
        raise ValueError("that does not look like an email address")
    return fields


def _contact_dict(row: sqlite3.Row) -> dict:
    data = {key: row[key] or "" for key in CONTACT_FIELDS}
    data["id"] = row["id"]
    data["updated_at"] = row["updated_at"]
    return data


def list_contacts(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT * FROM contacts ORDER BY name COLLATE NOCASE, id").fetchall()
    return {"contacts": [_contact_dict(row) for row in rows]}


def get_contact(conn: sqlite3.Connection, contact_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    return _contact_dict(row) if row is not None else None


def create_contact(conn: sqlite3.Connection, payload: dict) -> dict:
    fields = _clean_contact(payload)
    now = time.time()
    cursor = conn.execute(
        "INSERT INTO contacts(name, role, email, phone, org, note, created_at, updated_at) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        (fields["name"], fields["role"], fields["email"], fields["phone"],
         fields["org"], fields["note"], now, now),
    )
    conn.commit()
    return {**fields, "id": cursor.lastrowid, "updated_at": now}


def update_contact(conn: sqlite3.Connection, contact_id: int, payload: dict) -> dict | None:
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if row is None:
        return None
    fields = _clean_contact(payload, dict(row))
    now = time.time()
    conn.execute(
        "UPDATE contacts SET name = ?, role = ?, email = ?, phone = ?, org = ?, note = ?, "
        "updated_at = ? WHERE id = ?",
        (fields["name"], fields["role"], fields["email"], fields["phone"],
         fields["org"], fields["note"], now, contact_id),
    )
    conn.commit()
    return {**fields, "id": contact_id, "updated_at": now}


def delete_contact(conn: sqlite3.Connection, contact_id: int) -> bool:
    with conn:
        cursor = conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
    return cursor.rowcount > 0


def _vcard_escape(value: str) -> str:
    """Escape volgens RFC 6350: een komma of puntkomma in een naam mag de
    kaart niet in stukken knippen."""
    text = str(value or "")
    for char, replacement in (("\\", "\\\\"), (";", "\\;"), (",", "\\,"),
                              ("\r\n", "\\n"), ("\n", "\\n"), ("\r", "\\n")):
        text = text.replace(char, replacement)
    return text


def _vcard_names(name: str) -> tuple[str, str]:
    """(achternaam, voornaam) uit één naamveld."""
    parts = str(name or "").split()
    if len(parts) < 2:
        return str(name or ""), ""
    return " ".join(parts[1:]), parts[0]


def contact_vcard(contact: dict) -> str:
    """Eén kaart als vCard 3.0, het formaat dat iOS, Android en macOS lezen."""
    last, first = _vcard_names(contact.get("name", ""))
    lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"N:{_vcard_escape(last)};{_vcard_escape(first)};;;",
        f"FN:{_vcard_escape(contact.get('name', ''))}",
    ]
    if contact.get("org"):
        lines.append(f"ORG:{_vcard_escape(contact['org'])}")
    if contact.get("role"):
        lines.append(f"TITLE:{_vcard_escape(contact['role'])}")
    if contact.get("phone"):
        lines.append(f"TEL;TYPE=CELL:{_vcard_escape(contact['phone'])}")
    if contact.get("email"):
        lines.append(f"EMAIL;TYPE=INTERNET:{_vcard_escape(contact['email'])}")
    if contact.get("note"):
        lines.append(f"NOTE:{_vcard_escape(contact['note'])}")
    lines.append("END:VCARD")
    return "\r\n".join(lines)


def vcards_text(contacts: list[dict]) -> str:
    """Alle kaarten in één bestand, zodat één import je hele adresboek vult.

    iOS en Android accepteren meerdere kaarten achter elkaar in één .vcf.
    """
    return "".join(contact_vcard(contact) + "\r\n" for contact in contacts)


def collection_counts(conn: sqlite3.Connection, hide_autosaves: bool = False) -> list[dict]:
    """Elke collectie met het aantal unieke projecten dat erin valt."""
    extra = f" AND NOT {AUTOSAVE_SQL}" if hide_autosaves else ""
    counts = []
    for spec in COLLECTIONS:
        clause, args = _collection_clause(spec["id"])
        count = conn.execute(
            f"SELECT COUNT(DISTINCT {DEDUPE_KEY}) "
            f"FROM projects p WHERE {clause}{extra}",
            args,
        ).fetchone()[0]
        counts.append({**spec, "count": count})
    return counts

def _preview_url(item: dict) -> str | None:
    if not (item.get("linked_render") or item.get("preview")):
        return None
    return f"/api/audio/{item['id']}"


def _render_name(item: dict) -> str | None:
    """De bestandsnaam van de render die de app zou afspelen."""
    path = item.get("linked_render") or item.get("preview")
    return os.path.basename(path) if path else None


SORT_SQL = {
    "recent": "p.mtime",
    "name": "p.name COLLATE NOCASE",
    "title": "COALESCE(NULLIF(p.title, ''), p.name) COLLATE NOCASE",
    "bpm": "p.tempo",
    "category": "p.category COLLATE NOCASE",
    "plugins": "(SELECT COUNT(*) FROM plugins pl WHERE pl.project_id = p.id)",
    "samples": "p.samples_total",
    "size": "p.size",
    "missing": "p.samples_missing",
}


def query_projects(conn: sqlite3.Connection, params: dict) -> dict:
    where = []
    args: list = []
    search = (params.get("q") or "").strip()
    if search:
        like = f"%{search}%"
        where.append(
            "(p.name LIKE ? OR p.title LIKE ? OR p.path LIKE ? OR p.author LIKE ? "
            "OR p.genre LIKE ? OR EXISTS (SELECT 1 FROM plugins pl "
            "WHERE pl.project_id = p.id AND pl.name LIKE ?))"
        )
        args.extend([like] * 6)
    if params.get("category"):
        where.append("p.category = ?")
        args.append(params["category"])
    # Albummodus: de tracks van één projectmap.
    folder = str(params.get("folder") or "").strip()
    if folder:
        where.append("p.dir = ?")
        args.append(folder)
    if params.get("plugin"):
        where.append("EXISTS (SELECT 1 FROM plugins pl WHERE pl.project_id = p.id AND pl.name = ?)")
        args.append(params["plugin"])
    try:
        if params.get("bpm_min") not in (None, ""):
            where.append("p.tempo >= ?")
            args.append(float(params["bpm_min"]))
        if params.get("bpm_max") not in (None, ""):
            where.append("p.tempo <= ?")
            args.append(float(params["bpm_max"]))
    except (TypeError, ValueError):
        pass
    if str(params.get("favorite") or "") in ("1", "true"):
        where.append("p.favorite = 1")
    if str(params.get("missing") or "") in ("1", "true"):
        where.append("p.samples_missing > 0")
    if str(params.get("duplicate") or "") in ("1", "true"):
        where.append(
            "p.hash IS NOT NULL AND p.hash IN "
            "(SELECT hash FROM projects WHERE hash IS NOT NULL GROUP BY hash HAVING COUNT(*) > 1)"
        )
    # In de hoofdlijst één exemplaar per inhoud (SHA-256); de duplicatenpagina
    # toont alle kopieën. Favorieten wegen mee bij het kiezen van het exemplaar.
    dedupe = str(params.get("dedupe") or "") in ("1", "true")
    if str(params.get("preview") or "") in ("1", "true"):
        where.append(f"{PREVIEW_SQL} IS NOT NULL")
    label_filter = str(params.get("label") or "").strip()
    if label_filter == "none":
        where.append("p.label_id IS NULL")
    elif label_filter:
        try:
            where.append("p.label_id = ?")
            args.append(int(label_filter))
        except ValueError:
            pass
    collection_filter = str(params.get("collection") or "").strip()
    if collection_filter:
        selection = _collection_clause(collection_filter)
        if selection is not None:
            where.append(f"({selection[0]})")
            args.extend(selection[1])
    list_filter = str(params.get("list") or "").strip()
    if list_filter:
        try:
            list_id = int(list_filter)
        except ValueError:
            list_id = 0
        where.append(
            "EXISTS (SELECT 1 FROM list_items li "
            "WHERE li.list_id = ? AND li.project_id = p.id)"
        )
        args.append(list_id)
    if str(params.get("hide_autosaves") or "") in ("1", "true"):
        where.append(f"NOT {AUTOSAVE_SQL}")
    clause = (" WHERE " + " AND ".join(where)) if where else ""

    sort = SORT_SQL.get(str(params.get("sort") or "recent"), SORT_SQL["recent"])
    descending = str(params.get("dir") or "").lower() != "asc"
    if sort in (SORT_SQL["name"], SORT_SQL["title"], SORT_SQL["category"]):
        descending = str(params.get("dir") or "").lower() == "desc"  # tekst standaard A-Z
    direction = "DESC" if descending else "ASC"
    try:
        page = max(0, int(params.get("page") or 0))
    except (TypeError, ValueError):
        page = 0
    try:
        page_size = min(200, max(1, int(params.get("page_size") or PAGE_SIZE)))
    except (TypeError, ValueError):
        page_size = PAGE_SIZE

    if dedupe:
        # Eén exemplaar per inhoud: hetzelfde als voorheen, maar de rangschikking
        # gaat alleen over de id's. Vroeger sleepte die alle kolommen van elke
        # treffer mee (inclusief notities) en werden de winnaars daarna nog een
        # keer geteld; nu telt de index de sleutels en haalt de pagina alleen de
        # winnaars op.
        keepers = f"""
            (SELECT id FROM (
                SELECT p.id, ROW_NUMBER() OVER (
                    PARTITION BY {DEDUPE_KEY}
                    ORDER BY p.favorite DESC, p.mtime ASC, LENGTH(p.path),
                             p.path COLLATE NOCASE, p.id
                ) AS duplicate_rank
                FROM projects p{clause}
            ) p WHERE p.duplicate_rank = 1)
        """
        from_sql = f"projects p JOIN {keepers} k ON k.id = p.id"
        total = conn.execute(
            f"SELECT COUNT(DISTINCT {DEDUPE_KEY}) FROM projects p{clause}", args
        ).fetchone()[0]
    else:
        from_sql = f"projects p{clause}"
        total = conn.execute(f"SELECT COUNT(*) FROM {from_sql}", args).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT p.id, p.path, p.kind, p.root, p.name, p.dir, p.size, p.mtime, p.title, p.author,
               p.genre, p.version, p.tempo, p.channels, p.category, p.preview,
               p.linked_render, p.favorite, p.samples_total, p.samples_missing, p.hash,
               p.error, p.label_id
        FROM {from_sql}
        ORDER BY {sort} {direction}, p.name COLLATE NOCASE ASC
        LIMIT ? OFFSET ?
        """,
        [*args, page_size, page * page_size],
    ).fetchall()
    items = [dict(row) for row in rows]
    _attach_plugins(conn, items)
    _attach_labels(conn, items)
    for item in items:
        item["preview_url"] = _preview_url(item)
        item["render_name"] = _render_name(item)
        item["favorite"] = bool(item["favorite"])
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def random_project(conn: sqlite3.Connection, params: dict) -> dict | None:
    """Eén willekeurig project dat geluid kan maken, voor de relaxmodus.

    Alleen inhoud met iets om naar te luisteren: een gekoppelde render, een
    preview ernaast, of een FLP met samples. Autosaves blijven eruit, net als
    kopieën met dezelfde inhoud. Met exclude houdt de speler recente tracks uit
    de selectie.
    """
    where = [
        f"NOT {AUTOSAVE_SQL}",
        "p.error IS NULL",
        "(p.linked_render IS NOT NULL OR p.preview IS NOT NULL "
        "OR (p.kind = 'flp' AND p.samples_total > 0) "
        "OR (p.kind = 'logic' AND LOWER(p.name) LIKE '%.logicx'))",
    ]
    args: list = []
    exclude = []
    for token in str(params.get("exclude") or "").split(","):
        token = token.strip()
        if token.isdigit():
            exclude.append(int(token))
        if len(exclude) >= 200:
            break
    if exclude:
        placeholders = ",".join("?" * len(exclude))
        # Sluit ook kopieën met dezelfde inhoud uit, zodat dezelfde track niet
        # via een duplicaat opnieuw langskomt.
        where.append(
            f"{DEDUPE_KEY} NOT IN ("
            f"SELECT {DEDUPE_KEY} FROM projects p WHERE p.id IN ({placeholders}))"
        )
        args.extend(exclude)

    source = f"""
        SELECT p.id, ROW_NUMBER() OVER (
            PARTITION BY {DEDUPE_KEY}
            ORDER BY p.favorite DESC, p.mtime ASC, LENGTH(p.path),
                     p.path COLLATE NOCASE, p.id
        ) AS duplicate_rank
        FROM projects p WHERE {' AND '.join(where)}
    """
    row = conn.execute(
        f"""
        SELECT p.id, p.path, p.kind, p.root, p.name, p.dir, p.size, p.mtime,
               p.title, p.author, p.genre, p.version, p.tempo, p.channels,
               p.category, p.preview, p.linked_render, p.favorite,
               p.samples_total, p.samples_missing, p.hash, p.error, p.label_id
        FROM projects p JOIN ({source}) k ON k.id = p.id
        WHERE k.duplicate_rank = 1
        ORDER BY RANDOM() LIMIT 1
        """,
        args,
    ).fetchone()
    if row is None:
        return None
    item = dict(row)
    _attach_plugins(conn, [item])
    _attach_labels(conn, [item])
    item["preview_url"] = _preview_url(item)
    item["render_name"] = _render_name(item)
    item["favorite"] = bool(item["favorite"])
    return item


def get_duplicate_groups(conn: sqlite3.Connection, params: dict) -> dict:
    """Alle kopieën per inhoud, gegroepeerd; keep is het exemplaar uit de lijst."""
    try:
        page = max(0, int(params.get("page") or 0))
    except (TypeError, ValueError):
        page = 0
    try:
        page_size = min(100, max(1, int(params.get("page_size") or 20)))
    except (TypeError, ValueError):
        page_size = 20

    summary = conn.execute(
        """
        SELECT COUNT(*) AS groups,
               COALESCE(SUM(n), 0) AS copies,
               COALESCE(SUM(size * (n - 1)), 0) AS wasted
        FROM (
            SELECT hash, COUNT(*) AS n, MAX(size) AS size FROM projects
            WHERE hash IS NOT NULL GROUP BY hash HAVING COUNT(*) > 1
        )
        """
    ).fetchone()
    group_rows = conn.execute(
        """
        SELECT hash, COUNT(*) AS n, MAX(size) AS size FROM projects
        WHERE hash IS NOT NULL GROUP BY hash HAVING COUNT(*) > 1
        ORDER BY n DESC, size * (n - 1) DESC, hash
        LIMIT ? OFFSET ?
        """,
        (page_size, page * page_size),
    ).fetchall()

    entries: dict[str, list] = {}
    hashes = [row["hash"] for row in group_rows]
    if hashes:
        placeholders = ",".join("?" * len(hashes))
        for row in conn.execute(
            f"""
            SELECT id, path, root, name, dir, size, mtime, title, tempo, category,
                   preview, linked_render, favorite, samples_total, samples_missing,
                   error, hash
            FROM projects WHERE hash IN ({placeholders})
            ORDER BY hash, favorite DESC, mtime ASC, LENGTH(path),
                     path COLLATE NOCASE, id
            """,
            hashes,
        ):
            item = dict(row)
            item["favorite"] = bool(item["favorite"])
            item["preview_url"] = _preview_url(item)
            entries.setdefault(item["hash"], []).append(item)

    groups = []
    for row in group_rows:
        copies = entries.get(row["hash"], [])
        groups.append({
            "hash": row["hash"],
            "count": row["n"],
            "size": row["size"],
            "wasted": row["size"] * (row["n"] - 1),
            "keep": copies[0] if copies else None,
            "copies": copies[1:],
        })
    return {
        "groups": groups,
        "total": summary["groups"],
        "copies": summary["copies"],
        "wasted": summary["wasted"],
        "page": page,
        "page_size": page_size,
    }


# --------------------------------------------------------------------------
# projectmappen en hun grootte
# --------------------------------------------------------------------------

@functools.lru_cache(maxsize=16384)
def _project_folder(directory: str) -> str:
    """De map van een nummer, zonder Backup-/Autosave-submappen.

    Wordt per projectrij aangeroepen terwijl er maar een handvol mappen is;
    de uitkomst per pad onthouden scheelt tienduizenden keren normpath en
    regex per pagina.
    """
    path = os.path.normpath(directory)
    while True:
        name = os.path.basename(path)
        if name and BACKUP_DIR_PATTERN.match(name):
            parent = os.path.dirname(path)
            if parent and parent != path:
                path = parent
                continue
        break
    return path


def query_albums(conn: sqlite3.Connection, params: dict) -> dict:
    """Albums: elke projectmap met zijn tracks, gesorteerd en gepagineerd.

    Een album is de map waarin de projectbestanden staan. Autosaves horen niet
    bij het album en worden altijd overgeslagen; kopieën met dezelfde inhoud
    tellen als één track. Beoordeeld betekent dat die track een locatie heeft.
    """
    try:
        page = max(0, int(params.get("page") or 0))
    except (TypeError, ValueError):
        page = 0
    try:
        page_size = min(100, max(1, int(params.get("page_size") or 25)))
    except (TypeError, ValueError):
        page_size = 25
    search = (params.get("q") or "").strip().casefold()

    groups: dict[str, dict] = {}
    for row in conn.execute(
        "SELECT id, root, dir, size, mtime, hash, label_id FROM projects p "
        f"WHERE NOT {AUTOSAVE_SQL}"
    ):
        group = groups.get(row["dir"])
        if group is None:
            group = groups[row["dir"]] = {
                "path": row["dir"],
                "root": row["root"],
                "mtime": 0.0,
                "contents": {},
                "labels": {},
            }
        content = row["hash"] or f"id:{row['id']}"
        group["contents"][content] = row["size"] or 0
        group["mtime"] = max(group["mtime"], row["mtime"] or 0)
        if row["label_id"] is not None:
            group["labels"][content] = row["label_id"]

    labels = {
        row["id"]: _label_dict(row) for row in conn.execute("SELECT id, name, color FROM labels")
    }
    items = []
    for group in groups.values():
        path = group["path"]
        if search and search not in path.casefold():
            continue
        root = group["root"]
        rel = path[len(root) + 1:] if path.startswith(root.rstrip(os.sep) + os.sep) else path
        label_counts: dict[int, int] = {}
        for label_id in group["labels"].values():
            label_counts[label_id] = label_counts.get(label_id, 0) + 1
        tracks = len(group["contents"])
        reviewed = len(group["labels"])
        items.append({
            "path": path,
            "root": root,
            "rel": rel,
            "name": os.path.basename(path) or rel or path,
            "tracks": tracks,
            "reviewed": reviewed,
            "unlabeled": tracks - reviewed,
            "bytes": sum(group["contents"].values()),
            "mtime": group["mtime"],
            "labels": [
                {**labels[label_id], "count": count}
                for label_id, count in sorted(label_counts.items(), key=lambda pair: -pair[1])
                if label_id in labels
            ],
        })

    sort = str(params.get("sort") or "recent")
    if sort == "name":
        items.sort(key=lambda item: (item["rel"].casefold(), item["path"]))
    elif sort == "tracks":
        items.sort(key=lambda item: (-item["tracks"], item["rel"].casefold()))
    elif sort == "unlabeled":
        items.sort(key=lambda item: (-item["unlabeled"], item["rel"].casefold()))
    else:
        items.sort(key=lambda item: (-item["mtime"], item["rel"].casefold()))

    summary = {
        "albums": len(items),
        "tracks": sum(item["tracks"] for item in items),
        "reviewed": sum(item["reviewed"] for item in items),
        "unlabeled": sum(item["unlabeled"] for item in items),
        "bytes": sum(item["bytes"] for item in items),
    }
    start = page * page_size
    return {
        "items": items[start:start + page_size],
        "total": len(items),
        "summary": summary,
        "page": page,
        "page_size": page_size,
    }


def get_project_folders(conn: sqlite3.Connection, params: dict) -> dict:
    """Projectmappen met de bytes die er echt in staan, grootste eerst.

    Elke map in de grootte-index wordt toegekend aan de dichtstbijzijnde
    projectmap erboven. Zo tellen geneste projectmappen niet dubbel en tellen
    audio, autosaves en samples in submappen wel mee.
    """
    try:
        page = max(0, int(params.get("page") or 0))
    except (TypeError, ValueError):
        page = 0
    try:
        page_size = min(100, max(1, int(params.get("page_size") or 25)))
    except (TypeError, ValueError):
        page_size = 25
    search = (params.get("q") or "").strip().casefold()

    groups: dict[str, dict] = {}
    for row in conn.execute("SELECT id, root, dir, mtime, hash, label_id FROM projects"):
        folder = _project_folder(row["dir"])
        group = groups.get(folder)
        if group is None:
            group = groups[folder] = {
                "path": folder,
                "root": row["root"],
                "projects": 0,
                "contents": set(),
                "mtime": 0.0,
                "size": 0,
                "files": 0,
                "audio_size": 0,
                "audio_files": 0,
                "labels": {},
            }
        group["projects"] += 1
        group["contents"].add(row["hash"] or f"id:{row['id']}")
        group["mtime"] = max(group["mtime"], row["mtime"] or 0)
        if row["label_id"] is not None:
            group["labels"][row["label_id"]] = group["labels"].get(row["label_id"], 0) + 1

    # Elke map uit de grootte-index hoort bij de dichtstbijzijnde projectmap
    # erboven. Eerder liep de app daarvoor de ouders af van élke gemeten map
    # (tienduizenden paden, elk met zijn eigen dirname); nu haalt hij per
    # projectmap alleen de mappen eronder op — een bereik op de padenindex, dus
    # een paar duizend rijen in plaats van zestigduizend. Diepste projectmap
    # eerst, zodat een map in een geneste projectmap bij de binnenste hoort en
    # niet dubbel meetelt. Uitkomst blijft precies hetzelfde.
    seen: set[str] = set()
    for base in sorted(groups, key=len, reverse=True):
        prefix = base if base.endswith(os.sep) else base + os.sep
        group = groups[base]
        for path, size, files, audio_size, audio_files in conn.execute(
            "SELECT path, size, files, audio_size, audio_files FROM folders "
            "WHERE path = ? OR (path >= ? AND path < ?)",
            (base, prefix, prefix + "\uffff"),
        ):
            if path in seen:
                continue
            seen.add(path)
            group["size"] += size
            group["files"] += files
            group["audio_size"] += audio_size
            group["audio_files"] += audio_files

    labels = {
        row["id"]: _label_dict(row) for row in conn.execute("SELECT id, name, color FROM labels")
    }
    items = []
    for group in groups.values():
        path = group["path"]
        root = group["root"]
        if search and search not in path.casefold():
            continue
        rel = path[len(root) + 1:] if path.startswith(root.rstrip(os.sep) + os.sep) else path
        items.append({
            "path": path,
            "root": root,
            "rel": rel,
            "name": os.path.basename(path) or rel or path,
            "projects": group["projects"],
            "unique": len(group["contents"]),
            "size": group["size"],
            "files": group["files"],
            "audio_size": group["audio_size"],
            "audio_files": group["audio_files"],
            "mtime": group["mtime"],
            "labels": [
                {**labels[label_id], "count": count}
                for label_id, count in sorted(
                    group["labels"].items(), key=lambda pair: -pair[1]
                )
                if label_id in labels
            ],
        })

    sort = str(params.get("sort") or "size")
    if sort == "name":
        items.sort(key=lambda item: item["rel"].casefold())
    elif sort == "audio":
        items.sort(key=lambda item: (-item["audio_size"], item["rel"].casefold()))
    elif sort == "projects":
        items.sort(key=lambda item: (-item["projects"], item["rel"].casefold()))
    elif sort == "recent":
        items.sort(key=lambda item: (-item["mtime"], item["rel"].casefold()))
    else:
        items.sort(key=lambda item: (-item["size"], item["rel"].casefold()))

    measured = conn.execute(
        "SELECT COUNT(*) FROM folders WHERE size > 0 OR files > 0"
    ).fetchone()[0] > 0
    summary = {
        "folders": len(items),
        "projects": sum(item["projects"] for item in items),
        "bytes": sum(item["size"] for item in items),
        "audio_bytes": sum(item["audio_size"] for item in items),
        "files": sum(item["files"] for item in items),
        "measured": measured,
    }
    start = page * page_size
    return {
        "items": items[start:start + page_size],
        "total": len(items),
        "summary": summary,
        "page": page,
        "page_size": page_size,
    }


def get_project(conn: sqlite3.Connection, project_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        return None
    project = dict(row)
    project["favorite"] = bool(project["favorite"])
    project["plugins"] = [
        r["name"] for r in conn.execute(
            "SELECT name FROM plugins WHERE project_id = ? ORDER BY name COLLATE NOCASE", (project_id,)
        )
    ]
    project["samples"] = [
        dict(r) for r in conn.execute(
            "SELECT n.raw AS raw, s.status AS status, p.path AS resolved "
            "FROM samples s JOIN sample_names n ON n.id = s.name_id "
            "LEFT JOIN sample_paths p ON p.id = s.path_id "
            "WHERE s.project_id = ? ORDER BY n.raw", (project_id,)
        )
    ]
    project["preview_url"] = _preview_url(project)
    project["render_name"] = _render_name(project)
    project["label"] = _label_from_id(conn, project.get("label_id"))
    project["opens"] = int(project.get("opens") or 0)
    project["opens_since"] = max(
        0, project["opens"] - int(project.get("assessed_opens") or 0)
    )
    project["prompt_reason"] = assessment_reason(project)
    project["duplicates"] = []
    if project["hash"]:
        project["duplicates"] = [
            {"id": r["id"], "name": r["name"], "path": r["path"], "mtime": r["mtime"]}
            for r in conn.execute(
                "SELECT id, name, path, mtime FROM projects WHERE hash = ? AND id != ? "
                "ORDER BY mtime DESC",
                (project["hash"], project_id),
            )
        ]
    project.pop("scan_seen", None)
    return project


def set_render_link(db_path: str, project_id: int, path: str | None) -> dict | None:
    """Koppel een mp3/wav als render aan een project, of verwijder de koppeling.

    De render die de scan zelf naast het project vond blijft bewaard; de
    koppeling gaat er alleen voor. Zo kun je hem altijd weer loslaten.
    """
    target = None
    if path is not None and str(path).strip():
        target = clean_path(path)
        if not os.path.isfile(target):
            raise ValueError("that file is not on this disk")
        if os.path.splitext(target)[1].lower() not in AUDIO_EXTS:
            raise ValueError("choose an audio file (.mp3, .wav, .aiff, .flac, …)")
    with session(db_path) as conn:
        row = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE projects SET linked_render = ? WHERE id = ?", (target, project_id)
        )
        conn.commit()
        return get_project(conn, project_id)


# --------------------------------------------------------------------------
# scanner
# --------------------------------------------------------------------------

def _hash_file(path: str) -> str | None:
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _logic_bundle_stat(path: str) -> tuple[int, float] | None:
    """Grootte en mtime van een Logic-bundel via het ProjectData-bestand.

    De map zelf heeft geen bruikbare grootte; ProjectData verandert zodra er
    in Logic wordt opgeslagen, dus dat is de beste maat voor "gewijzigd".
    """
    for parts in (("Alternatives", "000", "ProjectData"), ("ProjectData",)):
        try:
            info = os.stat(os.path.join(path, *parts))
        except OSError:
            continue
        return info.st_size, info.st_mtime
    try:
        info = os.stat(path)
    except OSError:
        return None
    return 0, info.st_mtime


def _category_for(root: str, path: str) -> str:
    try:
        rel = os.path.relpath(path, root)
    except ValueError:
        return os.path.basename(root)
    parts = rel.split(os.sep)
    if len(parts) > 1 and parts[0] not in ("", "."):
        return parts[0]
    return os.path.basename(root.rstrip(os.sep)) or root


def _sample_basename(raw: str) -> str:
    return os.path.basename(raw.replace("\\", "/")).strip().casefold()


def _sample_token(raw: str) -> tuple[str, str] | None:
    """Splits “%FLStudioUserData%/Projects/x” in token en rest."""
    normalized = raw.replace("\\", "/")
    if not normalized.startswith("%"):
        return None
    end = normalized.find("%", 1)
    if end < 0:
        return None
    return normalized[: end + 1].casefold(), normalized[end + 1:].lstrip("/")


def fl_user_data_dir(project_dir: str) -> str | None:
    """De FL Studio-gebruikersmap: het deel vóór de map “Projects”.

    Projecten staan in ``<gebruikersmap>/Projects/<naam>/`` en samples in
    ``%FLStudioUserData%/Projects/<naam>/Audio/…``. Uit het pad van het project
    is die gebruikersmap dus af te leiden, ook op een share.
    """
    normalized = project_dir.replace("\\", "/").rstrip("/")
    lowered = normalized.casefold()
    marker = "/projects/"
    index = lowered.rfind(marker)
    if index >= 0:
        return normalized[:index] or "/"
    if lowered.endswith(marker.rstrip("/")):
        return normalized[: -len(marker.rstrip("/"))] or "/"
    return None


def _expand_sample_tokens(raw: str, project_dir: str) -> str | None:
    """Vertaal een FL Studio-token naar een echt pad, of None als het niet kan."""
    parts = _sample_token(raw)
    if parts is None:
        return raw.replace("\\", "/")
    token, rest = parts
    if token in USER_DATA_TOKENS:
        base = fl_user_data_dir(project_dir)
        if base is None:
            return None
        return os.path.normpath(os.path.join(base, rest)) if rest else base
    return None


def _mapped_path(raw: str, mappings: list[dict]) -> str | None:
    normalized = raw.replace("\\", "/")
    lowered = normalized.casefold()
    for mapping in mappings:
        prefix = str(mapping["from"]).replace("\\", "/").rstrip("/")
        if not prefix:
            continue
        if lowered == prefix.casefold() or lowered.startswith(prefix.casefold() + "/"):
            remainder = normalized[len(prefix):].lstrip("/")
            target = os.path.join(mapping["to"], remainder) if remainder else mapping["to"]
            if os.path.isfile(target):
                return target
    return None


def sample_needs_dir(raw: str) -> bool:
    """True als een sample pas te vinden is met de map van het project erbij.

    Alleen relatieve verwijzingen (en dan geen factory-sample) hangen van de
    projectmap af; de rest lost overal hetzelfde op en hoeft maar één keer
    berekend te worden.
    """
    lowered = raw.casefold()
    if any(token in lowered for token in FACTORY_TOKENS):
        return False
    parts = _sample_token(raw)
    if parts is not None:
        # De gebruikersmap hangt af van waar het project staat.
        return parts[0] in USER_DATA_TOKENS
    normalized = raw.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) > 1 and normalized[1] == ":"):
        return False
    return True


def resolve_sample(raw: str, project_dir: str, mappings: list[dict],
                   audio_index: dict[str, str]) -> tuple[str, str | None]:
    """Return (status, resolved path). status is ok / missing / factory."""
    lowered = raw.casefold()
    if any(token in lowered for token in FACTORY_TOKENS):
        return "factory", None
    expanded = _expand_sample_tokens(raw, project_dir)
    if expanded and os.path.isfile(expanded):
        return "ok", expanded
    mapped = _mapped_path(raw, mappings)
    if mapped:
        return "ok", mapped
    normalized = expanded if expanded is not None else raw.replace("\\", "/")
    if not normalized.startswith("/"):
        candidate = os.path.normpath(os.path.join(project_dir, normalized))
        if os.path.isfile(candidate):
            return "ok", candidate
    elif os.path.isfile(normalized):
        return "ok", normalized
    found = audio_index.get(_sample_basename(raw))
    if found:
        return "ok", found
    return "missing", None


SAMPLE_LINKS_KEY = "sample_links"
SAMPLE_LINK_LIMIT = 400
SAMPLE_ID_CHUNK = 400


def _meta_json(conn: sqlite3.Connection, key: str, default):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    try:
        return json.loads(row["value"])
    except (TypeError, ValueError):
        return default


def _meta_store(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def linked_samples(conn: sqlite3.Connection) -> dict[str, str]:
    """Door de gebruiker gekoppelde samples, per bestandsnaam (kleine letters)."""
    data = _meta_json(conn, SAMPLE_LINKS_KEY, {})
    if not isinstance(data, dict):
        return {}
    links: dict[str, str] = {}
    for key, value in data.items():
        if isinstance(key, str) and isinstance(value, str) and value:
            links[key.casefold()] = value
    return links


def _projects_with_missing(conn: sqlite3.Connection, name_ids: list[int]) -> int:
    """Tel de projecten die minstens één van deze samplenamen missen."""
    found: set[int] = set()
    for start in range(0, len(name_ids), SAMPLE_ID_CHUNK):
        chunk = name_ids[start:start + SAMPLE_ID_CHUNK]
        rows = conn.execute(
            "SELECT DISTINCT project_id FROM samples "
            "WHERE status = 'missing' AND name_id IN ("
            + ",".join("?" * len(chunk)) + ")",
            chunk,
        ).fetchall()
        found.update(row["project_id"] for row in rows)
    return len(found)


def missing_samples(conn: sqlite3.Connection, query: str = "",
                    limit: int = SAMPLE_LINK_LIMIT) -> dict:
    """Ontbrekende samples gegroepeerd op naam, met hun koppeling.

    Eén regel per samplenaam: “kick_01.wav ontbreekt in 40 projecten”. Dat is
    de eenheid waarin je iets kunt oplossen, niet de 2.543 losse verwijzingen.
    """
    needle = str(query or "").strip().casefold()
    rows = conn.execute(
        """
        SELECT n.id AS id, n.raw AS name, COUNT(*) AS projects
        FROM samples s JOIN sample_names n ON n.id = s.name_id
        WHERE s.status = 'missing'
        GROUP BY n.id
        ORDER BY projects DESC, n.raw COLLATE NOCASE
        """
    ).fetchall()
    links = linked_samples(conn)
    entries: list[dict] = []
    for row in rows:
        file_key = _sample_basename(row["name"])
        if needle and needle not in file_key:
            continue
        entries.append({
            "id": row["id"],
            "name": row["name"],
            "file": os.path.basename(row["name"].replace("\\", "/")),
            "projects": row["projects"],
            "link": links.get(file_key) or "",
        })
    # Geraakte projecten, niet het aantal verwijzingen: één project dat tien
    # samples mist is één project.
    affected = _projects_with_missing(conn, [entry["id"] for entry in entries])
    try:
        limit = max(1, min(int(limit), 2000))
    except (TypeError, ValueError):
        limit = SAMPLE_LINK_LIMIT
    return {
        "names": entries[:limit],
        "total": len(entries),
        "shown": min(len(entries), limit),
        "projects": affected,
        "linked": sum(1 for entry in entries if entry["link"]),
    }


def _missing_name_ids(conn: sqlite3.Connection) -> dict[str, tuple[int, str]]:
    """Ontbrekende samplenamen per bestandsnaam (kleine letters)."""
    return {
        _sample_basename(row["raw"]): (row["id"], row["raw"])
        for row in conn.execute(
            "SELECT n.id AS id, n.raw AS raw "
            "FROM sample_names n JOIN samples s ON s.name_id = n.id "
            "WHERE s.status = 'missing' GROUP BY n.id"
        )
    }


def _link_sample_files(conn: sqlite3.Connection, folder: str, wanted: str | None,
                       label: str = "") -> dict:
    """Koppel één bestandsnaam, of alles wat in de map past, in één keer.

    ``wanted=None`` betekent: loop de hele map door en koppel elke naam die nu
    ontbreekt. Zo lost één gekozen samplebibliotheek honderden projecten op.
    """
    folder = clean_path(folder)
    if not os.path.isdir(folder):
        raise ValueError("that folder is not available")

    files: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [item for item in dirnames if not item.startswith(".")]
        for filename in filenames:
            files.setdefault(filename.casefold(), os.path.join(dirpath, filename))
    if wanted is not None:
        if wanted not in files:
            raise ValueError(f'no file named “{label}” in that folder')
        files = {wanted: files[wanted]}

    pending = _missing_name_ids(conn)
    matches = {key: path for key, path in sorted(files.items()) if key in pending}
    if not matches:
        if wanted is None:
            raise ValueError("none of the missing samples are in that folder")
        raise ValueError(f"“{label}” is not missing in any project any more")

    # In één keer opzoeken welke projecten deze namen missen; per naam queryen
    # is op een grote index onnodig werk.
    name_ids = [pending[key][0] for key in matches]
    projects_by_name: dict[int, list[int]] = {}
    for start in range(0, len(name_ids), SAMPLE_ID_CHUNK):
        chunk = name_ids[start:start + SAMPLE_ID_CHUNK]
        for row in conn.execute(
            "SELECT name_id, project_id FROM samples WHERE status = 'missing' "
            "AND name_id IN (" + ",".join("?" * len(chunk)) + ")",
            chunk,
        ):
            projects_by_name.setdefault(row["name_id"], []).append(row["project_id"])

    links = linked_samples(conn)
    path_ids: dict[str, int] = {}
    touched: set[int] = set()
    linked: list[dict] = []
    with conn:
        for key, path in matches.items():
            name_id, raw = pending[key]
            project_ids = projects_by_name.get(name_id) or []
            if not project_ids:
                continue
            if path not in path_ids:
                conn.execute("INSERT OR IGNORE INTO sample_paths(path) VALUES(?)", (path,))
                path_ids[path] = conn.execute(
                    "SELECT id FROM sample_paths WHERE path = ?", (path,)
                ).fetchone()["id"]
            conn.execute(
                "UPDATE samples SET status = 'ok', path_id = ? "
                "WHERE name_id = ? AND status = 'missing'",
                (path_ids[path], name_id),
            )
            touched.update(project_ids)
            links[key] = path
            linked.append({"name": raw, "path": path, "projects": len(project_ids)})
        for project_id in touched:
            conn.execute(
                "UPDATE projects SET samples_missing = ("
                "SELECT COUNT(*) FROM samples s "
                "WHERE s.project_id = projects.id AND s.status = 'missing') "
                "WHERE id = ?",
                (project_id,),
            )
        _meta_store(conn, SAMPLE_LINKS_KEY, links)
    return {
        "folder": folder,
        "linked": linked,
        "names": len(linked),
        "projects": len(touched),
    }


def link_sample_folder(conn: sqlite3.Connection, name: str, folder: str) -> dict:
    """Koppel één ontbrekende samplenaam aan een map.

    Elk bestand in de map (en zijn submappen) met dezelfde bestandsnaam wordt
    gekoppeld, en de koppeling blijft in de index staan zodat een volgende scan
    het bestand meteen vindt. Een koppeling raakt alleen rijen die nu op
    “missing” staan: wat al gevonden was blijft waar het is.
    """
    original = os.path.basename(str(name or "").replace("\\", "/")).strip()
    if not original:
        raise ValueError("a sample name is required")
    return _link_sample_files(conn, folder, original.casefold(), original)


def link_sample_folder_all(conn: sqlite3.Connection, folder: str) -> dict:
    """Koppel in één keer elke ontbrekende naam die in deze map staat."""
    return _link_sample_files(conn, folder, None)


def skip_dir_name(name: str) -> bool:
    """Mappen die nooit FL Studio-projecten bevatten en scans enorm vertragen."""
    if name.startswith("."):
        return True
    if name in SKIP_DIR_NAMES:
        return True
    return name.casefold().endswith(SKIP_DIR_SUFFIXES)


def skip_system_dir(dirpath: str, name: str) -> bool:
    """Systeemmappen in een gebruikersmap die nooit projecten bevatten.

    Staat de projectmap op de schijf van een Mac (bijvoorbeeld via een
    gedeelde schijf), dan levert ~/Library duizenden leesfouten op
    (Library/Accounts, Library/AppleMediaServices) en duurt de scan er
    onnodig lang door. Alleen binnen een gebruikersmap overslaan, zodat een
    projectmap die toevallig "Library" heet gewoon gescand blijft.
    """
    if name not in {"Library", "System", "Applications"}:
        return False
    parent = os.path.basename(os.path.dirname(os.path.normpath(dirpath)))
    return parent in {"Users", "home"}


def looks_like_os_volume(path: str) -> bool:
    """True voor de hoofdmap van een systeemschijf (macOS/Windows/Linux)."""
    try:
        with os.scandir(path) as iterator:
            names = {entry.name for entry in iterator if entry.is_dir(follow_symlinks=False)}
    except OSError:
        return False
    if len(names & {"Applications", "Library", "System", "usr"}) >= 3:
        return True
    return bool({"Windows", "Program Files", "Program Files (x86)"} <= names)


def _measure_folder(dirpath: str, filenames: list[str], walk_error) -> tuple[dict, dict]:
    """Som van de bestanden direct in deze map, inclusief audio."""
    size = files = audio_size = audio_files = 0
    stats: dict[str, os.stat_result] = {}
    for name in filenames:
        full = os.path.join(dirpath, name)
        try:
            info = os.stat(full, follow_symlinks=False)
        except OSError as exc:
            walk_error(exc)
            continue
        stats[name] = info
        if not stat_module.S_ISREG(info.st_mode):
            continue
        size += info.st_size
        files += 1
        if os.path.splitext(name)[1].lower() in AUDIO_EXTS:
            audio_size += info.st_size
            audio_files += 1
    return {
        "path": dirpath,
        "size": size,
        "files": files,
        "audio_size": audio_size,
        "audio_files": audio_files,
    }, stats


# Een treffer die de walk al heeft gevonden, nog vóór het lezen van het
# projectbestand. scanned_at blijft NULL, zodat de leesfase hem alsnog vult;
# een afgebroken scan laat dus geen half geïndexeerd project achter.
PROJECT_STUB_SQL = """
INSERT INTO projects
    (path, kind, root, name, dir, size, mtime, preview, preview_mtime,
     category, scanned_at, scan_seen)
VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
ON CONFLICT(path) DO NOTHING
"""

FOLDER_UPSERT = """
INSERT INTO folders(path, root, size, files, audio_size, audio_files, updated_at)
VALUES(?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(path) DO UPDATE SET
    root = excluded.root, size = excluded.size, files = excluded.files,
    audio_size = excluded.audio_size, audio_files = excluded.audio_files,
    updated_at = excluded.updated_at
"""


def collect_folder_sizes(db_path: str, update=None, cancelled=None, speed=None) -> dict:
    """Meet per map de bestandsgroottes, zonder FLP's opnieuw te parsen.

    Dit is de snelle variant voor een index die al gescand is: alleen een walk
    en stat per bestand. Bij leesfouten of een onvolledige walk blijven de
    oude maten van die root staan.
    """
    update = update or (lambda **kwargs: None)
    cancelled = cancelled or (lambda: False)
    pace = ScanPace(
        speed if speed is not None else SCAN_SPEED_DEFAULT,
        refresh=None if speed is not None else (lambda: read_scan_speed(db_path)),
    )
    init_db(db_path)
    with session(db_path) as conn:
        roots = get_settings(conn)["roots"]
    if not roots:
        return {
            "dirs": 0, "files": 0, "errors": ["No folders configured."], "missing_roots": [],
        }

    errors = ErrorLog()
    missing: list[str] = []
    total_dirs = total_files = 0

    def walk_error(exc: OSError) -> None:
        errors.add_os(exc)

    for root in roots:
        if not os.path.isdir(root):
            errors.add(root, "folder not reachable (is the share mounted?)")
            missing.append(root)
            continue
        errors_before = errors.count
        rows: list[tuple] = []
        interrupted = False
        volume = looks_like_os_volume(root)
        for dirpath, dirnames, filenames in os.walk(
            root, onerror=walk_error, followlinks=False
        ):
            pace.refresh()
            pace.pause()
            at_volume_root = volume and os.path.normpath(dirpath) == os.path.normpath(root)
            dirnames[:] = sorted(
                d for d in dirnames
                if not d.startswith(".")
                and not skip_system_dir(dirpath, d)
                and not (at_volume_root and d in OS_VOLUME_DIRS)
            )
            measured, _ = _measure_folder(dirpath, filenames, walk_error)
            rows.append((
                measured["path"], root, measured["size"], measured["files"],
                measured["audio_size"], measured["audio_files"], time.time(),
            ))
            total_dirs += 1
            total_files += measured["files"]
            if total_dirs % 20 == 0:
                update(
                    phase="measuring sizes",
                    dirs_seen=total_dirs,
                    files_seen=total_files,
                    current=dirpath,
                )
            if cancelled():
                interrupted = True
                break
        complete = not interrupted and errors.count == errors_before
        # Alleen een volledige, foutloze walk vervangt de maten van deze root.
        # Bij een half bereikbare share blijven de oude groottes staan, net als
        # bij de projectindex zelf.
        if complete:
            with session(db_path) as conn:
                conn.execute("DELETE FROM folders WHERE root = ?", (root,))
                conn.executemany(FOLDER_UPSERT, rows)
                conn.commit()
        update(
            phase="measuring sizes",
            dirs_seen=total_dirs,
            files_seen=total_files,
            root_errors=errors.entries(),
        )
        if interrupted:
            break
    return {
        "dirs": total_dirs, "files": total_files, "errors": errors.entries(),
        "missing_roots": missing,
    }


AUDIO_UPSERT = """
INSERT INTO audio_files(path, root, dir, name, size, mtime, duration, format, scanned_at)
VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(path) DO UPDATE SET
    root = excluded.root, dir = excluded.dir, name = excluded.name,
    size = excluded.size, mtime = excluded.mtime, duration = excluded.duration,
    format = excluded.format, scanned_at = excluded.scanned_at
"""


def measure_audio_parallel(entries, pace, cancelled, update, progress):
    """Meet de duur van de wachtende bestanden in één map met meerdere lezers.

    De resultaten komen op de plek van het bestand in ``entries`` terecht,
    zodat de volgorde niet afhangt van wie als eerste klaar is. Geeft het
    aantal gemeten bestanden en of de scan gestopt is terug.
    """
    todo = [
        index for index, entry in enumerate(entries)
        if entry[4] is None and entry[5] is None
    ]
    done = 0
    stride = 32
    for start in range(0, len(todo), stride):
        if cancelled():
            return done, True
        pace.refresh()
        chunk = todo[start:start + stride]
        readers = max(1, pace.readers)
        if readers == 1:
            for index in chunk:
                if cancelled():
                    return done, True
                pace.pause()
                duration, fmt = audio_meta.measure(entries[index][0], entries[index][2])
                entries[index][4] = duration
                entries[index][5] = fmt
                done += 1
        else:
            def job(index):
                pace.pause()
                return index, audio_meta.measure(entries[index][0], entries[index][2])

            with ThreadPoolExecutor(max_workers=readers) as pool:
                futures = [pool.submit(job, index) for index in chunk]
                for future in as_completed(futures):
                    index, (duration, fmt) = future.result()
                    entries[index][4] = duration
                    entries[index][5] = fmt
                    done += 1
                    dirs, total = progress()
                    update(
                        phase="measuring audio",
                        dirs_seen=dirs,
                        files_seen=total,
                        projects_seen=total,
                        current=entries[index][0],
                    )
    return done, cancelled()


def collect_audio(db_path: str, update=None, cancelled=None, speed=None) -> dict:
    """Indexeer mp3- en wav-bestanden in de projectmappen, met hun lengte.

    De duur wordt maar één keer gelezen: zolang grootte en mtime gelijk blijven
    komt de waarde uit de index. Zo is een tweede scan over een netwerkshare
    alleen een walk en wat stat-aanroepen.

    ``speed`` komt uit de instellingen: boven 1 meet de scanner meerdere
    bestanden tegelijk, onder 1 wacht hij tussen bestanden zodat afspelen en
    andere programma's voorrang houden. Zonder ``speed`` wordt de instelling
    tijdens de scan gevolgd (hooguit elke 1,5 seconde).
    """
    update = update or (lambda **kwargs: None)
    cancelled = cancelled or (lambda: False)
    pace = ScanPace(
        speed if speed is not None else SCAN_SPEED_DEFAULT,
        refresh=None if speed is not None else (lambda: read_scan_speed(db_path)),
    )
    init_db(db_path)
    with session(db_path) as conn:
        roots = get_settings(conn)["roots"]
        cache = {
            row["path"]: (row["size"], row["mtime"], row["duration"], row["format"])
            for row in conn.execute(
                "SELECT path, size, mtime, duration, format FROM audio_files"
            )
        }
    if not roots:
        return {
            "files": 0, "measured": 0, "errors": ["No folders configured."],
            "missing_roots": [],
        }

    errors = ErrorLog()
    missing: list[str] = []
    total = measured = dirs = 0
    # Meteen de juiste fase, zodat de balk niet op “starten” blijft staan
    # terwijl de eerste map nog doorlopen wordt.
    update(phase="measuring audio", dirs_seen=0, files_seen=0, projects_seen=0, current="")

    def walk_error(exc: OSError) -> None:
        errors.add_os(exc)

    for root in roots:
        if not os.path.isdir(root):
            errors.add(root, "folder not reachable (is the share mounted?)")
            missing.append(root)
            continue
        errors_before = errors.count
        rows: list[tuple] = []
        interrupted = False
        volume = looks_like_os_volume(root)
        for dirpath, dirnames, filenames in os.walk(
            root, onerror=walk_error, followlinks=False
        ):
            at_volume_root = volume and os.path.normpath(dirpath) == os.path.normpath(root)
            dirnames[:] = sorted(
                d for d in dirnames
                if not skip_dir_name(d)
                and not skip_system_dir(dirpath, d)
                and not (at_volume_root and d in OS_VOLUME_DIRS)
                and not d.lower().endswith(LOGIC_BUNDLE_EXT)
            )
            dirs += 1
            pace.refresh()
            update(
                phase="measuring audio",
                dirs_seen=dirs,
                files_seen=total,
                projects_seen=total,
                current=dirpath,
            )
            entries: list[list] = []
            for name in filenames:
                ext = os.path.splitext(name)[1].lower()
                if ext not in AUDIO_SCAN_EXTS:
                    continue
                path = os.path.join(dirpath, name)
                try:
                    info = os.lstat(path)
                except OSError as exc:
                    walk_error(exc)
                    continue
                if not stat_module.S_ISREG(info.st_mode):
                    continue
                cached = cache.get(path)
                if cached and cached[0] == info.st_size and cached[1] == info.st_mtime:
                    entries.append([
                        path, name, info.st_size, info.st_mtime, cached[2], cached[3],
                    ])
                else:
                    entries.append([path, name, info.st_size, info.st_mtime, None, None])
            dir_rows: list[tuple] = []
            if pace.readers > 1:
                total += len(entries)
                count, interrupted = measure_audio_parallel(
                    entries, pace, cancelled, update, lambda: (dirs, total),
                )
                measured += count
                dir_rows = [
                    (path, root, dirpath, name, size, mtime, duration, fmt, time.time())
                    for path, name, size, mtime, duration, fmt in entries
                    if duration is not None or fmt is not None
                ]
            else:
                for path, name, size, mtime, duration, fmt in entries:
                    if duration is None and fmt is None:
                        # Ook binnen één grote map de ingestelde snelheid volgen;
                        # refresh leest de instelling hooguit elke 1,5 seconde.
                        pace.refresh()
                        pace.pause()
                        duration, fmt = audio_meta.measure(path, size)
                        measured += 1
                    row = (
                        path, root, dirpath, name, size, mtime, duration, fmt,
                        time.time(),
                    )
                    dir_rows.append(row)
                    total += 1
                    # Per bestand, niet pas na de map: de balk laat dan zien
                    # waar de scanner is, ook in een map met duizenden samples.
                    update(
                        phase="measuring audio",
                        dirs_seen=dirs,
                        files_seen=total,
                        projects_seen=total,
                        current=path,
                    )
                    if cancelled():
                        interrupted = True
                        break
            if dir_rows:
                rows.extend(dir_rows)
                update(
                    phase="measuring audio",
                    dirs_seen=dirs,
                    files_seen=total,
                    projects_seen=total,
                    current=dir_rows[-1][0],
                )
            # Wat in deze map gemeten is meteen bewaren: de audiolijst groeit
            # dan tijdens de scan, in plaats van pas na de hele share.
            if dir_rows:
                with session(db_path) as conn:
                    conn.executemany(AUDIO_UPSERT, [tuple(row) for row in dir_rows])
                    conn.commit()
            if interrupted:
                break
        complete = not interrupted and errors.count == errors_before
        # Net als bij de mapgroottes: alleen een volledige, foutloze walk
        # vervangt de rijen van deze root.
        if complete:
            with session(db_path) as conn:
                conn.execute("DELETE FROM audio_files WHERE root = ?", (root,))
                conn.executemany(AUDIO_UPSERT, rows)
                conn.commit()
        update(
            phase="measuring audio",
            dirs_seen=dirs,
            files_seen=total,
            projects_seen=total,
            root_errors=errors.entries(),
        )
        if interrupted:
            break
    return {
        "files": total, "measured": measured, "errors": errors.entries(),
        "missing_roots": missing,
    }


def audio_summary(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        """
        SELECT COUNT(*) AS total,
               COUNT(duration) AS known,
               MAX(duration) AS longest,
               MAX(size) AS biggest,
               MAX(scanned_at) AS scanned_at
        FROM audio_files
        """
    ).fetchone()
    return {
        "total": row["total"] or 0,
        "known": row["known"] or 0,
        "unknown": (row["total"] or 0) - (row["known"] or 0),
        "longest": row["longest"],
        "biggest": row["biggest"] or 0,
        "scanned_at": row["scanned_at"],
    }


def query_audio(conn: sqlite3.Connection, params: dict) -> dict:
    """Audio vanaf een minimale lengte, langste eerst."""
    try:
        minimum = max(0.0, float(params.get("min_duration") or 0))
    except (TypeError, ValueError):
        minimum = 0.0
    try:
        page = max(0, int(params.get("page") or 0))
    except (TypeError, ValueError):
        page = 0
    try:
        page_size = min(200, max(1, int(params.get("page_size") or PAGE_SIZE)))
    except (TypeError, ValueError):
        page_size = PAGE_SIZE

    where = "duration IS NOT NULL AND duration >= ?"
    total = conn.execute(
        f"SELECT COUNT(*) FROM audio_files WHERE {where}", (minimum,)
    ).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT id, path, root, dir, name, size, mtime, duration, format
        FROM audio_files WHERE {where}
        ORDER BY duration DESC, name COLLATE NOCASE ASC
        LIMIT ? OFFSET ?
        """,
        (minimum, page_size, page * page_size),
    ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        try:
            item["rel"] = os.path.relpath(item["path"], item["root"])
        except ValueError:
            item["rel"] = item["path"]
        items.append(item)
    summary = audio_summary(conn)
    summary["matching"] = total
    summary["shorter"] = summary["known"] - total if minimum > 0 else 0
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "min_duration": minimum,
        "summary": summary,
    }


class ErrorLog:
    """Houdt leesfouten klein: per reden één regel met aantal en een voorbeeld.

    Een half bereikbare share levert duizenden dezelfde fouten op, één per
    bestand. Die gingen allemaal de scanstatus in, en dus bij elke pol naar de
    browser. Hier wordt per reden geteld, met het eerste pad als voorbeeld, en
    blijft de lijst begrensd. ``count`` telt elke melding, zodat de scan nog
    steeds weet of een root schoon gewandeld is.
    """

    MAX_GROUPS = 12

    def __init__(self) -> None:
        self._groups: dict[str, dict] = {}
        self.count = 0

    def add(self, path: str, reason: str) -> None:
        self.count += 1
        group = self._groups.setdefault(reason, {"count": 0, "path": path})
        group["count"] += 1

    def add_os(self, exc: OSError) -> None:
        self.add(str(exc.filename or ""), str(exc.strerror or exc))

    def entries(self) -> list[str]:
        lines: list[str] = []
        for reason, group in self._groups.items():
            times = group["count"]
            if times == 1:
                lines.append(f"{group['path']}: {reason}" if group["path"] else reason)
            elif group["path"]:
                lines.append(f"{times}× {reason} (e.g. {group['path']})")
            else:
                lines.append(f"{times}× {reason}")
        if len(lines) > self.MAX_GROUPS:
            rest = len(lines) - self.MAX_GROUPS
            lines = lines[: self.MAX_GROUPS]
            lines.append(f"… and {rest} other kinds of read errors")
        return lines


class Scanner:
    """Runs scans in a background thread and exposes progress."""

    def __init__(self, db_path: str, speed=None):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_progress = 0.0
        self._fixed_speed = speed
        self._pace = ScanPace(speed if speed is not None else SCAN_SPEED_DEFAULT)
        self._state = {
            "running": False,
            "stopping": False,
            "phase": "idle",
            "current": "",
            "dirs_seen": 0,
            "files_seen": 0,
            "projects_seen": 0,
            "projects_new": 0,
            "projects_parsed": 0,
            "projects_total": 0,
            "root_errors": [],
            "missing_roots": [],
            "started_at": None,
            "finished_at": None,
            "error": None,
        }

    def status(self) -> dict:
        with self._lock:
            state = dict(self._state)
            state["root_errors"] = list(state["root_errors"])
            state["missing_roots"] = list(state["missing_roots"])
        return state

    def start(self) -> bool:
        with self._lock:
            if self._state["running"]:
                return False
            self._cancel.clear()
            self._state = {
                "running": True,
                "stopping": False,
                "phase": "starting",
                "current": "",
                "dirs_seen": 0,
                "files_seen": 0,
                "projects_seen": 0,
                "projects_new": 0,
                "projects_parsed": 0,
                "projects_total": 0,
                "root_errors": [],
                "missing_roots": [],
                "started_at": time.time(),
                "finished_at": None,
                "error": None,
            }
            self._thread = threading.Thread(target=self._run, name="flp-scan", daemon=True)
            self._thread.start()
            return True

    def stop(self) -> bool:
        """Vraag de lopende scan te stoppen; wat al gevonden is wordt geïndexeerd."""
        with self._lock:
            if not self._state["running"]:
                return False
            self._cancel.set()
            self._state["stopping"] = True
            return True

    def _cancelled(self) -> bool:
        return self._cancel.is_set()

    def _update(self, **kwargs) -> None:
        with self._lock:
            self._state.update(kwargs)
        if kwargs.get("current") or "phase" in kwargs:
            self._last_progress = time.monotonic()

    def _progress(self, **kwargs) -> None:
        """Update ten hoogste vier keer per seconde, zodat een grote share de UI niet overspoelt."""
        now = time.monotonic()
        if now - self._last_progress < 0.25:
            return
        self._last_progress = now
        self._update(**kwargs)

    def _run(self) -> None:
        failed = False
        try:
            self._scan()
        except Exception as exc:  # noqa: BLE001 - surfaced through the API state
            failed = True
            self._update(phase="error", error=f"{exc.__class__.__name__}: {exc}")
        finally:
            if failed:
                phase = "error"
            elif self._cancelled():
                phase = "stopped"
            else:
                phase = "done"
            self._update(
                running=False,
                stopping=False,
                phase=phase,
                current="",
                finished_at=time.time(),
            )

    # -- the actual scan ---------------------------------------------------

    @staticmethod
    def _parse_project(candidate: dict) -> dict:
        """Lees één projectbestand; draait ook in een lezersthread."""
        if candidate["kind"] == "logic":
            meta = logic_parse.read_logic_project(candidate["path"], candidate["bundle"])
            return {
                "ok": True,
                "error": meta["error"],
                "title": meta["title"],
                "author": meta["author"],
                "genre": meta["genre"],
                "comments": None,
                "url": None,
                "version": None,
                "tempo": meta["tempo"],
                "ppq": None,
                "channels": None,
                "plugins": [],
                "samples": [],
            }
        return parse_flp(candidate["path"])

    def _read_projects(self, todo: list[dict]):
        """Geef (project, inhoud) in dezelfde volgorde terug, met de gekozen snelheid.

        Bij een snelheid boven 1 staan er meerdere lezers klaar; de resultaten
        worden op volgorde van de kandidaten doorgegeven, zodat de index en de
        voortgang niet afhangen van wie als eerste klaar is. Bij een snelheid
        onder 1 wacht de scanner tussen twee bestanden.
        """
        index = 0
        while index < len(todo):
            self._pace.refresh()
            readers = self._pace.readers
            batch = todo[index:index + max(16, readers * 8)]
            index += len(batch)
            if readers == 1:
                for candidate in batch:
                    if self._cancelled():
                        return
                    self._pace.pause()
                    yield candidate, self._parse_project(candidate)
                continue
            with ThreadPoolExecutor(max_workers=readers) as pool:
                futures = [pool.submit(self._parse_project, candidate) for candidate in batch]
                for candidate, future in zip(batch, futures):
                    if self._cancelled():
                        for pending in futures:
                            pending.cancel()
                        return
                    yield candidate, future.result()

    def _scan(self) -> None:
        started = time.time()
        scan_id = int(started * 1000)
        conn = connect(self.db_path)
        try:
            init_db(self.db_path)
            settings = get_settings(conn)
            roots = settings["roots"]
            sample_roots = settings["sample_roots"]
            mappings = settings["mappings"]
            index_samples = settings["index_samples"]
            if self._fixed_speed is None:
                self._pace = ScanPace(
                    settings["scan_speed"],
                    refresh=lambda: get_settings(conn)["scan_speed"],
                )
            if not roots:
                self._update(phase="done", error="No folders configured. Add a folder or share in Settings.")
                return

            # Momentopname van de index vóór deze scan. Nieuwe bestanden krijgen
            # tijdens de walk al een rij (zie PROJECT_STUB_SQL), zodat ze meteen
            # in de lijst staan; die rij heeft scanned_at = NULL en wordt in de
            # leesfase hieronder alsnog gevuld.
            previous = {
                row["path"]: row
                for row in conn.execute(
                    "SELECT id, path, size, mtime, hash, favorite, scanned_at FROM projects"
                )
            }
            new_count = 0

            audio_index: dict[str, str] = {}
            # Samples die je in Settings aan een map hebt gekoppeld, gelden bij
            # elke volgende scan als vindplaats, ook buiten de samplemappen.
            for linked_key, linked_path in linked_samples(conn).items():
                if os.path.isfile(linked_path):
                    audio_index.setdefault(linked_key, linked_path)
            candidates: list[dict] = []
            walked_roots: list[str] = []
            root_errors = ErrorLog()
            missing_roots: list[str] = []
            # Per root bijhouden of de walk schoon en compleet was. Alleen dan
            # mogen projecten die niet meer gevonden zijn uit de index verdwijnen.
            root_found: dict[str, int] = {}
            root_clean: dict[str, bool] = {}

            def walk_error(exc: OSError) -> None:
                root_errors.add_os(exc)
                self._update(root_errors=root_errors.entries())

            for root in roots:
                if not os.path.isdir(root):
                    root_errors.add(root, "folder not reachable (is the share mounted?)")
                    missing_roots.append(root)
                    self._update(
                        root_errors=root_errors.entries(),
                        missing_roots=list(missing_roots),
                    )
                    continue
                walked_roots.append(root)
                errors_before = root_errors.count
                files_seen = 0
                folder_rows: list[tuple] = []
                volume = looks_like_os_volume(root)
                for dirpath, dirnames, filenames in os.walk(root, onerror=walk_error, followlinks=False):
                    self._pace.refresh()
                    self._pace.pause()
                    candidate_mark = len(candidates)
                    at_volume_root = volume and os.path.normpath(dirpath) == os.path.normpath(root)
                    dirnames[:] = sorted(
                        d for d in dirnames
                        if not skip_dir_name(d)
                        and not skip_system_dir(dirpath, d)
                        and not (at_volume_root and d in OS_VOLUME_DIRS)
                    )
                    # Logic bewaart een project als bundel (een map). Die indexeren
                    # we als één project en lopen we niet in, want de media erin
                    # horen bij dat project.
                    bundles = [d for d in dirnames if d.lower().endswith(LOGIC_BUNDLE_EXT)]
                    if bundles:
                        dirnames[:] = [d for d in dirnames if d not in bundles]
                    measured, file_stats = _measure_folder(dirpath, filenames, walk_error)
                    folder_rows.append((
                        measured["path"], root, measured["size"], measured["files"],
                        measured["audio_size"], measured["audio_files"], started,
                    ))
                    audio_by_stem: dict[str, str] = {}
                    for name in filenames:
                        stem, ext = os.path.splitext(name)
                        if ext.lower() not in AUDIO_EXTS:
                            continue
                        audio_by_stem.setdefault(stem.casefold(), os.path.join(dirpath, name))
                        if index_samples:
                            audio_index.setdefault(name.casefold(), os.path.join(dirpath, name))
                    for name in filenames:
                        lower = name.lower()
                        if lower.endswith(PROJECT_EXT):
                            kind = "flp"
                        elif lower.endswith(LOGIC_EXT):
                            kind = "logic"
                        else:
                            continue
                        info = file_stats.get(name)
                        if info is None:
                            continue  # stat mislukte hierboven al
                        path = os.path.join(dirpath, name)
                        stem = os.path.splitext(name)[0]
                        preview = audio_by_stem.get(stem.casefold())
                        preview_mtime = None
                        if preview:
                            preview_info = file_stats.get(os.path.basename(preview))
                            if preview_info is not None:
                                preview_mtime = preview_info.st_mtime
                            else:
                                preview = None
                        candidates.append({
                            "path": path,
                            "root": root,
                            "name": name,
                            "dir": dirpath,
                            "size": info.st_size,
                            "mtime": info.st_mtime,
                            "preview": preview,
                            "preview_mtime": preview_mtime,
                            "kind": kind,
                            "bundle": False,
                        })
                        files_seen += 1
                    for name in bundles:
                        path = os.path.join(dirpath, name)
                        info = _logic_bundle_stat(path)
                        if info is None:
                            continue  # bundel verdween tijdens de scan
                        preview = audio_by_stem.get(os.path.splitext(name)[0].casefold())
                        preview_mtime = None
                        if preview:
                            preview_info = file_stats.get(os.path.basename(preview))
                            if preview_info is not None:
                                preview_mtime = preview_info.st_mtime
                            else:
                                preview = None
                        candidates.append({
                            "path": path,
                            "root": root,
                            "name": name,
                            "dir": dirpath,
                            "size": info[0],
                            "mtime": info[1],
                            "preview": preview,
                            "preview_mtime": preview_mtime,
                            "kind": "logic",
                            "bundle": True,
                        })
                        files_seen += 1
                    # Nieuwe treffers meteen in de index zetten. Zo kun je al
                    # beginnen terwijl de rest van de share nog gescand wordt.
                    fresh = [
                        c for c in candidates[candidate_mark:]
                        if c["path"] not in previous
                    ]
                    if fresh:
                        with conn:
                            conn.executemany(
                                PROJECT_STUB_SQL,
                                [
                                    (
                                        c["path"], c["kind"], c["root"], c["name"],
                                        c["dir"], c["size"], c["mtime"],
                                        c["preview"], c["preview_mtime"],
                                        _category_for(c["root"], c["path"]), scan_id,
                                    )
                                    for c in fresh
                                ],
                            )
                        new_count += len(fresh)
                    if fresh or len(candidates) % 40 == 0:
                        self._update(
                            phase="scanning folders",
                            files_seen=len(candidates),
                            projects_seen=len(candidates),
                            projects_new=new_count,
                            current=dirpath,
                        )
                self._update(files_seen=len(candidates), projects_seen=len(candidates))
                root_found[root] = files_seen
                clean_root = root_errors.count == errors_before
                root_clean[root] = clean_root
                if folder_rows and clean_root:
                    with conn:
                        conn.execute("DELETE FROM folders WHERE root = ?", (root,))
                        conn.executemany(FOLDER_UPSERT, folder_rows)

            # Extra sample libraries outside the project roots.
            extra_sample_roots = [
                p for p in sample_roots
                if not any(p == r or p.startswith(r.rstrip(os.sep) + os.sep) for r in walked_roots)
            ]
            if index_samples:
                for sample_root in extra_sample_roots:
                    if not os.path.isdir(sample_root):
                        root_errors.add(sample_root, "sample folder not reachable")
                        continue
                    for dirpath, dirnames, filenames in os.walk(sample_root, onerror=walk_error, followlinks=False):
                        self._pace.refresh()
                        self._pace.pause()
                        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                        for name in filenames:
                            _, ext = os.path.splitext(name)
                            if ext.lower() in AUDIO_EXTS:
                                audio_index.setdefault(name.casefold(), os.path.join(dirpath, name))
                        if len(audio_index) % 500 == 0:
                            self._update(phase="scanning sample library", current=dirpath)
                self._update(phase="sample library scanned", current="")

            self._update(
                phase="comparing index",
                projects_total=len(candidates),
                projects_seen=len(candidates),
                root_errors=root_errors.entries(),
            )

            # Rijen van vóór de scan (zie hierboven); bestanden die niet
            # veranderd zijn worden niet opnieuw geparsed.
            parsed_count = 0
            unchanged_updates: list[tuple[int, int, str | None, float | None]] = []
            # Eén keer inlezen scheelt honderdduizenden losse opzoekvragen.
            names = IdCache(conn, "sample_names", "raw")
            paths = IdCache(conn, "sample_paths", "path")
            # Eerst bepalen wat er echt gelezen moet worden; de leesfase kan
            # daarna meerdere bestanden tegelijk aanpakken zonder de volgorde
            # van de index te veranderen.
            todo: list[dict] = []
            for candidate in candidates:
                prev = previous.get(candidate["path"])
                unchanged = (
                    prev is not None
                    and prev["scanned_at"] is not None
                    and prev["size"] == candidate["size"]
                    and abs(prev["mtime"] - candidate["mtime"]) < 1e-6
                )
                if unchanged:
                    unchanged_updates.append((
                        scan_id, candidate["preview_mtime"], candidate["preview"], prev["id"],
                    ))
                else:
                    todo.append(candidate)
            for candidate, parsed in self._read_projects(todo):
                path = candidate["path"]
                prev = previous.get(path)
                category = _category_for(candidate["root"], path)
                error = parsed["error"] if not parsed["ok"] else None
                with conn:
                    cur = conn.execute(
                        """
                        INSERT INTO projects
                            (path, kind, root, name, dir, size, mtime, title, author, genre, comments,
                             url, version, tempo, ppq, channels, category, preview, preview_mtime,
                             favorite, scanned_at, scan_seen, error)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                                COALESCE(?, 0), ?, ?, ?)
                        ON CONFLICT(path) DO UPDATE SET
                            kind = excluded.kind,
                            root = excluded.root, name = excluded.name, dir = excluded.dir,
                            size = excluded.size, mtime = excluded.mtime, title = excluded.title,
                            author = excluded.author, genre = excluded.genre,
                            comments = excluded.comments, url = excluded.url,
                            version = excluded.version, tempo = excluded.tempo,
                            ppq = excluded.ppq, channels = excluded.channels,
                            category = excluded.category, preview = excluded.preview,
                            preview_mtime = excluded.preview_mtime,
                            scanned_at = excluded.scanned_at, scan_seen = excluded.scan_seen,
                            error = excluded.error
                        RETURNING id
                        """,
                        (
                            path, candidate["kind"], candidate["root"], candidate["name"],
                            candidate["dir"], candidate["size"], candidate["mtime"],
                            parsed["title"], parsed["author"], parsed["genre"],
                            parsed["comments"], parsed["url"], parsed["version"],
                            parsed["tempo"], parsed["ppq"], parsed["channels"],
                            category, candidate["preview"], candidate["preview_mtime"],
                            prev["favorite"] if prev else 0,
                            started, scan_id, error,
                        ),
                    )
                    project_id = cur.fetchone()[0]
                    conn.execute("DELETE FROM plugins WHERE project_id = ?", (project_id,))
                    if parsed["plugins"]:
                        conn.executemany(
                            "INSERT OR IGNORE INTO plugins(project_id, name) VALUES(?, ?)",
                            [(project_id, name) for name in parsed["plugins"]],
                        )
                    existing_samples = {
                        row["raw"]: row
                        for row in conn.execute(
                            "SELECT n.raw AS raw, s.name_id AS name_id, s.status AS status, "
                            "s.path_id AS path_id "
                            "FROM samples s JOIN sample_names n ON n.id = s.name_id "
                            "WHERE s.project_id = ?",
                            (project_id,),
                        )
                    }
                    written: set[str] = set()
                    total = missing = 0
                    for raw in parsed["samples"]:
                        status, resolved = resolve_sample(raw, candidate["dir"], mappings, audio_index)
                        written.add(raw)
                        total += 1
                        if status == "missing":
                            missing += 1
                        name_id = names.get(raw)
                        path_id = paths.get(resolved)
                        old = existing_samples.get(raw)
                        if old is None:
                            conn.execute(
                                "INSERT OR REPLACE INTO samples(project_id, name_id, status, path_id) "
                                "VALUES(?, ?, ?, ?)",
                                (project_id, name_id, status, path_id),
                            )
                        elif old["status"] != status or old["path_id"] != path_id:
                            conn.execute(
                                "UPDATE samples SET status = ?, path_id = ? "
                                "WHERE project_id = ? AND name_id = ?",
                                (status, path_id, project_id, name_id),
                            )
                    if not parsed["ok"]:
                        conn.execute("DELETE FROM samples WHERE project_id = ?", (project_id,))
                    else:
                        for raw, old in existing_samples.items():
                            if raw not in written:
                                conn.execute(
                                    "DELETE FROM samples WHERE project_id = ? AND name_id = ?",
                                    (project_id, old["name_id"]),
                                )
                    conn.execute(
                        "UPDATE projects SET samples_total = ?, samples_missing = ? WHERE id = ?",
                        (total, missing, project_id),
                    )
                parsed_count += 1
                if parsed_count % 10 == 0 or parsed_count == len(todo):
                    self._update(
                        phase="reading projects",
                        projects_parsed=parsed_count,
                        current=path,
                    )

            if unchanged_updates:
                with conn:
                    conn.executemany(
                        "UPDATE projects SET scan_seen = ?, preview_mtime = ?, preview = ? WHERE id = ?",
                        unchanged_updates,
                    )

            # Duplicate detection: hash only sizes that occur more than once.
            by_size: dict[int, list[dict]] = {}
            for candidate in candidates:
                by_size.setdefault(candidate["size"], []).append(candidate)
            hash_updates: list[tuple[str | None, int]] = []
            hashed = 0
            colliding = {size: group for size, group in by_size.items() if len(group) > 1}
            for size, group in colliding.items():
                for candidate in group:
                    if candidate.get("kind") != "flp":
                        continue  # een bundel kun je niet hashen
                    prev = previous.get(candidate["path"])
                    unchanged = (
                        prev is not None
                        and prev["size"] == size
                        and abs(prev["mtime"] - candidate["mtime"]) < 1e-6
                    )
                    digest = prev["hash"] if unchanged and prev and prev["hash"] else None
                    if digest is None:
                        digest = _hash_file(candidate["path"])
                        hashed += 1
                    if digest:
                        with conn:
                            conn.execute("UPDATE projects SET hash = ? WHERE path = ?", (digest, candidate["path"]))
                        if hashed % 5 == 0:
                            self._update(phase="checking duplicates", current=candidate["path"])
            for candidate in candidates:
                if candidate["size"] not in colliding:
                    hash_updates.append((None, candidate["path"]))
            if hash_updates:
                with conn:
                    conn.executemany("UPDATE projects SET hash = ? WHERE path = ?", hash_updates)

            # Refresh sample statuses for unchanged projects as well: a sample
            # may have appeared/disappeared since the last scan.
            self._update(phase="checking samples")
            project_dirs = {
                row["id"]: row["dir"]
                for row in conn.execute("SELECT id, dir FROM projects WHERE scan_seen = ?", (scan_id,))
            }
            sample_rows = conn.execute(
                "SELECT s.project_id AS project_id, s.name_id AS name_id, "
                "n.raw AS raw, s.status AS status, p.path AS resolved "
                "FROM samples s JOIN sample_names n ON n.id = s.name_id "
                "LEFT JOIN sample_paths p ON p.id = s.path_id"
            ).fetchall()
            updates = []
            missing_by_project: dict[int, int] = {}
            resolved_cache: dict[tuple[str, str], tuple[str, str | None]] = {}
            for row in sample_rows:
                project_dir = project_dirs.get(row["project_id"])
                if project_dir is None:
                    continue
                # Dezelfde naam in dezelfde map levert altijd hetzelfde op; een
                # share met veel gedeelde samples wordt zo veel sneller na.
                key = (row["raw"], project_dir if sample_needs_dir(row["raw"]) else "")
                known = resolved_cache.get(key)
                if known is None:
                    known = resolve_sample(row["raw"], project_dir, mappings, audio_index)
                    resolved_cache[key] = known
                status, resolved = known
                if status == "missing":
                    missing_by_project[row["project_id"]] = missing_by_project.get(row["project_id"], 0) + 1
                if status != row["status"] or resolved != row["resolved"]:
                    updates.append(
                        (status, paths.get(resolved), row["project_id"], row["name_id"])
                    )
            with conn:
                if updates:
                    conn.executemany(
                        "UPDATE samples SET status = ?, path_id = ? "
                        "WHERE project_id = ? AND name_id = ?",
                        updates,
                    )
                for project_id in project_dirs:
                    conn.execute(
                        "UPDATE projects SET samples_missing = ? WHERE id = ?",
                        (missing_by_project.get(project_id, 0), project_id),
                    )

            # Mark the whole index as seen now, so "last scan" stays accurate
            # even when only unchanged files were visited.
            with conn:
                conn.execute("UPDATE projects SET scanned_at = ? WHERE scan_seen = ?", (started, scan_id))

            # Drop projects that vanished from a root we could actually walk.
            # Alleen veilig: een lege of half gelezen share mag de bestaande
            # index nooit wissen. Bij twijfel blijven de oude rijen staan en
            # verschijnt er een waarschuwing in de UI.
            prune_roots: list[str] = []
            with conn:
                for root in walked_roots:
                    found = root_found.get(root, 0)
                    if not root_clean.get(root, False):
                        root_errors.add(
                            root, "scan incomplete (read errors) - keeping the existing index"
                        )
                        continue
                    if found == 0:
                        existing = conn.execute(
                            "SELECT COUNT(*) FROM projects WHERE root = ?", (root,)
                        ).fetchone()[0]
                        if existing:
                            root_errors.add(
                                root, "no projects found - keeping the existing index "
                                "(is the share mounted?)"
                            )
                            continue
                    prune_roots.append(root)
                if prune_roots:
                    placeholders = ",".join("?" * len(prune_roots))
                    conn.execute(
                        f"DELETE FROM projects WHERE root IN ({placeholders}) "
                        "AND (scan_seen IS NULL OR scan_seen != ?)",
                        [*prune_roots, scan_id],
                    )

            self._update(
                root_errors=root_errors.entries(),
                missing_roots=missing_roots,
                projects_seen=len(candidates),
                projects_parsed=parsed_count,
                phase="done",
                current="",
            )
        finally:
            conn.close()


SOUND_QUERY_PREFIX = "?"


def is_sound_query_dir(name: str) -> bool:
    """Een map als ``?kick`` is een zoekopdracht naar sounds met "kick"."""
    if not name.startswith(SOUND_QUERY_PREFIX):
        return False
    return bool(name[len(SOUND_QUERY_PREFIX):].strip())


def sound_words(term: str) -> list[str]:
    return [word for word in re.split(r"\s+", term.strip()) if word]


def collect_sound_queries(db_path: str, update=None, cancelled=None, speed=None) -> dict:
    """Verzamel de mappen die als zoekterm dienen (?kick, ?808 bass, …).

    Alleen mappen, geen bestanden: dit is een walk zonder stat per bestand en
    dus veel sneller dan een projectscan. De gevonden termen komen in
    ``sound_queries``; de sounds-pagina zoekt daarmee in de audio-index.
    """
    update = update or (lambda **kwargs: None)
    cancelled = cancelled or (lambda: False)
    pace = ScanPace(
        speed if speed is not None else SCAN_SPEED_DEFAULT,
        refresh=None if speed is not None else (lambda: read_scan_speed(db_path)),
    )
    init_db(db_path)
    with session(db_path) as conn:
        settings = get_settings(conn)
        roots = list(settings["roots"]) + list(settings["sample_roots"])
    # Een map die al binnen een andere root valt hoeft niet nog eens.
    unique_roots: list[str] = []
    for root in roots:
        if any(root == other or root.startswith(other.rstrip(os.sep) + os.sep) for other in unique_roots):
            continue
        unique_roots.append(root)
    if not unique_roots:
        return {
            "queries": 0, "dirs": 0,
            "errors": ["No folders configured."], "missing_roots": [],
        }

    errors = ErrorLog()
    missing: list[str] = []
    total_dirs = 0
    found: dict[str, dict] = {}
    clean = True

    def walk_error(exc: OSError) -> None:
        errors.add_os(exc)

    for root in unique_roots:
        if not os.path.isdir(root):
            errors.add(root, "folder not reachable (is the share mounted?)")
            missing.append(root)
            clean = False
            continue
        volume = looks_like_os_volume(root)
        for dirpath, dirnames, _filenames in os.walk(root, onerror=walk_error, followlinks=False):
            pace.refresh()
            pace.pause()
            at_volume_root = volume and os.path.normpath(dirpath) == os.path.normpath(root)
            dirnames[:] = sorted(
                d for d in dirnames
                if not skip_dir_name(d)
                and not skip_system_dir(dirpath, d)
                and not (at_volume_root and d in OS_VOLUME_DIRS)
            )
            total_dirs += 1
            base = os.path.basename(os.path.normpath(dirpath))
            if is_sound_query_dir(base):
                term = base[len(SOUND_QUERY_PREFIX):].strip()
                found.setdefault(term.casefold(), {"term": term, "dir": dirpath})
            if total_dirs % 50 == 0:
                update(phase="scanning search folders", dirs_seen=total_dirs, current=dirpath)
            if cancelled():
                return {
                    "queries": len(found), "dirs": total_dirs,
                    "errors": errors.entries(), "missing_roots": missing,
                    "cancelled": True,
                }
    if errors.count:
        clean = False

    now = time.time()
    rows = [(item["term"], item["dir"], now) for item in found.values()]
    with session(db_path) as conn:
        with conn:
            if clean:
                # Volledig en foutloos gewandeld: wat verdwenen is mag weg.
                conn.execute("DELETE FROM sound_queries")
            conn.executemany(
                "INSERT INTO sound_queries(term, dir, seen_at) VALUES(?, ?, ?) "
                "ON CONFLICT(term) DO UPDATE SET dir = excluded.dir, seen_at = excluded.seen_at",
                rows,
            )
    return {
        "queries": len(rows), "dirs": total_dirs,
        "errors": errors.entries(), "missing_roots": missing,
    }


def query_sound_matches(conn: sqlite3.Connection, term: str,
                        page: int = 0, page_size: int = PAGE_SIZE) -> dict:
    """Sounds waarvan de naam alle woorden van de zoekterm bevat."""
    words = sound_words(term)
    if not words:
        return {"items": [], "total": 0, "term": term, "page": 0, "page_size": page_size}
    where = " AND ".join("LOWER(a.name) LIKE ?" for _ in words)
    args = [f"%{word.casefold()}%" for word in words]
    total = conn.execute(
        f"SELECT COUNT(*) FROM audio_files a WHERE {where}", args
    ).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT a.id, a.path, a.root, a.dir, a.name, a.size, a.mtime, a.duration, a.format
        FROM audio_files a WHERE {where}
        ORDER BY (LOWER(a.name) LIKE ?) DESC, LENGTH(a.name) ASC, a.name COLLATE NOCASE ASC
        LIMIT ? OFFSET ?
        """,
        [*args, f"{term.strip().casefold()}%", page_size, page * page_size],
    ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        try:
            item["rel"] = os.path.relpath(item["path"], item["root"])
        except ValueError:
            item["rel"] = item["path"]
        items.append(item)
    return {
        "items": items, "total": total, "term": term,
        "page": page, "page_size": page_size,
    }


def sound_queries_overview(conn: sqlite3.Connection, preview: int = 6) -> dict:
    """Alle zoekmappen met hun eerste treffers, voor de sounds-pagina."""
    rows = conn.execute(
        "SELECT term, dir, seen_at FROM sound_queries ORDER BY term COLLATE NOCASE"
    ).fetchall()
    audio_total = conn.execute("SELECT COUNT(*) FROM audio_files").fetchone()[0]
    terms = []
    for row in rows:
        match = query_sound_matches(conn, row["term"], 0, preview)
        terms.append({
            "term": row["term"],
            "dir": row["dir"],
            "seen_at": row["seen_at"],
            "total": match["total"],
            "items": match["items"],
        })
    return {
        "terms": terms,
        "audio_total": audio_total,
        "scanned_at": max((row["seen_at"] or 0) for row in rows) if rows else None,
    }


BACKUP_VERSION = 1


def export_backup(conn: sqlite3.Connection) -> dict:
    """Beoordelingen, favorieten, renders en labels als overdraagbaar JSON.

    Alles hangt aan het pad van het project, niet aan het rijnummer in de
    index: een back-up blijft dus bruikbaar na een nieuwe scan of een
    herinstallatie.
    """
    labels = [
        {
            "name": row["name"],
            "color": row["color"],
            "position": row["position"],
            "created_at": row["created_at"],
        }
        for row in conn.execute(
            "SELECT name, color, position, created_at FROM labels ORDER BY position, name"
        )
    ]
    projects = []
    for row in conn.execute(
        """
        SELECT p.path, l.name AS label, p.labeled_at, p.favorite, p.linked_render, p.opens
        FROM projects p LEFT JOIN labels l ON l.id = p.label_id
        WHERE l.name IS NOT NULL OR p.favorite = 1
           OR p.linked_render IS NOT NULL OR p.opens > 0
        ORDER BY p.path
        """
    ):
        item: dict = {"path": row["path"]}
        if row["label"]:
            item["label"] = row["label"]
            item["labeled_at"] = row["labeled_at"]
        if row["favorite"]:
            item["favorite"] = True
        if row["linked_render"]:
            item["render"] = row["linked_render"]
        if row["opens"]:
            item["opens"] = row["opens"]
        projects.append(item)
    return {
        "app": "Scanur",
        "version": BACKUP_VERSION,
        "exported_at": time.time(),
        "labels": labels,
        "projects": projects,
    }


def import_backup(conn: sqlite3.Connection, data: dict) -> dict:
    """Zet een back-up terug en voeg samen met wat er al staat.

    Projecten die niet meer in de index staan worden overgeslagen en geteld; de
    rest van de back-up gaat gewoon door.
    """
    if not isinstance(data, dict):
        raise ValueError("This is not a Scanur backup.")
    if data.get("projects") is not None and not isinstance(data.get("projects"), list):
        raise ValueError("This is not a Scanur backup.")
    if data.get("app") not in (None, "Scanur"):
        raise ValueError("This is not a Scanur backup.")

    label_ids = {
        row["name"].casefold(): row["id"]
        for row in conn.execute("SELECT id, name FROM labels")
    }
    created_labels = 0

    def label_id(name: str) -> int | None:
        nonlocal created_labels
        name = name.strip()
        if not name:
            return None
        found = label_ids.get(name.casefold())
        if found is not None:
            return found
        cur = conn.execute(
            "INSERT INTO labels(name, color, position, created_at) VALUES(?, ?, ?, ?)",
            (name, "#9aa8bd", len(label_ids), time.time()),
        )
        created_labels += 1
        label_ids[name.casefold()] = cur.lastrowid
        return cur.lastrowid

    for label in data.get("labels") or []:
        if isinstance(label, dict):
            label_id(str(label.get("name") or ""))

    updated = 0
    missing = 0
    for item in data.get("projects") or []:
        if not isinstance(item, dict):
            missing += 1
            continue
        path = str(item.get("path") or "").strip()
        row = conn.execute("SELECT id FROM projects WHERE path = ?", (path,)).fetchone()
        if row is None:
            missing += 1
            continue
        project_id = row["id"]
        if item.get("label"):
            conn.execute(
                "UPDATE projects SET label_id = ?, labeled_at = ? WHERE id = ?",
                (
                    label_id(str(item["label"])),
                    item.get("labeled_at") or time.time(),
                    project_id,
                ),
            )
        if "favorite" in item:
            conn.execute(
                "UPDATE projects SET favorite = ? WHERE id = ?",
                (1 if item.get("favorite") else 0, project_id),
            )
        if item.get("render"):
            conn.execute(
                "UPDATE projects SET linked_render = ? WHERE id = ?",
                (str(item["render"]), project_id),
            )
        try:
            opens = int(item.get("opens") or 0)
        except (TypeError, ValueError):
            opens = 0
        if opens > 0:
            conn.execute(
                "UPDATE projects SET opens = MAX(COALESCE(opens, 0), ?) WHERE id = ?",
                (opens, project_id),
            )
        updated += 1

    return {
        "projects": updated,
        "skipped": missing,
        "labels": created_labels,
    }


def compact_index(db_path: str) -> dict:
    """Herbouw de index zonder vrije pagina's (VACUUM).

    Na een grote migratie of veel verwijderingen blijven er lege pagina's in het
    bestand staan; die geeft SQLite pas vrij bij een VACUUM. Duurt op een grote
    index even, daarom draait dit als losse achtergrondtaak.
    """
    db_path = os.path.abspath(db_path)
    before = os.path.getsize(db_path)
    with session(db_path) as conn:
        conn.execute("VACUUM")
        # Zonder checkpoint staat het resultaat nog in de WAL en lijkt het
        # bestand op schijf niet kleiner.
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return {"before": before, "after": os.path.getsize(db_path)}


def optimize_stats(db_path: str) -> None:
    """Ververs de statistieken waar de queryplanner mee rekent.

    Een scan verandert duizenden rijen. Zonder bijgewerkte statistieken kiest
    SQLite slechte plannen en laat het de bloom-filter bij joins achter — op de
    plugin-facet scheelt dat ongeveer de helft van de tijd. Het kost rond een
    seconde op een index van vijftienduizend projecten en draait daarom aan het
    eind van een scan, niet bij elke query. Lukt het niet, dan gaat de scan
    gewoon door: de index blijft werken, alleen wat langzamer.
    """
    try:
        with session(db_path) as conn:
            conn.execute("ANALYZE")
            conn.commit()
    except sqlite3.Error:
        pass


def increment_open(db_path: str, project_id: int) -> dict | None:
    """Tel een opening en geef het project terug met de beoordelingsstatus."""
    with session(db_path) as conn:
        row = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        now = time.time()
        conn.execute(
            "UPDATE projects SET opens = COALESCE(opens, 0) + 1, last_opened = ? WHERE id = ?",
            (now, project_id),
        )
        conn.commit()
        return get_project(conn, project_id)


def toggle_favorite(db_path: str, project_id: int, value: bool | None = None) -> bool | None:
    with session(db_path) as conn:
        row = conn.execute("SELECT favorite FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        new_value = (1 - row["favorite"]) if value is None else (1 if value else 0)
        conn.execute("UPDATE projects SET favorite = ? WHERE id = ?", (new_value, project_id))
        conn.commit()
        return bool(new_value)
