/* FLP Scanner frontend - no build step, no dependencies. */
"use strict";

const PAGE_SIZE = 50;

const COLUMN_DEFS = [
  { key: "name", label: "Project", locked: true },
  { key: "bpm", label: "BPM" },
  { key: "plugins", label: "Plugins" },
  { key: "cat", label: "Category" },
  { key: "samples", label: "Samples" },
  { key: "size", label: "Size" },
  { key: "date", label: "Modified" },
];
const COLUMNS_KEY = "flpScanner.columns";
// Grenzen voor het slepen van een kolombreedte; de standaardbreedte staat in
// style.css, zodat die ook per schermbreedte kan meeschalen.
const COLUMN_WIDTH_MIN = 48;
const COLUMN_WIDTH_MAX = 620;
const NAME_MIN_WIDTH = 160;
const AUTOSAVE_KEY = "flpScanner.hideAutosaves";
const GROUP_KEY = "flpScanner.groupCategories";

// Kop van een kolom -> sorteersleutel voor de server en de standaardrichting.
const SORT_KEYS = {
  name: { sort: "title", dir: "asc" },
  bpm: { sort: "bpm", dir: "desc" },
  plugins: { sort: "plugins", dir: "desc" },
  cat: { sort: "category", dir: "asc" },
  samples: { sort: "samples", dir: "desc" },
  size: { sort: "size", dir: "desc" },
  date: { sort: "recent", dir: "desc" },
};

const state = {
  columns: loadColumns(),
  hideAutosaves: loadAutosavePref(),
  groupCategories: loadGroupPref(),
  collapsedCats: new Set(),
  q: "",
  view: "all",
  category: "",
  plugin: "",
  collection: "",
  bpmMin: "",
  bpmMax: "",
  sort: "recent",
  sortDir: "",
  page: 0,
  total: 0,
  items: [],
  stats: null,
  roots: [],
  sampleRoots: [],
  mappings: [],
  indexSamples: true,
  scanSpeed: 1,
  exportDir: "",
  contacts: [],
  contactEdits: [],
  contactRemoved: [],
  // Wat er per project in de zip gaat; .flp en render standaard, samples niet.
  zipByProject: {},
  lastExport: null,
  mail: { projectId: null, project: null, contactId: "" },
  nativePicker: false,
  onboarded: false,
  setupMode: false,
  setupPickerOffered: false,
  index: null,
  dupPage: 0,
  dupTotal: 0,
  dupGroups: [],
  dupSummary: null,
  labels: [],
  unlabeled: 0,
  labelFilter: "",
  labelRemoved: [],
  folderPage: 0,
  folderTotal: 0,
  folderPageSize: 25,
  folderSort: "size",
  folders: [],
  folderSummary: null,
  folderMeasured: false,
  albumPage: 0,
  albumTotal: 0,
  albumPageSize: 20,
  albumSort: "recent",
  albumQuery: "",
  albums: [],
  albumSummary: null,
  audioPage: 0,
  audioTotal: 0,
  audioPageSize: 50,
  audioMin: 90,
  audioItems: [],
  audioSummary: null,
  audio: null,
  cleanup: null,
  cleanupSelected: new Set(),
  cleanupTimer: null,
  cleanupQuery: "",
  cleanupMinSize: 0,
  cleanupSort: "size",
  cleanupGroup: true,
  cleanupCollapsed: new Set(),
  sounds: null,
  soundFull: {},
  drawerProject: null,
  selected: new Set(),
  selectAnchor: null,
  dragPayload: null,
  pendingTriage: null,
  scan: null,
  baseScan: null,
  wasScanning: false,
  justFinished: false,
  liveSignature: "",
  liveDirty: false,
  liveAt: 0,
  drawerId: null,
  facets: { categories: [], plugins: [], collections: [], lists: [] },
  lists: [],
  list: "",
  missingOnly: false,
  lastSampleFolder: "",
  pollTimer: null,
  hideTimer: null,
};

const $ = (id) => document.getElementById(id);
const els = {
  homeBtn: $("homeBtn"),
  search: $("search"),
  clearSearch: $("clearSearch"),
  searchSuggest: $("searchSuggest"),
  samplesBtn: $("samplesBtn"),
  samplesOpenBtn: $("samplesOpenBtn"),
  samplesDialog: $("samplesDialog"),
  samplesClose: $("samplesClose"),
  samplesDone: $("samplesDone"),
  samplesSummary: $("samplesSummary"),
  samplesSearch: $("samplesSearch"),
  samplesList: $("samplesList"),
  samplesEmpty: $("samplesEmpty"),
  samplesLinkAll: $("samplesLinkAll"),
  backupNowBtn: $("backupNowBtn"),
  accessList: $("accessList"),
  accessRecheck: $("accessRecheck"),
  backupList: $("backupList"),
  backupsInfo: $("backupsInfo"),
  sort: $("sort"),
  scanBtn: $("scanBtn"),
  settingsBtn: $("settingsBtn"),
  scanbar: $("scanbar"),
  scanFill: $("scanFill"),
  scanPhase: $("scanPhase"),
  scanCounts: $("scanCounts"),
  scanStop: $("scanStop"),
  scanReconnect: $("scanReconnect"),
  scanDismiss: $("scanDismissHint"),
  rows: $("rows"),
  tableHead: $("tableHead"),
  columnsBtn: $("columnsBtn"),
  autosaveBtn: $("autosaveBtn"),
  groupCatsBtn: $("groupCatsBtn"),
  collapseCatsBtn: $("collapseCatsBtn"),
  reviewBtn: $("reviewBtn"),
  reviewMode: $("reviewMode"),
  reviewScope: $("reviewScope"),
  reviewShell: $("reviewShell"),
  reviewList: $("reviewList"),
  reviewListToggle: $("reviewListToggle"),
  reviewSearch: $("reviewSearch"),
  reviewListCount: $("reviewListCount"),
  reviewItems: $("reviewItems"),
  reviewBody: $("reviewBody"),
  reviewPos: $("reviewPos"),
  reviewTotal: $("reviewTotal"),
  reviewClose: $("reviewClose"),
  reviewSkip: $("reviewSkip"),
  bulkBar: $("bulkBar"),
  bulkCount: $("bulkCount"),
  bulkLabels: $("bulkLabels"),
  bulkFav: $("bulkFav"),
  bulkClear: $("bulkClear"),
  columnsDialog: $("columnsDialog"),
  columnList: $("columnList"),
  columnsClose: $("columnsClose"),
  columnsDone: $("columnsDone"),
  columnsReset: $("columnsReset"),
  empty: $("emptyState"),
  loading: $("loading"),
  tableShell: $("tableShell"),
  mainPager: $("mainPager"),
  duplicatesPage: $("duplicatesPage"),
  dupSummary: $("dupSummary"),
  dupGroups: $("dupGroups"),
  dupEmpty: $("dupEmpty"),
  dupPager: $("dupPager"),
  dupPrev: $("dupPrev"),
  dupNext: $("dupNext"),
  dupPageInfo: $("dupPageInfo"),
  dupBack: $("dupBack"),
  labelbar: $("labelbar"),
  foldersPage: $("foldersPage"),
  folderSummary: $("folderSummary"),
  folderSort: $("folderSort"),
  folderSizesBtn: $("folderSizesBtn"),
  themesBtn: $("themesBtn"),
  themesDialog: $("themesDialog"),
  themesClose: $("themesClose"),
  themesDone: $("themesDone"),
  themeGrid: $("themeGrid"),
  surfaceModes: $("surfaceModes"),
  surfaceHint: $("surfaceHint"),
  themeHue: $("themeHue"),
  themeHueLabel: $("themeHueLabel"),
  themeDark: $("themeDark"),
  themeLight: $("themeLight"),
  themePreview: $("themePreview"),
  themeName: $("themeName"),
  themeSave: $("themeSave"),
  themeRandom: $("themeRandom"),
  themeSavedNote: $("themeSavedNote"),
  compactIndexBtn: $("compactIndexBtn"),
  exportBackupBtn: $("exportBackupBtn"),
  importBackupBtn: $("importBackupBtn"),
  importBackupFile: $("importBackupFile"),
  folderBack: $("folderBack"),
  folderHint: $("folderHint"),
  folderList: $("folderList"),
  folderEmpty: $("folderEmpty"),
  folderPager: $("folderPager"),
  folderPrev: $("folderPrev"),
  folderNext: $("folderNext"),
  folderPageInfo: $("folderPageInfo"),
  countFolders: $("countFolders"),
  albumsPage: $("albumsPage"),
  albumSummary: $("albumSummary"),
  albumSort: $("albumSort"),
  albumSearch: $("albumSearch"),
  albumList: $("albumList"),
  albumEmpty: $("albumEmpty"),
  albumPager: $("albumPager"),
  albumPrev: $("albumPrev"),
  albumNext: $("albumNext"),
  albumPageInfo: $("albumPageInfo"),
  albumBack: $("albumBack"),
  countAlbums: $("countAlbums"),
  audioPage: $("audioPage"),
  audioSummary: $("audioSummary"),
  audioMin: $("audioMin"),
  audioMinLabel: $("audioMinLabel"),
  audioMinHint: $("audioMinHint"),
  audioHint: $("audioHint"),
  audioList: $("audioList"),
  cleanupPage: $("cleanupPage"),
  cleanupScanBtn: $("cleanupScanBtn"),
  cleanupBack: $("cleanupBack"),
  cleanupSummary: $("cleanupSummary"),
  cleanupProgress: $("cleanupProgress"),
  cleanupFill: $("cleanupFill"),
  cleanupPhase: $("cleanupPhase"),
  cleanupHint: $("cleanupHint"),
  cleanupActions: $("cleanupActions"),
  cleanupSelected: $("cleanupSelected"),
  cleanupSelectAll: $("cleanupSelectAll"),
  cleanupTrashBtn: $("cleanupTrashBtn"),
  cleanupList: $("cleanupList"),
  cleanupEmpty: $("cleanupEmpty"),
  cleanupStats: $("cleanupStats"),
  cleanupToolbar: $("cleanupToolbar"),
  cleanupQuery: $("cleanupQuery"),
  cleanupMinSize: $("cleanupMinSize"),
  cleanupSort: $("cleanupSort"),
  cleanupGroup: $("cleanupGroup"),
  cleanupErrors: $("cleanupErrors"),
  trashSection: $("trashSection"),
  trashSummary: $("trashSummary"),
  trashEmptyBtn: $("trashEmptyBtn"),
  trashList: $("trashList"),
  audioEmpty: $("audioEmpty"),
  audioPager: $("audioPager"),
  audioPrev: $("audioPrev"),
  audioNext: $("audioNext"),
  audioPageInfo: $("audioPageInfo"),
  audioScanBtn: $("audioScanBtn"),
  audioBack: $("audioBack"),
  countAudio: $("countAudio"),
  soundsPage: $("soundsPage"),
  soundsList: $("soundsList"),
  soundsEmpty: $("soundsEmpty"),
  soundsSummary: $("soundsSummary"),
  soundsHint: $("soundsHint"),
  soundsScanBtn: $("soundsScanBtn"),
  soundsBack: $("soundsBack"),
  countSounds: $("countSounds"),
  relaxPage: $("relaxPage"),
  relaxIdle: $("relaxIdle"),
  relaxIdleHint: $("relaxIdleHint"),
  relaxStart: $("relaxStart"),
  relaxAutoIdle: $("relaxAutoIdle"),
  relaxStage: $("relaxStage"),
  relaxKind: $("relaxKind"),
  relaxTitle: $("relaxTitle"),
  relaxPath: $("relaxPath"),
  relaxMeta: $("relaxMeta"),
  relaxPlayer: $("relaxPlayer"),
  relaxRenderBlock: $("relaxRenderBlock"),
  relaxRenderLabel: $("relaxRenderLabel"),
  relaxRenderName: $("relaxRenderName"),
  relaxAudio: $("relaxAudio"),
  relaxHint: $("relaxHint"),
  relaxEq: $("relaxEq"),
  relaxEqCount: $("relaxEqCount"),
  relaxEqBands: $("relaxEqBands"),
  relaxEqGain: $("relaxEqGain"),
  relaxEqGainOut: $("relaxEqGainOut"),
  relaxBass: $("relaxBass"),
  relaxEqReset: $("relaxEqReset"),
  relaxEqSaved: $("relaxEqSaved"),
  relaxNext: $("relaxNext"),
  relaxStop: $("relaxStop"),
  relaxAutoLive: $("relaxAutoLive"),
  relaxBack: $("relaxBack"),
  resultbar: document.querySelector(".resultbar"),
  renderDialog: $("renderDialog"),
  renderTitle: $("renderTitle"),
  renderPath: $("renderPath"),
  renderPick: $("renderPick"),
  renderError: $("renderError"),
  renderSave: $("renderSave"),
  renderCancel: $("renderCancel"),
  renderUnlink: $("renderUnlink"),
  renderClose: $("renderClose"),
  triageDialog: $("triageDialog"),
  triageTitle: $("triageTitle"),
  triageReason: $("triageReason"),
  triageChoices: $("triageChoices"),
  triageLater: $("triageLater"),
  labelsDialog: $("labelsDialog"),
  labelRows: $("labelRows"),
  labelAdd: $("labelAdd"),
  labelError: $("labelError"),
  labelsSave: $("labelsSave"),
  labelsCancel: $("labelsCancel"),
  labelsClose: $("labelsClose"),
  resultCount: $("resultCount"),
  filterSummary: $("filterSummary"),
  activeFilters: $("activeFilters"),
  collections: $("collections"),
  lists: $("lists"),
  newListBtn: $("newListBtn"),
  listDialog: $("listDialog"),
  listForm: $("listForm"),
  listName: $("listName"),
  listError: $("listError"),
  relaxOpen: $("relaxOpen"),
  relaxFav: $("relaxFav"),
  relaxList: $("relaxList"),
  categories: $("categories"),
  plugins: $("plugins"),
  countAll: $("countAll"),
  countFav: $("countFav"),
  countMissing: $("countMissing"),
  countDup: $("countDup"),
  statTotal: $("statTotal"),
  statSize: $("statSize"),
  statScan: $("statScan"),
  bpmMin: $("bpmMin"),
  bpmMax: $("bpmMax"),
  prevPage: $("prevPage"),
  nextPage: $("nextPage"),
  pageInfo: $("pageInfo"),
  drawer: $("drawer"),
  drawerScrim: $("drawerScrim"),
  drawerTitle: $("drawerTitle"),
  drawerKind: $("drawerKind"),
  drawerBody: $("drawerBody"),
  exportDirInput: $("exportDirInput"),
  contactsOpenBtn: $("contactsOpenBtn"),
  contactsDialog: $("contactsDialog"),
  contactsClose: $("contactsClose"),
  contactsCancel: $("contactsCancel"),
  contactsSave: $("contactsSave"),
  contactsVcf: $("contactsVcf"),
  contactRows: $("contactRows"),
  contactAdd: $("contactAdd"),
  contactError: $("contactError"),
  mailDialog: $("mailDialog"),
  mailClose: $("mailClose"),
  mailCancel: $("mailCancel"),
  mailContact: $("mailContact"),
  mailSubject: $("mailSubject"),
  mailBody: $("mailBody"),
  mailZip: $("mailZip"),
  mailStatus: $("mailStatus"),
  mailCopy: $("mailCopy"),
  mailGo: $("mailGo"),
  drawerFav: $("drawerFav"),
  drawerClose: $("drawerClose"),
  playerBar: $("playerBar"),
  playerAudio: $("playerAudio"),
  playerTitle: $("playerTitle"),
  playerClose: $("playerClose"),
  settingsDialog: $("settingsDialog"),
  settingsForm: $("settingsForm"),
  settingsTitle: $("settingsTitle"),
  setupIntro: $("setupIntro"),
  saveSettings: $("saveSettings"),
  rootsInput: $("rootsInput"),
  sampleRootsInput: $("sampleRootsInput"),
  mappingsInput: $("mappingsInput"),
  indexSamplesInput: $("indexSamplesInput"),
  settingsError: $("settingsError"),
  indexInfo: $("indexInfo"),
  browserDialog: $("browserDialog"),
  pickerTargetLabel: $("pickerTargetLabel"),
  pickerPath: $("pickerPath"),
  pickerUp: $("pickerUp"),
  pickerGo: $("pickerGo"),
  pickerShortcuts: $("pickerShortcuts"),
  pickerStatus: $("pickerStatus"),
  pickerList: $("pickerList"),
  pickerEmpty: $("pickerEmpty"),
  pickerMeta: $("pickerMeta"),
  pickerChoose: $("pickerChoose"),
  pickerCancel: $("pickerCancel"),
  pickerClose: $("pickerClose"),
  pickerNative: $("pickerNative"),
  toast: $("toast"),
};

/* ------------------------------------------------------------------ utils */

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function debounce(fn, wait) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

function fmtBytes(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = Number(bytes);
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const digits = value >= 100 || unit === 0 ? 0 : value >= 10 ? 1 : 2;
  return `${value.toFixed(digits).replace(".", ",")} ${units[unit]}`;
}

function fmtBpm(bpm) {
  if (bpm === null || bpm === undefined) return "—";
  const value = Number(bpm);
  return Number.isInteger(value) ? String(value) : value.toFixed(2).replace(/0$/, "").replace(".", ",");
}

function fmtDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return "—";
  const total = Math.max(0, Math.round(Number(seconds)));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours) return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  return `${minutes}:${String(secs).padStart(2, "0")}`;
}

