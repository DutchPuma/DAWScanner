/* Uitleg in de app: de rondleiding bij de eerste start, de ⓘ-knoppen per
 * onderdeel en het overzicht van sneltoetsen (?).
 *
 * De teksten staan hier één keer en worden op alle drie de plekken gebruikt.
 * Ze zijn Engels; i18n.js vertaalt ze net als de rest van de app.
 * Gebruikt api() en toast() uit app.js.
 */
"use strict";

const GUIDE = {
  library: {
    title: "Library",
    text: "Everything Scanner found in your project folders. <b>All projects</b> is the full list, <b>Favorites</b> the ones you starred, <b>Folders</b> shows which folders take the most space, and <b>Albums</b> lets you listen to a folder track by track. <b>Lists &amp; filters</b> folds open collections, your own lists, categories, plugins and BPM.",
  },
  list: {
    title: "Your projects",
    text: "One row is one project. Click a row to open its details. <b>FL ▸</b> or <b>Logic ▸</b> plays the project itself — its arrangement, track by track — without FL Studio or Logic. <b>▶</b> plays the render, the audio file next to the project. <b>↗</b> opens the project in FL Studio or Logic.",
  },
  search: {
    title: "Search",
    text: "Type a name, or filter with words like <code>bpm:&gt;120</code>, <code>cat:Techno</code>, <code>plugin:Serum</code>, <code>label:Good</code> or <code>missing:yes</code>. Press <b>/</b> to jump here from anywhere.",
  },
  labels: {
    title: "Labels",
    text: "Give every project a label — Done, Good, Potential, your own. Click a label here to see only those projects; <b>✎ Labels</b> changes names and colours.",
  },
  listen: {
    title: "Listen & judge",
    text: "<b>Review</b> goes through the list one project at a time: listen, press <b>1–9</b> for a label, <b>→</b> to skip. <b>Shuffle</b> plays your archive in random order, for rediscovering old ideas.",
  },
  local: {
    title: "Your files stay yours",
    text: "Scanner only <b>reads</b> your projects and audio, and keeps what it learns in one index file on this computer. No account, no cloud, no telemetry: nothing is uploaded. Sharing happens only when you say so — a zip you hand over yourself, or a line straight to the other Scanner over Tailscale. Nothing is moved or copied unless you ask for it.",
  },
  scan: {
    title: "Scan",
    text: "Scanner looks through your folders again and picks up new and changed projects. The first scan of a big share takes a while; it runs in its own process, so you can keep working and it even continues when you close this window. A share that is not mounted is reported at the top with <b>Reconnect</b>. Scanning also starts by itself after you change folders in Settings.",
  },
  shared: {
    title: "Shared projects",
    text: "Two directions in one place. <b>Received</b>: projects other producers sent you as a Scanner zip — unpacked into your inbox folder, with who sent it and their note. <b>Sent</b>: the zips you made in your export folder, ready to drag into WeTransfer. Open a zip you got with <b>⇣ Open a received zip…</b>: it is unpacked, indexed, and its samples are linked. A project from another computer points at folders you do not have, so add one line per difference under Settings → <b>Folders</b> — something like <code>D:\Samples = /mnt/laptop2/Samples</code>. Whatever is still missing turns up under <b>Missing samples</b>, where you can point at the folder that does have it.",
  },
  together: {
    title: "Sharing without a cloud",
    text: "Under <b>Direct via Tailscale</b> your own computer is the server. Your code is <code>address:port:key</code>; send it through a message you already have, and whoever has it can send you a project. Paste someone else's code once and click <b>Save contact</b> — from then on they sit in your contact book and connecting is one click. What arrives is unpacked in your inbox folder and in the index straight away. <b>Share live</b> in a project lets them listen while you are both open, without a zip, and it stops the moment you close Scanner. Both computers need Tailscale on; nothing passes through anyone's server.",
  },
  favorites: {
    title: "Favorites",
    text: "Everything you starred, in the same list. Press the star on a row, or <b>F</b> while a project plays, to put something here — it is your shortlist of tracks worth finishing.",
  },
  folders: {
    title: "Folders",
    text: "Your project folders, biggest first. <b>Measure sizes</b> reads every file again, and the sort menu switches to audio size, number of projects, recency or name — useful when you want to know what eats your disk.",
  },
  albums: {
    title: "Albums",
    text: "Album mode treats every project folder as an album. <b>Review</b> opens its tracks in name order and you keep judging after each one; autosaves do not count and identical copies count once. Search and sort work on top of that.",
  },
  insights: {
    title: "Insights",
    text: "Numbers about the whole library: how your projects spread over BPM and months, which labels and tags you use, and which samples are missing. <b>Refresh</b> recalculates after a scan.",
  },
  relaxPage: {
    title: "Shuffle",
    text: "Shuffle plays one random project at a time — only the ones with sound, so FLPs with samples or projects with a render. <b>Space</b> plays, <b>→</b> skips, <b>F</b> stars, <b>Esc</b> stops. The equalizer is saved per project.",
  },
  synced: {
    title: "Synced",
    text: "The projects you picked from another Scanner's library. Nothing is copied: only the details came over, and they stay in this separate list until you remove them.",
  },
  missing: {
    title: "Missing samples",
    text: "Projects whose samples Scanner cannot find, with the names it looked for. Point at the folder that does have them under Settings → <b>Folders</b>, or fix them one by one; <b>Fix samples…</b> does it for the whole list at once.",
  },
  duplicates: {
    title: "Duplicate files",
    text: "The same file in more than one place, grouped so you can see which copy to keep. Scanner only shows them — deleting stays your call.",
  },
  unused: {
    title: "Unused audio",
    text: "Audio clips that sit in no arrangement at all. <b>Analyze</b> reads your <code>.flp</code> files; what it finds goes to a temporary trash folder first, so you can listen and put it back.",
  },
  audio: {
    title: "Audio by length",
    text: "Every mp3 and wav Scanner found, longest first. <b>Scan audio</b> reads the lengths in the background; the slider hides short files, so finished tracks and bounces stand out.",
  },
  sounds: {
    title: "Sound search",
    text: "Find sounds by name across your sample folders. <b>Find new folders</b> looks for folders whose name starts with <code>?</code> — your own labels for the sample collections you use.",
  },
  selection: {
    title: "Picking tracks",
    text: "A release starts with a selection. Tick the box in front of each track you want to put out — hold <b>Shift</b> to tick a whole range in one go, or use the box in the table header for everything on this page. The bar above the list then shows what is selected, and <b>Release…</b> there opens the planner; <b>+ Plan a release</b> on the agenda uses that same selection.",
  },
  releases: {
    title: "Release agenda",
    text: "The month calendar is the whole plan at a glance: every release sits on its release date with an <b>↑</b> chip and on its upload deadline with an <b>⏰</b> chip; click a chip to edit that release. <b>‹</b> and <b>›</b> move a month, <b>Today</b> comes back, and the line above the calendar says what is due first — even when that is in another month.",
  },
  distribution: {
    title: "Distribution",
    text: "Pick the tracks, then the distributor and the release date — <b>DistroKid</b>, <b>TuneCore</b>, <b>Amuse</b>, <b>Ditto Music</b> or <b>Bandcamp</b>. Scanner counts back from that distributor's lead time to the upload deadline, shows its audio and cover rules and its upload page, and warns about tracks without a render. <b>Export and continue</b> writes the release folder with the catalogue, a BumaStemra sheet and your metadata, copies the renders if you tick that, and opens the upload page. The status <b>Planned</b>, <b>Uploaded</b> or <b>Released</b> on the release card keeps the agenda honest.",
  },
  send: {
    title: "A zip going out",
    text: "Two ways out. <b>Send with WeTransfer</b> asks for the address it should go to: Scanner opens WeTransfer in your browser, puts that address in <b>Email to</b> (and copies it to your clipboard if the browser refuses), and selects the zip in the Finder so you only have to drag it onto the page. <b>Tailscale share</b> skips the browser: the zip or album goes straight to the other Scanner, and <b>Share live</b> lets them listen without a zip at all.",
  },
  music: {
    title: "Music albums",
    text: "An album is your own tracklist, not a folder. Add bounces and demos with <b>+ Add music…</b>, put them in order, and play them with the bar under the page. <b>Make zip</b> puts one zip in your export folder. Music another producer sends you lands under <b>Shared with you</b>: listen there, then add one song or the whole pack to an album — that is how a collab EP comes together.",
  },
  cleanup: {
    title: "Clean up",
    text: "<b>Missing samples</b>: projects whose samples Scanner cannot find, with a way to link them. <b>Duplicate files</b>: the same file in more places. <b>Unused audio</b>: audio clips that are on no timeline. <b>Audio by length</b> and <b>Sound search</b> help you find bounces and sounds.",
  },
  settings: {
    title: "Settings",
    text: "One tab per group: <b>Folders</b>, <b>Scanning</b>, <b>Sharing</b>, <b>Plugins</b>, <b>Appearance</b> and <b>Backups</b>. Everything is in there — your project and sample folders, the export folder for zips, your name and email, the <b>language</b> (English or Nederlands), themes, and <b>Show the tour again</b>. Your labels, favourites and reviews live only in the index file, so look under <b>Backups</b>: a copy is made once a week next to it.",
  },
  email: {
    title: "Where it goes",
    text: "WeTransfer asks where the zip should go. Put the address you send to most under Settings → <b>Sharing</b> once: the WeTransfer window then fills it in for you. Do it now, or skip it and type it in whenever you send something.",
  },
  details: {
    title: "Project details",
    text: "<b>Overview</b>: label, facts and where the file is. <b>Play</b>: the timeline, the render and <b>Render audio</b>. <b>Samples</b>: what the project uses and what is missing. <b>Send &amp; share</b>: a zip for WeTransfer, or <b>Share live</b> so the other producer can listen without one — a render is optional, without one the samples go over the line.",
  },
};

