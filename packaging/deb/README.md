# Het .deb voor Debian/Ubuntu (amd64)

Doelplatform: Linux Mint 22.3 (Ubuntu 24.04), x86_64.

Deze Mac is arm64, dus het pakket wordt nooit hier gebouwd: `build.sh` start een
`ubuntu:24.04`-container met `--platform linux/amd64`. De repo wordt alleen
read-only gemount; het .deb komt met `docker cp` in `build/deb/` terecht (die map
staat in `.gitignore`, dus er blijft geen buildrommel in de repo achter).

```bash
./packaging/deb/build.sh                 # bouwen + testen in de container
SKIP_TEST=1 ./packaging/deb/build.sh     # alleen het pakket
VERSION=1.4.0 ./packaging/deb/build.sh   # andere versie
```

Op deze Mac moet Docker draaien (`colima start`) en amd64-emulatie werken; zonder
buildx-plugin bouwt `build.sh` de image op met `docker run` + `docker commit`.

## Wat er in het pakket zit

| Pad | Wat |
| --- | --- |
| `usr/bin/dawscanner` | startscript: `python3 /usr/lib/dawscanner/server.py "$@"` |
| `usr/lib/dawscanner/` | de app: alle runtime-modules, `web/` en `engine/` |
| `lib/systemd/system/dawscanner.service` | de service |
| `usr/share/applications/dawscanner.desktop` | menu-item |
| `usr/share/pixmaps/dawscanner.png` | pictogram |
| `usr/share/dawscanner/doc/README.md` | de gebruikershandleiding |
| `usr/share/doc/dawscanner/copyright` | verplicht copyright-bestand |
| `DEBIAN/{control,postinst,prerm,postrm}` | pakketgegevens en scripts |

De README staat bewust onder `/usr/share/dawscanner/doc` en niet onder
`/usr/share/doc/dawscanner/`: Ubuntu en Mint sluiten met `dpkg.cfg.d/excludes`
alles in `/usr/share/doc` buiten behalve `copyright` en `changelog`, dus een
README daar zou bij installatie stilletjes verdwijnen.

`mkapp.py` en `mkbundle.py` zijn bouwgereedschap (macOS/Windows en het
`.run`-bestand) en gaan niet mee, net zomin als `tests/`, `knowledge-graph/`,
`packaging/`, `dist/`, `build/` en de index van de ontwikkelaar.

## Service

De app is een lokale web-app: één proces dat `127.0.0.1:8765` serveert. Het
pakket draait dat als systeemservice, met een eigen gebruiker zodat de index en
het scanproces niet als root lopen:

- gebruiker `dawscanner`, datamap `/var/lib/dawscanner` (index: `index.db`)
- `ExecStart=/usr/bin/dawscanner --no-open --no-window --host 127.0.0.1 --port 8765 --db /var/lib/dawscanner/index.db`
- `StateDirectory=dawscanner`, `ProtectSystem=full`, `ProtectHome=read-only`:
  de app leest je projecten en schrijft alleen in zijn eigen map

`postinst` zet de gebruiker op, doet `systemctl daemon-reload` en
`systemctl enable --now dawscanner.service`; `prerm` stopt en disablent hem bij
verwijderen of opwaarderen. De UI staat daarna op <http://127.0.0.1:8765/>.

Omdat de service als `dawscanner` draait, leest hij shares en mappen die voor andere
gebruikers leesbaar zijn (`/mnt`, `/media`, gemounte SMB/NFS). Een projectmap in
een persoonlijke home met mode `0700` is voor die gebruiker niet leesbaar; start
de app dan als jezelf met `dawscanner --window --port 8766 --db ~/.local/share/dawscanner/index.db`
(eigen index, eigen poort). Zet de exportmap en de prullenbak in de app op een
pad onder `/var/lib/dawscanner` als je de service gebruikt: daarbuiten is het
bestandssysteem voor de service alleen-lezen.

## Het venster

