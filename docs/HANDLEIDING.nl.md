# DAWScanner

Lokale web-app om FL Studio-projecten (`.flp`) en Logic Pro-projecten
(`.logicx`, `.logic`) op je eigen schijf en op een gemounte netwerkshare te
indexeren, doorzoeken en beheren. Geen installatie, geen dependencies:
Python 3.10+ en de browser zijn genoeg. De index staat in SQLite en de UI
draait op `127.0.0.1`.

## Functies

- **Incrementele scan** van meerdere mappen/shares, in de achtergrond met
  voortgang. Ongewijzigde bestanden (zelfde pad, grootte en mtime) worden niet
  opnieuw geparseerd.
- **Treffers meteen in de lijst**: elk project dat de scan vindt, staat er
  direct in — nog vóór het bestand gelezen is — en de lijst ververst zichzelf
  tijdens het scannen. De scanbalk telt ze mee (“*n* nieuw in de lijst”), dus je
  kunt al beginnen met beoordelen terwijl de rest van de share nog langskomt.
  De metadata (titel, BPM, plugins) vult zich zodra dat project gelezen is. Dat
  geldt ook voor de audiopagina: gemeten mp3's en wavs verschijnen tijdens de
  audioscan al in de lijst.
- **Scansnelheid**: in de scanbalk (tijdens een scan) en bij **Instellingen**
  staat een slider van 0,25× tot 8×. Onder 1 wacht de scanner tussen
  bestanden, zodat de speler en je share voorrang houden; boven 1 leest hij
  meerdere bestanden tegelijk (tot 8 lezers). Het geldt voor de projectscan,
  de audioscan, de mapgroottes en de zoekmappen, en een lopende scan neemt een
  nieuwe stand binnen enkele seconden over — handig als je tijdens het scannen
  wilt luisteren. De keuze staat in de index en geldt dus ook na een herstart.
- **Automatische previews**: bij **Instellingen → Scannen** staat **Gebruik een
  render naast een project als preview**. Staat dit aan, dan koppelt een scan
  een audiobestand met dezelfde naam (zoals `Track.wav` naast `Track.flp`)
  automatisch als preview. Zet je het uit, dan blijven bestaande previews
  staan maar maakt een volgende scan geen nieuwe koppelingen.
- **Scan afbreken**: in de scanbalk staat zolang er gescand wordt **Afbreken**.
  De scanner rondt het bestand of de map waar hij mee bezig is af en stopt
  daarna; alles wat hij al vond staat meteen in de lijst. Dit werkt voor de
  projectscan, de audioscan, de mapgroottes en de zoekmappen. Reageert een scan
  niet (bijvoorbeeld omdat een share hangt), dan wordt het proces na een paar
  seconden beëindigd; de index blijft intact.
- **Scannen blijft doorlopen**: de scan draait in een eigen achtergrondproces,
  niet in de browser. Je kunt de browser sluiten, de app herstarten of de
  webserver stoppen; de scan gaat door en werkt de index bij. Open je de app
  later weer, dan zie je de lopende scan of de resultaten.
- **Metadata uit het .flp-bestand zelf**: titel, BPM, FL Studio-versie, PPQ,
  aantal kanalen, auteur, genre, notities, plugins en sampleverwijzingen.
  FL Studio is niet nodig; het binaire formaat wordt direct gelezen.
- **Logic Pro-projecten**: een `.logicx`-bundel en een los `.logic`-bestand
  komen in dezelfde lijst, met een **Logic**-label. Van een bundel leest de app
  titel, artiest en genre uit `Resources/ProjectInformation.plist` (of
  `Alternatives/000/MetaData.plist`) en het tempo uit de tempo-map in
  `ProjectData` — Logic hoeft daarvoor niet open. De FLP-speler slaat ze over;
  de render die ernaast staat (`.wav`, `.mp3`, `.aiff`, `.m4a`) speelt met
  **▶**, net als bij FLP. Staat er geen render, dan kun je in het detailpaneel
  en in de beoordelingskaart de opnames uit de bundel zelf beluisteren
  (`Media/Audio Files`), één voor één in de speler onderaan. Ontbreekt de
  render, koppel er dan zelf een (zie hieronder).
  De bundel zelf wordt niet ingelopen, dus zijn media vervuilen je index niet.
- **Render koppelen**: heeft een project geen render naast zich staan, dan kies
  je in het detailpaneel of in de beoordelingskaart met **Render koppelen…**
  een mp3, wav of ander audiobestand. Dat mag ook een render zijn die elders
  staat, of een opname uit een andere map. De koppeling gaat vóór een render
  die de scan zelf vond en werkt meteen in de lijst (**▶**), de details en de
  beoordeling. Met **Loskoppelen** val je terug op de render naast het project
  (of op niets). De zoekknop opent de bestandskiezer van je bureaublad; zonder
  grafische sessie typ je het pad zelf. De app schrijft niets in het project
  en verplaatst geen bestanden.
- **Zoeken en filteren**: vrije zoekopdracht (titel, bestandsnaam, pad, auteur,
  genre, plugin), categorie (de bovenliggende map), plugin, BPM-bereik,
  favorieten, projecten met missende samples en duplicaten. Sorteren op
  recent/naam/titel/BPM/categorie/plugins/samples/grootte/missende samples, met
  paginering. Klik op een kolomkop om op dat veld te sorteren; nog een klik
  wisselt tussen hoog→laag en laag→hoog. De volgorde geldt voor de hele index,
  niet alleen de zichtbare pagina.
- **Zoektaal**: je kunt filters ook typen in de zoekbalk — `bpm:>120`,
  `bpm:120-140`, `bpm:128`, `cat:Techno`, `plugin:Serum`, `label:Keep`,
  `missing:yes`/`missing:no`, met waarden tussen aanhalingstekens als ze
  spaties hebben (`cat:"Drum & Bass"`). Wat geen sleutel is blijft gewone
  zoektekst, dus `club bpm:>120` werkt gewoon. Terwijl je typt verschijnen de
  sleutels en de waarden die in je index voorkomen; pijltjes kiezen, Enter of
  Tab vult aan. Een filter uit de zoektaal staat als chip naast de andere
  filters en gaat weg met het ✕ op die chip. Klik je een categorie in de
  zijbalk aan, dan laat een gewone zoekopdracht die filter met rust.
- **Lijsten**: onder **Lijsten** in de zijbalk maak je met **+** je eigen
  selecties ("kort houden", "nog bouncen"). Een project kan in meerdere lijsten
  tegelijk staan; een lijst is geen label en verandert niets aan het bestand.
  Klik op een lijst om hem als filter te zetten — hij komt dan als chip in de
  filterbalk, met een teller naast de naam — en klik nog eens om hem weer los
  te laten. Het ✕ achter de naam verwijdert de lijst in twee klikken (eerst
  **Delete?**); de projecten zelf blijven staan, alleen de lijst verdwijnt.
  In de relaxmodus zet je de track die je hoort met één keuze in een lijst.
- **Collecties**: in de zijbalk staan vier automatische selecties met een live
  telling — **Nog nooit geopend**, **Half jaar stil** (wel geopend, laatste keer
  langer dan zes maanden geleden), **Veel samples, geen render** (20 of meer
  samples en geen render ernaast) en **Klaar maar onbeoordeeld** (render
  aanwezig, geen ontbrekende samples, nog geen locatie). Eén klik zet de
  collectie als filter, nog een klik haalt hem weg; bovenaan staat hij als chip
  zodat je ziet waar je zit. De tellingen volgen **Autosaves verbergen** en
  tellen één keer per uniek bestand, net als de lijst. Een collectie is een
  selectie, geen map op schijf: de app verplaatst of wijzigt niets.
- **Modus X — ongebruikte audio opruimen**: deze modus leest je `.flp`-bestanden
  en toont audioclips die in géén enkel arrangement (alle playlist-tabs) op de
  tijdlijn staan. Alles wat ergens gebruikt wordt blijft staan: een clip die
  wél in een arrangement staat, hetzelfde bestand in een sampler- of ander
  kanaal, een bestand dat een ander geïndexeerd project gebruikt, of een
  bestand buiten de projectmap. Autosaves blijven buiten de analyse. Klik een
  bestand aan om het te beluisteren; met **Naar prullenbak** verplaats je de
  selectie naar `<indexmap>/trash/<datum>-<id>/`, met het originele pad in
  `manifest.json`. In de prullenbak kun je beluisteren, **Terugzetten** (nooit
  overschrijven) of **Definitief verwijderen**. Er wordt niets gewist zonder
  die laatste, expliciete stap.
- **Autosaves verbergen**: de knop **Autosaves verbergen** naast **Kolommen**
  haalt FL Studio-autosaves uit de lijst: bestanden met `(autosaved …)` in de
  naam en alles in een `Backup`- of `Autosave`-map. Op een doorsnee-index is
  dat het grootste deel van de bestanden, dus dit scheelt veel ruis en
  laadtijd. De tellers, categorieën en de footer volgen de filter mee; er
  wordt niets verplaatst of verwijderd. De keuze wordt per browser bewaard.