const TOUR = [
  { center: true, title: "Welcome to Scanner",
    text: "Scanner finds every FL Studio and Logic project on your disks and puts them in one place: listen, judge, clean up, plan and send. This tour walks past every page and shows what each one is for. Skip ahead whenever you like; you can take it again from Settings." },
  { center: true, key: "local" },
  { target: '[data-help="library"]', key: "library" },
  { target: "#tableShell", key: "list" },
  { target: "#tableShell [data-select-all]", key: "selection" },
  { target: ".search-wrap", key: "search" },
  { target: "#labelbar", key: "labels", optional: true },
  { target: "#resultCount", key: "favorites", view: "favorites" },
  { target: "#folderSizesBtn", key: "folders", view: "folders" },
  { target: "#albumSearch", key: "albums", view: "albums" },
  { target: "#insightsBody", key: "insights", view: "insights" },
  { target: '[data-help="listen"]', key: "listen" },
  { target: "#relaxPage .dup-hero", key: "relaxPage", view: "relax" },
  { target: "#receiveBtn", key: "shared", view: "shared" },
  { center: true, key: "send", page: "shared" },
  { center: true, key: "together", page: "shared" },
  { target: "#musicNewBtn", key: "music", view: "music" },
  { target: "#releaseCalendar", key: "releases", view: "releases" },
  { target: "#releaseNew", key: "distribution", view: "releases" },
  { target: "#syncedSearch", key: "synced", view: "synced" },
  { target: "#tableShell", key: "missing", view: "missing" },
  { target: "#duplicatesPage .dup-hero", key: "duplicates", view: "duplicates" },
  { target: "#cleanupScanBtn", key: "unused", view: "cleanup" },
  { target: "#audioScanBtn", key: "audio", view: "audio" },
  { target: "#soundsScanBtn", key: "sounds", view: "sounds" },
  { target: "#scanBtn", key: "scan" },
  { target: "#settingsBtn", key: "settings" },
  { target: "#settingsBtn", key: "email", actions: [
    { label: "Set it now", primary: true,
      run: () => { endTour(true); openSettings("sharing", "sendEmailInput"); } },
    { label: "Skip for now", run: (index) => showTourStep(index + 1) },
  ] },
  { center: true, title: "That's it",
    text: "Every page has an <b>ⓘ</b> with this explanation, and <b>?</b> shows all keyboard shortcuts. You can take this tour again from Settings." },
];

