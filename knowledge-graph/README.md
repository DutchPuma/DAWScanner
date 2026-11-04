# Knowledge graph

Een kaart van deze codebase: welke modules er zijn, wie op wie leunt, welke
HTTP-route waar landt, wie welke tabel schrijft, welke tests erbij horen en
waarom het zo gebouwd is. Bedoeld voor twee dingen tegelijk: jij kunt het
lezen, en een agent (Claude, Freebuff) kan het volgen voordat hij iets
aanraakt.

Geen dependencies en geen buildstap, net als de app zelf.

## Snel starten

```bash
python3 knowledge-graph/scan_graph.py     # code scannen -> graph.json + KNOWLEDGE_GRAPH.md
python3 knowledge-graph/serve.py --open   # viewer op http://127.0.0.1:8790
```

In de viewer:

- **⟳ Refresh** scant de code opnieuw en werkt de graph bij. Handig als er
  code bij is gekomen of weg is. De knop werkt alleen via `serve.py` (een
  browser mag geen bestand op schijf overschrijven als je `viewer.html`
  gewoon opent).
- **zoeken** (`⌕`) springt naar een knoop; **klikken** opent de details met
  alles wat eraan hangt; de **chips** onderin zetten soorten knopen aan of uit
  (endpoints staan standaard uit omdat het er 103 zijn).
- Staat er "code is nieuwer dan de graph" bovenin, dan is er iets veranderd
  sinds de laatste scan: druk op Refresh.

## Wat is gegenereerd en wat is handmatig

| Bestand | Wat | Bewaard bij een refresh |
|---|---|---|
| `graph.json` | de graph zelf (knopen + randen), voor tools en agents | nee, opnieuw geschreven |
| `KNOWLEDGE_GRAPH.md` | de leesbare kaart: modulekaarten, API-tabel, datamodel, beslissingen | nee, opnieuw geschreven |
| `viewer.html` | de viewer | ja (is de bron) |
| `scan_graph.py` | de scanner die de graph bouwt | ja (is de bron) |
| `serve.py` | klein serverje voor de viewer + de Refresh-knop | ja (is de bron) |
| `architecture.json` | subsystemen, processen en stromen — met de hand | **ja** |
| `decisions.json` | architectuurbeslissingen met reden en invarianten — met de hand | **ja** |

De twee handmatige bestanden zijn het punt waar de graph meer weet dan de code
verraadt. `scan_graph.py` controleert ze bij elke refresh: noemt een beslissing
een module die niet meer bestaat, dan verschijnt er een waarschuwing in
`graph.json` (`meta.warnings`) en in de uitvoer van het commando.

## Verouderd? Dan faalt de test

`tests/test_knowledge_graph.py` bouwt de graph opnieuw in een tijdelijke map en
vergelijkt hem met de versie in de repo. Klopt hij niet meer, dan faalt de test
met de vraag om te verversen — en met de knopen en randen die erbij kwamen of
weggingen. Dat draait mee in CI (`pytest tests`), dus een vergeten refresh komt
niet door de build.

```bash
python3 -m pytest tests/test_knowledge_graph.py -q
```

De test kijkt naar de inhoud, niet naar mtimes: een verse checkout zet alle
tijden op nu, en een bestand aanraken verandert de code niet. Hij faalt pas als
de graph de code echt niet meer beschrijft — ook als iemand `graph.json` met de
hand heeft aangepast. Dezelfde test controleert dat `decisions.json` en
`architecture.json` geen bestanden noemen die niet meer bestaan.

## Een beslissing toevoegen

Zet een object in `decisions.json`:

```json
{
  "id": "D17",
  "title": "Korte titel",
  "status": "actief",
  "rationale": "Waarom het zo is. Dit is het deel dat je uit de code niet kunt halen.",
  "invariants": ["Wat je niet mag breken", "En wat een volgende agent moet checken"],
  "modules": ["server.py", "indexer.py"],
  "sources": ["README.md › Hoe het werkt"]
}
```

Daarna verversen. De beslissing wordt `decision:D17`, krijgt randen naar de
genoemde modules en verschijnt in de modulekaarten en in de viewer.

## Wat de scanner zelf uitzoekt

- modules, klassen, functies, docstrings en regelaantallen (via `ast`)
- interne imports, ook imports binnen een functie (die van `indexer.py` naar de
  parsers bijvoorbeeld), en welke namen er geïmporteerd worden
- functie-aanroepen tussen modules (`indexer.query_projects`), per functie
- HTTP-routes uit de dispatcher in `server.py`: methode, pad, `App`-methode,
  poortwachters (same-origin/loopback), foutcodes en regelnummer
- de sessie-router in `App.session_route` (`/api/sessions/...`)
- SQLite-tabellen uit `SCHEMA` en welke module ze leest en schrijft
- welke frontend-bestanden welk endpoint aanroepen
- welke test bij welke module hoort
- cyclische imports en modules zonder test

Wat het **niet** kan weten en dus in `architecture.json`/`decisions.json`
staat: waarom iets zo is, wat een proces opstart, en welke afspraken tussen
modules gelden.

## Beperkingen

- De graph gaat over de vorm, niet over gedrag: een aanroep in een string of
  een dynamische dispatch wordt niet gezien.
- Een route die niet via `parts`/`len(parts)` in de dispatcher staat, wordt
  niet gevonden.
- `import`-relaties zijn statisch; een optionele import achter een `try` telt
  gewoon mee (met `deferred: true` als hij binnen een functie staat).
- De graph is een momentopname. Verander je code, ververs hem — anders liegt
  hij en dat is erger dan geen graph.

## De graph met de hand bevragen

```bash
# welke modules schrijven in projects?
jq -r '.edges[] | select(.kind=="writes" and .target=="table:projects") | .source' knowledge-graph/graph.json

# welke endpoints landen op indexer.py?
jq -r '.edges[] | select(.kind=="serves" and .source=="module:indexer.py") | .target' knowledge-graph/graph.json

# alles wat aan D05 hangt
jq -r '.edges[] | select(.source=="decision:D05") | .target' knowledge-graph/graph.json
```
