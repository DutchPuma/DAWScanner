# Ideeën voor DAWScanner — wat kan, wat kost het, wat eerst

Dit is een advies, geen belofte: per idee staat wat er al ligt, wat er nog bij
moet, wat de kleinste werkende versie is en waar het mis kan gaan. De omvang is
een ruwe inschatting (S ≈ een dagdeel, M ≈ enkele dagen, L ≈ een week of meer).

## In één alinea

Begin met **#6 (automatische collecties)** en **#2 (Beat Battle)**: die kunnen
vrijwel volledig op de bestaande index en leveren meteen bruikbaarheid. Daarna
**#4 (versies)** en **#7 (releasecollectie)**, die vooral query- en exportwerk
zijn. Pas daarna wordt het interessant maar duur: **#1a (muzikaal zoeken)** kan
verrassend ver zonder audio-analyse, omdat de noten al in je `.flp` zitten.
**#3 (mixertracks met effecten)** en **#1b/#5b (klankgebaseerd zoeken)** zijn pas
zinvol na een aparte proef met een hard stopcriterium.

## Waar je nu op kunt bouwen

De index bevat al meer dan genoeg voor de goedkope ideeën:

| Datum | Waar het zit |
|---|---|
| BPM, titel, genre, versie, kanalen | `projects.tempo` e.d., uit `flp_parse.py`, filterbaar (`bpm_min`/`bpm_max`) |
| Noten en patronen per project | `parse_flp_song()` in `flp_parse.py` (best effort, FL 20.8 en 25.2 getest) |
| Plugins per project | tabel `plugins` |
| Samples + gevonden/ontbrekend | `sample_names`, `sample_paths`, `samples_total`/`samples_missing` |
| Favoriet, label, beoordeeld | `favorite`, `label_id`, `labeled_at`, plus de review-rondes in de UI |
| Hoe vaak en hoe recent geopend | `opens`, `assessed_opens`, `last_opened` |
| Render bij een project | `preview`, `linked_render` (handmatig koppelen kan al) |
| Exacte duplicaten | `projects.hash` + `/api/duplicates` |
| Speelduur van mp3/wav | tabel `audio_files` (kop van het bestand) |
| Projectspeler | `player.py` + Web Audio: sampler- en audio-clipkanalen, geen effecten |
| Openen in FL | `launch_project` opent het `.flp` met de standaard-app |