/* De rondleiding gaat per pagina: elke pagina heeft zijn eigen stappen, een
   eigen korte rondleiding vanaf de ⓘ, en de kaart laat zien waar je staat. */
const PAGE_LABELS = {
  all: "All projects", favorites: "Favorites", folders: "Folders", albums: "Albums",
  insights: "Insights", relax: "Shuffle", shared: "Shared projects", music: "Music albums",
  releases: "Release agenda", synced: "Synced", missing: "Missing samples",
  duplicates: "Duplicate files", cleanup: "Clean up", audio: "Audio by length", sounds: "Sound search",
};

/* Per pagina één uitgebreide intro: die staat in de ⓘ van de pagina en opent
   de paginarondleiding van die pagina. */
const PAGE_INTROS = {
  "all": "Everything Scanner found, one row per project with name, BPM, plugins, label, samples, size and date. In the top bar: <b>Scan</b>, <b>Settings</b>, the search field with <b>✕</b> to clear it, and <b>Sort</b>. Above the list: <b>Fix samples…</b> when samples are missing, <b>Render…</b> (projects without audio, everything again, or your selection), <b>Review this list</b>, <b>Hide autosaves</b>, <b>Group by category</b>, <b>Collapse all</b> and <b>Columns</b>. Each row has a checkbox, a star, <b>▶</b> for the render, <b>FL ▸</b> or <b>Logic ▸</b> for the project itself and <b>↗</b> to open it. Tick rows and a bar appears with <b>★ Favorite</b>, <b>Render</b>, <b>Release…</b> and <b>✕</b>; the pager below the list moves between pages, and Review has its own card with <b>List</b> and <b>✕</b>.",
  "favorites": "Only the projects you starred, in the same table — so the same buttons: <b>Scan</b>, <b>Settings</b>, the search field with <b>✕</b>, <b>Sort</b>, <b>Fix samples…</b> when something is missing, <b>Render…</b>, <b>Review this list</b>, <b>Hide autosaves</b>, <b>Group by category</b>, <b>Collapse all</b>, <b>Columns</b>, the star and play buttons on each row, the selection bar with <b>★ Favorite</b>, <b>Render</b>, <b>Release…</b> and <b>✕</b>, and the pager. <b>Review</b> and <b>Shuffle</b> in the sidebar start from this list too.",
  "folders": "Every project folder as a card, biggest first, with the number of projects and how much audio it holds. Buttons: <b>Sort</b> (size, audio size, projects, recent, name), <b>Measure sizes</b> to read every file again, <b>← All projects</b> to go back, and the pager to move through the folders. Click a card to see only that folder's projects.",
  "albums": "Every project folder as an album, with how many tracks it has and how many are still unjudged. Buttons: <b>Sort</b> (recent, name, tracks, unjudged), <b>Search album…</b>, <b>← All projects</b>, <b>Review</b> on a card to judge its tracks in name order, and the pager below the list.",
  "insights": "The numbers behind the library: totals, how much has a render, how projects spread over BPM and months, which labels and tags you use and which samples are missing. Two buttons: <b>Refresh</b> to recalculate after a scan, and <b>← All projects</b> to go back.",
  "relax": "Shuffle plays one random project at a time — only ones with sound. Buttons: <b>Start shuffle</b> and <b>Next automatically</b> before it starts; while it plays <b>Next →</b>, <b>Stop</b>, <b>Open in FL Studio</b>, <b>Tailscale share</b>, <b>★ Favorite</b>, the <b>List</b> menu and <b>Continue automatically</b>; the equalizer has <b>Bands</b>, <b>Bass boost</b>, <b>Flat</b> and <b>Gain</b>; <b>← All projects</b> goes back. <b>Space</b> plays, <b>→</b> skips, <b>F</b> stars and <b>Esc</b> stops.",
  "shared": "Two directions. Buttons: <b>Export folder</b> and <b>⇣ Open a received zip…</b> at the top; <b>Browse their library</b>, <b>Add selected</b> and <b>Add all</b> for the other Scanner's projects; <b>Rows</b>, <b>Cards</b>, <b>Compact</b>, <b>Smaller cards</b> and <b>Collapse groups</b> to change the view; the filter chips <b>All</b>, <b>Only FL</b>, <b>Only Logic</b>, <b>New</b>, <b>With a note</b> and <b>Unopened</b>; and with a selection the bar with <b>Label</b>, <b>Apply</b>, <b>Reveal</b> and <b>Clear</b>. Received and Sent each list their own items.",
  "music": "An album is your own tracklist. Buttons: <b>⇧ Share a selection…</b>, <b>⇣ Open received…</b> and <b>+ New album</b>; the tabs <b>Your albums</b> and <b>Shared with you</b>; inside an album <b>▶ Play</b>, <b>Let them edit</b>, <b>Make zip</b>, <b>Edit</b>, <b>Delete</b>, <b>+ Add music…</b>, <b>From library</b>, <b>+ Cover…</b>, <b>Add note</b>, <b>+ Video…</b>, <b>Open whiteboard</b> and per track <b>↑</b>, <b>↓</b> and <b>✕</b>; the player bar has <b>⏮</b>, <b>▶</b>, <b>⏭</b>, the seek bar and <b>✕</b>.",
  "releases": "Everything you plan to put out. Buttons: <b>+ Plan a release</b> (it needs a selection from the list), <b>← All projects</b>, <b>‹</b> and <b>›</b> for the month, <b>Today</b>, the chips on the calendar, and on every release card the status menu (<b>Planned</b>, <b>Uploaded</b>, <b>Released</b>) and <b>Export</b>. In the dialog: <b>Export and continue</b> writes the release folder and opens the distributor's upload page, <b>Save</b> keeps the plan and <b>Cancel</b> closes it.",
  "synced": "Projects you picked from another Scanner's library. Buttons: <b>Search synced projects…</b>, <b>Browse their library…</b> to add more, <b>Remove all</b> to clear the list, and <b>← All projects</b>. Nothing on the other computer changes.",
  "missing": "The list, filtered to projects whose samples Scanner cannot find, grouped by file name. The usual list buttons are here too — <b>Scan</b>, search, <b>Sort</b>, <b>Render…</b>, <b>Review this list</b>, <b>Columns</b> and the pager. For the samples themselves: <b>Fix samples…</b> opens the dialog, <b>Choose folder…</b> (or <b>Change folder…</b>) links one name, and <b>Link a library…</b> fixes every missing name in one folder at once.",
  "duplicates": "The same file in more than one place, grouped by content. Buttons: <b>← All projects</b>, <b>Move copies to trash</b> per group (with a manifest so you can put them back), and the pager to walk through the groups.",
  "cleanup": "Audio that sits in no timeline. Buttons: <b>Analyze</b> to read your <code>.flp</code> files, <b>← All projects</b>, the search field, <b>At least</b> (size), <b>Sort</b>, <b>Group per project</b>, <b>Select all shown</b> (or <b>Clear selection</b>) and <b>Move to trash</b>; in the trash <b>Empty the trash</b>, and per file <b>▶</b>, <b>Restore</b>, <b>Delete</b> or per batch <b>Restore all</b> / <b>Delete all</b>.",
  "audio": "Every mp3 and wav, longest first. Buttons: <b>Scan audio</b> to read the lengths, <b>← All projects</b>, the <b>Minimum length</b> slider, <b>▶</b> on a row to play it, and the pager below the list.",
  "sounds": "Find sounds by name across your sample folders. Buttons: <b>Find new folders</b> to look for folders starting with <code>?</code>, <b>← All projects</b>, <b>▶</b> on a result to play it, and <b>Show all</b> under a name to see every match."
};

