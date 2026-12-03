# Knowledge graph — DAWScanner

> Automatisch gegenereerd uit de code op **2026-12-03 16:37:50** door `knowledge-graph/scan_graph.py`.
> Verversen: `python3 knowledge-graph/scan_graph.py` of de **Refresh**-knop in de viewer.
> Handgeschreven en dus bewaard bij een refresh: `knowledge-graph/decisions.json` en `knowledge-graph/architecture.json`.

Dit bestand is de leesbare kant van `graph.json`. Gebruik het als kaart voordat je code aanraakt: het zegt welke module waarvoor bestaat, wie op wie leunt, welke HTTP-route waar landt, wie welke tabel schrijft en waarom het zo gebouwd is.

## Hoe je dit gebruikt (voor een agent)

Node-id's zijn stabiel en uniek: `module:indexer.py`, `endpoint:GET /api/projects`, `table:projects`, `test:tests/test_indexer.py`, `decision:D03`, `subsystem:index`. Noem ze letterlijk in een bericht of commit, dan bedoelen twee agents hetzelfde ding.

1. **Zoek je ingang.** Kies de module in de kaart hieronder; elk kopje heeft dezelfde velden, dus je kunt ze vergelijken.
2. **Volg de pijlen.** `Importeert` = leunt op, `Wordt gebruikt door` = raakt jouw wijziging. Een wijziging in een bladmodule is lokaal; in `indexer.py` of `server.py` raakt hij bijna alles.
3. **Lees de beslissingen** onderaan voordat je iets 'opschoont' dat expres zo is (geen framework, geen dependencies, zelfde-origin-controle, scan buiten het serverproces).
4. **Check de invarianten** die bij die beslissing staan; die zijn de contracten tussen modules.
5. **Ververs na je wijziging** met de knop of het commando, zodat de volgende agent dezelfde kaart ziet.

### Machinesgewijs

```bash
jq -r '.nodes[] | select(.kind=="module") | .id' knowledge-graph/graph.json
jq -r '.edges[] | select(.kind=="serves") | .source + " -> " + .target' knowledge-graph/graph.json
jq -r '.edges[] | select(.kind=="writes") | .source + " -> " + .target' knowledge-graph/graph.json
```

Elke rand heeft `source`, `target` en `kind`; `imports`/`calls`/`serves` hebben een `calls`-lijst met de functieparen, SQL-randen een `weight` (aantal treffers).

## Kerncijfers

| | |
|---|---|
| Python-modules | 111 (47,398 regels) |
| HTTP-endpoints | 178 |
| SQLite-tabellen | 36 |
| Testbestanden | 53 met 785 testfuncties |
| Nodes / randen | 492 / 1819 |

Verdeling per node-soort: `decision` 36, `doc` 2, `endpoint` 178, `external` 51, `frontend` 8, `module` 111, `process` 5, `subsystem` 12, `table` 36, `test` 53.

## Lagen en subsystemen

| Subsystem | Modules | Wat het doet |
|---|---|---|
| `server` — HTTP-server en API | 2 | De enige ingang van buiten: een ThreadingHTTPServer die /api/... als JSON afhandelt, web/ als statische bestanden serveert en audio met Range-support streamt. |
| `ui` — Web-UI | 8 | Eén pagina zonder buildstap: index.html, style.css, app.js, themes.js, guide.js en de vertaling nl.js. Praat uitsluitend via HTTP JSON met de server en mixt samples zelf met Web Audio. |
| `index` — Index en database | 2 | Het SQLite-bestand is de bron van waarheid: schema, migraties, de scanner, alle queries, labels, lijsten, contacten en back-ups. Zowel de server als het scanproces praten hierlangs, nooit met elkaar. |
| `parse` — FLP- en Logic-parsers | 4 | Lezen projectbestanden zonder FL Studio of Logic: het binaire FLP-formaat en de plists/bundel van Logic. Geven metadata en (voor de speler) noten, kanalen en arrangement. Geen schrijfacties, onbekende data wordt overgeslagen. |
| `player` — Projectspeler | 1 | Zet een geparseerd project om in iets wat de browser kan afspelen: ticks naar seconden, kanalen aan samples koppelen, mixerstanden doorgeven. Levert alleen data; het mixen gebeurt in de browser. |
| `jobs` — Achtergrondprocessen | 2 | Lang werk buiten het HTTP-verzoek: de scanner in een eigen proces met een statusbestand, en de renderwachtrij die per render een eigen proces start. De server start en volgt, doet zelf niets zwaars. |
| `delivery` — Verzenden en ontvangen | 2 | Een project klaarzetten als één zip (project, render, samples), een ontvangen zip veilig uitpakken, en op één pagina tonen wat je ontving en welke zips je zelf maakte. Leest alleen; niets wordt verplaatst of overschreven. |
| `cleanup` — Opruimen (modus X) | 1 | Ongebruikte audio vinden door alle arrangementen van alle geïndexeerde FLP's te lezen, en die naar een prullenbak met manifest verplaatsen. Terugzetten kan altijd; definitief verwijderen is een aparte stap. |
| `engine` — Render-engine | 19 | Offline mixen van een FLP of Logic-project naar wav, met mixer, effecten en VST3. Optioneel: heeft numpy, pyflp, pedalboard en soundfile nodig en wordt alleen in het renderproces geïmporteerd. |
| `packaging` — Verpakken en starten | 3 | Dezelfde bron als losse map, als zelfuitpakkend .run-bestand of als .app/.exe. resources.py bepaalt waar de app zijn bestanden vindt; in een pakket start het programma zichzelf opnieuw met --worker of --render. |
| `platform` — Platform en toegang | 4 | Wat per besturingssysteem verschilt: het eigen venster (pywebview, WebView2 op Windows), schijfrechten en systeemmappen, en de mapbrowser met netwerkshares. |
| `docs` — Documentatie | 2 | README.md is de gebruikershandleiding én de architectuutekst; ROADMAP.md houdt bij wat er nog moet. Beide zijn handgeschreven: de knowledge graph vult ze aan, niet vervangt ze. |
| `tests` — Tests | 56 | Unittests die hun eigen FLP's bouwen (tests/flp_builder.py) en echte servers op een tijdelijke poort starten, zodat er geen projectbestanden of netwerk nodig zijn. |
| `music` — Muziekalbums | 0 | Een album is een geordende lijst audiobestanden (mp3, wav, aiff, flac…) in de index, met titel, artiest en bericht. |

De richting van de afhankelijkheden is bewust één kant op: `web/` praat alleen met `server.py` via HTTP, `server.py` praat met de domeinmodules, en de domeinmodules praten met de database of met een los proces. Geen enkele domeinmodule importeert `server.py`.

## Runtime: welke processen praten met elkaar

### De app (server + venster) — `app`

Het enige proces dat de gebruiker start. Serveert de UI op 127.0.0.1:8765 en opent een browser of een eigen venster. Start zo nodig het scan- en renderproces, maar doet zelf geen lang werk.

```bash
python3 server.py --open          # of ./run.sh, of de verpakte app
```

Modules: `server.py`, `resources.py`, `window.py`, `webview2.py`

In een pakket start hetzelfde uitvoerbare bestand zichzelf opnieuw met `--worker` (scan) of `--render` (engine); de losse scripts bestaan daar niet meer.

### Scanproces — `scan-worker`

Loopt los van de server, in een eigen sessie. Schrijft voortgang naar `<index.db>.scan.json` en resultaten rechtstreeks in de SQLite-index; de server leest alleen dat statusbestand. Daarom overleeft een scan het sluiten van de browser.

```bash
python3 scan_manager.py --worker --db <index.db> [--sizes|--audio|--compact|--queries]
```

Modules: `scan_manager.py`, `indexer.py`

Stoppen gaat beleefd: het huidige bestand of de huidige map wordt afgerond. Reageert het proces niet, dan wordt het na een paar seconden beëindigd en blijft de index intact.

### Renderproces — `render-worker`

Eén FLP of Logic-project naar één wav. Draait in een eigen proces zodat een crashende VST alleen dat proces meeneemt. De wachtrij start er één tegelijk.

```bash
python3 -m engine.cli --flp <project.flp> --out <render.wav> --samples <samples.json>
```

Modules: `render_jobs.py`, `engine/cli.py`, `engine/importer.py`, `engine/render.py`, `engine/export.py`

Het resultaat komt in `<indexmap>/renders` en wordt aan het project gekoppeld, tenzij je zelf al een render had gekoppeld.

### De UI in de browser — `browser-ui`

Draait in de browser of in het eigen venster en is de enige plek waar audio klinkt: samples komen met Range-support uit de server en worden met Web Audio gemixed.

```bash
http://127.0.0.1:8765/
```

Modules: `web/index.html`, `web/app.js`, `web/themes.js`, `web/style.css`

Geen buildstap: index.html laadt themes.js, nl.js, i18n.js en app.js direct.

### De testsuite — `tests`

Start servers op poort 0 en bouwt synthetische FLP-bestanden, dus zonder echte projecten of netwerk.

```bash
python3 -m unittest discover -s tests
```

Modules: `tests/test_server.py`, `tests/test_indexer.py`, `tests/flp_builder.py`

Met FLP_TEST_DIR wijst een extra test de parsers aan echte .flp-bestanden.

## Stromen (wie roept wie)

### Een scan starten en volgen

De UI vraagt om een scan, de server start een proces en leest daarna alleen een statusbestand. De index wordt door het scanproces gevuld.

1. `web/app.js` roept `POST /api/scan`.
2. `Handler.do_POST` → `App.scanner.start()` (`scan_manager.ScanManager`).
3. `scan_manager` start `scan_manager.py --worker --db <index.db>` als los proces met een eigen sessie.
4. Het worker-proces leest mappen, parseert per nieuw of gewijzigd bestand via `flp_parse.parse_flp` of `logic_parse.read_logic_project`, en schrijft naar de SQLite-index via `indexer`.
5. Voortgang gaat naar `<index.db>.scan.json`; de server leest dat bestand en geeft het door via `GET /api/state`.
6. `web/app.js` pollt `/api/state` en werkt de lijst en de scanbalk bij; nieuwe treffers staan er al in vóór hun metadata gelezen is.

### Een project beluisteren in de browser

De server levert noten en clips als data, de browser mixt. Samples worden per stuk opgevraagd met Range-support.

1. `web/app.js` roept `GET /api/projects/<id>/player`.
2. `App.player_payload` → `player.build_payload` (met cache op pad+grootte+mtime).
3. `player` gebruikt `flp_parse.parse_flp_song` voor noten, kanalen en arrangement, en `indexer` voor de samples.
4. De browser vraagt elk sample op via `GET /api/projects/<id>/sample/<channel>`; de server streamt het met Range-support (en haalt bij sommige packs de Ogg-wrapper eraf).
5. `web/app.js` mixt met Web Audio en schedule't met een kleine lookahead; niets van dit alles raakt een plugin aan.

### Een render maken met de engine

De UI vraagt een render aan, de wachtrij start een eigen proces, en het resultaat wordt als render gekoppeld.

1. `web/app.js` roept `POST /api/projects/<id>/render-audio`.
2. `Handler.do_POST` → `App.render_project` → `render_jobs.RenderQueue.add` (202 = in de wachtrij).
3. De wachtrij schrijft de samples naar een tijdelijk JSON-bestand en start `python -m engine.cli` (of de verpakte app met `--render`).
4. `engine/cli` → `importer.load_song` (pyflp) → `render.Renderer` (numpy/pedalboard) → `export.write_plan` schrijft de wav.
5. De wachtrij ziet het proces eindigen, koppelt de wav aan het project (`indexer.set_render_link`) en de UI ziet het resultaat via `GET /api/renders`.

### Een project versturen en ontvangen

Eén zip met project, render en samples; de ontvanger pakt hem uit in de ontvangstmap.

1. `POST /api/projects/<id>/export` → `App.export_project` → `delivery.build`.
2. `delivery.plan` bepaalt wat meegaat (project of Logic-bundel, render, gebruikte samples) en controleert of de zip in de exportmap past.
3. De zip komt in de exportmap; WeTransfer is alleen een link plus de mail op het klembord (`POST /api/wetransfer`).
4. De ontvanger laat `inbox.receive` de zip uitpakken: elke naam wordt gecontroleerd (geen absolute paden, geen `..`, geen symlinks) en er wordt nooit overschreven.

### Ongebruikte audio opruimen (modus X)

Alle arrangementen lezen, kandidaten vinden, en pas na een expliciete stap definitief verwijderen.

1. `POST /api/cleanup/scan` → `App.start_cleanup`; de analyse draait in een thread in het serverproces.
2. `cleanup.find_unused` leest per project de arrangementen (`flp_parse`) en vergeet niets wat elders gebruikt wordt.
3. Het resultaat gaat naar de tabellen `cleanup_items` en `meta`, zodat het een herstart overleeft.
4. `POST /api/cleanup/trash` → `cleanup.move_to_trash` verplaatst naar `<indexmap>/trash/<datum>/` met een `manifest.json`.
5. Terugzetten (`/api/cleanup/restore`) of definitief verwijderen (`/api/cleanup/purge`, `/api/cleanup/empty`) zijn aparte, expliciete stappen.

### Starten (bron, .run of .app/.exe)

Eén ingang die zich aanpast aan hoe de app is verpakt.

1. `run.sh` of het uitvoerbare bestand start `server.py`; `resources.py` bepaalt waar de webmap en de modules staan.
2. `server.main` kiest een poort (8765, anders de volgende vrije), hergebruikt een draaiend exemplaar als dat er is, en start `DAWScannerServer`.
3. De UI gaat open in een venster (`window.show`, pywebview/WebView2) of in de browser.
4. In een pakket start hetzelfde bestand zichzelf opnieuw met `--worker` of `--render`; daarom staan die opties vooraan in `server.py`.

### Een muziekalbum samenstellen, beluisteren en delen

Eigen bounces en ontvangen nummers in een tracklist, met een eigen speler en één zip per album.

1. `web/app.js` toont de pagina Music albums; `GET /api/music?album=<id>` geeft de albums, de gekozen album en de muziekkraam.
2. `POST /api/music/albums` maakt een album; `POST /api/music/albums/<id>/tracks` zet bestaande tracks erin en `.../pick` opent de native meerbestandskiezer en zet de gekozen bestanden erachter.
3. `indexer.music_add_track` bewaart pad, duur en formaat; `audio_meta.measure` leest alleen de kop. De volgorde staat in `music_album_tracks`.
4. De browser speelt `GET /api/music/tracks/<id>/audio` met Range-support en volgt de lijst; de compacte speler heeft een sleepbare balk.
5. `POST /api/music/albums/<id>/export` → `albums.build` schrijft één zip met audio en `dawscanner-album.json` in de exportmap.
6. `POST /api/music/import` → `albums.receive` pakt de zip veilig uit in `<inbox>/Albums` en zet hem met `indexer.create_music_album` in de index.

## Modulekaart

Per module: wat hij is, waar hij op leunt, wie hem gebruikt, welke endpoints erop landen en welke beslissing erachter zit.

### Opruimen (modus X)

#### `cleanup.py`

*Modus X: cleaning up unused audio. An audio-clip channel whose file is not placed on the timeline in any arrangement is a candidate.* — 686 regels

- **Importeert**: `audio_meta.py`, `flp_parse.py`, `indexer.py`
- **Wordt gebruikt door**: `maintenance.py`, `server.py`, `tests/test_cleanup.py`, `tests/test_maintenance.py`
- **Extern**: `json`, `os`, `re`, `secrets`, `shutil`, `time`
- **Functies** (29): `_sample_rows`, `_inside`, `_inside_any`, `_used_elsewhere`, `find_unused`, `_duration`, `_project_candidates`, `_meta_get`, `_meta_set`, `save_analysis`, `load_analysis`, `drop_items`, `... +17`
- **Klassen**: `CleanupError`
- **Leest**: `cleanup_items` ×4, `meta` ×2, `projects`, `sample_names`, `sample_paths` ×2, `samples` ×2
- **Schrijft**: `cleanup_items` ×4, `meta` ×2
- **Tests**: `tests/test_cleanup.py`, `tests/test_maintenance.py`
- **Beslissingen**: `D02`, `D06`, `D22`, `D29`

### Verzenden en ontvangen

#### `delivery.py`

*Een project klaarzetten om te versturen: één zip in de exportmap. De index weet al welke bestanden bij een project horen: het projectbestand zelf, de render ernaast en de samples die erin gebruikt worden.* — 497 regels

- **Importeert**: `audio_check.py`, `feedback.py`
- **Wordt gebruikt door**: `albums.py`, `inbox.py`, `peers.py`, `server.py`, `tests/test_delivery.py`, `tests/test_feedback.py`, `tests/test_inbox.py`, `tests/test_music.py`, `tests/test_peers.py`, `tests/test_server.py`, `tests/test_shared.py`
- **Extern**: `json`, `os`, `re`, `shutil`, `threading`, `time`, `zipfile`
- **Functies** (17): `clean_name`, `project_label`, `zip_name`, `_unique`, `plan`, `manifest`, `_zip_date`, `fmt_bytes`, `_scan_exports`, `export_target`, `exports_status`, `exports`, `... +5`
- **Tests**: `tests/test_delivery.py`, `tests/test_feedback.py`, `tests/test_inbox.py`, `tests/test_music.py`, `tests/test_peers.py`, `tests/test_server.py`, `tests/test_shared.py`
- **Beslissingen**: `D06`, `D14`, `D32`, `D35`, `D36`

#### `inbox.py`

*Een gedeeld project ontvangen: een DAWScanner-zip uitpakken in de ontvangstmap. Het pakket komt van iemand anders, dus elke naam in de zip wordt gecontroleerd voordat er iets op schijf komt: geen absolute paden, geen ``..``, geen symlinks, en een plafond op…* — 166 regels

- **Importeert**: `delivery.py`
- **Wordt gebruikt door**: `server.py`, `tests/test_inbox.py`
- **Extern**: `json`, `os`, `shutil`, `stat`, `zipfile`
- **Functies** (7): `default_inbox`, `_safe_name`, `_read_manifest`, `_unique_folder`, `find_project`, `receive`, `shared_info`
- **Klassen**: `ReceiveError`
- **Tests**: `tests/test_inbox.py`
- **Beslissingen**: `D06`, `D14`

### Render-engine

#### `engine/__init__.py`

*Render-engine van DAWScanner: speelt een FLP offline af met mixer, effecten en VST3. Overgenomen uit het losse project flp_player (zonder de PySide-interface). De engine heeft numpy, pyflp, pedalboard en soundfile nodig; DAWScanner zelf niet.* — 10 regels

- **Wordt gebruikt door**: `render_audit.py`, `server.py`, `tests/test_engine_guard.py`, `tests/test_engine_latency.py`, `tests/test_engine_plugins.py`, `tests/test_factory_samples.py`, `tests/test_fl_native.py`, `tests/test_importer.py`, `tests/test_keys.py`, `tests/test_plugins.py`, `tests/test_routing.py`
- **Tests**: `tests/test_engine_guard.py`, `tests/test_engine_latency.py`, `tests/test_engine_plugins.py`, `tests/test_factory_samples.py`, `tests/test_fl_native.py`, `tests/test_importer.py`, `tests/test_keys.py`, `tests/test_plugins.py`, `tests/test_routing.py`
- **Beslissingen**: `D09`

#### `engine/cli.py`

*Renderproces: één FLP of Logic-project naar één wav. DAWScanner start dit als los proces (zie ``render_jobs.py``), zodat een plugin die crasht of blijft hangen alleen dit proces meeneemt.* — 418 regels

- **Importeert**: `engine/importer.py`, `engine/keys.py`, `engine/logic_render.py`, `engine/plugins.py`, `engine/render.py`, `track_render.py`
- **Wordt gebruikt door**: `tests/test_daw_render.py`
- **Extern**: `argparse`, `json`, `math`, `numpy`, `os`, `re`, `soundfile`, `sys`, `time`, `traceback`
- **Functies** (10): `emit`, `apply_sample_map`, `without_plugins`, `raw_mix`, `_write_wav`, `render`, `stem_name`, `write_tracks`, `write_stems`, `main`
- **Tests**: `tests/test_cli.py`, `tests/test_daw_render.py`
- **Beslissingen**: `D08`, `D23`, `D24`

#### `engine/effects.py`

*Effectketens bouwen: native FL-effects benaderen, VST3's en Audio Units echt laden.* — 293 regels

- **Importeert**: `engine/fl_native.py`, `engine/model.py`, `engine/plugins.py`, `engine/vst.py`
- **Wordt gebruikt door**: `engine/logic_render.py`, `engine/render.py`, `tests/test_engine_latency.py`
- **Extern**: `dataclasses`, `math`, `pedalboard`
- **Functies** (7): `_latency_detail`, `eq_frequency`, `eq_value`, `_gain_from_balance`, `native_effect`, `build_insert_chain`, `describe_status`
- **Klassen**: `InsertChain`, `EffectStatus`
- **Tests**: `tests/test_engine_latency.py`
- **Beslissingen**: `D09`

#### `engine/export.py`

*WAV-export van de mastermix en losse insert-stems.* — 224 regels

- **Importeert**: `engine/model.py`, `engine/render.py`
- **Extern**: `dataclasses`, `numpy`, `pathlib`, `re`, `soundfile`, `typing`
- **Functies** (7): `safe_filename`, `_wav_path`, `build_plan`, `_stereo`, `_write_wav`, `write_plan`, `export_audio`
- **Klassen**: `StemTarget`, `ExportPlan`, `ExportReport`
- **Tests**: _geen_

#### `engine/fl_native.py`

*FL Studio's eigen effecten nabouwen uit hun opgeslagen instellingen. FL's eigen DSP is niet beschikbaar buiten FL; wat hier staat bootst elk effect na met zijn échte instellingen uit het project, in plaats van met vaste waarden.* — 358 regels

