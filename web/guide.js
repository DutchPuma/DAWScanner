/* Uitleg in de app: de rondleiding bij de eerste start, de ⓘ-knoppen per
 * onderdeel en het overzicht van sneltoetsen (?).
 *
 * De teksten staan hier één keer en worden op alle drie de plekken gebruikt.
 * Ze zijn Engels; i18n.js vertaalt ze net als de rest van de app.
 * Gebruikt api() en toast() uit app.js.
 */
"use strict";

const GUIDE = {
  infoDots: {
    title: "The ⓘ buttons",
    text: "Next to <b>Library</b>, <b>Listen &amp; judge</b>, <b>Share &amp; receive</b> and <b>Clean up</b>, and in the title of every page, sits a small <b>ⓘ</b>. Click it whenever you wonder what something is for: you get a short explanation, and on most pages a <b>Walk through this page</b> button that shows just that page step by step.",
  },
  contactBook: {
    title: "Contact book",
    text: "<b>Contacts</b> in the top bar opens your contact book straight away: the producers whose Tailscale code you saved. One click on a name connects you, so sending a project or sharing live needs no copying and pasting.",
  },
  library: {
    title: "Library",
    text: "Everything DAWScanner found in your project folders. <b>All projects</b> is the full list, <b>Favorites</b> the ones you starred, <b>Folders</b> shows which folders take the most space, and <b>Albums</b> lets you listen to a folder track by track. <b>Lists &amp; filters</b> folds open collections, your own lists, categories, plugins and BPM.",
  },
  list: {
    title: "Your projects",
    text: "One row is one project. Click a row to open its details; double-click opens it in FL Studio or Logic. <b>▶</b> plays the render, or — without a render — the project itself, its arrangement track by track. <b>↗</b> opens the project in FL Studio or Logic, <b>✈</b> sends it to a contact over Tailscale, and a right-click shows every action. Keys work on the selected row: <b>Space</b> plays, <b>1–9</b> gives a label, <b>F</b> favorite, <b>O</b> opens, <b>R</b> shows it in Finder.",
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
    text: "DAWScanner only <b>reads</b> your projects and audio, and keeps what it learns in one index file on this computer. No account, no cloud, no telemetry: nothing is uploaded. Sharing happens only when you say so — a zip you hand over yourself, or a line straight to the other DAWScanner over Tailscale. Nothing is moved or copied unless you ask for it.",
  },
  scan: {
    title: "Scan",
    text: "DAWScanner looks through your folders again and picks up new and changed projects. The first scan of a big share takes a while; it runs in its own process, so you can keep working and it even continues when you close this window. A share that is not mounted is reported at the top with <b>Reconnect</b>. Scanning also starts by itself after you change folders in Settings.",
  },
  shared: {
    title: "Shared projects",
    text: "Two directions in one place. <b>Received</b>: projects other producers sent you as a DAWScanner zip — unpacked into your inbox folder, with who sent it and their note. <b>Sent</b>: the zips you made in your export folder, ready to drag into WeTransfer. Open a zip you got with <b>⇣ Open a received zip…</b>: it is unpacked, indexed, and its samples are linked. A project from another computer points at folders you do not have, so add one line per difference under Settings → <b>Folders</b> — something like <code>D:\Samples = /mnt/laptop2/Samples</code>. Whatever is still missing turns up under <b>Missing samples</b>, where you can point at the folder that does have it.",
  },
  together: {
    title: "Sharing without a cloud",
    text: "This box is <b>Direct via Tailscale</b>: your own computer is the server. Your code is <code>address:port:key</code>; send it through a message you already have, and whoever has it can send you a project. Paste someone else's code here once and click <b>Save contact</b> — from then on they sit in your contact book and the <b>✈</b> on a row sends to them in one click. <b>Share live</b> in a project lets them listen while you are both open. Both computers need Tailscale on; nothing passes through anyone's server.",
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
    text: "The projects you picked from another DAWScanner's library. Nothing is copied: only the details came over, and they stay in this separate list until you remove them.",
  },
  missing: {
    title: "Missing samples",
    text: "Projects whose samples DAWScanner cannot find, with the names it looked for. Point at the folder that does have them under Settings → <b>Folders</b>, or fix them one by one; <b>Fix samples…</b> does it for the whole list at once.",
  },
  duplicates: {
    title: "Duplicate files",
    text: "The same file in more than one place, grouped so you can see which copy to keep. DAWScanner only shows them — deleting stays your call.",
  },
  unused: {
    title: "Unused audio",
    text: "Audio clips that sit in no arrangement at all. <b>Analyze</b> reads your <code>.flp</code> files; what it finds goes to a temporary trash folder first, so you can listen and put it back.",
  },
  audio: {
    title: "Audio by length",
    text: "Every mp3 and wav DAWScanner found, longest first. <b>Scan audio</b> reads the lengths in the background; the slider hides short files, so finished tracks and bounces stand out.",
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
    text: "Pick the tracks, then the distributor and the release date — <b>DistroKid</b>, <b>TuneCore</b>, <b>Amuse</b>, <b>Ditto Music</b> or <b>Bandcamp</b>. DAWScanner counts back from that distributor's lead time to the upload deadline, shows its audio and cover rules and its upload page, and warns about tracks without a render. <b>Export and continue</b> writes the release folder with the catalogue, a BumaStemra sheet and your metadata, copies the renders if you tick that, and opens the upload page. The status <b>Planned</b>, <b>Uploaded</b> or <b>Released</b> on the release card keeps the agenda honest.",
  },
  quick: {
    title: "Fast in the list",
    text: "Keys work on the selected row: <b>Space</b> plays, <b>1–9</b> gives a label, <b>F</b> favorite, <b>O</b> opens in FL, <b>R</b> shows it in Finder. Double-click opens the project, a right-click shows every action. Made a mistake? <b>Undo</b> in the message, or <b>⌘Z</b>.",
  },
  versions: {
    title: "Versions together",
    text: "<b>Group versions</b> shows one row per song: the newest real save, with “Song v2”, “final” and FL's autosaves under the <b>versions</b> badge. Click the badge to see and open the older ones.",
  },
  keys: {
    title: "Key",
    text: "The <b>Key</b> column shows the key DAWScanner hears in the render (“Am”, “F#m”, “Eb”). It only shows one when it is fairly sure. Search with <b>key:Am</b>, set it yourself in a project's panel, and use <b>Find keys</b> on Insights for every render at once. Bounces in Music and music you received get a BPM and key too, and a project without its own tempo shows the one from its render, like <b>~141</b>.",
  },
  projectCredits: {
    title: "Credits",
    text: "Who wrote or produced this song and with what share. Fill it in once: a release takes it over as splits and the BumaStemra sheet fills in the same credits — producers too, with a SENA note. The total shows when it does not add up to 100%.",
  },
  projectMoments: {
    title: "Moments",
    text: "A note on a spot in the song: play it, type “hook too quiet” and press Enter — it lands on the time that is playing. Click a time to jump there. Notes from an artist (via the listening page) show their name.",
  },
  renderMix: {
    title: "Instrumental & acapella",
    text: "<b>Instrumental</b> renders the song without the vocals, <b>Acapella</b> only the vocals — each as one wav with effects, via FL Studio. Vocal tracks are found by name (vocal, vox, adlib, bgv…); check the ticks per project before you render.",
  },
  renderCheck: {
    title: "Every render is checked",
    text: "When a render is done, DAWScanner listens to it: silent, clipping or only a few seconds long gives a warning in the queue and in the project. A plugin that freezes (Auto-Tune often does) is skipped instead of blocking the render; Settings → Plugins lists those.",
  },
  beatpack: {
    title: "Beatpack & listening page",
    text: "Select beats and press <b>Beatpack</b>: one zip with the renders (BPM and key in every name) plus <b>Listen &amp; pick</b>, a page the artist opens on any phone or computer. They mark what they want and send the picks back as a message.",
  },
  feedbackImport: {
    title: "An artist's picks",
    text: "Got the artist's message with the picks? Copy it and paste it anywhere in DAWScanner (⌘V). Their picks become tags like “Puma: want”, their notes become moments with their name, and the list shows what they want.",
  },
  samplesAuto: {
    title: "Find missing samples",
    text: "<b>Fix samples…</b> → <b>Find automatically</b> looks for every missing sample by name in your sample folders, project folders, Splice, Music, Downloads and FL Studio's own packs, and links what it finds. Your files stay where they are.",
  },
  artists: {
    title: "Artist profiles",
    text: "After an artist's picks come in, their profile opens: what they got, what they wanted, and their taste — tempo, minor or major, keys, categories. <b>Fits, not sent yet</b> lists beats they never had that match; <b>Beatpack for…</b> sends the best ones in one go. Find it later under Contacts → <b>Artists' picks…</b> or with ⌘K.",
  },
  send: {
    title: "Sending a project",
    text: "The <b>✈</b> on every row — lit up here — sends that project straight to a contact's DAWScanner over Tailscale: pick the contact, tick what goes along (the project file, the render, the samples) and it is on its way, no browser in between. For WeTransfer you go through the project itself; the next card shows where.",
  },
  music: {
    title: "Music albums",
    text: "An album is your own tracklist, not a folder. Add bounces and demos with <b>+ Add music…</b>, put them in order, and play them with the bar under the page. <b>Make zip</b> puts one zip in your export folder. Music another producer sends you lands under <b>Shared with you</b>: listen there, then add one song or the whole pack to an album — that is how a collab EP comes together.",
  },
  cleanup: {
    title: "Clean up",
    text: "<b>Missing samples</b>: projects whose samples DAWScanner cannot find, with a way to link them. <b>Duplicate files</b>: the same file in more places. <b>Unused audio</b>: audio clips that are on no timeline. <b>Audio by length</b> and <b>Sound search</b> help you find bounces and sounds.",
  },
  maintenanceCheck: {
    title: "Check the index",
    text: "<b>Check again</b> compares the index with the disk: every project file, every resolved sample and render, the export folder and the trash. The check only reads; a progress bar shows how far it is.",
  },
  maintenanceSections: {
    title: "What needs attention",
    text: "Each card is one kind of problem, with a fix per row and one for the whole card. Fixes only change the index or DAWScanner's settings: no project, render, sample or plugin is ever moved or deleted. A folder that is not reachable — an unplugged disk — is listed separately and left alone.",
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
  shuffleIdle: {
    title: "Nothing playing yet",
    text: "This is the canvas Shuffle works in. <b>Start shuffle</b> picks a project with sound — an FLP with samples, or a project with a render next to it. With nothing playing it stays here and tells you why: a project without samples and without a render cannot be played.",
  },
  shuffleControls: {
    title: "While it plays",
    text: "Everything for the track you hear: <b>Next →</b>, <b>Stop</b>, <b>Open in FL Studio</b>, <b>Tailscale share</b>, <b>★ Favorite</b> and <b>List</b>. The equalizer under it has <b>Bands</b>, <b>Bass boost</b>, <b>Flat</b> and <b>Gain</b>, and keeps its stand per project.",
  },
  sharedExport: {
    title: "Out and in",
    text: "The zips you make stay in one folder: <b>Export folder</b> opens it. <b>⇣ Open a received zip…</b> unpacks what someone sent you into your inbox, puts it in the index and links the samples — nothing is overwritten.",
  },
  sharedPeer: {
    title: "Their library",
    text: "<b>Browse their library</b> asks the connected DAWScanner for its project list; tick what you want and use <b>Add selected</b> or <b>Add all</b>. Only details come over — no files and no paths — and the field above it filters their list.",
  },
  sharedViews: {
    title: "Rows, cards or compact",
    text: "The same received projects in three shapes: <b>Rows</b>, <b>Cards</b> and <b>Compact</b>. <b>Smaller cards</b> and <b>Collapse groups</b> appear when there is something to fold, and search, group by and sort sit next to them.",
  },
  sharedFilters: {
    title: "Narrowing the list",
    text: "Chips filter the received list: <b>All</b>, <b>Only FL</b>, <b>Only Logic</b>, <b>New</b>, <b>With a note</b> and <b>Unopened</b>. A sender filter shows up as its own chip and clears with <b>✕</b>.",
  },
  sharedSent: {
    title: "What you sent",
    text: "Every zip you handed over, with <b>Tailscale</b> to send it straight to the other DAWScanner instead of through WeTransfer.",
  },
  musicHeader: {
    title: "Three ways in",
    text: "<b>⇧ Share a selection…</b> puts chosen songs in one zip without making an album, <b>⇣ Open received…</b> unpacks a pack someone sent you, and <b>+ New album</b> starts an empty tracklist.",
  },
  musicTabs: {
    title: "Your albums and theirs",
    text: "<b>Your albums</b> holds your own tracklists; <b>Shared with you</b> holds what arrived. Listen there first, then move songs into an album with <b>＋</b> or <b>Add to album…</b>.",
  },
  musicEditor: {
    title: "One album",
    text: "Per album: <b>▶ Play</b>, <b>Let them edit</b>, <b>Make zip</b>, <b>Edit</b>, <b>Delete</b>, <b>+ Add music…</b>, <b>From library</b>, <b>+ Cover…</b>, <b>Add note</b>, <b>+ Video…</b> and <b>Open whiteboard</b>; <b>↑</b>, <b>↓</b> and <b>✕</b> move or remove a track.",
  },
  musicPlayer: {
    title: "The player",
    text: "The bar under the page plays the album from front to back: <b>⏮</b>, <b>▶</b>, <b>⏭</b>, drag the bar to seek, and <b>✕</b> closes it.",
  },
  shortcuts: {
    title: "Keys and the command palette",
    text: "Press <b>?</b> anywhere for every keyboard shortcut. <b>Ctrl K</b> (on a Mac <b>⌘ K</b>) opens the command palette: type a few letters of a project and press <b>Enter</b> to open it in FL Studio or Logic (<b>⇧ Enter</b> shows its details), or type a page or an action — scan, shuffle, render. <b>/</b> jumps to search, <b>j</b> and <b>k</b> move through the list, <b>Space</b> plays, <b>1–9</b> labels, <b>F</b> favorites, <b>O</b> opens in FL and <b>R</b> shows the project in Finder.",
  },
  listTools: {
    title: "List tools",
    text: "The buttons above the list work on what the list shows. <b>Fix samples…</b> appears when samples are missing. <b>Render…</b> makes audio — more in the Rendering chapter. <b>Review this list</b> judges it one project at a time. <b>Hide autosaves</b> leaves out backups and autosaved copies, <b>Group by category</b> adds a foldable header per category, and <b>Columns</b> shows, hides and moves columns. <b>Sort</b> in the top bar picks the order.",
  },
  filters: {
    title: "Lists & filters",
    text: "<b>Lists &amp; filters</b> in the menu folds open more ways to narrow the list: <b>collections</b>, your own <b>lists</b> (<b>+</b> makes a new one), <b>categories</b> — the folders your projects are in — <b>plugins</b> and a <b>BPM</b> range. Active filters show as chips above the list; <b>✕</b> on a chip removes it.",
  },
  projectOpen: {
    title: "One project, four tabs",
    text: "Click a row and the project opens here. At the top its name, <b>★</b> to star it and <b>✕</b> (or <b>Esc</b>) to close. Below it four tabs: <b>Overview</b>, <b>Play</b>, <b>Samples</b> and <b>Send &amp; share</b>; the tab you pick stays open for the next project. The tour shows the first project of your list and changes nothing in it.",
  },
  projectOverview: {
    title: "Overview",
    text: "<b>Label</b> judges the project with one click. Below it the path: click it to show the project in Finder or Explorer, or use <b>⧉</b> to copy it. Then <b>Open in FL Studio</b> (or Logic Pro) and <b>Show in folder</b>. The facts — BPM, version, channels, samples, size, how often you opened it — come straight from the project file, and duplicates of the same file are listed further down.",
  },
  projectNotes: {
    title: "Notes and tags",
    text: "<b>Your notes</b> is for what you want to remember: a lyric idea, who it is for, what still needs fixing. <b>Tags</b> are your own words, separated by commas. Both stay in DAWScanner; the project file itself is not touched.",
  },
  projectPlay: {
    title: "Play the project itself",
    text: "The <b>Timeline</b> plays the arrangement from the project file without FL Studio or Logic: <b>▶</b> and <b>■</b>, click a lane to jump there, <b>A</b> and <b>B</b> with <b>⟲</b> loop a part, and <b>Speed</b> slows it down. Under it every channel with its own volume, and the mixer with the effects per insert. Synths and VST instruments have no audio in the file, so you hear the samples and recordings.",
  },
  projectRender: {
    title: "The render",
    text: "A render is the whole song as one audio file. DAWScanner plays the one next to the project, or one it made itself. <b>Raw render</b> makes one with only what was recorded and played — no plugins, no FL effects or EQ, every insert straight to the master. <b>Full via FL Studio</b> lets FL render it with every effect, exactly as in FL. <b>Link a render…</b> picks a file of your own. With a render you also get <b>A/B</b> to compare versions and the <b>waveform</b>.",
  },
  tracks: {
    title: "Separate tracks",
    text: "<b>Tracks, instrumental, stems…</b> opens this project in the render studio. There you render mixer tracks solo — for example 2, 3 and 4, raw or with effects — or one <b>Instrumental</b> (everything but the vocals) or <b>Acapella</b> (only the vocals) for a rapper or singer. Each track becomes its own wav, such as <b>05 Recordings (Insert 5).wav</b>. With effects, FL Studio renders it itself, so close FL first.",
  },
  stems: {
    title: "Stems and Reaper",
    text: "<b>Stems</b> (in the render studio) writes every mixer insert as a wet and a dry FLAC, so you can hand the song to another DAW or producer. <b>Reaper session…</b> here turns those stems into a Reaper project (session.rpp) next to them.",
  },
  projectSamples: {
    title: "Samples and plugins",
    text: "Every plugin the project uses, and every sample with a dot: found, not found, or an FL Studio factory sound. <b>⧉</b> behind a sample shows which other projects use it. For Logic projects this tab lists the audio files. Fixing what is missing comes in the Clean up chapter.",
  },
  projectShare: {
    title: "Send & share",
    text: "Choose what goes along — the project file, the render, the samples — and how it leaves: <b>Make ZIP</b> into your export folder, <b>Send with WeTransfer</b>, straight to a contact over Tailscale, or <b>Share live</b> so they can listen while you are both online. The Share &amp; receive chapter tells more.",
  },
  renderMenu: {
    title: "Render many at once",
    text: "<b>Render…</b> above the list opens the render studio with the projects you selected. There you choose what goes in — raw or full via FL Studio, the whole song or separate tracks — and where it lands. Without a selection the studio starts on the projects that have no audio yet.",
  },
  renderHow: {
    title: "Raw or full",
    text: "Two kinds of render. <b>Raw</b> is made by DAWScanner itself, in the background: only what was recorded and played, every insert straight to the master — handy for raw vocals or to hear a project quickly. <b>Full</b> goes through FL Studio and sounds exactly like FL, effects and plugins included; FL has to be closed when it starts. Logic Pro cannot render from the command line, so for Logic DAWScanner mixes the audio regions itself, with or without plugins. Your project file never changes: DAWScanner always renders from a copy.",
  },
  renderQueue: {
    title: "Queue",
    text: "Every render of this session: what is running with its progress, what is waiting, what is done and what failed. <b>Show folder</b> opens a finished render where it landed, <b>Retry</b> tries a failed one again and <b>Stop</b> empties the queue. The list on the left shows the same per project, and the bar at the top of the window shows it on every page.",
  },
  review: {
    title: "Review",
    text: "<b>Review this list</b> (or <b>Review</b> in the menu) goes through the list one project at a time. Listen, press <b>1–9</b> for the label with that number, or <b>→</b> to skip; <b>Esc</b> stops. DAWScanner also asks for a new look at projects you keep opening, or that you have not judged for two months.",
  },
  players: {
    title: "Two players",
    text: "<b>▶</b> on a row — lit up here — plays the render in the bar at the bottom of the window: drag to seek, <b>✕</b> closes it. Without a render, <b>▶</b> opens the timeline of the project itself right in the list — the same player as in the Play tab. <b>Space</b> does the same for the selected row.",
  },
  setFolders: {
    title: "Folders",
    text: "<b>Project folders</b>: where your FL Studio and Logic projects live, one per line — a local folder or a mounted share. <b>Sample libraries</b> help DAWScanner recognise missing samples. <b>Path mappings</b> translate the paths of another computer, such as a Windows drive, to folders on this one. <b>Access</b> shows whether the app can reach all of it, with <b>Check again</b>. After saving, the scan starts by itself.",
  },
  setScanning: {
    title: "Scanning",
    text: "<b>Scan speed</b>: low lets playing and browsing go first, high finishes sooner. It applies right away, also to a scan that is already running. <b>Use a render next to a project as its preview</b> links an audio file with the same name automatically; turn it off to keep the scanner from making new preview links.",
  },
  setSharing: {
    title: "Sharing",
    text: "<b>Export folder</b> is where zips land. <b>Your name</b> goes into every zip, so the other DAWScanner shows who sent it. <b>Email to</b> is the address your zips usually go to — the WeTransfer window gets it filled in. <b>Music you share</b> decides whether others may change the tracklist of an album you send, and <b>Contact cards…</b> keeps the people you send to.",
  },
  setPlugins: {
    title: "Plugins",
    text: "The plugins found on this computer: VST3, and Audio Units on a Mac. A render that uses plugins plays through these with the settings saved in the project; a plugin that is not here is left out. <b>Look again</b> after installing a plugin.",
  },
  setAppearance: {
    title: "Appearance",
    text: "<b>Language</b>: English or Nederlands. <b>Interface</b>: <b>Scrolling</b> moves the whole page, <b>Fixed</b> keeps the top bar and menu in place. <b>◐ Themes…</b> picks or makes a theme. <b>Show the tour again</b> starts this tour, and <b>Keyboard shortcuts</b> lists every key.",
  },
  setBackups: {
    title: "Backups and support",
    text: "Your labels, favorites, reviews and notes live only in DAWScanner's index file. A copy is made once a week; <b>Back up now</b> makes one straight away, <b>Make a backup</b> saves a file you can keep elsewhere and <b>Restore…</b> puts one back. <b>Compact the index</b> wins back space, <b>Sound settings</b> picks your speakers, and <b>Save support report</b> collects what is needed when something goes wrong.",
  },
  selectionManual: {
    title: "Selecting projects",
    text: "Tick the box in front of a project to select it — hold <b>Shift</b> for a whole range, or use the box in the table header for the whole page. A bar then appears for all of them at once: give a <b>label</b>, <b>★ Favorite</b>, <b>Render</b>, or <b>Release…</b> to plan a release with them. <b>✕</b> clears the selection.",
  },
  onboarding: {
    title: "Welcome to DAWScanner",
    text: "DAWScanner is set up and is reading your folders now. Want a short tour past every page? Everything is also in the <b>manual</b>, under Settings → <b>Manual</b>: every step there is clickable and shows you the spot in the app, and ☆ keeps the steps you need often at the top.",
  },
  sendWeTransfer: {
    title: "WeTransfer",
    text: "In a project, the tab <b>Send &amp; share</b> holds <b>Send with WeTransfer</b> — lit up here. DAWScanner makes the zip, opens WeTransfer in your browser, fills in the address under <b>Email to</b> and selects the zip in the Finder, so you only drag it onto the page. <b>Make ZIP</b> only makes the zip, and <b>Share live</b> lets the other producer listen while you are both online.",
  },
  renderStudio: {
    title: "Render studio",
    text: "Everything that makes audio has its own page: <b>Render studio</b> in the menu. Tick projects from your whole library, choose what you want, choose where it goes and press Render — for one project or a hundred at once. The number next to it shows how many renders are running or waiting. <b>Render…</b> in the bar above the list takes the projects you ticked there straight along.",
  },
  renderPick: {
    title: "1 · Choose projects",
    text: "Your whole library, in this list — it loads further as you scroll. Search by name, plugin or tag, and narrow it with <b>FL Studio</b>, <b>Logic</b>, <b>No audio yet</b> or <b>★ Favorites</b>; <b>Show autosaves</b> switched off keeps backups and autosaved copies out. Click a row to tick it, hold <b>Shift</b> to tick a whole range, or use <b>Select all</b> for everything that matches. Each row shows whether it has audio, and while rendering how far it is.",
  },
  renderOptions: {
    title: "2 · What you want",
    text: "Choose one box; it counts for every project you ticked. <b>Whole song · raw</b>: only what was recorded and played, made by DAWScanner. <b>Whole song · with effects</b>: FL Studio renders it itself, exactly as in FL. <b>Logic · with plugins</b> for Logic projects. <b>Separate tracks · raw</b> and <b>Separate tracks · with effects</b>: every mixer track solo as its own wav — for one FL project you pick the tracks, for more every track that plays. <b>Stems for another DAW</b>: a wet and a dry FLAC per insert. A box that does not fit your choice says why.",
  },
  renderTracksPage: {
    title: "Separate tracks, solo",
    text: "With <b>Separate tracks · raw</b> or <b>· with effects</b> chosen, this box lists every project you ticked. Click a project to open its mixer tracks: the ones that play in the song are already ticked, and you change that per project. <b>▶</b> plays one track on its own, and <b>▶ Whole song</b> plays everything while each track lights up as long as it sounds — so you hear and see which track is the lead, the backing or the adlibs. <b>Always leave out</b> skips tracks in every project, like 1 for the beat; <b>Back to the default</b> undoes your own choice. A project you do not open renders every track that plays. Each track becomes its own wav, such as <b>05 Recordings (Insert 5).wav</b>; with effects, FL Studio renders each track itself, so keep FL closed meanwhile.",
  },
  renderDest: {
    title: "3 · Save to",
    text: "Choose the folder where your renders should land: <b>Choose a folder…</b>. Every finished render is then copied there with a readable name, like <b>Song - raw.wav</b>; separate tracks and stems get a folder of their own. Nothing is ever overwritten. <b>Open</b> shows the folder, and <b>✕</b> stops the copies. DAWScanner keeps its own copy too, for the player.",
  },
};

const TOUR = [
  { center: true, title: "Welcome to DAWScanner",
    text: "DAWScanner finds every FL Studio and Logic project on your disks and puts them in one place: listen, judge, clean up, plan and send. This tour walks past every page and shows what each one is for. Skip ahead whenever you like; you can take it again from Settings." },
  { center: true, key: "local" },
  { target: '[data-help="library"]', key: "library" },
  { target: ".sidebar", key: "infoDots", pulseInfo: true },
  { target: "#tableShell", key: "list" },
  { target: "#tableShell [data-select-all]", key: "selection" },
  { target: '[data-help="render"]', key: "renderStudio" },
  { target: "#renderPickCard", key: "renderPick", view: "render", render: true },
  { target: "#renderWhatCard", key: "renderOptions", view: "render", render: true },
  { targets: ["#renderTracksBox", '[data-render-option="tracks"]'], key: "renderTracksPage", view: "render", render: "tracks" },
  { target: "#renderDestBox", key: "renderDest", view: "render" },
  { target: ".search-wrap", key: "search" },
  { target: "#contactBookBtn", key: "contactBook", optional: true },
  { target: "#labelbar", key: "labels", optional: true },
  { target: "#resultCount", key: "favorites", view: "favorites" },
  { target: "#folderSizesBtn", key: "folders", view: "folders" },
  { target: "#albumSearch", key: "albums", view: "albums" },
  { target: "#insightsBody", key: "insights", view: "insights" },
  { target: '[data-help="listen"]', key: "listen" },
  { targets: ["#relaxIdle", "#relaxStage"], key: "shuffleIdle", view: "relax" },
  { target: "#receiveBtn", key: "shared", view: "shared" },
  { targets: ['#rows [data-action="share"]', "#sharedSent"], key: "send", page: "shared", view: "all" },
  { targets: ['#drawerBody [data-action="wetransfer"]', '#drawerBody [data-drawer-pane="share"]'], key: "sendWeTransfer", drawer: "share", view: "all" },
  { target: "#sharedPeer", key: "together", page: "shared", view: "shared" },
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
    text: "Every page has an <b>ⓘ</b> with this explanation, and <b>?</b> shows all keyboard shortcuts. Everything is also in the <b>manual</b>, under Settings → <b>Manual</b>: click any step to see it again, and star the ones you need often. You can take this tour again from Settings." },
];