function pageInfoKey(view) {
  return `page${view.charAt(0).toUpperCase()}${view.slice(1)}`;
}

for (const [view, text] of Object.entries(PAGE_INTROS)) {
  GUIDE[pageInfoKey(view)] = { title: PAGE_LABELS[view], text };
}

const SIDE_PAGES = { library: "all", listen: "relax", shared: "shared", cleanup: "cleanup" };

const SHORTCUTS = [
  ["Everywhere", [["/", "Search"], ["?", "Keyboard shortcuts"], ["Esc", "Close the panel or player"]]],
  ["Review", [["1 – 9", "Give the label with that number"], ["→", "Skip to the next project"], ["Space", "Play / pause"], ["Enter", "Open the details"], ["Esc", "Stop reviewing"]]],
  ["Shuffle", [["→", "Next project"], ["Space", "Play / pause"], ["F", "Favorite"], ["Esc", "Stop"]]],
];

const guide = { step: 0, active: false, layer: null, switched: false, steps: null, page: null, frame: 0 };

function guideText(key) {
  const entry = GUIDE[key];
  return entry ? entry : { title: "", text: "" };
}

/* ------------------------------------------------------------ rondleiding */

function guideLayer() {
  if (guide.layer) return guide.layer;
  const layer = document.createElement("div");
  layer.className = "tour-layer";
  layer.hidden = true;
  layer.innerHTML = `
    <div class="tour-spot" id="tourSpot"></div>
    <div class="tour-card" id="tourCard" role="dialog" aria-modal="true" aria-labelledby="tourTitle">
      <div class="tour-page" id="tourPage" hidden></div>
      <div class="tour-step" id="tourStep"></div>
      <h2 id="tourTitle"></h2>
      <p id="tourText"></p>
      <div class="tour-step-actions" id="tourActions" hidden></div>
      <div class="tour-actions">
        <button type="button" class="btn btn-ghost btn-mini" id="tourSkip">Skip the tour</button>
        <span class="tour-spacer"></span>
        <button type="button" class="btn btn-ghost btn-mini" id="tourBack">Back</button>
        <button type="button" class="btn btn-primary btn-mini" id="tourNext">Next</button>
      </div>
    </div>`;
  document.body.appendChild(layer);
  layer.querySelector("#tourSkip").addEventListener("click", () => endTour(true));
  layer.querySelector("#tourBack").addEventListener("click", () => showTourStep(guide.step - 1));
  layer.querySelector("#tourNext").addEventListener("click", () => {
    if (guide.step >= guideSteps().length - 1) endTour(true);
    else showTourStep(guide.step + 1);
  });
  window.addEventListener("resize", () => {
    if (guide.active) showTourStep(guide.step);
  });
  // Scrolt de gebruiker zelf, dan gaat het spotlicht mee of wijkt het naar het midden.
  window.addEventListener("scroll", () => {
    if (!guide.active) return;
    if (guide.frame) cancelAnimationFrame(guide.frame);
    guide.frame = requestAnimationFrame(() => guidePlaceCard(guideStepAt(guide.step)));
  }, true);
  document.addEventListener("keydown", (event) => {
    if (!guide.active) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      endTour(true);
    } else if (event.key === "ArrowRight" || event.key === "Enter") {
      // Enter op een knop van deze stap hoort bij die knop, niet bij "Next".
      if (event.key === "Enter" && event.target.closest && event.target.closest(".tour-step-actions")) return;
      event.preventDefault();
      event.stopPropagation();
      layer.querySelector("#tourNext").click();
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      event.stopPropagation();
      if (guide.step > 0) showTourStep(guide.step - 1);
    }
  }, true);
  guide.layer = layer;
  return layer;
}