- **Wordt gebruikt door**: `engine/effects.py`
- **Extern**: `math`, `pedalboard`, `struct`
- **Functies** (23): `_ints`, `eq2_bands`, `eq2_chain`, `limiter_settings`, `limiter_chain`, `reeverb2_settings`, `reeverb2_chain`, `soundgoodizer_settings`, `soundgoodizer_chain`, `_eq1_as_eq2`, `eq1_bands`, `eq1_chain`, `... +11`
- **Tests**: `tests/test_fl_native.py`

#### `engine/guard.py`

*Trage of hangende plugins overslaan in plaats van de hele render te laten vastlopen. Een effectketen ging altijd in één keer over het hele nummer.* — 162 regels

- **Wordt gebruikt door**: `engine/render.py`
- **Extern**: `json`, `numpy`, `os`, `threading`, `time`
- **Functies** (9): `_memory_path`, `_known_slow`, `_remember`, `is_external`, `plugin_name`, `_skip`, `run_board`, `run_guarded`, `warnings`
- **Tests**: _geen_
- **Beslissingen**: `D33`

#### `engine/importer.py`

*Zet een .flp-bestand om naar het interne :mod:`flp_player.model`.* — 619 regels

- **Importeert**: `engine/model.py`, `engine/pyflp_compat.py`, `engine/wrappers.py`
- **Wordt gebruikt door**: `engine/cli.py`, `render_audit.py`
- **Extern**: `math`, `pathlib`, `pyflp`, `typing`, `warnings`
- **Functies** (14): `_safe`, `_int`, `_db`, `_channel_kind`, `_channel_name`, `_read_channel`, `_read_effect`, `_mixer_param_groups`, `_param`, `_insert_slots`, `_read_inserts`, `_read_patterns`, `... +2`
- **Tests**: `tests/test_importer.py`
- **Beslissingen**: `D09`

#### `engine/keys.py`