/* Extra stappen per pagina. Ze horen niet bij de grote tour (die houdt zijn
   nummering), maar wel bij de rondleiding die de ⓘ van die pagina start. */
const PAGE_STEPS = {
  maintenance: [
    { targets: ["#maintenanceCheckBtn", "#maintenanceProgress"], key: "maintenanceCheck" },
    { targets: ["#maintenanceSections", "#maintenanceEmpty"], key: "maintenanceSections" },
  ],
  relax: [
    { targets: [".relax-controls", "#relaxStage", "#relaxIdle"], key: "shuffleControls" },
  ],
  shared: [
    { targets: ["#sharedExportFolder"], key: "sharedExport" },
    { targets: ["#peerLibrary", "#sharedPeer"], key: "sharedPeer" },
    { targets: [".shared-tools"], key: "sharedViews" },
    { targets: ["#sharedFilters", ".shared-tools"], key: "sharedFilters" },
    { targets: ["#sharedSent"], key: "sharedSent" },
  ],
  music: [
    { targets: ["#musicShareBtn"], key: "musicHeader" },
    { targets: [".music-tabs"], key: "musicTabs" },
    { targets: ["#musicEditor"], key: "musicEditor" },
    { targets: ["#musicPlayerBar", "#musicEditor", ".music-tabs"], key: "musicPlayer" },
  ],
};