function tourTarget(step) {
  if (step.center) return null;
  const element = document.querySelector(step.target);
  if (!element) return null;
  const rect = element.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  return element;
}

/* Een stap kan een pagina openen en daar iets aanwijzen: de release-agenda
   laat zo de kalender zelf zien in plaats van alleen het punt in de zijbalk. */
function guideViewTarget(view) {
  return document.querySelector(`.side-item[data-view="${view}"]`);
}

/* De stappen die nu lopen: de hele tour, of alleen die van één pagina. */
function guideSteps() {
  return guide.steps || TOUR;
}

function guideStepAt(index) {
  return guideSteps()[index];
}

/* De stappen die bij één pagina horen, in de volgorde van de tour. */
function pageTourSteps(view) {
  return TOUR.map((step, index) => ({ step, index }))
    .filter(({ step }) => (step.page || step.view || "all") === view)
    .filter(({ step }) => !step.center || step.page)
    .map(({ index }) => index);
}

/* Het spotlicht om het doel en de kaart ernaast. Van een doel dat groter is
   dan het scherm licht het zichtbare deel op; staat het helemaal buiten beeld,
   dan gaat de kaart naar het midden in plaats van buiten beeld te wijzen. */
function guidePlaceCard(step) {
  const layer = guideLayer();
  const spot = layer.querySelector("#tourSpot");
  const card = layer.querySelector("#tourCard");
  const target = tourTarget(step);
  const rect = target ? target.getBoundingClientRect() : null;
  const seen = rect ? {
    left: Math.max(0, rect.left), top: Math.max(0, rect.top),
    right: Math.min(window.innerWidth, rect.right), bottom: Math.min(window.innerHeight, rect.bottom),
  } : null;
  if (!seen || seen.right - seen.left < 24 || seen.bottom - seen.top < 24) {
    // Intro's en doelen buiten beeld: kaart in het midden, geen spotlicht.
    layer.classList.add("centered");
    spot.hidden = true;
    spot.hidden = true;
    card.style.left = "";
    card.style.top = "";
    return;
  }
  layer.classList.remove("centered");
  const pad = 6;
  spot.hidden = false;
  Object.assign(spot.style, {
    left: `${seen.left - pad}px`, top: `${seen.top - pad}px`,
    width: `${seen.right - seen.left + pad * 2}px`, height: `${seen.bottom - seen.top + pad * 2}px`,
  });
  // De kaart naast het doel, aan de kant met de meeste ruimte, altijd binnen beeld.
  const width = Math.min(360, window.innerWidth - 32);
  card.style.width = `${width}px`;
  const cardHeight = card.offsetHeight || 200;
  let left;
  let top;
  if (seen.left > width + 40) {
    left = seen.left - width - 18;
    top = seen.top;
  } else if (window.innerWidth - seen.right > width + 40) {
    left = seen.right + 18;
    top = seen.top;
  } else {
    left = seen.left + (seen.right - seen.left) / 2 - width / 2;
    top = seen.bottom + 18 + cardHeight < window.innerHeight ? seen.bottom + 18 : seen.top - cardHeight - 18;
  }
  card.style.left = `${Math.max(16, Math.min(window.innerWidth - width - 16, left))}px`;
  card.style.top = `${Math.max(16, Math.min(window.innerHeight - cardHeight - 16, top))}px`;
}