- **FLP-speler in de lijst**: elke rij heeft tussen de favorietster en de
  projectnaam een **FLP**-knop; helemaal rechts staat **↗** om het project in FL
  Studio (of Logic Pro) te openen en **▶** voor de render (als die er is). Die **FLP**-knop klapt onder de rij de FLP-speler open — dezelfde
  als in het detailpaneel, met transport, tijdlijn en sporen — en start meteen.
  Zo luister je door je projecten zonder eerst de details te openen. De
  kanalenlijst blijft in het detailpaneel, zodat de rij compact blijft.
  **Sluiten**, nog een keer **FLP** of **Esc** klapt hem dicht; er is er altijd
  maar één open. Open je de details of de beoordeling, dan stopt de speler in
  de lijst. De speler onthoudt wat hij al eens heeft ingelezen en haalt alleen
  de samples die hij de komende seconden nodig heeft, zodat een tweede project
  meteen begint in plaats van te wachten op alle samples van de share.
  Naast de klok zit een klein **niveaubalkje**: dat beweegt als de speler echt
  geluid maakt. Beweegt het wel maar hoor je niets, dan staat je tabblad of
  systeemgeluid uit; blijft het leeg, dan heeft dit project geen afspeelbare
  samples (synths en VST's kan de speler niet laten klinken — de hint noemt
  hoeveel kanalen stil blijven). De speler start het geluid al bij de eerste
  klik en hervat zelf als de browser het onderweg pauzeert.