*De toonsoort van een render schatten: "C# minor", "F major". Hoe: het geluid in stukken (een STFT met numpy), elke frequentie naar zijn toon (C, C#, … B), opgeteld over het hele nummer: een chromagram.* — 195 regels

- **Importeert**: `engine/tempo.py`
- **Wordt gebruikt door**: `engine/cli.py`
- **Extern**: `json`, `math`, `numpy`, `soundfile`, `struct`, `sys`
- **Functies** (7): `short_name`, `chroma`, `best_key`, `_read_wav`, `read_audio`, `detect`, `main`
- **Tests**: `tests/test_keys.py`
- **Beslissingen**: `D34`, `D36`

#### `engine/logic_render.py`

*Een Logic Pro-project offline mixen uit zijn audioregio's. De tijdlijn komt uit ``logic_arrange`` (ontcijferd ProjectData). Elke regio wordt uit zijn opname geknipt en op zijn plaats op zijn spoor gelegd.* — 259 regels

- **Importeert**: `engine/effects.py`, `engine/plugins.py`, `logic_arrange.py`
- **Wordt gebruikt door**: `engine/cli.py`, `tests/test_logic_render.py`
- **Extern**: `math`, `numpy`, `os`, `pedalboard`, `soundfile`
- **Functies** (5): `_resample`, `track_gains`, `track_chain`, `_process`, `render_logic`
- **Tests**: `tests/test_logic_render.py`

#### `engine/model.py`

*Datamodel van een ingelezen FL Studio-project.* — 253 regels

- **Wordt gebruikt door**: `engine/effects.py`, `engine/export.py`, `engine/importer.py`, `engine/render.py`, `engine/revival.py`, `engine/vst.py`, `engine/wrappers.py`, `tests/test_engine_latency.py`, `tests/test_factory_samples.py`, `tests/test_plugins.py`, `tests/test_routing.py`
- **Extern**: `dataclasses`, `math`, `typing`
- **Functies** (1): `audio_clip_offset`
- **Klassen**: `NoteEvent`, `PatternInfo`, `ChannelInfo`, `EffectInfo`, `InsertInfo`, `Clip`, `Warning`, `Song`
- **Tests**: `tests/test_engine_latency.py`, `tests/test_factory_samples.py`, `tests/test_plugins.py`, `tests/test_routing.py`
- **Beslissingen**: `D09`

#### `engine/plugins.py`

*Plugins van deze computer vinden, laden en op hun opgeslagen preset zetten. Pedalboard laadt VST3 (elk systeem) en Audio Units (alleen macOS).* — 1027 regels

- **Wordt gebruikt door**: `engine/cli.py`, `engine/effects.py`, `engine/logic_render.py`, `engine/render.py`, `engine/vst.py`
- **Extern**: `dataclasses`, `hashlib`, `json`, `numpy`, `os`, `pathlib`, `pedalboard`, `plistlib`, `re`, `struct`, `subprocess`, `sys`, `tempfile`, `threading`, `time`
- **Functies** (48): `normalise_name`, `vst3_directories`, `vst2_directories`, `extra_directories`, `_unique_dirs`, `au_directories`, `_fourcc`, `_vst3_entries`, `_vst2_entries`, `_au_entries`, `scan`, `find`, `... +36`
- **Klassen**: `PluginFile`, `Loaded`, `PluginReport`
- **Tests**: `tests/test_plugins.py`

#### `engine/pyflp_compat.py`

*PyFLP gebruikt een lege basis-enum die op Python 3.12 niet meer op te vragen is. De parser doet ``EventEnum(id)`` om een event-id naar het juiste subtype te vertalen. Python 3.12 laat dat niet meer toe wanneer de basis-enum zelf geen leden heeft.* — 184 regels

- **Wordt gebruikt door**: `engine/importer.py`, `tests/test_importer.py`
- **Extern**: `construct`, `pyflp`, `typing`
- **Functies** (5): `_patch_tracks`, `lenient_decode`, `_patch_strings`, `_patch_playlist`, `patch`
- **Tests**: `tests/test_importer.py`
- **Beslissingen**: `D09`

#### `engine/render.py`

*Offline audio-engine voor FLP-projecten.* — 804 regels

- **Importeert**: `engine/effects.py`, `engine/guard.py`, `engine/model.py`, `engine/plugins.py`, `engine/revival.py`, `engine/routing.py`, `engine/samples.py`, `engine/vst.py`
- **Wordt gebruikt door**: `engine/cli.py`, `engine/export.py`, `tests/test_engine_latency.py`
- **Extern**: `collections`, `dataclasses`, `math`, `numpy`, `pathlib`, `time`
- **Functies** (6): `channel_gain`, `pan_gains`, `balance_gains`, `apply_sample_fx`, `note_pan`, `_clean_name`
- **Klassen**: `RenderResult`, `_NoteJob`, `Renderer`
- **Tests**: `tests/test_engine_latency.py`
- **Beslissingen**: `D08`

#### `engine/revival.py`

*Project Revival: stille kanalen hoorbaar maken met synths of VST3-instrumenten.* — 413 regels

- **Importeert**: `engine/model.py`
- **Wordt gebruikt door**: `engine/render.py`
- **Extern**: `math`, `numpy`, `typing`
- **Functies** (16): `_words`, `classify`, `drum_type`, `family_label`, `default_hold`, `_clamp`, `_frequency`, `_envelope`, `_oscillator`, `_bell_partials`, `_width_mix`, `_synth_family`, `... +4`
- **Tests**: _geen_

#### `engine/routing.py`

*De mixer-routing van FL Studio: welk insert naar welk ander insert gaat. In FL gaat elk insert na zijn effecten, fader en pan naar één of meer andere inserts (standaard alleen de master).* — 112 regels

- **Wordt gebruikt door**: `engine/render.py`
- **Extern**: `collections`
- **Functies** (6): `fader_gain`, `targets`, `main_target`, `is_simple`, `plan`, `audible`
- **Tests**: `tests/test_routing.py`

#### `engine/samples.py`

*Samples vinden, inladen en naar de projectsamplerate brengen.* — 153 regels

- **Importeert**: `indexer.py`
- **Wordt gebruikt door**: `engine/render.py`
- **Extern**: `numpy`, `os`, `pathlib`, `pedalboard`, `soundfile`
- **Functies** (7): `_normalise`, `_factory_sample`, `is_audio_file`, `resolve_sample`, `resolve_project_sample`, `_read_audio`, `_resample`
- **Klassen**: `SampleLibrary`
- **Tests**: _geen_

#### `engine/tempo.py`

*Het tempo (BPM) van een audiobestand schatten. Voor audio zonder projectbestand: bounces in Muziekalbums, ontvangen muziek, of een project waarin FL geen tempo bewaarde. Hoe: 1. het geluid naar ~11 kHz mono, in korte stukjes (een STFT met numpy); 2.* — 129 regels

- **Wordt gebruikt door**: `engine/keys.py`
- **Extern**: `numpy`
- **Functies** (3): `onset_curve`, `best_tempo`, `detect`
- **Tests**: _geen_
- **Beslissingen**: `D36`

#### `engine/vst.py`

*Plugins uit een FL Studio-project laden: effecten en instrumenten. FL bewaart per plugin de naam, het pad op de computer waar het project gemaakt is en de toestand (preset) als blob.* — 69 regels

- **Importeert**: `engine/model.py`, `engine/plugins.py`
- **Wordt gebruikt door**: `engine/effects.py`, `engine/render.py`
- **Functies** (7): `_prefer`, `_not_found`, `find_effect`, `load_effect`, `find_instrument`, `load_instrument`, `vst_parameters`
- **Tests**: _geen_

#### `engine/wrappers.py`

*Plugin-wrappers rechtstreeks uit een FLP lezen (los van pyflp). FL Studio 25 schrijft een nieuwe wrapper-marker (12) en zet de interne naam van een wrapper-slot op een andere plek; pyflp 2.2 ziet zo'n slot dan niet als plugin.* — 267 regels

- **Importeert**: `engine/model.py`, `flp_parse.py`
- **Wordt gebruikt door**: `engine/importer.py`, `tests/test_fl_native.py`, `tests/test_plugins.py`, `tests/test_routing.py`
- **Extern**: `pathlib`, `struct`
- **Functies** (9): `parse_wrapper`, `file_wrappers`, `file_slots`, `rebuild_effects`, `attach_native_data`, `file_channel_flags`, `file_mixer`, `apply_mixer`, `apply_routes`
- **Tests**: `tests/test_fl_native.py`, `tests/test_plugins.py`, `tests/test_routing.py`

### Index en database

#### `backup.py`

*Kopieën van de index, zodat beoordelingen nooit aan één bestand hangen. De index bevat je labels, favorieten en open-tellingen. Die staan nergens anders.* — 268 regels

- **Wordt gebruikt door**: `server.py`, `tests/test_backup.py`
- **Extern**: `os`, `sqlite3`, `threading`, `time`, `urllib`
- **Functies** (8): `backup_folder`, `_is_backup`, `list_backups`, `prune`, `_unique_name`, `_as_one_file`, `verify`, `create_backup`
- **Klassen**: `AutoBackup`
- **Tests**: `tests/test_backup.py`
- **Beslissingen**: `D02`, `D21`

#### `indexer.py`

*SQLite index, incremental scanner and query helpers for the FLP scanner.* — 7095 regels

- **Importeert**: `audio_meta.py`, `flp_parse.py`, `logic_parse.py`
- **Wordt gebruikt door**: `cleanup.py`, `dawscanner.py`, `engine/samples.py`, `feedback.py`, `key_jobs.py`, `maintenance.py`, `render_audit.py`, `scan_manager.py`, `server.py`, `tests/test_artists.py`, `tests/test_audio.py`, `tests/test_backup.py`, `tests/test_cleanup.py`, `tests/test_cli.py`, `tests/test_daw_render.py`, `tests/test_factory_samples.py`, `tests/test_feedback.py`, `tests/test_indexer.py`, `tests/test_keys.py`, `tests/test_live.py`, `tests/test_logic.py`, `tests/test_maintenance.py`, `tests/test_migrations.py`, `tests/test_music.py`, `tests/test_packaging.py`, `tests/test_prune.py`, `tests/test_releases.py`, `tests/test_scan_manager.py`, `tests/test_server.py`, `tests/test_shared_album_edit.py`, `tests/test_track_render.py`, `tests/test_versions.py`
- **Extern**: `calendar`, `concurrent`, `contextlib`, `datetime`, `difflib`, `functools`, `glob`, `hashlib`, `json`, `math`, `os`, `re`, `sqlite3`, `stat`, `sys`, `threading`, `time`
- **Functies** (218): `normalize_scan_speed`, `scan_readers`, `scan_pause`, `read_scan_speed`, `default_db_path`, `connect`, `session`, `init_db`, `_migrate_samples`, `_ensure_dedupe_key`, `_migrate`, `_seed_labels`, `... +206`
- **Klassen**: `ScanPace`, `IdCache`, `ErrorLog`, `DAWScanner`
- **Leest**: `audio_files` ×11, `contacts` ×9, `folders` ×5, `labels` ×15, `list_items` ×5, `lists` ×4, `meta` ×2, `music_album_assets` ×6, `music_album_boards` ×3, `music_album_notes` ×5, `music_album_tracks` ×8, `music_albums` ×14, `music_pack_tracks` ×9, `music_packs` ×7, `music_tracks` ×19, `peer_projects` ×5, `plugins` ×8, `project_credits` ×4, `project_moments` ×3, `project_notes` ×3, `project_tags` ×6, `projects` ×68, `release_items` ×24, `release_plan_tracks` ×2, `release_plans` ×7, `release_splits` ×7, `render_peaks`, `sample_names` ×8, `sample_paths` ×5, `samples` ×15, `settings`, `sound_queries` ×2
- **Schrijft**: `audio_files` ×2, `contacts` ×4, `folders` ×3, `labels` ×5, `list_items` ×2, `lists` ×2, `meta` ×2, `music_album_assets` ×4, `music_album_boards` ×3, `music_album_notes` ×4, `music_album_tracks` ×4, `music_albums` ×12, `music_pack_tracks` ×4, `music_packs` ×3, `music_tracks` ×4, `peer_projects` ×4, `plugins` ×2, `project_credits` ×2, `project_moments` ×2, `project_notes` ×2, `project_tags` ×2, `projects` ×28, `release_items` ×12, `release_plan_tracks`, `release_plans` ×9, `release_splits` ×7, `render_peaks`, `sample_names`, `sample_paths` ×2, `samples` ×6, `settings`, `sound_queries` ×2
- **Tests**: `tests/test_artists.py`, `tests/test_audio.py`, `tests/test_backup.py`, `tests/test_cleanup.py`, `tests/test_cli.py`, `tests/test_daw_render.py`, `tests/test_factory_samples.py`, `tests/test_feedback.py`, `tests/test_indexer.py`, `tests/test_keys.py`, `tests/test_live.py`, `tests/test_logic.py`, `tests/test_maintenance.py`, `tests/test_migrations.py`, `tests/test_music.py`, `tests/test_packaging.py`, `tests/test_prune.py`, `tests/test_releases.py`, `tests/test_scan_manager.py`, `tests/test_server.py`, `tests/test_shared_album_edit.py`, `tests/test_track_render.py`, `tests/test_versions.py`
- **Beslissingen**: `D02`, `D03`, `D06`, `D11`, `D20`, `D21`, `D25`, `D26`, `D27`, `D31`, `D32`, `D33`, `D34`, `D36`, `D37`

### Achtergrondprocessen

#### `render_jobs.py`

*Wachtrij voor renders met de ingebouwde engine (``engine/``). Elke render draait in een eigen proces: een VST die crasht of blijft hangen neemt alleen dat proces mee, niet de server.* — 758 regels

- **Importeert**: `audio_check.py`, `daw_render.py`, `resources.py`, `track_render.py`
- **Wordt gebruikt door**: `key_jobs.py`, `render_audit.py`, `server.py`, `tests/test_audio_check.py`, `tests/test_daw_render.py`, `tests/test_effects_audio.py`, `tests/test_plugins.py`, `tests/test_render_jobs.py`, `tests/test_server.py`, `tests/test_track_render.py`
- **Extern**: `collections`, `hashlib`, `importlib`, `json`, `os`, `re`, `shutil`, `subprocess`, `sys`, `tempfile`, `threading`, `time`
- **Functies** (21): `_missing_in`, `engine_python`, `engine_problem`, `slow_plugins_path`, `mix_target`, `tracks_target`, `_fresh_tracks_dir`, `stems_target`, `engine_command`, `render_dir`, `render_target`, `info_path`, `... +9`
- **Klassen**: `RenderQueue`
- **Tests**: `tests/test_audio_check.py`, `tests/test_daw_render.py`, `tests/test_effects_audio.py`, `tests/test_plugins.py`, `tests/test_render_jobs.py`, `tests/test_server.py`, `tests/test_track_render.py`
- **Beslissingen**: `D08`, `D15`, `D23`, `D24`, `D26`, `D27`, `D32`, `D33`

#### `scan_manager.py`

*Los scanproces, zodat een scan blijft doorlopen als de browser of server stopt. De web-UI start via ``ScanManager.start()`` een apart Python-proces met een eigen sessie (``start_new_session``).* — 651 regels

- **Importeert**: `indexer.py`, `resources.py`
- **Wordt gebruikt door**: `server.py`, `tests/test_packaging.py`, `tests/test_scan_manager.py`
- **Extern**: `argparse`, `json`, `os`, `signal`, `subprocess`, `sys`, `threading`, `time`
- **Functies** (17): `worker_command`, `worker_cwd`, `compact_errors`, `status_path`, `log_path`, `_read_status`, `_write_status`, `_proc_details`, `pid_start_time`, `pid_matches`, `install_stop_handler`, `run_sizes_worker`, `... +5`
- **Klassen**: `ScanManager`
- **Tests**: `tests/test_packaging.py`, `tests/test_scan_manager.py`
- **Beslissingen**: `D03`, `D11`, `D15`

### Overig

#### `albums.py`

*Muziekalbums als één zip delen en ontvangen. Een album is een lijst nummers: mp3's, wav's, aiff's, demo's en bounces.* — 340 regels

- **Importeert**: `delivery.py`
- **Wordt gebruikt door**: `peers.py`, `server.py`, `tests/test_music.py`, `tests/test_peers.py`, `tests/test_shared_album_edit.py`
- **Extern**: `json`, `os`, `shutil`, `stat`, `time`, `zipfile`
- **Functies** (9): `zip_name`, `_clean_file_name`, `_unique`, `build`, `_zip_date`, `_safe_name`, `_unique_folder`, `_read_manifest`, `receive`
- **Klassen**: `AlbumError`
- **Tests**: `tests/test_music.py`, `tests/test_peers.py`, `tests/test_shared_album_edit.py`

#### `artists.py`

*Een profiel per artiest: wat hij kreeg, wat hij koos en wat bij hem past. De gegevens komen uit de feedback van de luisterpagina (``feedback.py``): * ``artist_sent`` — welke beats in een pack zaten dat hij beantwoordde;* — 190 regels

- **Wordt gebruikt door**: `feedback.py`, `server.py`, `tests/test_artists.py`
- **Extern**: `sqlite3`, `statistics`, `time`
- **Functies** (8): `record`, `list_artists`, `_tempo`, `_mode`, `_key_distance`, `profile`, `_taste`, `_suggest`
- **Leest**: `artist_picks` ×5, `artist_sent` ×4, `project_moments`, `projects` ×2
- **Schrijft**: `artist_picks` ×2, `artist_sent`
- **Tests**: `tests/test_artists.py`
- **Beslissingen**: `D37`

#### `audio_check.py`

*Een render nakijken voordat je hem verstuurt: stil, clipt hij, of is hij heel kort? Alleen de standaardbibliotheek: een wav (PCM 16/24/32-bit of 32-bit float) wordt rechtstreeks gelezen.* — 169 regels

- **Wordt gebruikt door**: `delivery.py`, `render_jobs.py`, `server.py`, `tests/test_audio_check.py`
- **Extern**: `array`, `math`, `os`, `struct`, `sys`
- **Functies** (5): `_chunks`, `_samples`, `analyze`, `problems`, `check_output`
- **Tests**: `tests/test_audio_check.py`
- **Beslissingen**: `D33`

#### `daw_render.py`

*Een volledige render door FL Studio zelf, met alle effecten en plugins. De eigen engine van DAWScanner rendert rauw (zonder effecten). Wie het project wil horen zoals het in FL klinkt — Auto-Tune, mixer, sends, alles — laat FL het doen.* — 280 regels

- **Wordt gebruikt door**: `render_jobs.py`, `server.py`, `tests/test_daw_render.py`, `tests/test_track_render.py`, `track_render.py`
- **Extern**: `glob`, `os`, `re`, `shutil`, `soundfile`, `subprocess`, `sys`, `tempfile`, `time`, `uuid`
- **Functies** (11): `_version_key`, `find_fl_studio`, `fl_running`, `program`, `render_command`, `_staging`, `_outputs`, `_cleanup`, `_stop`, `_to_pcm16`, `render`
- **Klassen**: `DawError`
- **Tests**: `tests/test_daw_render.py`, `tests/test_track_render.py`
- **Beslissingen**: `D23`

#### `dawscanner.py`

*Command line for DAWScanner. Searching and counting read the index directly, so they work without the app running. Starting a render goes through the running app (``http://127.0.0.1:8765`` by default), because only the server starts processes.* — 253 regels

- **Importeert**: `indexer.py`
- **Wordt gebruikt door**: `tests/test_cli.py`
- **Extern**: `argparse`, `json`, `os`, `re`, `sys`, `urllib`
- **Functies** (9): `parse_query`, `search`, `stats`, `sample_usage`, `unused_samples`, `render`, `render_status`, `_print_rows`, `main`
- **Leest**: `audio_files`, `labels`, `projects` ×7
- **Tests**: `tests/test_cli.py`

#### `diagnostics.py`

*Support: één rapport met versie, systeem, index en de laatste logregels. Een pakket schrijft al zijn uitvoer naar één logbestand (zie ``server.keep_output``).* — 183 regels

- **Wordt gebruikt door**: `server.py`, `tests/test_diagnostics.py`
- **Extern**: `os`, `pathlib`, `platform`, `plistlib`, `sys`, `threading`, `time`
- **Functies** (8): `app_version`, `_size`, `_stamp`, `system_report`, `log_tail`, `report`, `_clean`, `append_client_error`
- **Tests**: `tests/test_diagnostics.py`

#### `feedback.py`

*Reacties van een artiest op een beatpack terug in DAWScanner. Een beatpack krijgt een luisterpagina mee (``Listen & pick.html``).* — 257 regels

- **Importeert**: `artists.py`, `indexer.py`
- **Wordt gebruikt door**: `delivery.py`, `server.py`, `tests/test_artists.py`, `tests/test_feedback.py`
- **Extern**: `base64`, `binascii`, `json`, `re`, `secrets`, `sqlite3`, `time`
- **Functies** (6): `new_token`, `remember_pack`, `encode`, `decode`, `apply`, `page_html`
- **Leest**: `beatpacks`, `project_moments`, `projects` ×2
- **Schrijft**: `beatpacks`, `project_moments`
- **Tests**: `tests/test_artists.py`, `tests/test_feedback.py`
- **Beslissingen**: `D35`, `D37`

#### `key_jobs.py`

*Toonsoorten bepalen op de achtergrond, in een eigen proces. De analyse zelf staat in ``engine/keys.py`` (numpy).* — 150 regels

- **Importeert**: `indexer.py`, `render_jobs.py`, `resources.py`
- **Wordt gebruikt door**: `server.py`, `tests/test_keys.py`
- **Extern**: `json`, `os`, `subprocess`, `sys`, `tempfile`, `threading`, `time`
- **Functies** (1): `key_command`
- **Klassen**: `KeyJob`
- **Tests**: `tests/test_keys.py`
- **Beslissingen**: `D34`, `D36`

#### `licensing.py`

*Licenties voor DAWScanner: gratis versie plus Pro, via Polar. Wat dit doet: * Een licentiesleutel activeren op deze computer (``activate``), af en toe controleren of hij nog geldig is (``refresh``) en hem weer vrijgeven (``deactivate``), zodat de koper naar…* — 374 regels

- **Wordt gebruikt door**: `tests/test_licensing.py`
- **Extern**: `datetime`, `json`, `os`, `platform`, `socket`, `sys`, `time`, `typing`, `urllib`
- **Functies** (19): `default_path`, `load`, `save`, `clear`, `_org`, `_benefit`, `_base`, `http_post`, `machine_label`, `_explain`, `_require_org`, `activate`, `... +7`
- **Klassen**: `LicenseError`
- **Tests**: `tests/test_licensing.py`
- **Beslissingen**: `D38`

#### `maintenance.py`

*Onderhoud: de index naast de schijf leggen, met veilige reparaties. De controle leest alleen: projectbestanden, renderkoppelingen, opgeloste samplepaden, de exportmap, de ingestelde sample- en pluginmappen en de prullenbak worden met de schijf vergeleken.* — 549 regels

- **Importeert**: `cleanup.py`, `indexer.py`
- **Wordt gebruikt door**: `server.py`, `tests/test_maintenance.py`
- **Extern**: `os`, `time`
- **Functies** (22): `_inside`, `_offline_root`, `_parent_available`, `_can_create`, `_configured_roots`, `_offline_paths`, `_path_offline`, `_project_exists`, `_render_offline`, `_render_path`, `_render_problem`, `_export_state`, `... +10`
- **Leest**: `cleanup_items`, `projects` ×4, `sample_names` ×2, `sample_paths` ×4, `samples` ×5
- **Schrijft**: `cleanup_items`, `projects` ×4, `sample_names`, `sample_paths` ×2, `samples`
- **Tests**: `tests/test_maintenance.py`

#### `peers.py`

*Direct een zip naar een andere DAWScanner sturen, over Tailscale. Geen cloud en geen account: de ene DAWScanner stuurt de zip rechtstreeks naar de andere over het Tailscale-netwerk (WireGuard versleutelt het verkeer).* — 1052 regels

- **Importeert**: `albums.py`, `delivery.py`
- **Wordt gebruikt door**: `server.py`, `tests/test_peers.py`
- **Extern**: `hmac`, `http`, `ipaddress`, `json`, `mimetypes`, `os`, `re`, `secrets`, `shutil`, `socket`, `subprocess`, `tempfile`, `threading`, `time`, `traceback`, `urllib`, `zipfile`
- **Functies** (9): `_tailscale_binary`, `_local_tailscale_ip`, `_tailscale_ip_from_interfaces`, `detect`, `_is_tailscale`, `parse_code`, `state_path`, `_read_state`, `_write_state`
- **Klassen**: `PeerError`, `_PeerServer`, `_PeerHandler`, `PeerShare`
- **Tests**: `tests/test_peers.py`
- **Beslissingen**: `D17`, `D19`

#### `releases.py`

*Een release klaarzetten: distributeur, deadline en BumaStemra. De app uploadt niets naar een distributeur — geen van de DIY-distributeurs heeft een publieke upload-API.* — 259 regels

- **Wordt gebruikt door**: `server.py`, `tests/test_releases.py`
- **Extern**: `datetime`, `os`
- **Functies** (6): `profiles`, `profile`, `parse_date`, `plan`, `_track_line`, `write_sheet`
- **Klassen**: `ReleaseError`
- **Tests**: `tests/test_releases.py`
- **Beslissingen**: `D34`

#### `render_audit.py`

*Render-audit: haal elk project uit de index door de engine en verzamel de fouten. Twee rondes: * ``parse`` — lees elk project in (pyflp + importer). Snel; vangt fouten als ``StringError`` en kapotte events.* — 398 regels

- **Importeert**: `engine/__init__.py`, `engine/importer.py`, `indexer.py`, `player.py`, `render_jobs.py`
- **Wordt gebruikt door**: `tests/test_render_audit.py`
- **Extern**: `argparse`, `collections`, `json`, `os`, `re`, `select`, `subprocess`, `sys`, `tempfile`, `time`, `traceback`
- **Functies** (11): `load_projects`, `sample_map`, `location`, `normalise`, `parse_worker`, `run_parse`, `run_render`, `_meta`, `read_results`, `write_report`, `main`
- **Leest**: `projects` ×2
- **Tests**: `tests/test_render_audit.py`

#### `session_export.py`

*Een Reaper-sessie bouwen uit de sporen van de engine. ``engine.cli --stems`` schrijft per mixer-insert een natte en een droge FLAC plus ``stems.json`` met tempo, fader, pan en de effectketen.* — 84 regels

- **Wordt gebruikt door**: `server.py`, `tests/test_session_export.py`
- **Extern**: `json`, `os`
- **Functies** (5): `_quote`, `_number`, `build_rpp`, `read_manifest`, `write_session`
- **Tests**: `tests/test_session_export.py`

#### `track_render.py`

*Losse sporen renderen: elke gekozen mixer-insert solo, in één opdracht. Twee manieren, net als bij een gewone render: * **rauw** — de eigen engine (``engine.cli --tracks``): geen effecten, elke gekozen insert als eigen wav.* — 297 regels

- **Importeert**: `daw_render.py`, `flp_parse.py`
- **Wordt gebruikt door**: `engine/cli.py`, `render_jobs.py`, `server.py`, `tests/test_track_render.py`
- **Extern**: `os`, `re`, `shutil`, `struct`, `tempfile`, `time`
- **Functies** (10): `list_tracks`, `is_vocal`, `mix_tracks`, `track_label`, `track_file_name`, `_events`, `audible_inserts`, `solo_copy`, `render_mix_with_fl`, `render_with_fl`
- **Klassen**: `TrackError`
- **Tests**: `tests/test_track_render.py`
- **Beslissingen**: `D24`, `D32`

### Verpakken en starten

#### `mkapp.py`

*Bouw een installeerbaar pakket van DAWScanner: een .dmg voor macOS, een .exe voor Windows. Gebruik: python3.12 mkapp.py # bouwt voor het systeem waarop je dit draait python3.12 mkapp.py --target windows # op Windows: één .exe python3.12 mkapp.py --version 1.2…* — 373 regels

- **Wordt gebruikt door**: `tests/test_packaging.py`
- **Extern**: `argparse`, `importlib`, `os`, `pathlib`, `plistlib`, `shutil`, `struct`, `subprocess`, `sys`, `tempfile`
- **Functies** (13): `ensure_builder`, `own_arch`, `python_archs`, `target_arch`, `pyinstaller_args`, `run_pyinstaller`, `stamp_bundle_version`, `sign_identity`, `resign_bundle`, `make_dmg`, `build_macos`, `build_windows`, `... +1`
- **Tests**: `tests/test_packaging.py`
- **Beslissingen**: `D15`, `D36`

#### `mkbundle.py`

*Wrap een map tot één zelfuitpakkend installatiebestand (.run) voor Linux. Gebruik: ./mkbundle.py /pad/naar/map ./mkbundle.py /pad/naar/map --name "Mijn App" --version 2.1 --icon logo.png Zonder map op de commandoregel opent een zenity-mappenkiezer (als die er…* — 744 regels

- **Wordt gebruikt door**: `tests/test_mkbundle.py`
- **Extern**: `argparse`, `datetime`, `hashlib`, `io`, `json`, `os`, `pathlib`, `re`, `shutil`, `subprocess`, `sys`, `tarfile`
- **Functies** (12): `skip_file`, `slugify`, `check_text`, `resolve_entry`, `_tar_filter`, `write_payload`, `_sq`, `render_header`, `build`, `_zenity`, `gui_build`, `main`
- **Klassen**: `BuildError`
- **Tests**: `tests/test_mkbundle.py`
- **Beslissingen**: `D15`, `D18`

#### `packaging/make_icon.py`

*Teken het app-icoon voor de .app, de .dmg en de .exe. Het merkteken in de web-UI (``.brand-mark`` in style.css) is een vierkant met afgeronde hoeken, een oranje gradiënt en de letters FL.* — 159 regels

- **Extern**: `PIL`, `argparse`, `os`, `pathlib`, `subprocess`, `tempfile`
- **Functies** (7): `load_font`, `diagonal_gradient`, `render`, `make_png`, `make_icns`, `make_ico`, `main`
- **Tests**: _geen_

### FLP- en Logic-parsers

#### `audio_meta.py`

*Speelduur van audiobestanden, zonder externe tools of dependencies. Alleen de kop van een bestand wordt gelezen, dus dit werkt ook over een netwerkshare zonder een heel nummer over te halen: * WAV: de fmt- en data-chunk geven de duur exact.* — 198 regels

- **Wordt gebruikt door**: `cleanup.py`, `indexer.py`, `tests/test_audio.py`
- **Extern**: `os`
- **Functies** (5): `_frame_info`, `_find_frame`, `_wav_duration`, `_mp3_duration`, `measure`
- **Tests**: `tests/test_audio.py`
- **Beslissingen**: `D07`

#### `flp_parse.py`

*Best-effort reader for FL Studio project files (.flp). The FLP format is reverse engineered, not officially documented.* — 911 regels

- **Wordt gebruikt door**: `cleanup.py`, `engine/wrappers.py`, `indexer.py`, `player.py`, `tests/test_fl_native.py`, `tests/test_flp_parse.py`, `tests/test_track_render.py`, `track_render.py`
- **Extern**: `math`, `os`, `re`, `struct`
- **Functies** (15): `_open_song`, `_read_events`, `_read_varint`, `_decode_text`, `_clean_comment`, `_vst_names`, `parse_flp`, `_new_channel`, `_looks_like_levels`, `_channel_levels`, `_parse_mixer_params`, `_playlist_clips`, `... +3`
- **Klassen**: `FLPError`
- **Tests**: `tests/test_fl_native.py`, `tests/test_flp_parse.py`, `tests/test_track_render.py`
- **Beslissingen**: `D07`, `D10`, `D24`, `D30`

#### `logic_arrange.py`

*De tijdlijn van een Logic Pro-project: welke opname waar staat. Logic's ``ProjectData`` is ongedocumenteerd.* — 324 regels

- **Importeert**: `logic_parse.py`
- **Wordt gebruikt door**: `engine/logic_render.py`, `player.py`, `tests/test_logic_arrange.py`, `tests/test_plugins.py`
- **Extern**: `math`, `os`
- **Functies** (12): `_chunks`, `_audio_file`, `_region`, `_tempo`, `_strip`, `_channel`, `_plugin`, `read_arrangement`, `_strip_plugins`, `project_data_path`, `resolve_file`, `read_bundle`
- **Tests**: `tests/test_logic_arrange.py`, `tests/test_plugins.py`
- **Beslissingen**: `D07`

#### `logic_parse.py`

*Lees metadata uit een Logic Pro-project zonder Logic te openen. Een modern Logic-project is een bundel: een map die eindigt op ``.logicx`` met daarin ``Resources/ProjectInformation.plist`` en per alternatief een ``ProjectData``.* — 246 regels

- **Wordt gebruikt door**: `indexer.py`, `logic_arrange.py`, `tests/test_logic.py`
- **Extern**: `os`, `plistlib`
- **Functies** (13): `_first_existing`, `_walk_plist`, `_plist_values`, `_text`, `_number`, `_chunks`, `tempo_from_projectdata`, `_int`, `song_key`, `time_signature`, `resolve_audio_file`, `audio_files`, `... +1`
- **Tests**: `tests/test_logic.py`
- **Beslissingen**: `D07`

### Platform en toegang

#### `access.py`

*Welke toegang de app nodig heeft, en of hij die ook echt heeft. Bij de eerste start vraagt de app om de map met projecten. Op macOS vraagt het systeem in dezelfde beweging om toegang tot die schijf, en het bewaart dat antwoord.* — 310 regels

- **Wordt gebruikt door**: `server.py`, `tests/test_access.py`
- **Extern**: `errno`, `os`, `subprocess`, `sys`, `tempfile`
- **Functies** (9): `expand`, `probe`, `_probe_write`, `_clean`, `group`, `report`, `ask_system_folders`, `system_item`, `open_pane`
- **Tests**: `tests/test_access.py`

#### `places.py`

*Mapbrowser voor de instellingen, inclusief netwerkshares. De web-UI kan geen absoluut pad uit een native mappenkiezer halen, dus de server levert zelf een lijst met mappen.* — 387 regels

- **Wordt gebruikt door**: `server.py`, `tests/test_packaging.py`, `tests/test_places.py`
- **Extern**: `os`, `pwd`, `urllib`
- **Functies** (16): `_unescape`, `parse_mounts`, `read_mounts`, `_mount_label`, `network_mounts`, `gvfs_fields`, `parse_gvfs_name`, `gvfs_mount_uri`, `_gvfs_roots`, `gvfs_shares`, `_home`, `_shortcut`, `... +4`
- **Tests**: `tests/test_packaging.py`, `tests/test_places.py`

#### `webview2.py`

*Microsoft Edge WebView2 installeren als het ontbreekt. pywebview tekent het venster op Windows met WebView2; zonder dat blijft alleen de oude engine van Internet Explorer over, en daar draait deze interface niet op.* — 131 regels

- **Importeert**: `window.py`
- **Wordt gebruikt door**: `server.py`, `tests/test_webview2.py`
- **Extern**: `hashlib`, `os`, `shutil`, `subprocess`, `sys`, `tempfile`, `urllib`
- **Functies** (5): `available`, `download`, `digest`, `run_installer`, `install`
- **Klassen**: `WebView2Error`
- **Tests**: `tests/test_webview2.py`

#### `window.py`

*Het venster van de app: dezelfde pagina, maar in een eigen raam. Zonder dit opent de app een tab in je browser. Het servertje draait dan wel, maar het venster is van Safari of Chrome, met adresbalk, tabbladen en de rest van het browservenster eromheen.* — 537 regels

- **Importeert**: `resources.py`
- **Wordt gebruikt door**: `server.py`, `tests/test_window.py`, `webview2.py`
- **Extern**: `ctypes`, `gi`, `os`, `subprocess`, `sys`, `urllib`, `webview`, `winreg`
- **Functies** (28): `supported`, `load_webview`, `_gi`, `_gtk`, `_has_display`, `linux_problem`, `available`, `_registry_value`, `webview2_build`, `dotnet_release`, `engine`, `_version_at_least`, `... +16`
- **Klassen**: `WindowUnavailable`
- **Tests**: `tests/test_window.py`
- **Beslissingen**: `D15`

### Projectspeler

#### `player.py`

*Project player: turn an .flp into data the browser can play. The FL Studio file format stores notes, channel settings and the playlist arrangement, but not the audio of synths or VSTs.* — 588 regels

- **Importeert**: `flp_parse.py`, `logic_arrange.py`
- **Wordt gebruikt door**: `render_audit.py`, `server.py`, `tests/test_fl_native.py`
- **Extern**: `collections`, `math`, `os`, `threading`
- **Functies** (13): `_project_signature`, `_seconds`, `_sample_lookup`, `_channel_payload`, `_mixer_gain`, `_mixer_row`, `_mixer_payload`, `build_payload`, `_build_payload`, `sample_path`, `logic_file_map`, `_logic_mixer`, `... +1`
- **Klassen**: `PlayerError`, `SongCache`, `PayloadCache`, `SamplePaths`, `LogicCache`
- **Leest**: `sample_names`, `sample_paths`, `samples`
- **Tests**: `tests/test_fl_native.py`
- **Beslissingen**: `D10`, `D30`

### HTTP-server en API

#### `resources.py`

*Waar de bestanden van de app staan, ook als hij als pakket draait. In een pakket van PyInstaller staat de broncode niet meer als losse bestanden op schijf: ``__file__`` wijst dan naar de eenmalig uitgepakte map (``sys._MEIPASS``) in plaats van naar de map…* — 49 regels

- **Wordt gebruikt door**: `key_jobs.py`, `render_jobs.py`, `scan_manager.py`, `server.py`, `tests/test_packaging.py`, `window.py`
- **Extern**: `os`, `sys`
- **Functies** (4): `is_frozen`, `base_dir`, `source_dir`, `resource`
- **Tests**: `tests/test_packaging.py`
- **Beslissingen**: `D01`, `D15`

#### `server.py`

*DAWScanner - local web app around the SQLite project index. Usage: python3 server.py # http://127.0.0.1:8765 python3 server.py --port 9000 --open* — 5698 regels

- **Importeert**: `access.py`, `albums.py`, `artists.py`, `audio_check.py`, `backup.py`, `cleanup.py`, `daw_render.py`, `delivery.py`, `diagnostics.py`, `engine/__init__.py`, `feedback.py`, `inbox.py`, `indexer.py`, `key_jobs.py`, `maintenance.py`, `peers.py`, `places.py`, `player.py`, `releases.py`, `render_jobs.py`, `resources.py`, `scan_manager.py`, `session_export.py`, `track_render.py`, `webview2.py`, `window.py`
- **Wordt gebruikt door**: `tests/test_boot_ui.py`, `tests/test_daw_render.py`, `tests/test_diagnostics.py`, `tests/test_language.py`, `tests/test_live.py`, `tests/test_maintenance.py`, `tests/test_music.py`, `tests/test_packaging.py`, `tests/test_peers.py`, `tests/test_plugins.py`, `tests/test_releases.py`, `tests/test_server.py`, `tests/test_shared.py`, `tests/test_track_render.py`
- **Extern**: `argparse`, `concurrent`, `csv`, `errno`, `gzip`, `hashlib`, `html`, `http`, `ipaddress`, `json`, `mimetypes`, `os`, `shutil`, `socket`, `sqlite3`, `subprocess`, `sys`, `tempfile`, `threading`, `time`, `traceback`, `urllib`, `webbrowser`
- **Functies** (56): `_contact_id`, `_flag`, `is_release_audio_copy`, `remove_stale_release_audio`, `path_readable`, `mount_share`, `_audio_in`, `bundle_audio_roots`, `bundle_audio_sources`, `bundle_audio_files`, `_audio_beside`, `live_audio_sources`, `... +44`
- **Klassen**: `PickerError`, `PickerUnavailable`, `PickerBusy`, `LaunchError`, `LaunchUnavailable`, `App`, `Handler`, `DAWScannerServer`, `InstanceRunning`
- **Leest**: `audio_files` ×2, `cleanup_items`, `labels` ×2, `projects` ×17, `sample_paths`, `samples`
- **Schrijft**: `cleanup_items`, `projects`
- **Tests**: `tests/test_boot_ui.py`, `tests/test_daw_render.py`, `tests/test_diagnostics.py`, `tests/test_language.py`, `tests/test_live.py`, `tests/test_maintenance.py`, `tests/test_music.py`, `tests/test_packaging.py`, `tests/test_peers.py`, `tests/test_plugins.py`, `tests/test_releases.py`, `tests/test_server.py`, `tests/test_shared.py`, `tests/test_track_render.py`
- **Beslissingen**: `D01`, `D03`, `D04`, `D05`, `D08`, `D14`, `D17`, `D20`, `D22`, `D23`, `D24`, `D25`, `D26`, `D27`, `D29`, `D32`, `D34`, `D35`, `D37`

### Tests

#### `tests/__init__.py`

*_(geen docstring)_* — 1 regels


#### `tests/flp_builder.py`

*Build tiny but structurally valid FLP files for the test suite.* — 279 regels

- **Wordt gebruikt door**: `tests/test_cleanup.py`, `tests/test_flp_parse.py`, `tests/test_indexer.py`, `tests/test_live.py`, `tests/test_logic.py`, `tests/test_packaging.py`, `tests/test_peers.py`, `tests/test_scan_manager.py`, `tests/test_server.py`, `tests/test_track_render.py`
- **Extern**: `struct`
- **Functies** (13): `varint`, `event`, `text`, `ascii_text`, `build_flp`, `fl25_patch`, `note_blob`, `channel_events`, `pattern_events`, `mixer_events`, `playlist_event`, `song_blob`, `... +1`
- **Beslissingen**: `D16`

#### `tests/logic_builder.py`

*Bouwt een klein Logic-ProjectData volgens het formaat in logic_arrange.py. Geen echte projecten in de tests: alleen de structuur die de lezer verwacht (chunks met omgekeerde tags, AuFl/AuRg/EvSq), met bekende waarden.* — 94 regels

- **Wordt gebruikt door**: `tests/test_logic_arrange.py`, `tests/test_logic_render.py`, `tests/test_server.py`
- **Extern**: `os`, `plistlib`
- **Functies** (10): `_head`, `_chunk`, `audio_file`, `region`, `placement`, `strip`, `channel`, `tempo_event`, `project_data`, `write_project`
- **Beslissingen**: `D16`

#### `tests/test_access.py`

*_(geen docstring)_* — 244 regels

- **Importeert**: `access.py`
- **Extern**: `os`, `tempfile`, `unittest`
- **Klassen**: `ProbeTests`, `GroupTests`, `ReportTests`, `AskFoldersTests`, `OpenPaneTests`

#### `tests/test_artists.py`

*Het profiel van een artiest: wat hij kreeg, koos en wat bij hem past.* — 78 regels

- **Importeert**: `artists.py`, `feedback.py`, `indexer.py`
- **Extern**: `os`, `tempfile`, `unittest`
- **Klassen**: `ArtistTests`
- **Schrijft**: `projects`

#### `tests/test_audio.py`

*_(geen docstring)_* — 257 regels

- **Importeert**: `audio_meta.py`, `indexer.py`
- **Wordt gebruikt door**: `tests/test_server.py`
- **Extern**: `os`, `tempfile`, `threading`, `time`, `unittest`, `wave`
- **Functies** (3): `write_wav`, `mp3_frame`, `write_mp3`
- **Klassen**: `AudioMetaTests`, `AudioIndexTests`, `SampleLibraryAudioTests`
- **Leest**: `audio_files` ×3, `projects`
- **Schrijft**: `projects`

#### `tests/test_audio_check.py`

*_(geen docstring)_* — 81 regels

- **Importeert**: `audio_check.py`, `render_jobs.py`
- **Extern**: `math`, `os`, `struct`, `tempfile`, `unittest`, `wave`
- **Functies** (2): `write_wav`, `write_float`
- **Klassen**: `AudioCheckTests`

#### `tests/test_backup.py`

*_(geen docstring)_* — 216 regels

- **Importeert**: `backup.py`, `indexer.py`
- **Extern**: `os`, `sqlite3`, `tempfile`, `time`, `unittest`
- **Klassen**: `BackupTests`
- **Leest**: `meta` ×2
- **Schrijft**: `meta`

#### `tests/test_boot_ui.py`

*_(geen docstring)_* — 407 regels

- **Importeert**: `server.py`
- **Extern**: `os`, `selenium`, `tempfile`, `threading`, `unittest`
- **Klassen**: `BrowserUiTests`

#### `tests/test_cleanup.py`

*_(geen docstring)_* — 246 regels

- **Importeert**: `cleanup.py`, `indexer.py`, `tests/flp_builder.py`
- **Extern**: `json`, `os`, `tempfile`, `time`, `unittest`
- **Klassen**: `CleanupTests`
- **Leest**: `sample_names`, `sample_paths`
- **Schrijft**: `projects`, `sample_names`, `sample_paths`, `samples`

#### `tests/test_cli.py`

*_(geen docstring)_* — 84 regels

- **Importeert**: `dawscanner.py`, `indexer.py`
- **Extern**: `json`, `os`, `tempfile`, `unittest`
- **Klassen**: `CliTests`
- **Leest**: `projects`, `sample_names`
- **Schrijft**: `audio_files` ×2, `projects`, `sample_names`, `samples`

#### `tests/test_daw_render.py`

*Rauw renderen met de engine, en volledig via FL Studio zelf.* — 286 regels

- **Importeert**: `daw_render.py`, `engine/cli.py`, `indexer.py`, `render_jobs.py`, `server.py`
- **Extern**: `http`, `json`, `os`, `stat`, `sys`, `tempfile`, `threading`, `time`, `types`, `unittest`
- **Klassen**: `RawMixTests`, `FlStudioTests`, `ServerDawTests`, `RetryKeepsTheModeTests`
- **Schrijft**: `projects` ×2

#### `tests/test_delivery.py`

*_(geen docstring)_* — 224 regels

- **Importeert**: `delivery.py`
- **Extern**: `os`, `tempfile`, `unittest`, `zipfile`
- **Functies** (1): `write`
- **Klassen**: `DeliveryTests`, `BeatpackTests`

#### `tests/test_diagnostics.py`

*_(geen docstring)_* — 145 regels

- **Importeert**: `diagnostics.py`, `server.py`
- **Extern**: `http`, `json`, `os`, `tempfile`, `threading`, `unittest`
- **Klassen**: `ReportTests`, `EndpointTests`

#### `tests/test_effects_audio.py`

*Overal met effecten: welke render de speler gebruikt.* — 43 regels

- **Importeert**: `render_jobs.py`
- **Extern**: `os`, `tempfile`, `time`, `unittest`
- **Klassen**: `EffectsAudioTests`

#### `tests/test_engine_guard.py`

*Hangende of trage plugins worden overgeslagen; de rest van de render gaat door.* — 92 regels

- **Importeert**: `engine/__init__.py`
- **Extern**: `json`, `numpy`, `os`, `tempfile`, `threading`, `time`, `unittest`
- **Functies** (1): `external`
- **Klassen**: `Gain`, `GuardTests`

#### `tests/test_engine_latency.py`

*Pluginvertraging: meten met een klik en terugzetten in de mix. Pedalboard haalt zelf de vertraging eruit die een plugin meldt. Deze tests controleren de plugin die niets of te weinig meldt, en dat een galmstaart niet als vertraging wordt gezien.* — 190 regels

- **Importeert**: `engine/__init__.py`, `engine/effects.py`, `engine/model.py`, `engine/render.py`
- **Extern**: `numpy`, `pedalboard`, `unittest`
- **Klassen**: `FakeBoard`, `Shift`, `MeasureLatencyTests`, `CompensateTests`, `BuildChainTests`

#### `tests/test_engine_plugins.py`

*Echte plugins via Pedalboard: alleen op een computer waar de engine en plugins staan. Op een Mac zijn er altijd Apples eigen Audio Units; daarmee wordt gecontroleerd dat een opgeslagen toestand (zoals Logic hem bewaart) terugkomt.* — 90 regels

- **Importeert**: `engine/__init__.py`
- **Extern**: `pedalboard`, `plistlib`, `unittest`
- **Functies** (1): `_numeric_parameters`
- **Klassen**: `RealPluginTests`

#### `tests/test_factory_samples.py`

*Samples uit FL Studio's eigen bibliotheek, kanaalpresets en snelle opzoeking.* — 64 regels

- **Importeert**: `engine/__init__.py`, `engine/model.py`, `indexer.py`
- **Extern**: `os`, `tempfile`, `types`, `unittest`
- **Klassen**: `FactorySampleTests`, `SongLookupTests`

#### `tests/test_feedback.py`

*Feedback van een artiest: luisterpagina in het beatpack, code terug in DAWScanner.* — 83 regels

- **Importeert**: `delivery.py`, `feedback.py`, `indexer.py`
- **Extern**: `os`, `tempfile`, `unittest`, `zipfile`
- **Klassen**: `FeedbackTests`
- **Schrijft**: `projects`

#### `tests/test_fl_native.py`

*FL's eigen effecten: instellingen uit de plugindata lezen (zonder pedalboard).* — 133 regels

- **Importeert**: `engine/__init__.py`, `engine/wrappers.py`, `flp_parse.py`, `player.py`
- **Extern**: `os`, `struct`, `unittest`
- **Functies** (1): `ints`
- **Klassen**: `Eq2Tests`, `OtherEffectTests`, `SampleSettingsTests`

#### `tests/test_flp_parse.py`

*_(geen docstring)_* — 415 regels

- **Importeert**: `flp_parse.py`, `tests/flp_builder.py`
- **Extern**: `os`, `struct`, `tempfile`, `unittest`
- **Klassen**: `ParseFlpTests`, `ParseSongTests`, `MixerTests`

#### `tests/test_importer.py`

*Getallen uit pyflp: één NaN mag een heel project niet onleesbaar maken.* — 75 regels

- **Importeert**: `engine/__init__.py`, `engine/pyflp_compat.py`
- **Extern**: `construct`, `types`, `unittest`
- **Klassen**: `IntTests`, `_ClipItem`, `_Arrangement`, `_Arrangements`, `_Project`, `NanClipTests`, `LenientTextTests`

#### `tests/test_inbox.py`

*_(geen docstring)_* — 93 regels

- **Importeert**: `delivery.py`, `inbox.py`
- **Extern**: `json`, `os`, `tempfile`, `unittest`, `zipfile`
- **Klassen**: `ReceiveTests`, `RoundTripTests`

#### `tests/test_indexer.py`

*_(geen docstring)_* — 1901 regels

- **Importeert**: `indexer.py`, `tests/flp_builder.py`
- **Extern**: `os`, `shutil`, `sqlite3`, `tempfile`, `threading`, `time`, `unittest`
- **Klassen**: `IndexerTests`, `SoundQueryTests`, `IndexMaintenanceTests`, `ErrorLogTests`, `ContactTests`, `ContactTests`, `InvalidFilterTests`
- **Leest**: `folders`, `labels` ×5, `meta`, `projects` ×8, `sample_names` ×3, `sample_paths`, `samples` ×4, `sound_queries`
- **Schrijft**: `audio_files` ×4, `folders`, `labels` ×4, `meta`, `projects` ×11, `samples`
- **Beslissingen**: `D16`

#### `tests/test_keys.py`

*Toonsoort: de analyse in de engine, de opslag in de index en de achtergrondtaak.* — 208 regels

- **Importeert**: `engine/__init__.py`, `indexer.py`, `key_jobs.py`
- **Extern**: `json`, `numpy`, `os`, `struct`, `sys`, `tempfile`, `time`, `unittest`, `wave`
- **Functies** (2): `progression`, `drums`
- **Klassen**: `DetectTests`, `KeyIndexTests`, `KeyJobTests`, `TempoTests`
- **Leest**: `music_tracks`, `projects`
- **Schrijft**: `projects` ×2

#### `tests/test_knowledge_graph.py`

*De knowledge graph mag niet liegen: hij moet bij de code passen. Deze test bouwt de graph opnieuw in een tijdelijke map en vergelijkt hem met de versie die in de repo staat.* — 172 regels

- **Extern**: `json`, `os`, `subprocess`, `sys`, `tempfile`, `unittest`
- **Functies** (5): `read_json`, `read_text`, `strip_volatile`, `strip_timestamp`, `differences`
- **Klassen**: `KnowledgeGraphTests`

#### `tests/test_language.py`

*_(geen docstring)_* — 150 regels

- **Importeert**: `server.py`
- **Extern**: `http`, `json`, `os`, `re`, `tempfile`, `threading`, `unittest`
- **Klassen**: `LanguageTests`, `TranslationHygieneTests`, `PatternPlaceholderTests`

#### `tests/test_licensing.py`

*_(geen docstring)_* — 188 regels

- **Importeert**: `licensing.py`
- **Extern**: `json`, `os`, `tempfile`, `unittest`
- **Klassen**: `FakePolar`, `LicensingTests`

#### `tests/test_live.py`

*Live luisteren: een project horen zonder dat er een zip heen gaat.* — 199 regels

- **Importeert**: `indexer.py`, `server.py`, `tests/flp_builder.py`
- **Extern**: `http`, `json`, `os`, `tempfile`, `threading`, `time`, `unittest`, `wave`
- **Functies** (1): `write`
- **Klassen**: `LiveListenTests`
- **Leest**: `projects`, `sample_paths`, `samples`

#### `tests/test_logic.py`

*_(geen docstring)_* — 243 regels

- **Importeert**: `indexer.py`, `logic_parse.py`, `tests/flp_builder.py`
- **Extern**: `os`, `plistlib`, `tempfile`, `time`, `unittest`
- **Functies** (2): `chunk`, `project_data`
- **Klassen**: `LogicParseTests`, `LogicScanTests`
- **Schrijft**: `projects`

#### `tests/test_logic_arrange.py`

*_(geen docstring)_* — 85 regels

- **Importeert**: `logic_arrange.py`, `tests/logic_builder.py`
- **Extern**: `os`, `tempfile`, `unittest`, `wave`
- **Functies** (1): `beat_project`
- **Klassen**: `ArrangementTests`, `MixerTests`

#### `tests/test_logic_render.py`

*De Logic-mix in de engine, met een nep-soundfile zodat numpy genoeg is.* — 108 regels

- **Importeert**: `engine/logic_render.py`, `tests/logic_builder.py`
- **Extern**: `numpy`, `os`, `sys`, `tempfile`, `types`, `unittest`
- **Klassen**: `_FakeSoundFile`, `LogicRenderTests`, `TrackGainTests`

#### `tests/test_maintenance.py`

*Onderhoudspagina: de index tegen de schijf en veilige reparaties.* — 477 regels

- **Importeert**: `cleanup.py`, `indexer.py`, `maintenance.py`, `server.py`
- **Extern**: `http`, `json`, `os`, `tempfile`, `threading`, `time`, `unittest`
- **Klassen**: `MaintenanceTests`, `MaintenanceServerTests`
- **Leest**: `cleanup_items` ×2, `projects` ×8, `sample_names` ×3, `sample_paths` ×4, `samples` ×4
- **Schrijft**: `cleanup_items` ×2, `projects` ×4, `sample_names` ×2, `sample_paths` ×2, `samples` ×2

#### `tests/test_migrations.py`

*_(geen docstring)_* — 73 regels

- **Importeert**: `indexer.py`
- **Extern**: `sqlite3`, `tempfile`, `unittest`
- **Klassen**: `MigrationTests`
- **Leest**: `labels` ×2, `meta` ×2
- **Schrijft**: `labels`, `meta` ×2

#### `tests/test_mkbundle.py`

*_(geen docstring)_* — 271 regels

- **Importeert**: `mkbundle.py`
- **Extern**: `io`, `os`, `pathlib`, `re`, `subprocess`, `tarfile`, `tempfile`, `unittest`
- **Klassen**: `BundleTests`

#### `tests/test_music.py`

*Muziekalbums: tracks in de index, de API, en het album-zipformaat. Dezelfde bestandsnaam kan in meerdere albums zitten; een album is een lijst, geen map. De tests bouwen kleine wav-bestanden, zodat er geen echte muziek of netwerk nodig is.* — 648 regels

- **Importeert**: `albums.py`, `delivery.py`, `indexer.py`, `server.py`
- **Extern**: `http`, `json`, `os`, `sqlite3`, `stat`, `tempfile`, `threading`, `unittest`, `wave`, `zipfile`
- **Functies** (2): `make_wav`, `album_zip`
- **Klassen**: `MusicIndexTests`, `AlbumZipTests`, `MusicApiTests`, `MusicPickerTests`
- **Leest**: `audio_files`
- **Schrijft**: `audio_files`

#### `tests/test_packaging.py`

*Tests voor het inpakken: waar de app zijn bestanden vindt, welke poort hij pakt en hoe het losse scanproces in een pakket wordt gestart.* — 483 regels

- **Importeert**: `indexer.py`, `mkapp.py`, `places.py`, `resources.py`, `scan_manager.py`, `server.py`, `tests/flp_builder.py`
- **Extern**: `os`, `pathlib`, `socket`, `struct`, `subprocess`, `sys`, `tempfile`, `threading`, `time`, `unittest`
- **Functies** (2): `free_port`, `stop_serving`
- **Klassen**: `ResourceTests`, `PortTests`, `BrowserTests`, `WindowTests`, `WindowRunTests`, `WorkerCommandTests`, `WorkerEntryTests`, `DataPathTests`, `HomeFolderTests`, `IconTests`, `BuildScriptTests`
- **Leest**: `projects`

#### `tests/test_peers.py`

*_(geen docstring)_* — 695 regels

- **Importeert**: `albums.py`, `delivery.py`, `peers.py`, `server.py`, `tests/flp_builder.py`
- **Extern**: `http`, `json`, `os`, `tempfile`, `threading`, `time`, `unittest`, `wave`
- **Functies** (1): `write`
- **Klassen**: `CodeTests`, `TransferTests`, `DetectTests`, `ReceiverGraceTests`, `_FakeResponse`, `_FakeConnection`, `SendFileTests`

#### `tests/test_places.py`

*_(geen docstring)_* — 133 regels

- **Importeert**: `places.py`
- **Extern**: `os`, `tempfile`, `unittest`
- **Klassen**: `MountParsingTests`, `BrowseTests`

#### `tests/test_plugins.py`

*Plugins van de computer vinden en presets terugzetten (zonder echte plugins).* — 394 regels

- **Importeert**: `engine/__init__.py`, `engine/model.py`, `engine/wrappers.py`, `logic_arrange.py`, `render_jobs.py`, `server.py`
- **Extern**: `json`, `os`, `plistlib`, `struct`, `sys`, `tempfile`, `textwrap`, `time`, `types`, `unittest`
- **Functies** (2): `make_vst3`, `make_au`
- **Klassen**: `FakePlugin`, `ScanAndFindTests`, `StateTests`, `OpenPluginTests`, `CrossFormatTests`, `FlWrapperTests`, `LogicInsertTests`, `RenderInfoTests`, `EngineCommandTests`, `ServerPluginTests`

#### `tests/test_prune.py`

*_(geen docstring)_* — 82 regels

- **Importeert**: `indexer.py`
- **Extern**: `os`, `tempfile`, `unittest`
- **Klassen**: `PruneSharedAudioTests`
- **Leest**: `music_packs`, `music_tracks`
- **Schrijft**: `music_pack_tracks`, `music_packs`, `music_tracks`

#### `tests/test_releases.py`

*Releasebegeleiding: distributeurprofielen, deadline en BumaStemra. De app uploadt niets; deze tests controleren de profielen, de berekende uiterste uploaddatum, het werkblad en de routes die de browser openen.* — 870 regels

- **Importeert**: `indexer.py`, `releases.py`, `server.py`
- **Extern**: `datetime`, `http`, `json`, `os`, `tempfile`, `threading`, `time`, `unittest`
- **Klassen**: `ReleasePlanTests`, `ReleaseServerTests`, `ReleaseAgendaTests`, `ReleaseAgendaMigrationTests`, `ReleaseTracksAndSplitsTests`
- **Leest**: `contacts`, `projects`, `release_items` ×4, `release_splits`
- **Schrijft**: `music_album_tracks` ×2, `music_albums`, `music_tracks`, `projects` ×2, `release_items` ×2, `release_splits`

#### `tests/test_render_audit.py`

*Het rapport van de render-audit: fouten per soort en plek in de code.* — 41 regels

- **Importeert**: `render_audit.py`
- **Extern**: `os`, `tempfile`, `unittest`
- **Klassen**: `RenderAuditTests`

#### `tests/test_render_jobs.py`

*_(geen docstring)_* — 346 regels

- **Importeert**: `render_jobs.py`
- **Extern**: `json`, `os`, `sys`, `tempfile`, `textwrap`, `threading`, `time`, `unittest`, `wave`
- **Klassen**: `RenderQueueTests`, `EnginePythonTests`, `DeliveryTests`, `PlayingTracksTests`, `MixQueueTests`, `StopProcessTests`

#### `tests/test_routing.py`

*De mixer-routing van FL: bussen, sends, sidechain en inserts die nergens heen gaan.* — 71 regels

- **Importeert**: `engine/__init__.py`, `engine/model.py`, `engine/wrappers.py`
- **Extern**: `unittest`
- **Functies** (1): `mixer`
- **Klassen**: `RoutingTests`

#### `tests/test_scan_manager.py`

*_(geen docstring)_* — 251 regels

- **Importeert**: `indexer.py`, `scan_manager.py`, `tests/flp_builder.py`
- **Extern**: `json`, `os`, `subprocess`, `sys`, `tempfile`, `time`, `unittest`, `wave`
- **Klassen**: `ScanManagerTests`
- **Leest**: `projects`

#### `tests/test_server.py`

*_(geen docstring)_* — 2624 regels

- **Importeert**: `delivery.py`, `indexer.py`, `render_jobs.py`, `server.py`, `tests/flp_builder.py`, `tests/logic_builder.py`, `tests/test_audio.py`
- **Wordt gebruikt door**: `tests/test_shared.py`
- **Extern**: `contextlib`, `gzip`, `http`, `io`, `json`, `os`, `sqlite3`, `sys`, `tempfile`, `threading`, `time`, `unittest`, `urllib`, `wave`, `zipfile`
- **Klassen**: `ServerTests`, `LogicFolderAudioTests`, `CleanupApiTests`, `PlayerApiTests`, `AudioApiTests`, `WrappedOggTests`, `DeliveryApiTests`, `WindowFallbackTests`, `WebView2OfferTests`, `WindowReportTests`, `WindowedLogTests`, `LogicPlayerApiTests`, `CrossSiteTests`, `EngineRenderApiTests`, `ReceiveShareApiTests`
- **Leest**: `labels`, `projects`
- **Schrijft**: `audio_files`, `projects` ×2
- **Beslissingen**: `D16`

#### `tests/test_session_export.py`

*_(geen docstring)_* — 83 regels

- **Importeert**: `session_export.py`
- **Extern**: `json`, `os`, `shutil`, `tempfile`, `unittest`
- **Klassen**: `SessionExportTest`

#### `tests/test_shared.py`

*_(geen docstring)_* — 131 regels

- **Importeert**: `delivery.py`, `server.py`, `tests/test_server.py`
- **Extern**: `http`, `json`, `os`, `tempfile`, `threading`, `time`, `unittest`
- **Klassen**: `ExportListTests`, `SharedPageTests`

#### `tests/test_shared_album_edit.py`

*Gedeelde albums: de afzender bepaalt of de ontvanger mag aanpassen. Het manifest van een albumzip onthoudt die keuze, het pakket in de index ook, en de indexer weigert aanpassingen als de afzender nee zei.* — 138 regels

- **Importeert**: `albums.py`, `indexer.py`
- **Extern**: `os`, `tempfile`, `unittest`, `wave`
- **Functies** (1): `make_wav`
- **Klassen**: `AlbumManifestTests`, `PackPermissionTests`, `SharePresetTests`

#### `tests/test_track_render.py`

*Losse sporen: welke er zijn, en een solo-kopie waarin alleen dat spoor klinkt.* — 270 regels

- **Importeert**: `daw_render.py`, `flp_parse.py`, `indexer.py`, `render_jobs.py`, `server.py`, `tests/flp_builder.py`, `track_render.py`
- **Extern**: `os`, `struct`, `tempfile`, `unittest`
- **Functies** (2): `project`, `enabled_channels`
- **Klassen**: `TrackListTests`, `TrackRenderWithFlTests`, `MixTests`, `TrackQueueTests`, `TrackApiTests`
- **Schrijft**: `projects`

#### `tests/test_ui_markup.py`

*_(geen docstring)_* — 100 regels

- **Extern**: `os`, `re`, `unittest`
- **Functies** (1): `read`
- **Klassen**: `MarkupTests`

#### `tests/test_versions.py`

*_(geen docstring)_* — 38 regels

- **Importeert**: `indexer.py`
- **Extern**: `unittest`
- **Klassen**: `VersionNameTests`

#### `tests/test_webview2.py`

*_(geen docstring)_* — 115 regels

- **Importeert**: `webview2.py`
- **Extern**: `io`, `os`, `tempfile`, `unittest`
- **Functies** (2): `opener_for`, `failing_opener`
- **Klassen**: `FakeResponse`, `DownloadTests`, `InstallTests`

#### `tests/test_window.py`

*_(geen docstring)_* — 330 regels

- **Importeert**: `window.py`
- **Extern**: `os`, `sys`, `tempfile`, `types`, `unittest`
- **Klassen**: `FakeWebview`, `SupportTests`, `ProblemTests`, `ChromiumReadyTests`, `DiagnoseTests`, `AlertTests`, `FakeGtkWindow`, `FakeView`, `LinuxWindowTests`, `ShowTests`

## API-oppervlak

Elke route uit de dispatcher in `server.py`, met de `App`-methode die hem afhandelt, de modules die hij aanraakt en de poortwachters die hij afdwingt.

| Route | App-methode | Modules | Poortwachter | Fouten |
|---|---|---|---|---|
| `GET /api/access` | `access_report` | `access.py`, `indexer.py` | — | — |
| `POST /api/access` | `check_access` | — | same-origin, loopback | 403 |
| `POST /api/access/ask-macos` | `ask_system_folders` | `access.py` | same-origin, loopback | 403 |
| `POST /api/access/open-settings` | `open_access_settings` | `access.py` | same-origin, loopback | 400, 403 |
| `POST /api/access/report` | `access_report` | `access.py`, `indexer.py` | — | — |
| `GET /api/albums` | `albums` | `indexer.py` | — | — |
| `GET /api/artists` | `session` | `indexer.py` | — | — |
| `GET /api/artists/<param>` | `session` | `indexer.py` | — | 404 |
| `GET /api/audio-files` | `audio_files` | `indexer.py` | — | — |
| `GET /api/audio-files/:int` | `audio_file_path` | `indexer.py` | — | 404 |
| `GET /api/audio/:int` | `_serve_audio` | — | — | — |
| `POST /api/audio/scan` | `start_audio` | `scan_manager.py` | — | 409 |
| `GET /api/backup` | `export_backup` | `indexer.py` | — | — |
| `POST /api/backup` | `import_backup` | `indexer.py` | — | — |
| `GET /api/backups` | `backups` | `backup.py` | — | — |
| `POST /api/backups` | `backup_now` | `backup.py` | — | — |
| `GET /api/browse` | `—` | — | — | 400 |
| `GET /api/cleanup` | `cleanup_page` | `cleanup.py` | — | — |
| `POST /api/cleanup/empty` | `empty_trash` | `cleanup.py` | — | — |
| `POST /api/cleanup/purge` | `purge_trash` | `cleanup.py` | — | — |
| `POST /api/cleanup/restore` | `restore_trash` | `cleanup.py`, `indexer.py` | — | — |
| `POST /api/cleanup/scan` | `start_cleanup` | — | — | 409 |
| `POST /api/cleanup/trash` | `trash_audio` | `cleanup.py`, `indexer.py` | — | — |
| `POST /api/client-log` | `log_client_error` | `diagnostics.py` | loopback | 403 |
| `GET /api/contacts` | `contacts` | `indexer.py` | — | — |
| `POST /api/contacts` | `create_contact` | `indexer.py` | — | — |
| `DELETE /api/contacts/:int` | `delete_contact` | `indexer.py` | — | 404 |
| `PATCH /api/contacts/:int` | `update_contact` | `indexer.py` | — | 404 |
| `GET /api/contacts/:int/vcf` | `contacts_vcard` | `delivery.py`, `indexer.py` | — | 404 |
| `GET /api/contacts/vcf` | `contacts_vcard` | `delivery.py`, `indexer.py` | — | — |
| `GET /api/diagnostics` | `diagnostics_report` | `diagnostics.py` | loopback | 403 |
| `GET /api/diagnostics/report` | `diagnostics_report` | `diagnostics.py` | loopback | 403 |
| `GET /api/duplicates` | `duplicates` | `indexer.py` | — | — |
| `POST /api/duplicates/trash` | `trash_duplicates` | `cleanup.py`, `indexer.py` | — | 400 |
| `POST /api/export/beatpack` | `export_beatpack` | `delivery.py`, `feedback.py`, `indexer.py` | same-origin, loopback | 400, 403, 500 |
| `POST /api/export/folder` | `reveal_export_folder` | `indexer.py` | same-origin, loopback | 403, 500, 501 |
| `POST /api/export/reveal` | `reveal_export` | `indexer.py` | same-origin, loopback | 403, 500 |
| `GET /api/facets` | `facets` | `indexer.py` | — | — |
| `POST /api/feedback/import` | `import_feedback` | `feedback.py`, `indexer.py` | — | 400 |
| `GET /api/folders` | `folders` | `indexer.py` | — | — |
| `POST /api/folders/label` | `folder_label` | `indexer.py` | — | 404 |
| `POST /api/folders/sizes` | `start_sizes` | `scan_manager.py` | — | 409 |
| `POST /api/index/compact` | `start_compact` | `scan_manager.py` | — | 409 |
| `GET /api/insights` | `insights` | `indexer.py` | — | — |
| `GET /api/keys` | `keys.status` | `key_jobs.py` | — | — |
| `POST /api/keys/detect` | `keys.start` | `key_jobs.py` | — | — |
| `GET /api/labels` | `labels` | `indexer.py` | — | — |
| `POST /api/labels` | `create_label` | `indexer.py` | — | — |
| `DELETE /api/labels/:int` | `delete_label` | `indexer.py` | — | 404 |
| `PATCH /api/labels/:int` | `update_label` | `indexer.py` | — | 404 |
| `GET /api/lists` | `lists` | `indexer.py` | — | — |
| `POST /api/lists` | `create_list` | `indexer.py` | — | — |
| `DELETE /api/lists/:int` | `delete_list` | `indexer.py` | — | 404 |
| `POST /api/lists/:int/items` | `list_items` | `indexer.py` | — | — |
| `GET /api/live` | `peers.live_list` | `peers.py` | — | — |
| `GET /api/live/<param>/audio/:int` | `—` | — | — | — |
| `POST /api/live/share` | `live_share` | `peers.py` | same-origin, loopback | 400, 403 |
| `POST /api/live/stop` | `live_share` | `peers.py` | same-origin, loopback | 400, 403 |
| `GET /api/maintenance` | `maintenance_page` | — | — | — |
| `POST /api/maintenance/check` | `start_maintenance` | — | — | 409 |
| `POST /api/maintenance/repair` | `repair_maintenance` | `indexer.py`, `maintenance.py` | — | 400, 500 |
| `GET /api/music` | `music_page` | `inbox.py`, `indexer.py` | — | — |
| `POST /api/music/albums` | `create_music_album` | `indexer.py` | — | — |
| `DELETE /api/music/albums/:int` | `remove_music_pack_track` | `indexer.py` | — | 403, 404 |
| `PATCH /api/music/albums/:int` | `update_music_note` | `indexer.py` | — | 403, 404 |
| `POST /api/music/albums/:int/<param>` | `add_music_file` | `indexer.py`, `key_jobs.py` | same-origin, loopback | 403, 404, 409, 500, 501 |
| `POST /api/music/albums/:int/add` | `add_music_file` | `indexer.py`, `key_jobs.py` | — | 404 |
| `POST /api/music/albums/:int/assets` | `add_music_assets` | `indexer.py` | same-origin, loopback | 403, 404, 409, 500, 501 |
| `DELETE /api/music/albums/:int/assets/:int` | `remove_music_pack_track` | `indexer.py` | — | 403, 404 |
| `POST /api/music/albums/:int/board` | `save_music_board` | `indexer.py` | — | 404 |
| `POST /api/music/albums/:int/export` | `share_music_album` | `albums.py`, `indexer.py` | same-origin | 403, 404 |
| `POST /api/music/albums/:int/move` | `move_music_track` | `indexer.py` | — | 404 |
| `POST /api/music/albums/:int/notes` | `add_music_note` | `indexer.py` | — | 404 |
| `POST /api/music/albums/:int/pick` | `pick_music_for_album` | `indexer.py`, `key_jobs.py` | same-origin, loopback | 403, 404, 409, 500, 501 |
| `POST /api/music/albums/:int/tracks` | `add_music_tracks` | `indexer.py` | — | 404 |
| `DELETE /api/music/albums/:int/tracks/:int` | `remove_music_pack_track` | `indexer.py` | — | 403, 404 |
| `GET /api/music/assets/:int/file` | `music_asset_path` | `indexer.py` | — | 404 |
| `POST /api/music/import` | `receive_music_album` | `albums.py`, `inbox.py`, `indexer.py`, `key_jobs.py` | same-origin, loopback | 403, 409, 500, 501 |
| `DELETE /api/music/notes/:int` | `remove_music_pack_track` | `indexer.py` | — | 403, 404 |
| `PATCH /api/music/notes/:int` | `update_music_note` | `indexer.py` | — | 403, 404 |
| `DELETE /api/music/packs/:int` | `remove_music_pack_track` | `indexer.py` | — | 403, 404 |
| `PATCH /api/music/packs/:int` | `update_music_note` | `indexer.py` | — | 403, 404 |
| `POST /api/music/packs/:int/album` | `create_album_from_pack` | `indexer.py` | same-origin | 403, 404 |
| `POST /api/music/packs/:int/move` | `move_music_pack_track` | `indexer.py` | same-origin | 403, 404 |
| `POST /api/music/packs/:int/reveal` | `reveal_music_pack` | `indexer.py` | same-origin, loopback | 403, 404, 500, 501 |
| `DELETE /api/music/packs/:int/tracks/:int` | `remove_music_pack_track` | `indexer.py` | — | 403, 404 |
| `GET /api/music/search` | `search_music` | `indexer.py` | — | — |
| `POST /api/music/share` | `share_music_selection` | `albums.py`, `indexer.py` | same-origin | 403 |
| `GET /api/music/tracks/:int/audio` | `music_audio_path` | `indexer.py` | — | 404 |
| `GET /api/peers` | `peer_status` | `indexer.py`, `peers.py` | — | — |
| `GET /api/peers/catalog` | `peer_catalog` | `indexer.py`, `peers.py` | — | 400 |
| `POST /api/peers/connect` | `peer_connect` | `indexer.py`, `peers.py` | same-origin | 400, 403 |
| `POST /api/peers/contacts/connect` | `peer_contact_connect` | `indexer.py`, `peers.py` | same-origin | 400, 403, 404 |
| `POST /api/peers/contacts/forget` | `peer_contact_forget` | `indexer.py`, `peers.py` | same-origin | 400, 403, 404 |
| `POST /api/peers/contacts/reachable` | `peer_contacts_reachable` | `indexer.py` | same-origin | 400, 403, 404 |
| `POST /api/peers/contacts/rename` | `peer_contact_rename` | `indexer.py`, `peers.py` | same-origin | 400, 403, 404 |
| `POST /api/peers/contacts/save` | `peer_contact_save` | `indexer.py`, `peers.py` | same-origin | 400, 403, 404 |
| `POST /api/peers/forget` | `peer_forget` | `indexer.py`, `peers.py` | same-origin | 403 |
| `POST /api/peers/forget-projects` | `peer_forget_projects` | `indexer.py` | same-origin, loopback | 400, 403 |
| `GET /api/peers/projects` | `peer_projects` | `indexer.py` | — | — |
| `GET /api/peers/reachable` | `peer_reachable` | `peers.py` | — | — |
| `POST /api/peers/send` | `peer_send` | `albums.py`, `delivery.py`, `indexer.py`, `peers.py` | same-origin, loopback | 403 |
| `GET /api/peers/send/<param>` | `peer_job` | — | — | — |
| `POST /api/peers/send/<param>/cancel` | `cancel_peer_send` | — | — | — |
| `POST /api/peers/sync` | `peer_sync` | `indexer.py`, `peers.py` | same-origin, loopback | 400, 403 |
| `POST /api/pick-file` | `_pick_audio` | — | — | — |
| `POST /api/pick-folder` | `_pick_folder` | — | — | — |
| `GET /api/plugins` | `installed_plugins` | `indexer.py` | — | — |
| `GET /api/projects` | `projects` | `indexer.py` | — | — |
| `GET /api/projects/:int` | `project` | `audio_check.py`, `inbox.py`, `indexer.py`, `render_jobs.py` | — | 404 |
| `GET /api/projects/:int/ab` | `project_ab` | `indexer.py`, `render_jobs.py` | — | 404 |
| `GET /api/projects/:int/ab-audio` | `ab_audio_path` | `indexer.py`, `render_jobs.py` | — | 404 |
| `GET /api/projects/:int/bundle` | `bundle_audio` | `indexer.py` | — | 404 |
| `GET /api/projects/:int/bundle/:int` | `bundle_audio_path` | `indexer.py` | — | 404 |
| `POST /api/projects/:int/credits` | `session` | `indexer.py` | — | 400, 404 |
| `POST /api/projects/:int/effects` | `effects_audio` | `daw_render.py`, `indexer.py`, `render_jobs.py` | — | 404 |
| `GET /api/projects/:int/effects-audio` | `effects_audio_path` | `indexer.py`, `render_jobs.py` | — | 404 |
| `POST /api/projects/:int/export` | `export_project` | `delivery.py`, `indexer.py` | same-origin | 403, 404 |
| `POST /api/projects/:int/favorite` | `favorite` | `indexer.py` | — | 404 |
| `POST /api/projects/:int/key` | `keys.start` | `key_jobs.py` | — | 400, 404 |
| `POST /api/projects/:int/label` | `project_label` | `indexer.py` | — | 404 |
| `POST /api/projects/:int/launch` | `launch_project` | `indexer.py` | same-origin, loopback | 403, 404, 409, 501 |
| `POST /api/projects/:int/moments` | `—` | — | — | 400, 404 |
| `POST /api/projects/:int/note` | `—` | — | — | 404 |
| `POST /api/projects/:int/open` | `open_project` | `audio_check.py`, `inbox.py`, `indexer.py`, `render_jobs.py` | — | 404 |
| `GET /api/projects/:int/peaks` | `render_waveform` | `indexer.py` | — | 404 |
| `POST /api/projects/:int/peaks` | `save_waveform` | `indexer.py` | — | 400, 404 |
| `GET /api/projects/:int/player` | `player_payload` | `indexer.py`, `player.py` | — | 404 |
| `POST /api/projects/:int/render` | `link_render` | `audio_check.py`, `inbox.py`, `indexer.py`, `render_jobs.py` | — | 404 |
| `POST /api/projects/:int/render-audio` | `render_project` | `daw_render.py`, `indexer.py`, `render_jobs.py` | — | 404 |
| `GET /api/projects/:int/sample/:int` | `_serve_sample` | — | — | — |
| `POST /api/projects/:int/session` | `export_session` | `indexer.py`, `render_jobs.py`, `session_export.py` | — | 404, 409 |
| `POST /api/projects/:int/stems` | `render_project` | `daw_render.py`, `indexer.py`, `render_jobs.py` | — | 404 |
| `POST /api/projects/:int/tags` | `—` | — | — | 404 |
| `GET /api/projects/:int/tracks` | `project_tracks` | `daw_render.py`, `indexer.py`, `render_jobs.py`, `track_render.py` | — | 400, 404 |
| `GET /api/projects/:int/versions` | `project_versions` | `indexer.py` | — | 404 |
| `POST /api/projects/favorite` | `projects_favorite` | `indexer.py` | — | — |
| `POST /api/projects/label` | `projects_label` | `indexer.py` | — | — |
| `GET /api/random` | `random_project` | `indexer.py` | — | — |
| `POST /api/reconnect` | `reconnect` | `indexer.py`, `places.py` | same-origin, loopback | 403 |
| `GET /api/release/agenda` | `release_agenda` | `indexer.py`, `releases.py` | — | — |
| `POST /api/release/agenda` | `create_release_plan` | `indexer.py`, `releases.py` | loopback | 400, 403 |
| `DELETE /api/release/agenda/:int` | `delete_release_plan` | `indexer.py` | — | 404 |
| `PATCH /api/release/agenda/:int` | `update_release_plan` | `indexer.py`, `releases.py` | — | 404 |
| `GET /api/release/agenda/:int/cover` | `release_cover_path` | `indexer.py` | — | 404 |
| `POST /api/release/agenda/:int/cover` | `set_release_cover` | `indexer.py`, `releases.py` | same-origin, loopback | 400, 403, 404, 409, 500, 501 |
| `POST /api/release/agenda/:int/items` | `add_release_item` | `indexer.py` | loopback | 400, 403, 404 |
| `DELETE /api/release/agenda/:int/items/:int` | `remove_release_item` | `indexer.py` | — | 404 |
| `PATCH /api/release/agenda/:int/items/:int` | `update_release_item` | `indexer.py` | — | 404 |
| `POST /api/release/agenda/:int/items/<param>/splits` | `replace_release_splits` | `indexer.py` | loopback | 400, 403, 404 |
| `POST /api/release/export` | `export_release` | `delivery.py`, `indexer.py`, `releases.py` | loopback | 400, 403, 500 |
| `POST /api/release/open` | `open_release_link` | `releases.py` | loopback | 400, 403, 500, 503 |
| `GET /api/release/profiles` | `release_profiles` | `releases.py` | — | — |
| `POST /api/release/reveal` | `reveal_release_folder` | `indexer.py` | loopback | 400, 403, 500, 503 |
| `GET /api/renders` | `render_status` | `daw_render.py`, `indexer.py`, `render_jobs.py` | — | — |
| `POST /api/renders/:int/reveal` | `reveal_render` | `render_jobs.py` | same-origin, loopback | 400, 403, 500 |
| `POST /api/renders/batch` | `render_batch` | `daw_render.py`, `indexer.py`, `render_jobs.py` | — | — |
| `POST /api/renders/folder` | `open_render_folder` | `indexer.py`, `render_jobs.py` | same-origin, loopback | 400, 403, 500, 501 |
| `GET /api/renders/slow-plugins` | `slow_plugins` | `render_jobs.py` | — | — |
| `POST /api/renders/slow-plugins/forget` | `forget_slow_plugins` | `render_jobs.py` | — | — |
| `POST /api/renders/stop` | `renders.stop` | `render_jobs.py` | — | — |
| `POST /api/samples/auto` | `link_samples_auto` | `indexer.py` | — | — |
| `POST /api/samples/link` | `link_sample` | `indexer.py` | — | — |
| `GET /api/samples/missing` | `missing_samples` | `indexer.py` | — | — |
| `GET /api/samples/usage` | `sample_usage` | `indexer.py` | — | — |
| `POST /api/scan` | `scanner.start` | `scan_manager.py` | — | — |
| `POST /api/scan/stop` | `stop_scan` | `scan_manager.py` | — | — |
| `GET /api/settings` | `settings` | `indexer.py` | — | — |
| `PUT /api/settings` | `save_settings` | `indexer.py` | — | — |
| `POST /api/share/receive` | `receive_share` | `inbox.py`, `indexer.py`, `scan_manager.py` | same-origin, loopback | 403, 409, 500, 501 |
| `GET /api/shared` | `shared_overview` | `delivery.py`, `inbox.py`, `indexer.py` | — | — |
| `GET /api/sounds` | `sounds` | `indexer.py` | — | — |
| `GET /api/sounds/matches` | `sound_matches` | `indexer.py` | — | — |
| `POST /api/sounds/scan` | `start_queries` | `scan_manager.py` | — | 409 |
| `GET /api/state` | `state` | `indexer.py`, `render_jobs.py`, `scan_manager.py` | — | — |
| `POST /api/system/sound-settings` | `—` | — | same-origin, loopback | 403 |
| `GET /api/trash/<param>/:int` | `trash_audio_path` | `cleanup.py` | — | 404 |
| `POST /api/wetransfer` | `send_with_wetransfer` | `indexer.py` | same-origin, loopback | 400, 403, 500 |

Routes die de UI niet aanroept (bedoeld voor externe tools, tests of de meegeleverde scripts): `GET /api/audio-files/:int`, `GET /api/audio/:int`, `GET /api/contacts/:int/vcf`, `GET /api/contacts/vcf`, `GET /api/diagnostics`, `GET /api/diagnostics/report`, `GET /api/live`, `GET /api/live/<param>/audio/:int`, `POST /api/music/albums/:int/<param>`, `GET /api/music/assets/:int/file`, `GET /api/music/tracks/:int/audio`, `GET /api/projects/:int/ab-audio`.

## Datamodel

Het schema staat in `indexer.py` (`SCHEMA`) en wordt bij het starten aangevuld met `init_db()`/`_migrate()`; een nieuwe kolom hoort daar én in de migratie te staan.

| Tabel | Kolommen | Leest | Schrijft |
|---|---|---|---|
| `artist_picks` | artist, project_id, verdict, updated_at | `artists.py` | `artists.py` |
| `artist_sent` | artist, project_id, pack, sent_at | `artists.py` | `artists.py` |
| `audio_files` | id, path, root, dir, name, size, mtime, duration… | `dawscanner.py`, `indexer.py`, `server.py`, `tests/test_audio.py`, `tests/test_music.py` | `indexer.py`, `tests/test_cli.py`, `tests/test_indexer.py`, `tests/test_music.py`, `tests/test_server.py` |
| `beatpacks` | token, name, project_ids, created_at | `feedback.py` | `feedback.py` |
| `cleanup_items` | id, project_id, project, project_dir, channel, channel_name, path, name… | `cleanup.py`, `maintenance.py`, `server.py`, `tests/test_maintenance.py` | `cleanup.py`, `maintenance.py`, `server.py`, `tests/test_maintenance.py` |
| `contacts` | id, name, role, email, phone, org, note, tailscale… | `indexer.py`, `tests/test_releases.py` | `indexer.py` |
| `folders` | path, root, size, files, audio_size, audio_files, updated_at | `indexer.py`, `tests/test_indexer.py` | `indexer.py`, `tests/test_indexer.py` |
| `labels` | id, name, color, position, created_at | `dawscanner.py`, `indexer.py`, `server.py`, `tests/test_indexer.py`, `tests/test_migrations.py`, `tests/test_server.py` | `indexer.py`, `tests/test_indexer.py`, `tests/test_migrations.py` |
| `list_items` | list_id, project_id, added_at | `indexer.py` | `indexer.py` |
| `lists` | id, name, created_at | `indexer.py` | `indexer.py` |
| `meta` | key, value | `cleanup.py`, `indexer.py`, `tests/test_backup.py`, `tests/test_indexer.py`, `tests/test_migrations.py` | `cleanup.py`, `indexer.py`, `tests/test_backup.py`, `tests/test_indexer.py`, `tests/test_migrations.py` |
| `music_album_assets` | return, return | `indexer.py` | `indexer.py` |
| `music_album_boards` | album_id, data, updated_at | `indexer.py` | `indexer.py` |
| `music_album_notes` | id, album_id, body, created_at, updated_at | `indexer.py` | `indexer.py` |
| `music_album_tracks` | album_id, track_id, position | `indexer.py` | `indexer.py`, `tests/test_releases.py` |
| `music_albums` | id, name, artist, note, from_name, created_at, updated_at | `indexer.py` | `indexer.py`, `tests/test_releases.py` |
| `music_pack_tracks` | pack_id, track_id, position | `indexer.py` | `indexer.py`, `tests/test_prune.py` |
| `music_packs` | id, name, artist, note, from_name, folder, allow_edit, created_at | `indexer.py`, `tests/test_prune.py` | `indexer.py`, `tests/test_prune.py` |
| `music_tracks` | id, path, name, title, artist, duration, format, size… | `indexer.py`, `tests/test_keys.py`, `tests/test_prune.py` | `indexer.py`, `tests/test_prune.py`, `tests/test_releases.py` |
| `peer_projects` | fingerprint, peer, name, title, kind, tempo, category, size… | `indexer.py` | `indexer.py` |
| `plugins` | project_id, name | `indexer.py` | `indexer.py` |
| `project_credits` | id, project_id, contact_id, name, role, share, created_at | `indexer.py` | `indexer.py` |
| `project_moments` | id, project_id, seconds, body, author, created_at | `artists.py`, `feedback.py`, `indexer.py` | `feedback.py`, `indexer.py` |
| `project_notes` | project_id, body, updated_at | `indexer.py` | `indexer.py` |
| `project_tags` | project_id, tag | `indexer.py` | `indexer.py` |
| `projects` | id, path, kind, root, name, dir, size, mtime… | `artists.py`, `cleanup.py`, `dawscanner.py`, `feedback.py`, `indexer.py`, `maintenance.py`, `render_audit.py`, `server.py`, `tests/test_audio.py`, `tests/test_cli.py`, `tests/test_indexer.py`, `tests/test_keys.py`, `tests/test_live.py`, `tests/test_maintenance.py`, `tests/test_packaging.py`, `tests/test_releases.py`, `tests/test_scan_manager.py`, `tests/test_server.py` | `indexer.py`, `maintenance.py`, `server.py`, `tests/test_artists.py`, `tests/test_audio.py`, `tests/test_cleanup.py`, `tests/test_cli.py`, `tests/test_daw_render.py`, `tests/test_feedback.py`, `tests/test_indexer.py`, `tests/test_keys.py`, `tests/test_logic.py`, `tests/test_maintenance.py`, `tests/test_releases.py`, `tests/test_server.py`, `tests/test_track_render.py` |
| `release_items` | id, release_id, position, kind, project_id, track_id, title, status… | `indexer.py`, `tests/test_releases.py` | `indexer.py`, `tests/test_releases.py` |
| `release_plan_tracks` | release_id, project_id, position | `indexer.py` | `indexer.py` |
| `release_plans` | id, name, distributor, release_date, status, kind, artist, note… | `indexer.py` | `indexer.py` |
| `release_splits` | id, item_id, contact_id, name, role, share, status, created_at | `indexer.py`, `tests/test_releases.py` | `indexer.py`, `tests/test_releases.py` |
| `render_peaks` | path, peaks, duration, updated_at | `indexer.py` | `indexer.py` |
| `sample_names` | id, raw | `cleanup.py`, `indexer.py`, `maintenance.py`, `player.py`, `tests/test_cleanup.py`, `tests/test_cli.py`, `tests/test_indexer.py`, `tests/test_maintenance.py` | `indexer.py`, `maintenance.py`, `tests/test_cleanup.py`, `tests/test_cli.py`, `tests/test_maintenance.py` |
| `sample_paths` | id, path | `cleanup.py`, `indexer.py`, `maintenance.py`, `player.py`, `server.py`, `tests/test_cleanup.py`, `tests/test_indexer.py`, `tests/test_live.py`, `tests/test_maintenance.py` | `indexer.py`, `maintenance.py`, `tests/test_cleanup.py`, `tests/test_maintenance.py` |
| `samples` | project_id, name_id, status, path_id | `cleanup.py`, `indexer.py`, `maintenance.py`, `player.py`, `server.py`, `tests/test_indexer.py`, `tests/test_live.py`, `tests/test_maintenance.py` | `indexer.py`, `maintenance.py`, `tests/test_cleanup.py`, `tests/test_cli.py`, `tests/test_indexer.py`, `tests/test_maintenance.py` |
| `settings` | key, value | `indexer.py` | `indexer.py` |
| `sound_queries` | term, dir, seen_at | `indexer.py`, `tests/test_indexer.py` | `indexer.py` |

## Frontend → API

`web/app.js` is één script zonder buildstap en roept de API via de `api()`-helper aan. Deze tabel is de brug tussen een UI-wijziging en een serverwijziging.

| Bestand | Endpoint |
|---|---|
| `web/app.js` | `GET /api/projects` |
| `web/app.js` | `GET /api/facets` |
| `web/app.js` | `GET /api/labels` |
| `web/app.js` | `POST /api/labels` |
| `web/app.js` | `POST /api/projects/:int/label` |
| `web/app.js` | `POST /api/folders/label` |
| `web/app.js` | `DELETE /api/labels/:int` |
| `web/app.js` | `PATCH /api/labels/:int` |
| `web/app.js` | `GET /api/contacts` |
| `web/app.js` | `POST /api/contacts` |
| `web/app.js` | `DELETE /api/contacts/:int` |
| `web/app.js` | `PATCH /api/contacts/:int` |
| `web/app.js` | `POST /api/live/share` |
| `web/app.js` | `POST /api/projects/:int/export` |
| `web/app.js` | `POST /api/wetransfer` |
| `web/app.js` | `POST /api/export/reveal` |
| `web/app.js` | `GET /api/insights` |
| `web/app.js` | `GET /api/folders` |
| `web/app.js` | `GET /api/albums` |
| `web/app.js` | `POST /api/index/compact` |
| `web/app.js` | `GET /api/backup` |
| `web/app.js` | `POST /api/backup` |
| `web/app.js` | `POST /api/folders/sizes` |
| `web/app.js` | `GET /api/audio-files` |
| `web/app.js` | `POST /api/audio/scan` |
| `web/app.js` | `GET /api/sounds` |
| `web/app.js` | `GET /api/sounds/matches` |
| `web/app.js` | `POST /api/sounds/scan` |
| `web/app.js` | `GET /api/cleanup` |
| `web/app.js` | `GET /api/maintenance` |
| `web/app.js` | `POST /api/maintenance/check` |
| `web/app.js` | `POST /api/maintenance/repair` |
| `web/app.js` | `POST /api/cleanup/scan` |
| `web/app.js` | `POST /api/cleanup/trash` |
| `web/app.js` | `POST /api/cleanup/restore` |
| `web/app.js` | `POST /api/cleanup/purge` |
| `web/app.js` | `POST /api/cleanup/empty` |
| `web/app.js` | `POST /api/projects/:int/launch` |
| `web/app.js` | `POST /api/projects/:int/favorite` |
| `web/app.js` | `GET /api/random` |
| `web/app.js` | `GET /api/duplicates` |
| `web/app.js` | `GET /api/state` |
| `web/app.js` | `GET /api/lists` |
| `web/app.js` | `POST /api/lists` |
| `web/app.js` | `POST /api/lists/:int/items` |
| `web/app.js` | `DELETE /api/lists/:int` |
| `web/app.js` | `POST /api/projects/:int/render-audio` |
| `web/app.js` | `POST /api/renders/batch` |
| `web/app.js` | `POST /api/renders/stop` |
| `web/app.js` | `GET /api/renders` |
| `web/app.js` | `GET /api/projects/:int` |
| `web/app.js` | `POST /api/export/beatpack` |
| `web/app.js` | `POST /api/renders/:int/reveal` |
| `web/app.js` | `GET /api/settings` |
| `web/app.js` | `PUT /api/settings` |
| `web/app.js` | `POST /api/projects/label` |
| `web/app.js` | `POST /api/projects/favorite` |
| `web/app.js` | `POST /api/projects/:int/effects` |
| `web/app.js` | `GET /api/projects/:int/bundle` |
| `web/app.js` | `POST /api/access/report` |
| `web/app.js` | `POST /api/access/ask-macos` |
| `web/app.js` | `POST /api/access/open-settings` |
| `web/app.js` | `GET /api/browse` |
| `web/app.js` | `POST /api/samples/link` |
| `web/app.js` | `GET /api/samples/missing` |
| `web/app.js` | `GET /api/backups` |
| `web/app.js` | `POST /api/backups` |
| `web/app.js` | `POST /api/pick-folder` |
| `web/app.js` | `GET /api/access` |
| `web/app.js` | `POST /api/access` |
| `web/app.js` | `POST /api/music/albums/:int/board` |
| `web/app.js` | `GET /api/music/search` |
| `web/app.js` | `POST /api/music/albums/:int/add` |
| `web/app.js` | `POST /api/music/albums/:int/tracks` |
| `web/app.js` | `POST /api/music/albums/:int/assets` |
| `web/app.js` | `DELETE /api/music/albums/:int/assets/:int` |
| `web/app.js` | `POST /api/music/albums/:int/notes` |
| `web/app.js` | `DELETE /api/music/notes/:int` |
| `web/app.js` | `PATCH /api/music/notes/:int` |
| `web/app.js` | `GET /api/music` |
| `web/app.js` | `DELETE /api/music/albums/:int` |
| `web/app.js` | `PATCH /api/music/albums/:int` |
| `web/app.js` | `POST /api/music/albums` |
| `web/app.js` | `POST /api/music/share` |
| `web/app.js` | `POST /api/music/packs/:int/album` |
| `web/app.js` | `POST /api/music/packs/:int/reveal` |
| `web/app.js` | `DELETE /api/music/packs/:int` |
| `web/app.js` | `PATCH /api/music/packs/:int` |
| `web/app.js` | `POST /api/music/packs/:int/move` |
| `web/app.js` | `DELETE /api/music/packs/:int/tracks/:int` |
| `web/app.js` | `POST /api/music/albums/:int/move` |
| `web/app.js` | `DELETE /api/music/albums/:int/tracks/:int` |
| `web/app.js` | `POST /api/music/albums/:int/pick` |
| `web/app.js` | `POST /api/music/albums/:int/export` |
| `web/app.js` | `POST /api/music/import` |
| `web/app.js` | `GET /api/shared` |
| `web/app.js` | `POST /api/peers/contacts/save` |
| `web/app.js` | `POST /api/live/stop` |
| `web/app.js` | `GET /api/peers` |
| `web/app.js` | `POST /api/peers/connect` |
| `web/app.js` | `POST /api/peers/forget` |
| `web/app.js` | `POST /api/peers/contacts/connect` |
| `web/app.js` | `POST /api/peers/contacts/forget` |
| `web/app.js` | `POST /api/peers/contacts/rename` |
| `web/app.js` | `POST /api/peers/send` |
| `web/app.js` | `POST /api/peers/contacts/reachable` |
| `web/app.js` | `GET /api/peers/send/<param>` |
| `web/app.js` | `POST /api/peers/send/<param>/cancel` |
| `web/app.js` | `GET /api/peers/reachable` |
| `web/app.js` | `POST /api/export/folder` |
| `web/app.js` | `POST /api/share/receive` |
| `web/app.js` | `POST /api/scan` |
| `web/app.js` | `POST /api/scan/stop` |
| `web/app.js` | `POST /api/reconnect` |
| `web/app.js` | `POST /api/projects/:int/open` |
| `web/app.js` | `GET /api/projects/:int/tracks` |
| `web/app.js` | `POST /api/projects/:int/stems` |
| `web/app.js` | `POST /api/renders/folder` |
| `web/app.js` | `POST /api/projects/:int/render` |
| `web/app.js` | `GET /api/projects/:int/versions` |
| `web/app.js` | `GET /api/projects/:int/peaks` |
| `web/app.js` | `POST /api/projects/:int/peaks` |
| `web/app.js` | `GET /api/projects/:int/ab` |
| `web/app.js` | `GET /api/samples/usage` |
| `web/app.js` | `GET /api/artists` |
| `web/app.js` | `GET /api/artists/<param>` |
| `web/app.js` | `POST /api/feedback/import` |
| `web/app.js` | `POST /api/projects/:int/credits` |
| `web/app.js` | `POST /api/projects/:int/moments` |
| `web/app.js` | `GET /api/projects/:int/player` |
| `web/app.js` | `GET /api/keys` |
| `web/app.js` | `POST /api/keys/detect` |
| `web/app.js` | `GET /api/peers/projects` |
| `web/app.js` | `GET /api/peers/catalog` |
| `web/app.js` | `POST /api/peers/sync` |
| `web/app.js` | `POST /api/peers/forget-projects` |
| `web/app.js` | `POST /api/samples/auto` |
| `web/app.js` | `GET /api/renders/slow-plugins` |
| `web/app.js` | `POST /api/renders/slow-plugins/forget` |
| `web/app.js` | `GET /api/release/profiles` |
| `web/app.js` | `GET /api/release/agenda` |
| `web/app.js` | `POST /api/release/agenda` |
| `web/app.js` | `POST /api/release/agenda/:int/items` |
| `web/app.js` | `POST /api/release/export` |
| `web/app.js` | `POST /api/release/reveal` |
| `web/app.js` | `POST /api/release/open` |
| `web/app.js` | `DELETE /api/release/agenda/:int/items/:int` |
| `web/app.js` | `PATCH /api/release/agenda/:int/items/:int` |
| `web/app.js` | `POST /api/release/agenda/:int/items/<param>/splits` |
| `web/app.js` | `DELETE /api/release/agenda/:int` |
| `web/app.js` | `PATCH /api/release/agenda/:int` |
| `web/app.js` | `GET /api/release/agenda/:int/cover` |
| `web/app.js` | `POST /api/release/agenda/:int/cover` |
| `web/app.js` | `POST /api/projects/:int/note` |
| `web/app.js` | `POST /api/projects/:int/tags` |
| `web/app.js` | `POST /api/projects/:int/session` |
| `web/app.js` | `POST /api/projects/:int/key` |
| `web/app.js` | `POST /api/pick-file` |
| `web/app.js` | `POST /api/system/sound-settings` |
| `web/app.js` | `POST /api/client-log` |
| `web/app.js` | `GET /api/plugins` |
| `web/app.js` | `POST /api/duplicates/trash` |
| `web/guide.js` | `GET /api/settings` |
| `web/guide.js` | `PUT /api/settings` |
| `web/guide.js` | `GET /api/projects/:int` |

## Architectuurbeslissingen

Dit is het deel dat niet uit de code te lezen is: waarom het zo is, en wat je niet mag breken. De lijst staat in `knowledge-graph/decisions.json`; een refresh laat hem staan en controleert alleen of de genoemde modules nog bestaan.

### `D01` — Geen framework en geen buildstap

**Waarom.** De app moet zonder installatie draaien: Python 3.10+ en een browser. Een framework of bundler voegt een toolchain en versiepinning toe aan iets wat in de kern één proces met een JSON-API is. server.py is daarom een kleine dispatcher op padsegmenten en web/ is HTML/CSS/JS die de browser direct laadt.

**Raakt.** `server.py`, `resources.py`, `web/app.js`, `web/index.html`

**Invarianten.**

- server.py blijft op `http.server`; geen Flask/FastAPI/Django in requirements.txt.
- web/ heeft geen buildstap: index.html laadt themes.js, app.js en session.js direct.
- Een nieuwe route is een tak in `Handler.do_GET`/`do_POST`/`do_PATCH`/`do_DELETE`/`do_PUT` plus een methode op `App` — geen decorator of route-tabel.
- De enige runtime-dependencies zijn pywebview en pillow (voor het eigen venster); de engine heeft een eigen requirements-bestand.

**Bron.** README.md › Hoe het werkt, requirements.txt

### `D02` — Eén SQLite-bestand is de bron van waarheid

**Waarom.** De index moet een scan en een herstart overleven, door twee processen tegelijk gelezen kunnen worden en zonder de app leesbaar blijven. Eén bestand (`index.db`) met een vast schema en migraties betekent dat het scanproces en de server elkaars werk zien zonder IPC. Geen ORM: schema en queries staan naast elkaar in indexer.py.

**Raakt.** `indexer.py`, `backup.py`, `cleanup.py`

**Invarianten.**

- Het schema staat in `SCHEMA` in indexer.py; een wijziging hoort ook in `_migrate()` en moet op een bestaande index werken.
- Elke verbinding loopt via `indexer.connect()`/`indexer.session()`; geen eigen `sqlite3.connect` in andere modules.
- Schrijven gebeurt in korte transacties, zodat het scanproces en de server elkaar niet blokkeren.
- Een nieuwe tabel of kolom betekent ook: tests in tests/test_indexer.py en de knowledge graph verversen.

**Bron.** README.md › Hoe het werkt, indexer.py › SCHEMA

### `D03` — Scannen draait in een eigen proces

**Waarom.** Een scan over een netwerkshare duurt lang en mag niet stoppen als de browser of de server stopt. De UI start daarom via `ScanManager` een los Python-proces met een eigen sessie; dat proces schrijft voortgang naar `<index.db>.scan.json` en de server leest alleen dat bestand.

**Raakt.** `scan_manager.py`, `indexer.py`, `server.py`

**Invarianten.**

- Geen scanwerk in een HTTP-verzoek: alleen starten, stoppen en status lezen.
- Voortgang is een bestand (status + log), geen gedeeld geheugen en geen socket.
- Het scanproces importeert indexer en nooit server.py.
- Stoppen is beleefd: het huidige bestand of de huidige map wordt afgerond; pas als het proces niet reageert wordt het beëindigd.

**Bron.** README.md › Scannen op de achtergrond, scan_manager.py (docstring)

### `D04` — De UI praat alleen via HTTP JSON met de server

**Waarom.** web/ is één pagina zonder gedeelde state met Python. Alles wat de UI weet komt uit `/api/...`, alles wat ze verandert gaat als JSON terug. Daardoor kan dezelfde UI in een browser, in een eigen venster en op een andere computer (Studio) werken.

**Raakt.** `web/app.js`, `server.py`

**Invarianten.**

- Geen server-side templates en geen Python-data die in HTML geïnjecteerd wordt.
- De UI gebruikt de `api()`-helper in web/app.js (zet Content-Type, geeft fouten als Error door).
- Een nieuwe UI-actie hoort bij een endpoint; bestaat dat endpoint niet, dan komt het eerst in server.py.
- Een nieuw endpoint is pas af als web/app.js (of session.js) het ook aanroept, of als bewust genoteerd is dat het voor externe tools is.

**Bron.** README.md › Hoe het werkt, web/app.js › api()

### `D05` — Loopback en same-origin in plaats van authenticatie

**Waarom.** Er is geen login. De server bindt op 127.0.0.1 en elke route die schrijft of een lokaal programma start, controleert `_same_origin()` (Origin/Referer tegen Host). Zo kan een andere website in je browser de API niet misbruiken. Acties die alleen op deze machine kunnen — bestandskiezer, project openen, WeTransfer, geluidsinstellingen — eisen daarnaast `is_loopback()`.

**Raakt.** `server.py`, `web/app.js`

**Invarianten.**

- Elke nieuwe schrijvende route roept `_same_origin()` aan; picker/launch-routes ook `is_loopback()`.
- Uploads dragen de eigen kop `X-DAWScanner-Upload`, die een vreemde site niet zonder CORS-preflight kan meesturen.
- De standaard bind is 127.0.0.1; de README waarschuwt expliciet tegen het openzetten op het netwerk.
- Authenticatie toevoegen betekent deze beslissing herzien en de graph bijwerken — niet stil een check toevoegen of weghalen.

**Bron.** README.md › Beperkingen, server.py › Handler._refuse_request/_same_origin

### `D06` — Niets wordt stilzwijgend gewijzigd of verwijderd

**Waarom.** De app beheert iemands projecten en samples. Opruimen gaat via een prullenbak met manifest (terug te zetten), een render is een koppeling naar een pad en geen kopie, exporteren kopieert alleen, en een ontbrekend bestand wordt gemeld in plaats van de hele actie te laten mislukken.

**Raakt.** `cleanup.py`, `delivery.py`, `inbox.py`, `indexer.py`

**Invarianten.**

- Geen `os.remove`/`os.rename` op gebruikersbestanden buiten cleanup.move_to_trash/restore/purge.
- Een gekoppelde render blijft een pad; verdwijnt het bestand, dan meldt de app dat en kun je opnieuw koppelen.
- De prullenbak overschrijft nooit: een bestaand doel krijgt een nieuwe naam.
- Definitief verwijderen is altijd een aparte, expliciete stap (purge/empty), nooit het gevolg van een andere actie.

**Bron.** README.md › Functies (Modus X), cleanup.py (docstring)

### `D07` — FLP en Logic worden zelf gelezen, best effort

**Waarom.** FL Studio en Logic zijn niet nodig en niet scriptbaar. flp_parse.py leest de chunks en de eventstream van het binaire FLP-formaat, logic_parse.py de plists en de tempo-map van een bundel. Het formaat is reverse engineered, dus onbekende events worden genegeerd en een leesfout blijft zichtbaar in de lijst.

**Raakt.** `flp_parse.py`, `logic_parse.py`, `logic_arrange.py`, `audio_meta.py`

**Invarianten.**

- Nooit schrijven in een .flp of .logicx.
- Onbekende of nieuwe events overslaan, nooit laten crashen; een onleesbaar bestand blijft zichtbaar met een foutbadge.
- `parse_flp()` levert metadata, `parse_flp_song()` de structuur voor de speler; die twee blijven gescheiden.
- De engine leest FLP's via pyflp (eigen pad), niet via flp_parse.

**Bron.** README.md › Beperkingen, README.md › Hoe het werkt

### `D08` — Renders in een eigen proces, één tegelijk

**Waarom.** Een VST of plugin kan crashen of blijven hangen. Elke render start daarom een apart proces (`python -m engine.cli`), zodat alleen dat proces omvalt. De wachtrij doet er één tegelijk, omdat numpy en de plugins al alle kernen gebruiken.

**Raakt.** `render_jobs.py`, `engine/cli.py`, `engine/render.py`, `server.py`

**Invarianten.**

- Geen plugin of engine-import in het serverproces.
- De wachtrij (`render_jobs.RenderQueue`) is de enige plek die engine-processen start.
- Een render is klaar of mislukt; een half geschreven bestand wordt niet als render gekoppeld.
- De engine-requirements staan apart in requirements-engine.txt.

**Bron.** render_jobs.py (docstring), README.md › Een .dmg voor macOS en een .exe voor Windows

### `D09` — De engine is optioneel en geïsoleerd

**Waarom.** De engine heeft numpy, pyflp, pedalboard en soundfile nodig; de app zelf niet. Daarom is engine/ een pakket met een eigen requirements-bestand dat alleen door engine.cli geïmporteerd wordt. Wie de engine niet installeert houdt een werkende app; `render_jobs.engine_problem` vertelt wat er ontbreekt.

**Raakt.** `engine/__init__.py`, `engine/model.py`, `engine/importer.py`, `engine/pyflp_compat.py`, `engine/effects.py`

**Invarianten.**

- Geen `import engine…` in server.py of een andere rootmodule; alleen render_jobs start het als proces.
- pyflp blijft vastgepind op 2.2.1, want engine/pyflp_compat.py patcht interne klassen.
- engine/model.py is het contract tussen importer, render, effects en export.
- Een ontbrekende engine is een nette melding (knop uit, reden erbij), geen crash.

**Bron.** engine/__init__.py (docstring), requirements-engine.txt

### `D10` — De projectspeler is een schets, geen mixdown

**Waarom.** De browser speelt alleen wat zonder plugins kan klinken: sampler- en audio-clip-kanalen. Synths, VST's, mixer-effects en automation blijven stil, en noten worden niet geloopt. Dat is een bewuste grens: een echte mixdown vraagt de engine of FL Studio zelf.

**Raakt.** `player.py`, `flp_parse.py`, `web/app.js`

**Invarianten.**

- player.py levert alleen data (noten, clips, mixerstanden) en mixt niets.
- De browser mixt met Web Audio en schedule't met een kleine lookahead; samples komen met Range-support uit de server.
- Stilte of ontbrekende samples worden gemeld in de UI, niet verzwegen.
- De caches in player.py zijn sleutel op pad+grootte+mtime; wijzig die sleutel niet zonder de UI-flow te controleren.

**Bron.** README.md › Beperkingen, player.py (docstring)

### `D11` — De index is incrementeel op pad, grootte en mtime

**Waarom.** Een share kan tienduizenden bestanden bevatten. Ongewijzigde bestanden (zelfde pad, grootte en mtime) worden niet opnieuw geparseerd, en duplicaten worden alleen gehasht als twee bestanden dezelfde grootte hebben. Zo blijft een tweede scan over dezelfde share snel.

**Raakt.** `indexer.py`, `scan_manager.py`

**Invarianten.**

- De cachesleutel is (pad, size, mtime); verander hem niet zonder de bestaande index te migreren.
- Hashen is duur: alleen bij gelijke grootte, en het resultaat blijft in de projects-tabel (hash/dedupe_key).
- Een afgebroken of mislukte scan laat bestaande rijen staan; er wordt nooit 'opgeruimd' op grond van een halve scan.
- Samples worden per project opgeslagen met status ok/missing/factory; die drie waarden zijn de basis van de filters.

**Bron.** README.md › Functies (Incrementele scan), README.md › Hoe het werkt

### `D14` — Alles blijft lokaal; delen is een link of een bestand

**Waarom.** Er is geen account en geen upload naar een dienst. WeTransfer heeft geen openbare API, dus de app opent de site en zet de mail op het klembord. Een gedeeld project is een zip die je zelf verstuurt of in de ontvangstmap laat uitpakken. Een zip van vreemde komaf wordt als onbetrouwbaar behandeld.

**Raakt.** `delivery.py`, `inbox.py`, `server.py`

**Invarianten.**

- Geen netwerkverzoek met projectinhoud naar een derde partij.
- De zip wordt eerst gepland en gecontroleerd (past hij in de exportmap?), daarna pas geschreven.
- `inbox.receive` controleert elke naam uit een vreemde zip: geen absolute paden, geen `..`, geen symlinks, plafond op aantal en grootte, en nooit overschrijven.
- Een render die niet meer bestaat wordt gemeld; er wordt niet stilzwijgend een andere render gekozen.

**Bron.** README.md › Beperkingen, delivery.py (docstring), inbox.py (docstring)

### `D15` — Eén bron, drie verpakkingen

**Waarom.** Dezelfde code draait uit de bronmap, uit een zelfuitpakkend .run-bestand (Linux) of uit een .app/.exe (macOS/Windows). resources.py bepaalt waar de bestanden staan. In een pakket start het programma zichzelf opnieuw met `--worker` of `--render`, omdat de losse scripts daar niet meer bestaan.

**Raakt.** `resources.py`, `scan_manager.py`, `render_jobs.py`, `mkapp.py`, `mkbundle.py`, `window.py`

**Invarianten.**

- Elke module die eigen bestanden leest, gebruikt resources.resource()/base_dir(), geen `__file__`.
- In een pakket: `sys.executable` met `--worker`/`--render` in plaats van een scriptpad (zie scan_manager.worker_command en render_jobs.engine_command).
- De webmap wordt mee verpakt en via `web_dir` geserveerd.
- `--worker` en `--render` worden in server.py vóór main() afgehandeld.

**Bron.** README.md › Mappen wrappen tot een installatiebestand, scan_manager.py › worker_command

### `D16` — Tests bouwen hun eigen projecten en servers

**Waarom.** De suite moet overal kunnen draaien zonder echte FLP-bestanden, shares of netwerk. Daarom bouwt tests/flp_builder.py synthetische maar structureel geldige FLP-bestanden, en start tests/test_server.py een echte server op poort 0 met een tijdelijke database.

**Raakt.** `tests/flp_builder.py`, `tests/logic_builder.py`, `tests/test_server.py`, `tests/test_indexer.py`

**Invarianten.**

- Geen test die afhankelijk is van bestanden buiten de repo; een echte map komt alleen via FLP_TEST_DIR.
- HTTP-gedrag wordt getest via een echte server op 127.0.0.1:0, niet via een nagebootste handler.
- Een nieuwe module of route krijgt een test in het bijbehorende testbestand; de knowledge graph laat zien welke modules nog geen test hebben.

**Bron.** README.md › Tests, tests/test_server.py › create_server

### `D17` — Verzenden over Tailscale loopt als achtergrondtaak met voortgang en stopknop

**Waarom.** Een zip van een paar GB over Tailscale duurt lang. Zolang het verzoek bleef hangen, wist de gebruiker niet of er iets gebeurde en kon hij niet stoppen; ook de kaart zei 'connected' zolang er een code bewaard was, ook als de andere computer dicht was. Daarom start POST /api/peers/send met async=1 een taak in een thread, houdt App.peer_jobs de stand bij (sent/total, state) en levert GET /api/peers/send/<id> die stand op. Stoppen gaat met POST /api/peers/send/<id>/cancel: peers.send krijgt een threading.Event en controleert die tussen twee blokken van 1 MiB. GET /api/peers/reachable pingt de andere DAWScanner kort (2,5 s) en onthoudt het antwoord tien seconden, zodat pollen niet steeds een time-out afwacht.

**Raakt.** `server.py`, `peers.py`, `web/app.js`

**Invarianten.**

- Het gewone POST /api/peers/send zonder async blijft synchroon werken en houdt zijn antwoord.
- Er loopt hoogstens één verzending tegelijk; een tweede krijgt een 400 met uitleg.
- Een geannuleerde verzending eindigt als state 'cancelled', nooit als 'done'.
- peers.send controleert de stopvlag vóór elk blok, zodat er niets half wordt doorgestuurd zonder dat de andere kant het merkt.

**Bron.** tests/test_peers.py

### `D18` — De zelfuitpakkende installer werkt ook zonder GNU-realpath en sha256sum

**Waarom.** Het .run-pakket dat mkbundle.py maakt, draaide alleen op Linux: het eiste realpath -m en sha256sum. Op macOS bestaat realpath wel maar zonder -m, waardoor het script met een usage-regel stopte voordat er iets geinstalleerd was; sha256sum ontbreekt er helemaal. Nu controleert het script of realpath -m echt werkt, lost het pad anders zelf op (absoluut maken en . en .. opruimen) en gebruikt het shasum -a 256 als sha256sum ontbreekt. Zo zijn de tests van de installer ook op macOS zinvol in plaats van overgeslagen.

**Raakt.** `mkbundle.py`

**Invarianten.**

- Het installatiepad wordt altijd absoluut en zonder . of .. gebruikt, ook zonder GNU-realpath.
- De payloadcontrole blijft verplicht: zonder werkende sha256-sum stopt de installer met uitleg.
- Geen enkele stap mag stil doorgaan met een leeg pad als een hulpprogramma ontbreekt.

**Bron.** tests/test_mkbundle.py

### `D19` — Tailscale-detectie hangt niet aan de CLI en een hik stopt de ontvanger niet

**Waarom.** In het gebouwde .app-pakket zei de kaart 'Tailscale is not running on this computer' terwijl Tailscale liep: de Mac-CLI antwoordt daar met 'The Tailscale GUI failed to start' omdat hij via XPC met de GUI praat en vanuit een PyInstaller-bundel een andere omgeving krijgt. detect() valt nu terug op de route: een UDP-socket naar 100.100.100.100 verzendt niets maar laat de kernel het bronadres kiezen, en dat is het 100.x-adres. Daarnaast stopte de ontvanger bij één mislukte meting, waardoor de kaart knipperde tussen aan en uit en een verzending halverwege wegviel; nu pas na drie mislukte metingen achter elkaar.

**Raakt.** `peers.py`

**Invarianten.**

- Alleen een adres binnen 100.64.0.0/10 geldt als Tailscale; een wifi-adres wordt geweigerd.
- De ontvanger stopt pas na MISSES_BEFORE_STOP mislukte metingen achter elkaar.
- available in /api/peers volgt de luisteraar, niet de laatste meting.

**Bron.** tests/test_peers.py

### `D20` — Albummateriaal is een verwijzing en het whiteboard blijft lokaal

**Waarom.** Een album is meer dan een tracklist: je wilt er een hoes bij, video's, notities en een whiteboard om ideeën uit te werken. De hoes en de video's blijven op schijf staan en alleen het pad komt in music_album_assets, net als bij een track; notities en tekenwerk horen bij het album zelf (music_album_notes, music_album_boards) en verdwijnen mee als je het album weghaalt, zonder ooit een bestand op schijf aan te raken. Wat de browser naar het bord stuurt wordt opnieuw opgebouwd en op MUSIC_BOARD_MAX gehouden, zodat een kapotte of enorme tekening de index niet vult. Zoeken op audionaam doorzoekt music_tracks én audio_files en vergelijkt paden als echte paden, zodat een bestand dat al een track is niet twee keer in de lijst staat.

**Raakt.** `indexer.py`, `server.py`

**Invarianten.**

- Een hoes of video wordt nooit gekopieerd of verplaatst; alleen het pad wordt bewaard.
- Eén hoes per album: een nieuwe hoes vervangt de verwijzing, niet het bestand.
- Notities en het whiteboard gaan niet mee in de album-zip en blijven in de eigen index.
- Het bord wordt bij het opslaan gevalideerd en is hooguit MUSIC_BOARD_MAX groot.
- Zoeken op naam dedupliceert op realpath tussen muziekkraam en audio-index.

**Bron.** tests/test_music.py

### `D21` — De index-back-up opent zijn eigen SQLite-verbindingen

**Waarom.** Een back-up gaat via de SQLite-back-up-API: één bronverbinding en één doelverbinding. indexer.connect() zet WAL, busy_timeout en foreign_keys aan; die standen horen niet in de kopie, want die moet één bestand blijven dat je zo kunt verplaatsen. Daarom opent backup.py zijn eigen verbindingen — bewust, en alleen daar.

**Raakt.** `backup.py`, `indexer.py`

**Invarianten.**

- Alleen backup.py opent sqlite3.connect buiten indexer.connect(); schrijven op de index gaat altijd via indexer.
- De kopie wordt met PRAGMA quick_check gecontroleerd voordat hij de vorige vervangt.
- De kopie bevat geen WAL: één bestand, zonder -wal en -shm ernaast.

**Bron.** README.md › Back-up en onderhoud, backup.py (docstring)

### `D22` — De analyse van ongebruikte audio draait in een thread van de server

**Waarom.** De analyse leest alle arrangementen van de geïndexeerde FLP's, maar schrijft alleen naar cleanup_items en meta; het resultaat overleeft een herstart. Een eigen proces zou een nieuwe worker-modus en statusbestand vragen voor een pagina die je op aanvraag opent, terwijl de analyse zelf geen plugin of engine nodig heeft en niets van de gebruiker aanraakt. Daarom draait hij in een thread, buiten het HTTP-verzoek.

**Raakt.** `cleanup.py`, `server.py`

**Invarianten.**

- Alleen de analyse zelf draait in een thread; verplaatsen, terugzetten en verwijderen blijven expliciete verzoeken.
- De thread schrijft uitsluitend naar cleanup_items en meta, nooit naar bestanden van de gebruiker.
- Het resultaat staat in de index, dus een herstart verliest de analyse niet.
- De server blijft ondertussen verzoeken beantwoorden; er wordt geen engine of plugin in het serverproces geladen.

**Bron.** README.md › Modus X, knowledge-graph/KNOWLEDGE_GRAPH.md › stromen

### `D23` — De ingebouwde render is rauw; met alle effecten rendert FL Studio zelf

**Waarom.** De engine benaderde FL's effecten en laadde plugins buiten FL; zware plugins (Auto-Tune Pro) liepen vast en routing week soms af. De gebruiker wil rauwe vocals en beats kunnen versturen, en een render met alles erop moet klinken zoals in FL. Daarom zet de engine alle effecten uit (geen plugins, geen FL-effecten, geen EQ) en stuurt elk insert naar de master, terwijl een volledige render via FL Studio's eigen opdrachtregel loopt (-R -Ewav, gedocumenteerd door Image-Line). Logic heeft geen opdrachtregel en blijft bij de engine.

**Raakt.** `daw_render.py`, `render_jobs.py`, `engine/cli.py`, `server.py`

**Invarianten.**

- Rauw: geen enkel effect op een insert en elk insert naar de master; instrumenten en volume/pan van kanalen blijven.
- Een volledige render rendert een kopie (prefix dawscanner-render-, geen punt: een verborgen bestand laat FL liggen) in een eigen tijdelijke map; de map van de gebruiker wordt niet aangeraakt.
- Op de Mac start DAWScanner het programma in de app (Contents/MacOS/OsxFL) met -R -Ewav -F<map>/; via open --args negeert FL de opdracht (getest met FL Studio 2025, 5 nov 2026).
- FL blijft op de Mac na het renderen open: staat de wav STABLE_SECONDS stil, dan sluit DAWScanner de FL die hij zelf startte.
- Staat FL al open, dan rendert DAWScanner niet maar meldt dat FL eerst dicht moet.
- De render van FL krijgt een eigen bestandsnaam (|fl) los van de engineversie, en gaat in de speler (FX) voor op een engine-render.

**Bron.** https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/fformats_save_export.htm

### `D24` — Losse sporen: elke gekozen insert solo, rauw met de engine of met effecten via FL

**Waarom.** De gebruiker wil bijvoorbeeld alleen spoor 2, 3 en 4 renderen, elk solo, in één opdracht, met of zonder effecten. Rauw doet de engine in één render (stem_sink per insert, raw_mix, fader en pan wel). FL kan vanaf de opdrachtregel alleen een heel project renderen; daarom maakt DAWScanner per spoor een kopie waarin alleen dat spoor klinkt (elk kanaal dat niet op dat insert zit gaat uit; automatieclips blijven aan) en rendert FL elke kopie. Aan de mixer komt DAWScanner niet: getest in FL 2025 laat een uitgezet insert FL niets schrijven (alleen een wav-kop), negeert FL de solo-bit bij een render vanaf de opdrachtregel, en gaven faders op 0 een stille render.

**Raakt.** `track_render.py`, `render_jobs.py`, `engine/cli.py`, `server.py`, `flp_parse.py`

**Invarianten.**

- Het origineel wordt nooit veranderd; een solo-kopie verschilt alleen in kanaal-aan-bytes (zelfde lengte); de mixer blijft gelijk, in een eigen tijdelijke map.
- Inserts waar het gekozen spoor naartoe loopt (bussen, de master) blijven aan, zodat hun effecten meeklinken.
- Een spoor is een insert met minstens één kanaal; kanalen die rechtstreeks naar de master gaan zijn geen spoor.
- Sporen gaan naar <rendermap>/<id>-tracks-raw of -fx als 'NN naam.wav'; een nieuwe keuze vervangt alleen de wavs in die eigen map.
- Map tonen kan alleen voor een pad binnen de rendermap van DAWScanner.

### `D25` — Handleiding in Instellingen naast de rondleiding; de eerste start wijst ernaar

**Waarom.** De gebruiker wil de hele app uitgelegd hebben, terug te vinden in Instellingen, met een scrollbare lijst van alle stappen waar je direct naartoe springt, en favorieten. De rondleiding bij de eerste start blijft zoals hij was; de handleiding (MANUAL in guide.js) is een eigen lijst van negen hoofdstukken die dezelfde kaart en hetzelfde spotlicht gebruikt. Een stap kan een pagina openen, het eerste project in het projectpaneel op een tabblad, of Instellingen op een tabblad. De eerste start toont één welkomstkaart met Rondleiding volgen, Handleiding openen of Later.

**Raakt.** `web/guide.js`, `web/index.html`, `web/app.js`, `web/i18n.js`, `web/nl.js`, `indexer.py`, `server.py`

**Invarianten.**

- De rondleiding (TOUR) en de paginarondleidingen veranderen niet door de handleiding; MANUAL is een aparte lijst met dezelfde GUIDE-teksten.
- Het projectpaneel in de handleiding komt via GET /api/projects/<id>: bekijken telt niet als openen en verandert niets aan het project.
- Instellingen is modaal; zolang een handleidingstap daar wijst, staat de kaart in het instellingenvenster en gaat hij daarna terug naar body.
- Favoriete stappen staan in de instelling manual_favorites (alleen nette sleutels, elk één keer, hoogstens 200).
- tour_done blijft het teken dat de eerste start voorbij is; de welkomstkaart zet hem.

### `D26` — Renderstudio: een eigen pagina en menukop voor alles wat audio maakt

**Waarom.** Renderen zat verstopt in het projectpaneel en het menu Render… boven de lijst. De gebruiker wil er een eigen gedeelte voor: een kop Render in het menu met Renderstudio, en een pagina met 1 · project kiezen, 2 · wat (hele nummer rauw, met effecten via FL, losse sporen solo rauw of met effecten, stems), veel projecten tegelijk en de wachtrij met resultaten. Daarnaast wijzen tips die over een knop of vak praten dat nu ook echt aan: ✈ op een rij voor Tailscale, Versturen met WeTransfer in het projectpaneel, het vak Direct via Tailscale; stappen zonder zichtbaar doel vallen terug op een vak dat er wel is. Daarna helemaal op tijdwinst gebouwd: links je hele bibliotheek (laadt verder bij scrollen, zoeken, filters FL/Logic/Nog geen audio/Favorieten, Shift voor een reeks, Alles selecteren tot 2000), rechts één keuze die voor alle aangevinkte projecten geldt, een map naar keuze voor de renders, de grote renderknop en de wachtrij. Renderen… in de selectiebalk van de lijst opent de studio met die projecten aangevinkt.

**Raakt.** `indexer.py`, `render_jobs.py`, `server.py`, `web/app.js`, `web/guide.js`, `web/index.html`, `web/nl.js`, `web/style.css`

**Invarianten.**

- De studio gebruikt dezelfde opdrachten als het projectpaneel (render-audio met raw/daw/tracks/effects, stems, renders/batch); er is geen tweede renderweg.
- Een project kiezen in de studio telt niet als openen (GET /api/projects/<id>).
- Een tip die zegt 'dit vak' of 'hier uitgelicht' heeft een doel dat bestaat; anders een terugvaldoel in targets.
- FL Studio rendert losse sporen per spoor in een eigen sessie (FL vanaf de opdrachtregel per kopie); een hele map in één sessie wacht in FL op een klik op Start en is dus niet bruikbaar zonder iemand erbij.
- Een map voor renders (instelling render_dest) krijgt een kopie van elke klare render met een leesbare naam ('Titel - rauw.wav', losse sporen en stems als map); er wordt nooit iets overschreven (' (2)'). de eigen render van DAWScanner blijft staan voor de speler.
- render_dest moet een bestaande, absolute map zijn; anders weigert de instelling. Verdwijnt de map later, dan wordt er niets gekopieerd en staat dat als waarschuwing bij de render.
- Map tonen bij een klare render opent de kopie in je eigen map als die er is, anders de render in de eigen map van DAWScanner; nooit een pad dat van buitenaf binnenkomt.

**Bron.** gebruiker, 5 nov 2026

### `D27` — Losse sporen voor een wachtrij van projecten, met sporen die je altijd weglaat

**Waarom.** De gebruiker wil meerdere projecten in één keer in losse sporen laten renderen, rauw of met effecten, en standaard bepaalde mixersporen overslaan (bijvoorbeeld spoor 1 als daar altijd de beat staat). Bij één FL-project kies je de sporen zelf; bij meer gaat per project elk spoor dat in het nummer speelt mee, min de sporen uit de instelling render_skip_tracks. De mixer wordt pas gelezen als het project aan de beurt is (tracks = "playing"), zodat een lange wachtrij meteen klaarstaat. Ook: het vakje op een rij in de renderstudio is nu alleen beeld; de rij zelf schakelt, want een echt vakje in een klikbare rij schakelde twee keer.

**Raakt.** `render_jobs.py`, `server.py`, `indexer.py`, `web/app.js`, `web/index.html`

**Invarianten.**

- tracks = "playing" kiest per project de sporen die spelen (list_tracks) min skip; blijft er niets over, dan faalt alleen dat project met een duidelijke melding.
- render_skip_tracks: mixer-inserts 1–125, oplopend en uniek; geldt voor elk project, en bij één project staan die sporen alvast uit.
- Logic-projecten hebben geen losse sporen; in een gemengde selectie worden ze overgeslagen en dat staat bij de knop.

**Bron.** gebruiker, 5 nov 2026

### `D28` — Losse sporen: per project kiezen en elk spoor los voorluisteren

**Waarom.** Met meerdere projecten aangevinkt wil de gebruiker per project bepalen welke sporen meegaan, en met een speler horen wat een spoor is. In de renderstudio klapt elk project open met zijn mixersporen (standaard: wat speelt, min 'Altijd weglaten'); ▶ speelt het project in de ingebouwde speler af met alleen de kanalen van dat insert. Een project dat je niet openklapt gaat als tracks='playing' de wachtrij in.

**Raakt.** `web/app.js`, `web/index.html`, `web/style.css`

**Invarianten.**

- Voorluisteren start nooit een effecten-render en bewaart niets aan spelerinstellingen (songPlayer.preview, soloInsert).
- Het insertnummer van de speler (channel.insert) en van de sporenlijst (list_tracks) komen uit dezelfde flp_parse; ▶ en de render horen dus bij hetzelfde spoor.
- Een project waarvan je alle sporen uitvinkt, wordt overgeslagen en dat staat bij de knop.

**Bron.** gebruiker, 5 nov 2026

### `D29` — Terugzetten uit de prullenbak blijft binnen bekende mappen

**Waarom.** Het manifest van de prullenbak onthoudt het oorspronkelijke pad. Zonder grens kan een beschadigd of aangepast manifest een bestand naar elke schrijfbare plek verplaatsen. Terugzetten mag daarom alleen naar een pad binnen de ingestelde project- en sample-roots, of binnen de map van het project waar het bestand bij hoorde.

**Raakt.** `cleanup.py`, `server.py`

**Invarianten.**

- restore() krijgt de toegestane mappen mee; een doel buiten al die mappen wordt geweigerd en als mislukt gemeld, zonder het bestand aan te raken.
- Overschrijven blijft verboden: staat er al een bestand op de oorspronkelijke plek, dan blijft dat staan.
- Het bronbestand moet binnen de eigen prullenbakmap liggen; een manifest kan niet naar buiten wijzen.

**Bron.** audit 1, 6 nov 2026

### `D30` — Speler: banen in FL-volgorde met namen, en oplichtende sporen bij voorluisteren

**Waarom.** De gebruiker had het gevoel dat de speler sporen van plek wisselde (lead en backing). De banen stonden op volgorde van hun eerste clip in plaats van op playlist-spoor; nu één baan per spoor, spoor 1 bovenaan, met de naam die je in FL gaf (events 238/239) of 'Track N'. In de renderstudio speelt '▶ Hele nummer' alles af en lichten de mixersporen die op dat moment klinken op in de lijst (en de clips in de speler), zodat je kunt horen en zien welk spoor wat is.

**Raakt.** `flp_parse.py`, `player.py`, `web/app.js`

**Invarianten.**

- track 0 = het bovenste playlist-spoor, zowel bij clips als bij track_names.
- Oplichten volgt clips en noten op de tijdlijn van de speler (songTime); het verandert niets aan wat er klinkt of gerenderd wordt.

**Bron.** gebruiker, 6 nov 2026

### `D31` — Zoeken op losse woorden; instellingen bewaren scant alleen als het nodig is

**Waarom.** Uit de bruikbaarheidsaudit (24 nov): 'havana calliente' vond 'Havana - Calliente' niet, omdat de zoekterm als één aaneengesloten stuk tekst werd gezocht. Nu moet elk woord (max 8) ergens voorkomen: titel, naam, pad, auteur, genre, plugin of tag. Daarnaast startte elke klik op Bewaren in Instellingen een volledige scan, ook bij alleen een naam of e-mail; nu alleen als projectmappen, samplemappen, padvertalingen of samples-indexeren veranderen. De knop heet daarom 'Bewaren'. Ook: de actiekolom in de lijst is 150 px, zodat de openknop niet meer half wegvalt.

**Raakt.** `indexer.py`, `web/app.js`

**Invarianten.**

- Elk zoekwoord moet voorkomen (AND); volgorde maakt niet uit
- Bewaren in Instellingen start alleen een scan bij gewijzigde mappen, mappings of samples-indexeren

**Bron.** tests/test_indexer.py::test_search_filters_sorting_and_favorites

### `D32` — Bruikbaarheid: minder klikken, één render-ingang, Instrumental/Acapella en beatpack

**Waarom.** Uitwerking van de bruikbaarheidsaudit (24 nov). In de lijst werken toetsen op de cursorrij (spatie, 1–9, 0, f, o, r), rechtsklik geeft een menu met alle acties en dubbelklik opent in FL. Eén ▶ per rij: de render als die er is, anders de tijdlijn; FL/Logic voor de naam is weer een label. Render… boven de lijst en het projectpaneel openen de renderstudio (geen apart menu meer). De studio kreeg Instrumental en Acapella: zangsporen op naam (VOCAL_NAME), samen in één wav via FL, per project aan te passen. ⌘K zoekt ook projecten (Enter = openen in FL). Zoeken neemt notities mee, %/_ zijn geen jokers meer en bij 0 treffers komt een 'bedoelde je'. Albums tonen standaard alleen mappen met 2+ projecten. Beatpack: renders van de selectie in één zip met de BPM in de naam, daarna het WeTransfer-venster. Zijbalk met eigen SVG-iconen en compact genoeg voor 860 px; klikdoelen en tekst minimaal 11 px.

**Raakt.** `web/app.js`, `track_render.py`, `render_jobs.py`, `server.py`, `indexer.py`, `delivery.py`

**Invarianten.**

- Sneltoetsen in de lijst werken alleen zonder open dialoog, niet tijdens typen en niet in Review
- Instrumental/Acapella gaan altijd via FL (met effecten) en veranderen nooit het originele project: alleen kanaal-mutes in een kopie
- Een beatpack bevat alleen renders; een project zonder render wordt overgeslagen en gemeld, nooit stil
- get_facets telt albums met 2+ projecten; query_albums zonder min_tracks gedraagt zich als voorheen

**Bron.** gebruiker, 24 nov 2026 (bruikbaarheidsaudit)

### `D33` — Ongedaan maken, controle na elke render en bewaakte plugins

**Waarom.** Uit de vervolgstappen (24 nov). Labels, favorieten en bulkacties zijn 8 s ongedaan te maken (knop in de melding of ⌘Z). Elke klare render wordt nagekeken met audio_check (stdlib, wav 16/24/32/float): stil, clippen, korter dan 3 s; als checks op de job, in het projectpaneel en bij het beatpack. De render-audit liet zien dat 16 vastlopers in 'effecten toepassen' zaten (vaak Auto-Tune): engine/guard.py verwerkt elke externe plugin apart en in stukken, slaat hangen (25 s) of te traag (>90 s voor het nummer) over en onthoudt dat in slow-plugins.json (Instellingen → Plugins: opnieuw proberen). Ontbrekende samples zoekt 'Automatisch zoeken' in samplemappen, projectmappen, Splice, Muziek, Downloads en de FL-packs.

**Raakt.** `web/app.js`, `audio_check.py`, `engine/guard.py`, `render_jobs.py`, `indexer.py`

**Invarianten.**

- Een overgeslagen plugin staat altijd in de waarschuwingen van de render
- De controle na een render laat een render nooit mislukken
- Samples zoeken koppelt alleen; het verplaatst of kopieert geen bestanden

**Bron.** gebruiker, 24 nov 2026 (vervolgstappen 4, 12, 13)

### `D34` — Versies groeperen, toonsoort, momenten en credits

**Waarom.** Versies: één rij per nummer (zelfde map + naam zonder v2/final/(autosaved…), autosaves uit een Backup-map bij het project met die naam), de nieuwste echte opslag bovenaan; standaard aan, schakelaar in de lijst. Zoeksnelheid gemeten op 20.423 projecten: 35–50 ms per zoekopdracht, dus geen FTS5. Toonsoort: engine/keys.py (numpy-chromagram + Krumhansl-profielen + basbonus) in een eigen proces (key_jobs), alleen bij genoeg zekerheid; zelf te zetten in het paneel (key_checked = -1, wordt nooit overschreven); kolom, key:Am, Inzichten en beatpacknamen. Momenten: notities op een tijd per project (project_moments), ook van artiesten. Credits per project (project_credits): een release neemt ze over als splits, splits bij een project zonder credits worden zijn credits, het BumaStemra-werkblad vult schrijvers in.

**Raakt.** `indexer.py`, `engine/keys.py`, `key_jobs.py`, `server.py`, `releases.py`, `web/app.js`

**Invarianten.**

- Een zelf gekozen toonsoort wordt nooit door de analyse overschreven
- Credits en splits worden niet automatisch op 100% gezet; de app waarschuwt
- Versies groeperen verandert niets aan de bestanden

**Bron.** gebruiker, 24 nov 2026 (vervolgstappen 5, 6, 8, 10, 11)

### `D35` — Luisterpagina in het beatpack met feedback terug

**Waarom.** Artiesten hebben geen DAWScanner of Tailscale. Een beatpack krijgt 'Listen & pick.html' mee: los te openen op elke telefoon of computer, per beat wil ik / misschien / pas, een notitie en momenten op tijd. 'Send my picks' deelt een code (DAWSCANNER-FEEDBACK:…, base64-JSON). Plakken waar dan ook in DAWScanner leest hem in: oordeel als tag 'Artiest: want', notities als momenten met de naam van de artiest. Geen server, geen account.

**Raakt.** `feedback.py`, `delivery.py`, `server.py`, `web/app.js`

**Invarianten.**

- Alleen feedback met een token uit de tabel beatpacks wordt ingelezen, en alleen voor de projecten in dat pack
- Opnieuw inlezen vervangt wat die artiest eerder zei, verdubbelt niet
- Titels in de pagina kunnen de pagina niet breken (</ wordt <\/)

**Bron.** gebruiker, 24 nov 2026 (vervolgstap 9)

### `D36` — Tempo en toonsoort ook voor losse audio

**Waarom.** Bounces in Muziekalbums, ontvangen muziek en FL-projecten zonder tempo hadden geen BPM. engine/tempo.py schat het tempo uit dezelfde audio als de toonsoort (spectral flux, autocorrelatie, voorkeur rond 120 voor half/dubbel). Het draait in hetzelfde aparte engineproces als de toonsoort (key_jobs). Geschat tempo staat als ~141 in de lijst, apart van het tempo uit het project.

**Raakt.** `engine/tempo.py`, `engine/keys.py`, `key_jobs.py`, `indexer.py`, `delivery.py`, `web/app.js`, `mkapp.py`

**Invarianten.**

- Het tempo uit het project gaat altijd voor; audio_bpm is alleen de terugval (COALESCE(NULLIF(tempo,0), audio_bpm))
- Geen duidelijke maat → geen tempo, liever leeg dan verzonnen
- Een handmatig gezette toonsoort (key_checked = -1) wordt nooit overschreven
- Analyse draait in een eigen proces, nooit in de server

**Bron.** gebruiker, 24 nov 2026 (vervolgstap 9)

### `D37` — Artiestprofielen uit de feedback van de luisterpagina

**Waarom.** Elke ingelezen feedback onthoudt wat de artiest kreeg (artist_sent) en wat hij koos (artist_picks). Zijn profiel toont zijn smaak (tempo-bereik van wat hij wilde, mineur/majeur, toonsoorten, categorieën) en beats met een render die hij nog niet kreeg en daarbij passen, met één knop voor een beatpack. Alles lokaal.

**Raakt.** `artists.py`, `feedback.py`, `indexer.py`, `server.py`, `web/app.js`

**Invarianten.**

- Alleen uit echte feedback (token uit beatpacks); niets wordt geraden over artiesten zonder feedback
- Opnieuw inlezen werkt het oordeel bij, verdubbelt niet
- Voorstellen zijn alleen beats die hij nog niet kreeg, geen autosaves
- Een beatpack maken gaat alleen op klik van de gebruiker

**Bron.** gebruiker, 24 nov 2026 (vervolgstap 8)

### `D38` — Gratis versie plus Pro, met licentiesleutels via Polar

**Waarom.** Om DAWScanner te kunnen verkopen: de bibliotheek (scannen, zoeken, luisteren) blijft gratis, Pro-functies (renderstudio, beatpacks, release, delen, opruimen) vragen een licentie. Polar is merchant of record en levert de sleutels; de app praat alleen met Polar's klant-endpoints zonder token. Lemon Squeezy viel af: die sluit op 31 maart 2027.

**Raakt.** `licensing.py`

**Invarianten.**

- De gratis functies gaan nooit op slot; een onbekende functie is gratis
- Geen telemetrie: alleen sleutel, activatie-id en computernaam naar Polar, alleen bij activeren, controleren of vrijgeven
- Geen API-token in de app
- Pro blijft OFFLINE_GRACE_DAYS werken zonder netwerk; alleen een expliciete intrekking door Polar zet Pro uit
- refresh() gooit nooit een fout en blokkeert het opstarten niet

**Bron.** gebruiker, 30 nov 2026: DAWScanner verkopen

## Tests en verificatie

```bash
python3 -m unittest discover -s tests          # hele suite
python3 -m unittest tests.test_server -v       # één bestand
```

| Test | Dekt | Testfuncties |
|---|---|---|
| `tests/test_access.py` | `access.py` | 28 |
| `tests/test_artists.py` | `artists.py`, `feedback.py`, `indexer.py` | 4 |
| `tests/test_audio.py` | `audio_meta.py`, `indexer.py` | 14 |
| `tests/test_audio_check.py` | `audio_check.py`, `render_jobs.py` | 5 |
| `tests/test_backup.py` | `backup.py`, `indexer.py` | 13 |
| `tests/test_boot_ui.py` | `server.py` | 9 |
| `tests/test_cleanup.py` | `cleanup.py`, `indexer.py` | 8 |
| `tests/test_cli.py` | `dawscanner.py`, `engine/cli.py`, `indexer.py` | 5 |
| `tests/test_daw_render.py` | `daw_render.py`, `engine/cli.py`, `indexer.py`, `render_jobs.py`, `server.py` | 16 |
| `tests/test_delivery.py` | `delivery.py` | 16 |
| `tests/test_diagnostics.py` | `diagnostics.py`, `server.py` | 10 |
| `tests/test_effects_audio.py` | `render_jobs.py` | 3 |
| `tests/test_engine_guard.py` | `engine/__init__.py` | 5 |
| `tests/test_engine_latency.py` | `engine/__init__.py`, `engine/effects.py`, `engine/model.py`, `engine/render.py` | 14 |
| `tests/test_engine_plugins.py` | `engine/__init__.py` | 2 |
| `tests/test_factory_samples.py` | `engine/__init__.py`, `engine/model.py`, `indexer.py` | 4 |
| `tests/test_feedback.py` | `delivery.py`, `feedback.py`, `indexer.py` | 3 |
| `tests/test_fl_native.py` | `engine/__init__.py`, `engine/fl_native.py`, `engine/wrappers.py`, `flp_parse.py`, `player.py` | 12 |
| `tests/test_flp_parse.py` | `flp_parse.py` | 22 |
| `tests/test_importer.py` | `engine/__init__.py`, `engine/importer.py`, `engine/pyflp_compat.py` | 4 |
| `tests/test_inbox.py` | `delivery.py`, `inbox.py` | 5 |
| `tests/test_indexer.py` | `indexer.py` | 86 |
| `tests/test_keys.py` | `engine/__init__.py`, `engine/keys.py`, `indexer.py`, `key_jobs.py` | 9 |
| `tests/test_knowledge_graph.py` | — | 5 |
| `tests/test_language.py` | `server.py` | 7 |
| `tests/test_licensing.py` | `licensing.py` | 20 |
| `tests/test_live.py` | `indexer.py`, `server.py` | 5 |
| `tests/test_logic.py` | `indexer.py`, `logic_parse.py` | 12 |
| `tests/test_logic_arrange.py` | `logic_arrange.py` | 4 |
| `tests/test_logic_render.py` | `engine/logic_render.py` | 3 |
| `tests/test_maintenance.py` | `cleanup.py`, `indexer.py`, `maintenance.py`, `server.py` | 20 |
| `tests/test_migrations.py` | `indexer.py` | 4 |
| `tests/test_mkbundle.py` | `mkbundle.py` | 12 |
| `tests/test_music.py` | `albums.py`, `delivery.py`, `indexer.py`, `server.py` | 29 |
| `tests/test_packaging.py` | `indexer.py`, `mkapp.py`, `places.py`, `resources.py`, `scan_manager.py`, `server.py` | 34 |
| `tests/test_peers.py` | `albums.py`, `delivery.py`, `peers.py`, `server.py` | 24 |
| `tests/test_places.py` | `places.py` | 12 |
| `tests/test_plugins.py` | `engine/__init__.py`, `engine/model.py`, `engine/plugins.py`, `engine/wrappers.py`, `logic_arrange.py`, `render_jobs.py`, `server.py` | 19 |
| `tests/test_prune.py` | `indexer.py` | 4 |
| `tests/test_releases.py` | `indexer.py`, `releases.py`, `server.py` | 37 |
| `tests/test_render_audit.py` | `render_audit.py` | 3 |
| `tests/test_render_jobs.py` | `render_jobs.py` | 20 |
| `tests/test_routing.py` | `engine/__init__.py`, `engine/model.py`, `engine/routing.py`, `engine/wrappers.py` | 6 |
| `tests/test_scan_manager.py` | `indexer.py`, `scan_manager.py` | 11 |
| `tests/test_server.py` | `delivery.py`, `indexer.py`, `render_jobs.py`, `server.py` | 112 |
| `tests/test_session_export.py` | `session_export.py` | 6 |
| `tests/test_shared.py` | `delivery.py`, `server.py` | 6 |
| `tests/test_shared_album_edit.py` | `albums.py`, `indexer.py` | 7 |
| `tests/test_track_render.py` | `daw_render.py`, `flp_parse.py`, `indexer.py`, `render_jobs.py`, `server.py`, `track_render.py` | 17 |
| `tests/test_ui_markup.py` | — | 5 |
| `tests/test_versions.py` | `indexer.py` | 4 |
| `tests/test_webview2.py` | `webview2.py` | 9 |
| `tests/test_window.py` | `window.py` | 31 |

Modules zonder eigen testbestand: `engine/export.py`, `engine/guard.py`, `engine/revival.py`, `engine/samples.py`, `engine/tempo.py`, `engine/vst.py`, `packaging/make_icon.py`.

Geen cyclische imports tussen modules.

## Spelregels bij een wijziging

Afgeleid uit de code en de beslissingen hierboven; dit is de checklist die twee agents hetzelfde laat bedoelen.

1. **Nieuwe route** → een tak in `Handler.do_GET`/`do_POST`, een `App`-methode, en `_same_origin()` bij alles wat schrijft of een lokaal programma start. Zet de UI-aanroep in `web/app.js` via `api()`.
2. **Nieuwe kolom** → `SCHEMA` in `indexer.py` én `_migrate()`; bestaande indexen mogen niet stuk. Nieuwe tabel idem.
3. **Nieuwe module** → geen import van `server.py`, geen UI-code, geen netwerk. Plaats hem in het juiste subsysteem in `scan_graph.py`.
4. **Lang werk** → niet in het HTTP-verzoek: een worker via `scan_manager.py` (scans) of `render_jobs.py` (renders), met voortgang in een statusbestand.
5. **Bestand aanraken** → alleen lezen, of via de prullenbak in `cleanup.py`; nooit stilzwijgend verplaatsen of overschrijven.
6. **Nieuwe dependency** → eerst zonder kunnen; de app draait met de standaardbibliotheek (de engine is de enige uitzondering, zie `requirements-engine.txt`).
7. **Nieuwe beslissing** → voeg hem toe aan `decisions.json` met reden en invarianten, ververs daarna de graph.
8. **Klaar** → `python3 -m unittest discover -s tests` en de graph verversen.