function guidePosition(index, tries = 10) {
  if (!guide.active || guide.step !== index) return;
  const step = guideStepAt(index);
  if (!step) return;
  const target = tourTarget(step);
  if (!target) {
    if (!step.center && tries > 0) {
      setTimeout(() => guidePosition(index, tries - 1), 150);
      return;
    }
    guidePlaceCard(step);
    return;
  }
  // Meteen springen in plaats van vloeiend scrollen: dan klopt de meting direct.
  target.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
  guidePlaceCard(step);
  // Nog een keer na de volgende tekenbeurt en na afloop van de pagina-opbouw.
  requestAnimationFrame(() => guidePlaceCard(step));
  setTimeout(() => {
    if (guide.active && guide.step === index) guidePlaceCard(step);
  }, 260);
}

function showTourStep(index, settled) {
  const layer = guideLayer();
  const steps = guideSteps();
  // Stappen zonder zichtbaar doel (bijvoorbeeld nog geen labels) worden overgeslagen.
  let step = guideStepAt(index);
  while (step && !step.center && step.optional && !tourTarget(step)) {
    index += index >= guide.step ? 1 : -1;
    step = guideStepAt(index);
  }
  if (!step) {
    endTour(true);
    return;
  }
  guide.step = index;
  // De pagina die deze stap nodig heeft, wordt eerst geopend.
  const view = step.view || guide.page || "all";
  const nav = guideViewTarget(view);
  if (view === "all") guide.switched = false;
  else if (nav && !nav.classList.contains("active")) guide.switched = true;
  if (!settled && nav && !nav.classList.contains("active")) nav.click();
  const info = step.key ? guideText(step.key) : step;
  layer.querySelector("#tourTitle").textContent = info.title;
  layer.querySelector("#tourText").innerHTML = info.text;
  layer.querySelector("#tourStep").textContent = `${index + 1} / ${steps.length}`;
  layer.querySelector("#tourBack").hidden = index === 0;
  layer.querySelector("#tourNext").textContent = index === steps.length - 1 ? "Done" : "Next";
  // Per pagina: laat zien op welke pagina deze stap thuishoort.
  const pageView = guide.page || step.page || step.view || (step.center ? "" : "all");
  const pageEl = layer.querySelector("#tourPage");
  pageEl.textContent = pageView ? PAGE_LABELS[pageView] || "" : "";
  pageEl.hidden = !pageEl.textContent;
  // Een stap kan eigen knoppen hebben, bijvoorbeeld "nu invullen" of "overslaan".
  const actions = layer.querySelector("#tourActions");
  actions.innerHTML = "";
  const items = (typeof step.actions === "function" ? step.actions() : step.actions) || [];
  actions.hidden = !items.length;
  for (const item of items) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `btn btn-mini ${item.primary ? "btn-primary" : "btn-ghost"}`;
    button.textContent = item.label;
    button.addEventListener("click", () => item.run(index));
    actions.appendChild(button);
  }
  if (window.scannerI18n) window.scannerI18n.translate(layer);

  guidePosition(index);
}

