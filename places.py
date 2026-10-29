"""Mapbrowser voor de instellingen, inclusief netwerkshares.

De web-UI kan geen absoluut pad uit een native mappenkiezer halen, dus de
server levert zelf een lijst met mappen. Netwerkmounts (cifs/smb, nfs, sshfs)
en gvfs-shares (smb-share:, sftp:, dav:) krijgen een eigen snelkoppeling zodat
je je gedeelde netwerkmap direct kunt aanwijzen.
"""

from __future__ import annotations

import os
from urllib.parse import unquote

# ``pwd`` bestaat alleen op macOS en Linux; op Windows valt de thuismap via
# os.path.expanduser te vinden. Zonder deze wacht staat de hele module stil op
# een machine waar hij niet hoort te draaien.
try:
    import pwd
except ImportError:  # Windows
    pwd = None  # type: ignore[assignment]

# Bestandssystemen die als netwerkshare gelden.
NETWORK_FSTYPES = {
    "cifs",
    "smb3",
    "smbfs",
    "nfs",
    "nfs4",
    "sshfs",
    "fuse.sshfs",
    "davfs",
    "davfs2",
    "fuse.davfs2",
    "9p",
    "afs",
    "ceph",
    "glusterfs",
    "fuse.rclone",
    "fuse.smbnetfs",
}

# gvfs-mounts die als share tellen.
GVFS_NETWORK_KINDS = {
    "smb-share",
    "sftp",
    "ftp",
    "ftps",
    "dav",
    "davs",
    "nfs",
    "afp",
}

MAX_ENTRIES = 500


def _unescape(value: str) -> str:
    """Zet de \\040-notatie uit /proc/mounts terug naar tekst."""
    out = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 3 < len(value) and value[index + 1 : index + 4].isdigit():
            try:
                out.append(chr(int(value[index + 1 : index + 4], 8)))
                index += 4
                continue
            except ValueError:
                pass
        out.append(char)
        index += 1
    return "".join(out)


def parse_mounts(text: str) -> list[dict]:
    mounts = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 3:
            continue
        mounts.append(
            {
                "source": _unescape(fields[0]),
                "path": _unescape(fields[1]),
                "fstype": fields[2],
            }
        )
    return mounts


def read_mounts() -> list[dict]:
    for candidate in ("/proc/self/mounts", "/proc/mounts"):
        try:
            with open(candidate, "r", encoding="utf-8", errors="replace") as fh:
                return parse_mounts(fh.read())
        except OSError:
            continue
    return []


def _mount_label(mount: dict) -> str:
    source = mount.get("source") or ""
    name = os.path.basename(mount["path"].rstrip(os.sep))
    if mount.get("fstype") in {"cifs", "smb3", "smbfs"} and source.startswith("//"):
        parts = [part for part in source.split("/") if part]
        if len(parts) >= 2:
            return f"{parts[-1]} ({parts[-2]})"
    if name:
        return name
    return source or mount["path"]


def network_mounts(mounts: list[dict] | None = None) -> list[dict]:
    mounts = read_mounts() if mounts is None else mounts
    seen = set()
    result = []
    for mount in mounts:
        if mount.get("fstype") not in NETWORK_FSTYPES:
            continue
        path = os.path.normpath(mount["path"])
        if path in seen:
            continue
        seen.add(path)
        result.append(
            {
                "name": _mount_label(mount),
                "path": path,
                "fstype": mount.get("fstype", ""),
                "source": mount.get("source", ""),
                "network": True,
            }
        )
    result.sort(key=lambda item: item["path"])
    return result


def gvfs_fields(name: str) -> tuple[str, dict[str, str]] | None:
    """Splits 'smb-share:server=nas,share=FL%20Projects' in soort en velden."""
    kind, separator, rest = name.partition(":")
    if not separator or kind not in GVFS_NETWORK_KINDS:
        return None
    fields = {}
    for chunk in rest.split(","):
        key, has_value, value = chunk.partition("=")
        if has_value:
            fields[key.strip()] = unquote(value.strip())
    return kind, fields


def parse_gvfs_name(name: str) -> dict | None:
    """Maak van 'smb-share:server=nas,share=FL%20Projects' een leesbare share."""
    parsed = gvfs_fields(name)
    if parsed is None:
        return None
    kind, fields = parsed
    server = fields.get("server") or fields.get("host") or ""
    share = fields.get("share") or ""
    user = fields.get("user") or ""
    if kind == "smb-share" and share:
        label = f"{share} ({server})" if server else share
    elif server and user:
        label = f"{user}@{server}"
    elif server:
        label = server
    else:
        label = share or name
    return {
        "name": label,
        "path": "",
        "fstype": kind,
        "source": name.partition(":")[2],
        "network": True,
    }


