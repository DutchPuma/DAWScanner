#!/usr/bin/env python3
"""Wrap een map tot één zelfuitpakkend installatiebestand (.run) voor Linux.

Gebruik:
    ./mkbundle.py /pad/naar/map
    ./mkbundle.py /pad/naar/map --name "Mijn App" --version 2.1 --icon logo.png

Zonder map op de commandoregel opent een zenity-mappenkiezer (als die er is).
Het resultaat is één uitvoerbaar bestand dat zichzelf uitpakt, een startscript
in ~/.local/bin zet en een menu-item toevoegt. `--uninstall` haalt het weer weg.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".freebuff", ".idea", ".mypy_cache", ".pytest_cache", ".venv", "dist"}
SKIP_FILES = {".DS_Store", "Thumbs.db"}
# Persoonlijke index, scanstatus en secrets horen nooit in een installatiepakket.
SKIP_SUFFIXES = (
    ".pyc",
    ".pyo",
    ".db",
    ".db-wal",
    ".db-shm",
    ".db-journal",
    ".sqlite",
    ".sqlite3",
    ".scan.json",
    ".scan.log",
)
SAFE_ENV_FILES = {".env.example", ".env.sample", ".env.template"}


def skip_file(name: str) -> bool:
    """Bestanden die privé zijn of alleen lokale buildrommel bevatten."""
    if name in SKIP_FILES:
        return True
    if name == ".env" or (name.startswith(".env.") and name not in SAFE_ENV_FILES):
        return True
    return name.endswith(SKIP_SUFFIXES)

# Bestandsnamen die als startpunt gelden als de gebruiker er geen opgeeft.
ENTRY_CANDIDATES = ("run.sh", "start.sh", "launch.sh", "start", "run")

META_DIR = ".mkbundle"


class BuildError(Exception):
    """Fout in de invoer of het schrijven van het pakket."""


# --------------------------------------------------------------------------
# naamgeving en startpunt
# --------------------------------------------------------------------------


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "bundle"


def check_text(field: str, value: str) -> str:
    if any(ord(ch) < 32 for ch in value):
        raise BuildError(f"{field} may not contain newlines or control characters")
    return value


def resolve_entry(folder: Path, entry: str | None) -> str | None:
    """Geef het startscript als pad relatief aan de map, of None."""
    if entry is not None and entry.strip().lower() in {"none", "geen", "-", ""}:
        return None
    if entry:
        candidate = Path(entry)
        if candidate.is_absolute():
            try:
                candidate = candidate.resolve().relative_to(folder)
            except ValueError:
                raise BuildError(f"start script lies outside the folder: {entry}") from None
        rel = candidate.as_posix()
        if rel.startswith("../") or rel == "..":
            raise BuildError(f"start script lies outside the folder: {entry}")
        if not (folder / rel).is_file():
            raise BuildError(f"start script does not exist: {entry}")
        return rel

    for name in ENTRY_CANDIDATES:
        if (folder / name).is_file():
            return name
    appimages = sorted(p.name for p in folder.glob("*.AppImage") if p.is_file())
    if appimages:
        return appimages[0]
    executable = sorted(
        p.name
        for p in folder.iterdir()
        if p.is_file()
        and not p.name.startswith(".")
        and p.name != META_DIR
        and os.access(p, os.X_OK)
        and p.suffix not in {".desktop"}
    )
    if executable:
        if len(executable) > 1:
            print(
                f"note: several executable files found; "
                f"'{executable[0]}' becomes the entry point (choose with --entry)",
                file=sys.stderr,
            )
        return executable[0]
    return None


# --------------------------------------------------------------------------
# payload
# --------------------------------------------------------------------------


def _tar_filter(entry: str):
    def keep(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = 0
        info.gid = 0
        info.uname = "root"
        info.gname = "root"
        if info.name == entry:
            info.mode |= 0o111
        return info

    return keep


def write_payload(
    folder: Path,
    entry: str | None,
    icon: Path | None,
    meta: dict,
    target: Path,
    skip: set[Path] | None = None,
    exclude: Path | None = None,
) -> None:
    keep = _tar_filter(entry or "")
    skipped = {p.resolve() for p in (skip or set())}
    excluded = exclude.resolve() if exclude is not None else None
    with tarfile.open(target, "w:gz", format=tarfile.GNU_FORMAT) as tar:
        for root, dirs, files in os.walk(folder, followlinks=False):
            root_path = Path(root)
            if excluded is not None and (
                root_path == excluded or excluded in root_path.parents
            ):
                dirs[:] = []
                continue
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            if Path(root) != folder:
                rel_dir = Path(root).relative_to(folder).as_posix()
                tar.add(root, arcname=rel_dir, recursive=False, filter=keep)
            for name in sorted(files):
                if skip_file(name):
                    continue
                full = Path(root) / name
                if not (full.is_file() or full.is_symlink()):
                    continue
                rel = full.relative_to(folder).as_posix()
                if rel == META_DIR or rel.startswith(META_DIR + "/"):
                    continue
                if skipped and full.resolve() in skipped:
                    continue
                tar.add(full, arcname=rel, recursive=False, filter=keep)

        info_bytes = (json.dumps(meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        info = tarfile.TarInfo(f"{META_DIR}/meta.json")
        info.size = len(info_bytes)
        info.mode = 0o644
        info.mtime = int(datetime.datetime.now().timestamp())
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        tar.addfile(info, io.BytesIO(info_bytes))

        if icon is not None:
            data = icon.read_bytes()
            icon_info = tarfile.TarInfo(f"{META_DIR}/icon{icon.suffix.lower() or '.png'}")
            icon_info.size = len(data)
            icon_info.mode = 0o644
            icon_info.mtime = info.mtime
            icon_info.uid = icon_info.gid = 0
            icon_info.uname = icon_info.gname = "root"
            tar.addfile(icon_info, io.BytesIO(data))


# --------------------------------------------------------------------------
# installer-header
# --------------------------------------------------------------------------

HEADER = r"""#!/usr/bin/env bash
# @@NAME@@ @@VERSION@@
#
# Self-extracting installer, built with mkbundle.py.
#   ./@@FILENAME@@                  install into ~/.local
#   ./@@FILENAME@@ --prefix DIR     install into DIR (e.g. /usr/local with sudo)
#   ./@@FILENAME@@ --uninstall      remove
#   ./@@FILENAME@@ --info           show name, version and location
#
# Needs: bash, tar, gzip, and sha256sum (coreutils) or shasum (macOS).
if [ -z "${BASH_VERSION:-}" ]; then
  echo "this file has to be run with bash" >&2
  exit 1