function startTour() {
  if (document.body.classList.contains("session-open")) return;
  const layer = guideLayer();
  // De rondleiding hoort bij de lijst: daar staat alles waar hij naar wijst.
  const all = document.querySelector('.side-item[data-view="all"]');
  if (all && !all.classList.contains("active")) all.click();
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  const pop = document.getElementById("infoPop");
  if (pop) pop.hidden = true;
  guide.steps = null;
  guide.page = null;
  guide.active = true;
  guide.step = 0;
  layer.hidden = false;
  document.body.classList.add("tour-open");
  setTimeout(() => showTourStep(0), 150);
}

/* Eén pagina uitlichten: de ⓘ op die pagina start dit. De stappen zijn
   dezelfde als in de grote tour, maar alleen die van deze pagina. */
function startPageTour(view) {
  if (document.body.classList.contains("session-open")) return;
  const steps = pageTourSteps(view);
  if (!steps.length) return;
  const layer = guideLayer();
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  const pop = document.getElementById("infoPop");
  if (pop) pop.hidden = true;
  const nav = guideViewTarget(view);
  const switching = Boolean(nav && !nav.classList.contains("active"));
  if (switching) nav.click();
  // Eerst de uitgebreide intro van deze pagina, dan de losse tips.
  guide.steps = [{ center: true, key: pageInfoKey(view), view }, ...steps.map((index) => TOUR[index])];
  guide.page = view;
  guide.switched = switching;
  guide.active = true;
  guide.step = 0;
  layer.hidden = false;
  document.body.classList.add("tour-open");
  setTimeout(() => showTourStep(0), switching ? 300 : 120);
}

function endTour(remember) {
  const wasPage = Boolean(guide.page);
  guide.active = false;
  guide.steps = null;
  guide.page = null;
  if (guide.layer) guide.layer.hidden = true;
  document.body.classList.remove("tour-open");
  // De tour begon bij de lijst; een pagina die hij zelf opende gaat weer dicht.
  if (guide.switched) {
    const all = guideViewTarget("all");
    if (all && !all.classList.contains("active")) all.click();
  }
  guide.switched = false;
  if (remember && !wasPage) {
    api("/api/settings", { method: "PUT", body: { tour_done: true } }).catch(() => {});
  }
}

/* Elke lege pagina legt zichzelf uit: dezelfde knop als bij de release-agenda,
   in het lege blok zelf, met de rondleiding van die pagina. */
const EMPTY_PAGE_VIEWS = {
  foldersPage: "folders", albumsPage: "albums", duplicatesPage: "duplicates",
  cleanupPage: "cleanup", audioPage: "audio", soundsPage: "sounds",
  releasesPage: "releases", syncedPage: "synced", musicPage: "music",
  sharedPage: "shared", relaxPage: "relax", insightsPage: "insights",
};

let emptyTourQueued = false;

function guideActiveView() {
  const active = document.querySelector('.side-item[data-view].active, .tab-item[data-view].active');
  return active ? active.dataset.view : "all";
}

function guideEmptyButton(view) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn btn-ghost btn-mini";
  button.dataset.pageTour = view;
  button.textContent = "Walk through this page";
  if (window.scannerI18n) window.scannerI18n.translate(button);
  return button;
}

function decorateEmptyStates() {
  emptyTourQueued = false;
  for (const empty of document.querySelectorAll(".empty")) {
    if (empty.id === "loading" || empty.hidden || !empty.textContent.trim()) continue;
    if (empty.querySelector("[data-page-tour]")) continue;
    const section = empty.closest("section[id]");
    const view = (section && EMPTY_PAGE_VIEWS[section.id]) || guideActiveView();
    if (!pageTourSteps(view).length) continue;
    empty.appendChild(guideEmptyButton(view));
  }
}

function queueEmptyDecoration() {
  if (emptyTourQueued) return;
  emptyTourQueued = true;
  setTimeout(decorateEmptyStates, 150);
}

function initEmptyPageTours() {
  decorateEmptyStates();
  new MutationObserver(queueEmptyDecoration).observe(document.body, {
    childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"],
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-page-tour]");
    if (!button) return;
    event.preventDefault();
    startPageTour(button.dataset.pageTour);
  });
}

/* ------------------------------------------------------------ ⓘ-uitleg */

function showInfo(key, anchor, view) {
  const info = guideText(key);
  if (!info.title) return;
  let pop = document.getElementById("infoPop");
  if (!pop) {
    pop = document.createElement("div");
    pop.id = "infoPop";
    pop.className = "info-pop";
    pop.setAttribute("role", "dialog");
    document.body.appendChild(pop);
    document.addEventListener("click", (event) => {
      if (!pop.hidden && !event.target.closest("#infoPop, [data-info]")) pop.hidden = true;
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !pop.hidden) pop.hidden = true;
    });
  }
  pop.innerHTML = `<b>${info.title}</b><p>${info.text}</p>`;
  // Deze pagina heeft een eigen korte rondleiding: start hem hier.
  if (view && pageTourSteps(view).length) {
    const walk = document.createElement("button");
    walk.type = "button";
    walk.className = "btn btn-ghost btn-mini info-tour";
    walk.textContent = "Walk through this page";
    walk.addEventListener("click", () => {
      pop.hidden = true;
      startPageTour(view);
    });
    pop.appendChild(walk);
  }
  if (window.scannerI18n) window.scannerI18n.translate(pop);
  pop.hidden = false;
  const rect = anchor.getBoundingClientRect();
  const width = Math.min(340, window.innerWidth - 32);
  pop.style.width = `${width}px`;
  pop.style.left = `${Math.max(16, Math.min(window.innerWidth - width - 16, rect.left - 20))}px`;
  pop.style.top = `${Math.min(window.innerHeight - pop.offsetHeight - 16, rect.bottom + 10)}px`;
}