def gvfs_mount_uri(path: str) -> str | None:
    """Mount-URI waarmee `gio mount` een verdwenen gvfs-share opnieuw koppelt.

    Werkt ook als het ingestelde pad een submap van de share is, of een
    snelkoppeling ernaartoe. Geeft None voor gewone schijven en paden die
    geen gvfs-share zijn; die kan de app niet zonder rechten koppelen.
    """
    marker = "/gvfs/"
    normalized = os.path.normpath(os.path.realpath(path))
    index = normalized.find(marker)
    if index < 0:
        return None
    name = normalized[index + len(marker):].split(os.sep, 1)[0]
    parsed = gvfs_fields(name)
    if parsed is None:
        return None
    kind, fields = parsed
    server = fields.get("server") or fields.get("host") or ""
    if not server:
        return None
    user = fields.get("user") or ""
    auth = f"{user}@" if user else ""
    if kind == "smb-share":
        share = fields.get("share") or ""
        if not share:
            return None
        return f"smb://{auth}{server}/{share}"
    if kind == "sftp":
        port = fields.get("port") or ""
        suffix = f":{port}" if port else ""
        return f"sftp://{auth}{server}{suffix}/"
    return None


def _gvfs_roots() -> list[str]:
    roots = []
    run_user = "/run/user"
    try:
        uids = sorted(os.listdir(run_user))
    except OSError:
        uids = []
    if str(os.getuid()) not in uids:
        uids.append(str(os.getuid()))
    for uid in uids:
        candidate = os.path.join(run_user, uid, "gvfs")
        if os.path.isdir(candidate):
            roots.append(candidate)
    return roots


def gvfs_shares() -> list[dict]:
    shares = []
    for root in _gvfs_roots():
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for name in names:
            parsed = parse_gvfs_name(name)
            if parsed is None:
                continue
            path = os.path.join(root, name)
            if not os.path.isdir(path):
                continue
            parsed["path"] = path
            shares.append(parsed)
    shares.sort(key=lambda item: (item["fstype"], item["name"].casefold()))
    return shares


def _home() -> str:
    if pwd is not None:
        try:
            return pwd.getpwuid(os.getuid()).pw_dir
        except (KeyError, OSError):
            pass
    return os.path.expanduser("~")


def _shortcut(name: str, path: str, **extra) -> dict:
    item = {"name": name, "path": path, "network": False}
    item.update(extra)
    return item


def shortcuts(mounts: list[dict] | None = None) -> list[dict]:
    mounts = read_mounts() if mounts is None else mounts
    home = _home()
    items: list[dict] = []
    seen = set()

    def add(item: dict) -> None:
        path = item.get("path")
        if not path or path in seen:
            return
        if not os.path.isdir(path):
            return
        seen.add(path)
        items.append(item)

    if home:
        add(_shortcut("Home", home))
    add(_shortcut("File system", "/"))
    add(_shortcut("Mounts", "/mnt"))
    add(_shortcut("Media", "/media"))
    for root in _gvfs_roots():
        add(_shortcut("Netwerkmounts", root, network=True))

    for mount in network_mounts(mounts):
        add(
            _shortcut(
                mount["name"],
                mount["path"],
                network=True,
                fstype=mount["fstype"],
                source=mount["source"],
            )
        )
    for share in gvfs_shares():
        add(
            _shortcut(
                share["name"],
                share["path"],
                network=True,
                fstype=share["fstype"],
                source=share["source"],
            )
        )
    return items


def network_roots(mounts: list[dict] | None = None) -> list[str]:
    mounts = read_mounts() if mounts is None else mounts
    roots = [mount["path"] for mount in network_mounts(mounts)]
    roots.extend(_gvfs_roots())
    roots.extend(share["path"] for share in gvfs_shares())
    return roots


def is_network_path(path: str, roots: list[str]) -> bool:
    normalized = os.path.normpath(path)
    for root in roots:
        root = os.path.normpath(root)
        if normalized == root or normalized.startswith(root.rstrip(os.sep) + os.sep):
            return True
    return False


def browse(path: str | None = None, limit: int = MAX_ENTRIES) -> dict:
    """Geef de inhoud van één map terug, plus snelkoppelingen en netwerkmounts."""
    mounts = read_mounts()
    roots = network_roots(mounts)
    quick = shortcuts(mounts)

    raw = str(path or "").strip()
    target = os.path.realpath(os.path.abspath(os.path.expanduser(raw or _home() or "/")))

    response = {
        "path": target,
        "parent": None if target == os.sep else os.path.dirname(target),
        "network": is_network_path(target, roots),
        "entries": [],
        "shortcuts": quick,
        "error": None,
        "truncated": False,
        "selectable": False,
    }

    if not os.path.exists(target):
        response["error"] = "This folder does not exist (any more)."
        return response
    if not os.path.isdir(target):
        raise ValueError("This is not a folder.")
    response["selectable"] = True
    try:
        access = os.access(target, os.R_OK | os.X_OK)
    except OSError:
        access = False
    if not access:
        response["error"] = "No read permission on this folder."
        return response

    entries = []
    try:
        with os.scandir(target) as iterator:
            for entry in iterator:
                if entry.name.startswith("."):
                    continue
                try:
                    if not entry.is_dir():
                        continue
                except OSError:
                    continue
                entries.append({"name": entry.name, "path": entry.path})
                if len(entries) > limit:
                    response["truncated"] = True
                    break
    except PermissionError:
        response["error"] = "No read permission on this folder."
        return response
    except OSError as exc:
        response["error"] = f"Folder could not be read: {exc.strerror or exc}"
        return response

    entries.sort(key=lambda item: item["name"].casefold())
    if len(entries) > limit:
        entries = entries[:limit]
        response["truncated"] = True
    for entry in entries:
        entry["network"] = is_network_path(entry["path"], roots)
    response["entries"] = entries
    return response
