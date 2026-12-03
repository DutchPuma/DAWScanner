"""SQLite index, incremental scanner and query helpers for the FLP scanner."""

from __future__ import annotations

import calendar
import datetime
import functools
import hashlib
import json
import math
import os
import re
import sqlite3
import stat as stat_module
import sys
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
    # Een zip die op een Mac is gemaakt en elders is uitgepakt: lege kopieën
    # (AppleDouble) van elk bestand, die anders als kapotte projecten tellen.
    "__MACOSX",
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
# Wat een muziekselectie mag bevatten: afspeelbare bounces en demo's. Anders
# dan AUDIO_EXTS geen video-containers, zodat de speler niet stil blijft.
MUSIC_AUDIO_EXTS = {
    ".mp3", ".wav", ".wave", ".aiff", ".aif", ".aifc", ".flac",
    ".m4a", ".aac", ".ogg", ".oga", ".opus", ".caf",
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
    extra TEXT,
    hash TEXT,
    favorite INTEGER NOT NULL DEFAULT 0,
    label_id INTEGER REFERENCES labels(id) ON DELETE SET NULL,
    labeled_at REAL,
    opens INTEGER NOT NULL DEFAULT 0,
    assessed_opens INTEGER NOT NULL DEFAULT 0,
    last_opened REAL,
    plays INTEGER NOT NULL DEFAULT 0,
    played_at REAL,
    musical_key TEXT,
    key_checked REAL,
    audio_bpm REAL,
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
    -- De code waarmee je deze persoon over Tailscale bereikt
    -- (adres:poort:sleutel). Eén adresboek: dezelfde kaart die je voor
    -- leveringen gebruikt, wijst ook de weg naar de andere DAWScanner. De sleutel
    -- is een geheim en gaat nooit naar de pagina; die blijft in de index.
    tailscale TEXT,
    created_at REAL,
    updated_at REAL
);

-- Muziekselecties: losse bounces en demo's (mp3, wav, ...) die je in een
-- album zet en als één zip deelt. Een bestand blijft staan waar het staat;
-- een album is een lijst tracks met een volgorde. Dezelfde track kan in
-- meerdere albums zitten, want je mixt je eigen bounces met wat je ontving.
CREATE TABLE IF NOT EXISTS music_tracks (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    title TEXT,
    artist TEXT,
    duration REAL,
    format TEXT,
    size INTEGER NOT NULL DEFAULT 0,
    mtime REAL,
    added_at REAL NOT NULL,
    bpm REAL,
    musical_key TEXT,
    key_checked REAL
);
CREATE INDEX IF NOT EXISTS idx_music_tracks_title ON music_tracks(title);

