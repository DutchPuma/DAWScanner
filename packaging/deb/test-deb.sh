#!/bin/sh
# Installeert het gebouwde .deb in deze amd64-container, controleert dat de app
# draait, en purgeert hem daarna weer. Elke controle die faalt stopt het script.
set -eu

export DEBIAN_FRONTEND=noninteractive

ok()  { printf '   ok   %s\n' "$*"; }
die() { printf '   FAIL %s\n' "$*" >&2; exit 1; }
say() { printf '\n== %s\n' "$*"; }

BOX=$(cd "$(dirname "$0")" && pwd)
DEB=$(ls "$BOX"/*.deb 2>/dev/null | head -1) || true
[ -n "${DEB:-}" ] || die "geen .deb gevonden in $BOX"

say "architectuur van de container"
[ "$(uname -m)" = x86_64 ] || die "container is $(uname -m), niet x86_64"
[ "$(dpkg --print-architecture)" = amd64 ] || die "dpkg-architectuur is $(dpkg --print-architecture)"
ok "linux/amd64"

say "control"
dpkg-deb -f "$DEB" Package Architecture Version Depends
[ "$(dpkg-deb -f "$DEB" Architecture)" = amd64 ] || die "pakket is geen amd64"
[ "$(dpkg-deb -f "$DEB" Package)" = scanur ] || die "pakketnaam is niet scanur"
ok "control klopt"

say "installeren met apt"
apt-get update -qq
# De GTK-stack uit Recommends installeren we er bewust bij: dat controleert
# meteen dat die pakketnamen bestaan en dat het venster er echt op draait.
# De terugval zonder GTK wordt verderop met een geblokkeerde gi getest.
apt-get install -y --no-install-recommends "$DEB" python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 >/dev/null
dpkg -s scanur | grep -q 'Status: install ok installed' || die "niet geconfigureerd"
ok "apt install"

say "bestanden"
for path in /usr/bin/scanur \
            /usr/lib/scanur/server.py \
            /usr/lib/scanur/indexer.py \
            /usr/lib/scanur/web/index.html \
            /usr/lib/scanur/engine/plugins.py \
            /lib/systemd/system/scanur.service \
            /usr/share/applications/scanur.desktop \
            /usr/share/pixmaps/scanur.png \
            /usr/share/scanur/doc/README.md \
            /usr/share/doc/scanur/copyright; do
    [ -e "$path" ] || die "mist: $path"
done
[ -x /usr/bin/scanur ] || die "/usr/bin/scanur is niet uitvoerbaar"
grep -q '^Exec=/usr/bin/scanur --window$' /usr/share/applications/scanur.desktop \
    || die "de menu-ingang start niet met --window"
grep -q '^StartupWMClass=scanur$' /usr/share/applications/scanur.desktop \
    || die "StartupWMClass ontbreekt in de menu-ingang"
ok "menu-ingang opent --window met WM_CLASS scanur"
for junk in /usr/lib/scanur/index.db /usr/lib/scanur/__pycache__ \
            /usr/lib/scanur/tests /usr/lib/scanur/packaging; do
    if [ -e "$junk" ]; then die "ontwikkelrommel in het pakket: $junk"; fi
done
ok "alle bestanden op hun plek, geen ontwikkelrommel"

say "systemd-unit"
if command -v systemd-analyze >/dev/null 2>&1; then
    systemd-analyze verify /lib/systemd/system/scanur.service || die "unit is niet geldig"
    ok "systemd-analyze verify"
else
    die "systemd-analyze ontbreekt in de container"
fi
if command -v systemctl >/dev/null 2>&1; then
    systemctl enable scanur.service >/dev/null 2>&1 || true
    [ -L /etc/systemd/system/multi-user.target.wants/scanur.service ] \
        || die "systemctl enable maakt geen enable-symlink"
    ok "enable-symlink gezet"
fi
grep -q '^ExecStart=/usr/bin/scanur ' /lib/systemd/system/scanur.service || die "ExecStart wijkt af"
ok "ExecStart gebruikt /usr/bin/scanur"

say "gebruiker en datamap"
getent passwd scanur >/dev/null || die "systeemgebruiker scanur ontbreekt"
[ -d /var/lib/scanur ] || die "/var/lib/scanur ontbreekt"
ok "scanur-gebruiker en /var/lib/scanur"

say "service starten zoals systemd dat doet"
install -d -o scanur -g scanur -m 0750 /var/lib/scanur
su -s /bin/sh scanur -c '/usr/bin/scanur --no-open --no-window --host 127.0.0.1 --port 8765 --db /var/lib/scanur/index.db' \
    >/tmp/scanur.log 2>&1 &
pid=$!

i=0
while [ "$i" -lt 60 ]; do
    if python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8765/", timeout=2).read(2048)' 2>/dev/null; then
        break
    fi
    kill -0 "$pid" 2>/dev/null || { cat /tmp/scanur.log; die "de app stopte meteen"; }
    i=$((i + 1))
    sleep 1
done
[ "$i" -lt 60 ] || { cat /tmp/scanur.log; die "de app antwoordt niet op 127.0.0.1:8765"; }
ok "UI antwoordt op http://127.0.0.1:8765/"

python3 - <<'PY' || exit 1
import json
import urllib.request

with urllib.request.urlopen("http://127.0.0.1:8765/api/projects", timeout=10) as response:
    assert response.status == 200, response.status
    json.load(response)
print("   ok   /api/projects geeft JSON")
PY
[ -f /var/lib/scanur/index.db ] || die "de index is niet aangemaakt"
ok "index.db aangemaakt in /var/lib/scanur"

say "venster (Gtk 3 + WebKit2 4.1)"
apt-get install -y --no-install-recommends xvfb xauth >/dev/null
cat > /tmp/window-check.py <<'PY'
import os
import sys

# Onder emulatie zonder GPU valt WebKit anders om op EGL; tekenen op de CPU is
# hier precies genoeg om te bewijzen dat het venster de pagina laadt.
os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
sys.path.insert(0, "/usr/lib/scanur")
import window  # noqa: E402

parts = window._gtk()
assert parts is not None, window.problem()
assert window.problem() is None, window.problem()
gtk_window, view = window._gtk_window("http://127.0.0.1:8765/", "Scanur", parts)
loaded = {"done": False}


def on_load(view, event):
    print(f"   load event: {event.value_nick if hasattr(event, 'value_nick') else event}",
          flush=True)
    if event == parts[1].LoadEvent.FINISHED:
        loaded["done"] = True
        gtk_window.destroy()
    return False


def stop():
    gtk_window.destroy()
    return False


view.connect("load-changed", on_load)
parts[2].timeout_add_seconds(90, stop)
gtk_window.show_all()
view.load_uri("http://127.0.0.1:8765/")
parts[0].main()
assert loaded["done"], "de pagina laadde niet in het venster"
print("   ok   het venster laadt de pagina")
PY
if PYTHONDONTWRITEBYTECODE=1 xvfb-run -a python3 /tmp/window-check.py; then
    ok "GTK-venster op een virtueel scherm"
else
    die "het venster werkt niet op een virtueel scherm"
fi

# De service draait al op 8765: het venster hoort dat adres te tonen en geen
# tweede server te beginnen.
PYTHONDONTWRITEBYTECODE=1 xvfb-run -a timeout 12 /usr/bin/scanur --window --no-open \
    >/tmp/window-cli.log 2>&1 || true
grep -q 'Scanner already runs on http://127.0.0.1:8765/' /tmp/window-cli.log \
    || { cat /tmp/window-cli.log; die "het venster pakt de draaiende service niet"
}
if grep -q 'No app window' /tmp/window-cli.log; then
    cat /tmp/window-cli.log
    die "het venster viel terug terwijl het had moeten openen"
fi
ok "venster toont het adres van de draaiende service"

say "zonder GTK: duidelijke reden en terugval op de browser"
mkdir -p /tmp/nogi
printf 'raise ImportError("gi is geblokkeerd voor deze test")\n' > /tmp/nogi/gi.py
PYTHONPATH=/tmp/nogi PYTHONDONTWRITEBYTECODE=1 timeout 20 /usr/bin/scanur --window --no-open --port 8799 \
    --db /tmp/fallback.db >/tmp/fallback.log 2>&1 || true
grep -q 'Falling back to the browser' /tmp/fallback.log \
    || { cat /tmp/fallback.log; die "geen terugval op de browser zonder GTK"
}
grep -q 'python3-gi' /tmp/fallback.log \
    || { cat /tmp/fallback.log; die "de reden noemt python3-gi niet"
}
ok "zonder GTK: reden in het log en de pagina in de browser"
pkill -f 'port 8799' 2>/dev/null || true

kill "$pid" 2>/dev/null || true
wait "$pid" 2>/dev/null || true
pkill -f '/usr/lib/scanur/server.py' 2>/dev/null || true
sleep 1

say "purge"
apt-get purge -y scanur >/dev/null
if dpkg -s scanur >/dev/null 2>&1; then die "pakket staat er nog"; fi

for path in /usr/bin/scanur \
            /usr/lib/scanur \
            /lib/systemd/system/scanur.service \
            /usr/share/applications/scanur.desktop \
            /usr/share/pixmaps/scanur.png \
            /usr/share/scanur \
            /usr/share/doc/scanur \
            /var/lib/scanur \
            /etc/systemd/system/multi-user.target.wants/scanur.service; do
    if [ -e "$path" ] || [ -L "$path" ]; then
        die "blijft achter: $path"
    fi
done
if getent passwd scanur >/dev/null 2>&1; then die "gebruiker scanur bestaat nog"; fi
if getent group scanur >/dev/null 2>&1; then die "groep scanur bestaat nog"; fi
ok "purge laat niets achter"

say "klaar: installeren, draaien en purgen werkt"
