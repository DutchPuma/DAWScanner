#!/bin/sh
# Bouwt dawscanner_<versie>_amd64.deb. Draait alleen binnen de amd64-container uit
# Dockerfile (zie build.sh) — nooit native op de Mac, want dan zou het pakket
# arm64 zijn terwijl er amd64 in control staat.
#
# De repo staat read-only op /src; er wordt niets in geschreven. De staging-tree
# staat in /tmp, het resultaat in /out, waar build.sh het met `docker cp` uit
# haalt (zo blijven er op de host geen root-bestanden achter).
set -eu

VERSION=${1:-1.4.3}
SRC=${SRC:-/src}
OUT=${OUT:-/out}
NAME=dawscanner

PKG=/tmp/stage/pkgroot
APP="$PKG/usr/lib/$NAME"
DEB="$OUT/${NAME}_${VERSION}_amd64.deb"

say() { printf '\n== %s\n' "$*"; }

# --- staging-tree -----------------------------------------------------------
rm -rf /tmp/stage
mkdir -p "$PKG/DEBIAN" \
         "$PKG/usr/bin" \
         "$APP" \
         "$PKG/lib/systemd/system" \
         "$PKG/usr/share/applications" \
         "$PKG/usr/share/pixmaps" \
         "$PKG/usr/share/doc/$NAME" \
         "$PKG/usr/share/$NAME/doc" \
         "$OUT"

say "programma naar usr/lib/$NAME"
# Alle runtime-modules uit de hoofdmap. mkapp.py (macOS/Windows-pakket) en
# mkbundle.py (het .run-bestand) zijn bouwgereedschap en gaan niet mee; net
# zomin als tests/, knowledge-graph/, web-pipeline of een index.
for f in "$SRC"/*.py; do
    case "$(basename "$f")" in
        mkapp.py|mkbundle.py) continue ;;
    esac
    cp "$f" "$APP/"
done
cp -R "$SRC/web" "$APP/web"
# engine/ is pure Python en leest alleen plugin-bestanden; de zware
# rendermodules (numpy, pyflp, pedalboard, soundfile) zitten niet in het pakket.
# Zonder die modules zegt de app zelf wat er ontbreekt (render_jobs.engine_problem).
cp -R "$SRC/engine" "$APP/engine"
find "$APP" -name '__pycache__' -type d -prune -exec rm -rf {} +
find "$APP" -name '*.pyc' -delete

# De modes uit de repo overnemen we niet: een bestand dat daar 0600 is, is voor
# de gebruiker van de service (dawscanner) onleesbaar. Programma's zijn 0644,
# mappen 0755 — wat er in /usr hoort.
find "$APP" -type d -exec chmod 0755 {} +
find "$APP" -type f -exec chmod 0644 {} +

# Niets uit de ontwikkelomgeving mag mee: geen database, geen bytecode, geen
# logs, geen bronbeheer.
for junk in index.db '.git' tests knowledge-graph packaging dist build; do
    if [ -e "$APP/$junk" ]; then
        echo "onverwacht in het pakket: $junk" >&2
        exit 1
    fi
done

if command -v python3 >/dev/null 2>&1; then
    say "syntaxiscontrole"
    python3 - "$APP" <<'PY'
import ast
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
files = sorted(root.rglob("*.py"))
for path in files:
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
print(f"   {len(files)} modules, syntaxis ok")
PY
fi

# --- startscript, unit, menu-item, documentatie -----------------------------
say "startscript, service en documentatie"
install -m 0755 "$SRC/packaging/deb/dawscanner"         "$PKG/usr/bin/$NAME"
install -m 0644 "$SRC/packaging/deb/dawscanner.service" "$PKG/lib/systemd/system/$NAME.service"
install -m 0644 "$SRC/packaging/deb/dawscanner.desktop" "$PKG/usr/share/applications/$NAME.desktop"
install -m 0644 "$SRC/packaging/icon-1024.png"      "$PKG/usr/share/pixmaps/$NAME.png"
# De README staat onder /usr/share/$NAME/doc en niet onder /usr/share/doc:
# Ubuntu (en dus Mint) sluit met dpkg.cfg.d/excludes alles in /usr/share/doc
# buiten, behalve copyright en changelog. Een README daar wordt dus nooit
# geinstalleerd en de Documentation=-regel van de unit zou dode verwijzen.
install -m 0644 "$SRC/README.md"                    "$PKG/usr/share/$NAME/doc/README.md"
install -m 0644 "$SRC/packaging/deb/copyright"      "$PKG/usr/share/doc/$NAME/copyright"

install -m 0755 "$SRC/packaging/deb/debian/postinst" "$PKG/DEBIAN/postinst"
install -m 0755 "$SRC/packaging/deb/debian/prerm"    "$PKG/DEBIAN/prerm"
install -m 0755 "$SRC/packaging/deb/debian/postrm"   "$PKG/DEBIAN/postrm"

# --- control ----------------------------------------------------------------
say "control"
SIZE=$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)
sed -e "s/@@VERSION@@/$VERSION/" -e "s/@@SIZE@@/$SIZE/" \
    "$SRC/packaging/deb/debian/control" > "$PKG/DEBIAN/control"
cat "$PKG/DEBIAN/control"

# De staging-tree hoort van root te zijn; --root-owner-group zet dat recht,
# ook als dit script als een andere gebruiker draait.
chmod 0755 "$PKG/DEBIAN" "$PKG/usr/bin" "$APP"

# --- pakket -----------------------------------------------------------------
say "dpkg-deb --build --root-owner-group"
rm -f "$DEB"
dpkg-deb --build --root-owner-group "$PKG" "$DEB" >/dev/null
dpkg-deb --info "$DEB"
ARCH=$(dpkg-deb -f "$DEB" Architecture)
[ "$ARCH" = amd64 ] || { echo "verkeerde architectuur: $ARCH" >&2; exit 1; }
printf '\n%s\n' "$DEB"
dpkg-deb --contents "$DEB" | wc -l | xargs printf '   %s bestanden in het pakket\n'
