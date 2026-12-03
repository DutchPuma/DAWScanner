# Licenties en Pro — hoe het werkt en wat er nog moet

`licensing.py` regelt de gratis versie en DAWScanner Pro. Deze pagina is voor
wie het in de app inbouwt (jij, of een agent).

## Het model

- **Gratis, voor altijd:** bibliotheek scannen, zoeken, filteren, luisteren,
  projectinformatie en zien welke samples ontbreken. Dit gaat nooit op slot.
  Zo leren mensen de app kennen en vertellen ze het door.
- **Pro, eenmalige aankoop:** renderstudio (sporen, stems, mét effecten),
  beatpacks met luisterpagina, release-agenda, delen, samples terugzoeken en
  opruimen. De lijst staat in `PRO_FEATURES` in `licensing.py`.
- Een sleutel werkt op **2 computers** (instelling in Polar). Vrijgeven kan
  in de app of via het klantportaal van Polar.

## Betalen via Polar

Polar is de verkoper (merchant of record): Polar rekent af, int de btw in elk
land en stuurt de koper automatisch een licentiesleutel. Jij krijgt het
bedrag min de kosten uitbetaald.

Eenmalig instellen in Polar:

1. Organisatie aanmaken, uitbetaling instellen.
2. Product "DAWScanner Pro", eenmalige betaling.
3. Benefit **License Keys** toevoegen aan dat product, met een
   activatielimiet van 2.
4. Het **organisatie-id** (en eventueel het benefit-id) invullen in
   `licensing.py` (`POLAR_ORGANIZATION_ID`, `POLAR_BENEFIT_ID`).

Eerst testen in de sandbox:

```bash
DAWSCANNER_POLAR_ORG=<sandbox-org-id> \
DAWSCANNER_LICENSE_API=https://sandbox-api.polar.sh \
python3.12 licensing.py activate <sleutel-uit-een-testaankoop>
```

## Inbouwen in de app (nog te doen)

`licensing.py` is af en getest, maar nog nergens aangesloten. Wat er moet
gebeuren, in deze volgorde:

1. **Bij het starten** (`server.main`): `licensing.refresh()` in een
   achtergrondthread. Hij gooit nooit een fout en wacht hooguit 10 seconden,
   dus het opstarten merkt er niets van.
2. **Endpoints** in `server.py`:
   - `GET /api/license` → `licensing.status()`
   - `POST /api/license/activate {"key"}` → `licensing.activate(key)`;
     een `LicenseError` gaat als nette melding terug (400 met `error`).
   - `POST /api/license/deactivate` → `licensing.deactivate()`
   Beide POST-routes checken `_same_origin()`, zoals elke schrijvende route.
3. **Poortjes** op de Pro-routes: aan het begin van elke handler die bij een
   Pro-functie hoort `if not licensing.allowed("render_studio"): return 402`
   met een korte uitleg. Alleen schrijvende of startende routes; bekijken
   mag altijd.
4. **In de interface** (`web/app.js`): bij een 402 een venster "Dit is een
   Pro-functie" met de knop *Koop Pro* (link naar de Polar-checkout) en een
   veld *Ik heb al een sleutel*. In Instellingen een blok *Licentie* met
   status, sleutel (gemaskeerd), *Vrijgeven* en de offline-dagen.
5. **Vertalingen** in `web/nl.js`, en de stappen in de handleiding.
6. Graph verversen (`python3 knowledge-graph/scan_graph.py`) en tests draaien.

## Eerlijk over beveiliging

De broncode staat openbaar op GitHub. Wie wil, haalt het poortje eruit. Dat
is bij de meeste indie-apps zo en het is geen ramp: wie dat doet, zou toch
niet betalen. Wil je het moeilijker maken, zet de repository dan op privé
voordat je gaat verkopen, en verkoop alleen de gebouwde app.