/* De rondleiding gaat per pagina: elke pagina heeft zijn eigen stappen, een
   eigen korte rondleiding vanaf de ⓘ, en de kaart laat zien waar je staat. */
const PAGE_LABELS = {
  all: "All projects", favorites: "Favorites", folders: "Folders", albums: "Albums",
  insights: "Insights", relax: "Shuffle", shared: "Shared projects", music: "Music albums",
  releases: "Release agenda", synced: "Synced", missing: "Missing samples",
  duplicates: "Duplicate files", cleanup: "Clean up", audio: "Audio by length", sounds: "Sound search",
  maintenance: "Maintenance",
  render: "Render studio",
};

/* Per pagina één uitgebreide intro: die staat in de ⓘ van de pagina en opent
   de paginarondleiding van die pagina. */
const PAGE_INTROS = {
  "all": "Everything DAWScanner found, one row per project with name, BPM, plugins, label, samples, size and date. In the top bar: <b>Scan</b>, <b>Settings</b>, the search field with <b>✕</b> to clear it, and <b>Sort</b>. Above the list: <b>Fix samples…</b> when samples are missing, <b>Render…</b> (opens the render studio with your selection, or with the projects without audio), <b>Review this list</b>, <b>Hide autosaves</b>, <b>Group by category</b>, <b>Collapse all</b> and <b>Columns</b>. Each row has a checkbox, a star, <b>▶</b> to play (the render, or the project itself) and <b>↗</b> to open it; double-click opens it too and a right-click shows every action. Tick rows and a bar appears with <b>★ Favorite</b>, <b>Render</b>, <b>Release…</b> and <b>✕</b>; the pager below the list moves between pages, and Review has its own card with <b>List</b> and <b>✕</b>.",
  "favorites": "Only the projects you starred, in the same table — so the same buttons: <b>Scan</b>, <b>Settings</b>, the search field with <b>✕</b>, <b>Sort</b>, <b>Fix samples…</b> when something is missing, <b>Render…</b>, <b>Review this list</b>, <b>Hide autosaves</b>, <b>Group by category</b>, <b>Collapse all</b>, <b>Columns</b>, the star and play buttons on each row, the selection bar with <b>★ Favorite</b>, <b>Render</b>, <b>Release…</b> and <b>✕</b>, and the pager. <b>Review</b> and <b>Shuffle</b> in the sidebar start from this list too.",
  "folders": "Every project folder as a card, biggest first, with the number of projects and how much audio it holds. Buttons: <b>Sort</b> (size, audio size, projects, recent, name), <b>Measure sizes</b> to read every file again, <b>← All projects</b> to go back, and the pager to move through the folders. Click a card to see only that folder's projects.",
  "albums": "Every project folder as an album, with how many tracks it has and how many are still unjudged. Buttons: <b>Sort</b> (recent, name, tracks, unjudged), <b>Search album…</b>, <b>← All projects</b>, <b>Review</b> on a card to judge its tracks in name order, and the pager below the list.",
  "insights": "The numbers behind the library: totals, how much has a render, how projects spread over BPM and months, which labels and tags you use and which samples are missing. Two buttons: <b>Refresh</b> to recalculate after a scan, and <b>← All projects</b> to go back.",
  "relax": "Shuffle plays one random project at a time — only ones with sound. Buttons: <b>Start shuffle</b> and <b>Next automatically</b> before it starts; while it plays <b>Next →</b>, <b>Stop</b>, <b>Open in FL Studio</b>, <b>Tailscale share</b>, <b>★ Favorite</b>, the <b>List</b> menu and <b>Continue automatically</b>; the equalizer has <b>Bands</b>, <b>Bass boost</b>, <b>Flat</b> and <b>Gain</b>; <b>← All projects</b> goes back. <b>Space</b> plays, <b>→</b> skips, <b>F</b> stars and <b>Esc</b> stops.",
  "shared": "Two directions. Buttons: <b>Export folder</b> and <b>⇣ Open a received zip…</b> at the top; <b>Browse their library</b>, <b>Add selected</b> and <b>Add all</b> for the other DAWScanner's projects; <b>Rows</b>, <b>Cards</b>, <b>Compact</b>, <b>Smaller cards</b> and <b>Collapse groups</b> to change the view; the filter chips <b>All</b>, <b>Only FL</b>, <b>Only Logic</b>, <b>New</b>, <b>With a note</b> and <b>Unopened</b>; and with a selection the bar with <b>Label</b>, <b>Apply</b>, <b>Reveal</b> and <b>Clear</b>. Received and Sent each list their own items.",
  "music": "An album is your own tracklist. Buttons: <b>⇧ Share a selection…</b>, <b>⇣ Open received…</b> and <b>+ New album</b>; the tabs <b>Your albums</b> and <b>Shared with you</b>; inside an album <b>▶ Play</b>, <b>Let them edit</b>, <b>Make zip</b>, <b>Edit</b>, <b>Delete</b>, <b>+ Add music…</b>, <b>From library</b>, <b>+ Cover…</b>, <b>Add note</b>, <b>+ Video…</b>, <b>Open whiteboard</b> and per track <b>↑</b>, <b>↓</b> and <b>✕</b>; the player bar has <b>⏮</b>, <b>▶</b>, <b>⏭</b>, the seek bar and <b>✕</b>.",
  "releases": "Everything you plan to put out. Buttons: <b>+ Plan a release</b> (it needs a selection from the list), <b>← All projects</b>, <b>‹</b> and <b>›</b> for the month, <b>Today</b>, the chips on the calendar, and on every release card the status menu (<b>Planned</b>, <b>Uploaded</b>, <b>Released</b>) and <b>Export</b>. In the dialog: <b>Export and continue</b> writes the release folder and opens the distributor's upload page, <b>Save</b> keeps the plan and <b>Cancel</b> closes it.",
  "synced": "Projects you picked from another DAWScanner's library. Buttons: <b>Search synced projects…</b>, <b>Browse their library…</b> to add more, <b>Remove all</b> to clear the list, and <b>← All projects</b>. Nothing on the other computer changes.",
  "missing": "The list, filtered to projects whose samples DAWScanner cannot find, grouped by file name. The usual list buttons are here too — <b>Scan</b>, search, <b>Sort</b>, <b>Render…</b>, <b>Review this list</b>, <b>Columns</b> and the pager. For the samples themselves: <b>Fix samples…</b> opens the dialog, <b>Choose folder…</b> (or <b>Change folder…</b>) links one name, and <b>Link a library…</b> fixes every missing name in one folder at once.",
  "duplicates": "The same file in more than one place, grouped by content. Buttons: <b>← All projects</b>, <b>Move copies to trash</b> per group (with a manifest so you can put them back), and the pager to walk through the groups.",
  "cleanup": "Audio that sits in no timeline. Buttons: <b>Analyze</b> to read your <code>.flp</code> files, <b>← All projects</b>, the search field, <b>At least</b> (size), <b>Sort</b>, <b>Group per project</b>, <b>Select all shown</b> (or <b>Clear selection</b>) and <b>Move to trash</b>; in the trash <b>Empty the trash</b>, and per file <b>▶</b>, <b>Restore</b>, <b>Delete</b> or per batch <b>Restore all</b> / <b>Delete all</b>.",
  "maintenance": "The index next to the disk. <b>Check again</b> compares project files, render links, resolved sample paths, the export folder and the trash. Each card lists what is wrong with a fix per row and a fix for the whole card: <b>Forget</b>, <b>Unlink</b>, <b>Mark missing</b>, <b>Remove from settings</b>, <b>Create folder</b> and <b>Clean up broken entries</b>. Repairs only change the index or the settings — never your files; an unreachable disk is listed separately and left alone. <b>← All projects</b> goes back.",
  "audio": "Every mp3 and wav, longest first. Buttons: <b>Scan audio</b> to read the lengths, <b>← All projects</b>, the <b>Minimum length</b> slider, <b>▶</b> on a row to play it, and the pager below the list.",
  "sounds": "Find sounds by name across your sample folders. Buttons: <b>Find new folders</b> to look for folders starting with <code>?</code>, <b>← All projects</b>, <b>▶</b> on a result to play it, and <b>Show all</b> under a name to see every match.",
  "render": "Everything that makes audio, on one page. Buttons: <b>← All projects</b>; under <b>1 · Choose projects</b> the search field, <b>Sort</b>, the filters <b>All</b>, <b>FL Studio</b>, <b>Logic</b>, <b>No audio yet</b> and <b>★ Favorites</b>, <b>Select all</b>, <b>Clear</b> and a tick per row (Shift for a range); under <b>2 · What do you want?</b> <b>Whole song · raw</b>, <b>Whole song · with effects</b>, <b>Logic · with plugins</b>, <b>Separate tracks · raw</b>, <b>Separate tracks · with effects</b> (with <b>Select all</b>, <b>Select none</b> and <b>Always leave out</b>) and <b>Stems for another DAW</b>; under <b>3 · Save to</b> <b>Choose a folder…</b>, <b>Open</b> and <b>✕</b>; then the big <b>Render</b> button; and under <b>Queue</b> <b>Show folder</b>, <b>Retry</b> and <b>Stop</b>."
};