function fmtDate(epoch) {
  if (!epoch) return "—";
  const date = new Date(epoch * 1000);
  const diff = (Date.now() - date.getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h`;
  if (diff < 7 * 86400) return `${Math.floor(diff / 86400)} d`;
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

function exactDate(epoch) {
  if (!epoch) return "";
  return new Date(epoch * 1000).toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function relPath(item) {
  if (!item.path || !item.root) return item.path || "";
  const base = item.root.endsWith("/") ? item.root : item.root + "/";
  return item.path.startsWith(base) ? item.path.slice(base.length) : item.path;
}

function toast(message, kind = "") {
  els.toast.textContent = message;
  els.toast.className = "toast show" + (kind ? ` ${kind}` : "");
  els.toast.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => {
    els.toast.className = "toast";
    setTimeout(() => { els.toast.hidden = true; }, 250);
  }, 4200);
}

async function api(path, options = {}) {
  const init = { ...options, headers: { ...(options.headers || {}) } };
  if (options.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }
  let response;
  try {
    response = await fetch(path, init);
  } catch (cause) {
    // De server is niet bereikbaar (app gestopt, andere poort, verbinding weg).
    const error = new Error("No connection with Scanur — is the app still running?");
    error.network = true;
    error.path = path;
    error.cause = cause;
    throw error;
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const error = new Error((data && data.error) || `Server error (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return data;
}

const PHASES = {
  starting: "Starting",
  "scanning folders": "Scanning folders",
  "scanning sample library": "Scanning the sample library",
  "sample library scanned": "Library scanned",
  "compacting index": "Compacting the index",
  "scanning search folders": "Scanning search folders",
  "comparing index": "Comparing the index",
  "reading projects": "Reading projects",
  "checking duplicates": "Checking duplicates",
  "checking samples": "Checking samples",
  "measuring sizes": "Measuring sizes",
  "measuring audio": "Measuring audio",
  done: "Done",
  stopped: "Stopped",
  error: "Error",
};

/* --------------------------------------------------------------- API data */

function queryParams() {
  const params = new URLSearchParams({
    sort: state.sort,
    page: String(state.page),
    page_size: String(PAGE_SIZE),
  });
  if (state.sortDir) params.set("dir", state.sortDir);
  if (state.hideAutosaves) params.set("hide_autosaves", "1");
  if (state.q) params.set("q", state.q);
  if (state.category) params.set("category", state.category);
  if (state.plugin) params.set("plugin", state.plugin);
  if (state.bpmMin) params.set("bpm_min", state.bpmMin);
  if (state.bpmMax) params.set("bpm_max", state.bpmMax);
  if (state.view === "favorites") params.set("favorite", "1");
  if (state.view === "missing" || state.missingOnly) params.set("missing", "1");
  if (state.collection) params.set("collection", state.collection);
  if (state.list) params.set("list", state.list);
  if (state.labelFilter) params.set("label", state.labelFilter);
  if (state.view !== "duplicates") params.set("dedupe", "1");
  return params.toString();
}

async function loadProjects() {
  if (state.view === "duplicates" &&
      (state.q || state.category || state.plugin || state.bpmMin || state.bpmMax)) {
    state.view = "all";
  }
  if (state.view === "duplicates") {
    applyViewVisibility();
    return loadDuplicates();
  }
  if (state.view === "folders") {
    applyViewVisibility();
    return loadFolders();
  }
  if (state.view === "albums") {
    applyViewVisibility();
    return loadAlbums();
  }
  if (state.view === "audio") {
    applyViewVisibility();
    return loadAudio();
  }
  if (state.view === "sounds") {
    applyViewVisibility();
    return loadSounds();
  }
  if (state.view === "cleanup") {
    applyViewVisibility();
    return loadCleanup();
  }
  if (state.view === "relax") {
    applyViewVisibility();
    return;
  }
  applyViewVisibility();
  try {
    const data = await api(`/api/projects?${queryParams()}`);
    state.items = data.items;
    state.total = data.total;
    state.selected.clear();
    state.selectAnchor = null;
    const pages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
    if (state.page >= pages) {
      state.page = pages - 1;
      els.loading.hidden = true;
      return loadProjects();
    }
    els.loading.hidden = true;
    renderRows();
    renderPager();
    renderResultMeta();
  } catch (error) {
    els.loading.hidden = true;
    toast(error.message, "error");
  }
}

function autosaveQuery() {
  return state.hideAutosaves ? "?hide_autosaves=1" : "";
}

async function loadFacets() {
  try {
    const data = await api(`/api/facets${autosaveQuery()}`);
    state.facets = data;
    state.lists = data.lists || [];
    state.stats = data.stats;
    renderFacets();
    renderStats();
    updateCounts();
    renderDupChip();
    // De categoriekoppen halen hun totaal uit de facets, en die komen soms pas
    // na de eerste lijst binnen; alleen de tellers hoeven dan bij te werken.
    if (state.groupCategories) refreshGroupCounts();
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ------------------------------------------------------------- locaties */

function labelById(id) {
  return state.labels.find((label) => label.id === id) || null;
}

async function loadLabels() {
  try {
    const data = await api(`/api/labels${autosaveQuery()}`);
    state.labels = data.labels || [];
    state.unlabeled = data.unlabeled || 0;
    renderLabelbar();
  } catch (error) {
    toast(error.message, "error");
  }
}

function labelChip(label, count, active) {
  return `<button type="button" class="label-chip${active ? " active" : ""}" data-drop-label="${label.id}" data-filter-label="${label.id}" style="--label-color:${label.color}" title="Drag here to assign “${esc(label.name)}” · click to filter">
    <span class="label-dot"></span><span class="label-name-text">${esc(label.name)}</span><span class="label-count">${count}</span>
  </button>`;
}

function renderLabelbar() {
  if (!state.labels.length) {
    els.labelbar.innerHTML = "";
    els.labelbar.hidden = true;
    return;
  }
  els.labelbar.hidden = state.view === "duplicates";
  const chips = state.labels.map((label) =>
    labelChip(label, label.count || 0, state.labelFilter === String(label.id))
  );
  chips.push(`<button type="button" class="label-chip none${state.labelFilter === "none" ? " active" : ""}" data-drop-label="" data-filter-label="none" title="Drag here to clear the label · click to show unjudged projects">
    <span class="label-dot"></span><span class="label-name-text">Unjudged</span><span class="label-count">${state.unlabeled}</span>
  </button>`);
  els.labelbar.innerHTML = `
    <span class="labelbar-title">Labels</span>
    ${chips.join("")}
    <button type="button" class="label-edit" data-action="edit-labels" title="Rename, add or remove labels" aria-label="Manage labels">✎<span class="label-edit-text">Labels</span></button>`;
}

function renderLabelDots(item) {
  if (!item.label) return "";
  return `<span class="label-dot row-label" style="--label-color:${item.label.color}" title="${esc(item.label.name)}"></span>`;
}

async function applyLabelToSelection(labelId) {
  const payload = state.dragPayload;
  if (!payload) return;
  const label = labelId === null ? null : labelById(labelId);
  try {
    if (payload.type === "project") {
      const result = await api(`/api/projects/${payload.id}/label`, {
        method: "POST",
        body: { label_id: labelId },
      });
      const item = state.items.find((entry) => entry.id === payload.id);
      if (item) {
        item.label = result.label;
        item.label_id = labelId;
      }
      if (state.labelFilter) loadProjects();
      else renderRows();
      toast(label ? `Label: ${label.name}` : "Label cleared");
    } else if (payload.type === "folder") {
      const result = await api("/api/folders/label", {
        method: "POST",
        body: { path: payload.path, label_id: labelId },
      });
      toast(`${result.updated} project${result.updated === 1 ? "" : "s"} → ${label ? label.name : "no label"}`);
      await loadFolders();
      if (state.drawerId) refreshDrawerLabel();
    }
    await Promise.all([loadLabels(), loadFacets()]);
    if (state.view === "folders") renderFolders();
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ------------------------------------------------------ locaties beheren */

function openLabelsDialog() {
  state.labelEdits = state.labels.map((label) => ({ id: label.id, name: label.name, color: label.color }));
  state.labelRemoved = [];
  els.labelError.hidden = true;
  renderLabelEditor();
  els.labelsDialog.showModal();
}

function renderLabelEditor() {
  els.labelRows.innerHTML = state.labelEdits.map((row, index) => `
    <div class="label-row" data-index="${index}">
      <input type="color" value="${esc(row.color)}" data-label-color aria-label="Colour of ${esc(row.name || "new label")}">
      <input type="text" value="${esc(row.name)}" data-label-name maxlength="40" placeholder="Name" aria-label="Name">
      <button type="button" class="icon-btn" data-label-remove title="Remove the label" aria-label="Remove">✕</button>
    </div>`).join("");
}

async function saveLabelEdits() {
  try {
    for (const row of state.labelEdits) {
      const name = row.name.trim();
      const color = row.color;
      if (row.id) {
        await api(`/api/labels/${row.id}`, { method: "PATCH", body: { name, color } });
      } else if (name) {
        await api("/api/labels", { method: "POST", body: { name, color } });
      }
    }
    for (const id of state.labelRemoved) {
      await api(`/api/labels/${id}`, { method: "DELETE" });
    }
    els.labelsDialog.close();
    state.labelRemoved = [];
    await Promise.all([loadLabels(), loadFacets()]);
    if (state.labelFilter && state.labelFilter !== "none" &&
        !state.labels.some((label) => String(label.id) === state.labelFilter)) {
      state.labelFilter = "";
    }
    renderLabelbar();
    if (state.view === "folders") await loadFolders();
    else if (!review.open) await loadProjects();
    if (review.open) renderReview();
    toast("Labels saved.");
  } catch (error) {
    els.labelError.textContent = error.message;
    els.labelError.hidden = false;
  }
}

/* -------------------------------------------------------- contactkaarten */

const EMAIL_LOOKS_OK = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

async function loadContacts() {
  try {
    const data = await api("/api/contacts");
    state.contacts = data.contacts || [];
  } catch {
    // Een oude index zonder contacttabel mag de app niet tegenhouden.
    state.contacts = state.contacts || [];
  }
  return state.contacts;
}

function contactById(id) {
  return state.contacts.find((contact) => String(contact.id) === String(id)) || null;
}

function contactInitial(name) {
  const clean = String(name || "").trim();
  return clean ? clean[0] : "+";
}

function contactCardHtml(row, index) {
  return `
    <div class="contact-card" data-index="${index}">
      <div class="contact-card-head">
        <span class="contact-avatar">${esc(contactInitial(row.name))}</span>
        <input type="text" value="${esc(row.name || "")}" data-contact="name" maxlength="80" placeholder="Name" aria-label="Name">
        ${row.id ? `<button type="button" class="icon-btn contact-vcf" data-contact-vcf="${row.id}" title="Download this card as a .vcf for your phone">⤓</button>` : ""}
        <button type="button" class="icon-btn" data-contact-remove title="Remove this card" aria-label="Remove">✕</button>
      </div>
      <div class="contact-grid">
        <label><span>Role</span><input type="text" value="${esc(row.role || "")}" data-contact="role" maxlength="60" placeholder="Producer, mixer…"></label>
        <label><span>Email</span><input type="text" value="${esc(row.email || "")}" data-contact="email" maxlength="120" placeholder="name@example.com"></label>
        <label><span>Phone</span><input type="text" value="${esc(row.phone || "")}" data-contact="phone" maxlength="40" placeholder="+31 6 …"></label>
        <label><span>Studio</span><input type="text" value="${esc(row.org || "")}" data-contact="org" maxlength="80" placeholder="Studio or label"></label>
      </div>
      <label class="contact-note"><span>Note</span><textarea rows="2" data-contact="note" maxlength="400" placeholder="Agreed price, deadline…">${esc(row.note || "")}</textarea></label>
    </div>`;
}

function renderContactEditor() {
  els.contactRows.innerHTML = state.contactEdits.length
    ? state.contactEdits.map(contactCardHtml).join("")
    : '<p class="contact-empty">No cards yet. Add one for the people you send projects to.</p>';
}

function openContactsDialog() {
  state.contactEdits = state.contacts.map((contact) => ({ ...contact }));
  state.contactRemoved = [];
  els.contactError.hidden = true;
  renderContactEditor();
  if (!els.contactsDialog.open) els.contactsDialog.showModal();
}

function collectContactRows() {
  const cards = els.contactRows.querySelectorAll(".contact-card");
  return state.contactEdits.map((row, index) => {
    const card = cards[index];
    if (!card) return row;
    const value = (key) => card.querySelector(`[data-contact="${key}"]`)?.value.trim() || "";
    return {
      ...row,
      name: value("name"),
      role: value("role"),
      email: value("email"),
      phone: value("phone"),
      org: value("org"),
      note: value("note"),
    };
  });
}

async function saveContactEdits() {
  const rows = collectContactRows();
  const blank = rows.find((row) => !row.name);
  const wrong = rows.find((row) => row.email && !EMAIL_LOOKS_OK.test(row.email));
  if (blank) {
    els.contactError.textContent = "Give every card a name.";
    els.contactError.hidden = false;
    return;
  }
  if (wrong) {
    els.contactError.textContent = `“${wrong.email}” does not look like an email address.`;
    els.contactError.hidden = false;
    return;
  }
  els.contactsSave.disabled = true;
  try {
    for (const row of rows) {
      const body = {
        name: row.name, role: row.role, email: row.email,
        phone: row.phone, org: row.org, note: row.note,
      };
      if (row.id) await api(`/api/contacts/${row.id}`, { method: "PATCH", body });
      else await api("/api/contacts", { method: "POST", body });
    }
    for (const id of state.contactRemoved) {
      await api(`/api/contacts/${id}`, { method: "DELETE" });
    }
    state.contactRemoved = [];
    await loadContacts();
    els.contactsDialog.close();
    fillMailContacts();
    toast(state.contacts.length
      ? `Contact cards saved (${state.contacts.length}).`
      : "All contact cards removed.");
  } catch (error) {
    els.contactError.textContent = error.message;
    els.contactError.hidden = false;
  } finally {
    els.contactsSave.disabled = false;
  }
}

function downloadVcf(url) {
  // De server stuurt de kaart als download; een tijdelijk linkje werkt in elke
  // browser, ook als het downloaden vanuit een fetch zou worden geblokkeerd.
  const link = document.createElement("a");
  link.href = url;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

els.contactsOpenBtn.addEventListener("click", openContactsDialog);
els.contactsClose.addEventListener("click", () => els.contactsDialog.close());
els.contactsCancel.addEventListener("click", () => els.contactsDialog.close());
els.contactsSave.addEventListener("click", saveContactEdits);
els.contactsVcf.addEventListener("click", () => {
  if (!state.contacts.length) {
    toast("Save a card first — there is nothing to put in the file yet.", "error");
    return;
  }
  downloadVcf("/api/contacts/vcf");
  toast(`${state.contacts.length} card${state.contacts.length === 1 ? "" : "s"} downloaded — open the file on your phone to add them.`);
});
els.contactAdd.addEventListener("click", () => {
  state.contactEdits = collectContactRows().concat([{
    id: null, name: "", role: "", email: "", phone: "", org: "", note: "",
  }]);
  renderContactEditor();
  const last = els.contactRows.lastElementChild?.querySelector('[data-contact="name"]');
  if (last) last.focus();
});
els.contactRows.addEventListener("input", (event) => {
  const field = event.target.closest("[data-contact]");
  const card = event.target.closest(".contact-card");
  if (!field || !card) return;
  const row = state.contactEdits[Number(card.dataset.index)];
  if (!row) return;
  row[field.dataset.contact] = field.value;
  if (field.dataset.contact === "name") {
    const avatar = card.querySelector(".contact-avatar");
    if (avatar) avatar.textContent = contactInitial(field.value);
  }
});
els.contactRows.addEventListener("click", (event) => {
  const remove = event.target.closest("[data-contact-remove]");
  if (remove) {
    const card = remove.closest(".contact-card");
    const rows = collectContactRows();
    const gone = rows.splice(Number(card.dataset.index), 1)[0];
    if (gone && gone.id) state.contactRemoved.push(gone.id);
    state.contactEdits = rows;
    renderContactEditor();
    return;
  }
  const vcf = event.target.closest("[data-contact-vcf]");
  if (vcf) downloadVcf(`/api/contacts/${vcf.dataset.contactVcf}/vcf`);
});

/* ------------------------------------------------ zip en mail versturen */

const WETRANSFER_URL = "https://wetransfer.com/";
const ZIP_DEFAULT = { project: true, render: true, samples: false };

function zipChoice(project) {
  const stored = state.zipByProject[project.id] || {};
  return { ...ZIP_DEFAULT, ...stored };
}

function zipContents(project) {
  return ["project", "render", "samples"].filter((kind) => zipChoice(project)[kind]);
}

function playableSamples(project) {
  return (project.samples || []).filter((sample) => sample.status === "ok" && sample.resolved).length;
}

function hasRender(project) {
  return Boolean(project.linked_render || project.preview);
}

function lastExportFor(project) {
  return state.lastExport && state.lastExport.projectId === project.id ? state.lastExport : null;
}

function deliverSectionHtml(project) {
  const choice = zipChoice(project);
  const samples = playableSamples(project);
  const render = hasRender(project);
  const last = lastExportFor(project);
  const extension = project.kind === "logic" ? "logicx" : "flp";
  return `
    <div class="section deliver-block">
      <h3>Send this project</h3>
      <p class="drawer-empty">Tick what goes in the zip, then mail it through WeTransfer.</p>
      <div class="zip-choice">
        <label class="check"><input type="checkbox" data-zip-content="project" ${choice.project ? "checked" : ""}><span>The project file <small class="muted">(.${extension})</small></span></label>
        <label class="check"><input type="checkbox" data-zip-content="render" ${choice.render && render ? "checked" : ""} ${render ? "" : "disabled"}><span>The render <small class="muted">${render ? ".mp3/.wav" : "(none next to this project)"}</small></span></label>
        <label class="check"><input type="checkbox" data-zip-content="samples" ${choice.samples && samples ? "checked" : ""} ${samples ? "" : "disabled"}><span>Samples <small class="muted">(${samples} file${samples === 1 ? "" : "s"} the index found)</small></span></label>
      </div>
      <div class="path-actions">
        <button type="button" class="btn btn-ghost btn-mini" data-action="zip" ${state.exportDir ? "" : "disabled"} title="${state.exportDir ? `Zip to ${esc(state.exportDir)}` : "Set an export folder in Settings first"}">Make ZIP</button>
        <button type="button" class="btn btn-ghost btn-mini" data-action="mail" title="Copy the mail and open WeTransfer">Mail…</button>
      </div>
      ${state.exportDir ? "" : '<p class="hint">No export folder yet. Gear → <b>Export folder</b> picks one; the zip lands there.</p>'}
      ${last ? `<div class="export-note"><span title="${esc(last.path)}">Zipped: ${esc(last.name)} · ${fmtBytes(last.bytes)}${last.skipped.length ? ` · ${last.skipped.length} skipped` : ""}</span><button type="button" class="icon-btn" data-action="copy-export" title="Copy the path">⧉</button></div>` : ""}
    </div>`;
}

function setZipChoice(project, kind, value) {
  state.zipByProject[project.id] = { ...zipChoice(project), [kind]: value };
}

function refreshDeliverBlock() {
  // Alleen dit blok vervangen: een volledige renderDrawer zou de speler
  // opnieuw op "Loading the player…" zetten.
  const project = state.drawerProject;
  const current = els.drawerBody.querySelector(".deliver-block");
  if (!project || !current) return;
  const holder = document.createElement("div");
  holder.innerHTML = deliverSectionHtml(project);
  if (holder.firstElementChild) current.replaceWith(holder.firstElementChild);
}

async function makeZip(button) {
  const project = state.drawerProject;
  if (!project) return;
  if (!state.exportDir) {
    toast("Choose an export folder first (Settings → Export folder).", "error");
    openSettings();
    return;
  }
  const contents = zipContents(project);
  if (!contents.length) {
    toast("Tick at least one thing to put in the zip.", "error");
    return;
  }
  const label = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = "Zipping…";
  }
  // Een grote samplemap duurt even; de knop blijft bezig tot de zip klaar is.
  try {
    const data = await api(`/api/projects/${project.id}/export`, {
      method: "POST",
      body: { contents },
    });
    state.lastExport = { projectId: project.id, ...data };
    refreshDeliverBlock();
    const skipped = data.skipped.length
      ? ` — ${data.skipped.length} file${data.skipped.length === 1 ? "" : "s"} no longer on disk`
      : "";
    toast(`Saved ${data.name} (${fmtBytes(data.bytes)}) in ${data.dir}${skipped}`, data.skipped.length ? "error" : undefined);
  } catch (error) {
    toast(error.message, "error");
    if (button) {
      button.disabled = false;
      button.textContent = label;
    }
  }
}

function mailGreeting() {
  const contact = contactById(state.mail.contactId);
  if (!contact || !contact.name) return "there";
  return contact.name.split(" ")[0];
}

function fillMailContacts() {
  const options = ['<option value="">No contact — just the mail</option>'];
  for (const contact of state.contacts) {
    const detail = [contact.role, contact.email].filter(Boolean).join(" · ");
    options.push(`<option value="${contact.id}">${esc(contact.name)}${detail ? ` — ${esc(detail)}` : ""}</option>`);
  }
  els.mailContact.innerHTML = options.join("");
  state.mail.contactId = contactById(state.mail.contactId) ? String(state.mail.contactId) : "";
  els.mailContact.value = state.mail.contactId;
}

function fillMailText() {
  const project = state.mail.project;
  if (!project) return;
  const title = baseTitle(project);
  const kind = project.kind === "logic" ? "Logic Pro" : "FL Studio";
  const facts = [];
  if (project.tempo) facts.push(`${fmtBpm(project.tempo)} BPM`);
  if (project.samples_total) facts.push(`${project.samples_total} samples`);
  const last = lastExportFor(project);
  const lines = [
    `Hi ${mailGreeting()},`,
    "",
    `Here is “${title}” — a ${kind} project${facts.length ? ` (${facts.join(", ")})` : ""}.`,
    "",
    last
      ? `I put it in a zip (${last.name}, ${fmtBytes(last.bytes)}) and I am sending it your way through WeTransfer.`
      : "I am sending it your way through WeTransfer.",
    "",
    "You get the download link in a second mail. Let me know what you think!",
    "",
    "Thanks!",
  ];
  els.mailSubject.value = `New project: ${title}`;
  els.mailBody.value = lines.join("\n");
  els.mailZip.textContent = last
    ? `Zipped and waiting: ${last.path}`
    : state.exportDir
      ? `No zip yet — “Make ZIP” writes it to ${state.exportDir}.`
      : "No export folder set, so there is no zip to drag into WeTransfer.";
}

function openMailDialog(project) {
  if (!project) return;
  state.mail.projectId = project.id;
  state.mail.project = project;
  fillMailContacts();
  fillMailText();
  els.mailStatus.hidden = true;
  if (!els.mailDialog.open) els.mailDialog.showModal();
}

function mailAsText() {
  const contact = contactById(state.mail.contactId);
  const lines = [];
  if (contact && contact.email) lines.push(`To: ${contact.email}`);
  lines.push(`Subject: ${els.mailSubject.value}`, "", els.mailBody.value);
  return lines.join("\n");
}

function mailStatus(message) {
  els.mailStatus.textContent = message;
  els.mailStatus.hidden = false;
}

async function copyMail() {
  try {
    await navigator.clipboard.writeText(mailAsText());
    return true;
  } catch {
    // Zonder klembordtoegang blijft selecteren het vangnet.
    els.mailBody.focus();
    els.mailBody.select();
    return false;
  }
}

async function copyMailOnly() {
  const copied = await copyMail();
  mailStatus(copied
    ? "Mail copied — paste it wherever you like."
    : "Copying by itself failed. The mail is selected: press ⌘/Ctrl+C.");
}

async function copyMailAndOpen() {
  // Eerst het tabblad openen en pas daarna wachten op het klembord: na een
  // await blokkeert de browser een nieuw venster.
  const opened = window.open(WETRANSFER_URL, "_blank", "noopener,noreferrer");
  const copied = await copyMail();
  const zip = lastExportFor(state.mail.project);
  const where = state.exportDir ? ` You will find the zip in ${state.exportDir}.` : "";
  if (copied && opened) {
    mailStatus(`Mail copied. WeTransfer is open in a new tab — drag the zip onto it and paste the mail.${where}`);
  } else if (copied) {
    mailStatus(`Mail copied, but the browser blocked the new tab. Open wetransfer.com yourself.${where}`);
  } else {
    mailStatus(`The mail is selected: press ⌘/Ctrl+C, then paste it into WeTransfer. Open wetransfer.com yourself if no tab appeared.${where}`);
  }
  if (!zip && state.exportDir) toast("No zip yet — use “Make ZIP” in the project panel.");
}

els.mailContact.addEventListener("change", () => {
  state.mail.contactId = els.mailContact.value;
  fillMailText();
});
els.mailCopy.addEventListener("click", copyMailOnly);
els.mailGo.addEventListener("click", copyMailAndOpen);
els.mailClose.addEventListener("click", () => els.mailDialog.close());
els.mailCancel.addEventListener("click", () => els.mailDialog.close());

/* ------------------------------------------------------- duplicate page */

const DUP_PAGE_SIZE = 20;
const VIEW_ORDER = ["all", "favorites", "folders", "albums", "missing", "duplicates", "audio", "sounds", "relax"];
let lastVisibleView = null;

function playViewSwipe(from, to) {
  if (from === to) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const content = document.querySelector(".content");
  if (!content || typeof content.animate !== "function") return;
  const fromIndex = Math.max(0, VIEW_ORDER.indexOf(from));
  const toIndex = Math.max(0, VIEW_ORDER.indexOf(to));
  const direction = toIndex >= fromIndex ? 1 : -1;
  if (typeof content.getAnimations === "function") {
    for (const animation of content.getAnimations()) animation.cancel();
  }
  content.animate(
    [
      { opacity: 0.5, transform: `translateX(${direction * 16}px)` },
      { opacity: 1, transform: "translateX(0)" },
    ],
    { duration: 240, easing: "cubic-bezier(0.22, 0.61, 0.36, 1)" },
  );
}

function applyViewVisibility() {
  const showDuplicates = state.view === "duplicates";
  const showFolders = state.view === "folders";
  const showAlbums = state.view === "albums";
  const showAudio = state.view === "audio";
  const showSounds = state.view === "sounds";
  const showCleanup = state.view === "cleanup";
  const showRelax = state.view === "relax";
  const showPage = showDuplicates || showFolders || showAlbums || showAudio
    || showSounds || showCleanup || showRelax;
  els.duplicatesPage.hidden = !showDuplicates;
  els.foldersPage.hidden = !showFolders;
  els.albumsPage.hidden = !showAlbums;
  els.audioPage.hidden = !showAudio;
  els.soundsPage.hidden = !showSounds;
  els.cleanupPage.hidden = !showCleanup;
  els.relaxPage.hidden = !showRelax;
  els.tableShell.hidden = showPage;
  els.mainPager.hidden = showPage;
  els.labelbar.hidden = showPage || !state.labels.length;
  els.reviewBtn.hidden = showPage;
  els.samplesBtn.hidden = state.view !== "missing";
  els.resultbar.hidden = showRelax || showCleanup;
  if (showPage) els.bulkBar.hidden = true;
  if (lastVisibleView === null) {
    lastVisibleView = state.view;
  } else if (lastVisibleView !== state.view) {
    playViewSwipe(lastVisibleView, state.view);
    lastVisibleView = state.view;
  }
}

/* ------------------------------------------------------------ folders */

async function loadFolders() {
  try {
    const params = new URLSearchParams({
      sort: state.folderSort,
      page: String(state.folderPage),
      page_size: String(state.folderPageSize),
    });
    if (state.q) params.set("q", state.q);
    const data = await api(`/api/folders?${params.toString()}`);
    state.folders = data.items;
    state.folderTotal = data.total;
    state.folderSummary = data.summary;
    state.folderMeasured = Boolean(data.summary && data.summary.measured);
    els.countFolders.textContent = data.summary ? data.summary.folders : "";
    const pages = Math.max(1, Math.ceil(data.total / state.folderPageSize));
    if (state.folderPage >= pages) {
      state.folderPage = pages - 1;
      return loadFolders();
    }
    renderFolders();
    renderFolderMeta();
    renderFolderPager();
  } catch (error) {
    toast(error.message, "error");
  }
}

function folderLabelDots(folder) {
  if (!folder.labels || !folder.labels.length) return "";
  return folder.labels.map((label) =>
    `<span class="folder-label" style="--label-color:${label.color}" title="${esc(label.name)}: ${label.count}">
      <span class="label-dot"></span>${esc(label.name)}<b>${label.count}</b>
    </span>`
  ).join("");
}

function renderFolders() {
  const folders = state.folders;
  if (!folders.length) {
    els.folderList.innerHTML = "";
    els.folderEmpty.innerHTML = state.q
      ? `<strong>No folders found</strong><p>No project folder contains “${esc(state.q)}”.</p>`
      : "<strong>No project folders yet</strong><p>Scan your project folders to sort them by size here.</p>";
    els.folderEmpty.hidden = false;
    return;
  }
  els.folderEmpty.hidden = true;
  const largest = Math.max(...folders.map((folder) => folder.size), 1);
  els.folderList.innerHTML = folders.map((folder) => {
    const percent = Math.max(1.5, Math.round((folder.size / largest) * 100));
    return `<article class="folder-card" draggable="true" data-folder-card="${esc(folder.path)}" data-count="${folder.projects}" tabindex="0" title="Drag to a label to categorise all ${folder.projects} projects">
      <div class="folder-main">
        <div class="folder-title"><span class="folder-ico">▤</span><strong>${esc(folder.name)}</strong><span class="folder-rel" title="${esc(folder.path)}">${esc(folder.rel)}</span></div>
        <div class="folder-meta">${folder.projects} project${folder.projects === 1 ? "" : "s"} · ${folder.unique} unique · ${folder.files} files · ${fmtDate(folder.mtime)}</div>
        <div class="folder-labels">${folderLabelDots(folder)}</div>
      </div>
      <div class="folder-size">
        <strong>${fmtBytes(folder.size)}</strong>
        <span>${fmtBytes(folder.audio_size)} audio${folder.audio_files ? ` · ${folder.audio_files} file${folder.audio_files === 1 ? "" : "s"}` : ""}</span>
        <div class="size-bar"><i style="width:${percent}%"></i></div>
      </div>
    </article>`;
  }).join("");
}

function renderFolderMeta() {
  const summary = state.folderSummary;
  els.resultCount.textContent = `${state.folderTotal} folder${state.folderTotal === 1 ? "" : "s"}`;
  els.filterSummary.textContent = summary
    ? `· ${summary.projects} projects · ${fmtBytes(summary.bytes)} · ${fmtBytes(summary.audio_bytes)} audio`
    : "";
  els.folderSummary.textContent = summary
    ? `${summary.folders} project folders · ${summary.projects} projects · ${fmtBytes(summary.bytes)} total · ${fmtBytes(summary.audio_bytes)} audio.`
    : "";
  els.folderHint.hidden = Boolean(summary && summary.measured);
  activeFilterChips();
}

function renderFolderPager() {
  const pages = Math.max(1, Math.ceil(state.folderTotal / state.folderPageSize));
  els.folderPager.hidden = state.folderTotal <= state.folderPageSize;
  els.folderPageInfo.textContent = `${state.folderPage + 1} / ${pages}`;
  els.folderPrev.disabled = state.folderPage <= 0;
  els.folderNext.disabled = state.folderPage + 1 >= pages;
}

/* ------------------------------------------------------------- albums */

async function loadAlbums() {
  try {
    const params = new URLSearchParams({
      sort: state.albumSort,
      page: String(state.albumPage),
      page_size: String(state.albumPageSize),
    });
    if (state.albumQuery) params.set("q", state.albumQuery);
    const data = await api(`/api/albums?${params.toString()}`);
    state.albums = data.items;
    state.albumTotal = data.total;
    state.albumSummary = data.summary;
    els.countAlbums.textContent = data.summary ? data.summary.albums : "";
    const pages = Math.max(1, Math.ceil(data.total / state.albumPageSize));
    if (state.albumPage >= pages) {
      state.albumPage = pages - 1;
      return loadAlbums();
    }
    renderAlbums();
    renderAlbumMeta();
    renderAlbumPager();
  } catch (error) {
    toast(error.message, "error");
  }
}

function renderAlbums() {
  const albums = state.albums;
  if (!albums.length) {
    els.albumList.innerHTML = "";
    els.albumEmpty.innerHTML = state.albumQuery
      ? `<strong>No albums found</strong><p>No project folder contains “${esc(state.albumQuery)}”.</p>`
      : "<strong>No albums yet</strong><p>Scan your project folders; every folder with projects shows up here as an album.</p>";
    els.albumEmpty.hidden = false;
    return;
  }
  els.albumEmpty.hidden = true;
  els.albumList.innerHTML = albums.map((album) => {
    const percent = album.tracks ? Math.round((album.reviewed / album.tracks) * 100) : 0;
    const labels = (album.labels || []).map((label) =>
      `<span class="folder-label" style="--label-color:${label.color}" title="${esc(label.name)}: ${label.count}">
        <span class="label-dot"></span>${esc(label.name)}<b>${label.count}</b>
      </span>`
    ).join("");
    return `<article class="folder-card album-card" data-album="${esc(album.path)}">
      <div class="folder-main">
        <div class="folder-title"><span class="folder-ico">▥</span><strong>${esc(album.name)}</strong><span class="folder-rel" title="${esc(album.path)}">${esc(album.rel)}</span></div>
        <div class="folder-meta">${album.tracks} track${album.tracks === 1 ? "" : "s"} · ${album.reviewed} reviewed · ${album.unlabeled} unjudged · ${fmtBytes(album.bytes)} · ${fmtDate(album.mtime)}</div>
        <div class="album-progress" title="${album.reviewed} of ${album.tracks} tracks reviewed"><i style="width:${percent}%"></i></div>
        <div class="folder-labels">${labels}</div>
      </div>
      <div class="album-actions">
        <button type="button" class="btn btn-primary btn-mini" data-album-review="${esc(album.path)}">${album.unlabeled ? "Review" : "View"}</button>
      </div>
    </article>`;
  }).join("");
}

function renderAlbumMeta() {
  const summary = state.albumSummary;
  els.resultCount.textContent = `${state.albumTotal} album${state.albumTotal === 1 ? "" : "s"}`;
  els.filterSummary.textContent = summary
    ? `· ${summary.tracks} tracks · ${summary.unlabeled} unjudged`
    : "";
  els.albumSummary.textContent = summary
    ? `${summary.albums} albums · ${summary.tracks} tracks · ${summary.reviewed} reviewed · ${summary.unlabeled} unjudged · ${fmtBytes(summary.bytes)}.`
    : "";
  // De filters van de projectlijst gelden hier niet; laat ze niet staan.
  els.activeFilters.innerHTML = "";
}

function renderAlbumPager() {
  const pages = Math.max(1, Math.ceil(state.albumTotal / state.albumPageSize));
  els.albumPager.hidden = state.albumTotal <= state.albumPageSize;
  els.albumPageInfo.textContent = `${state.albumPage + 1} / ${pages}`;
  els.albumPrev.disabled = state.albumPage <= 0;
  els.albumNext.disabled = state.albumPage + 1 >= pages;
}

async function startCompactIndex() {
  try {
    const data = await api("/api/index/compact", { method: "POST", body: {} });
    state.scan = data.scan;
    state.wasScanning = true;
    renderScanbar();
    schedulePoll();
    toast("Compacting the index — this keeps running in the background.");
  } catch (error) {
    toast(error.message, "error");
  }
}

function exportBackup() {
  const link = document.createElement("a");
  link.href = "/api/backup";
  link.download = "";
  document.body.appendChild(link);
  link.click();
  link.remove();
  toast("Back-up downloaded.");
}

async function importBackup(file) {
  try {
    const payload = JSON.parse(await file.text());
    const result = await api("/api/backup", { method: "POST", body: payload });
    const parts = [`${result.projects} projects updated`];
    if (result.labels) parts.push(`${result.labels} new label`);
    if (result.skipped) parts.push(`${result.skipped} unknown paths skipped`);
    toast(`Back-up restored — ${parts.join(" · ")}`);
    await loadState();
    loadFacets();
    loadLabels();
    loadProjects();
  } catch (error) {
    toast(error instanceof SyntaxError ? "This file is not valid JSON." : error.message, "error");
  }
}

async function startFolderSizes() {
  try {
    const data = await api("/api/folders/sizes", { method: "POST", body: {} });
    state.scan = data.scan;
    state.wasScanning = true;
    renderScanbar();
    schedulePoll();
    toast("Measuring sizes — this keeps running in the background.");
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ------------------------------------------------------------ audio page */

async function loadAudio() {
  try {
    const params = new URLSearchParams({
      page: String(state.audioPage),
      page_size: String(state.audioPageSize),
      min_duration: String(state.audioMin),
    });
    const data = await api(`/api/audio-files?${params.toString()}`);
    state.audioItems = data.items;
    state.audioTotal = data.total;
    state.audioSummary = data.summary;
    const pages = Math.max(1, Math.ceil(data.total / state.audioPageSize));
    if (state.audioPage >= pages) {
      state.audioPage = pages - 1;
      return loadAudio();
    }
    renderAudio();
    renderAudioMeta();
    renderAudioPager();
  } catch (error) {
    toast(error.message, "error");
  }
}

function audioMinText(min) {
  return min > 0 ? `${fmtDuration(min)} or longer` : "every length";
}

function renderAudioMeta() {
  const summary = state.audioSummary;
  els.audioMinLabel.textContent = fmtDuration(state.audioMin);
  els.audioMinHint.textContent = state.audioMin > 0
    ? `Anything shorter than ${fmtDuration(state.audioMin)} stays out of the list.`
    : "Every mp3 and wav file that was found.";
  els.resultCount.textContent = `${state.audioTotal} file${state.audioTotal === 1 ? "" : "s"}`;
  els.filterSummary.textContent = `· ${audioMinText(state.audioMin)}`;
  els.audioSummary.textContent = summary && summary.total
    ? `${summary.matching} visible · ${summary.known} with a length · ${summary.unknown} without a readable length${summary.scanned_at ? ` · gescand ${fmtDate(summary.scanned_at)}` : ""}`
    : "";
  els.audioHint.hidden = Boolean(summary && summary.total);
  activeFilterChips();
}

function renderAudio() {
  const items = state.audioItems;
  if (!items.length) {
    els.audioList.innerHTML = "";
    const scanned = state.audioSummary && state.audioSummary.total;
    els.audioEmpty.innerHTML = scanned
      ? `<strong>Nothing of ${fmtDuration(state.audioMin)} or longer</strong><p>Drag the slider to the left to see shorter files.</p>`
      : "<strong>No audio scanned yet</strong><p>Click <b>Scan audio</b> to index the mp3 and wav files in your project folders.</p>";
    els.audioEmpty.hidden = false;
    return;
  }
  els.audioEmpty.hidden = true;
  els.audioList.innerHTML = items.map((item) => `
    <article class="audio-row">
      <button type="button" class="play-btn" data-audio-play="${item.id}" title="Play" aria-label="Play ${esc(item.name)}">▶</button>
      <div class="audio-main">
        <strong class="audio-name" title="${esc(item.name)}">${esc(item.name)}</strong>
        <span class="audio-dir" title="${esc(item.path)}">${esc(item.rel)}</span>
      </div>
      <span class="audio-length" title="Length">${fmtDuration(item.duration)}</span>
      <span class="audio-size">${fmtBytes(item.size)}</span>
      <span class="audio-date" title="${esc(exactDate(item.mtime))}">${fmtDate(item.mtime)}</span>
    </article>`).join("");
}

function renderAudioPager() {
  const pages = Math.max(1, Math.ceil(state.audioTotal / state.audioPageSize));
  els.audioPager.hidden = state.audioTotal <= state.audioPageSize;
  els.audioPageInfo.textContent = `${state.audioPage + 1} / ${pages}`;
  els.audioPrev.disabled = state.audioPage <= 0;
  els.audioNext.disabled = state.audioPage + 1 >= pages;
}

async function startAudioScan() {
  try {
    const data = await api("/api/audio/scan", { method: "POST", body: {} });
    state.scan = data.scan;
    state.wasScanning = true;
    renderScanbar();
    schedulePoll();
    toast("Scanning audio — this keeps running in the background.");
  } catch (error) {
    toast(error.message, "error");
  }
}

/* -------------------------------------------------------------- sounds */

const SOUNDS_HINT = "Make a folder in your library whose name starts with a ? — for example ?kick or ?808 bass. The text after the question mark is the search term; Scanur looks for it in every indexed mp3 and wav file. Then click Find new folders.";

async function loadSounds() {
  try {
    const data = await api("/api/sounds");
    state.sounds = data;
    state.soundFull = {};
    renderSounds();
    updateCounts();
  } catch (error) {
    toast(error.message, "error");
  }
}

function soundRow(item) {
  return `<article class="audio-row">
      <button type="button" class="play-btn" data-sound-play="${esc(item.url)}" data-sound-name="${esc(item.name)}" title="Play" aria-label="Play ${esc(item.name)}">▶</button>
      <div class="audio-main">
        <strong class="audio-name" title="${esc(item.name)}">${esc(item.name)}</strong>
        <span class="audio-dir" title="${esc(item.path)}">${esc(item.rel)}</span>
      </div>
      <span class="audio-length" title="Length">${item.duration ? fmtDuration(item.duration) : "—"}</span>
    </article>`;
}

function renderSounds() {
  els.soundsHint.textContent = SOUNDS_HINT;
  const data = state.sounds;
  if (!data) return;
  const terms = data.terms || [];
  els.soundsSummary.textContent = `${terms.length} search term${terms.length === 1 ? "" : "s"} · ${data.audio_total} sounds in the index`;

  if (!terms.length) {
    els.soundsList.innerHTML = "";
    els.soundsEmpty.hidden = false;
    els.soundsEmpty.innerHTML = data.audio_total
      ? "<strong>No search folders found yet</strong><p>Make a folder with a name like <code>?kick</code> and click <b>Find new folders</b>.</p>"
      : "<strong>Index your audio first</strong><p>Click <b>Scan audio</b> on the Audio page; after that a search folder finds its sounds.</p>";
    return;
  }

  els.soundsEmpty.hidden = true;
  els.soundsList.innerHTML = terms.map((entry) => {
    const items = state.soundFull[entry.term] || entry.items;
    const rows = items.length
      ? items.map(soundRow).join("")
      : `<p class="muted small">No sound with “${esc(entry.term)}” in the name.</p>`;
    const more = entry.total > items.length
      ? `<button type="button" class="btn btn-ghost btn-mini" data-sound-more="${esc(entry.term)}">Show all ${entry.total}</button>`
      : "";
    return `<article class="sound-card">
      <header class="sound-head">
        <div>
          <strong class="sound-term">?${esc(entry.term)}</strong>
          <span class="muted small">${entry.total} treffer${entry.total === 1 ? "" : "s"}</span>
          <span class="sound-dir" title="${esc(entry.dir)}">${esc(entry.dir)}</span>
        </div>
        ${more}
      </header>
      <div class="sound-rows">${rows}</div>
    </article>`;
  }).join("");
}

async function loadAllSoundMatches(term) {
  try {
    const data = await api(`/api/sounds/matches?term=${encodeURIComponent(term)}&page_size=200`);
    state.soundFull[term] = data.items;
    renderSounds();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function startSoundScan() {
  try {
    const data = await api("/api/sounds/scan", { method: "POST", body: {} });
    state.scan = data.scan;
    state.wasScanning = true;
    renderScanbar();
    schedulePoll();
    toast("Scanning search folders — this keeps running in the background.");
  } catch (error) {
    toast(error.message, "error");
  }
}

/* --------------------------------------------------------------- mode X */

function cleanupKey(item) {
  return `${item.project_id}:${item.channel}:${item.path}`;
}

function cleanupItems() {
  return (state.cleanup && state.cleanup.items) || [];
}

function pathDir(path) {
  const cut = String(path || "").lastIndexOf("/");
  return cut > 0 ? path.slice(0, cut) : String(path || "");
}

function countLabel(count, one, many) {
  return `${count} ${count === 1 ? one : many}`;
}

function cleanupFits(item) {
  if (state.cleanupMinSize && (item.size || 0) < state.cleanupMinSize) return false;
  const query = state.cleanupQuery.trim().toLowerCase();
  if (!query) return true;
  return [item.name, item.project, item.channel_name, item.path]
    .some((value) => String(value || "").toLowerCase().includes(query));
}

function sortCleanup(items) {
  const byName = (a, b) => String(a.name).localeCompare(String(b.name), undefined, { sensitivity: "base" });
  const byProject = (a, b) => String(a.project).localeCompare(String(b.project), undefined, { sensitivity: "base" }) || byName(a, b);
  const sorters = {
    size: (a, b) => (b.size || 0) - (a.size || 0) || byName(a, b),
    name: byName,
    project: byProject,
    date: (a, b) => (b.mtime || 0) - (a.mtime || 0) || byName(a, b),
    length: (a, b) => (b.duration || 0) - (a.duration || 0) || byName(a, b),
  };
  return [...items].sort(sorters[state.cleanupSort] || sorters.size);
}

function visibleCleanupItems() {
  return sortCleanup(cleanupItems().filter(cleanupFits));
}

function cleanupGroups(items) {
  const groups = new Map();
  for (const item of items) {
    const key = String(item.project_id);
    if (!groups.has(key)) {
      groups.set(key, {
        key,
        project: item.project,
        dir: item.project_dir || pathDir(item.path),
        items: [],
      });
    }
    groups.get(key).items.push(item);
  }
  return [...groups.values()];
}

function pruneCleanupSelection() {
  const keys = new Set(cleanupItems().map(cleanupKey));
  for (const key of [...state.cleanupSelected]) {
    if (!keys.has(key)) state.cleanupSelected.delete(key);
  }
}

function selectedCleanupBytes() {
  return cleanupItems()
    .filter((item) => state.cleanupSelected.has(cleanupKey(item)))
    .reduce((sum, item) => sum + (item.size || 0), 0);
}

async function loadCleanup() {
  try {
    const data = await api("/api/cleanup");
    state.cleanup = data;
    pruneCleanupSelection();
    renderCleanup();
    renderTrash();
    if (data.running) {
      clearTimeout(state.cleanupTimer);
      state.cleanupTimer = setTimeout(() => {
        if (state.view === "cleanup") loadCleanup();
      }, 700);
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

function cleanupRowHtml(item) {
  const key = cleanupKey(item);
  const selected = state.cleanupSelected.has(key);
  const length = item.duration ? fmtDuration(item.duration) : "—";
  return `<article class="cleanup-row${selected ? " selected" : ""}" data-cleanup-row="${esc(key)}">
      <input type="checkbox" data-cleanup-pick="${esc(key)}" ${selected ? "checked" : ""} aria-label="Select ${esc(item.name)}">
      <button type="button" class="play-btn" data-cleanup-play="${item.project_id}" data-cleanup-channel="${item.channel}" data-cleanup-name="${esc(item.name)}" title="Listen" aria-label="Play ${esc(item.name)}">▶</button>
      <div class="cleanup-main">
        <strong class="cleanup-name" title="${esc(item.path)}">${esc(item.name)}</strong>
        <span class="cleanup-meta">${esc(item.channel_name || "audio clip")} · channel ${item.channel} · ${length} · ${esc(String(item.ext || "").replace(".", "").toUpperCase() || "audio")}</span>
      </div>
      <span class="cleanup-meta cleanup-dir" title="${esc(item.path)}">${esc(pathDir(item.path))}</span>
      <span class="cleanup-size">${fmtBytes(item.size)}</span>
      <span class="cleanup-meta" title="${esc(exactDate(item.mtime))}">${fmtDate(item.mtime)}</span>
    </article>`;
}

function cleanupStatHtml(label, value, tone = "") {
  return `<span class="cleanup-stat${tone ? ` ${tone}` : ""}"><b>${value}</b> ${label}</span>`;
}

function renderCleanup() {
  const data = state.cleanup;
  const running = Boolean(data && data.running);
  const summary = (data && data.summary) || {
    count: 0, bytes: 0, projects: 0, error_count: 0,
    skipped: { shared: 0, outside: 0 }, analyzed_at: null, stale: false,
  };
  const analyzed = Boolean(summary.analyzed_at);
  const stale = Boolean(summary.stale);
  const skipped = summary.skipped || { shared: 0, outside: 0 };

  els.cleanupScanBtn.disabled = running;
  els.cleanupScanBtn.textContent = running ? "Analyzing…" : "Analyze";
  els.cleanupProgress.hidden = !running;
  if (running) {
    const done = data.done || 0;
    const total = data.total || 0;
    els.cleanupFill.style.width = total ? `${Math.max(3, Math.round((done / total) * 100))}%` : "3%";
    els.cleanupPhase.textContent = total
      ? `${done} / ${total} projects · ${data.current || ""}`
      : "Opening projects…";
  }

  if (running) {
    els.cleanupSummary.textContent = "Reading every project and comparing the arrangements — the list below stays usable.";
  } else if (stale && analyzed) {
    els.cleanupSummary.textContent = "This analysis is out of date because files came back from the trash. Run it again to see the current state.";
  } else if (analyzed) {
    els.cleanupSummary.textContent = summary.count
      ? `${countLabel(summary.count, "unused audio file", "unused audio files")} · ${fmtBytes(summary.bytes)} could be freed.`
      : `No unused audio clips in ${countLabel(summary.projects, "project", "projects")}.`;
  } else {
    els.cleanupSummary.textContent = "Audio clips that are on the timeline in no arrangement at all. They go to a temporary trash folder first, so you can listen to them and put them back.";
  }

  els.cleanupHint.hidden = running || analyzed;
  els.cleanupStats.hidden = running || !analyzed;
  if (!running && analyzed) {
    const stats = [];
    stats.push(cleanupStatHtml(summary.count === 1 ? "file" : "files", summary.count));
    stats.push(cleanupStatHtml("to free up", fmtBytes(summary.bytes)));
    stats.push(cleanupStatHtml(summary.projects === 1 ? "project read" : "projects read", summary.projects));
    if (summary.analyzed_at) {
      stats.push(`<span class="cleanup-stat muted" title="${esc(exactDate(summary.analyzed_at))}">Analyzed ${fmtDate(summary.analyzed_at)}</span>`);
    }
    if (summary.error_count) {
      stats.push(cleanupStatHtml(summary.error_count === 1 ? "project unreadable" : "projects unreadable", summary.error_count, "warn"));
    }
    if (skipped.shared || skipped.outside) {
      const parts = [];
      if (skipped.shared) parts.push(`${skipped.shared} shared with another project`);
      if (skipped.outside) parts.push(`${skipped.outside} outside the project folder`);
      stats.push(`<span class="cleanup-stat muted">Left alone: ${parts.join(", ")}</span>`);
    }
    if (stale) stats.push(`<span class="cleanup-stat warn">out of date</span>`);
    els.cleanupStats.innerHTML = stats.join("");
  }

  const errors = (data && data.errors) || [];
  els.cleanupErrors.hidden = !errors.length;
  if (errors.length) {
    els.cleanupErrors.innerHTML = `<strong>${countLabel(errors.length, "project", "projects")} could not be read</strong>
      <p class="muted small">These projects were skipped, so their files are not in the list below. Fix the file or the share and run the analysis again.</p>
      <ul>${errors.map((entry) => `<li><span class="cleanup-name">${esc(entry.name || "(unknown project)")}</span> <span class="muted small">${esc(entry.error || "")}</span></li>`).join("")}</ul>`;
  }

  const fitsAnything = cleanupItems().length > 0;
  els.cleanupToolbar.hidden = !analyzed && !fitsAnything;
  const items = visibleCleanupItems();
  const grouped = state.cleanupGroup;
  els.cleanupList.classList.toggle("grouped", grouped);
  if (!items.length) {
    els.cleanupList.innerHTML = "";
  } else if (grouped) {
    els.cleanupList.innerHTML = cleanupGroups(items).map((group) => {
      const collapsed = state.cleanupCollapsed.has(group.key);
      const chosen = group.items.filter((item) => state.cleanupSelected.has(cleanupKey(item))).length;
      const bytes = group.items.reduce((sum, item) => sum + (item.size || 0), 0);
      return `<section class="cleanup-group" data-cleanup-group="${esc(group.key)}">
        <header class="cleanup-group-head">
          <input type="checkbox" data-cleanup-group-pick="${esc(group.key)}" ${chosen === group.items.length ? "checked" : ""} ${chosen && chosen < group.items.length ? "data-partial=\"1\"" : ""} aria-label="Select every file of ${esc(group.project)}">
          <button type="button" class="cleanup-group-toggle" data-cleanup-group-toggle="${esc(group.key)}" aria-expanded="${collapsed ? "false" : "true"}" title="${collapsed ? "Expand" : "Collapse"}">${collapsed ? "▸" : "▾"}</button>
          <div class="cleanup-group-title">
            <strong>${esc(group.project)}</strong>
            <span class="muted small" title="${esc(group.dir)}">${esc(group.dir)}</span>
          </div>
          <span class="cleanup-group-meta">${countLabel(group.items.length, "file", "files")} · ${fmtBytes(bytes)}</span>
        </header>
        ${collapsed ? "" : `<div class="cleanup-group-body">${group.items.map(cleanupRowHtml).join("")}</div>`}
      </section>`;
    }).join("");
  } else {
    els.cleanupList.innerHTML = items.map(cleanupRowHtml).join("");
  }

  const nothingYet = !analyzed && !items.length;
  els.cleanupEmpty.hidden = nothingYet || items.length > 0;
  if (!nothingYet && !items.length) {
    els.cleanupEmpty.innerHTML = cleanupItems().length
      ? `<strong>Nothing matches</strong><p>Clear the search or lower the size filter to see the ${countLabel(cleanupItems().length, "file", "files")} that were found.</p>`
      : `<strong>Nothing to clean up</strong><p>Every audio clip in your projects is on the timeline, or is used elsewhere in your index.</p>`;
  }

  els.cleanupActions.hidden = !items.length;
  const chosenCount = state.cleanupSelected.size;
  els.cleanupSelected.textContent = chosenCount
    ? `${countLabel(chosenCount, "file", "files")} · ${fmtBytes(selectedCleanupBytes())}`
    : "Nothing selected";
  els.cleanupTrashBtn.disabled = !chosenCount || running;
  els.cleanupTrashBtn.textContent = chosenCount
    ? `Move ${countLabel(chosenCount, "file", "files")} to trash`
    : "Move to trash";
  const allShown = items.length > 0
    && items.every((item) => state.cleanupSelected.has(cleanupKey(item)));
  els.cleanupSelectAll.textContent = allShown ? "Clear selection" : "Select all shown";

  for (const box of els.cleanupList.querySelectorAll("[data-partial]")) box.indeterminate = true;
  const trashEmpty = els.trashEmptyBtn;
  if (trashEmpty) {
    const totals = (data && data.trash_totals) || { files: 0 };
    trashEmpty.disabled = !totals.files;
  }
}

function renderTrash() {
  const batches = (state.cleanup && state.cleanup.trash) || [];
  const visible = batches.filter((batch) => batch.items.some((item) => !item.restored));
  const totals = (state.cleanup && state.cleanup.trash_totals) || { files: 0, bytes: 0, batches: 0 };
  els.trashSection.hidden = !visible.length;
  els.trashSummary.textContent = visible.length
    ? `${countLabel(totals.files, "file", "files")} · ${fmtBytes(totals.bytes)} · ${countLabel(visible.length, "round", "rounds")}`
    : "";
  els.trashList.innerHTML = visible.map((batch) => {
    const items = batch.items.filter((item) => !item.restored);
    const gone = (batch.skipped || []).length;
    return `<div class="trash-batch">
      <div class="trash-batch-head">
        <div>
          <strong>${esc(fmtDate(batch.created_at))}</strong>
          <span class="muted small">${countLabel(items.length, "file", "files")} · ${fmtBytes(batch.bytes)}${gone ? ` · ${countLabel(gone, "file", "files")} already gone` : ""}</span>
        </div>
        <div class="trash-actions">
          <button type="button" class="btn btn-ghost btn-mini" data-trash-restore="${batch.id}">Restore all</button>
          <button type="button" class="btn btn-ghost btn-mini" data-trash-purge="${batch.id}">Delete all</button>
        </div>
      </div>
      <div class="cleanup-list">${items.map((item) => `
        <article class="cleanup-row trash-row">
          <span></span>
          <button type="button" class="play-btn" data-trash-play="${batch.id}" data-trash-item="${item.id}" data-trash-name="${esc(item.name)}" title="Listen" aria-label="Play ${esc(item.name)}">▶</button>
          <div class="cleanup-main">
            <strong class="cleanup-name" title="${esc(item.original)}">${esc(item.name)}</strong>
            <span class="cleanup-meta">${esc(item.project || "")}${item.channel_name ? ` · ${esc(item.channel_name)}` : ""}${item.exists ? "" : " · file missing"}</span>
          </div>
          <span class="cleanup-meta cleanup-dir" title="${esc(item.original)}">${esc(pathDir(item.original))}</span>
          <span class="cleanup-size">${fmtBytes(item.size)}</span>
          <span class="cleanup-meta">${item.moved_at ? fmtDate(item.moved_at) : ""}</span>
          <span class="trash-row-actions">
            <button type="button" class="btn btn-ghost btn-mini" data-trash-restore-item="${batch.id}" data-trash-row="${item.id}">Restore</button>
            <button type="button" class="btn btn-ghost btn-mini" data-trash-purge-item="${batch.id}" data-trash-row="${item.id}">Delete</button>
          </span>
        </article>`).join("")}</div>
    </div>`;
  }).join("");
}

async function startCleanup() {
  try {
    await api("/api/cleanup/scan", { method: "POST", body: {} });
    state.cleanupSelected.clear();
    toast("Analysis started — your projects are read in the background.");
    loadCleanup();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function trashCleanupSelection() {
  const chosen = cleanupItems().filter((item) => state.cleanupSelected.has(cleanupKey(item)));
  if (!chosen.length) return;
  const bytes = chosen.reduce((sum, item) => sum + (item.size || 0), 0);
  const question = `Move ${countLabel(chosen.length, "file", "files")} (${fmtBytes(bytes)}) to the trash?\n\n`
    + "Nothing is deleted: you can listen to them in the trash and put them back.";
  if (!confirm(question)) return;
  try {
    const result = await api("/api/cleanup/trash", {
      method: "POST",
      body: {
        items: chosen.map((item) => ({
          project_id: item.project_id,
          channel: item.channel,
          path: item.path,
        })),
      },
    });
    state.cleanupSelected.clear();
    let message = `${countLabel(result.moved, "file", "files")} moved to the trash`;
    if (result.skipped) message += ` · ${result.skipped} skipped`;
    toast(message, result.moved ? "" : "error");
    await loadCleanup();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function restoreTrash(batchId, itemId) {
  const what = itemId ? "this file" : "every file in this round";
  if (!confirm(`Put ${what} back at the original spot?`)) return;
  try {
    const result = await api("/api/cleanup/restore", {
      method: "POST",
      body: itemId ? { batch: batchId, items: [itemId] } : { batch: batchId },
    });
    const failed = (result.failed || []).length;
    toast(`${countLabel(result.restored, "file", "files")} restored`
      + (failed ? ` · ${failed} failed: ${result.failed[0].error}` : ""),
      failed ? "error" : "");
    await loadCleanup();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function purgeTrash(batchId, itemId) {
  const what = itemId ? "this file" : "every file in this round";
  if (!confirm(`Delete ${what} for good? This cannot be undone.`)) return;
  try {
    const result = await api("/api/cleanup/purge", {
      method: "POST",
      body: itemId ? { batch: batchId, items: [itemId] } : { batch: batchId },
    });
    toast(`${countLabel(result.removed, "file", "files")} deleted · ${fmtBytes(result.bytes)} freed`);
    await loadCleanup();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function emptyTrash() {
  const totals = (state.cleanup && state.cleanup.trash_totals) || { files: 0, bytes: 0 };
  if (!totals.files) return;
  if (!confirm(`Delete ${countLabel(totals.files, "file", "files")} (${fmtBytes(totals.bytes)}) for good? This cannot be undone.`)) {
    return;
  }
  try {
    const result = await api("/api/cleanup/empty", { method: "POST", body: {} });
    toast(`${countLabel(result.removed, "file", "files")} deleted · ${fmtBytes(result.bytes)} freed`);
    await loadCleanup();
  } catch (error) {
    toast(error.message, "error");
  }
}

/* --------------------------------------------------------------- relax */

const RELAX_AUTO_KEY = "flpScanner.relaxAuto";
const RELAX_EQ_KEY = "flpScanner.relaxEq";
const EQ_MIN_BANDS = 5;
const EQ_MAX_BANDS = 20;
const EQ_DEFAULT_BANDS = 10;
const EQ_MIN_FREQ = 32;
const EQ_MAX_FREQ = 16000;
const relax = {
  active: false,
  auto: true,
  project: null,
  seen: [],
  token: 0,
  silent: 0,
  eq: null,
  eqSaved: false,
  eqProjectId: null,
};
let relaxEqStore = loadRelaxEqStore();
let relaxEqTimer = null;
let relaxMediaSource = null;

function eqFrequencies(count) {
  const bands = Math.min(EQ_MAX_BANDS, Math.max(EQ_MIN_BANDS, Math.round(Number(count)) || EQ_DEFAULT_BANDS));
  return Array.from({ length: bands }, (_, index) => (
    EQ_MIN_FREQ * ((EQ_MAX_FREQ / EQ_MIN_FREQ) ** (index / (bands - 1)))
  ));
}

function normalizeRelaxEq(raw) {
  const bands = Math.min(
    EQ_MAX_BANDS,
    Math.max(EQ_MIN_BANDS, Math.round(Number(raw && raw.bands)) || EQ_DEFAULT_BANDS),
  );
  const values = raw && Array.isArray(raw.gains) ? raw.gains : [];
  const gains = Array.from({ length: bands }, (_, index) => {
    const value = Number(values[index]);
    return Number.isFinite(value) ? Math.max(-12, Math.min(12, Math.round(value * 2) / 2)) : 0;
  });
  const gainValue = Number(raw && raw.gainDb);
  return {
    bands,
    gains,
    gainDb: Number.isFinite(gainValue) ? Math.max(-12, Math.min(12, Math.round(gainValue * 2) / 2)) : 0,
    bass: Boolean(raw && raw.bass),
  };
}

function defaultRelaxEq(bands = EQ_DEFAULT_BANDS) {
  return normalizeRelaxEq({ bands });
}

function loadRelaxEqStore() {
  try {
    const parsed = JSON.parse(localStorage.getItem(RELAX_EQ_KEY) || "{}");
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function writeRelaxEqStore() {
  try {
    localStorage.setItem(RELAX_EQ_KEY, JSON.stringify(relaxEqStore));
  } catch {
    /* opslag vol of privémodus: de EQ geldt dan alleen voor deze sessie */
  }
}

function eqIsDefault(eq) {
  return eq.bands === EQ_DEFAULT_BANDS && eq.gainDb === 0 && !eq.bass
    && eq.gains.every((value) => value === 0);
}

function saveRelaxEqNow() {
  if (!relax.eq || !relax.eqProjectId) return;
  const id = String(relax.eqProjectId);
  if (eqIsDefault(relax.eq)) {
    delete relaxEqStore[id];
    relax.eqSaved = false;
  } else {
    relaxEqStore[id] = {
      bands: relax.eq.bands,
      gains: [...relax.eq.gains],
      gainDb: relax.eq.gainDb,
      bass: relax.eq.bass,
    };
    relax.eqSaved = true;
  }
  writeRelaxEqStore();
  updateRelaxEqSavedText();
}

function scheduleRelaxEqSave() {
  clearTimeout(relaxEqTimer);
  relaxEqTimer = setTimeout(saveRelaxEqNow, 250);
}

function flushRelaxEqSave() {
  clearTimeout(relaxEqTimer);
  relaxEqTimer = null;
  saveRelaxEqNow();
}

function remapRelaxEq(eq, bands) {
  const nextBands = Math.min(EQ_MAX_BANDS, Math.max(EQ_MIN_BANDS, Math.round(Number(bands)) || EQ_DEFAULT_BANDS));
  if (!eq) return defaultRelaxEq(nextBands);
  if (eq.bands === nextBands) return eq;
  const oldFreqs = eqFrequencies(eq.bands);
  const newFreqs = eqFrequencies(nextBands);
  const log = (value) => Math.log2(value);
  const gains = newFreqs.map((frequency) => {
    const position = log(frequency);
    if (position <= log(oldFreqs[0])) return eq.gains[0];
    if (position >= log(oldFreqs[oldFreqs.length - 1])) return eq.gains[eq.gains.length - 1];
    let index = 1;
    while (index < oldFreqs.length && log(oldFreqs[index]) < position) index += 1;
    const low = oldFreqs[index - 1];
    const high = oldFreqs[index];
    const ratio = (position - log(low)) / (log(high) - log(low));
    const value = eq.gains[index - 1] + (eq.gains[index] - eq.gains[index - 1]) * ratio;
    return Math.max(-12, Math.min(12, Math.round(value * 2) / 2));
  });
  return { bands: nextBands, gains, gainDb: eq.gainDb, bass: eq.bass };
}

function fmtEqGain(value, withUnit = true) {
  const rounded = Math.round((Number(value) || 0) * 2) / 2;
  const text = rounded > 0 ? `+${rounded}` : String(rounded);
  return withUnit ? `${text} dB` : text;
}

function fmtEqFreq(frequency) {
  if (frequency >= 1000) {
    const value = frequency / 1000;
    return `${Number(value.toFixed(value >= 10 ? 0 : 1))} kHz`;
  }
  return `${Math.round(frequency)} Hz`;
}

function updateRelaxEqSavedText() {
  els.relaxEqSaved.textContent = relax.eqSaved
    ? "Own EQ saved for this project."
    : "This EQ stays with this project.";
}

function renderRelaxEq() {
  const eq = relax.eq;
  if (!eq) {
    els.relaxEq.hidden = true;
    return;
  }
  els.relaxEq.hidden = false;
  if (!els.relaxEqCount.options.length) {
    els.relaxEqCount.innerHTML = Array.from(
      { length: EQ_MAX_BANDS - EQ_MIN_BANDS + 1 },
      (_, index) => EQ_MIN_BANDS + index,
    ).map((count) => `<option value="${count}">${count}</option>`).join("");
  }
  els.relaxEqCount.value = String(eq.bands);
  els.relaxEqGain.value = String(eq.gainDb);
  els.relaxEqGainOut.textContent = fmtEqGain(eq.gainDb);
  els.relaxBass.setAttribute("aria-pressed", eq.bass ? "true" : "false");
  const frequencies = eqFrequencies(eq.bands);
  els.relaxEqBands.innerHTML = eq.gains.map((gain, index) => `
    <div class="relax-eq-band">
      <output data-eq-out="${index}">${fmtEqGain(gain, false)}</output>
      <input type="range" min="-12" max="12" step="0.5" value="${gain}" data-eq-band="${index}" aria-label="${esc(fmtEqFreq(frequencies[index]))} gain">
      <span class="relax-eq-freq">${esc(fmtEqFreq(frequencies[index]))}</span>
    </div>`).join("");
  updateRelaxEqSavedText();
}

function loadRelaxEqFor(project) {
  flushRelaxEqSave();
  const stored = relaxEqStore[String(project.id)];
  relax.eq = stored ? normalizeRelaxEq(stored) : defaultRelaxEq();
  relax.eqSaved = Boolean(stored);
  relax.eqProjectId = project.id;
  applyAudioEq(relax.eq);
  renderRelaxEq();
}

function changeRelaxEqBands(count) {
  if (!relax.eq) return;
  relax.eq = remapRelaxEq(relax.eq, count);
  applyAudioEq(relax.eq);
  renderRelaxEq();
  scheduleRelaxEqSave();
}

function setRelaxEqBand(index, value) {
  if (!relax.eq || !Number.isInteger(index) || relax.eq.gains[index] === undefined) return;
  const gain = Math.max(-12, Math.min(12, Number(value) || 0));
  relax.eq.gains[index] = gain;
  const output = els.relaxEqBands.querySelector(`[data-eq-out="${index}"]`);
  if (output) output.textContent = fmtEqGain(gain, false);
  applyAudioEq(relax.eq);
  scheduleRelaxEqSave();
}

function setRelaxEqGain(value) {
  if (!relax.eq) return;
  relax.eq.gainDb = Math.max(-12, Math.min(12, Math.round((Number(value) || 0) * 2) / 2));
  els.relaxEqGainOut.textContent = fmtEqGain(relax.eq.gainDb);
  applyAudioEq(relax.eq);
  scheduleRelaxEqSave();
}

function toggleRelaxBass() {
  if (!relax.eq) return;
  relax.eq.bass = !relax.eq.bass;
  els.relaxBass.setAttribute("aria-pressed", relax.eq.bass ? "true" : "false");
  applyAudioEq(relax.eq);
  scheduleRelaxEqSave();
}

function resetRelaxEq() {
  if (!relax.eq) return;
  const bands = relax.eq.bands;
  relax.eq = defaultRelaxEq(bands);
  applyAudioEq(relax.eq);
  renderRelaxEq();
  scheduleRelaxEqSave();
}

function loadRelaxAuto() {
  try {
    return localStorage.getItem(RELAX_AUTO_KEY) !== "0";
  } catch {
    return true;
  }
}

relax.auto = loadRelaxAuto();

function saveRelaxAuto() {
  try {
    localStorage.setItem(RELAX_AUTO_KEY, relax.auto ? "1" : "0");
  } catch {
    /* instelling blijft dan alleen voor deze sessie */
  }
}

function syncRelaxAuto() {
  els.relaxAutoIdle.checked = relax.auto;
  els.relaxAutoLive.checked = relax.auto;
}

function setRelaxHint(text) {
  els.relaxHint.hidden = !text;
  els.relaxHint.textContent = text || "";
}

function relaxKindLabel(project) {
  return project.kind === "logic" ? "Logic Pro" : "FL Studio";
}

function renderRelaxList() {
  const lists = state.lists || [];
  els.relaxList.innerHTML = [
    '<option value="">Add to list…</option>',
    ...lists.map((item) => `<option value="${item.id}">${esc(item.name)} (${item.count})</option>`),
    '<option value="__new__">＋ New list…</option>',
  ].join("");
  els.relaxList.value = "";
}

function syncRelaxOpen() {
  const project = relax.project;
  const button = els.relaxOpen;
  if (!button) return;
  const logic = project && project.kind === "logic";
  const name = logic ? "Logic Pro" : "FL Studio";
  button.textContent = `Open in ${name}`;
  button.title = project
    ? `Open this project in ${name}`
    : `Open the project in ${name}`;
  button.disabled = !project;
}

/* De knop start het project in FL Studio (of Logic) op deze machine: dezelfde
   route als de knop in het detailpaneel. */
async function openRelaxProject() {
  const project = relax.project;
  const button = els.relaxOpen;
  if (!project) return;
  const name = project.kind === "logic" ? "Logic Pro" : "FL Studio";
  if (button) button.disabled = true;
  try {
    await api(`/api/projects/${project.id}/launch`, { method: "POST", body: { target: "file" } });
    toast(`${name} started.`);
  } catch (error) {
    toast(error.message, "error");
  } finally {
    if (button) button.disabled = false;
  }
}

function syncRelaxFavorite() {
  const on = Boolean(relax.project && relax.project.favorite);
  els.relaxFav.setAttribute("aria-pressed", on ? "true" : "false");
  els.relaxFav.textContent = on ? "★ Favorited" : "★ Favorite";
  els.relaxFav.title = on ? "Remove from favorites (F)" : "Mark as favorite (F)";
}

async function toggleRelaxFavorite() {
  const project = relax.project;
  if (!project) return;
  const value = !project.favorite;
  try {
    const data = await api(`/api/projects/${project.id}/favorite`, {
      method: "POST",
      body: { value },
    });
    project.favorite = Boolean(data.favorite);
    syncRelaxFavorite();
    toast(project.favorite ? "Marked as favorite" : "Favorite removed");
    loadFacets();
  } catch (error) {
    toast(error.message, "error");
  }
}

function renderRelaxProject(project, token) {
  els.relaxKind.textContent = relaxKindLabel(project);
  els.relaxTitle.textContent = baseTitle(project);
  els.relaxPath.textContent = relPath(project);
  const meta = [];
  if (project.tempo) meta.push(`${fmtBpm(project.tempo)} BPM`);
  if (project.samples_total) meta.push(`${project.samples_total} samples`);
  if (project.category) meta.push(project.category);
  if (project.render_name) meta.push(`render: ${project.render_name}`);
  els.relaxMeta.innerHTML = meta
    .map((value) => `<span class="relax-chip" title="${esc(value)}">${esc(value)}</span>`)
    .join("");
  syncRelaxFavorite();
  syncRelaxOpen();
  renderRelaxList();
  els.relaxPlayer.innerHTML = "";
  els.relaxPlayer.hidden = false;
  stopRelaxAudio();
  loadRelaxEqFor(project);
  setRelaxHint("");
  if (project.kind !== "logic" && project.preview_url) {
    showRelaxRender("Render", project.render_name || project.name, project.preview_url, token, false);
  }
}

function stopRelaxAudio() {
  els.relaxAudio.onended = null;
  els.relaxAudio.onerror = null;
  els.relaxAudio.pause();
  els.relaxAudio.removeAttribute("src");
  els.relaxRenderBlock.hidden = true;
  els.relaxRenderName.textContent = "";
  try {
    els.relaxAudio.load();
  } catch {
    /* niets te doen */
  }
}

function ensureRelaxMediaSource() {
  if (relaxMediaSource) return;
  const ctx = ensureAudioContext();
  if (!ctx || !songPlayer.eq) return;
  try {
    relaxMediaSource = ctx.createMediaElementSource(els.relaxAudio);
    relaxMediaSource.connect(songPlayer.eq.input);
  } catch {
    relaxMediaSource = null;
  }
}

function showRelaxRender(label, name, url, token, autoplay) {
  const audio = els.relaxAudio;
  audio.onended = null;
  audio.onerror = null;
  audio.pause();
  audio.removeAttribute("src");
  els.relaxRenderBlock.hidden = false;
  els.relaxRenderLabel.textContent = label;
  els.relaxRenderName.textContent = name || "";
  ensureRelaxMediaSource();
  audio.src = url;
  audio.onended = () => {
    if (!relax.active || token !== relax.token) return;
    relaxTrackEnded();
  };
  audio.onerror = () => {
    if (token !== relax.token) return;
    setRelaxHint("Could not play the audio.");
  };
  if (!autoplay) return;
  if (songPlayer.playing) pausePlayer();
  const ctx = ensureAudioContext();
  if (ctx && ctx.state !== "running") ctx.resume().catch(() => { /* blijft geblokkeerd */ });
  audio.play().then(() => {
    if (token === relax.token) relax.silent = 0;
  }).catch(() => {
    if (token === relax.token) {
      setRelaxHint("The browser is blocking the sound. Click ▶ on the player.");
    }
  });
}

function playRelaxAudio(url, token, label = "Render", name = "") {
  els.relaxPlayer.hidden = true;
  showRelaxRender(label, name, url, token, true);
}

function relaxTrackEnded() {
  if (!relax.active) return;
  if (relax.auto) nextRelaxProject();
  else setRelaxHint("Done. Click Next for the next track.");
}

function skipRelaxTrack(token, message, delay = 1200) {
  setRelaxHint(message);
  relax.silent += 1;
  if (relax.silent >= 8) {
    stopRelax("I found no playable projects in your index. FLPs need samples; Logic projects need a render next to them.");
    return;
  }
  setTimeout(() => {
    if (relax.active && token === relax.token) nextRelaxProject();
  }, delay);
}

async function fetchRelaxProject() {
  const params = new URLSearchParams();
  if (relax.seen.length) params.set("exclude", relax.seen.slice(-30).join(","));
  const query = params.toString();
  const data = await api(`/api/random${query ? `?${query}` : ""}`);
  return data.project || null;
}

async function startRelaxProject(project, token) {
  if (project.kind === "logic") {
    if (project.preview_url) {
      playRelaxAudio(project.preview_url, token, "Render", project.render_name || project.name);
      return;
    }
    setRelaxHint("No render; looking for audio in the Logic bundle…");
    const files = await bundleAudioFiles(project.id);
    if (!relax.active || token !== relax.token) return;
    if (!files.length) {
      skipRelaxTrack(token, "No render and no audio in the Logic bundle; next…");
      return;
    }
    setRelaxHint(`No render; playing “${files[0].name}” from the bundle.`);
    playRelaxAudio(files[0].url, token, "Bundle audio", files[0].name);
    return;
  }

  setRelaxHint("Loading the FLP player…");
  await loadProjectPlayer(
    project.id,
    els.relaxPlayer,
    () => relax.active && relax.project?.id === project.id && token === relax.token,
    { lazy: false },
  );
  if (!relax.active || token !== relax.token) return;
  if (!songPlayer.data) {
    skipRelaxTrack(token, "This project could not be loaded; next…");
    return;
  }
  if (songPlayer.events.length) {
    setRelaxHint("");
    await playFrom(0);
    if (token !== relax.token) return;
    if (songPlayer.playing || songPlayer.pendingStart !== null) relax.silent = 0;
    return;
  }
  if (project.preview_url) {
    setRelaxHint("No samples in this FLP; playing the render next to it.");
    playRelaxAudio(project.preview_url, token, "Render", project.render_name || project.name);
    return;
  }
  skipRelaxTrack(token, "No playable samples in this project; next…");
}

async function nextRelaxProject() {
  if (!relax.active) return;
  const token = ++relax.token;
  stopProjectPlayer();
  stopRelaxAudio();
  setRelaxHint("Choosing the next track…");
  if (els.relaxPlayer) els.relaxPlayer.innerHTML = "";
  try {
    let project = await fetchRelaxProject();
    if (!relax.active || token !== relax.token) return;
    if (!project && relax.seen.length) {
      relax.seen = [];
      project = await fetchRelaxProject();
    }
    if (!relax.active || token !== relax.token) return;
    if (!project) {
      stopRelax("No playable projects found. FLPs need samples; Logic projects need a render next to them.");
      return;
    }
    relax.project = project;
    relax.seen.push(project.id);
    if (relax.seen.length > 30) relax.seen = relax.seen.slice(-30);
    renderRelaxProject(project, token);
    await startRelaxProject(project, token);
  } catch (error) {
    if (relax.active && token === relax.token) setRelaxHint(error.message);
  }
}

function startRelax() {
  if (relax.active) return;
  relax.active = true;
  relax.seen = [];
  relax.silent = 0;
  relax.project = null;
  relax.eq = null;
  relax.eqProjectId = null;
  relax.eqSaved = false;
  els.relaxIdle.hidden = true;
  els.relaxStage.hidden = false;
  els.relaxEq.hidden = true;
  setRelaxHint("");
  nextRelaxProject();
}

function stopRelax(hint = "") {
  flushRelaxEqSave();
  relax.active = false;
  relax.token += 1;
  relax.project = null;
  syncRelaxOpen();
  stopProjectPlayer();
  stopRelaxAudio();
  applyAudioEq(null);
  relax.eq = null;
  relax.eqProjectId = null;
  relax.eqSaved = false;
  els.relaxPlayer.innerHTML = "";
  els.relaxEq.hidden = true;
  els.relaxEqBands.innerHTML = "";
  els.relaxStage.hidden = true;
  els.relaxIdle.hidden = false;
  els.relaxIdleHint.textContent = hint;
  setRelaxHint("");
  syncRelaxAuto();
}

function enterRelax() {
  state.view = "relax";
  state.collection = "";
  state.list = "";
  state.page = 0;
  closeInlineFlp();
  if (!els.playerAudio.paused) els.playerAudio.pause();
  els.relaxIdleHint.textContent = "";
  renderRelaxList();
  syncRelaxAuto();
  applyViewVisibility();
  updateCounts();
  els.relaxPage.scrollIntoView({ block: "start" });
}

function leaveRelax() {
  stopRelax();
  state.view = "all";
  resetPageAndLoad();
  updateCounts();
}

function enterDuplicates() {
  state.view = "duplicates";
  state.dupPage = 0;
  state.collection = "";
  state.list = "";
  state.q = "";
  state.category = "";
  state.plugin = "";
  state.bpmMin = "";
  state.bpmMax = "";
  els.search.value = "";
  els.clearSearch.hidden = true;
  els.bpmMin.value = "";
  els.bpmMax.value = "";
  state.page = 0;
  renderFacets();
  updateCounts();
  loadProjects();
}

function leaveDuplicates() {
  state.view = "all";
  state.page = 0;
  renderFacets();
  updateCounts();
  loadProjects();
}

async function loadDuplicates() {
  try {
    const data = await api(`/api/duplicates?page=${state.dupPage}&page_size=${DUP_PAGE_SIZE}`);
    state.dupGroups = data.groups;
    state.dupTotal = data.total;
    state.dupSummary = { copies: data.copies, wasted: data.wasted };
    renderDuplicates();
    renderDuplicatesMeta();
    renderDuplicatesPager();
  } catch (error) {
    toast(error.message, "error");
  }
}

function duplicateCopyRow(item, isKeep) {
  const title = baseTitle(item);
  const meta = [];
  if (item.favorite) meta.push('<span class="dup-copy-fav" title="Favorite">★</span>');
  if (item.tempo) meta.push(`${fmtBpm(item.tempo)} BPM`);
  meta.push(fmtDate(item.mtime));
  return `<li class="dup-copy${isKeep ? " keep" : ""}" data-open="${item.id}" title="${esc(item.path)}" tabindex="0">
    <span class="dup-mark">${isKeep ? "listed" : "duplicate"}</span>
    <span class="dup-copy-main">
      <strong>${esc(title)}</strong>
      <span class="dup-copy-path">${esc(relPath(item))}</span>
    </span>
    <span class="dup-copy-meta">${meta.join(" · ")}</span>
  </li>`;
}

function renderDuplicates() {
  const groups = state.dupGroups;
  const total = state.dupTotal;
  const copies = state.dupSummary ? state.dupSummary.copies : 0;
  const wasted = state.dupSummary ? state.dupSummary.wasted : 0;

  els.dupSummary.textContent = total
    ? `${total} group${total === 1 ? "" : "s"} · ${copies} files · ${fmtBytes(wasted)} duplicated. `
      + "One copy per group (the oldest or your favorite) stays in the main list; nothing is removed from disk."
    : "";

  if (!total) {
    els.dupGroups.innerHTML = "";
    els.dupEmpty.innerHTML = "<strong>No duplicate files</strong><p>Every project in the index has unique content.</p>";
    els.dupEmpty.hidden = false;
    return;
  }
  els.dupEmpty.hidden = true;
  els.dupGroups.innerHTML = groups.map((group) => {
    const rows = [group.keep, ...group.copies].filter(Boolean);
    return `<article class="dup-group">
      <header class="dup-group-head">
        <span class="badge dup">${group.count}× the same file</span>
        <span class="muted">${fmtBytes(group.size)} per kopie · ${fmtBytes(group.wasted)} dubbel</span>
      </header>
      <ul class="dup-copies">
        ${rows.map((item, index) => duplicateCopyRow(item, index === 0)).join("")}
      </ul>
    </article>`;
  }).join("");
}

function renderDuplicatesMeta() {
  const total = state.dupTotal;
  const copies = state.dupSummary ? state.dupSummary.copies : 0;
  const wasted = state.dupSummary ? state.dupSummary.wasted : 0;
  els.resultCount.textContent = `${total} group${total === 1 ? "" : "s"}`;
  els.filterSummary.textContent = total ? `· ${copies} files · ${fmtBytes(wasted)} duplicated` : "";
  activeFilterChips();
}

function renderDuplicatesPager() {
  const pages = Math.max(1, Math.ceil(state.dupTotal / DUP_PAGE_SIZE));
  els.dupPager.hidden = state.dupTotal <= DUP_PAGE_SIZE;
  els.dupPageInfo.textContent = `${state.dupPage + 1} / ${pages}`;
  els.dupPrev.disabled = state.dupPage <= 0;
  els.dupNext.disabled = state.dupPage + 1 >= pages;
}

async function loadState() {
  try {
    const data = await api(`/api/state${autosaveQuery()}`);
    state.offline = false;
    applyState(data);
  } catch (error) {
    // Bij een poll elke 0,8 s zou een gestopte app tientallen meldingen geven.
    if (error.network) {
      if (!state.offline) {
        state.offline = true;
        toast(error.message, "error");
      }
      return;
    }
    toast(error.message, "error");
  }
}

function applyState(data) {
  state.stats = data.stats;
  state.roots = data.roots;
  state.exportDir = data.export_dir || "";
  state.sampleRoots = data.sample_roots;
  state.mappings = data.mappings;
  state.indexSamples = data.index_samples;
  if (!scanSpeedSaving && !scanSpeedSaveTimer
      && !(document.activeElement && document.activeElement.matches?.("[data-scan-speed]"))) {
    state.scanSpeed = typeof data.scan_speed === "number"
      ? normalizeScanSpeed(data.scan_speed) || 1
      : state.scanSpeed;
    renderScanSpeed();
  }
  state.nativePicker = Boolean(data.native_picker);
  state.onboarded = Boolean(data.onboarded);
  state.index = data.index || null;
  state.audio = data.audio || null;
  const wasRunning = state.wasScanning;
  // Tijdens een scan groeit de index; de lijst ververst zichzelf zodra er
  // nieuwe treffers zijn, zodat je niet hoeft te wachten tot de scan klaar is.
  const signature = [
    data.stats ? data.stats.total : 0,
    data.audio ? data.audio.total : 0,
    data.scan.projects_new || 0,
    data.scan.projects_parsed || 0,
  ].join(":");
  if (state.liveSignature && signature !== state.liveSignature) state.liveDirty = true;
  state.liveSignature = signature;
  state.scan = data.scan;
  state.wasScanning = Boolean(data.scan.running);
  if (!data.scan.running) state.liveDirty = false;
  if (wasRunning && !data.scan.running) {
    state.justFinished = true;
    setTimeout(() => { state.justFinished = false; }, 6500);
  }
  renderScanbar();
  renderStats();
  updateCounts();
  if (wasRunning && !data.scan.running) {
    loadFacets();
    loadLabels();
    loadProjects();
    if (data.scan.error) {
      toast(data.scan.error, "error");
    } else if (data.scan.kind === "audio") {
      const count = data.audio ? data.audio.total : 0;
      toast(`Audio done — ${count} file${count === 1 ? "" : "s"} with a length`);
    } else if (data.scan.kind === "compact") {
      toast(compactMessage(data.scan));
      renderIndexInfo();
    } else if (data.scan.kind === "queries") {
      const count = data.scan.projects_seen || 0;
      toast(`Search folders — ${count} found`);
      if (state.view === "sounds") loadSounds();
    } else {
      const count = data.stats.total;
      toast(`Scan done — ${count} project${count === 1 ? "" : "s"}`);
    }
  }
  if (data.scan.running) {
    schedulePoll();
  }
}

function schedulePoll() {
  clearTimeout(state.pollTimer);
  state.pollTimer = setTimeout(async () => {
    await loadState();
    if (!(state.scan && state.scan.running)) return;
    loadFacets();
    if (state.liveDirty && canRefreshLive()) {
      state.liveDirty = false;
      await refreshLiveList();
    }
  }, 800);
}

function canRefreshLive() {
  if (review.open || state.drawerId || inlineFlp.id !== null) return false;
  if (state.selected.size) return false;
  if (state.view === "duplicates") return false;
  const dialogs = [
    els.settingsDialog, els.browserDialog, els.columnsDialog,
    els.labelsDialog, els.triageDialog, els.renderDialog,
  ];
  if (dialogs.some((dialog) => dialog && dialog.open)) return false;
  const active = document.activeElement;
  if (active && ["INPUT", "TEXTAREA", "SELECT"].includes(active.tagName)) return false;
  const now = Date.now();
  if (now - state.liveAt < 2500) return false;
  state.liveAt = now;
  return true;
}

async function refreshLiveList() {
  const y = window.scrollY;
  if (state.view === "audio") await loadAudio();
  else if (state.view === "sounds") await loadSounds();
  else if (state.view === "folders") await loadFolders();
  else await loadProjects();
  if (window.scrollY !== y) window.scrollTo(0, y);
}

/* ------------------------------------------------------------- rendering */

function renderStats() {
  const stats = state.stats;
  if (!stats) return;
  const unique = stats.unique ?? stats.total;
  els.statTotal.textContent = `${unique}`;
  els.statTotal.title = `${stats.total} files · ${stats.duplicate_saved || 0} duplicates hidden`;
  els.statSize.textContent = fmtBytes(stats.bytes);
  els.statScan.textContent = stats.last_scan ? fmtDate(stats.last_scan) : "never";
  els.statScan.title = stats.last_scan ? exactDate(stats.last_scan) : "";
  updateCounts();
}

function updateCounts() {
  const stats = state.stats;
  if (!stats) return;
  els.countAll.textContent = stats.unique ?? stats.total;
  els.countFav.textContent = stats.favorites;
  els.countMissing.textContent = stats.projects_missing;
  els.countDup.textContent = stats.duplicate_groups ?? stats.duplicates;
  els.countAudio.textContent = state.audio && state.audio.total ? state.audio.total : "";
  const soundTerms = state.sounds && state.sounds.terms ? state.sounds.terms.length : 0;
  els.countSounds.textContent = soundTerms ? String(soundTerms) : "";
  els.countAlbums.textContent = state.facets && state.facets.albums ? state.facets.albums : "";
  document.querySelectorAll(".side-item[data-view], .tab-item[data-view]").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === state.view);
  });
}

function facetButton(kind, name, count, active) {
  return `<li><button class="facet-btn${active ? " active" : ""}" data-facet="${kind}" data-value="${esc(name)}" title="${esc(name)}">
    <span>${esc(name)}</span><span class="count">${count}</span>
  </button></li>`;
}

function renderCollections() {
  const items = state.facets.collections || [];
  els.collections.innerHTML = items.length
    ? items.map((item) => `<li><button class="facet-btn${item.id === state.collection ? " active" : ""}" data-collection="${esc(item.id)}" title="${esc(item.hint || item.name)}">
        <span>${esc(item.name)}</span><span class="count">${item.count}</span>
      </button></li>`).join("")
    : '<li class="muted small">No collections yet</li>';
}

function renderLists() {
  const items = state.lists || [];
  els.lists.innerHTML = items.length
    ? items.map((item) => `<li class="list-row${String(item.id) === String(state.list) ? " active" : ""}">
        <button class="facet-btn${String(item.id) === String(state.list) ? " active" : ""}" data-list="${item.id}" title="Show the projects in “${esc(item.name)}”">
          <span>${esc(item.name)}</span><span class="count">${item.count}</span>
        </button>
        <button type="button" class="list-delete" data-delete-list="${item.id}" title="Delete this list" aria-label="Delete the list ${esc(item.name)}">✕</button>
      </li>`).join("")
    : '<li class="muted small">No lists yet</li>';
}

const listDraft = { projectId: null };
const listDeleteTimers = new Map();

function openListDialog(projectId = null) {
  listDraft.projectId = projectId;
  els.listName.value = "";
  els.listError.hidden = true;
  if (!els.listDialog.open) els.listDialog.showModal();
  setTimeout(() => els.listName.focus(), 0);
}

async function createList(name, projectId = null) {
  const body = { name };
  if (projectId) body.project_id = projectId;
  const data = await api("/api/lists", { method: "POST", body });
  state.lists = data.lists || state.lists;
  renderLists();
  if (state.view === "relax") renderRelaxList();
  loadFacets();
  return data;
}

async function submitListForm(event) {
  event.preventDefault();
  const name = els.listName.value.trim();
  if (!name) {
    els.listError.textContent = "Give the list a name.";
    els.listError.hidden = false;
    return;
  }
  const projectId = listDraft.projectId;
  try {
    const data = await createList(name, projectId);
    els.listDialog.close();
    if (projectId) toast(`Added to “${data.name}”`);
    else if (data.created) toast(`List “${data.name}” created`);
    else toast(`“${data.name}” already existed`);
  } catch (error) {
    els.listError.textContent = error.message;
    els.listError.hidden = false;
  }
}

async function addToList(listId, projectId) {
  const data = await api(`/api/lists/${listId}/items`, {
    method: "POST",
    body: { project_id: projectId, action: "add" },
  });
  const name = (state.lists || []).find((item) => String(item.id) === String(listId));
  toast(data.added.length
    ? `Added to “${name ? name.name : "list"}”`
    : `Already in “${name ? name.name : "list"}”`);
  await loadFacets();
  if (state.view === "relax") renderRelaxList();
  return data;
}

function armListDelete(button) {
  const id = String(button.dataset.deleteList);
  const armed = listDeleteTimers.get(id);
  if (armed) {
    clearTimeout(armed.timer);
    listDeleteTimers.delete(id);
    deleteList(id);
    return;
  }
  button.classList.add("armed");
  button.textContent = "Delete?";
  const timer = setTimeout(() => {
    listDeleteTimers.delete(id);
    button.classList.remove("armed");
    button.textContent = "✕";
  }, 4000);
  listDeleteTimers.set(id, { timer });
}

async function deleteList(id) {
  try {
    await api(`/api/lists/${id}`, { method: "DELETE" });
    if (String(state.list) === String(id)) state.list = "";
    toast("List deleted");
    const data = await api("/api/facets" + autosaveQuery());
    state.facets = data;
    state.lists = data.lists || [];
    renderFacets();
    if (state.view === "relax") renderRelaxList();
    resetPageAndLoad();
  } catch (error) {
    toast(error.message, "error");
  }
}

function renderFacets() {
  const { categories, plugins } = state.facets;
  renderCollections();
  renderLists();
  els.categories.innerHTML = categories.length
    ? categories.map((item) => facetButton("category", item.name, item.count, item.name === state.category)).join("")
    : '<li class="muted small">No categories yet</li>';
  els.plugins.innerHTML = plugins.length
    ? plugins.map((item) => facetButton("plugin", item.name, item.count, item.name === state.plugin)).join("")
    : '<li class="muted small">No plugins found</li>';
}

function pluginChips(plugins) {
  if (!plugins || !plugins.length) return '<span class="muted small">—</span>';
  const shown = plugins.slice(0, 4);
  const rest = plugins.length - shown.length;
  return shown.map((name) => `<span class="plugin-chip" title="${esc(name)}">${esc(name)}</span>`).join("")
    + (rest > 0 ? `<span class="plugin-chip more" title="${esc(plugins.slice(4).join(", "))}">+${rest}</span>` : "");
}

function sampleCell(item) {
  if (!item.samples_total) return '<span class="muted small">—</span>';
  if (item.samples_missing > 0) {
    return `<span class="badge warn" title="${item.samples_missing} of ${item.samples_total} samples not found">✕ ${item.samples_missing}</span>`;
  }
  return `<span class="badge ok" title="All ${item.samples_total} samples found">✓ ${item.samples_total}</span>`;
}

/* ----------------------------------------------------------- kolommen */

function defaultColumns() {
  return COLUMN_DEFS.map((def) => ({ key: def.key, visible: true }));
}

function columnWidth(key) {
  const column = state.columns.find((entry) => entry.key === key);
  const width = column && Number(column.width);
  return Number.isFinite(width) && width > 0 ? width : 0;
}

function setColumnWidth(key, width) {
  const column = state.columns.find((entry) => entry.key === key);
  if (!column) return;
  if (width) column.width = Math.round(width);
  else delete column.width;
  saveColumns();
}

function loadColumns() {
  let stored = null;
  try {
    stored = JSON.parse(localStorage.getItem(COLUMNS_KEY) || "null");
  } catch {
    stored = null;
  }
  const known = COLUMN_DEFS.map((def) => def.key);
  const result = [];
  if (Array.isArray(stored)) {
    for (const entry of stored) {
      const key = typeof entry === "string" ? entry : entry && entry.key;
      if (!known.includes(key) || result.some((column) => column.key === key)) continue;
      const column = { key, visible: !entry || entry.visible !== false };
      // Een zelf gesleepte breedte hoort bij de kolom te blijven, ook als hij
      // even verborgen was.
      const width = entry && typeof entry === "object" ? Number(entry.width) : NaN;
      if (Number.isFinite(width) && width >= COLUMN_WIDTH_MIN && width <= COLUMN_WIDTH_MAX) {
        column.width = Math.round(width);
      }
      result.push(column);
    }
  }
  for (const key of known) {
    if (!result.some((column) => column.key === key)) result.push({ key, visible: true });
  }
  const name = result.find((column) => column.key === "name");
  if (name) name.visible = true;
  return result;
}

function loadAutosavePref() {
  try {
    return localStorage.getItem(AUTOSAVE_KEY) === "1";
  } catch {
    return false;
  }
}

function loadGroupPref() {
  try {
    return localStorage.getItem(GROUP_KEY) === "1";
  } catch {
    return false;
  }
}

function renderAutosaveBtn() {
  els.autosaveBtn.setAttribute("aria-pressed", state.hideAutosaves ? "true" : "false");
  els.autosaveBtn.textContent = state.hideAutosaves ? "Autosaves hidden" : "Hide autosaves";
  els.autosaveBtn.title = state.hideAutosaves
    ? "Autosaves are hidden; click to show them again"
    : "Keep projects from Backup folders and files with “(autosaved …)” out of the list";
}

function saveColumns() {
  try {
    localStorage.setItem(COLUMNS_KEY, JSON.stringify(state.columns));
  } catch {
    /* Privémodus of volle opslag: de keuze geldt dan alleen deze sessie. */
  }
}

function columnLabel(key) {
  const def = COLUMN_DEFS.find((item) => item.key === key);
  return def ? def.label : key;
}

function visibleColumns() {
  return state.columns.filter((column) => column.visible).map((column) => column.key);
}

function activeSortDir() {
  if (state.sortDir) return state.sortDir;
  return state.sort === "title" || state.sort === "name" || state.sort === "category"
    ? "asc"
    : "desc";
}

function renderTableHead() {
  const allSelected = state.items.length > 0 && state.items.every((item) => state.selected.has(item.id));
  els.tableHead.innerHTML = `<tr>
      <th class="col-select"><input type="checkbox" data-select-all aria-label="Select everything on this page"${allSelected ? " checked" : ""}${state.items.length ? "" : " disabled"}></th>
      <th class="col-star" aria-label="Favorite"></th>
      ${visibleColumns().map((key) => {
        const sortable = SORT_KEYS[key];
        const width = key === "name" ? 0 : columnWidth(key);
        const style = width ? ` style="width:${width}px"` : "";
        // De naamkolom krijgt de ruimte die overblijft; de rest is te slepen.
        const handle = key === "name" ? "" : `<span class="col-resize" data-resize="${esc(key)}" role="separator" aria-orientation="vertical" title="Drag to change the width · double-click for the default"></span>`;
        if (!sortable) return `<th class="col-${key}"${style}>${esc(columnLabel(key))}${handle}</th>`;
        const active = state.sort === sortable.sort;
        const dir = active ? activeSortDir() : sortable.dir;
        const mark = active ? (dir === "asc" ? "▲" : "▼") : "⇅";
        return `<th class="col-${key} sortable${active ? " sorted" : ""}" aria-sort="${active ? (dir === "asc" ? "ascending" : "descending") : "none"}"${style}>
          <button type="button" class="th-sort" data-sort="${sortable.sort}" data-dir="${sortable.dir}" title="Sort by ${esc(columnLabel(key))} across all projects">
            <span class="th-label">${esc(columnLabel(key))}</span>
            <span class="sort-mark" aria-hidden="true">${mark}</span>
          </button>${handle}
        </th>`;
      }).join("")}
      <th class="col-play" aria-label="Open in FL Studio or play the preview"></th>
    </tr>`;
}

function initSortHeaders() {
  els.tableHead.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-sort]");
    if (!button) return;
    const sortKey = button.dataset.sort;
    const dir = state.sort === sortKey
      ? (activeSortDir() === "asc" ? "desc" : "asc")
      : button.dataset.dir;
    state.sort = sortKey;
    state.sortDir = dir;
    els.sort.value = sortKey;
    dropGroupingForSort();
    renderTableHead();
    resetPageAndLoad();
  });
}

function renderColumnMenu() {
  els.columnList.innerHTML = state.columns.map((column) => {
    const def = COLUMN_DEFS.find((item) => item.key === column.key);
    const locked = Boolean(def && def.locked);
    return `<li class="column-row" draggable="true" data-key="${esc(column.key)}">
      <span class="drag-grip" aria-hidden="true">⠿</span>
      <label class="column-check">
        <input type="checkbox" data-col="${esc(column.key)}"${column.visible ? " checked" : ""}${locked ? " disabled" : ""}>
        <span>${esc(columnLabel(column.key))}${locked ? ' <small class="muted">(always visible)</small>' : ""}</span>
      </label>
      <button type="button" class="col-move" data-move="-1" title="Move up" aria-label="Move ${esc(columnLabel(column.key))} up">↑</button>
      <button type="button" class="col-move" data-move="1" title="Move down" aria-label="Move ${esc(columnLabel(column.key))} down">↓</button>
    </li>`;
  }).join("");
}

function refreshTable() {
  renderTableHead();
  renderRows();
}

function moveColumn(key, delta) {
  const from = state.columns.findIndex((column) => column.key === key);
  const to = from + delta;
  if (from < 0 || to < 0 || to >= state.columns.length) return;
  const [moved] = state.columns.splice(from, 1);
  state.columns.splice(to, 0, moved);
  saveColumns();
  renderColumnMenu();
  refreshTable();
}

function initColumnResize() {
  let drag = null;
  els.tableHead.addEventListener("pointerdown", (event) => {
    const handle = event.target.closest("[data-resize]");
    if (!handle || event.button !== 0) return;
    const cell = handle.closest("th");
    if (!cell) return;
    const table = cell.closest("table");
    const nameCell = table && table.tHead ? table.tHead.querySelector("th.col-name") : null;
    const nameWidth = nameCell ? nameCell.getBoundingClientRect().width : 0;
    drag = {
      key: handle.dataset.resize,
      cell,
      startX: event.clientX,
      startWidth: cell.getBoundingClientRect().width,
      width: 0,
      // De titelkolom levert de ruimte: hij mag krimpen tot een leesbare
      // 160px, dus verder dan dat valt er niets te winnen.
      growth: Math.max(0, nameWidth - NAME_MIN_WIDTH),
    };
    document.body.classList.add("col-resizing");
    try {
      handle.setPointerCapture(event.pointerId);
    } catch {
      /* zonder capture werkt het slepen via het document ook */
    }
    event.preventDefault();
  });

  document.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const wanted = drag.startWidth + event.clientX - drag.startX;
    const width = Math.round(Math.min(
      COLUMN_WIDTH_MAX,
      drag.startWidth + drag.growth,
      Math.max(COLUMN_WIDTH_MIN, wanted),
    ));
    drag.width = width;
    drag.cell.style.width = `${width}px`;
  });

  const stop = () => {
    if (!drag) return;
    const { key, width } = drag;
    drag = null;
    document.body.classList.remove("col-resizing");
    if (width) setColumnWidth(key, width);
  };
  els.tableHead.addEventListener("pointerup", stop);
  els.tableHead.addEventListener("pointercancel", stop);
  // Buiten de kop loslaten mag de sleep ook beëindigen.
  document.addEventListener("pointerup", stop);

  els.tableHead.addEventListener("dblclick", (event) => {
    const handle = event.target.closest("[data-resize]");
    if (!handle) return;
    const cell = handle.closest("th");
    if (cell) cell.style.width = "";
    setColumnWidth(handle.dataset.resize, null);
  });
}

function initColumnMenu() {
  els.columnList.addEventListener("change", (event) => {
    const input = event.target.closest("input[data-col]");
    if (!input) return;
    const column = state.columns.find((item) => item.key === input.dataset.col);
    if (!column) return;
    column.visible = input.checked;
    saveColumns();
    refreshTable();
  });
  els.columnList.addEventListener("click", (event) => {
    const button = event.target.closest("[data-move]");
    const row = button && button.closest("[data-key]");
    if (!row) return;
    moveColumn(row.dataset.key, Number(button.dataset.move));
  });
  els.columnList.addEventListener("dragstart", (event) => {
    const row = event.target.closest(".column-row");
    if (!row) return;
    row.classList.add("dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", row.dataset.key);
  });
  els.columnList.addEventListener("dragover", (event) => {
    const dragging = els.columnList.querySelector(".column-row.dragging");
    if (!dragging) return;
    event.preventDefault();
    const target = event.target.closest(".column-row");
    if (!target || target === dragging) return;
    const rect = target.getBoundingClientRect();
    const after = event.clientY > rect.top + rect.height / 2;
    els.columnList.insertBefore(dragging, after ? target.nextSibling : target);
  });
  els.columnList.addEventListener("dragend", () => {
    const dragging = els.columnList.querySelector(".column-row.dragging");
    if (dragging) dragging.classList.remove("dragging");
    const order = [...els.columnList.querySelectorAll(".column-row")].map((row) => row.dataset.key);
    const lookup = new Map(state.columns.map((column) => [column.key, column]));
    const next = order.map((key) => lookup.get(key)).filter(Boolean);
    if (next.length !== state.columns.length) {
      renderColumnMenu();
      return;
    }
    state.columns = next;
    saveColumns();
    refreshTable();
  });
  els.columnsBtn.addEventListener("click", () => {
    renderColumnMenu();
    els.columnsDialog.showModal();
  });
  els.columnsClose.addEventListener("click", () => els.columnsDialog.close());
  els.columnsDone.addEventListener("click", () => els.columnsDialog.close());
  els.columnsReset.addEventListener("click", () => {
    state.columns = defaultColumns();
    saveColumns();
    renderColumnMenu();
    refreshTable();
    toast("Columns reset to the default layout.");
  });
}

function categoryOf(item) {
  const name = String(item.category || "").trim();
  return name || "No category";
}

function categoryTotals() {
  const totals = new Map();
  for (const entry of (state.facets && state.facets.categories) || []) {
    totals.set(String(entry.name), Number(entry.count) || 0);
  }
  return totals;
}

function visibleCategoryNames() {
  return [...new Set(state.items.map(categoryOf))];
}

function dropGroupingForSort() {
  // Groeperen per categorie kan alleen als de categorieën bij elkaar staan;
  // een andere sortering betekent dus een gewone, vlakke lijst.
  if (!state.groupCategories || state.sort === "category") return;
  state.groupCategories = false;
  try {
    localStorage.setItem(GROUP_KEY, "0");
  } catch {
    /* keuze geldt dan alleen deze sessie */
  }
}

function renderGroupButton() {
  const grouped = state.groupCategories;
  els.groupCatsBtn.setAttribute("aria-pressed", grouped ? "true" : "false");
  els.groupCatsBtn.textContent = grouped ? "Grouped by category" : "Group by category";
  els.groupCatsBtn.title = grouped
    ? "The list is grouped per category; click to show one flat list again"
    : "Group the list per category, with a header you can fold open or shut";
  els.collapseCatsBtn.hidden = !grouped;
  const names = visibleCategoryNames();
  const allCollapsed = names.length > 0 && names.every((name) => state.collapsedCats.has(name));
  els.collapseCatsBtn.textContent = allCollapsed ? "Expand all" : "Collapse all";
  els.collapseCatsBtn.disabled = names.length === 0;
}

function groupedRowsHtml(items, columns) {
  const groups = new Map();
  for (const item of items) {
    const name = categoryOf(item);
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(item);
  }
  const totals = categoryTotals();
  let html = "";
  for (const [name, rows] of groups) {
    const folded = state.collapsedCats.has(name);
    const total = Math.max(totals.get(name) || 0, rows.length);
    const count = total > rows.length ? `${rows.length} of ${total}` : `${total}`;
    const hint = total > rows.length
      ? `${rows.length} of ${total} shown on this page`
      : `${total} in this category`;
    html += `<tr class="cat-row" data-cat-row="${esc(name)}">
      <td class="cat-cell" colspan="${columns.length + 3}">
        <div class="cat-inner">
          <button type="button" class="cat-toggle" data-cat-toggle="${esc(name)}" aria-expanded="${folded ? "false" : "true"}" title="${folded ? "Expand this category" : "Fold this category shut"}">${folded ? "▸" : "▾"}</button>
          <span class="cat-name">${esc(name)}</span>
          <span class="cat-count" title="${esc(hint)}">${count} project${total === 1 ? "" : "s"}</span>
        </div>
      </td>
    </tr>`;
    if (!folded) html += rows.map((row) => projectRowHtml(row, columns)).join("");
  }
  return html;
}

function refreshGroupCounts() {
  const totals = categoryTotals();
  const shown = new Map();
  for (const item of state.items) {
    const name = categoryOf(item);
    shown.set(name, (shown.get(name) || 0) + 1);
  }
  for (const row of document.querySelectorAll("tr.cat-row")) {
    const name = row.dataset.catRow;
    const count = shown.get(name) || 0;
    const total = Math.max(totals.get(name) || 0, count);
    const label = row.querySelector(".cat-count");
    if (!label) continue;
    const text = total > count ? `${count} of ${total}` : `${total}`;
    label.textContent = `${text} project${total === 1 ? "" : "s"}`;
    label.title = total > count
      ? `${count} of ${total} shown on this page`
      : `${total} in this category`;
  }
}

function projectRowHtml(item, columns) {
  const title = baseTitle(item);
  const isLogic = item.kind === "logic";
  const sub = [];
  sub.push(`<span class="path" title="${esc(item.path)}">${esc(relPath(item))}</span>`);
  if (item.samples_missing > 0) sub.push('<span class="badge warn">samples</span>');
  if (item.kind === "logic") sub.push('<span class="badge kind">Logic</span>');
  if (item.hash) sub.push('<span class="badge dup">duplicate</span>');
  if (item.error) sub.push('<span class="badge error">read error</span>');
  const cells = {
    name: `<td class="namecell">
      <div class="pname">${isLogic ? "" : '<button class="play-btn flp" data-action="flp" aria-expanded="false" title="Open the FLP player in the list" aria-label="Open the FLP player in the list">FLP</button>'}${renderLabelDots(item)}<span class="title" title="${esc(title)}">${esc(title)}</span><span class="file">${esc(item.name)}</span></div>
      <div class="row-sub">${sub.join("")}</div>
    </td>`,
    bpm: `<td class="col-bpm">${fmtBpm(item.tempo)}</td>`,
    plugins: `<td class="col-plugins"><div class="plugins-cell">${pluginChips(item.plugins)}</div></td>`,
    cat: `<td class="col-cat"><span class="badge plain" title="${esc(item.category || "")}">${esc(item.category || "—")}</span></td>`,
    samples: `<td class="col-samples">${sampleCell(item)}</td>`,
    size: `<td class="col-size" title="${item.size} bytes">${fmtBytes(item.size)}</td>`,
    date: `<td class="col-date" title="${esc(exactDate(item.mtime))}">${fmtDate(item.mtime)}</td>`,
  };
  return `<tr data-id="${item.id}" draggable="true" class="${item.favorite ? "fav" : ""}${state.selected.has(item.id) ? " selected" : ""}" title="Drag to a label to categorise">
    <td class="col-select"><input type="checkbox" data-select="${item.id}" aria-label="Select ${esc(title)}"${state.selected.has(item.id) ? " checked" : ""}></td>
    <td class="col-star">
      <button class="star${item.favorite ? " on" : ""}" data-action="fav" aria-label="${item.favorite ? "Remove favorite" : "Mark as favorite"}" aria-pressed="${item.favorite ? "true" : "false"}" title="Favorite">★</button>
    </td>
    ${columns.map((key) => cells[key] || "").join("")}
    <td class="col-play">
      <div class="play-cell">
        <button class="play-btn" data-action="launch" title="Open this project in ${isLogic ? "Logic Pro" : "FL Studio"}" aria-label="Open this project in ${isLogic ? "Logic Pro" : "FL Studio"}">↗</button>
        <button class="play-btn${item.preview_url ? "" : " disabled"}" data-action="play"${item.preview_url ? "" : " disabled"} title="${item.preview_url ? "Play the preview" : item.kind === "logic" ? "No render; open the details to play the audio in the bundle" : "No render (.wav/.mp3) next to the project"}" aria-label="${item.preview_url ? "Play the preview" : "No preview available"}">▶</button>
      </div>
    </td>
  </tr>`;
}

function renderRows() {
  const items = state.items;
  // De lijst wordt opnieuw opgebouwd; een opengeklapte speler hoort daarbij
  // niet meer bij een rij en stopt mee in plaats van door te spelen.
  if (inlineFlp.id !== null) closeInlineFlp();
  renderGroupButton();
  if (!items.length) {
    els.rows.innerHTML = "";
    renderEmpty();
    renderSelection();
    return;
  }
  els.empty.hidden = true;
  const columns = visibleColumns();
  els.rows.innerHTML = state.groupCategories
    ? groupedRowsHtml(items, columns)
    : items.map((item) => projectRowHtml(item, columns)).join("");
  renderSelection();
}

function renderEmpty() {
  const scanning = state.scan && state.scan.running;
  let html;
  if (!state.roots.length) {
    html = `<strong>No project folders yet</strong>
      <p>Add your FL Studio folder or a mounted network share to get started.</p>
      <button class="btn btn-primary" data-action="open-settings">Set up a folder</button>`;
  } else if (state.q || state.category || state.plugin || state.view !== "all" || state.bpmMin || state.bpmMax) {
    html = `<strong>No results</strong><p>Adjust your search or filters.</p>
      <button class="btn btn-ghost" data-action="clear-filters">Clear filters</button>`;
  } else if (scanning) {
    html = `<strong>Indexing…</strong><p>New hits show up here right away — you do not have to wait for the scan to finish.</p>`;
  } else {
    html = `<strong>No projects found</strong>
      <p>The indexed folders hold no .flp files.</p>
      <button class="btn btn-ghost" data-action="open-settings">Check folders</button>`;
  }
  els.empty.innerHTML = html;
  els.empty.hidden = false;
}

function renderPager() {
  const pages = Math.max(1, Math.ceil(state.total / PAGE_SIZE));
  const page = state.page + 1;
  els.pageInfo.textContent = `${page} / ${pages}`;
  els.prevPage.disabled = state.page <= 0;
  els.nextPage.disabled = page >= pages;
}

function activeFilterChips() {
  const chips = [];
  if (state.q) chips.push(["q", `Search: ${state.q}`]);
  if (state.view === "favorites") chips.push(["view", "Favorites"]);
  if (state.view === "missing") chips.push(["view", "Missing samples"]);
  if (state.missingOnly) chips.push(["missing", "Missing samples only"]);
  if (state.view === "duplicates") chips.push(["view", "Duplicates"]);
  if (state.view === "folders") chips.push(["view", "Folders by size"]);
  const collection = (state.facets.collections || []).find((item) => item.id === state.collection);
  if (collection) chips.push(["collection", `Collectie: ${collection.name}`]);
  const list = (state.lists || []).find((item) => String(item.id) === String(state.list));
  if (list) chips.push(["list", `List: ${list.name}`]);
  if (state.labelFilter) {
    const label = state.labelFilter === "none" ? null : labelById(Number(state.labelFilter));
    chips.push(["label", `Label: ${label ? label.name : "unjudged"}`]);
  }
  if (state.category) chips.push(["category", `Category: ${state.category}`]);
  if (state.plugin) chips.push(["plugin", `Plugin: ${state.plugin}`]);
  if (state.bpmMin || state.bpmMax) {
    const range = `${state.bpmMin || "0"}–${state.bpmMax || "∞"}`;
    chips.push(["bpm", `BPM ${range}`]);
  }
  els.activeFilters.innerHTML = chips.map(([kind, label]) =>
    `<span class="chip">${esc(label)}<button data-clear="${kind}" aria-label="Remove filter">✕</button></span>`
  ).join("") + (chips.length > 1 ? '<button class="chip clear-all" data-clear="all">Clear all</button>' : "");
}

function renderResultMeta() {
  els.resultCount.textContent = `${state.total} project${state.total === 1 ? "" : "s"}`;
  const parts = [];
  if (state.q) parts.push(`“${state.q}”`);
  const collection = (state.facets.collections || []).find((item) => item.id === state.collection);
  if (collection) parts.push(collection.name);
  const listName = (state.lists || []).find((item) => String(item.id) === String(state.list));
  if (listName) parts.push(`list: ${listName.name}`);
  if (state.category) parts.push(state.category);
  if (state.plugin) parts.push(state.plugin);
  if (state.bpmMin || state.bpmMax) parts.push(`${state.bpmMin || 0}–${state.bpmMax || "∞"} BPM`);
  if (state.hideAutosaves) parts.push("autosaves hidden");
  els.filterSummary.textContent = parts.length ? `· ${parts.join(" · ")}` : "";
  activeFilterChips();
  renderDupChip();
}

function renderDupChip() {
  els.activeFilters.querySelector(".dup-chip")?.remove();
  const saved = state.stats ? state.stats.duplicate_saved || 0 : 0;
  if (state.view !== "duplicates" && saved) {
    els.activeFilters.insertAdjacentHTML(
      "beforeend",
      `<button class="chip dup-chip" data-action="show-duplicates" title="View every duplicate file">${saved} duplicates hidden</button>`
    );
  }
}

/* ------------------------------------------------------------ scansnelheid */

const SCAN_SPEED_MIN = 0.25;
const SCAN_SPEED_MAX = 8;
let scanSpeedSaveTimer = null;
let scanSpeedSaving = false;

function normalizeScanSpeed(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  const stepped = Math.round(number / 0.25) * 0.25;
  return Math.max(SCAN_SPEED_MIN, Math.min(SCAN_SPEED_MAX, Number(stepped.toFixed(2))));
}

function scanSpeedText(value) {
  const speed = normalizeScanSpeed(value) || 1;
  return `${String(speed).replace(".", ",")}×`;
}

function scanSpeedName(value) {
  const speed = normalizeScanSpeed(value) || 1;
  if (speed < 1) return "Slow";
  if (speed > 1) return "Fast";
  return "Normaal";
}

function scanSpeedHint(value) {
  const speed = normalizeScanSpeed(value) || 1;
  if (speed < 1) {
    return `${scanSpeedText(speed)} — the scanner waits between files, so the player and your share keep priority.`;
  }
  if (speed > 1) {
    return `${scanSpeedText(speed)} — the scanner reads several files at once and finishes sooner.`;
  }
  return "1× — the scanner reads one file at a time, as always.";
}

function renderScanSpeed() {
  const speed = normalizeScanSpeed(state.scanSpeed) || 1;
  const value = String(speed);
  document.querySelectorAll("[data-scan-speed]").forEach((input) => {
    if (input.value !== value) input.value = value;
    input.setAttribute("aria-valuetext", `${scanSpeedText(speed)}, ${scanSpeedName(speed).toLowerCase()}`);
    input.title = scanSpeedHint(speed);
  });
  document.querySelectorAll("[data-scan-speed-out]").forEach((output) => {
    output.textContent = `${scanSpeedText(speed)} · ${scanSpeedName(speed).toLowerCase()}`;
    output.title = scanSpeedHint(speed);
  });
}

async function saveScanSpeed() {
  clearTimeout(scanSpeedSaveTimer);
  scanSpeedSaveTimer = null;
  scanSpeedSaving = true;
  try {
    const saved = await api("/api/settings", {
      method: "PUT",
      body: { scan_speed: state.scanSpeed },
    });
    if (typeof saved.scan_speed === "number") state.scanSpeed = normalizeScanSpeed(saved.scan_speed) || 1;
    renderScanSpeed();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    scanSpeedSaving = false;
  }
}

function setScanSpeed(value) {
  state.scanSpeed = normalizeScanSpeed(value) || 1;
  renderScanSpeed();
  clearTimeout(scanSpeedSaveTimer);
  scanSpeedSaveTimer = setTimeout(saveScanSpeed, 350);
}

document.querySelectorAll("[data-scan-speed]").forEach((input) => {
  input.addEventListener("input", () => setScanSpeed(input.value));
  input.addEventListener("change", () => saveScanSpeed());
});

function renderScanbar() {
  const scan = state.scan;
  if (!scan) return;
  if (scan.running) {
    clearTimeout(state.hideTimer);
    els.scanbar.hidden = false;
    els.scanbar.classList.add("indeterminate");
    els.scanbar.classList.remove("error");
    els.scanPhase.textContent = scan.stopping
      ? "Stopping…"
      : PHASES[scan.phase] || scan.phase || "Scanning";
    const bits = [];
    if (scan.kind === "audio") {
      if (scan.files_seen) bits.push(`${scan.files_seen} files`);
    } else if (scan.projects_total) bits.push(`${scan.projects_seen} / ${scan.projects_total} projects`);
    else if (scan.projects_seen) bits.push(`${scan.projects_seen} projects`);
    if (scan.projects_new) bits.push(`${scan.projects_new} new in the list`);
    if (scan.phase === "reading projects" && scan.projects_total) {
      els.scanbar.classList.remove("indeterminate");
      els.scanFill.style.width = `${Math.round((scan.projects_parsed / scan.projects_total) * 100)}%`;
      bits.push(`${scan.projects_parsed} read`);
    } else {
      els.scanFill.style.width = "";
    }
    if (scan.current) bits.push(scan.current.split("/").pop());
    els.scanCounts.textContent = bits.join(" · ");
    els.scanCounts.title = scan.current || "";
    els.scanBtn.disabled = true;
    els.scanBtn.textContent = "Working…";
    els.scanStop.hidden = false;
    els.scanStop.disabled = Boolean(scan.stopping);
    els.scanStop.textContent = scan.stopping ? "Stopping…" : "Cancel";
    els.scanReconnect.hidden = true;
    els.scanDismiss.hidden = true;
    return;
  }
  els.scanBtn.disabled = false;
  els.scanBtn.innerHTML = '<span class="scan-glyph" aria-hidden="true">◎</span> Scan';
  els.scanStop.hidden = true;
  els.scanStop.disabled = false;
  els.scanStop.textContent = "Cancel";
  if (scan.error || (scan.root_errors && scan.root_errors.length)) {
    els.scanbar.hidden = false;
    els.scanbar.classList.remove("indeterminate");
    els.scanbar.classList.add("error");
    els.scanPhase.textContent = scan.error ? "Scan error" : "Heads-up";
    const errors = [];
    if (scan.error) errors.push(scan.error);
    if (scan.root_errors) errors.push(...scan.root_errors);
    const details = errors.join(" · ");
    const shown = errors.slice(0, 3).join(" · ");
    els.scanCounts.textContent = errors.length > 3 ? `${shown} · +${errors.length - 3} meer` : shown;
    els.scanCounts.title = details;
    els.scanFill.style.width = "100%";
    els.scanReconnect.hidden = !(scan.missing_roots && scan.missing_roots.length);
    els.scanReconnect.disabled = false;
    els.scanDismiss.hidden = false;
    return;
  }
  if (state.justFinished && (scan.phase === "done" || scan.phase === "stopped") && scan.finished_at) {
    const aborted = scan.phase === "stopped";
    els.scanbar.hidden = false;
    els.scanbar.classList.remove("indeterminate");
    els.scanbar.classList.remove("error");
    els.scanPhase.textContent = aborted ? "Scan stopped" : "Scan done";
    if (scan.kind === "compact") {
      els.scanCounts.textContent = compactMessage(scan);
    } else if (scan.kind === "queries") {
      els.scanCounts.textContent = `${scan.projects_seen} search folders found`;
    } else if (scan.kind === "audio") {
      els.scanCounts.textContent = `${scan.files_seen} audio files measured`;
    } else {
      els.scanCounts.textContent = `${scan.projects_seen} projects seen · ${scan.projects_parsed} updated`;
    }
    if (aborted) els.scanCounts.textContent += " · stopped, what was found stays";
    els.scanFill.style.width = "100%";
    els.scanReconnect.hidden = true;
    els.scanDismiss.hidden = false;
    clearTimeout(state.hideTimer);
    state.hideTimer = setTimeout(() => { els.scanbar.hidden = true; }, 6000);
  }
}

/* --------------------------------------------------------------- actions */

function resetPageAndLoad() {
  state.page = 0;
  loadProjects();
}

// Een project opent met de app die erbij hoort: FL Studio voor een .flp,
// Logic Pro voor een .logicx.
function startedMessage(project) {
  return project && project.kind === "logic" ? "Logic Pro started." : "FL Studio started.";
}

async function launchProjectFile(target) {
  const id = state.drawerId;
  if (!id) return;
  try {
    await api(`/api/projects/${id}/launch`, { method: "POST", body: { target } });
    toast(target === "folder" ? "Folder opened." : startedMessage(state.drawerProject));
  } catch (error) {
    toast(error.message, "error");
  }
}

// Vanuit de lijst: het projectbestand openen zonder eerst het detailpaneel.
async function launchFromList(item, button) {
  if (!item || (button && button.disabled)) return;
  if (button) button.disabled = true;
  try {
    await api(`/api/projects/${item.id}/launch`, { method: "POST", body: { target: "file" } });
    toast(startedMessage(item));
  } catch (error) {
    toast(error.message, "error");
  } finally {
    if (button) button.disabled = false;
  }
}

async function toggleFavorite(id, value) {
  try {
    const result = await api(`/api/projects/${id}/favorite`, {
      method: "POST",
      body: value === undefined ? {} : { value },
    });
    const item = state.items.find((entry) => entry.id === id);
    if (item) item.favorite = result.favorite;
    document.querySelectorAll(`tr[data-id="${id}"]`).forEach((row) => {
      row.classList.toggle("fav", result.favorite);
      const star = row.querySelector(".star");
      if (star) {
        star.classList.toggle("on", result.favorite);
        star.setAttribute("aria-pressed", result.favorite ? "true" : "false");
      }
    });
    if (state.drawerId === id) {
      els.drawerFav.classList.toggle("on", result.favorite);
    }
    if (state.stats) state.stats.favorites = Math.max(0, state.stats.favorites + (result.favorite ? 1 : -1));
    updateCounts();
    loadFacets();
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ------------------------------------------------------------- selectie */

function renderSelection() {
  const items = state.items;
  els.rows.querySelectorAll("tr[data-id]").forEach((row) => {
    const id = Number(row.dataset.id);
    const on = state.selected.has(id);
    row.classList.toggle("selected", on);
    const box = row.querySelector("[data-select]");
    if (box) box.checked = on;
  });
  const allBox = els.tableHead.querySelector("[data-select-all]");
  if (allBox) {
    const all = items.length > 0 && items.every((item) => state.selected.has(item.id));
    allBox.checked = all;
    allBox.indeterminate = !all && items.some((item) => state.selected.has(item.id));
    allBox.disabled = items.length === 0;
  }
  const count = state.selected.size;
  els.bulkBar.hidden = count === 0;
  if (!count) return;
  els.bulkCount.textContent = `${count} selected`;
  els.bulkLabels.innerHTML = state.labels.map((label) => `
    <button type="button" class="bulk-label" data-bulk-label="${label.id}" style="--label-color:${label.color}" title="Put label “${esc(label.name)}” on the selection">
      <span class="label-dot"></span>${esc(label.name)}
    </button>`).join("") + `
    <button type="button" class="bulk-label none" data-bulk-label="" title="Clear the label of the selection">
      <span class="label-dot"></span>None
    </button>`;
}

function toggleRowSelection(index, checked, shiftKey) {
  const item = state.items[index];
  if (!item) return;
  if (shiftKey && state.selectAnchor !== null) {
    const from = Math.min(state.selectAnchor, index);
    const to = Math.max(state.selectAnchor, index);
    for (let i = from; i <= to; i += 1) {
      const entry = state.items[i];
      if (!entry) continue;
      if (checked) state.selected.add(entry.id);
      else state.selected.delete(entry.id);
    }
  } else if (checked) {
    state.selected.add(item.id);
  } else {
    state.selected.delete(item.id);
  }
  state.selectAnchor = index;
  renderSelection();
}

function clearSelection() {
  state.selected.clear();
  state.selectAnchor = null;
  renderSelection();
}

async function applyBulkLabel(labelId) {
  const ids = [...state.selected];
  if (!ids.length) return;
  const label = labelId === null ? null : labelById(labelId);
  try {
    const result = await api("/api/projects/label", {
      method: "POST",
      body: { ids, label_id: labelId },
    });
    toast(`${result.updated} project${result.updated === 1 ? "" : "s"} → ${label ? label.name : "no label"}`);
    clearSelection();
    await Promise.all([loadLabels(), loadFacets()]);
    await loadProjects();
    if (state.drawerId) refreshDrawerLabel();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function applyBulkFavorite() {
  const ids = [...state.selected];
  if (!ids.length) return;
  try {
    const result = await api("/api/projects/favorite", {
      method: "POST",
      body: { ids, value: true },
    });
    toast(`${result.updated} project${result.updated === 1 ? "" : "s"} marked as favorite.`);
    clearSelection();
    await Promise.all([loadFacets(), loadProjects()]);
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ---------------------------------------------- FLP-speler in de lijst */

/* Eén speler tegelijk: onder de rij van het project klapt een paneel open met
   dezelfde FLP-speler als in het detailpaneel, zodat je vanuit de lijst kunt
   luisteren zonder eerst de details te openen. */
const inlineFlp = { id: null };

function closeInlineFlp() {
  if (inlineFlp.id === null) return;
  const id = inlineFlp.id;
  inlineFlp.id = null;
  const panel = els.rows.querySelector("tr.flp-row");
  if (panel) panel.remove();
  const row = els.rows.querySelector(`tr[data-id="${id}"]`);
  if (row) {
    row.classList.remove("flp-open");
    const button = row.querySelector('[data-action="flp"]');
    if (button) button.setAttribute("aria-expanded", "false");
  }
  stopProjectPlayer();
}

function toggleInlineFlp(item) {
  if (!item) return;
  if (inlineFlp.id === item.id) {
    closeInlineFlp();
    return;
  }
  closeInlineFlp();
  const row = els.rows.querySelector(`tr[data-id="${item.id}"]`);
  if (!row) return;
  inlineFlp.id = item.id;
  row.classList.add("flp-open");
  const button = row.querySelector('[data-action="flp"]');
  if (button) button.setAttribute("aria-expanded", "true");
  const panel = document.createElement("tr");
  panel.className = "flp-row";
  panel.dataset.flpFor = String(item.id);
  const span = visibleColumns().length + 3;
  panel.innerHTML = `<td colspan="${span}">
    <div class="flp-inline">
      <div class="flp-inline-head">
        <span class="eyebrow">FLP player</span>
        <span class="flp-inline-title">${esc(reviewTitle(item))}</span>
        <span class="review-player-meta" data-pp-meta>loading…</span>
        <button type="button" class="btn btn-ghost btn-mini" data-flp-action="close">Close</button>
      </div>
      <div class="pp" data-pp-root><p class="drawer-empty">Loading the player…</p></div>
    </div>
  </td>`;
  row.after(panel);
  panel.querySelector('[data-flp-action="close"]').addEventListener("click", (event) => {
    event.stopPropagation();
    closeInlineFlp();
  });
  const root = panel.querySelector("[data-pp-root]");
  loadProjectPlayer(item.id, root, () => inlineFlp.id === item.id, { lazy: true })
    .then(() => {
      /* De klik op FLP is de gebruikersactie die de browser nodig heeft om
         geluid te starten; meteen meespelen scheelt een tweede klik. */
      if (inlineFlp.id === item.id && songPlayer.data) togglePlayer();
    });
  panel.scrollIntoView({ block: "nearest" });
}

function playSrc(url, title) {
  if (els.playerAudio.src.endsWith(url) && !els.playerAudio.paused) {
    els.playerAudio.pause();
    return;
  }
  els.playerTitle.textContent = title;
  els.playerAudio.src = url;
  els.playerBar.hidden = false;
  document.body.classList.add("player-open");
  els.playerAudio.play().catch(() => toast("The audio could not be played.", "error"));
}

function playPreview(item) {
  if (!item.preview_url) {
    toast("No render found next to this project (.wav/.mp3).");
    return;
  }
  playSrc(item.preview_url, item.title || item.name);
}

/* Audio uit een Logic-bundel: als er geen render naast het project staat,
   kunnen de opnames uit het project zelf gewoon beluisterd worden. */
const bundleAudioCache = new Map();

async function bundleAudioFiles(id) {
  if (!bundleAudioCache.has(id)) {
    const request = api(`/api/projects/${id}/bundle`)
      .then((data) => data.files || [])
      .catch(() => []);
    bundleAudioCache.set(id, request);
  }
  return bundleAudioCache.get(id);
}

async function fillBundleAudio(container, project) {
  container.innerHTML = '<p class="drawer-empty">Looking for audio…</p>';
  const files = await bundleAudioFiles(project.id);
  if (!container.isConnected) return;
  if (!files.length) {
    container.innerHTML = '<p class="drawer-empty">No audio files found in the bundle.</p>';
    return;
  }
  container.innerHTML = `<ul class="bundle-audio">${files.map((file) => `
    <li><button type="button" class="bundle-audio-item" data-play-src="${esc(file.url)}" data-play-title="${esc(file.name)}" title="${esc(file.name)}">
      <span class="bundle-audio-glyph" aria-hidden="true">▶</span>
      <span class="bundle-audio-name">${esc(file.name)}</span>
    </button></li>`).join("")}</ul>`;
  container.addEventListener("click", (event) => {
    const button = event.target.closest("[data-play-src]");
    if (!button) return;
    playSrc(button.dataset.playSrc, button.dataset.playTitle);
  });
}

function closePlayer() {
  els.playerAudio.pause();
  els.playerAudio.removeAttribute("src");
  els.playerAudio.load();
  els.playerBar.hidden = true;
  document.body.classList.remove("player-open");
}

function fillSettingsForm() {
  els.rootsInput.value = state.roots.join("\n");
  els.sampleRootsInput.value = state.sampleRoots.join("\n");
  els.mappingsInput.value = state.mappings.map((m) => `${m.from} = ${m.to}`).join("\n");
  els.indexSamplesInput.checked = Boolean(state.indexSamples);
  els.exportDirInput.value = state.exportDir || "";
  renderIndexInfo();
  els.settingsError.hidden = true;
}

function compactMessage(scan) {
  const saved = scan.saved_bytes || 0;
  return saved > 0
    ? `Index compacted — ${fmtBytes(saved)} reclaimed`
    : "The index was already compact";
}

/* --------------------------------------------------------------- thema's */

const themeDraft = { hue: 32, mode: "dark" };

function themeVars(theme) {
  return window.ScanurThemes.varsFor(theme);
}

function renderThemePreview() {
  const vars = themeVars(themeDraft);
  els.themeHueLabel.textContent = `${themeDraft.hue}°`;
  els.themeHue.value = String(themeDraft.hue);
  els.themeDark.setAttribute("aria-pressed", String(themeDraft.mode === "dark"));
  els.themeLight.setAttribute("aria-pressed", String(themeDraft.mode === "light"));
  els.themePreview.style.background = vars["--bg"];
  els.themePreview.innerHTML = ["--panel", "--panel-2", "--text", "--muted", "--accent", "--line"]
    .map((name) => `<span class="tp-block" style="background:${vars[name]}"></span>`)
    .join("");
}

function renderThemes() {
  const themes = window.ScanurThemes.list();
  const active = window.ScanurThemes.current();
  const customCount = themes.length - window.ScanurThemes.BUILTIN.length;
  els.themeGrid.innerHTML = themes.map((theme, index) => {
    const vars = themeVars(theme);
    const isActive = active.id === theme.id;
    const isCustom = index >= window.ScanurThemes.BUILTIN.length;
    return `<article class="theme-card${isActive ? " active" : ""}" data-theme-id="${esc(theme.id)}">
      <div class="theme-swatch" style="background:${vars["--bg"]};border-color:${vars["--line"]}">
        <span style="background:${vars["--panel-2"]}"></span>
        <span style="background:${vars["--text"]}"></span>
        <span style="background:${vars["--accent"]}"></span>
      </div>
      <div class="theme-meta">
        <strong>${esc(theme.name)}</strong>
        <small>${theme.mode === "light" ? "Light" : "Dark"} · tint ${theme.hue}°</small>
      </div>
      <div class="theme-actions">
        <button type="button" class="btn btn-ghost btn-mini" data-theme-use="${esc(theme.id)}"${isActive ? " disabled" : ""}>${isActive ? "Active" : "Use"}</button>
        ${isCustom ? `<button type="button" class="icon-btn" data-theme-remove="${esc(theme.id)}" title="Remove this theme" aria-label="Remove">✕</button>` : ""}
      </div>
    </article>`;
  }).join("");
  els.themeSavedNote.hidden = true;
  renderThemePreview();
  updateThemeCount(customCount);
}

function updateThemeCount(customCount) {
  // De knop laat zien dat er eigen thema's zijn, zonder de topbar breder te maken.
  els.themesBtn.textContent = customCount > 0 ? `◐ Themes (${customCount})` : "◐ Themes";
}

function themeCustomCount() {
  if (!window.ScanurThemes) return 0;
  return window.ScanurThemes.list().length - window.ScanurThemes.BUILTIN.length;
}

function saveThemeDraft() {
  if (!window.ScanurThemes) return;
  const theme = window.ScanurThemes.saveCustom({
    name: els.themeName.value || `Own theme ${themeDraft.hue}°`,
    hue: themeDraft.hue,
    mode: themeDraft.mode,
  });
  window.ScanurThemes.apply(theme);
  els.themeName.value = "";
  renderThemes();
  els.themeSavedNote.hidden = false;
  toast(`Theme “${theme.name}” saved.`);
}

function renderSurfaces() {
  const list = window.ScanurThemes.SURFACES;
  const active = window.ScanurThemes.surface();
  els.surfaceModes.innerHTML = list.map((item) => `
    <button type="button" class="surface-chip${item.id === active ? " active" : ""}" data-surface-id="${esc(item.id)}" aria-pressed="${item.id === active}" title="${esc(item.hint)}">
      <span class="surface-demo" data-demo="${esc(item.id)}" aria-hidden="true"></span>
      <span class="surface-name">${esc(item.name)}</span>
    </button>`).join("");
  const current = list.find((item) => item.id === active);
  els.surfaceHint.textContent = current ? current.hint : "";
}

function openThemes() {
  if (!window.ScanurThemes) return;
  const active = window.ScanurThemes.current();
  themeDraft.hue = Number(active.hue);
  themeDraft.mode = active.mode;
  els.themeName.value = "";
  renderSurfaces();
  renderThemes();
  els.themesDialog.showModal();
}

function useTheme(id) {
  const theme = window.ScanurThemes.list().find((item) => item.id === id);
  if (!theme) return;
  window.ScanurThemes.apply(theme);
  renderThemes();
}

function renderIndexInfo() {
  els.indexInfo.textContent = state.index
    ? `Index: ${state.index.path} (${fmtBytes(state.index.size)}). It is kept when you close or update the app.`
    : "";
}

function updateSettingsAction() {
  const hasRoot = els.rootsInput.value.split("\n").some((line) => line.trim());
  els.saveSettings.disabled = state.setupMode && !hasRoot;
}

function setSetupMode(enabled) {
  state.setupMode = Boolean(enabled);
  els.settingsDialog.classList.toggle("setup", state.setupMode);
  els.settingsTitle.textContent = state.setupMode ? "Welcome to FLP Scanner" : "Settings";
  els.setupIntro.hidden = !state.setupMode;
  updateSettingsAction();
}

function openSettings() {
  fillSettingsForm();
  setSetupMode(false);
  if (!els.settingsDialog.open) els.settingsDialog.showModal();
  loadBackups();
  loadAccess();
}

function openSetup() {
  fillSettingsForm();
  setSetupMode(true);
  if (!els.settingsDialog.open) els.settingsDialog.showModal();
  loadAccess();
  setTimeout(() => els.rootsInput.focus(), 0);
  // De eenmalige toegangsvraag: de verkenner opent meteen, zodat de schijf
  // en de leesrechten in één keer geregeld zijn. Annuleren is toegestaan;
  // daarna opent hij niet opnieuw vanzelf.
  if (!state.setupPickerOffered && state.nativePicker) {
    state.setupPickerOffered = true;
    setTimeout(() => {
      if (!state.setupMode || !els.settingsDialog.open) return;
      pickNativeFolder("rootsInput", document.querySelector('[data-pick="rootsInput"]'));
    }, 350);
  }
}

/* ---------------------------------------------------------------- toegang */

// Wat de app van deze computer nodig heeft, en of hij er ook bij kan. De stand
// komt van de server, die de mappen echt opent; hier staat alleen de vertaling
// naar een chip en een knop.
const ACCESS_LABEL = {
  ok: ["Readable", "ok"],
  empty: ["Not chosen yet", "off"],
  missing: ["Not found", "warn"],
  "not-folder": ["Not a folder", "warn"],
  readonly: ["Read-only", "warn"],
  denied: ["No access", "bad"],
  error: ["Unreadable", "bad"],
};

const accessDraft = { request: 0, timer: 0 };

function pathsFromInput(value) {
  return String(value || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function accessTone(state) {
  return (ACCESS_LABEL[state] || ["", "off"])[1];
}

function accessWord(state, need) {
  if (state === "ok") return need === "write" ? "Writable" : "Readable";
  const [label] = ACCESS_LABEL[state] || [state];
  return label;
}

function accessSummary(group) {
  if (!group.total) return "Not chosen yet";
  if (group.state === "ok") {
    if (group.need === "write") return "Writable";
    return group.total === 1 ? "Readable" : `All ${group.total} readable`;
  }
  if (group.ok_count > 0) return `${group.ok_count} of ${group.total} readable`;
  return accessWord(group.state, group.need);
}

function accessChip(state, need) {
  return `<span class="access-chip ${accessTone(state)}">${esc(accessWord(state, need))}</span>`;
}

function renderAccess(data) {
  const groups = data.groups || [];
  const system = data.system;
  const rows = groups.map((group) => {
    const paths = (group.paths || [])
      .map(
        (item) => `
          <li${item.detail ? ` title="${esc(item.detail)}"` : ""}>
            <span class="access-path">${esc(item.path)}</span>${accessChip(item.state, group.need)}
          </li>`
      )
      .join("");
    return `<li class="access-row" data-state="${esc(group.state)}">
        <div class="access-head">
          <span class="access-name">${esc(group.title)}${group.required ? "" : ' <em class="muted">(optional)</em>'}</span>
          <span class="access-chip ${accessTone(group.state)}">${esc(accessSummary(group))}</span>
        </div>
        <p class="access-hint">${esc(group.hint)}</p>
        ${group.total ? `<ul class="access-paths">${paths}</ul>` : ""}
        <div class="access-actions">
          <button type="button" class="btn btn-ghost btn-mini" data-access-ask="${esc(group.field)}">${group.state === "empty" ? "Choose folder…" : "Ask again…"}</button>
        </div>
      </li>`;
  }).join("");
  // De enige plek waar de app niet kan meten wat er is gebeurd: macOS onthoudt
  // het antwoord en vraagt niet opnieuw. Daar hoort een aanwijzing bij, geen
  // groen vinkje.
  const systemActions = (system && system.actions) || [];
  // De lijst met mappen vult zichzelf alleen met apps die macOS al iets
  // gevraagd heeft; deze knop laat die vraag stellen, zodat FLP Scanner er ook
  // echt in komt te staan in plaats van alleen in Volledige schijftoegang.
  const askButton = systemActions.length
    ? `<button type="button" class="btn btn-ghost btn-mini" data-access-ask-macos title="Asks macOS about Desktop, Documents and Downloads">Ask macOS…</button>`
    : "";
  const note = system
    ? `<li class="access-row access-note" data-state="note">
        <div class="access-head"><span class="access-name">${esc(system.title)}</span></div>
        <p class="access-hint">${esc(system.detail)}</p>
        ${systemActions.length ? `<div class="access-actions">${systemActions.map((action) => `<button type="button" class="btn btn-ghost btn-mini" data-access-open="${esc(action.id)}">${esc(action.label)}</button>`).join("")}${askButton}</div>` : ""}
      </li>`
    : "";
  els.accessList.innerHTML = rows + note;
}

async function loadAccess() {
  const request = ++accessDraft.request;
  try {
    // De waarden uit het formulier, niet de bewaarde: je wil de stand zien van
    // wat je nu kiest, nog vóór je op opslaan drukt.
    const data = await api("/api/access/report", {
      method: "POST",
      body: {
        roots: pathsFromInput(els.rootsInput.value),
        sample_roots: pathsFromInput(els.sampleRootsInput.value),
        export_dir: lastPathValue(els.exportDirInput.value),
      },
    });
    if (request !== accessDraft.request) return;
    renderAccess(data);
  } catch (error) {
    if (request !== accessDraft.request) return;
    els.accessList.innerHTML = `<li class="access-row" data-state="error"><p class="access-hint">${esc(error.message)}</p></li>`;
  }
}

function scheduleAccessCheck() {
  clearTimeout(accessDraft.timer);
  accessDraft.timer = setTimeout(loadAccess, 400);
}

async function askAccessFromMac() {
  try {
    const data = await api("/api/access/ask-macos", { method: "POST" });
    if (!data.prompted) {
      toast(data.detail || "This only works on macOS.");
      return;
    }
    const refused = (data.folders || []).filter((item) => item.state === "denied").length;
    toast(
      refused
        ? "macOS asked. Some folders were refused — check System Settings."
        : "macOS asked. FLP Scanner now appears under Files and Folders."
    );
    loadAccess();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function openAccessSystem(item) {
  try {
    await api("/api/access/open-settings", { method: "POST", body: { item } });
    // Twee panelen, twee verschillende bewegingen: in Files and Folders staat de
    // app alleen als macOS al gevraagd heeft, in Full Disk Access voeg je hem
    // zelf toe. Eén zin voor beide zou precies het misverstand terugbrengen.
    toast(
      item === "macos-allfiles"
        ? "Full Disk Access is open — add FLP Scanner with + if it is not in the list."
        : "Files and Folders is open."
    );
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ------------------------------------------------------------- map picker */

const picker = { target: null, path: "", parent: null, loaded: false, request: 0 };

function pickerTitle(targetId) {
  if (targetId === "exportDirInput") return "Export folder";
  return targetId === "sampleRootsInput" ? "Sample libraries" : "Project folders";
}

function openPickerForTarget(targetId) {
  if (!targetId || !$(targetId)) return;
  picker.target = targetId;
  picker.onChoose = null;
  picker.loaded = false;
  els.pickerTargetLabel.textContent = pickerTitle(targetId);
  els.pickerNative.hidden = !state.nativePicker;
  els.pickerMeta.textContent = "";
  if (!els.browserDialog.open) els.browserDialog.showModal();
  const paths = $(targetId).value.split("\n").map((line) => line.trim()).filter(Boolean);
  loadPickerDir(paths[paths.length - 1] || "");
}

function openPicker(button) {
  openPickerForTarget(button.dataset.browse || button.dataset.pick);
}

async function loadPickerDir(path) {
  const request = ++picker.request;
  picker.loaded = false;
  els.pickerChoose.disabled = true;
  els.pickerList.innerHTML = "";
  els.pickerEmpty.hidden = true;
  els.pickerStatus.hidden = false;
  els.pickerStatus.className = "picker-status";
  els.pickerStatus.textContent = "Loading folders…";
  try {
    const data = await api(`/api/browse?path=${encodeURIComponent(path || "")}`);
    if (request !== picker.request) return;
    picker.path = data.path;
    picker.parent = data.parent;
    picker.loaded = Boolean(data.selectable);
    els.pickerPath.value = data.path;
    els.pickerUp.disabled = !data.parent;
    els.pickerChoose.disabled = !picker.loaded;
    renderPickerShortcuts(data.shortcuts || []);
    renderPickerEntries(data);
    if (data.error) {
      els.pickerStatus.hidden = false;
      els.pickerStatus.className = "picker-status error";
      els.pickerStatus.textContent = data.error;
    } else {
      els.pickerStatus.hidden = true;
    }
  } catch (error) {
    if (request !== picker.request) return;
    els.pickerStatus.hidden = false;
    els.pickerStatus.className = "picker-status error";
    els.pickerStatus.textContent = error.message;
  }
}

function renderPickerShortcuts(shortcuts) {
  const network = shortcuts.filter((item) => item.network);
  const places = shortcuts.filter((item) => !item.network);
  const chip = (item) => {
    const title = item.source ? `${item.path} — ${item.source}` : item.path;
    return `<button type="button" class="picker-chip${item.network ? " network" : ""}" data-path="${esc(item.path)}" title="${esc(title)}"><span aria-hidden="true">${item.network ? "⇄" : "▸"}</span>${esc(item.name)}</button>`;
  };
  const groups = [];
  if (network.length) {
    groups.push(`<div class="picker-group"><span class="picker-group-label">Network shares</span>${network.map(chip).join("")}</div>`);
  }
  if (places.length) {
    groups.push(`<div class="picker-group"><span class="picker-group-label">Quick</span>${places.map(chip).join("")}</div>`);
  }
  els.pickerShortcuts.innerHTML = groups.join("");
}

function renderPickerEntries(data) {
  const entries = data.entries || [];
  els.pickerList.innerHTML = entries.map((entry) => `
    <li>
      <button type="button" class="picker-row" data-path="${esc(entry.path)}">
        <span class="picker-folder" aria-hidden="true">${entry.network ? "⇄" : "▸"}</span>
        <span class="picker-name">${esc(entry.name)}</span>
        ${entry.network ? '<span class="picker-badge">netwerk</span>' : ""}
      </button>
    </li>`).join("");
  els.pickerEmpty.hidden = entries.length > 0 || Boolean(data.error);
  const parts = [`${entries.length} ${entries.length === 1 ? "folder" : "folders"}`];
  if (data.truncated) parts.push("first 500 shown");
  if (data.network) parts.push("network location");
  els.pickerMeta.textContent = parts.join(" · ");
}

function pickerNavigate() {
  loadPickerDir(els.pickerPath.value.trim());
}

function addPickedPath(path, targetId = picker.target) {
  const target = $(targetId);
  if (!target) return;
  if (state.setupMode && targetId === "rootsInput") {
    target.value = path;
  } else {
    const paths = target.value.split("\n").map((line) => line.trim()).filter(Boolean);
    if (!paths.includes(path)) paths.push(path);
    target.value = paths.join("\n");
  }
  els.settingsError.hidden = true;
  if (els.browserDialog.open) els.browserDialog.close();
  if (els.settingsDialog.open) loadAccess();
  updateSettingsAction();
  setTimeout(() => target.focus(), 0);
  toast(`Folder added: ${path}`);
}

function choosePickerFolder() {
  if (!picker.loaded || !picker.path) return;
  const handler = picker.onChoose;
  if (!handler) {
    addPickedPath(picker.path);
    return;
  }
  // Een koppeling schrijft niets in een tekstveld: de map zelf is de keuze.
  picker.onChoose = null;
  if (els.browserDialog.open) els.browserDialog.close();
  handler(picker.path);
}

/* ------------------------------------------------------- missende samples */

const samples = { entries: [], total: 0, projects: 0, linked: 0, query: "", request: 0 };

function samplePendingChoice(name, link) {
  const wholeLibrary = !name;
  picker.target = null;
  picker.loaded = false;
  els.pickerTargetLabel.textContent = wholeLibrary
    ? "Sample library — links every missing name in it"
    : `Sample folder for ${osBase(name)}`;
  els.pickerNative.hidden = !state.nativePicker;
  els.pickerMeta.textContent = "";
  picker.onChoose = (folder) => linkSampleFolder(name, folder, { wholeLibrary });
  if (!els.browserDialog.open) els.browserDialog.showModal();
  const start = link ? link.replace(/[\\/][^\\/]*$/, "") : state.lastSampleFolder || "";
  loadPickerDir(start);
}

function osBase(path) {
  const parts = String(path || "").split(/[\\/]/);
  return parts[parts.length - 1] || "";
}

async function linkSampleFolder(name, folder, options = {}) {
  const label = els.samplesLinkAll.textContent;
  if (options.wholeLibrary) {
    // Een grote bibliotheek lopen kost even; laat zien dat er gewerkt wordt.
    els.samplesLinkAll.disabled = true;
    els.samplesLinkAll.textContent = "Linking…";
  }
  try {
    const body = options.wholeLibrary ? { folder } : { name, folder };
    const data = await api("/api/samples/link", { method: "POST", body });
    state.lastSampleFolder = folder;
    const fixed = data.projects === 1 ? "1 project" : `${data.projects} projects`;
    toast(`Linked ${data.names === 1 ? "1 file" : `${data.names} files`} — ${fixed} fixed`);
    await Promise.all([loadMissingSamples(), loadFacets(), loadLabels()]);
    // Projecten die nu compleet zijn horen uit “Missing samples” te verdwijnen.
    loadProjects();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    els.samplesLinkAll.disabled = false;
    els.samplesLinkAll.textContent = label;
  }
}

function openSamples() {
  if (!els.samplesDialog.open) els.samplesDialog.showModal();
  els.samplesSearch.value = samples.query;
  loadMissingSamples();
}

async function loadMissingSamples() {
  samples.query = els.samplesSearch.value.trim();
  samples.request += 1;
  const request = samples.request;
  els.samplesList.innerHTML = "";
  els.samplesEmpty.hidden = true;
  els.samplesSummary.textContent = "Loading…";
  try {
    const data = await api(`/api/samples/missing?q=${encodeURIComponent(samples.query)}`);
    if (request !== samples.request) return;
    samples.entries = data.names || [];
    samples.total = data.total || 0;
    samples.projects = data.projects || 0;
    samples.linked = data.linked || 0;
    renderMissingSamples();
  } catch (error) {
    if (request !== samples.request) return;
    els.samplesSummary.textContent = error.message;
  }
}

function renderMissingSamples() {
  const entries = samples.entries;
  const parts = [];
  if (samples.total) {
    parts.push(`${samples.total} file${samples.total === 1 ? "" : "s"} missing`);
    parts.push(`${samples.projects} project${samples.projects === 1 ? "" : "s"} affected`);
    if (samples.linked) parts.push(`${samples.linked} linked`);
    if (samples.entries.length < samples.total) {
      parts.push(`first ${samples.entries.length} shown — filter to narrow down`);
    }
  }
  els.samplesSummary.textContent = parts.length
    ? parts.join(" · ")
    : samples.query
      ? "No missing files match this filter."
      : "Every sample was found.";
  els.samplesEmpty.hidden = entries.length > 0;
  els.samplesEmpty.textContent = samples.query
    ? `No missing file matches “${samples.query}”.`
    : "Every sample that your projects use was found.";
  els.samplesList.innerHTML = entries.map((entry) => {
    const count = entry.projects === 1 ? "1 project" : `${entry.projects} projects`;
    const link = entry.link
      ? `<span class="sample-link" title="${esc(entry.link)}">→ ${esc(entry.link)}</span>`
      : "";
    return `<li class="sample-row">
      <div class="sample-file" title="${esc(entry.name)}">${esc(entry.file)}</div>
      <div class="sample-meta muted small">missing in ${count}${link}</div>
      <button type="button" class="btn btn-ghost btn-mini" data-link-sample="${esc(entry.name)}" data-link-file="${esc(entry.link)}">${entry.link ? "Change folder…" : "Choose folder…"}</button>
    </li>`;
  }).join("");
}

async function loadBackups() {
  try {
    const data = await api("/api/backups");
    renderBackups(data);
  } catch (error) {
    els.backupsInfo.textContent = error.message;
  }
}

function backupCadenceText(data) {
  const hours = Number(data.interval_hours) || 0;
  if (hours <= 0) return "No automatic copy is made";
  if (hours >= 24 * 7) return "A copy is made once a week";
  if (hours >= 24) return `A copy is made once every ${Math.round(hours / 24)} days`;
  return `A copy is made every ${Math.round(hours)} hours`;
}

function backupRetentionText(data) {
  const keep = Number(data.keep) || 1;
  return keep <= 1
    ? "the new copy replaces the previous one, so only the newest stays on disk"
    : `the last ${keep} copies are kept`;
}

function renderBackups(data) {
  const list = data.backups || [];
  if (data.error) {
    els.backupsInfo.textContent = `The last copy failed: ${data.error}`;
  } else {
    els.backupsInfo.textContent = `${backupCadenceText(data)} in ${data.folder || "a backups folder next to the index"}; after a successful copy ${backupRetentionText(data)}. Your labels, favorites and reviews live only in that file.`;
  }
  els.backupList.innerHTML = list.length
    ? list.map((item) => `<li><span>${esc(item.name.replace(/^scanur-index-|\.sqlite3$/g, ""))}</span><span class="muted small">${fmtBytes(item.size)}</span></li>`).join("")
    : '<li class="muted small">No copies yet. The first one is made the next time the app starts.</li>';
}

async function backupNow() {
  els.backupNowBtn.disabled = true;
  els.backupNowBtn.textContent = "Copying…";
  try {
    const data = await api("/api/backups", { method: "POST" });
    renderBackups(data);
    toast("Index backed up");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    els.backupNowBtn.disabled = false;
    els.backupNowBtn.textContent = "Back up now";
  }
}

function lastPathValue(value) {
  const paths = String(value || "").split("\n").map((line) => line.trim()).filter(Boolean);
  return paths[paths.length - 1] || "";
}

async function pickNativeFolder(targetId, button = null) {
  const target = $(targetId);
  if (!target) return;
  const label = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = "Choosing…";
  }
  try {
    const data = await api("/api/pick-folder", {
      method: "POST",
      body: { path: lastPathValue(target.value) },
    });
    if (data && data.path) addPickedPath(data.path, targetId);
  } catch (error) {
    if (error.status === 501) {
      openPickerForTarget(targetId);
      toast("System dialog not available; choose the folder inside the app.");
    } else {
      toast(error.message, "error");
    }
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = label;
    }
  }
}

function parseMappings(text) {
  const mappings = [];
  for (const line of text.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const separator = trimmed.includes("=>") ? "=>" : "=";
    const index = trimmed.indexOf(separator);
    if (index < 0) return null;
    const from = trimmed.slice(0, index).trim();
    const to = trimmed.slice(index + separator.length).trim();
    if (!from || !to) return null;
    mappings.push({ from, to });
  }
  return mappings;
}

async function saveSettings(event) {
  event.preventDefault();
  const wasSetup = state.setupMode;
  const roots = els.rootsInput.value.split("\n").map((line) => line.trim()).filter(Boolean);
  const sampleRoots = els.sampleRootsInput.value.split("\n").map((line) => line.trim()).filter(Boolean);
  const mappings = parseMappings(els.mappingsInput.value);
  if (!roots.length && state.setupMode) {
    els.settingsError.textContent = "Choose your project folder via File manager… or type the path.";
    els.settingsError.hidden = false;
    return;
  }
  if (state.setupMode && roots.length) {
    try {
      const access = await api("/api/access", { method: "POST", body: { paths: roots } });
      if (!access.ok) {
        const denied = access.paths
          .filter((item) => !item.readable)
          .map((item) => `${item.path}: ${String(item.error || "").replace(/\.$/, "")}`)
          .join(" · ");
        els.settingsError.textContent = `No access to the disk: ${denied}. Choose the folder again via File manager…`;
        els.settingsError.hidden = false;
        return;
      }
    } catch (error) {
      els.settingsError.textContent = error.message;
      els.settingsError.hidden = false;
      return;
    }
  }
  if (mappings === null) {
    els.settingsError.textContent = "Path mappings have to look like “D:\\Samples = /mnt/share/Samples”.";
    els.settingsError.hidden = false;
    return;
  }
  try {
    const saved = await api("/api/settings", {
      method: "PUT",
      body: {
        roots,
        sample_roots: sampleRoots,
        mappings,
        index_samples: els.indexSamplesInput.checked,
        scan_speed: state.scanSpeed,
        export_dir: lastPathValue(els.exportDirInput.value),
      },
    });
    state.roots = saved.roots;
    state.sampleRoots = saved.sample_roots;
    state.mappings = saved.mappings;
    state.indexSamples = saved.index_samples;
    state.exportDir = saved.export_dir || "";
    state.onboarded = Boolean(saved.onboarded);
    setSetupMode(false);
    els.settingsDialog.close();
    toast(wasSetup ? "Access confirmed — settings saved." : "Settings saved.");
    startScan();
  } catch (error) {
    els.settingsError.textContent = error.message;
    els.settingsError.hidden = false;
  }
}

async function startScan() {
  try {
    const data = await api("/api/scan", { method: "POST", body: {} });
    if (data.started) {
      state.scan = data.scan;
      state.wasScanning = true;
      renderScanbar();
      schedulePoll();
    } else {
      toast("A scan is already running.");
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

async function stopScan() {
  els.scanStop.disabled = true;
  els.scanStop.textContent = "Stopping…";
  try {
    const data = await api("/api/scan/stop", { method: "POST", body: {} });
    state.scan = data.scan;
    renderScanbar();
    schedulePoll();
    toast("Stopping the scan — what was found stays in the list.");
  } catch (error) {
    els.scanStop.disabled = false;
    els.scanStop.textContent = "Cancel";
    toast(error.message, "error");
  }
}

async function reconnectAndScan() {
  const button = els.scanReconnect;
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Verbinden…";
  try {
    const data = await api("/api/reconnect", { method: "POST", body: {} });
    if (data.ok) {
      toast("Disk reconnected.");
      await startScan();
      return;
    }
    const problems = data.paths
      .filter((item) => !item.mounted)
      .map((item) => item.error || `${item.path}: not reachable`)
      .join(" · ");
    toast(problems || "Reconnecting failed.", "error");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

/* ---------------------------------------------------------------- drawer */

async function openDrawer(id) {
  closeInlineFlp();
  let project;
  try {
    project = await api(`/api/projects/${id}/open`, { method: "POST", body: {} });
  } catch (error) {
    toast(error.message, "error");
    return;
  }
  if (project.prompt_reason) {
    showTriage(project);
    return;
  }
  showProjectDrawer(project);
}

function triageReasonText(project) {
  if (project.prompt_reason === "opens") {
    return `${project.opens_since}× opened since the last review — time to look again.`;
  }
  if (project.prompt_reason === "stale") {
    return project.labeled_at
      ? `The last review was on ${exactDate(project.labeled_at)}; that is more than two months ago.`
      : "The last review is unknown; have another look at whether this project still holds up.";
  }
  return "This project has no label yet.";
}

function showProjectDrawer(project) {
  closeInlineFlp();
  state.drawerId = project.id;
  state.drawerProject = project;
  els.drawer.inert = false;
  els.drawer.setAttribute("aria-hidden", "false");
  document.body.classList.add("drawer-open");
  els.drawerScrim.hidden = false;
  renderDrawer(project);
  if (project.kind !== "logic") loadProjectPlayer(project.id);
}

function showTriage(project) {
  state.pendingTriage = project;
  els.triageTitle.textContent = baseTitle(project);
  els.triageReason.textContent = triageReasonText(project);
  els.triageChoices.innerHTML = state.labels.map((label) => `
    <button type="button" class="triage-choice" data-triage-label="${label.id}" style="--label-color:${label.color}">
      <span class="label-dot"></span>
      <span class="triage-choice-name">${esc(label.name)}</span>
      <span class="triage-choice-count">${label.count || 0}</span>
    </button>`).join("");
  if (!els.triageDialog.open) els.triageDialog.showModal();
}

function deferTriage() {
  const project = state.pendingTriage;
  els.triageDialog.close();
  state.pendingTriage = null;
  if (project) showProjectDrawer(project);
}

async function chooseTriage(button) {
  const project = state.pendingTriage;
  const labelId = Number(button.dataset.triageLabel);
  if (!project || !labelId) return;
  button.disabled = true;
  try {
    const result = await api(`/api/projects/${project.id}/label`, {
      method: "POST",
      body: { label_id: labelId },
    });
    project.label = result.label;
    project.label_id = labelId;
    const item = state.items.find((entry) => entry.id === project.id);
    if (item) {
      item.label = result.label;
      item.label_id = labelId;
    }
    els.triageDialog.close();
    state.pendingTriage = null;
    await loadLabels();
    if (state.labelFilter) loadProjects();
    else renderRows();
    showProjectDrawer(project);
    toast(`Registered as ${result.label.name}.`);
  } catch (error) {
    button.disabled = false;
    toast(error.message, "error");
  }
}

function updateDrawerLabelChips(label) {
  els.drawerBody.querySelectorAll("[data-set-label]").forEach((button) => {
    const raw = button.dataset.setLabel;
    const value = raw ? Number(raw) : null;
    button.classList.toggle("active", (label ? label.id : null) === value);
  });
}

async function refreshDrawerLabel() {
  const id = state.drawerId;
  if (!id) return;
  try {
    const project = await api(`/api/projects/${id}`);
    if (state.drawerId !== id) return;
    updateDrawerLabelChips(project.label);
    const item = state.items.find((entry) => entry.id === id);
    if (item) {
      item.label = project.label;
      item.label_id = project.label ? project.label.id : null;
    }
    renderRows();
  } catch {
    /* detailpaneel blijft gewoon staan */
  }
}

async function setDrawerLabel(labelId) {
  const id = state.drawerId;
  if (!id) return;
  try {
    const result = await api(`/api/projects/${id}/label`, {
      method: "POST",
      body: { label_id: labelId },
    });
    const item = state.items.find((entry) => entry.id === id);
    if (item) {
      item.label = result.label;
      item.label_id = labelId;
    }
    updateDrawerLabelChips(result.label);
    if (state.labelFilter) loadProjects();
    else renderRows();
    await loadLabels();
    renderLabelbar();
    toast(result.label ? `Label: ${result.label.name}` : "Label cleared");
  } catch (error) {
    toast(error.message, "error");
  }
}

function closeDrawer() {
  stopProjectPlayer();
  state.drawerId = null;
  state.drawerProject = null;
  document.body.classList.remove("drawer-open");
  els.drawer.setAttribute("aria-hidden", "true");
  els.drawer.inert = true;
  els.drawerScrim.hidden = true;
  els.drawerBody.querySelectorAll("audio").forEach((audio) => audio.pause());
}

/* ------------------------------------------------------- render koppelen */

const renderLink = { project: null };

function openRenderDialog(project) {
  if (!project) return;
  renderLink.project = project;
  els.renderTitle.textContent = `Render for “${baseTitle(project)}”`;
  els.renderPath.value = project.linked_render || project.preview || "";
  els.renderSave.textContent = project.linked_render ? "Change" : "Link";
  els.renderUnlink.hidden = !project.linked_render;
  els.renderError.hidden = true;
  els.renderPath.focus();
  if (!els.renderDialog.open) els.renderDialog.showModal();
}

function applyRenderLink(updated) {
  for (const item of state.items) {
    if (item.id !== updated.id) continue;
    item.preview_url = updated.preview_url;
    item.linked_render = updated.linked_render;
    item.render_name = updated.render_name;
  }
  for (const item of review.queue) {
    if (item.id !== updated.id) continue;
    item.preview_url = updated.preview_url;
    item.linked_render = updated.linked_render;
    item.render_name = updated.render_name;
  }
  if (state.drawerId === updated.id) showProjectDrawer(updated);
  if (review.open) renderReview();
  else renderRows();
}

async function saveRenderLink(path) {
  const project = renderLink.project;
  if (!project) return;
  els.renderSave.disabled = true;
  try {
    const updated = await api(`/api/projects/${project.id}/render`, {
      method: "POST",
      body: { path },
    });
    applyRenderLink(updated);
    if (els.renderDialog.open) els.renderDialog.close();
    toast(path === null
      ? "Render unlinked."
      : `Render linked${updated.render_name ? `: ${updated.render_name}` : "."}`);
  } catch (error) {
    els.renderError.textContent = error.message;
    els.renderError.hidden = false;
  } finally {
    els.renderSave.disabled = false;
  }
}

function renderDrawer(project) {
  const item = state.items.find((entry) => entry.id === project.id) || project;
  const title = baseTitle(project);
  const isLogic = project.kind === "logic";
  els.drawerKind.textContent = project.error
    ? "Project · read error"
    : isLogic ? "Logic Pro project" : "FL Studio project";
  els.drawerTitle.textContent = title;
  els.drawerFav.classList.toggle("on", Boolean(project.favorite));
  els.drawerFav.dataset.id = project.id;

  const missing = project.samples.filter((sample) => sample.status === "missing").length;
  const meta = [
    ["BPM", fmtBpm(project.tempo)],
    ["FL Studio", project.version || "—"],
    ["Category", project.category || "—"],
    ["PPQ", project.ppq ?? "—"],
    ["Channels", project.channels ?? "—"],
    ["Samples", `${project.samples_total}${missing ? ` · ${missing} missing` : ""}`],
    ["Size", fmtBytes(project.size)],
    ["Opened", `${project.opens ?? 0}×`],
    ["Modified", fmtDate(project.mtime)],
  ];

  const badges = [];
  if (project.favorite) badges.push('<span class="badge accent">★ favorite</span>');
  if (missing) badges.push(`<span class="badge warn">${missing} sample${missing === 1 ? "" : "s"} not found</span>`);
  if (project.duplicates.length) badges.push(`<span class="badge dup">${project.duplicates.length + 1}× the same file</span>`);
  if (project.error) badges.push(`<span class="badge error">${esc(project.error)}</span>`);
  if (project.author) badges.push(`<span class="badge plain">${esc(project.author)}</span>`);
  if (project.genre) badges.push(`<span class="badge plain">${esc(project.genre)}</span>`);

  const samples = project.samples.length ? project.samples.map((sample) => {
    const name = sample.raw.split(/[\\/]/).pop();
    const statusLabel = sample.status === "ok" ? "found" : sample.status === "missing" ? "not found" : "factory";
    const path = sample.resolved || sample.raw;
    return `<li title="${esc(statusLabel)}: ${esc(path)}">
      <span class="sample-dot ${esc(sample.status)}"></span>
      <span class="sample-name">${esc(name)}</span>
      <span class="sample-path">${esc(sample.resolved || (sample.status === "factory" ? "FL Studio factory" : "not found"))}</span>
    </li>`;
  }).join("") : '<li class="drawer-empty">No samples in this project.</li>';

  const duplicates = project.duplicates.length ? `<ul class="dup-list">${project.duplicates.map((dup) => `
    <li data-open="${dup.id}" title="${esc(dup.path)}">
      <span class="dup-name">${esc(dup.name)}</span>
      <span class="dup-meta">${esc(fmtDate(dup.mtime))}</span>
    </li>`).join("")}</ul>` : "";

  const audio = `
    <div class="section audio-block">
      <h3>Render ${project.linked_render ? '<span class="badge plain">linked</span>' : ""}</h3>
      ${project.preview_url
        ? `<audio controls preload="none" src="${esc(project.preview_url)}"></audio>
           <p class="render-file" title="${esc(project.linked_render || project.preview || "")}">${esc(project.render_name || "")}</p>`
        : `<p class="drawer-empty">${isLogic ? "No render next to this project." : "No render (.wav/.mp3) next to this project."}</p>`}
      <div class="path-actions">
        <button type="button" class="btn btn-ghost btn-mini" data-action="link-render">${project.linked_render ? "Another render…" : "Link a render…"}</button>
        ${project.linked_render ? '<button type="button" class="btn btn-ghost btn-mini" data-action="unlink-render">Unlink</button>' : ""}
      </div>
    </div>`;

  const comments = project.comments ? `
    <div class="section">
      <h3>Notes</h3>
      <div class="comments">${esc(project.comments)}</div>
    </div>` : "";

  const labelPicker = `<div class="label-pick">
    ${state.labels.map((label) => `<button type="button" class="label-chip${project.label && project.label.id === label.id ? " active" : ""}" data-set-label="${label.id}" style="--label-color:${label.color}"><span class="label-dot"></span>${esc(label.name)}</button>`).join("")}
    <button type="button" class="label-chip none${project.label ? "" : " active"}" data-set-label="">None</button>
  </div>`;

  els.drawerBody.innerHTML = `
    <div class="badge-row">${badges.join("")}</div>
    <div class="section drawer-label">
      <h3>Label</h3>
      ${labelPicker}
    </div>
    <div class="detail-path"><span>${esc(project.path)}</span><button class="icon-btn" data-action="copy-path" title="Copy the path">⧉</button></div>
    <div class="path-actions">
      <button type="button" class="btn btn-ghost btn-mini" data-action="launch-file" title="Open this project in ${isLogic ? "Logic Pro" : "FL Studio"}">Open in ${isLogic ? "Logic Pro" : "FL Studio"}</button>
      <button type="button" class="btn btn-ghost btn-mini" data-action="launch-folder" title="Show the project in the file manager">Show in folder</button>
    </div>
    <dl class="meta-grid">
      ${meta.map(([label, value]) => `<div class="meta-cell"><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("")}
    </dl>
    ${isLogic
      ? `<div class="section">
          <h3>Audio in the project</h3>
          <p class="drawer-empty">The FLP player cannot read Logic projects, but you can listen to the recordings in the bundle below${project.preview_url ? "; the render is there too." : "."}</p>
          <div data-bundle-audio></div>
        </div>`
      : `<div class="section player-block">
          <h3>Project player <span id="ppMeta">loading…</span></h3>
          <div id="ppRoot" class="pp"><p class="drawer-empty">Loading the player…</p></div>
        </div>`}
    ${audio}
    ${deliverSectionHtml(project)}
    <div class="section">
      <h3>Plugins <span>${project.plugins.length}</span></h3>
      ${project.plugins.length ? `<div class="tag-list">${project.plugins.map((name) => `<span class="tag">${esc(name)}</span>`).join("")}</div>` : '<p class="drawer-empty">No plugins recognised.</p>'}
    </div>
    <div class="section">
      <h3>Samples <span>${project.samples_total}${missing ? ` · ${missing} missing` : ""}</span></h3>
      <ul class="sample-list">${samples}</ul>
    </div>
    ${duplicates ? `<div class="section"><h3>Duplicates <span>${project.duplicates.length}</span></h3>${duplicates}</div>` : ""}
    ${comments}
  `;
  if (isLogic) {
    const slot = els.drawerBody.querySelector("[data-bundle-audio]");
    if (slot) fillBundleAudio(slot, project);
  }
}

/* --------------------------------------------------------- beoordelen */

const REVIEW_MAX = 600;
const REVIEW_PAGE_SIZE = 200;

const review = {
  open: false,
  changed: false,
  busy: false,
  listOpen: true,
  query: "",
  queue: [],
  index: 0,
  total: 0,
  // In albummodus is de ronde beperkt tot de tracks van één projectmap.
  album: null,
};

function baseTitle(item) {
  if (item.title && item.title.trim()) return item.title.trim();
  return item.name.replace(/\.(flp|logicx|logic)$/i, "");
}

function reviewTitle(item) {
  return baseTitle(item);
}

// Welke selectie loopt deze ronde? Beoordelen volgt de filterbalk, of het album.
function reviewScopeText() {
  if (review.album) return `album “${review.album.name}”`;
  if (state.labelFilter && state.labelFilter !== "none") {
    const label = labelById(Number(state.labelFilter));
    return label ? `label “${label.name}”` : "";
  }
  return "unjudged";
}

function reviewSelectionText() {
  const label = state.labelFilter && state.labelFilter !== "none"
    ? labelById(Number(state.labelFilter))
    : null;
  return label ? `projects with label “${label.name}”` : "unjudged projects";
}

async function fetchReviewQueue() {
  let params;
  if (review.album) {
    // Het album is een eigen selectie: filters van de lijst gelden hier niet.
    // Alle tracks, op naam, ook wat al beoordeeld is, zodat de tracklist
    // compleet blijft en je kunt terugspringen.
    params = new URLSearchParams({
      folder: review.album.path,
      sort: "name",
      dir: "asc",
      hide_autosaves: "1",
      dedupe: "1",
    });
  } else {
    params = new URLSearchParams(queryParams());
    // Autosaves zijn kopieën van een project, geen aparte nummers om te beoordelen.
    params.set("hide_autosaves", "1");
    if (!state.labelFilter) params.set("label", "none");
  }
  params.set("page_size", String(REVIEW_PAGE_SIZE));
  const seen = new Set();
  const queue = [];
  let total = 0;
  for (let page = 0; page < 40 && queue.length < REVIEW_MAX; page += 1) {
    params.set("page", String(page));
    const data = await api(`/api/projects?${params.toString()}`);
    total = data.total;
    if (!data.items.length) break;
    for (const item of data.items) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      queue.push(item);
    }
    if (queue.length >= total) break;
  }
  return { queue: queue.slice(0, REVIEW_MAX), total };
}

function currentReviewItem() {
  return review.open ? review.queue[review.index] || null : null;
}

function renderReviewList() {
  els.reviewShell.classList.toggle("with-list", review.listOpen);
  els.reviewList.hidden = !review.listOpen;
  els.reviewListToggle.setAttribute("aria-pressed", review.listOpen ? "true" : "false");
  if (!review.listOpen) return;
  const query = review.query.trim().toLowerCase();
  const rows = [];
  review.queue.forEach((item, index) => {
    if (query) {
      const haystack = `${reviewTitle(item)} ${item.name} ${item.dir || ""} ${item.category || ""}`.toLowerCase();
      if (!haystack.includes(query)) return;
    }
    const label = item.label
      ? `<span class="label-dot" style="--label-color:${item.label.color}" title="${esc(item.label.name)}"></span>`
      : "";
    const bpm = item.tempo ? `<span class="review-list-bpm">${fmtBpm(item.tempo)}</span>` : "";
    rows.push(`<button type="button" class="review-list-item${index === review.index ? " active" : ""}" data-review-jump="${index}" title="${esc(item.path || item.name)}">
      ${label}<span class="review-list-name">${esc(reviewTitle(item))}</span>${bpm}
    </button>`);
  });
  els.reviewListCount.textContent = query
    ? `${rows.length} of ${review.queue.length}`
    : `${review.queue.length}${review.total > review.queue.length ? ` van ${review.total}` : ""} projects`;
  els.reviewItems.innerHTML = rows.length
    ? rows.join("")
    : `<p class="review-list-empty">${query ? "No projects with this name." : "No projects in this round."}</p>`;
  const active = els.reviewItems.querySelector(".review-list-item.active");
  if (active) active.scrollIntoView({ block: "nearest" });
}

function jumpReview(index) {
  if (!review.queue[index]) return;
  review.index = index;
  renderReview();
}

function toggleReviewList() {
  review.listOpen = !review.listOpen;
  renderReviewList();
}

async function startReview() {
  if (review.open) return;
  closeInlineFlp();
  if (state.drawerId) closeDrawer();
  review.open = true;
  review.changed = false;
  review.busy = false;
  review.query = "";
  els.reviewSearch.value = "";
  review.queue = [];
  review.index = 0;
  review.total = 0;
  els.reviewMode.hidden = false;
  els.reviewMode.classList.add("loading");
  els.reviewPos.textContent = "0";
  els.reviewTotal.textContent = "0";
  els.reviewSkip.disabled = true;
  els.reviewBody.innerHTML = '<p class="review-note">Loading projects…</p>';
  els.reviewScope.textContent = review.album ? ` · album “${review.album.name}”` : "";
  els.reviewMode.focus();
  try {
    const { queue, total } = await fetchReviewQueue();
    review.queue = queue;
    review.total = total;
    renderReview();
  } catch (error) {
    closeReview();
    toast(error.message, "error");
  } finally {
    els.reviewMode.classList.remove("loading");
  }
}

function renderReview() {
  stopProjectPlayer();
  if (els.renderDialog.open) els.renderDialog.close();
  renderReviewList();
  const scope = reviewScopeText();
  els.reviewScope.textContent = scope ? ` · ${scope}` : "";
  els.reviewTotal.textContent = String(review.total);
  els.reviewSkip.disabled = false;
  const item = currentReviewItem();
  if (!item) {
    const filtered = Boolean(state.labelFilter) && !review.album;
    const done = review.changed;
    const message = done
      ? review.album
        ? "You have been through every track of this album."
        : "You have been through every project in this selection."
      : review.album
        ? "This album has no tracks to review."
        : filtered
          ? `This selection holds no ${reviewSelectionText()}. Clear the filter to review everything.`
          : "This selection holds no projects.";
    els.reviewPos.textContent = String(Math.max(review.total, 0));
    els.reviewBody.innerHTML = `<div class="review-empty">
      <strong>${done ? "Round done" : "Nothing to review"}</strong>
      <p>${esc(message)}</p>
      <div class="review-actions">
        ${filtered ? '<button type="button" class="btn btn-primary" data-review="clear-filter">Clear the filter and review everything</button>' : ""}
        <button type="button" class="btn btn-ghost" data-review="restart">Reload</button>
        <button type="button" class="btn ${filtered ? "btn-ghost" : "btn-primary"}" data-review="close">Close</button>
      </div>
    </div>`;
    return;
  }

  els.reviewPos.textContent = String(review.index + 1);
  const title = reviewTitle(item);
  const isLogic = item.kind === "logic";
  const badges = [];
  if (isLogic) badges.push('<span class="badge kind">Logic</span>');
  if (item.samples_missing > 0) {
    badges.push(`<span class="badge warn">${item.samples_missing} sample${item.samples_missing === 1 ? "" : "s"} not found</span>`);
  }
  if (item.hash) badges.push('<span class="badge dup">duplicaat</span>');
  if (item.error) badges.push('<span class="badge error">read error</span>');
  if (item.label) {
    badges.push(`<span class="badge accent"><span class="label-dot" style="--label-color:${item.label.color}"></span>${esc(item.label.name)}</span>`);
  }

  const meta = [];
  meta.push(`<span><b>BPM</b>${fmtBpm(item.tempo)}</span>`);
  meta.push(`<span><b>Category</b>${esc(item.category || "—")}</span>`);
  meta.push(`<span><b>Plugins</b>${item.plugins ? item.plugins.length : 0}</span>`);
  meta.push(`<span><b>Samples</b>${item.samples_total ?? 0}${item.samples_missing ? ` · ${item.samples_missing} mist` : ""}</span>`);
  meta.push(`<span><b>Size</b>${fmtBytes(item.size)}</span>`);
  meta.push(`<span><b>Modified</b>${fmtDate(item.mtime)}</span>`);

  const labels = (state.labels.length
    ? state.labels.map((label, index) => `
      <button type="button" class="review-label${item.label && item.label.id === label.id ? " active" : ""}" data-review-label="${label.id}" style="--label-color:${label.color}" title="${esc(label.name)} (key ${index + 1})">
        <span class="review-key">${index + 1}</span>
        <span class="label-dot"></span>
        <span class="review-label-name">${esc(label.name)}</span>
      </button>`).join("")
    : '<p class="review-note">Create a label first.</p>') +
    `<button type="button" class="review-label review-label-edit" data-review="labels" title="Rename, add or remove labels">
      <span class="review-key">✎</span>
      <span class="review-label-name">Edit labels</span>
    </button>`;

  const audio = item.preview_url
    ? `<div class="review-render">
        <span class="eyebrow">${item.linked_render ? "Linked render" : "Render next to the project"}</span>
        <audio id="reviewAudio" class="review-audio" controls preload="none" src="${esc(item.preview_url)}"></audio>
        ${item.linked_render ? `<span class="review-render-file" title="${esc(item.linked_render)}">${esc(item.render_name || "")}</span>` : ""}
      </div>`
    : "";

  els.reviewBody.innerHTML = `<article class="review-card">
    <div class="review-title-row">
      <h2 class="review-title">${esc(title)}</h2>
      <span class="review-file">${esc(item.name)}</span>
    </div>
    <p class="review-sub">${esc(relPath(item))}</p>
    ${badges.length ? `<div class="badge-row">${badges.join("")}</div>` : ""}
    <div class="review-meta">${meta.join("")}</div>
    ${isLogic
      ? `<p class="review-note">Logic-project: de FLP-speler kan dit niet lezen. ${item.preview_url ? "Play the render below." : "Link a render or listen to the recordings in the bundle below."}</p>
        <div class="review-bundle" data-bundle-audio></div>`
      : `<div class="review-player">
          <div class="review-player-head">
            <span class="eyebrow">FLP player</span>
            <span class="review-player-meta" data-pp-meta>loading…</span>
          </div>
          <div class="pp" data-pp-root><p class="drawer-empty">Loading the player…</p></div>
        </div>`}
    ${audio}
    <div class="review-labels">${labels}</div>
    <div class="review-actions">
      <button type="button" class="btn btn-ghost btn-mini" data-review="details">Open details</button>
      <button type="button" class="btn btn-ghost btn-mini" data-review="render">${item.preview_url ? "Change render" : "Link a render"}</button>
      <button type="button" class="btn btn-ghost btn-mini" data-review="launch">Openen in ${isLogic ? "Logic Pro" : "FL Studio"}</button>
    </div>
  </article>`;

  if (isLogic) {
    const slot = els.reviewBody.querySelector("[data-bundle-audio]");
    if (slot) fillBundleAudio(slot, item);
    return;
  }
  const playerRoot = els.reviewBody.querySelector("[data-pp-root]");
  loadProjectPlayer(item.id, playerRoot, () => {
    const current = currentReviewItem();
    return review.open && current !== null && current.id === item.id;
  }, { lazy: true });
}

function advanceReview() {
  const audio = $("reviewAudio");
  if (audio) audio.pause();
  review.index += 1;
  renderReview();
}

async function labelReview(labelId) {
  const item = currentReviewItem();
  const label = labelById(labelId);
  if (!item || !label || review.busy) return;
  review.busy = true;
  try {
    await api(`/api/projects/${item.id}/label`, {
      method: "POST",
      body: { label_id: labelId },
    });
    review.changed = true;
    toast(`Registered as ${label.name}.`);
    if (review.album) {
      // In een album blijft de tracklist staan: de track krijgt zijn locatie
      // en de kaart schuift op naar de volgende.
      item.label = { id: label.id, name: label.name, color: label.color };
      review.index += 1;
    } else {
      // Het project is beoordeeld en hoort niet meer in de ronde; de kaart
      // schuift op naar het volgende project op dezelfde plek.
      review.queue.splice(review.index, 1);
      review.total = Math.max(review.queue.length, review.total - 1);
    }
    renderReview();
    loadLabels();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    review.busy = false;
  }
}

function skipReview() {
  if (!currentReviewItem()) return;
  advanceReview();
}

function toggleReviewAudio() {
  if (songPlayer.data && songPlayer.events.length) {
    togglePlayer();
    return;
  }
  const audio = $("reviewAudio");
  if (!audio) return;
  if (audio.paused) {
    audio.play().catch(() => toast("The audio could not be played.", "error"));
  } else {
    audio.pause();
  }
}

async function openReviewDetails() {
  const item = currentReviewItem();
  if (!item) return;
  try {
    const project = await api(`/api/projects/${item.id}`);
    closeReview();
    showProjectDrawer(project);
  } catch (error) {
    toast(error.message, "error");
  }
}

async function launchReviewProject() {
  const item = currentReviewItem();
  if (!item) return;
  try {
    await api(`/api/projects/${item.id}/launch`, { method: "POST", body: { target: "file" } });
    toast(startedMessage(item));
  } catch (error) {
    toast(error.message, "error");
  }
}

function clearReviewFilter() {
  state.labelFilter = "";
  renderLabelbar();
  restartReview();
}

async function restartReview() {
  els.reviewBody.innerHTML = '<p class="review-note">Loading projects…</p>';
  els.reviewMode.classList.add("loading");
  try {
    const { queue, total } = await fetchReviewQueue();
    review.queue = queue;
    review.total = total;
    review.index = 0;
    renderReview();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    els.reviewMode.classList.remove("loading");
  }
}

function closeReview() {
  if (!review.open) return;
  const audio = $("reviewAudio");
  if (audio) audio.pause();
  stopProjectPlayer();
  review.open = false;
  review.busy = false;
  review.album = null;
  els.reviewMode.hidden = true;
  if (review.changed) {
    review.changed = false;
    const refresh = state.view === "albums" ? loadAlbums : loadProjects;
    Promise.all([loadLabels(), loadFacets()]).then(() => refresh()).catch(() => {});
  }
}

async function startAlbumReview(albumPath) {
  const album = state.albums.find((entry) => entry.path === albumPath)
    || { path: albumPath, name: albumPath.split(/[\\/]/).pop() || albumPath };
  if (review.open) closeReview();
  review.album = { path: album.path, name: album.name };
  await startReview();
  if (!review.open || !review.album) return;
  // Begin bij de eerste track zonder locatie; is alles al gedaan, dan bij 1.
  const first = review.queue.findIndex((item) => !item.label);
  review.index = first >= 0 ? first : 0;
  renderReview();
}

/* ------------------------------------------------------- project player */

const songPlayer = {
  ctx: null,
  root: null,
  projectId: null,
  data: null,
  mode: "arrangement",
  pattern: null,
  events: [],
  duration: 0,
  offset: 0,
  startedAt: 0,
  playing: false,
  index: 0,
  nodes: new Set(),
  buffers: new Map(),
  failed: new Set(),
  waiting: [],
  pendingStart: null,
  token: 0,
  loading: false,
  lazy: false,
  queue: [],
  pending: new Set(),
  active: 0,
  timer: null,
  raf: null,
  analyser: null,
  eq: null,
  meterData: null,
  /* A–B: twee punten in de tijdlijn; met "herhalen" speelt het stuk rond. */
  loop: { a: null, b: null, on: false },
  /* Snelheid werkt als een bandje: alles wordt tegelijk sneller of trager,
     dus ook de toonhoogte. 1 is de snelheid van het project zelf. */
  speed: 1,
  /* Masterfader uit de mixer van het project; 1 = ongewijzigd. */
  flGain: 1,
  /* Gekozen insert voor dit project, of null voor "zoals opgeslagen". */
  insertMix: null,
  volumes: new Map(),
  mixNodes: new Map(),
  els: {},
};

const PLAYER_SETTINGS_KEY = "flpScanner.playerSettings";
const SPEED_MIN = 0.5;
const SPEED_MAX = 1.5;
const SPEED_STEP = 0.05;
const VOLUME_MIN_DB = -24;
const VOLUME_MAX_DB = 6;
let playerSettings = loadPlayerSettings();
let playerSettingsTimer = null;

function loadPlayerSettings() {
  try {
    const parsed = JSON.parse(localStorage.getItem(PLAYER_SETTINGS_KEY) || "{}");
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function writePlayerSettings() {
  try {
    localStorage.setItem(PLAYER_SETTINGS_KEY, JSON.stringify(playerSettings));
  } catch {
    /* opslag vol of privémodus: de instelling geldt dan alleen deze sessie */
  }
}

function playerSpeed() {
  return songPlayer.speed || 1;
}

function playerSettingsFor(projectId) {
  return playerSettings[String(projectId)] || null;
}

function normalizeSpeed(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 1;
  const stepped = Number((Math.round(number / SPEED_STEP) * SPEED_STEP).toFixed(2));
  return Math.max(SPEED_MIN, Math.min(SPEED_MAX, stepped));
}

function normalizeVolumeDb(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  return Math.max(VOLUME_MIN_DB, Math.min(VOLUME_MAX_DB, Math.round(number * 2) / 2));
}

function channelVolumeDb(channelId) {
  const key = String(channelId);
  return songPlayer.volumes.has(key) ? songPlayer.volumes.get(key) : 0;
}

function volumeLinear(db) {
  return 10 ** (db / 20);
}

function fmtSpeed(value) {
  const text = normalizeSpeed(value).toFixed(2).replace(".", ",");
  return `${text.replace(/,?0+$/, "") || "1"}×`;
}

function fmtVolume(db) {
  const value = normalizeVolumeDb(db);
  if (value === 0) return "0 dB";
  const text = value > 0 ? `+${value}` : String(value);
  return `${text.replace(".", ",")} dB`;
}

function playerSettingsAreDefault() {
  if (normalizeSpeed(songPlayer.speed) !== 1) return false;
  if (songPlayer.insertMix !== null) return false;
  for (const db of songPlayer.volumes.values()) {
    if (normalizeVolumeDb(db) !== 0) return false;
  }
  return true;
}

/* Instellingen worden per project bewaard: een snelheid of mix die je mooi
   vindt klinkt de volgende keer weer zo. */
function savePlayerSettingsNow() {
  clearTimeout(playerSettingsTimer);
  playerSettingsTimer = null;
  if (songPlayer.projectId === null) return;
  const id = String(songPlayer.projectId);
  if (playerSettingsAreDefault()) {
    delete playerSettings[id];
  } else {
    const volumes = {};
    for (const [key, db] of songPlayer.volumes) {
      const value = normalizeVolumeDb(db);
      if (value !== 0) volumes[key] = value;
    }
    playerSettings[id] = { speed: normalizeSpeed(songPlayer.speed), volumes };
    if (songPlayer.insertMix !== null) playerSettings[id].insert = songPlayer.insertMix;
  }
  writePlayerSettings();
  updatePlayerSaveState();
}

function schedulePlayerSettingsSave() {
  clearTimeout(playerSettingsTimer);
  playerSettingsTimer = setTimeout(savePlayerSettingsNow, 300);
}

function loadPlayerSettingsFor(projectId) {
  clearTimeout(playerSettingsTimer);
  playerSettingsTimer = null;
  const stored = playerSettingsFor(projectId);
  songPlayer.speed = stored ? normalizeSpeed(stored.speed) : 1;
  /* Alleen een insert die dit project ook echt heeft telt nog mee. */
  const insert = stored && stored.insert !== undefined ? Number(stored.insert) : null;
  songPlayer.insertMix = mixerChoices().some((row) => row.index === insert) ? insert : null;
  songPlayer.volumes = new Map();
  if (stored && stored.volumes && typeof stored.volumes === "object") {
    for (const [key, db] of Object.entries(stored.volumes)) {
      const value = normalizeVolumeDb(db);
      if (value !== 0) songPlayer.volumes.set(key, value);
    }
  }
}

function fmtTime(seconds) {
  const value = Math.max(0, Number(seconds) || 0);
  const minutes = Math.floor(value / 60);
  const rest = Math.floor(value % 60);
  return `${minutes}:${String(rest).padStart(2, "0")}`;
}

function tickSeconds(ticks) {
  const data = songPlayer.data;
  if (!data) return 0;
  return ((ticks / Math.max(1, data.ppq)) * (60 / Math.max(1, data.bpm))) / playerSpeed();
}

function noteRate(channel, key, finePitch) {
  const cents = ((finePitch === undefined ? 120 : finePitch) - 120) * 10 + (channel.fine || 0);
  const semitones = key - (channel.root ?? 60) + cents / 1200;
  return Math.max(0.06, Math.min(16, Math.pow(2, semitones / 12)));
}

/* FL 25 bewaart niet door welke insert een kanaal speelt. Daarom kun je in de
   speler zelf een insert kiezen: de fader en pan daarvan tellen dan mee voor
   alle kanalen. De effecten op die insert draaien nog steeds niet mee. */
function mixerChoices() {
  const mixer = songPlayer.data && songPlayer.data.mixer;
  return (mixer && mixer.choices) || [];
}

function insertMixRow() {
  if (songPlayer.insertMix === null || songPlayer.insertMix === undefined) return null;
  return mixerChoices().find((row) => row.index === songPlayer.insertMix) || null;
}

function insertMixGain() {
  const row = insertMixRow();
  if (!row) return 1;
  if (row.muted) return 0;
  if (typeof row.db !== "number") return 1;
  return 10 ** (row.db / 20);
}

function insertMixPan() {
  const row = insertMixRow();
  return row && typeof row.pan === "number" ? row.pan : 0;
}

function clampPan(pan) {
  return Math.max(-1, Math.min(1, pan));
}

function noteGain(channel, velocity) {
  const gain = (Math.max(0, Math.min(127, velocity || 100)) / 127) * (channel.gain ?? 1) * 1.15;
  return Math.max(0, Math.min(1.6, gain));
}

function notePan(channel, pan) {
  const own = ((pan === undefined ? 64 : pan) - 64) / 64;
  return Math.max(-1, Math.min(1, own + (channel.pan || 0)));
}

function playerEvents() {
  const data = songPlayer.data;
  if (!data) return [];
  const byIid = new Map(data.channels.map((channel) => [channel.iid, channel]));
  const byPattern = new Map(data.patterns.map((pattern) => [pattern.id, pattern]));
  const events = [];
  const mixGain = insertMixGain();
  const mixPan = insertMixPan();

  const addNote = (channelId, key, fine, velocity, pan, startTicks, lengthTicks) => {
    const channel = byIid.get(channelId);
    if (!channel || !channel.audio_url) return;
    events.push({
      t: tickSeconds(startTicks),
      dur: lengthTicks ? tickSeconds(lengthTicks) : 0,
      url: channel.audio_url,
      channel: channelId,
      /* De snelheid verandert de toonhoogte mee, net als een bandje. */
      rate: noteRate(channel, key, fine) * playerSpeed(),
      gain: Math.min(1.6, noteGain(channel, velocity) * mixGain),
      pan: clampPan(notePan(channel, pan) + mixPan),
    });
  };

  if (songPlayer.mode === "pattern") {
    const pattern = byPattern.get(songPlayer.pattern);
    if (pattern) {
      for (const [pos, key, length, channelId, velocity, pan, fine] of pattern.notes) {
        addNote(channelId, key, fine, velocity, pan, pos, length);
      }
    }
  } else {
    for (const clip of data.clips) {
      const pattern = byPattern.get(clip.pattern);
      if (!pattern) continue;
      for (const [pos, key, length, channelId, velocity, pan, fine] of pattern.notes) {
        if (pos >= clip.len) continue;
        const trimmed = length > 0 ? Math.min(length, clip.len - pos) : 0;
        addNote(channelId, key, fine, velocity, pan, clip.pos + pos, trimmed);
      }
    }
    for (const clip of data.audio_clips) {
      const channel = byIid.get(clip.channel);
      if (!channel || !channel.audio_url) continue;
      events.push({
        t: tickSeconds(clip.pos),
        dur: tickSeconds(clip.len),
        url: channel.audio_url,
        channel: clip.channel,
        rate: playerSpeed(),
        gain: Math.min(1.4, (channel.gain ?? 1) * mixGain),
        pan: clampPan((channel.pan || 0) + mixPan),
        offset: clip.start || 0,
      });
    }
  }
  events.sort((a, b) => a.t - b.t);
  return events;
}

function rebuildTimeline() {
  songPlayer.events = playerEvents();
  if (!songPlayer.data) {
    songPlayer.duration = 0;
    return;
  }
  if (songPlayer.mode === "pattern") {
    const end = songPlayer.events.reduce((max, event) => Math.max(max, event.t + (event.dur || 0)), 0);
    songPlayer.duration = Math.max(0.5, Math.min(1800, end + 1.2));
  } else {
    songPlayer.duration = (songPlayer.data.duration || 0) / playerSpeed();
  }
  songPlayer.offset = 0;
  songPlayer.index = 0;
}

function playerLanes(data) {
  const lanes = new Map();
  const add = (key, clip) => {
    if (!lanes.has(key)) lanes.set(key, []);
    lanes.get(key).push(clip);
  };
  for (const clip of data.clips) add(`p${clip.track}`, clip);
  for (const clip of data.audio_clips) add(`c${clip.track}`, clip);
  const ordered = [...lanes.values()].sort(
    (a, b) => Math.min(...a.map((clip) => clip.pos)) - Math.min(...b.map((clip) => clip.pos))
  );
  if (!ordered.length) return { html: "", hidden: 0 };
  const duration = Math.max(0.1, songPlayer.duration);
  const shown = ordered.slice(0, 8);
  const html = shown.map((clips) => `
    <div class="pp-lane">
      ${clips.map((clip) => {
        const left = Math.max(0, Math.min(100, (tickSeconds(clip.pos) / duration) * 100));
        const width = Math.max(0.7, Math.min(100 - left, (tickSeconds(clip.len) / duration) * 100));
        return `<button type="button" class="pp-clip" data-seek="${tickSeconds(clip.pos).toFixed(2)}" style="left:${left}%;width:${width}%" title="${esc(clip.name)} · ${fmtTime(tickSeconds(clip.pos))}">${esc(clip.name)}</button>`;
      }).join("")}
    </div>`).join("");
  return { html, hidden: ordered.length - shown.length };
}

function fmtMixerDb(db) {
  if (db === null || db === undefined) return "—";
  if (db <= -60) return "−∞ dB";
  return `${db > 0 ? "+" : ""}${db.toFixed(1)} dB`;
}

function fmtMixerPan(pan) {
  if (pan === null || pan === undefined) return "";
  if (Math.abs(pan) < 0.01) return "center";
  return `${pan < 0 ? "L" : "R"} ${Math.round(Math.abs(pan) * 100)}%`;
}

/* De mixer uit het FLP: per insert de fader, de pan en de effectketen. Alleen
   de faders en pans kunnen worden toegepast; de plugins zelf zitten niet in
   het bestand en draaien dus niet mee. */
function playerMixerHtml(mixer) {
  if (!mixer) return "";
  const master = mixer.master || {};
  const effects = (master.effects || []).length
    + (mixer.inserts || []).reduce((sum, row) => sum + (row.effects || []).length, 0);
  if (!effects && !(mixer.inserts || []).length) return "";

  const row = (label, entry) => {
    const values = [fmtMixerDb(entry.db), fmtMixerPan(entry.pan)];
    if (entry.solo) values.push("solo");
    if (entry.muted) values.push("muted");
    const list = entry.effects || [];
    const rest = list.slice(3);
    const chain = list.slice(0, 3).map((effect, index) =>
      `${index ? '<span class="pp-fx-arrow">→</span>' : ""}<span class="pp-fx">${esc(effect.name)}</span>`
    ).join("") + (rest.length
      ? `<span class="pp-fx more" title="${esc(rest.map((effect) => effect.name).join(", "))}">+${rest.length}</span>`
      : "");
    return `<li class="pp-insert">
      <span class="pp-insert-name">${esc(label)}</span>
      <span class="pp-insert-values">${esc(values.filter(Boolean).join(" · "))}</span>
      <span class="pp-chain">${chain || '<span class="pp-fx none">no effects</span>'}</span>
    </li>`;
  };

  const rows = [row("Master", master)];
  for (const entry of mixer.inserts || []) {
    rows.push(row(`Insert ${entry.index}`, entry));
  }
  const hidden = mixer.hidden || 0;
  const choices = mixer.choices || [];
  const picker = mixer.routed || !choices.length ? "" : `
      <label class="pp-insert-pick">
        <span>Channels play through</span>
        <select data-pp="insertMix" aria-label="Insert every channel plays through">
          <option value=""${songPlayer.insertMix === null ? " selected" : ""}>as saved</option>
          ${choices.map((choice) => {
            const pan = fmtMixerPan(choice.pan);
            const label = `Insert ${choice.index} · ${fmtMixerDb(choice.db)}${pan ? ` · ${pan}` : ""}`;
            return `<option value="${choice.index}"${choice.index === songPlayer.insertMix ? " selected" : ""}>${esc(label)}</option>`;
          }).join("")}
        </select>
      </label>`;
  return `
    <details class="pp-mixer" open>
      <summary>
        <b>Mixer from the project</b>
        <span class="pp-mixer-tag ${mixer.routed || insertMixRow() ? "on" : "off"}">${mixer.routed ? "faders applied" : insertMixRow() ? "insert applied" : "not applied"}</span>
      </summary>
      ${picker}
      <ul class="pp-inserts">${rows.join("")}</ul>
      ${hidden > 0 ? `<p class="pp-note">+${hidden} insert${hidden === 1 ? "" : "s"} not shown</p>` : ""}
      <p class="pp-note" data-mixer-note>${esc(mixerNoteText(mixer))}</p>
    </details>`;
}

function mixerNoteText(mixer) {
  if (mixer.routed) {
    return "The faders and pans are applied. The effects themselves cannot run here: FL's own plugins and VSTs are not part of the project file.";
  }
  const row = insertMixRow();
  if (row) {
    const pan = fmtMixerPan(row.pan);
    return `Every channel goes through Insert ${row.index} (${fmtMixerDb(row.db)}${pan ? `, ${pan}` : ""}). The effects on that insert still do not run: FL's plugins and VSTs are not part of the project file.`;
  }
  if (!(mixer.choices || []).length) {
    return "Faders, pans and chains come from the project file. This FL version does not save which insert each channel plays through, so the chains are shown but not applied.";
  }
  return "This FL version does not save which insert each channel plays through. Pick one above and its fader and pan count for every channel; the chains themselves stay unplayed.";
}

/* De keuze opnieuw toepassen: de tijdlijn draagt de versterking per noot mee,
   dus hij wordt opnieuw opgebouwd op de plek waar je was. */
function setInsertMix(value) {
  const next = value === "" || value === null || value === undefined ? null : Number(value);
  const wanted = Number.isFinite(next) ? next : null;
  if (wanted === songPlayer.insertMix) return;
  const wasPlaying = songPlayer.playing;
  const position = wasPlaying ? songTime() : songPlayer.offset;
  songPlayer.insertMix = wanted;
  rebuildTimeline();
  songPlayer.offset = Math.max(0, Math.min(songPlayer.duration, position));
  updateMixerUi();
  schedulePlayerSettingsSave();
  updatePlayerSaveState();
  if (wasPlaying) playFrom(songPlayer.offset);
  else {
    prefetchSamples(songPlayer.offset);
    updatePlayerUi();
  }
}

function updateMixerUi() {
  const root = songPlayer.root;
  const mixer = songPlayer.data && songPlayer.data.mixer;
  if (!root || !mixer) return;
  const select = root.querySelector("[data-pp='insertMix']");
  const row = insertMixRow();
  if (select) select.value = row ? String(row.index) : "";
  const tag = root.querySelector(".pp-mixer-tag");
  if (tag) {
    tag.textContent = mixer.routed ? "faders applied" : row ? "insert applied" : "not applied";
    tag.classList.toggle("on", Boolean(mixer.routed || row));
  }
  const note = root.querySelector("[data-mixer-note]");
  if (note) note.textContent = mixerNoteText(mixer);
}

function channelKindLabel(channel) {
  if (channel.status === "missing") return "sample missing";
  if (channel.kind === "audio_clip") return "audio clip";
  if (channel.kind === "sampler") return "sample";
  return "synth/VST";
}

function renderPlayerShell(data) {
  const root = songPlayer.root || document.getElementById("ppRoot");
  if (!root) return;
  const meta = root.parentElement?.querySelector("[data-pp-meta]")
    || document.getElementById("ppMeta");
  if (meta) {
    meta.textContent = `${data.stats.notes} notes · ${data.stats.patterns} patterns · ${data.stats.playable} with audio`;
  }
  const duration = songPlayer.duration;
  const lanes = playerLanes(data);
  const patternOptions = data.patterns.map((pattern) =>
    `<option value="${pattern.id}">${esc(pattern.name)} (${pattern.notes.length})</option>`
  ).join("");
  let picker = '<span class="pp-mode">Arrangement</span>';
  if (data.mode === "pattern" && data.patterns.length > 1) {
    picker = `<label class="pp-pick">Pattern <select data-pp="pattern">${patternOptions}</select></label>`;
  } else if (data.mode === "pattern" && data.patterns.length === 1) {
    picker = `<span class="pp-mode">Pattern: ${esc(data.patterns[0].name)}</span>`;
  }
  const channelRows = data.channels.slice(0, 28).map((channel) => {
    const state_ = channel.audio_url ? "on" : channel.status === "missing" ? "miss" : "off";
    const key = String(channel.iid);
    const db = channelVolumeDb(key);
    /* Een kanaal zonder geluid heeft niets om harder of zachter te zetten. */
    const disabled = channel.audio_url ? "" : " disabled";
    return `<li class="pp-channel ${state_}" title="${esc(channel.name)} — ${esc(channelKindLabel(channel))}">
      <span class="pp-dot"></span><span class="pp-channel-name">${esc(channel.name)}</span>
      <span class="pp-channel-kind">${esc(channelKindLabel(channel))}</span>
      <input type="range" class="pp-fader" min="${VOLUME_MIN_DB}" max="${VOLUME_MAX_DB}" step="0.5"
        value="${db}" data-pp-vol="${key}" aria-label="Volume of ${esc(channel.name)}"
        title="Volume of ${esc(channel.name)} — double-click for 0 dB"${disabled}>
      <output class="pp-vol-val" data-vol-out="${key}">${esc(fmtVolume(db))}</output>
    </li>`;
  }).join("");
  const extraChannels = data.channels.length - Math.min(28, data.channels.length);

  root.innerHTML = `
    <div class="pp-transport">
      <button type="button" class="pp-btn pp-toggle" data-pp="toggle" aria-label="Play" title="Play">▶</button>
      <button type="button" class="pp-btn" data-pp="stop" aria-label="Stop" title="Stop">■</button>
      <span class="pp-clock"><b data-pp="cur">0:00</b> / <span data-pp="dur">${fmtTime(duration)}</span></span>
      <span class="pp-meter" data-pp="meter" title="Output level — moves when the player makes sound" aria-hidden="true"><i></i></span>
      <span class="pp-tempo" data-pp="tempo">${fmtBpm(data.bpm)} BPM</span>
      ${picker}
    </div>
    <div class="pp-tools">
      <div class="pp-speed" data-pp="speedBox" title="Playback speed — tempo and pitch together, like a tape">
        <span class="pp-speed-label">Speed</span>
        <input type="range" min="${SPEED_MIN}" max="${SPEED_MAX}" step="${SPEED_STEP}"
          value="${normalizeSpeed(songPlayer.speed)}" data-pp="speed" aria-label="Playback speed">
        <output class="pp-speed-out" data-pp="speedOut">${esc(fmtSpeed(songPlayer.speed))}</output>
        <button type="button" class="pp-reset" data-pp="speedReset"
          title="Back to 1× and clear the saved speed" aria-label="Reset the speed">↺</button>
      </div>
      <label class="pp-goto" title="Jump to a time — type for example 1:23 or 83">
        <span>Go to</span>
        <input type="text" inputmode="numeric" placeholder="1:23" data-pp="goto" aria-label="Go to a time in minutes:seconds">
      </label>
      <div class="pp-loop" data-pp="loopBox">
        <button type="button" class="pp-loop-btn" data-pp="setA" title="Set point A at the current spot; clicking again clears it">A</button>
        <button type="button" class="pp-loop-btn" data-pp="setB" title="Set point B at the current spot; clicking again clears it">B</button>
        <button type="button" class="pp-loop-btn pp-loop-on" data-pp="toggleLoop" title="Repeat the part between A and B" aria-pressed="false">⟲</button>
        <span class="pp-loop-time" data-pp="loopTime" hidden></span>
      </div>
    </div>
    <div class="pp-seek" data-pp="seek" role="slider" aria-label="Position" tabindex="0"
      title="Drag to jump; click to play from there">
      <i data-pp="fill"></i>
      <span class="pp-loop-range" data-pp="loopRange" hidden></span>
      <span class="pp-mark pp-mark-a" data-pp="markA" hidden title="A"></span>
      <span class="pp-mark pp-mark-b" data-pp="markB" hidden title="B"></span>
    </div>
    ${lanes.html ? `<div class="pp-lanes">${lanes.html}<span class="pp-playhead" data-pp="head"></span></div>` : ""}
    ${lanes.hidden > 0 ? `<p class="pp-note">+${lanes.hidden} lane${lanes.hidden === 1 ? "" : "s"} not shown</p>` : ""}
    <ul class="pp-channels">${channelRows}</ul>
    ${extraChannels > 0 ? `<p class="pp-note">+${extraChannels} channel${extraChannels === 1 ? "" : "s"} not shown</p>` : ""}
    ${playerMixerHtml(data.mixer)}
    <p class="pp-note pp-save" data-pp="saveState"></p>
    <p class="pp-note pp-hint" data-pp="hint"></p>
  `;

  songPlayer.els = {
    root,
    toggle: root.querySelector("[data-pp='toggle']"),
    stop: root.querySelector("[data-pp='stop']"),
    cur: root.querySelector("[data-pp='cur']"),
    meter: root.querySelector("[data-pp='meter']"),
    dur: root.querySelector("[data-pp='dur']"),
    fill: root.querySelector("[data-pp='fill']"),
    head: root.querySelector("[data-pp='head']"),
    hint: root.querySelector("[data-pp='hint']"),
    pattern: root.querySelector("[data-pp='pattern']"),
    speed: root.querySelector("[data-pp='speed']"),
    speedOut: root.querySelector("[data-pp='speedOut']"),
    speedBox: root.querySelector("[data-pp='speedBox']"),
    tempo: root.querySelector("[data-pp='tempo']"),
    channels: root.querySelector(".pp-channels"),
    saveState: root.querySelector("[data-pp='saveState']"),
    seek: root.querySelector("[data-pp='seek']"),
    goto: root.querySelector("[data-pp='goto']"),
    loopBox: root.querySelector("[data-pp='loopBox']"),
    setA: root.querySelector("[data-pp='setA']"),
    setB: root.querySelector("[data-pp='setB']"),
    toggleLoop: root.querySelector("[data-pp='toggleLoop']"),
    loopTime: root.querySelector("[data-pp='loopTime']"),
    loopRange: root.querySelector("[data-pp='loopRange']"),
    markA: root.querySelector("[data-pp='markA']"),
    markB: root.querySelector("[data-pp='markB']"),
  };
  if (songPlayer.els.pattern && songPlayer.pattern !== null) {
    songPlayer.els.pattern.value = String(songPlayer.pattern);
  }
  if (songPlayer.els.channels) {
    songPlayer.els.channels.classList.toggle("tweaked", !playerSettingsAreDefault());
  }
  root.onclick = (event) => {
    const clip = event.target.closest("[data-seek]");
    if (clip) {
      seekPlayer(Number(clip.dataset.seek));
      return;
    }
    const button = event.target.closest("[data-pp]");
    if (!button) return;
    const action = button.dataset.pp;
    if (action === "toggle") togglePlayer();
    else if (action === "stop") stopTransport();
    else if (action === "speedReset") resetPlayerSpeed();
    else if (action === "setA") setLoopPoint("a");
    else if (action === "setB") setLoopPoint("b");
    else if (action === "toggleLoop") toggleLoop();
  };
  /* Tijdens het slepen laat de slider alleen zijn waarde zien; pas bij
     loslaten wordt de tijdlijn opnieuw opgebouwd. Zo blijft het soepel op
     een project met duizenden noten. */
  root.oninput = (event) => {
    const speed = event.target.closest("[data-pp='speed']");
    if (speed) {
      if (songPlayer.els.speedOut) songPlayer.els.speedOut.textContent = fmtSpeed(speed.value);
      songPlayer.els.speedBox?.classList.toggle("tweaked", normalizeSpeed(speed.value) !== 1);
      return;
    }
    const fader = event.target.closest("[data-pp-vol]");
    if (fader) setChannelVolume(fader.dataset.ppVol, Number(fader.value));
  };
  root.onchange = (event) => {
    const speed = event.target.closest("[data-pp='speed']");
    if (speed) setPlayerSpeed(Number(speed.value));
    const insert = event.target.closest("[data-pp='insertMix']");
    if (insert) setInsertMix(insert.value);
  };
  /* Dubbelklik op een fader zet dat kanaal terug op 0 dB, net als in een
     mixer. */
  root.ondblclick = (event) => {
    const fader = event.target.closest("[data-pp-vol]");
    if (!fader) return;
    event.preventDefault();
    fader.value = "0";
    setChannelVolume(fader.dataset.ppVol, 0);
  };
  if (songPlayer.els.pattern) {
    songPlayer.els.pattern.addEventListener("change", () => {
      songPlayer.pattern = Number(songPlayer.els.pattern.value);
      stopTransport();
      rebuildTimeline();
      if (songPlayer.els.dur) songPlayer.els.dur.textContent = fmtTime(songPlayer.duration);
      updatePlayerUi();
    });
  }
  if (songPlayer.els.seek) {
    songPlayer.els.seek.addEventListener("pointerdown", startScrub);
    songPlayer.els.seek.addEventListener("keydown", onSeekKey);
  }
  if (songPlayer.els.goto) {
    songPlayer.els.goto.addEventListener("keydown", (event) => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      gotoTime(songPlayer.els.goto.value);
    });
  }
  updateSpeedUi();
  updateLoopUi();
  updatePlayerSaveState();
  updatePlayerUi();
}

function updatePlayerUi() {
  const current = songPlayer.playing ? songTime() : songPlayer.offset;
  const duration = Math.max(0.001, songPlayer.duration);
  const percent = Math.max(0, Math.min(100, (current / duration) * 100));
  if (songPlayer.els.meter) {
    let level = 0;
    if (songPlayer.playing && songPlayer.analyser && songPlayer.ctx
        && songPlayer.ctx.state === "running") {
      const data = songPlayer.meterData
        || (songPlayer.meterData = new Float32Array(songPlayer.analyser.fftSize));
      songPlayer.analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (let i = 0; i < data.length; i += 1) sum += data[i] * data[i];
      level = Math.min(1, Math.sqrt(sum / data.length) * 3);
    }
    songPlayer.els.meter.style.setProperty("--level", level.toFixed(3));
    songPlayer.els.meter.classList.toggle("on", level > 0.02);
  }
  if (songPlayer.els.fill) songPlayer.els.fill.style.width = `${percent}%`;
  if (songPlayer.els.head) songPlayer.els.head.style.left = `${percent}%`;
  if (songPlayer.els.cur) songPlayer.els.cur.textContent = fmtTime(current);
  if (songPlayer.els.toggle) {
    songPlayer.els.toggle.textContent = songPlayer.playing ? "❚❚" : "▶";
    songPlayer.els.toggle.setAttribute("aria-label", songPlayer.playing ? "Pauze" : "Play");
  }
}

/* ---------------------------------------------------- tijdlijn & A–B */

let scrub = null;

function playerPosition() {
  return songPlayer.playing ? songTime() : songPlayer.offset;
}

function parseGotoTime(text) {
  const raw = String(text || "").trim().replace(",", ".");
  if (!raw) return null;
  const parts = raw.split(":");
  if (parts.length === 1) {
    const seconds = Number(raw);
    return Number.isFinite(seconds) && seconds >= 0 ? seconds : null;
  }
  if (parts.length !== 2) return null;
  const minutes = Number(parts[0]);
  const seconds = Number(parts[1]);
  if (!Number.isFinite(minutes) || !Number.isFinite(seconds) || seconds >= 60) return null;
  return Math.max(0, minutes) * 60 + seconds;
}

function gotoTime(text) {
  const seconds = parseGotoTime(text);
  if (seconds === null) {
    toast("Type a time like 1:23, 83 or 1:23.5.");
    return false;
  }
  seekPlayer(Math.min(songPlayer.duration, seconds));
  if (songPlayer.els.goto) songPlayer.els.goto.value = "";
  return true;
}

function setLoopPoint(which) {
  if (!songPlayer.data) return;
  const loop = songPlayer.loop;
  const position = playerPosition();
  if (loop[which] !== null && Math.abs(loop[which] - position) < 0.35) {
    loop[which] = null;
  } else if (which === "b" && loop.a !== null && position <= loop.a) {
    toast("B has to come after A — set a later point first.");
    return;
  } else {
    loop[which] = position;
    if (which === "a" && loop.b !== null && loop.b <= position) loop.b = null;
  }
  if (!(loop.a !== null && loop.b !== null && loop.b > loop.a)) loop.on = false;
  updateLoopUi();
}

function toggleLoop() {
  const loop = songPlayer.loop;
  if (loop.a === null || loop.b === null || loop.b <= loop.a) {
    toast("Set an A point and a B point first.");
    return;
  }
  loop.on = !loop.on;
  if (loop.on) {
    const position = playerPosition();
    if (position < loop.a || position >= loop.b) {
      if (songPlayer.playing) playFrom(loop.a);
      else seekPlayer(loop.a);
    }
  }
  updateLoopUi();
  toast(loop.on
    ? `A–B herhaalt: ${fmtTime(loop.a)} – ${fmtTime(loop.b)}.`
    : "Repeat off.");
}

function updateLoopUi() {
  const els = songPlayer.els;
  const loop = songPlayer.loop;
  const duration = Math.max(0.001, songPlayer.duration);
  const valid = loop.a !== null && loop.b !== null && loop.b > loop.a;
  if (els.loopRange) {
    els.loopRange.hidden = !valid;
    if (valid) {
      els.loopRange.style.left = `${(loop.a / duration) * 100}%`;
      els.loopRange.style.width = `${Math.max(0.6, ((loop.b - loop.a) / duration) * 100)}%`;
    }
  }
  for (const [key, mark] of [["a", els.markA], ["b", els.markB]]) {
    if (!mark) continue;
    mark.hidden = loop[key] === null;
    if (loop[key] !== null) mark.style.left = `${(loop[key] / duration) * 100}%`;
  }
  if (els.setA) els.setA.classList.toggle("set", loop.a !== null);
  if (els.setB) els.setB.classList.toggle("set", loop.b !== null);
  if (els.toggleLoop) {
    els.toggleLoop.disabled = !valid;
    els.toggleLoop.classList.toggle("on", loop.on);
    els.toggleLoop.setAttribute("aria-pressed", String(loop.on));
  }
  if (els.loopTime) {
    els.loopTime.hidden = !valid;
    if (valid) {
      els.loopTime.textContent = `${fmtTime(loop.a)} – ${fmtTime(loop.b)}${loop.on ? " · herhaalt" : ""}`;
    }
  }
}

/* Een snelheidsverandering schaalt de tijdlijn; A en B moeten mee, anders
   wijst de herhaling na het schuiven naar een ander moment. */
function scaleLoopPoints(factor) {
  if (!factor || !Number.isFinite(factor)) return;
  const loop = songPlayer.loop;
  if (loop.a !== null) loop.a = Math.max(0, Math.min(songPlayer.duration, loop.a * factor));
  if (loop.b !== null) loop.b = Math.max(0, Math.min(songPlayer.duration, loop.b * factor));
  if (loop.a !== null && loop.b !== null && loop.b <= loop.a) {
    loop.a = null;
    loop.b = null;
    loop.on = false;
  }
  updateLoopUi();
}

function pointerTime(event) {
  const bar = songPlayer.els.seek;
  if (!bar) return 0;
  const rect = bar.getBoundingClientRect();
  const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / Math.max(1, rect.width)));
  return ratio * songPlayer.duration;
}

function moveScrub(event) {
  if (!scrub) return;
  scrub.target = Math.max(0, Math.min(songPlayer.duration, pointerTime(event)));
  songPlayer.offset = scrub.target;
  updatePlayerUi();
}

function endScrub() {
  if (!scrub) return;
  window.removeEventListener("pointermove", moveScrub);
  window.removeEventListener("pointerup", endScrub);
  window.removeEventListener("pointercancel", endScrub);
  const { target, resume } = scrub;
  scrub = null;
  songPlayer.els.root?.classList.remove("scrubbing");
  if (resume) playFrom(target);
  else seekPlayer(target);
}

/* Slepen over de tijdlijn: tijdens het slepen stopt het geluid even en loopt
   de tijd mee; bij loslaten speelt hij daar verder (of blijft staan). */
function startScrub(event) {
  if (!songPlayer.data || !(songPlayer.duration > 0)) return;
  if (event.button !== undefined && event.button !== 0) return;
  if (scrub) return;
  event.preventDefault();
  const resume = songPlayer.playing;
  if (resume) pausePlayer();
  scrub = { resume, target: songPlayer.offset };
  songPlayer.els.root?.classList.add("scrubbing");
  window.addEventListener("pointermove", moveScrub);
  window.addEventListener("pointerup", endScrub);
  window.addEventListener("pointercancel", endScrub);
  moveScrub(event);
}

function onSeekKey(event) {
  const position = playerPosition();
  const step = event.shiftKey ? 10 : 5;
  let target = null;
  if (event.key === "ArrowRight") target = position + step;
  else if (event.key === "ArrowLeft") target = Math.max(0, position - step);
  else if (event.key === "Home") target = 0;
  else if (event.key === "End") target = Math.max(0, songPlayer.duration - 0.1);
  if (target === null) return;
  event.preventDefault();
  seekPlayer(target);
}

function songTime() {
  if (!songPlayer.playing || !songPlayer.ctx) return songPlayer.offset;
  return Math.max(0, songPlayer.ctx.currentTime - songPlayer.startedAt);
}

function setPlayerHint(text) {
  if (songPlayer.els.hint) songPlayer.els.hint.textContent = text;
}

function playerHintText() {
  const data = songPlayer.data;
  if (!data) return "";
  const parts = [...(data.warnings || [])];
  if (songPlayer.failed.size) {
    parts.push(`${songPlayer.failed.size} sample${songPlayer.failed.size === 1 ? "" : "s"} could not be loaded.`);
  }
  return parts.join(" ");
}

function buildAudioEq(ctx) {
  const input = ctx.createGain();
  const filters = [];
  let node = input;
  for (let index = 0; index < EQ_MAX_BANDS; index += 1) {
    const filter = ctx.createBiquadFilter();
    filter.type = "peaking";
    filter.frequency.value = 1000;
    filter.Q.value = 1.2;
    filter.gain.value = 0;
    node.connect(filter);
    filters.push(filter);
    node = filter;
  }
  const bass = ctx.createBiquadFilter();
  bass.type = "lowshelf";
  bass.frequency.value = 100;
  bass.gain.value = 0;
  node.connect(bass);
  const master = ctx.createGain();
  bass.connect(master);
  return { input, filters, bass, master };
}

function applyAudioEq(eq) {
  const chain = songPlayer.eq;
  const ctx = songPlayer.ctx;
  if (!chain || !ctx) return;
  const bands = eq ? eq.bands : EQ_DEFAULT_BANDS;
  const frequencies = eqFrequencies(bands);
  const now = ctx.currentTime;
  const q = Math.max(0.8, Math.min(1.5, 1.7 - bands * 0.04));
  chain.filters.forEach((filter, index) => {
    const active = index < bands;
    filter.frequency.setTargetAtTime(active ? frequencies[index] : 1000, now, 0.01);
    filter.gain.setTargetAtTime(active && eq ? (eq.gains[index] || 0) : 0, now, 0.01);
    filter.Q.setTargetAtTime(q, now, 0.01);
  });
  chain.bass.gain.setTargetAtTime(eq && eq.bass ? 6 : 0, now, 0.01);
  chain.master.gain.setTargetAtTime(
    (eq ? (10 ** ((eq.gainDb || 0) / 20)) : 1) * (songPlayer.flGain || 1),
    now,
    0.01,
  );
}

function ensureAudioContext() {
  if (!songPlayer.ctx) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    songPlayer.ctx = new Ctx();
    /* De EQ-keten staat tussen alle geluidsbronnen en de uitgang. Zonder
       relaxinstellingen staat hij vlak, zodat de rest van de app ongemoeid
       blijft. De analyser hangt achter de master, zodat het niveau klopt. */
    try {
      const chain = buildAudioEq(songPlayer.ctx);
      songPlayer.eq = chain;
      chain.master.connect(songPlayer.ctx.destination);
      try {
        const analyser = songPlayer.ctx.createAnalyser();
        analyser.fftSize = 512;
        analyser.smoothingTimeConstant = 0.5;
        const sink = songPlayer.ctx.createGain();
        sink.gain.value = 0;
        chain.master.connect(analyser);
        analyser.connect(sink);
        sink.connect(songPlayer.ctx.destination);
        songPlayer.analyser = analyser;
      } catch {
        songPlayer.analyser = null;
      }
      applyAudioEq(relax.eq);
    } catch {
      songPlayer.eq = null;
      songPlayer.analyser = null;
    }
    /* Laat de hint meteen meelopen als de browser het geluid pauzeert. */
    songPlayer.ctx.onstatechange = () => updateLoadingHint();
  }
  return songPlayer.ctx;
}

/* Een browser houdt Web Audio tegen tot de gebruiker iets doet. Maak de
   context daarom al bij de eerste klik aan en hervat hem meteen: anders
   blijft de eerste FLP-speler stil tot een tweede klik. */
document.addEventListener("pointerdown", () => {
  const ctx = ensureAudioContext();
  if (ctx && ctx.state === "suspended") ctx.resume().catch(() => { /* blijft geblokkeerd */ });
}, true);

/* De samples die nodig zijn om de eerste seconden vanaf offset te horen. */
function neededSampleUrls(offset) {
  /* Alleen het eerste stukje vooruit laden: hoe minder samples er nodig zijn
     voor de eerste klank, hoe sneller het afspelen begint. De rest komt
     binnen terwijl het nummer al loopt. */
  const until = offset + 1.5;
  const urls = [];
  const seen = new Set();
  let first = null;
  for (const event of songPlayer.events) {
    if (event.t < offset - 0.01) continue;
    if (!first) first = event;
    if (event.t > until) break;
    if (!seen.has(event.url)) {
      seen.add(event.url);
      urls.push(event.url);
    }
  }
  if (!urls.length && first) urls.push(first.url);
  return urls;
}

function samplesReady(offset) {
  return neededSampleUrls(offset).every((url) => songPlayer.buffers.has(url) || songPlayer.failed.has(url));
}

function startPendingIfReady() {
  const offset = songPlayer.pendingStart;
  if (offset === null || !samplesReady(offset)) return;
  songPlayer.pendingStart = null;
  playFrom(offset);
}

function updateLoadingHint() {
  const p = songPlayer;
  if (p.playing) {
    if (p.ctx && p.ctx.state !== "running") {
      setPlayerHint("The browser paused the sound. Click the play button to continue.");
    } else {
      setPlayerHint(playerHintText());
    }
    return;
  }
  if (!p.data) {
    setPlayerHint("");
    return;
  }
  if (p.pendingStart !== null) {
    const busy = p.pending.size;
    setPlayerHint(
      `Loading samples${busy ? ` (${busy} on the way)` : ""}… `
      + "Playback starts as soon as the beginning is ready."
    );
    return;
  }
  setPlayerHint(playerHintText());
}

function emptyPlayerMessage() {
  const data = songPlayer.data;
  if (data && data.channels.length && !data.stats.playable) {
    return "No channel has a sample the player can load. The player cannot make synths and VSTs sound.";
  }
  return "No playable notes or clips in this project.";
}

/* Samples worden pas gehaald als ze bijna aan de beurt zijn. Alles in één
   keer inladen verzadigt een netwerkshare: dan moet een volgend project, of
   de lijst, wachten op tientallen samplelezingen. */
const SAMPLE_WORKERS = 4;
const PREFETCH_SECONDS = 8;

function requestSample(url) {
  const p = songPlayer;
  if (!url || p.buffers.has(url) || p.failed.has(url) || p.pending.has(url)) return;
  p.pending.add(url);
  p.queue.push(url);
  pumpSamples();
}

function pumpSamples() {
  const p = songPlayer;
  const ctx = ensureAudioContext();
  if (!ctx) {
    setPlayerHint("This browser does not support audio playback.");
    return;
  }
  while (p.active < SAMPLE_WORKERS && p.queue.length) {
    const url = p.queue.shift();
    const projectId = p.projectId;
    p.active += 1;
    fetch(url)
      .then((response) => {
        if (!response.ok) throw new Error(String(response.status));
        return response.arrayBuffer();
      })
      .then((raw) => songPlayer.ctx.decodeAudioData(raw))
      .then((buffer) => {
        if (p.projectId !== projectId) return;
        p.buffers.set(url, buffer);
        p.pending.delete(url);
      })
      .catch(() => {
        if (p.projectId !== projectId) return;
        p.failed.add(url);
        p.pending.delete(url);
      })
      .finally(() => {
        if (p.projectId !== projectId) return;
        p.active = Math.max(0, p.active - 1);
        flushWaiting();
        startPendingIfReady();
        updateLoadingHint();
        pumpSamples();
      });
  }
  updateLoadingHint();
}

/* Alles wat de komende seconden gaat klinken, in volgorde van de tijdlijn. */
function prefetchSamples(offset) {
  if (!songPlayer.events.length) return;
  const until = offset + PREFETCH_SECONDS;
  for (const event of songPlayer.events) {
    if (event.t < offset - 0.01) continue;
    if (event.t > until) break;
    requestSample(event.url);
  }
}

function preparePlayerAudio(offset = songPlayer.offset) {
  if (!songPlayer.data) return;
  if (!songPlayer.events.length) {
    setPlayerHint(emptyPlayerMessage());
    return;
  }
  if (!ensureAudioContext()) {
    setPlayerHint("This browser does not support audio playback.");
    return;
  }
  songPlayer.loading = true;
  prefetchSamples(offset);
  updateLoadingHint();
}

/* Elk kanaal krijgt een eigen volumeknooppunt tussen zijn noten en de EQ.
   Zo verandert een fader meteen, ook voor noten die al klaarstaan. */
function channelGainFor(channelId) {
  const ctx = songPlayer.ctx;
  if (!ctx || channelId === undefined || channelId === null) return null;
  const key = String(channelId);
  let node = songPlayer.mixNodes.get(key);
  if (!node) {
    node = ctx.createGain();
    node.gain.value = volumeLinear(channelVolumeDb(key));
    if (songPlayer.eq) node.connect(songPlayer.eq.input);
    else node.connect(ctx.destination);
    songPlayer.mixNodes.set(key, node);
  }
  return node;
}

function applyChannelVolume(channelId) {
  const ctx = songPlayer.ctx;
  const node = songPlayer.mixNodes.get(String(channelId));
  if (!ctx || !node) return;
  node.gain.setTargetAtTime(volumeLinear(channelVolumeDb(channelId)), ctx.currentTime, 0.015);
}

function setChannelVolume(channelId, db) {
  const key = String(channelId);
  const value = normalizeVolumeDb(db);
  if (value === 0) songPlayer.volumes.delete(key);
  else songPlayer.volumes.set(key, value);
  applyChannelVolume(key);
  const output = songPlayer.root?.querySelector(`[data-vol-out="${key}"]`);
  if (output) output.textContent = fmtVolume(value);
  const list = songPlayer.els?.channels;
  if (list) list.classList.toggle("tweaked", !playerSettingsAreDefault());
  schedulePlayerSettingsSave();
  updatePlayerSaveState();
}

function setPlayerSpeed(value) {
  const next = normalizeSpeed(value);
  if (next === normalizeSpeed(songPlayer.speed)) return;
  const wasPlaying = songPlayer.playing;
  const oldDuration = songPlayer.duration;
  const position = wasPlaying ? songTime() : songPlayer.offset;
  const ratio = songPlayer.duration > 0 ? position / songPlayer.duration : 0;
  songPlayer.speed = next;
  rebuildTimeline();
  const target = Math.max(0, Math.min(songPlayer.duration, ratio * songPlayer.duration));
  songPlayer.offset = target;
  scaleLoopPoints(oldDuration > 0 ? songPlayer.duration / oldDuration : 1);
  updateSpeedUi();
  schedulePlayerSettingsSave();
  updatePlayerSaveState();
  if (wasPlaying) {
    playFrom(target);
  } else {
    prefetchSamples(target);
    updatePlayerUi();
  }
}

function resetPlayerSpeed() {
  if (normalizeSpeed(songPlayer.speed) === 1) {
    toast("The speed is already 1×.");
    return;
  }
  songPlayer.speed = 1;
  const wasPlaying = songPlayer.playing;
  const oldDuration = songPlayer.duration;
  const position = wasPlaying ? songTime() : songPlayer.offset;
  const ratio = songPlayer.duration > 0 ? position / songPlayer.duration : 0;
  rebuildTimeline();
  const target = Math.max(0, Math.min(songPlayer.duration, ratio * songPlayer.duration));
  songPlayer.offset = target;
  scaleLoopPoints(oldDuration > 0 ? songPlayer.duration / oldDuration : 1);
  updateSpeedUi();
  schedulePlayerSettingsSave();
  updatePlayerSaveState();
  if (wasPlaying) playFrom(target);
  else {
    prefetchSamples(target);
    updatePlayerUi();
  }
  toast("Speed back to 1×.");
}

function updateSpeedUi() {
  const speed = normalizeSpeed(songPlayer.speed);
  const input = songPlayer.els?.speed;
  if (input) input.value = String(speed);
  const output = songPlayer.els?.speedOut;
  if (output) output.textContent = fmtSpeed(speed);
  const row = songPlayer.els?.speedBox;
  if (row) row.classList.toggle("tweaked", speed !== 1);
  const dur = songPlayer.els?.dur;
  if (dur) dur.textContent = fmtTime(songPlayer.duration);
  const tempo = songPlayer.els?.tempo;
  if (tempo && songPlayer.data) {
    const base = Number(songPlayer.data.bpm) || 0;
    tempo.textContent = `${fmtBpm(Math.round(base * speed * 10) / 10)} BPM`;
    tempo.title = speed === 1
      ? "Tempo of the project"
      : `Projecttempo ${fmtBpm(base)} × ${fmtSpeed(speed)}`;
  }
}

function updatePlayerSaveState() {
  const note = songPlayer.els?.saveState;
  if (!note) return;
  const stored = songPlayer.projectId !== null && playerSettingsFor(songPlayer.projectId);
  note.textContent = stored
    ? "Speed, mix and the chosen insert stay with this project."
    : "Speed, mix and insert choice are saved per project as soon as you change something.";
}

function stopNodes() {
  for (const node of songPlayer.nodes) {
    try { node.source.stop(); } catch { /* al gestopt */ }
    try { node.source.disconnect(); } catch { /* losgekoppeld */ }
    try { node.gain.disconnect(); } catch { /* losgekoppeld */ }
    try { node.tail.disconnect(); } catch { /* losgekoppeld */ }
  }
  songPlayer.nodes.clear();
}

function schedulePlayerEvent(event) {
  const buffer = songPlayer.buffers.get(event.url);
  const ctx = songPlayer.ctx;
  if (!buffer || !ctx) {
    // Nog niet gedecodeerd: onthoud de noot en speel hem alsnog zodra het
    // sample binnen is, in plaats van hem stil over te slaan.
    if (ctx && songPlayer.playing && !songPlayer.failed.has(event.url)) {
      songPlayer.waiting.push(event);
    }
    return;
  }
  const when = songPlayer.startedAt + event.t;
  if (when < ctx.currentTime - 0.2) return;
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  const rate = Math.max(0.06, Math.min(16, event.rate));
  source.playbackRate.value = rate;
  const gain = ctx.createGain();
  const level = Math.max(0, Math.min(1.6, event.gain));
  /* Uitgeknipte audio-clips beginnen ergens midden in de opname (FL's trim). */
  const offset = Math.max(0, Math.min(Number(event.offset) || 0,
    Math.max(0, buffer.duration - 0.01)));
  const bufferDuration = Math.max(0, (buffer.duration - offset) / rate);
  const hold = event.dur > 0 ? Math.min(event.dur, bufferDuration) : bufferDuration;
  if (hold <= 0.01) return;
  const start = Math.max(when, ctx.currentTime);
  const attack = Math.min(0.004, hold / 4);
  gain.gain.setValueAtTime(0, start);
  gain.gain.linearRampToValueAtTime(level, start + attack);
  gain.gain.setValueAtTime(level, start + Math.max(attack, hold - 0.015));
  gain.gain.linearRampToValueAtTime(0, start + hold);
  source.connect(gain);
  let tail = gain;
  if (ctx.createStereoPanner) {
    const panner = ctx.createStereoPanner();
    panner.pan.value = Math.max(-1, Math.min(1, event.pan));
    gain.connect(panner);
    tail = panner;
  }
  if (songPlayer.eq) {
    tail.connect(channelGainFor(event.channel) || songPlayer.eq.input);
  } else {
    tail.connect(ctx.destination);
    if (songPlayer.analyser) {
      try { tail.connect(songPlayer.analyser); } catch { /* analyser weg */ }
    }
  }
  const entry = { source, gain, tail };
  songPlayer.nodes.add(entry);
  source.onended = () => {
    songPlayer.nodes.delete(entry);
    try { source.disconnect(); } catch { /* losgekoppeld */ }
    try { gain.disconnect(); } catch { /* losgekoppeld */ }
    try { tail.disconnect(); } catch { /* losgekoppeld */ }
  };
  source.start(start, offset);
  source.stop(start + hold + 0.02);
}

function flushWaiting() {
  if (!songPlayer.waiting.length) return;
  if (!songPlayer.playing || !songPlayer.ctx) {
    songPlayer.waiting = [];
    return;
  }
  const keep = [];
  for (const event of songPlayer.waiting) {
    if (songPlayer.failed.has(event.url)) continue;
    if (!songPlayer.buffers.has(event.url)) {
      keep.push(event);
      continue;
    }
    schedulePlayerEvent(event);
  }
  songPlayer.waiting = keep;
}

/* Bij een sprong of hervatten midden in een lang audioclip-fragment begint dat
   fragment opnieuw op de juiste plek, in plaats van stil te blijven tot het
   volgende fragment. */
function scheduleSpanningClips(offset) {
  if (offset <= 0.05) return;
  const lead = [];
  for (const event of songPlayer.events) {
    if (event.t >= offset) break;
    if (!Object.hasOwn(event, "offset")) continue;
    const length = event.dur || 0;
    if (event.t + length <= offset + 0.05) continue;
    const elapsed = offset - event.t;
    /* Bij een andere snelheid schuift de audioclip sneller of trager door
       zijn buffer dan de tijdlijn zelf. */
    const rate = Math.max(0.06, Math.min(16, event.rate || 1));
    lead.push({
      ...event,
      t: offset,
      dur: Math.max(0.05, length - elapsed),
      offset: event.offset + elapsed * rate,
    });
  }
  for (const event of lead) schedulePlayerEvent(event);
}

function scheduleTick() {
  if (!songPlayer.playing) return;
  const now = songTime();
  const loop = songPlayer.loop;
  const looping = loop.on && loop.a !== null && loop.b !== null && loop.b > loop.a;
  if (looping && now >= loop.b) {
    playFrom(loop.a);
    return;
  }
  /* Bij herhalen niets voorbij B inplannen, anders klinkt het stuk na B nog
     even door voordat de sprong terug komt. */
  const horizon = looping ? Math.min(now + 0.7, loop.b) : now + 0.7;
  while (songPlayer.index < songPlayer.events.length && songPlayer.events[songPlayer.index].t <= horizon) {
    schedulePlayerEvent(songPlayer.events[songPlayer.index]);
    songPlayer.index += 1;
  }
  prefetchSamples(now);
  if (now >= songPlayer.duration) {
    stopTransport();
    if (relax.active && relax.project && songPlayer.root === els.relaxPlayer
        && songPlayer.projectId === relax.project.id) {
      relaxTrackEnded();
    }
  }
}

function startPlayhead() {
  cancelAnimationFrame(songPlayer.raf);
  const loop = () => {
    updatePlayerUi();
    songPlayer.raf = requestAnimationFrame(loop);
  };
  songPlayer.raf = requestAnimationFrame(loop);
}

async function playFrom(offset) {
  if (!songPlayer.events.length) {
    setPlayerHint(emptyPlayerMessage());
    return;
  }
  if (relax.active && !els.relaxAudio.paused) els.relaxAudio.pause();
  const ctx = ensureAudioContext();
  if (!ctx) {
    setPlayerHint("This browser does not support audio playback.");
    return;
  }
  const token = ++songPlayer.token;
  if (ctx.state !== "running") {
    try {
      await Promise.race([
        ctx.resume(),
        new Promise((resolve) => setTimeout(resolve, 1200)),
      ]);
    } catch {
      /* hieronder volgt de melding */
    }
  }
  if (token !== songPlayer.token || !songPlayer.data) return;
  if (ctx.state !== "running") {
    setPlayerHint("Your browser is blocking the sound. Click ▶ again or allow audio for this site.");
    return;
  }
  const duration = songPlayer.duration;
  offset = Math.max(0, Math.min(offset, Math.max(0, duration - 0.05)));
  songPlayer.offset = offset;
  prefetchSamples(offset);
  if (!samplesReady(offset)) {
    /* Nog niets van het begin gedecodeerd: niet stil vooruitlopen, maar
       wachten tot de eerste samples er zijn en dan pas starten. */
    songPlayer.pendingStart = offset;
    updateLoadingHint();
    updatePlayerUi();
    return;
  }
  songPlayer.pendingStart = null;
  stopNodes();
  clearInterval(songPlayer.timer);
  songPlayer.waiting = [];
  songPlayer.startedAt = ctx.currentTime + 0.08 - songPlayer.offset;
  songPlayer.index = 0;
  while (songPlayer.index < songPlayer.events.length
         && songPlayer.events[songPlayer.index].t < songPlayer.offset) {
    songPlayer.index += 1;
  }
  songPlayer.playing = true;
  scheduleSpanningClips(songPlayer.offset);
  scheduleTick();
  songPlayer.timer = setInterval(scheduleTick, 120);
  startPlayhead();
  updatePlayerUi();
  updateLoadingHint();
}

function pausePlayer() {
  if (!songPlayer.playing) return;
  songPlayer.token += 1;
  songPlayer.offset = Math.min(songPlayer.duration, songTime());
  songPlayer.playing = false;
  clearInterval(songPlayer.timer);
  cancelAnimationFrame(songPlayer.raf);
  stopNodes();
  songPlayer.waiting = [];
  songPlayer.pendingStart = null;
  updatePlayerUi();
}

function stopTransport() {
  songPlayer.token += 1;
  songPlayer.playing = false;
  clearInterval(songPlayer.timer);
  cancelAnimationFrame(songPlayer.raf);
  stopNodes();
  songPlayer.waiting = [];
  songPlayer.pendingStart = null;
  songPlayer.offset = 0;
  songPlayer.index = 0;
  updatePlayerUi();
}

function togglePlayer() {
  if (songPlayer.playing) {
    const ctx = songPlayer.ctx;
    if (ctx && ctx.state !== "running") {
      /* De browser heeft het geluid gepauzeerd; hervat in plaats van te
         stoppen, zodat dezelfde klik het weer laat klinken. */
      ctx.resume().then(() => {
        if (songPlayer.playing) playFrom(songTime());
      }).catch(() => { /* de hint hieronder zegt wat er aan de hand is */ });
      return;
    }
    pausePlayer();
  } else {
    /* In de beoordelingsmodus worden samples pas bij de eerste ▶ geladen. */
    if (songPlayer.lazy) {
      songPlayer.lazy = false;
      preparePlayerAudio();
    }
    let start = songPlayer.offset >= songPlayer.duration - 0.1 ? 0 : songPlayer.offset;
    const loop = songPlayer.loop;
    if (loop.on && loop.a !== null && loop.b !== null && (start < loop.a || start >= loop.b)) {
      start = loop.a;
    }
    playFrom(start);
  }
}

function seekPlayer(seconds) {
  const target = Math.max(0, Math.min(Number(seconds) || 0, songPlayer.duration));
  songPlayer.pendingStart = null;
  if (songPlayer.playing) {
    playFrom(target);
  } else {
    songPlayer.offset = target;
    prefetchSamples(target);
    updatePlayerUi();
  }
}

function stopProjectPlayer() {
  /* Een nog niet weggeschreven snelheid of mix hoort bij het project dat
     nu weggaat, niet bij het volgende. */
  if (playerSettingsTimer) savePlayerSettingsNow();
  stopTransport();
  songPlayer.root = null;
  songPlayer.projectId = null;
  songPlayer.data = null;
  songPlayer.events = [];
  songPlayer.duration = 0;
  songPlayer.buffers = new Map();
  songPlayer.failed = new Set();
  songPlayer.waiting = [];
  songPlayer.pendingStart = null;
  songPlayer.loading = false;
  songPlayer.lazy = false;
  songPlayer.queue = [];
  songPlayer.pending = new Set();
  songPlayer.active = 0;
  stopMixNodes();
  songPlayer.volumes = new Map();
  songPlayer.speed = 1;
  songPlayer.flGain = 1;
  songPlayer.insertMix = null;
  songPlayer.loop = { a: null, b: null, on: false };
  if (scrub) {
    scrub = null;
    window.removeEventListener("pointermove", moveScrub);
    window.removeEventListener("pointerup", endScrub);
    window.removeEventListener("pointercancel", endScrub);
  }
  songPlayer.els = {};
}

function stopMixNodes() {
  for (const node of songPlayer.mixNodes.values()) {
    try { node.disconnect(); } catch { /* al losgekoppeld */ }
  }
  songPlayer.mixNodes = new Map();
}

async function loadProjectPlayer(projectId, root = document.getElementById("ppRoot"), keep = null, options = {}) {
  stopProjectPlayer();
  songPlayer.projectId = projectId;
  songPlayer.root = root;
  songPlayer.lazy = Boolean(options.lazy);
  const stillWanted = () =>
    songPlayer.projectId === projectId && (keep ? keep() : state.drawerId === projectId);
  if (root) root.innerHTML = '<p class="drawer-empty">Loading the player…</p>';
  try {
    const data = await api(`/api/projects/${projectId}/player`);
    if (!stillWanted()) return;
    songPlayer.data = data;
    songPlayer.flGain = Number.isFinite(data.master_gain) ? data.master_gain : 1;
    if (songPlayer.eq) applyAudioEq(relax.eq);
    songPlayer.mode = data.mode;
    songPlayer.pattern = data.patterns.length ? data.patterns[0].id : null;
    loadPlayerSettingsFor(projectId);
    rebuildTimeline();
    renderPlayerShell(data);
    if (!songPlayer.lazy) await preparePlayerAudio();
  } catch (error) {
    if (songPlayer.projectId === projectId && root && stillWanted()) {
      // Een netwerkfout betekent iets anders dan een fout in dit project: de
      // app antwoordt niet (meer). Zeg dat, en geef een knop in plaats van een
      // dood spoor — opnieuw proberen kost één klik.
      const message = error.network
        ? "The app is not answering. If it has been open since an update, restart it and try again."
        : error.message;
      root.innerHTML = `<p class="drawer-empty">${esc(message)}</p>`
        + `<button type="button" class="btn btn-ghost btn-mini" data-pp-retry>Try again</button>`;
      const retry = root.querySelector("[data-pp-retry]");
      if (retry) retry.addEventListener("click", () => loadProjectPlayer(projectId, root, keep, options));
    }
  }
}

/* -------------------------------------------------------------- zoektaal */

// Wat de zoektaal zelf heeft ingesteld. Zo kan een gewone zoekopdracht de
// categorie die je in de zijbalk aanklikte met rust laten.
const tokenFilters = { category: "", plugin: "", bpmMin: "", bpmMax: "", label: "", missing: false };

const SEARCH_KEYS = [
  { key: "bpm", hint: "bpm:>120 · bpm:120-140 · bpm:128" },
  { key: "cat", hint: "cat:Techno" },
  { key: "plugin", hint: "plugin:Serum" },
  { key: "label", hint: "label:Keep" },
  { key: "missing", hint: "missing:yes · missing:no" },
];

function searchTokens(text) {
  const tokens = [];
  let current = "";
  let quoted = false;
  for (const char of String(text || "")) {
    if (char === '"') {
      quoted = !quoted;
      current += char;
      continue;
    }
    if (!quoted && /\s/.test(char)) {
      if (current) tokens.push(current);
      current = "";
      continue;
    }
    current += char;
  }
  if (current) tokens.push(current);
  return tokens;
}

function unquoteValue(value) {
  const text = String(value || "").trim();
  if (text.length > 1 && text.startsWith('"') && text.endsWith('"')) {
    return text.slice(1, -1).trim();
  }
  return text;
}

function quoteIfNeeded(value) {
  const text = String(value || "");
  return /\s/.test(text) ? `"${text}"` : text;
}

function parseBpmValue(value) {
  const text = String(value || "").replace(/\s+/g, "");
  const single = text.match(/^(>=|<=|>|<)?(\d{1,3}(?:[.,]\d+)?)$/);
  if (single) {
    const number = Math.round(Number(single[2].replace(",", ".")));
    if (single[1] === ">") return { min: String(number + 1), max: "" };
    if (single[1] === ">=") return { min: String(number), max: "" };
    if (single[1] === "<") return { min: "", max: String(Math.max(0, number - 1)) };
    if (single[1] === "<=") return { min: "", max: String(number) };
    return { min: String(number), max: String(number) };
  }
  const range = text.match(/^(\d{1,3})[-–.]{1,2}(\d{1,3})$/);
  if (range) {
    const first = Number(range[1]);
    const second = Number(range[2]);
    return { min: String(Math.min(first, second)), max: String(Math.max(first, second)) };
  }
  return null;
}

function labelIdByTitle(value) {
  const wanted = String(value || "").trim().toLowerCase();
  if (!wanted) return "";
  const found = state.labels.find((label) => label.name.toLowerCase() === wanted);
  if (found) return String(found.id);
  const partial = state.labels.find((label) => label.name.toLowerCase().startsWith(wanted));
  return partial ? String(partial.id) : "";
}

function parseSearchText(text) {
  const parsed = {
    words: [], category: "", plugin: "", bpmMin: "", bpmMax: "", labelId: "", missing: false,
  };
  for (const token of searchTokens(text)) {
    const index = token.indexOf(":");
    if (index <= 0) {
      const word = unquoteValue(token);
      if (word) parsed.words.push(word);
      continue;
    }
    const key = token.slice(0, index).toLowerCase();
    const value = unquoteValue(token.slice(index + 1));
    if (!value) {
      // “bpm:” halverwege typen is nog geen filter en ook geen zoekwoord.
      if (SEARCH_KEYS.some((item) => item.key === key || (key === "category" && item.key === "cat"))) {
        continue;
      }
      parsed.words.push(token);
      continue;
    }
    if (key === "bpm") {
      const range = parseBpmValue(value);
      if (range) {
        parsed.bpmMin = range.min;
        parsed.bpmMax = range.max;
        continue;
      }
    } else if (key === "cat" || key === "category") {
      parsed.category = value;
      continue;
    } else if (key === "plugin") {
      parsed.plugin = value;
      continue;
    } else if (key === "label") {
      parsed.labelId = labelIdByTitle(value);
      if (parsed.labelId) continue;
    } else if (key === "missing") {
      const flag = value.toLowerCase();
      if (["yes", "y", "1", "true"].includes(flag)) {
        parsed.missing = true;
        continue;
      }
      if (["no", "n", "0", "false"].includes(flag)) {
        parsed.missing = false;
        continue;
      }
    }
    parsed.words.push(token);
  }
  return { ...parsed, q: parsed.words.join(" ").trim() };
}

function applySearchText() {
  const parsed = parseSearchText(els.search.value);
  const previousLabel = tokenFilters.label;
  state.q = parsed.q;
  for (const key of ["category", "plugin", "bpmMin", "bpmMax", "label", "missing"]) {
    const next = key === "label" ? parsed.labelId : parsed[key];
    const before = tokenFilters[key];
    tokenFilters[key] = next;
    if (next === before) continue;
    if (key === "label") state.labelFilter = next;
    else if (key === "missing") state.missingOnly = next;
    else state[key] = next;
  }
  els.bpmMin.value = state.bpmMin;
  els.bpmMax.value = state.bpmMax;
  els.clearSearch.hidden = !els.search.value;
  if (previousLabel !== tokenFilters.label) renderLabelbar();
}

function dropSearchTokens(kinds) {
  const kept = searchTokens(els.search.value).filter((token) => {
    const index = token.indexOf(":");
    if (index <= 0) return !kinds.includes("q");
    const key = token.slice(0, index).toLowerCase();
    return !kinds.includes(key === "category" ? "cat" : key);
  });
  els.search.value = kept.join(" ");
  applySearchText();
}

/* --------------------------------------------------- zoektaal: suggesties */

const suggest = { items: [], index: -1, tokenStart: 0 };

function currentSearchToken(text) {
  let start = 0;
  let quoted = false;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (char === '"') quoted = !quoted;
    else if (!quoted && /\s/.test(char)) start = index + 1;
  }
  return { token: text.slice(start), start };
}

function searchSuggestions(text) {
  const { token, start } = currentSearchToken(text);
  if (!token) return [];
  const index = token.indexOf(":");
  if (index < 0) {
    const prefix = token.toLowerCase();
    return SEARCH_KEYS.filter((item) => item.key.startsWith(prefix))
      .map((item) => ({ label: `${item.key}:`, hint: item.hint, insert: `${item.key}:` }))
      .map((item) => ({ ...item, start }));
  }
  const key = token.slice(0, index).toLowerCase();
  const value = token.slice(index + 1).replace(/"/g, "").toLowerCase();
  const finish = (items) => items.map((item) => ({ ...item, start }));
  if (key === "missing") {
    return finish([
      { label: "missing:yes", hint: "Projects with samples that are not found", insert: "missing:yes" },
      { label: "missing:no", hint: "Projects whose samples are all found", insert: "missing:no" },
    ].filter((item) => item.insert.split(":")[1].startsWith(value)));
  }
  if (key === "bpm") return [];
  const source = key === "cat" || key === "category"
    ? (state.facets.categories || []).map((entry) => entry.name)
    : key === "plugin"
      ? (state.facets.plugins || []).map((entry) => entry.name)
      : key === "label"
        ? state.labels.map((label) => label.name)
        : [];
  return finish(source
    .filter((name) => name.toLowerCase().includes(value))
    .slice(0, 8)
    .map((name) => ({
      label: `${key}:${name}`,
      hint: `${key === "cat" ? "Category" : key === "plugin" ? "Plugin" : "Label"}: ${name}`,
      insert: `${key}:${quoteIfNeeded(name)}`,
    })));
}

function renderSearchSuggestions() {
  const text = els.search.value;
  suggest.items = els.search.value.trim() ? searchSuggestions(text) : [];
  if (!suggest.items.length) {
    closeSearchSuggestions();
    return;
  }
  setSuggestIndex(suggest.items.length === 1 ? 0 : -1);
  els.searchSuggest.hidden = false;
  els.search.setAttribute("aria-expanded", "true");
}

function setSuggestIndex(index) {
  suggest.index = index;
  els.searchSuggest.innerHTML = suggest.items.map((item, position) => `
    <button type="button" role="option" aria-selected="${position === index}" class="suggest-row${position === index ? " active" : ""}" data-suggest="${position}">
      <span class="suggest-label">${esc(item.label)}</span>
      <span class="suggest-hint">${esc(item.hint)}</span>
    </button>`).join("");
}

function closeSearchSuggestions() {
  els.searchSuggest.hidden = true;
  els.searchSuggest.innerHTML = "";
  els.search.setAttribute("aria-expanded", "false");
  suggest.items = [];
  suggest.index = -1;
}

function pickSearchSuggestion(position) {
  const item = suggest.items[position];
  if (!item) return;
  const text = els.search.value;
  const head = text.slice(0, item.start);
  els.search.value = `${head}${item.insert} `;
  closeSearchSuggestions();
  applySearchText();
  resetPageAndLoad();
  els.search.focus();
}

/* --------------------------------------------------------------- events */

els.search.addEventListener("input", debounce(() => {
  applySearchText();
  resetPageAndLoad();
}, 250));

els.search.addEventListener("input", renderSearchSuggestions);

els.search.addEventListener("keydown", (event) => {
  if (els.searchSuggest.hidden) return;
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    const step = event.key === "ArrowDown" ? 1 : -1;
    const total = suggest.items.length;
    setSuggestIndex((suggest.index + step + total) % total);
  } else if (event.key === "Enter" && suggest.index >= 0) {
    event.preventDefault();
    pickSearchSuggestion(suggest.index);
  } else if (event.key === "Tab" && suggest.index >= 0) {
    event.preventDefault();
    pickSearchSuggestion(suggest.index);
  } else if (event.key === "Escape") {
    closeSearchSuggestions();
  }
});

els.searchSuggest.addEventListener("mousedown", (event) => {
  const row = event.target.closest("[data-suggest]");
  // mousedown, zodat het veld zijn focus niet verliest vóór de klik.
  if (!row) return;
  event.preventDefault();
  pickSearchSuggestion(Number(row.dataset.suggest));
});

document.addEventListener("mousedown", (event) => {
  if (!els.searchSuggest.hidden && !event.target.closest(".search-wrap")) {
    closeSearchSuggestions();
  }
});

els.samplesBtn.addEventListener("click", openSamples);
els.samplesOpenBtn.addEventListener("click", openSamples);
els.samplesClose.addEventListener("click", () => els.samplesDialog.close());
els.samplesDone.addEventListener("click", () => els.samplesDialog.close());
els.samplesSearch.addEventListener("input", debounce(loadMissingSamples, 200));
els.samplesList.addEventListener("click", (event) => {
  const button = event.target.closest("[data-link-sample]");
  if (!button) return;
  samplePendingChoice(button.dataset.linkSample, button.dataset.linkFile);
});
els.samplesLinkAll.addEventListener("click", () => samplePendingChoice("", ""));
els.backupNowBtn.addEventListener("click", backupNow);
els.accessRecheck.addEventListener("click", loadAccess);
els.accessList.addEventListener("click", (event) => {
  const ask = event.target.closest("[data-access-ask]");
  if (ask) {
    pickNativeFolder(ask.dataset.accessAsk, ask).then(loadAccess);
    return;
  }
  const open = event.target.closest("[data-access-open]");
  if (open) openAccessSystem(open.dataset.accessOpen);
  if (event.target.closest("[data-access-ask-macos]")) askAccessFromMac();
});
// Terwijl je een pad typt hoort de stand mee te lopen, met een korte pauze zodat
// er niet bij elke toets een map wordt geopend.
for (const field of [els.rootsInput, els.sampleRootsInput, els.exportDirInput]) {
  field.addEventListener("input", () => {
    if (els.settingsDialog.open) scheduleAccessCheck();
  });
}

els.clearSearch.addEventListener("click", () => {
  els.search.value = "";
  els.clearSearch.hidden = true;
  applySearchText();
  closeSearchSuggestions();
  els.search.focus();
  resetPageAndLoad();
});

els.sort.addEventListener("change", () => {
  state.sort = els.sort.value;
  state.sortDir = "";
  dropGroupingForSort();
  renderTableHead();
  resetPageAndLoad();
});

els.autosaveBtn.addEventListener("click", () => {
  state.hideAutosaves = !state.hideAutosaves;
  try {
    localStorage.setItem(AUTOSAVE_KEY, state.hideAutosaves ? "1" : "0");
  } catch {
    /* keuze geldt dan alleen deze sessie */
  }
  renderAutosaveBtn();
  resetPageAndLoad();
  loadFacets();
  loadLabels();
});

document.querySelectorAll(".side-item[data-view], .tab-item[data-view]").forEach((button) => {
  button.addEventListener("click", () => {
    const view = button.dataset.view;
    if (view === "duplicates") {
      if (state.view === "duplicates") leaveDuplicates();
      else enterDuplicates();
      return;
    }
    if (view === "relax") {
      if (state.view === "relax") leaveRelax();
      else enterRelax();
      return;
    }
    if (state.view === "relax") stopRelax();
    state.collection = "";
    state.list = "";
    state.view = state.view === view ? "all" : view;
    if (view === "folders") state.folderPage = 0;
    if (view === "albums") state.albumPage = 0;
    if (view === "audio") state.audioPage = 0;
    resetPageAndLoad();
    updateCounts();
  });
});

els.homeBtn.addEventListener("click", () => {
  if (state.view === "duplicates") {
    leaveDuplicates();
    return;
  }
  if (state.view === "relax") {
    leaveRelax();
    return;
  }
  state.collection = "";
  state.list = "";
  state.view = "all";
  resetPageAndLoad();
  updateCounts();
});

els.relaxStart.addEventListener("click", startRelax);
els.relaxOpen.addEventListener("click", openRelaxProject);
els.relaxFav.addEventListener("click", toggleRelaxFavorite);
els.relaxList.addEventListener("change", async () => {
  const value = els.relaxList.value;
  els.relaxList.value = "";
  if (!value || !relax.project) return;
  if (value === "__new__") {
    openListDialog(relax.project.id);
    return;
  }
  try {
    await addToList(value, relax.project.id);
  } catch (error) {
    toast(error.message, "error");
  }
});
els.relaxNext.addEventListener("click", () => nextRelaxProject());
els.relaxStop.addEventListener("click", () => {
  stopRelax("Stopped. Press Start the randomizer to begin again.");
});
els.relaxBack.addEventListener("click", leaveRelax);
for (const box of [els.relaxAutoIdle, els.relaxAutoLive]) {
  box.addEventListener("change", () => {
    relax.auto = box.checked;
    saveRelaxAuto();
    syncRelaxAuto();
  });
}
els.relaxEqBands.addEventListener("input", (event) => {
  const input = event.target.closest("[data-eq-band]");
  if (!input) return;
  setRelaxEqBand(Number(input.dataset.eqBand), Number(input.value));
});
els.relaxEqBands.addEventListener("change", flushRelaxEqSave);
els.relaxEqCount.addEventListener("change", () => {
  changeRelaxEqBands(Number(els.relaxEqCount.value));
  flushRelaxEqSave();
});
els.relaxEqGain.addEventListener("input", () => {
  setRelaxEqGain(Number(els.relaxEqGain.value));
});
els.relaxEqGain.addEventListener("change", flushRelaxEqSave);
els.relaxBass.addEventListener("click", toggleRelaxBass);
els.relaxEqReset.addEventListener("click", resetRelaxEq);
els.relaxAudio.addEventListener("play", () => {
  ensureRelaxMediaSource();
  const ctx = ensureAudioContext();
  if (ctx && ctx.state !== "running") ctx.resume().catch(() => { /* blijft geblokkeerd */ });
  if (relax.active && songPlayer.playing) pausePlayer();
});

els.collections.addEventListener("click", (event) => {
  const button = event.target.closest("[data-collection]");
  if (!button) return;
  const id = button.dataset.collection;
  state.collection = state.collection === id ? "" : id;
  if (state.collection) {
    // Een collectie is een opgeslagen selectie: hij vervangt de losse filters,
    // zodat het getal naast de knop en de lijst hetzelfde betekenen.
    state.q = ""; state.category = ""; state.plugin = ""; state.labelFilter = "";
    state.bpmMin = ""; state.bpmMax = ""; state.view = "all";
    els.search.value = ""; els.clearSearch.hidden = true;
    els.bpmMin.value = ""; els.bpmMax.value = "";
    renderLabelbar();
  }
  renderFacets();
  applyViewVisibility();
  renderResultMeta();
  updateCounts();
  resetPageAndLoad();
});

els.lists.addEventListener("click", (event) => {
  const remove = event.target.closest("[data-delete-list]");
  if (remove) {
    armListDelete(remove);
    return;
  }
  const button = event.target.closest("[data-list]");
  if (!button) return;
  const id = button.dataset.list;
  state.list = String(state.list) === id ? "" : id;
  if (state.list) {
    // Een lijst is een zelf samengestelde selectie; hij vervangt de losse
    // filters net als een collectie, zodat de teller en de lijst kloppen.
    state.q = ""; state.category = ""; state.plugin = ""; state.labelFilter = "";
    state.bpmMin = ""; state.bpmMax = ""; state.view = "all"; state.collection = "";
    state.missingOnly = false;
    els.search.value = ""; els.clearSearch.hidden = true;
    els.bpmMin.value = ""; els.bpmMax.value = "";
    applySearchText();
    renderLabelbar();
  }
  renderFacets();
  applyViewVisibility();
  renderResultMeta();
  updateCounts();
  resetPageAndLoad();
});

els.newListBtn.addEventListener("click", () => openListDialog());
els.listForm.addEventListener("submit", submitListForm);
els.listDialog.addEventListener("close", () => { listDraft.projectId = null; });

els.categories.addEventListener("click", (event) => {
  const button = event.target.closest("[data-facet='category']");
  if (!button) return;
  const value = button.dataset.value;
  state.category = state.category === value ? "" : value;
  state.page = 0;
  if (state.view === "folders") state.view = "all";
  applyViewVisibility();
  renderFacets();
  renderResultMeta();
  loadProjects();
});

els.plugins.addEventListener("click", (event) => {
  const button = event.target.closest("[data-facet='plugin']");
  if (!button) return;
  const value = button.dataset.value;
  state.plugin = state.plugin === value ? "" : value;
  state.page = 0;
  if (state.view === "folders") state.view = "all";
  applyViewVisibility();
  renderFacets();
  renderResultMeta();
  loadProjects();
});

const bpmChanged = debounce(() => {
  state.bpmMin = els.bpmMin.value.trim();
  state.bpmMax = els.bpmMax.value.trim();
  if (state.view === "folders") state.view = "all";
  applyViewVisibility();
  resetPageAndLoad();
}, 400);
els.bpmMin.addEventListener("input", bpmChanged);
els.bpmMax.addEventListener("input", bpmChanged);

els.activeFilters.addEventListener("click", (event) => {
  if (event.target.closest("[data-action='show-duplicates']")) {
    enterDuplicates();
    return;
  }
  const button = event.target.closest("[data-clear]");
  if (!button) return;
  const kind = button.dataset.clear;
  if (kind === "all") {
    state.q = ""; state.category = ""; state.plugin = ""; state.view = "all";
    state.collection = ""; state.list = ""; state.missingOnly = false; state.labelFilter = "";
    state.bpmMin = ""; state.bpmMax = ""; els.bpmMin.value = ""; els.bpmMax.value = "";
    els.search.value = ""; els.clearSearch.hidden = true;
    applySearchText();
    renderLabelbar();
  } else if (kind === "missing") {
    state.missingOnly = false;
    tokenFilters.missing = false;
    dropSearchTokens(["missing"]);
  } else if (kind === "list") {
    state.list = "";
  } else if (kind === "collection") {
    state.collection = "";
    renderCollections();
  } else if (kind === "q") {
    state.q = ""; els.search.value = ""; els.clearSearch.hidden = true;
    applySearchText();
  } else if (kind === "view") {
    state.view = "all";
  } else if (kind === "category") {
    state.category = "";
    dropSearchTokens(["cat"]);
  } else if (kind === "plugin") {
    state.plugin = "";
    dropSearchTokens(["plugin"]);
  } else if (kind === "label") {
    state.labelFilter = "";
    dropSearchTokens(["label"]);
    renderLabelbar();
  } else if (kind === "bpm") {
    state.bpmMin = ""; state.bpmMax = ""; els.bpmMin.value = ""; els.bpmMax.value = "";
    dropSearchTokens(["bpm"]);
  }
  state.page = 0;
  renderFacets();
  updateCounts();
  loadProjects();
});

els.rows.addEventListener("click", (event) => {
  const actionButton = event.target.closest("[data-action]");
  const row = event.target.closest("tr[data-id]");
  if (!row) return;
  const id = Number(row.dataset.id);
  const item = state.items.find((entry) => entry.id === id);
  const selectBox = event.target.closest("[data-select]");
  if (selectBox) {
    const index = state.items.findIndex((entry) => entry.id === id);
    toggleRowSelection(index, selectBox.checked, event.shiftKey);
    return;
  }
  if (actionButton) {
    if (actionButton.dataset.action === "fav") {
      toggleFavorite(id);
    } else if (actionButton.dataset.action === "play" && item) {
      playPreview(item);
    } else if (actionButton.dataset.action === "flp") {
      toggleInlineFlp(item);
    } else if (actionButton.dataset.action === "launch" && item) {
      launchFromList(item, actionButton);
    }
    return;
  }
  openDrawer(id);
});

els.rows.addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-cat-toggle]");
  if (!toggle) return;
  const name = toggle.dataset.catToggle;
  if (state.collapsedCats.has(name)) state.collapsedCats.delete(name);
  else state.collapsedCats.add(name);
  renderRows();
});

els.groupCatsBtn.addEventListener("click", () => {
  state.groupCategories = !state.groupCategories;
  try {
    localStorage.setItem(GROUP_KEY, state.groupCategories ? "1" : "0");
  } catch {
    /* keuze geldt dan alleen deze sessie */
  }
  if (state.groupCategories && state.sort !== "category") {
    // Groeperen per categorie heeft alleen zin als de rijen per categorie
    // bij elkaar staan, dus de lijst gaat op categorie.
    state.sort = "category";
    state.sortDir = "asc";
    els.sort.value = "category";
    renderTableHead();
    resetPageAndLoad();
    return;
  }
  renderRows();
  renderResultMeta();
});

els.collapseCatsBtn.addEventListener("click", () => {
  const names = visibleCategoryNames();
  const allCollapsed = names.length > 0 && names.every((name) => state.collapsedCats.has(name));
  if (allCollapsed) {
    state.collapsedCats.clear();
  } else {
    for (const entry of (state.facets && state.facets.categories) || []) {
      state.collapsedCats.add(String(entry.name));
    }
    for (const name of names) state.collapsedCats.add(name);
  }
  renderRows();
});

els.tableHead.addEventListener("change", (event) => {
  const box = event.target.closest("[data-select-all]");
  if (!box) return;
  if (box.checked) state.items.forEach((entry) => state.selected.add(entry.id));
  else state.items.forEach((entry) => state.selected.delete(entry.id));
  state.selectAnchor = null;
  renderSelection();
});

els.bulkLabels.addEventListener("click", (event) => {
  const button = event.target.closest("[data-bulk-label]");
  if (!button) return;
  const raw = button.dataset.bulkLabel;
  applyBulkLabel(raw ? Number(raw) : null);
});

els.bulkFav.addEventListener("click", applyBulkFavorite);
els.bulkClear.addEventListener("click", clearSelection);

els.reviewBtn.addEventListener("click", () => {
  review.album = null;
  startReview();
});
els.reviewClose.addEventListener("click", closeReview);
els.reviewSkip.addEventListener("click", skipReview);
els.reviewListToggle.addEventListener("click", toggleReviewList);
els.reviewItems.addEventListener("click", (event) => {
  const row = event.target.closest("[data-review-jump]");
  if (row) jumpReview(Number(row.dataset.reviewJump));
});
els.reviewSearch.addEventListener("input", () => {
  review.query = els.reviewSearch.value;
  renderReviewList();
});
els.reviewBody.addEventListener("click", (event) => {
  const labelButton = event.target.closest("[data-review-label]");
  if (labelButton) {
    labelReview(Number(labelButton.dataset.reviewLabel));
    return;
  }
  const action = event.target.closest("[data-review]");
  if (!action) return;
  const kind = action.dataset.review;
  if (kind === "details") openReviewDetails();
  else if (kind === "launch") launchReviewProject();
  else if (kind === "render") openRenderDialog(currentReviewItem());
  else if (kind === "labels") openLabelsDialog();
  else if (kind === "restart") restartReview();
  else if (kind === "clear-filter") clearReviewFilter();
  else if (kind === "close") closeReview();
});

els.empty.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  if (button.dataset.action === "open-settings") openSettings();
  if (button.dataset.action === "clear-filters") {
    state.q = ""; state.category = ""; state.plugin = ""; state.view = "all";
    state.bpmMin = ""; state.bpmMax = "";
    els.search.value = ""; els.bpmMin.value = ""; els.bpmMax.value = "";
    els.clearSearch.hidden = true;
    renderFacets();
    loadProjects();
  }
});

els.drawerBody.addEventListener("click", async (event) => {
  const labelButton = event.target.closest("[data-set-label]");
  if (labelButton) {
    const raw = labelButton.dataset.setLabel;
    await setDrawerLabel(raw ? Number(raw) : null);
    return;
  }
  const linkButton = event.target.closest("[data-action='link-render']");
  if (linkButton) {
    openRenderDialog(state.drawerProject);
    return;
  }
  const unlinkButton = event.target.closest("[data-action='unlink-render']");
  if (unlinkButton) {
    renderLink.project = state.drawerProject;
    await saveRenderLink(null);
    return;
  }
  const launchButton = event.target.closest("[data-action='launch-file'], [data-action='launch-folder']");
  if (launchButton) {
    launchButton.disabled = true;
    try {
      await launchProjectFile(launchButton.dataset.action === "launch-folder" ? "folder" : "file");
    } finally {
      launchButton.disabled = false;
    }
    return;
  }
  const copyButton = event.target.closest("[data-action='copy-path']");
  if (copyButton) {
    const path = els.drawerBody.querySelector(".detail-path span")?.textContent || "";
    try {
      await navigator.clipboard.writeText(path);
      toast("Path copied.");
    } catch {
      toast("Copying failed.", "error");
    }
    return;
  }
  const zipButton = event.target.closest("[data-action='zip']");
  if (zipButton) {
    await makeZip(zipButton);
    return;
  }
  if (event.target.closest("[data-action='copy-export']")) {
    const path = lastExportFor(state.drawerProject || {})?.path || "";
    try {
      await navigator.clipboard.writeText(path);
      toast("Path of the zip copied.");
    } catch {
      toast("Copying failed.", "error");
    }
    return;
  }
  const mailButton = event.target.closest("[data-action='mail']");
  if (mailButton) {
    openMailDialog(state.drawerProject);
    return;
  }
  const duplicate = event.target.closest("[data-open]");
  if (duplicate) {
    openDrawer(Number(duplicate.dataset.open));
  }
});

els.drawerFav.addEventListener("click", () => {
  if (state.drawerId) toggleFavorite(state.drawerId);
});

els.drawerClose.addEventListener("click", closeDrawer);
els.drawerScrim.addEventListener("click", closeDrawer);
els.drawerBody.addEventListener("change", (event) => {
  const box = event.target.closest("[data-zip-content]");
  if (!box || !state.drawerProject) return;
  setZipChoice(state.drawerProject, box.dataset.zipContent, box.checked);
});

/* ------------------------------------------------------------ locaties UI */

els.labelbar.addEventListener("click", (event) => {
  const edit = event.target.closest("[data-action='edit-labels']");
  if (edit) {
    openLabelsDialog();
    return;
  }
  const chip = event.target.closest("[data-filter-label]");
  if (!chip) return;
  const value = chip.dataset.filterLabel;
  state.labelFilter = state.labelFilter === value ? "" : value;
  state.page = 0;
  state.folderPage = 0;
  state.view = "all";
  applyViewVisibility();
  renderLabelbar();
  updateCounts();
  loadProjects();
});

els.labelbar.addEventListener("dragover", (event) => {
  const chip = event.target.closest("[data-drop-label]");
  if (!chip || !state.dragPayload) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "move";
  chip.classList.add("drop");
});

els.labelbar.addEventListener("dragleave", (event) => {
  const chip = event.target.closest("[data-drop-label]");
  if (chip) chip.classList.remove("drop");
});

els.labelbar.addEventListener("drop", async (event) => {
  const chip = event.target.closest("[data-drop-label]");
  if (!chip) return;
  event.preventDefault();
  chip.classList.remove("drop");
  const raw = chip.dataset.dropLabel;
  await applyLabelToSelection(raw ? Number(raw) : null);
  state.dragPayload = null;
  document.body.classList.remove("is-dragging");
});

document.addEventListener("dragstart", (event) => {
  const row = event.target.closest("tr[data-id]");
  const card = event.target.closest("[data-folder-card]");
  if (row) {
    state.dragPayload = { type: "project", id: Number(row.dataset.id) };
  } else if (card) {
    state.dragPayload = { type: "folder", path: card.dataset.folderCard, count: Number(card.dataset.count || 0) };
  } else {
    return;
  }
  event.dataTransfer.effectAllowed = "move";
  try { event.dataTransfer.setData("text/plain", "flp-scanner"); } catch { /* oudere browsers */ }
  document.body.classList.add("is-dragging");
});

document.addEventListener("dragend", () => {
  state.dragPayload = null;
  document.body.classList.remove("is-dragging");
  document.querySelectorAll(".label-chip.drop").forEach((chip) => chip.classList.remove("drop"));
});

els.triageDialog.addEventListener("cancel", (event) => {
  event.preventDefault();
  deferTriage();
});

els.triageLater.addEventListener("click", deferTriage);

els.triageChoices.addEventListener("click", (event) => {
  const button = event.target.closest("[data-triage-label]");
  if (button) chooseTriage(button);
});

els.labelAdd.addEventListener("click", () => {
  state.labelEdits.push({ id: null, name: "", color: "#8b97ab" });
  renderLabelEditor();
  const names = els.labelRows.querySelectorAll("[data-label-name]");
  names[names.length - 1]?.focus();
});

els.labelRows.addEventListener("input", (event) => {
  const row = event.target.closest("[data-index]");
  if (!row) return;
  const edit = state.labelEdits[Number(row.dataset.index)];
  if (!edit) return;
  if (event.target.matches("[data-label-name]")) edit.name = event.target.value;
  if (event.target.matches("[data-label-color]")) edit.color = event.target.value;
});

els.labelRows.addEventListener("click", (event) => {
  const remove = event.target.closest("[data-label-remove]");
  if (!remove) return;
  const row = event.target.closest("[data-index]");
  if (!row) return;
  const index = Number(row.dataset.index);
  const edit = state.labelEdits[index];
  if (edit && edit.id) state.labelRemoved.push(edit.id);
  state.labelEdits.splice(index, 1);
  renderLabelEditor();
});

els.labelsSave.addEventListener("click", saveLabelEdits);
els.labelsCancel.addEventListener("click", () => els.labelsDialog.close());
els.labelsClose.addEventListener("click", () => els.labelsDialog.close());

els.audioScanBtn.addEventListener("click", startAudioScan);
els.soundsScanBtn.addEventListener("click", startSoundScan);
els.soundsBack.addEventListener("click", () => {
  state.view = "all";
  state.page = 0;
  applyViewVisibility();
  updateCounts();
  loadProjects();
});
els.soundsList.addEventListener("click", (event) => {
  const play = event.target.closest("[data-sound-play]");
  if (play) {
    playSrc(play.dataset.soundPlay, play.dataset.soundName || "sound");
    return;
  }
  const more = event.target.closest("[data-sound-more]");
  if (more) loadAllSoundMatches(more.dataset.soundMore);
});
els.audioBack.addEventListener("click", () => {
  state.view = "all";
  state.page = 0;
  applyViewVisibility();
  updateCounts();
  loadProjects();
});
els.audioPrev.addEventListener("click", () => {
  if (state.audioPage > 0) { state.audioPage -= 1; loadAudio(); }
});
els.audioNext.addEventListener("click", () => {
  state.audioPage += 1;
  loadAudio();
});
els.audioList.addEventListener("click", (event) => {
  const button = event.target.closest("[data-audio-play]");
  if (!button) return;
  const item = state.audioItems.find((entry) => entry.id === Number(button.dataset.audioPlay));
  if (item) playSrc(item.url, item.name);
});
els.cleanupScanBtn.addEventListener("click", startCleanup);
els.cleanupBack.addEventListener("click", () => {
  state.view = "all";
  state.page = 0;
  clearTimeout(state.cleanupTimer);
  applyViewVisibility();
  updateCounts();
  loadProjects();
});
els.cleanupQuery.addEventListener("input", debounce(() => {
  state.cleanupQuery = els.cleanupQuery.value;
  renderCleanup();
}, 150));
els.cleanupMinSize.addEventListener("change", () => {
  state.cleanupMinSize = Number(els.cleanupMinSize.value) || 0;
  renderCleanup();
});
els.cleanupSort.addEventListener("change", () => {
  state.cleanupSort = els.cleanupSort.value;
  renderCleanup();
});
els.cleanupGroup.addEventListener("change", () => {
  state.cleanupGroup = els.cleanupGroup.checked;
  renderCleanup();
});
els.cleanupSelectAll.addEventListener("click", () => {
  const items = visibleCleanupItems();
  const all = items.length > 0
    && items.every((item) => state.cleanupSelected.has(cleanupKey(item)));
  if (all) {
    for (const item of items) state.cleanupSelected.delete(cleanupKey(item));
  } else {
    for (const item of items) state.cleanupSelected.add(cleanupKey(item));
  }
  renderCleanup();
});
els.cleanupTrashBtn.addEventListener("click", trashCleanupSelection);
els.trashEmptyBtn.addEventListener("click", emptyTrash);
els.cleanupList.addEventListener("change", (event) => {
  const groupBox = event.target.closest("[data-cleanup-group-pick]");
  if (groupBox) {
    const group = groupBox.closest("[data-cleanup-group]");
    const boxes = [...group.querySelectorAll("[data-cleanup-pick]")];
    for (const box of boxes) {
      if (groupBox.checked) state.cleanupSelected.add(box.dataset.cleanupPick);
      else state.cleanupSelected.delete(box.dataset.cleanupPick);
    }
    renderCleanup();
    return;
  }
  const box = event.target.closest("[data-cleanup-pick]");
  if (!box) return;
  const key = box.dataset.cleanupPick;
  if (box.checked) state.cleanupSelected.add(key);
  else state.cleanupSelected.delete(key);
  box.closest(".cleanup-row")?.classList.toggle("selected", box.checked);
  const count = state.cleanupSelected.size;
  els.cleanupSelected.textContent = count
    ? `${countLabel(count, "file", "files")} · ${fmtBytes(selectedCleanupBytes())}`
    : "Nothing selected";
  els.cleanupTrashBtn.disabled = !count;
  els.cleanupTrashBtn.textContent = count
    ? `Move ${countLabel(count, "file", "files")} to trash`
    : "Move to trash";
  const group = box.closest("[data-cleanup-group]");
  if (group) {
    const boxes = [...group.querySelectorAll("[data-cleanup-pick]")];
    const picked = boxes.filter((entry) => entry.checked).length;
    const head = group.querySelector("[data-cleanup-group-pick]");
    head.checked = picked === boxes.length;
    head.indeterminate = picked > 0 && picked < boxes.length;
  }
});
els.cleanupList.addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-cleanup-group-toggle]");
  if (toggle) {
    const key = toggle.dataset.cleanupGroupToggle;
    if (state.cleanupCollapsed.has(key)) state.cleanupCollapsed.delete(key);
    else state.cleanupCollapsed.add(key);
    renderCleanup();
    return;
  }
  const button = event.target.closest("[data-cleanup-play]");
  if (!button) return;
  const channel = button.dataset.cleanupChannel;
  const id = button.dataset.cleanupPlay;
  playSrc(`/api/projects/${id}/sample/${channel}`, button.dataset.cleanupName || "audio");
});
els.trashList.addEventListener("click", (event) => {
  const play = event.target.closest("[data-trash-play]");
  if (play) {
    playSrc(
      `/api/trash/${play.dataset.trashPlay}/${play.dataset.trashItem}`,
      play.dataset.trashName || "audio",
    );
    return;
  }
  const restoreItem = event.target.closest("[data-trash-restore-item]");
  if (restoreItem) {
    restoreTrash(restoreItem.dataset.trashRestoreItem, Number(restoreItem.dataset.trashRow));
    return;
  }
  const purgeItem = event.target.closest("[data-trash-purge-item]");
  if (purgeItem) {
    purgeTrash(purgeItem.dataset.trashPurgeItem, Number(purgeItem.dataset.trashRow));
    return;
  }
  const restore = event.target.closest("[data-trash-restore]");
  if (restore) {
    restoreTrash(restore.dataset.trashRestore);
    return;
  }
  const purge = event.target.closest("[data-trash-purge]");
  if (purge) purgeTrash(purge.dataset.trashPurge);
});

const audioMinChanged = debounce(() => {
  state.audioPage = 0;
  loadAudio();
}, 180);
els.audioMin.addEventListener("input", () => {
  state.audioMin = Number(els.audioMin.value) || 0;
  els.audioMinLabel.textContent = fmtDuration(state.audioMin);
  els.audioMinHint.textContent = state.audioMin > 0
    ? `Anything shorter than ${fmtDuration(state.audioMin)} stays out of the list.`
    : "Every mp3 and wav file that was found.";
  audioMinChanged();
});

els.renderClose.addEventListener("click", () => els.renderDialog.close());
els.renderCancel.addEventListener("click", () => els.renderDialog.close());
els.renderUnlink.addEventListener("click", () => saveRenderLink(null));
els.renderSave.addEventListener("click", () => {
  const path = els.renderPath.value.trim();
  if (!path) {
    els.renderError.textContent = "Enter a path or choose a file.";
    els.renderError.hidden = false;
    return;
  }
  saveRenderLink(path);
});
els.renderPath.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  els.renderSave.click();
});
els.renderPick.addEventListener("click", async () => {
  els.renderPick.disabled = true;
  els.renderError.hidden = true;
  try {
    const data = await api("/api/pick-file", { method: "POST", body: {} });
    if (data.path) els.renderPath.value = data.path;
  } catch (error) {
    els.renderError.textContent = error.message;
    els.renderError.hidden = false;
  } finally {
    els.renderPick.disabled = false;
  }
});

els.folderSort.addEventListener("change", () => {
  state.folderSort = els.folderSort.value;
  state.folderPage = 0;
  loadFolders();
});
els.folderSizesBtn.addEventListener("click", startFolderSizes);
els.themesBtn.addEventListener("click", openThemes);
els.themesClose.addEventListener("click", () => els.themesDialog.close());
els.themesDone.addEventListener("click", () => els.themesDialog.close());
els.themeHue.addEventListener("input", () => {
  themeDraft.hue = Number(els.themeHue.value) || 0;
  renderThemePreview();
});
els.themeDark.addEventListener("click", () => {
  themeDraft.mode = "dark";
  renderThemePreview();
});
els.themeLight.addEventListener("click", () => {
  themeDraft.mode = "light";
  renderThemePreview();
});
els.themeRandom.addEventListener("click", () => {
  themeDraft.hue = Math.floor(Math.random() * 360);
  if (Math.random() < 0.35) themeDraft.mode = themeDraft.mode === "dark" ? "light" : "dark";
  renderThemePreview();
});
els.themeSave.addEventListener("click", saveThemeDraft);
els.themesDialog.addEventListener("submit", (event) => {
  // Enter in het naamveld bewaart het thema in plaats van de dialoog te sluiten.
  event.preventDefault();
  saveThemeDraft();
});
els.surfaceModes.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-surface-id]");
  if (!chip) return;
  const id = window.ScanurThemes.setSurface(chip.dataset.surfaceId);
  renderSurfaces();
  renderThemePreview();
  const match = window.ScanurThemes.SURFACES.find((item) => item.id === id);
  toast(`Surface: ${match ? match.name : id}.`);
});
els.themeGrid.addEventListener("click", (event) => {
  const use = event.target.closest("[data-theme-use]");
  if (use) {
    useTheme(use.dataset.themeUse);
    return;
  }
  const remove = event.target.closest("[data-theme-remove]");
  if (remove) {
    window.ScanurThemes.removeCustom(remove.dataset.themeRemove);
    renderThemes();
  }
});
els.compactIndexBtn.addEventListener("click", startCompactIndex);
els.exportBackupBtn.addEventListener("click", exportBackup);
els.importBackupBtn.addEventListener("click", () => els.importBackupFile.click());
els.importBackupFile.addEventListener("change", () => {
  const file = els.importBackupFile.files && els.importBackupFile.files[0];
  els.importBackupFile.value = "";
  if (file) importBackup(file);
});
els.folderBack.addEventListener("click", () => {
  state.view = "all";
  state.page = 0;
  applyViewVisibility();
  updateCounts();
  loadProjects();
});
els.folderPrev.addEventListener("click", () => {
  if (state.folderPage > 0) { state.folderPage -= 1; loadFolders(); }
});
els.folderNext.addEventListener("click", () => {
  state.folderPage += 1;
  loadFolders();
});
els.folderList.addEventListener("click", (event) => {
  const card = event.target.closest("[data-folder-card]");
  if (!card) return;
  const folder = state.folders.find((entry) => entry.path === card.dataset.folderCard);
  if (!folder) return;
  state.q = folder.rel;
  els.search.value = folder.rel;
  els.clearSearch.hidden = false;
  state.view = "all";
  state.page = 0;
  applyViewVisibility();
  updateCounts();
  renderLabelbar();
  loadProjects();
});
els.folderList.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const card = event.target.closest("[data-folder-card]");
  if (!card) return;
  event.preventDefault();
  card.click();
});

els.scanBtn.addEventListener("click", startScan);
els.scanStop.addEventListener("click", stopScan);
els.scanReconnect.addEventListener("click", reconnectAndScan);
els.scanDismiss.addEventListener("click", () => { els.scanbar.hidden = true; });
els.settingsBtn.addEventListener("click", openSettings);
els.settingsForm.addEventListener("submit", saveSettings);
document.querySelectorAll("[data-pick]").forEach((button) => {
  button.addEventListener("click", () => {
    const targetId = button.dataset.pick;
    if (state.nativePicker) pickNativeFolder(targetId, button);
    else openPickerForTarget(targetId);
  });
});
document.querySelectorAll("[data-browse]").forEach((button) => {
  button.addEventListener("click", () => openPicker(button));
});
els.rootsInput.addEventListener("input", updateSettingsAction);
els.settingsDialog.addEventListener("cancel", (event) => {
  if (state.setupMode) event.preventDefault();
});
els.pickerClose.addEventListener("click", () => els.browserDialog.close());
els.pickerCancel.addEventListener("click", () => els.browserDialog.close());
els.pickerUp.addEventListener("click", () => {
  if (picker.parent) loadPickerDir(picker.parent);
});
els.pickerGo.addEventListener("click", pickerNavigate);
els.pickerPath.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    pickerNavigate();
  }
});
els.pickerChoose.addEventListener("click", choosePickerFolder);
els.pickerNative.addEventListener("click", () => pickNativeFolder(picker.target, els.pickerNative));
els.pickerList.addEventListener("click", (event) => {
  const row = event.target.closest("[data-path]");
  if (row) loadPickerDir(row.dataset.path);
});
els.pickerShortcuts.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-path]");
  if (chip) loadPickerDir(chip.dataset.path);
});
document.querySelectorAll(".dialog-close").forEach((button) => {
  button.addEventListener("click", () => {
    // Sluit de dialoog waar de knop in staat (instellingen, lijst, labels…).
    const dialog = button.closest("dialog");
    if (dialog) dialog.close();
    else els.settingsDialog.close();
  });
});
initColumnMenu();
initSortHeaders();
initColumnResize();
updateThemeCount(themeCustomCount());

els.playerClose.addEventListener("click", closePlayer);
els.playerAudio.addEventListener("ended", () => { closePlayer(); });

els.prevPage.addEventListener("click", () => {
  if (state.page > 0) { state.page -= 1; loadProjects(); }
});
els.nextPage.addEventListener("click", () => {
  state.page += 1;
  loadProjects();
});

els.dupBack.addEventListener("click", leaveDuplicates);
els.dupPrev.addEventListener("click", () => {
  if (state.dupPage > 0) { state.dupPage -= 1; loadDuplicates(); }
});
els.dupNext.addEventListener("click", () => {
  state.dupPage += 1;
  loadDuplicates();
});

els.albumList.addEventListener("click", (event) => {
  const button = event.target.closest("[data-album-review]");
  if (button) startAlbumReview(button.dataset.albumReview);
});
els.albumList.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  if (event.target.closest("button")) return;
  const card = event.target.closest("[data-album]");
  if (card) {
    event.preventDefault();
    startAlbumReview(card.dataset.album);
  }
});
els.albumSort.addEventListener("change", () => {
  state.albumSort = els.albumSort.value;
  state.albumPage = 0;
  loadAlbums();
});
let albumSearchTimer = null;
els.albumSearch.addEventListener("input", () => {
  clearTimeout(albumSearchTimer);
  albumSearchTimer = setTimeout(() => {
    state.albumQuery = els.albumSearch.value.trim();
    state.albumPage = 0;
    loadAlbums();
  }, 220);
});
els.albumPrev.addEventListener("click", () => {
  if (state.albumPage > 0) {
    state.albumPage -= 1;
    loadAlbums();
  }
});
els.albumNext.addEventListener("click", () => {
  state.albumPage += 1;
  loadAlbums();
});
els.albumBack.addEventListener("click", () => {
  state.view = "all";
  state.page = 0;
  applyViewVisibility();
  updateCounts();
  loadProjects();
});
els.dupGroups.addEventListener("click", (event) => {
  const row = event.target.closest("[data-open]");
  if (row) openDrawer(Number(row.dataset.open));
});
els.dupGroups.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const row = event.target.closest("[data-open]");
  if (row) {
    event.preventDefault();
    openDrawer(Number(row.dataset.open));
  }
});