fi
set -euo pipefail

BUNDLE_NAME='@@NAME@@'
BUNDLE_VERSION='@@VERSION@@'
BUNDLE_SLUG='@@SLUG@@'
BUNDLE_ENTRY='@@ENTRY@@'
BUNDLE_ICON='@@ICON@@'
BUNDLE_CATEGORY='@@CATEGORY@@'
BUNDLE_TERMINAL=@@TERMINAL@@
BUNDLE_DESKTOP=@@DESKTOP@@
PAYLOAD_OFFSET=@@OFFSET_PAD@@
PAYLOAD_OFFSET=$((10#$PAYLOAD_OFFSET))
PAYLOAD_SHA256='@@SHA256@@'

SELF="${BASH_SOURCE[0]:-$0}"
PREFIX="${PREFIX:-$HOME/.local}"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
ACTION=install
FORCE=0
tmp=""
stage=""

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

usage() {
  cat <<EOF
usage: $(basename "$SELF") [options]

  --prefix DIR   install folder (default: ~/.local)
  --force, -f    overwrite an existing installation
  --uninstall    remove this package again
  --info         show name, version and install location
  -h, --help     this text
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --prefix)
      [ "$#" -ge 2 ] || die "--prefix expects a folder"
      PREFIX="$2"
      shift 2
      ;;
    --prefix=*)
      PREFIX="${1#*=}"
      shift
      ;;
    --force|-f)
      FORCE=1
      shift
      ;;
    --uninstall)
      ACTION=uninstall
      shift
      ;;
    --info)
      ACTION=info
      shift
      ;;
    -h|--help)
      ACTION=help
      shift
      ;;
    *)
      die "unknown option: $1 (see --help)"
      ;;
  esac