function pageInfoKey(view) {
  return `page${view.charAt(0).toUpperCase()}${view.slice(1)}`;
}

for (const [view, text] of Object.entries(PAGE_INTROS)) {
  GUIDE[pageInfoKey(view)] = { title: PAGE_LABELS[view], text };
}

const SIDE_PAGES = { library: "all", render: "render", listen: "relax", shared: "shared", cleanup: "cleanup", maintenance: "maintenance" };

const SHORTCUTS = [
  ["Everywhere", [["/", "Search"], ["j / k", "Move through the list"], ["Enter", "Open the selected row"], ["?", "Keyboard shortcuts"], ["Esc", "Close the panel or player"]]],
  ["Project list", [["Space", "Play / pause the selected project"], ["1 – 9", "Give the label with that number"], ["0", "Remove the label"], ["F", "Favorite"], ["O", "Open in FL Studio or Logic"], ["R", "Show in Finder / Explorer"], ["Double-click", "Open in FL Studio or Logic"], ["Right-click", "Every action for that project"]]],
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
      <button type="button" class="tour-star" id="tourStar" aria-pressed="false" hidden>☆</button>
      <div class="tour-page" id="tourPage" hidden></div>
      <div class="tour-step" id="tourStep"></div>
      <h2 id="tourTitle"></h2>
      <p id="tourText"></p>
      <div class="tour-step-actions" id="tourActions" hidden></div>
      <div class="tour-actions">
        <button type="button" class="btn btn-ghost btn-mini" id="tourSkip">Skip the tour</button>
        <button type="button" class="btn btn-ghost btn-mini" id="tourToManual" hidden>☰ Manual</button>
        <span class="tour-spacer"></span>
        <button type="button" class="btn btn-ghost btn-mini" id="tourBack">Back</button>
        <button type="button" class="btn btn-primary btn-mini" id="tourNext">Next</button>
      </div>
    </div>`;
  document.body.appendChild(layer);
  layer.querySelector("#tourSkip").addEventListener("click", () => endTour(true));
  layer.querySelector("#tourToManual").addEventListener("click", backToManual);
  layer.querySelector("#tourStar").addEventListener("click", () => {
    const step = guideStepAt(guide.step);
    if (step && step.key) toggleManualFavorite(step.key);
  });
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
  // Een stap mag meer dan één doel hebben (het lege canvas als er niets speelt,
  // de speler als er wel iets speelt); het eerste zichtbare element wint.
  const selectors = step.targets || (step.target ? [step.target] : []);
  for (const selector of selectors) {
    const element = document.querySelector(selector);
    if (!element) continue;
    const rect = element.getBoundingClientRect();
    if (!rect.width || !rect.height) continue;
    return element;
  }
  return null;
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
  const fromTour = TOUR
    .filter((step) => (step.page || step.view || "all") === view)
    .filter((step) => !step.center || step.page);
  return [...fromTour, ...(PAGE_STEPS[view] || [])];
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
  if (!seen || seen.right - seen.left < 8 || seen.bottom - seen.top < 8) {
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
  // Bij de uitleg over de ⓘ-knoppen lichten ze allemaal even op.
  document.body.classList.toggle("tour-info-dots", Boolean(step.pulseInfo));
  // Handleiding: eerst het projectpaneel of Instellingen klaarzetten (of dicht).
  if (!settled && (guide.manual || step.drawer || guide.drawerOpened)) guidePrepareManualStep(step);
  // De renderstudio: een project kiezen (en een keuze) zodat er iets te zien is.
  if (!settled && step.render && window.scannerRender) {
    setTimeout(() => window.scannerRender.show(step.render === true ? "" : step.render), 60);
  }
  // De pagina die deze stap nodig heeft, wordt eerst geopend.
  const view = step.view || guide.page || "all";
  const nav = guideViewTarget(view);
  if (!step.settings) {
    if (view === "all") guide.switched = false;
    else if (nav && !nav.classList.contains("active")) guide.switched = true;
    if (!settled && nav && !nav.classList.contains("active")) nav.click();
  }
  const info = step.key ? guideText(step.key) : step;
  layer.querySelector("#tourTitle").textContent = info.title;
  layer.querySelector("#tourText").innerHTML = info.text;
  layer.querySelector("#tourStep").textContent = step.manual
    ? `${step.number} / ${step.chapter.steps.length}`
    : steps.length > 1 ? `${index + 1} / ${steps.length}` : "";
  layer.querySelector("#tourBack").hidden = index === 0;
  layer.querySelector("#tourNext").textContent = index === steps.length - 1 ? "Done" : "Next";
  // Per pagina: laat zien op welke pagina deze stap thuishoort.
  const pageView = guide.page || step.page || step.view || (step.center ? "" : "all");
  const pageEl = layer.querySelector("#tourPage");
  if (step.manual) {
    // In de handleiding: het hoofdstuk, met zijn nummer.
    pageEl.innerHTML = `${MANUAL.indexOf(step.chapter) + 1} · <span>${step.chapter.title}</span>`;
  } else {
    pageEl.textContent = pageView && !guide.onboarding ? PAGE_LABELS[pageView] || "" : "";
  }
  pageEl.hidden = !pageEl.textContent;
  layer.querySelector("#tourSkip").textContent = guide.manual ? "Close" : guide.onboarding ? "Later" : "Skip the tour";
  layer.querySelector("#tourSkip").hidden = Boolean(guide.onboarding);
  layer.querySelector("#tourToManual").hidden = !guide.manual;
  layer.querySelector("#tourStar").hidden = !guide.manual;
  layer.querySelector("#tourNext").hidden = Boolean(guide.onboarding);
  if (guide.manual) guideManualStar();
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
  if (window.dawscannerI18n) window.dawscannerI18n.translate(layer);

  guidePosition(index);
}

function startTour() {
  const layer = guideLayer();
  // De rondleiding hoort bij de lijst: daar staat alles waar hij naar wijst.
  const all = document.querySelector('.side-item[data-view="all"]');
  if (all && !all.classList.contains("active")) all.click();
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  const pop = document.getElementById("infoPop");
  if (pop) pop.hidden = true;
  guide.steps = null;
  guide.page = null;
  guide.manual = false;
  guide.onboarding = false;
  guide.active = true;
  guide.step = 0;
  layer.hidden = false;
  document.body.classList.add("tour-open");
  // In een smal venster staat het menu ingeklapt; de rondleiding wijst er
  // naar, dus klap het open zolang de rondleiding loopt.
  guide.openedMenu = false;
  const menuBtn = document.getElementById("menuBtn");
  if (menuBtn && menuBtn.offsetParent && !document.body.classList.contains("menu-open")) {
    document.body.classList.add("menu-open");
    guide.openedMenu = true;
  }
  setTimeout(() => showTourStep(0), 150);
}

/* Eén pagina uitlichten: de ⓘ op die pagina start dit. De stappen zijn
   dezelfde als in de grote tour, maar alleen die van deze pagina. */
function startPageTour(view) {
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
  guide.steps = [{ center: true, key: pageInfoKey(view), view }, ...steps];
  guide.page = view;
  guide.manual = false;
  guide.onboarding = false;
  guide.switched = switching;
  guide.active = true;
  guide.step = 0;
  layer.hidden = false;
  document.body.classList.add("tour-open");
  setTimeout(() => showTourStep(0), switching ? 300 : 120);
}

function endTour(remember) {
  const wasPage = Boolean(guide.page) || Boolean(guide.manual);
  guideHideDrawer();
  if (guide.manual) guideHost(document.body);
  guide.manual = false;
  guide.onboarding = false;
  guide.active = false;
  guide.steps = null;
  guide.page = null;
  document.body.classList.remove("tour-info-dots");
  if (guide.openedMenu) {
    document.body.classList.remove("menu-open");
    guide.openedMenu = false;
  }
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
  maintenancePage: "maintenance",
  releasesPage: "releases", syncedPage: "synced", musicPage: "music",
  sharedPage: "shared", relaxPage: "relax", insightsPage: "insights", renderPage: "render",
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
  if (window.dawscannerI18n) window.dawscannerI18n.translate(button);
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

/* ------------------------------------------------------------ handleiding */

/* De handleiding: elke stap van DAWScanner, per hoofdstuk, in Instellingen →
   Handleiding. Een klik op een stap laat hem zien in de app zelf (dezelfde
   kaart als de rondleiding), met Volgende en Terug door de rest van het
   hoofdstuk. De rondleiding bij de eerste start blijft zoals hij is.

   Een stap kan een pagina openen (view), het eerste project in het
   projectpaneel met een tabblad (drawer) of Instellingen op een tabblad
   (settings). Het project wordt alleen bekeken: niets eraan verandert. */
const MANUAL = [
  { id: "start", title: "Getting started", steps: [
    { center: true, key: "local" },
    { target: "#scanBtn", key: "scan" },
    { target: ".sidebar", key: "infoDots", pulseInfo: true },
    { center: true, key: "shortcuts" },
  ] },
  { id: "library", title: "Your library", steps: [
    { target: '[data-help="library"]', key: "library" },
    { target: "#tableShell", key: "list" },
    { targets: ["#tableShell tbody tr", "#tableShell"], key: "quick" },
    { target: "#versionsBtn", key: "versions" },
    { targets: ["#tableShell th.col-key", "#tableShell"], key: "keys" },
    { target: ".search-wrap", key: "search" },
    { target: ".result-tools", key: "listTools" },
    { target: "#labelbar", key: "labels" },
    { target: "#filtersToggle", key: "filters" },
    { target: "#tableShell [data-select-all]", key: "selectionManual" },
    { target: "#resultCount", key: "favorites", view: "favorites" },
    { target: "#folderSizesBtn", key: "folders", view: "folders" },
    { target: "#albumSearch", key: "albums", view: "albums" },
    { target: "#insightsBody", key: "insights", view: "insights" },
  ] },
  { id: "project", title: "One project", steps: [
    { target: "#drawer .drawer-head", key: "projectOpen", drawer: "overview" },
    { target: "#drawerBody .drawer-label", key: "projectOverview", drawer: "overview" },
    { target: "#drawerBody .drawer-notes", key: "projectNotes", drawer: "overview" },
    { target: "#drawerBody .credits-block", key: "projectCredits", drawer: "overview" },
    { target: "#drawerBody .player-block", key: "projectPlay", drawer: "play" },
    { target: "#drawerBody .audio-block", key: "projectRender", drawer: "play" },
    { target: "#drawerBody .moments-block", key: "projectMoments", drawer: "play" },
    { target: '#drawerBody [data-action="studio"]', key: "tracks", drawer: "play" },
    { target: '#drawerBody [data-action="session"]', key: "stems", drawer: "play" },
    { target: '#drawerBody [data-drawer-pane="samples"]', key: "projectSamples", drawer: "samples" },
    { target: '#drawerBody [data-drawer-pane="share"]', key: "projectShare", drawer: "share" },
  ] },
  { id: "render", title: "Rendering", steps: [
    { target: '[data-help="render"]', key: "renderStudio" },
    { target: "#renderPickCard", key: "renderPick", view: "render", render: true },
    { target: "#renderWhatCard", key: "renderOptions", view: "render", render: true },
    { targets: ["#renderTracksBox", '[data-render-option="tracks"]'], key: "renderTracksPage", view: "render", render: "tracks" },
    { target: '[data-render-option="instrumental"]', key: "renderMix", view: "render", render: true },
    { target: "#renderOptions", key: "renderHow", view: "render", render: true },
    { target: "#renderDestBox", key: "renderDest", view: "render" },
    { target: "#renderQueueCard", key: "renderQueue", view: "render" },
    { target: "#renderQueueCard", key: "renderCheck", view: "render" },
    { target: "#renderMissingBtn", key: "renderMenu" },
  ] },
  { id: "listen", title: "Listen & judge", steps: [
    { target: '[data-help="listen"]', key: "listen" },
    { target: "#reviewBtn", key: "review" },
    { targets: ['#rows [data-action="play"]', "#tableShell"], key: "players" },
    { targets: ["#relaxIdle", "#relaxStage"], key: "shuffleIdle", view: "relax" },
    { targets: [".relax-controls", "#relaxStage", "#relaxIdle"], key: "shuffleControls", view: "relax" },
  ] },
  { id: "share", title: "Share & receive", steps: [
    { target: "#contactBookBtn", key: "contactBook" },
    { target: "#receiveBtn", key: "shared", view: "shared" },
    { target: "#sharedExportFolder", key: "sharedExport", view: "shared" },
    { targets: ["#peerLibrary", "#sharedPeer"], key: "sharedPeer", view: "shared" },
    { target: ".shared-tools", key: "sharedViews", view: "shared" },
    { targets: ["#sharedFilters", ".shared-tools"], key: "sharedFilters", view: "shared" },
    { target: "#sharedSent", key: "sharedSent", view: "shared" },
    { targets: ['#rows [data-action="share"]', "#tableShell"], key: "send" },
    { targets: ['#drawerBody [data-action="wetransfer"]', '#drawerBody [data-drawer-pane="share"]'], key: "sendWeTransfer", drawer: "share" },
    { targets: ["#bulkBeatpack", "#tableShell"], key: "beatpack" },
    { center: true, key: "feedbackImport" },
    { target: "#contactBookBtn", key: "artists" },
    { target: "#sharedPeer", key: "together", view: "shared" },
    { target: "#syncedSearch", key: "synced", view: "synced" },
  ] },
  { id: "music", title: "Music & releases", steps: [
    { target: "#musicNewBtn", key: "music", view: "music" },
    { target: "#musicShareBtn", key: "musicHeader", view: "music" },
    { target: ".music-tabs", key: "musicTabs", view: "music" },
    { target: "#musicEditor", key: "musicEditor", view: "music" },
    { targets: ["#musicPlayerBar", "#musicEditor", ".music-tabs"], key: "musicPlayer", view: "music" },
    { target: "#releaseCalendar", key: "releases", view: "releases" },
    { target: "#releaseNew", key: "distribution", view: "releases" },
  ] },
  { id: "cleanup", title: "Clean up", steps: [
    { target: '[data-help="cleanup"]', key: "cleanup" },
    { target: "#tableShell", key: "missing", view: "missing" },
    { targets: ["#samplesBtn", "#tableShell"], key: "samplesAuto", view: "missing" },
    { target: "#duplicatesPage .dup-hero", key: "duplicates", view: "duplicates" },
    { target: "#cleanupScanBtn", key: "unused", view: "cleanup" },
    { target: "#audioScanBtn", key: "audio", view: "audio" },
    { target: "#soundsScanBtn", key: "sounds", view: "sounds" },
  ] },
  { id: "settings", title: "Settings", steps: [
    { target: "#settingsBtn", key: "settings" },
    { target: "#settingsTabFolders", key: "setFolders", settings: "folders" },
    { target: "#settingsTabScanning", key: "setScanning", settings: "scanning" },
    { target: "#settingsTabSharing", key: "setSharing", settings: "sharing" },
    { target: "#settingsTabPlugins", key: "setPlugins", settings: "plugins" },
    { target: "#settingsTabAppearance", key: "setAppearance", settings: "appearance" },
    { target: "#settingsTabBackups", key: "setBackups", settings: "backups" },
  ] },
];

/* Alle stappen achter elkaar, elk met zijn hoofdstuk erbij. */
const MANUAL_STEPS = MANUAL.flatMap((chapter) =>
  chapter.steps.map((step, index) => ({ ...step, chapter, number: index + 1, manual: true })));

function manualFavorites() {
  return (typeof state !== "undefined" && Array.isArray(state.manualFavorites)) ? state.manualFavorites : [];
}

function saveManualFavorites(keys) {
  if (typeof state !== "undefined") state.manualFavorites = keys;
  renderManual();
  api("/api/settings", { method: "PUT", body: { manual_favorites: keys } })
    .catch((error) => toast(error.message, "error"));
}

function toggleManualFavorite(key) {
  const keys = manualFavorites().slice();
  const at = keys.indexOf(key);
  if (at >= 0) keys.splice(at, 1);
  else keys.push(key);
  saveManualFavorites(keys);
  if (guide.active && guide.manual) guideManualStar();
}

/* De eerste zin van een uitleg als korte omschrijving in de lijst. */
function manualSnippet(html) {
  const holder = document.createElement("div");
  holder.innerHTML = html;
  const text = holder.textContent.replace(/\s+/g, " ").trim();
  const first = text.split(/(?<=[.!])\s/)[0];
  return first.length > 140 ? `${first.slice(0, 137)}…` : first;
}

function manualTranslate(text, markup) {
  const i18n = window.dawscannerI18n;
  if (!i18n) return text;
  return markup ? (i18n.html ? i18n.html(text) : text) : i18n.t(text);
}

function manualRow(step, index) {
  const english = guideText(step.key);
  const info = { title: manualTranslate(english.title), text: manualTranslate(english.text, true) };
  const starred = manualFavorites().includes(step.key);
  return `<li class="manual-item">
      <button type="button" class="manual-jump" data-manual-step="${index}">
        <span class="manual-title">${info.title}</span>
        <span class="manual-snippet">${manualSnippet(info.text)}</span>
      </button>
      <button type="button" class="manual-star${starred ? " on" : ""}" data-manual-star="${step.key}"
        aria-pressed="${starred}" title="${starred ? "Remove from favorites" : "Add to favorites"}"
        aria-label="${starred ? "Remove from favorites" : "Add to favorites"}">${starred ? "★" : "☆"}</button>
    </li>`;
}

function renderManual() {
  const list = document.getElementById("manualList");
  if (!list) return;
  const search = document.getElementById("manualSearch");
  const query = (search ? search.value : "").trim().toLowerCase();
  const matches = (step) => {
    if (!query) return true;
    const info = guideText(step.key);
    const plain = `${info.title} ${info.text} ${manualTranslate(info.title)} ${manualTranslate(info.text, true)}`
      .replace(/<[^>]+>/g, " ").toLowerCase();
    return plain.includes(query);
  };
  const favorites = manualFavorites()
    .map((key) => MANUAL_STEPS.findIndex((step) => step.key === key))
    .filter((index) => index >= 0 && matches(MANUAL_STEPS[index]));
  const parts = [];
  parts.push(`<section class="manual-group manual-favs"><h3>★ <span>Favorites</span></h3>${favorites.length
    ? `<ol class="manual-steps">${favorites.map((index) => manualRow(MANUAL_STEPS[index], index)).join("")}</ol>`
    : `<p class="hint">${query ? "No favorite matches this search." : "No favorites yet. Click ☆ next to a step to keep it here."}</p>`}</section>`);
  let shown = 0;
  MANUAL.forEach((chapter, number) => {
    const rows = MANUAL_STEPS
      .map((step, index) => ({ step, index }))
      .filter(({ step }) => step.chapter === chapter && matches(step));
    if (!rows.length) return;
    shown += rows.length;
    parts.push(`<section class="manual-group"><h3><span class="manual-num">${number + 1}</span> <span>${chapter.title}</span></h3>
      <ol class="manual-steps">${rows.map(({ step, index }) => manualRow(step, index)).join("")}</ol></section>`);
  });
  if (!shown) parts.push('<p class="hint">Nothing in the manual matches this search.</p>');
  list.innerHTML = parts.join("");
  if (window.dawscannerI18n) window.dawscannerI18n.translate(list);
}

/* Het eerste project uit de lijst in het projectpaneel, alleen om te bekijken:
   dezelfde gegevens als bij een klik, maar zonder dat het als "geopend" telt. */
function guideShowDrawer(tab) {
  if (typeof state === "undefined") return;
  if (state.drawerId && document.body.classList.contains("drawer-open")) {
    if (typeof showDrawerTab === "function") showDrawerTab(tab);
    return;
  }
  const items = state.items || [];
  const project = items.find((item) => item.kind !== "logic") || items[0];
  if (!project) return;
  if (guide.drawerTabBefore === undefined) guide.drawerTabBefore = state.drawerTab;
  guide.drawerOpened = true;
  state.drawerTab = tab;
  api(`/api/projects/${project.id}`).then((detail) => {
    if (!guide.active || !detail) return;
    showProjectDrawer(detail);
    showDrawerTab(tab);
  }).catch(() => {});
}

function guideHideDrawer() {
  if (!guide.drawerOpened) return;
  guide.drawerOpened = false;
  if (typeof closeDrawer === "function" && document.body.classList.contains("drawer-open")) closeDrawer();
  if (guide.drawerTabBefore !== undefined && typeof state !== "undefined") state.drawerTab = guide.drawerTabBefore;
  guide.drawerTabBefore = undefined;
}

/* Instellingen is een modaal venster (de bovenste laag van de pagina); de kaart
   gaat er tijdelijk in mee, anders valt hij erachter. */
function guideHost(element) {
  const layer = guideLayer();
  if (layer.parentElement !== element) element.appendChild(layer);
}

function guideShowSettings(tab) {
  const dialog = document.getElementById("settingsDialog");
  if (!dialog) return;
  if (!dialog.open) {
    if (guide.settingsTabBefore === undefined && typeof state !== "undefined") guide.settingsTabBefore = state.settingsTab;
    openSettings(tab);
  } else {
    selectSettingsTab(tab);
  }
  guideHost(dialog);
}

function guideHideSettings() {
  const dialog = document.getElementById("settingsDialog");
  guideHost(document.body);
  if (dialog && dialog.open) dialog.close();
  if (guide.settingsTabBefore !== undefined && typeof state !== "undefined") state.settingsTab = guide.settingsTabBefore;
  guide.settingsTabBefore = undefined;
}

/* Wat een handleidingstap nodig heeft: projectpaneel en/of Instellingen. */
function guidePrepareManualStep(step) {
  if (step.drawer) guideShowDrawer(step.drawer);
  else guideHideDrawer();
  if (step.settings) guideShowSettings(step.settings);
  else guideHideSettings();
}

function guideManualStar() {
  const star = guideLayer().querySelector("#tourStar");
  const step = guideStepAt(guide.step);
  if (!star || !step) return;
  const on = manualFavorites().includes(step.key);
  star.textContent = on ? "★" : "☆";
  star.classList.toggle("on", on);
  star.setAttribute("aria-pressed", String(on));
  star.title = on ? "Remove from favorites" : "Add to favorites";
  star.setAttribute("aria-label", star.title);
  if (window.dawscannerI18n) window.dawscannerI18n.translate(star);
}

/* Spring vanuit de lijst naar één stap. */
function startManual(index = 0) {
  const layer = guideLayer();
  const pop = document.getElementById("infoPop");
  if (pop) pop.hidden = true;
  for (const dialog of document.querySelectorAll("dialog[open]")) {
    if (dialog.id !== "settingsDialog") dialog.close();
  }
  guide.steps = MANUAL_STEPS;
  guide.page = null;
  guide.manual = true;
  guide.switched = false;
  guide.active = true;
  guide.step = Math.max(0, Math.min(MANUAL_STEPS.length - 1, index));
  layer.hidden = false;
  document.body.classList.add("tour-open");
  showTourStep(guide.step);
}

/* Terug naar de lijst, op de plek waar je was. */
function backToManual() {
  const key = guideStepAt(guide.step) && guideStepAt(guide.step).key;
  endTour(false);
  openSettings("manual");
  setTimeout(() => {
    const row = key && document.querySelector(`#manualList [data-manual-star="${key}"]`);
    if (row) row.closest(".manual-item").scrollIntoView({ block: "center" });
  }, 60);
}