-- Een pakket is muziek die je van iemand ontving: één map met audio en de
-- gegevens uit het manifest. Het is expres geen album: je luistert ernaar en
-- bepaalt zelf wat je in een album zet, of je maakt er in één klik een album
-- van. Dezelfde track kan in meerdere pakketten en albums zitten.
CREATE TABLE IF NOT EXISTS music_packs (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    artist TEXT,
    note TEXT,
    from_name TEXT,
    folder TEXT,
    -- Heeft de afzender toegestaan dat jij de tracklist aanpast?
    allow_edit INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS music_pack_tracks (
    pack_id INTEGER NOT NULL REFERENCES music_packs(id) ON DELETE CASCADE,
    track_id INTEGER NOT NULL REFERENCES music_tracks(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    PRIMARY KEY (pack_id, track_id)
);
CREATE INDEX IF NOT EXISTS idx_music_pack_tracks ON music_pack_tracks(pack_id, position);

CREATE TABLE IF NOT EXISTS music_albums (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    artist TEXT,
    note TEXT,
    from_name TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS music_album_tracks (
    album_id INTEGER NOT NULL REFERENCES music_albums(id) ON DELETE CASCADE,
    track_id INTEGER NOT NULL REFERENCES music_tracks(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    PRIMARY KEY (album_id, track_id)
);
CREATE INDEX IF NOT EXISTS idx_music_album_tracks ON music_album_tracks(album_id, position);

-- Releases die je plant: de tracks, distributeur en releasedatum. De
-- uploaddeadline wordt bij het lezen berekend uit het profiel, zodat een
-- aanpassing van de aanlooptijd meteen voor alle releases geldt.
CREATE TABLE IF NOT EXISTS release_plans (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    distributor TEXT NOT NULL,
    release_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planned',
    -- Single, EP of album: hetzelfde plan, maar het zegt de artiest en de
    -- distributeur meteen wat voor uitgave dit is.
    kind TEXT NOT NULL DEFAULT 'album',
    artist TEXT,
    note TEXT,
    -- Het muziekalbum waar deze release uit voortkwam, zodat je heen en weer
    -- kunt tussen je bounces en de planning. Het album blijft zelfstandig.
    album_id INTEGER REFERENCES music_albums(id) ON DELETE SET NULL,
    -- De hoes van de release: alleen het pad, het bestand blijft waar het staat.
    cover_path TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

-- De nummers van een release. Een nummer is een bounce uit je muziekbibliotheek
-- of een project dat nog in de maak is; beide kunnen in dezelfde release staan,
-- want een EP is zelden in één keer af. De fase per nummer maakt van de release
-- een planning in plaats van een lijstje.
CREATE TABLE IF NOT EXISTS release_items (
    id INTEGER PRIMARY KEY,
    release_id INTEGER NOT NULL REFERENCES release_plans(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'project',
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    track_id INTEGER REFERENCES music_tracks(id) ON DELETE SET NULL,
    title TEXT,
    status TEXT NOT NULL DEFAULT 'idea',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_release_items ON release_items(release_id, position);
-- Eén project staat maar op één plek op een release. De knop op de startpagina,
-- de kaart en de API gebruiken allemaal dezelfde regel; de index bewaakt hem ook
-- als twee aanvragen elkaar kruisen.
CREATE UNIQUE INDEX IF NOT EXISTS idx_release_items_project
    ON release_items(release_id, project_id)
    WHERE kind = 'project' AND project_id IS NOT NULL;
-- En dezelfde bounce staat er ook maar één keer op: twee keer "+ Track…" op
-- hetzelfde nummer hoort niets toe te voegen.
CREATE UNIQUE INDEX IF NOT EXISTS idx_release_items_track
    ON release_items(release_id, track_id)
    WHERE kind = 'audio' AND track_id IS NOT NULL;

-- Wie er meeschrijft aan een nummer en welk deel. De percentages mogen tijdelijk
-- niet kloppen: de app waarschuwt, ze vult niet zelf aan. Een maker die ook in
-- je adresboek staat houdt zijn contactkaart, zodat dezelfde persoon overal
-- dezelfde naam en gegevens heeft.
CREATE TABLE IF NOT EXISTS release_splits (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES release_items(id) ON DELETE CASCADE,
    contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'composer',
    share REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_release_splits ON release_splits(item_id, id);

-- Beatpacks die deze DAWScanner maakte: alleen feedback met een bekend token
-- (en alleen voor de projecten in dat pack) wordt ingelezen.
CREATE TABLE IF NOT EXISTS beatpacks (
    token TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    project_ids TEXT NOT NULL,
    created_at REAL NOT NULL
);

-- Per artiest (uit de feedback van de luisterpagina): wat hij kreeg en wat hij
-- koos. Daaruit volgt zijn profiel en wat je hem nog kunt sturen (artists.py).
CREATE TABLE IF NOT EXISTS artist_sent (
    artist TEXT NOT NULL COLLATE NOCASE,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    pack TEXT NOT NULL,
    sent_at REAL NOT NULL,
    PRIMARY KEY (artist, project_id, pack)
);
CREATE TABLE IF NOT EXISTS artist_picks (
    artist TEXT NOT NULL COLLATE NOCASE,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    verdict TEXT NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (artist, project_id)
);

-- Wie er aan een nummer meeschreef en met welk deel, op het project zelf. Een
-- release neemt dit over als het nummer erop komt; zo vul je het één keer in.
CREATE TABLE IF NOT EXISTS project_credits (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'composer',
    share REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_project_credits ON project_credits(project_id, id);

-- De oude tracks-tabel blijft bestaan zodat een index van vóór de nummers-tabel
-- zijn planning niet verliest; _migrate zet de rijen eenmalig over.
CREATE TABLE IF NOT EXISTS release_plan_tracks (
    release_id INTEGER NOT NULL REFERENCES release_plans(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    PRIMARY KEY (release_id, project_id)
);
CREATE INDEX IF NOT EXISTS idx_release_plans_date ON release_plans(release_date, id);
CREATE INDEX IF NOT EXISTS idx_release_plan_tracks ON release_plan_tracks(release_id, position);

-- Materiaal bij een album: één hoes, video's, notities en een whiteboard.
-- De afbeelding en de video's blijven staan waar ze staan; alleen het pad
-- wordt bewaard, net als bij een track. Notities en het bord horen bij het
-- album zelf en verdwijnen mee als je het album weghaalt.
CREATE TABLE IF NOT EXISTS music_album_assets (
    id INTEGER PRIMARY KEY,
    album_id INTEGER NOT NULL REFERENCES music_albums(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    name TEXT NOT NULL,
    size INTEGER NOT NULL DEFAULT 0,
    mtime REAL,
    added_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_music_album_assets ON music_album_assets(album_id, kind, id);

CREATE TABLE IF NOT EXISTS music_album_notes (
    id INTEGER PRIMARY KEY,
    album_id INTEGER NOT NULL REFERENCES music_albums(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_music_album_notes ON music_album_notes(album_id, created_at);

CREATE TABLE IF NOT EXISTS music_album_boards (
    album_id INTEGER PRIMARY KEY REFERENCES music_albums(id) ON DELETE CASCADE,
    data TEXT NOT NULL,
    updated_at REAL NOT NULL
);

-- Je eigen aantekeningen en tags bij een project. Anders dan ``comments``
-- (dat uit het FLP-bestand komt) zijn ze van jou, doorzoekbaar en ze gaan mee
-- in de back-up. Een project heeft hooguit één notitie en meerdere tags.
CREATE TABLE IF NOT EXISTS project_notes (
    project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS project_tags (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    tag TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY (project_id, tag)
);

-- Notities op een plek in het nummer ("0:45 hook te zacht"). ``author`` is
-- leeg voor je eigen notities, of de naam van de artiest die het via de
-- luisterpagina schreef.
CREATE TABLE IF NOT EXISTS project_moments (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    seconds REAL NOT NULL,
    body TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_project_moments ON project_moments(project_id, seconds);
CREATE INDEX IF NOT EXISTS idx_project_tags_tag ON project_tags(tag);

-- Golfvormen die de browser één keer uit een render rekent. Kleine getallen
-- (0..1) per emmer, zodat de lijst en de kaarten een vorm kunnen tekenen
-- zonder het audiobestand opnieuw te decoderen.
CREATE TABLE IF NOT EXISTS render_peaks (
    path TEXT PRIMARY KEY,
    peaks TEXT NOT NULL,
    duration REAL,
    updated_at REAL NOT NULL
);

-- Wat de andere DAWScanner in zijn bibliotheek heeft. Alleen gegevens: geen
-- bestanden en geen paden, zodat je elkaars werk ziet zonder iets te kopiëren.
CREATE TABLE IF NOT EXISTS peer_projects (
    fingerprint TEXT PRIMARY KEY,
    peer TEXT NOT NULL,
    name TEXT,
    title TEXT,
    kind TEXT,
    tempo REAL,
    category TEXT,
    size INTEGER,
    mtime REAL,
    samples_total INTEGER,
    samples_missing INTEGER,
    plugins TEXT,
    favorite INTEGER,
    has_render INTEGER,
    plays INTEGER,
    seen_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_peer_projects_peer ON peer_projects(peer);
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
    # Extra mappen met VST3/AU-plugins naast de gewone pluginmappen, voor de render.
    "plugin_dirs": [],
    "mappings": [],
    "index_samples": True,
    # Een audio-bestand naast een project met dezelfde naam automatisch als
    # preview gebruiken. Uit betekent: bestaande previews blijven, maar een
    # scan koppelt geen nieuwe.
    "auto_preview": True,
    "onboarded": False,
    "scan_speed": 1.0,
    # Eén vaste map waar de zip van een project terechtkomt, klaar om naar
    # WeTransfer te slepen. Leeg betekent: de zip-knop staat uit.
    "export_dir": "",
    # Delen: je naam in een pakket, en waar ontvangen projecten uitgepakt worden
    # (leeg = ~/Music/DAWScanner Received).
    "share_name": "",
    # Het adres waarmee je verstuurt (WeTransfer vraagt er elke keer naar).
    # DAWScanner zet het bij het versturen op het klembord.
    "send_email": "",
    # Delen van muziek: mag de ontvanger de tracklist aanpassen? Dit is de
    # standaard die de deelvensters alvast invullen.
    "share_allow_edit": False,
    "inbox_dir": "",
    # Uitleg en taal: de rondleiding komt één keer, de taal kies je zelf.
    "tour_done": False,
    "language": "",
    # Handleiding: de stappen die je een ster gaf, bovenaan de lijst.
    "manual_favorites": [],
    # Waar een kopie van elke klare render heen gaat ("" = alleen de eigen map van DAWScanner).
    "render_dest": "",
    # Losse sporen: mixer-inserts die standaard niet mee hoeven (bijv. 1 = altijd de beat).
    "render_skip_tracks": [],
}
LANGUAGES = ("en", "nl")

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
    return os.path.join(base, "dawscanner", "index.db")


# Hoe lang een schrijfactie op de index mag wachten op een lopende scan. De
# scan schrijft per project kort, maar op een langzame schijf of een grote
# index kan een klik net naast die schrijfactie vallen. Liever even wachten
# dan de gebruiker een fout geven.
BUSY_TIMEOUT_MS = 30000


def connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    # Eerst de wachttijd, dan pas de modus: journal_mode=WAL heeft zelf ook
    # een lock nodig. Staat hij al op WAL (het normale geval) en houdt een
    # scan de schrijflock even vast, dan mag dat een leesverbinding niet
    # tegenhouden.
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    conn.execute("PRAGMA foreign_keys=ON")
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
        # DDL buiten een expliciete transactie commit in SQLite meteen; zonder
        # BEGIN blijft een half uitgevoerde migratie staan als er iets misgaat.
        conn.execute("BEGIN")
        try:
            _migrate(conn)
        except BaseException:
            conn.rollback()
            raise
        conn.commit()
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
        # Luisteren, los van openen in FL Studio of Logic: Rediscover kijkt
        # alleen hiernaar, zodat "lang niet gehoord" klopt.
        ("plays", "INTEGER NOT NULL DEFAULT 0"),
        ("played_at", "REAL"),
        ("linked_render", "TEXT"),
        # JSON met gegevens die alleen bij één soort project horen, zoals de
        # toonsoort en maatsoort van een Logic-project.
        ("extra", "TEXT"),
        # De toonsoort uit de render ("C# minor"; leeg = niet zeker) en de
        # mtime van de audio die geanalyseerd is, zodat een nieuwe render
        # opnieuw bekeken wordt.
        ("musical_key", "TEXT"),
        ("key_checked", "REAL"),
        # Tempo uit de render, alleen gebruikt als het project zelf geen tempo heeft.
        ("audio_bpm", "REAL"),
    )
    for name, ddl in additions:
        if name not in columns:
            conn.execute(f"ALTER TABLE projects ADD COLUMN {name} {ddl}")
    # Pas na de migratie: een bestaande index heeft de kolom nog niet als de
    # index in SCHEMA zou staan (CREATE TABLE IF NOT EXISTS doet dan niets).
    conn.execute("CREATE INDEX IF NOT EXISTS idx_projects_label ON projects(label_id)")
    music_columns = {row["name"] for row in conn.execute("PRAGMA table_info(music_albums)")}
    if "from_name" not in music_columns:
        # Een ontvangen album onthoudt van wie het kwam, net als een gedeeld
        # project. Albums van vóór deze kolom hebben simpelweg geen afzender.
        conn.execute("ALTER TABLE music_albums ADD COLUMN from_name TEXT")
    track_columns = {row["name"] for row in conn.execute("PRAGMA table_info(music_tracks)")}
    # BPM en toonsoort van losse audio (bounces, ontvangen muziek), uit de analyse.
    for name, ddl in (("bpm", "REAL"), ("musical_key", "TEXT"), ("key_checked", "REAL")):
        if name not in track_columns:
            conn.execute(f"ALTER TABLE music_tracks ADD COLUMN {name} {ddl}")
    pack_columns = {row["name"] for row in conn.execute("PRAGMA table_info(music_packs)")}
    if "allow_edit" not in pack_columns:
        # Pakketten van vóór deze kolom zijn van iemand die niets zei over
        # aanpassen; die blijven dus staan zoals ze aankwamen.
        conn.execute("ALTER TABLE music_packs ADD COLUMN allow_edit INTEGER NOT NULL DEFAULT 0")
    # Materiaal bij een album (hoes, video's, notities, whiteboard) is later
    # bijgekomen; een bestaande index krijgt die tabellen hier alsnog.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS music_album_assets ("
        "id INTEGER PRIMARY KEY, "
        "album_id INTEGER NOT NULL REFERENCES music_albums(id) ON DELETE CASCADE, "
        "kind TEXT NOT NULL, path TEXT NOT NULL, name TEXT NOT NULL, "
        "size INTEGER NOT NULL DEFAULT 0, mtime REAL, added_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_music_album_assets "
        "ON music_album_assets(album_id, kind, id)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS music_album_notes ("
        "id INTEGER PRIMARY KEY, "
        "album_id INTEGER NOT NULL REFERENCES music_albums(id) ON DELETE CASCADE, "
        "body TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_music_album_notes "
        "ON music_album_notes(album_id, created_at)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS music_album_boards ("
        "album_id INTEGER PRIMARY KEY REFERENCES music_albums(id) ON DELETE CASCADE, "
        "data TEXT NOT NULL, updated_at REAL NOT NULL)"
    )
    # De release-agenda is later bijgekomen; een bestaande index krijgt de
    # tabellen hier alsnog, zodat een planning niet pas na een nieuwe scan werkt.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS release_plans ("
        "id INTEGER PRIMARY KEY, name TEXT NOT NULL, distributor TEXT NOT NULL, "
        "release_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'planned', "
        "created_at REAL NOT NULL, updated_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS release_plan_tracks ("
        "release_id INTEGER NOT NULL REFERENCES release_plans(id) ON DELETE CASCADE, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "position INTEGER NOT NULL, PRIMARY KEY (release_id, project_id))"
    )
    release_columns = {row["name"] for row in conn.execute("PRAGMA table_info(release_plans)")}
    if "cover_path" not in release_columns:
        conn.execute("ALTER TABLE release_plans ADD COLUMN cover_path TEXT")
    # Een release is later een single, EP of album geworden en kreeg een artiest,
    # een notitie en een band met het muziekalbum waar hij uit kwam.
    for name, ddl in (("kind", "TEXT NOT NULL DEFAULT 'album'"),
                      ("artist", "TEXT"),
                      ("note", "TEXT"),
                      ("album_id", "INTEGER REFERENCES music_albums(id) ON DELETE SET NULL")):
        if name not in release_columns:
            conn.execute(f"ALTER TABLE release_plans ADD COLUMN {name} {ddl}")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS release_items ("
        "id INTEGER PRIMARY KEY, "
        "release_id INTEGER NOT NULL REFERENCES release_plans(id) ON DELETE CASCADE, "
        "position INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'project', "
        "project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL, "
        "track_id INTEGER REFERENCES music_tracks(id) ON DELETE SET NULL, "
        "title TEXT, status TEXT NOT NULL DEFAULT 'idea', created_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_release_items "
        "ON release_items(release_id, position)"
    )
    # Oudere indexen kunnen hetzelfde project twee keer op één release hebben.
    # Houd de eerste rij, verplaats de splits als de bewaarde rij er nog geen
    # heeft en ruim de rest op, zodat de unieke index hieronder past.
    seen: dict[tuple[int, int], int] = {}
    for row in conn.execute(
            "SELECT id, release_id, project_id FROM release_items "
            "WHERE kind = 'project' AND project_id IS NOT NULL "
            "ORDER BY release_id, project_id, position, id").fetchall():
        key = (row["release_id"], row["project_id"])
        if key not in seen:
            seen[key] = row["id"]
            continue
        keep = seen[key]
        if not conn.execute("SELECT 1 FROM release_splits WHERE item_id = ? LIMIT 1",
                            (keep,)).fetchone():
            conn.execute("UPDATE release_splits SET item_id = ? WHERE item_id = ?",
                         (keep, row["id"]))
        conn.execute("DELETE FROM release_items WHERE id = ?", (row["id"],))
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_release_items_project "
        "ON release_items(release_id, project_id) "
        "WHERE kind = 'project' AND project_id IS NOT NULL"
    )
    # Hetzelfde voor bounces: de oudste regel blijft, de rest gaat weg.
    seen_tracks: set[tuple[int, int]] = set()
    for row in conn.execute(
            "SELECT id, release_id, track_id FROM release_items "
            "WHERE kind = 'audio' AND track_id IS NOT NULL "
            "ORDER BY release_id, track_id, position, id").fetchall():
        key = (row["release_id"], row["track_id"])
        if key not in seen_tracks:
            seen_tracks.add(key)
            continue
        keep = conn.execute(
            "SELECT id FROM release_items WHERE release_id = ? AND kind = 'audio'"
            " AND track_id = ? ORDER BY position, id LIMIT 1",
            (row["release_id"], row["track_id"]),
        ).fetchone()["id"]
        if not conn.execute("SELECT 1 FROM release_splits WHERE item_id = ? LIMIT 1",
                            (keep,)).fetchone():
            conn.execute("UPDATE release_splits SET item_id = ? WHERE item_id = ?",
                         (keep, row["id"]))
        conn.execute("DELETE FROM release_items WHERE id = ?", (row["id"],))
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_release_items_track "
        "ON release_items(release_id, track_id) "
        "WHERE kind = 'audio' AND track_id IS NOT NULL"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS release_splits ("
        "id INTEGER PRIMARY KEY, "
        "item_id INTEGER NOT NULL REFERENCES release_items(id) ON DELETE CASCADE, "
        "contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL, "
        "name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'composer', "
        "share REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending', "
        "created_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_release_splits ON release_splits(item_id, id)"
    )
    # Een planning van vóór de nummers-tabel: elk project wordt een nummer in
    # dezelfde volgorde. Wat er al staat blijft staan, dus dit mag elke start
    # opnieuw langs dezelfde rijen lopen.
    conn.execute(
        "INSERT INTO release_items(release_id, position, kind, project_id, status, created_at) "
        "SELECT t.release_id, t.position, 'project', t.project_id, 'idea', ? "
        "FROM release_plan_tracks t "
        "WHERE NOT EXISTS (SELECT 1 FROM release_items i "
        "                  WHERE i.release_id = t.release_id AND i.project_id = t.project_id)",
        (time.time(),),
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_release_plans_date "
        "ON release_plans(release_date, id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_release_plan_tracks "
        "ON release_plan_tracks(release_id, position)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS project_notes ("
        "project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE, "
        "body TEXT NOT NULL, updated_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS project_tags ("
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "tag TEXT NOT NULL COLLATE NOCASE, PRIMARY KEY (project_id, tag))"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_project_tags_tag ON project_tags(tag)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS artist_sent (artist TEXT NOT NULL COLLATE NOCASE, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, pack TEXT NOT NULL, "
        "sent_at REAL NOT NULL, PRIMARY KEY (artist, project_id, pack))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS artist_picks (artist TEXT NOT NULL COLLATE NOCASE, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, verdict TEXT NOT NULL, "
        "updated_at REAL NOT NULL, PRIMARY KEY (artist, project_id))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS beatpacks (token TEXT PRIMARY KEY, name TEXT NOT NULL, "
        "project_ids TEXT NOT NULL, created_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS project_credits ("
        "id INTEGER PRIMARY KEY, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL, "
        "name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'composer', "
        "share REAL NOT NULL DEFAULT 0, created_at REAL NOT NULL)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_project_credits ON project_credits(project_id, id)")
    # Notities met tijd kwamen later; een bestaande index krijgt de tabel hier.
    conn.execute(
        "CREATE TABLE IF NOT EXISTS project_moments ("
        "id INTEGER PRIMARY KEY, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "seconds REAL NOT NULL, body TEXT NOT NULL, author TEXT NOT NULL DEFAULT '', "
        "created_at REAL NOT NULL)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_project_moments ON project_moments(project_id, seconds)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS render_peaks ("
        "path TEXT PRIMARY KEY, peaks TEXT NOT NULL, duration REAL, updated_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS peer_projects ("
        "fingerprint TEXT PRIMARY KEY, peer TEXT NOT NULL, name TEXT, title TEXT, "
        "kind TEXT, tempo REAL, category TEXT, size INTEGER, mtime REAL, "
        "samples_total INTEGER, samples_missing INTEGER, plugins TEXT, "
        "favorite INTEGER, has_render INTEGER, plays INTEGER, seen_at REAL NOT NULL)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_peer_projects_peer ON peer_projects(peer)")
    # Een adresboek van vóór de Tailscale-kolom: de kaarten blijven staan en
    # krijgen er een lege code bij.
    contact_columns = {row["name"] for row in conn.execute("PRAGMA table_info(contacts)")}
    if contact_columns and "tailscale" not in contact_columns:
        conn.execute("ALTER TABLE contacts ADD COLUMN tailscale TEXT")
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
    for key in ("roots", "sample_roots", "mappings", "plugin_dirs"):
        if not isinstance(settings.get(key), list):
            settings[key] = []
    settings["plugin_dirs"] = [clean_path(p) for p in settings["plugin_dirs"] if str(p).strip()]
    settings["roots"] = [clean_path(p) for p in settings["roots"] if str(p).strip()]
    settings["sample_roots"] = [clean_path(p) for p in settings["sample_roots"] if str(p).strip()]
    cleaned = []
    for mapping in settings["mappings"]:
        if isinstance(mapping, dict) and mapping.get("from") and mapping.get("to"):
            cleaned.append({"from": str(mapping["from"]), "to": clean_path(mapping["to"])})
    settings["mappings"] = cleaned
    settings["index_samples"] = bool(settings.get("index_samples", True))
    settings["auto_preview"] = bool(settings.get("auto_preview", True))
    settings["scan_speed"] = normalize_scan_speed(settings.get("scan_speed", SCAN_SPEED_DEFAULT))
    # Leeg blijft leeg: ``clean_path("")`` zou de huidige map worden.
    export_dir = str(settings.get("export_dir") or "").strip()
    settings["export_dir"] = clean_path(export_dir) if export_dir else ""
    settings["share_name"] = str(settings.get("share_name") or "").strip()[:80]
    settings["send_email"] = str(settings.get("send_email") or "").strip()[:120]
    settings["share_allow_edit"] = bool(settings.get("share_allow_edit"))
    settings["tour_done"] = bool(settings.get("tour_done"))
    settings["manual_favorites"] = clean_manual_favorites(settings.get("manual_favorites"))
    render_dest = str(settings.get("render_dest") or "").strip()
    settings["render_dest"] = clean_path(render_dest) if render_dest else ""
    settings["render_skip_tracks"] = clean_track_numbers(settings.get("render_skip_tracks"))
    settings["language"] = settings.get("language") if settings.get("language") in LANGUAGES else ""
    inbox_dir = str(settings.get("inbox_dir") or "").strip()
    settings["inbox_dir"] = clean_path(inbox_dir) if inbox_dir else ""
    # Een bestaande installatie met projectmappen is al ingesteld; zo blijft de
    # eenmalige toegangsvraag ook weg na een update van een oudere database.
    settings["onboarded"] = bool(settings.get("onboarded", False) or settings["roots"])
    return settings


def clean_track_numbers(value) -> list[int]:
    """Mixer-inserts 1–125, oplopend en elk één keer; de rest valt weg."""
    if not isinstance(value, list):
        return []
    numbers = set()
    for item in value:
        try:
            number = int(str(item).strip())
        except (TypeError, ValueError):
            continue
        if 1 <= number <= 125:
            numbers.add(number)
    return sorted(numbers)


MANUAL_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,47}$")
MANUAL_FAVORITES_MAX = 200


def clean_manual_favorites(value) -> list[str]:
    """Sleutels van handleidingstappen: alleen nette namen, elk één keer."""
    if not isinstance(value, list):
        return []
    keys: list[str] = []
    for item in value:
        key = str(item or "").strip()
        if MANUAL_KEY.match(key) and key not in keys:
            keys.append(key)
        if len(keys) >= MANUAL_FAVORITES_MAX:
            break
    return keys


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
    if "plugin_dirs" in payload:
        if not isinstance(payload["plugin_dirs"], list):
            raise ValueError("plugin_dirs must be a list of paths")
        current["plugin_dirs"] = [clean_path(p) for p in payload["plugin_dirs"] if str(p).strip()]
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
    if "auto_preview" in payload:
        current["auto_preview"] = bool(payload["auto_preview"])
    if "scan_speed" in payload:
        current["scan_speed"] = normalize_scan_speed(payload["scan_speed"])
    if "export_dir" in payload:
        raw = str(payload.get("export_dir") or "").strip()
        current["export_dir"] = clean_path(raw) if raw else ""
    if "share_name" in payload:
        current["share_name"] = str(payload.get("share_name") or "").strip()[:80]
    if "send_email" in payload:
        current["send_email"] = str(payload.get("send_email") or "").strip()[:120]
    if "share_allow_edit" in payload:
        current["share_allow_edit"] = bool(payload["share_allow_edit"])
    if "tour_done" in payload:
        current["tour_done"] = bool(payload["tour_done"])
    if "render_dest" in payload:
        raw = str(payload.get("render_dest") or "").strip()
        if raw:
            folder = clean_path(raw)
            if not os.path.isabs(os.path.expanduser(raw)) or not os.path.isdir(folder):
                raise ValueError("that folder for your renders does not exist")
            current["render_dest"] = folder
        else:
            current["render_dest"] = ""
    if "render_skip_tracks" in payload:
        if not isinstance(payload["render_skip_tracks"], list):
            raise ValueError("render_skip_tracks must be a list of mixer track numbers")
        current["render_skip_tracks"] = clean_track_numbers(payload["render_skip_tracks"])
    if "manual_favorites" in payload:
        if not isinstance(payload["manual_favorites"], list):
            raise ValueError("manual_favorites must be a list")
        current["manual_favorites"] = clean_manual_favorites(payload["manual_favorites"])
    if "language" in payload:
        if payload["language"] not in LANGUAGES:
            raise ValueError("language must be en or nl")
        current["language"] = payload["language"]
    if "inbox_dir" in payload:
        raw = str(payload.get("inbox_dir") or "").strip()
        current["inbox_dir"] = clean_path(raw) if raw else ""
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


def album_count(conn: sqlite3.Connection, min_tracks: int = 1) -> int:
    """Aantal projectmappen (albums). Autosaves tellen nooit als album.

    ``min_tracks=2``: alleen mappen met minstens twee verschillende projecten;
    een map met één nummer is geen album om door te luisteren.
    """
    if min_tracks <= 1:
        return conn.execute(
            f"SELECT COUNT(DISTINCT p.dir) FROM projects p WHERE NOT {AUTOSAVE_SQL}"
        ).fetchone()[0]
    return conn.execute(
        f"SELECT COUNT(*) FROM (SELECT p.dir FROM projects p WHERE NOT {AUTOSAVE_SQL} "
        f"GROUP BY p.dir HAVING COUNT(DISTINCT COALESCE(p.hash, 'id:' || p.id)) >= ?)",
        (int(min_tracks),),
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
        "albums": album_count(conn, min_tracks=2),
        "collections": collection_counts(conn, hide_autosaves),
        "lists": list_lists(conn),
        "stats": get_stats(conn, hide_autosaves),
    }


# FL bewaart autosaves als "Song (autosaved at 15h50).flp" en in een
# Backup-map. Beide zijn geen echte projecten in de lijst.
AUTOSAVE_SQL = (
    "(LOWER(p.name) LIKE '%autosave%' "
    # FL's back-up bij overschrijven: "Song (overwritten at 4h51).flp".
    "OR LOWER(p.name) LIKE '%(overwritten at %' "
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
    {
        "id": "neverplayed",
        "name": "Never listened to",
        "hint": "A render to listen to, but you never pressed play.",
    },
    {
        "id": "onrepeat",
        "name": "On repeat",
        "hint": "Played three times or more since the scan.",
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
    if key == "neverplayed":
        return f"{PREVIEW_SQL} IS NOT NULL AND COALESCE(p.plays, 0) = 0", []
    if key == "onrepeat":
        return "COALESCE(p.plays, 0) >= 3", []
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
    # De Tailscale-code is geen zichtbaar veld: die komt apart binnen (de server
    # controleert hem met peers.parse_code) en gaat er nooit meer uit.
    if "tailscale" in payload:
        fields["tailscale"] = str(payload.get("tailscale") or "").strip()[:200]
    else:
        fields["tailscale"] = str(base.get("tailscale") or "").strip()
    return fields


def _peer_address(code) -> str:
    """Alleen adres en poort uit een bewaarde code; de sleutel blijft binnen."""
    parts = str(code or "").strip().rsplit(":", 2)
    if len(parts) != 3 or not parts[0] or not parts[1].isdigit():
        return ""
    return f"{parts[0]}:{parts[1]}"


def _contact_dict(row: sqlite3.Row) -> dict:
    data = {key: row[key] or "" for key in CONTACT_FIELDS}
    data["id"] = row["id"]
    data["updated_at"] = row["updated_at"]
    data["peer"] = _peer_address(row["tailscale"] if "tailscale" in row.keys() else "")
    return data


def _contact_result(fields: dict, contact_id: int, now: float) -> dict:
    """Het antwoord op een schrijfactie, in dezelfde vorm als _contact_dict."""
    data = {key: fields.get(key, "") for key in CONTACT_FIELDS}
    data["id"] = contact_id
    data["updated_at"] = now
    data["peer"] = _peer_address(fields.get("tailscale"))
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
        "INSERT INTO contacts(name, role, email, phone, org, note, tailscale, "
        "created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (fields["name"], fields["role"], fields["email"], fields["phone"],
         fields["org"], fields["note"], fields["tailscale"], now, now),
    )
    conn.commit()
    return _contact_result(fields, cursor.lastrowid, now)


def update_contact(conn: sqlite3.Connection, contact_id: int, payload: dict) -> dict | None:
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if row is None:
        return None
    fields = _clean_contact(payload, dict(row))
    now = time.time()
    conn.execute(
        "UPDATE contacts SET name = ?, role = ?, email = ?, phone = ?, org = ?, note = ?, "
        "tailscale = ?, updated_at = ? WHERE id = ?",
        (fields["name"], fields["role"], fields["email"], fields["phone"],
         fields["org"], fields["note"], fields["tailscale"], now, contact_id),
    )
    conn.commit()
    return _contact_result(fields, contact_id, now)


def delete_contact(conn: sqlite3.Connection, contact_id: int) -> bool:
    with conn:
        cursor = conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
    return cursor.rowcount > 0


# -- de Tailscale-code per kaart -------------------------------------------

def contacts_with_peer(conn: sqlite3.Connection) -> list[dict]:
    """De kaarten waar een Tailscale-code bij staat, voor Direct via Tailscale."""
    rows = conn.execute(
        "SELECT * FROM contacts WHERE COALESCE(tailscale, '') <> '' "
        "ORDER BY name COLLATE NOCASE, id"
    ).fetchall()
    return [_contact_dict(row) for row in rows]


def contact_peer_code(conn: sqlite3.Connection, contact_id: int) -> str | None:
    row = conn.execute("SELECT tailscale FROM contacts WHERE id = ?",
                       (int(contact_id),)).fetchone()
    code = str((row["tailscale"] if row is not None else "") or "").strip()
    return code or None


def set_contact_peer(conn: sqlite3.Connection, contact_id: int, code) -> bool:
    """Zet of wis de code op een kaart; de kaart zelf blijft staan."""
    cursor = conn.execute(
        "UPDATE contacts SET tailscale = ?, updated_at = ? WHERE id = ?",
        (str(code or "").strip(), time.time(), int(contact_id)),
    )
    conn.commit()
    return cursor.rowcount > 0


def contact_for_peer(conn: sqlite3.Connection, code: str) -> dict | None:
    """De kaart die al bij deze code hoort, of None."""
    row = conn.execute("SELECT * FROM contacts WHERE tailscale = ?",
                       (str(code or "").strip(),)).fetchone()
    return _contact_dict(row) if row is not None else None


def contact_by_name(conn: sqlite3.Connection, name: str) -> dict | None:
    """De eerste kaart met deze naam (zonder op hoofdletters te letten)."""
    clean = str(name or "").strip()
    if not clean:
        return None
    row = conn.execute(
        "SELECT * FROM contacts WHERE name = ? COLLATE NOCASE ORDER BY id LIMIT 1",
        (clean,),
    ).fetchone()
    return _contact_dict(row) if row is not None else None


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


# -- muziekselecties en albums ---------------------------------------------
# Een album is een geordende lijst tracks. De bestanden worden niet gekopieerd:
# de index bewaart het pad, zodat een bounce die je later opnieuw exporteert
# gewoon de nieuwe versie is. Alleen een ontvangen album komt in de
# ontvangstmap te staan, omdat die bestanden nog nergens anders zijn.
MUSIC_TITLE_MAX = 160
MUSIC_NAME_MAX = 120
MUSIC_NOTE_MAX = 2000
# Materiaal bij een album: een hoes, video's, notities en een whiteboard. De
# eerste twee zijn bestanden op schijf (alleen het pad wordt bewaard); het bord
# is tekenwerk en tekst en staat als JSON in de index.
MUSIC_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MUSIC_VIDEO_EXTS = {".mp4", ".m4v", ".mov", ".webm", ".mkv"}
MUSIC_BOARD_MAX = 512 * 1024
MUSIC_IDEA_MAX = 400


def _music_text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def music_add_track(conn: sqlite3.Connection, path: str,
                    title: str | None = None, artist: str | None = None) -> dict:
    """Zet één audiobestand in de muziekkraam en geef de track terug.

    Hetzelfde pad twee keer toevoegen geeft dezelfde track; alleen de grootte
    en datum worden bijgewerkt. Zo kan een album opnieuw gevuld worden zonder
    dubbele rijen.
    """
    real = os.path.realpath(os.path.expanduser(str(path or "").strip()))
    extension = os.path.splitext(real)[1].lower()
    if extension not in MUSIC_AUDIO_EXTS:
        raise ValueError(f"{os.path.basename(real) or 'that file'} is not an audio file DAWScanner can play")
    try:
        info = os.stat(real)
    except OSError:
        raise ValueError(f"{os.path.basename(real) or 'that file'} is not on this disk (any more)") from None
    if not stat_module.S_ISREG(info.st_mode):
        raise ValueError("only files can go into an album")
    name = os.path.basename(real)
    duration, fmt = audio_meta.measure(real, info.st_size)
    clean_title = _music_text(title, MUSIC_TITLE_MAX) or os.path.splitext(name)[0]
    clean_artist = _music_text(artist, MUSIC_TITLE_MAX)
    row = conn.execute("SELECT id FROM music_tracks WHERE path = ?", (real,)).fetchone()
    now = time.time()
    if row is not None:
        conn.execute(
            "UPDATE music_tracks SET size = ?, mtime = ?, duration = ?, format = ? WHERE id = ?",
            (info.st_size, info.st_mtime, duration, fmt, row["id"]),
        )
        track_id = row["id"]
    else:
        cursor = conn.execute(
            "INSERT INTO music_tracks(path, name, title, artist, duration, format, size, mtime, added_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (real, name, clean_title, clean_artist, duration, fmt,
             info.st_size, info.st_mtime, now),
        )
        track_id = cursor.lastrowid
    conn.commit()
    return {
        "id": track_id, "path": real, "name": name, "title": clean_title,
        "artist": clean_artist, "duration": duration, "format": fmt,
        "size": info.st_size, "mtime": info.st_mtime,
    }


def music_track(conn: sqlite3.Connection, track_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM music_tracks WHERE id = ?", (track_id,)).fetchone()
    return dict(row) if row is not None else None


def music_library(conn: sqlite3.Connection) -> list[dict]:
    """Alles wat je ooit aan een album toevoegde, nieuwste eerst.

    ``shared`` en ``shared_from`` vertellen of een track uit een ontvangen
    pakket komt, zodat je in een album meteen ziet wat van jou is en wat een
    andere producer stuurde.
    """
    rows = conn.execute(
        "SELECT m.*, "
        "  EXISTS(SELECT 1 FROM music_pack_tracks t WHERE t.track_id = m.id) AS shared, "
        "  (SELECT GROUP_CONCAT(p.from_name, ', ')"
        "     FROM music_pack_tracks t JOIN music_packs p ON p.id = t.pack_id"
        "    WHERE t.track_id = m.id AND TRIM(COALESCE(p.from_name, '')) <> '') AS shared_from "
        "FROM music_tracks m ORDER BY m.added_at DESC, m.id DESC"
    ).fetchall()
    library = []
    for row in rows:
        item = dict(row)
        item["exists"] = os.path.isfile(item["path"])
        item["shared"] = bool(item.get("shared"))
        item["shared_from"] = item.get("shared_from") or ""
        item.pop("path", None)
        library.append(item)
    return library


def music_counts(conn: sqlite3.Connection) -> dict:
    return {
        "albums": conn.execute("SELECT COUNT(*) FROM music_albums").fetchone()[0],
        "tracks": conn.execute("SELECT COUNT(*) FROM music_tracks").fetchone()[0],
        "packs": conn.execute("SELECT COUNT(*) FROM music_packs").fetchone()[0],
    }


def _music_like(term: str) -> list[str]:
    """Zoekpatronen per woord, met LIKE-jokers onschadelijk gemaakt."""
    words = [word for word in str(term or "").split() if word][:6]
    return ["%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            for word in words]


def music_search(conn: sqlite3.Connection, term: str, limit: int = 40) -> dict:
    """Zoek audio op naam: je muziekkraam én alle audio die de scan vond.

    Eerst je eigen tracks (die kun je meteen in een album zetten), daarna de
    bestanden uit de audio-index die nog niet in de muziekkraam staan. Zo vind
    je een oude bounce of sample terug op zijn bestandsnaam zonder de
    bestandskiezer te openen.
    """
    text = " ".join(str(term or "").split())
    result: dict = {"term": text, "items": [], "total": 0}
    patterns = _music_like(text)
    if not patterns:
        return result
    try:
        limit = max(1, min(100, int(limit or 40)))
    except (TypeError, ValueError):
        limit = 40
    track_where = " AND ".join(
        "(name || ' ' || COALESCE(title, '') || ' ' || COALESCE(artist, '')) LIKE ? ESCAPE '\\'"
        for _ in patterns
    )
    for row in conn.execute(
        f"SELECT id, name, title, artist, duration, format FROM music_tracks "
        f"WHERE {track_where} ORDER BY name COLLATE NOCASE, id LIMIT ?",
        (*patterns, limit),
    ).fetchall():
        item = dict(row)
        result["items"].append({"kind": "track", **item, "label": item["title"] or item["name"]})
    if len(result["items"]) < limit:
        # Een bestand dat al een track is hoort niet twee keer in de lijst. De
        # paden vergelijken we als echte paden: de audioscan en de muziekkraam
        # kunnen dezelfde map via een andere route hebben vastgelegd (op macOS
        # bijvoorbeeld /var tegenover /private/var), en dan mist een simpele
        # SQL-vergelijking het dubbel.
        track_paths = {os.path.realpath(row["path"])
                       for row in conn.execute("SELECT path FROM music_tracks")}
        file_where = " AND ".join("a.name LIKE ? ESCAPE '\\'" for _ in patterns)
        for row in conn.execute(
            f"SELECT a.id AS audio_id, a.name, a.path, a.dir, a.duration, a.format, a.size "
            f"FROM audio_files a "
            f"WHERE {file_where} "
            f"ORDER BY a.name COLLATE NOCASE, a.id LIMIT ?",
            (*patterns, limit - len(result["items"])),
        ).fetchall():
            item = dict(row)
            if os.path.realpath(item.pop("path") or "") in track_paths:
                continue
            result["items"].append({"kind": "file", **item, "label": item["name"]})
    result["total"] = len(result["items"])
    return result


RELEASE_STATUSES = ("planned", "uploaded", "released")
RELEASE_KINDS = ("single", "ep", "album")
# De fase van één nummer op de release: van eerste idee tot master. Zo zie je
# in één oogopslag wat er nog moet voordat de uploaddeadline in zicht komt.
RELEASE_ITEM_STATUSES = ("idea", "progress", "mix", "master", "done")
RELEASE_SPLIT_ROLES = ("composer", "lyricist", "producer")
# Wat een medemaker nog moet doen: niets (akkoord), goedkeuren, of aanleveren.
RELEASE_SPLIT_STATES = ("pending", "approved", "action")


def _release_name(payload: dict) -> str:
    name = " ".join(str(payload.get("name") or "").split())[:80]
    if not name:
        raise ValueError("give the release a name")
    return name


def _release_kind(value, fallback: str = "album") -> str:
    kind = str(value or fallback).strip().lower()
    if kind not in RELEASE_KINDS:
        raise ValueError("choose single, EP or album")
    return kind


def _release_album_id(conn: sqlite3.Connection, value) -> int | None:
    """Het muziekalbum waar een release bij hoort, als het nog bestaat."""
    if value in (None, ""):
        return None
    try:
        album_id = int(value)
    except (TypeError, ValueError):
        raise ValueError("that album is not yours") from None
    if conn.execute("SELECT 1 FROM music_albums WHERE id = ?", (album_id,)).fetchone() is None:
        raise ValueError("that album is not in your music (any more)")
    return album_id


def _release_item_entry(conn: sqlite3.Connection, raw: dict) -> dict:
    """Lees één nummer uit een aanvraag: een project of een losse bounce."""
    raw = raw or {}
    kind = str(raw.get("kind") or "").strip().lower()
    if not kind:
        # Zonder soort bepaalt het veld dat ingevuld is wat dit nummer is.
        kind = "project" if raw.get("project_id") else "audio"
    status = str(raw.get("status") or "idea").strip().lower()
    if status not in RELEASE_ITEM_STATUSES:
        raise ValueError("unknown track phase")
    title = _music_text(raw.get("title"), MUSIC_TITLE_MAX)
    if kind in ("project", "flp", "logic"):
        try:
            project_id = int(raw.get("project_id") or raw.get("id"))
        except (TypeError, ValueError):
            raise ValueError("choose a project") from None
        row = conn.execute("SELECT title, name FROM projects WHERE id = ?",
                           (project_id,)).fetchone()
        if row is None:
            raise ValueError("that project is not in the index (any more)")
        return {"kind": "project", "project_id": project_id, "track_id": None,
                "title": title or (row["title"] or row["name"] or ""), "status": status}
    if kind in ("audio", "track", "bounce"):
        try:
            track_id = int(raw.get("track_id") or raw.get("id"))
        except (TypeError, ValueError):
            raise ValueError("choose a song") from None
        row = conn.execute("SELECT title, name FROM music_tracks WHERE id = ?",
                           (track_id,)).fetchone()
        if row is None:
            raise ValueError("that song is not in your music (any more)")
        return {"kind": "audio", "project_id": None, "track_id": track_id,
                "title": title or (row["title"] or row["name"] or ""), "status": status}
    raise ValueError("a track is a project or a bounce")


def _release_items_input(conn: sqlite3.Connection, payload: dict) -> list[dict] | None:
    """De nummers uit een aanvraag; ``None`` als de aanvraag ze niet noemt.

    Een planning van vóór de nummers-tabel stuurde ``project_ids``; dat blijft
    werken. Een album dat je als release plant stuurt alleen ``album_id``: dan
    worden de songs van dat album de nummers van de release.
    """
    if "items" in payload:
        source = payload.get("items") or []
    elif "project_ids" in payload:
        source = [{"kind": "project", "project_id": value}
                  for value in payload.get("project_ids") or []]
    elif payload.get("album_id"):
        album = music_album(conn, _release_album_id(conn, payload.get("album_id")))
        if album is None:
            raise ValueError("that album is not in your music (any more)")
        source = [{"kind": "audio", "track_id": track["id"]}
                  for track in album["tracks"]]
    else:
        return None
    if not isinstance(source, (list, tuple)):
        raise ValueError("send the tracks as a list")
    items = []
    seen: set[tuple[str, int]] = set()
    for raw in list(source)[:500]:
        try:
            entry = _release_item_entry(conn, raw if isinstance(raw, dict)
                                        else {"kind": "project", "project_id": raw})
        except ValueError:
            # Een lijst met een verdwenen project of song blijft bruikbaar: de
            # rest van de release telt. Los toevoegen meldt de fout wél.
            continue
        key = (entry["kind"], entry["project_id"] or entry["track_id"] or 0)
        if key in seen:
            continue
        seen.add(key)
        items.append(entry)
    return items


def _write_release_items(conn: sqlite3.Connection, release_id: int,
                         items: list[dict]) -> None:
    conn.execute("DELETE FROM release_items WHERE release_id = ?", (release_id,))
    now = time.time()
    conn.executemany(
        "INSERT INTO release_items(release_id, position, kind, project_id, track_id, "
        "                          title, status, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
        [(release_id, position, item["kind"], item.get("project_id"), item.get("track_id"),
          item.get("title"), item.get("status") or "idea", now)
         for position, item in enumerate(items)],
    )
    for row in conn.execute("SELECT id, project_id FROM release_items WHERE release_id = ? AND project_id IS NOT NULL",
                            (release_id,)).fetchall():
        _copy_credits_to_item(conn, row["id"], row["project_id"])


def _release_splits(conn: sqlite3.Connection, release_id: int) -> dict[int, list[dict]]:
    by_item: dict[int, list[dict]] = {}
    for row in conn.execute(
        "SELECT s.id, s.item_id, s.contact_id, s.name, s.role, s.share, s.status "
        "FROM release_splits s JOIN release_items i ON i.id = s.item_id "
        "WHERE i.release_id = ? ORDER BY s.id",
        (release_id,),
    ).fetchall():
        by_item.setdefault(row["item_id"], []).append(dict(row))
    return by_item


def _release_items(conn: sqlite3.Connection, release_id: int) -> list[dict]:
    """De nummers van een release: bounces én projecten die nog in de maak zijn."""
    rows = conn.execute(
        "SELECT i.id, i.position, i.kind, i.status, i.title AS own_title, "
        "       i.project_id, i.track_id, "
        "       p.title AS project_title, p.name AS project_name, "
        "       p.path AS project_path, p.dir AS project_dir, p.tempo AS project_tempo, "
        "       p.preview, p.linked_render, p.samples_missing, p.kind AS project_kind, "
        "       m.title AS track_title, m.name AS track_name, m.path AS track_path, "
        "       m.duration, m.format, m.artist, m.size, m.mtime AS track_mtime "
        "FROM release_items i "
        "LEFT JOIN projects p ON p.id = i.project_id "
        "LEFT JOIN music_tracks m ON m.id = i.track_id "
        "WHERE i.release_id = ? ORDER BY i.position, i.id",
        (release_id,),
    ).fetchall()
    splits = _release_splits(conn, release_id)
    items = []
    for row in rows:
        raw = dict(row)
        item = {
            "id": raw["id"],
            "position": raw["position"],
            "kind": raw["kind"],
            "status": raw["status"] or "idea",
            "project_id": raw["project_id"],
            "track_id": raw["track_id"],
            "own_title": raw["own_title"] or "",
            "splits": splits.get(raw["id"], []),
        }
        if raw["kind"] == "project":
            render = raw["linked_render"] or raw["preview"] or ""
            render_path = render
            if render and not os.path.isabs(render):
                render_path = os.path.join(raw["project_dir"] or "", render)
            has_render = bool(render) and os.path.isfile(render_path)
            item.update({
                "title": raw["project_title"] or raw["project_name"] or raw["own_title"] or "Untitled",
                "name": raw["project_name"] or "",
                "artist": "",
                "path": raw["project_path"] or "",
                "dir": raw["project_dir"] or "",
                "tempo": raw["project_tempo"],
                "samples_missing": raw["samples_missing"] or 0,
                "duration": None,
                "format": "",
                "source": "project",
                # Een project dat uit de index verdween laat zijn nummer staan,
                # zodat de planning niet stilzwijgend korter wordt.
                "exists": raw["project_id"] is not None,
                "has_render": has_render,
                "render": render_path if has_render else "",
            })
        else:
            path = raw["track_path"] or ""
            exists = bool(path) and os.path.isfile(path)
            item.update({
                "title": raw["track_title"] or raw["track_name"] or raw["own_title"] or "Untitled",
                "name": raw["track_name"] or "",
                "artist": raw["artist"] or "",
                "path": path,
                "dir": os.path.dirname(path),
                "tempo": None,
                "samples_missing": 0,
                "duration": raw["duration"],
                "format": raw["format"] or "",
                "source": "audio",
                "exists": exists,
                "has_render": exists,
                "render": path if exists else "",
            })
        total = round(sum(float(split["share"] or 0) for split in item["splits"]), 2)
        item["share_total"] = total
        item["share_ok"] = (not item["splits"]) or abs(total - 100) < 0.01
        item["share_warning"] = ("" if item["share_ok"]
                                 else f"the shares add up to {total:g}%, not 100%")
        items.append(item)
    return items


def release_plan(conn: sqlite3.Connection, release_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM release_plans WHERE id = ?", (release_id,)).fetchone()
    if row is None:
        return None
    release = dict(row)
    release["kind"] = release.get("kind") or "album"
    release["artist"] = release.get("artist") or ""
    release["note"] = release.get("note") or ""
    items = _release_items(conn, release_id)
    release["items"] = items
    # ``tracks`` blijft bestaan voor de hoes en de export: die kijken naar het
    # speelbare bestand van elk nummer, ongeacht of het een project of een bounce is.
    tracks = [dict(item, id=item.get("project_id") or item.get("track_id")) for item in items]
    release["tracks"] = tracks
    release["cover"] = _release_cover(conn, release, tracks)
    release.pop("cover_path", None)
    release["track_count"] = len(items)
    release["with_render"] = sum(1 for item in items if item["has_render"])
    release["without_render"] = release["track_count"] - release["with_render"]
    release["done"] = sum(1 for item in items if item["status"] == "done")
    release["progress"] = (round(release["done"] / release["track_count"] * 100)
                           if release["track_count"] else 0)
    release["share_issues"] = sum(1 for item in items if not item["share_ok"])
    # Eén creditregel is één persoon met één rol, net als een regel op de
    # BumaStemra-sheet; zo tellen de kaart en de sheet hetzelfde.
    release["collaborators"] = sum(len(item["splits"]) for item in items)
    release["splits_pending"] = sum(1 for item in items for split in item["splits"]
                                    if split["status"] != "approved")
    return release


def _release_cover(conn: sqlite3.Connection, release: dict, tracks: list[dict]) -> dict | None:
    """De hoes die bij een release hoort.

    Een hoes die je bij de release zelf kiest gaat voor. Anders lenen we de hoes
    van het muziekalbum waar de renders van deze release in staan: dan hoef je
    hem maar op één plek te koppelen.
    """
    path = release.get("cover_path") or ""
    if path:
        exists = os.path.isfile(path)
        return {"url": f"/api/release/agenda/{release['id']}/cover",
                "name": os.path.basename(path), "exists": exists,
                "source": "release", "album": ""}
    renders = {os.path.realpath(track["render"]) for track in tracks if track.get("render")}
    renders |= {track["render"] for track in tracks if track.get("render")}
    if not renders:
        return None
    marks = ",".join("?" for _ in renders)
    row = conn.execute(
        "SELECT a.id, a.path, a.name, m.name AS album, COUNT(DISTINCT t.id) AS hits "
        "FROM music_tracks t "
        "JOIN music_album_tracks at ON at.track_id = t.id "
        "JOIN music_album_assets a ON a.album_id = at.album_id AND a.kind = 'cover' "
        "JOIN music_albums m ON m.id = at.album_id "
        f"WHERE t.path IN ({marks}) "
        "GROUP BY a.id ORDER BY hits DESC, a.id DESC LIMIT 1",
        tuple(renders),
    ).fetchone()
    if row is None or not os.path.isfile(row["path"]):
        return None
    return {"url": f"/api/music/assets/{row['id']}/file", "name": row["name"],
            "exists": True, "source": "album", "album": row["album"]}


def release_cover_path(conn: sqlite3.Connection, release_id: int) -> str | None:
    """Het pad van de hoes die bij de release zelf gekozen is (als hij er nog is)."""
    row = conn.execute("SELECT cover_path FROM release_plans WHERE id = ?",
                       (release_id,)).fetchone()
    if row is None or not row["cover_path"] or not os.path.isfile(row["cover_path"]):
        return None
    return row["cover_path"]


def set_release_cover(conn: sqlite3.Connection, release_id: int,
                      path: str | None) -> dict | None:
    """Kies (of wis, met ``None``) de hoes van een release. Het bestand blijft staan."""
    if conn.execute("SELECT 1 FROM release_plans WHERE id = ?", (release_id,)).fetchone() is None:
        return None
    real = None
    if path:
        _kind, real, _info = _music_asset_input("cover", path)
    with conn:
        conn.execute("UPDATE release_plans SET cover_path = ?, updated_at = ? WHERE id = ?",
                     (real, time.time(), release_id))
    return release_plan(conn, release_id)


def release_plans(conn: sqlite3.Connection) -> list[dict]:
    return [release_plan(conn, row["id"]) for row in conn.execute(
        "SELECT id FROM release_plans ORDER BY release_date, id"
    ).fetchall()]


def create_release_plan(conn: sqlite3.Connection, payload: dict) -> dict:
    name = _release_name(payload)
    distributor = str(payload.get("distributor") or "").strip().lower()
    release_date = str(payload.get("release_date") or "").strip()
    items = _release_items_input(conn, payload)
    if not items:
        raise ValueError("choose at least one track")
    now = time.time()
    with conn:
        cursor = conn.execute(
            "INSERT INTO release_plans(name, distributor, release_date, status, kind, "
            "                          artist, note, album_id, created_at, updated_at) "
            "VALUES(?, ?, ?, 'planned', ?, ?, ?, ?, ?, ?)",
            (name, distributor, release_date, _release_kind(payload.get("kind")),
             _music_text(payload.get("artist"), MUSIC_NAME_MAX),
             _music_text(payload.get("note"), MUSIC_NOTE_MAX),
             _release_album_id(conn, payload.get("album_id")), now, now),
        )
        _write_release_items(conn, cursor.lastrowid, items)
    return release_plan(conn, cursor.lastrowid) or {}


def update_release_plan(conn: sqlite3.Connection, release_id: int,
                        payload: dict) -> dict | None:
    row = conn.execute("SELECT * FROM release_plans WHERE id = ?", (release_id,)).fetchone()
    if row is None:
        return None
    row = dict(row)
    name = _release_name(payload) if "name" in payload else row["name"]
    distributor = (str(payload.get("distributor") or "").strip().lower()
                   if "distributor" in payload else row["distributor"])
    release_date = (str(payload.get("release_date") or "").strip()
                    if "release_date" in payload else row["release_date"])
    status = str(payload.get("status") or row["status"]).strip().lower()
    if status not in RELEASE_STATUSES:
        raise ValueError("unknown release status")
    kind = (_release_kind(payload.get("kind")) if "kind" in payload
            else _release_kind(row.get("kind")))
    artist = (_music_text(payload.get("artist"), MUSIC_NAME_MAX) if "artist" in payload
              else (row.get("artist") or ""))
    note = (_music_text(payload.get("note"), MUSIC_NOTE_MAX) if "note" in payload
            else (row.get("note") or ""))
    album_id = (_release_album_id(conn, payload.get("album_id"))
                if "album_id" in payload else row.get("album_id"))
    items = None
    if any(field in payload for field in ("items", "project_ids", "album_id")):
        items = _release_items_input(conn, payload)
        if items is not None and not items:
            raise ValueError("choose at least one track")
    with conn:
        conn.execute(
            "UPDATE release_plans SET name = ?, distributor = ?, release_date = ?, "
            "status = ?, kind = ?, artist = ?, note = ?, album_id = ?, updated_at = ? "
            "WHERE id = ?",
            (name, distributor, release_date, status, kind, artist, note, album_id,
             time.time(), release_id),
        )
        if items is not None:
            _write_release_items(conn, release_id, items)
    return release_plan(conn, release_id)


def delete_release_plan(conn: sqlite3.Connection, release_id: int) -> bool:
    with conn:
        conn.execute(
            "DELETE FROM release_splits WHERE item_id IN "
            "(SELECT id FROM release_items WHERE release_id = ?)",
            (release_id,),
        )
        conn.execute("DELETE FROM release_items WHERE release_id = ?", (release_id,))
        conn.execute("DELETE FROM release_plan_tracks WHERE release_id = ?", (release_id,))
        cursor = conn.execute("DELETE FROM release_plans WHERE id = ?", (release_id,))
    return cursor.rowcount > 0


def _renumber_release_items(conn: sqlite3.Connection, release_id: int) -> None:
    rows = conn.execute(
        "SELECT id FROM release_items WHERE release_id = ? ORDER BY position, id",
        (release_id,),
    ).fetchall()
    for position, row in enumerate(rows):
        conn.execute("UPDATE release_items SET position = ? WHERE id = ?", (position, row["id"]))


def _move_release_project(conn: sqlite3.Connection, release_id: int, item_id: int,
                          entry: dict) -> None:
    """Zet een project dat al op de release staat op de gekozen fase."""
    with conn:
        conn.execute("UPDATE release_items SET status = ?, title = ? WHERE id = ?",
                     (entry["status"], entry.get("title"), item_id))
        # Credits die het project later kreeg, horen alsnog bij dit nummer;
        # bestaande splits blijven staan.
        _copy_credits_to_item(conn, item_id, entry["project_id"])
        conn.execute("UPDATE release_plans SET updated_at = ? WHERE id = ?",
                     (time.time(), release_id))


def add_release_item(conn: sqlite3.Connection, release_id: int, payload: dict) -> dict | None:
    """Zet één project of bounce op de release, achteraan."""
    if conn.execute("SELECT 1 FROM release_plans WHERE id = ?",
                    (release_id,)).fetchone() is None:
        return None
    entry = _release_item_entry(conn, payload or {})
    # Eén project staat maar één keer op een release: nog eens sturen is de fase
    # verzetten, niet een tweede regel met dezelfde titel erbij zetten.
    existing = None
    if entry["kind"] == "project" and entry.get("project_id") is not None:
        existing = conn.execute(
            "SELECT id FROM release_items WHERE release_id = ? AND kind = 'project'"
            " AND project_id = ? ORDER BY position, id LIMIT 1",
            (release_id, entry["project_id"]),
        ).fetchone()
    elif entry["kind"] == "audio" and entry.get("track_id") is not None:
        # Dezelfde bounce nog eens toevoegen voegt niets toe: hij staat er al.
        existing = conn.execute(
            "SELECT id FROM release_items WHERE release_id = ? AND kind = 'audio'"
            " AND track_id = ? ORDER BY position, id LIMIT 1",
            (release_id, entry["track_id"]),
        ).fetchone()
    if existing is not None:
        if entry["kind"] == "project":
            _move_release_project(conn, release_id, existing["id"], entry)
        return release_plan(conn, release_id)
    try:
        with conn:
            position = conn.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM release_items WHERE release_id = ?",
                (release_id,),
            ).fetchone()[0]
            cursor = conn.execute(
                "INSERT INTO release_items(release_id, position, kind, project_id, track_id, "
                "                          title, status, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (release_id, position, entry["kind"], entry.get("project_id"),
                 entry.get("track_id"), entry.get("title"), entry["status"], time.time()),
            )
            _copy_credits_to_item(conn, cursor.lastrowid, entry.get("project_id"))
            conn.execute("UPDATE release_plans SET updated_at = ? WHERE id = ?",
                         (time.time(), release_id))
    except sqlite3.IntegrityError:
        # Twee aanvragen tegelijk: de unieke index houdt de tweede insert tegen.
        # Die zet dan de fase van de rij die de ander net maakte.
        if entry["kind"] == "project":
            winner = conn.execute(
                "SELECT id FROM release_items WHERE release_id = ? AND kind = 'project'"
                " AND project_id = ?", (release_id, entry.get("project_id")),
            ).fetchone()
            if winner is None:
                raise
            _move_release_project(conn, release_id, winner["id"], entry)
        else:
            winner = conn.execute(
                "SELECT 1 FROM release_items WHERE release_id = ? AND kind = 'audio'"
                " AND track_id = ?", (release_id, entry.get("track_id")),
            ).fetchone()
            if winner is None:
                raise
    return release_plan(conn, release_id)


def update_release_item(conn: sqlite3.Connection, release_id: int, item_id: int,
                        payload: dict) -> dict | None:
    """Verzet de fase van een nummer, hernoem het of schuif het op of neer."""
    row = conn.execute(
        "SELECT * FROM release_items WHERE id = ? AND release_id = ?", (item_id, release_id)
    ).fetchone()
    if row is None:
        return None
    status = str(payload.get("status") or row["status"]).strip().lower()
    if status not in RELEASE_ITEM_STATUSES:
        raise ValueError("unknown track phase")
    title = (_music_text(payload.get("title"), MUSIC_TITLE_MAX)
             if "title" in payload else row["title"])
    with conn:
        conn.execute("UPDATE release_items SET status = ?, title = ? WHERE id = ?",
                     (status, title, item_id))
        delta = int(payload.get("delta") or 0)
        if delta:
            ordered = [item["id"] for item in conn.execute(
                "SELECT id FROM release_items WHERE release_id = ? ORDER BY position, id",
                (release_id,)).fetchall()]
            index = ordered.index(item_id)
            target = index + (1 if delta > 0 else -1)
            if 0 <= target < len(ordered):
                ordered[index], ordered[target] = ordered[target], ordered[index]
                for position, moved in enumerate(ordered):
                    conn.execute("UPDATE release_items SET position = ? WHERE id = ?",
                                 (position, moved))
        conn.execute("UPDATE release_plans SET updated_at = ? WHERE id = ?",
                     (time.time(), release_id))
    return release_plan(conn, release_id)


def remove_release_item(conn: sqlite3.Connection, release_id: int,
                        item_id: int) -> dict | None:
    """Haal een nummer van de release; het project en de audio blijven staan."""
    if conn.execute("SELECT 1 FROM release_items WHERE id = ? AND release_id = ?",
                    (item_id, release_id)).fetchone() is None:
        return None
    with conn:
        conn.execute("DELETE FROM release_splits WHERE item_id = ?", (item_id,))
        conn.execute("DELETE FROM release_items WHERE id = ?", (item_id,))
        _renumber_release_items(conn, release_id)
        conn.execute("UPDATE release_plans SET updated_at = ? WHERE id = ?",
                     (time.time(), release_id))
    return release_plan(conn, release_id)


def _share_number(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("give the share as a percentage") from None
    if number != number or number < 0 or number > 100:
        raise ValueError("a share is between 0 and 100 percent")
    return round(number, 2)


def _split_role(value) -> str:
    role = str(value or "composer").strip().lower()
    if role not in RELEASE_SPLIT_ROLES:
        raise ValueError("a writer is a composer, lyricist or producer")
    return role


def _split_state(value) -> str:
    state = str(value or "pending").strip().lower()
    if state not in RELEASE_SPLIT_STATES:
        raise ValueError("unknown collaborator status")
    return state


def replace_release_splits(conn: sqlite3.Connection, release_id: int, item_id: int,
                           payload: dict) -> dict | None:
    """Vervang de makers van één nummer in één keer.

    De aandelen worden niet zelf op 100 gezet: tijdens het invullen klopt de
    lijst zelden meteen, dus de app waarschuwt in plaats van te blokkeren.
    """
    if conn.execute("SELECT 1 FROM release_items WHERE id = ? AND release_id = ?",
                    (item_id, release_id)).fetchone() is None:
        return None
    splits = _parse_splits(conn, (payload or {}).get("splits"))
    with conn:
        conn.execute("DELETE FROM release_splits WHERE item_id = ?", (item_id,))
        now = time.time()
        conn.executemany(
            "INSERT INTO release_splits(item_id, contact_id, name, role, share, status, "
            "                           created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
            [(item_id, split["contact_id"], split["name"], split["role"],
              split["share"], split["state"], now) for split in splits],
        )
        conn.execute("UPDATE release_plans SET updated_at = ? WHERE id = ?",
                     (time.time(), release_id))
        # Het project had nog geen credits? Dan bewaart het deze, voor de volgende release.
        row = conn.execute("SELECT project_id FROM release_items WHERE id = ?", (item_id,)).fetchone()
        if splits and row and row["project_id"] and not conn.execute(
                "SELECT 1 FROM project_credits WHERE project_id = ?", (row["project_id"],)).fetchone():
            _write_project_credits(conn, row["project_id"], splits)
    return release_plan(conn, release_id)


def _parse_splits(conn: sqlite3.Connection, raw_splits) -> list[dict]:
    """Makers uit een verzoek: naam (of contactkaart), rol en aandeel, nagekeken."""
    if raw_splits is None:
        raw_splits = []
    if not isinstance(raw_splits, (list, tuple)):
        raise ValueError("send the writers as a list")
    if len(raw_splits) > 40:
        raise ValueError("that is too many writers for one track")
    splits = []
    for raw in raw_splits:
        if not isinstance(raw, dict):
            continue
        name = _music_text(raw.get("name"), MUSIC_NAME_MAX)
        contact_id = None
        if raw.get("contact_id") not in (None, ""):
            try:
                contact_id = int(raw.get("contact_id"))
            except (TypeError, ValueError):
                raise ValueError("that contact is not in your address book") from None
            found = conn.execute("SELECT id, name FROM contacts WHERE id = ?",
                                 (contact_id,)).fetchone()
            if found is None:
                raise ValueError("that contact is not in your address book (any more)")
            name = name or " ".join(str(found["name"]).split())
        if not name:
            raise ValueError("give every writer a name")
        if contact_id is None:
            # Dezelfde naam als een contactkaart? Dan blijft die kaart gekoppeld.
            match = contact_by_name(conn, name)
            contact_id = match["id"] if match else None
        splits.append({"contact_id": contact_id, "name": name,
                       "role": _split_role(raw.get("role")),
                       "share": _share_number(raw.get("share", 0)),
                       "state": _split_state(raw.get("status") or raw.get("state"))})
    return splits


def _write_project_credits(conn: sqlite3.Connection, project_id: int, splits: list[dict]) -> None:
    conn.execute("DELETE FROM project_credits WHERE project_id = ?", (project_id,))
    now = time.time()
    conn.executemany(
        "INSERT INTO project_credits(project_id, contact_id, name, role, share, created_at) "
        "VALUES(?, ?, ?, ?, ?, ?)",
        [(project_id, split["contact_id"], split["name"], split["role"], split["share"], now)
         for split in splits],
    )


def project_credits(conn: sqlite3.Connection, project_id: int) -> dict:
    """De makers van een project, met het totaal en of dat 100% is."""
    credits = [dict(row) for row in conn.execute(
        "SELECT id, contact_id, name, role, share FROM project_credits WHERE project_id = ? ORDER BY id",
        (project_id,))]
    total = round(sum(item["share"] for item in credits), 2)
    return {"credits": credits, "total": total, "complete": abs(total - 100) < 0.01 if credits else False}


def replace_project_credits(conn: sqlite3.Connection, project_id: int, payload: dict) -> dict | None:
    """Vervang de makers van een project in één keer. Net als bij een release
    waarschuwt de app als het niet op 100% uitkomt; hij vult niets zelf aan."""
    if conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
        return None
    splits = _parse_splits(conn, (payload or {}).get("credits"))
    with conn:
        _write_project_credits(conn, project_id, splits)
    return project_credits(conn, project_id)


def _copy_credits_to_item(conn: sqlite3.Connection, item_id: int, project_id: int | None) -> None:
    """Een project op een release: zijn credits worden de splits van dat nummer."""
    if not project_id:
        return
    rows = conn.execute("SELECT contact_id, name, role, share FROM project_credits WHERE project_id = ? ORDER BY id",
                        (project_id,)).fetchall()
    if not rows or conn.execute("SELECT 1 FROM release_splits WHERE item_id = ?", (item_id,)).fetchone():
        return
    now = time.time()
    conn.executemany(
        "INSERT INTO release_splits(item_id, contact_id, name, role, share, status, created_at) "
        "VALUES(?, ?, ?, ?, ?, 'pending', ?)",
        [(item_id, row["contact_id"], row["name"], row["role"], row["share"], now) for row in rows],
    )


def music_albums(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT a.*, COUNT(t.track_id) AS track_count, "
        "       COALESCE(SUM(m.duration), 0) AS duration, "
        "       COALESCE(SUM(m.size), 0) AS bytes "
        "FROM music_albums a "
        "LEFT JOIN music_album_tracks t ON t.album_id = a.id "
        "LEFT JOIN music_tracks m ON m.id = t.track_id "
        "GROUP BY a.id ORDER BY a.updated_at DESC, a.id DESC"
    ).fetchall()
    return [dict(row) for row in rows]


def music_album(conn: sqlite3.Connection, album_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM music_albums WHERE id = ?", (album_id,)).fetchone()
    if row is None:
        return None
    album = dict(row)
    rows = conn.execute(
        "SELECT m.*, t.position FROM music_album_tracks t "
        "JOIN music_tracks m ON m.id = t.track_id "
        "WHERE t.album_id = ? ORDER BY t.position, m.id",
        (album_id,),
    ).fetchall()
    tracks = []
    for track_row in rows:
        track = dict(track_row)
        track["exists"] = os.path.isfile(track["path"])
        track["artist"] = track.get("artist") or album.get("artist") or ""
        track["url"] = f"/api/music/tracks/{track['id']}/audio"
        tracks.append(track)
    album["tracks"] = tracks
    album["track_count"] = len(tracks)
    album["duration"] = sum(track.get("duration") or 0 for track in tracks)
    album["bytes"] = sum(track.get("size") or 0 for track in tracks)
    album["missing"] = sum(1 for track in tracks if not track["exists"])
    album["cover"] = None
    album["videos"] = []
    album["notes"] = []
    album["board"] = None
    for asset_row in conn.execute(
        "SELECT id, kind, path, name, size, mtime, added_at FROM music_album_assets "
        "WHERE album_id = ? ORDER BY id",
        (album_id,),
    ).fetchall():
        asset = dict(asset_row)
        asset["exists"] = os.path.isfile(asset["path"])
        asset["url"] = f"/api/music/assets/{asset['id']}/file"
        if asset["kind"] == "cover":
            # Eén hoes per album; een oudere rij zou alleen van een vorige
            # versie kunnen zijn en telt niet mee.
            if album["cover"] is None:
                album["cover"] = asset
        else:
            album["videos"].append(asset)
    album["notes"] = [dict(row) for row in conn.execute(
        "SELECT id, body, created_at, updated_at FROM music_album_notes "
        "WHERE album_id = ? ORDER BY created_at, id",
        (album_id,),
    ).fetchall()]
    board_row = conn.execute(
        "SELECT data, updated_at FROM music_album_boards WHERE album_id = ?",
        (album_id,),
    ).fetchone()
    if board_row is not None:
        try:
            board_data = json.loads(board_row["data"])
        except (TypeError, ValueError):
            board_data = None
        if isinstance(board_data, dict):
            album["board"] = {"data": board_data, "updated_at": board_row["updated_at"]}
    return album


def _music_asset_input(kind: str, path: str) -> tuple[str, str, os.stat_result]:
    """Controleer een hoes of video en geef (kind, echt pad, stat) terug."""
    kind = str(kind or "").strip().lower()
    if kind not in ("cover", "video"):
        raise ValueError("choose a cover image or a video")
    real = os.path.realpath(os.path.expanduser(str(path or "").strip()))
    extension = os.path.splitext(real)[1].lower()
    allowed = MUSIC_IMAGE_EXTS if kind == "cover" else MUSIC_VIDEO_EXTS
    if extension not in allowed:
        wanted = ("a cover image (png, jpg, webp or gif)" if kind == "cover"
                  else "a video (mp4, mov, webm…)")
        raise ValueError(f"{os.path.basename(real) or 'that file'} is not {wanted}")
    try:
        info = os.stat(real)
    except OSError:
        raise ValueError(
            f"{os.path.basename(real) or 'that file'} is not on this disk (any more)"
        ) from None
    if not stat_module.S_ISREG(info.st_mode):
        raise ValueError("only files can go with an album")
    return kind, real, info


def music_add_asset(conn: sqlite3.Connection, album_id: int, kind: str,
                    path: str) -> dict | None:
    """Hang een hoes of video aan een album; het bestand blijft staan waar het staat."""
    if conn.execute("SELECT 1 FROM music_albums WHERE id = ?", (album_id,)).fetchone() is None:
        return None
    kind, real, info = _music_asset_input(kind, path)
    now = time.time()
    with conn:
        if kind == "cover":
            # Een nieuwe hoes vervangt de oude; het bestand zelf wordt nooit
            # aangeraakt, alleen de verwijzing in de index.
            conn.execute(
                "DELETE FROM music_album_assets WHERE album_id = ? AND kind = 'cover'",
                (album_id,),
            )
        conn.execute(
            "INSERT INTO music_album_assets(album_id, kind, path, name, size, mtime, added_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (album_id, kind, real, os.path.basename(real), info.st_size, info.st_mtime, now),
        )
        conn.execute("UPDATE music_albums SET updated_at = ? WHERE id = ?", (now, album_id))
    return music_album(conn, album_id)


def music_remove_asset(conn: sqlite3.Connection, album_id: int,
                       asset_id: int) -> dict | None:
    """Haal een hoes of video uit het album; het bestand blijft staan."""
    if conn.execute("SELECT 1 FROM music_albums WHERE id = ?", (album_id,)).fetchone() is None:
        return None
    with conn:
        conn.execute(
            "DELETE FROM music_album_assets WHERE id = ? AND album_id = ?",
            (asset_id, album_id),
        )
        conn.execute("UPDATE music_albums SET updated_at = ? WHERE id = ?", (time.time(), album_id))
    return music_album(conn, album_id)


def music_asset(conn: sqlite3.Connection, asset_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM music_album_assets WHERE id = ?", (asset_id,)).fetchone()
    if row is None:
        return None
    asset = dict(row)
    asset["exists"] = os.path.isfile(asset["path"])
    return asset


def music_add_note(conn: sqlite3.Connection, album_id: int, body: str) -> dict | None:
    """Een notitie bij het album zelf (niet de notitie die meegaat in de zip)."""
    if conn.execute("SELECT 1 FROM music_albums WHERE id = ?", (album_id,)).fetchone() is None:
        return None
    text = str(body or "").strip()[:MUSIC_NOTE_MAX]
    if not text:
        raise ValueError("write something first")
    now = time.time()
    with conn:
        conn.execute(
            "INSERT INTO music_album_notes(album_id, body, created_at, updated_at) "
            "VALUES(?, ?, ?, ?)",
            (album_id, text, now, now),
        )
        conn.execute("UPDATE music_albums SET updated_at = ? WHERE id = ?", (now, album_id))
    return music_album(conn, album_id)


def music_update_note(conn: sqlite3.Connection, note_id: int, body: str) -> dict | None:
    row = conn.execute(
        "SELECT album_id FROM music_album_notes WHERE id = ?", (note_id,)
    ).fetchone()
    if row is None:
        return None
    text = str(body or "").strip()[:MUSIC_NOTE_MAX]
    if not text:
        raise ValueError("a note cannot be empty")
    now = time.time()
    with conn:
        conn.execute(
            "UPDATE music_album_notes SET body = ?, updated_at = ? WHERE id = ?",
            (text, now, note_id),
        )
        conn.execute("UPDATE music_albums SET updated_at = ? WHERE id = ?", (now, row["album_id"]))
    return music_album(conn, row["album_id"])


def music_delete_note(conn: sqlite3.Connection, note_id: int) -> dict | None:
    row = conn.execute(
        "SELECT album_id FROM music_album_notes WHERE id = ?", (note_id,)
    ).fetchone()
    if row is None:
        return None
    with conn:
        conn.execute("DELETE FROM music_album_notes WHERE id = ?", (note_id,))
        conn.execute(
            "UPDATE music_albums SET updated_at = ? WHERE id = ?",
            (time.time(), row["album_id"]),
        )
    return music_album(conn, row["album_id"])


def _board_number(value, fallback: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if number != number or number in (float("inf"), float("-inf")):
        return fallback
    return round(max(-10000.0, min(10000.0, number)), 1)


def music_save_board(conn: sqlite3.Connection, album_id: int, data) -> dict | None:
    """Bewaar het whiteboard van een album als tekenstreken en tekstideeën.

    Wat de browser stuurt wordt opnieuw opgebouwd: alleen bekende velden met
    getallen en korte tekst komen erdoor, zodat een kapotte of veel te grote
    tekening de index niet vult.
    """
    if conn.execute("SELECT 1 FROM music_albums WHERE id = ?", (album_id,)).fetchone() is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("that is not a whiteboard")
    clean: dict = {"strokes": [], "ideas": []}
    for stroke in (data.get("strokes") or [])[:4000]:
        if not isinstance(stroke, dict):
            continue
        points = []
        for point in (stroke.get("p") or [])[:4000]:
            if not isinstance(point, (list, tuple)) or len(point) < 2:
                continue
            points.append([_board_number(point[0]), _board_number(point[1])])
        if len(points) < 2:
            continue
        color = _music_text(stroke.get("c"), 24) or "#ffffff"
        clean["strokes"].append({
            "c": color,
            "w": max(1.0, min(64.0, _board_number(stroke.get("w"), 4.0))),
            "p": points,
        })
    for idea in (data.get("ideas") or [])[:200]:
        if not isinstance(idea, dict):
            continue
        text = _music_text(idea.get("text"), MUSIC_IDEA_MAX)
        if not text:
            continue
        clean["ideas"].append({
            "x": _board_number(idea.get("x")),
            "y": _board_number(idea.get("y")),
            "text": text,
            "c": _music_text(idea.get("c"), 24) or "#ffe066",
        })
    raw = json.dumps(clean, ensure_ascii=False)
    if len(raw) > MUSIC_BOARD_MAX:
        raise ValueError("this whiteboard is too big to keep; clear a corner and try again")
    now = time.time()
    with conn:
        if conn.execute("SELECT 1 FROM music_album_boards WHERE album_id = ?",
                        (album_id,)).fetchone() is None:
            conn.execute(
                "INSERT INTO music_album_boards(album_id, data, updated_at) VALUES(?, ?, ?)",
                (album_id, raw, now),
            )
        else:
            conn.execute(
                "UPDATE music_album_boards SET data = ?, updated_at = ? WHERE album_id = ?",
                (raw, now, album_id),
            )
        conn.execute("UPDATE music_albums SET updated_at = ? WHERE id = ?", (now, album_id))
    return {"album_id": album_id, "board": clean, "updated_at": now}


def create_music_pack(conn: sqlite3.Connection, payload: dict) -> dict:
    """Leg een ontvangen muziekpakket vast; de audio staat al in ``folder``."""
    name = _music_text(payload.get("name"), MUSIC_NAME_MAX) or "Shared music"
    folder = str(payload.get("folder") or "").strip()
    try:
        created = float(payload.get("created_at") or time.time())
    except (TypeError, ValueError):
        created = time.time()
    cursor = conn.execute(
        "INSERT INTO music_packs(name, artist, note, from_name, folder, allow_edit, created_at) "
        "VALUES(?, ?, ?, ?, ?, ?, ?)",
        (name, _music_text(payload.get("artist"), MUSIC_TITLE_MAX),
         _music_text(payload.get("note"), MUSIC_NOTE_MAX),
         _music_text(payload.get("from_name"), MUSIC_TITLE_MAX),
         os.path.abspath(os.path.expanduser(folder)) if folder else "",
         1 if payload.get("allow_edit") else 0, created),
    )
    conn.commit()
    return music_pack(conn, cursor.lastrowid) or {}


def _editable_pack(conn: sqlite3.Connection, pack_id: int):
    """Het pakket, mits de afzender aanpassen toestond.

    None betekent: dit pakket bestaat niet. Een PermissionError betekent: het
    bestaat wel, maar het is luisteren alleen — de afzender stuurde het zo.
    """
    row = conn.execute("SELECT * FROM music_packs WHERE id = ?", (pack_id,)).fetchone()
    if row is None:
        return None
    if not row["allow_edit"]:
        raise PermissionError(
            "this shared album is listen-only: the sender did not allow changes"
        )
    return row


def update_music_pack(conn: sqlite3.Connection, pack_id: int, payload: dict) -> dict | None:
    row = _editable_pack(conn, pack_id)
    if row is None:
        return None
    name = _music_text(payload.get("name"), MUSIC_NAME_MAX) or row["name"]
    artist = _music_text(payload.get("artist"), MUSIC_TITLE_MAX) if "artist" in payload else row["artist"]
    note = _music_text(payload.get("note"), MUSIC_NOTE_MAX) if "note" in payload else row["note"]
    conn.execute(
        "UPDATE music_packs SET name = ?, artist = ?, note = ? WHERE id = ?",
        (name, artist, note, pack_id),
    )
    conn.commit()
    return music_pack(conn, pack_id)


def move_pack_track(conn: sqlite3.Connection, pack_id: int, payload: dict) -> dict | None:
    """Zet een song één plek op of neer in een pakket dat je mag aanpassen."""
    row = _editable_pack(conn, pack_id)
    if row is None:
        return None
    try:
        track_id = int(payload.get("track_id"))
        delta = -1 if int(payload.get("delta") or 0) < 0 else 1
    except (TypeError, ValueError):
        raise ValueError("that is not a track") from None
    order = [item["track_id"] for item in conn.execute(
        "SELECT track_id FROM music_pack_tracks WHERE pack_id = ? ORDER BY position, track_id",
        (pack_id,),
    )]
    if track_id not in order:
        raise ValueError("that song is not in this album")
    index = order.index(track_id)
    target = index + delta
    if target < 0 or target >= len(order):
        return music_pack(conn, pack_id)
    order[index], order[target] = order[target], order[index]
    with conn:
        for position, item in enumerate(order):
            conn.execute(
                "UPDATE music_pack_tracks SET position = ? WHERE pack_id = ? AND track_id = ?",
                (position, pack_id, item),
            )
    return music_pack(conn, pack_id)


def remove_track_from_pack(conn: sqlite3.Connection, pack_id: int,
                           track_id: int) -> dict | None:
    """Haal een song uit een pakket dat je mag aanpassen; het bestand blijft."""
    row = _editable_pack(conn, pack_id)
    if row is None:
        return None
    with conn:
        conn.execute(
            "DELETE FROM music_pack_tracks WHERE pack_id = ? AND track_id = ?",
            (pack_id, track_id),
        )
        order = [item["track_id"] for item in conn.execute(
            "SELECT track_id FROM music_pack_tracks WHERE pack_id = ? ORDER BY position, track_id",
            (pack_id,),
        )]
        for position, item in enumerate(order):
            conn.execute(
                "UPDATE music_pack_tracks SET position = ? WHERE pack_id = ? AND track_id = ?",
                (position, pack_id, item),
            )
    return music_pack(conn, pack_id)


def add_tracks_to_pack(conn: sqlite3.Connection, pack_id: int,
                       track_ids) -> dict | None:
    """Zet tracks in een pakket; een track die er al in zit telt niet dubbel."""
    if conn.execute("SELECT 1 FROM music_packs WHERE id = ?", (pack_id,)).fetchone() is None:
        return None
    try:
        wanted = [int(value) for value in (track_ids or [])]
    except (TypeError, ValueError):
        raise ValueError("that is not a track") from None
    position = conn.execute(
        "SELECT COALESCE(MAX(position), -1) + 1 FROM music_pack_tracks WHERE pack_id = ?",
        (pack_id,),
    ).fetchone()[0]
    for track_id in wanted:
        if conn.execute("SELECT 1 FROM music_tracks WHERE id = ?", (track_id,)).fetchone() is None:
            continue
        conn.execute(
            "INSERT OR IGNORE INTO music_pack_tracks(pack_id, track_id, position) VALUES(?, ?, ?)",
            (pack_id, track_id, position),
        )
        position += 1
    conn.commit()
    return music_pack(conn, pack_id)


def music_pack(conn: sqlite3.Connection, pack_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM music_packs WHERE id = ?", (pack_id,)).fetchone()
    if row is None:
        return None
    pack = dict(row)
    rows = conn.execute(
        "SELECT m.*, t.position FROM music_pack_tracks t "
        "JOIN music_tracks m ON m.id = t.track_id "
        "WHERE t.pack_id = ? ORDER BY t.position, m.id",
        (pack_id,),
    ).fetchall()
    tracks = []
    for track_row in rows:
        track = dict(track_row)
        track["exists"] = os.path.isfile(track["path"])
        track["artist"] = track.get("artist") or pack.get("artist") or ""
        track["url"] = f"/api/music/tracks/{track['id']}/audio"
        track.pop("path", None)
        tracks.append(track)
    pack["tracks"] = tracks
    pack["track_count"] = len(tracks)
    pack["duration"] = sum(track.get("duration") or 0 for track in tracks)
    pack["bytes"] = sum(track.get("size") or 0 for track in tracks)
    pack["missing"] = sum(1 for track in tracks if not track["exists"])
    pack["folder"] = pack.get("folder") or ""
    pack["folder_exists"] = bool(pack["folder"]) and os.path.isdir(pack["folder"])
    return pack


def music_packs(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT p.*, COUNT(t.track_id) AS track_count, "
        "       COALESCE(SUM(m.duration), 0) AS duration, "
        "       COALESCE(SUM(m.size), 0) AS bytes "
        "FROM music_packs p "
        "LEFT JOIN music_pack_tracks t ON t.pack_id = p.id "
        "LEFT JOIN music_tracks m ON m.id = t.track_id "
        "GROUP BY p.id ORDER BY p.created_at DESC, p.id DESC"
    ).fetchall()
    return [dict(row) for row in rows]


def delete_music_pack(conn: sqlite3.Connection, pack_id: int) -> bool:
    """Haal het pakket uit de index; de bestanden ruimt ``prune_shared_audio`` op."""
    with conn:
        cursor = conn.execute("DELETE FROM music_packs WHERE id = ?", (pack_id,))
    return cursor.rowcount > 0


REFERRING_TRACKS = (
    "SELECT DISTINCT m.path FROM music_tracks m "
    "WHERE m.id IN (SELECT track_id FROM music_pack_tracks) "
    "   OR m.id IN (SELECT track_id FROM music_album_tracks)"
)


def _referenced_track_paths(conn: sqlite3.Connection) -> set[str]:
    """De bestanden waar nog minstens één album of pakket naar wijst."""
    return {os.path.realpath(row["path"]) for row in conn.execute(REFERRING_TRACKS)
            if row["path"]}


def _inside(root: str, path: str) -> bool:
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:  # verschillende schijven of een leeg pad
        return False


SHARED_AUDIO_SUFFIXES = (".wav", ".mp3", ".aiff", ".aif", ".flac", ".m4a", ".ogg", ".opus")


def prune_shared_audio(conn: sqlite3.Connection, root: str,
                       folder: str | None = None) -> dict:
    """Haal de bestanden van één verwijderd gedeeld pakket van je schijf.

    Alleen binnen ``folder`` — de map van dat ene pakket, die binnen ``root``
    moet liggen — en alleen bestanden waar geen enkel album of pakket in de
    index meer naar wijst. Zonder ``folder`` gebeurt er niets: het verwijderen
    van het ene pakket mag nooit de hoes of het manifest van een ander pakket
    meenemen. De lege mappen van het pakket gaan mee, ``root`` zelf niet.
    """
    counts = {"removed": 0, "folders": 0}
    raw = str(root or "").strip()
    if not raw or not folder:
        return counts
    root = os.path.realpath(os.path.expanduser(raw))
    if not os.path.isdir(root):
        return counts
    target = os.path.realpath(os.path.expanduser(str(folder)))
    if target == root or not _inside(root, target) or not os.path.isdir(target):
        return counts
    referenced = _referenced_track_paths(conn)
    # De index bewaart het pad zoals het binnenkwam; op macOS ( /var tegenover
    # /private/var) hoeft dat niet hetzelfde te zijn als het echte pad. Daarom
    # zoeken we de rij erbij via realpath en verwijderen we op id.
    rows_by_real: dict[str, list[int]] = {}
    for row in conn.execute("SELECT id, path FROM music_tracks"):
        if row["path"]:
            rows_by_real.setdefault(os.path.realpath(row["path"]), []).append(row["id"])
    # Staat er nog een bestand van een bestaand album of pakket in deze map,
    # dan blijft de map leven: alleen losse audio mag weg, het manifest en de
    # hoes horen bij dat pakket. Anders is de map van een verdwenen pakket en
    # gaat alles mee.
    live = False
    for base, _dirs, files in os.walk(target):
        for name in files:
            if os.path.realpath(os.path.join(base, name)) in referenced:
                live = True
                break
        if live:
            break
    removed: list[str] = []
    for base, _dirs, files in os.walk(target):
        for name in files:
            path = os.path.join(base, name)
            real = os.path.realpath(path)
            if real in referenced or not _inside(target, real):
                continue
            extension = os.path.splitext(real)[1].lower()
            if live and extension not in SHARED_AUDIO_SUFFIXES:
                continue
            try:
                os.remove(real)
            except OSError:
                continue
            removed.append(real)
            # Het manifest van de zip telt niet als audio: alleen wat je hoort
            # is een bestand dat de gebruiker ziet verdwijnen.
            if extension in SHARED_AUDIO_SUFFIXES:
                counts["removed"] += 1
    gone = [track_id for real in removed for track_id in rows_by_real.get(real, [])]
    if gone:
        # De trackrijen van die bestanden horen er ook niet meer te zijn.
        with conn:
            conn.executemany("DELETE FROM music_tracks WHERE id = ?",
                             [(track_id,) for track_id in gone])
    for base, _dirs, files in os.walk(target, topdown=False):
        real = os.path.realpath(base)
        if real == root or not _inside(target, real):
            continue
        try:
            if not os.listdir(real):
                os.rmdir(real)
                counts["folders"] += 1
        except OSError:
            continue
    return counts


def create_music_album(conn: sqlite3.Connection, payload: dict) -> dict:
    name = _music_text(payload.get("name"), MUSIC_NAME_MAX)
    if not name:
        raise ValueError("give the album a name")
    now = time.time()
    cursor = conn.execute(
        "INSERT INTO music_albums(name, artist, note, from_name, created_at, updated_at) "
        "VALUES(?, ?, ?, ?, ?, ?)",
        (name, _music_text(payload.get("artist"), MUSIC_TITLE_MAX),
         _music_text(payload.get("note"), MUSIC_NOTE_MAX),
         _music_text(payload.get("from_name"), MUSIC_TITLE_MAX), now, now),
    )
    conn.commit()
    return music_album(conn, cursor.lastrowid) or {}


def update_music_album(conn: sqlite3.Connection, album_id: int, payload: dict) -> dict | None:
    row = conn.execute("SELECT * FROM music_albums WHERE id = ?", (album_id,)).fetchone()
    if row is None:
        return None
    name = _music_text(payload.get("name"), MUSIC_NAME_MAX) or row["name"]
    artist = _music_text(payload.get("artist"), MUSIC_TITLE_MAX) if "artist" in payload else row["artist"]
    note = _music_text(payload.get("note"), MUSIC_NOTE_MAX) if "note" in payload else row["note"]
    conn.execute(
        "UPDATE music_albums SET name = ?, artist = ?, note = ?, updated_at = ? WHERE id = ?",
        (name, artist, note, time.time(), album_id),
    )
    conn.commit()
    return music_album(conn, album_id)


def delete_music_album(conn: sqlite3.Connection, album_id: int) -> bool:
    """Verwijder het album en zijn volgorde; de audiobestanden blijven staan.

    Hoes, video's, notities en het whiteboard horen bij het album en gaan mee.
    De bestanden op schijf worden nooit aangeraakt, ook de hoes niet.
    """
    with conn:
        conn.execute("DELETE FROM music_album_assets WHERE album_id = ?", (album_id,))
        conn.execute("DELETE FROM music_album_notes WHERE album_id = ?", (album_id,))
        conn.execute("DELETE FROM music_album_boards WHERE album_id = ?", (album_id,))
        cursor = conn.execute("DELETE FROM music_albums WHERE id = ?", (album_id,))
    return cursor.rowcount > 0


def add_tracks_to_album(conn: sqlite3.Connection, album_id: int,
                        track_ids) -> dict | None:
    """Zet tracks achteraan het album; een track die er al in zit telt niet dubbel."""
    if conn.execute("SELECT 1 FROM music_albums WHERE id = ?", (album_id,)).fetchone() is None:
        return None
    try:
        wanted = [int(value) for value in (track_ids or [])]
    except (TypeError, ValueError):
        raise ValueError("that is not a track") from None
    position = conn.execute(
        "SELECT COALESCE(MAX(position), -1) + 1 FROM music_album_tracks WHERE album_id = ?",
        (album_id,),
    ).fetchone()[0]
    added = 0
    for track_id in wanted:
        if conn.execute("SELECT 1 FROM music_tracks WHERE id = ?", (track_id,)).fetchone() is None:
            continue
        cursor = conn.execute(
            "INSERT OR IGNORE INTO music_album_tracks(album_id, track_id, position) VALUES(?, ?, ?)",
            (album_id, track_id, position + added),
        )
        added += cursor.rowcount
    if added:
        conn.execute("UPDATE music_albums SET updated_at = ? WHERE id = ?", (time.time(), album_id))
    conn.commit()
    return music_album(conn, album_id)


def remove_track_from_album(conn: sqlite3.Connection, album_id: int, track_id: int) -> dict | None:
    if conn.execute("SELECT 1 FROM music_albums WHERE id = ?", (album_id,)).fetchone() is None:
        return None
    with conn:
        conn.execute(
            "DELETE FROM music_album_tracks WHERE album_id = ? AND track_id = ?",
            (album_id, track_id),
        )
        # Sluit de gaten, zodat de volgorde 0..n-1 blijft.
        ids = [row[0] for row in conn.execute(
            "SELECT track_id FROM music_album_tracks WHERE album_id = ? ORDER BY position, track_id",
            (album_id,),
        )]
        conn.executemany(
            "UPDATE music_album_tracks SET position = ? WHERE album_id = ? AND track_id = ?",
            [(index, album_id, value) for index, value in enumerate(ids)],
        )
        conn.execute("UPDATE music_albums SET updated_at = ? WHERE id = ?", (time.time(), album_id))
    return music_album(conn, album_id)


def move_album_track(conn: sqlite3.Connection, album_id: int, track_id: int,
                     delta: int) -> dict | None:
    """Schuif een track één plek omhoog of omlaag."""
    if conn.execute("SELECT 1 FROM music_albums WHERE id = ?", (album_id,)).fetchone() is None:
        return None
    ids = [row[0] for row in conn.execute(
        "SELECT track_id FROM music_album_tracks WHERE album_id = ? ORDER BY position, track_id",
        (album_id,),
    )]
    if track_id not in ids:
        return music_album(conn, album_id)
    index = ids.index(track_id)
    target = index + (1 if delta > 0 else -1)
    if 0 <= target < len(ids):
        ids[index], ids[target] = ids[target], ids[index]
        with conn:
            conn.executemany(
                "UPDATE music_album_tracks SET position = ? WHERE album_id = ? AND track_id = ?",
                [(position, album_id, value) for position, value in enumerate(ids)],
            )
            conn.execute("UPDATE music_albums SET updated_at = ? WHERE id = ?", (time.time(), album_id))
    return music_album(conn, album_id)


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
    "bpm": "COALESCE(NULLIF(p.tempo, 0), p.audio_bpm)",
    "category": "p.category COLLATE NOCASE",
    "plugins": "(SELECT COUNT(*) FROM plugins pl WHERE pl.project_id = p.id)",
    "samples": "p.samples_total",
    "size": "p.size",
    "missing": "p.samples_missing",
    "plays": "COALESCE(p.plays, 0)",
    "key": "NULLIF(p.musical_key, '') COLLATE NOCASE",
}


def query_projects(conn: sqlite3.Connection, params: dict) -> dict:
    where = []
    args: list = []
    search = (params.get("q") or "").strip()
    # Elk woord apart: "havana calliente" vindt "Havana - Calliente", ook al
    # staat er een streepje tussen. Alle woorden moeten ergens voorkomen.
    # % en _ zijn gewone tekens in een naam, geen jokers. Je eigen notities
    # tellen mee: "hook te zacht" vindt het project waar je dat bij schreef.
    for word in search.split()[:8]:
        like = "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"
        where.append(
            "(p.name LIKE ? ESCAPE '\\' OR p.title LIKE ? ESCAPE '\\' OR p.path LIKE ? ESCAPE '\\' "
            "OR p.author LIKE ? ESCAPE '\\' OR p.genre LIKE ? ESCAPE '\\' "
            "OR EXISTS (SELECT 1 FROM plugins pl WHERE pl.project_id = p.id AND pl.name LIKE ? ESCAPE '\\') "
            "OR EXISTS (SELECT 1 FROM project_tags t WHERE t.project_id = p.id AND t.tag LIKE ? ESCAPE '\\') "
            "OR EXISTS (SELECT 1 FROM project_notes n WHERE n.project_id = p.id AND n.body LIKE ? ESCAPE '\\'))"
        )
        args.extend([like] * 8)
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
    tag_filter = str(params.get("tag") or "").strip()
    if tag_filter:
        where.append(
            "EXISTS (SELECT 1 FROM project_tags t "
            "WHERE t.project_id = p.id AND t.tag = ? COLLATE NOCASE)"
        )
        args.append(tag_filter)
    # Eerst omzetten, dan pas de voorwaarde toevoegen: anders bleef er bij
    # "abc" een ? zonder waarde in de query staan en gaf de server een 500.
    for key, clause in (("bpm_min", "COALESCE(NULLIF(p.tempo, 0), p.audio_bpm) >= ?"),
                        ("bpm_max", "COALESCE(NULLIF(p.tempo, 0), p.audio_bpm) <= ?")):
        if params.get(key) in (None, ""):
            continue
        try:
            value = float(params[key])
        except (TypeError, ValueError):
            continue
        if value != value:  # NaN
            continue
        where.append(clause)
        args.append(value)
    key_filter = normalise_key(str(params.get("key") or ""))
    if key_filter:
        where.append("p.musical_key = ?")
        args.append(key_filter)
    kind_filter = str(params.get("kind") or "").strip()
    if kind_filter in ("flp", "logic"):
        where.append("p.kind = ?")
        args.append(kind_filter)
    if str(params.get("preview") or "") in ("0", "no"):
        where.append(f"{PREVIEW_SQL} IS NULL")
    if str(params.get("favorite") or "") in ("1", "true"):
        where.append("p.favorite = 1")
    if str(params.get("missing") or "") in ("1", "true"):
        where.append("p.samples_missing > 0")
    # Luisteren, niet openen: een render hebben maar hem nooit gehoord hebben is
    # iets anders dan een project nooit geopend hebben.
    plays_filter = str(params.get("plays") or "").strip()
    if plays_filter == "never":
        where.append(f"{PREVIEW_SQL} IS NOT NULL AND COALESCE(p.plays, 0) = 0")
    elif plays_filter == "heard":
        where.append("COALESCE(p.plays, 0) > 0")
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
            label_value = int(label_filter)
        except ValueError:
            label_value = None
        if label_value is not None:
            where.append("p.label_id = ?")
            args.append(label_value)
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
    groups: dict[int, list[int]] = {}
    if str(params.get("versions") or "") in ("1", "true"):
        # Versies samen: één rij per nummer (de nieuwste echte opslag), de
        # andere versies en autosaves eronder. Werkt bovenop "één per inhoud".
        candidates = [dict(row) for row in conn.execute(
            f"SELECT p.id, p.dir, p.name, p.path, p.mtime FROM {from_sql}", args)]
        groups = version_groups(candidates)
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS version_keep (id INTEGER PRIMARY KEY)")
        conn.execute("DELETE FROM temp.version_keep")
        conn.executemany("INSERT INTO temp.version_keep(id) VALUES(?)", [(keeper,) for keeper in groups])
        from_sql = "projects p WHERE p.id IN (SELECT id FROM temp.version_keep)"
        args = []
        total = len(groups)
    rows = conn.execute(
        f"""
        SELECT p.id, p.path, p.kind, p.root, p.name, p.dir, p.size, p.mtime, p.title, p.author,
               p.genre, p.version, p.tempo, p.channels, p.category, p.preview,
               p.linked_render, p.favorite, p.samples_total, p.samples_missing, p.hash,
               p.error, p.label_id, p.channels, p.version, p.extra, p.plays, p.played_at,
               p.musical_key, p.audio_bpm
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
        try:
            item["extra"] = json.loads(item.get("extra") or "{}") or {}
        except ValueError:
            item["extra"] = {}
        if groups:
            item["versions"] = len(groups.get(item["id"]) or [item["id"]])
    result = {"items": items, "total": total, "page": page, "page_size": page_size}
    if not total and search:
        suggestion = _search_suggestion(conn, search)
        if suggestion:
            result["suggestion"] = suggestion
    return result


def _search_suggestion(conn: sqlite3.Connection, search: str) -> str | None:
    """Bij 0 treffers: het woord uit je titels dat het meest lijkt op wat je typte.

    "caliente" → "calliente". Alleen woorden van 3+ letters, en alleen een
    voorstel als het echt dichtbij ligt (difflib, ratio ≥ 0,75).
    """
    import difflib

    words: set[str] = set()
    for (title,) in conn.execute(
        "SELECT COALESCE(NULLIF(title, ''), name) FROM projects LIMIT 20000"
    ):
        words.update(w for w in re.split(r"[^\w']+", str(title or "").lower()) if len(w) >= 3)
    if not words:
        return None
    pool = sorted(words)
    changed = False
    fixed = []
    for word in search.lower().split()[:8]:
        if word in words or len(word) < 3 or any(word in w for w in pool):
            fixed.append(word)
            continue
        match = difflib.get_close_matches(word, pool, n=1, cutoff=0.75)
        if match:
            fixed.append(match[0])
            changed = True
        else:
            fixed.append(word)
    return " ".join(fixed) if changed else None


def _playable_conditions() -> list[str]:
    """Wat de speler kan afspelen, als SQL-voorwaarden op ``projects p``.

    Alleen inhoud met iets om naar te luisteren: een gekoppelde render, een
    preview ernaast, of een FLP met samples. Autosaves blijven eruit.
    """
    return [
        f"NOT {AUTOSAVE_SQL}",
        "p.error IS NULL",
        "(p.linked_render IS NOT NULL OR p.preview IS NOT NULL "
        "OR (p.kind = 'flp' AND p.samples_total > 0) "
        "OR (p.kind = 'logic' AND LOWER(p.name) LIKE '%.logicx'))",
    ]


def _dedupe_rank_sql(conditions: list[str]) -> str:
    """Nummer de rijen per inhoud, zodat een kopie maar één keer meedoet."""
    return f"""
        SELECT p.id, ROW_NUMBER() OVER (
            PARTITION BY {DEDUPE_KEY}
            ORDER BY p.favorite DESC, p.mtime ASC, LENGTH(p.path),
                     p.path COLLATE NOCASE, p.id
        ) AS duplicate_rank
        FROM projects p WHERE {' AND '.join(conditions)}
    """


def random_project(conn: sqlite3.Connection, params: dict) -> dict | None:
    """Eén willekeurig project dat geluid kan maken, voor de relaxmodus.

    Alleen inhoud met iets om naar te luisteren: een gekoppelde render, een
    preview ernaast, of een FLP met samples. Autosaves blijven eruit, net als
    kopieën met dezelfde inhoud. Met exclude houdt de speler recente tracks uit
    de selectie.
    """
    where = _playable_conditions()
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

    source = _dedupe_rank_sql(where)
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


REDISCOVER_LIMIT = 25


def rediscover(conn: sqlite3.Connection, params: dict) -> dict:
    """Wat je lang niet hoorde: eerst nooit gedraaid, dan het oudst beluisterd.

    Een gewone leesquery op de index: geen bestand wordt aangeraakt en de
    achtergrondscan merkt er niets van. ``exclude`` houdt tracks uit de selectie
    die al in deze luistersessie langskwamen, ``limit`` begrenst de wachtrij.
    """
    try:
        limit = min(50, max(1, int(params.get("limit") or REDISCOVER_LIMIT)))
    except (TypeError, ValueError):
        limit = REDISCOVER_LIMIT
    base = _playable_conditions()
    where = list(base)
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
        where.append(
            f"{DEDUPE_KEY} NOT IN ("
            f"SELECT {DEDUPE_KEY} FROM projects p WHERE p.id IN ({placeholders}))"
        )
        args.extend(exclude)

    source = _dedupe_rank_sql(where)
    rows = conn.execute(
        f"""
        SELECT p.id, p.path, p.kind, p.root, p.name, p.dir, p.size, p.mtime,
               p.title, p.author, p.genre, p.version, p.tempo, p.channels,
               p.category, p.preview, p.linked_render, p.favorite,
               p.samples_total, p.samples_missing, p.hash, p.error, p.label_id,
               p.plays, p.played_at
        FROM projects p JOIN ({source}) k ON k.id = p.id
        WHERE k.duplicate_rank = 1
        ORDER BY (p.played_at IS NOT NULL), COALESCE(p.played_at, 0) ASC, RANDOM()
        LIMIT ?
        """,
        [*args, limit],
    ).fetchall()
    items = [dict(row) for row in rows]
    _attach_plugins(conn, items)
    _attach_labels(conn, items)
    for item in items:
        item["preview_url"] = _preview_url(item)
        item["render_name"] = _render_name(item)
        item["favorite"] = bool(item["favorite"])
        item["plays"] = int(item.get("plays") or 0)
    # Hoeveel er in totaal te beluisteren valt en hoeveel daarvan al eens
    # langskwam, voor de kop van de pagina.
    summary = conn.execute(
        f"""
        SELECT COUNT(*) AS total,
               COALESCE(SUM(CASE WHEN p.played_at IS NULL THEN 0 ELSE 1 END), 0) AS heard
        FROM projects p JOIN ({_dedupe_rank_sql(base)}) k ON k.id = p.id
        WHERE k.duplicate_rank = 1
        """
    ).fetchone()
    return {
        "items": items,
        "total": int(summary["total"] if summary else 0),
        "heard": int(summary["heard"] if summary else 0),
    }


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
    try:
        min_tracks = max(1, int(params.get("min_tracks") or 1))
    except (TypeError, ValueError):
        min_tracks = 1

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
    hidden = 0
    for group in groups.values():
        path = group["path"]
        if search and search not in path.casefold():
            continue
        if len(group["contents"]) < min_tracks:
            hidden += 1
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
        "hidden": hidden,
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


def projects_under(conn: sqlite3.Connection, folder: str) -> list[dict]:
    """Projecten in een map en de mappen eronder, met alleen wat een lijst nodig heeft.

    De ontvangstmap kan buiten de gescande mappen liggen; dan staat hij wel in
    de index maar niet in de gewone lijst. Deze query haalt hem er toch uit
    zonder alle projecten langs te gaan.
    """
    raw = os.path.expanduser(str(folder or "")).rstrip(os.sep)
    if not raw:
        return []
    # Op macOS is /var een link naar /private/var: de index kan het pad in een
    # van beide vormen hebben opgeslagen, dus zoek op allebei.
    bases = []
    for base in (raw, os.path.realpath(raw)):
        if base and base not in bases:
            bases.append(base)
    patterns = []
    for base in bases:
        escaped = base.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        patterns.append(escaped + os.sep.replace("\\", "\\\\") + "%")
    rows = conn.execute(
        "SELECT id, path, kind, name, mtime, title, preview, linked_render "
        "FROM projects WHERE " + " OR ".join(["path LIKE ? ESCAPE '\\'"] * len(patterns)),
        patterns,
    ).fetchall()
    return [dict(row) for row in rows]


def get_project(conn: sqlite3.Connection, project_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        return None
    project = dict(row)
    project["favorite"] = bool(project["favorite"])
    try:
        project["extra"] = json.loads(project.get("extra") or "{}") or {}
    except ValueError:
        project["extra"] = {}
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


def fl_factory_dirs() -> list[str]:
    """Waar FL Studio zijn eigen samples (``%FLStudioFactoryData%``) bewaart.

    Nieuwste installatie eerst. ``DAWSCANNER_FL_FACTORY`` gaat voor alles (een
    andere schijf, of een test).
    """
    import glob

    found: list[str] = []
    override = os.environ.get("DAWSCANNER_FL_FACTORY", "").strip()
    if override:
        found.append(override)
    patterns = (
        "/Applications/FL Studio*.app/Contents/Resources/FL",
        os.path.expanduser("~/Applications/FL Studio*.app/Contents/Resources/FL"),
        "C:/Program Files/Image-Line/FL Studio*",
        "C:/Program Files (x86)/Image-Line/FL Studio*",
    )
    for pattern in patterns:
        found.extend(sorted(glob.glob(pattern), reverse=True))
    return [path for path in found if os.path.isdir(path)]


def factory_sample_path(raw: str) -> str | None:
    """Een ``%FLStudioFactoryData%``-sample in de FL-installatie op deze computer."""
    parts = _sample_token(raw)
    if parts is None or parts[0] not in FACTORY_TOKENS or not parts[1]:
        return None
    for root in fl_factory_dirs():
        candidate = os.path.normpath(os.path.join(root, parts[1]))
        if os.path.isfile(candidate):
            return candidate
    return None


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
        # Staat FL Studio op deze computer, dan is de factory-sample gewoon daar.
        found = factory_sample_path(raw)
        return ("ok", found) if found else ("factory", None)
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
    # Een gedeeld project (DAWScanner-zip) heeft zijn samples in Samples/ ernaast;
    # die gaan voor een bestand met dezelfde naam ergens anders in de bibliotheek.
    base = os.path.basename(raw.replace("\\", "/")).strip()
    if base:
        for folder in ("Samples", "Audio Files"):
            candidate = os.path.join(project_dir, folder, base)
            if os.path.isfile(candidate):
                return "ok", candidate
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
        "project_ids": sorted(touched),
    }


AUTO_SAMPLE_FILE_LIMIT = 600_000  # zoveel bestanden per keer hooguit; daarna stopt het zoeken


def sample_search_folders(settings: dict, home: str | None = None) -> list[str]:
    """Waar samples meestal staan: je samplemappen, je projectmappen en de vaste
    plekken van FL Studio, Splice, Muziek en Downloads (wat bestaat, dubbel eruit)."""
    home = home or os.path.expanduser("~")
    candidates = list(settings.get("sample_roots") or []) + list(settings.get("roots") or [])
    candidates += [
        os.path.join(home, "Splice"),
        os.path.join(home, "Documents", "Image-Line"),
        os.path.join(home, "Music"),
        os.path.join(home, "Downloads"),
        os.path.join(home, "Desktop"),
    ]
    if sys.platform == "darwin":
        try:
            apps = sorted(name for name in os.listdir("/Applications") if name.startswith("FL Studio"))
        except OSError:
            apps = []
        candidates += [os.path.join("/Applications", app, "Contents", "Resources", "FL", "Data", "Patches")
                       for app in apps]
    elif sys.platform.startswith("win"):
        base = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Image-Line")
        try:
            candidates += [os.path.join(base, app, "Data", "Patches") for app in os.listdir(base)
                           if app.startswith("FL Studio")]
        except OSError:
            pass
    seen: list[str] = []
    for folder in candidates:
        path = clean_path(folder)
        if path and os.path.isdir(path) and not any(path == s or path.startswith(s.rstrip(os.sep) + os.sep) for s in seen):
            # Een map binnen een map die al op de lijst staat, hoeft niet nog eens.
            seen = [s for s in seen if not s.startswith(path.rstrip(os.sep) + os.sep)]
            seen.append(path)
    return seen


def link_samples_auto(conn: sqlite3.Connection, folders: list[str]) -> dict:
    """Zoek elke ontbrekende samplenaam op in deze mappen en koppel wat er staat.

    Eén wandeling door alle mappen samen (met een maximum aantal bestanden),
    dan dezelfde koppeling als "Link a library…". Wat niet gevonden wordt,
    blijft gewoon op ontbrekend staan.
    """
    pending = _missing_name_ids(conn)
    if not pending:
        return {"folders": folders, "linked": [], "names": 0, "projects": 0, "searched": 0}
    found: dict[str, str] = {}
    searched = 0
    for folder in folders:
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = [item for item in dirnames if not skip_dir_name(item)]
            searched += len(filenames)
            for filename in filenames:
                key = filename.casefold()
                if key in pending and key not in found:
                    found[key] = os.path.join(dirpath, filename)
            if searched >= AUTO_SAMPLE_FILE_LIMIT or len(found) == len(pending):
                break
        if searched >= AUTO_SAMPLE_FILE_LIMIT or len(found) == len(pending):
            break
    total = {"folders": folders, "linked": [], "names": 0, "projects": 0, "searched": searched}
    # Per map koppelen met de bestaande code, zodat de koppeling net zo bewaard wordt.
    by_folder: dict[str, list[str]] = {}
    for key, path in found.items():  # noqa: B007 - de map telt, de naam staat in pending
        by_folder.setdefault(os.path.dirname(path), []).append(key)
    projects: set[int] = set()
    # Diepste mappen eerst: dan koppelt een bovenliggende map niet per ongeluk een andere kopie.
    for folder in sorted(by_folder, key=lambda path: -path.count(os.sep)):
        try:
            result = _link_sample_files(conn, folder, None)
        except ValueError:
            continue  # intussen al gekoppeld, of niet meer ontbrekend
        total["linked"] += result["linked"]
        total["names"] += result["names"]
        projects.update(result.get("project_ids", []))
    total["projects"] = len(projects)
    return total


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
    """Indexeer mp3- en wav-bestanden in de projectmappen en samplebibliotheken.

    De samplebibliotheken horen erbij omdat "Find sounds" (de ?map-zoekfunctie)
    in deze index zoekt: zonder hen vond ?kick alleen bounces, niet de kicks
    uit je samplepacks.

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
        settings = get_settings(conn)
        roots: list[str] = []
        # Projectmappen eerst; een bibliotheek die al binnen een projectmap
        # valt (of andersom) wordt maar één keer doorlopen.
        for root in list(settings["roots"]) + list(settings["sample_roots"]):
            if any(root == other or root.startswith(other.rstrip(os.sep) + os.sep) for other in roots):
                continue
            roots = [
                other for other in roots
                if not other.startswith(root.rstrip(os.sep) + os.sep)
            ] + [root]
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
    args: list = [minimum]
    text = str(params.get("q") or "").strip()
    if text:
        for word in text.split()[:6]:
            escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where += " AND name LIKE ? ESCAPE '\\'"
            args.append(f"%{escaped}%")
    total = conn.execute(
        f"SELECT COUNT(*) FROM audio_files WHERE {where}", args
    ).fetchone()[0]
    rows = conn.execute(
        f"""
        SELECT id, path, root, dir, name, size, mtime, duration, format
        FROM audio_files WHERE {where}
        ORDER BY duration DESC, name COLLATE NOCASE ASC
        LIMIT ? OFFSET ?
        """,
        (*args, page_size, page * page_size),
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


class DAWScanner:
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
            extra = {
                key: meta[key]
                for key in ("key", "time_signature", "sample_rate", "unused_audio")
                if meta.get(key)
            }
            return {
                "ok": True,
                "error": meta["error"],
                "title": meta["title"],
                "author": meta["author"],
                "genre": meta["genre"],
                "comments": None,
                "url": None,
                "version": meta["logic_version"],
                "tempo": meta["tempo"],
                "ppq": None,
                "channels": meta["tracks"],
                "plugins": [],
                # De audiobestanden die het project gebruikt, als "samples": zo
                # werken ontbrekend, koppelen en Fix samples ook voor Logic.
                "samples": list(meta["audio_files"]),
                "extra": json.dumps(extra, ensure_ascii=False, sort_keys=True),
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
            auto_preview = settings.get("auto_preview", True)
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
                    "SELECT id, path, kind, size, mtime, hash, favorite, scanned_at, extra, "
                    "preview, preview_mtime FROM projects"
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
                        preview = None
                        preview_mtime = None
                        if auto_preview:
                            preview = audio_by_stem.get(stem.casefold())
                            if preview:
                                preview_info = file_stats.get(os.path.basename(preview))
                                if preview_info is not None:
                                    preview_mtime = preview_info.st_mtime
                                else:
                                    preview = None
                        else:
                            # Automatisch koppelen staat uit: laat een bestaande
                            # preview met rust in plaats van hem bij elke scan te
                            # wissen. Een verdwenen bestand ruimt de check op.
                            old = previous.get(path) or {}
                            preview = old.get("preview")
                            preview_mtime = old.get("preview_mtime")
                            if preview and not os.path.isfile(preview):
                                preview = None
                                preview_mtime = None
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
                        preview = None
                        preview_mtime = None
                        if auto_preview:
                            preview = audio_by_stem.get(os.path.splitext(name)[0].casefold())
                            if preview:
                                preview_info = file_stats.get(os.path.basename(preview))
                                if preview_info is not None:
                                    preview_mtime = preview_info.st_mtime
                                else:
                                    preview = None
                        else:
                            old = previous.get(path) or {}
                            preview = old.get("preview")
                            preview_mtime = old.get("preview_mtime")
                            if preview and not os.path.isfile(preview):
                                preview = None
                                preview_mtime = None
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
                    # Logic-projecten van vóór het lezen van MetaData.plist hebben
                    # nog geen extra-gegevens: die één keer opnieuw lezen.
                    and not (candidate["kind"] == "logic" and prev["extra"] is None)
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
                             favorite, scanned_at, scan_seen, error, extra)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                                COALESCE(?, 0), ?, ?, ?, ?)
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
                            error = excluded.error, extra = excluded.extra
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
                            started, scan_id, error, parsed.get("extra"),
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
        ORDER BY (LOWER(a.name) LIKE ?) DESC, LENGTH(a.name) ASC,
                 a.name COLLATE NOCASE ASC, a.id ASC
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
        "app": "DAWScanner",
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
        raise ValueError("This is not a DAWScanner backup.")
    if data.get("projects") is not None and not isinstance(data.get("projects"), list):
        raise ValueError("This is not a DAWScanner backup.")
    if data.get("app") not in (None, "DAWScanner"):
        raise ValueError("This is not a DAWScanner backup.")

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
    """Tel een opening en geef het project terug met de beoordelingsstatus.

    De teller is bijzaak: een klik op een scan moet altijd het project openen.
    Loopt er een scan die de index even vasthoudt, dan wachten we via
    ``busy_timeout`` en anders slaan we alleen de teller over.
    """
    with session(db_path) as conn:
        row = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        now = time.time()
        try:
            conn.execute(
                "UPDATE projects SET opens = COALESCE(opens, 0) + 1, last_opened = ? WHERE id = ?",
                (now, project_id),
            )
            conn.commit()
        except sqlite3.OperationalError:
            # "database is locked": de opening zelf is belangrijker dan de
            # telling. De volgende klik telt gewoon weer mee.
            conn.rollback()
        return get_project(conn, project_id)


def mark_played(db_path: str, project_id: int) -> dict | None:
    """Onthoud dat je dit project beluisterde, voor Rediscover.

    Eén kleine UPDATE op de rij zelf: geen scan, geen index-opbouw, en dus
    niets dat de achtergrondscan in de weg zit.
    """
    with session(db_path) as conn:
        row = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE projects SET plays = COALESCE(plays, 0) + 1, played_at = ? WHERE id = ?",
            (time.time(), project_id),
        )
        conn.commit()
        return {"id": project_id, "played_at": time.time()}


def toggle_favorite(db_path: str, project_id: int, value: bool | None = None) -> bool | None:
    with session(db_path) as conn:
        row = conn.execute("SELECT favorite FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        new_value = (1 - row["favorite"]) if value is None else (1 if value else 0)
        conn.execute("UPDATE projects SET favorite = ? WHERE id = ?", (new_value, project_id))
        conn.commit()
        return bool(new_value)


PEER_FIELDS = ("name", "title", "kind", "tempo", "category", "size", "mtime",
               "samples_total", "samples_missing", "plugins", "favorite",
               "has_render", "plays")


def peer_index_rows(conn: sqlite3.Connection, limit: int = 4000) -> list[dict]:
    """De catalogus die deze DAWScanner aan de andere kant laat zien.

    Geen paden en geen bestanden, alleen wat de lijst nodig heeft. De
    vingerafdruk is hetzelfde SHA-256 als waarmee de lijst dubbelen herkent,
    zodat dezelfde track aan beide kanten één regel blijft.
    """
    rows = conn.execute(
        f"SELECT p.id AS project_id, COALESCE(p.hash, '') AS hash, p.path AS path, "
        f"p.name, p.title, p.kind, p.tempo, p.category, p.size, p.mtime, "
        f"p.samples_total, p.samples_missing, p.favorite, "
        f"({PREVIEW_SQL} IS NOT NULL) AS has_render, p.plays "
        "FROM projects p ORDER BY p.mtime DESC LIMIT ?",
        (max(1, min(20000, int(limit))),),
    ).fetchall()
    plugins: dict[int, list[str]] = {}
    ids = [row["project_id"] for row in rows]
    if ids:
        marks = ",".join("?" for _ in ids)
        for row in conn.execute(
            f"SELECT project_id, name FROM plugins WHERE project_id IN ({marks}) "
            "ORDER BY name COLLATE NOCASE", ids
        ):
            plugins.setdefault(row["project_id"], []).append(row["name"])
    items = []
    for row in rows:
        data = dict(row)
        path = str(data.pop("path") or "")
        digest = str(data.pop("hash") or "")
        project_id = data.pop("project_id")
        if not digest:
            digest = "path:" + hashlib.sha1(path.encode("utf-8", "surrogatepass")).hexdigest()
        data["has_render"] = int(bool(data.get("has_render")))
        data["plugins"] = plugins.get(project_id, [])
        # Twee projecten met dezelfde bytes zijn één bestand, ook aan de andere kant.
        if any(item["fingerprint"] == digest for item in items):
            continue
        items.append({"fingerprint": digest, **data})
    return items


def _peer_record(item: dict) -> tuple[str, list] | None:
    fingerprint = str(item.get("fingerprint") or "").strip()
    if not fingerprint:
        return None
    values = []
    for field in PEER_FIELDS:
        value = item.get(field)
        if field == "plugins" and value is not None and not isinstance(value, str):
            value = json.dumps(value)
        values.append(value)
    return fingerprint, values


def save_peer_projects(db_path: str, peer: str, rows, fingerprints=None) -> dict:
    """Bewaar alleen de projecten die je uit de catalogus koos.

    ``fingerprints=None`` bewaart alles uit ``rows``; een lijst bewaart alleen
    die vingerafdrukken. Wat al in de lijst stond blijft staan, zodat je later
    nog een keer kunt bijvullen.
    """
    name = " ".join(str(peer or "").split())[:80] or "the other DAWScanner"
    allowed = None if fingerprints is None else {str(value) for value in fingerprints}
    marks = ",".join("?" for _ in PEER_FIELDS)
    kept = 0
    with session(db_path) as conn, conn:
        for item in rows if isinstance(rows, list) else []:
            if not isinstance(item, dict):
                continue
            record = _peer_record(item)
            if record is None:
                continue
            fingerprint, values = record
            if allowed is not None and fingerprint not in allowed:
                continue
            conn.execute(
                f"INSERT OR REPLACE INTO peer_projects "
                f"(fingerprint, peer, {', '.join(PEER_FIELDS)}, seen_at) "
                f"VALUES (?, ?, {marks}, ?)",
                (fingerprint, name, *values, time.time()),
            )
            kept += 1
    return {"peer": name, "projects": kept, "at": int(time.time())}


def replace_peer_projects(db_path: str, peer: str, rows) -> dict:
    """Vervang de catalogus van één DAWScanner in plaats van hem aan te vullen.

    Alleen deze bewaarde lijst wordt vervangen. Aan de projecten op deze
    computer verandert niets.
    """
    name = " ".join(str(peer or "").split())[:80] or "the other DAWScanner"
    with session(db_path) as conn, conn:
        conn.execute("DELETE FROM peer_projects WHERE peer = ?", (name,))
    return save_peer_projects(db_path, name, rows)


def peer_synced_fingerprints(conn: sqlite3.Connection, peer: str = "") -> list[str]:
    sql = "SELECT fingerprint FROM peer_projects"
    args: list[str] = []
    if peer:
        sql += " WHERE peer = ?"
        args.append(peer)
    return [row[0] for row in conn.execute(sql, args)]


def remove_peer_projects(db_path: str, fingerprints=None) -> int:
    """Haal projecten uit de bewaarde lijst; ``None`` haalt alles weg."""
    with session(db_path) as conn, conn:
        if fingerprints is None:
            cursor = conn.execute("DELETE FROM peer_projects")
        else:
            chosen = [str(value) for value in fingerprints if str(value)]
            if not chosen:
                return 0
            marks = ",".join("?" for _ in chosen)
            cursor = conn.execute(
                f"DELETE FROM peer_projects WHERE fingerprint IN ({marks})", chosen
            )
        return cursor.rowcount or 0


def peer_projects(conn: sqlite3.Connection, query: str = "", limit: int = 300) -> list[dict]:
    """De bewaarde catalogus, nieuwste eerst, met een zoekveld erop."""
    where, args = [], []
    text = str(query or "").strip()
    if text:
        like = f"%{text}%"
        where.append("(name LIKE ? OR title LIKE ? OR category LIKE ?)")
        args.extend([like, like, like])
    sql = ("SELECT fingerprint, peer, name, title, kind, tempo, category, size, mtime, "
           "samples_total, samples_missing, plugins, favorite, has_render, plays, seen_at "
           "FROM peer_projects")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY mtime DESC LIMIT ?"
    args.append(max(1, min(1000, int(limit or 300))))
    items = []
    for row in conn.execute(sql, args):
        data = dict(row)
        try:
            plugins = json.loads(data.get("plugins") or "[]")
        except ValueError:
            plugins = []
        data["plugins"] = plugins if isinstance(plugins, list) else []
        data["has_render"] = bool(data.get("has_render"))
        data["remote"] = True
        items.append(data)
    return items


def insights(conn: sqlite3.Connection) -> dict:
    """Alles wat het dashboard toont, in één keer uit de bestaande tabellen."""
    def one(sql: str, args=()):
        return conn.execute(sql, args).fetchone()[0]

    total = one("SELECT COUNT(*) FROM projects")
    unique = one("SELECT COUNT(DISTINCT COALESCE(hash, 'id:' || id)) FROM projects")
    with_render = one(f"SELECT COUNT(*) FROM projects p WHERE {PREVIEW_SQL} IS NOT NULL")
    judged = one("SELECT COUNT(*) FROM projects WHERE label_id IS NOT NULL")
    favorites = one("SELECT COUNT(*) FROM projects WHERE favorite = 1")
    with_missing = one("SELECT COUNT(*) FROM projects WHERE samples_missing > 0")
    played = one("SELECT COALESCE(SUM(plays), 0) FROM projects")
    listened = one("SELECT COUNT(*) FROM projects WHERE COALESCE(plays, 0) > 0")
    audio_total, audio_size = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(size), 0) FROM audio_files"
    ).fetchone()
    bpm = [dict(row) for row in conn.execute(
        "SELECT CAST(tempo AS INTEGER) AS bpm, COUNT(*) AS count FROM projects "
        "WHERE tempo BETWEEN 40 AND 240 GROUP BY bpm ORDER BY bpm"
    )]
    musical_keys = [dict(row) for row in conn.execute(
        "SELECT musical_key AS key, COUNT(*) AS count FROM projects "
        "WHERE musical_key IS NOT NULL AND musical_key != '' GROUP BY musical_key ORDER BY count DESC LIMIT 24"
    )]
    months = [dict(row) for row in conn.execute(
        "SELECT strftime('%Y-%m', datetime(mtime, 'unixepoch')) AS month, COUNT(*) AS count "
        "FROM projects WHERE mtime > 0 GROUP BY month ORDER BY month DESC LIMIT 24"
    )]
    months.reverse()
    labels = [dict(row) for row in conn.execute(
        "SELECT l.name AS name, l.color AS color, COUNT(p.id) AS count FROM labels l "
        "LEFT JOIN projects p ON p.label_id = l.id GROUP BY l.id "
        "ORDER BY count DESC, l.position"
    )]
    kinds = {row[0] or "flp": row[1] for row in conn.execute(
        "SELECT kind, COUNT(*) FROM projects GROUP BY kind"
    )}
    tags = [dict(row) for row in conn.execute(
        "SELECT tag, COUNT(*) AS count FROM project_tags GROUP BY tag "
        "ORDER BY count DESC, tag COLLATE NOCASE LIMIT 12"
    )]
    missing = [dict(row) for row in conn.execute(
        "SELECT n.raw AS name, COUNT(*) AS count FROM samples s "
        "JOIN sample_names n ON n.id = s.name_id WHERE s.status = 'missing' "
        "GROUP BY n.raw ORDER BY count DESC, n.raw COLLATE NOCASE LIMIT 10"
    )]
    folders = [dict(row) for row in conn.execute(
        "SELECT path, size, files, audio_size FROM folders ORDER BY size DESC LIMIT 10"
    )]
    return {
        "projects": total,
        "unique": unique,
        "with_render": with_render,
        "judged": judged,
        "favorites": favorites,
        "with_missing": with_missing,
        "plays": played,
        "listened": listened,
        "audio_files": audio_total,
        "audio_size": audio_size,
        "kinds": kinds,
        "bpm": bpm,
        "keys": musical_keys,
        "months": months,
        "labels": labels,
        "tags": tags,
        "missing_samples": missing,
        "folders": folders,
    }


def sample_usage(conn: sqlite3.Connection, name: str, limit: int = 50) -> list[dict]:
    """Welke projecten gebruiken dit sample (op bestandsnaam of pad)."""
    like = f"%{str(name or '').strip()}%"
    if like == "%%":
        return []
    rows = conn.execute(
        "SELECT DISTINCT p.id AS id, p.name AS name, p.path AS path, p.mtime AS mtime, "
        "n.raw AS sample FROM samples s "
        "JOIN sample_names n ON n.id = s.name_id "
        "JOIN projects p ON p.id = s.project_id "
        "WHERE n.raw LIKE ? ORDER BY p.mtime DESC LIMIT ?",
        (like, max(1, min(200, int(limit or 50)))),
    ).fetchall()
    return [dict(row) for row in rows]


def unused_samples(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    """Geïndexeerde audio die geen enkel project als sample of render gebruikt."""
    rows = conn.execute(
        "SELECT a.id, a.path, a.name, a.size, a.duration FROM audio_files a "
        "WHERE NOT EXISTS (SELECT 1 FROM sample_paths sp WHERE sp.path = a.path) "
        "AND NOT EXISTS (SELECT 1 FROM projects p "
        "WHERE p.preview = a.path OR p.linked_render = a.path) "
        "ORDER BY a.size DESC, a.name COLLATE NOCASE LIMIT ?",
        (max(1, min(500, int(limit or 50))),),
    ).fetchall()
    return [dict(row) for row in rows]


# Golfvormen: de browser decodeert een render één keer en stuurt de vorm
# terug, zodat de volgende keer niet opnieuw gedecodeerd hoeft te worden.
def stored_peaks(conn: sqlite3.Connection, path: str) -> dict | None:
    row = conn.execute(
        "SELECT peaks, duration FROM render_peaks WHERE path = ?", (path,)
    ).fetchone()
    if row is None:
        return None
    try:
        peaks = json.loads(row["peaks"])
    except ValueError:
        return None
    return {"peaks": peaks, "duration": row["duration"]}


def save_peaks(db_path: str, path: str, peaks, duration=None) -> dict:
    clean = []
    for value in list(peaks or [])[:4000]:
        try:
            clean.append(round(max(0.0, min(1.0, float(value))), 3))
        except (TypeError, ValueError):
            continue
    if not clean:
        raise ValueError("no peaks in this waveform")
    with session(db_path) as conn, conn:
        conn.execute(
            "INSERT INTO render_peaks(path, peaks, duration, updated_at) VALUES(?, ?, ?, ?) "
            "ON CONFLICT(path) DO UPDATE SET peaks = excluded.peaks, "
            "duration = excluded.duration, updated_at = excluded.updated_at",
            (path, json.dumps(clean), duration, time.time()),
        )
    return {"peaks": clean, "duration": duration}


# ------------------------------------------------------------ notities ----# Je eigen aantekeningen en tags bij een project. Ze staan in de index (dus
# mee in de back-up) en nooit in het .flp-bestand zelf.
MAX_NOTE = 20000
MAX_TAGS = 20
MAX_TAG = 40


def project_note(conn: sqlite3.Connection, project_id: int) -> dict:
    row = conn.execute(
        "SELECT body, updated_at FROM project_notes WHERE project_id = ?", (project_id,)
    ).fetchone()
    return {"body": row["body"], "updated_at": row["updated_at"]} if row else {"body": "", "updated_at": None}


MAX_MOMENTS = 200


def project_moments(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    """De notities met tijd van een project, op volgorde in het nummer."""
    return [dict(row) for row in conn.execute(
        "SELECT id, seconds, body, author, created_at FROM project_moments "
        "WHERE project_id = ? ORDER BY seconds, id", (project_id,))]


def add_project_moment(db_path: str, project_id: int, seconds, body: str, author: str = "") -> dict | None:
    """Een notitie op een plek in het nummer; ``None`` als het project er niet is."""
    try:
        at = float(seconds)
    except (TypeError, ValueError):
        raise ValueError("the moment needs a time in seconds") from None
    if not math.isfinite(at) or at < 0 or at > 24 * 3600:
        raise ValueError("the moment needs a time in seconds")
    text = " ".join(str(body or "").split())[:500]
    if not text:
        raise ValueError("write something for this moment")
    with session(db_path) as conn, conn:
        if conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
            return None
        count = conn.execute("SELECT COUNT(*) FROM project_moments WHERE project_id = ?", (project_id,)).fetchone()[0]
        if count >= MAX_MOMENTS:
            raise ValueError(f"a project can hold {MAX_MOMENTS} moments; remove a few first")
        conn.execute("INSERT INTO project_moments(project_id, seconds, body, author, created_at) VALUES(?, ?, ?, ?, ?)",
                     (project_id, round(at, 2), text, str(author or "")[:80], time.time()))
        return {"moments": project_moments(conn, project_id)}


def remove_project_moment(db_path: str, project_id: int, moment_id) -> dict | None:
    with session(db_path) as conn, conn:
        if conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
            return None
        conn.execute("DELETE FROM project_moments WHERE id = ? AND project_id = ?", (int(moment_id), project_id))
        return {"moments": project_moments(conn, project_id)}


def set_project_note(db_path: str, project_id: int, body: str | None) -> dict:
    """Bewaar de notitie; een lege notitie haalt hem weg."""
    clean = str(body or "").strip()[:MAX_NOTE]
    with session(db_path) as conn, conn:
        if not clean:
            conn.execute("DELETE FROM project_notes WHERE project_id = ?", (project_id,))
            return {"body": "", "updated_at": None}
        now = time.time()
        conn.execute(
            "INSERT INTO project_notes(project_id, body, updated_at) VALUES(?, ?, ?) "
            "ON CONFLICT(project_id) DO UPDATE SET body = excluded.body, updated_at = excluded.updated_at",
            (project_id, clean, now),
        )
    return {"body": clean, "updated_at": now}


def project_tags(conn: sqlite3.Connection, project_id: int) -> list[str]:
    return [row["tag"] for row in conn.execute(
        "SELECT tag FROM project_tags WHERE project_id = ? ORDER BY tag COLLATE NOCASE", (project_id,)
    )]


def set_project_tags(db_path: str, project_id: int, tags) -> list[str]:
    """Vervang de tags van dit project; dubbelen en lege tags vallen weg."""
    clean: list[str] = []
    seen: set[str] = set()
    for raw in tags or []:
        tag = " ".join(str(raw).split())[:MAX_TAG]
        if not tag or tag.casefold() in seen:
            continue
        clean.append(tag)
        seen.add(tag.casefold())
        if len(clean) >= MAX_TAGS:
            break
    with session(db_path) as conn, conn:
        conn.execute("DELETE FROM project_tags WHERE project_id = ?", (project_id,))
        conn.executemany(
            "INSERT INTO project_tags(project_id, tag) VALUES(?, ?)",
            [(project_id, tag) for tag in clean],
        )
    return clean


def all_tags(conn: sqlite3.Connection) -> list[dict]:
    """Elke tag met het aantal projecten erin, meest gebruikt eerst."""
    return [dict(row) for row in conn.execute(
        "SELECT tag, COUNT(*) AS count FROM project_tags "
        "GROUP BY tag ORDER BY count DESC, tag COLLATE NOCASE"
    )]


# ---------------------------------------------------------------- versies --
# Een versie herken je aan dezelfde map plus dezelfde naam zonder de
# achtervoegsels die iedereen gebruikt. Geen nieuwe tabel: het is een query
# over wat de index al weet.
_VERSION_TAIL = re.compile(
    r"[\s_\-]*(?:v\d+(?:[._]\d+)*|versie\s*\d+|version\s*\d+|final\s*\d*"
    r"|definitief|master(?:ed)?|mix\s*\d+|\(\d+\)|\[\d+\]|copy|kopie"
    r"|\d{4}[-_.]\d{2}[-_.]\d{2})$",
    re.IGNORECASE,
)


def normalised_version_name(name: str) -> str:
    """De naam zonder _v3, _final2, (1), 2024-05-01 en dat soort staarten."""
    base = os.path.splitext(str(name or ""))[0]
    for _ in range(4):
        stripped = _VERSION_TAIL.sub("", base)
        if stripped == base:
            break
        base = stripped
    return " ".join(base.replace("_", " ").replace("-", " ").split()).casefold()


_KEY_TONICS = {"c": "C", "c#": "C#", "db": "Db", "d": "D", "d#": "Eb", "eb": "Eb", "e": "E",
               "f": "F", "f#": "F#", "gb": "F#", "g": "G", "g#": "G#", "ab": "Ab", "a": "A",
               "a#": "Bb", "bb": "Bb", "b": "B"}
_MINOR_FLAT = {"Db": "C#", "Ab": "G#"}   # mineur schrijf je zo, zoals engine/keys.py
_MAJOR_SHARP = {"C#": "Db", "G#": "Ab"}  # majeur zo


def normalise_key(text: str) -> str:
    """"am", "A minor", "F#m", "ebmaj" → "A minor", "F# minor", "Eb major"; anders ""."""
    raw = str(text or "").strip().casefold().replace(" ", "")
    match = re.fullmatch(r"([a-g][#b]?)(m|min|minor|maj|major)?", raw)
    if not match:
        return ""
    tonic = _KEY_TONICS.get(match.group(1))
    if not tonic:
        return ""
    minor = match.group(2) in ("m", "min", "minor")
    if minor:
        return f"{_MINOR_FLAT.get(tonic, tonic)} minor"
    return f"{_MAJOR_SHARP.get(tonic, tonic)} major"


def projects_needing_key(conn: sqlite3.Connection, limit: int = 5000) -> list[dict]:
    """Projecten met audio waarvan de toonsoort nog niet (of voor een oudere render) bepaald is."""
    out = []
    for row in conn.execute(
        f"SELECT p.id, p.kind, p.extra, p.preview, p.linked_render, p.key_checked FROM projects p "
        f"WHERE {PREVIEW_SQL} IS NOT NULL ORDER BY p.mtime DESC"
    ):
        audio = row["linked_render"] or row["preview"]
        try:
            mtime = os.path.getmtime(audio)
        except OSError:
            continue
        if row["key_checked"] is not None and (row["key_checked"] < 0 or abs(row["key_checked"] - mtime) < 1):
            continue  # al bekeken voor deze render, of zelf ingesteld (-1)
        out.append({"id": row["id"], "path": audio, "mtime": mtime})
        if len(out) >= limit:
            break
    return out


def tracks_needing_analysis(conn: sqlite3.Connection, limit: int = 5000) -> list[dict]:
    """Muziektracks (bounces, ontvangen muziek) zonder BPM/toonsoort voor deze versie van het bestand."""
    out = []
    for row in conn.execute("SELECT id, path, key_checked FROM music_tracks ORDER BY added_at DESC"):
        try:
            mtime = os.path.getmtime(row["path"])
        except OSError:
            continue
        if row["key_checked"] is not None and (row["key_checked"] < 0 or abs(row["key_checked"] - mtime) < 1):
            continue
        out.append({"id": row["id"], "path": row["path"], "mtime": mtime})
        if len(out) >= limit:
            break
    return out


def set_track_analysis(conn: sqlite3.Connection, track_id: int, key: str | None, bpm, checked: float) -> None:
    conn.execute("UPDATE music_tracks SET musical_key = ?, bpm = ?, key_checked = ? "
                 "WHERE id = ? AND (key_checked IS NULL OR key_checked >= 0)",
                 (key or "", bpm, checked, track_id))


def set_project_key(conn: sqlite3.Connection, project_id: int, key: str | None, checked: float,
                    bpm=None) -> None:
    """De gevonden toonsoort (en het tempo uit de render) opslaan; een
    toonsoort die je zelf koos blijft staan, het tempo uit de render wordt
    alleen gebruikt waar het project zelf geen tempo heeft."""
    conn.execute("UPDATE projects SET audio_bpm = ? WHERE id = ?", (bpm, project_id))
    conn.execute("UPDATE projects SET musical_key = ?, key_checked = ? "
                 "WHERE id = ? AND (key_checked IS NULL OR key_checked >= 0)",
                 (key or "", checked, project_id))


def set_manual_key(db_path: str, project_id: int, text: str) -> dict | None:
    """Zelf de toonsoort instellen ("Am", "F# minor"); leeg = weer automatisch laten bepalen."""
    key = normalise_key(text)
    if str(text or "").strip() and not key:
        raise ValueError("that is not a key — try something like Am, F#m or Eb")
    with session(db_path) as conn:
        if conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
            return None
        conn.execute("UPDATE projects SET musical_key = ?, key_checked = ? WHERE id = ?",
                     (key, -1.0 if key else None, project_id))
        conn.commit()
    return {"id": project_id, "key": key or None, "manual": bool(key)}


_AUTOSAVE_TAIL = re.compile(r"\s*\((?:autosaved|overwritten)[^)]*\)\s*$", re.IGNORECASE)
_BACKUP_DIRS = {"backup", "backups", "autosave", "autosaves"}


def _last_dir(item: dict) -> str:
    return os.path.basename(str(item.get("dir") or "").rstrip("/\\")).casefold()


def is_autosave(item: dict) -> bool:
    """Een autosave of back-up van FL (naam of map), zoals ``AUTOSAVE_SQL``."""
    name = str(item.get("name") or "").casefold()
    parts = {part.casefold() for part in re.split(r"[\\/]", str(item.get("dir") or "")) if part}
    return "autosave" in name or "(overwritten at " in name or bool(parts & _BACKUP_DIRS)


def version_groups(items: list[dict]) -> dict[int, list[int]]:
    """Projecten per nummer: {id van de rij die je ziet: [alle ids, nieuwste eerst]}.

    Hetzelfde nummer = dezelfde map en dezelfde naam zonder _v3, final, (1) of
    "(autosaved at …)". Een autosave in een Backup-map (vaak de vaste map van
    FL, niet naast het project) hoort bij het project met die naam als er
    precies één is; anders vormen de autosaves een eigen groep. De rij die je
    ziet is de nieuwste echte opslag, geen autosave.
    """
    by_key: dict[tuple[str, str], list[dict]] = {}
    loose: list[dict] = []
    for item in items:
        stem = _AUTOSAVE_TAIL.sub("", os.path.splitext(str(item.get("name") or ""))[0])
        base = normalised_version_name(stem)
        item = dict(item, _base=base, _auto=is_autosave(item))
        if item["_auto"] and _last_dir(item) in _BACKUP_DIRS:
            loose.append(item)
            continue
        by_key.setdefault((str(item.get("dir") or ""), base), []).append(item)
    by_base: dict[str, list[tuple[str, str]]] = {}
    for key in by_key:
        by_base.setdefault(key[1], []).append(key)
    for item in loose:
        homes = by_base.get(item["_base"]) or []
        key = homes[0] if len(homes) == 1 else (str(item.get("dir") or ""), item["_base"])
        by_key.setdefault(key, []).append(item)
    groups: dict[int, list[int]] = {}
    for members in by_key.values():
        members.sort(key=lambda entry: entry.get("mtime") or 0, reverse=True)
        real = [entry for entry in members if not entry["_auto"]]
        keeper = (real or members)[0]
        groups[int(keeper["id"])] = [int(entry["id"]) for entry in members]
    return groups


def project_versions(conn: sqlite3.Connection, project_id: int,
                     limit: int = 20) -> dict | None:
    """Broers en zussen van dit project: zelfde map, zelfde genormaliseerde naam."""
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        return None
    current = dict(row)

    def base_of(name: str) -> str:
        # Zoals in de lijst: ook "(autosaved at …)" en "(overwritten at …)" eraf.
        return normalised_version_name(_AUTOSAVE_TAIL.sub("", os.path.splitext(str(name or ""))[0]))

    base = base_of(current.get("name") or "")
    folder = current.get("dir") or ""
    first_word = (base.split() or [""])[0]
    # Dezelfde map, plus autosaves in een Backup-map (vaak de vaste map van FL).
    siblings = conn.execute(
        "SELECT id, name, path, dir, mtime, tempo, samples_total, samples_missing, "
        "preview, linked_render, favorite, label_id FROM projects "
        "WHERE id != ? AND (dir = ? OR ((LOWER(dir) LIKE '%backup' OR LOWER(dir) LIKE '%autosave%') "
        "AND LOWER(name) LIKE ?)) ORDER BY mtime DESC LIMIT 300",
        (project_id, folder, f"{first_word}%"),
    ).fetchall()
    group = [current] + [dict(item) for item in siblings
                         if base_of(item["name"]) == base]
    group = group[:limit]
    newest = max(group, key=lambda item: item.get("mtime") or 0)
    versions = []
    for item in group:
        versions.append({
            "id": item["id"],
            "name": item.get("name") or "",
            "path": item.get("path") or "",
            "mtime": item.get("mtime") or 0,
            "tempo": item.get("tempo"),
            "samples_total": item.get("samples_total") or 0,
            "samples_missing": item.get("samples_missing") or 0,
            "has_render": bool(item.get("preview") or item.get("linked_render")),
            "favorite": bool(item.get("favorite")),
            "label_id": item.get("label_id"),
            "newest": item["id"] == newest["id"],
        })
    versions.sort(key=lambda item: item["mtime"], reverse=True)
    return {
        "current_id": project_id,
        "base": base,
        "folder": folder,
        "versions": versions,
    }