done

# Maak het installatiepad absoluut en ruim . en .. op. GNU realpath -m doet dat
# in één keer, maar BSD (macOS) kent die optie niet; daar lossen we het zelf op
# in plaats van het hele script te laten stoppen met een usage-regel.
abs_path() {
  case "$1" in
    /*) pad="$1" ;;
    *) pad="$PWD/$1" ;;
  esac
  uit=""
  oud_ifs="$IFS"
  IFS=/
  for deel in $pad; do
    case "$deel" in
      ""|.) ;;
      ..) uit="${uit%/*}" ;;
      *) uit="$uit/$deel" ;;
    esac
  done
  IFS="$oud_ifs"
  printf '%s\n' "${uit:-/}"
}

if [ "$(realpath -m -- / 2>/dev/null)" = "/" ]; then
  PREFIX="$(realpath -m -- "$PREFIX")"
else
  PREFIX="$(abs_path "$PREFIX")"
fi

APP_DIR="$PREFIX/share/$BUNDLE_SLUG"
BIN_DIR="$PREFIX/bin"
DESKTOP_DIR="$DATA_HOME/applications"
DESKTOP_FILE="$DESKTOP_DIR/$BUNDLE_SLUG.desktop"

show_info() {
  printf '%s %s\n' "$BUNDLE_NAME" "$BUNDLE_VERSION"
  printf '  slug:          %s\n' "$BUNDLE_SLUG"
  if [ -n "$BUNDLE_ENTRY" ]; then
    printf '  start:         %s\n' "$APP_DIR/$BUNDLE_ENTRY"
  else
    printf '  start:         (no start script; files only)\n'
  fi
  if [ -d "$APP_DIR" ]; then
    printf '  installed:     yes (%s)\n' "$APP_DIR"
  else
    printf '  installed:     no\n'
  fi
}

verify_payload() {
  command -v tar >/dev/null 2>&1 || die "tar is missing"
  if ! command -v sha256sum >/dev/null 2>&1 && ! command -v shasum >/dev/null 2>&1; then
    die "sha256sum (coreutils) or shasum is missing"
  fi
  [ -r "$SELF" ] || die "cannot read $SELF"
  local size
  size="$(wc -c < "$SELF")"
  [ "$size" -gt "$PAYLOAD_OFFSET" ] || die "this file holds no data (damaged?)"

  tmp="$(mktemp -d "${TMPDIR:-/tmp}/$BUNDLE_SLUG.XXXXXX")"
  trap 'rm -rf "${tmp:-}" "${stage:-}"' EXIT
  tail -c +"$((PAYLOAD_OFFSET + 1))" -- "$SELF" > "$tmp/data.tar.gz"
  local got
  # macOS heeft geen sha256sum maar wel shasum -a 256; beide geven hetzelfde.
  if command -v sha256sum >/dev/null 2>&1; then
    read -r got _ < <(sha256sum "$tmp/data.tar.gz")
  else
    read -r got _ < <(shasum -a 256 "$tmp/data.tar.gz")
  fi
  [ "$got" = "$PAYLOAD_SHA256" ] || die "the installer is damaged (sha256 does not match)"
}

write_launcher() {
  [ -n "$BUNDLE_ENTRY" ] || return 0
  local target="$APP_DIR/$BUNDLE_ENTRY"
  [ -f "$target" ] || die "the package has no start script: $BUNDLE_ENTRY"
  mkdir -p "$BIN_DIR"
  {
    printf '#!/usr/bin/env bash\n'
    printf '# mkbundle: %s\n' "$BUNDLE_SLUG"
    printf 'set -euo pipefail\n'
    printf 'exec %q "$@"\n' "$target"
  } > "$BIN_DIR/$BUNDLE_SLUG"
  chmod 755 "$BIN_DIR/$BUNDLE_SLUG"
}

write_desktop() {
  [ "$BUNDLE_DESKTOP" = "1" ] || return 0
  [ -n "$BUNDLE_ENTRY" ] || return 0
  mkdir -p "$DESKTOP_DIR"
  {
    printf '[Desktop Entry]\n'
    printf 'Type=Application\n'
    printf 'Name=%s\n' "$BUNDLE_NAME"
    printf 'Comment=Installed with mkbundle\n'
    printf 'Exec="%s"\n' "$BIN_DIR/$BUNDLE_SLUG"
    printf 'Terminal=%s\n' "$BUNDLE_TERMINAL"
    printf 'Categories=%s;\n' "$BUNDLE_CATEGORY"
    if [ -n "$BUNDLE_ICON" ] && [ -f "$APP_DIR/$BUNDLE_ICON" ]; then
      printf 'Icon=%s\n' "$APP_DIR/$BUNDLE_ICON"
    fi
  } > "$DESKTOP_FILE"
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q "$DESKTOP_DIR" || true
  fi
}

do_install() {
  verify_payload
  if [ -e "$APP_DIR" ] && [ "$FORCE" -ne 1 ]; then
    die "$APP_DIR already exists - use --force or --uninstall"
  fi
  mkdir -p "$PREFIX/share"
  stage="$PREFIX/share/.$BUNDLE_SLUG.new.$$"
  rm -rf "$stage"
  mkdir -p "$stage"
  tar -xzf "$tmp/data.tar.gz" -C "$stage"
  rm -rf "$APP_DIR"
  mv "$stage" "$APP_DIR"
  stage=""
  write_launcher
  write_desktop

  printf '\n%s %s installed in %s\n' "$BUNDLE_NAME" "$BUNDLE_VERSION" "$APP_DIR"
  if [ -n "$BUNDLE_ENTRY" ]; then
    printf 'start: %s\n' "$BIN_DIR/$BUNDLE_SLUG"
    case ":$PATH:" in
      *":$BIN_DIR:"*) ;;
      *)
        printf 'note: %s is not in PATH; add it with:\n  export PATH="%s:$PATH"\n' \
          "$BIN_DIR" "$BIN_DIR"
        ;;
    esac
  else
    printf 'this package has no start script; the files are in %s\n' "$APP_DIR"
  fi
}

do_uninstall() {
  local removed=0
  if [ -d "$APP_DIR" ]; then
    rm -rf "$APP_DIR"
    removed=1
  fi
  if [ -f "$BIN_DIR/$BUNDLE_SLUG" ] \
    && grep -q "^# mkbundle: $BUNDLE_SLUG\$" "$BIN_DIR/$BUNDLE_SLUG"; then
    rm -f "$BIN_DIR/$BUNDLE_SLUG"
    removed=1
  fi
  if [ -f "$DESKTOP_FILE" ]; then
    rm -f "$DESKTOP_FILE"
    removed=1
  fi
  if [ "$removed" -eq 1 ]; then
    printf '%s removed.\n' "$BUNDLE_NAME"
  else
    printf 'nothing to remove (%s does not exist).\n' "$APP_DIR"
  fi
}

case "$ACTION" in
  help) usage ;;
  info) show_info ;;
  uninstall) do_uninstall ;;
  install) do_install ;;
esac
exit 0
"""


def _sq(value: str) -> str:
    """Waarde veilig binnen bash-single-quotes zetten."""
    return value.replace("'", "'\\''")


def render_header(
    *,
    name: str,
    version: str,
    slug: str,
    entry: str | None,
    icon: str | None,
    category: str,
    terminal: bool,
    desktop: bool,
    sha256: str,
    filename: str,
) -> bytes:
    header = HEADER
    replacements = {
        "NAME": _sq(name),
        "VERSION": _sq(version),
        "SLUG": _sq(slug),
        "ENTRY": _sq(entry or ""),
        "ICON": _sq(icon or ""),
        "CATEGORY": _sq(category),
        "TERMINAL": "true" if terminal else "false",
        "DESKTOP": "1" if desktop else "0",
        "SHA256": sha256,
        "FILENAME": filename,
    }
    for key, value in replacements.items():
        header = header.replace(f"@@{key}@@", value)

    # Offsets zijn altijd 20 cijfers breed, zodat de headerlengte niet meebeweegt.
    header = header.replace("@@OFFSET_PAD@@", "0" * 20)
    offset = len(header.encode("utf-8"))
    header = header.replace(
        "PAYLOAD_OFFSET=" + "0" * 20,
        "PAYLOAD_OFFSET=" + f"{offset:020d}",
    )
    return header.encode("utf-8")


# --------------------------------------------------------------------------
# bouwen
# --------------------------------------------------------------------------


def build(
    folder: str | os.PathLike[str],
    *,
    out: str | os.PathLike[str] | None = None,
    name: str | None = None,
    version: str = "1.0.0",
    entry: str | None = None,
    slug: str | None = None,
    icon: str | os.PathLike[str] | None = None,
    category: str = "Utility",
    gui_app: bool = False,
    desktop: bool = True,
    force: bool = False,
) -> Path:
    folder_path = Path(folder).expanduser()
    if not folder_path.is_dir():
        raise BuildError(f"no folder: {folder_path}")
    folder_path = folder_path.resolve()

    name = check_text("name", (name or folder_path.name).strip() or folder_path.name)
    version = check_text("versie", version.strip() or "1.0.0")
    if "/" in version or "\\" in version:
        raise BuildError("the version may not contain path characters")
    slug = slug or slugify(name)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        raise BuildError(
            f"invalid slug '{slug}': use lowercase letters, digits and dashes"
        )

    entry_rel = resolve_entry(folder_path, entry)

    icon_path = None
    icon_rel = None
    if icon:
        icon_path = Path(icon).expanduser()
        if not icon_path.is_file():
            raise BuildError(f"icon does not exist: {icon_path}")
        if icon_path.suffix.lower() not in {".png", ".svg", ".jpg", ".jpeg", ".xpm"}:
            raise BuildError("the icon has to be png, svg, jpg or xpm")
        icon_rel = f"{META_DIR}/icon{icon_path.suffix.lower()}"

    given_out = str(out) if out is not None else ""
    out_path = Path(out).expanduser() if out else Path.cwd() / f"{slug}-{version}.run"
    if out_path.is_dir() or given_out.endswith(("/", os.sep)):
        out_path = out_path / f"{slug}-{version}.run"
    if out_path.suffix != ".run":
        out_path = out_path.with_name(out_path.name + ".run")
    out_path = out_path.parent.resolve() / out_path.name
    if out_path.exists() and not force:
        raise BuildError(f"{out_path} already exists (use --force to overwrite)")

    meta = {
        "name": name,
        "version": version,
        "slug": slug,
        "entry": entry_rel,
        "built": datetime.datetime.now().isoformat(timespec="seconds"),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = out_path.with_name(out_path.name + ".payload.partial")
    tmp_out = out_path.with_name(out_path.name + ".partial")
    # Bouw je binnen de bronmap, sla de doelmap dan helemaal over: daar staan
    # alleen build-uitvoer en oude bundels.
    exclude = out_path.parent if folder_path in out_path.parent.parents else None
    try:
        write_payload(
            folder_path,
            entry_rel,
            icon_path,
            meta,
            payload,
            skip={payload, tmp_out, out_path},
            exclude=exclude,
        )

        digest = hashlib.sha256()
        with payload.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)

        header = render_header(
            name=name,
            version=version,
            slug=slug,
            entry=entry_rel,
            icon=icon_rel,
            category=category or "Utility",
            terminal=not gui_app,
            desktop=desktop,
            sha256=digest.hexdigest(),
            filename=out_path.name,
        )

        with payload.open("rb") as src, tmp_out.open("wb") as dst:
            dst.write(header)
            shutil.copyfileobj(src, dst, 1 << 20)
        tmp_out.replace(out_path)
    finally:
        payload.unlink(missing_ok=True)
        tmp_out.unlink(missing_ok=True)

    out_path.chmod(0o755)
    return out_path


# --------------------------------------------------------------------------
# zenity-mappenkiezer
# --------------------------------------------------------------------------


def _zenity(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["zenity", *args],
        text=True,
        capture_output=True,
    )


def gui_build() -> int:
    if not shutil.which("zenity"):
        print(
            "no zenity found; pass the folder on the command line:\n"
            "  ./mkbundle.py /path/to/folder",
            file=sys.stderr,
        )
        return 2

    picked = _zenity("--file-selection", "--directory", "--title=Choose the folder to wrap")
    if picked.returncode != 0:
        return 0
    folder = Path(picked.stdout.strip())
    if not folder.is_dir():
        _zenity("--error", "--text=No valid folder chosen.")
        return 1

    name = folder.name.replace("-", " ").replace("_", " ").strip() or "Pakket"
    version = "1.0.0"
    slug = slugify(name)
    suggested = folder.parent / f"{slug}-{version}.run"

    target = _zenity(
        "--file-selection",
        "--save",
        "--confirm-overwrite",
        "--title=Where should the installer go?",
        f"--filename={suggested}",
    )
    if target.returncode != 0:
        return 0

    try:
        built = build(folder, out=target.stdout.strip(), name=name, version=version)
    except BuildError as exc:
        _zenity("--error", f"--text=Could not build the package:\n{exc}")
        return 1

    entry = resolve_entry(folder.resolve(), None)
    details = [f"Done: {built}", f"Size: {built.stat().st_size // 1024} KiB"]
    if entry:
        details.append(f"Start script: {entry}")
    else:
        details.append("No start script found: the package only installs files.")
    details.append("")
    details.append("Install: double-click the file or run it in a terminal.")
    _zenity("--info", "--text=" + "\n".join(details), "--title=Installer created")
    print(built)
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mkbundle.py",
        description="Wrap a folder into a self-extracting .run installer.",
    )
    parser.add_argument("folder", nargs="?", help="folder to wrap (empty = folder picker)")
    parser.add_argument("-n", "--name", help="display name (default: folder name)")
    parser.add_argument("-v", "--version", default="1.0.0", help="version (default: 1.0.0)")
    parser.add_argument(
        "-e",
        "--entry",
        help="start script inside the folder (default: automatic; 'none' = files only)",
    )
    parser.add_argument("-s", "--slug", help="name for the command and menu entry")
    parser.add_argument("--icon", help="png/svg icon for the menu entry")
    parser.add_argument("-o", "--out", help="target file or folder")
    parser.add_argument("--category", default="Utility", help="menu category (default: Utility)")
    parser.add_argument(
        "--gui-app",
        action="store_true",
        help="the menu entry starts without a terminal window (GUI program)",
    )
    parser.add_argument("--no-desktop", action="store_true", help="do not add a menu entry")
    parser.add_argument("--force", action="store_true", help="overwrite an existing .run")
    parser.add_argument("--no-gui", action="store_true", help="never open the folder picker")
    args = parser.parse_args(argv)

    if args.folder is None:
        if args.no_gui or not sys.stdin.isatty():
            parser.print_usage(sys.stderr)
            print("error: pass a folder or start in a terminal for the folder picker", file=sys.stderr)
            return 2
        return gui_build()

    try:
        built = build(
            args.folder,
            out=args.out,
            name=args.name,
            version=args.version,
            entry=args.entry,
            slug=args.slug,
            icon=args.icon,
            category=args.category,
            gui_app=args.gui_app,
            desktop=not args.no_desktop,
            force=args.force,
        )
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    size_kib = built.stat().st_size / 1024
    print(f"installer:         {built} ({size_kib:.1f} KiB)")
    entry_rel = resolve_entry(Path(args.folder).resolve(), args.entry)
    print(f"start script:      {entry_rel or '(none)'}")
    print(f"install:           {built} --prefix ~/.local")
    print(f"remove:            {built} --uninstall")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
