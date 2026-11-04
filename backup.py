"""Kopieën van de index, zodat beoordelingen nooit aan één bestand hangen.

De index bevat je labels, favorieten en open-tellingen. Die staan nergens
anders. Dit maakt wekelijks een kopie in ``backups/`` naast de index en houdt
alleen de nieuwste: de vorige verdwijnt zodra de nieuwe geschreven én geopend
is, zodat oude kopieën van honderden megabytes geen ruimte blijven innemen.
Een kopie die niet te openen is wordt weggegooid en de vorige blijft staan —
met één kopie bewaard is een kapotte nieuwe net zo erg als geen kopie. Bij het
starten worden kopieën boven die ene meteen opgeruimd, zodat ruimte van een
oudere versie niet een week blijft staan.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
import urllib.request

BACKUP_FOLDER = "backups"
BACKUP_PREFIX = "scanner-index-"
# Kopieën van voor de naamswijziging (Scanur) blijven gewoon meetellen.
OLD_PREFIXES = ("scanur-index-",)
BACKUP_SUFFIX = ".sqlite3"
# Eén kopie bewaren: elke nieuwe kopie vervangt de vorige. Twee kopieën van een
# index van een halve gigabyte kosten een gigabyte aan ruimte voor een verschil
# van één week.
DEFAULT_KEEP = 1
# Eén keer per week is genoeg: de index verandert alleen als je beoordeelt of
# scant, en de vorige kopie gaat pas weg als de nieuwe goed is.
DEFAULT_INTERVAL_HOURS = 24.0 * 7
# Hoe vaak de achtergrondtaak kijkt of er weer een kopie nodig is. Vaker kijken
# kost niets en vangt een app die dagen openstaat.
CHECK_INTERVAL = 600.0


def backup_folder(db_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), BACKUP_FOLDER)


def _is_backup(name: str) -> bool:
    return name.startswith((BACKUP_PREFIX, *OLD_PREFIXES)) and name.endswith(BACKUP_SUFFIX)


def list_backups(db_path: str) -> list[dict]:
    """De kopieën, nieuwste eerst."""
    folder = backup_folder(db_path)
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    items = []
    for name in names:
        if not _is_backup(name):
            continue
        path = os.path.join(folder, name)
        try:
            stat = os.stat(path)
        except OSError:
            continue
        if not os.path.isfile(path):
            continue
        items.append({
            "name": name,
            "size": stat.st_size,
            "created": stat.st_mtime,
        })
    items.sort(key=lambda item: (item["created"], item["name"]), reverse=True)
    return items


def prune(db_path: str, keep: int = DEFAULT_KEEP) -> list[str]:
    """Verwijder alles boven de laatste ``keep`` kopieën."""
    try:
        keep = max(1, int(keep))
    except (TypeError, ValueError):
        keep = DEFAULT_KEEP
    removed = []
    folder = backup_folder(db_path)
    for entry in list_backups(db_path)[keep:]:
        try:
            os.remove(os.path.join(folder, entry["name"]))
            removed.append(entry["name"])
        except OSError:
            continue
        # Een oudere kopie kan nog van een WAL-index komen en dus met een
        # ``-wal``/``-shm`` ernaast staan; die horen bij de kopie die net weg
        # is en blijven anders als losse bestanden achter.
        for sidecar in ("-wal", "-shm"):
            try:
                os.remove(os.path.join(folder, entry["name"] + sidecar))
            except OSError:
                pass
    return removed


def _unique_name(folder: str, stamp: str) -> str:
    """Een naam die nog niet bestaat.

    De naam draagt een seconde. Twee kopieën binnen diezelfde seconde zouden
    hetzelfde pad krijgen, en dan neemt een mislukte nieuwe kopie bij het
    opruimen de vorige goeie mee — precies wat niet mag gebeuren. Een
    achtervoegsel houdt ze uit elkaar.
    """
    name = f"{BACKUP_PREFIX}{stamp}{BACKUP_SUFFIX}"
    index = 2
    while os.path.exists(os.path.join(folder, name)):
        name = f"{BACKUP_PREFIX}{stamp}-{index}{BACKUP_SUFFIX}"
        index += 1
    return name


def _as_one_file(conn: sqlite3.Connection) -> None:
    """Zet de kopie terug op één bestand zonder WAL.

    De kopie neemt de WAL-instelling van de index over en zou dus met een
    ``-wal``- en ``-shm``-bestand ernaast komen te staan. Voor een back-up is
    dat verkeerd: die wil je als één bestand kunnen kopiëren, verplaatsen of
    openen. Het omzetten schrijft de WAL-inhoud in het hoofdbestand en haalt de
    twee hulpbestanden weg.
    """
    mode = conn.execute("PRAGMA journal_mode=DELETE").fetchone()
    if not mode or str(mode[0]).strip().lower() != "delete":
        raise sqlite3.DatabaseError("the copy could not be written as one file")


def verify(path: str) -> bool:
    """Is deze kopie als één bestand te openen en is de structuur heel?

    ``quick_check`` leest de structuur na zonder de hele inhoud tegen de
    originele index te vergelijken; dat laatste (``integrity_check``) duurt op
    een grote index vele malen langer. ``immutable`` houdt SQLite van de schijf
    af: het bestand mag niet veranderen, dus er komen ook geen ``-wal``- of
    ``-shm``-bestanden naast te staan bij het nakijken.
    """
    try:
        uri = f"file:{urllib.request.pathname2url(path)}?mode=ro&immutable=1"
        conn = sqlite3.connect(uri, uri=True)
    except sqlite3.Error:
        return False
    try:
        row = conn.execute("PRAGMA quick_check").fetchone()
        return bool(row) and str(row[0]).strip().lower() == "ok"
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def create_backup(db_path: str, keep: int = DEFAULT_KEEP) -> dict:
    """Kopieer de index terwijl de app hem open heeft.

    ``Connection.backup`` laat de WAL met rust en levert een bestand dat je
    direct kunt openen, ook als er net iemand aan het werk is.
    """
    if not os.path.isfile(db_path):
        raise FileNotFoundError(db_path)
    folder = backup_folder(db_path)
    os.makedirs(folder, exist_ok=True)
    moment = time.time()
    name = _unique_name(folder, time.strftime('%Y-%m-%d_%H%M%S', time.localtime(moment)))
    target = os.path.join(folder, name)
    source = sqlite3.connect(db_path)
    try:
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
            _as_one_file(destination)
        finally:
            destination.close()
        # Pas opruimen als deze kopie echt te openen is; anders gooi je de
        # laatste goede weg voor een bestand dat je niet terugkrijgt.
        if not verify(target):
            raise sqlite3.DatabaseError("the new copy of the index does not open")
    except Exception:
        try:
            os.remove(target)
        except OSError:
            pass
        raise
    finally:
        source.close()
    removed = prune(db_path, keep)
    return {
        "backup": {
            "name": name,
            "size": os.path.getsize(target),
            "created": moment,
        },
        "removed": removed,
        "folder": folder,
    }


class AutoBackup:
    """Wekelijkse kopie op de achtergrond.

    De thread kijkt elke paar minuten of de nieuwste kopie ouder is dan het
    interval. Is dat zo, dan wordt er één kopie gemaakt — nooit twee tegelijk,
    en een mislukking (schijf vol, geen rechten) laat de app gewoon doorlopen;
    de vorige kopie blijft dan staan.
    """

    def __init__(self, db_path: str, interval_hours: float = DEFAULT_INTERVAL_HOURS,
                 keep: int = DEFAULT_KEEP, check_interval: float = CHECK_INTERVAL):
        self.db_path = db_path
        self.interval_hours = max(0.0, float(interval_hours))
        self.keep = max(1, int(keep))
        self.check_interval = max(1.0, float(check_interval))
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_error: str | None = None

    def due(self) -> bool:
        if self.interval_hours <= 0:
            return False
        items = list_backups(self.db_path)
        if not items:
            return True
        return time.time() - items[0]["created"] >= self.interval_hours * 3600

    def run_now(self) -> dict | None:
        """Maak meteen een kopie; fouten komen in ``last_error`` terecht."""
        with self._lock:
            try:
                result = create_backup(self.db_path, self.keep)
            except (OSError, sqlite3.Error) as exc:
                self.last_error = str(exc)
                return None
            self.last_error = None
            return result

    def maybe_run(self) -> dict | None:
        return self.run_now() if self.due() else None

    def tidy(self) -> list[str]:
        """Ruim oudere kopieën op zonder een nieuwe te maken.

        De vorige versie bewaarde de laatste zeven; die staan dus nog op
        schijf. Door bij het starten meteen op te ruimen komt die ruimte vrij
        zonder dat je een week op de volgende kopie hoeft te wachten. De
        nieuwste kopie wordt eerst nagekeken: is die niet te openen, dan blijft
        alles staan tot er een goede nieuwe is.
        """
        items = list_backups(self.db_path)
        if len(items) <= self.keep:
            return []
        newest = os.path.join(backup_folder(self.db_path), items[0]["name"])
        if not verify(newest):
            return []
        return prune(self.db_path, self.keep)

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._loop, name="scanner-index-backup", daemon=True
        )
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.maybe_run()
            self.tidy()
            self._stop.wait(self.check_interval)

    def stop(self) -> None:
        self._stop.set()