Wat er **niet** is: toonsoort, energie, klankkenmerken, waveform-thumbnails en
enige vorm van aansturing van FL Studio. De app is bovendien **stdlib-only**
(geen `requirements.txt`); elke analysebibliotheek is dus een bewuste keuze met
gevolgen voor de wrap (pip-stap + tientallen MB's in de bundel).

## Drie soorten "slim" — houd ze uit elkaar

1. **Symbolisch** (uit de `.flp`): tempo, noten, ritme, kanalen, plugins,
   samples. Gratis, deterministisch, geen dependencies. Nu al beschikbaar.
2. **Akoestisch** (uit je renders): BPM, toonsoort, energie, klank-embedding.
   Nieuwe laag, nieuwe dependency, en alleen mogelijk waar een render bestaat.
3. **DAW-aansturing** (FL zelf): solo/mix per mixertrack met originele
   effecten. Alleen FL kan dit betrouwbaar; er is geen officiële CLI. Hoog
   risico, en het staat of valt bij een proef.

De verleiding is om #1, #3 en #5 als "AI"-features te zien. In werkelijkheid
lost laag 1 de helft op, en laag 2 alleen wat laag 1 niet kan.

## Per idee

### 1. Slimme muzikale zoekmachine — M (symbolisch), L (akoestisch)

**Wat er al is:** tempo-filter, noten per patroon, plugins, samples, labels.

**Wat het vraagt:** een vingerafdruk per project die je kunt vergelijken.
Symbolisch kan dat met twee kleine dingen:

- *ritme*: note-on-tijden per patroon omzetten naar een raster (bijv. 16e noten)
  en per kanaal tellen hoe vaak een stap klinkt;
- *melodie*: de intervalreeks van de hoogste stem (k1 → k2 in halve tonen),
  niet de absolute toonhoogte — anders matcht een getransponeerde versie niet.

Die twee vectoren opslaan (klein: tientallen bytes per project) en met een
cosinus-similariteit vergelijken is genoeg voor "klinkt dit op dit project".

**Kleinste werkende versie:** één knop "vergelijkbaar" op een projectkaart die
de tien dichtstbijzijnde projecten toont, op ritme + melodie. Nog geen
zoekbalk.

**Waar het misgaat:** "donkere trapbeat rond 140 BPM" is geen muzikale query
maar een sfeer-query. Los dat in v1 op met een *preset* (BPM-bereik + label of
genre), niet met taalbegrip. En: een `.flp` zonder noten (alleen audio-clips)
valt buiten de vergelijking — dat moet de UI gewoon zeggen.

**Vervolg (laag 2):** klank-embeddings uit renders, zodat ook audio-clips en
oude exports meedoen. Dat is een eigen project, niet een uitbreiding.

### 2. Beat Battle (A versus B) — S

**Wat er al is:** de review-ronde met kaarten, favoriet, labels, de speler.

**Wat het vraagt:** een tabel `battles(winnaar_id, verliezer_id, at)` en een
ranking. Geen Elo nodig om te beginnen: een simpele score (winstpercentages met
een minimum aantal duels) is begrijpelijker en self-correcting genoeg. Wil je
het netter, dan is Bradley–Terry met een paar regels wiskunde genoeg — nog
steeds stdlib.

**Kleinste werkende versie:** een scherm met twee beats naast elkaar (elk met de
bestaande speler), één toets voor A/B/gelijk, en een lijst "beste 50" die je
ook als collectie (#6) kunt opslaan.

**Waar het misgaat:** de speler is een schets — alleen samples en audio-clips
klinken. Vergelijk je twee synth-heavy beats, dan hoor je een deel van het
verschil niet. Zet daarom bovenaan de kaart of er een render is en bied die als
eerste aan; pas als er geen render is, val je terug op de projectspeler.

### 3. Mixertrack-preview met originele effecten — L, en eerst een proef

**Wat er al is:** `player.py` speelt het arrangement na, maar alleen
sampler-/audio-clipkanalen, zonder mixer-effecten, automation of VST's. De
README zegt dit ook eerlijk.

**Wat het eist:** FL Studio moet zelf renderen. Er is geen officiële CLI of
API voor "render mixertrack 3, 5 en 7 met effecten". De routes die overblijven:

1. FL's eigen render-dialoog aansturen via UI-automatisering (macOS: Accessibility,
   Windows: UI Automation) — werkt, maar breekt bij elke FL-update en is per
   platform anders;
2. renderen via een externe motor (eigen mixer + VST-hosting) — dat is een
   DAW bouwen, geen feature;
3. FL's "export stems" handmatig laten draaien en de uitkomst indexeren — saai,
   maar betrouwbaar.

**Advies:** doe eerst een proef van maximaal twee dagen met route 1 op één
platform en één FL-versie, met een hard stopcriterium: kan ik zonder
menselijke tussenkomst een mixertrack-solo renderen en het bestand terugvinden?
Zo nee: stop, en bied in plaats daarvan route 3 aan als nette workflow
("exporteer stems, DAWScanner koppelt ze automatisch aan track 3, 5, 7").

**Waar het misgaat:** dit is de enige feature die je hele archiefworkflow kan
vertragen als hij half werkt. Niet beginnen zonder stopcriterium.

### 4. Projectgeschiedenis en versieverschillen — M

**Wat er al is:** `hash` (exacte duplicaten), samples met naam en pad, plugins,
tempo, `mtime`.

**Wat het vraagt:** versies groeperen. Een bruikbare regel:

1. zelfde map, en
2. genormaliseerde naam (strip `_v3`, `_final`, `_final2`, ` (1)`, jaartallen), of
3. sterke overlap in de sampleset (Jaccard op `sample_names`).

Daarna verschillen tonen die je al hebt: BPM, aantal kanalen, plugins die erbij
of eraf gingen, samples die ontbreken, en de render(s) met hun duur.

**Kleinste werkende versie:** een "versies"-blok op de projectkaart met de
gevonden broers/zussen, gesorteerd op mtime, met per versie de metadata-verschillen
en een knop "maak dit de definitieve" (dat is een label of een vlag, geen
bestandsbewerking — de app schrijft niets in `.flp`).

**Waar het misgaat:** naam-normalisatie is nooit af. Begin met een korte lijst
achtervoegsels, toon de groep en laat de gebruiker een versie uit de groep
halen; liever zichtbaar fout dan stil verkeerd gegroepeerd.

**Niet in v1:** audio vergelijken ("klinkt versie 3 anders?"). Dat is laag 2 en
levert veel ruis op door mixverschillen.

### 5. Samples en geluiden terugvinden — S (op naam), L (op klank)

**Wat er al is:** de audioscan (`audio_files`), zoekmappen met `?term`
(`sound_queries`), ontbrekende samples per project, en `sound_matches`.

**Wat gratis kan:**

- "waar komt deze sample voor?" — één query op `sample_names`/`sample_paths`
  naar de projecten die hem gebruiken;
- "welke projecten hebben een ontbrekende sample?" — bestaat al als filter;
- "samples die nergens gebruikt worden" — anti-join, nuttig om op te ruimen.

**Wat duur is:** "kickdrums die lijken op deze kick". Dat vraagt een
klank-vingerafdruk (MFCC-achtig) per sample, dus laag 2, en het moet
incrementeel (alleen bij nieuwe of gewijzigde bestanden) of je scanner wordt
onbruikbaar traag.

**Waar het misgaat:** duizenden samples analyseren op een SMB-share. Doe dat in
een achtergrondtaak met voortgang, precies zoals de huidige audioscan, en nooit
tijdens het openen van een pagina.

### 6. Automatische collecties — S

**Wat er al is:** alles wat je nodig hebt staat al in de database.

Voorgestelde collecties, elk als opgeslagen zoekopdracht (geen nieuwe tabel):

- **Nooit uitgebracht** — geen label "uitgebracht" én geen render (vraagt één
  nieuw label of vlag; zie open vragen);
- **Zelfde BPM** (binnen ±2) en **zelfde toonsoort** (zodra die bestaat);
- **Veel audio, geen render** — `samples_total` hoog, `preview IS NULL`;
- **Lang niet beluisterd** — `last_opened` oud of `opens = 0`;
- **Bijna klaar** — heeft render, geen ontbrekende samples, maar onbeoordeeld.

**Waar het misgaat:** "uitgebracht" is nu geen begrip in de app. Zonder die
definitie is de eerste collectie een gok. Kies één betekenis (label of vlag) en
houd je daaraan.

### 7. Projecten klaarzetten voor release — M

**Wat er al is:** titel, BPM, genre, samples-status, renders, duplicaten-check.

**Wat het vraagt:** een release-collectie (subset van projecten) en een export:

- `catalogus.csv` + `catalogus.json` met titel, BPM, toonsoort (indien bekend),
  duur, render-pad, label;
- een één-bestands HTML-overzicht met audiospelers die naar de renders wijzen;
- controle vóór export: ontbrekende samples, dubbele bestanden, geen render.

**Waar het misgaat:** audiobestanden mee-exporteren betekent kopiëren en
mogelijk auteursrechtelijk materiaal verplaatsen. Houd de export bij paden +
een optie "kopieer renders mee", met een duidelijke waarschuwing.

## Aanbevolen volgorde

| Fase | Wat | Omvang | Waarom nu |
|---|---|---|---|
| 1 | #6 collecties, dan #2 Beat Battle | S + S | Geen nieuwe dependencies, meteen nuttig, kleine oppervlakken |
| 2 | #4 versies, #7 release-export | M + M | Query- en exportwerk op bestaande data |
| 3 | #1a symbolisch "vergelijkbaar" (ritme + melodie) | M | De noten zitten al in je bestanden; dit is de grootste winst per dag |
| 4 | Proef #3 met stopcriterium, daarna laag 2 (BPM/key/energy/embeddings) | L | Pas starten als fase 1–3 staan; anders bouw je een fundament zonder afnemers |

Tussenstap die ik zou overslaan: toonsoort-detectie als losse feature. Het is
alleen nuttig als filter (#6) of als zoekcriterium (#1), en dan liefst uit de
`.flp` (noten) voordat je audio gaat analyseren.

## Als je toch laag 2 wilt: kies bewust

| Optie | Wat je krijgt | Prijs |
|---|---|---|
| Zelf, stdlib | BPM/energie uit renders via onset-detectie en RMS; toonsoort via chroma met eigen FFT | Veel werk, matige nauwkeurigheid, geen extra MB's |
| `numpy` (+ eventueel `librosa`) | Echte chroma/MFCC/embeddings | ~50–80 MB in de bundel, pip-stap in de wrap, langere builds |
| Extern gereedschap (ffmpeg, essentia) | Snel en goed | Iets extra dat op de doelcomputer moet staan — precies wat de app nu niet nodig heeft |

Mijn advies: begin met de stdlib-variant voor **energie** (RMS/loudness is
simpel en direct bruikbaar in filters), en stel toonsoort en embeddings uit tot
fase 1–3 in gebruik zijn.

## Wat ik niet zou doen

- **#3 bouwen zonder proef.** De kans op een half werkende knop die je
  archiefworkflow vertraagt is groot.
- **Een taalmodel in de zoekbalk zetten.** "Donkere trapbeat" oplossen met
  presets en filters is sneller, uitlegbaar en werkt offline — precies waar de
  app voor gemaakt is.
- **Audio-analyse tijdens het scannen.** Dat maakt een SMB-scan onbruikbaar
  traag; het hoort in een aparte, herstartbare achtergrondtaak.

## Definition of done en tests

Elke fase eindigt met:

- een unittest in `tests/` die de nieuwe query of het nieuwe endpoint raakt
  (`python3 -m unittest discover -s tests` moet groen blijven);
- een uitbreiding van `tests/flp_builder.py` als er nieuwe `.flp`-gegevens
  nodig zijn (het bouwt nu al synthetische bestanden);
- een regel in de README onder "Functies" én, waar van toepassing, onder
  "Beperkingen" — de eerlijkheid over de projectspeler is een van de sterkste
  kanten van dit project;
- geen nieuwe dependency zonder dat de wrap hem meebundelt (`.wrap` + pip-stap)
  en de README dat noemt.

## Open vragen (bepalen de volgorde)

1. Wat betekent **"uitgebracht"** voor jou — een label, een vlag, of het bestaan
   van een render?
2. Hoeveel projecten en renders heb je ongeveer? (Bepaalt of embeddings haalbaar
   zijn en hoe lang een analyse-ronde duurt.)
3. Mag de app een **pip-dependency** krijgen als dat de bundel 50–80 MB groter
   maakt?
4. Welke **FL-versie** gebruik je het meest? (#3 en de noten-lezer hangen
   daaraan.)
5. Is **toonsoort** belangrijk genoeg om er een analyseronde voor te draaien, of
   is BPM + label voor jou genoeg?
6. Wil je Beat Battle als **spel** (snel, veel duels) of als **beoordeling** (één
   keer per project, zoals de huidige review-ronde)?
