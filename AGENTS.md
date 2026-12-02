# Werken aan DAWScanner

DAWScanner is een lokale web-app (Python 3.10+, `http.server` + SQLite) om
FL Studio- en Logic-projecten te indexeren, doorzoeken, beluisteren en
beheren. De Engelstalige introductie staat in [README.md](README.md), de volledige
gebruikershandleiding in [docs/HANDLEIDING.nl.md](docs/HANDLEIDING.nl.md) en de
architectuur in de knowledge graph hieronder.

## Lees eerst de kaart

De codebase heeft een knowledge graph: elke module, elke import, elke
HTTP-route, elke tabel, elke test en elke architectuurbeslissing, met de
redenen erbij.

- **[knowledge-graph/KNOWLEDGE_GRAPH.md](knowledge-graph/KNOWLEDGE_GRAPH.md)** —
  begin hier. Modulekaarten (wat doet deze module, wie leunt erop, welke
  endpoints landen erop, welke tests), de API-tabel, het datamodel, de
  beslissingen met hun invarianten, en een checklist voor wijzigingen.
- **[knowledge-graph/graph.json](knowledge-graph/graph.json)** — dezelfde
  kennis als data, voor als je wilt filteren of tellen.

Noem knopen bij hun id (`module:indexer.py`, `endpoint:POST /api/scan`,
`table:projects`, `decision:D03`) in je antwoord of commit, dan bedoelen twee
agents hetzelfde.

## Na je wijziging

```bash
python3 knowledge-graph/scan_graph.py          # graph bijwerken
python3 -m unittest discover -s tests          # tests
```

Of gebruik de **⟳ Refresh**-knop in de viewer
(`python3 knowledge-graph/serve.py --open`).

`tests/test_knowledge_graph.py` faalt zolang de graph niet bij de code past, dus
vergeten verversen komt niet door CI. De test noemt de knopen en randen die er
in de code bij of af zijn, zodat je weet wat je hebt vergeten.

Heb je een architectuurkeuze gemaakt of veranderd, voeg die dan toe aan
[knowledge-graph/decisions.json](knowledge-graph/decisions.json) met de reden
en de invarianten. `KNOWLEDGE_GRAPH.md` en `graph.json` zijn gegenereerd —
pas die niet met de hand aan.

## De site

GitHub Pages serveert `docs/` van deze repo op
<https://dutchpuma.github.io/DAWScanner/> (Settings → Pages, branch `main`, map
`/docs`). `docs/index.html` + `docs/img/` is een **kopie**: de bron staat buiten
deze repo in `dawscanner-site/index.html` met `dawscanner-site/img/`. Bewerk
daar, kopieer dan, en houd de twee bestanden byte-voor-byte gelijk:

```bash
cp ../dawscanner-site/index.html docs/index.html
cp ../dawscanner-site/img/*.jpg docs/img/
```

De downloadkaarten wijzen met volledige URL's naar de release, dus bij een
nieuwe versie pas je de drie bestandsnamen in de kaarten aan én de
`VERSION`-constante in het script onderaan.

## Spelregels die niet uit de code blijken

De belangrijkste staan als invarianten in de graph; de kortste versie:

1. Geen framework, geen buildstap, geen nieuwe dependency zonder het echt
   nodig te hebben (de engine is de enige uitzondering, met een eigen
   requirements-bestand).
2. Elke schrijvende route controleert `_same_origin()`; pickers en launch ook
   `is_loopback()`.
3. Lang werk gaat naar een eigen proces (`scan_manager.py`,
   `render_jobs.py`), nooit in een HTTP-verzoek.
4. Niets van de gebruiker wordt stilzwijgend gewijzigd of verwijderd.
5. Een nieuwe kolom of tabel hoort in `SCHEMA` én in `_migrate()` van
   `indexer.py`.

Op macOS is `python3` soms nog 3.9 terwijl de app 3.10+ eist: draai de app
en de tests met `python3.12`, anders stopt de import met een `TypeError`.