Het menu-item start `dawscanner --window`: dezelfde pagina, maar in een eigen venster
van 1280×860 (minimaal 900×600) met het DAWScanner-icoon en de WM_CLASS `dawscanner`
(die `StartupWMClass` in het `.desktop`-bestand). Dat venster opent altijd in de
sessie van de gebruiker; de service start het nooit, want die draait zonder
scherm en met `--no-open --no-window`.

Draait de service al op `127.0.0.1:8765`, dan toont het venster dat adres in
plaats van een tweede server te beginnen of te weigeren — ook als het om een
andere index gaat. Het venster kijkt dus naar de index van de service
(`/var/lib/dawscanner`). Wil je je eigen index uit je home, start dan met een eigen
poort en database (zie hierboven).

Het venster gebruikt Gtk 3 en WebKitGTK via PyGObject, met een eigen
WebKit-opslagmap (`~/.local/share/dawscanner/webkit`), zodat thema, taal en
localStorage na een herstart blijven staan.

## Wat `apt` doet

| Commando | Gevolg |
| --- | --- |
| `apt install ./dawscanner_<versie>_amd64.deb` | gebruiker + datamap, service enabled en gestart |
| `apt remove dawscanner` | service gestopt en gedisabled, bestanden weg, **index blijft** in `/var/lib/dawscanner` |
| `apt purge dawscanner` | ook `/var/lib/dawscanner` (je index, labels en favorieten), de gebruiker en de enable-symlink weg |

Purge gooit dus je index weg; maak eerst een back-up via **Instellingen →
Onderhoud → Nu een kopie** als je die wilt houden.

## Testen

`build.sh` draait na het bouwen `test-deb.sh` in een verse container: het
controleert dat de container echt amd64 is, installeert het pakket met `apt`,
kijkt of `systemd-analyze verify` de unit goedkeurt en of `systemctl enable` de
symlink zet, start de app zoals de unit dat doet, wacht tot
`http://127.0.0.1:8765/` en `/api/projects` antwoorden, en purgeert daarna —
met een harde controle dat er niets achterblijft (bestanden, gebruiker, groep,
datamap, enable-symlink).

Voor het venster installeert de test de GTK-stack uit `Recommends` en draait hij
`window._gtk_window()` op een Xvfb-scherm, met een echte laadcontrole van
WebKit; daarna start hij `dawscanner --window` naast de draaiende service om te
controleren dat het venster dat adres toont in plaats van een tweede server te
beginnen. Ten slotte blokkeert hij `gi` via `PYTHONPATH`: dan moet de app de
reden in het log zetten en terugvallen op de browser.

De container heeft geen draaiende systemd als PID 1; `postinst` slaat
`daemon-reload` en `enable --now` daarom over en zet alleen de enable-symlink.
Op een echte Mint/Ubuntu-installatie draait systemd wel en start de service
meteen.

## Runtime-afhankelijkheden

`Depends: python3 (>= 3.10)` — verder niets: de app gebruikt alleen de
standaardbibliotheek (`http.server`, `sqlite3`, `zipfile`, `plistlib`, …).

`Recommends: python3-gi, gir1.2-gtk-3.0, gir1.2-webkit2-4.1,
libwebkit2gtk-4.1-0, zenity | kdialog, xdg-utils`. De scheiding is bewust:

- **zonder de GTK-stack** start de app gewoon en opent de pagina in de browser;
  `window.problem()` zegt dan welk pakket er mist, en dat staat in het log;
- **met de GTK-stack** opent het menu-item een eigen venster;
- **zonder `zenity`/`xdg-utils`** typ je een pad in plaats van het te kiezen en
  open je de URL zelf.

De rendermodules van `engine/` (numpy, pyflp, pedalboard, soundfile) zitten
bewust niet in het pakket: ze zijn geen voorwaarde om de app te draaien en
`pip install` in de systeem-Python is op Ubuntu 24.04 geblokkeerd (PEP 668). De
app meldt zelf welke modules ontbreken; al het andere werkt.