- **Beoordelen**: **Beoordelen** naast **Kolommen** opent één project per keer,
  in de volgorde van de huidige filters en zonder autosaves. Met **1**–**8** zet
  je meteen een locatie en ga je verder (**1** Af, **2** Goed, **3** Potentie,
  **4** Niet goed, **5** Zelfgemaakte beat goed, **6** Zelfgemaakte beat
  slecht, **7** Nakijken, **8** FIREEE); **→** slaat over, **spatie** start de
  **FLP-speler** in de kaart (noten, samples en audio-clips, net als in het
  detailpaneel; synths en VST's blijven stil), **Enter** opent de details en
  **Esc** stopt (in het zoekveld wist **Esc** eerst alleen de zoekopdracht).
  Naast de vaste volgorde kun je zelf door de ronde browsen: rechts staat de
  **lijst** met alle projecten van deze ronde, met een zoekveld op naam, map en
  categorie. Klik een naam aan om er direct naartoe te springen — bijvoorbeeld
  omdat een titel je aanspreekt — en ga daarna gewoon verder met **→** of de
  cijfers. **Lijst** in de kop klapt de lijst in of uit; op een smal scherm
  staat hij boven de kaart. Een project dat je beoordeelt verdwijnt meteen uit
  de lijst. Je ziet de voortgang, de metadata, de plugins, de speler en —
  als die er is — de render naast het project. Zonder locatiefilter
  begin je bij de onbeoordeelde projecten; met een locatie gekozen in de
  filterbalk beoordeel je die selectie. Welke selectie dat is, staat naast
  **Beoordelen** in de kop. Is die leeg, dan zegt de kaart dat — en kun je daar
  meteen de filter wissen om alsnog alles te beoordelen. Beoordeelde projecten
  komen niet terug. De tellers en de lijst worden bij sluiten bijgewerkt.
  **Locaties bewerken** onderaan de kaart opent hetzelfde venster als **✎
  Locaties** in de filterbalk; na opslaan gebruikt de kaart meteen de nieuwe
  namen en kleuren.
- **Albummodus**: **Albums** in de zijbalk toont elke projectmap als album, met
  het aantal tracks, hoeveel ervan beoordeeld zijn (voortgangsbalk), de
  locaties en de totale grootte. Sorteren kan op recent, naam, aantal tracks en
  onbeoordeelde tracks; zoeken filtert op de mapnaam. **Beoordelen** opent de
  tracks van dat album in de beoordelingskaart, op tracknaam gesorteerd, en
  begint bij de eerste track zonder locatie. Je gaat met **1**–**8** of **→**
  door het album; beoordeelde tracks blijven in de tracklist staan met hun
  locatie, zodat je het album als geheel ziet en kunt terugspringen. Is alles
  gedaan, dan heet de knop **Bekijken** en opent hij de complete tracklist.
  Autosaves tellen niet mee en kopieën met dezelfde inhoud gelden als één
  track; een album is dus de map zelf, niet de map erboven.
- **Relaxmodus (randomizer)**: **Relax** in de zijbalk opent de randomizer;
  je zet hem zelf aan met **Start randomizer**. Daarna kiest hij steeds één
  willekeurig project met geluid: een FLP met samples speelt in de echte
  FLP-speler, een Logic-project met een render ernaast speelt die render.
  Heeft een FLP zelf geen samples maar wel een render, dan pakt hij de render;
  heeft een `.logicx` geen render, dan speelt hij het eerste audiobestand uit
  de bundel. Projecten zonder geluid worden automatisch overgeslagen.
  **Volgende** of **→** gaat verder, **spatie** pauzeert of hervat (ook de
  render), **Esc** stopt. Met **Automatisch volgende** (bewaard per browser)
  begint na het einde van een track de volgende; zonder dat blijft hij aan het
  einde staan. De laatste 30 tracks blijven uit de selectie, ook als kopieën
  van dezelfde inhoud, en autosaves doen nooit mee. Verlaat je de pagina, dan
  stopt het geluid; de modus speelt dus niet op de achtergrond door.
  Onder de speler staat een **equalizer** met 5 tot 20 banden tussen 32 Hz en
  16 kHz, een **gain** van −12 tot +12 dB en **Bass boost** (+6 dB onder
  100 Hz). Je kiest het aantal banden met **Banden**; **Vlak** zet alle
  banden en de gain op nul.
  De EQ-instellingen worden per project in deze browser bewaard, dus een
  nummer waar je aan hebt gedraaid klinkt later weer met dezelfde stand. Is er
  een render aan het project gekoppeld, dan staat die als aparte speler onder
  de FLP-speler; de EQ geldt voor zowel de FLP-speler als de render. Speel je
  de render, dan pauzeert de FLP-speler en andersom.
  Onder de kaart staan naast **Volgende** en **Stop** drie knoppen om iets met
  de track te doen zonder de randomizer te verlaten: **Open in FL Studio**
  start het project op deze machine in FL Studio — bij een Logic-project heet
  de knop **Open in Logic Pro** en opent hij Logic — met dezelfde route als de
  knop in het detailpaneel, dus ook de melding als het bestand niet meer op
  schijf staat. **★ Favorite** (of de toets **F**) zet het project bij je
  favorieten, en **Lijst** zet het in een
  van je lijsten of maakt met **＋ Nieuwe lijst…** meteen een nieuwe aan.
- **Selectie**: vink projecten aan met het vakje links in de rij
  (shift-klik voor een reeks, of het vakje in de kop voor de hele pagina). In de
  balk onderaan zet je dan in één keer een locatie, favoriet of “Geen” op de
  selectie. De selectie geldt voor de zichtbare pagina en verdwijnt bij
  pagineren of filteren.
- **Openen in FL Studio**: in het detailpaneel open je het project met
  **Open in FL Studio** of je toont het in de bestandsbeheerder met **Show in
  folder**. In de lijst doet de **↗**-knop op elke rij hetzelfde, één klik en
  zonder eerst het detailpaneel te openen; bij een Logic-project heet de knop
  **Open in Logic Pro** en opent hij Logic. Dat werkt alleen op de machine waar
  de app draait; zonder bureaublad of zonder `xdg-open`/`gio` meldt de app dat
  openen niet lukt.
- **Kolommen aanpassen**: **Kolommen** boven de lijst verbergt velden die je
  even niet nodig hebt (BPM, Plugins, Categorie, Samples, Grootte, Gewijzigd)
  en laat je ze verslepen of met de pijltjes verplaatsen. Project blijft altijd
  zichtbaar; de ster, de **FLP**-knop, **↗** en de afspeelknop houden hun vaste plek. De keuze wordt
  per browser bewaard, dus op een smal scherm kun je alleen de titel en
  locatie laten staan.
- **Projectspeler**: open een project en speel het af in de app. De speler
  leest patronen, noten en het playlist-arrangement uit het `.flp` en speelt de
  sample-kanalen in sync met tempo, toonhoogte, velocity en pan. Je ziet de
  arrangement-sporen met een playhead, kunt klikken om te springen en per
  kanaal of de audio gevonden is. Synths en VST's staan er wel bij maar blijven
  stil: hun geluid zit niet in het projectbestand. De speler laadt alleen de
  samples die in de tijdlijn voorkomen (begin eerst), en als je op ▶ drukt
  terwijl die nog laden wacht hij met de transporttijd tot het begin klaar is
  in plaats van stil vooruit te lopen. Uitgeknipte audio-clips beginnen op hun
  eigen trim-punt in de opname (FL 21+), zodat een stuk uit het midden van een
  take niet als het begin van die take klinkt. Houdt de browser Web Audio tegen, dan
  zegt de speler dat; een project zonder beluisterbaar kanaal krijgt een
  uitleg in plaats van stilte. Naast het tempo staat een **snelheidsslider**
  van 0,5× tot 1,5× (stappen van 0,05): de tijdlijn loopt sneller of trager
  mee en de toonhoogte beweegt mee, zoals een bandje. Tijdens het slepen zie
  je alleen de waarde; bij loslaten wordt de tijdlijn opnieuw opgebouwd en
  speelt hij door op dezelfde plek in het nummer. De knop **↺** zet de
  snelheid terug op 1×. Elke kanaalregel heeft een **fader** van −24 tot +6 dB
  (dubbelklik voor 0 dB), zodat je sporen harder of zachter kunt zetten zoals
  in de mixer van FL Studio; dat werkt meteen, ook voor noten die al
  klaarstaan. Snelheid en mix worden per project in deze browser bewaard en
  horen dus bij dat ene project — zodra je iets verandert, staat het er de
  volgende keer weer, en met de slider op 1× en de faders op 0 dB verdwijnt de
  bewaarde stand. De tijdlijn zelf kun je slepen: tijdens het slepen stopt het
  geluid en loopt de klok mee, en bij loslaten speelt hij daar verder (of
  blijft staan). Met **Ga naar** typ je een tijd als `1:23`, `83` of `1:23,5`;
  de pijltjes op de tijdlijn springen 5 seconden (10 met Shift) en Home/End
  gaan naar begin en eind. Met **A** en **B** zet je twee punten — nog eens
  klikken wist dat punt — en **⟲** herhaalt het stuk ertussen; de punten
  schuiven mee als je de snelheid verandert. A–B hoort bij de sessie en wordt
  niet bewaard.
- **Mixer uit het project**: onder de kanalenlijst van de speler staat het
  mengpaneel zoals het in het `.flp` staat. Per insert zie je de stand van de
  fader, de pan en de effectketen in slotvolgorde (de VST achter een
  *Fruity Wrapper* krijgt zijn eigen naam, bijvoorbeeld Auto-Tune Pro), met de
  master als eerste regel. De masterfader wordt toegepast op het geluid; als het
  bestand ook de koppeling kanaal → insert bewaart, erft elk kanaal de fader en
  pan van zijn insert bovenop zijn eigen volume. FL 25 schrijft die koppeling
  niet in het projectbestand (alleen oudere versies doen dat). Daarom staat er
  in dat geval een keuzelijst **Channels play through** boven de lijst: kies je
  daar een insert, dan tellen de fader en de pan van die insert mee voor alle
  kanalen en verandert het geluid dus echt (het label springt dan op *insert
  applied*). Die keuze hoort bij dat project en wordt net als de faders en de
  snelheid in je browser bewaard; **as saved** zet hem terug. Is de routing wél
  in het bestand opgeslagen, dan staat er geen keuzelijst — elk kanaal speelt
  dan al door zijn eigen insert. De effecten zelf draaien niet mee: FL's eigen
  plugins en VST's zitten niet in het bestand, alleen hun stand en hun preset.
- **Thema's**: **◐ Thema's** in de bovenbalk opent de themawinkel. **Sound
  Core** is de donkere, cyaan-paarse look van het eerste-startscherm; daarnaast
  staan onder meer Middernacht, Studio, Mint, Magenta, Papier en Daglicht. Je
  maakt er zelf bij met de tintschuif en de keuze donker of licht. **Verras me**
  kiest een willekeurige tint, **Bewaren en gebruiken** zet je thema tussen de
  andere. Elk thema is een volledige set kleuren — achtergrond, panelen, randen,
  tekst, accent, waarschuwingen en badges — dus ook een zelfgemaakt thema is
  overal consistent. Je keuze staat in de browser (localStorage) en geldt alleen
  voor jou; de app en de index veranderen niet mee.
- **Oppervlak**: onder de thema's kies je het materiaal, en dat geldt voor elk
  thema. **Core** is de nieuwe standaard: een diep raster, doorschijnende
  panelen en een cyaan gloed, zoals het eerste-startscherm. **Standaard** is de
  app zoals hij was. **Glas** maakt panelen doorschijnend met een blur, zodat de
  kleurwolk achter de app erdoorheen schemert. **Neon** legt een accentgloed
  langs randen, knoppen en de actieve rij. **Mat** haalt alle schaduw en glans
  weg en laat alleen randen over. Het oppervlak staat los van de tint: glas met
  Mint, neon met Papier, alles kan. Ook deze keuze wordt per browser bewaard.
- **Effecten**: **Instellingen → Weergave → Visuele effecten** kiest **Volledig**,
  **Beperkt** of **Uit**. Volledig houdt glas, gloed en beweging. Beperkt haalt
  blur en sfeerbeweging weg. Uit maakt panelen vlak en statisch; handig op een
  trage computer. De stand staat per browser en verandert de app of index niet.
- **Highlighten**: ster per project; favorieten krijgen een accent in de lijst,
  een eigen filter en een teller.
- **Audio-preview**: een render met dezelfde naam naast het project
  (`.wav`, `.mp3`, `.ogg`, `.flac`, `.aiff`, …) speelt direct in de UI, met
  HTTP-range-support zodat je kunt spoelen. Automatisch koppelen is uit te
  zetten bij **Instellingen → Scannen**.
- **Audio op lengte**: **Audio** in de zijbalk indexeert alle mp3- en
  wav-bestanden in je projectmappen en leest van elk bestand de speelduur —
  alleen de kop, niet het hele nummer. Met de schuif kies je een minimale
  lengte (standaard **1:30**); alles wat korter is blijft buiten de lijst. De
  lijst toont de langste eerst, met pad, grootte en datum, en **▶** speelt een
  bestand in de speler onderaan. De maten worden bewaard: een tweede scan leest
  alleen gewijzigde bestanden opnieuw. Tijdens de scan laat de balk het bestand
  zien dat op dat moment gemeten wordt, met een teller die per bestand oploopt —
  ook binnen één grote map. Verschijnt er niets, dan zegt de pagina
  dat je eerst moet scannen; bestanden waarvan de kop geen lengte prijsgeeft
  staan er apart bij geteld.
- **Sounds zoeken met mappen**: **Sounds** in de zijbalk gebruikt mappen als
  zoekopdracht. Maak in je bibliotheek een map waarvan de naam met een **?**
  begint — `?kick`, `?808 bass`, `?snare tight` — en de tekst na het
  vraagteken is de zoekterm. **Zoek nieuwe mappen** leest je mappen (alleen
  mappen, geen bestanden, dus veel sneller dan een projectscan) en daarna
  zoekt DAWScanner de term in alle geïndexeerde mp3- en wav-bestanden. Elk woord
  van de term moet in de bestandsnaam voorkomen; namen die met de term beginnen
  staan bovenaan, daarna de kortste naam. Per zoekmap zie je de eerste treffers
  met lengte en **▶**, en **Alle N tonen** opent de volledige lijst. Er wordt
  niets verplaatst of gekopieerd. Hiervoor moet je audio geïndexeerd zijn
  (**Audio scannen**); is dat nog niet gebeurd, dan zegt de pagina dat.
- **Geen noten?** Projecten die alleen audio-clips in de playlist hebben spelen
  die clips gewoon af; pas als er geen noten én geen audio-clips zijn meldt de
  speler dat. Projecten zonder playlist gebruiken één patroon (met een
  patroonkeuze in de speler).
- **Duplicaten**: SHA-256, alleen berekend voor bestanden met een gelijke
  grootte (dus snel). De hoofdlijst toont per inhoud nog één exemplaar (het
  oudste, of je favoriet); die inhoudssleutel staat als kolom met index in de
  index, zodat de lijst en de tellingen erover niet elke keer de hele tabel
  hoeven langs te lopen; **Duplicaten** opent een eigen pagina met alle
  groepen, de zichtbare kopie en de overige kopieën, met paginering. Er wordt
  niets van schijf verwijderd. Ook in het detailpaneel staan de kopieën van
  een project.
- **Mappen op grootte**: **Mappen** toont elke projectmap met de totale grootte
  van alle bestanden erin (projecten, autosaves, audio en samples), met audio
  apart en gesorteerd op grootte. Zo zie je in welke nummers je het meest hebt
  opgenomen. Een `Backup`- of `Autosave`-submap hoort bij het nummer erboven;
  geneste projectmappen tellen niet dubbel. De maten worden tijdens een scan
  bijgehouden en zijn met **Groottes berekenen** ook los te verversen, in een
  eigen achtergrondproces (zonder de .flp-bestanden opnieuw te lezen).
- **Locaties met kleuren**: elk project krijgt één gekleurde locatie
  (**Af**, **Goed**, **Potentie**, **Niet goed**, **Zelfgemaakte beat goed**,
  **Zelfgemaakte beat slecht**, **Nakijken**, **FIREEE**, of je eigen namen en
  kleuren). Met **✎ Locaties** naast de filterbalk hernoem je ze, kies je een
  andere kleur, voeg je er een toe (**+ Locatie**) of haal je er een weg (✕);
  dezelfde knop **Locaties bewerken** staat in elke beoordelingskaart, zodat je
  dat tijdens het beoordelen kunt doen zonder de ronde te verlaten. Een
  bestaande locatie verwijderen laat de projecten onbeoordeeld achter, niets
  wordt van de share verwijderd.
  **Nakijken** is voor bestanden die corrupt zijn of waar niets in staat en die
  je later nog wilt bekijken: je zet ze apart en vindt ze terug met die filter.
  Je sleept een project uit de lijst naar een locatie, of een hele map vanaf de
  mappenpagina; alle kopieën van hetzelfde bestand krijgen dezelfde locatie.
  De kleur staat als stip in de lijst, in het detailpaneel en op de
  mappenpagina. Je kunt op locatie filteren. Bestanden op de share blijven
  staan waar ze staan: dit is registratie in de app, geen verplaatsing.
- **Verplichte registratie**: open je een project dat nog geen locatie heeft,
  dan vraagt de app eerst *Wat is dit voor project?* met de zes keuzes. Je
  moet kiezen voor het detailpaneel opent. De vraag komt ook terug zodra een
  project **10× geopend** is sinds de laatste beoordeling, of als die
  beoordeling **ouder is dan twee maanden**; de melding zegt welke van de twee.
  De keuze is later in het detailpaneel te wijzigen; daar staat ook hoe vaak
  het project geopend is. **Onbeoordeeld** in de filterbalk toont wat nog niet
  geregistreerd is; **Beoordelen** loopt die lijst met het toetsenbord door.
- **Missende samples**: Windows-paden worden via instelbare padvertalingen en
  een basename-index van je project- en samplemappen opgezocht.
  `%FLStudioUserData%/Projects/…` wordt vertaald naar de echte map naast het
  project (FL Studio 20+ bewaart paden zo); alleen
  `%FLStudioFactoryData%` geldt als factory-sample en telt niet als "mist".
  Onvindbare samples staan gegroepeerd op bestandsnaam in **Missende
  samples…** (in de zijbalk onder *Missende samples*, en in de instellingen):
  "`kick_01.wav` ontbreekt in 40 projecten". Kies één keer de map waar dat
  bestand ligt en alle projecten die het missen zijn meteen weer compleet —
  de app zoekt in die map en zijn submappen. Met **Een bibliotheek
  koppelen…** doe je dat in één keer voor een hele samplebibliotheek: elk
  ontbrekend bestand dat daar (of in een submap) staat wordt gekoppeld, de rest
  blijft staan. Een koppeling raakt alleen wat nu ontbreekt, blijft in de index
  staan en geldt bij elke volgende scan, ook als het bestand buiten je
  samplemappen ligt. Er wordt niets gekopieerd of verplaatst.
- **Map kiezen**: **Verkenner…** opent de mappenkiezer van je bureaublad —
  de Verkenner-dialoog op macOS, zenity of kdialog op Linux — startend in de map
  die al in het veld staat. Je kiest de map zoals je gewend bent en die komt in
  het veld; een pad typen kan ook.
  **Bladeren…** opent de mappenbrowser in de app, met je home, mounts en alle
  gemounte netwerkshares (SMB via gvfs, cifs, NFS, sshfs) als snelkoppeling.
  Die browser blijft de terugvaloptie als er geen grafische mappenkiezer is.
  Gemounte shares staan bovenaan die kiezer met een netwerkmarkering.
- **Zip per project**: in het detailpaneel staat onderaan bij **Dit project
  versturen** wat er in de zip gaat. Je vinkt per project aan wat mee moet en
  de app onthoudt die keuze voor dat project: het projectbestand (`.flp`, of
  de hele `.logicx`-bundel), de render die ernaast staat, en de samples die de
  index van dat project kent. Een sample dat je al in een andere map hebt
  gekozen telt één keer mee, twee samples met dezelfde naam krijgen hun eigen
  map erboven, en een bestand dat niet meer op schijf staat wordt overgeslagen
  en gemeld in plaats van de zip te laten mislukken. De zip komt in de vaste
  **exportmap** (Instellingen → *Exportmap*) en heet net als het project; er
  wordt niets verplaatst of verwijderd. Audio wordt zonder hercompressie in de
  zip gezet (sneller) en de rest wordt ingepakt. De zip wordt eerst als
  `.part` geschreven en pas daarna op zijn plek gezet, zodat er nooit een half
  bestand klaarstaat dat je per ongeluk verstuurt.
- **Mail met één klik**: **Mail…** in hetzelfde blok opent een scherm met de
  gekozen contactkaart, een onderwerp en een mail die al is ingevuld met de
  titel, het tempo, het aantal samples en de zip van dit project. **Mail
  kopiëren** zet de mail (met de `Aan:`-regel erboven) op je klembord;
  **Kopiëren en WeTransfer openen** doet dat en opent wetransfer.com in een
  nieuw tabblad, waar je de zip uit je exportmap naartoe sleept. WeTransfer
  heeft geen openbare API, dus dit is precies die ene stap: de app zet de mail
  en het bestand klaar, jij sleept en plakt.
- **Contactkaarten**: **Contactkaarten…** in de instellingen houdt bij wie je
  projecten stuurt — naam, rol, e-mail, telefoon, studio en een notitie per
  kaart. De kaarten staan in de index, dus ze gaan mee met je back-up en zijn
  op elke machine hetzelfde; de mail van een project vult zich met de gekozen
  kaart. Met **Naar telefoon…** download je één `.vcf`-bestand met alle kaarten
  (of het ⤓-knopje bij één kaart), dat je op je telefoon in het adresboek zet —
  zo staan dezelfde gegevens overal.
- **Muziekalbums**: op de pagina *Muziekalbums* zet je eigen bounces en demo's
  (mp3, wav, aiff, flac, m4a) in een tracklist. **+ Muziek toevoegen…** opent de
  bestandskiezer van je bureaublad en zet de gekozen bestanden achteraan;
  **Uit bibliotheek** haalt een nummer terug dat je al eerder toevoegde, ook
  als het uit een gedeeld pakket komt. De pijltjes veranderen de volgorde en
  de balk onderaan speelt het album achter elkaar, met een sleepbare
  voortgangsbalk. **Zip maken** schrijft één zip met de audio en
  `dawscanner-album.json` naar de exportmap.
- **Muziek delen en ontvangen**: **Selectie delen…** maakt van aangevinkte
  nummers één zip, zonder dat je er eerst een album van hoeft te maken — handig
  voor een demo of een paar stems. Wat een andere producer je stuurt, open je
  met **⇣ Ontvangen openen…**; het wordt uitgepakt in
  `<ontvangstmap>/Albums` en staat daarna onder de tab **Gedeeld met jou**,
  niet meteen als album. Daar luister je eerst, en zet je met **＋** één nummer
  of met **Aan album toevoegen…** het hele pakket in een bestaand of nieuw
  album. Zo bouw je samen een collab-ep of demoband. **Vergeten** haalt alleen
  het pakket uit de index; de audio blijft op schijf staan. De audiobestanden
  worden nooit gekopieerd of geüpload: een ontvangen pakket blijft in de
  ontvangstmap staan, je eigen muziek blijft waar hij stond.
- **Direct via Tailscale**: op *Gedeelde projecten* en *Muziekalbums* staat de
  kaart **Direct via Tailscale** met je eigen code
  (`100.x.x.x:poort:sleutel`). **Code kopiëren** zet hem op je klembord; stuur
  hem naar de andere producer via een bericht dat je al hebt. Die plakt de
  code bij zichzelf en klikt **Connect**. Onder het codeveld zit het adresboek:
  bewaar een code één keer met een naam (**Save contact**) en daarna is
  verbinden één klik uit de lijst — met per contact of je verbonden bent en of
  daar iets live te horen is. Daarna verstuurt **Tailscale** bij
  een zip onder *Verzonden*, of **Via Tailscale versturen** bij een album, het
  bestand rechtstreeks naar de andere DAWScanner. De ontvanger pakt het meteen
  uit — een project in de ontvangstmap, een album onder *Gedeeld met jou* — en
  zet het in de index; er hoeft niets gedownload te worden. De ontvanger
  luistert alleen op het Tailscale-adres, nooit op je wifi, en eist de sleutel
  uit de code. Beide apps moeten openstaan; Tailscale versleutelt het verkeer.
  De eerste keer kan macOS vragen of DAWScanner inkomende verbindingen mag
  aannemen — sta dat toe, anders komt er niets binnen.
- **Live luisteren** in plaats van zippen: open een project en klik in **Dit
  project versturen** op **Deel live**. Zorg dat de verbinding beide kanten op
  staat (ieder plakt de code van de ander), want de luisteraar haalt de audio
  bij jou op. De andere DAWScanner ziet het project dan
  onder *Direct via Tailscale* staan met de renders en opnames erbij; één klik
  op een track en je hoort hem, zonder dat er een zip heen gaat en zonder dat
  er iets wordt opgeslagen. Je kiest per project wat je deelt, **×** trekt het
  meteen in, en sluit je DAWScanner, dan is het weg. Alleen de renders en opnames
  gaan over de lijn — de samples van het project blijven thuis — en de andere
  kant kan niets anders van je schijf opvragen dan wat je zelf openzet. De
  andere computer moet openstaan: live is luisteren, geen kopie om te bewaren.
- **Je index blijft bewaard**: de database staat buiten de programmamap en
  overleeft het sluiten van de browser, een herstart en een update van de app.
  Een niet-gemounte, lege of half gelezen share wist niets: verwijderde
  bestanden verdwijnen pas nadat hun map volledig en zonder leesfouten is
  gescand. Bij twijfel meldt de app het en blijft de oude index staan.

## Starten

```bash
./run.sh --open
# of
python3 server.py --open
```

DAWScanner vraagt **Python 3.10 of nieuwer** (getest met 3.12). Staat `python3`
op je Mac nog op 3.9, start dan met `python3.12 server.py`; anders stopt de
app met een melding over de versie in plaats van een `TypeError`.

Standaard op <http://127.0.0.1:8765>. Opties:

| Optie | Betekenis |
| --- | --- |
| `--port 8765` | andere poort |
| `--host 127.0.0.1` | ander bindadres (alleen bewust openzetten) |
| `--db /pad/index.db` | andere locatie voor de index |
| `--open` | browser automatisch openen |
| `--no-open` | browser juist niet openen (een pakket opent hem zelf) |
| `--window` | eigen venster in plaats van een browsertab |
| `--no-window` | juist geen eigen venster (een pakket opent er standaard één) |

De index staat standaard in `~/.local/share/dawscanner/index.db` (of onder
`$XDG_DATA_HOME`), en op Windows in `%LOCALAPPDATA%\dawscanner\index.db`. Elke
laptop houdt zijn eigen index bij; de app leest de share alleen. De scanstatus en het scanlogboek staan naast die database
(`index.db.scan.json` en `index.db.scan.log`).

De index staat bewust **buiten de programmamap**. Sluit je de browser of de
app, dan blijft alles staan. Installeer je een nieuwe versie met het
`.run`-bestand (ook met `--force`), dan wordt alleen de programmamap vervangen;
de index, je favorieten en je instellingen blijven onaangeroerd. Hetzelfde geldt
voor `--uninstall`.

### Back-up en onderhoud

In **Instellingen → Onderhoud** staan drie knoppen:

| Knop | Wat het doet |
| --- | --- |
| **Index verkleinen** | Bouwt de index opnieuw op (`VACUUM`) en wint de ruimte terug van verwijderde rijen. Duurt op een grote index een seconde of wat en loopt door als je het venster sluit. |
| **Back-up maken** | Downloadt een JSON-bestand met al je beoordelingen, favorieten, gekoppelde renders en labels. |
| **Nu een kopie** (Index-back-ups) | Kopieert de index met de SQLite-back-up-API naar `backups/` naast de index, zonder de app te stoppen; de vorige kopie gaat daarna weg (zie hieronder). |
| **Terugzetten…** | Leest zo'n bestand terug en voegt het samen met de huidige index. |

Aan het eind van een scan verversen ook de **statistieken van de index**
(`ANALYZE`). Dat duurt ongeveer een seconde en zorgt ervoor dat de lijst, de
mappenlijst en de categorie- en pluginfilters daarna de juiste plannen kiezen;
zonder die statistieken kan een telling over alle projecten enkele malen
langzamer zijn.

Een back-up hangt aan het **pad** van elk project, niet aan het rijnummer in de
database. Na een nieuwe scan, een herinstallatie of een verplaatste index komt
alles dus weer op de juiste plek. Projecten die niet meer in de index staan
worden overgeslagen en netjes geteld.

Daarnaast maakt DAWScanner **automatisch een kopie van de index zelf**: bij het
starten, en daarna zodra de nieuwste kopie ouder is dan **een week**. Die
kopieën staan in `backups/` naast `index.db`; **er blijft er één staan**: zodra
de nieuwe kopie geschreven is, verdwijnt de vorige, zodat oude kopieën van een
halve gigabyte geen ruimte blijven innemen. Kopieën die een oudere versie nog
bewaarde worden bij het starten meteen opgeruimd, zonder op de volgende kopie
te wachten. Eerst wordt nagegaan of de nieuwe kopie echt te openen is
(`PRAGMA quick_check`); is dat niet zo, dan wordt die weggegooid en blijft de
vorige staan — met één kopie bewaard is een kapotte nieuwe net zo erg als geen
kopie. De kopie is één bestand: de WAL-instelling van de index wordt er niet in
overgenomen, zodat je hem zo kunt kopiëren of verplaatsen zonder een `-wal` en
`-shm` ernaast. De kopieën worden met de SQLite-back-up-API
gemaakt, dus ook terwijl
de app open is en zonder dat een halve schrijfactie in de kopie belandt. In
**Instellingen → Index-back-ups** zie je welke kopieën er zijn, met hun grootte,
en maak je er met **Nu een kopie** meteen een. Dit is de enige plek waar je
labels, favorieten en beoordelingen staan: een beschadigd `index.db` is zonder
zo'n kopie niet terug te halen. Wil je de kopie op een andere schijf, dan
verplaats je de map of wijs je met `--db` een index op die schijf aan.

De samples staan sinds deze versie genormaliseerd in de index: elke samplenaam
en elk opgelost pad staat er één keer in, met korte verwijzingen per project.
Op een index met 900.000 sampleverwijzingen scheelt dat ruim 400 MB. Een oudere
index wordt bij de eerste start automatisch omgezet; dat duurt op zo'n bestand
ongeveer twintig seconden en gebeurt in één transactie, dus een afgebroken
migratie laat de oude index intact.

Wil je liever zelf een kopie van het hele bestand maken:

```bash
cp ~/.local/share/dawscanner/index.db ~/flp-index-backup.db
```

### Eerste keer

De allereerste start opent het welkomstscherm: een donker overzicht van wat
DAWScanner doet, met **Mijn mappen instellen** en **Eerst rondkijken**. Het
scherm komt daarna niet meer vanzelf; via **Instellingen → Weergave →
Welkomstscherm** open je het opnieuw. Kies je **Mijn mappen instellen**, dan
opent de setup en vraagt de verkenner meteen om toegang tot de schijf of share.
Zonder projectmap blijft de bibliotheek leeg; de setup blijft dus nodig. Die
vraag komt daarna niet terug: DAWScanner bewaart dat de installatie is ingesteld.

1. Kies je projectmap met **Verkenner…**; je kunt het pad ook intypen,
   bijvoorbeeld `/mnt/laptop2/FL Projects`.
2. DAWScanner controleert of de map leesbaar is. Pas daarna gaat **Opslaan en
   scannen** verder; bij een grote share kan de eerste scan even duren, daarna
   is hij incrementeel.
3. Later voeg je in **Instellingen** optioneel extra samplebibliotheken en
   padvertalingen toe, zoals `D:\Samples = /mnt/laptop2/Samples`.

Op macOS gebruikt **Verkenner…** de Verkenner-dialoog via `osascript` (aanwezig
op elke Mac, geen installatie nodig); op Linux is `zenity` of `kdialog` nodig.
Vindt DAWScanner geen enkele systeemkiezer, dan opent automatisch **Bladeren…** in
de app.

### Toegang

Bovenaan de instellingen staat **Access**: wat de app van je computer nodig
heeft, en of hij er ook bij kan. Per map staat de stand erbij — leesbaar, geen
toegang, niet gevonden, alleen-lezen voor de exportmap — en met **Ask again…**
start je dezelfde vraag als bij de eerste start: de verkenner opent in die map
en macOS vraagt om toegang als dat nog niet gebeurd is.

De stand wordt gemeten, niet onthouden. DAWScanner opent de map en leest het eerste
mapitem, precies wat de scanner doet; voor de exportmap schrijft hij een leeg
bestand van nul bytes dat meteen weer weg is. Zo zie je meteen of een share
geweigerd is in plaats van pas na een scan zonder treffers.

Eén ding kan de app niet meten: of macOS de vraag al dan niet gesteld heeft.
Zeg je één keer **Nee**, dan komt dat venster niet terug — dat is een keuze van
het systeem, niet van de app. Daarom staat eronder wat je dan doet: **Open
System Settings** brengt je naar *Privacy en beveiliging → Bestanden en mappen*,
waar je DAWScanner alsnog aanzet; voor een schijf waar macOS nooit naar vroeg is
**Volledige schijftoegang** de route. Op Windows en Linux staat er een uitleg in
plaats van een knop.

### Scannen op de achtergrond

De scan start een los proces met een eigen sessie. Sluit je de browser (of
stop je de server), dan loopt hij gewoon door. De voortgang staat naast de
database in `<index.db>.scan.json`, fouten in `<index.db>.scan.log`. Start je
de app later opnieuw, dan pakt de UI een nog lopende scan automatisch op en zie
je de treffers terwijl hij nog bezig is. Eén index heeft tegelijk één scan; wordt
het scanproces zelf afgebroken (bijvoorbeeld door het systeem af te sluiten),
dan meldt de app **onderbroken** en kun je opnieuw starten. Kies je zelf
**Afbreken**, dan meldt de app **gestopt** en blijft de index bruikbaar.

Op een gedeelde Mac-schijf slaat DAWScanner de systeemmappen over: `~/Library`,
`/Library`, `/System`, `/Applications` en de andere vaste mappen van een
opstartschijf. Daar staan geen projecten in, en macOS geeft er via SMB vaak
`Operation not permitted` op. Een projectmap die zelf `Library` heet blijft
gewoon gescand; alleen de systeemmap in een gebruikersmap wordt overgeslagen.
Ook app-bundels (`.app`, `.framework`, `.plugin`), `node_modules` en verborgen
mappen worden niet ingelopen.

Is een share niet gemount, dan meldt de scan dat bovenaan en blijft de
bestaande index staan. In de scanbalk verschijnt dan **Opnieuw verbinden**:
DAWScanner koppelt een gvfs-share (SMB of SFTP) opnieuw via `gio mount` en start
daarna meteen de scan. Een gewone schijf die niet gemount is kan de app zonder
beheerdersrechten niet koppelen; die koppel je in je bestandsbeheer en daarna
klik je opnieuw op **Scan**.

Leesfouten worden per reden samengevat, met het aantal en één voorbeeldpad
(bijvoorbeeld `1032× Invalid argument (bijv. …)`). Een half bereikbare share
levert anders duizenden regels op die de balk vullen en bij elke verversing
meegestuurd worden. De volledige tekst van elke regel staat in de tooltip.

De totalen bovenin (projecten, favorieten, missende samples) worden een paar
seconden hergebruikt zolang er niets verandert. Een stem of favoriet via de
app, een nieuwe scan of een gewijzigde instelling telt meteen opnieuw.

### SMB-share mounten op Linux

```bash
sudo mkdir -p /mnt/laptop2
sudo mount -t cifs //192.168.1.42/FL /mnt/laptop2 \
  -o username=jij,uid=$(id -u),gid=$(id -g),iocharset=utf8
```

Zet dezelfde regel eventueel in `/etc/fstab` (met `nofail`) zodat de share na
een reboot beschikbaar is. De app zelf heeft geen root-rechten nodig.

Heb je de share al in je bestandsbeheer geopend (Files/Nautilus → **Andere
locaties** → **Netwerk**)? Dan mount gvfs hem onder
`/run/user/<uid>/gvfs/…` zonder sudo. De app herkent die mounts automatisch en
zet ze bovenaan de mappenkiezer; je hoeft dan niets in `/etc/fstab` te zetten.
Deze gvfs-mounts zijn wel per sessie: na opnieuw inloggen open je de share een
keer in je bestandsbeheer.

## Mappen wrappen tot een installatiebestand

`mkbundle.py` maakt van één map één uitvoerbaar bestand (`.run`) dat zichzelf
installeert. Op Linux is dat het equivalent van een `.exe`: je bewaart of
kopieert alleen dat ene bestand, zonder losse mappen of dependencies.

```bash
./mkbundle.py "/mnt/laptop2/FL Projects"          # pad naar de map
./mkbundle.py . --name "DAWScanner" --version 0.1.0 --gui-app
```

Zonder pad opent een zenity-mappenkiezer (als zenity geïnstalleerd is); met een
pad werkt het als gewoon commando. Opties:

| Optie | Betekenis |
| --- | --- |
| `--name`, `--version` | naam en versie in het pakket en de bestandsnaam |
| `--entry PAD` | startscript binnen de map (`none` = alleen bestanden) |
| `--icon logo.png` | pictogram voor het menu-item |
| `--out PAD` | doelbestand of bestaande doelmap |
| `--slug` | naam van het commando en het menu-item |
| `--category` | menu-categorie (standaard `Utility`) |
| `--gui-app` | menu-item zonder terminalvenster |
| `--no-desktop` | geen menu-item toevoegen |
| `--force` | bestaand `.run` overschrijven |

Zonder `--entry` kiest het script automatisch `run.sh`, `start.sh`, `launch.sh`,
`start`, `run`, anders een `*.AppImage` of een uitvoerbaar bestand in de map.
`--entry none` maakt een pakket met alleen bestanden.

Het gemaakte bestand gebruik je zo:

```bash
./mijn-app-1.0.0.run                     # installeren in ~/.local
./mijn-app-1.0.0.run --prefix /opt/app   # andere map (eventueel met sudo)
./mijn-app-1.0.0.run --info              # naam, versie en locatie
./mijn-app-1.0.0.run --uninstall         # alles weer verwijderen
```

Het pakt uit naar `<prefix>/share/<slug>`, zet een startscript in
`<prefix>/bin/<slug>` en een menu-item in `~/.local/share/applications`. Bij
installatie wordt de sha256 van de inhoud gecontroleerd; een beschadigd bestand
wordt geweigerd. Op de doelcomputer zijn alleen `bash`, `tar`, `gzip` en
`sha256sum` nodig — Python is daar niet nodig. Tijdens het installeren staat
tijdelijk een kopie van de payload in `$TMPDIR`. Er wordt niets geüpload: het
`.run`-bestand is alles.

Standaard worden `.git`, `dist/`, `__pycache__`, `*.pyc`, `*.pyo`, `.DS_Store`
en `Thumbs.db` overgeslagen. Bouw je in een submap van de bronmap, dan wordt
die doelmap overgeslagen. Persoonlijke app-status gaat nooit mee: `index.db`,
`*.db-wal`, `*.db-shm`, `*.scan.json`, `*.scan.log`, `*.sqlite` en `.env`
worden uit het pakket geweerd. Een `.env.example` mag wel mee. Je
projectmappen, favorieten en beoordelingen staan dus niet in de installer;
DAWScanner gebruikt na installatie de index in `~/.local/share/dawscanner/`.

Let op: het pakket installeert in `<prefix>/share/<slug>`. Kies een slug die
niet botst met de map waarin je app zelf data bewaart — de scanner bewaart zijn
index in `~/.local/share/dawscanner/`, dus de meegeleverde bundel gebruikt de
slug `dawscanner-app` en laat die index met rust.

## Een .dmg voor macOS en een .exe voor Windows

Op Linux is het `.run`-bestand hierboven de verpakking. Voor macOS en Windows
bouwt `mkapp.py` een gewone app die zonder Python te installeren werkt:

```bash
python3.12 mkapp.py                     # voor het systeem waarop je dit draait
python3.12 mkapp.py --target windows    # op Windows: één .exe
python3.12 mkapp.py --version 1.2       # versienummer in de .app
```

Wat er in `dist/` komt:

| Platform | Resultaat |
| --- | --- |
| macOS | `DAWScanner.app` en `DAWScanner-macOS-universal.dmg` |
| Windows | `DAWScanner-32bit.exe` of `DAWScanner-64bit.exe` |

**Eén dmg voor elke Mac.** Een M2 en een M4 zijn beide Apple Silicon (arm64),
dus dezelfde app werkt op allebei. Is de Python waarmee je bouwt voor beide
architecturen gebouwd — zoals de installatie van python.org — dan wordt het
zelfs één `universal`-app met Intel én Apple Silicon erin (te zien met
`lipo -archs`). Bouw je met een Python van één architectuur (bijvoorbeeld via
Homebrew), dan werkt de app alleen op die soort Mac; de bestandsnaam zegt dan
`arm64` of `x86_64`.

**De app opent zijn eigen venster.** In een pakket komt de pagina in een
WKWebView te staan — het webdeel dat macOS zelf aan boord heeft — met een eigen
Dock-icoon en titelbalk, zonder adresbalk of tabbladen. Sluit je dat venster,
dan stopt de app, in plaats van als achtergrondproces te blijven draaien.
Wil je hem juist in de browser, dan start je met `--open`; uit de map blijft de
browser de gewone weg en open je een venster met `--window`.

Op Windows is dat venster er ook: daar levert **WebView2** — de engine van Edge,
die op elke Windows 10 en 11 met updates staat — het webdeel, via pywebview en
pythonnet. Ontbreekt WebView2 op die pc, dan **vraagt de app of hij het mag
installeren** en doet dat zelf: de kleine bootstrapper van Microsoft wordt
opgehaald, stil gedraaid en daarna opnieuw gecontroleerd, waarna het venster
alsnog opent. Vooraf wordt het gevraagd, want software installeren hoort een
keuze te zijn; de installer van Microsoft vraagt zelf om beheerdersrechten, dus
de app hoeft die niet te hebben. De SHA-256 van wat er is uitgevoerd komt in het
log.

Op **Linux** is dat venster er ook, zonder pywebview: de app gebruikt Gtk 3 en
WebKitGTK via PyGObject, die Ubuntu 24.04 en Linux Mint zelf leveren
(`python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-webkit2-4.1`). Die staan in
`Recommends` en niet in `Depends`, dus zonder die pakketten start de app gewoon
en opent hij de pagina in de browser, met de reden in het log. Vanuit het menu
komt de pagina in een venster van 1280×860 (minimaal 900×600) met het
DAWScanner-icoon en een eigen WebKit-opslagmap, zodat thema en instellingen blijven
staan. Draait de service al op 127.0.0.1:8765, dan toont het venster dat adres
in plaats van een tweede server te beginnen; het venster opent dus altijd in je
eigen sessie en nooit vanuit de service.

**Komt dat venster niet op gang, dan gaat de pagina naar de browser.** Op macOS
en Windows hoort daar een rapport bij: wat je hebt geïnstalleerd is een app, en
een tab is iets anders dan wat je verwachtte, dus de reden staat in het
logbestand en komt als melding op het scherm — het platform, de versies van
Python en pywebview, welke engine er gekozen werd, welke WebView2 en welk .NET
er staan, en de volledige fout met zijn spoor. Dat is genoeg om te zien wat er
ontbreekt — meestal de WebView2-runtime — zonder te raden of na te vragen. Op
Linux zegt de melding welk pakket er mist (`python3-gi`,
`gir1.2-webkit2-4.1`), of dat er geen scherm is; ontbreekt de GTK-stack, dan
werkt de rest van de app gewoon en opent de pagina in de browser. Vanuit de map
blijft het bij één regel in de terminal.

De schijfkopie bevat de app plus een verwijzing naar **Programma's**, dus
installeren is slepen. De app is niet ondertekend met een
Apple-ontwikkelaarscertificaat: op de Mac waarop je hem bouwt start hij gewoon,
maar komt hij via internet of AirDrop ergens anders binnen, dan houdt Gatekeeper
hem tegen. Rechtsklik op de app en kies **Open**, of haal het label weg:

```bash
xattr -dr com.apple.quarantine "/Applications/DAWScanner.app"
```

**De .exe bouwen.** Het gewone adres is een Windows-pc: PyInstaller neemt de
Python van dat systeem mee en bouwt niet over platforms heen. Draai het script
daar met 64-bits Python voor `DAWScanner-64bit.exe`, of met 32-bits Python voor
`DAWScanner-32bit.exe`; de bits van de gebruikte Python komen in de
bestandsnaam. De app zelf werkt op Python 3.10 en hoger.

Vanaf een Mac kan het ook, met Wine. Zo is de 64-bits versie in deze repo
gebouwd: een eigen Wine-omgeving met een 64-bits Windows-Python erin (de
*embeddable* zip van python.org, met `Lib` en `Lib\site-packages` toegevoegd aan
`python312._pth`), daarin `pyinstaller` en `pywebview` geïnstalleerd via
`get-pip.py`, en dan:

```bash
export WINEPREFIX="$HOME/.wine-dawscanner-build"
wine 'C:\PyEmb\python.exe' mkapp.py --target windows --version 1.4.0
```

Dat werkt omdat PyInstaller de Windows-bootloader en de Windows-wheels van PyPI
meeneemt en zelf niets hoeft te compileren. De 32-bits versie lukt zo niet: het
installatieprogramma van Python voor 32-bits is zelf een 32-bits programma, en
Wine op Apple Silicon draait alleen 64-bits Windows-programma's. Bouw die dus op
een echte Windows-pc.

Een pakket opent zijn eigen venster als je erop dubbelklikt; de browser komt er
alleen aan te pas als je `--open` meegeeft, en `--no-open` houdt hem juist
tegen. Twee keer starten zet geen tweede server naast de eerste: draait er al
een exemplaar voor dezelfde index, dan gaat het nieuwe venster daarnaartoe.
Draait er een exemplaar met een *andere* index op die poort, dan schuift het
nieuwe door naar het volgende poortnummer en zegt het welke.

Verder is er niets nieuws om te onthouden: het pakket bewaart zijn index op
dezelfde plek als de versie uit de map, en het scanproces is hetzelfde bestand
dat zichzelf opnieuw start (met `--worker`, zie `scan_manager.worker_command`).
Het bouwen zet PyInstaller zo nodig in `packaging/.venv`, zodat je eigen Python
schoon blijft. Het pictogram staat in `packaging/` en teken je opnieuw met
`python3.12 packaging/make_icon.py` (vraagt Pillow; de `.icns` lukt alleen op
macOS).

### De .exe op een andere pc

Eén bestand, geen installatieprogramma en geen beheerdersrechten:

1. Kopieer `DAWScanner-64bit.exe` naar die pc (USB-stick, netwerk, mail).
2. Dubbelklik. Windows SmartScreen zegt de eerste keer dat het scherm heeft
   tegengehouden: kies **Meer informatie → Toch uitvoeren**. De app is niet met
   een code-signing-certificaat ondertekend, dus die vraag komt bij elke nieuwe
   versie terug.
3. De app opent zijn eigen venster en vraagt de eerste keer waar je projecten
   staan.

Ontbreekt **WebView2** (op een uitgeklede of heel oude Windows-installatie), dan
vraagt de app eerst of hij het zelf mag installeren; zeg je ja, dan regelt hij
dat en start hij daarna door. Zeg je nee, of lukt het niet (bijvoorbeeld zonder
internet), dan komt er geen venster en staat in `DAWScanner.log` precies wat er
misging, met de reden van de mislukte installatie erbij. Zegt het rapport iets
anders, stuur dan het hele blok door — daar staat alles in wat nodig is om het
op te lossen.

De index, de instellingen en het logboek staan in `%LOCALAPPDATA%\dawscanner\`
(`index.db`, `index.db.scan.json`, `DAWScanner.log`). De app zelf staat nergens
anders: je kunt het bestand verplaatsen of weggooien zonder die map aan te
raken, en een nieuwe versie eroverheen zetten laat je index staan. Start hij
niet op, kijk dan in `DAWScanner.log` — een venster-app heeft geen console,
dus daar staat wat er misging.

Twee dingen die alleen Windows raken: een mappenkiezer van het bureaublad is er
niet (macOS gebruikt `osascript`, Linux `zenity`/`kdialog`), dus daar typ je een
pad of gebruik je de mappenbrowser in de app zelf; en het stoppen van een scan
is daar een harde stop in plaats van het nette verzoek dat macOS en Linux
krijgen.

## Hoe het werkt

- `flp_parse.py` leest de `FLhd`/`FLdt`-chunks en de eventstream (LEB128-lengtes).
  Tempo komt uit event 156 (BPM × 1000), met fallback naar de oude events 66/93.
  Titel, notities, auteur, genre, samplepaden en plugin/generator-namen komen uit
  de tekst-events; VST-namen worden uit DLL-paden gehaald. Vanaf FL 21 bevatten
  playlist-records ook het trim-start- en eindpunt van een audio-clip in
  milliseconden; die worden als startpunt aan de speler doorgegeven. Voor de speler leest
  `parse_flp_song()` ook kanalen (sample, root note, fine tune, volume, pan),
  patronen met 24-byte nootrecords en het playlist-arrangement. FL 21–24 bewaart
  die noten onder een ander event dan FL 20 en FL 25; beide worden gelezen, en
  de FL 25-afwijking (event 172 met 3 bytes, 80-byte playlist-records) wordt
  herkend aan de versie.
- `player.py` zet die structuur om in een afspeelbaar arrangement: het koppelt
  kanalen aan de al gevonden samples, rekent ticks om naar seconden en levert de
  noten als compacte lijsten aan de browser. De server streamt elk sample met
  Range-support; de browser mixt met Web Audio en schedule't met een kleine
  lookahead.
- `indexer.py` beheert het SQLite-schema, de scan en de queries. Duplicaten
  worden alleen gehasht als twee bestanden dezelfde grootte hebben. Samples
  worden per project opgeslagen met status `ok`, `missing` of `factory`.
  Dezelfde module meet per map de bestandsgroottes (tabel `folders`), houdt de
  mp3-/wav-index met speelduur bij (tabel `audio_files`, via
  `audio_meta.py`), kent
  locaties toe (tabel `labels`, met overerving naar alle kopieën van dezelfde
  inhoud), telt openingen en de laatste beoordeling per project voor de
  herbeoordeling, en groepeert projectmappen voor de mappenpagina.
- `server.py` is een kleine `ThreadingHTTPServer` met een JSON-API, statische
  bestanden en audio met Range-support. De scanner draait in een eigen proces;
  de UI pollt de voortgang. `/api/projects` dedupliceert op verzoek
  (`dedupe=1`) op inhoud; `/api/duplicates` levert de groepen voor de
  duplicatenpagina; `/api/folders` de mappen op grootte, `/api/albums` de
  albums per projectmap (met `folder=<pad>` op `/api/projects` voor de tracks
  van één album), `/api/audio-files` de audio op lengte (`min_duration` in
  seconden), `/api/labels` de locaties en hun tellingen, en `/api/random`
  één willekeurig afspeelbaar project voor de relaxmodus (met `exclude` een
  kommalijst van recente project-id's). `POST /api/projects/<id>/open` telt een opening
  en zegt of de registratievraag opnieuw moet verschijnen;
  `POST /api/projects/label` en `/api/projects/favorite` doen hetzelfde voor
  een selectie. `POST /api/projects/<id>/launch` opent het project in FL Studio
  of toont het in de bestandsbeheerder, alleen vanaf dezelfde machine.
  `POST /api/projects/<id>/render` koppelt een render (of haalt hem weg met
  `path: null`); `POST /api/audio/scan` start de audioscan, `POST
  /api/scan/stop` breekt de lopende scan af (409 als er niets loopt) en
  `GET /api/audio-files` levert de lijst met lengtefilter.
- `web/` is één pagina zonder buildstap (HTML/CSS/JS).

## Tests

```bash
python3 -m unittest discover -s tests
# includeer echte .flp-bestanden voor een extra parsercheck:
FLP_TEST_DIR=/pad/naar/flp-bestanden python3 -m unittest discover -s tests
```

De tests bouwen synthetische FLP-bestanden, doorlopen een scan met duplicaten,
previews en missende samples, en testen de HTTP-API inclusief Range-verzoeken.
`tests/test_mkbundle.py` bouwt een bundel, installeert hem in een tijdelijke
prefix, start het startscript, controleert het menu-item en verwijdert alles
weer — inclusief de controle op een beschadigde payload.

`tests/test_packaging.py` gaat over het verpakken: waar de app zijn bestanden
vindt in een pakket, welke poort hij kiest en of een tweede start het draaiende
exemplaar hergebruikt, hoe het scanproces in een pakket wordt gestart (en dat
`server.py --worker` echt scant) en hoe de .exe eruit hoort te zien. De Mac- en
Windows-tests van `mkapp.py` draaien zonder PyInstaller.

## Beperkingen

- Het FLP-formaat is reverse engineered, niet officieel gedocumenteerd. Onbekende
  of nieuwe events worden genegeerd; metadata is "best effort". Een onleesbaar
  bestand blijft zichtbaar met een leesfout-badge.
- Pluginherkenning is gebaseerd op generator-/pluginnamen en DLL-paden. Niet
  elke plugin wordt gevonden; effectnamen die alleen als UI-label in het bestand
  staan kunnen ontbreken.
- Samplecontrole matcht op bestandsnaam (case-insensitive). Staat er ergens in
  je index een sample met dezelfde naam, dan geldt het sample als gevonden, ook
  als het project eigenlijk een ander bestand bedoelde.
- De projectspeler is een schets, geen mixdown: alleen sampler- en
  audio-clip-kanalen klinken. Synths, VST's, mixer-effects en automation blijven
  stil. De mixerstanden (fader, pan, keten) worden wel gelezen en getoond, maar
  de plugins zelf worden niet nagespeeld; FL 25-bestanden bewaren bovendien niet
  door welke insert een kanaal speelt, dus daar blijven de insert-faders buiten
  beschouwing. Samples die sommige packs als Ogg in een WAV-wrapper zetten, worden
  zonder die wrapper geserveerd zodat de browser ze kan afspelen. Ook worden noten niet ge-loopt en start een sprong in de tijdlijn noten
  die al bezig waren niet opnieuw halverwege.
- Noten lezen is "best effort". Getest tegen FL Studio 20.8 en 25.2-projecten;
  voor FL 21–24 wordt het alternatieve noten-event gelezen. Een project zonder
  noten maar met audio-clips speelt die clips; alleen een project zonder beide
  toont een melding in plaats van stilte.
- Geen audio-analyse (BPM/key uit audio), geen waveform-thumbnails en er wordt
  niets in de `.flp`-bestanden geschreven.
- De groottes op de mappenpagina zijn gemeten bytes, geen opnametijd. Een map
  wordt pas gemeten tijdens een scan of na **Groottes berekenen**; zonder die
  meting staat er 0 B en blijft de hint bovenaan staan. Een niet-bereikbare of
  half gelezen share laat de oude maten staan, net als de projectindex.
- De server heeft geen authenticatie. Laat hem op `127.0.0.1` staan en zet hem
  niet zonder meer open op het netwerk.
- De mappenkiezer en de bestandskiezer voor renders werken alleen vanaf dezelfde
  machine (loopback) en alleen met een grafische sessie: op macOS de
  Verkenner-dialoog, op Linux zenity of kdialog. Vanaf een andere computer of
  zonder grafische sessie op Linux moet je het pad intypen.
- De audioscan leest van elk mp3-/wav-bestand de kop. Op een grote share kan de
  eerste ronde daardoor lang duren; daarna worden ongewijzigde bestanden (zelfde
  grootte en mtime) overgeslagen. Een mp3 zonder Xing/VBRI-kop krijgt een
  schatting uit de bitrate van het eerste frame — bij VBR kan die enkele
  seconden afwijken. Van andere formaten (flac, aiff, m4a, ogg) meet de
  audiopagina de lengte niet.
- Een gekoppelde render is een pad, geen kopie. Verplaats of verwijder je dat
  bestand, dan zegt de app dat de render niet meer te vinden is; je kunt dan
  opnieuw koppelen.
- Modus X kijkt alleen naar audioclip-kanalen in `.flp`-bestanden; samples in
  samplers en VST's en Logic-projecten blijven buiten beschouwing, net als
  bestanden buiten de projectmap (een gedeelde samplebibliotheek wordt dus
  nooit opgeruimd). Na het verplaatsen meldt het project een ontbrekende
  sample tot je het bestand terugzet. De analyse draait in het serverproces en
  het resultaat staat alleen in het geheugen: na een herstart analyseer je
  opnieuw. De prullenbak zelf blijft op schijf staan.
- De zip wordt in één keer gemaakt terwijl het verzoek loopt: bij een project
  met vele gigabytes aan samples duurt dat even en blijft de knop op
  **Inpakken…** staan. Vóór het schrijven wordt gekeken of de zip in de
  exportmap past; is dat niet zo, dan gebeurt er niets. De samples gaan plat in
  de zip (zonder de mappenstructuur van je samplebibliotheek), zodat de
  ontvanger ze meteen ziet staan; twee keer dezelfde bestandsnaam krijgt de
  bovenliggende map erboven.
- WeTransfer heeft geen openbare API: de app opent alleen de website en zet de
  mail op je klembord. Het e-mailadres van de kaart belandt in de mailtekst,
  niet in WeTransfer zelf — dat vul je daar in. Het kopiëren naar het klembord
  werkt alleen als het browservenster de aandacht heeft; lukt dat niet, dan
  selecteert de app de mailtekst zodat je zelf ⌘/Ctrl+C kunt doen.
- Een contactkaart is een `.vcf`, geen synchronisatie: je telefoon voegt de
  kaarten toe als je het bestand opent of naar jezelf mailt. De app stuurt zelf
  geen e-mail.
- Direct delen via Tailscale werkt alleen zolang beide DAWScanners openstaan en
  Tailscale op beide computers aan staat. De ontvanger luistert op zijn
  Tailscale-adres (poort 8791, of het eerstvolgende vrije nummer); de code
  bevat dat adres en die poort. De sleutel in de code is een geheim: deel hem
  alleen met de persoon die je vertrouwt. Er gaat niets via een server van
  DAWScanner of een derde partij.

## Structuur

```
flp_parse.py     FLP-lezer (metadata en songstructuur)
audio_meta.py    speelduur van wav en mp3 uit de bestandskop
player.py        arrangement voor de projectspeler, sample-opzoeking
indexer.py       SQLite-index, scanner, queries, contactkaarten
delivery.py      zip van een project (project, render, samples) naar de exportmap
cleanup.py       modus X: ongebruikte audio vinden en de prullenbak beheren
resources.py     waar de app zijn eigen bestanden vindt (bronmap of pakket)
window.py        het venster van de app, en wat er nodig is om het te openen
webview2.py      de WebView2-runtime van Microsoft ophalen en installeren
server.py        HTTP-API en statische bestanden
web/index.html   UI-markup
web/style.css    opmaak; alle kleuren staan als variabelen in :root,
                 plus de oppervlaktestijlen glas, neon en mat
web/themes.js    thema's: paletten uit een tint, toepassen en bewaren,
                 en het gekozen oppervlak (vlak, glas, neon, mat)
web/app.js       UI-logica (incl. de Web Audio-speler)
tests/           unittests en FLP-builder
mkbundle.py      map -> zelfuitpakkend .run-installatiebestand (Linux)
mkapp.py         .app en .dmg (macOS) en .exe (Windows) bouwen
packaging/       app-pictogram (en de tekening ervan) en de bouwomgeving
run.sh           startscript
```