function initManual() {
  const list = document.getElementById("manualList");
  if (list) {
    list.addEventListener("click", (event) => {
      const star = event.target.closest("[data-manual-star]");
      if (star) {
        event.preventDefault();
        toggleManualFavorite(star.dataset.manualStar);
        return;
      }
      const jump = event.target.closest("[data-manual-step]");
      if (jump) {
        event.preventDefault();
        startManual(Number(jump.dataset.manualStep));
      }
    });
  }
  document.getElementById("manualSearch")?.addEventListener("input", renderManual);
  document.getElementById("manualOpenBtn")?.addEventListener("click", () => selectSettingsTab("manual"));
}

/* ------------------------------------------------------------ eerste start */

/* De eerste keer: geen lange rondleiding die je overvalt, maar één kaart die
   zegt waar alles staat — de rondleiding nu, of de handleiding wanneer je wilt. */
const ONBOARDING = [{
  center: true, key: "onboarding", actions: [
    { label: "Take the tour", primary: true, run: () => { endTour(true); startTour(); } },
    { label: "Open the manual", run: () => { endTour(true); openSettings("manual"); } },
    { label: "Later", run: () => endTour(true) },
  ],
}];

function startOnboarding() {
  const layer = guideLayer();
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  guide.steps = ONBOARDING;
  guide.page = null;
  guide.manual = false;
  guide.onboarding = true;
  guide.switched = false;
  guide.active = true;
  guide.step = 0;
  layer.hidden = false;
  document.body.classList.add("tour-open");
  setTimeout(() => showTourStep(0), 150);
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
  if (window.dawscannerI18n) window.dawscannerI18n.translate(pop);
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
    if (window.dawscannerI18n) window.dawscannerI18n.translate(dialog);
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
    maintenancePage: ["cleanup", "maintenance"],
    musicPage: ["music", "music"], releasesPage: ["releases", "releases"],
    insightsPage: ["insights", "insights"], sharedPage: ["shared", "shared"], syncedPage: ["shared", "synced"],
    renderPage: ["renderStudio", "render"] };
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
  initManual();
  document.getElementById("shortcutsBtn")?.addEventListener("click", showShortcuts);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "?" || guide.active) return;
    const active = document.activeElement;
    if (active && (active.tagName === "TEXTAREA" || active.tagName === "SELECT"
      || (active.tagName === "INPUT" && !/^(range|checkbox|radio|button)$/i.test(active.type || "")))) return;
    event.preventDefault();
    showShortcuts();
  });
}

window.scannerGuide = { start: startTour, page: startPageTour, end: endTour, info: showInfo, shortcuts: showShortcuts,
  texts: GUIDE, manual: startManual, renderManual, onboard: startOnboarding, manualSteps: MANUAL_STEPS };
initGuide();