document.addEventListener("keydown", (event) => {
  // Een schuif of vinkje is geen tekstveld: sneltoetsen horen daar ook te
  // werken. Alleen echte invoervelden slikken letters in.
  const active = document.activeElement;
  const typing = Boolean(active) && (
    active.tagName === "TEXTAREA"
    || active.tagName === "SELECT"
    || (active.tagName === "INPUT"
      && !/^(range|checkbox|radio|button|submit|color|file)$/i.test(active.type || ""))
  );
  if (review.open) {
    if (event.key === "Escape") {
      event.preventDefault();
      // In het zoekveld wist Esc eerst de zoekopdracht; daarbuiten sluit hij
      // de beoordeling.
      if (document.activeElement === els.reviewSearch) {
        if (els.reviewSearch.value) {
          els.reviewSearch.value = "";
          review.query = "";
          renderReviewList();
        } else {
          els.reviewSearch.blur();
        }
        return;
      }
      closeReview();
      return;
    }
    if (!typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
      if (/^[1-9]$/.test(event.key)) {
        const label = state.labels[Number(event.key) - 1];
        if (label) {
          event.preventDefault();
          labelReview(label.id);
        }
        return;
      }
      if (event.key === "ArrowRight") {
        event.preventDefault();
        skipReview();
        return;
      }
      if (event.key === " " || event.key === "Spacebar") {
        event.preventDefault();
        toggleReviewAudio();
        return;
      }
      if (event.key === "Enter") {
        event.preventDefault();
        openReviewDetails();
        return;
      }
    }
    return;
  }
  if (state.view === "relax" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
    if (document.activeElement === els.relaxAudio) return;
    if (event.key === "ArrowRight") {
      event.preventDefault();
      if (relax.active) nextRelaxProject();
      return;
    }
    if (event.key === " " || event.key === "Spacebar") {
      event.preventDefault();
      if (!relax.active) return;
      if (relax.project && relax.project.kind === "logic") {
        if (els.relaxAudio.paused) els.relaxAudio.play().catch(() => {});
        else els.relaxAudio.pause();
      } else if (songPlayer.playing) {
        togglePlayer();
      } else if (!els.relaxAudio.paused) {
        els.relaxAudio.pause();
      } else {
        togglePlayer();
      }
      return;
    }
    if (event.key === "f" || event.key === "F") {
      event.preventDefault();
      if (relax.active) toggleRelaxFavorite();
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      stopRelax("Stopped. Press Start the randomizer to begin again.");
      return;
    }
  }
  if (event.key === "/" && !typing && !els.settingsDialog.open && !els.browserDialog.open
      && !els.columnsDialog.open && !els.labelsDialog.open && !els.triageDialog.open
      && !els.renderDialog.open) {
    event.preventDefault();
    els.search.focus();
  }
  if (event.key === "Escape") {
    if (els.settingsDialog.open || els.renderDialog.open) return;
    if (state.drawerId) {
      closeDrawer();
    } else if (inlineFlp.id !== null) {
      closeInlineFlp();
    } else if (state.selected.size) {
      clearSelection();
    }
  }
});

/* ----------------------------------------------------------------- init */

async function init() {
  els.loading.hidden = false;
  els.empty.hidden = true;
  // Een bewaarde groepskeuze hoort ook bij een categorie-sortering: anders
  // staan de categorieën kris-kras door elkaar en valt er niets te groeperen.
  if (state.groupCategories) {
    state.sort = "category";
    state.sortDir = "asc";
    els.sort.value = "category";
  }
  renderTableHead();
  renderAutosaveBtn();
  renderGroupButton();
  await loadState();
  if (!state.onboarded) openSetup();
  await Promise.all([loadFacets(), loadLabels(), loadProjects(), loadContacts()]);
  if (state.scan && state.scan.running) {
    schedulePoll();
  }
}

init();