/* ------------------------------------------------------------ sneltoetsen */

function showShortcuts() {
  let dialog = document.getElementById("shortcutsDialog");
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.id = "shortcutsDialog";
    dialog.className = "settings shortcuts-dialog";
    dialog.setAttribute("aria-label", "Keyboard shortcuts");
    dialog.innerHTML = `
      <div class="dialog-head"><h2>Keyboard shortcuts</h2>
        <button type="button" class="icon-btn" data-close aria-label="Close">✕</button></div>
      <div class="dialog-body shortcut-grid">${SHORTCUTS.map(([group, rows]) => `
        <section><h3>${group}</h3><dl>${rows.map(([keys, what]) =>
          `<div><dt>${keys.split(" ").map((k) => (k === "–" ? k : `<kbd>${k}</kbd>`)).join(" ")}</dt><dd>${what}</dd></div>`).join("")}</dl></section>`).join("")}
      </div>`;
    document.body.appendChild(dialog);
    dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
    if (window.scannerI18n) window.scannerI18n.translate(dialog);
  }
  if (!dialog.open) dialog.showModal();
}

/* ------------------------------------------------------------ aansluiten */

function initGuide() {
  // Een ⓘ naast elke groep in de zijbalk.
  for (const section of document.querySelectorAll(".side-section[data-help]")) {
    const heading = section.querySelector(".side-heading");
    if (heading && !heading.querySelector(".info-btn")) {
      const help = section.dataset.help;
      const page = SIDE_PAGES[help] || "";
      heading.insertAdjacentHTML("beforeend",
        `<button type="button" class="info-btn" data-info="${help}" data-page="${page}" aria-label="What is this?">ⓘ</button>`);
    }
  }
  // En een ⓘ in de kop van elke pagina, met de uitleg van de groep waar hij bij hoort.
  const pages = { foldersPage: ["library", "folders"], albumsPage: ["library", "albums"],
    relaxPage: ["listen", "relax"], duplicatesPage: ["cleanup", "duplicates"],
    cleanupPage: ["cleanup", "cleanup"], audioPage: ["cleanup", "audio"], soundsPage: ["cleanup", "sounds"],
    musicPage: ["music", "music"], releasesPage: ["releases", "releases"],
    insightsPage: ["insights", "insights"], sharedPage: ["shared", "shared"], syncedPage: ["shared", "synced"] };
  for (const [id, [key, view]] of Object.entries(pages)) {
    const heading = document.querySelector(`#${id} h1`);
    if (heading && !heading.querySelector(".info-btn")) {
      heading.insertAdjacentHTML("beforeend", ` <button type="button" class="info-btn" data-info="${pageInfoKey(view)}" data-page="${view}" aria-label="What is this?">ⓘ</button>`);
    }
  }
  const drawerTitle = document.querySelector(".drawer-head .eyebrow");
  if (drawerTitle && !document.querySelector(".drawer-head .info-btn")) {
    drawerTitle.insertAdjacentHTML("afterend", '<button type="button" class="info-btn drawer-info" data-info="details" aria-label="What is this?">ⓘ</button>');
  }
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-info]");
    if (!button) return;
    event.preventDefault();
    event.stopPropagation();
    let view = button.dataset.page || "";
    let key = button.dataset.info;
    // De lijstpagina wisselt van inhoud (alles, favorieten, ontbrekende samples): de uitleg loopt mee.
    if (button.id === "listInfoBtn") {
      view = document.querySelector(".side-item.active[data-view]")?.dataset.view || "all";
      if (!PAGE_INTROS[view]) view = "all";
      key = pageInfoKey(view);
    }
    showInfo(key, button, view);
  });
  document.getElementById("tourAgainBtn")?.addEventListener("click", () => {
    document.getElementById("settingsDialog")?.close();
    startTour();
  });
  initEmptyPageTours();
  document.getElementById("shortcutsBtn")?.addEventListener("click", showShortcuts);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "?" || guide.active) return;
    const active = document.activeElement;
    if (active && (active.tagName === "TEXTAREA" || active.tagName === "SELECT"
      || (active.tagName === "INPUT" && !/^(range|checkbox|radio|button)$/i.test(active.type || "")))) return;
    if (document.body.classList.contains("session-open")) return;
    event.preventDefault();
    showShortcuts();
  });
}

window.scannerGuide = { start: startTour, page: startPageTour, end: endTour, info: showInfo, shortcuts: showShortcuts, texts: GUIDE };
initGuide();
