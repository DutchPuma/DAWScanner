/* DAWScanner frontend - no build step, no dependencies. */
"use strict";

const PAGE_SIZE = 50;

const COLUMN_DEFS = [
  { key: "name", label: "Project", locked: true },
  { key: "bpm", label: "BPM" },
  { key: "key", label: "Key" },
  { key: "plugins", label: "Plugins" },
  { key: "cat", label: "Category" },
  { key: "samples", label: "Samples" },
  { key: "size", label: "Size" },
  { key: "date", label: "Modified" },
];
const COLUMNS_KEY = "dawscanner.columns";
const LIST_KEY = "dawscanner.list";
// Grenzen voor het slepen van een kolombreedte; de standaardbreedte staat in
// style.css, zodat die ook per schermbreedte kan meeschalen.
const COLUMN_WIDTH_MIN = 48;
const COLUMN_WIDTH_MAX = 620;
const NAME_MIN_WIDTH = 160;
// Standaardbreedtes uit style.css, en de volgorde waarin kolommen wijken als
// de tabel te smal wordt. De naamkolom wil minstens NAME_FIT_WIDTH houden.
const COLUMN_DEFAULT_WIDTHS = { bpm: 66, key: 62, plugins: 200, cat: 120, samples: 108, size: 82, date: 104 };
const COLUMN_FIT_ORDER = ["plugins", "size", "cat", "key", "date", "bpm", "samples"];
const COLUMN_FIXED_WIDTH = 36 + 42 + 81; // selectie, ster, knoppen
const NAME_FIT_WIDTH = 260;
const AUTOSAVE_KEY = "dawscanner.hideAutosaves";
const VERSIONS_KEY = "dawscanner.groupVersions";
const GROUP_KEY = "dawscanner.groupCategories";

// Kop van een kolom -> sorteersleutel voor de server en de standaardrichting.
const SORT_KEYS = {
  name: { sort: "title", dir: "asc" },
  bpm: { sort: "bpm", dir: "desc" },
  key: { sort: "key", dir: "asc" },
  plugins: { sort: "plugins", dir: "desc" },
  cat: { sort: "category", dir: "asc" },
  samples: { sort: "samples", dir: "desc" },
  size: { sort: "size", dir: "desc" },
  date: { sort: "recent", dir: "desc" },
};

const state = {
  columns: loadColumns(),
  hideAutosaves: loadAutosavePref(),
  groupVersions: loadVersionsPref(),
  groupCategories: loadGroupPref(),
  collapsedCats: new Set(),
  q: "",
  view: "all",
  category: "",
  plugin: "",
  collection: "",
  bpmMin: "",
  bpmMax: "",
  // De inbox filtert op DAW: leeg is alles, anders "flp" of "logic".
  kindFilter: "",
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
  autoPreview: true,
  scanSpeed: 1,
  exportDir: "",
  shareName: "",
  sendEmail: "",
  settingsTab: "folders",
  zipMessage: {},
  // Wat er per project in de zip gaat; .flp en render standaard, samples niet.
  zipByProject: {},
  // De zip en het adres waar het WeTransfer-venster op dit moment voor openstaat.
  wetransfer: null,
  // Ontvangen projecten: hoe ze gegroepeerd staan, wat je zocht, en welke
  // groepen je dichtvouwde (dat blijft zo bij de volgende keer tekenen).
  sharedGroup: "sender",
  sharedQuery: "",
  /* Rijen, kaarten of compact: dezelfde gegevens, drie manieren van kijken. */
  sharedView: "rows",
  sharedSort: "newest",
  sharedFilter: "all",
  sharedSender: "",
  sharedCardSize: "comfy",
  sharedSelected: new Set(),
  sharedFolded: new Set(),
  // Standaard bij het delen van muziek: mag de ontvanger aanpassen?
  shareAllowEdit: false,
  lastExport: null,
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
  maintenance: null,
  maintenanceTimer: null,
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
  reviewSearch: $("reviewSearch"),
  reviewListCount: $("reviewListCount"),
  reviewBody: $("reviewBody"),
  reviewPos: $("reviewPos"),
  reviewTotal: $("reviewTotal"),
  reviewPercent: $("reviewPercent"),
  reviewCount: $("reviewCount"),
  reviewSelected: $("reviewSelected"),
  reviewKind: $("reviewKind"),
  reviewDate: $("reviewDate"),
  reviewBpmMin: $("reviewBpmMin"),
  reviewBpmMax: $("reviewBpmMax"),
  reviewQuick: $("reviewQuick"),
  reviewClose: $("reviewClose"),
  reviewSkip: $("reviewSkip"),
  bulkBar: $("bulkBar"),
  bulkCount: $("bulkCount"),
  bulkLabels: $("bulkLabels"),
  bulkFav: $("bulkFav"),
  bulkRelease: $("bulkRelease"),
  releaseDialog: $("releaseDialog"),
  releaseCopyAudio: $("releaseCopyAudio"),
  releaseForm: $("releaseForm"),
  releaseName: $("releaseName"),
  releaseKind: $("releaseKind"),
  releaseArtist: $("releaseArtist"),
  releaseNote: $("releaseNote"),
  releaseTracksHint: $("releaseTracksHint"),
  releaseTrackDialog: $("releaseTrackDialog"),
  releaseTrackTitle: $("releaseTrackTitle"),
  releaseTrackSearch: $("releaseTrackSearch"),
  releaseTrackResults: $("releaseTrackResults"),
  releaseTrackClose: $("releaseTrackClose"),
  projectReleaseDialog: $("projectReleaseDialog"),
  projectReleaseTitle: $("projectReleaseTitle"),
  projectReleasePlan: $("projectReleasePlan"),
  projectReleaseStatus: $("projectReleaseStatus"),
  projectReleaseHint: $("projectReleaseHint"),
  projectReleaseError: $("projectReleaseError"),
  projectReleaseClose: $("projectReleaseClose"),
  projectReleaseCancel: $("projectReleaseCancel"),
  projectReleaseSave: $("projectReleaseSave"),
  projectReleasePlanNew: $("projectReleasePlanNew"),
  releaseDistributor: $("releaseDistributor"),
  releaseDate: $("releaseDate"),
  releaseDeadline: $("releaseDeadline"),
  releaseRules: $("releaseRules"),
  releaseBumaText: $("releaseBumaText"),
  releaseBumaLink: $("releaseBumaLink"),
  releaseError: $("releaseError"),
  releaseClose: $("releaseClose"),
  releaseCancel: $("releaseCancel"),
  releaseExport: $("releaseExport"),
  bulkClear: $("bulkClear"),
  columnsDialog: $("columnsDialog"),
  columnList: $("columnList"),
  columnsClose: $("columnsClose"),
  columnsDone: $("columnsDone"),
  columnsReset: $("columnsReset"),
  empty: $("emptyState"),
  loading: $("loading"),
  tableShell: $("tableShell"),
  renderBar: $("renderBar"),
  renderBarText: $("renderBarText"),
  renderBarFill: $("renderBarFill"),
  renderStop: $("renderStop"),
  renderMissingBtn: $("renderMissingBtn"),
  renderMenu: $("renderMenu"),
  renderQueue: $("renderQueue"),
  renderQueueList: $("renderQueueList"),
  renderQueueTitle: $("renderQueueTitle"),
  renderQueueToggle: $("renderQueueToggle"),
  renderQueueClose: $("renderQueueClose"),
  renderRetryFailed: $("renderRetryFailed"),
  renderDismiss: $("renderDismiss"),
  bulkRender: $("bulkRender"),
  mainPager: $("mainPager"),
  labelbar: $("labelbar"),
  foldersPage: $("foldersPage"),
  insightsPage: $("insightsPage"),
  insightsBody: $("insightsBody"),
  insightsRefresh: $("insightsRefresh"),
  insightsBack: $("insightsBack"),
  releasesPage: $("releasesPage"),
  releaseList: $("releaseList"),
  releaseEmpty: $("releaseEmpty"),
  relhubHeading: $("relhubHeading"),
  releaseAgendaView: $("releaseAgendaView"),
  releasePlanView: $("releasePlanView"),
  releaseWeeks: $("releaseWeeks"),
  releaseRows: $("releaseRows"),
  releaseAgendaEmpty: $("releaseAgendaEmpty"),
  releaseMilestones: $("releaseMilestones"),
  releaseDistribution: $("releaseDistribution"),
  releaseExportAgenda: $("releaseExportAgenda"),
  releasesBack: $("releasesBack"),
  releaseNew: $("releaseNew"),
  releaseCalendar: $("releaseCalendar"),
  releaseMonthLabel: $("releaseMonthLabel"),
  releasePrevMonth: $("releasePrevMonth"),
  releaseNextMonth: $("releaseNextMonth"),
  releaseToday: $("releaseToday"),
  releaseNext: $("releaseNext"),
  countReleases: $("countReleases"),
  releaseSave: $("releaseSave"),
  commandPalette: $("commandPalette"),
  paletteInput: $("paletteInput"),
  paletteList: $("paletteList"),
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
  supportReportBtn: $("supportReportBtn"),
  soundSettingsBtn: $("soundSettingsBtn"),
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
  renderLinkError: $("renderLinkError"),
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
  statTotal: $("statTotal"),
  statSize: $("statSize"),
  statScan: $("statScan"),
  bpmMin: $("bpmMin"),
  bpmMax: $("bpmMax"),
  inboxHead: $("inboxHead"),
  inboxTitleMain: $("inboxTitleMain"),
  inboxNewCount: $("inboxNewCount"),
  inboxStatus: $("inboxStatus"),
  inboxDaw: $("inboxDaw"),
  inboxSearch: $("inboxSearch"),
  inboxSelectAll: $("inboxSelectAll"),
  inboxSend: $("inboxSend"),
  inboxFav: $("inboxFav"),
  inboxScanBtn: $("inboxScanBtn"),
  inboxPanel: $("inboxPanel"),
  inboxList: $("inboxList"),
  inboxListCount: $("inboxListCount"),
  inboxToolsBtn: $("inboxToolsBtn"),
  inboxTools: $("inboxTools"),
  inboxRows: $("inboxRows"),
  inboxRowAll: $("inboxRowAll"),
  inboxEmpty: $("inboxEmpty"),
  inboxPrev: $("inboxPrev"),
  inboxNext: $("inboxNext"),
  inboxPager: $("inboxPager"),
  inboxPageInfo: $("inboxPageInfo"),
  prevPage: $("prevPage"),
  nextPage: $("nextPage"),
  pageInfo: $("pageInfo"),
  drawer: $("drawer"),
  drawerScrim: $("drawerScrim"),
  drawerTitle: $("drawerTitle"),
  drawerKind: $("drawerKind"),
  drawerBody: $("drawerBody"),
  exportDirInput: $("exportDirInput"),
  shareNameInput: $("shareNameInput"),
  sendEmailInput: $("sendEmailInput"),
  languageInput: $("languageInput"),
  effectsInput: $("effectsInput"),
  pluginsSummary: $("pluginsSummary"),
  pluginDirsInput: $("pluginDirsInput"),
  pluginsList: $("pluginsList"),
  pluginsRefreshBtn: $("pluginsRefreshBtn"),
  musicPage: $("musicPage"),
  spatialPage: $("spatialPage"),
  spatialStatus: $("spatialStatus"),
  musicWall: $("musicWall"),
  musicExplorer: $("musicExplorer"),
  musicExplorerStatus: $("musicExplorerStatus"),
  musicExplorerHud: $("musicExplorerHud"),
  musicScanBtn: $("musicScanBtn"),
  musicSpatialBtn: $("musicSpatialBtn"),
  musicScanPanel: $("musicScanPanel"),
  musicScanForm: $("musicScanForm"),
  musicScanQuery: $("musicScanQuery"),
  musicScanGo: $("musicScanGo"),
  musicScanClose: $("musicScanClose"),
  musicScanNote: $("musicScanNote"),
  musicScanResults: $("musicScanResults"),
  musicScanCount: $("musicScanCount"),
  musicScanFoot: $("musicScanFoot"),
  musicScanFolder: $("musicScanFolder"),
  musicScanScope: $("musicScanScope"),
  musicScanScopeText: $("musicScanScopeText"),
  musicScanScopeClear: $("musicScanScopeClear"),
  musicScanAdd: $("musicScanAdd"),
  musicScanTitle: $("musicScanTitle"),
  musicScanHint: $("musicScanHint"),
  musicAlbums: $("musicAlbums"),
  musicEditor: $("musicEditor"),
  musicAlbumsHint: $("musicAlbumsHint"),
  countMusic: $("countMusic"),
  countMusicAlbums: $("countMusicAlbums"),
  musicNewBtn: $("musicNewBtn"),
  musicImportBtn: $("musicImportBtn"),
  musicPlayerBar: $("musicPlayerBar"),
  musicAudio: $("musicAudio"),
  musicPrev: $("musicPrev"),
  musicToggle: $("musicToggle"),
  musicToggleIcon: $("musicToggleIcon"),
  musicNext: $("musicNext"),
  musicNow: $("musicNow"),
  musicTrackBar: $("musicTrackBar"),
  musicFill: $("musicFill"),
  musicKnob: $("musicKnob"),
  musicTime: $("musicTime"),
  musicClose: $("musicClose"),
  albumDialog: $("albumDialog"),
  albumForm: $("albumForm"),
  albumDialogTitle: $("albumDialogTitle"),
  albumName: $("albumName"),
  albumArtist: $("albumArtist"),
  albumNote: $("albumNote"),
  albumError: $("albumError"),
  albumSave: $("albumSave"),
  albumCancel: $("albumCancel"),
  albumClose: $("albumClose"),
  musicLibraryDialog: $("musicLibraryDialog"),
  musicLibraryList: $("musicLibraryList"),
  musicLibraryClose: $("musicLibraryClose"),
  musicLibraryDone: $("musicLibraryDone"),
  musicLibrarySearch: $("musicLibrarySearch"),
  musicLibraryResults: $("musicLibraryResults"),
  musicLibrarySearchHint: $("musicLibrarySearchHint"),
  boardDialog: $("boardDialog"),
  boardTitle: $("boardTitle"),
  boardCanvas: $("boardCanvas"),
  boardIdeas: $("boardIdeas"),
  boardStatus: $("boardStatus"),
  boardSave: $("boardSave"),
  boardDone: $("boardDone"),
  boardClose: $("boardClose"),
  boardUndo: $("boardUndo"),
  boardClear: $("boardClear"),
  boardIdea: $("boardIdea"),
  boardColors: $("boardColors"),
  musicTabAlbums: $("musicTabAlbums"),
  musicTabShared: $("musicTabShared"),
  musicAlbumsPanel: $("musicAlbumsPanel"),
  musicPacksPanel: $("musicPacksPanel"),
  musicPacks: $("musicPacks"),
  countMusicPacks: $("countMusicPacks"),
  musicShareBtn: $("musicShareBtn"),
  musicShareDialog: $("musicShareDialog"),
  musicShareForm: $("musicShareForm"),
  musicShareName: $("musicShareName"),
  musicShareArtist: $("musicShareArtist"),
  musicShareNote: $("musicShareNote"),
  musicShareList: $("musicShareList"),
  musicShareCount: $("musicShareCount"),
  musicShareAll: $("musicShareAll"),
  musicShareNone: $("musicShareNone"),
  musicShareError: $("musicShareError"),
  musicShareSubmit: $("musicShareSubmit"),
  musicShareCancel: $("musicShareCancel"),
  musicShareClose: $("musicShareClose"),
  packAlbumDialog: $("packAlbumDialog"),
  packAlbumForm: $("packAlbumForm"),
  packAlbumInfo: $("packAlbumInfo"),
  packAlbumSelect: $("packAlbumSelect"),
  packAlbumNew: $("packAlbumNew"),
  packAlbumName: $("packAlbumName"),
  packAlbumArtist: $("packAlbumArtist"),
  packAlbumError: $("packAlbumError"),
  packAlbumSubmit: $("packAlbumSubmit"),
  packAlbumCancel: $("packAlbumCancel"),
  packAlbumClose: $("packAlbumClose"),
  wetransferDialog: $("wetransferDialog"),
  wetransferForm: $("wetransferForm"),
  wetransferEmail: $("wetransferEmail"),
  wetransferFile: $("wetransferFile"),
  wetransferError: $("wetransferError"),
  wetransferOpen: $("wetransferOpen"),
  wetransferClose: $("wetransferClose"),
  wetransferCancel: $("wetransferCancel"),
  musicShareEdit: $("musicShareEdit"),
  shareEditInput: $("shareEditInput"),
  drawerFav: $("drawerFav"),
  drawerClose: $("drawerClose"),
  playerBar: $("playerBar"),
  playerAudio: $("playerAudio"),
  playerTitle: $("playerTitle"),
  playerToggle: $("playerToggle"),
  playerToggleIcon: $("playerToggleIcon"),
  playerTrack: $("playerTrack"),
  playerFill: $("playerFill"),
  playerKnob: $("playerKnob"),
  playerTime: $("playerTime"),
  playerClose: $("playerClose"),
  settingsDialog: $("settingsDialog"),
  settingsForm: $("settingsForm"),
  settingsTitle: $("settingsTitle"),
  settingsTabs: $("settingsTabs"),
  setupIntro: $("setupIntro"),
  saveSettings: $("saveSettings"),
  rootsInput: $("rootsInput"),
  sampleRootsInput: $("sampleRootsInput"),
  mappingsInput: $("mappingsInput"),
  indexSamplesInput: $("indexSamplesInput"),
  autoPreviewInput: $("autoPreviewInput"),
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

/* De taal van de app voor datums: maanden in het Nederlands als de app dat is. */
function dateLocale() {
  return document.documentElement.lang === "nl" ? "nl-NL" : "en-GB";
}

function fmtDate(epoch) {
  if (!epoch) return "—";
  const date = new Date(epoch * 1000);
  const diff = (Date.now() - date.getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h`;
  if (diff < 7 * 86400) return `${Math.floor(diff / 86400)} d`;
  return date.toLocaleDateString(dateLocale(), { day: "numeric", month: "short", year: "numeric" });
}

function exactDate(epoch) {
  if (!epoch) return "";
  return new Date(epoch * 1000).toLocaleString(dateLocale(), {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function relPath(item) {
  if (!item.path || !item.root) return item.path || "";
  const base = item.root.endsWith("/") ? item.root : item.root + "/";
  return item.path.startsWith(base) ? item.path.slice(base.length) : item.path;
}

/* Ongedaan maken: de laatste actie (label, favoriet, bulk) kan 8 seconden
   lang terug, met de knop in de melding of met ⌘Z / Ctrl Z. */
const undo = { run: null, until: 0 };

function toastUndo(message, run) {
  toast(message);
  undo.run = run;
  undo.until = Date.now() + 8000;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "toast-undo";
  button.textContent = tr("Undo");
  button.addEventListener("click", runUndo);
  els.toast.append(" ", button);
  els.toast.classList.add("with-action");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(hideToast, 8000);
}

async function runUndo() {
  const run = undo.run;
  if (!run || Date.now() > undo.until) return false;
  undo.run = null;
  hideToast();
  try {
    await run();
    toast(tr("Undone."));
  } catch (error) {
    toast(error.message, "error");
  }
  return true;
}

function hideToast() {
  els.toast.className = "toast";
  setTimeout(() => { els.toast.hidden = true; }, 250);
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
    const error = new Error("No connection with DAWScanner — is the app still running?");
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
    const raw = (data && data.error) || `Server error (${response.status})`;
    // SQLite zegt "database is locked" als een scan de index even vasthoudt.
    // Dat is geen kapotte app; zeg wat er aan de hand is en dat het zo weer kan.
    const message = /database is locked/i.test(raw)
      ? "The index is busy with a scan. Try again in a moment."
      : raw;
    const error = new Error(message);
    error.status = response.status;
    error.detail = raw;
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

function queryParams(view = state.view) {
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
  if (state.kindFilter) params.set("kind", state.kindFilter);
  if (state.musicKey) params.set("key", state.musicKey);
  if (state.bpmMax) params.set("bpm_max", state.bpmMax);
  if (view === "favorites") params.set("favorite", "1");
  if (view === "missing" || state.missingOnly) params.set("missing", "1");
  if (state.collection) params.set("collection", state.collection);
  if (state.list) params.set("list", state.list);
  if (state.labelFilter) params.set("label", state.labelFilter);
  params.set("dedupe", "1");
  if (state.groupVersions) params.set("versions", "1");
  return params.toString();
}

async function loadProjects() {
  saveListState();
  if (state.view === "insights") {
    applyViewVisibility();
    return loadInsights();
  }
  if (state.view === "review") {
    applyViewVisibility();
    return;
  }
  if (state.view === "render") {
    applyViewVisibility();
    return loadStudio();
  }
  if (state.view === "releases") {
    applyViewVisibility();
    return loadReleases();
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
  if (state.view === "cleanup") {
    applyViewVisibility();
    return loadCleanup();
  }
  if (state.view === "relax") {
    applyViewVisibility();
    return;
  }
  if (state.view === "music") {
    applyViewVisibility();
    return loadMusicPage();
  }
  applyViewVisibility();
  try {
    const data = await api(`/api/projects?${queryParams()}`);
    state.items = data.items;
    state.total = data.total;
    state.suggestion = data.suggestion || "";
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

/* Vertaal tekst die in een onvertaald stuk staat (labelchips, het pad): de
   vertaler slaat die delen bewust over, omdat er namen van de gebruiker in staan. */
function tr(text) {
  return (window.dawscannerI18n && window.dawscannerI18n.t(text)) || text;
}

function labelChip(label, count, active) {
  return `<button type="button" class="label-chip${active ? " active" : ""}" data-drop-label="${label.id}" data-filter-label="${label.id}" style="--label-color:${label.color}" title="${esc(tr(`Drag here to assign “${label.name}” · click to filter`))}">
    <span class="label-dot"></span><span class="label-name-text">${esc(label.name)}</span><span class="label-count">${count}</span>
  </button>`;
}

function renderLabelbar() {
  if (!state.labels.length) {
    els.labelbar.innerHTML = "";
    els.labelbar.hidden = true;
    return;
  }
  // De labelbalk hoort bij de projectlijst. Staat er een eigen pagina open
  // (release-agenda, albums, inzicht…), dan hoort hij daar niet boven te
  // hangen; `tableShell` is op zo'n pagina verborgen.
  els.labelbar.hidden = els.tableShell.hidden;
  const chips = state.labels.map((label) =>
    labelChip(label, label.count || 0, state.labelFilter === String(label.id))
  );
  chips.push(`<button type="button" class="label-chip none${state.labelFilter === "none" ? " active" : ""}" data-drop-label="" data-filter-label="none" title="${esc(tr("Drag here to clear the label · click to show unjudged projects"))}">
    <span class="label-dot"></span><span class="label-name-text">${esc(tr("Unjudged"))}</span><span class="label-count">${state.unlabeled}</span>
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

/* ------------------------------------------------ zip versturen */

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
      <p class="drawer-empty">Tick what goes in the zip, then send it through WeTransfer. Someone with DAWScanner opens it with <b>⇣ Open received…</b> on the <b>Music</b> page and gets the project with its samples linked.</p>
      <div class="zip-choice">
        <label class="check"><input type="checkbox" data-zip-content="project" ${choice.project ? "checked" : ""}><span>The project file <small class="muted">(.${extension})</small></span></label>
        <label class="check"><input type="checkbox" data-zip-content="render" ${choice.render && render ? "checked" : ""} ${render ? "" : "disabled"}><span>The render <small class="muted">${render ? ".mp3/.wav" : "(none next to this project)"}</small></span></label>
        <label class="check"><input type="checkbox" data-zip-content="samples" ${choice.samples && samples ? "checked" : ""} ${samples ? "" : "disabled"}><span>Samples <small class="muted">(${samples} file${samples === 1 ? "" : "s"} the index found)</small></span></label>
      </div>
      <input type="text" class="zip-message" data-zip-message maxlength="2000" placeholder="A note for the receiver (optional)" value="${esc(state.zipMessage?.[project.id] || "")}">
      <div class="path-actions">
        <button type="button" class="btn btn-ghost btn-mini" data-action="zip" ${state.exportDir ? "" : "disabled"} title="${state.exportDir ? `Zip to ${esc(state.exportDir)}` : "Set an export folder in Settings first"}">Make ZIP</button>
        <button type="button" class="btn btn-primary btn-mini" data-action="wetransfer" title="Make the zip if needed, open WeTransfer in your browser and show the zip in the Finder">Send with WeTransfer</button>
      </div>
      ${state.exportDir ? "" : '<p class="hint">No export folder yet: <button type="button" class="link-btn" data-action="choose-export">choose one</button>; the zip lands there.</p>'}
      ${last ? `<div class="export-note" data-export-path="${esc(last.path)}" title="Right-click to show this zip in its folder">
        <span class="export-file">${esc(last.name)}</span>
        <span class="export-size">${fmtBytes(last.bytes)}${last.skipped.length ? ` · ${last.skipped.length} skipped` : ""}</span>
        <span class="export-dir" title="${esc(last.dir)}">${esc(last.dir)}</span>
        <button type="button" class="icon-btn" data-action="export-menu" title="Show in folder or copy the path" aria-label="More actions for the zip">⋯</button>
        <button type="button" class="icon-btn" data-action="open-export-folder" title="Open the folder containing the zip" aria-label="Open the folder containing the zip"><svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true" focusable="false"><path fill="currentColor" d="M1.5 3.5a1 1 0 0 1 1-1h3.6l1.4 1.5h5.5a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-10.5a1 1 0 0 1-1-1z"/></svg></button>
      </div>` : ""}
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
    openSettings("sharing", "exportDirInput");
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
      body: { contents, message: state.zipMessage[project.id] || "" },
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

/* WeTransfer heeft geen bruikbare API meer: DAWScanner maakt de zip (als die er
   nog niet is) en vraagt eerst naar het adres van de ontvanger. Dat adres gaat
   meteen naar WeTransfer's "Email to", en de zip staat in de Finder klaar om
   in de pagina te slepen. */
function openWeTransferDialog(path, name) {
  if (!path) {
    toast("There is no zip to send yet.", "error");
    return;
  }
  state.wetransfer = { path, name: name || path.split(/[\\/]/).pop() };
  els.wetransferFile.textContent = `${state.wetransfer.name} stays in your export folder and is selected in the Finder: drag it onto the WeTransfer page.`;
  els.wetransferError.hidden = true;
  els.wetransferError.textContent = "";
  // Meestal gaat het naar dezelfde persoon als de vorige keer.
  if (!els.wetransferEmail.value) els.wetransferEmail.value = state.sendEmail || "";
  els.wetransferOpen.disabled = false;
  if (!els.wetransferDialog.open) els.wetransferDialog.showModal();
  els.wetransferEmail.focus();
  els.wetransferEmail.select();
}

function closeWeTransferDialog() {
  state.wetransfer = null;
  if (els.wetransferDialog.open) els.wetransferDialog.close();
}

async function submitWeTransfer(event) {
  event.preventDefault();
  const target = state.wetransfer;
  if (!target) return;
  const email = els.wetransferEmail.value.trim();
  if (!EMAIL_LOOKS_OK.test(email)) {
    els.wetransferError.textContent = "That does not look like an email address.";
    els.wetransferError.hidden = false;
    els.wetransferEmail.focus();
    return;
  }
  els.wetransferOpen.disabled = true;
  els.wetransferError.hidden = true;
  try {
    const data = await api("/api/wetransfer", {
      method: "POST",
      body: { path: target.path, email },
    });
    closeWeTransferDialog();
    toast(data.filled
      ? "WeTransfer is open with the address in “Email to”; the zip is selected in the Finder."
      : "WeTransfer is open; the address is on your clipboard. The zip is selected in the Finder.");
  } catch (error) {
    els.wetransferError.textContent = error.message;
    els.wetransferError.hidden = false;
  } finally {
    els.wetransferOpen.disabled = false;
  }
}

function initWeTransferDialog() {
  els.wetransferForm.addEventListener("submit", submitWeTransfer);
  els.wetransferClose.addEventListener("click", closeWeTransferDialog);
  els.wetransferCancel.addEventListener("click", closeWeTransferDialog);
  els.wetransferDialog.addEventListener("close", () => { state.wetransfer = null; });
}

async function sendWithWeTransfer(button) {
  const project = state.drawerProject;
  if (!project) return;
  let last = lastExportFor(project);
  if (!last) {
    await makeZip(button);
    last = lastExportFor(project);
    if (!last) return;
  }
  openWeTransferDialog(last.path, last.name);
}

/* Rechtermuisknop op de zip: meteen naar de map of het pad kopiëren. Voor
   wie geen rechtermuisknop gebruikt staat er ook een klein ⋯-knopje bij. */
const exportMenu = { el: null, path: "" };

async function revealExport(path) {
  if (!path) return;
  try {
    await api("/api/export/reveal", { method: "POST", body: { path } });
  } catch (error) {
    toast(error.message, "error");
  }
}

function ensureExportMenu() {
  if (exportMenu.el) return exportMenu.el;
  const el = document.createElement("div");
  el.className = "export-menu";
  el.hidden = true;
  el.setAttribute("role", "menu");
  el.innerHTML = '<button type="button" role="menuitem" data-export-menu="reveal">Show in folder</button>'
    + '<button type="button" role="menuitem" data-export-menu="copy">Copy path</button>';
  el.addEventListener("click", async (event) => {
    const action = event.target.closest("[data-export-menu]")?.dataset.exportMenu;
    if (!action) return;
    const path = exportMenu.path;
    closeExportMenu();
    if (action === "copy") {
      try {
        await navigator.clipboard.writeText(path);
        toast("Path of the zip copied.");
      } catch {
        toast("Copying failed.", "error");
      }
      return;
    }
    if (action === "reveal") {
      await revealExport(path);
    }
  });
  document.body.appendChild(el);
  exportMenu.el = el;
  return el;
}

function closeExportMenu() {
  if (!exportMenu.el) return;
  exportMenu.el.hidden = true;
  exportMenu.path = "";
}

function openExportMenu(x, y, path) {
  if (!path) return;
  const el = ensureExportMenu();
  exportMenu.path = path;
  el.hidden = false;
  el.style.left = "0px";
  el.style.top = "0px";
  const rect = el.getBoundingClientRect();
  const left = Math.max(8, Math.min(x, window.innerWidth - rect.width - 8));
  const top = Math.max(8, Math.min(y, window.innerHeight - rect.height - 8));
  el.style.left = `${left}px`;
  el.style.top = `${top}px`;
  el.querySelector("button")?.focus();
}

document.addEventListener("pointerdown", (event) => {
  if (exportMenu.el && !exportMenu.el.hidden && !exportMenu.el.contains(event.target)) closeExportMenu();
}, true);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeExportMenu();
});
window.addEventListener("scroll", closeExportMenu, true);
window.addEventListener("resize", closeExportMenu);

/* ------------------------------------------------------- duplicate page */

const DUP_PAGE_SIZE = 20;
const VIEW_ORDER = ["all", "favorites", "folders", "albums", "missing", "audio", "relax"];
let lastVisibleView = null;

function stopViewSwipe() {
  const content = document.querySelector(".content");
  if (!content || typeof content.getAnimations !== "function") return;
  for (const animation of content.getAnimations()) animation.cancel();
}

function playViewSwipe(from, to) {
  if (from === to) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const content = document.querySelector(".content");
  if (!content || typeof content.animate !== "function") return;
  const fromIndex = Math.max(0, VIEW_ORDER.indexOf(from));
  const toIndex = Math.max(0, VIEW_ORDER.indexOf(to));
  const direction = toIndex >= fromIndex ? 1 : -1;
  stopViewSwipe();
  content.animate(
    [
      { opacity: 0.5, transform: `translateX(${direction * 16}px)` },
      { opacity: 1, transform: "translateX(0)" },
    ],
    { duration: 240, easing: "cubic-bezier(0.22, 0.61, 0.36, 1)" },
  );
}

function applyViewVisibility() {
  const showFolders = state.view === "folders";
  const showAlbums = state.view === "albums";
  const showAudio = state.view === "audio";
  const showCleanup = state.view === "cleanup";
  const showRelax = state.view === "relax";
  const showMusic = state.view === "music";
  const showInsights = state.view === "insights";
  const showReleases = state.view === "releases";
  const showRender = state.view === "render";
  const showSpatial = state.view === "spatial";
  const showReview = state.view === "review";
  // De hub is een vaste laag: een transform op .content zou hem tegen die laag
  // laten rekenen, dus hier nooit een wis-animatie laten doorlopen.
  if (showReview) stopViewSwipe();
  const showPage = showFolders || showAlbums || showAudio
    || showCleanup || showRelax || showMusic
    || showInsights || showReleases || showRender || showSpatial || showReview;
  // De review-pagina hangt aan de weergave, niet aan een laag over de lijst.
  els.reviewMode.hidden = !showReview;
  if (!showReview && review.open) {
    const audio = $("reviewAudio");
    if (audio) audio.pause();
    stopProjectPlayer();
    review.open = false;
    review.busy = false;
  }
  els.insightsPage.hidden = !showInsights;
  const renderPage = document.getElementById("renderPage");
  if (renderPage) renderPage.hidden = !showRender;
  if (!showRender) stopStudioPreview();
  els.releasesPage.hidden = !showReleases;
  els.musicPage.hidden = !showMusic;
  // De 3D-wand is een eigen weergave van dezelfde bibliotheek: het nummer
  // dat daar speelt mag niet stoppen zodra de muziekpagina uit beeld gaat.
  if (!showMusic && !showSpatial) stopMusicPlayback();
  if (els.spatialPage) els.spatialPage.hidden = !showSpatial;
  if (showSpatial) scheduleSpatialMount();
  else unmountSpatialView();
  els.foldersPage.hidden = !showFolders;
  els.albumsPage.hidden = !showAlbums;
  els.audioPage.hidden = !showAudio;
  els.cleanupPage.hidden = !showCleanup;
  els.relaxPage.hidden = !showRelax;
  els.tableShell.hidden = showPage;
  els.mainPager.hidden = showPage;
  els.labelbar.hidden = showPage || !state.labels.length;
  els.reviewBtn.hidden = showPage;
  els.samplesBtn.hidden = state.view !== "missing";
  // Elke aparte pagina heeft een eigen kop met samenvatting en terugknop; de
  // lijstbalk erboven zou die herhalen en de kop per pagina laten verspringen.
  els.resultbar.hidden = showPage;
  if (showPage) els.bulkBar.hidden = true;
  renderInboxChrome();
  if (lastVisibleView === null) {
    lastVisibleView = state.view;
  } else if (lastVisibleView !== state.view) {
    if (lastVisibleView === "review" || state.view === "review") stopViewSwipe();
    else playViewSwipe(lastVisibleView, state.view);
    lastVisibleView = state.view;
  }
}

/* ----------------------------------------------------------- insights */

function insightBars(rows, labelOf, valueOf, hintOf = null) {
  const max = rows.reduce((top, row) => Math.max(top, valueOf(row)), 0);
  return rows.map((row) => {
    const value = valueOf(row);
    const width = max ? Math.max(2, Math.round((value / max) * 100)) : 0;
    const hint = hintOf ? hintOf(row) : labelOf(row);
    return `<li class="insight-bar" title="${esc(hint)}">
      <span class="insight-label">${esc(labelOf(row))}</span>
      <span class="insight-track"><i style="width:${width}%"></i></span>
      <span class="insight-value">${value.toLocaleString()}</span>
    </li>`;
  }).join("");
}

function insightCard(title, body, extra = "") {
  return `<section class="insight-card${extra ? ` ${extra}` : ""}"><h2>${esc(title)}</h2>${body}</section>`;
}

function insightsHtml(data) {
  const share = data.projects ? Math.round((data.with_render / data.projects) * 100) : 0;
  const judged = data.projects ? Math.round((data.judged / data.projects) * 100) : 0;
  const numbers = `
    <div class="insight-numbers">
      <div><strong>${data.projects.toLocaleString()}</strong><span>projects</span></div>
      <div><strong>${data.unique.toLocaleString()}</strong><span>unique files</span></div>
      <div><strong>${share}%</strong><span>has audio</span></div>
      <div><strong>${judged}%</strong><span>judged</span></div>
      <div><strong>${data.favorites.toLocaleString()}</strong><span>favorites</span></div>
      <div><strong>${data.plays.toLocaleString()}</strong><span>plays</span></div>
      <div><strong>${fmtBytes(data.audio_size)}</strong><span>${data.audio_files.toLocaleString()} audio files</span></div>
      <div><strong>${data.with_missing.toLocaleString()}</strong><span>with missing samples</span></div>
    </div>`;
  const kinds = Object.entries(data.kinds || {}).map(([kind, count]) =>
    `<span class="badge plain">${esc(kind === "logic" ? "Logic Pro" : "FL Studio")}: ${count}</span>`).join(" ");
  const bpm = data.bpm.length
    ? `<ul class="insight-bars">${insightBars(data.bpm, (row) => `${row.bpm} BPM`, (row) => row.count)}</ul>`
    : '<p class="drawer-empty">No tempo read yet.</p>';
  const keyRows = data.keys || [];
  const keyList = keyRows.length
    ? `<ul class="insight-bars">${insightBars(keyRows, (row) => shortKey(row.key), (row) => row.count)}</ul>`
    : '<p class="drawer-empty">No keys found yet. Find keys reads them from your renders.</p>';
  const months = data.months.length
    ? `<ul class="insight-bars">${insightBars(data.months, (row) => row.month, (row) => row.count)}</ul>`
    : '<p class="drawer-empty">No dates yet.</p>';
  const labels = data.labels.length
    ? `<ul class="insight-bars">${insightBars(data.labels, (row) => row.name, (row) => row.count)}</ul>`
    : '<p class="drawer-empty">No labels yet.</p>';
  const tags = data.tags.length
    ? `<div class="tag-list">${data.tags.map((row) => `<span class="badge plain">${esc(row.tag)} <b>${row.count}</b></span>`).join(" ")}</div>`
    : '<p class="drawer-empty">No tags yet. Add them in a project\'s panel.</p>';
  const missing = data.missing_samples.length
    ? `<ul class="insight-list">${data.missing_samples.map((row) => `<li title="${esc(row.name)}"><span class="insight-label">${esc(row.name.split(/[\\/]/).pop())}</span><span class="insight-value">${row.count}</span></li>`).join("")}</ul>`
    : '<p class="drawer-empty">Every sample was found.</p>';
  const folders = data.folders.length
    ? `<ul class="insight-list">${data.folders.map((row) => `<li title="${esc(row.path)}"><span class="insight-label">${esc(row.path.split("/").pop() || row.path)}</span><span class="insight-value">${fmtBytes(row.size)}</span></li>`).join("")}</ul>`
    : '<p class="drawer-empty">No folders measured yet.</p>';
  return `
    ${insightCard("The library in numbers", numbers, "wide")}
    <p class="insight-kinds">${kinds}</p>
    ${insightCard("Tempo", bpm)}
    ${insightCard("Key", keyList)}
    ${insightCard("Per month", months)}
    ${insightCard("Labels", labels)}
    ${insightCard("Tags", tags)}
    ${insightCard("Missing samples", missing)}
    ${insightCard("Biggest folders", folders)}`;
}

async function loadInsights() {
  pollKeys();
  els.insightsBody.innerHTML = '<p class="muted">Reading the index…</p>';
  try {
    const data = await api("/api/insights");
    if (state.view !== "insights") return;
    els.insightsBody.innerHTML = insightsHtml(data);
  } catch (error) {
    els.insightsBody.innerHTML = `<p class="drawer-empty">${esc(error.message)}</p>`;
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
  // Nog niet gemeten: geen "0 B" tonen alsof de map leeg is.
  const measured = Boolean(state.folderSummary && state.folderSummary.measured);
  const size = (bytes) => (measured ? fmtBytes(bytes) : "—");
  els.folderList.innerHTML = folders.map((folder) => {
    const percent = Math.max(1.5, Math.round((folder.size / largest) * 100));
    return `<article class="folder-card" draggable="true" data-folder-card="${esc(folder.path)}" data-count="${folder.projects}" tabindex="0" title="Drag to a label to categorise all ${folder.projects} projects">
      <div class="folder-main">
        <div class="folder-title"><span class="folder-ico">▤</span><strong>${esc(folder.name)}</strong><span class="folder-rel" title="${esc(folder.path)}">${esc(folder.rel)}</span></div>
        <div class="folder-meta">${folder.projects} project${folder.projects === 1 ? "" : "s"} · ${folder.unique} unique · ${folder.files} files · ${fmtDate(folder.mtime)}</div>
        <div class="folder-labels">${folderLabelDots(folder)}</div>
      </div>
      <div class="folder-size">
        <strong title="${measured ? "" : esc(tr("Not measured yet: click Measure sizes"))}">${size(folder.size)}</strong>
        <span>${size(folder.audio_size)} audio${folder.audio_files ? ` · ${folder.audio_files} file${folder.audio_files === 1 ? "" : "s"}` : ""}</span>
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
    ? (summary.measured
      ? `${summary.folders} project folders · ${summary.projects} projects · ${fmtBytes(summary.bytes)} total · ${fmtBytes(summary.audio_bytes)} audio.`
      : `${summary.folders} project folders · ${summary.projects} projects · sizes not measured yet.`)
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
    // Een map met één project is geen album; die komen er alleen bij als je dat aanzet.
    if (!state.albumSingles) params.set("min_tracks", "2");
    const data = await api(`/api/albums?${params.toString()}`);
    state.albums = data.items;
    state.albumTotal = data.total;
    state.albumSummary = data.summary;
    els.countAlbums.textContent = data.total ? String(data.total) : "";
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
      : state.albumSummary && state.albumSummary.hidden
        ? `<strong>No folder with two or more projects</strong><p>${state.albumSummary.hidden.toLocaleString()} folders hold one project each. <button type="button" class="link-btn" data-album-singles>Show them anyway</button></p>`
        : "<strong>No albums yet</strong><p>Scan your project folders; every folder with two or more projects shows up here as an album.</p>";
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

/* Versie, systeem en de laatste logregels: wat je meestuurt bij een fout. */
function saveSupportReport() {
  const link = document.createElement("a");
  link.href = "/api/diagnostics/report";
  link.download = "";
  document.body.appendChild(link);
  link.click();
  link.remove();
  toast("Support report downloaded.");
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
    ? `${summary.matching} visible · ${summary.known} with a length · ${summary.unknown} without a readable length${summary.scanned_at ? ` · ${tr("scanned")} ${fmtDate(summary.scanned_at)}` : ""}`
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

const SOUND_PAGE_SIZE = 1000;

const SOUNDS_HINT = "Make a folder in your library whose name starts with a ? — for example ?kick or ?808 bass. The text after the question mark is the search term; DAWScanner looks for it in every indexed mp3 and wav file. Then click Find new folders.";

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
    const loaded = Boolean(state.soundFull[entry.term]);
    const remaining = entry.total - items.length;
    const label = loaded
      ? `Show ${Math.min(SOUND_PAGE_SIZE, remaining)} more (${items.length} of ${entry.total})`
      : `Show all ${entry.total}`;
    const more = remaining > 0
      ? `<button type="button" class="btn btn-ghost btn-mini" data-sound-more="${esc(entry.term)}">${esc(label)}</button>`
      : "";
    return `<article class="sound-card">
      <header class="sound-head">
        <div>
          <strong class="sound-term">?${esc(entry.term)}</strong>
          <span class="muted small">${entry.total} match${entry.total === 1 ? "" : "es"}</span>
          <span class="sound-dir" title="${esc(entry.dir)}">${esc(entry.dir)}</span>
        </div>
        ${more}
      </header>
      <div class="sound-rows">${rows}</div>
    </article>`;
  }).join("");
}

async function loadSoundMatches(term, button = null) {
  const loaded = state.soundFull[term] || [];
  // De eerste klik vervangt de preview door de eerste duizend; elke volgende
  // klik haalt de volgende duizend op. Zo is er geen plafond meer bij 200.
  const page = Math.floor(loaded.length / SOUND_PAGE_SIZE);
  const original = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = "Loading…";
  }
  try {
    const data = await api(`/api/sounds/matches?term=${encodeURIComponent(term)}`
      + `&page=${page}&page_size=${SOUND_PAGE_SIZE}`);
    state.soundFull[term] = loaded.concat(data.items || []);
    renderSounds();
  } catch (error) {
    toast(error.message, "error");
    if (button) {
      button.disabled = false;
      button.textContent = original;
    }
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

/* --------------------------------------------------------- maintenance */

function maintenanceAction(label, action, attrs = "") {
  return `<button type="button" class="btn btn-ghost btn-mini" data-maint-action="${action}" ${attrs}>${esc(label)}</button>`;
}

function maintenanceRow(title, meta, path, action = "", staticTitle = false) {
  return `<article class="maint-row">
    <div class="maint-main">
      <strong class="maint-name${staticTitle ? " maint-static" : ""}">${esc(title)}</strong>
      <span class="muted small">${esc(meta)}</span>
    </div>
    <span class="maint-path" title="${esc(path)}">${esc(path)}</span>
    <span class="maint-row-action">${action}</span>
  </article>`;
}

const MAINTENANCE_ROW_LIMIT = 250;

function maintenanceLimited(items) {
  const shown = items.slice(0, MAINTENANCE_ROW_LIMIT);
  const extra = items.length > shown.length
    ? `<p class="muted small maint-more">Showing the first ${shown.length} of ${items.length}. The card's fix still handles all of them.</p>`
    : "";
  return { items: shown, extra };
}

function maintenanceSection(title, hint, rows, action = "", extra = "") {
  if (!rows.length) return "";
  return `<section class="maint-card">
    <header class="maint-card-head">
      <div><h2>${title}</h2><p class="muted small">${hint}</p></div>
      ${action}
    </header>
    ${extra}
    <div class="maint-list">${rows.join("")}</div>
  </section>`;
}

function maintenanceInfoCard(title, body, action = "", tone = "") {
  return `<section class="maint-card${tone ? ` ${tone}` : ""}">
    <header class="maint-card-head"><div><h2>${title}</h2><p class="muted small">${body}</p></div>${action}</header>
  </section>`;
}

function renderMaintenance() {
  const data = state.maintenance;
  const running = Boolean(data && data.running);
  const report = (data && data.report) || null;
  const counts = (report && report.counts) || null;
  const total = counts ? counts.total : 0;
  if (els.countMaint) els.countMaint.textContent = total ? String(total) : "";
  els.maintenanceCheckBtn.disabled = running;
  els.maintenanceCheckBtn.textContent = running ? "Checking…" : "Check again";
  els.maintenanceProgress.hidden = !running;
  if (running) {
    const progress = data.progress || {};
    const done = progress.done || 0;
    const all = progress.total || 0;
    els.maintenanceFill.style.width = all ? `${Math.max(3, Math.round((done / all) * 100))}%` : "3%";
    els.maintenancePhase.textContent = all
      ? `${done} / ${all} · ${progress.phase === "samples" ? "sample paths" : "projects"}`
      : "Reading the index…";
  }

  if (data && data.error) {
    els.maintenanceSummary.textContent = "The check could not finish.";
    els.maintenanceStats.hidden = true;
    els.maintenanceSections.innerHTML = "";
    els.maintenanceEmpty.hidden = false;
    els.maintenanceEmpty.innerHTML = `<strong>The index could not be checked</strong><p>${esc(data.error)}</p>`;
    return;
  }
  if (running || !report) {
    els.maintenanceSummary.textContent = running
      ? "Comparing the index with the disk. Nothing is changed while the check runs."
      : "The index checked against the disk: missing projects, broken renders, stale sample and plugin paths, the export folder and the trash.";
    els.maintenanceStats.hidden = true;
    els.maintenanceSections.innerHTML = "";
    els.maintenanceEmpty.hidden = !running;
    if (running) els.maintenanceEmpty.innerHTML = `<strong>Checking…</strong><p>Projects and sample paths are compared one by one.</p>`;
    return;
  }

  const offlineCount = report.offline_roots.length;
  if (total) {
    els.maintenanceSummary.textContent = `${countLabel(total, "thing needs", "things need")} attention. Every fix below changes only the index or the settings.`;
  } else if (offlineCount) {
    els.maintenanceSummary.textContent = `${countLabel(offlineCount, "folder is", "folders are")} offline. Nothing there is changed; reconnect the disk and check again.`;
  } else {
    els.maintenanceSummary.textContent = "Everything in the index matches the disk.";
  }
  const stats = [];
  if (counts.projects) stats.push(cleanupStatHtml(counts.projects === 1 ? "missing project" : "missing projects", counts.projects, "warn"));
  if (counts.renders) stats.push(cleanupStatHtml(counts.renders === 1 ? "broken render" : "broken renders", counts.renders, "warn"));
  if (counts.samples) stats.push(cleanupStatHtml(counts.samples === 1 ? "stale sample path" : "stale sample paths", counts.samples, "warn"));
  if (counts.settings) stats.push(cleanupStatHtml(counts.settings === 1 ? "missing folder" : "missing folders", counts.settings, "warn"));
  if (counts.export) stats.push(cleanupStatHtml("export folder", "1", "warn"));
  if (counts.trash) stats.push(cleanupStatHtml("trash entries", counts.trash, "warn"));
  if (offlineCount) {
    stats.push(cleanupStatHtml(offlineCount === 1 ? "folder offline" : "folders offline", offlineCount));
  }
  stats.push(`<span class="cleanup-stat muted" title="${esc(exactDate(report.checked_at))}">Checked ${fmtDate(report.checked_at)} · ${report.duration}s</span>`);
  els.maintenanceStats.innerHTML = stats.join("");
  els.maintenanceStats.hidden = false;

  const sections = [];
  if (report.offline_roots.length) {
    const rows = report.offline_roots.map((root) => maintenanceRow(
      root.kind === "projects" ? "Project folder" : root.kind === "plugins" ? "Plugin folder" : root.kind === "renders" ? "Render folder" : "Sample folder",
      root.kind === "projects"
        ? `${countLabel(root.projects || 0, "project", "projects")} in the index · reconnect the disk and check again`
        : "Reconnect the disk and check again",
      root.path, "", true,
    ));
    sections.push(maintenanceSection(
      "Unreachable folders",
      "These folders are not on the disk right now. DAWScanner leaves everything that lives there alone; nothing is counted as missing and nothing can be forgotten.",
      rows,
    ));
  }
  if (report.projects.length) {
    const view = maintenanceLimited(report.projects);
    const rows = view.items.map((item) => maintenanceRow(
      item.title,
      `${String(item.kind || "flp").toUpperCase()} · still in the index, no longer on the disk`,
      item.path,
      maintenanceAction("Forget", "forget_projects", `data-maint-ids="${item.id}"`),
    ));
    const all = maintenanceAction(`Forget all ${report.projects.length}`, "forget_projects", 'data-maint-all="1"');
    sections.push(maintenanceSection(
      "Projects that are gone",
      "The index still points at these files, but the disk does not have them. Forgetting removes only the index row and its samples; nothing on disk is touched.",
      rows, all, view.extra,
    ));
  }
  if (report.renders.length) {
    const view = maintenanceLimited(report.renders);
    const rows = view.items.map((item) => maintenanceRow(
      item.title,
      `${item.field === "linked_render" ? "Linked render" : "Project render"} · ${item.reason}`,
      item.path,
      maintenanceAction("Unlink", "unlink_renders", `data-maint-ids="${item.project_id}"`),
    ));
    const projectIds = [...new Set(report.renders.map((item) => item.project_id))];
    const all = maintenanceAction(`Unlink all ${projectIds.length}`, "unlink_renders", 'data-maint-all="1"');
    sections.push(maintenanceSection(
      "Broken render links",
      "The render this project points at is missing, empty or unreadable. Unlinking only clears that pointer; the project and any files stay where they are.",
      rows, all, view.extra,
    ));
  }
  if (report.sample_paths.length) {
    const view = maintenanceLimited(report.sample_paths);
    const rows = view.items.map((item) => maintenanceRow(
      item.name || osBase(item.path),
      `${countLabel(item.projects, "project still points", "projects still point")} here · the file is gone`,
      item.path,
      maintenanceAction("Mark missing", "mark_sample_paths_missing", `data-maint-path-id="${item.path_id}"`),
    ));
    const all = maintenanceAction(`Mark all ${report.sample_paths.length} missing`, "mark_sample_paths_missing", 'data-maint-all="1"');
    sections.push(maintenanceSection(
      "Sample paths that expired",
      "These resolved sample files are gone. Marking them missing clears the broken path and lets \"Fix samples\" look for them again; the sample names stay in the index.",
      rows, all, view.extra,
    ));
  }
  for (const [key, title, hint] of [
    ["sample_roots", "Missing sample folders", "These folders in Settings are gone. Removing them from the settings does not touch any file; reconnect the disk instead if it is only unplugged."],
    ["plugin_dirs", "Missing plugin folders", "These plugin folders in Settings are gone. Removing them from the settings does not uninstall or delete any plugin."],
  ]) {
    const items = report.settings_paths.filter((item) => item.key === key);
    if (!items.length) continue;
    const view = maintenanceLimited(items);
    const rows = view.items.map((item) => maintenanceRow(
      item.label, "Configured in Settings · not on the disk", item.path,
      maintenanceAction("Remove from settings", "remove_setting_paths",
        `data-maint-key="${key}" data-maint-path="${esc(item.path)}"`), true,
    ));
    const all = maintenanceAction(`Remove all ${items.length}`, "remove_setting_paths",
      `data-maint-key="${key}" data-maint-all="1"`);
    sections.push(maintenanceSection(title, hint, rows, all, view.extra));
  }
  const exportState = report.export || {};
  if (exportState.state !== "ok") {
    let title = "Export folder";
    let body = "";
    let action = "";
    if (exportState.state === "unset") {
      body = "No export folder is chosen yet. Choose one in Settings to export renders and audio there.";
      action = `<button type="button" class="btn btn-ghost btn-mini" data-maint-settings="1">Open settings</button>`;
    } else if (exportState.state === "missing" && exportState.creatable) {
      body = `The export folder is gone: ${esc(exportState.path)}. It can be created again; nothing else is created.`;
      action = maintenanceAction("Create folder", "create_export_dir");
    } else if (exportState.state === "missing") {
      body = `The export folder is gone and the folder above it is not reachable or writable: ${esc(exportState.path)}. Reconnect the disk or choose another folder in Settings.`;
      action = `<button type="button" class="btn btn-ghost btn-mini" data-maint-settings="1">Open settings</button>`;
    } else if (exportState.state === "not_a_folder") {
      body = `The export path is not a folder: ${esc(exportState.path)}. Choose another folder in Settings.`;
      action = `<button type="button" class="btn btn-ghost btn-mini" data-maint-settings="1">Open settings</button>`;
    } else if (exportState.state === "read_only") {
      body = `The export folder cannot be written to: ${esc(exportState.path)}. Choose another folder in Settings or fix its permissions.`;
      action = `<button type="button" class="btn btn-ghost btn-mini" data-maint-settings="1">Open settings</button>`;
    }
    if (body) sections.push(maintenanceInfoCard(title, body, action, "warn"));
  }

  const trash = report.trash || {};
  const trashTotals = trash.totals || { files: 0, bytes: 0, batches: 0 };
  const trashIssues = (trash.broken || []).length + (trash.skipped || []).length
    + (trash.empty || []).length + (trash.orphans || []).length;
  if (trashIssues || trashTotals.files) {
    const details = [];
    if ((trash.broken || []).length) details.push(`${countLabel(trash.broken.length, "trash file is", "trash files are")} gone from the trash`);
    if ((trash.skipped || []).length) details.push(`${countLabel(trash.skipped.length, "file", "files")} no longer at the original path`);
    if ((trash.empty || []).length) details.push(`${countLabel(trash.empty.length, "empty round", "empty rounds")}`);
    if ((trash.orphans || []).length) details.push(`${countLabel(trash.orphans.length, "folder without a manifest", "folders without a manifest")} (left alone)`);
    const info = details.length ? `${details.join(" · ")}.` : `${countLabel(trashTotals.files, "file", "files")} · ${fmtBytes(trashTotals.bytes)} in the trash.`;
    const actions = [];
    if ((trash.broken || []).length || (trash.skipped || []).length || (trash.empty || []).length) {
      actions.push(maintenanceAction("Clean up broken entries", "clean_trash"));
    }
    actions.push(`<button type="button" class="btn btn-ghost btn-mini" data-maint-goto="cleanup">Open the trash</button>`);
    sections.push(maintenanceInfoCard("Trash", info, `<span class="maint-actions">${actions.join("")}</span>`));
  }

  els.maintenanceSections.innerHTML = sections.join("");
  const clean = !sections.length && !total && !offlineCount;
  els.maintenanceEmpty.hidden = !clean;
  if (clean) {
    els.maintenanceEmpty.innerHTML = `<strong>Everything matches the disk</strong><p>No missing projects, broken renders or expired sample paths. The export folder is ready and the trash holds nothing.</p>`;
  }
}

async function loadMaintenance() {
  try {
    const data = await api("/api/maintenance");
    state.maintenance = data;
    renderMaintenance();
    clearTimeout(state.maintenanceTimer);
    if (data.running) {
      state.maintenanceTimer = setTimeout(() => {
        if (state.view === "maintenance") loadMaintenance();
      }, 500);
      return;
    }
    const stale = !data.report || !data.checked_at
      || (Date.now() / 1000 - data.checked_at > 300);
    if (!data.error && stale) startMaintenance();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function startMaintenance() {
  try {
    await api("/api/maintenance/check", { method: "POST", body: {} });
    loadMaintenance();
  } catch (error) {
    toast(error.message, "error");
  }
}

function maintenanceResultMessage(result) {
  if (result.action === "forget_projects") {
    return `${countLabel(result.removed, "project", "projects")} forgotten${result.skipped ? ` · ${result.skipped} skipped` : ""} — checking again…`;
  }
  if (result.action === "unlink_renders") {
    return `${countLabel(result.fields || result.unlinked, "render link", "render links")} unlinked — checking again…`;
  }
  if (result.action === "mark_sample_paths_missing") {
    return `${countLabel(result.samples, "sample", "samples")} marked missing — checking again…`;
  }
  if (result.action === "remove_setting_paths") {
    return `${countLabel(result.removed, "folder", "folders")} removed from the settings — checking again…`;
  }
  if (result.action === "create_export_dir") {
    return result.created ? "Export folder created — checking again…" : "The export folder already exists.";
  }
  if (result.action === "clean_trash") {
    const cleaned = (result.forgotten || 0) + (result.tidied || 0);
    if (cleaned) {
      return `${countLabel(cleaned, "trash entry", "trash entries")} cleaned up — checking again…`;
    }
    return `${countLabel(result.batches_removed || 0, "empty trash round", "empty trash rounds")} cleaned up — checking again…`;
  }
  return "Repair done — checking again…";
}

async function repairMaintenance(action, dataset) {
  const report = (state.maintenance && state.maintenance.report) || null;
  if (!report) return;
  const body = { action };
  let question = "";
  if (action === "forget_projects") {
    const ids = dataset.maintAll ? report.projects.map((item) => item.id) : [Number(dataset.maintIds)];
    body.ids = ids;
    question = `Forget ${countLabel(ids.length, "project", "projects")}? Only the index rows disappear; nothing on disk is moved or deleted.`;
  } else if (action === "unlink_renders") {
    const ids = dataset.maintAll
      ? [...new Set(report.renders.map((item) => item.project_id))]
      : [Number(dataset.maintIds)];
    body.ids = ids;
    question = `Unlink the broken render of ${countLabel(ids.length, "project", "projects")}? Only the pointer is cleared; files stay where they are.`;
  } else if (action === "mark_sample_paths_missing") {
    const ids = dataset.maintAll
      ? report.sample_paths.map((item) => item.path_id)
      : [Number(dataset.maintPathId)];
    body.path_ids = ids;
    question = `Mark ${countLabel(ids.length, "expired sample path", "expired sample paths")} missing? The sample names stay in the index; only the broken path is cleared.`;
  } else if (action === "remove_setting_paths") {
    const key = dataset.maintKey;
    body.key = key;
    body.paths = dataset.maintAll
      ? report.settings_paths.filter((item) => item.key === key).map((item) => item.path)
      : [dataset.maintPath];
    question = `Remove ${countLabel(body.paths.length, "folder", "folders")} from the settings? No files or plugins are deleted.`;
  } else if (action === "create_export_dir") {
    question = `Create the export folder at ${report.export.path}?`;
  } else if (action === "clean_trash") {
    question = "Clean up the trash administration? Only manifests of files that are already gone and empty folders are removed; existing trash files stay.";
  }
  if (!question || !confirm(question)) return;
  try {
    const result = await api("/api/maintenance/repair", { method: "POST", body });
    toast(maintenanceResultMessage(result));
    startMaintenance();
  } catch (error) {
    toast(error.message, "error");
  }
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

const RELAX_AUTO_KEY = "dawscanner.relaxAuto";
const RELAX_EQ_KEY = "dawscanner.relaxEq";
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
    stopRelax("I found no playable projects in your index. FLPs need samples; Logic projects need their audio files.");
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
    // Een bounce is de echte mix; die gaat voor de tijdlijn zonder volumes.
    const files = await bundleAudioFiles(project.id);
    if (!relax.active || token !== relax.token) return;
    const bounce = files.find((file) => file.kind === "bounce");
    if (bounce) {
      setRelaxHint(`No render; playing the bounce “${bounce.name}”.`);
      playRelaxAudio(bounce.url, token, "Bounce", bounce.name);
      return;
    }
  }

  setRelaxHint(project.kind === "logic" ? "Loading the Logic timeline…" : "Loading the FL timeline…");
  await loadProjectPlayer(
    project.id,
    els.relaxPlayer,
    () => relax.active && relax.project?.id === project.id && token === relax.token,
    { lazy: false, renderNow: true },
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
  if (project.kind === "logic") {
    const files = await bundleAudioFiles(project.id);
    if (!relax.active || token !== relax.token) return;
    if (files.length) {
      setRelaxHint(`Nothing on the timeline could be played; playing “${files[0].name}” from the bundle.`);
      playRelaxAudio(files[0].url, token, "Bundle audio", files[0].name);
      return;
    }
    skipRelaxTrack(token, "No playable audio in this Logic project; next…");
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
      stopRelax("No playable projects found. FLPs need samples; Logic projects need their audio files.");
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
  document.body.classList.add("relax-playing");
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
  document.body.classList.remove("relax-playing");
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
  els.dupGroups.innerHTML = groups.map((group, index) => {
    const rows = [group.keep, ...group.copies].filter(Boolean);
    return `<article class="dup-group">
      <header class="dup-group-head">
        <span class="badge dup">${group.count}× the same file</span>
        <span class="muted">${fmtBytes(group.size)} per copy · ${fmtBytes(group.wasted)} wasted</span>
        ${group.copies.length ? `<button type="button" class="btn btn-ghost btn-mini" data-dup-trash="${index}" title="Move the other copies to the trash, with a manifest so you can put them back">Move copies to trash</button>` : ""}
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
  state.shareName = data.share_name || "";
  state.sendEmail = data.send_email || "";
  state.shareAllowEdit = Boolean(data.share_allow_edit);
  state.tourDone = Boolean(data.tour_done);
  state.manualFavorites = Array.isArray(data.manual_favorites) ? data.manual_favorites : [];
  state.renderDest = data.render_dest || "";
  state.renderSkipTracks = Array.isArray(data.render_skip_tracks) ? data.render_skip_tracks : [];
  state.renderDir = data.render_dir || "";
  state.language = data.language || "";
  state.sampleRoots = data.sample_roots;
  state.pluginDirs = data.plugin_dirs || [];
  state.mappings = data.mappings;
  state.indexSamples = data.index_samples;
  state.autoPreview = data.auto_preview !== false;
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
  state.musicCounts = data.music || { albums: 0, tracks: 0 };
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
      // De lijst op de pagina is nu oud: een scan die net klaar is hoort meteen
      // zichtbaar te worden, ook als de schuif nog focus heeft.
      if (state.view === "audio") loadAudio();
    } else if (data.scan.kind === "compact") {
      toast(compactMessage(data.scan));
      renderIndexInfo();
      if (state.view === "folders") loadFolders();
    } else if (data.scan.kind === "queries") {
      const count = data.scan.projects_seen || 0;
      toast(`Search folders — ${count} found`);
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
  if (els.countDup) els.countDup.textContent = stats.duplicate_groups ?? stats.duplicates;
  els.countAudio.textContent = state.audio && state.audio.total ? state.audio.total : "";
  const soundTerms = state.sounds && state.sounds.terms ? state.sounds.terms.length : 0;
  if (els.countSounds) els.countSounds.textContent = soundTerms ? String(soundTerms) : "";
  els.countAlbums.textContent = state.facets && state.facets.albums ? state.facets.albums : "";
  if (els.countMusic) {
    els.countMusic.textContent = state.musicCounts && state.musicCounts.albums
      ? state.musicCounts.albums : "";
  }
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

function confirmRemove(button) {
  if (button.dataset.armed === "1") {
    delete button.dataset.armed;
    if (button.dataset.armedLabel) button.textContent = button.dataset.armedLabel;
    button.classList.remove("armed");
    return true;
  }
  button.dataset.armed = "1";
  button.dataset.armedLabel = button.textContent;
  button.textContent = "Sure?";
  button.classList.add("armed");
  setTimeout(() => {
    if (!button.isConnected || button.dataset.armed !== "1") return;
    delete button.dataset.armed;
    if (button.dataset.armedLabel) button.textContent = button.dataset.armedLabel;
    button.classList.remove("armed");
  }, 4000);
  return false;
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
  // Eén regel per rij: twee namen en een teller, zodat alle rijen even hoog zijn.
  const shown = plugins.slice(0, 2);
  const rest = plugins.length - shown.length;
  return shown.map((name) => `<span class="plugin-chip" title="${esc(name)}">${esc(name)}</span>`).join("")
    + (rest > 0 ? `<span class="plugin-chip more" title="${esc(plugins.slice(2).join(", "))}">+${rest}</span>` : "");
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
  fitColumns();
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
  // Een nieuwe kolom (zoals Key) komt op zijn eigen plek, niet achteraan.
  for (const [index, key] of known.entries()) {
    if (result.some((column) => column.key === key)) continue;
    const before = known.slice(0, index).reverse().find((other) => result.some((column) => column.key === other));
    const at = before ? result.findIndex((column) => column.key === before) + 1 : 0;
    result.splice(at, 0, { key, visible: true });
  }
  const name = result.find((column) => column.key === "name");
  if (name) name.visible = true;
  return result;
}

function loadAutosavePref() {
  // Standaard aan: autosaves en "(overwritten at …)"-kopieën verdringen anders
  // de echte projecten bovenaan de lijst. Wie ze wil zien zet de knop uit.
  try {
    return localStorage.getItem(AUTOSAVE_KEY) !== "0";
  } catch {
    return true;
  }
}

function loadVersionsPref() {
  // Standaard aan: één rij per nummer, de andere versies eronder.
  try {
    return localStorage.getItem(VERSIONS_KEY) !== "0";
  } catch {
    return true;
  }
}

function renderVersionsBtn() {
  const button = document.getElementById("versionsBtn");
  if (!button) return;
  button.setAttribute("aria-pressed", state.groupVersions ? "true" : "false");
  button.innerHTML = `<span class="switch" aria-hidden="true"></span>${esc(tr("Group versions"))}`;
}

function loadGroupPref() {
  try {
    return localStorage.getItem(GROUP_KEY) === "1";
  } catch {
    return false;
  }
}

function renderAutosaveBtn() {
  // Een schakelaar: de tekst blijft gelijk, het bolletje laat de stand zien.
  els.autosaveBtn.setAttribute("aria-pressed", state.hideAutosaves ? "false" : "true");
  els.autosaveBtn.innerHTML = '<span class="switch" aria-hidden="true"></span>Show autosaves';
  els.autosaveBtn.title = state.hideAutosaves
    ? "Autosaves (Backup folders and “(autosaved …)” files) are left out of the list; switch on to see them"
    : "Autosaves are shown; switch off to keep them out of the list";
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
  fitColumns();
}

// Verberg kolommen die niet meer passen, zodat de projectnaam nooit tot niets
// krimpt en er geen knoppen rechts buiten beeld vallen.
function fitColumns() {
  const shell = els.tableShell;
  if (!shell || shell.hidden) return;
  const available = shell.clientWidth;
  if (!available) return;
  const visible = new Set(visibleColumns());
  const widthOf = (key) => columnWidth(key) || COLUMN_DEFAULT_WIDTHS[key] || 0;
  let needed = COLUMN_FIXED_WIDTH + NAME_FIT_WIDTH;
  for (const key of visible) if (key !== "name") needed += widthOf(key);
  const hide = [];
  for (const key of COLUMN_FIT_ORDER) {
    if (needed <= available) break;
    if (!visible.has(key)) continue;
    hide.push(key);
    needed -= widthOf(key);
  }
  const value = hide.join(" ");
  if ((shell.dataset.hide || "") !== value) {
    if (value) shell.dataset.hide = value;
    else delete shell.dataset.hide;
  }
}

/* ------------------------------------------------- renderen met de engine */

// De engine (uit flp_player) speelt een FLP offline af met mixer, effecten en
// VST3 en bewaart het resultaat als render. De server rendert één project
// tegelijk in een eigen proces; hier volgen we alleen de wachtrij.
const engine = { status: null, timer: null, seen: new Map(), open: false, dismissed: new Set() };

async function startEngineRender(ids, force = false, options = {}) {
  try {
    if (ids.length === 1) {
      await api(`/api/projects/${ids[0]}/render-audio`, { method: "POST", body: { force, ...options } });
      toast("Rendering started — you can keep working.");
    } else {
      const params = Object.fromEntries(new URLSearchParams(queryParams()));
      delete params.page;
      delete params.page_size;
      // Zonder ids rendert de server de hele lijst achter de filter, met ids
      // precies de aangevinkte projecten.
      const result = await api("/api/renders/batch", { method: "POST", body: { params, ids, force, ...options } });
      toast(result.added
        ? `${result.added} project${result.added === 1 ? "" : "s"} in the render queue.`
        : force
          ? "Nothing new to queue — those projects are already waiting."
          : "Every FL project in this list already has audio.");
    }
  } catch (error) {
    toast(error.message, "error");
    return;
  }
  pollEngine();
}

async function stopEngineRenders() {
  try {
    engine.status = await api("/api/renders/stop", { method: "POST", body: {} });
  } catch (error) {
    toast(error.message, "error");
  }
  renderEngineStatus();
}

async function pollEngine() {
  clearTimeout(engine.timer);
  let status;
  try {
    status = await api("/api/renders");
  } catch {
    engine.timer = setTimeout(pollEngine, 4000);
    return;
  }
  engine.status = status;
  // Wat net klaar is: de nieuwe render meteen in de lijst en het paneel tonen.
  for (const [id, job] of Object.entries(status.jobs || {})) {
    const before = engine.seen.get(id);
    engine.seen.set(id, job.state);
    if (before && before !== job.state && (job.state === "done" || job.state === "failed")) {
      if (job.state === "done") {
        // De controle na de render: meteen melden, niet pas als je het verstuurt.
        if ((job.checks || []).length) {
          const title = (status.titles || {})[id] || `#${id}`;
          toast(`Check “${title}”: ${job.checks.join(" · ")}`, "error");
        }
        try {
          applyRenderLink(await api(`/api/projects/${id}`));
        } catch { /* project weg; niets te tonen */ }
      } else if (state.drawerId === Number(id)) {
        toast(`Render failed: ${job.error || "unknown error"}`, "error");
      }
    }
  }
  renderEngineStatus();
  if (status.running || status.queued) engine.timer = setTimeout(pollEngine, 1000);
}

function engineFailedIds(status) {
  const jobs = (status && status.jobs) || {};
  return Object.keys(jobs)
    .filter((key) => jobs[key].state === "failed" && !engine.dismissed.has(key))
    .map(Number);
}

function renderQueueRow(status, key) {
  const job = (status.jobs || {})[key] || {};
  const title = (status.titles || {})[key] || `#${key}`;
  const state = job.state === "running" ? `${job.progress || 0}% · ${job.message || "rendering"}`
    : job.state === "queued" ? "Waiting in the queue"
    : job.state === "done" ? `Done${job.seconds ? ` in ${Math.round(job.seconds)} s` : ""}${(job.checks || []).length ? ` · ⚠ ${job.checks[0]}` : ""}`
    : job.state === "stopped" ? "Stopped"
    : `Failed: ${job.error || "unknown error"}`;
  return `<li class="renderqueue-row ${esc(job.state || "")}${(job.checks || []).length ? " checked-warn" : ""}" data-id="${esc(key)}">
    <span class="renderqueue-name" title="${esc(title)}">${esc(title)}</span>
    <span class="renderqueue-state" title="${esc(job.trace ? `${state}\n\n${job.trace}` : (job.checks || []).length ? `${state}\n\n${job.checks.join("\n")}` : state)}">${esc(state)}</span>
    ${job.state === "failed" ? '<button type="button" class="btn btn-ghost btn-mini" data-retry="1">Retry</button>' : ""}
    ${job.state === "done" && (job.tracks_dir || job.delivered || job.stems || job.path) ? '<button type="button" class="btn btn-ghost btn-mini" data-reveal-render="1" title="Show the render in its folder">Show folder</button>' : ""}
  </li>`;
}

function renderQueuePanel(status) {
  const jobs = (status && status.jobs) || {};
  const rank = { running: 0, queued: 1, failed: 2, stopped: 3, done: 4 };
  const keys = Object.keys(jobs).sort((a, b) => (
    (rank[jobs[a].state] ?? 9) - (rank[jobs[b].state] ?? 9) || Number(a) - Number(b)
  ));
  els.renderQueueList.innerHTML = keys.length
    ? keys.slice(0, 60).map((key) => renderQueueRow(status, key)).join("")
    : '<li class="renderqueue-row empty"><span class="muted">Nothing in the queue.</span></li>';
  const failed = keys.filter((key) => jobs[key].state === "failed").length;
  els.renderRetryFailed.hidden = failed === 0;
  els.renderRetryFailed.textContent = failed === 1 ? "Retry 1 failed" : `Retry ${failed} failed`;
  els.renderQueueTitle.textContent = keys.length ? `Render queue · ${keys.length}` : "Render queue";
}

function formatEta(seconds) {
  const total = Math.max(0, Math.round(seconds));
  if (total < 60) return `${total} s`;
  const minutes = Math.round(total / 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

function notifyRendersDone(status) {
  // Alleen als je ergens anders keek: een melding over iets wat je zag is ruis.
  if (!status || !document.hidden || typeof Notification === "undefined") return;
  if (Notification.permission !== "granted") return;
  const done = Number(status.done || 0);
  const failed = Number(status.failed || 0);
  if (!done && !failed) return;
  const body = failed
    ? `${done} rendered · ${failed} failed`
    : `${done} ${done === 1 ? "render is" : "renders are"} ready`;
  try {
    new Notification("DAWScanner", { body, tag: "dawscanner-renders" });
  } catch {
    // Meldingen kunnen geweigerd worden; de balk in de app blijft de bron.
  }
}

function initMediaSession() {
  // De mediasleutels en de systeemtegel horen bij wat er klinkt, niet bij een
  // leeg tabblad. Alleen echte <audio>-elementen doen mee; de FLP-speler mixt
  // zelf met Web Audio en heeft geen mediabron om aan te wijzen.
  if (!("mediaSession" in navigator) || typeof MediaMetadata === "undefined") return;
  let current = null;
  const title = () => {
    if (state.drawerProject) return baseTitle(state.drawerProject);
    const relax = document.getElementById("relaxTitle");
    const text = relax && relax.textContent.trim();
    return text || "DAWScanner";
  };
  const publish = () => {
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: title(), artist: "DAWScanner", album: "DAWScanner",
      });
      navigator.mediaSession.playbackState = current && !current.paused ? "playing" : "paused";
    } catch {
      // Oudere browsers zonder MediaMetadata: dan blijft de titel van de tab.
    }
  };
  const handle = (action, handler) => {
    try {
      navigator.mediaSession.setActionHandler(action, handler);
    } catch {
      // Niet elke browser kent elke actie.
    }
  };
  document.addEventListener("play", (event) => {
    if (!(event.target instanceof HTMLAudioElement)) return;
    current = event.target;
    publish();
  }, true);
  document.addEventListener("pause", (event) => {
    if (event.target === current) publish();
  }, true);
  handle("play", () => { if (current) current.play().catch(() => {}); });
  handle("pause", () => { if (current) current.pause(); });
  handle("stop", () => { if (current) { current.pause(); current.currentTime = 0; } });
}
initMediaSession();

function renderEngineStatus() {
  const status = engine.status;
  const bar = els.renderBar;
  const busy = Boolean(status && (status.running || status.queued));
  const failed = engineFailedIds(status);
  const justFinished = Boolean(engine.wasBusy) && !busy;
  engine.wasBusy = busy;
  if (justFinished) notifyRendersDone(status);
  if (bar) {
    bar.hidden = !busy && failed.length === 0;
    if (bar.hidden) engine.open = false;
    if (busy) {
      const job = status.current_job || {};
      const waiting = status.queued || 0;
      const left = Number(status.remaining || status.eta || 0);
      els.renderBarText.textContent = `Rendering · ${job.message || "starting"}`
        + (waiting ? ` · ${waiting} waiting` : "")
        + (left > 5 ? ` · ± ${formatEta(left)} left` : "");
      els.renderBarFill.style.width = `${Math.max(3, Math.min(100, job.progress || 0))}%`;
      delete bar.dataset.failed;
    } else if (!bar.hidden) {
      els.renderBarText.textContent = failed.length === 1
        ? "1 render failed" : `${failed.length} renders failed`;
      els.renderBarFill.style.width = "0%";
      bar.dataset.failed = "1";
    }
    if (els.renderStop) els.renderStop.hidden = !busy;
    if (els.renderDismiss) els.renderDismiss.hidden = busy;
  }
  if (els.renderQueue) {
    els.renderQueue.hidden = !(engine.open && bar && !bar.hidden);
    if (els.renderQueueToggle) {
      els.renderQueueToggle.textContent = engine.open ? "Hide" : "Details";
      els.renderQueueToggle.setAttribute("aria-expanded", engine.open ? "true" : "false");
    }
    if (engine.open && status) renderQueuePanel(status);
  }
  renderStudioQueue(status);
  updateRenderCount(status);
  const slot = document.querySelector("[data-engine-status]");
  const box = slot && slot.closest("[data-engine-for]");
  if (!slot || !box || !status) return;
  const job = (status.jobs || {})[box.dataset.engineFor];
  const buttons = [...box.querySelectorAll("[data-action='engine-render']")];
  const setDisabled = (value) => buttons.forEach((button) => { button.disabled = value; });
  if (!status.available) {
    slot.textContent = status.problem || "The render engine is not available.";
    setDisabled(true);
    return;
  }
  if (!job) {
    slot.textContent = "";
    setDisabled(false);
    return;
  }
  setDisabled(job.state === "queued" || job.state === "running");
  slot.textContent = job.state === "running" ? `${job.progress || 0}% · ${job.message || ""}`
    : job.state === "queued" ? "Waiting in the render queue…"
    : job.state === "done" ? `Rendered${job.seconds ? ` in ${Math.round(job.seconds)} s` : ""}`
    : job.state === "stopped" ? "Stopped"
    : `Failed: ${job.error || "unknown error"}`;
}

function closeRenderMenu() {
  if (!els.renderMenu || els.renderMenu.hidden) return;
  els.renderMenu.hidden = true;
  els.renderMissingBtn.setAttribute("aria-expanded", "false");
}

function selectedProjectIds() {
  return [...state.selected].map(Number);
}

/* Beatpack: de renders van de selectie in één zip, met de BPM in de naam.
   Daarna meteen het WeTransfer-venster, zodat versturen één klik verder is. */
async function makeBeatpack() {
  const ids = selectedProjectIds();
  if (!ids.length) return;
  if (!state.exportDir) {
    toast("Choose an export folder first; the beatpack lands there.", "error");
    openSettings("sharing", "exportDirInput");
    return;
  }
  // Allemaal hetzelfde label (bijv. "FIREEE")? Dan heet het pack zo.
  const chosen = state.items.filter((item) => state.selected.has(item.id));
  const labels = new Set(chosen.map((item) => item.label_id || 0));
  const label = labels.size === 1 ? labelById([...labels][0]) : null;
  const name = `${label ? label.name : "Beatpack"} ${new Date().toISOString().slice(0, 10)}`;
  const button = document.getElementById("bulkBeatpack");
  if (button) button.disabled = true;
  try {
    const result = await api("/api/export/beatpack", { method: "POST", body: { ids, name } });
    const skipped = (result.skipped || []).length;
    toast(skipped
      ? `${result.name}: ${result.files} beats. ${skipped} without a render ${skipped === 1 ? "was" : "were"} left out.`
      : `${result.name}: ${result.files} beats, ready to send. The artist opens “Listen & pick” in the zip and sends his picks back.`);
    if ((result.checks || []).length) toast(`Check before sending: ${result.checks.join(" · ")}`, "error");
    openWeTransferDialog(result.path, result.name);
  } catch (error) {
    toast(error.message, "error");
  } finally {
    if (button) button.disabled = false;
  }
}

async function renderProjects(mode) {
  const daw = mode === "fl-selection";
  if (daw) mode = "selection";
  const ids = mode === "selection" ? selectedProjectIds() : [];
  if (mode === "selection" && !ids.length) {
    toast("Select a project or two first.", "error");
    return;
  }
  const what = mode === "selection"
    ? (ids.length === 1 ? "this selected project" : `these ${ids.length} selected projects`)
    : mode === "all"
      ? "every FL Studio and Logic project in this list, including the ones that already have audio"
      : "every FL Studio and Logic project in this list that has no audio yet";
  if (!confirm(daw
    ? `Render ${what} in FL Studio, with every effect and plugin? FL opens and closes for each project, `
      + "one at a time; keep FL closed meanwhile. You can stop at any moment."
    : `Render ${what} raw, without effects? This runs in the background, one project at a time, `
      + "and you can stop it at any moment.")) return;
  // Een batch kan lang duren; vraag vast of je een melding mag sturen als hij
  // klaar is terwijl je in een ander tabblad zit.
  if (typeof Notification !== "undefined" && Notification.permission === "default") {
    Notification.requestPermission().catch(() => {});
  }
  await startEngineRender(ids, mode !== "missing", daw ? { daw: true } : {});
}

async function retryRenders(ids) {
  const wanted = ids.filter((id) => Number.isFinite(id));
  wanted.forEach((id) => engine.dismissed.delete(String(id)));
  // keep: elke job opnieuw op dezelfde manier (rauw of via FL Studio).
  if (wanted.length) await startEngineRender(wanted, true, { keep: true });
}

function retryFailedRenders() {
  const jobs = (engine.status && engine.status.jobs) || {};
  const ids = Object.keys(jobs).filter((key) => jobs[key].state === "failed").map(Number);
  retryRenders(ids);
}

function initEngine() {
  if (els.renderMissingBtn && els.renderMenu) {
    // Eén plek om te renderen: de knop opent de renderstudio. Met een selectie
    // staat die al aangevinkt; zonder selectie toont de studio wat nog geen audio heeft.
    els.renderMissingBtn.removeAttribute("aria-haspopup");
    els.renderMissingBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      const ids = selectedProjectIds();
      openRenderStudio(ids);
      if (!ids.length) document.querySelector('#renderPage [data-render-filter="noaudio"]')?.click();
    });
    els.renderMenu.addEventListener("click", (event) => {
      const button = event.target.closest("[data-render-mode]");
      if (!button) return;
      closeRenderMenu();
      renderProjects(button.dataset.renderMode);
    });
    document.addEventListener("click", (event) => {
      if (!event.target.closest(".render-menu")) closeRenderMenu();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeRenderMenu();
    });
  }
  if (els.renderStop) els.renderStop.addEventListener("click", stopEngineRenders);
  // De selectie gaat mee naar de renderstudio: daar kies je hoe en waarheen.
  if (els.bulkRender) els.bulkRender.addEventListener("click", () => openRenderStudio(selectedProjectIds()));
  document.getElementById("bulkBeatpack")?.addEventListener("click", makeBeatpack);
  if (els.renderQueueToggle) {
    els.renderQueueToggle.addEventListener("click", () => {
      engine.open = !engine.open;
      renderEngineStatus();
    });
  }
  if (els.renderQueueClose) {
    els.renderQueueClose.addEventListener("click", () => {
      engine.open = false;
      renderEngineStatus();
    });
  }
  if (els.renderRetryFailed) els.renderRetryFailed.addEventListener("click", retryFailedRenders);
  if (els.renderDismiss) {
    els.renderDismiss.addEventListener("click", () => {
      engineFailedIds(engine.status).forEach((id) => engine.dismissed.add(String(id)));
      renderEngineStatus();
    });
  }
  if (els.renderQueueList) {
    els.renderQueueList.addEventListener("click", (event) => {
      const reveal = event.target.closest("[data-reveal-render]");
      if (reveal) {
        const id = reveal.closest("[data-id]")?.dataset.id;
        if (id) api(`/api/renders/${id}/reveal`, { method: "POST", body: {} }).catch((error) => toast(error.message, "error"));
        return;
      }
      const button = event.target.closest("[data-retry]");
      const row = button && button.closest("[data-id]");
      if (row) retryRenders([Number(row.dataset.id)]);
    });
  }
  pollEngine();
}

function closeFilters() {
  document.body.classList.remove("filters-open");
  const button = document.getElementById("filtersToggle");
  button?.setAttribute("aria-expanded", "false");
  button?.classList.remove("active");
}

function initFiltersToggle() {
  const button = document.getElementById("filtersToggle");
  if (!button) return;
  button.addEventListener("click", () => {
    const open = document.body.classList.toggle("filters-open");
    button.setAttribute("aria-expanded", open ? "true" : "false");
    button.classList.toggle("active", open);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("filters-open")) closeFilters();
  });
}

function initColumnFit() {
  if (typeof ResizeObserver === "function" && els.tableShell) {
    new ResizeObserver(() => fitColumns()).observe(els.tableShell);
  }
  window.addEventListener("resize", fitColumns);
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
  els.groupCatsBtn.innerHTML = '<span class="switch" aria-hidden="true"></span>Group by category';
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

// De bestandsnaam naast de titel herhaalt meestal alleen de titel plus .flp.
function sameName(title, fileName) {
  const stem = String(fileName || "").replace(/\.[^.]+$/, "");
  return stem.trim().toLowerCase() === String(title || "").trim().toLowerCase();
}

function projectRowHtml(item, columns) {
  const title = baseTitle(item);
  const isLogic = item.kind === "logic";
  const sub = [];
  sub.push(`<span class="path" title="${esc(item.path)}">${esc(relPath(item))}</span>`);
  if (item.samples_missing > 0) sub.push('<span class="badge warn">samples</span>');
  if (item.hash) sub.push('<span class="badge dup">duplicate</span>');
  if (item.versions > 1) sub.push(`<button type="button" class="badge versions" data-action="versions" title="${esc(tr("Show the other versions and autosaves of this song"))}">${item.versions} ${esc(tr("versions"))}</button>`);
  if (item.error) sub.push('<span class="badge error">read error</span>');
  const cells = {
    name: `<td class="namecell">
      <div class="pname"><button type="button" class="kind-tag${isLogic ? " logic" : ""}" data-action="flp" aria-expanded="false" title="${esc(tr(`Play the project itself: its arrangement, track by track (${isLogic ? "Logic" : "FL Studio"} not needed)`))}" aria-label="${esc(tr("Play the project's timeline"))}">${isLogic ? "Logic" : "FL"}</button>${renderLabelDots(item)}<span class="title" title="${esc(title)}">${esc(title)}</span>${sameName(title, item.name) ? "" : `<span class="file">${esc(item.name)}</span>`}</div>
      <div class="row-sub">${sub.join("")}</div>
    </td>`,
    bpm: item.tempo || !item.audio_bpm
      ? `<td class="col-bpm">${fmtBpm(item.tempo)}</td>`
      : `<td class="col-bpm audio-bpm" title="${esc(tr("Heard in the render; the project itself has no tempo"))}">~${fmtBpm(item.audio_bpm)}</td>`,
    key: `<td class="col-key" title="${esc(projectKey(item) || tr("Key not known yet"))}">${esc(shortKey(projectKey(item)) || "—")}</td>`,
    plugins: `<td class="col-plugins"><div class="plugins-cell">${pluginChips(item.plugins)}</div></td>`,
    cat: `<td class="col-cat"><span class="badge plain" title="${esc(item.category || "")}">${esc(item.category || "—")}</span></td>`,
    samples: `<td class="col-samples">${sampleCell(item)}</td>`,
    size: `<td class="col-size" title="${item.size} bytes">${fmtBytes(item.size)}</td>`,
    date: `<td class="col-date" title="${esc(exactDate(item.mtime))}">${fmtDate(item.mtime)}</td>`,
  };
  return `<tr data-id="${item.id}" draggable="true" class="${item.favorite ? "fav" : ""}${state.selected.has(item.id) ? " selected" : ""}" title="Drag to a label to categorise">
    <td class="col-select"><input type="checkbox" data-select="${item.id}" aria-label="Select ${esc(title)}"${state.selected.has(item.id) ? " checked" : ""}></td>
    <td class="col-star">
      <button class="star${item.favorite ? " on" : ""}" data-action="fav" aria-label="${item.favorite ? "Remove favorite" : "Mark as favorite"}" aria-pressed="${item.favorite ? "true" : "false"}" title="Favorite (F)">${item.favorite ? "★" : "☆"}</button>
    </td>
    ${columns.map((key) => cells[key] || "").join("")}
    <td class="col-play">
      <div class="play-cell">
        <button class="play-btn row-action-open" data-action="launch" title="Open this project in ${isLogic ? "Logic Pro" : "FL Studio"}" aria-label="Open this project in ${isLogic ? "Logic Pro" : "FL Studio"}">↗</button>
        <button class="play-btn${item.preview_url ? "" : " timeline"}" data-action="play" title="${item.preview_url ? "Play the render (Space)" : `Play the project itself: its arrangement, without ${isLogic ? "Logic" : "FL Studio"} (Space)`}" aria-label="${item.preview_url ? "Play the render" : "Play the project's timeline"}">▶</button>
        <button class="play-btn row-action-release" data-action="release" title="Send this project to the release agenda with a phase" aria-label="Send this project to the release agenda">▣</button>
      </div>
    </td>
  </tr>`;
}

let rowCursor = -1;

function moveRowCursor(delta) {
  const rows = [...els.rows.querySelectorAll("tr[data-id]")];
  if (!rows.length) return;
  rowCursor = rowCursor < 0
    ? (delta > 0 ? 0 : rows.length - 1)
    : Math.max(0, Math.min(rows.length - 1, rowCursor + delta));
  rows.forEach((row, index) => row.classList.toggle("cursor", index === rowCursor));
  rows[rowCursor].scrollIntoView({ block: "nearest" });
}

function openRowCursor() {
  const rows = [...els.rows.querySelectorAll("tr[data-id]")];
  const row = rows[rowCursor];
  if (row) row.click();
}

function renderRows() {
  rowCursor = -1;
  const items = state.items;
  // De lijst wordt opnieuw opgebouwd; een opengeklapte speler hoort daarbij
  // niet meer bij een rij en stopt mee in plaats van door te spelen.
  if (inlineFlp.id !== null) closeInlineFlp();
  renderGroupButton();
  if (!items.length) {
    els.rows.innerHTML = "";
    renderEmpty();
    renderSelection();
    // Een lege lijst heeft ook geen project voor het paneel: dat moet leeg
    // worden, anders blijft het vorige project staan.
    if (inboxMode()) renderInboxChrome();
    return;
  }
  els.empty.hidden = true;
  const columns = visibleColumns();
  els.rows.innerHTML = state.groupCategories
    ? groupedRowsHtml(items, columns)
    : items.map((item) => projectRowHtml(item, columns)).join("");
  renderSelection();
  if (inboxMode()) renderInboxChrome();
}

function renderEmpty() {
  const scanning = state.scan && state.scan.running;
  let html;
  if (!state.roots.length) {
    html = `<strong>No project folders yet</strong>
      <p>Tell DAWScanner where your FL Studio and Logic projects are — a folder on this computer, an external disk or a network share.</p>
      <button class="btn btn-primary" data-action="open-settings">Choose folders</button>`;
  } else if (state.view === "favorites" && !state.q && !state.category && !state.plugin) {
    html = `<strong>No favorites yet</strong><p>Click the ★ in front of a project to keep it here.</p>`;
  } else if (state.view === "missing" && !state.q && !state.category && !state.plugin) {
    html = `<strong>Nothing missing</strong><p>Every project finds all of its samples.</p>`;
  } else if (state.q || state.category || state.plugin || state.view !== "all" || state.bpmMin || state.bpmMax) {
    html = `<strong>No results</strong>${state.q && state.suggestion
      ? `<p>${esc(tr("Did you mean"))} <button type="button" class="link-btn" data-action="use-suggestion">${esc(state.suggestion)}</button>?</p>`
      : `<p>Adjust your search or filters.</p>`}
      <button class="btn btn-ghost" data-action="clear-filters">Clear filters</button>`;
  } else if (scanning) {
    html = `<strong>Indexing…</strong><p>New hits show up here right away — you do not have to wait for the scan to finish.</p>`;
  } else {
    html = `<strong>No projects found</strong>
      <p>The folders you chose hold no FL Studio (.flp) or Logic (.logicx) projects.</p>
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
  if (state.view === "folders") chips.push(["view", "Folders by size"]);
  const collection = (state.facets.collections || []).find((item) => item.id === state.collection);
  if (collection) chips.push(["collection", `Collection: ${collection.name}`]);
  const list = (state.lists || []).find((item) => String(item.id) === String(state.list));
  if (list) chips.push(["list", `List: ${list.name}`]);
  if (state.labelFilter) {
    const label = state.labelFilter === "none" || state.labelFilter === "any"
      ? null
      : labelById(Number(state.labelFilter));
    const name = label ? label.name : state.labelFilter === "any" ? "scanned" : "unjudged";
    chips.push(["label", `Label: ${name}`]);
  }
  if (state.category) chips.push(["category", `Category: ${state.category}`]);
  if (state.plugin) chips.push(["plugin", `Plugin: ${state.plugin}`]);
  if (state.bpmMin || state.bpmMax) {
    const range = `${state.bpmMin || "0"}–${state.bpmMax || "∞"}`;
    chips.push(["bpm", `BPM ${range}`]);
  }
  if (state.musicKey) chips.push(["key", `Key: ${state.musicKey}`]);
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
  els.filterSummary.textContent = parts.length ? `· ${parts.join(" · ")}` : "";
  activeFilterChips();
  renderDupChip();
}

function renderDupChip() {
  // De dubbelen-pagina is uit de app; een oude chip mag hier niet blijven staan.
  if (!els.activeFilters) return;
  els.activeFilters.querySelector(".dup-chip")?.remove();
}

/* ---------------------------------------------------------- project inbox */
/* De lijst als inbox: links de projecten, rechts het project dat je aanklikt
   met zijn speler, gegevens, plugins, notities en de beoordeling. Dezelfde
   pagina bedient All projects en Favorites; alleen de selectie verschilt.
   De speler speelt de render naast het project; heeft een project er geen,
   dan speelt de play-knop de tijdlijn, net als de play-knop in de rij. */

const inbox = {
  id: null,
  painted: null,
  busy: false,
  pickerOpen: false,
  audio: null,
  newTotal: null,
  newAt: 0,
  countView: "",
};

function inboxMode() {
  return !review.open && (state.view === "all" || state.view === "favorites");
}

function inboxItem() {
  const found = state.items.find((entry) => entry.id === inbox.id);
  if (found) return found;
  const first = state.items[0] || null;
  inbox.id = first ? first.id : null;
  return first;
}

function inboxStatusValue() {
  if (state.labelFilter === "none") return "new";
  if (state.labelFilter === "any") return "scanned";
  return "";
}

function inboxKindValue() {
  return state.kindFilter === "flp" || state.kindFilter === "logic" ? state.kindFilter : "";
}

/* De chips heten New en Scanned; de lijst filtert op "nog geen label" (none)
   en "heeft al een label" (any). */
function setInboxStatus(value) {
  const filter = value === "new" ? "none" : value === "scanned" ? "any" : "";
  state.labelFilter = inboxStatusValue() === value || !filter ? "" : filter;
  state.page = 0;
  loadProjects();
}

function setInboxKind(value) {
  state.kindFilter = inboxKindValue() === value ? "" : value;
  state.page = 0;
  loadProjects();
}

function inboxGradeName(label) {
  return /^not good$/i.test(String(label.name).trim()) ? "Needs work" : label.name;
}

function markInboxRows() {
  els.rows.querySelectorAll("tr[data-id]").forEach((row) => {
    row.classList.toggle("inbox-active", Number(row.dataset.id) === inbox.id);
  });
  if (!els.inboxRows) return;
  els.inboxRows.querySelectorAll("tr[data-id]").forEach((row) => {
    row.classList.toggle("is-active", Number(row.dataset.id) === inbox.id);
  });
}

function selectInboxItem(id) {
  inbox.id = Number(id) || null;
  inbox.pickerOpen = false;
  markInboxRows();
  renderInboxPanel(true);
  const row = els.rows.querySelector(`tr[data-id="${inbox.id}"]`);
  if (row) row.scrollIntoView({ block: "nearest" });
}

function selectInboxSibling(delta) {
  if (!state.items.length) return;
  const index = state.items.findIndex((entry) => entry.id === inbox.id);
  const next = state.items[(Math.max(0, index) + delta + state.items.length) % state.items.length];
  if (next) selectInboxItem(next.id);
}

/* Hoeveel projecten wachten er nog op een oordeel? Dat getal staat in de kop
   naast NEW; het volgt dezelfde selectie als de lijst (favorieten in Favorites). */
async function refreshInboxNewCount() {
  if (!inboxMode()) return;
  const now = Date.now();
  if (now - inbox.newAt < 5000) return;
  inbox.newAt = now;
  const params = new URLSearchParams({ label: "none", page_size: "1", dedupe: "1", hide_autosaves: "1" });
  if (state.view === "favorites") params.set("favorite", "1");
  try {
    const data = await api(`/api/projects?${params.toString()}`);
    inbox.newTotal = data.total;
    els.inboxNewCount.textContent = String(inbox.newTotal);
  } catch {
    inbox.newTotal = null;
  }
}

function renderInboxChrome() {
  const on = inboxMode();
  const content = document.querySelector(".content");
  if (content) content.classList.toggle("inbox", on);
  // De release-hub vult het scherm op dezelfde manier als de inbox.
  if (content) content.classList.toggle("screen-fit", state.view === "releases");
  els.inboxHead.hidden = !on;
  els.inboxList.hidden = !on;
  els.inboxPanel.hidden = !on;
  if (!on) {
    stopInboxAudio();
    inbox.painted = null;
    fitInboxScreen();
    return;
  }
  // De inbox is een eigen pagina: de oude lijst, zijn gereedschapsbalk, de
  // labelbalk en de selectiebalk blijven uit beeld.
  els.resultbar.hidden = true;
  els.labelbar.hidden = true;
  els.tableShell.hidden = true;
  els.mainPager.hidden = true;
  els.bulkBar.hidden = true;
  els.inboxTitleMain.textContent = state.view === "favorites" ? "FAVORITE PROJECTS" : "PROJECT INBOX";
  // De NEW-teller hoort bij deze lijst: wisselen van All projects naar
  // Favorites (of terug) vraagt hem opnieuw op.
  if (inbox.countView !== state.view) {
    inbox.countView = state.view;
    inbox.newAt = 0;
  }
  const status = inboxStatusValue();
  els.inboxStatus.querySelectorAll("[data-inbox-status]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.inboxStatus === status));
  });
  const kind = inboxKindValue();
  els.inboxDaw.querySelectorAll("[data-inbox-daw]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.inboxDaw === kind));
  });
  if (els.inboxSearch.value !== state.q) els.inboxSearch.value = state.q;
  const all = state.items.length > 0 && state.items.every((item) => state.selected.has(item.id));
  els.inboxSelectAll.checked = all;
  els.inboxSelectAll.indeterminate = !all && state.items.some((item) => state.selected.has(item.id));
  els.inboxSend.disabled = state.selected.size > 1 || !inboxItem();
  els.inboxFav.disabled = !state.selected.size && !inboxItem();
  renderInboxList();
  renderInboxPanel();
  refreshInboxNewCount();
  // Direct, niet pas in de volgende frame: ook als het tabblad op de
  // achtergrond staat moet de hoogte kloppen.
  fitInboxScreen();
}

/* De inbox vult het scherm: kop en filters bovenaan, daaronder de lijst en het
   paneel die elk zelf scrollen. De hoogte hangt af van wat er boven de inhoud
   staat (topbalk en een eventuele melding) en van de balk onderaan. */
let inboxFitFrame = 0;

function fitInboxScreen() {
  const content = document.querySelector(".content");
  if (!content) return;
  const stacked = window.matchMedia("(max-width: 1180px)").matches;
  const fits = content.classList.contains("inbox") || content.classList.contains("screen-fit");
  if (stacked || !fits) {
    content.style.removeProperty("--inbox-screen");
    return;
  }
  const top = content.getBoundingClientRect().top + window.scrollY;
  const bar = document.getElementById("sidebar");
  const barHeight = bar && getComputedStyle(bar).position === "fixed"
    ? bar.getBoundingClientRect().height
    : 0;
  const height = Math.max(360, Math.round(window.innerHeight - top - barHeight - 14));
  content.style.setProperty("--inbox-screen", `${height}px`);
}

function scheduleInboxFit() {
  if (inboxFitFrame) return;
  inboxFitFrame = requestAnimationFrame(() => {
    inboxFitFrame = 0;
    fitInboxScreen();
  });
}

function inboxPanelEmptyHtml() {
  return `<div class="ip-empty">
    <span class="ip-empty-mark" aria-hidden="true">◎</span>
    <strong>${esc(tr("No project selected"))}</strong>
    <p>${esc(tr("Click a project in the list to see its player, details and grade."))}</p>
  </div>`;
}

function inboxGradeButtons(item) {
  return state.labels.slice(0, 4).map((label) => {
    const active = Boolean(item.label && item.label.id === label.id);
    return `<button type="button" class="ip-grade-btn${active ? " is-active" : ""}" data-inbox-grade="${label.id}" style="--label-color:${label.color}" aria-pressed="${active ? "true" : "false"}" title="${esc(inboxGradeName(label))}">${esc(inboxGradeName(label))}</button>`;
  }).join("");
}

function inboxPickerHtml(item) {
  return `<div class="ip-picker" data-inbox-picker${inbox.pickerOpen ? "" : " hidden"}>
    ${state.labels.map((label) => `<button type="button" class="label-chip${item.label && item.label.id === label.id ? " active" : ""}" data-inbox-category="${label.id}" style="--label-color:${label.color}"><span class="label-dot"></span><span class="label-name-text">${esc(label.name)}</span></button>`).join("")}
    <button type="button" class="label-chip none${item.label ? "" : " active"}" data-inbox-category=""><span class="label-dot"></span><span class="label-name-text">${esc(tr("None"))}</span></button>
  </div>`;
}

function inboxPanelHtml(item) {
  const isLogic = item.kind === "logic";
  const bpm = item.tempo || item.audio_bpm;
  const key = projectKey(item);
  const plugins = item.plugins || [];
  const found = Math.max(0, (item.samples_total || 0) - (item.samples_missing || 0));
  const fact = (term, value, hint = "") => `<div><dt>${esc(tr(term))}</dt><dd${hint ? ` title="${esc(hint)}"` : ""}>${value}</dd></div>`;
  const label = item.label;
  return `<article class="ip" data-ip="${item.id}">
    <header class="ip-head">
      <h2><span class="ip-signal" aria-hidden="true"></span>${esc(tr("In-app audio project player"))}</h2>
      <button type="button" class="ip-close" data-inbox="clear" aria-label="${esc(tr("Close the player"))}" title="${esc(tr("Close"))}">✕</button>
    </header>
    <div class="ip-player">
      <div class="ip-wave" data-inbox-seek role="slider" tabindex="0" aria-label="${esc(tr("Playback position"))}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
        <canvas data-inbox-wave="${item.id}" aria-hidden="true"></canvas>
        <i class="ip-wave-fill" data-inbox-fill aria-hidden="true"></i>
        <b class="ip-wave-knob" data-inbox-knob aria-hidden="true"></b>
        <span class="ip-wave-time start">0:00</span>
        <span class="ip-wave-time mid" data-inbox-current>0:00</span>
        <span class="ip-wave-time end" data-inbox-duration>0:00</span>
      </div>
      <div class="ip-transport">
        <button type="button" class="ip-btn" data-inbox="prev" aria-label="${esc(tr("Previous project"))}" title="${esc(tr("Previous project"))}">⏮</button>
        <button type="button" class="ip-btn" data-inbox="shuffle" aria-label="${esc(tr("Shuffle"))}" title="${esc(tr("Shuffle"))}">⤨</button>
        <button type="button" class="ip-play" data-inbox="play" aria-pressed="false" aria-label="${item.preview_url ? esc(tr("Play the render")) : esc(tr("Play the project's timeline"))}" title="${item.preview_url ? esc(tr("Play the render")) : esc(tr("Play the project's timeline"))}"><span class="ip-icon-play" aria-hidden="true">▶</span><span class="ip-icon-pause" aria-hidden="true">Ⅱ</span></button>
        <button type="button" class="ip-btn" data-inbox="next" aria-label="${esc(tr("Next project"))}" title="${esc(tr("Next project"))}">⏭</button>
        <button type="button" class="ip-btn" data-inbox="expand" aria-label="${esc(tr("Open the project panel"))}" title="${esc(tr("Open the project panel"))}">⤢</button>
      </div>
      <div class="ip-tracks">
        <span class="ip-track is-active"><i class="ip-track-tag${isLogic ? " logic" : ""}">${isLogic ? "LSO" : "FL"}</i><span class="ip-track-name" title="${esc(item.name)}">${esc(item.name)}</span></span>
        ${item.preview_url ? `<span class="ip-track"><i class="ip-track-tag audio">♪</i><span class="ip-track-name" title="${esc(item.render_name || "")}">${esc(item.render_name || "render")}</span></span>` : ""}
      </div>
    </div>
    <section class="ip-block">
      <h3>${esc(tr("Project details"))}</h3>
      <dl class="ip-facts">
        ${fact("Name", esc(item.name), item.path)}
        ${fact("BPM", bpm ? fmtBpm(bpm) : "—")}
        ${fact("Key", key ? esc(shortKey(key)) : "—", key || "")}
        ${fact("Category", esc(item.category || "—"))}
        ${fact("Samples", item.samples_total ? `${found} / ${item.samples_total}` : "—")}
        ${fact("Size", fmtBytes(item.size))}
        ${fact("Modified", esc(fmtDate(item.mtime)), exactDate(item.mtime))}
        ${fact("Folder", esc(item.dir ? item.dir.split("/").pop() : "—"), item.dir || "")}
        <div><dt>${esc(tr("Label"))}</dt><dd>${label ? `<span class="ip-label" style="--label-color:${label.color}"><span class="label-dot"></span>${esc(inboxGradeName(label))}</span>` : "—"}</dd></div>
      </dl>
    </section>
    <section class="ip-block">
      <h3>${esc(tr("Instruments / plugins"))}</h3>
      ${plugins.length
        ? `<ul class="ip-plugins">${plugins.map((name) => `<li><span class="label-dot"></span><span class="ip-plugin-name" title="${esc(name)}">${esc(name)}</span></li>`).join("")}</ul>`
        : `<p class="ip-muted">${esc(tr("No plugins read from this project yet."))}</p>`}
    </section>
    <section class="ip-block">
      <h3>${esc(tr("Notes"))}</h3>
      <textarea class="ip-note" data-inbox-note="${item.id}" rows="3" placeholder="${esc(tr("Notes:"))}">${esc((item.note && item.note.body) || "")}</textarea>
    </section>
    <section class="ip-block ip-grade">
      <h3>${esc(tr("Review grade:"))}</h3>
      <div class="ip-grade-row">
        ${inboxGradeButtons(item)}
        <button type="button" class="ip-categorize" data-inbox="categorize" aria-expanded="${inbox.pickerOpen ? "true" : "false"}">${esc(tr("Categorize"))}</button>
      </div>
      ${inboxPickerHtml(item)}
    </section>
  </article>`;
}

function renderInboxPanel(force = false) {
  if (!inboxMode()) {
    inbox.painted = null;
    return;
  }
  const item = inboxItem();
  const id = item ? item.id : null;
  // Alleen overslaan als hetzelfde project er al staat; een leeg paneel
  // (geen projecten in deze lijst) krijgt altijd zijn eigen tekst.
  if (!force && id === inbox.painted && els.inboxPanel.childElementCount) {
    markInboxRows();
    return;
  }
  if (id !== inbox.painted) {
    stopInboxAudio();
    inbox.pickerOpen = false;
  }
  inbox.painted = id;
  els.inboxPanel.innerHTML = item ? inboxPanelHtml(item) : inboxPanelEmptyHtml();
  markInboxRows();
  if (!item) return;
  const canvas = els.inboxPanel.querySelector("[data-inbox-wave]");
  if (canvas) drawReviewWave(canvas, item);
  hydrateInboxNote(item);
  syncInboxAudio();
}

async function hydrateInboxNote(item) {
  if (item.note !== undefined) return;
  item.note = null;
  try {
    const detail = await api(`/api/projects/${item.id}`);
    item.note = detail.note || null;
    const field = els.inboxPanel.querySelector(`[data-inbox-note="${item.id}"]`);
    if (field && document.activeElement !== field) field.value = (detail.note && detail.note.body) || "";
  } catch {
    item.note = null;
  }
}

async function saveInboxNote(field) {
  const id = Number(field.dataset.inboxNote);
  const item = state.items.find((entry) => entry.id === id);
  if (!item) return;
  try {
    const result = await api(`/api/projects/${id}/note`, { method: "POST", body: { body: field.value } });
    item.note = result && result.body ? result : null;
  } catch (error) {
    toast(error.message, "error");
  }
}

async function gradeInbox(labelId) {
  const item = inboxItem();
  if (!item || inbox.busy) return;
  const label = labelId === null ? null : labelById(labelId);
  if (labelId !== null && !label) return;
  inbox.busy = true;
  try {
    const result = await api(`/api/projects/${item.id}/label`, {
      method: "POST",
      body: { label_id: labelId },
    });
    item.label = (result && result.label) || null;
    item.label_id = item.label ? item.label.id : null;
    inbox.pickerOpen = false;
    toast(item.label ? `Registered as ${inboxGradeName(item.label)}.` : "Category cleared.");
    loadLabels();
    renderRows();
    renderInboxPanel(true);
    if (state.labelFilter === "none" && item.label) {
      inbox.painted = null;
      loadProjects();
    } else {
      inbox.newAt = 0;
      refreshInboxNewCount();
    }
  } catch (error) {
    toast(error.message, "error");
  } finally {
    inbox.busy = false;
  }
}

function toggleInboxPicker(button) {
  const picker = els.inboxPanel.querySelector("[data-inbox-picker]");
  if (!picker) return;
  inbox.pickerOpen = picker.hidden;
  picker.hidden = !inbox.pickerOpen;
  if (button) button.setAttribute("aria-expanded", String(inbox.pickerOpen));
}

/* ------------------------------------------------------ speler in de inbox */

function inboxAudio() {
  if (!inbox.audio) {
    inbox.audio = new Audio();
    inbox.audio.volume = 0.85;
    for (const type of ["timeupdate", "play", "pause", "ended", "loadedmetadata", "volumechange"]) {
      inbox.audio.addEventListener(type, () => syncInboxAudio());
    }
  }
  return inbox.audio;
}

function stopInboxAudio() {
  if (!inbox.audio) return;
  inbox.audio.pause();
}

function syncInboxAudio() {
  if (!els.inboxPanel || els.inboxPanel.hidden) return;
  const audio = inbox.audio;
  const duration = audio && Number.isFinite(audio.duration) ? audio.duration : 0;
  const current = audio ? audio.currentTime || 0 : 0;
  const ratio = duration ? Math.min(1, current / duration) : 0;
  els.inboxPanel.querySelectorAll("[data-inbox-fill]").forEach((fill) => { fill.style.width = `${ratio * 100}%`; });
  els.inboxPanel.querySelectorAll("[data-inbox-knob]").forEach((knob) => { knob.style.left = `${ratio * 100}%`; });
  const currentLabel = els.inboxPanel.querySelector("[data-inbox-current]");
  if (currentLabel) currentLabel.textContent = fmtDuration(current);
  const durationLabel = els.inboxPanel.querySelector("[data-inbox-duration]");
  if (durationLabel) durationLabel.textContent = fmtDuration(duration);
  const seek = els.inboxPanel.querySelector("[data-inbox-seek]");
  if (seek) seek.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));
  const playing = Boolean(audio && !audio.paused);
  const play = els.inboxPanel.querySelector('[data-inbox="play"]');
  if (play) {
    play.classList.toggle("is-playing", playing);
    play.setAttribute("aria-pressed", playing ? "true" : "false");
  }
}

function toggleInboxAudio() {
  const item = inboxItem();
  if (!item) return;
  if (!item.preview_url) {
    playListItem(item);
    return;
  }
  const audio = inboxAudio();
  if (audio.dataset.url !== item.preview_url) {
    audio.pause();
    audio.src = item.preview_url;
    audio.dataset.url = item.preview_url;
  }
  if (audio.paused) audio.play().catch(() => toast("This render cannot be played.", "error"));
  else audio.pause();
  syncInboxAudio();
}

function seekInboxAudio(event) {
  const track = event.target.closest("[data-inbox-seek]");
  const audio = inbox.audio;
  if (!track || !audio || !Number.isFinite(audio.duration) || !audio.duration) return;
  const box = track.getBoundingClientRect();
  audio.currentTime = Math.max(0, Math.min(1, (event.clientX - box.left) / box.width)) * audio.duration;
  syncInboxAudio();
}

function inboxSendItem() {
  if (state.selected.size > 1) return null;
  const id = state.selected.size === 1 ? [...state.selected][0] : inbox.id;
  return state.items.find((entry) => entry.id === id) || null;
}

/* ------------------------------------------------ de lijst van de inbox */
/* Zelfde gegevens als de bibliotheek, maar als de inbox uit het ontwerp:
   PROJECT NAME, DAW, BPM, KEY, CREATED en ACTIONS met de speler, de ster en
   het menu met de rest van de acties. */

function inboxKeyName(key) {
  return String(key || "")
    .replace(/\s+minor$/i, " min")
    .replace(/\s+major$/i, " maj");
}

function inboxIsoDate(epoch) {
  if (!epoch) return "—";
  const date = new Date(Number(epoch) * 1000);
  if (Number.isNaN(date.getTime())) return "—";
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function inboxRowHtml(item) {
  const title = baseTitle(item);
  const isLogic = item.kind === "logic";
  const bpm = item.tempo || item.audio_bpm;
  const key = projectKey(item);
  const checked = state.selected.has(item.id);
  const current = item.id === inbox.id;
  const flags = [];
  if (item.samples_missing > 0) flags.push(`<span class="inbox-flag warn" title="${esc(tr("Samples not found"))}">✕ ${item.samples_missing}</span>`);
  if (item.hash) flags.push(`<span class="inbox-flag" title="${esc(tr("The same file exists more than once"))}">${esc(tr("duplicate"))}</span>`);
  if (item.error) flags.push(`<span class="inbox-flag warn">${esc(tr("read error"))}</span>`);
  return `<tr data-id="${item.id}" class="inbox-row${checked ? " is-checked" : ""}${current ? " is-active" : ""}">
    <td class="inbox-col-check"><input type="checkbox" data-inbox-select="${item.id}" aria-label="${esc(tr("Select"))} ${esc(title)}"${checked ? " checked" : ""}></td>
    <td class="inbox-col-name">
      <div class="inbox-name-line">
        <span class="inbox-title" title="${esc(item.path)}">${esc(title)}</span>
        ${sameName(title, item.name) ? "" : `<span class="inbox-file">${esc(item.name)}</span>`}
      </div>
      <div class="inbox-name-sub">
        ${item.label ? `<span class="inbox-label" style="--label-color:${item.label.color}"><span class="label-dot"></span>${esc(inboxGradeName(item.label))}</span>` : ""}
        ${item.versions > 1 ? `<button type="button" class="inbox-badge" data-inbox-versions="${item.id}" title="${esc(tr("Show the other versions and autosaves of this song"))}">${item.versions} ${esc(tr("versions"))}</button>` : ""}
        ${flags.join("")}
      </div>
    </td>
    <td class="inbox-col-daw"><span class="inbox-daw${isLogic ? " logic" : ""}">${isLogic ? "LSO" : "FLP"}</span></td>
    <td class="inbox-col-bpm">${bpm ? fmtBpm(bpm) : "—"}</td>
    <td class="inbox-col-key" title="${esc(key || tr("Key not known yet"))}">${key ? esc(inboxKeyName(key)) : "—"}</td>
    <td class="inbox-col-created" title="${esc(exactDate(item.mtime))}">${inboxIsoDate(item.mtime)}</td>
    <td class="inbox-col-actions">
      <button type="button" class="inbox-open" data-inbox-open="${item.id}" title="${esc(tr("Open this project in the player"))}">${esc(tr("Open in-app player"))}</button>
      <button type="button" class="inbox-star${item.favorite ? " on" : ""}" data-inbox-star="${item.id}" aria-pressed="${item.favorite ? "true" : "false"}" aria-label="${item.favorite ? esc(tr("Remove from favorites")) : esc(tr("Add to favorites"))}" title="${esc(tr("Favorite"))}">${item.favorite ? "★" : "☆"}</button>
      <button type="button" class="inbox-more" data-inbox-more="${item.id}" aria-label="${esc(tr("More actions"))}" title="${esc(tr("More actions"))}">⋯</button>
    </td>
  </tr>`;
}

function inboxGroupedRowsHtml(items) {
  const rows = [];
  let last = null;
  for (const item of items) {
    const category = item.category || tr("No category");
    if (category !== last) {
      last = category;
      rows.push(`<tr class="inbox-group-row"><td colspan="7">${esc(category)}</td></tr>`);
    }
    rows.push(inboxRowHtml(item));
  }
  return rows.join("");
}

function inboxEmptyHtml() {
  if (!state.roots.length) {
    return `<strong>${esc(tr("No project folders yet"))}</strong><p>${esc(tr("Tell DAWScanner where your FL Studio and Logic projects are."))}</p><button type="button" class="btn btn-primary btn-mini" data-action="open-settings">${esc(tr("Choose folders"))}</button>`;
  }
  if (state.view === "favorites" && !state.q && !state.category && !state.plugin && !state.labelFilter && !state.kindFilter) {
    return `<strong>${esc(tr("No favorites yet"))}</strong><p>${esc(tr("Click the ☆ in front of a project to keep it here."))}</p>`;
  }
  if (state.q || state.category || state.plugin || state.labelFilter || state.kindFilter) {
    return `<strong>${esc(tr("No results"))}</strong><p>${esc(tr("Adjust the search or the filters above."))}</p><button type="button" class="btn btn-ghost btn-mini" data-action="clear-filters">${esc(tr("Clear filters"))}</button>`;
  }
  return `<strong>${esc(tr("No projects found"))}</strong><p>${esc(tr("The folders you chose hold no FL Studio (.flp) or Logic (.logicx) projects."))}</p>`;
}

function renderInboxList() {
  if (!inboxMode()) return;
  const items = state.items;
  els.inboxListCount.textContent = state.total ? `(${state.total})` : "";
  const all = items.length > 0 && items.every((item) => state.selected.has(item.id));
  els.inboxRowAll.checked = all;
  els.inboxRowAll.indeterminate = !all && items.length > 0 && items.some((item) => state.selected.has(item.id));
  els.inboxRowAll.disabled = !items.length;
  if (els.inboxSelectAll) {
    els.inboxSelectAll.checked = all;
    els.inboxSelectAll.indeterminate = els.inboxRowAll.indeterminate;
  }
  const pages = Math.max(1, Math.ceil(state.total / PAGE_SIZE));
  els.inboxPageInfo.textContent = `${state.page + 1} / ${pages}`;
  els.inboxPrev.disabled = state.page <= 0;
  els.inboxNext.disabled = state.page + 1 >= pages;
  els.inboxPager.hidden = state.total <= PAGE_SIZE;
  if (!items.length) {
    els.inboxRows.innerHTML = "";
    els.inboxEmpty.hidden = false;
    els.inboxEmpty.innerHTML = inboxEmptyHtml();
    return;
  }
  els.inboxEmpty.hidden = true;
  els.inboxRows.innerHTML = state.groupCategories ? inboxGroupedRowsHtml(items) : items.map((item) => inboxRowHtml(item)).join("");
}

function markInboxSelection() {
  els.inboxRows.querySelectorAll("tr[data-id]").forEach((row) => {
    const on = state.selected.has(Number(row.dataset.id));
    row.classList.toggle("is-checked", on);
    const box = row.querySelector("[data-inbox-select]");
    if (box) box.checked = on;
  });
}

function closeInboxTools() {
  els.inboxTools.hidden = true;
  els.inboxToolsBtn.setAttribute("aria-expanded", "false");
}

function renderInboxTools() {
  const mark = (name, on) => {
    const button = els.inboxTools.querySelector(`[data-inbox-tool="${name}"]`);
    if (button) button.setAttribute("aria-checked", String(Boolean(on)));
  };
  mark("autosaves", !state.hideAutosaves);
  mark("versions", state.groupVersions);
  mark("categories", state.groupCategories);
  const samples = els.inboxTools.querySelector('[data-inbox-tool="samples"]');
  if (samples) samples.hidden = state.view !== "missing";
}

els.inboxToolsBtn.addEventListener("click", () => {
  const open = els.inboxTools.hidden;
  renderInboxTools();
  els.inboxTools.hidden = !open;
  els.inboxToolsBtn.setAttribute("aria-expanded", String(open));
});

els.inboxTools.addEventListener("click", (event) => {
  const button = event.target.closest("[data-inbox-tool]");
  if (!button) return;
  const what = button.dataset.inboxTool;
  closeInboxTools();
  if (what === "autosaves") els.autosaveBtn.click();
  else if (what === "versions") els.versionsBtn.click();
  else if (what === "categories") els.groupCatsBtn.click();
  else if (what === "columns") els.columnsBtn.click();
  else if (what === "render") els.renderMissingBtn.click();
  else if (what === "review") els.reviewBtn.click();
  else if (what === "samples") els.samplesBtn.click();
});

document.addEventListener("pointerdown", (event) => {
  if (els.inboxTools.hidden) return;
  if (els.inboxTools.contains(event.target) || els.inboxToolsBtn.contains(event.target)) return;
  closeInboxTools();
}, true);

els.inboxRows.addEventListener("click", (event) => {
  const star = event.target.closest("[data-inbox-star]");
  if (star) {
    toggleFavorite(Number(star.dataset.inboxStar));
    return;
  }
  const versions = event.target.closest("[data-inbox-versions]");
  if (versions) {
    showProjectVersions(Number(versions.dataset.inboxVersions));
    return;
  }
  const more = event.target.closest("[data-inbox-more]");
  if (more) {
    const item = state.items.find((entry) => entry.id === Number(more.dataset.inboxMore));
    if (!item) return;
    const box = more.getBoundingClientRect();
    openRowMenu(box.left, box.bottom + 6, item);
    return;
  }
  const open = event.target.closest("[data-inbox-open]");
  if (open) {
    const id = Number(open.dataset.inboxOpen);
    selectInboxItem(id);
    toggleInboxAudio();
    return;
  }
  const row = event.target.closest("tr[data-id]");
  if (row) selectInboxItem(Number(row.dataset.id));
});

els.inboxRows.addEventListener("change", (event) => {
  const box = event.target.closest("[data-inbox-select]");
  if (!box) return;
  const id = Number(box.dataset.inboxSelect);
  if (box.checked) state.selected.add(id);
  else state.selected.delete(id);
  state.selectAnchor = null;
  renderInboxList();
  renderInboxChrome();
});

els.inboxRowAll.addEventListener("change", () => {
  if (els.inboxRowAll.checked) state.items.forEach((item) => state.selected.add(item.id));
  else state.items.forEach((item) => state.selected.delete(item.id));
  state.selectAnchor = null;
  renderInboxList();
  renderInboxChrome();
});

els.inboxPrev.addEventListener("click", () => {
  if (state.page <= 0) return;
  state.page -= 1;
  loadProjects();
});

els.inboxNext.addEventListener("click", () => {
  state.page += 1;
  loadProjects();
});

els.inboxStatus.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-inbox-status]");
  if (chip) setInboxStatus(chip.dataset.inboxStatus);
});

els.inboxDaw.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-inbox-daw]");
  if (chip) setInboxKind(chip.dataset.inboxDaw);
});

els.inboxSearch.addEventListener("input", () => {
  if (els.search.value === els.inboxSearch.value) return;
  els.search.value = els.inboxSearch.value;
  els.search.dispatchEvent(new Event("input"));
});

els.inboxSelectAll.addEventListener("change", () => {
  if (els.inboxSelectAll.checked) state.items.forEach((entry) => state.selected.add(entry.id));
  else state.items.forEach((entry) => state.selected.delete(entry.id));
  state.selectAnchor = null;
  renderInboxList();
  renderInboxChrome();
});

els.inboxScanBtn.addEventListener("click", () => startScan());

els.inboxFav.addEventListener("click", async () => {
  const ids = state.selected.size ? [...state.selected] : (inbox.id ? [inbox.id] : []);
  if (!ids.length) return;
  for (const id of ids) await toggleFavorite(id, true, true);
  toast(ids.length === 1 ? "Added to favorites." : `${ids.length} projects added to favorites.`);
  renderInboxChrome();
});

els.inboxSend.addEventListener("click", async () => {
  const item = inboxSendItem();
  if (!item) {
    toast("Pick one project to send.");
    return;
  }
  await wetransferListItem(item);
});

els.inboxPanel.addEventListener("click", (event) => {
  const grade = event.target.closest("[data-inbox-grade]");
  if (grade) {
    gradeInbox(Number(grade.dataset.inboxGrade));
    return;
  }
  const category = event.target.closest("[data-inbox-category]");
  if (category) {
    const raw = category.dataset.inboxCategory;
    gradeInbox(raw ? Number(raw) : null);
    return;
  }
  if (event.target.closest("[data-inbox-seek]")) {
    seekInboxAudio(event);
    return;
  }
  const action = event.target.closest("[data-inbox]");
  if (!action) return;
  const what = action.dataset.inbox;
  if (what === "play") toggleInboxAudio();
  else if (what === "prev") selectInboxSibling(-1);
  else if (what === "next") selectInboxSibling(1);
  else if (what === "shuffle") selectInboxSibling(1);
  else if (what === "categorize") toggleInboxPicker(action);
  else if (what === "expand") {
    const item = inboxItem();
    if (item) openDrawer(item.id);
  } else if (what === "clear") {
    inbox.painted = null;
    inbox.id = null;
    stopInboxAudio();
    renderInboxPanel(true);
  }
});

els.inboxPanel.addEventListener("change", (event) => {
  const field = event.target.closest("[data-inbox-note]");
  if (field) saveInboxNote(field);
});

// Wie het notitieveld verlaat zonder iets anders aan te klikken, houdt zijn
// tekst ook: blur bewaart wat er staat.
els.inboxPanel.addEventListener("blur", (event) => {
  const field = event.target.closest("[data-inbox-note]");
  if (field) saveInboxNote(field);
}, true);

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
  return "Normal";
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
    els.scanCounts.textContent = errors.length > 3 ? `${shown} · +${errors.length - 3} more` : shown;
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

async function toggleFavorite(id, value, noUndo = false) {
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
        star.textContent = result.favorite ? "★" : "☆";
        star.setAttribute("aria-pressed", result.favorite ? "true" : "false");
      }
    });
    if (state.drawerId === id) {
      els.drawerFav.classList.toggle("on", result.favorite);
    }
    if (state.stats) state.stats.favorites = Math.max(0, state.stats.favorites + (result.favorite ? 1 : -1));
    updateCounts();
    loadFacets();
    if (!noUndo) {
      toastUndo(result.favorite ? "Added to favorites." : "Removed from favorites.",
        () => toggleFavorite(id, !result.favorite, true));
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ------------------------------------------------------------- selectie */

function renderSelection() {
  // In de inbox hoort de selectie bij de kop van de pagina (versturen,
  // favorieten), niet bij de oude balk onderaan.
  if (inboxMode()) {
    els.bulkBar.hidden = true;
    markInboxSelection();
    return;
  }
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
  // Wat elk project had, per label gegroepeerd, voor Ongedaan maken.
  const before = new Map();
  for (const id of ids) {
    const item = state.items.find((entry) => entry.id === id);
    const key = item ? (item.label_id ?? null) : undefined;
    if (key === undefined) continue;
    if (!before.has(key)) before.set(key, []);
    before.get(key).push(id);
  }
  try {
    const result = await api("/api/projects/label", {
      method: "POST",
      body: { ids, label_id: labelId },
    });
    toastUndo(`${result.updated} project${result.updated === 1 ? "" : "s"} → ${label ? label.name : "no label"}`, async () => {
      for (const [previous, group] of before) {
        await api("/api/projects/label", { method: "POST", body: { ids: group, label_id: previous } });
      }
      await Promise.all([loadLabels(), loadFacets()]);
      await loadProjects();
      renderLabelbar();
    });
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
  const wereNot = ids.filter((id) => !(state.items.find((entry) => entry.id === id) || {}).favorite);
  try {
    const result = await api("/api/projects/favorite", {
      method: "POST",
      body: { ids, value: true },
    });
    toastUndo(`${result.updated} project${result.updated === 1 ? "" : "s"} marked as favorite.`, async () => {
      if (wereNot.length) await api("/api/projects/favorite", { method: "POST", body: { ids: wereNot, value: false } });
      await Promise.all([loadFacets(), loadProjects()]);
    });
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
        <span class="eyebrow">Timeline</span>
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

/* ------------------------------------------------------- compacte speler */

/* De preview-speler onderaan heeft eigen knoppen in plaats van de bediening
   van de browser: één afspeelknop en een balk die je kunt slepen om ergens
   in de track te springen. Het <audio>-element blijft de motor en staat
   onzichtbaar in de balk. */
const miniPlayer = { dragging: false, playing: false, raf: 0 };

function miniPlayerDuration() {
  const value = els.playerAudio.duration;
  return Number.isFinite(value) && value > 0 ? value : 0;
}

function updateMiniPlayer() {
  const audio = els.playerAudio;
  const duration = miniPlayerDuration();
  const current = Math.min(duration, Math.max(0, Number(audio.currentTime) || 0));
  const percent = duration ? (current / duration) * 100 : 0;
  els.playerFill.style.width = `${percent}%`;
  els.playerKnob.style.left = `${percent}%`;
  els.playerTime.textContent = `${fmtTime(current)} / ${fmtTime(duration)}`;
  els.playerTrack.setAttribute("aria-valuemax", String(Math.round(duration)));
  els.playerTrack.setAttribute("aria-valuenow", String(Math.round(current)));
  els.playerTrack.setAttribute("aria-valuetext", `${fmtTime(current)} / ${fmtTime(duration)}`);
  const playing = !audio.paused;
  if (miniPlayer.playing !== playing) {
    miniPlayer.playing = playing;
    els.playerToggleIcon.textContent = playing ? "❚❚" : "▶";
    els.playerToggle.setAttribute("aria-label", playing ? "Pause" : "Play");
    els.playerToggle.title = playing ? "Pause" : "Play";
  }
}

function stopMiniPlayerTicker() {
  if (miniPlayer.raf) cancelAnimationFrame(miniPlayer.raf);
  miniPlayer.raf = 0;
}

function startMiniPlayerTicker() {
  stopMiniPlayerTicker();
  const tick = () => {
    if (els.playerBar.hidden) {
      miniPlayer.raf = 0;
      return;
    }
    updateMiniPlayer();
    miniPlayer.raf = requestAnimationFrame(tick);
  };
  miniPlayer.raf = requestAnimationFrame(tick);
}

function toggleMiniPlayer() {
  const audio = els.playerAudio;
  if (!audio.src) return;
  if (audio.paused) {
    audio.play().catch(() => toast("The audio could not be played.", "error"));
  } else {
    audio.pause();
  }
}

function miniPlayerFraction(event) {
  const rect = els.playerTrack.getBoundingClientRect();
  if (!rect.width) return 0;
  return Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
}

function miniPlayerSeek(fraction) {
  const duration = miniPlayerDuration();
  if (!duration) return;
  els.playerAudio.currentTime = Math.max(0, Math.min(duration - 0.01, fraction * duration));
  updateMiniPlayer();
}

function moveMiniPlayerSeek(event) {
  if (!miniPlayer.dragging) return;
  miniPlayerSeek(miniPlayerFraction(event));
}

function endMiniPlayerSeek() {
  if (!miniPlayer.dragging) return;
  miniPlayer.dragging = false;
  els.playerBar.classList.remove("seeking");
  window.removeEventListener("pointermove", moveMiniPlayerSeek);
  window.removeEventListener("pointerup", endMiniPlayerSeek);
  window.removeEventListener("pointercancel", endMiniPlayerSeek);
  updateMiniPlayer();
}

function startMiniPlayerSeek(event) {
  if (miniPlayer.dragging) return;
  if (event.button !== undefined && event.button !== 0) return;
  if (!miniPlayerDuration()) return;
  event.preventDefault();
  miniPlayer.dragging = true;
  els.playerBar.classList.add("seeking");
  els.playerTrack.focus({ preventScroll: true });
  try {
    els.playerTrack.setPointerCapture?.(event.pointerId);
  } catch {
    /* Een synthetische aanwijzer heeft geen capture; het slepen werkt ook zonder. */
  }
  window.addEventListener("pointermove", moveMiniPlayerSeek);
  window.addEventListener("pointerup", endMiniPlayerSeek);
  window.addEventListener("pointercancel", endMiniPlayerSeek);
  miniPlayerSeek(miniPlayerFraction(event));
}

function onMiniPlayerKey(event) {
  const duration = miniPlayerDuration();
  if (!duration) return;
  const audio = els.playerAudio;
  const step = event.shiftKey ? 15 : 5;
  let target = null;
  if (event.key === "ArrowRight" || event.key === "ArrowUp") target = audio.currentTime + step;
  else if (event.key === "ArrowLeft" || event.key === "ArrowDown") target = Math.max(0, audio.currentTime - step);
  else if (event.key === "Home") target = 0;
  else if (event.key === "End") target = duration;
  else if (event.key === " " || event.key === "Spacebar") {
    event.preventDefault();
    event.stopPropagation();
    toggleMiniPlayer();
    return;
  }
  if (target === null) return;
  event.preventDefault();
  event.stopPropagation();
  audio.currentTime = Math.max(0, Math.min(duration, target));
  updateMiniPlayer();
}

function playSrc(url, title) {
  stopMusicPlayback();
  // Nooit twee dingen tegelijk: de tijdlijnspeler zwijgt als de mini-speler
  // begint, en andersom (togglePlayer pauzeert de mini-speler).
  if (songPlayer.playing) pausePlayer();
  const audio = els.playerAudio;
  if (audio.src.endsWith(url) && !audio.paused) {
    audio.pause();
    return;
  }
  els.playerTitle.textContent = title;
  if (!audio.src.endsWith(url)) audio.src = url;
  els.playerBar.hidden = false;
  document.body.classList.add("player-open");
  updateMiniPlayer();
  audio.play().catch(() => toast("The audio could not be played.", "error"));
}

const listFx = { id: null, timer: null };

/* BPM en toonsoort van een losse track (bounce, ontvangen muziek): "140 BPM · Am". */
function trackMusicMeta(track) {
  if (!track) return "";
  const bits = [];
  if (track.bpm) bits.push(`${fmtBpm(track.bpm)} BPM`);
  if (track.musical_key) bits.push(shortKey(track.musical_key));
  return bits.join(" · ");
}

/* Toonsoort: wat DAWScanner uit de render haalde of wat je zelf koos; bij Logic
   ook wat in het project zelf staat. "C# minor" toont als "C#m". */
function projectKey(item) {
  if (!item) return "";
  if (item.musical_key) return item.musical_key;
  const extra = item.extra && typeof item.extra === "object" ? item.extra : {};
  return extra.key || "";
}

const KEY_MAJORS = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
const KEY_MINORS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"];

/* In het projectpaneel: de toonsoort, met een keuzelijst om hem zelf te zetten.
   "Auto" laat DAWScanner hem uit de render halen; een eigen keuze blijft staan. */
function keySelectHtml(project) {
  const manual = project.key_checked !== null && project.key_checked !== undefined && project.key_checked < 0;
  const found = projectKey(project);
  const auto = manual ? tr("Auto") : found ? `${tr("Auto")}: ${shortKey(found)}` : `${tr("Auto")}: ${tr(project.preview_url ? "not sure" : "needs a render")}`;
  const option = (value) => `<option value="${esc(value)}"${manual && value === project.musical_key ? " selected" : ""}>${esc(shortKey(value))}</option>`;
  return `<select class="key-select" data-key-select aria-label="${esc(tr("Key"))}" title="${esc(tr("Found in the render; pick one yourself if it is wrong"))}">
    <option value=""${manual ? "" : " selected"}>${esc(auto)}</option>
    <optgroup label="${esc(tr("Minor"))}">${KEY_MINORS.map((tonic) => option(`${tonic} minor`)).join("")}</optgroup>
    <optgroup label="${esc(tr("Major"))}">${KEY_MAJORS.map((tonic) => option(`${tonic} major`)).join("")}</optgroup>
  </select>`;
}

function shortKey(key) {
  const [tonic, mode] = String(key || "").trim().split(/\s+/);
  if (!tonic) return "";
  return /^min/i.test(mode || "") ? `${tonic}m` : tonic;
}

/* Eén afspeelknop: de render als die er is, anders het project zelf (de tijdlijn). */
function playListItem(item) {
  if (!item) return;
  if (item.preview_url) playPreview(item);
  else toggleInlineFlp(item);
}

async function playPreview(item) {
  /* Net als overal: met de mixer, effecten en plugins. Bestaat die render nog
     niet, dan wordt hij gemaakt en speelt hij zodra hij klaar is. */
  clearTimeout(listFx.timer);
  listFx.id = item.id;
  let status = null;
  try {
    status = await api(`/api/projects/${item.id}/effects`, { method: "POST", body: { start: true } });
  } catch {
    status = null;
  }
  if (listFx.id !== item.id) return;
  if (status && status.state === "ready") {
    playSrc(status.url, item.title || item.name);
    return;
  }
  if (status && (status.state === "queued" || status.state === "running")) {
    if (status.progress === 0 || !listFx.told) toast("Rendering with effects — it starts playing when it is ready.");
    listFx.told = true;
    listFx.timer = setTimeout(() => { if (listFx.id === item.id) playPreview(item); }, 2000);
    return;
  }
  listFx.told = false;
  if (item.preview_url) {
    playSrc(item.preview_url, item.title || item.name);
    return;
  }
  toast(status && status.error ? status.error : "No render found next to this project (.wav/.mp3).", "error");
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
    container.innerHTML = '<p class="drawer-empty">No bounces or recordings found: not in the project, '
      + "not in a Bounces or Audio Files folder next to it. Bounce the song in Logic, or link a render.</p>";
    return;
  }
  // Geen render, wel een bounce: die is de mixdown, dus meteen als speler bovenaan.
  const bounce = !project.preview_url && files[0].kind === "bounce" ? files[0] : null;
  container.innerHTML = (bounce
    ? `<div class="review-render bundle-bounce">
        <span class="eyebrow">Bounce from Logic</span>
        <audio class="review-audio" controls preload="none" src="${esc(bounce.url)}"></audio>
        <span class="review-render-file" title="${esc(bounce.name)}">${esc(bounce.name)}</span>
      </div>`
    : "") + `<ul class="bundle-audio">${files.map((file) => `
    <li><button type="button" class="bundle-audio-item" data-play-src="${esc(file.url)}" data-play-title="${esc(file.name)}" title="${esc(file.name)}">
      <span class="bundle-audio-glyph" aria-hidden="true">▶</span>
      <span class="bundle-audio-name">${esc(file.name)}</span>
      ${file.kind === "bounce" ? '<span class="badge accent">bounce</span>' : ""}
    </button></li>`).join("")}</ul>`;
  container.addEventListener("click", (event) => {
    const button = event.target.closest("[data-play-src]");
    if (!button) return;
    playSrc(button.dataset.playSrc, button.dataset.playTitle);
  });
}

function closePlayer() {
  const audio = els.playerAudio;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  stopMiniPlayerTicker();
  miniPlayer.dragging = false;
  els.playerBar.classList.remove("seeking");
  els.playerBar.hidden = true;
  document.body.classList.remove("player-open");
  els.playerFill.style.width = "0%";
  els.playerKnob.style.left = "0%";
  els.playerTime.textContent = "0:00 / 0:00";
  miniPlayer.playing = false;
  els.playerToggleIcon.textContent = "▶";
  els.playerToggle.setAttribute("aria-label", "Play");
  els.playerToggle.title = "Play";
  els.playerTrack.setAttribute("aria-valuenow", "0");
  els.playerTrack.setAttribute("aria-valuemax", "0");
  els.playerTrack.setAttribute("aria-valuetext", "0:00");
}

function fillSettingsForm() {
  els.rootsInput.value = state.roots.join("\n");
  els.sampleRootsInput.value = state.sampleRoots.join("\n");
  els.pluginDirsInput.value = (state.pluginDirs || []).join("\n");
  els.mappingsInput.value = state.mappings.map((m) => `${m.from} = ${m.to}`).join("\n");
  els.indexSamplesInput.checked = Boolean(state.indexSamples);
  els.autoPreviewInput.checked = Boolean(state.autoPreview);
  els.exportDirInput.value = state.exportDir || "";
  els.shareEditInput.value = state.shareAllowEdit ? "1" : "0";
  els.shareNameInput.value = state.shareName || "";
  els.sendEmailInput.value = state.sendEmail || "";
  els.languageInput.value = state.language || (window.dawscannerI18n ? window.dawscannerI18n.lang : "en");
  els.effectsInput.value = window.DAWScannerThemes ? window.DAWScannerThemes.effects() : "full";
  loadInstalledPlugins(false);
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
  return window.DAWScannerThemes.varsFor(theme);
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
  const themes = window.DAWScannerThemes.list();
  const active = window.DAWScannerThemes.current();
  const customCount = themes.length - window.DAWScannerThemes.BUILTIN.length;
  els.themeGrid.innerHTML = themes.map((theme, index) => {
    const vars = themeVars(theme);
    const isActive = active.id === theme.id;
    const isCustom = index >= window.DAWScannerThemes.BUILTIN.length;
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
  if (!window.DAWScannerThemes) return 0;
  return window.DAWScannerThemes.list().length - window.DAWScannerThemes.BUILTIN.length;
}

function saveThemeDraft() {
  if (!window.DAWScannerThemes) return;
  const theme = window.DAWScannerThemes.saveCustom({
    name: els.themeName.value || `Own theme ${themeDraft.hue}°`,
    hue: themeDraft.hue,
    mode: themeDraft.mode,
  });
  window.DAWScannerThemes.apply(theme);
  els.themeName.value = "";
  renderThemes();
  els.themeSavedNote.hidden = false;
  toast(`Theme “${theme.name}” saved.`);
}

function renderSurfaces() {
  const list = window.DAWScannerThemes.SURFACES;
  const active = window.DAWScannerThemes.surface();
  els.surfaceModes.innerHTML = list.map((item) => `
    <button type="button" class="surface-chip${item.id === active ? " active" : ""}" data-surface-id="${esc(item.id)}" aria-pressed="${item.id === active}" title="${esc(item.hint)}">
      <span class="surface-demo" data-demo="${esc(item.id)}" aria-hidden="true"></span>
      <span class="surface-name">${esc(item.name)}</span>
    </button>`).join("");
  const current = list.find((item) => item.id === active);
  els.surfaceHint.textContent = current ? current.hint : "";
}

function openThemes() {
  if (!window.DAWScannerThemes) return;
  const active = window.DAWScannerThemes.current();
  themeDraft.hue = Number(active.hue);
  themeDraft.mode = active.mode;
  els.themeName.value = "";
  renderSurfaces();
  renderThemes();
  els.themesDialog.showModal();
}

function useTheme(id) {
  const theme = window.DAWScannerThemes.list().find((item) => item.id === id);
  if (!theme) return;
  window.DAWScannerThemes.apply(theme);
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

const SETTINGS_TABS = ["folders", "scanning", "sharing", "plugins", "appearance", "backups", "manual"];

function selectSettingsTab(name) {
  const tab = SETTINGS_TABS.includes(name) ? name : "folders";
  state.settingsTab = tab;
  for (const button of els.settingsDialog.querySelectorAll("[data-settings-tab]")) {
    const active = button.dataset.settingsTab === tab;
    button.setAttribute("aria-selected", String(active));
    button.tabIndex = active ? 0 : -1;
  }
  for (const pane of els.settingsDialog.querySelectorAll("[data-settings-pane]")) {
    pane.hidden = pane.dataset.settingsPane !== tab;
  }
  // De handleiding vult zichzelf pas als je hem opent.
  if (tab === "manual" && window.scannerGuide) window.scannerGuide.renderManual();
  if (tab === "plugins" && typeof loadSlowPlugins === "function") loadSlowPlugins();
}

function focusSettingsField(id) {
  const target = document.getElementById(id);
  if (!target || target.closest("[hidden]")) return;
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "center" });
}

function setSetupMode(enabled) {
  state.setupMode = Boolean(enabled);
  els.settingsDialog.classList.toggle("setup", state.setupMode);
  els.settingsTitle.textContent = state.setupMode ? "Welcome to DAWScanner" : "Settings";
  els.setupIntro.hidden = !state.setupMode;
  if (state.setupMode) selectSettingsTab("folders");
  updateSettingsAction();
}

function openSettings(tab = "", focusId = "") {
  fillSettingsForm();
  setSetupMode(false);
  selectSettingsTab(tab || state.settingsTab || "folders");
  if (!els.settingsDialog.open) els.settingsDialog.showModal();
  loadBackups();
  loadAccess();
  if (focusId) setTimeout(() => focusSettingsField(focusId), 30);
}

function openSetup() {
  fillSettingsForm();
  setSetupMode(true);
  selectSettingsTab("folders");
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
  // gevraagd heeft; deze knop laat die vraag stellen, zodat DAWScanner er ook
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
    const data = await api("/api/access/ask-macos", { method: "POST", body: {} });
    if (!data.prompted) {
      toast(data.detail || "This only works on macOS.");
      return;
    }
    const refused = (data.folders || []).filter((item) => item.state === "denied").length;
    toast(
      refused
        ? "macOS asked. Some folders were refused — check System Settings."
        : "macOS asked. DAWScanner now appears under Files and Folders."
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
        ? "Full Disk Access is open — add DAWScanner with + if it is not in the list."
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
    ? list.map((item) => `<li><span>${esc(item.name.replace(/^(scanner|dawscanner)-index-|\.sqlite3$/g, ""))}</span><span class="muted small">${fmtBytes(item.size)}</span></li>`).join("")
    : '<li class="muted small">No copies yet. The first one is made the next time the app starts.</li>';
}

async function backupNow() {
  els.backupNowBtn.disabled = true;
  els.backupNowBtn.textContent = "Copying…";
  try {
    const data = await api("/api/backups", { method: "POST", body: {} });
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

function showSettingsError(message, tab = "", focusId = "") {
  els.settingsError.textContent = message;
  els.settingsError.hidden = false;
  if (tab) selectSettingsTab(tab);
  if (focusId) setTimeout(() => focusSettingsField(focusId), 0);
}

async function saveSettings(event) {
  event.preventDefault();
  const wasSetup = state.setupMode;
  const roots = els.rootsInput.value.split("\n").map((line) => line.trim()).filter(Boolean);
  const sampleRoots = els.sampleRootsInput.value.split("\n").map((line) => line.trim()).filter(Boolean);
  const mappings = parseMappings(els.mappingsInput.value);
  const sendEmail = els.sendEmailInput.value.trim();
  if (!roots.length && state.setupMode) {
    showSettingsError("Choose your project folder via File manager… or type the path.", "folders", "rootsInput");
    return;
  }
  if (sendEmail && !EMAIL_LOOKS_OK.test(sendEmail)) {
    showSettingsError("That does not look like an email address.", "sharing", "sendEmailInput");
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
        showSettingsError(`No access to the disk: ${denied}. Choose the folder again via File manager…`, "folders", "rootsInput");
        return;
      }
    } catch (error) {
      showSettingsError(error.message, "folders", "rootsInput");
      return;
    }
  }
  if (mappings === null) {
    showSettingsError("Path mappings have to look like “D:\\Samples = /mnt/share/Samples”.", "folders", "mappingsInput");
    return;
  }
  // Alleen opnieuw scannen als er iets veranderde dat de scan raakt; een naam,
  // e-mail of exportmap aanpassen hoeft niet de hele library door te lopen.
  const scanKey = (value) => JSON.stringify(value);
  const needsScan = wasSetup
    || scanKey(roots) !== scanKey(state.roots || [])
    || scanKey(sampleRoots) !== scanKey(state.sampleRoots || [])
    || scanKey(mappings) !== scanKey(state.mappings || [])
    || els.indexSamplesInput.checked !== Boolean(state.indexSamples);
  try {
    const saved = await api("/api/settings", {
      method: "PUT",
      body: {
        roots,
        sample_roots: sampleRoots,
        mappings,
        index_samples: els.indexSamplesInput.checked,
        auto_preview: els.autoPreviewInput.checked,
        scan_speed: state.scanSpeed,
        export_dir: lastPathValue(els.exportDirInput.value),
        share_name: els.shareNameInput.value.trim(),
        send_email: sendEmail,
        share_allow_edit: els.shareEditInput.value === "1",
        plugin_dirs: els.pluginDirsInput.value.split("\n").map((line) => line.trim()).filter(Boolean),
      },
    });
    state.pluginDirs = saved.plugin_dirs || [];
    state.shareName = saved.share_name || "";
    state.sendEmail = saved.send_email || "";
    state.shareAllowEdit = Boolean(saved.share_allow_edit);
    state.roots = saved.roots;
    state.sampleRoots = saved.sample_roots;
    state.mappings = saved.mappings;
    state.indexSamples = saved.index_samples;
    state.autoPreview = saved.auto_preview !== false;
    state.exportDir = saved.export_dir || "";
    state.onboarded = Boolean(saved.onboarded);
    setSetupMode(false);
    els.settingsDialog.close();
    toast(wasSetup ? "Access confirmed — settings saved." : "Settings saved.");
    if (needsScan) startScan();
    // De eerste keer: na het kiezen van de mappen de welkomstkaart (rondleiding of handleiding).
    if (wasSetup && !state.tourDone) setTimeout(() => window.scannerGuide.onboard(), 900);
  } catch (error) {
    showSettingsError(error.message);
  }
}

/* ------------------------------------------------------- muziekalbums */
/* Een album is een geordende lijst nummers, geen map op schijf. De server
   bewaart de volgorde en de paden; de browser speelt via
   /api/music/tracks/<id>/audio. De speler onderaan heeft dezelfde sleepbare
   balk als de preview-speler, maar een eigen <audio>, zodat een album kan
   doorlopen en de preview ernaast niet in de weg zit. */

const music = {
  data: null, albumId: null, packId: null, tab: "albums",
  index: -1, dragging: false, raf: 0, dialogId: null, packDialog: null,
  // De wand heeft een eigen wachtrij, zodat een tegel uit de bibliotheek
  // speelt zonder dat je eerst een album hoeft te openen.
  queue: null, tile: null, scan: null, scanFolder: "",
};

function currentMusicPack() {
  return (music.data && music.data.pack) || null;
}

function musicTracks() {
  if (music.queue) return music.queue;
  if (music.tab === "shared") return (currentMusicPack() && currentMusicPack().tracks) || [];
  return (music.data && music.data.album && music.data.album.tracks) || [];
}

function musicFactLine(album) {
  const count = album.track_count || 0;
  const parts = [`${count} ${count === 1 ? "song" : "songs"}`];
  if (album.duration) parts.push(fmtTime(album.duration));
  if (album.artist) parts.push(album.artist);
  if (album.from_name) parts.push(`from ${album.from_name}`);
  if (album.missing) parts.push(`${album.missing} missing`);
  return parts.join(" · ");
}

function musicAlbumsHtml(albums, activeId) {
  if (!albums.length) {
    return '<li class="empty-note">No albums yet. Make one and add your bounces, or open an album someone sent you.</li>';
  }
  return albums.map((album) => `
    <li><button type="button" class="music-album${album.id === activeId ? " active" : ""}" data-music-album="${album.id}" aria-pressed="${album.id === activeId}">
      <span class="music-album-name" title="${esc(album.name)}">${esc(album.name)}</span>
      <span class="music-album-meta">${esc(musicFactLine(album))}</span>
    </button></li>`).join("");
}

function musicPackMeta(pack) {
  const count = pack.track_count || 0;
  const parts = [];
  if (pack.from_name) parts.push(`from ${pack.from_name}`);
  parts.push(`${count} ${count === 1 ? "song" : "songs"}`);
  if (pack.created_at) parts.push(fmtDate(pack.created_at));
  return parts.join(" · ");
}

/* Wat er met de audio gebeurde toen je een album weghaalde: mee verwijderd, of
   blijven staan omdat je eigen album hem nog gebruikt. */
function audioGoneMessage(what, data) {
  const count = Number(data && data.removed) || 0;
  if (!count) return `${what}. Your own audio stayed where it was.`;
  return `${what}, with ${count} audio file${count === 1 ? "" : "s"} from your computer.`;
}

function musicPacksHtml(packs, activeId) {
  if (!packs.length) {
    return '<li class="empty-note">Nothing shared with you yet. Open a zip a producer sent you and it lands here, ready to go into an album.</li>';
  }
  return packs.map((pack) => `
    <li><button type="button" class="music-album${pack.id === activeId ? " active" : ""}" data-music-pack="${pack.id}" aria-pressed="${pack.id === activeId}">
      <span class="music-album-name" title="${esc(pack.name)}">${esc(pack.name)}</span>
      <span class="music-album-meta">${esc(musicPackMeta(pack))}</span>
    </button></li>`).join("");
}

function musicPackHtml(pack) {
  if (!pack) {
    return '<div class="music-empty"><p>No shared music selected.</p>'
      + '<p class="hint">Open a zip someone sent you with <b>⇣ Open received…</b>. Stay in this tab to listen and build an album from it.</p></div>';
  }
  /* Eerst bepalen of de afzender aanpassen toestaat: de trackrijen hieronder
     gebruiken het al. */
  const editable = Boolean(pack.allow_edit);
  const tracks = pack.tracks || [];
  const rows = tracks.length ? tracks.map((track, index) => {
    const meta = [
      track.artist,
      track.duration ? fmtTime(track.duration) : "",
      trackMusicMeta(track),
      (track.format || "").toUpperCase(),
      track.exists ? "" : "missing",
    ].filter(Boolean).join(" · ");
    return `<li class="music-track${track.exists ? "" : " missing"}">
      <span class="music-track-index">${index + 1}</span>
      <button type="button" class="music-track-play" data-music-track-play="${index}" aria-label="Play ${esc(track.title || track.name)}" title="Play">▶</button>
      <span class="music-track-main">
        <span class="music-track-name" title="${esc(track.name)}">${esc(track.title || track.name)}</span>
        <span class="music-track-meta">${esc(meta)}</span>
      </span>
      <span class="music-track-actions">
        <button type="button" class="icon-btn" data-pack-add-track="${track.id}" title="Add to album" aria-label="Add to album"${track.exists ? "" : " disabled"}>＋</button>
        ${editable ? `<button type="button" class="icon-btn" data-pack-move="up" data-track-id="${track.id}" title="Move up" aria-label="Move up"${index === 0 ? " disabled" : ""}>↑</button>
        <button type="button" class="icon-btn" data-pack-move="down" data-track-id="${track.id}" title="Move down" aria-label="Move down"${index === tracks.length - 1 ? " disabled" : ""}>↓</button>
        <button type="button" class="icon-btn" data-pack-remove-track="${track.id}" title="Remove from this shared album" aria-label="Remove from this shared album">✕</button>` : ""}
      </span>
    </li>`;
  }).join("") : '<li class="music-empty">This pack has no music in it.</li>';
  const note = pack.note ? `<p class="music-album-note">“${esc(pack.note)}”</p>` : "";
  const facts = [
    `${tracks.length} ${tracks.length === 1 ? "song" : "songs"}`,
    pack.duration ? fmtTime(pack.duration) : "",
    pack.from_name ? `from ${pack.from_name}` : "",
    pack.created_at ? fmtDate(pack.created_at) : "",
  ].filter(Boolean).join(" · ");
  return `<div class="music-editor-head">
    <div class="music-editor-title">
      <div class="eyebrow">Shared with you</div>
      <h2 class="music-album-name">${esc(pack.name)}</h2>
      <p class="music-album-meta">${esc(facts)}</p>
      ${note}
      <p class="share-badge ${editable ? "can-edit" : "read-only"}">${editable
        ? "The sender lets you change this tracklist"
        : "Listen-only: the sender did not allow changes"}</p>
    </div>
    <div class="music-editor-actions">
      <button type="button" class="btn btn-primary btn-mini" data-pack-play-all${tracks.length ? "" : " disabled"}>▶ Play</button>
      <button type="button" class="btn btn-ghost btn-mini" data-pack-album${tracks.length ? "" : " disabled"} title="Start a new album with every song in this pack">+ New album</button>
      ${editable ? `<button type="button" class="btn btn-ghost btn-mini" data-pack-rename title="Rename this shared album">Rename</button>` : ""}
      <button type="button" class="btn btn-ghost btn-mini" data-pack-add-all${tracks.length ? "" : " disabled"}>Add to album…</button>
      <button type="button" class="icon-btn" data-pack-folder title="Show the unpacked folder" aria-label="Show the unpacked folder"${pack.folder_exists ? "" : " disabled"}>${FOLDER_ICON}</button>
      <button type="button" class="icon-btn" data-pack-forget title="Delete this shared album and its audio from your computer" aria-label="Delete this shared album">✕</button>
    </div>
  </div>
  <ol class="music-tracks">${rows}</ol>
  <p class="hint music-pack-hint">${editable
    ? "The sender lets you change this tracklist here: reorder with ↑ ↓ and take songs out with ✕. The audio stays on disk, and your own new album is never touched."
    : "This is not an album yet. Add a song to an album with ＋, or make a new album from the whole pack. The sender sent it listen-only, so its tracklist stays exactly as it arrived."}</p>`;
}

function musicEditorHtml(album) {
  if (!album) {
    return '<div class="music-empty"><p>No album selected.</p>'
      + '<p class="hint">Make a new album, or open one you received.</p></div>';
  }
  const tracks = album.tracks || [];
  const rows = tracks.length ? tracks.map((track, index) => {
    const meta = [
      track.artist,
      track.duration ? fmtTime(track.duration) : "",
      trackMusicMeta(track),
      (track.format || "").toUpperCase(),
      track.exists ? "" : "missing",
    ].filter(Boolean).join(" · ");
    return `<li class="music-track${track.exists ? "" : " missing"}">
      <span class="music-track-index">${index + 1}</span>
      <button type="button" class="music-track-play" data-music-track-play="${index}" aria-label="Play ${esc(track.title || track.name)}" title="Play">▶</button>
      <span class="music-track-main">
        <span class="music-track-name" title="${esc(track.name)}">${esc(track.title || track.name)}</span>
        <span class="music-track-meta">${esc(meta)}</span>
      </span>
      <span class="music-track-actions">
        <button type="button" class="icon-btn" data-music-track-move="up" data-track-id="${track.id}" title="Move up" aria-label="Move up"${index === 0 ? " disabled" : ""}>↑</button>
        <button type="button" class="icon-btn" data-music-track-move="down" data-track-id="${track.id}" title="Move down" aria-label="Move down"${index === tracks.length - 1 ? " disabled" : ""}>↓</button>
        <button type="button" class="icon-btn" data-music-track-remove="${track.id}" title="Remove from this album" aria-label="Remove from this album">✕</button>
      </span>
    </li>`;
  }).join("") : '<li class="music-empty">This album is empty. Add your own bounces, or a track someone sent you.</li>';
  const note = album.note ? `<p class="music-album-note">“${esc(album.note)}”</p>` : "";
  return `<div class="music-editor-head">
    <div class="music-editor-title">
      <div class="eyebrow">Album</div>
      <h2 class="music-album-name">${esc(album.name)}</h2>
      <p class="music-album-meta">${esc(musicFactLine(album))}</p>
      ${note}
    </div>
    <div class="music-editor-actions">
      <button type="button" class="btn btn-primary btn-mini" data-music-play-all${tracks.length ? "" : " disabled"}>▶ Play</button>
      <label class="music-allow-edit" title="Whether the other producer may change the tracklist of this zip">
        <input type="checkbox" data-music-allow-edit${state.shareAllowEdit ? " checked" : ""}> Let them edit
      </label>
      <button type="button" class="btn btn-ghost btn-mini" data-music-share${tracks.length ? "" : " disabled"} title="Make a zip in your export folder">Make zip</button>
      <button type="button" class="btn btn-ghost btn-mini" data-music-plan-release title="Plan this album as a release with a date, a distributor and splits">Plan as release…</button>
      <button type="button" class="btn btn-ghost btn-mini" data-music-edit>Edit</button>
      <button type="button" class="btn btn-ghost btn-mini" data-music-delete>Delete</button>
    </div>
  </div>
  ${musicMaterialsHtml(album)}
  <ol class="music-tracks">${rows}</ol>
  <div class="music-add">
    <button type="button" class="btn btn-ghost btn-mini" data-music-add>+ Add music…</button>
    <button type="button" class="btn btn-ghost btn-mini" data-music-library>From library</button>
    <span class="hint">mp3, wav, aiff, flac, m4a…</span>
  </div>`;
}

/* Materiaal bij een album: één hoes, video's, notities en een whiteboard.
   De hoes en de video's blijven op schijf staan; alleen het album onthoudt
   waar ze zijn. Notities en het bord horen bij het album zelf. */

function musicCoverHtml(album) {
  const cover = album.cover;
  if (cover) {
    return `<figure class="music-cover has-cover">
      <img src="${cover.url}" alt="Cover of ${esc(album.name)}" loading="lazy">
      <figcaption>
        <button type="button" class="btn btn-ghost btn-mini" data-music-cover-add>Replace cover…</button>
        <button type="button" class="icon-btn" data-music-asset-remove="${cover.id}" title="Remove the cover; the image stays on disk" aria-label="Remove the cover">✕</button>
      </figcaption>
      ${cover.exists ? "" : '<p class="hint">That image is no longer on this disk.</p>'}
    </figure>`;
  }
  return `<figure class="music-cover">
    <div class="music-cover-empty">
      <span class="music-cover-icon" aria-hidden="true">▣</span>
      <span>No cover yet</span>
    </div>
    <figcaption><button type="button" class="btn btn-ghost btn-mini" data-music-cover-add>+ Cover…</button></figcaption>
  </figure>`;
}

function musicNotesHtml(album) {
  const notes = album.notes || [];
  const rows = notes.map((note) => `<li class="music-note" data-note-id="${note.id}">
      <div class="music-note-head">
        <span class="music-note-date">${esc(fmtDate(note.created_at))}</span>
        <span class="music-note-actions">
          <button type="button" class="icon-btn" data-music-note-edit="${note.id}" title="Edit this note" aria-label="Edit this note">✎</button>
          <button type="button" class="icon-btn" data-music-note-remove="${note.id}" title="Delete this note" aria-label="Delete this note">✕</button>
        </span>
      </div>
      <p class="music-note-body">${esc(note.body)}</p>
    </li>`).join("");
  return `<ul class="music-notes">${rows || '<li class="empty-note">No notes yet. Write down what needs to change and it stays with this album.</li>'}</ul>`;
}

function musicVideosHtml(album) {
  const videos = album.videos || [];
  const rows = videos.map((video) => `<li class="music-video${video.exists ? "" : " missing"}">
      ${video.exists
        ? `<video controls preload="metadata" src="${video.url}"></video>`
        : '<div class="music-video-missing">That video is no longer on this disk.</div>'}
      <div class="music-video-meta">
        <span class="music-video-name" title="${esc(video.name)}">${esc(video.name)}</span>
        <button type="button" class="icon-btn" data-music-asset-remove="${video.id}" title="Remove from this album; the file stays" aria-label="Remove this video">✕</button>
      </div>
    </li>`).join("");
  return `<ul class="music-videos">${rows || '<li class="empty-note">No footage yet. Add a clip you want to use for this album.</li>'}</ul>`;
}

function musicMaterialsHtml(album) {
  const noteCount = (album.notes || []).length;
  const videoCount = (album.videos || []).length;
  const boardData = (album.board && album.board.data) || null;
  const boardCount = boardData
    ? (boardData.strokes || []).length + (boardData.ideas || []).length : 0;
  return `<div class="music-materials">
    ${musicCoverHtml(album)}
    <div class="music-materials-main">
      <section class="music-material">
        <div class="music-material-head">
          <h3>Notes <span class="count">${noteCount || ""}</span></h3>
          <span class="hint">Only for you: these stay in DAWScanner and do not travel with the zip.</span>
        </div>
        <div class="music-note-compose">
          <textarea id="musicNoteInput" rows="2" maxlength="2000" placeholder="What needs to change, which take wins, the deadline…"></textarea>
          <button type="button" class="btn btn-ghost btn-mini" data-music-note-add>Add note</button>
        </div>
        ${musicNotesHtml(album)}
      </section>
      <section class="music-material">
        <div class="music-material-head">
          <h3>Video footage <span class="count">${videoCount || ""}</span></h3>
          <button type="button" class="btn btn-ghost btn-mini" data-music-video-add>+ Video…</button>
        </div>
        ${musicVideosHtml(album)}
      </section>
      <section class="music-material">
        <div class="music-material-head">
          <h3>Whiteboard <span class="count">${boardCount || ""}</span></h3>
          <button type="button" class="btn btn-ghost btn-mini" data-music-board>Open whiteboard</button>
        </div>
        <p class="hint">Sketch the arrangement, drop ideas on the board and drag them where they belong. It is saved with the album.</p>
      </section>
    </div>
  </div>`;
}

/* -------------------------------------------------------- whiteboard */
/* Het bord is een canvas met vaste maten (1600×960), zodat een tekening op
   elke schermbreedte op dezelfde plek staat: de browser schaalt het canvas
   en de ideekaartjes mee. Streken en tekst gaan als JSON naar de index. */

const board = {
  albumId: null, strokes: [], ideas: [], tool: "pen", color: "#111827", width: 3,
  drawing: null, dragging: null, dirty: false,
};

const BOARD_W = 1600;
const BOARD_H = 960;

function boardCtx() {
  return els.boardCanvas.getContext("2d");
}

function boardStroke(stroke) {
  if (!stroke || !stroke.p || stroke.p.length < 2) return;
  const ctx = boardCtx();
  const erase = stroke.c === "erase";
  ctx.save();
  ctx.globalCompositeOperation = erase ? "destination-out" : "source-over";
  ctx.strokeStyle = erase ? "#000" : stroke.c;
  ctx.lineWidth = stroke.w;
  ctx.beginPath();
  ctx.moveTo(stroke.p[0][0], stroke.p[0][1]);
  for (let index = 1; index < stroke.p.length; index += 1) {
    ctx.lineTo(stroke.p[index][0], stroke.p[index][1]);
  }
  ctx.stroke();
  ctx.restore();
}

function boardRender() {
  const canvas = els.boardCanvas;
  const ctx = boardCtx();
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const stroke of board.strokes) boardStroke(stroke);
  if (board.drawing) boardStroke(board.drawing);
}

function boardIdeasRender() {
  els.boardIdeas.innerHTML = board.ideas.map((idea, index) => `
    <div class="board-idea" data-board-idea="${index}" style="left:${(idea.x / BOARD_W) * 100}%;top:${(idea.y / BOARD_H) * 100}%;--idea:${esc(idea.c || "#ffe066")}">
      <span class="board-idea-grip" title="Drag this idea" aria-hidden="true">⠿</span>
      <textarea class="board-idea-text" rows="2" maxlength="400" data-board-idea-text="${index}" aria-label="Idea" placeholder="An idea…">${esc(idea.text || "")}</textarea>
      <button type="button" class="icon-btn board-idea-remove" data-board-idea-remove="${index}" aria-label="Remove this idea">✕</button>
    </div>`).join("");
}

function boardMarkDirty() {
  board.dirty = true;
  els.boardStatus.textContent = "Unsaved changes";
}

function boardToolUi() {
  for (const swatch of els.boardColors.querySelectorAll("[data-board-color]")) {
    swatch.setAttribute("aria-pressed", String(swatch.dataset.boardColor === board.color));
  }
  for (const button of els.boardDialog.querySelectorAll("[data-board-size]")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.boardSize) === board.width));
  }
  for (const button of els.boardDialog.querySelectorAll("[data-board-mode]")) {
    button.setAttribute("aria-pressed", String(button.dataset.boardMode === board.tool));
  }
}

function boardPoint(event) {
  const canvas = els.boardCanvas;
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return [0, 0];
  return [
    Math.round(((event.clientX - rect.left) / rect.width) * canvas.width * 10) / 10,
    Math.round(((event.clientY - rect.top) / rect.height) * canvas.height * 10) / 10,
  ];
}

function boardDown(event) {
  if (event.button !== undefined && event.button !== 0) return;
  event.preventDefault();
  try {
    els.boardCanvas.setPointerCapture?.(event.pointerId);
  } catch {
    /* Een synthetische aanwijzer heeft geen capture; tekenen werkt ook zonder. */
  }
  const erase = board.tool === "erase";
  board.drawing = {
    c: erase ? "erase" : board.color,
    w: erase ? board.width * 4 : board.width,
    p: [boardPoint(event)],
  };
  board.dirty = true;
}

function boardMove(event) {
  if (!board.drawing) return;
  const point = boardPoint(event);
  const last = board.drawing.p[board.drawing.p.length - 1];
  if (Math.abs(point[0] - last[0]) < 1 && Math.abs(point[1] - last[1]) < 1) return;
  board.drawing.p.push(point);
  boardRender();
}

function boardUp() {
  if (!board.drawing) return;
  if (board.drawing.p.length < 2) {
    board.drawing.p.push([...board.drawing.p[0]]);
  }
  board.strokes.push(board.drawing);
  board.drawing = null;
  boardRender();
  boardMarkDirty();
}

function boardIdeaDown(event) {
  const grip = event.target.closest(".board-idea-grip");
  if (!grip) return;
  const card = grip.closest(".board-idea");
  if (!card) return;
  const index = Number(card.dataset.boardIdea);
  const rect = els.boardCanvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const idea = board.ideas[index];
  if (!idea) return;
  event.preventDefault();
  board.dragging = {
    index, card, idea,
    scaleX: BOARD_W / rect.width,
    scaleY: BOARD_H / rect.height,
    startX: event.clientX, startY: event.clientY,
    x: idea.x, y: idea.y,
  };
  window.addEventListener("pointermove", boardIdeaMove);
  window.addEventListener("pointerup", boardIdeaUp);
}

function boardIdeaMove(event) {
  const drag = board.dragging;
  if (!drag) return;
  const idea = drag.idea;
  idea.x = Math.max(0, Math.min(BOARD_W - 190, drag.x + (event.clientX - drag.startX) * drag.scaleX));
  idea.y = Math.max(0, Math.min(BOARD_H - 80, drag.y + (event.clientY - drag.startY) * drag.scaleY));
  drag.card.style.left = `${(idea.x / BOARD_W) * 100}%`;
  drag.card.style.top = `${(idea.y / BOARD_H) * 100}%`;
  board.dirty = true;
}

function boardIdeaUp() {
  board.dragging = null;
  window.removeEventListener("pointermove", boardIdeaMove);
  window.removeEventListener("pointerup", boardIdeaUp);
  boardMarkDirty();
}

function boardAddIdea() {
  board.ideas.push({
    x: 60 + (board.ideas.length % 5) * 40,
    y: 60 + (board.ideas.length % 4) * 40,
    text: "", c: "#ffe066",
  });
  boardIdeasRender();
  boardMarkDirty();
  const field = els.boardIdeas.querySelector(`[data-board-idea-text="${board.ideas.length - 1}"]`);
  if (field) field.focus();
}

function openBoard(album) {
  if (!album) return;
  const data = (album.board && album.board.data) || {};
  board.albumId = album.id;
  board.strokes = (Array.isArray(data.strokes) ? data.strokes : []).map((stroke) => ({
    c: stroke.c || "#111827",
    w: Number(stroke.w) || 3,
    p: (stroke.p || []).map((point) => [Number(point[0]) || 0, Number(point[1]) || 0]),
  }));
  board.ideas = (Array.isArray(data.ideas) ? data.ideas : []).map((idea) => ({
    x: Number(idea.x) || 0, y: Number(idea.y) || 0,
    text: String(idea.text || ""), c: idea.c || "#ffe066",
  }));
  board.tool = "pen";
  board.width = 3;
  board.color = "#111827";
  board.drawing = null;
  board.dragging = null;
  board.dirty = false;
  els.boardTitle.textContent = `Whiteboard — ${album.name}`;
  els.boardStatus.textContent = album.board && album.board.updated_at
    ? `Saved ${fmtDate(album.board.updated_at)}` : "Not saved yet";
  boardRender();
  boardIdeasRender();
  boardToolUi();
  if (!els.boardDialog.open) els.boardDialog.showModal();
}

async function saveBoard() {
  if (!board.albumId) return;
  els.boardSave.disabled = true;
  try {
    const ideas = board.ideas.filter((idea) => idea.text.trim());
    const data = await api(`/api/music/albums/${board.albumId}/board`, {
      method: "POST",
      body: { board: { strokes: board.strokes, ideas } },
    });
    board.dirty = false;
    els.boardStatus.textContent = `Saved ${fmtDate(data.updated_at)}`;
    if (music.data && music.data.album && music.data.album.id === board.albumId) {
      music.data.album.board = { data: data.board, updated_at: data.updated_at };
    }
    toast("Whiteboard saved.");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    els.boardSave.disabled = false;
  }
}

/* -------------------------------------------------- zoeken op audionaam */
/* Naast je muziekkraam doorzoekt dit de audio-index: elk bestand dat de
   audioscan vond. Zo vind je een oude bounce of sample op naam terug, ook als
   hij nog in geen album zit. */

let musicSearchTimer = 0;

function musicSearchResultsHtml(data) {
  const items = (data && data.items) || [];
  if (!items.length) {
    return `<li class="empty-note">Nothing found for “${esc((data && data.term) || "")}”. Try a shorter word, or add the file with <b>+ Add music…</b>.</li>`;
  }
  return items.map((item) => {
    const meta = [
      item.artist,
      item.duration ? fmtTime(item.duration) : "",
      (item.format || "").toUpperCase(),
      item.kind === "file" ? (item.dir || "on this disk") : "in your music",
    ].filter(Boolean).join(" · ");
    const key = item.kind === "track" ? `track:${item.id}` : `file:${item.audio_id}`;
    return `<li class="music-library-item${item.kind === "file" ? " on-disk" : ""}">
      <span class="music-library-main">
        <span class="music-library-name" title="${esc(item.name)}">${esc(item.title || item.name)}</span>
        <span class="music-library-meta">${esc(meta)}</span>
      </span>
      <button type="button" class="btn btn-ghost btn-mini" data-music-search-add="${key}">Add</button>
    </li>`;
  }).join("");
}

async function runMusicSearch(term) {
  const text = String(term || "").trim();
  if (text.length < 2) {
    els.musicLibraryResults.hidden = true;
    els.musicLibraryResults.innerHTML = "";
    els.musicLibrarySearchHint.hidden = true;
    els.musicLibraryList.hidden = false;
    return;
  }
  try {
    const data = await api(`/api/music/search?q=${encodeURIComponent(text)}`);
    els.musicLibraryResults.innerHTML = musicSearchResultsHtml(data);
    els.musicLibraryResults.hidden = false;
    els.musicLibraryList.hidden = true;
    els.musicLibrarySearchHint.hidden = false;
    els.musicLibrarySearchHint.textContent = `${data.total} result${data.total === 1 ? "" : "s"} by name, in your music and in the audio index.`;
  } catch (error) {
    toast(error.message, "error");
  }
}

async function addMusicSearchResult(button) {
  if (!music.albumId) {
    toast("Choose an album first.", "error");
    return;
  }
  const [kind, rawId] = String(button.dataset.musicSearchAdd || "").split(":");
  const id = Number(rawId);
  if (!Number.isFinite(id) || id <= 0) return;
  button.disabled = true;
  try {
    const album = kind === "file"
      ? await api(`/api/music/albums/${music.albumId}/add`, { method: "POST", body: { audio_id: id } })
      : await api(`/api/music/albums/${music.albumId}/tracks`, { method: "POST", body: { track_ids: [id] } });
    if (album) {
      music.data.album = album;
      const listAlbum = music.data.albums.find((item) => item.id === album.id);
      if (listAlbum) {
        listAlbum.track_count = album.track_count;
        listAlbum.duration = album.duration;
      }
      renderMusic();
      renderMusicLibrary();
      await runMusicSearch(els.musicLibrarySearch.value);
      toast(`Added to “${album.name}”.`);
    }
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

/* ------------------------------------------------- albummateriaal-acties */

async function pickMusicAsset(kind, button) {
  if (!music.albumId) return;
  button.disabled = true;
  try {
    const result = await api(`/api/music/albums/${music.albumId}/assets`, {
      method: "POST", body: { kind },
    });
    if (result.cancelled) return;
    if (result.errors && result.errors.length) toast(result.errors[0], "error");
    if (result.album) {
      music.data.album = result.album;
      renderMusic();
      toast(kind === "cover" ? "Cover added." : `${result.added} video${result.added === 1 ? "" : "s"} added.`);
    }
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function removeMusicAsset(button) {
  if (!music.albumId) return;
  if (!window.confirm("Remove this from the album? The file stays on disk.")) return;
  button.disabled = true;
  try {
    const album = await api(
      `/api/music/albums/${music.albumId}/assets/${button.dataset.musicAssetRemove}`,
      { method: "DELETE" },
    );
    if (album) {
      music.data.album = album;
      renderMusic();
      toast("Removed from the album; the file was left alone.");
    }
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function addMusicNote(button) {
  if (!music.albumId) return;
  const field = $("musicNoteInput");
  const body = field ? field.value.trim() : "";
  if (!body) {
    if (field) field.focus();
    return;
  }
  button.disabled = true;
  try {
    const album = await api(`/api/music/albums/${music.albumId}/notes`, {
      method: "POST", body: { body },
    });
    if (album) {
      music.data.album = album;
      renderMusic();
      toast("Note added.");
    }
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

function startNoteEdit(noteId) {
  const item = els.musicEditor.querySelector(`[data-note-id="${noteId}"]`);
  if (!item) return;
  const body = item.querySelector(".music-note-body");
  if (!body) return;
  const text = body.textContent;
  body.outerHTML = `<div class="music-note-edit">
      <textarea rows="3" maxlength="2000" data-note-edit-field="${noteId}">${esc(text)}</textarea>
      <span class="music-note-edit-actions">
        <button type="button" class="btn btn-primary btn-mini" data-music-note-save="${noteId}">Save</button>
        <button type="button" class="btn btn-ghost btn-mini" data-music-note-cancel="${noteId}">Cancel</button>
      </span>
    </div>`;
  const field = item.querySelector(`[data-note-edit-field="${noteId}"]`);
  if (field) field.focus();
}

async function saveNoteEdit(noteId) {
  const field = els.musicEditor.querySelector(`[data-note-edit-field="${noteId}"]`);
  const body = field ? field.value.trim() : "";
  if (!body) {
    if (field) field.focus();
    return;
  }
  try {
    const album = await api(`/api/music/notes/${noteId}`, { method: "PATCH", body: { body } });
    if (album) {
      music.data.album = album;
      renderMusic();
      toast("Note saved.");
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

async function removeMusicNote(noteId) {
  if (!window.confirm("Delete this note?")) return;
  try {
    const album = await api(`/api/music/notes/${noteId}`, { method: "DELETE" });
    if (album) {
      music.data.album = album;
      renderMusic();
      toast("Note deleted.");
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ------------------------------------------------------- de muziekwand */
/* De bibliotheek als ruimtelijke wand: één tegel per track, met een golf die
   bij die track hoort. Zonder tracks opent de zoekactie meteen, want dan is
   zoeken de eerste stap: naam intypen, kijken wat er op deze computer staat en
   kiezen wat erin gaat. */

function explorerLibrary() {
  return (music.data && music.data.library) || [];
}

function explorerBars(seed, count = 24) {
  let value = 2166136261;
  for (const char of String(seed)) {
    value ^= char.charCodeAt(0);
    value = Math.imul(value, 16777619) >>> 0;
  }
  const bars = [];
  for (let index = 0; index < count; index += 1) {
    value = Math.imul(value ^ (index + 1), 16777619) >>> 0;
    const low = 22 + (value % 38);
    const high = 58 + ((value >>> 11) % 40);
    bars.push(index % 2 === 0 ? high : low);
  }
  return bars;
}

function explorerSize(bytes) {
  const size = Number(bytes) || 0;
  if (size >= 1073741824) return `${(size / 1073741824).toFixed(1)} GB`;
  if (size >= 1048576) return `${(size / 1048576).toFixed(0)} MB`;
  if (size >= 1024) return `${(size / 1024).toFixed(0)} KB`;
  return size ? `${size} B` : "—";
}

function explorerTileHtml(track, index) {
  const bars = explorerBars(`${track.id}:${track.name || track.title}`)
    .map((height) => `<i style="height:${height}%"></i>`).join("");
  const meta = [
    (track.format || "").toUpperCase(),
    track.duration ? fmtTime(track.duration) : "",
  ].filter(Boolean).join(" · ");
  const active = music.tile === track.id ? " is-active" : "";
  const missing = track.exists ? "" : " is-missing";
  const art = track.cover && track.cover.exists ? track.cover.url : "";
  return `<button type="button" class="ex-tile${active}${missing}" data-music-wall="${index}" title="${esc(track.title || track.name)}">
    ${art ? `<span class="ex-art" style="background-image:url('${esc(art)}')" aria-hidden="true"></span>` : ""}
    <span class="ex-wave" aria-hidden="true">${bars}</span>
    <span class="ex-name">${esc(track.title || track.name)}</span>
    <span class="ex-meta">${esc(meta || "—")}</span>
  </button>`;
}

function renderMusicExplorer() {
  if (!els.musicWall) return;
  const library = explorerLibrary();
  const counts = (music.data && music.data.counts) || {};
  if (els.musicExplorerStatus) {
    els.musicExplorerStatus.textContent = library.length
      ? `${tr("Library online")} · ${library.length} ${library.length === 1 ? tr("track") : tr("tracks")}`
      : tr("Library empty");
  }
  /* De hele bibliotheek op de wand: geen limiet en geen "+N alles"-tegel. */
  const tiles = library.map(explorerTileHtml);
  els.musicWall.innerHTML = tiles.join("");
  els.musicWall.classList.toggle("is-empty", !library.length);
  if (els.musicExplorerHud) {
    els.musicExplorerHud.hidden = !library.length;
    const formats = [...new Set(library.map((track) => (track.format || "").toUpperCase()).filter(Boolean))];
    const total = library.reduce((sum, track) => sum + (Number(track.size) || 0), 0);
    const seconds = library.reduce((sum, track) => sum + (Number(track.duration) || 0), 0);
    els.musicExplorerHud.innerHTML = [
      [tr("Tracks"), String(library.length)],
      [tr("Formats"), formats.join(" ") || "—"],
      [tr("Hours"), seconds ? (seconds / 3600).toFixed(1) : "0"],
      [tr("Albums"), String(counts.albums || 0)],
      [tr("On disk"), explorerSize(total)],
    ].map(([label, value]) => `<div><span>${esc(label)}</span><b>${esc(value)}</b></div>`).join("");
    // De hoes van het nummer dat je koos of afspeelde: één klik koppelt een
    // afbeelding aan precies dat nummer, een tweede haalt hem weer weg.
    const current = music.tile ? library.find((track) => track.id === music.tile) : null;
    const ownCover = Boolean(current && current.cover && current.cover.source === "track");
    const covered = Boolean(current && current.cover);
    els.musicExplorerHud.innerHTML += `<div class="explorer-cover">
      <span>${esc(tr("Cover"))}</span>
      <span class="explorer-cover-actions">
        <button type="button" class="btn btn-ghost btn-mini" id="explorerCoverBtn"${current ? "" : " disabled"} title="${esc(current ? `Cover for ${current.title || current.name}` : "Play or pick a track first")}">${esc(tr(covered ? "Change…" : "Choose…"))}</button>
        ${ownCover ? '<button type="button" class="btn btn-ghost btn-mini" id="explorerCoverClear" title="Remove the cover from this track; the image stays">✕</button>' : ""}
      </span>
    </div>`;
  }
  if (!library.length) setMusicScanOpen(true);
  // Nieuwe of gewijzigde bibliotheek: de wand op het startscherm volgt.
  if (!bootWallScreen()?.hidden) scheduleBootWall();
}

function playWallTrack(index) {
  const library = explorerLibrary();
  const track = library[index];
  if (!track) return;
  if (!track.exists) {
    toast(tr("That file is no longer on this disk."), "error");
    return;
  }
  music.tile = track.id;
  const queue = library.map((item) => ({ ...item, url: `/api/music/tracks/${item.id}/audio` }));
  playMusicTrack(index, true, queue);
  renderMusicExplorer();
  if (state.view === "spatial" && typeof window.SpatialGrid?.showTrack === "function") {
    renderSpatialPager(window.SpatialGrid.showTrack(track.id));
  }
}

/* ------------------------------------------------- 3D spatial wall */

function spatialTrackList() {
  return explorerLibrary().map((track) => ({
    id: track.id,
    title: track.title || track.name,
    name: track.name,
    format: track.format,
    duration: track.duration,
    exists: track.exists,
    // De hoes van het nummer (of van zijn album) gaat mee de 3D-wand op.
    cover: track.cover || null,
  }));
}

/* ------------------------------------------------- de wand op het startscherm */
/* Dezelfde 3D-scène als de spatial-pagina, maar als wand onder de panelen: slepen draait, scrollen zoomt, een klik speelt het nummer en de
   pijlen bladeren. Elke wand heeft zijn eigen WebGL-instantie. */

let bootWallTimer = 0;
let bootWallGrid = null;
let bootWallMounted = false;

function bootWallScreen() {
  return document.getElementById("bootScreen");
}

function renderBootWallPager(info) {
  const pager = document.getElementById("bootWallPager");
  if (pager) pager.hidden = !info || info.pages < 2;
  const count = document.getElementById("bootWallCount");
  if (count) {
    const total = info ? info.total : 0;
    count.textContent = `${total} ${total === 1 ? tr("track") : tr("tracks")}`;
  }
  const pageInfo = document.getElementById("bootWallPageInfo");
  if (pageInfo && info) {
    // Welk stuk van de lijst je voor je hebt, niet welke pagina: deze wand
    // schuift door over alle nummers.
    const first = Math.min(info.total, info.start + 1);
    const last = Math.min(info.total, info.start + (info.front || info.shown));
    pageInfo.textContent = `${first}–${last} / ${info.total}`;
  }
  const prev = document.getElementById("bootWallPrev");
  const next = document.getElementById("bootWallNext");
  if (prev) prev.disabled = !info || info.page <= 0;
  if (next) next.disabled = !info || info.page >= info.pages - 1;
}

function unmountBootWall() {
  clearTimeout(bootWallTimer);
  bootWallTimer = 0;
  bootWallMounted = false;
  if (bootWallGrid) bootWallGrid.unmount();
}

function mountBootWall() {
  const screen = bootWallScreen();
  const host = document.getElementById("bootWallStage");
  if (!screen || screen.hidden || !host) return;
  if (typeof window.createSpatialGrid !== "function") return;
  const tracks = spatialTrackList();
  const empty = document.getElementById("bootWallEmpty");
  const section = document.getElementById("bootWall");
  if (section) section.classList.toggle("is-empty", !tracks.length);
  if (empty) empty.hidden = Boolean(tracks.length);
  if (!tracks.length) {
    unmountBootWall();
    renderBootWallPager(null);
    return;
  }
  // Dezelfde bibliotheek en dezelfde maat: laat de bestaande wand staan.
  if (bootWallMounted && bootWallGrid && bootWallGrid.libraryCount() === tracks.length) return;
  if (!bootWallGrid) bootWallGrid = window.createSpatialGrid();
  bootWallMounted = bootWallGrid.mount(host, tracks, {
    // Een lange doos over je hele bibliotheek: de voorkant toont 5 × 3 = 15
    // nummers, het rechtervlak de 6 die daarna komen, het linkervlak de 6
    // ervoor. Shift-slepen schuift kolom voor kolom langs de hele lijst, de
    // pijlen een scherm per klik — geen pagina-limiet.
    cols: 5,
    rows: 3,
    depth: 2,
    step: 3,
    slide: true,
    fit: true,
    fov: 30,
    theta: 0.2,
    phi: 1.28,
    fitMargin: 1.0,
    selectedId: music.tile,
    onSelect: (track) => {
      const index = explorerLibrary().findIndex((item) => item.id === track.id);
      if (index >= 0) playWallTrack(index);
      if (bootWallGrid) bootWallGrid.setSelection(track.id);
    },
    onSelection: (id) => {
      if (id != null) music.tile = id;
    },
    onPage: (info) => renderBootWallPager(info),
  });
  renderBootWallPager(bootWallGrid.pageInfo());
}

/* Het startscherm opent voordat de muziekpagina is geladen; de wand haalt de
   bibliotheek dan zelf één keer op, zodat hij meteen gevuld staat. */
let bootWallFetch = null;
function loadBootWallLibrary() {
  if (!bootWallFetch) {
    bootWallFetch = api("/api/music")
      .then((data) => {
        if (data && Array.isArray(data.library) && !explorerLibrary().length) music.data = data;
        return Boolean(explorerLibrary().length);
      })
      .catch(() => false)
      .finally(() => {
        bootWallFetch = null;
      });
  }
  return bootWallFetch;
}

function scheduleBootWall() {
  clearTimeout(bootWallTimer);
  bootWallTimer = setTimeout(() => {
    if (explorerLibrary().length) {
      mountBootWall();
      return;
    }
    loadBootWallLibrary().then(mountBootWall, mountBootWall);
  }, 60);
}

const bootWallScreenEl = bootWallScreen();
if (bootWallScreenEl) {
  // Het startscherm gaat open en dicht; de wand groeit mee en geeft zijn
  // WebGL-context vrij zodra het scherm weg is.
  new MutationObserver(() => {
    if (bootWallScreenEl.hidden) unmountBootWall();
    else scheduleBootWall();
  }).observe(bootWallScreenEl, { attributes: true, attributeFilter: ["hidden"] });
  if (!bootWallScreenEl.hidden) scheduleBootWall();
}
for (const [id, step] of [["bootWallPrev", -1], ["bootWallNext", 1]]) {
  document.getElementById(id)?.addEventListener("click", () => {
    if (bootWallGrid) renderBootWallPager(bootWallGrid.stepScreen(step));
  });
}

let spatialMountTimer = 0;
let spatialMounted = false;

function unmountSpatialView() {
  clearTimeout(spatialMountTimer);
  spatialMountTimer = 0;
  if (!spatialMounted) return;
  spatialMounted = false;
  if (window.SpatialGrid) window.SpatialGrid.unmount();
}

function scheduleSpatialMount() {
  if (spatialMounted && window.SpatialGrid && window.SpatialGrid.trackCount()) return;
  clearTimeout(spatialMountTimer);
  // De pagina moet eerst zichtbaar zijn, anders heeft het canvas geen maat.
  spatialMountTimer = setTimeout(mountSpatialView, 40);
}

function mountSpatialView() {
  const host = document.getElementById("spatialStage");
  const empty = document.getElementById("spatialEmpty");
  if (!host || !window.SpatialGrid) return;
  if (spatialMounted && window.SpatialGrid.trackCount()) {
    renderSpatialNow();
    return;
  }
  const tracks = spatialTrackList();
  if (empty) empty.hidden = Boolean(tracks.length);
  if (!tracks.length) {
    window.SpatialGrid.unmount();
    spatialMounted = false;
    if (els.spatialStatus) els.spatialStatus.textContent = tr("Library empty");
    return;
  }
  spatialMounted = window.SpatialGrid.mount(host, tracks, {
    selectedId: music.tile == null ? tracks[0].id : music.tile,
    onSelect: (track) => {
      const index = explorerLibrary().findIndex((item) => item.id === track.id);
      if (index >= 0) playWallTrack(index);
      if (window.SpatialGrid) window.SpatialGrid.setSelection(track.id);
      renderSpatialNow();
    },
    onSelection: (id) => {
      if (id != null) music.tile = id;
    },
    onExit: () => selectAppView("music"),
    onPage: (info) => renderSpatialPager(info),
    onError: (message) => {
      if (els.spatialStatus) els.spatialStatus.textContent = tr("WebGL unavailable");
      toast(message, "error");
    },
  });
  if (!spatialMounted) {
    if (els.spatialStatus) els.spatialStatus.textContent = tr("WebGL unavailable");
  }
  renderSpatialPager(window.SpatialGrid.pageInfo());
  renderSpatialNow();
}

/* De wand schuift 9 nummers per klik (één zijvlak): de voorkant toont de
   huidige 12, het rechtervlak de 9 die komen, het linkervlak de 9 ervoor. De
   teller zegt hoeveel er buiten de wand vallen, ‹ springt naar het begin. */
function renderSpatialPager(info) {
  if (!info) return;
  const pager = document.getElementById("spatialPager");
  if (pager) pager.hidden = info.pages < 2;
  const pageInfo = document.getElementById("spatialPageInfo");
  if (pageInfo) pageInfo.textContent = `${info.page + 1} / ${info.pages}`;
  const prev = document.getElementById("spatialPrev");
  const next = document.getElementById("spatialNext");
  if (prev) prev.disabled = info.page <= 0;
  if (next) next.disabled = info.page >= info.pages - 1;
  if (els.spatialStatus) {
    const label = `${info.total} ${info.total === 1 ? tr("track") : tr("tracks")}`;
    els.spatialStatus.textContent = info.pages > 1
      ? `${tr("Spatial wall")} · ${label} · ${tr("page")} ${info.page + 1}/${info.pages}`
      : `${tr("Spatial wall")} · ${label}`;
  }
  const off = document.getElementById("spatialOff");
  if (off) {
    off.hidden = !info.away;
    off.textContent = info.away ? `+${info.away} ${tr("more off the wall")}` : "";
  }
}

function renderSpatialNow() {
  const panel = document.getElementById("spatialNow");
  if (!panel) return;
  const track = musicTracks()[music.index];
  const visible = Boolean(track) && !els.musicPlayerBar.hidden;
  panel.hidden = !visible;
  if (!visible) return;
  const title = document.getElementById("spatialNowTitle");
  const time = document.getElementById("spatialNowTime");
  if (title) title.textContent = track.title || track.name;
  if (time) {
    const current = Math.min(musicDuration(), Math.max(0, Number(els.musicAudio.currentTime) || 0));
    time.textContent = `${fmtTime(current)} / ${fmtTime(musicDuration())}`;
  }
}

/* De 3D-wand haalt zijn voortgang uit dezelfde afspeler als de rest. */
window.dawscannerSpatialState = () => {
  const track = musicTracks()[music.index];
  const audio = els.musicAudio;
  const duration = musicDuration();
  return {
    id: track ? track.id : null,
    fraction: duration ? Math.max(0, Math.min(1, (Number(audio.currentTime) || 0) / duration)) : 0,
    playing: !audio.paused && !audio.ended,
  };
};

function setMusicScanOpen(open) {
  if (!els.musicScanPanel) return;
  const empty = !explorerLibrary().length;
  const show = Boolean(open) || empty;
  els.musicScanPanel.hidden = !show;
  els.musicWall.classList.toggle("is-scanning", show);
  if (!show) return;
  if (els.musicScanTitle) {
    els.musicScanTitle.textContent = empty
      ? tr("There is no music in the library yet")
      : tr("Find more music on this computer");
  }
  if (els.musicScanHint) {
    els.musicScanHint.textContent = empty
      ? tr("Type a name — an artist, a folder, a project. DAWScanner looks for mp3, wav, aiff and flac files on the whole disk, or in a folder you pick yourself. Pick what belongs in the library and it shows up on the wall.")
      : tr("Type a name and DAWScanner searches the whole disk, or the folder you picked. Pick what belongs in the library.");
  }
  if (els.musicScanClose) els.musicScanClose.hidden = empty;
  if (!els.musicScanQuery.value) els.musicScanQuery.focus();
}

function updateScanPickCount() {
  if (!els.musicScanResults || !els.musicScanAdd) return;
  const picks = els.musicScanResults.querySelectorAll("[data-scan-pick]:checked").length;
  els.musicScanAdd.disabled = !picks;
  els.musicScanAdd.textContent = picks ? `${tr("Add to library")} (${picks})` : tr("Add to library");
}

function renderScanScope() {
  if (!els.musicScanScope) return;
  const folder = music.scanFolder || "";
  els.musicScanScope.hidden = !folder;
  if (!folder || !els.musicScanScopeText) return;
  const home = folder.replace(/^\/Users\/[^/]+/, "~").replace(/^\/home\/[^/]+/, "~");
  els.musicScanScopeText.textContent = `${tr("Searching in")} ${home}`;
}

async function chooseScanFolder() {
  if (!els.musicScanFolder) return;
  els.musicScanFolder.disabled = true;
  try {
    const result = await api("/api/music/scan/folder", { method: "POST", body: {} });
    if (result.folder) {
      music.scanFolder = result.folder;
      renderScanScope();
      if (els.musicScanQuery.value.trim()) runMusicScan(els.musicScanQuery.value);
      else els.musicScanQuery.focus();
    }
  } catch (error) {
    toast(error.message, "error");
  } finally {
    els.musicScanFolder.disabled = false;
  }
}

function renderMusicScanResults() {
  const data = music.scan;
  const items = (data && data.items) || [];
  if (els.musicScanNote) {
    const where = data && data.scope === "disk" ? tr("on the whole disk")
      : data && data.scope === "folder" ? tr("in that folder") : "";
    els.musicScanNote.textContent = items.length
      ? `${items.length} ${items.length === 1 ? tr("file found") : tr("files found")}${where ? ` · ${where}` : ""}${data.truncated ? ` · ${tr("first matches only")}` : ""}`
      : (data ? tr("Nothing found under that name. Try another word.") : "");
  }
  if (els.musicScanResults) {
    els.musicScanResults.innerHTML = items.map((item, index) => `<li>
      <label>
        <input type="checkbox" data-scan-pick="${index}" checked>
        <span class="ex-result-main">
          <b>${esc(item.name)}</b>
          <small>${esc(item.folder)}</small>
        </span>
        <span class="ex-result-meta">${esc((item.format || "").toUpperCase())} · ${esc(explorerSize(item.size))}${item.known ? ` · ${esc(tr("already in the library"))}` : ""}</span>
      </label>
    </li>`).join("");
  }
  if (els.musicScanCount) {
    els.musicScanCount.textContent = items.length ? tr("Untick what does not belong in the library.") : "";
  }
  if (els.musicScanAdd) els.musicScanAdd.hidden = !items.length;
  if (els.musicScanFoot) els.musicScanFoot.hidden = !items.length;
  updateScanPickCount();
}

async function runMusicScan(term) {
  const query = String(term || "").trim();
  if (!query) {
    els.musicScanNote.textContent = tr("Type a name to search for.");
    els.musicScanQuery.focus();
    return;
  }
  els.musicScanGo.disabled = true;
  els.musicScanNote.textContent = tr("Looking through your music folders…");
  els.musicScanResults.innerHTML = "";
  els.musicScanAdd.hidden = true;
  try {
    const folder = music.scanFolder ? `&folder=${encodeURIComponent(music.scanFolder)}` : "";
    music.scan = await api(`/api/music/scan?q=${encodeURIComponent(query)}${folder}`);
    renderMusicScanResults();
  } catch (error) {
    els.musicScanNote.textContent = error.message;
  } finally {
    els.musicScanGo.disabled = false;
  }
}

async function addScannedMusic() {
  const items = (music.scan && music.scan.items) || [];
  const picked = [...els.musicScanResults.querySelectorAll("[data-scan-pick]:checked")]
    .map((input) => items[Number(input.dataset.scanPick)])
    .filter(Boolean)
    .map((item) => item.path);
  if (!picked.length) return;
  els.musicScanAdd.disabled = true;
  try {
    const result = await api("/api/music/library", { method: "POST", body: { paths: picked } });
    toast(`${result.added} ${tr(result.added === 1 ? "track added to the library" : "tracks added to the library")}`);
    if (result.skipped && result.skipped.length) toast(result.skipped[0].reason, "error");
    music.scan = null;
    els.musicScanResults.innerHTML = "";
    els.musicScanNote.textContent = "";
    els.musicScanPanel.hidden = true;
    await loadMusicPage();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    updateScanPickCount();
  }
}

if (els.musicWall) {
  els.musicWall.addEventListener("click", (event) => {
    const tile = event.target.closest("[data-music-wall]");
    if (tile) playWallTrack(Number(tile.dataset.musicWall));
  });
}
if (els.musicExplorerHud) {
  els.musicExplorerHud.addEventListener("click", async (event) => {
    const pick = event.target.closest("#explorerCoverBtn");
    const clear = event.target.closest("#explorerCoverClear");
    if (!pick && !clear) return;
    const track = music.tile ? explorerLibrary().find((item) => item.id === music.tile) : null;
    if (!track) return;
    const button = pick || clear;
    button.disabled = true;
    try {
      const result = await api(`/api/music/tracks/${track.id}/cover`, {
        method: "POST",
        body: clear ? { clear: true } : {},
      });
      if (!result.cancelled) {
        track.cover = result.cover || null;
        toast(clear
          ? "Cover removed from the track; the image stays."
          : "Cover linked to the track.");
        renderMusicExplorer();
        // De wanden tekenen hun kaarten opnieuw, met de nieuwe hoes erop.
        if (bootWallScreen() && !bootWallScreen().hidden) {
          unmountBootWall();
          scheduleBootWall();
        }
        if (state.view === "spatial") {
          if (window.SpatialGrid) window.SpatialGrid.unmount();
          mountSpatialView();
        }
      }
    } catch (error) {
      toast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  });
}
if (els.musicScanBtn) {
  els.musicScanBtn.addEventListener("click", () => setMusicScanOpen(els.musicScanPanel.hidden));
}
if (els.musicScanClose) {
  els.musicScanClose.addEventListener("click", () => setMusicScanOpen(false));
}
if (els.musicScanFolder) {
  els.musicScanFolder.addEventListener("click", chooseScanFolder);
}
if (els.musicScanScopeClear) {
  els.musicScanScopeClear.addEventListener("click", () => {
    music.scanFolder = "";
    renderScanScope();
    if (els.musicScanQuery.value.trim()) runMusicScan(els.musicScanQuery.value);
  });
}
if (els.musicScanForm) {
  els.musicScanForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runMusicScan(els.musicScanQuery.value);
  });
}
if (els.musicScanResults) {
  els.musicScanResults.addEventListener("change", updateScanPickCount);
}
if (els.musicScanAdd) {
  els.musicScanAdd.addEventListener("click", addScannedMusic);
}
if (els.musicSpatialBtn) {
  els.musicSpatialBtn.addEventListener("click", () => selectAppView("spatial"));
}
for (const id of ["spatialBack", "spatialEmptyBack"]) {
  document.getElementById(id)?.addEventListener("click", () => selectAppView("music"));
}
document.getElementById("spatialReset")?.addEventListener("click", () => {
  if (window.SpatialGrid) window.SpatialGrid.reset();
});
for (const [id, step] of [["spatialPrev", -1], ["spatialNext", 1]]) {
  document.getElementById(id)?.addEventListener("click", () => {
    if (window.SpatialGrid) window.SpatialGrid.setPage(step);
  });
}

function renderMusic(data) {
  if (data) music.data = data;
  const albums = (music.data && music.data.albums) || [];
  const packs = (music.data && music.data.packs) || [];
  const album = music.data && music.data.album;
  const pack = currentMusicPack();
  music.albumId = album ? album.id : null;
  music.packId = pack ? pack.id : null;
  els.musicAlbums.innerHTML = musicAlbumsHtml(albums, music.albumId);
  els.musicPacks.innerHTML = musicPacksHtml(packs, music.packId);
  const sharedTab = music.tab === "shared";
  els.musicAlbumsPanel.hidden = sharedTab;
  els.musicPacksPanel.hidden = !sharedTab;
  els.musicTabAlbums.classList.toggle("active", !sharedTab);
  els.musicTabShared.classList.toggle("active", sharedTab);
  els.musicTabAlbums.setAttribute("aria-selected", String(!sharedTab));
  els.musicTabShared.setAttribute("aria-selected", String(sharedTab));
  els.musicEditor.innerHTML = sharedTab ? musicPackHtml(pack) : musicEditorHtml(album);
  renderMusicExplorer();
  els.countMusicAlbums.textContent = albums.length || "";
  els.countMusicPacks.textContent = packs.length || "";
  els.countMusic.textContent = albums.length || "";
  if (data && data.counts) state.musicCounts = data.counts;
  if (sharedTab) {
    if (!packs.length) {
      els.musicAlbumsHint.textContent = "Music another producer sends you lands here. It is not an album yet: listen, then add what you want.";
    } else {
      const inbox = music.data.inbox ? ` Received zips are unpacked in ${music.data.inbox}.` : "";
      els.musicAlbumsHint.textContent = `Shared music is unpacked into a folder of its own.${inbox}`;
    }
  } else if (!albums.length) {
    els.musicAlbumsHint.textContent = "Albums are kept in your index; the audio stays where it is on disk.";
  } else if (!state.exportDir) {
    els.musicAlbumsHint.textContent = "Choose an export folder in Settings → Sharing to share an album as a zip.";
  } else {
    els.musicAlbumsHint.textContent = "Make zip puts the album in your export folder, ready for WeTransfer.";
  }
}

async function loadMusicPage(albumId, packId, tab) {
  if (tab) music.tab = tab;
  const wantedAlbum = albumId !== undefined && albumId !== null ? albumId : music.albumId;
  const wantedPack = packId !== undefined && packId !== null ? packId : music.packId;
  const params = new URLSearchParams();
  if (wantedAlbum) params.set("album", wantedAlbum);
  if (wantedPack) params.set("pack", wantedPack);
  const query = params.toString();
  try {
    renderMusic(await api(`/api/music${query ? `?${query}` : ""}`));
  } catch (error) {
    els.musicAlbums.innerHTML = "";
    els.musicPacks.innerHTML = "";
    els.musicEditor.innerHTML = `<p class="drawer-empty">${esc(error.message)}</p>`;
    toast(error.message, "error");
  }
}

async function selectMusicTab(tab) {
  if (music.tab === tab) return;
  stopMusicPlayback();
  music.tab = tab;
  await loadMusicPage(undefined, undefined, tab);
}

function musicDuration() {
  const audio = els.musicAudio;
  if (Number.isFinite(audio.duration) && audio.duration > 0) return audio.duration;
  const track = musicTracks()[music.index];
  return track && track.duration ? track.duration : 0;
}

function updateMusicPlayer() {
  const audio = els.musicAudio;
  const duration = musicDuration();
  const current = Math.min(duration, Math.max(0, Number(audio.currentTime) || 0));
  const percent = duration ? (current / duration) * 100 : 0;
  els.musicFill.style.width = `${percent}%`;
  els.musicKnob.style.left = `${percent}%`;
  els.musicTime.textContent = `${fmtTime(current)} / ${fmtTime(duration)}`;
  els.musicTrackBar.setAttribute("aria-valuemax", String(Math.round(duration)));
  els.musicTrackBar.setAttribute("aria-valuenow", String(Math.round(current)));
  els.musicTrackBar.setAttribute("aria-valuetext", `${fmtTime(current)} / ${fmtTime(duration)}`);
  const playing = !audio.paused && !audio.ended;
  els.musicToggleIcon.textContent = playing ? "❚❚" : "▶";
  els.musicToggle.setAttribute("aria-label", playing ? "Pause" : "Play");
  els.musicToggle.title = playing ? "Pause" : "Play";
  const track = musicTracks()[music.index];
  els.musicNow.textContent = track ? (track.title || track.name) : "–";
  if (state.view === "spatial") renderSpatialNow();
}

function stopMusicTicker() {
  if (music.raf) cancelAnimationFrame(music.raf);
  music.raf = 0;
}

function startMusicTicker() {
  stopMusicTicker();
  const tick = () => {
    if (els.musicPlayerBar.hidden) {
      music.raf = 0;
      return;
    }
    updateMusicPlayer();
    music.raf = requestAnimationFrame(tick);
  };
  music.raf = requestAnimationFrame(tick);
}

function stopMusicPlayback() {
  const audio = els.musicAudio;
  if (!audio) return;
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  stopMusicTicker();
  music.index = -1;
  music.dragging = false;
  els.musicPlayerBar.hidden = true;
  els.musicPlayerBar.classList.remove("seeking");
  document.body.classList.remove("music-open");
  els.musicFill.style.width = "0%";
  els.musicKnob.style.left = "0%";
  els.musicTime.textContent = "0:00 / 0:00";
  els.musicToggleIcon.textContent = "▶";
  els.musicNow.textContent = "–";
  els.musicTrackBar.setAttribute("aria-valuenow", "0");
  els.musicTrackBar.setAttribute("aria-valuemax", "0");
}

function playMusicTrack(index, restart = false, queue = null) {
  music.queue = queue;
  const track = musicTracks()[index];
  if (!track) return;
  if (!track.exists) {
    toast("That file is no longer on this disk.", "error");
    return;
  }
  const audio = els.musicAudio;
  closePlayer();
  if (!restart && music.index === index && audio.src.endsWith(track.url)) {
    if (audio.paused) audio.play().catch(() => toast("The audio could not be played.", "error"));
    else audio.pause();
    return;
  }
  music.index = index;
  audio.src = track.url;
  els.musicPlayerBar.hidden = false;
  document.body.classList.add("music-open");
  updateMusicPlayer();
  startMusicTicker();
  audio.play().catch(() => toast("The audio could not be played.", "error"));
}

function musicStep(delta) {
  const tracks = musicTracks();
  if (!tracks.length) return;
  const base = music.index >= 0 ? music.index : 0;
  playMusicTrack((base + delta + tracks.length) % tracks.length, true, music.queue);
}

function musicFraction(event) {
  const rect = els.musicTrackBar.getBoundingClientRect();
  if (!rect.width) return 0;
  return Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
}

function musicSeek(fraction) {
  const duration = musicDuration();
  if (!duration) return;
  els.musicAudio.currentTime = Math.max(0, Math.min(duration - 0.01, fraction * duration));
  updateMusicPlayer();
}

function moveMusicSeek(event) {
  if (music.dragging) musicSeek(musicFraction(event));
}

function endMusicSeek() {
  if (!music.dragging) return;
  music.dragging = false;
  els.musicPlayerBar.classList.remove("seeking");
  window.removeEventListener("pointermove", moveMusicSeek);
  window.removeEventListener("pointerup", endMusicSeek);
  window.removeEventListener("pointercancel", endMusicSeek);
  updateMusicPlayer();
}

function startMusicSeek(event) {
  if (music.dragging) return;
  if (event.button !== undefined && event.button !== 0) return;
  if (!musicDuration()) return;
  event.preventDefault();
  music.dragging = true;
  els.musicPlayerBar.classList.add("seeking");
  els.musicTrackBar.focus({ preventScroll: true });
  try {
    els.musicTrackBar.setPointerCapture?.(event.pointerId);
  } catch {
    /* Een synthetische aanwijzer heeft geen capture; slepen werkt ook zonder. */
  }
  window.addEventListener("pointermove", moveMusicSeek);
  window.addEventListener("pointerup", endMusicSeek);
  window.addEventListener("pointercancel", endMusicSeek);
  musicSeek(musicFraction(event));
}

function onMusicSeekKey(event) {
  const duration = musicDuration();
  if (!duration) return;
  const audio = els.musicAudio;
  const step = event.shiftKey ? 15 : 5;
  let target = null;
  if (event.key === "ArrowRight" || event.key === "ArrowUp") target = audio.currentTime + step;
  else if (event.key === "ArrowLeft" || event.key === "ArrowDown") target = Math.max(0, audio.currentTime - step);
  else if (event.key === "Home") target = 0;
  else if (event.key === "End") target = duration;
  else if (event.key === " " || event.key === "Spacebar") {
    event.preventDefault();
    event.stopPropagation();
    if (audio.paused) audio.play().catch(() => {});
    else audio.pause();
    return;
  }
  if (target === null) return;
  event.preventDefault();
  event.stopPropagation();
  audio.currentTime = Math.max(0, Math.min(duration, target));
  updateMusicPlayer();
}

function renderMusicLibrary() {
  const library = (music.data && music.data.library) || [];
  const inAlbum = new Set(musicTracks().map((track) => track.id));
  els.musicLibraryList.innerHTML = library.length ? library.map((track) => {
    const added = inAlbum.has(track.id);
    const shared = track.shared ? (track.shared_from ? `shared from ${track.shared_from}` : "shared with you") : "";
    const meta = [
      track.artist,
      track.duration ? fmtTime(track.duration) : "",
      trackMusicMeta(track),
      (track.format || "").toUpperCase(),
      shared,
      track.exists ? "" : "missing",
    ].filter(Boolean).join(" · ");
    return `<li class="music-library-item${track.exists ? "" : " missing"}">
      <span class="music-library-main">
        <span class="music-library-name" title="${esc(track.name)}">${esc(track.title || track.name)}</span>
        <span class="music-library-meta">${esc(meta)}</span>
      </span>
      <button type="button" class="btn btn-ghost btn-mini" data-music-lib-add="${track.id}"${added || !track.exists ? " disabled" : ""}>${added ? "Added" : "Add"}</button>
    </li>`;
  }).join("") : '<li class="empty-note">Your music is empty. Add a file to an album first.</li>';
}

function openMusicLibrary() {
  renderMusicLibrary();
  if (!els.musicLibraryDialog.open) els.musicLibraryDialog.showModal();
}

function openAlbumDialog(album) {
  music.dialogId = album ? album.id : null;
  els.albumDialogTitle.textContent = album ? "Edit album" : "New album";
  els.albumName.value = album ? album.name : "";
  els.albumArtist.value = album ? (album.artist || "") : (state.shareName || "");
  els.albumNote.value = album ? (album.note || "") : "";
  els.albumError.hidden = true;
  els.albumError.textContent = "";
  els.albumSave.textContent = album ? "Save" : "Create album";
  if (!els.albumDialog.open) els.albumDialog.showModal();
  els.albumName.focus();
}

async function saveAlbum(event) {
  event.preventDefault();
  const name = els.albumName.value.trim();
  if (!name) {
    els.albumError.textContent = "Give the album a name.";
    els.albumError.hidden = false;
    els.albumName.focus();
    return;
  }
  const body = { name, artist: els.albumArtist.value.trim(), note: els.albumNote.value.trim() };
  els.albumSave.disabled = true;
  try {
    const album = music.dialogId
      ? await api(`/api/music/albums/${music.dialogId}`, { method: "PATCH", body })
      : await api("/api/music/albums", { method: "POST", body });
    els.albumDialog.close();
    stopMusicPlayback();
    await loadMusicPage(album.id, undefined, "albums");
  } catch (error) {
    els.albumError.textContent = error.message;
    els.albumError.hidden = false;
  } finally {
    els.albumSave.disabled = false;
  }
}

/* Een nummer uit een gedeeld pakket in een album zetten: bestaand album
   kiezen, of meteen een nieuw album maken. Zo bouw je een collab-album uit
   wat je van iemand kreeg zonder eerst iets te kopiëren. */

function syncPackAlbumNew(focus = false) {
  const isNew = els.packAlbumSelect.value === "new";
  els.packAlbumNew.hidden = !isNew;
  if (isNew && focus) els.packAlbumName.focus();
}

function openPackAlbumDialog(trackIds, info, defaultName = "") {
  const ids = (trackIds || []).map(Number).filter((id) => Number.isFinite(id) && id > 0);
  if (!ids.length) return;
  music.packDialog = { trackIds: ids };
  const albums = (music.data && music.data.albums) || [];
  els.packAlbumInfo.textContent = info
    || `Adding ${ids.length} ${ids.length === 1 ? "song" : "songs"}.`;
  els.packAlbumSelect.innerHTML = albums.map((album) =>
    `<option value="${album.id}">${esc(album.name)}${album.track_count ? ` · ${album.track_count}` : ""}</option>`
  ).join("") + '<option value="new">+ New album…</option>';
  els.packAlbumSelect.value = albums.length ? String(albums[0].id) : "new";
  els.packAlbumName.value = defaultName;
  els.packAlbumArtist.value = state.shareName || "";
  els.packAlbumError.hidden = true;
  els.packAlbumError.textContent = "";
  els.packAlbumSubmit.textContent = `Add ${ids.length === 1 ? "song" : `${ids.length} songs`}`;
  syncPackAlbumNew();
  if (!els.packAlbumDialog.open) els.packAlbumDialog.showModal();
}

async function savePackAlbum(event) {
  event.preventDefault();
  const pending = music.packDialog;
  if (!pending) return;
  const choice = els.packAlbumSelect.value;
  const name = els.packAlbumName.value.trim();
  if (choice === "new" && !name) {
    els.packAlbumError.textContent = "Give the new album a name.";
    els.packAlbumError.hidden = false;
    els.packAlbumName.focus();
    return;
  }
  els.packAlbumSubmit.disabled = true;
  try {
    let albumId = Number(choice);
    if (choice === "new") {
      const created = await api("/api/music/albums", {
        method: "POST",
        body: { name, artist: els.packAlbumArtist.value.trim() },
      });
      albumId = created.id;
    }
    const album = await api(`/api/music/albums/${albumId}/tracks`, {
      method: "POST",
      body: { track_ids: pending.trackIds },
    });
    els.packAlbumDialog.close();
    music.packDialog = null;
    stopMusicPlayback();
    toast(`Added ${pending.trackIds.length === 1 ? "the song" : `${pending.trackIds.length} songs`} to “${album.name}”.`);
    await loadMusicPage(album.id, undefined, "albums");
  } catch (error) {
    els.packAlbumError.textContent = error.message;
    els.packAlbumError.hidden = false;
  } finally {
    els.packAlbumSubmit.disabled = false;
  }
}

/* Een selectie delen zonder eerst een album te maken. Dezelfde zip als een
   album, met dezelfde veilige controle aan de andere kant. */

function musicShareRowsHtml() {
  const library = (music.data && music.data.library) || [];
  if (!library.length) {
    return '<li class="empty-note">No music yet. Add a bounce or a demo to an album first, then share it here.</li>';
  }
  return library.map((track) => {
    const shared = track.shared ? (track.shared_from ? `shared from ${track.shared_from}` : "shared with you") : "";
    const meta = [
      track.artist,
      track.duration ? fmtTime(track.duration) : "",
      trackMusicMeta(track),
      (track.format || "").toUpperCase(),
      shared,
      track.exists ? "" : "missing",
    ].filter(Boolean).join(" · ");
    return `<li class="music-library-item${track.exists ? "" : " missing"}">
      <label class="music-pick">
        <input type="checkbox" data-music-share-track="${track.id}"${track.exists ? "" : " disabled"}>
        <span class="music-library-main">
          <span class="music-library-name" title="${esc(track.name)}">${esc(track.title || track.name)}</span>
          <span class="music-library-meta">${esc(meta)}</span>
        </span>
      </label>
    </li>`;
  }).join("");
}

function musicShareChecked() {
  return [...els.musicShareList.querySelectorAll("[data-music-share-track]:checked")]
    .map((box) => Number(box.dataset.musicShareTrack));
}

function refreshMusicShareCount() {
  const count = musicShareChecked().length;
  els.musicShareCount.textContent = count ? `${count}` : "";
  els.musicShareSubmit.disabled = !count;
}

async function openMusicShareDialog() {
  els.musicShareList.innerHTML = musicShareRowsHtml();
  els.musicShareName.value = "";
  els.musicShareArtist.value = state.shareName || "";
  els.musicShareNote.value = "";
  els.musicShareError.hidden = true;
  els.musicShareError.textContent = "";
  refreshMusicShareCount();
  els.musicShareEdit.checked = Boolean(state.shareAllowEdit);
  if (!els.musicShareDialog.open) els.musicShareDialog.showModal();
  els.musicShareName.focus();
}

async function saveMusicShare(event) {
  event.preventDefault();
  const ids = musicShareChecked();
  const name = els.musicShareName.value.trim();
  if (!name) {
    els.musicShareError.textContent = "Give the selection a name.";
    els.musicShareError.hidden = false;
    els.musicShareName.focus();
    return;
  }
  if (!ids.length) {
    els.musicShareError.textContent = "Choose at least one song.";
    els.musicShareError.hidden = false;
    return;
  }
  els.musicShareSubmit.disabled = true;
  try {
    const result = await api("/api/music/share", {
      method: "POST",
      body: { name, artist: els.musicShareArtist.value.trim(), note: els.musicShareNote.value.trim(),
              track_ids: ids, allow_edit: els.musicShareEdit.checked },
    });
    els.musicShareDialog.close();
    toast(`Selection zip ready: ${result.name}. It is in your export folder.`);
    if (result.skipped && result.skipped.length) {
      toast(`${result.skipped.length} track${result.skipped.length === 1 ? " was" : "s were"} not on this disk and left out.`, "error");
    }
  } catch (error) {
    els.musicShareError.textContent = error.message;
    els.musicShareError.hidden = false;
  } finally {
    refreshMusicShareCount();
  }
}

function initMusic() {
  els.musicPage.addEventListener("click", async (event) => {
    const tab = event.target.closest("[data-music-tab]");
    if (tab) {
      await selectMusicTab(tab.dataset.musicTab);
      return;
    }
    const albumButton = event.target.closest("[data-music-album]");
    if (albumButton) {
      const id = Number(albumButton.dataset.musicAlbum);
      if (id !== music.albumId) {
        stopMusicPlayback();
        await loadMusicPage(id, undefined, "albums");
      }
      return;
    }
    const packButton = event.target.closest("[data-music-pack]");
    if (packButton) {
      const id = Number(packButton.dataset.musicPack);
      if (id !== music.packId) {
        stopMusicPlayback();
        await loadMusicPage(undefined, id, "shared");
      }
      return;
    }
    const planRelease = event.target.closest("[data-music-plan-release]");
    if (planRelease && music.data && music.data.album) {
      openReleaseDialog(null, { album: music.data.album });
      return;
    }
    const coverAdd = event.target.closest("[data-music-cover-add]");
    if (coverAdd) {
      await pickMusicAsset("cover", coverAdd);
      return;
    }
    const videoAdd = event.target.closest("[data-music-video-add]");
    if (videoAdd) {
      await pickMusicAsset("video", videoAdd);
      return;
    }
    const assetRemove = event.target.closest("[data-music-asset-remove]");
    if (assetRemove) {
      await removeMusicAsset(assetRemove);
      return;
    }
    const noteAdd = event.target.closest("[data-music-note-add]");
    if (noteAdd) {
      await addMusicNote(noteAdd);
      return;
    }
    const noteEdit = event.target.closest("[data-music-note-edit]");
    if (noteEdit) {
      startNoteEdit(noteEdit.dataset.musicNoteEdit);
      return;
    }
    const noteSave = event.target.closest("[data-music-note-save]");
    if (noteSave) {
      await saveNoteEdit(noteSave.dataset.musicNoteSave);
      return;
    }
    const noteCancel = event.target.closest("[data-music-note-cancel]");
    if (noteCancel) {
      renderMusic();
      return;
    }
    const noteRemove = event.target.closest("[data-music-note-remove]");
    if (noteRemove) {
      await removeMusicNote(noteRemove.dataset.musicNoteRemove);
      return;
    }
    const boardOpen = event.target.closest("[data-music-board]");
    if (boardOpen) {
      openBoard(music.data && music.data.album);
      return;
    }
    const playAll = event.target.closest("[data-music-play-all], [data-pack-play-all]");
    if (playAll) {
      playMusicTrack(0, true);
      return;
    }
    const trackPlay = event.target.closest("[data-music-track-play]");
    if (trackPlay) {
      playMusicTrack(Number(trackPlay.dataset.musicTrackPlay), true);
      return;
    }
    const pack = currentMusicPack();
    const packAddTrack = event.target.closest("[data-pack-add-track]");
    if (packAddTrack && pack) {
      openPackAlbumDialog([Number(packAddTrack.dataset.packAddTrack)],
        `Adding one song from ${pack.from_name || "the shared pack"} to an album.`);
      return;
    }
    const packAddAll = event.target.closest("[data-pack-add-all]");
    if (packAddAll && pack) {
      const ids = (pack.tracks || []).map((track) => track.id);
      openPackAlbumDialog(ids,
        `Adding ${ids.length} ${ids.length === 1 ? "song" : "songs"} from ${pack.from_name || "the shared pack"} to an album.`,
        pack.name);
      return;
    }
    const packAlbum = event.target.closest("[data-pack-album]");
    if (packAlbum && pack) {
      packAlbum.disabled = true;
      try {
        const result = await api(`/api/music/packs/${pack.id}/album`, { method: "POST", body: {} });
        stopMusicPlayback();
        toast(`Made “${result.album.name}” from the shared pack.`);
        await loadMusicPage(result.album.id, undefined, "albums");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        packAlbum.disabled = false;
      }
      return;
    }
    const packFolder = event.target.closest("[data-pack-folder]");
    if (packFolder && pack) {
      packFolder.disabled = true;
      try {
        await api(`/api/music/packs/${pack.id}/reveal`, { method: "POST", body: {} });
      } catch (error) {
        toast(error.message, "error");
      } finally {
        packFolder.disabled = false;
      }
      return;
    }
    const packForget = event.target.closest("[data-pack-forget]");
    if (packForget && pack) {
      const warning = `Delete “${pack.name}” and its audio from this computer?`
        + " Songs you already put in one of your own albums stay where they are.";
      if (!window.confirm(warning)) return;
      packForget.disabled = true;
      try {
        const data = await api(`/api/music/packs/${pack.id}`, { method: "DELETE" });
        stopMusicPlayback();
        music.packId = null;
        toast(audioGoneMessage("Shared album deleted", data));
        await loadMusicPage(undefined, "", "shared");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        packForget.disabled = false;
      }
      return;
    }
    const packRename = event.target.closest("[data-pack-rename]");
    if (packRename && pack) {
      const name = window.prompt("Rename this shared album", pack.name);
      if (name === null) return;
      try {
        await api(`/api/music/packs/${pack.id}`, { method: "PATCH", body: { name } });
        await loadMusicPage(undefined, pack.id, "shared");
        toast("Renamed.");
      } catch (error) {
        toast(error.message, "error");
      }
      return;
    }
    const packMove = event.target.closest("[data-pack-move]");
    if (packMove && pack) {
      packMove.disabled = true;
      try {
        await api(`/api/music/packs/${pack.id}/move`, {
          method: "POST",
          body: { track_id: Number(packMove.dataset.trackId),
                  delta: packMove.dataset.packMove === "up" ? -1 : 1 },
        });
        stopMusicPlayback();
        await loadMusicPage(undefined, pack.id, "shared");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        packMove.disabled = false;
      }
      return;
    }
    const packRemove = event.target.closest("[data-pack-remove-track]");
    if (packRemove && pack) {
      if (!confirmRemove(packRemove)) return;
      packRemove.disabled = true;
      try {
        await api(`/api/music/packs/${pack.id}/tracks/${packRemove.dataset.packRemoveTrack}`, { method: "DELETE" });
        stopMusicPlayback();
        await loadMusicPage(undefined, pack.id, "shared");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        packRemove.disabled = false;
      }
      return;
    }
    const move = event.target.closest("[data-music-track-move]");
    if (move) {
      move.disabled = true;
      try {
        await api(`/api/music/albums/${music.albumId}/move`, {
          method: "POST",
          body: { track_id: Number(move.dataset.trackId), delta: move.dataset.musicTrackMove === "up" ? -1 : 1 },
        });
        stopMusicPlayback();
        await loadMusicPage(music.albumId, undefined, "albums");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        move.disabled = false;
      }
      return;
    }
    const remove = event.target.closest("[data-music-track-remove]");
    if (remove) {
      if (!confirmRemove(remove)) return;
      remove.disabled = true;
      try {
        await api(`/api/music/albums/${music.albumId}/tracks/${remove.dataset.musicTrackRemove}`, { method: "DELETE" });
        stopMusicPlayback();
        await loadMusicPage(music.albumId, undefined, "albums");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        remove.disabled = false;
      }
      return;
    }
    const add = event.target.closest("[data-music-add]");
    if (add) {
      add.disabled = true;
      const label = add.textContent;
      add.textContent = "Opening…";
      try {
        const result = await api(`/api/music/albums/${music.albumId}/pick`, { method: "POST", body: {} });
        if (!result.cancelled) {
          if (result.errors && result.errors.length) toast(result.errors[0], "error");
          if (result.added) {
            toast(`Added ${result.added} track${result.added === 1 ? "" : "s"} to the album.`);
          }
          await loadMusicPage(music.albumId, undefined, "albums");
        }
      } catch (error) {
        toast(error.message, "error");
      } finally {
        add.disabled = false;
        add.textContent = label;
      }
      return;
    }
    const library = event.target.closest("[data-music-library]");
    if (library) {
      openMusicLibrary();
      return;
    }
    const edit = event.target.closest("[data-music-edit]");
    if (edit) {
      if (music.data && music.data.album) openAlbumDialog(music.data.album);
      return;
    }
    const share = event.target.closest("[data-music-share]");
    if (share) {
      share.disabled = true;
      const label = share.textContent;
      share.textContent = "Making…";
      try {
        const result = await api(`/api/music/albums/${music.albumId}/export`, {
          method: "POST",
          body: { allow_edit: state.shareAllowEdit },
        });
        toast(`Album zip ready: ${result.name}. It is in your export folder.`);
        if (result.skipped && result.skipped.length) {
          toast(`${result.skipped.length} track${result.skipped.length === 1 ? " was" : "s were"} not on this disk and left out.`, "error");
        }
      } catch (error) {
        toast(error.message, "error");
      } finally {
        share.disabled = false;
        share.textContent = label;
      }
      return;
    }
    const removeAlbum = event.target.closest("[data-music-delete]");
    if (removeAlbum) {
      const album = music.data && music.data.album;
      if (!album) return;
      if (!window.confirm(`Delete “${album.name}”? The audio files stay on disk.`)) return;
      removeAlbum.disabled = true;
      try {
        const data = await api(`/api/music/albums/${album.id}`, { method: "DELETE" });
        stopMusicPlayback();
        toast(audioGoneMessage("Album deleted", data));
        await loadMusicPage("", undefined, "albums");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        removeAlbum.disabled = false;
      }
      return;
    }
  });

  // De standaard voor "mag de ontvanger aanpassen" staat in de instellingen,
  // en is hier per album om te zetten voordat je een zip maakt.
  els.musicPage.addEventListener("change", async (event) => {
    const toggle = event.target.closest("[data-music-allow-edit]");
    if (!toggle) return;
    const wanted = toggle.checked;
    try {
      const saved = await api("/api/settings", { method: "PUT", body: { share_allow_edit: wanted } });
      state.shareAllowEdit = Boolean(saved.share_allow_edit);
      toast(state.shareAllowEdit
        ? "They can change the tracklist of the music you send."
        : "The music you send is listen-only for them.");
    } catch (error) {
      toggle.checked = !wanted;
      toast(error.message, "error");
    }
  });

  // De bibliotheek staat in een <dialog> buiten de pagina, dus die klikken
  // komen niet langs de gedelegeerde handler hierboven.
  els.musicLibraryList.addEventListener("click", async (event) => {
    const libAdd = event.target.closest("[data-music-lib-add]");
    if (!libAdd) return;
    libAdd.disabled = true;
    try {
      const album = await api(`/api/music/albums/${music.albumId}/tracks`, {
        method: "POST",
        body: { track_ids: [Number(libAdd.dataset.musicLibAdd)] },
      });
      if (album) {
        music.data.album = album;
        const listAlbum = music.data.albums.find((item) => item.id === album.id);
        if (listAlbum) {
          listAlbum.track_count = album.track_count;
          listAlbum.duration = album.duration;
        }
        renderMusic();
        renderMusicLibrary();
      }
    } catch (error) {
      toast(error.message, "error");
    }
  });

  els.musicNewBtn.addEventListener("click", () => openAlbumDialog(null));
  els.musicShareBtn.addEventListener("click", openMusicShareDialog);
  els.musicImportBtn.addEventListener("click", async () => {
    els.musicImportBtn.disabled = true;
    const label = els.musicImportBtn.textContent;
    els.musicImportBtn.textContent = "Opening…";
    try {
      const result = await api("/api/music/import", { method: "POST", body: {} });
      if (result.cancelled) return;
      const count = (result.tracks || []).length;
      const who = result.from ? ` from ${result.from}` : "";
      toast(`Received “${result.name}”${who} — ${count} track${count === 1 ? "" : "s"}. It is under Shared with you.`);
      if (result.message) toast(`${result.from || "Note"}: ${result.message}`);
      stopMusicPlayback();
      await loadMusicPage(undefined, result.pack ? result.pack.id : "", "shared");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      els.musicImportBtn.disabled = false;
      els.musicImportBtn.textContent = label;
    }
  });

  els.albumForm.addEventListener("submit", saveAlbum);
  for (const button of [els.albumCancel, els.albumClose]) {
    button.addEventListener("click", () => els.albumDialog.close());
  }
  for (const button of [els.musicLibraryDone, els.musicLibraryClose]) {
    button.addEventListener("click", () => els.musicLibraryDialog.close());
  }

  els.musicShareList.addEventListener("change", refreshMusicShareCount);
  els.musicShareAll.addEventListener("click", () => {
    for (const box of els.musicShareList.querySelectorAll("[data-music-share-track]:not(:disabled)")) box.checked = true;
    refreshMusicShareCount();
  });
  els.musicShareNone.addEventListener("click", () => {
    for (const box of els.musicShareList.querySelectorAll("[data-music-share-track]")) box.checked = false;
    refreshMusicShareCount();
  });
  els.musicShareForm.addEventListener("submit", saveMusicShare);
  for (const button of [els.musicShareCancel, els.musicShareClose]) {
    button.addEventListener("click", () => els.musicShareDialog.close());
  }

  els.packAlbumSelect.addEventListener("change", () => syncPackAlbumNew(true));
  els.packAlbumForm.addEventListener("submit", savePackAlbum);
  for (const button of [els.packAlbumCancel, els.packAlbumClose]) {
    button.addEventListener("click", () => els.packAlbumDialog.close());
  }

  els.musicToggle.addEventListener("click", () => {
    const audio = els.musicAudio;
    if (!audio.src) {
      playMusicTrack(0, true);
      return;
    }
    if (audio.ended) audio.currentTime = 0;
    if (audio.paused) audio.play().catch(() => toast("The audio could not be played.", "error"));
    else audio.pause();
  });
  els.musicPrev.addEventListener("click", () => musicStep(-1));
  els.musicNext.addEventListener("click", () => musicStep(1));
  els.musicClose.addEventListener("click", stopMusicPlayback);
  els.musicTrackBar.addEventListener("pointerdown", startMusicSeek);
  els.musicTrackBar.addEventListener("keydown", onMusicSeekKey);
  els.musicAudio.addEventListener("ended", () => musicStep(1));
  els.musicAudio.addEventListener("play", () => { startMusicTicker(); updateMusicPlayer(); });
  els.musicAudio.addEventListener("pause", updateMusicPlayer);
  els.musicAudio.addEventListener("loadedmetadata", updateMusicPlayer);

  // Zoeken op audionaam in de bibliotheek: je eigen muziek plus de audio-index.
  els.musicLibrarySearch.addEventListener("input", () => {
    clearTimeout(musicSearchTimer);
    musicSearchTimer = setTimeout(() => runMusicSearch(els.musicLibrarySearch.value), 220);
  });
  els.musicLibraryResults.addEventListener("click", (event) => {
    const add = event.target.closest("[data-music-search-add]");
    if (add) addMusicSearchResult(add);
  });
  els.musicLibraryDialog.addEventListener("close", () => {
    els.musicLibrarySearch.value = "";
    runMusicSearch("");
  });

  // Het whiteboard staat in een eigen venster; tekenen, ideekaartjes slepen en
  // opslaan hoort daar, niet bij de klikken op de muziekpagina.
  els.boardCanvas.addEventListener("pointerdown", boardDown);
  els.boardCanvas.addEventListener("pointermove", boardMove);
  els.boardCanvas.addEventListener("pointerup", boardUp);
  els.boardCanvas.addEventListener("pointercancel", boardUp);
  els.boardIdeas.addEventListener("pointerdown", boardIdeaDown);
  els.boardIdeas.addEventListener("input", (event) => {
    const field = event.target.closest("[data-board-idea-text]");
    if (!field) return;
    const idea = board.ideas[Number(field.dataset.boardIdeaText)];
    if (idea) {
      idea.text = field.value;
      board.dirty = true;
    }
  });
  els.boardIdeas.addEventListener("click", (event) => {
    const remove = event.target.closest("[data-board-idea-remove]");
    if (!remove) return;
    board.ideas.splice(Number(remove.dataset.boardIdeaRemove), 1);
    boardIdeasRender();
    boardMarkDirty();
  });
  els.boardColors.addEventListener("click", (event) => {
    const swatch = event.target.closest("[data-board-color]");
    if (!swatch) return;
    board.color = swatch.dataset.boardColor;
    board.tool = "pen";
    boardToolUi();
  });
  els.boardDialog.addEventListener("click", (event) => {
    const size = event.target.closest("[data-board-size]");
    if (size) {
      board.width = Number(size.dataset.boardSize) || 3;
      boardToolUi();
      return;
    }
    const mode = event.target.closest("[data-board-mode]");
    if (mode) {
      board.tool = mode.dataset.boardMode === "erase" ? "erase" : "pen";
      boardToolUi();
    }
  });
  els.boardUndo.addEventListener("click", () => {
    if (!board.strokes.length) return;
    board.strokes.pop();
    boardRender();
    boardMarkDirty();
  });
  els.boardClear.addEventListener("click", () => {
    if (!board.strokes.length && !board.ideas.length) return;
    if (!window.confirm("Clear the whole whiteboard?")) return;
    board.strokes = [];
    board.ideas = [];
    boardRender();
    boardIdeasRender();
    boardMarkDirty();
  });
  els.boardIdea.addEventListener("click", boardAddIdea);
  els.boardSave.addEventListener("click", saveBoard);
  for (const button of [els.boardDone, els.boardClose]) {
    button.addEventListener("click", () => {
      if (board.dirty && !window.confirm("Close without saving the whiteboard?")) return;
      els.boardDialog.close();
    });
  }
}

/* ------------------------------------------------------- shared projects */
/* Eén pagina voor beide richtingen: wat je van anderen ontving (uit de
   ontvangstmap, met de gegevens uit het manifest) en de zips die je zelf
   klaarmaakte in de exportmap. De server leest die twee mappen; de browser
   toont ze alleen. */

const shared = { data: null, seenAt: 0, marked: false };

const FOLDER_ICON = '<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true" focusable="false"><path fill="currentColor" d="M1.5 3.5a1 1 0 0 1 1-1h3.6l1.4 1.5h5.5a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-10.5a1 1 0 0 1-1-1z"/></svg>';

/* Waar een ontvangen project bij hoort. "sender" is de nuttigste stand: je
   ziet meteen wat één producer je allemaal stuurde. */
function sharedGroupLabel(item, mode) {
  if (mode === "sender") return item.from ? `From ${item.from}` : "Who sent it is unknown";
  if (mode === "kind") return item.kind === "logic" ? "Logic projects" : "FL Studio projects";
  if (mode === "folder") {
    const parts = String(item.folder || "").split(/[\\/]/).filter(Boolean);
    return parts.length ? parts[parts.length - 1] : "No folder";
  }
  if (mode === "month") {
    const stamp = Number(item.mtime) || 0;
    if (!stamp) return "No date";
    return new Date(stamp * 1000).toLocaleDateString(dateLocale(), { month: "long", year: "numeric" });
  }
  return "";
}

/* Wanneer een project binnenkwam: de datum uit het manifest, anders de
   wijzigingstijd van het bestand. Alles in milliseconden. */
function sharedStamp(item) {
  const fromManifest = Date.parse(item.shared_at || "");
  if (Number.isFinite(fromManifest)) return fromManifest;
  return (Number(item.mtime) || 0) * 1000;
}

function isSharedNew(item) {
  // Eerste bezoek: dan is niets "nieuw", anders staat alles te schreeuwen.
  if (!shared.seenAt) return false;
  return sharedStamp(item) > shared.seenAt;
}

function sortSharedItems(items) {
  const list = [...items];
  if (state.sharedSort === "name") {
    list.sort((a, b) => String(a.title || "").localeCompare(String(b.title || "")));
  } else if (state.sharedSort === "sender") {
    list.sort((a, b) => String(a.from || "").localeCompare(String(b.from || ""))
      || String(a.title || "").localeCompare(String(b.title || "")));
  } else {
    list.sort((a, b) => sharedStamp(b) - sharedStamp(a));
  }
  return list;
}

/* De badge in de zijbalk: hoeveel er nieuw is sinds je laatste bezoek. */
function updateSharedBadge(received) {
  const fresh = received.filter(isSharedNew).length;
  if (!els.countShared) return;
  els.countShared.textContent = fresh ? String(fresh) : String(received.length || "");
  els.countShared.classList.toggle("is-new", Boolean(fresh));
  els.countShared.title = fresh ? `${fresh} new since your last visit` : "";
}

async function refreshSharedBadge() {
  try {
    updateSharedBadge((await api("/api/shared")).received || []);
  } catch { /* een badge mag het starten nooit tegenhouden */ }
}

/* Per project een label kiezen: dezelfde categorieën als in de hoofdlijst. */
function sharedLabelPicker(item) {
  const current = item.label ? String(item.label.id) : "";
  const options = ['<option value="">—</option>'].concat(
    state.labels.map((label) => `<option value="${label.id}"${String(label.id) === current ? " selected" : ""}>${esc(label.name)}</option>`),
  ).join("");
  return `<select class="shared-label-pick" data-shared-label="${item.id}"`
    + ` aria-label="Label for ${esc(item.title)}" title="Choose a label">${options}</select>`;
}

async function setSharedItemLabel(projectId, labelId) {
  try {
    const result = await api(`/api/projects/${projectId}/label`, {
      method: "POST",
      body: { label_id: labelId },
    });
    const item = ((shared.data && shared.data.received) || []).find((row) => row.id === projectId);
    if (item) item.label = (result && result.label) || null;
    if (shared.data) renderShared(shared.data);
  } catch (error) {
    toast(error.message, "error");
  }
}

function sharedPickHtml(item) {
  return `<input type="checkbox" class="shared-pick" data-shared-pick="${item.id}"`
    + `${state.sharedSelected.has(item.id) ? " checked" : ""} aria-label="Select ${esc(item.title)}">`;
}

function sharedLabelHtml(item) {
  if (!item.label) return "";
  return `<span class="shared-label" style="--label-color:${esc(item.label.color || "")}">`
    + `<span class="label-dot"></span>${esc(item.label.name)}</span>`;
}

/* De afzender is een knop: één klik en je ziet alles van die producer. */
function sharedFromHtml(item) {
  if (!item.from) return "";
  return `<button type="button" class="shared-from" data-shared-sender="${esc(item.from)}"`
    + ` title="Only from ${esc(item.from)}">${esc(item.from)}</button>`;
}

function sharedReceivedItems(data) {
  const query = state.sharedQuery.trim().toLowerCase();
  let items = data.received || [];
  if (state.sharedSender) items = items.filter((item) => (item.from || "") === state.sharedSender);
  if (query) {
    items = items.filter((item) => [item.title, item.from, item.message, item.folder]
      .filter(Boolean).join(" ").toLowerCase().includes(query));
  }
  const filter = state.sharedFilter;
  if (filter === "flp") items = items.filter((item) => item.kind !== "logic");
  else if (filter === "logic") items = items.filter((item) => item.kind === "logic");
  else if (filter === "new") items = items.filter(isSharedNew);
  else if (filter === "note") items = items.filter((item) => Boolean(item.message));
  else if (filter === "unopened") items = items.filter((item) => !Number(item.opens));
  return sortSharedItems(items);
}

function sharedReceivedRow(item) {
  const facts = [item.kind === "logic" ? "Logic" : "FL",
    item.from ? `from ${sharedFromHtml(item)}` : "",
    fmtDate(item.mtime)].filter(Boolean).join(" · ");
  const note = item.message ? `<span class="shared-note">“${esc(item.message)}”</span>` : "";
  const fresh = isSharedNew(item) ? '<span class="shared-new">new</span>' : "";
  return `<li class="shared-item" data-shared-id="${item.id}">
    ${sharedPickHtml(item)}
    <span class="shared-dot ${item.kind === "logic" ? "logic" : ""}" aria-hidden="true"></span>
    <span class="shared-main">
      <span class="shared-title">${esc(item.title)}</span>
      <span class="shared-meta">${fresh}${facts}${sharedLabelHtml(item)}</span>
      ${note}
    </span>
    <span class="shared-actions">
      ${sharedLabelPicker(item)}
      <button type="button" class="btn btn-ghost btn-mini" data-shared-open="${item.id}">Open</button>
      <button type="button" class="icon-btn" data-shared-folder="${item.id}" title="Show in folder" aria-label="Show in folder">${FOLDER_ICON}</button>
    </span>
  </li>`;
}

/* Compact is een echte tabel: vaste kolommen, zodat namen, afzenders en
   datums onder elkaar uitlijnen en je ze in één oogopslag vergelijkt. */
function sharedCompactHead() {
  return `<li class="shared-row shared-row-head" aria-hidden="true">
    <span></span><span>Project</span><span>From</span><span>Date</span><span>Type</span><span></span>
  </li>`;
}

function sharedCompactRow(item) {
  const fresh = isSharedNew(item) ? '<span class="shared-new">new</span>' : "";
  return `<li class="shared-item shared-row" data-shared-id="${item.id}">
    ${sharedPickHtml(item)}
    <span class="shared-row-name">${fresh}${esc(item.title)}${sharedLabelHtml(item)}</span>
    <span class="shared-row-from">${sharedFromHtml(item) || '<span class="muted">—</span>'}</span>
    <span class="shared-row-date">${fmtDate(item.mtime)}</span>
    <span class="shared-row-kind">${item.kind === "logic" ? "Logic" : "FL"}</span>
    <span class="shared-actions">
      ${sharedLabelPicker(item)}
      <button type="button" class="btn btn-ghost btn-mini" data-shared-open="${item.id}">Open</button>
      <button type="button" class="icon-btn" data-shared-folder="${item.id}" title="Show in folder" aria-label="Show in folder">${FOLDER_ICON}</button>
    </span>
  </li>`;
}

function sharedReceivedItem(item) {
  return state.sharedView === "compact" ? sharedCompactRow(item) : sharedReceivedRow(item);
}

function sharedReceivedHtml(data) {
  if (!data.received.length) {
    return '<li class="empty-note">Nothing received yet. Get a zip from someone and open it with <b>⇣ Open a received zip…</b></li>';
  }
  const items = sharedReceivedItems(data);
  if (!items.length) {
    return '<li class="empty-note">Nothing matches that search.</li>';
  }
  const head = state.sharedView === "compact" ? sharedCompactHead() : "";
  if (state.sharedGroup === "none") return head + items.map(sharedReceivedItem).join("");
  const groups = new Map();
  for (const item of items) {
    const label = sharedGroupLabel(item, state.sharedGroup);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(item);
  }
  // Binnen een groep het nieuwste bovenaan, zodat elke groep hetzelfde leest.
  for (const list of groups.values()) {
    list.splice(0, list.length, ...sortSharedItems(list));
  }
  const newest = (list) => Math.max(...list.map((item) => Number(item.mtime) || 0));
  const ordered = [...groups.entries()].sort((a, b) =>
    state.sharedSort === "newest"
      ? (newest(b[1]) - newest(a[1])) || a[0].localeCompare(b[0])
      : a[0].localeCompare(b[0]));
  return ordered.map(([label, list]) => {
    const folded = state.sharedFolded.has(label);
    return `<li class="shared-group">
      <details class="shared-group-box" data-shared-group="${esc(label)}"${folded ? "" : " open"}>
        <summary class="shared-group-head">
          <span class="shared-group-name">${esc(label)}</span>
          <span class="count">${list.length}</span>
          ${list.filter(isSharedNew).length ? `<span class="shared-new">${list.filter(isSharedNew).length} new</span>` : ""}
        </summary>
        <ul class="page-list shared-list shared-group-items">${head}${list.map(sharedReceivedItem).join("")}</ul>
      </details>
    </li>`;
  }).join("");
}

function sharedSentHtml(data) {
  if (!data.sent.length) {
    if (data.export_status && data.export_status !== "ok") {
      return '<li class="empty-note">These zips cannot be listed right now. The folder below says why.</li>';
    }
    return '<li class="empty-note">No zips yet. Open a project and use <b>Make ZIP</b> under <b>Send this project</b>, or share a music selection under <b>Music albums</b>.</li>';
  }
  return data.sent.map((item) => {
    const title = item.name.replace(/\.zip$/i, "");
    return `<li class="shared-item">
      <span class="shared-dot zip" aria-hidden="true"></span>
      <span class="shared-main">
        <span class="shared-title">${esc(title)}</span>
        <span class="shared-meta">${fmtBytes(item.bytes)} · ${fmtDate(item.mtime)}</span>
      </span>
      <span class="shared-actions">
        <button type="button" class="btn btn-ghost btn-mini" data-sent-send="${esc(item.path)}" title="Send this zip with WeTransfer: enter the address it should go to">WeTransfer</button>
        <button type="button" class="icon-btn" data-sent-folder="${esc(item.path)}" title="Show in folder" aria-label="Show in folder">${FOLDER_ICON}</button>
      </span>
    </li>`;
  }).join("");
}

function renderShared(data) {
  shared.data = data;
  const received = data.received || [];
  const sent = data.sent || [];
  els.countReceived.textContent = received.length || "";
  els.countSent.textContent = sent.length || "";
  updateSharedBadge(received);
  els.sharedGroup.value = state.sharedGroup;
  // Het label gaat mee weg, anders staat er "Group by" zonder keuzemenu.
  els.sharedGroup.closest("label").hidden = !received.length;
  els.sharedFold.hidden = !received.length || state.sharedGroup === "none";
  /* De gekozen weergave hangt aan de lijst zelf; de groepen erven hem. */
  const view = state.sharedView;
  els.sharedReceived.className = `page-list shared-list view-${view}`
    + (view === "cards" && state.sharedGroup === "none" ? " is-grid" : "")
    + (view === "cards" && state.sharedCardSize === "dense" ? " cards-dense" : "");
  const views = els.sharedPage.querySelector(".shared-views");
  if (views) views.hidden = !received.length;
  for (const button of els.sharedPage.querySelectorAll("[data-shared-view]")) {
    button.setAttribute("aria-pressed", button.dataset.sharedView === view ? "true" : "false");
  }
  const fresh = received.filter(isSharedNew).length;
  els.sharedNewCount.textContent = fresh || "";
  // Dezelfde telling voor de chip ernaast: hoeveel is er nog niet geopend?
  for (const chip of els.sharedPage.querySelectorAll("[data-shared-filter]")) {
    chip.setAttribute("aria-pressed", chip.dataset.sharedFilter === state.sharedFilter ? "true" : "false");
  }
  els.sharedNewLine.textContent = fresh
    ? `${fresh} new since your last visit.`
    : (shared.seenAt ? "Nothing new since your last visit." : "This is your first look at these projects.");
  els.sharedSort.value = state.sharedSort;
  els.sharedSenderChip.hidden = !state.sharedSender;
  els.sharedSenderName.textContent = state.sharedSender ? `From ${state.sharedSender}` : "";
  els.sharedCardSize.hidden = view !== "cards";
  els.sharedCardSize.textContent = state.sharedCardSize === "dense" ? "Bigger cards" : "Smaller cards";
  els.sharedBulk.hidden = !state.sharedSelected.size;
  els.sharedBulkCount.textContent = `${state.sharedSelected.size} selected`;
  const signature = state.labels.map((label) => label.id).join(",");
  if (els.sharedBulkLabel.dataset.signature !== signature) {
    els.sharedBulkLabel.innerHTML = '<option value="">No label</option>'
      + state.labels.map((label) => `<option value="${label.id}">${esc(label.name)}</option>`).join("");
    els.sharedBulkLabel.dataset.signature = signature;
  }
  els.sharedReceived.innerHTML = sharedReceivedHtml({ received });
  /* De volgende keer begint de telling bij wat er nu ligt; de markering van
     deze sessie blijft staan omdat hij aan de onthouden grens hangt. */
  if (received.length) {
    const newest = Math.max(...received.map(sharedStamp));
    try {
      if (newest > (Number(window.localStorage.getItem("dawscanner.sharedSeen")) || 0)) {
        window.localStorage.setItem("dawscanner.sharedSeen", String(newest));
      }
    } catch { /* privé-modus */ }
  }
  els.sharedSent.innerHTML = sharedSentHtml({ sent, export_status: data.export_status });
  els.sharedInboxHint.textContent = data.inbox ? `Received projects are unpacked into ${data.inbox}` : "";
  els.sharedInboxHint.title = data.inbox || "";
  els.sharedExportFolder.disabled = !data.export_dir;
  const status = data.export_status || "";
  if (!data.export_dir) {
    els.sharedSentHint.textContent = "Choose an export folder in Settings → Sharing to make zips.";
  } else if (status === "missing") {
    els.sharedSentHint.textContent = `The export folder ${data.export_dir} does not exist (any more). Choose another one in Settings → Sharing.`;
  } else if (status === "timeout" || status === "error" || status === "busy") {
    els.sharedSentHint.textContent = `The export folder ${data.export_dir} cannot be read right now. Give DAWScanner access to it, or reconnect the disk.`;
  } else {
    els.sharedSentHint.textContent = `These zips are in ${data.export_dir}. WeTransfer does the sending; this list is what you made.`;
  }
  els.sharedSentHint.title = data.export_dir || "";
}

/* Een label zetten op alles wat je aanvinkte: dezelfde route als in de
   hoofdlijst, dus je categorieën blijven één geheel. */
async function applySharedLabel(labelId) {
  const ids = [...state.sharedSelected];
  if (!ids.length) return;
  try {
    const result = await api("/api/projects/label", {
      method: "POST",
      body: { ids, label_id: labelId },
    });
    const label = labelId === null ? null : labelById(labelId);
    toast(`${result.updated} project${result.updated === 1 ? "" : "s"} → ${label ? label.name : "no label"}`);
    state.sharedSelected.clear();
    await loadLabels();
    await loadSharedPage();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function loadSharedPage() {
  try {
    renderShared(await api("/api/shared"));
  } catch (error) {
    els.sharedReceived.innerHTML = `<li class="drawer-empty">${esc(error.message)}</li>`;
    els.sharedSent.innerHTML = "";
  }
}

function sendZipWithWeTransfer(button) {
  const path = button.dataset.sentSend;
  if (path) openWeTransferDialog(path, path.split(/[\\/]/).pop());
}

function initShared() {
  try {
    const remembered = window.localStorage.getItem("dawscanner.sharedGroup");
    if (["none", "sender", "month", "folder", "kind"].includes(remembered)) state.sharedGroup = remembered;
    const view = window.localStorage.getItem("dawscanner.sharedView");
    if (["rows", "cards", "compact"].includes(view)) state.sharedView = view;
    const sort = window.localStorage.getItem("dawscanner.sharedSort");
    if (["newest", "name", "sender"].includes(sort)) state.sharedSort = sort;
    const size = window.localStorage.getItem("dawscanner.sharedCardSize");
    if (["comfy", "dense"].includes(size)) state.sharedCardSize = size;
    const seen = Number(window.localStorage.getItem("dawscanner.sharedSeen"));
    if (Number.isFinite(seen) && seen > 0) shared.seenAt = seen;
  } catch { /* privé-modus: dan de standaard */ }
  els.sharedPage?.addEventListener("click", async (event) => {
    const from = event.target.closest("[data-shared-sender]");
    if (from) {
      state.sharedSender = from.dataset.sharedSender;
      state.sharedFilter = "all";
      if (shared.data) renderShared(shared.data);
      return;
    }
    const chip = event.target.closest("[data-shared-filter]");
    if (chip) {
      state.sharedFilter = chip.dataset.sharedFilter;
      if (shared.data) renderShared(shared.data);
      return;
    }
    const viewBtn = event.target.closest("[data-shared-view]");
    if (viewBtn) {
      state.sharedView = viewBtn.dataset.sharedView;
      try { window.localStorage.setItem("dawscanner.sharedView", state.sharedView); } catch { /* privé-modus */ }
      if (shared.data) renderShared(shared.data);
      return;
    }
    const open = event.target.closest("[data-shared-open]");
    if (open) {
      openDrawer(Number(open.dataset.sharedOpen));
      return;
    }
    const folder = event.target.closest("[data-shared-folder]");
    if (folder) {
      folder.disabled = true;
      try {
        await api(`/api/projects/${folder.dataset.sharedFolder}/launch`, { method: "POST", body: { target: "folder" } });
      } catch (error) {
        toast(error.message, "error");
      } finally {
        folder.disabled = false;
      }
      return;
    }
    const sentFolder = event.target.closest("[data-sent-folder]");
    if (sentFolder) {
      await revealExport(sentFolder.dataset.sentFolder);
      return;
    }
    const send = event.target.closest("[data-sent-send]");
    if (send) await sendZipWithWeTransfer(send);
  });
  // Zoeken en groeperen gebeurt in de browser: de server levert de lijst al.
  els.sharedSearch.addEventListener("input", () => {
    state.sharedQuery = els.sharedSearch.value;
    if (shared.data) renderShared(shared.data);
  });
  els.sharedGroup.addEventListener("change", () => {
    state.sharedGroup = els.sharedGroup.value;
    try { window.localStorage.setItem("dawscanner.sharedGroup", state.sharedGroup); } catch { /* privé-modus */ }
    if (shared.data) renderShared(shared.data);
  });
  els.sharedSort.addEventListener("change", () => {
    state.sharedSort = els.sharedSort.value;
    try { window.localStorage.setItem("dawscanner.sharedSort", state.sharedSort); } catch { /* privé-modus */ }
    if (shared.data) renderShared(shared.data);
  });
  els.sharedSenderClear.addEventListener("click", () => {
    state.sharedSender = "";
    if (shared.data) renderShared(shared.data);
  });
  els.sharedCardSize.addEventListener("click", () => {
    state.sharedCardSize = state.sharedCardSize === "dense" ? "comfy" : "dense";
    try { window.localStorage.setItem("dawscanner.sharedCardSize", state.sharedCardSize); } catch { /* privé-modus */ }
    if (shared.data) renderShared(shared.data);
  });
  els.sharedBulkApply.addEventListener("click", () => {
    const value = els.sharedBulkLabel.value;
    applySharedLabel(value ? Number(value) : null);
  });
  els.sharedBulkReveal.addEventListener("click", async () => {
    const ids = [...state.sharedSelected];
    if (!ids.length) return;
    for (const id of ids) {
      try {
        await api(`/api/projects/${id}/launch`, { method: "POST", body: { target: "folder" } });
      } catch (error) {
        toast(error.message, "error");
        break;
      }
    }
    toast(`${ids.length} project${ids.length === 1 ? "" : "s"} shown in the folder.`);
  });
  els.sharedBulkClear.addEventListener("click", () => {
    state.sharedSelected.clear();
    if (shared.data) renderShared(shared.data);
  });
  // Aanvinken: de bulkbalk verschijnt zonder de hele lijst opnieuw te tekenen.
  els.sharedPage?.addEventListener("change", (event) => {
    const labelPick = event.target.closest("[data-shared-label]");
    if (labelPick) {
      const value = labelPick.value;
      setSharedItemLabel(Number(labelPick.dataset.sharedLabel), value ? Number(value) : null);
      return;
    }
    const pick = event.target.closest("[data-shared-pick]");
    if (!pick) return;
    const id = Number(pick.dataset.sharedPick);
    if (pick.checked) state.sharedSelected.add(id);
    else state.sharedSelected.delete(id);
    els.sharedBulk.hidden = !state.sharedSelected.size;
    els.sharedBulkCount.textContent = `${state.sharedSelected.size} selected`;
  });
  // Meteen bij het starten laten zien of er iets nieuws binnenkwam.
  refreshSharedBadge();
  els.sharedFold.addEventListener("click", () => {
    const boxes = [...els.sharedReceived.querySelectorAll("details[data-shared-group]")];
    if (!boxes.length) return;
    const anyOpen = boxes.some((box) => box.open);
    for (const box of boxes) {
      box.open = !anyOpen;
      if (anyOpen) state.sharedFolded.add(box.dataset.sharedGroup);
      else state.sharedFolded.delete(box.dataset.sharedGroup);
    }
    els.sharedFold.textContent = anyOpen ? "Expand groups" : "Collapse groups";
  });
  // Onthouden welke groep je dichtvouwde, ook als de lijst opnieuw tekent.
  els.sharedReceived.addEventListener("toggle", (event) => {
    const box = event.target.closest("details[data-shared-group]");
    if (!box) return;
    if (box.open) state.sharedFolded.delete(box.dataset.sharedGroup);
    else state.sharedFolded.add(box.dataset.sharedGroup);
  }, true);
  els.sharedExportFolder.addEventListener("click", async () => {
    try {
      await api("/api/export/folder", { method: "POST", body: {} });
    } catch (error) {
      toast(error.message, "error");
    }
  });
}

/* Een gedeeld project ontvangen: zip kiezen, de server pakt hem uit in de
   ontvangstmap en scant; zodra het project in de index staat gaat het open. */
async function receiveShared() {
  if (els.receiveBtn.disabled) return;
  els.receiveBtn.disabled = true;
  const label = els.receiveBtn.textContent;
  els.receiveBtn.textContent = "⇣ Opening…";
  try {
    const data = await api("/api/share/receive", { method: "POST", body: {} });
    if (data.cancelled) return;
    const who = data.from ? ` from ${data.from}` : "";
    toast(`Received “${data.title}”${who}. Adding it to your library…`);
    if (data.message) toast(`${data.from || "Note"}: ${data.message}`);
    await waitForReceived(data);
  } catch (error) {
    toast(error.message, "error");
  } finally {
    els.receiveBtn.disabled = false;
    els.receiveBtn.textContent = label;
  }
}

async function waitForReceived(data) {
  // Liep er al een scan, dan na die scan nog één voor de ontvangstmap.
  let started = data.scan_started;
  const deadline = Date.now() + 10 * 60 * 1000;
  while (Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 800));
    const current = await api("/api/state").catch(() => null);
    if (!current) continue;
    applyState(current);
    if (current.scan && current.scan.running) continue;
    if (!started) {
      const again = await api("/api/scan", { method: "POST", body: {} }).catch(() => null);
      started = Boolean(again && again.started);
      continue;
    }
    break;
  }
  await loadProjects();
  if (!data.project) return;
  const params = new URLSearchParams({ q: data.title, page_size: "50" });
  const found = await api(`/api/projects?${params}`).catch(() => null);
  const target = (found?.items || []).find((item) => item.path === data.project
    || item.path.replace(/\/$/, "") === data.project.replace(/\/$/, ""));
  if (target) {
    openDrawer(target.id);
  } else {
    toast(`“${data.title}” is in ${data.inbox}; it shows up after the next scan.`);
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
  button.textContent = "Connecting…";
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
  // De index vraagt om een oordeel bij een nieuw project, een project dat je
  // vaak opent of een dat lang niet beoordeeld is. Die vraag hoort vóór het
  // paneel; "Decide later" opent de details alsnog.
  const wantsReview = project.prompt_reason === "opens" || project.prompt_reason === "stale";
  if (wantsReview && state.labels.length) {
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
  loadProjectPlayer(project.id);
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

async function setDrawerLabel(labelId, noUndo = false) {
  const id = state.drawerId;
  if (!id) return;
  const before = state.drawerProject && state.drawerProject.label ? state.drawerProject.label.id : null;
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
    if (state.drawerProject && state.drawerProject.id === id) state.drawerProject.label = result.label;
    if (state.labelFilter) loadProjects();
    else renderRows();
    await loadLabels();
    renderLabelbar();
    const text = result.label ? `Label: ${result.label.name}` : "Label cleared";
    if (noUndo || before === (labelId ?? null)) toast(text);
    else toastUndo(text, async () => {
      if (state.drawerId === id) await setDrawerLabel(before, true);
      else await labelListItem(state.items.find((entry) => entry.id === id) || { id }, before, true);
    });
  } catch (error) {
    toast(error.message, "error");
  }
}

function closeDrawer() {
  stopProjectPlayer();
  closeExportMenu();
  state.drawerId = null;
  state.drawerProject = null;
  document.body.classList.remove("drawer-open");
  els.drawer.setAttribute("aria-hidden", "true");
  els.drawer.inert = true;
  els.drawerScrim.hidden = true;
  els.drawerBody.querySelectorAll("audio").forEach((audio) => audio.pause());
}

/* ------------------------------------------------------- losse sporen renderen */

/* Kies mixer-sporen en render ze elk solo, in één opdracht: rauw met de eigen
   engine, of met alle effecten via FL Studio (per spoor een solo-kopie). */
const tracksPick = { project: null, data: null };

function tracksDialogEl() {
  let dialog = document.getElementById("tracksDialog");
  if (dialog) return dialog;
  dialog = document.createElement("dialog");
  dialog.id = "tracksDialog";
  dialog.className = "settings tracks-dialog";
  dialog.setAttribute("aria-labelledby", "tracksTitle");
  dialog.innerHTML = `
    <div class="dialog-head">
      <h2 id="tracksTitle">Render separate tracks</h2>
      <button type="button" class="icon-btn" data-tracks-close aria-label="Close">✕</button>
    </div>
    <div class="dialog-body">
      <p class="hint">Tick the mixer tracks you want. Each one is rendered solo, all in one go, and you get one wav per track in a folder.</p>
      <div class="tracks-tools">
        <button type="button" class="link-btn" data-tracks-all>Select all</button>
        <button type="button" class="link-btn" data-tracks-none>Select none</button>
      </div>
      <ul class="tracks-list" data-tracks-list></ul>
      <fieldset class="tracks-mode">
        <legend>How</legend>
        <label class="check"><input type="radio" name="tracksMode" value="raw" checked>
          <span><b>Raw</b> — without any effect: no plugins like Auto-Tune, no FL effects or EQ. Fast, made by DAWScanner.</span></label>
        <label class="check" data-tracks-fl><input type="radio" name="tracksMode" value="fx">
          <span><b>With all effects</b> — FL Studio renders each track itself, exactly as in FL. FL opens once per track; close FL first.</span></label>
      </fieldset>
      <p class="form-error" data-tracks-error hidden></p>
    </div>
    <div class="dialog-foot">
      <button type="button" class="btn btn-ghost" data-tracks-close>Cancel</button>
      <button type="button" class="btn btn-primary" data-tracks-go>Render</button>
    </div>`;
  document.body.appendChild(dialog);
  dialog.addEventListener("click", (event) => {
    if (event.target.closest("[data-tracks-close]")) dialog.close();
    if (event.target.closest("[data-tracks-all]") || event.target.closest("[data-tracks-none]")) {
      const on = Boolean(event.target.closest("[data-tracks-all]"));
      dialog.querySelectorAll("[data-track]").forEach((box) => { box.checked = on; });
      updateTracksButton();
    }
    if (event.target.closest("[data-tracks-go]")) startTracksRender();
  });
  dialog.addEventListener("change", updateTracksButton);
  return dialog;
}

function updateTracksButton() {
  const dialog = document.getElementById("tracksDialog");
  if (!dialog) return;
  const count = dialog.querySelectorAll("[data-track]:checked").length;
  const button = dialog.querySelector("[data-tracks-go]");
  button.disabled = !count;
  button.textContent = count === 1 ? "Render 1 track" : `Render ${count} tracks`;
  if (window.dawscannerI18n) window.dawscannerI18n.translate(button);
}

async function openTracksDialog(project) {
  const dialog = tracksDialogEl();
  tracksPick.project = project;
  dialog.querySelector("#tracksTitle").textContent = `Render separate tracks — ${baseTitle(project)}`;
  const list = dialog.querySelector("[data-tracks-list]");
  const error = dialog.querySelector("[data-tracks-error]");
  error.hidden = true;
  list.innerHTML = '<li class="muted">Reading the mixer…</li>';
  if (window.dawscannerI18n) window.dawscannerI18n.translate(dialog);
  if (!dialog.open) dialog.showModal();
  try {
    const data = await api(`/api/projects/${project.id}/tracks`);
    tracksPick.data = data;
    if (!data.tracks.length) {
      list.innerHTML = `<li class="muted">${esc(data.reason || "No mixer track in this project has a channel on it.")}</li>`;
    } else {
      list.innerHTML = data.tracks.map((track) => {
        const channels = track.channels.slice(0, 3).join(", ")
          + (track.channel_count > 3 ? ` +${track.channel_count - 3}` : "");
        const effects = track.effects.length ? ` · ${track.effects.slice(0, 3).join(", ")}` : "";
        return `<li><label class="check">
          <input type="checkbox" data-track="${track.iid}"${track.playing ? " checked" : ""}>
          <span><b>${esc(track.name)}</b>${track.playing ? "" : ' <span class="muted">(not in the song)</span>'}
          <small class="muted">${esc(channels)}${esc(effects)}</small></span></label></li>`;
      }).join("");
    }
    const flRow = dialog.querySelector("[data-tracks-fl]");
    const flRadio = flRow.querySelector("input");
    flRadio.disabled = !data.fl_studio;
    flRow.title = data.fl_studio ? `Renders in ${data.fl_studio}` : "FL Studio is not installed on this computer";
    const rawRadio = dialog.querySelector('input[name="tracksMode"][value="raw"]');
    rawRadio.disabled = data.engine === false;
    if (rawRadio.disabled && data.fl_studio) flRadio.checked = true;
  } catch (failure) {
    list.innerHTML = "";
    error.textContent = failure.message;
    error.hidden = false;
  }
  updateTracksButton();
  if (window.dawscannerI18n) window.dawscannerI18n.translate(dialog);
}

async function startTracksRender() {
  const dialog = document.getElementById("tracksDialog");
  const project = tracksPick.project;
  if (!dialog || !project) return;
  const tracks = [...dialog.querySelectorAll("[data-track]:checked")].map((box) => Number(box.dataset.track));
  const effects = dialog.querySelector('input[name="tracksMode"]:checked')?.value === "fx";
  const error = dialog.querySelector("[data-tracks-error]");
  const button = dialog.querySelector("[data-tracks-go]");
  button.disabled = true;
  try {
    engine.status = await api(`/api/projects/${project.id}/render-audio`, {
      method: "POST", body: { tracks, effects },
    });
    dialog.close();
    toast(effects
      ? `${tracks.length} track${tracks.length === 1 ? "" : "s"} queued for FL Studio — keep FL closed meanwhile.`
      : `${tracks.length} track${tracks.length === 1 ? "" : "s"} queued — you can keep working.`);
    engine.open = true;
    renderEngineStatus();
    pollEngine();
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
    button.disabled = false;
  }
}

/* ------------------------------------------------------- renderstudio */

/* Eén plek voor alles wat audio maakt. Links je hele bibliotheek met vinkjes,
   rechts wat je wilt, waar het heen gaat en de wachtrij. Een keuze geldt voor
   alle aangevinkte projecten tegelijk; dat scheelt per project klikken.
   Dezelfde opdrachten als in het projectpaneel; het projectbestand verandert nooit. */
const STUDIO_PAGE = 60;
const STUDIO_SELECT_MAX = 2000;
const studio = {
  items: [], total: 0, page: 0, loading: false, done: false, request: 0,
  filter: "", sort: "recent", query: "",
  selected: new Map(), // id → {id, name, kind}
  lastClicked: null, option: "", tracksFor: null, tracks: null,
  searchTimer: 0, observer: null, loaded: false, panelInView: false,
  hideAutosaves: null, // null: zoals de projectlijst
  tracksBy: new Map(), // project → {loading} | {data} | {error}
  picks: new Map(), // project → Set van sporen die jij koos
  open: new Set(), // projecten waarvan de sporen openstaan
  previewKey: null, // "project:spoor" (of "project:all") dat nu voorspeelt
  highlightTimer: 0,
  lastPlaying: false,
};

const STUDIO_OPTIONS = [
  { id: "raw", title: "Whole song · raw", text: "Only what was recorded and played: no plugins, no FL effects or EQ, every insert straight to the master. Made by DAWScanner, in the background.", kinds: ["flp", "logic"] },
  { id: "full", title: "Whole song · with effects", text: "FL Studio renders the song itself, with every effect and plugin, exactly as in FL. FL opens and closes by itself; close it first.", kinds: ["flp"], fl: true },
  { id: "tracks", title: "Separate tracks · raw", text: "Every mixer track solo as its own wav, without any effect. Made by DAWScanner; quick.", kinds: ["flp"] },
  { id: "tracksfx", title: "Separate tracks · with effects", text: "Every mixer track solo as its own wav, with all its effects. FL Studio renders each track itself; close FL first.", kinds: ["flp"], fl: true },
  { id: "instrumental", title: "Instrumental · with effects", text: "The song without the vocals, as one wav — for a rapper or singer. Vocal tracks are found by name (vocal, vox, adlib, bgv…); check them per project. FL Studio renders it.", kinds: ["flp"], fl: true },
  { id: "acapella", title: "Acapella · with effects", text: "Only the vocals, with their effects, as one wav. Vocal tracks are found by name; tick the right ones per project. FL Studio renders it.", kinds: ["flp"], fl: true },
  { id: "stems", title: "Stems for another DAW", text: "Every mixer insert as a wet and a dry FLAC, for another DAW or producer.", kinds: ["flp"] },
  { id: "logic", title: "Logic · with plugins", text: "The audio regions through each track's plugins (Audio Units on this Mac), with fader and pan.", kinds: ["logic"] },
];

function studioEl(id) {
  return document.getElementById(id);
}

function studioParams(page) {
  const params = new URLSearchParams({ sort: studio.sort, page: String(page), page_size: String(STUDIO_PAGE), dedupe: "1" });
  if (studio.query) params.set("q", studio.query);
  if (studio.filter === "flp" || studio.filter === "logic") params.set("kind", studio.filter);
  if (studio.filter === "noaudio") params.set("preview", "0");
  if (studio.filter === "favorite") params.set("favorite", "1");
  if (studioHidesAutosaves()) params.set("hide_autosaves", "1");
  return params;
}

function studioHidesAutosaves() {
  return studio.hideAutosaves === null ? Boolean(state.hideAutosaves) : studio.hideAutosaves;
}

/* Dezelfde schakelaar als boven de projectlijst: aan = autosaves tonen. */
function renderStudioAutosaves() {
  const button = studioEl("renderAutosaves");
  if (!button) return;
  const hide = studioHidesAutosaves();
  button.setAttribute("aria-pressed", hide ? "false" : "true");
  button.title = hide
    ? "Autosaves (Backup folders and “(autosaved …)” files) are left out of this list; switch on to see them"
    : "Autosaves are shown; switch off to keep them out of this list";
  if (window.dawscannerI18n) window.dawscannerI18n.translate(button);
}

function loadStudio() {
  if (!studio.loaded) {
    studio.loaded = true;
    studioReload();
  }
  renderStudioAutosaves();
  renderStudioDest();
  renderStudioPanel();
  renderStudioQueue(engine.status);
  pollEngine();
}

function studioReload() {
  studio.items = [];
  studio.page = 0;
  studio.done = false;
  studio.request += 1;
  const list = studioEl("renderResults");
  if (list) list.innerHTML = "";
  studioEl("renderListBox")?.scrollTo({ top: 0 });
  studioLoadMore();
}

async function studioLoadMore() {
  if (studio.loading || studio.done) return;
  studio.loading = true;
  const request = studio.request;
  const more = studioEl("renderMore");
  if (more) more.innerHTML = `<span class="muted small">${esc(tr("Loading…"))}</span>`;
  try {
    const data = await api(`/api/projects?${studioParams(studio.page).toString()}`);
    if (request !== studio.request) return;
    studio.total = data.total;
    studio.items.push(...data.items);
    studio.page += 1;
    studio.done = studio.items.length >= data.total || !data.items.length;
    studioEl("renderResults").insertAdjacentHTML("beforeend", data.items.map(studioRow).join(""));
    studioEl("renderTotal").textContent = data.total === 1 ? "1 project" : `${data.total.toLocaleString()} projects`;
    if (more) {
      more.innerHTML = studio.done
        ? (studio.items.length ? "" : `<p class="hint">${esc(tr(studio.query || studio.filter ? "No project matches this search." : "No projects yet. Scan your folders first."))}</p>`)
        : `<button type="button" class="btn btn-ghost btn-mini" data-render-more>${esc(tr("Show more"))}</button>`;
    }
    renderStudioSelectAll();
    if (window.dawscannerI18n) window.dawscannerI18n.translate(studioEl("renderPickCard"));
  } catch (error) {
    if (more) more.innerHTML = `<p class="hint">${esc(error.message)}</p>`;
  } finally {
    if (request === studio.request) studio.loading = false;
  }
}

function studioJobText(id) {
  const job = ((engine.status && engine.status.jobs) || {})[String(id)];
  if (!job) return null;
  if (job.state === "running") return { cls: "running", text: `${job.progress || 0}%` };
  if (job.state === "queued") return { cls: "queued", text: "waiting" };
  if (job.state === "done") return { cls: "done", text: "rendered" };
  if (job.state === "stopped") return { cls: "stopped", text: "stopped" };
  return { cls: "failed", text: "failed" };
}

function studioRow(item) {
  const checked = studio.selected.has(item.id);
  const job = studioJobText(item.id);
  const status = job
    ? `<span class="studio-pill ${job.cls}">${esc(tr(job.text))}</span>`
    : item.preview_url
      ? `<span class="studio-pill has">${esc(tr("has audio"))}</span>`
      : `<span class="studio-pill none">${esc(tr("no audio"))}</span>`;
  const folder = String(item.dir || "").split(/[\\/]/).filter(Boolean).slice(-1)[0] || "";
  // De hele rij is de knop; het vakje laat alleen de stand zien. Een echt
  // aanklikbaar vakje binnen een klikbare rij schakelde twee keer (aan en weer uit).
  return `<li class="studio-row${checked ? " selected" : ""}" data-render-row="${item.id}" role="checkbox" tabindex="0" aria-checked="${checked}">
    <span class="studio-check"><input type="checkbox" data-render-check="${item.id}"${checked ? " checked" : ""} tabindex="-1" aria-hidden="true"></span>
    <span class="render-kind">${item.kind === "logic" ? "Logic" : "FL"}</span>
    <span class="studio-name"><span class="studio-name-line"><strong>${esc(baseTitle(item))}</strong><span class="studio-pick-badge" data-pick-badge hidden></span></span><small class="muted">${esc(folder)}</small></span>
    <span class="studio-bpm muted small">${item.tempo ? `${esc(fmtBpm(item.tempo))} BPM` : ""}</span>
    ${status}
  </li>`;
}

function studioToggle(id, on, item = null) {
  const found = item || studio.items.find((entry) => entry.id === id);
  if (on) studio.selected.set(id, { id, name: found ? baseTitle(found) : `#${id}`, kind: found ? found.kind : "flp" });
  else studio.selected.delete(id);
  const row = document.querySelector(`[data-render-row="${id}"]`);
  if (row) {
    row.classList.toggle("selected", on);
    row.setAttribute("aria-checked", String(on));
    const box = row.querySelector("[data-render-check]");
    if (box) box.checked = on;
  }
}

function studioSelectionChanged() {
  // Luister je naar een project dat niet meer aangevinkt is, dan stopt dat.
  if (studio.previewKey && !studio.selected.has(Number(studio.previewKey.split(":")[0]))) stopStudioPreview();
  renderStudioSelectAll();
  renderStudioPanel();
}

function renderStudioSelectAll() {
  const box = studioEl("renderSelectAll");
  const label = studioEl("renderSelectAllLabel");
  const count = studioEl("renderSelectedCount");
  const clear = studioEl("renderClear");
  if (!box) return;
  const shown = studio.items.length;
  const allShown = shown > 0 && studio.items.every((item) => studio.selected.has(item.id));
  box.checked = allShown;
  box.indeterminate = !allShown && studio.items.some((item) => studio.selected.has(item.id));
  const total = Math.min(studio.total, STUDIO_SELECT_MAX);
  label.textContent = studio.total > shown ? `Select all ${total.toLocaleString()}` : "Select all";
  const size = studio.selected.size;
  count.textContent = size ? (size === 1 ? "1 selected" : `${size.toLocaleString()} selected`) : "";
  clear.hidden = !size;
  // Smal venster: het paneel staat onder de lange lijst; een balk onderin brengt je erheen.
  const float = studioEl("renderFloat");
  if (float) {
    float.hidden = !size || studio.panelInView;
    studioEl("renderFloatText").textContent = count.textContent;
  }
  if (window.dawscannerI18n) window.dawscannerI18n.translate(box.closest(".studio-selectbar"));
}

/* Alles wat bij de zoekopdracht en filter past, ook wat nog niet geladen is. */
async function studioSelectAll(on) {
  if (!on) {
    // Ook wat"Select all" buiten de geladen pagina's aanvinkte moet weg; anders
    // blijven er onzichtbare projecten geselecteerd en rendert de knop ze mee.
    studio.selected.clear();
    studioSelectionChanged();
    return;
  }
  for (const item of studio.items) studioToggle(item.id, true, item);
  if (studio.total > studio.items.length) {
    const request = studio.request;
    let page = 0;
    const params = studioParams(0);
    params.set("page_size", "200");
    while (studio.selected.size < STUDIO_SELECT_MAX) {
      params.set("page", String(page));
      const data = await api(`/api/projects?${params.toString()}`).catch(() => null);
      if (!data || request !== studio.request) break;
      for (const item of data.items) studioToggle(item.id, true, item);
      page += 1;
      if (!data.items.length || page * 200 >= data.total) break;
    }
  }
  studioSelectionChanged();
}

function studioKinds() {
  const kinds = new Set();
  for (const entry of studio.selected.values()) kinds.add(entry.kind === "logic" ? "logic" : "flp");
  return kinds;
}

function studioSingleFl() {
  if (studio.selected.size !== 1) return null;
  const [entry] = studio.selected.values();
  return entry.kind === "logic" ? null : entry;
}

function renderStudioPanel() {
  const picked = studioEl("renderPicked");
  const box = studioEl("renderOptions");
  if (!box) return;
  const size = studio.selected.size;
  const names = [...studio.selected.values()].slice(0, 3).map((entry) => entry.name);
  picked.innerHTML = !size
    ? esc(tr("Tick one or more projects on the left."))
    : size === 1
      ? `<b>${esc(names[0])}</b>`
      : `<b>${size.toLocaleString()}</b> ${esc(tr("projects"))}: ${esc(names.join(", "))}${size > 3 ? " …" : ""}`;
  const kinds = studioKinds();
  const noFl = engine.status && engine.status.fl_studio === null;
  const single = studioSingleFl();
  if (studio.option && !studioOptionUsable(STUDIO_OPTIONS.find((o) => o.id === studio.option), kinds, single, noFl)) {
    if (size) studio.option = "";
  }
  box.innerHTML = STUDIO_OPTIONS.map((option) => {
    const usable = studioOptionUsable(option, kinds, single, noFl);
    const why = !size ? "" : option.fl && noFl ? "FL Studio is not installed on this computer"
      : option.single && !single ? "Tick exactly one FL Studio project"
      : !usable ? (option.kinds.includes("logic") ? "Only for Logic projects" : "Only for FL Studio projects") : "";
    const active = studio.option === option.id;
    return `<button type="button" role="radio" class="render-option${active ? " active" : ""}" data-render-option="${option.id}"
        aria-checked="${active}"${size && !usable ? " disabled" : ""}${why ? ` title="${esc(tr(why))}"` : ""}>
      <strong>${esc(tr(option.title))}</strong>
      <span>${esc(tr(why && size ? why : option.text))}</span>
    </button>`;
  }).join("");
  renderStudioTracksBox();
  updateStudioGo();
}

function studioOptionUsable(option, kinds, single, noFl) {
  if (!option) return false;
  if (option.fl && noFl) return false;
  if (option.single) return Boolean(single);
  if (!kinds.size) return true;
  return option.kinds.some((kind) => kinds.has(kind));
}

/* -------- losse sporen: per project kiezen en voorluisteren */

function studioIsTracks() {
  return ["tracks", "tracksfx", "instrumental", "acapella"].includes(studio.option);
}

/* Instrumental of Acapella: gekozen sporen samen in één wav. */
function studioMix() {
  return studio.option === "instrumental" || studio.option === "acapella" ? studio.option : "";
}

/* Welke groep sporen-keuzes bij een optie hoort: wisselen tussen groepen begint opnieuw. */
function studioPickGroup(option) {
  return option === "instrumental" || option === "acapella" ? option : "tracks";
}

/* Standaard: elk spoor dat in het nummer speelt, min wat je altijd weglaat. */
function studioTrackDefaults(data) {
  const mix = studioMix();
  if (mix) {
    // Zang op naam: bij een instrumental alles behalve zang, bij een acapella alleen zang.
    const playing = data.tracks.filter((track) => track.playing);
    const pool = playing.length ? playing : data.tracks;
    return new Set(pool.filter((track) => Boolean(track.vocal) === (mix === "acapella")).map((track) => track.iid));
  }
  const skip = state.renderSkipTracks || [];
  return new Set(data.tracks.filter((track) => track.playing && !skip.includes(track.iid)).map((track) => track.iid));
}

/* Wat er van een project meegaat: jouw keuze, anders de standaard; null als de mixer nog niet gelezen is. */
function studioPicked(id) {
  if (studio.picks.has(id)) return studio.picks.get(id);
  const info = studio.tracksBy.get(id);
  return info && info.data ? studioTrackDefaults(info.data) : null;
}

async function studioLoadTracks(id) {
  const known = studio.tracksBy.get(id);
  if (known && (known.data || known.loading)) return;
  studio.tracksBy.set(id, { loading: true });
  renderStudioTracksBox();
  try {
    const data = await api(`/api/projects/${id}/tracks`);
    studio.tracksBy.set(id, { data });
  } catch (error) {
    studio.tracksBy.set(id, { error: error.message });
  }
  renderStudioTracksBox();
  updateStudioGo();
}

function studioTrackRows(id, info) {
  if (!info || info.loading) return `<li class="hint">${esc(tr("Reading the mixer…"))}</li>`;
  if (info.error) return `<li class="hint">${esc(info.error)} <button type="button" class="btn btn-ghost btn-mini" data-ptrack-retry="${id}">${esc(tr("Try again"))}</button></li>`;
  const data = info.data;
  if (!data.tracks.length) return `<li class="hint">${esc(data.reason || tr("No mixer track in this project has a channel on it."))}</li>`;
  const picked = studioPicked(id);
  const skip = state.renderSkipTracks || [];
  return data.tracks.map((track) => {
    const key = `${id}:${track.iid}`;
    const playing = studio.previewKey === key && songPlayer.playing;
    const channels = track.channels.slice(0, 3).join(", ") + (track.channel_count > 3 ? ` +${track.channel_count - 3}` : "");
    const effects = track.effects.length ? ` · ${track.effects.slice(0, 3).join(", ")}` : "";
    const notes = [track.playing ? "" : tr("(not in the song)"), !studioMix() && skip.includes(track.iid) ? tr("(always left out)") : ""].filter(Boolean).join(" ");
    return `<li class="ptrack-row${studio.previewKey === key ? " previewing" : ""}" data-ptrack-iid="${track.iid}">
      <button type="button" class="ptrack-play${playing ? " on" : ""}" data-ptrack-play="${key}"
        title="${esc(tr(playing ? "Pause" : "Listen to this track on its own"))}" aria-label="${esc(tr(playing ? "Pause" : "Listen to this track on its own"))}">${playing ? "❚❚" : "▶"}</button>
      <label class="check">
        <input type="checkbox" data-ptrack-check="${key}"${picked && picked.has(track.iid) ? " checked" : ""}>
        <span><b>${esc(track.name)}</b>${track.vocal ? ` <span class="ptrack-vocal">${esc(tr("vocal"))}</span>` : ""}${notes ? ` <span class="muted">${esc(notes)}</span>` : ""}
        <small class="muted">${esc(channels)}${esc(effects)}</small></span>
      </label>
    </li>`;
  }).join("");
}

// Bulk: alles aan of uit in elk aangevinkt project.
async function studioBulkTracks(on) {
  const entries = studioIsTracks() ? studioTargets(studio.option) : [];
  if (!entries.length) return;
  await Promise.all(entries.map((entry) => Promise.resolve(studioLoadTracks(entry.id))));
  for (const entry of entries) {
    const info = studio.tracksBy.get(entry.id);
    if (!info || !info.data) continue;
    studio.picks.set(entry.id, new Set(on ? info.data.tracks.map((track) => track.iid) : []));
  }
  renderStudioTracksBox();
  updateStudioGo();
}

// Keuzes ook buiten het uitgeklapte project zichtbaar: badge in de rij links.
function studioRefreshPickBadges(entries) {
  const picked = new Map(entries.map((entry) => [entry.id, studioPicked(entry.id)]));
  for (const row of document.querySelectorAll("[data-render-row]")) {
    const badge = row.querySelector("[data-pick-badge]");
    if (!badge) continue;
    const set = picked.get(Number(row.dataset.renderRow));
    const count = set ? set.size : 0;
    badge.hidden = count === 0;
    badge.textContent = count ? `${count} ${tr("tracks")}` : "";
  }
}

// Zoekveld per project: rijen die niet matchen verdwijnen, zonder hertekenen.
function studioApplyTrackQuery(id) {
  const item = document.querySelector(`[data-ptrack="${id}"]`);
  if (!item) return;
  const query = String((studio.trackQuery && studio.trackQuery.get(id)) || "").trim().toLowerCase();
  let shown = 0;
  for (const row of item.querySelectorAll(".ptrack-row")) {
    const match = !query || row.textContent.toLowerCase().includes(query);
    row.hidden = !match;
    if (match) shown += 1;
  }
  const none = item.querySelector(".ptrack-none");
  if (none) none.hidden = shown > 0 || !query;
}

function renderStudioTracksBox() {
  const box = studioEl("renderTracksBox");
  if (!box) return;
  const card = studioEl("renderTracksCard");
  const entries = studioIsTracks() ? studioTargets(studio.option) : [];
  box.hidden = !entries.length;
  if (card) card.hidden = box.hidden;
  if (box.hidden) {
    studioRefreshPickBadges([]);
    return;
  }
  // Meteen één project open (het eerste), zodat je de sporen direct ziet.
  if (entries.length && !entries.some((entry) => studio.open.has(entry.id))) studio.open.add(entries[0].id);
  for (const entry of entries) {
    if (studio.open.has(entry.id)) studioLoadTracks(entry.id);
  }
  const list = studioEl("renderProjectTracks");
  const keepScroll = list.scrollTop;
  list.innerHTML = entries.map((entry) => {
    const info = studio.tracksBy.get(entry.id);
    const open = studio.open.has(entry.id);
    const picked = studioPicked(entry.id);
    const total = info && info.data ? info.data.tracks.length : 0;
    const status = !info || info.loading ? tr("Reading the mixer…")
      : info.error ? tr("the mixer could not be read")
      : picked ? `${picked.size} / ${total} ${tr(total === 1 ? "track" : "tracks")}${studio.picks.has(entry.id) ? ` · ${tr("your choice")}` : ""}`
      : tr("every track that plays");
    return `<li class="ptrack${open ? " open" : ""}${studio.picks.has(entry.id) && picked && !picked.size ? " empty" : ""}" data-ptrack="${entry.id}">
      <button type="button" class="ptrack-head" data-ptrack-toggle="${entry.id}" aria-expanded="${open}">
        <span class="ptrack-caret" aria-hidden="true">${open ? "▾" : "▸"}</span>
        <span class="ptrack-name">${esc(entry.name)}</span>
        <span class="ptrack-count">${esc(status)}</span>
      </button>
      ${open ? `<div class="ptrack-body">
        <div class="ptrack-tools">
          <input type="search" class="ptrack-search" data-ptrack-search="${entry.id}" placeholder="${esc(tr("Search tracks"))}" aria-label="${esc(tr("Search tracks"))}" value="${esc((studio.trackQuery && studio.trackQuery.get(entry.id)) || "")}" autocomplete="off">
          <button type="button" class="btn btn-ghost btn-mini${studio.previewKey === `${entry.id}:all` ? " active" : ""}" data-ptrack-song="${entry.id}" title="${esc(tr("Play the whole song; the tracks that sound light up in the list"))}">▶ ${esc(tr("Whole song"))}</button>
          <button type="button" class="btn btn-ghost btn-mini" data-ptrack-all="${entry.id}:1">${esc(tr("Select all"))}</button>
          <button type="button" class="btn btn-ghost btn-mini" data-ptrack-all="${entry.id}:0">${esc(tr("Select none"))}</button>
          ${studio.picks.has(entry.id) ? `<button type="button" class="btn btn-ghost btn-mini" data-ptrack-reset="${entry.id}">${esc(tr("Back to the default"))}</button>` : ""}
        </div>
        <ul class="render-tracks-list">${studioTrackRows(entry.id, info)}</ul>
        <div class="hint ptrack-none" hidden>${esc(tr("Nothing matches"))}</div>
      </div>` : ""}
    </li>`;
  }).join("");
  list.scrollTop = keepScroll;
  for (const entry of entries) if (studio.open.has(entry.id)) studioApplyTrackQuery(entry.id);
  studioRefreshPickBadges(entries);
  const chosen = entries.map((entry) => studioPicked(entry.id)).filter(Boolean);
  const known = chosen.reduce((sum, set) => sum + set.size, 0);
  const summary = studioEl("renderTracksSummary");
  if (summary) {
    const count = `${entries.length} ${tr(entries.length === 1 ? "project" : "projects")}`;
    summary.textContent = known ? `${count} · ${known} ${tr("tracks chosen so far")}` : count;
  }
  const input = studioEl("renderSkipInput");
  if (input && document.activeElement !== input) input.value = (state.renderSkipTracks || []).join(", ");
  // "Altijd weglaten" (bijv. de beat op spoor 1) hoort bij losse sporen, niet bij een instrumental.
  const skipRow = box.querySelector(".render-skip");
  if (skipRow) skipRow.hidden = Boolean(studioMix());
  if (window.dawscannerI18n) window.dawscannerI18n.translate(box);
}

async function saveRenderSkip(text) {
  const numbers = [...new Set(String(text).split(/[^0-9]+/).filter(Boolean).map(Number)
    .filter((number) => number >= 1 && number <= 125))].sort((a, b) => a - b);
  try {
    const data = await api("/api/settings", { method: "PUT", body: { render_skip_tracks: numbers } });
    state.renderSkipTracks = data.render_skip_tracks || numbers;
  } catch (error) {
    toast(error.message, "error");
    return;
  }
  renderStudioTracksBox();
  updateStudioGo();
}

/* Per project: welke sporen, of "playing" (dan leest de wachtrij de mixer zelf). */
function studioTrackPlan() {
  return studioTargets(studio.option).map((entry) => {
    const own = studio.picks.get(entry.id);
    return { id: entry.id, name: entry.name, tracks: own ? [...own].sort((a, b) => a - b) : (studioMix() ? "auto" : "playing") };
  });
}

async function studioChoose(option) {
  if (studioPickGroup(option) !== studioPickGroup(studio.option)) studio.picks.clear();
  studio.option = option;
  studioEl("renderError").hidden = true;
  if (!studioIsTracks()) stopStudioPreview();
  renderStudioPanel();
}

/* Voorluisteren: de speler van het project, met alleen de kanalen van dat ene spoor. */
async function startStudioPreview(id, iid) {
  const key = `${id}:${iid === null ? "all" : iid}`;
  if (studio.previewKey === key && songPlayer.preview && songPlayer.projectId === id) {
    togglePlayer();
    setTimeout(renderStudioTracksBox, 60);
    return;
  }
  const info = studio.tracksBy.get(id);
  const track = info && info.data ? info.data.tracks.find((entry) => entry.iid === iid) : null;
  const name = (studio.selected.get(id) || {}).name || "";
  studio.previewKey = key;
  studioEl("renderPreview").hidden = false;
  studioEl("renderPreviewWhat").textContent = iid === null
    ? `${name} — ${tr("whole song")}`
    : `${name} — ${track ? track.name : `Insert ${iid}`}`;
  startStudioHighlight();
  if (songPlayer.preview && songPlayer.projectId === id) {
    setSoloInsert(iid);
    if (!songPlayer.playing) togglePlayer();
    setTimeout(renderStudioTracksBox, 60);
    return;
  }
  renderStudioTracksBox();
  const wanted = () => Boolean(studio.previewKey && studio.previewKey.startsWith(`${id}:`));
  await loadProjectPlayer(id, studioEl("renderPreviewRoot"), wanted, { preview: true, solo: iid });
  if (!wanted() || songPlayer.projectId !== id) return;
  const part = studio.previewKey.split(":")[1];
  setSoloInsert(part === "all" ? null : Number(part));
  if (!songPlayer.playing) togglePlayer();
  setTimeout(renderStudioTracksBox, 120);
}

/* Tijdens het voorluisteren: welke kanalen hebben nu een clip of noot, en op
   welk mixerspoor zitten die. Die sporen lichten op in de lijst, de clips in de speler. */
function studioSounding() {
  const data = songPlayer.data;
  const channels = new Set();
  if (!data || !songPlayer.playing) return { channels, inserts: new Set() };
  const now = songTime();
  for (const clip of data.audio_clips || []) {
    const start = tickSeconds(clip.pos);
    if (now >= start && now < start + tickSeconds(clip.len)) channels.add(String(clip.channel));
  }
  const patterns = new Map((data.patterns || []).map((pattern) => [pattern.id, pattern]));
  for (const clip of data.clips || []) {
    const start = tickSeconds(clip.pos);
    if (now < start || now >= start + tickSeconds(clip.len)) continue;
    const pattern = patterns.get(clip.pattern);
    if (!pattern) continue;
    const inside = now - start;
    for (const note of pattern.notes) {
      const from = tickSeconds(note[0]);
      if (inside >= from && inside < from + Math.max(tickSeconds(note[2]), 0.05)) channels.add(String(note[3]));
    }
  }
  const inserts = new Set();
  for (const channel of data.channels || []) {
    if (channels.has(String(channel.iid)) && channel.insert !== null && channel.insert !== undefined) inserts.add(Number(channel.insert));
  }
  return { channels, inserts };
}

function paintStudioHighlight() {
  if (!studio.previewKey) return;
  const projectId = studio.previewKey.split(":")[0];
  const { channels, inserts } = studioSounding();
  for (const row of document.querySelectorAll(`[data-ptrack="${projectId}"] [data-ptrack-iid]`)) {
    row.classList.toggle("sounding", inserts.has(Number(row.dataset.ptrackIid)));
  }
  for (const clip of document.querySelectorAll("#renderPreviewRoot .pp-clip[data-pp-channel]")) {
    clip.classList.toggle("sounding", channels.has(clip.dataset.ppChannel));
  }
  // De ▶/❚❚-knoppen volgen de speler, ook als je in de speler zelf pauzeert.
  const playing = Boolean(songPlayer.playing);
  if (studio.lastPlaying !== playing) {
    studio.lastPlaying = playing;
    renderStudioTracksBox();
  }
}

function startStudioHighlight() {
  if (studio.highlightTimer) return;
  studio.highlightTimer = setInterval(paintStudioHighlight, 120);
}

function stopStudioHighlight() {
  clearInterval(studio.highlightTimer);
  studio.highlightTimer = 0;
  for (const row of document.querySelectorAll(".ptrack-row.sounding")) row.classList.remove("sounding");
}

function stopStudioPreview() {
  try {
    if (!studio.previewKey) return;
    studio.previewKey = null;
    stopStudioHighlight();
    if (songPlayer.preview) stopProjectPlayer();
    const box = document.getElementById("renderPreview");
    if (box) box.hidden = true;
    renderStudioTracksBox();
  } catch {
    // Bij het opstarten bestaat de studio nog niet: dan is er ook niets te stoppen.
  }
}

/* Welke projecten een keuze echt raakt: met effecten, sporen en stems alleen FL. */
function studioTargets(option) {
  const entries = [...studio.selected.values()];
  if (["full", "stems", "tracks", "tracksfx", "instrumental", "acapella"].includes(option)) return entries.filter((entry) => entry.kind !== "logic");
  if (option === "logic") return entries.filter((entry) => entry.kind === "logic");
  return entries;
}

function updateStudioGo() {
  const button = studioEl("renderGo");
  const hint = studioEl("renderGoHint");
  if (!button) return;
  const option = studio.option;
  const size = studio.selected.size;
  let label = "Render";
  let note = "";
  let ready = false;
  if (!size) note = "Tick one or more projects on the left.";
  else if (!option) note = "Choose what you want to render.";
  else if (studioIsTracks()) {
    const plan = studioTrackPlan();
    const usable = plan.filter((item) => typeof item.tracks === "string" || item.tracks.length);
    const effects = option === "tracksfx";
    const mix = studioMix();
    ready = usable.length > 0;
    if (mix) {
      const word = mix === "acapella" ? "acapella" : "instrumental";
      label = usable.length === 1 ? `Render the ${word}` : `Render ${usable.length.toLocaleString()} ${word}s`;
      if (plan.length === 1) ready = (studioPicked(plan[0].id) || { size: 1 }).size > 0;
    } else if (plan.length === 1) {
      const picked = studioPicked(plan[0].id);
      const count = picked ? picked.size : 0;
      label = count === 1 ? "Render 1 track" : `Render ${count} tracks`;
      ready = count > 0;
    } else {
      label = usable.length === 1 ? "Render the tracks of 1 project" : `Render the tracks of ${usable.length.toLocaleString()} projects`;
    }
    note = mix
      ? "One wav per project with the ticked tracks together, rendered by FL Studio; keep FL closed meanwhile."
      : effects
      ? "FL Studio renders every track solo, one after the other; keep FL closed meanwhile."
      : "Every track solo without effects, in the background.";
    const empty = plan.length - usable.length;
    if (empty > 0) note = `${note} ${empty === 1 ? "1 project has no track ticked and is skipped." : `${empty} projects have no track ticked and are skipped.`}`;
    const skipped = size - plan.length;
    if (skipped > 0) note = `${note} ${skipped === 1 ? "1 project is" : `${skipped} projects are`} skipped: this choice does not fit them.`;
  } else {
    const count = studioTargets(option).length;
    const skipped = size - count;
    ready = count > 0;
    const what = { raw: "raw", full: "with effects", logic: "with plugins", stems: "as stems" }[option];
    label = count === 1 ? `Render 1 project ${what}` : `Render ${count.toLocaleString()} projects ${what}`;
    note = option === "full" ? "FL Studio opens and closes by itself for each project; keep it closed meanwhile." : "";
    if (skipped > 0) note = `${note} ${skipped === 1 ? "1 project is" : `${skipped} projects are`} skipped: this choice does not fit them.`.trim();
  }
  button.textContent = label;
  button.disabled = !ready;
  if (hint) hint.textContent = note;
  if (window.dawscannerI18n) window.dawscannerI18n.translate(button.closest(".studio-go"));
}

async function studioGo() {
  const option = studio.option;
  const error = studioEl("renderError");
  if (!option || !studio.selected.size) return;
  error.hidden = true;
  const button = studioEl("renderGo");
  button.disabled = true;
  try {
    if (studioIsTracks()) {
      const effects = option === "tracksfx";
      const mix = studioMix();
      const plan = studioTrackPlan().filter((item) => typeof item.tracks === "string" || item.tracks.length);
      if (plan.length > 25 && !confirm(`Render the tracks of ${plan.length} projects? DAWScanner does them one by one in the background; you can stop whenever you want.`)) return;
      stopStudioPreview();
      for (const item of plan) {
        engine.status = await api(`/api/projects/${item.id}/render-audio`, {
          method: "POST",
          body: mix ? { mix, tracks: item.tracks } : { tracks: item.tracks, effects, skip: state.renderSkipTracks || [] },
        });
      }
      toast(mix
        ? `${plan.length === 1 ? "The " + mix : plan.length + " " + mix + "s"} queued for FL Studio — keep FL closed meanwhile.`
        : effects
        ? `The tracks of ${plan.length} project${plan.length === 1 ? "" : "s"} are queued for FL Studio — keep FL closed meanwhile.`
        : `The tracks of ${plan.length} project${plan.length === 1 ? "" : "s"} are queued — you can keep working.`);
    } else {
      const ids = studioTargets(option).map((entry) => entry.id);
      if (ids.length > 25 && !confirm(`Render ${ids.length} projects? DAWScanner does them one by one in the background; you can stop whenever you want.`)) return;
      if (option === "stems") {
        for (const id of ids) {
          engine.status = await api(`/api/projects/${id}/stems`, { method: "POST", body: {} });
        }
        toast(ids.length === 1 ? "Stems queued — the queue shows the progress." : `Stems of ${ids.length} projects queued.`);
      } else {
        const options = option === "full" ? { daw: true }
          : option === "logic" ? { mixer: true, plugins: true } : { raw: true };
        await startEngineRender(ids, true, options);
      }
    }
    pollEngine();
    renderEngineStatus();
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    updateStudioGo();
  }
}

/* -------- waar de renders heen gaan */

function renderStudioDest() {
  const path = studioEl("renderDestPath");
  if (!path) return;
  const own = state.renderDest || "";
  // Lange paden: het eind telt (de map zelf), het begin mag weg.
  const parts = own.split(/[\\/]/).filter(Boolean);
  path.textContent = own ? (parts.length > 3 ? `…/${parts.slice(-3).join("/")}` : own) : tr("DAWScanner's own render folder");
  path.title = own || state.renderDir || "";
  path.classList.toggle("muted", !own);
  studioEl("renderDestReset").hidden = !own;
  studioEl("renderDestHint").textContent = own
    ? "A copy of every finished render lands here with a readable name, like “Song - raw.wav”. Nothing is overwritten."
    : "Choose a folder to get every finished render there too, with a readable name.";
  if (window.dawscannerI18n) window.dawscannerI18n.translate(studioEl("renderDestBox"));
}

async function setRenderDest(folder) {
  try {
    await api("/api/settings", { method: "PUT", body: { render_dest: folder || "" } });
    state.renderDest = folder || "";
    renderStudioDest();
    toast(folder ? `Renders go to ${folder}` : "Renders stay in DAWScanner's own folder.");
  } catch (error) {
    toast(error.message, "error");
  }
}

async function chooseRenderDest() {
  if (state.nativePicker) {
    try {
      const data = await api("/api/pick-folder", { method: "POST", body: { path: state.renderDest || "" } });
      if (data && data.path) setRenderDest(data.path);
      return;
    } catch (error) {
      if (error.status !== 501) {
        toast(error.message, "error");
        return;
      }
    }
  }
  picker.target = null;
  picker.loaded = false;
  els.pickerTargetLabel.textContent = tr("Folder for your renders");
  els.pickerNative.hidden = !state.nativePicker;
  els.pickerMeta.textContent = "";
  picker.onChoose = (folder) => setRenderDest(folder);
  if (!els.browserDialog.open) els.browserDialog.showModal();
  loadPickerDir(state.renderDest || "");
}

/* -------- wachtrij */

function renderStudioQueue(status) {
  const list = studioEl("renderPageQueue");
  if (!list || studioEl("renderPage").hidden) return;
  const jobs = (status && status.jobs) || {};
  const rank = { running: 0, queued: 1, failed: 2, stopped: 3, done: 4 };
  const keys = Object.keys(jobs).sort((a, b) => (
    (rank[jobs[a].state] ?? 9) - (rank[jobs[b].state] ?? 9) || Number(b) - Number(a)
  ));
  list.innerHTML = keys.length
    ? keys.slice(0, 60).map((key) => renderQueueRow(status, key)).join("")
    : `<li class="renderqueue-row studio-queue-empty"><span class="muted">${esc(tr("Nothing rendered yet in this session. What you start here shows up in this list."))}</span></li>`;
  const failed = keys.filter((key) => jobs[key].state === "failed").length;
  const retry = studioEl("renderPageRetry");
  retry.hidden = failed === 0;
  retry.textContent = failed === 1 ? "Retry 1 failed" : `Retry ${failed} failed`;
  studioEl("renderPageStop").hidden = !(status && (status.running || status.queued));
  // De stand per project in de lijst links.
  for (const row of document.querySelectorAll("[data-render-row]")) {
    const id = Number(row.dataset.renderRow);
    const job = studioJobText(id);
    if (!job) continue;
    const pill = row.querySelector(".studio-pill");
    if (pill) {
      pill.className = `studio-pill ${job.cls}`;
      pill.textContent = tr(job.text);
    }
  }
  if (window.dawscannerI18n) window.dawscannerI18n.translate(studioEl("renderQueueCard"));
}

/* Het getal achter Renderstudio in het menu: wat er nu loopt of wacht. */
function updateRenderCount(status) {
  const count = document.getElementById("countRender");
  if (!count) return;
  const busy = status ? Number(status.queued || 0) + (status.running ? 1 : 0) : 0;
  count.textContent = busy ? String(busy) : "";
}

/* Vanuit het projectpaneel of de lijst: de studio met deze projecten aangevinkt. */
async function openRenderStudio(projectIds, option = "") {
  if (state.drawerId) closeDrawer();
  if (state.view !== "render") goToView("render");
  const ids = [].concat(projectIds).map(Number);
  studio.selected.clear();
  for (const id of ids) {
    const item = state.items.find((entry) => entry.id === id) || studio.items.find((entry) => entry.id === id)
      || (state.drawerProject && state.drawerProject.id === id ? state.drawerProject : null);
    studioToggle(id, true, item);
  }
  for (const row of document.querySelectorAll("[data-render-row]")) {
    const on = studio.selected.has(Number(row.dataset.renderRow));
    row.classList.toggle("selected", on);
    const box = row.querySelector("[data-render-check]");
    if (box) box.checked = on;
  }
  studioSelectionChanged();
  if (option) await studioChoose(option);
}

function initRenderStudio() {
  const page = studioEl("renderPage");
  if (!page) return;
  studioEl("renderSearch").addEventListener("input", () => {
    clearTimeout(studio.searchTimer);
    studio.searchTimer = setTimeout(() => {
      studio.query = studioEl("renderSearch").value.trim();
      studioReload();
    }, 200);
  });
  studioEl("renderAutosaves").addEventListener("click", () => {
    studio.hideAutosaves = !studioHidesAutosaves();
    renderStudioAutosaves();
    studioReload();
  });
  studioEl("renderSort").addEventListener("change", () => {
    studio.sort = studioEl("renderSort").value;
    studioReload();
  });
  studioEl("renderBack").addEventListener("click", () => goToView("all"));
  studioEl("renderGo").addEventListener("click", studioGo);
  studioEl("renderPageStop").addEventListener("click", stopEngineRenders);
  studioEl("renderPageRetry").addEventListener("click", retryFailedRenders);
  studioEl("renderSelectAll").addEventListener("change", (event) => studioSelectAll(event.target.checked));
  studioEl("renderClear").addEventListener("click", () => {
    for (const id of [...studio.selected.keys()]) studioToggle(id, false);
    studioSelectionChanged();
  });
  studioEl("renderDestPick").addEventListener("click", chooseRenderDest);
  studioEl("renderPreviewClose").addEventListener("click", stopStudioPreview);
  studioEl("renderFloatGo").addEventListener("click", () => {
    studioEl("renderPanel").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  studioEl("renderDestReset").addEventListener("click", () => setRenderDest(""));
  studioEl("renderDestOpen").addEventListener("click", () => {
    api("/api/renders/folder", { method: "POST", body: {} }).catch((error) => toast(error.message, "error"));
  });
  const box = studioEl("renderListBox");
  if (typeof IntersectionObserver === "function") {
    studio.observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) studioLoadMore();
    }, { root: box, rootMargin: "300px" });
    studio.observer.observe(studioEl("renderMore"));
    // De balk onderin alleen zolang de renderknop zelf niet in beeld is.
    new IntersectionObserver((entries) => {
      studio.panelInView = entries.some((entry) => entry.isIntersecting);
      renderStudioSelectAll();
    }).observe(studioEl("renderGoBox"));
  }
  page.addEventListener("input", (event) => {
    const search = event.target.closest("[data-ptrack-search]");
    if (!search) return;
    studio.trackQuery = studio.trackQuery || new Map();
    const id = Number(search.dataset.ptrackSearch);
    studio.trackQuery.set(id, search.value);
    studioApplyTrackQuery(id);
  });
  page.addEventListener("change", (event) => {
    if (event.target.id === "renderSkipInput") {
      saveRenderSkip(event.target.value);
      return;
    }
    const check = event.target.closest("[data-ptrack-check]");
    if (check) {
      const [id, iid] = check.dataset.ptrackCheck.split(":").map(Number);
      const picked = new Set(studioPicked(id) || []);
      if (check.checked) picked.add(iid);
      else picked.delete(iid);
      studio.picks.set(id, picked);
      renderStudioTracksBox();
      updateStudioGo();
    }
  });
  // Toetsenbord: spatie of Enter op een rij vinkt hem aan of uit.
  page.addEventListener("keydown", (event) => {
    const row = event.target.closest && event.target.closest("[data-render-row]");
    if (!row || (event.key !== " " && event.key !== "Enter")) return;
    event.preventDefault();
    row.click();
  });
  page.addEventListener("click", (event) => {
    if (event.target.closest("[data-render-more]")) {
      studioLoadMore();
      return;
    }
    const filter = event.target.closest("[data-render-filter]");
    if (filter) {
      studio.filter = filter.dataset.renderFilter;
      for (const chip of page.querySelectorAll("[data-render-filter]")) chip.classList.toggle("active", chip === filter);
      studioReload();
      return;
    }
    const row = event.target.closest("[data-render-row]");
    if (row && !event.target.closest("#renderSelectAll")) {
      event.preventDefault();
      const id = Number(row.dataset.renderRow);
      const on = !studio.selected.has(id);
      // Shift-klik: alles tussen de vorige klik en deze in één keer.
      if (event.shiftKey && studio.lastClicked !== null) {
        const ids = studio.items.map((item) => item.id);
        const from = ids.indexOf(studio.lastClicked);
        const to = ids.indexOf(id);
        if (from >= 0 && to >= 0) {
          for (const between of ids.slice(Math.min(from, to), Math.max(from, to) + 1)) studioToggle(between, on);
        }
      } else {
        studioToggle(id, on);
      }
      studio.lastClicked = id;
      studioSelectionChanged();
      return;
    }
    const option = event.target.closest("[data-render-option]");
    if (option && !option.disabled) {
      studioChoose(option.dataset.renderOption);
      return;
    }
    const retryTracks = event.target.closest("[data-ptrack-retry]");
    if (retryTracks) {
      const id = Number(retryTracks.dataset.ptrackRetry);
      studio.tracksBy.delete(id);
      studio.open.add(id);
      studioLoadTracks(id);
      return;
    }
    const bulkTracks = event.target.closest("[data-ptrack-bulk]");
    if (bulkTracks) {
      studioBulkTracks(bulkTracks.dataset.ptrackBulk === "1");
      return;
    }
    const toggleTracks = event.target.closest("[data-ptrack-toggle]");
    if (toggleTracks) {
      const id = Number(toggleTracks.dataset.ptrackToggle);
      if (studio.open.has(id)) studio.open.delete(id);
      else studio.open.add(id);
      renderStudioTracksBox();
      return;
    }
    const song = event.target.closest("[data-ptrack-song]");
    if (song) {
      const id = Number(song.dataset.ptrackSong);
      if (studio.previewKey === `${id}:all` && songPlayer.preview && songPlayer.projectId === id) {
        togglePlayer();
      } else {
        startStudioPreview(id, null);
      }
      return;
    }
    const play = event.target.closest("[data-ptrack-play]");
    if (play) {
      const [id, iid] = play.dataset.ptrackPlay.split(":").map(Number);
      startStudioPreview(id, iid);
      return;
    }
    const all = event.target.closest("[data-ptrack-all]");
    if (all) {
      const [id, on] = all.dataset.ptrackAll.split(":").map(Number);
      const info = studio.tracksBy.get(id);
      if (info && info.data) studio.picks.set(id, new Set(on ? info.data.tracks.map((track) => track.iid) : []));
      renderStudioTracksBox();
      updateStudioGo();
      return;
    }
    const reset = event.target.closest("[data-ptrack-reset]");
    if (reset) {
      studio.picks.delete(Number(reset.dataset.ptrackReset));
      renderStudioTracksBox();
      updateStudioGo();
      return;
    }
    const reveal = event.target.closest("#renderPageQueue [data-reveal-render]");
    if (reveal) {
      const id = reveal.closest("[data-id]")?.dataset.id;
      if (id) api(`/api/renders/${id}/reveal`, { method: "POST", body: {} }).catch((error) => toast(error.message, "error"));
      return;
    }
    const retry = event.target.closest("#renderPageQueue [data-retry]");
    const retryRow = retry && retry.closest("[data-id]");
    if (retryRow) retryRenders([Number(retryRow.dataset.id)]);
  });
}

/* Voor de rondleiding: laat de studio iets zien zonder iets te starten. */
window.scannerRender = {
  async show(option = "") {
    if (!studio.selected.size) {
      const first = studio.items.find((item) => item.kind !== "logic")
        || (state.items || []).find((item) => item.kind !== "logic");
      if (first) {
        studioToggle(first.id, true, first);
        studioSelectionChanged();
      }
    }
    if (option && studio.option !== option) await studioChoose(option);
  },
};

/* ------------------------------------------------------- render koppelen */

const renderLink = { project: null };

function openRenderDialog(project) {
  if (!project) return;
  renderLink.project = project;
  els.renderTitle.textContent = `Render for “${baseTitle(project)}”`;
  els.renderPath.value = project.linked_render || project.preview || "";
  els.renderSave.textContent = project.linked_render ? "Change" : "Link";
  els.renderUnlink.hidden = !project.linked_render;
  els.renderLinkError.hidden = true;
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
    els.renderLinkError.textContent = error.message;
    els.renderLinkError.hidden = false;
  } finally {
    els.renderSave.disabled = false;
  }
}

/* Andere versies van hetzelfde project: dezelfde map, dezelfde naam zonder
   de staart die iedereen er zelf op zet. De kaart blijft één project; dit is
   een blok eronder, zodat je niet hoeft te zoeken welke take de laatste is. */
function versionsHtml(data) {
  const rows = data.versions.map((version) => {
    const bits = [fmtDate(version.mtime)];
    if (version.tempo) bits.push(`${fmtBpm(version.tempo)} BPM`);
    if (version.samples_missing) bits.push(`${version.samples_missing} missing`);
    if (version.has_render) bits.push("render");
    return `<li data-open="${version.id}" title="${esc(version.path)}"${version.id === data.current_id ? ' class="current"' : ""}>
      <span class="version-name">${esc(version.name)}${version.id === data.current_id ? ' <span class="badge plain">this one</span>' : ""}</span>
      <span class="version-meta">${esc(bits.join(" · "))}</span>
      ${version.newest ? '<span class="badge accent">newest</span>' : ""}
    </li>`;
  }).join("");
  return `<h3>Versions <span class="count">${data.versions.length}</span></h3>
    <p class="drawer-empty">Same folder, same name without <code>_v3</code>, <code>_final</code> or <code>(1)</code>. Nothing on disk changes.</p>
    <ul class="version-list">${rows}</ul>`;
}

/* Van de badge "3 versions" naar de lijst met versies in het projectpaneel. */
async function showProjectVersions(id) {
  await openDrawer(id);
  showDrawerTab("overview");
  for (let tries = 0; tries < 20; tries += 1) {
    const block = els.drawerBody.querySelector(".versions-block");
    if (block) {
      block.scrollIntoView({ behavior: "smooth", block: "start" });
      block.classList.add("flash");
      setTimeout(() => block.classList.remove("flash"), 1200);
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
}

async function loadDrawerVersions(projectId) {
  const body = els.drawerBody;
  if (!body) return;
  const old = body.querySelector(".versions-block");
  if (old) old.remove();
  let data;
  try {
    data = await api(`/api/projects/${projectId}/versions`);
  } catch {
    return;
  }
  if (!data || !data.versions || data.versions.length < 2) return;
  if (!state.drawerProject || state.drawerProject.id !== projectId) return;
  const block = document.createElement("div");
  block.className = "section versions-block";
  block.innerHTML = versionsHtml(data);
  // In het tabblad Overzicht, direct onder het pad en de openknoppen. (Vroeger
  // ging dit vóór een .section die sinds de tabbladen in een tabblad zit, en
  // dan verscheen het blok nooit.)
  const pane = body.querySelector('[data-drawer-pane="overview"]') || body;
  const after = pane.querySelector(".path-actions");
  if (after && after.parentNode === pane) after.after(block);
  else pane.appendChild(block);
}

const WAVE_BARS = 320;

async function decodePeaks(url) {
  try {
    const response = await fetch(url);
    if (!response.ok) return null;
    const buffer = await response.arrayBuffer();
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return null;
    const context = new Context();
    const audio = await context.decodeAudioData(buffer);
    context.close();
    const channel = audio.getChannelData(0);
    const step = Math.max(1, Math.floor(channel.length / WAVE_BARS));
    const peaks = [];
    for (let bar = 0; bar < WAVE_BARS; bar += 1) {
      let top = 0;
      const start = bar * step;
      for (let index = start; index < Math.min(start + step, channel.length); index += 1) {
        const value = Math.abs(channel[index]);
        if (value > top) top = value;
      }
      peaks.push(Math.round(top * 1000) / 1000);
    }
    return peaks;
  } catch {
    return null;
  }
}

function drawWaveform(canvas, peaks) {
  const ratio = window.devicePixelRatio || 1;
  const width = Math.max(240, canvas.clientWidth || 480);
  const height = 90;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const context = canvas.getContext("2d");
  if (!context) return;
  context.scale(ratio, ratio);
  context.clearRect(0, 0, width, height);
  const middle = height / 2;
  const barWidth = width / peaks.length;
  context.fillStyle = "currentColor";
  peaks.forEach((peak, index) => {
    const size = Math.max(1, peak * (height - 8));
    context.fillRect(index * barWidth, middle - size / 2, Math.max(1, barWidth - 1), size);
  });
}

async function loadDrawerWaveform(project) {
  const canvas = els.drawerBody.querySelector("[data-waveform]");
  if (!canvas || !project.preview_url) return;
  let peaks = null;
  try {
    peaks = (await api(`/api/projects/${project.id}/peaks`)).peaks;
  } catch {
    peaks = null;
  }
  if (!peaks) {
    peaks = await decodePeaks(project.preview_url);
    if (peaks) {
      api(`/api/projects/${project.id}/peaks`, { method: "POST", body: { peaks } }).catch(() => {});
    }
  }
  if (!peaks) {
    canvas.replaceWith(Object.assign(document.createElement("p"), {
      className: "drawer-empty",
      textContent: "This format cannot be read here for a waveform.",
    }));
    return;
  }
  drawWaveform(canvas, peaks);
}

async function loadDrawerAb(projectId) {
  const slot = els.drawerBody.querySelector("[data-ab-body]");
  if (!slot) return;
  try {
    const data = await api(`/api/projects/${projectId}/ab`);
    if (state.drawerId !== projectId) return;
    if (!data.variants.length) {
      slot.innerHTML = '<p class="drawer-empty">Nothing to compare yet. Render the project, or render it without plugins.</p>';
      return;
    }
    slot.innerHTML = `<div class="ab-row">${data.variants.map((variant) =>
      `<button type="button" class="btn btn-ghost btn-mini ab-btn" data-ab-variant="${esc(variant.id)}" data-ab-url="${esc(variant.url)}" title="${esc(variant.name)}">${esc(variant.label)}</button>`).join("")}</div>
      <audio class="ab-audio" controls preload="none"></audio>
      <p class="muted small ab-note" data-ab-note></p>`;
  } catch (error) {
    slot.innerHTML = `<p class="drawer-empty">${esc(error.message)}</p>`;
  }
}

async function showSampleUsage(name) {
  const slot = els.drawerBody.querySelector("[data-sample-usage]");
  if (!slot) return;
  slot.innerHTML = '<p class="muted small">Looking up where this sample is used…</p>';
  try {
    const data = await api(`/api/samples/usage?name=${encodeURIComponent(name)}&limit=20`);
    if (!data.items.length) {
      slot.innerHTML = `<p class="drawer-empty">No indexed project uses “${esc(name)}”.</p>`;
      return;
    }
    slot.innerHTML = `<h4>${data.items.length} project${data.items.length === 1 ? "" : "s"} use “${esc(name)}”</h4>
      <ul class="insight-list">${data.items.map((row) => `<li data-open="${row.id}" title="${esc(row.path)}"><span class="insight-label">${esc(row.name)}</span><span class="insight-value">${esc(fmtDate(row.mtime))}</span></li>`).join("")}</ul>`;
  } catch (error) {
    slot.innerHTML = `<p class="drawer-empty">${esc(error.message)}</p>`;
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
  loadDrawerVersions(project.id);

  const missing = project.samples.filter((sample) => sample.status === "missing").length;
  const extra = project.extra || {};
  const meta = isLogic ? [
    ["BPM", project.tempo || !project.audio_bpm ? fmtBpm(project.tempo) : `~${fmtBpm(project.audio_bpm)} (${tr("from the render")})`],
    ["Logic Pro", project.version || "—"],
    ["Key", { html: keySelectHtml(project) }],
    ["Time signature", extra.time_signature || "—"],
    ["Tracks", project.channels ?? "—"],
    ["Sample rate", extra.sample_rate ? `${(extra.sample_rate / 1000).toLocaleString()} kHz` : "—"],
    ["Category", project.category || "—"],
    ["Audio files", `${project.samples_total}${missing ? ` · ${missing} missing` : ""}${extra.unused_audio ? ` · ${extra.unused_audio} unused` : ""}`],
  ] : [
    ["BPM", project.tempo || !project.audio_bpm ? fmtBpm(project.tempo) : `~${fmtBpm(project.audio_bpm)} (${tr("from the render")})`],
    ["Key", { html: keySelectHtml(project) }],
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
  if (missing) badges.push(`<span class="badge warn">${missing} ${isLogic ? "audio file" : "sample"}${missing === 1 ? "" : "s"} not found</span>`);
  if (project.duplicates.length) badges.push(`<span class="badge dup">${project.duplicates.length + 1}× the same file</span>`);
  if (project.error) badges.push(`<span class="badge error">${esc(project.error)}</span>`);
  if (project.author) badges.push(`<span class="badge plain">${esc(project.author)}</span>`);
  if (project.shared) {
    const who = project.shared.from ? `from ${project.shared.from}` : "shared with you";
    badges.push(`<span class="badge accent" title="${esc(project.shared.message || "Opened from a DAWScanner zip")}">⇣ ${esc(who)}</span>`);
  }
  if (project.genre) badges.push(`<span class="badge plain">${esc(project.genre)}</span>`);

  const samples = project.samples.length ? project.samples.map((sample) => {
    const name = sample.raw.split(/[\\/]/).pop();
    const statusLabel = tr(sample.status === "ok" ? "found" : sample.status === "missing" ? "not found" : "factory");
    const path = sample.resolved || sample.raw;
    return `<li title="${esc(statusLabel)}: ${esc(path)}">
      <span class="sample-dot ${esc(sample.status)}"></span>
      <span class="sample-name">${esc(name)}</span>
      <span class="sample-path">${esc(sample.resolved || tr(sample.status === "factory" ? "FL Studio factory" : "not found"))}</span>
      <button type="button" class="sample-use-btn" data-sample-use="${esc(name)}" title="${esc(tr("Which projects use this sample"))}" aria-label="${esc(tr("Which projects use this sample"))}">⧉</button>
    </li>`;
  }).join("") : `<li class="drawer-empty">${esc(tr("No samples in this project."))}</li>`;

  const duplicates = project.duplicates.length ? `<ul class="dup-list">${project.duplicates.map((dup) => `
    <li data-open="${dup.id}" title="${esc(dup.path)}">
      <span class="dup-name">${esc(dup.name)}</span>
      <span class="dup-meta">${esc(fmtDate(dup.mtime))}</span>
    </li>`).join("")}</ul>` : "";

  // Renders van de ingebouwde engine staan als <id>-<hash>.wav in de map renders.
  const engineMade = Boolean(project.linked_render
    && /[\\/]renders[\\/]\d+-[0-9a-f]{10}\.wav$/i.test(project.linked_render));
  const audio = `
    <div class="section audio-block">
      <h3>Render ${engineMade ? '<span class="badge accent">made by DAWScanner</span>' : project.linked_render ? '<span class="badge plain">linked</span>' : ""}</h3>
      ${project.preview_url
        ? `<audio controls preload="none" src="${esc(project.preview_url)}"></audio>
           <p class="render-file" title="${esc(project.linked_render || project.preview || "")}">${engineMade ? renderMadeText(project.render_info, isLogic) : esc(project.render_name || "")}</p>
           ${(project.render_check || []).length ? `<p class="render-check-warn">⚠ ${esc(project.render_check.join(" · "))}</p>` : ""}`
        : `<p class="drawer-empty">${isLogic ? "No render next to this project." : "No render (.wav/.mp3) next to this project."}</p>`}
      <div class="engine-render" data-engine-for="${project.id}">
        ${isLogic
          ? `<button type="button" class="btn btn-primary btn-mini" data-action="engine-render" data-mixer="1" data-plugins="1" title="Mix the audio regions through each track's plugins (Audio Units on this Mac, with the settings from the project) and its fader and pan, and keep the result as its render. Logic's own effects are not applied.">${project.preview_url ? "Render again" : "Render audio"}</button>
             <button type="button" class="btn btn-ghost btn-mini" data-action="engine-render" data-mixer="1" data-plugins="0" title="Faders and pan, but no plugins">Without plugins</button>
             <button type="button" class="btn btn-ghost btn-mini" data-action="engine-render" data-mixer="0" data-plugins="0" title="Every audio region at full level, without plugins, faders or pan">Bare regions</button>`
          : `<button type="button" class="btn btn-primary btn-mini" data-action="engine-render" data-raw="1" title="Only what was recorded and played, without any effect: no plugins like Auto-Tune and no FL Studio effects or EQ. Every insert goes straight to the master, so nothing disappears. Good for sending raw vocals or a beat.">${project.preview_url ? "Raw render again" : "Raw render"}</button>
             <button type="button" class="btn btn-ghost btn-mini" data-action="engine-render" data-daw="1" ${engine.status && engine.status.fl_studio === null ? 'disabled title="FL Studio is not installed on this computer"' : `title="FL Studio renders the project itself, with every effect and plugin, exactly as in FL. FL opens and closes by itself; close FL first."`}>Full via FL Studio</button>`}
        <span class="engine-status muted small" data-engine-status></span>
        <button type="button" class="btn btn-ghost btn-mini" data-action="studio" title="Separate tracks, instrumental, acapella, stems: every render choice for this project in the render studio">${isLogic ? "More in the render studio…" : "Tracks, instrumental, stems…"}</button>
      </div>
      ${renderPluginsHtml(project.render_info)}
      <div class="path-actions">
        <button type="button" class="btn btn-ghost btn-mini" data-action="session" title="Turn the rendered stems into a Reaper session (session.rpp) next to them">Reaper session…</button>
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
    <button type="button" class="label-chip none${project.label ? "" : " active"}" data-set-label="">${esc(tr("None"))}</button>
  </div>`;

  const tab = DRAWER_TABS.includes(state.drawerTab) ? state.drawerTab : "overview";
  const pane = (name) => `data-drawer-pane="${name}"${name === tab ? "" : " hidden"}`;
  const sampleCount = project.samples_total ? ` <span class="tab-count">${project.samples_total}</span>` : "";
  els.drawerBody.innerHTML = `
    <div class="badge-row">${badges.join("")}</div>
    <div class="drawer-tabs" role="tablist" aria-label="Project details">
      <button type="button" role="tab" data-drawer-tab="overview" aria-selected="${tab === "overview"}">Overview</button>
      <button type="button" role="tab" data-drawer-tab="play" aria-selected="${tab === "play"}">Play</button>
      <button type="button" role="tab" data-drawer-tab="samples" aria-selected="${tab === "samples"}">${isLogic ? "Audio files" : "Samples"}${sampleCount}</button>
      <button type="button" role="tab" data-drawer-tab="share" aria-selected="${tab === "share"}">Send &amp; share</button>
    </div>
    <div class="drawer-pane" ${pane("overview")}>
    <div class="section drawer-label">
      <h3>Label</h3>
      ${labelPicker}
    </div>
    <div class="detail-path"><button type="button" class="path-link" data-action="reveal-path" data-path-text title="${esc(tr("Show this project in Finder or Explorer"))}">${esc(project.path)}</button><button class="icon-btn" data-action="copy-path" title="${esc(tr("Copy the path"))}" aria-label="${esc(tr("Copy the path"))}">⧉</button></div>
    <div class="path-actions">
      <button type="button" class="btn btn-ghost btn-mini" data-action="launch-file" title="Open this project in ${isLogic ? "Logic Pro" : "FL Studio"}">Open in ${isLogic ? "Logic Pro" : "FL Studio"}</button>
      <button type="button" class="btn btn-ghost btn-mini" data-action="launch-folder" title="Show the project in the file manager">Show in folder</button>
    </div>
    <dl class="meta-grid">
      ${meta.map(([label, value]) => `<div class="meta-cell"><dt>${esc(label)}</dt><dd>${value && value.html ? value.html : esc(value)}</dd></div>`).join("")}
    </dl>
    ${comments}
    ${creditsHtml(project)}
    <div class="section drawer-notes">
      <h3>Your notes</h3>
      <textarea class="notes-input" data-project-note rows="4" placeholder="What do you want to remember about this project?">${esc((project.note && project.note.body) || "")}</textarea>
      <div class="path-actions">
        <button type="button" class="btn btn-ghost btn-mini" data-action="save-note">Save note</button>
        <span class="muted small" data-note-saved>${project.note && project.note.body ? "Saved" : ""}</span>
      </div>
      <h3>Tags</h3>
      <input class="notes-input" data-project-tags value="${esc((project.tags || []).join(", "))}" placeholder="techno, keeper, collab" aria-label="Tags for this project">
      <div class="path-actions">
        <button type="button" class="btn btn-ghost btn-mini" data-action="save-tags">Save tags</button>
      </div>
    </div>
    ${duplicates ? `<div class="section"><h3>Duplicates <span>${project.duplicates.length}</span></h3>${duplicates}</div>` : ""}
    </div>
    <div class="drawer-pane" ${pane("play")}>
    <div class="section player-block">
      <h3>Timeline <span id="ppMeta">loading…</span></h3>
      <div id="ppRoot" class="pp"><p class="drawer-empty">Loading the player…</p></div>
    </div>
    ${isLogic
      ? `<div class="section">
          <h3>Bounces &amp; recordings</h3>
          <div data-bundle-audio></div>
        </div>`
      : ""}
    ${audio}
    ${momentsHtml(project)}
    ${project.preview_url ? `<div class="section ab-block">
      <h3>A/B <span class="muted small">the same project, heard differently</span></h3>
      <div data-ab-body><p class="muted small">Looking for versions…</p></div>
    </div>
    <div class="section waveform-block">
      <h3>Waveform</h3>
      <canvas class="wave-canvas" data-waveform aria-label="Waveform of the render"></canvas>
    </div>` : ""}
    </div>
    <div class="drawer-pane" ${pane("share")}>
    ${deliverSectionHtml(project)}
    </div>
    <div class="drawer-pane" ${pane("samples")}>
    <div class="section">
      <h3>Plugins <span>${project.plugins.length}</span></h3>
      ${project.plugins.length ? `<div class="tag-list">${pluginTagsHtml(project)}</div>` : '<p class="drawer-empty">No plugins recognised.</p>'}
    </div>
    <div class="section">
      <h3>${isLogic ? "Audio files" : "Samples"} <span>${project.samples_total}${missing ? ` · ${missing} missing` : ""}</span></h3>
      <ul class="sample-list">${samples}</ul>
      <div class="sample-usage" data-sample-usage></div>
    </div>
    </div>
  `;
  if (isLogic) {
    const slot = els.drawerBody.querySelector("[data-bundle-audio]");
    if (slot) fillBundleAudio(slot, project);
  }
  renderEngineStatus();
  if (project.preview_url) {
    loadDrawerWaveform(project);
    loadDrawerAb(project.id);
  }
}

/* ------------------------------------------------- artiestprofielen */
/* Wat een artiest kreeg en koos (uit zijn feedback), zijn smaak, en beats die
   daarbij passen en die hij nog niet had: één klik naar een gericht beatpack. */
const artistView = { name: "", profile: null };
const VERDICT_LABELS = { want: "Want", maybe: "Maybe", pass: "Pass" };

async function openArtists(name = "") {
  const dialog = document.getElementById("artistDialog");
  if (!dialog) return;
  if (!dialog.open) dialog.showModal();
  let list = [];
  try {
    list = (await api("/api/artists")).artists || [];
  } catch (error) {
    toast(error.message, "error");
  }
  const box = document.getElementById("artistList");
  box.innerHTML = list.length
    ? list.map((artist) => `<li><button type="button" class="artist-item" data-artist="${esc(artist.name)}">
        <strong>${esc(artist.name)}</strong>
        <span>${artist.want} ${esc(tr("want"))} · ${artist.sent} ${esc(tr("sent"))}</span></button></li>`).join("")
    : `<li class="drawer-empty">${esc(tr("No artist has sent picks yet. Make a beatpack, the artist picks in “Listen & pick”, and you paste his message here."))}</li>`;
  const pick = name || (list[0] && list[0].name) || "";
  if (pick) showArtist(pick);
  else document.getElementById("artistProfile").innerHTML = "";
}

function tasteText(taste) {
  if (!taste || !taste.based_on) return tr("No picks yet to learn from.");
  const bits = [];
  if (taste.bpm_low && taste.bpm_high) bits.push(taste.bpm_low === taste.bpm_high ? `${taste.bpm_mid} BPM` : `${taste.bpm_low}–${taste.bpm_high} BPM`);
  if (taste.mode) bits.push(tr(taste.mode === "minor" ? "mostly minor" : "mostly major"));
  if (taste.keys.length) bits.push(taste.keys.map(shortKey).join(", "));
  if (taste.categories.length) bits.push(taste.categories.join(", "));
  return bits.join(" · ") || tr("No tempo or key known for what they picked yet.");
}

async function showArtist(name) {
  const box = document.getElementById("artistProfile");
  document.querySelectorAll("#artistList [data-artist]").forEach((button) =>
    button.classList.toggle("active", button.dataset.artist.toLowerCase() === name.toLowerCase()));
  let data;
  try {
    data = await api(`/api/artists/${encodeURIComponent(name)}`);
  } catch (error) {
    box.innerHTML = `<p class="form-error">${esc(error.message)}</p>`;
    return;
  }
  artistView.name = data.name;
  artistView.profile = data;
  const picks = data.picks.map((pick) => `<li class="artist-pick" data-artist-open="${pick.id}" tabindex="0">
      <span class="verdict ${esc(pick.verdict || "none")}">${esc(tr(VERDICT_LABELS[pick.verdict] || "No answer"))}</span>
      <span class="artist-pick-title">${esc(pick.title)}</span>
      <span class="muted small">${[pick.bpm ? `${fmtBpm(pick.bpm)} BPM` : "", shortKey(pick.key), pick.notes ? `${pick.notes} ${tr(pick.notes === 1 ? "note" : "notes")}` : ""].filter(Boolean).join(" · ")}</span>
    </li>`).join("");
  const suggestions = data.suggestions.length
    ? data.suggestions.map((item, index) => `<li><label class="check artist-suggestion">
        <input type="checkbox" data-artist-suggest="${item.id}"${index < 8 ? " checked" : ""}>
        <span><b>${esc(item.title)}</b> <span class="muted small">${esc(item.why || [item.bpm ? `${fmtBpm(item.bpm)} BPM` : "", shortKey(item.key)].filter(Boolean).join(" · "))}</span></span>
      </label></li>`).join("")
    : `<li class="drawer-empty">${esc(tr(data.taste.based_on ? "Nothing new fits yet: render more beats, or find their keys on Insights." : "Once they pick a beat, DAWScanner suggests more like it."))}</li>`;
  box.innerHTML = `<div class="artist-head">
      <h3>${esc(data.name)}</h3>
      <p class="muted">${data.sent} ${esc(tr("sent"))} · ${data.want} ${esc(tr("want"))} · ${data.maybe} ${esc(tr("maybe"))} · ${data.pass} ${esc(tr("pass"))}</p>
    </div>
    <div class="artist-taste"><span class="eyebrow">${esc(tr("Likes"))}</span><p>${esc(tasteText(data.taste))}</p></div>
    <div class="artist-fits-head">
      <h4>${esc(tr("Fits, not sent yet"))}</h4>
      ${data.suggestions.length ? `<button type="button" class="btn btn-primary btn-mini" data-artist-pack>${esc(tr("Beatpack for"))} ${esc(data.name)}</button>` : ""}
    </div>
    <ul class="artist-suggestions">${suggestions}</ul>
    <h4>${esc(tr("What they got"))}</h4>
    <ul class="artist-picks">${picks}</ul>`;
}

async function beatpackForArtist(button) {
  const ids = [...document.querySelectorAll("#artistProfile [data-artist-suggest]:checked")].map((box) => Number(box.dataset.artistSuggest));
  if (!ids.length) {
    toast("Tick at least one beat.", "error");
    return;
  }
  if (!state.exportDir) {
    toast("Choose an export folder first; the beatpack lands there.", "error");
    return;
  }
  button.disabled = true;
  try {
    const name = `For ${artistView.name} ${new Date().toISOString().slice(0, 10)}`;
    const result = await api("/api/export/beatpack", { method: "POST", body: { ids, name } });
    document.getElementById("artistDialog").close();
    toast(`${result.name}: ${result.files} beats for ${artistView.name}.`);
    openWeTransferDialog(result.path, result.name);
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

document.getElementById("artistClose")?.addEventListener("click", () => document.getElementById("artistDialog").close());
document.getElementById("artistDialog")?.addEventListener("click", (event) => {
  const artist = event.target.closest("[data-artist]");
  if (artist) {
    showArtist(artist.dataset.artist);
    return;
  }
  const open = event.target.closest("[data-artist-open]");
  if (open) {
    document.getElementById("artistDialog").close();
    openDrawer(Number(open.dataset.artistOpen));
    return;
  }
  const pack = event.target.closest("[data-artist-pack]");
  if (pack) beatpackForArtist(pack);
});

/* ------------------------------------------- feedback van een artiest */
/* Een artiest kiest beats op de luisterpagina in het beatpack en stuurt een
   code terug ("DAWSCANNER-FEEDBACK:…"). Plak die waar dan ook in DAWScanner (ook in
   het zoekveld): de oordelen worden tags, de notities momenten met zijn naam. */
const FEEDBACK_PREFIX = "DAWSCANNER-FEEDBACK:";

async function importFeedback(text) {
  try {
    const result = await api("/api/feedback/import", { method: "POST", body: { code: text } });
    const parts = [
      result.want.length ? `${result.want.length} ${tr("want")}` : "",
      result.maybe.length ? `${result.maybe.length} ${tr("maybe")}` : "",
      result.pass.length ? `${result.pass.length} ${tr("pass")}` : "",
      result.moments ? `${result.moments} ${tr(result.moments === 1 ? "note" : "notes")}` : "",
    ].filter(Boolean).join(" · ");
    toast(`${result.artist} → ${result.pack}: ${parts || tr("no picks")}`);
    // Meteen zijn profiel: wat hij koos en wat je hem nog kunt sturen.
    openArtists(result.artist);
    if (result.want.length) {
      // Meteen zien wat de artiest wil: zoek op zijn "want"-tag.
      els.search.value = `${result.artist} want`;
      els.search.dispatchEvent(new Event("input", { bubbles: true }));
    } else {
      loadProjects();
    }
    if (state.drawerId) openDrawer(state.drawerId);
  } catch (error) {
    toast(error.message, "error");
  }
}

document.addEventListener("paste", (event) => {
  const text = event.clipboardData ? event.clipboardData.getData("text") : "";
  if (!text || !text.includes(FEEDBACK_PREFIX)) return;
  event.preventDefault();
  importFeedback(text);
}, true);

async function importFeedbackFromClipboard() {
  try {
    const text = await navigator.clipboard.readText();
    if (text && text.includes(FEEDBACK_PREFIX)) {
      importFeedback(text);
      return;
    }
  } catch {
    /* geen toegang tot het klembord: dan plakken met ⌘V */
  }
  toast("Copy the artist's message, then paste it anywhere in DAWScanner (⌘V / Ctrl V).");
}

/* ------------------------------------------------ credits per nummer */
/* Wie schreef of produceerde mee en met welk deel. Eén keer invullen bij het
   project; een release neemt het over en het BumaStemra-werkblad ook. */
const CREDIT_ROLES = { composer: "Composer", lyricist: "Lyricist", producer: "Producer" };

function creditRowHtml(credit = {}) {
  return `<li class="credit-row" data-credit-row>
    <input type="text" data-credit-name value="${esc(credit.name || "")}" placeholder="${esc(tr("Name"))}" aria-label="${esc(tr("Name"))}" maxlength="120">
    <select data-credit-role aria-label="${esc(tr("Role"))}">${Object.entries(CREDIT_ROLES).map(([value, label]) =>
      `<option value="${value}"${(credit.role || "composer") === value ? " selected" : ""}>${esc(tr(label))}</option>`).join("")}</select>
    <span class="credit-share"><input type="number" data-credit-share min="0" max="100" step="0.5" value="${credit.share ?? ""}" aria-label="${esc(tr("Share in percent"))}">%</span>
    <button type="button" class="icon-btn" data-credit-remove aria-label="${esc(tr("Remove"))}" title="${esc(tr("Remove"))}">✕</button>
  </li>`;
}

function creditTotalText(data) {
  if (!data.credits.length) return tr("Nobody yet");
  return data.complete ? `${tr("100% — complete")}` : `${data.total}% — ${tr("should add up to 100%")}`;
}

function creditsHtml(project) {
  const data = project.credits || { credits: [], total: 0, complete: false };
  return `<div class="section credits-block">
    <h3>${esc(tr("Credits"))} <span class="credit-total${data.complete ? " ok" : ""}" data-credit-total>${esc(creditTotalText(data))}</span></h3>
    <ul class="credit-list" data-credit-list>${data.credits.map(creditRowHtml).join("")}</ul>
    <button type="button" class="btn btn-ghost btn-mini" data-credit-add>+ ${esc(tr("Add a person"))}</button>
    <p class="hint">${esc(tr("Who wrote or produced this song, and their share. A release takes it over, and so does the BumaStemra sheet."))}</p>
  </div>`;
}

let creditTimer = 0;
function scheduleCreditSave() {
  clearTimeout(creditTimer);
  creditTimer = setTimeout(saveCredits, 600);
}

async function saveCredits() {
  const id = state.drawerId;
  if (!id) return;
  const credits = [...els.drawerBody.querySelectorAll("[data-credit-row]")].map((row) => ({
    name: row.querySelector("[data-credit-name]").value.trim(),
    role: row.querySelector("[data-credit-role]").value,
    share: Number(row.querySelector("[data-credit-share]").value || 0),
  })).filter((credit) => credit.name);
  try {
    const data = await api(`/api/projects/${id}/credits`, { method: "POST", body: { credits } });
    if (state.drawerProject && state.drawerProject.id === id) state.drawerProject.credits = data;
    const total = els.drawerBody.querySelector("[data-credit-total]");
    if (total) {
      total.textContent = creditTotalText(data);
      total.classList.toggle("ok", data.complete);
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ------------------------------------------------ notities met tijd */
/* "0:45 hook te zacht": een notitie op een plek in het nummer. De plek komt
   uit wat er speelt (de render, anders de tijdlijn); een klik op de tijd
   springt er weer heen. Notities van een artiest (via de luisterpagina)
   staan er met zijn naam bij. */
function fmtMoment(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

function momentRowsHtml(moments) {
  if (!moments.length) return `<li class="drawer-empty">${esc(tr("No moments yet. Play the song and add a note where something should change."))}</li>`;
  return moments.map((moment) => `<li class="moment-row">
    <button type="button" class="moment-time" data-moment-seek="${moment.seconds}" title="${esc(tr("Jump here"))}">${fmtMoment(moment.seconds)}</button>
    <span class="moment-body">${esc(moment.body)}${moment.author ? ` <span class="badge plain">${esc(moment.author)}</span>` : ""}</span>
    <button type="button" class="icon-btn moment-remove" data-moment-remove="${moment.id}" aria-label="${esc(tr("Remove this moment"))}" title="${esc(tr("Remove"))}">✕</button>
  </li>`).join("");
}

function momentsHtml(project) {
  const moments = project.moments || [];
  return `<div class="section moments-block">
    <h3>${esc(tr("Moments"))} <span class="count" data-moment-count>${moments.length || ""}</span></h3>
    <ul class="moment-list" data-moment-list>${momentRowsHtml(moments)}</ul>
    <div class="moment-add">
      <input type="text" data-moment-input maxlength="500" autocomplete="off" placeholder="${esc(tr("Note at this spot — e.g. hook too quiet"))}" aria-label="${esc(tr("Note at this spot"))}">
      <button type="button" class="btn btn-ghost btn-mini" data-moment-add>${esc(tr("Add at"))} <span data-moment-now>0:00</span></button>
    </div>
  </div>`;
}

function drawerRenderAudio() {
  return els.drawerBody.querySelector(".audio-block audio");
}

function currentMomentTime() {
  const audio = drawerRenderAudio();
  if (audio && (!audio.paused || audio.currentTime > 0)) return audio.currentTime;
  if (songPlayer.projectId === state.drawerId) return songTime();
  return audio ? audio.currentTime : 0;
}

function seekMoment(seconds) {
  const audio = drawerRenderAudio();
  if (audio && audio.src) {
    audio.currentTime = seconds;
    audio.play().catch(() => {});
    return;
  }
  if (songPlayer.projectId === state.drawerId) {
    seekPlayer(seconds);
    if (!songPlayer.playing) togglePlayer();
  }
}

async function saveMoment(change) {
  const id = state.drawerId;
  if (!id) return;
  try {
    const data = await api(`/api/projects/${id}/moments`, { method: "POST", body: change });
    if (state.drawerProject && state.drawerProject.id === id) state.drawerProject.moments = data.moments;
    const list = els.drawerBody.querySelector("[data-moment-list]");
    if (list) list.innerHTML = momentRowsHtml(data.moments);
    const count = els.drawerBody.querySelector("[data-moment-count]");
    if (count) count.textContent = data.moments.length || "";
  } catch (error) {
    toast(error.message, "error");
  }
}

async function addMomentFromInput() {
  const input = els.drawerBody.querySelector("[data-moment-input]");
  if (!input || !input.value.trim()) {
    input?.focus();
    return;
  }
  const seconds = currentMomentTime();
  await saveMoment({ seconds, body: input.value });
  input.value = "";
}

// De tijd op de knop loopt mee met wat er speelt.
setInterval(() => {
  if (!state.drawerId || state.drawerTab !== "play") return;
  const now = els.drawerBody.querySelector("[data-moment-now]");
  if (now) now.textContent = fmtMoment(currentMomentTime());
}, 400);

/* Het projectpaneel in vier tabbladen; de keuze blijft staan voor het volgende project. */
const DRAWER_TABS = ["overview", "play", "samples", "share"];

function showDrawerTab(name) {
  if (!DRAWER_TABS.includes(name)) return;
  state.drawerTab = name;
  for (const button of els.drawerBody.querySelectorAll("[data-drawer-tab]")) {
    button.setAttribute("aria-selected", String(button.dataset.drawerTab === name));
  }
  for (const pane of els.drawerBody.querySelectorAll("[data-drawer-pane]")) {
    pane.hidden = pane.dataset.drawerPane !== name;
  }
}

/* --------------------------------------------------------- beoordelen */

const REVIEW_MAX = 600;
const REVIEW_PAGE_SIZE = 200;

const review = {
  open: false,
  changed: false,
  scope: "all",
  busy: false,
  query: "",
  kind: "",
  dateDays: 0,
  bpmMin: 50,
  bpmMax: 200,
  quick: false,
  queue: [],
  index: 0,
  total: 0,
  done: 0,
  startTotal: 0,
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
    params = new URLSearchParams(queryParams(review.scope));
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

function reviewBpm(item) {
  const value = item.tempo || item.audio_bpm;
  return value === null || value === undefined || value === "" ? null : Number(value);
}

function reviewKindName(item) {
  return item.kind === "logic" ? "Logic" : "FLP";
}

function reviewAgo(epoch) {
  if (!epoch) return "unknown";
  const seconds = Math.max(0, (Date.now() - Number(epoch) * 1000) / 1000);
  if (seconds < 90) return "just now";
  if (seconds < 3600) {
    const minutes = Math.round(seconds / 60);
    return `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
  }
  if (seconds < 86400) {
    const hours = Math.round(seconds / 3600);
    return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  }
  if (seconds < 7 * 86400) {
    const days = Math.round(seconds / 86400);
    return `${days} day${days === 1 ? "" : "s"} ago`;
  }
  return fmtDate(epoch);
}

/* Alleen wat door de filterkolom komt, in de volgorde van de ronde. */
function reviewVisibleEntries() {
  const query = review.query.trim().toLowerCase();
  const now = Date.now() / 1000;
  return review.queue.map((item, index) => ({ item, index })).filter(({ item }) => {
    if (query) {
      const haystack = `${reviewTitle(item)} ${item.name} ${item.dir || ""} ${item.category || ""} ${item.author || ""}`.toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    if (review.kind && item.kind !== review.kind) return false;
    if (review.dateDays) {
      const age = now - Number(item.mtime || 0);
      if (age > review.dateDays * 86400) return false;
    }
    const bpm = reviewBpm(item);
    if (bpm === null) {
      if (review.bpmMin > 50 || review.bpmMax < 200) return false;
    } else if (bpm < review.bpmMin || bpm > review.bpmMax) {
      return false;
    }
    return true;
  });
}

function ensureReviewSelection(entries = reviewVisibleEntries()) {
  if (!entries.length) return null;
  if (!entries.some((entry) => entry.index === review.index)) review.index = entries[0].index;
  return entries.find((entry) => entry.index === review.index) || entries[0];
}

function reviewProgressTotal() {
  return Math.max(review.startTotal, review.total, review.done, review.album ? review.queue.length : 0);
}

function reviewDonePercent() {
  const total = reviewProgressTotal();
  return total ? Math.round((review.done / total) * 100) : 0;
}

function reviewCardHtml(item, index, selected) {
  const title = reviewTitle(item);
  const kind = reviewKindName(item);
  const bpm = reviewBpm(item);
  const key = projectKey(item);
  const ago = reviewAgo(item.mtime);
  const note = (item.note && item.note.body) || "";
  const preview = Boolean(item.preview_url);
  const flags = [];
  if (item.samples_missing > 0) flags.push(`${item.samples_missing} missing ${item.kind === "logic" ? "file" : "sample"}${item.samples_missing === 1 ? "" : "s"}`);
  if (item.hash) flags.push("duplicate");
  if (item.error) flags.push("read error");
  if (item.label) flags.push(item.label.name);

  const gradeOptions = state.labels.slice(0, 4).map((label) => {
    const shown = /^not good$/i.test(String(label.name).trim()) ? "Needs work" : label.name;
    const active = item.label && item.label.id === label.id;
    return `<button type="button" class="rh-grade-choice${active ? " is-active" : ""}" data-review-label="${label.id}" style="--label-color:${label.color}" title="${esc(shown)}">${esc(shown)}</button>`;
  }).join("");

  const categoryPicker = `
    <div class="rh-category-picker" data-review-picker hidden>
      <div class="label-pick">
        ${state.labels.map((label) => `<button type="button" class="label-chip${item.label && item.label.id === label.id ? " active" : ""}" data-review-category="${label.id}" style="--label-color:${label.color}"><span class="label-dot"></span><span class="label-name-text">${esc(label.name)}</span></button>`).join("")}
        <button type="button" class="label-chip none${item.label ? "" : " active"}" data-review-category=""><span class="label-dot"></span><span class="label-name-text">${esc(tr("None"))}</span></button>
      </div>
    </div>`;

  const transport = selected ? `
    <div class="rh-transport">
      ${preview ? `<audio id="reviewAudio" class="rh-audio" preload="none" src="${esc(item.preview_url)}"></audio>` : ""}
      <button type="button" class="rh-play" data-review="play" aria-label="${preview ? "Play preview" : "Play the project"}">
        <span class="rh-icon-play" aria-hidden="true">▶</span><span class="rh-icon-pause" aria-hidden="true">Ⅱ</span>
      </button>
      <div class="rh-track" data-review-seek role="slider" aria-label="Playback position" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
        <i id="reviewAudioFill"></i><b id="reviewAudioKnob"></b>
      </div>
      <span class="rh-time" id="reviewAudioTime">0:00</span>
      <button type="button" class="rh-icon-btn" data-review="mute" aria-label="Mute or unmute">
        <svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h2l3-2.5v9L5 10H3z"/><path d="M10.5 5.4a3.5 3.5 0 0 1 0 5.2"/></svg>
      </button>
      <button type="button" class="rh-icon-btn" data-review="skip" aria-label="Next project">▸▸</button>
    </div>` : "";

  return `<article class="rh-card${selected ? " is-selected" : ""}" data-review-card="${index}" data-review-id="${item.id}" tabindex="0" aria-label="${esc(title)}">
    <header class="rh-card-head">
      <div class="rh-card-title"><span class="rh-card-kind">${kind}</span><span class="rh-card-sep">-</span><h3>${esc(title)}</h3></div>
    </header>
    <div class="rh-card-body">
      <div class="rh-wave-col">
        <div class="rh-wave-shell"><canvas class="rh-waveform" data-review-wave="${item.id}" aria-hidden="true"></canvas></div>
        ${transport}
      </div>
      <div class="rh-meta">
        <span><b>BPM:</b> ${bpm === null ? "—" : fmtBpm(bpm)}</span>
        <span><b>Key:</b> ${key ? esc(key) : "—"}</span>
        <span><b>Last Mod:</b> ${esc(ago)}</span>
      </div>
    </div>
    <textarea class="rh-note" data-review-note="${item.id}" rows="2" placeholder="Notes:">${esc(note)}</textarea>
    <div class="rh-review-grade">
      <span class="rh-review-grade-title">REVIEW GRADE:</span>
      <div class="rh-grade-options">
        ${gradeOptions}
        <button type="button" class="rh-categorize" data-review="labels" aria-expanded="false" title="Choose another category">Categorize</button>
      </div>
      ${categoryPicker}
    </div>
    ${flags.length ? `<div class="rh-card-flags">${flags.map((flag) => `<span class="rh-flag">${esc(flag)}</span>`).join("")}</div>` : ""}
  </article>`;
}

function reviewWaveBars(item) {
  let seed = (Number(item.id) || 1) * 19391 + String(item.name || "").length * 733;
  const random = () => {
    seed = (seed * 9301 + 49297) % 233280;
    return seed / 233280;
  };
  const count = 84;
  const bars = [];
  for (let index = 0; index < count; index += 1) {
    const x = index / (count - 1);
    const envelope = Math.pow(Math.sin(Math.PI * x), 0.48);
    const body = 0.18 + Math.pow(random(), 1.9) * 0.82;
    const pulse = 0.68 + 0.32 * Math.sin(x * 27 + seed * 0.0001);
    bars.push(Math.min(1, body * envelope * pulse));
  }
  return bars;
}

function drawReviewWave(canvas, item) {
  if (!canvas) return;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const width = Math.max(120, canvas.clientWidth || 240);
  const height = Math.max(58, canvas.clientHeight || 82);
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const context = canvas.getContext("2d");
  if (!context) return;
  context.scale(ratio, ratio);
  context.clearRect(0, 0, width, height);
  const bars = reviewWaveBars(item);
  const middle = height / 2;
  const step = width / bars.length;
  const gradient = context.createLinearGradient(0, 0, width, 0);
  gradient.addColorStop(0, "rgba(18, 127, 255, 0.34)");
  gradient.addColorStop(0.25, "rgba(47, 203, 255, 0.92)");
  gradient.addColorStop(0.66, "rgba(102, 241, 255, 0.98)");
  gradient.addColorStop(1, "rgba(26, 120, 255, 0.28)");
  context.fillStyle = gradient;
  context.shadowColor = "rgba(62, 221, 255, 0.52)";
  context.shadowBlur = 9;
  bars.forEach((peak, index) => {
    const barHeight = Math.max(2, peak * (height - 10));
    const barWidth = Math.max(1, step * 0.48);
    context.fillRect(index * step + (step - barWidth) / 2, middle - barHeight / 2, barWidth, barHeight);
  });
  context.shadowBlur = 0;
}

function syncReviewAudioUi(audio = $("reviewAudio")) {
  const card = els.reviewBody.querySelector(".rh-card.is-selected");
  if (!card) return;
  const button = card.querySelector('[data-review="play"]');
  const fill = $("reviewAudioFill");
  const knob = $("reviewAudioKnob");
  const time = $("reviewAudioTime");
  const track = card.querySelector("[data-review-seek]");
  const mute = card.querySelector('[data-review="mute"]');
  const duration = audio && Number.isFinite(audio.duration) ? audio.duration : 0;
  const current = audio ? audio.currentTime || 0 : 0;
  const ratio = duration ? Math.min(1, current / duration) : 0;
  if (fill) fill.style.width = `${ratio * 100}%`;
  if (knob) knob.style.left = `${ratio * 100}%`;
  if (time) time.textContent = fmtDuration(current);
  if (button) button.classList.toggle("is-playing", Boolean(audio && !audio.paused));
  if (mute) mute.classList.toggle("is-muted", Boolean(audio && audio.muted));
  if (track) track.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));
}

function wireReviewAudio() {
  const audio = $("reviewAudio");
  if (!audio) return;
  audio.volume = 0.8;
  audio.addEventListener("play", () => syncReviewAudioUi(audio));
  audio.addEventListener("pause", () => syncReviewAudioUi(audio));
  audio.addEventListener("ended", () => syncReviewAudioUi(audio));
  audio.addEventListener("timeupdate", () => syncReviewAudioUi(audio));
  audio.addEventListener("loadedmetadata", () => syncReviewAudioUi(audio));
  audio.addEventListener("volumechange", () => syncReviewAudioUi(audio));
  const card = els.reviewBody.querySelector(".rh-card.is-selected");
  const track = card && card.querySelector("[data-review-seek]");
  if (track) {
    track.addEventListener("click", (event) => {
      if (!Number.isFinite(audio.duration) || !audio.duration) return;
      const box = track.getBoundingClientRect();
      audio.currentTime = Math.max(0, Math.min(1, (event.clientX - box.left) / box.width)) * audio.duration;
      syncReviewAudioUi(audio);
    });
  }
  syncReviewAudioUi(audio);
}

async function hydrateReviewNotes(entries) {
  for (const { item } of entries.slice(0, 12)) {
    if (item.note !== undefined) continue;
    item.note = null;
    try {
      const detail = await api(`/api/projects/${item.id}`);
      item.note = detail.note || null;
      const field = els.reviewBody.querySelector(`[data-review-note="${item.id}"]`);
      if (field && document.activeElement !== field) field.value = (detail.note && detail.note.body) || "";
    } catch {
      item.note = null;
    }
  }
}

function hydrateReviewWaveform(entries) {
  const selected = currentReviewItem();
  const entry = entries.find(({ item }) => selected && item.id === selected.id);
  if (!entry || !entry.item.preview_url) return;
  const canvas = els.reviewBody.querySelector(`[data-review-wave="${entry.item.id}"]`);
  if (!canvas) return;
  api(`/api/projects/${entry.item.id}/peaks`).then((data) => {
    if (data && data.peaks && data.peaks.length) drawReviewWave(canvas, entry.item);
  }).catch(() => {});
}

function renderReviewList() {
  const visible = reviewVisibleEntries();
  ensureReviewSelection(visible);
  if (!els.reviewListCount) return;
  els.reviewListCount.textContent = review.queue.length
    ? `${visible.length} of ${review.queue.length} project${review.queue.length === 1 ? "" : "s"} in this pass${review.quick ? " · quick mode" : ""}`
    : "No projects in this pass";
}

function selectReview(index) {
  if (!review.queue[index]) return;
  if (review.index === index) return;
  review.index = index;
  renderReview();
}


function clearReviewFilters() {
  review.query = "";
  review.kind = "";
  review.dateDays = 0;
  review.bpmMin = 50;
  review.bpmMax = 200;
  if (els.reviewSearch) els.reviewSearch.value = "";
  if (els.reviewKind) els.reviewKind.value = "";
  if (els.reviewDate) els.reviewDate.value = "0";
  if (els.reviewBpmMin) els.reviewBpmMin.value = "50";
  if (els.reviewBpmMax) els.reviewBpmMax.value = "200";
  renderReview();
}

async function saveReviewNote(field) {
  const id = Number(field.dataset.reviewNote);
  const item = review.queue.find((entry) => entry.id === id);
  if (!item) return;
  const body = field.value;
  try {
    const result = await api(`/api/projects/${id}/note`, { method: "POST", body: { body } });
    item.note = result && result.body ? result : null;
  } catch (error) {
    toast(error.message, "error");
  }
}

async function startReview() {
  if (review.open) return;
  closeInlineFlp();
  if (state.drawerId) closeDrawer();
  // De lijst waar de review uit komt blijft de scope; de pagina zelf is
  // "review", zodat de rest van de app weet waar je bent.
  if (state.view !== "review") {
    review.scope = ["favorites", "missing"].includes(state.view) ? state.view : "all";
  }
  review.open = true;
  review.changed = false;
  review.busy = false;
  review.query = "";
  review.kind = "";
  review.dateDays = 0;
  review.bpmMin = 50;
  review.bpmMax = 200;
  review.quick = false;
  review.queue = [];
  review.index = 0;
  review.total = 0;
  review.done = 0;
  review.startTotal = 0;
  if (els.reviewSearch) els.reviewSearch.value = "";
  if (els.reviewKind) els.reviewKind.value = "";
  if (els.reviewDate) els.reviewDate.value = "0";
  if (els.reviewBpmMin) els.reviewBpmMin.value = "50";
  if (els.reviewBpmMax) els.reviewBpmMax.value = "200";
  if (els.reviewQuick) els.reviewQuick.checked = false;
  // De review-hub staat in .content. Een lopende wis-animatie zet daar een
  // transform op, en dan rekent position:fixed zich tegen die laag af in
  // plaats van tegen het scherm: de hub komt dan scheef te staan.
  stopViewSwipe();
  state.view = "review";
  updateCounts();
  applyViewVisibility();
  els.reviewMode.classList.add("loading");
  if (els.reviewCount) els.reviewCount.textContent = "0";
  if (els.reviewPos) els.reviewPos.textContent = "0";
  if (els.reviewTotal) els.reviewTotal.textContent = "0";
  if (els.reviewPercent) els.reviewPercent.textContent = "0%";
  if (els.reviewSelected) els.reviewSelected.textContent = "—";
  if (els.reviewSkip) els.reviewSkip.disabled = true;
  els.reviewBody.innerHTML = '<div class="rh-empty"><strong>Loading projects…</strong><p>Reading the next pass from the index.</p></div>';
  if (els.reviewScope) els.reviewScope.textContent = review.album ? `album “${review.album.name}”` : "";
  els.reviewMode.focus();
  try {
    const { queue, total } = await fetchReviewQueue();
    review.queue = queue;
    review.total = total;
    review.startTotal = total;
    review.done = 0;
    review.index = 0;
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
  const entries = reviewVisibleEntries();
  let selectedEntry = ensureReviewSelection(entries);
  if (selectedEntry && !entries.slice(0, 60).some((entry) => entry.index === selectedEntry.index)) {
    selectedEntry = entries[0];
    review.index = selectedEntry ? selectedEntry.index : 0;
  }
  const shown = entries.slice(0, 60);
  els.reviewBody.classList.toggle("quick", review.quick);
  renderReviewList();
  const scope = reviewScopeText();
  if (els.reviewScope) {
    const showScope = Boolean(review.album || review.query || review.kind || review.dateDays || review.bpmMin > 50 || review.bpmMax < 200);
    els.reviewScope.textContent = showScope ? scope : "";
  }
  const total = reviewProgressTotal();
  const percent = reviewDonePercent();
  if (els.reviewCount) els.reviewCount.textContent = String(review.queue.length);
  if (els.reviewPos) els.reviewPos.textContent = String(review.done);
  if (els.reviewTotal) els.reviewTotal.textContent = String(total);
  if (els.reviewPercent) els.reviewPercent.textContent = `${percent}%`;
  if (els.reviewSkip) els.reviewSkip.disabled = false;

  if (!shown.length) {
    const filtered = Boolean(review.query || review.kind || review.dateDays || review.bpmMin > 50 || review.bpmMax < 200);
    const done = review.done > 0 || (review.startTotal > 0 && !review.queue.length);
    const message = done
      ? review.album ? "You have been through every track of this album." : "You have been through every project in this selection."
      : filtered
        ? "No projects match these filters."
        : review.album ? "This album has no tracks to review." : "This selection holds no projects to review.";
    if (els.reviewSelected) els.reviewSelected.textContent = "—";
    els.reviewBody.innerHTML = `<div class="rh-empty">
      <strong>${done ? "Round done" : "Nothing to review"}</strong>
      <p>${esc(message)}</p>
      <div class="rh-actions">
        ${filtered ? '<button type="button" class="btn btn-primary" data-review="clear-filters">Clear filters</button>' : ""}
        <button type="button" class="btn btn-ghost" data-review="restart">Reload</button>
        <button type="button" class="btn ${filtered ? "btn-ghost" : "btn-primary"}" data-review="close">Close</button>
      </div>
    </div>`;
    return;
  }

  const item = currentReviewItem();
  if (els.reviewSelected) els.reviewSelected.textContent = item ? `${reviewKindName(item)} - ${reviewTitle(item)}` : "—";
  els.reviewBody.innerHTML = shown.map((entry) => reviewCardHtml(entry.item, entry.index, entry.index === review.index)).join("");
  for (const entry of shown) {
    const canvas = els.reviewBody.querySelector(`[data-review-wave="${entry.item.id}"]`);
    drawReviewWave(canvas, entry.item);
  }
  wireReviewAudio();
  hydrateReviewNotes(shown);
  hydrateReviewWaveform(shown);
}

function advanceReview() {
  skipReview();
}

/* De categoriekeuze van een kaart: dezelfde labels als in het
   projectpaneel, met "None" om de categorie weer weg te halen. Een gekozen
   categorie is een beoordeling, dus de kaart verlaat de ronde; "None" laat
   hem staan, want dan is het project nog niet beoordeeld. */
async function labelReview(labelId, itemId = null) {
  const item = itemId === null ? currentReviewItem() : review.queue.find((entry) => entry.id === itemId);
  const label = labelId === null ? null : labelById(labelId);
  if (!item || (labelId !== null && !label) || review.busy) return;
  const itemIndex = review.queue.indexOf(item);
  review.busy = true;
  try {
    const result = await api(`/api/projects/${item.id}/label`, {
      method: "POST",
      body: { label_id: labelId },
    });
    review.changed = true;
    if (label) {
      const gradeName = /^not good$/i.test(String(label.name).trim()) ? "Needs work" : label.name;
      toast(`Registered as ${gradeName}.`);
      review.done += 1;
      if (review.album) {
        // In een album blijft de tracklist staan: de track krijgt zijn locatie
        // en de kaart schuift op naar de volgende.
        item.label = { id: label.id, name: label.name, color: label.color };
        review.index = Math.min(review.queue.length - 1, itemIndex + 1);
      } else {
        // Het project is beoordeeld en hoort niet meer in de ronde; de kaart
        // schuift op naar het volgende project op dezelfde plek.
        review.queue.splice(itemIndex, 1);
        if (review.index > itemIndex) review.index -= 1;
      }
      if (review.index >= review.queue.length) review.index = Math.max(0, review.queue.length - 1);
    } else {
      item.label = result.label || null;
      item.label_id = null;
      toast("Category cleared.");
    }
    renderReview();
    loadLabels();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    review.busy = false;
  }
}

function toggleReviewCategory(button) {
  const card = button ? button.closest("[data-review-id]") : null;
  const picker = card ? card.querySelector("[data-review-picker]") : null;
  if (!card || !picker) return;
  const open = picker.hidden;
  els.reviewBody.querySelectorAll("[data-review-picker]").forEach((other) => { other.hidden = true; });
  els.reviewBody.querySelectorAll("[data-review='labels']").forEach((other) => { other.setAttribute("aria-expanded", "false"); });
  picker.hidden = !open;
  button.setAttribute("aria-expanded", String(open));
}

function skipReview() {
  const entries = reviewVisibleEntries();
  if (!entries.length) return;
  const at = entries.findIndex((entry) => entry.index === review.index);
  const next = entries[(at + 1 + entries.length) % entries.length];
  review.index = next.index;
  renderReview();
}

function toggleReviewAudio() {
  const item = currentReviewItem();
  const audio = $("reviewAudio");
  if (!audio) {
    if (item) playPreview(item);
    return;
  }
  if (audio.paused) {
    audio.play().then(() => syncReviewAudioUi(audio)).catch(() => toast("The audio could not be played.", "error"));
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
  review.done = 0;
  try {
    const { queue, total } = await fetchReviewQueue();
    review.queue = queue;
    review.total = total;
    review.startTotal = total;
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
  // Een album-review hoort bij de albums-pagina; de rest bij de lijst waar de
  // review begon. Zo land je nooit meer op een pagina die je niet koos.
  const back = review.album ? "albums" : (review.scope || "all");
  review.album = null;
  els.reviewMode.hidden = true;
  if (review.changed) {
    review.changed = false;
    Promise.all([loadLabels(), loadFacets()]).catch(() => {});
  }
  if (state.view === "review") selectAppView(back);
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
  /* Met effecten: de render door de mixer, effecten en plugins (zoals in een
     sessie). url = klaar om te spelen; on = de gebruiker wil hem horen. */
  fx: { url: null, pendingUrl: null, on: true, state: "none", progress: 0, source: null, duration: 0, timer: null, asked: false },
  volumes: new Map(),
  mixNodes: new Map(),
  els: {},
  /* Voorluisteren in de renderstudio: alleen de kanalen van één mixerspoor,
     zonder effecten-render (en zonder er een te starten). */
  preview: false,
  soloInsert: null,
};

const PLAYER_SETTINGS_KEY = "dawscanner.playerSettings";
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

function fxActive() {
  if (songPlayer.preview) return false;
  return Boolean(songPlayer.fx.url && songPlayer.fx.on && songPlayer.mode !== "pattern");
}

function playerEvents() {
  const data = songPlayer.data;
  if (!data) return [];
  if (fxActive()) {
    /* De hele mix met effecten als één clip: zoeken, A–B, snelheid en EQ
       werken er net zo op als op de losse samples. */
    const length = songPlayer.fx.duration || data.duration || 0;
    return [{
      t: 0, dur: length / playerSpeed(), url: songPlayer.fx.url, channel: "fx",
      rate: playerSpeed(), gain: 1, pan: 0, offset: 0,
    }];
  }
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
    const length = fxActive() ? (songPlayer.fx.duration || songPlayer.data.duration || 0) : (songPlayer.data.duration || 0);
    songPlayer.duration = length / playerSpeed();
  }
  songPlayer.offset = 0;
  songPlayer.index = 0;
}

function playerLanes(data) {
  /* Zoals de playlist in FL: één baan per spoor, spoor 1 bovenaan. Eerst
     stonden de banen op volgorde van hun eerste clip, waardoor een lead en
     een backing van plek leken te wisselen. */
  const lanes = new Map();
  const add = (track, clip) => {
    const key = Number(track) || 0;
    if (!lanes.has(key)) lanes.set(key, []);
    lanes.get(key).push(clip);
  };
  for (const clip of data.clips) add(clip.track, clip);
  for (const clip of data.audio_clips) add(clip.track, clip);
  const ordered = [...lanes.entries()].sort((a, b) => a[0] - b[0]);
  if (!ordered.length) return { html: "", hidden: 0 };
  const names = data.track_names || {};
  const duration = Math.max(0.1, songPlayer.duration);
  const shown = ordered.slice(0, 12);
  const html = shown.map(([track, clips]) => {
    const label = names[String(track)] || `${tr("Track")} ${track + 1}`;
    return `
    <div class="pp-lane" data-pp-lane="${track}" title="${esc(label)}">
      <span class="pp-lane-label">${esc(label)}</span>
      ${clips.map((clip) => {
        const left = Math.max(0, Math.min(100, (tickSeconds(clip.pos) / duration) * 100));
        const width = Math.max(0.7, Math.min(100 - left, (tickSeconds(clip.len) / duration) * 100));
        const channel = clip.channel !== undefined ? ` data-pp-channel="${esc(clip.channel)}"` : "";
        return `<button type="button" class="pp-clip"${channel} data-seek="${tickSeconds(clip.pos).toFixed(2)}" style="left:${left}%;width:${width}%" title="${esc(label)} · ${esc(clip.name)} · ${fmtTime(tickSeconds(clip.pos))}">${esc(clip.name)}</button>`;
      }).join("")}
    </div>`;
  }).join("");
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
    rows.push(row(entry.name ? `${entry.index} · ${entry.name}` : `Insert ${entry.index}`, entry));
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
        <span class="pp-mixer-tag ${mixer.routed || insertMixRow() ? "on" : "off"}">${mixer.routed ? "faders applied" : insertMixRow() ? "insert applied" : mixer.logic ? "applied when you render" : "not applied"}</span>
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
      <button type="button" class="pp-fx" data-pp="fx" aria-pressed="false"></button>
    </div>
    <p class="pp-note pp-fx-note" data-pp="fxNote" hidden></p>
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
    fx: root.querySelector("[data-pp='fx']"),
    fxNote: root.querySelector("[data-pp='fxNote']"),
  };
  updateFxUi();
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
    else if (action === "fx") toggleFx();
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
    songPlayer.els.toggle.setAttribute("aria-label", songPlayer.playing ? "Pause" : "Play");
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
    ? `A–B repeats: ${fmtTime(loop.a)} – ${fmtTime(loop.b)}.`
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
      els.loopTime.textContent = `${fmtTime(loop.a)} – ${fmtTime(loop.b)}${loop.on ? " · repeating" : ""}`;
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

/* Wat de render met de plugins van het project deed, zoals de engine het meldde. */
const PLUGIN_STATUS = {
  preset: ["ok", "own settings", "Loaded with the settings saved in the project"],
  default: ["warn", "default sound", "Loaded, but the settings from the project could not be applied"],
  missing: ["bad", "not installed", "This plugin is not on this computer"],
  error: ["bad", "failed", "This plugin could not be loaded"],
  unsupported: ["off", "only in its DAW", "Exists only inside the program that made the project"],
  native: ["ok", "FL settings", "FL Studio's own effect, rebuilt with the settings saved in the project"],
  approx: ["warn", "approximated", "FL Studio's own effect, approximated without its exact settings"],
};

function renderMadeText(info, isLogic) {
  if (info && info.source === "fl") return `Rendered by ${info.app || "FL Studio"}, with every effect and plugin`;
  if (info && info.raw) return "Raw: without effects; every insert straight to the master";
  if (!info) return "Rendered with the project's mixer, effects and plugins";
  if (info.with_plugins === false) {
    return isLogic && info.mixer === false ? "Rendered from the bare audio regions" : "Rendered without plugins";
  }
  return isLogic ? "Rendered with the project's plugins, faders and pan" : "Rendered with the project's mixer, effects and plugins";
}

function renderPluginsHtml(info) {
  const rows = (info && info.plugins) || [];
  if (!rows.length) return "";
  const counts = {};
  rows.forEach((row) => { counts[row.status] = (counts[row.status] || 0) + 1; });
  const summary = Object.entries(counts).map(([status, n]) => `${n} ${(PLUGIN_STATUS[status] || [0, status])[1]}`).join(" · ");
  return `<details class="render-plugins">
    <summary>Plugins in this render <span class="muted small">${esc(summary)}</span></summary>
    <ul>${rows.map((row) => {
      const [tone, label, hint] = PLUGIN_STATUS[row.status] || ["off", row.status, ""];
      return `<li><span class="rp-name">${esc(row.name)}${row.count > 1 ? ` <span class="muted small">×${row.count}</span>` : ""}${row.format ? ` <span class="muted small">${esc(row.format.toUpperCase())}</span>` : ""}</span>
        <span class="rp-where muted small">${esc(row.where || "")}</span>
        <span class="rp-status ${tone}" title="${esc(row.detail || hint)}">${esc(label)}</span></li>`;
    }).join("")}</ul>
  </details>`;
}

function pluginTagsHtml(project) {
  const status = new Map((project.plugin_status || []).map((row) => [row.name, row]));
  return project.plugins.map((name) => {
    const row = status.get(name);
    if (!row) return `<span class="tag">${esc(name)}</span>`;
    if (row.native) return `<span class="tag plugin-native" title="FL Studio's own plugin: the render approximates it">${esc(name)}</span>`;
    return row.installed
      ? `<span class="tag plugin-ok" title="Installed on this computer (${esc(row.formats.join(", ").toUpperCase())})">✓ ${esc(name)}</span>`
      : `<span class="tag plugin-missing" title="Not installed on this computer: the render plays without it">✗ ${esc(name)}</span>`;
  }).join("");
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
      /* Een begrenzer vlak voor de uitgang: tientallen samples tegelijk tellen
         makkelijk op tot boven 0 dB, en dan kraakt het. Hij grijpt pas vlak
         onder de top in, dus normaal hoor je hem niet. */
      let out = chain.master;
      try {
        const limiter = songPlayer.ctx.createDynamicsCompressor();
        limiter.threshold.value = -2;
        limiter.knee.value = 1;
        limiter.ratio.value = 20;
        limiter.attack.value = 0.002;
        limiter.release.value = 0.12;
        chain.master.connect(limiter);
        out = limiter;
        songPlayer.limiter = limiter;
      } catch {
        songPlayer.limiter = null;
      }
      out.connect(songPlayer.ctx.destination);
      try {
        const analyser = songPlayer.ctx.createAnalyser();
        analyser.fftSize = 512;
        analyser.smoothingTimeConstant = 0.5;
        const sink = songPlayer.ctx.createGain();
        sink.gain.value = 0;
        out.connect(analyser);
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
    /* Een audioclip (of de render met effecten) die al loopt, is ook nodig. */
    const running = event.t < offset - 0.01 && Object.hasOwn(event, "offset") && event.t + (event.dur || 0) > offset;
    if (event.t < offset - 0.01 && !running) continue;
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
    const missing = data.stats.missing || 0;
    if (missing) {
      return `${missing} sample${missing === 1 ? " was" : "s were"} not found on this computer, so nothing can play yet. `
        + "Add the folder with your samples under Settings › Sample libraries, or use Fix samples.";
    }
    return "No channel has a sample the player can load. The player cannot make synths and VSTs sound.";
  }
  return "No playable notes or clips in this project.";
}

/* Samples worden pas gehaald als ze bijna aan de beurt zijn. Alles in één
   keer inladen verzadigt een netwerkshare: dan moet een volgend project, of
   de lijst, wachten op tientallen samplelezingen. */
const SAMPLE_WORKERS = 4;
const PREFETCH_SECONDS = 8;

/* FL's samplebewerkingen per kanaal: Normalize (piek naar 0 dB, zoals FL
   doet vóór het mixen) en omgekeerde polariteit. Werkt op de gedecodeerde buffer. */
function applySampleFx(buffer, fx) {
  if (!buffer || !fx || (!fx.normalize && !fx.invert)) return;
  let peak = 0;
  for (let c = 0; c < buffer.numberOfChannels; c += 1) {
    const data = buffer.getChannelData(c);
    for (let i = 0; i < data.length; i += 1) {
      const v = data[i] < 0 ? -data[i] : data[i];
      if (v > peak) peak = v;
    }
  }
  let factor = fx.normalize && peak > 1e-6 ? 1 / peak : 1;
  if (fx.invert) factor = -factor;
  if (factor === 1) return;
  for (let c = 0; c < buffer.numberOfChannels; c += 1) {
    const data = buffer.getChannelData(c);
    for (let i = 0; i < data.length; i += 1) data[i] *= factor;
  }
}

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
        applySampleFx(buffer, p.sampleFx && p.sampleFx.get(url));
        p.buffers.set(url, buffer);
        p.pending.delete(url);
        if (url === p.fx.pendingUrl) {
          p.fx.pendingUrl = null;
          fxUse(url, buffer.duration);
        } else if (url === p.fx.url && Math.abs(buffer.duration - p.fx.duration) > 0.05) fxSetLength(buffer.duration);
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
  /* Wat nodig is om te beginnen eerst, ook als de eerste klank pas na een
     lange stilte komt (anders bleef de speler op "Loading samples" staan). */
  for (const url of neededSampleUrls(offset)) requestSample(url);
  const until = offset + PREFETCH_SECONDS;
  for (const event of songPlayer.events) {
    const running = event.t < offset - 0.01 && Object.hasOwn(event, "offset") && event.t + (event.dur || 0) > offset;
    if (event.t < offset - 0.01 && !running) continue;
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
/* 1 voor een kanaal dat klinkt, 0 voor een kanaal dat bij voorluisteren niet
   op het gekozen mixerspoor zit. */
function soloFactor(channelId) {
  if (songPlayer.soloInsert === null || songPlayer.soloInsert === undefined) return 1;
  const channel = ((songPlayer.data && songPlayer.data.channels) || []).find((entry) => String(entry.iid) === String(channelId));
  return channel && Number(channel.insert) === Number(songPlayer.soloInsert) ? 1 : 0;
}

function setSoloInsert(insert) {
  songPlayer.soloInsert = insert === null || insert === undefined ? null : Number(insert);
  for (const key of songPlayer.mixNodes.keys()) applyChannelVolume(key);
}

function channelGainFor(channelId) {
  const ctx = songPlayer.ctx;
  if (!ctx || channelId === undefined || channelId === null) return null;
  const key = String(channelId);
  let node = songPlayer.mixNodes.get(key);
  if (!node) {
    node = ctx.createGain();
    node.gain.value = volumeLinear(channelVolumeDb(key)) * soloFactor(key);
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
  node.gain.setTargetAtTime(volumeLinear(channelVolumeDb(channelId)) * soloFactor(channelId), ctx.currentTime, 0.015);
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
      : `Project tempo ${fmtBpm(base)} × ${fmtSpeed(speed)}`;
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
  if (!songPlayer.preview && !songPlayer.fx.url && songPlayer.fx.on && !songPlayer.fx.asked && songPlayer.projectId !== null) {
    fxCheck(songPlayer.projectId, true);
  }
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
    // De mini-speler en de tijdlijn horen niet door elkaar te klinken.
    if (!els.playerAudio.paused) els.playerAudio.pause();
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
  songPlayer.preview = false;
  songPlayer.soloInsert = null;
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
  clearTimeout(songPlayer.fx.timer);
  songPlayer.fx = { url: null, pendingUrl: null, on: songPlayer.fx.on, state: "none", progress: 0, source: null, duration: 0, timer: null, asked: false };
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

/* ---------------------------------------------------------- met effecten
   Overal waar een project speelt (lijst, details, Shuffle, Beoordelen) klinkt
   het zoals in een sessie: door de mixer, de effecten en de plugins. Bestaat
   die render nog niet, dan speelt de tijdlijn eerst zonder effecten en wordt
   hij op de achtergrond gemaakt; daarna schakelt de speler over, op dezelfde
   plek in het nummer. Een export uit FL naast het project gaat voor. */
async function fxCheck(projectId, start) {
  const fx = songPlayer.fx;
  if (start) fx.asked = true;
  let status;
  try {
    status = await api(`/api/projects/${projectId}/effects`, { method: "POST", body: { start } });
  } catch {
    return;
  }
  if (songPlayer.projectId !== projectId) return;
  fx.state = status.state;
  fx.progress = status.progress || 0;
  fx.error = status.error || "";
  if (status.state === "ready") {
    fx.source = status.source;
    if (fx.url !== status.url && fx.pendingUrl !== status.url) {
      if (songPlayer.els.fx && songPlayer.playing && !songPlayer.buffers.has(status.url)) {
        /* Eerst binnenhalen, dan pas wisselen: zo blijft het geluid doorlopen. */
        fx.pendingUrl = status.url;
        requestSample(status.url);
      } else if (songPlayer.els.fx) fxUse(status.url);
      else {
        /* Nog voor de speler getekend is: meteen met effecten beginnen. */
        fx.url = status.url;
        fx.duration = 0;
      }
    }
  } else if (status.state === "queued" || status.state === "running") {
    clearTimeout(fx.timer);
    fx.timer = setTimeout(() => fxCheck(projectId, false), 1500);
  }
  updateFxUi();
}

/* Wissel tussen met en zonder effecten, op dezelfde plek in het nummer. */
function fxSwitch(change) {
  const wasPlaying = songPlayer.playing;
  const position = wasPlaying ? songTime() : songPlayer.offset;
  const ratio = songPlayer.duration > 0 ? position / songPlayer.duration : 0;
  const before = songPlayer.duration;
  if (wasPlaying) stopNodes();
  change();
  if (!songPlayer.data) return;
  rebuildTimeline();
  /* De render is even lang als de tijdlijn (plus de staart): dezelfde tijd. */
  const target = Math.max(0, Math.min(songPlayer.duration - 0.05,
    before > 0 && Math.abs(before - songPlayer.duration) > 8 ? ratio * songPlayer.duration : position));
  songPlayer.offset = target;
  if (songPlayer.els.dur) songPlayer.els.dur.textContent = fmtTime(songPlayer.duration);
  updateFxUi();
  if (wasPlaying) playFrom(target);
  else {
    prefetchSamples(target);
    updatePlayerUi();
  }
}

function fxUse(url, duration = 0) {
  fxSwitch(() => {
    songPlayer.fx.url = url;
    songPlayer.fx.duration = duration;
  });
}

function fxSetLength(seconds) {
  const fx = songPlayer.fx;
  fx.duration = seconds;
  if (!fxActive()) return;
  songPlayer.duration = seconds / playerSpeed();
  for (const event of songPlayer.events) {
    if (event.url === fx.url) event.dur = songPlayer.duration;
  }
  if (songPlayer.els.dur) songPlayer.els.dur.textContent = fmtTime(songPlayer.duration);
}

function toggleFx() {
  const fx = songPlayer.fx;
  if (!fx.url) {
    if (songPlayer.projectId !== null && fx.state !== "unavailable") fxCheck(songPlayer.projectId, true);
    return;
  }
  fxSwitch(() => { fx.on = !fx.on; });
}

function updateFxUi() {
  const button = songPlayer.els.fx;
  const note = songPlayer.els.fxNote;
  if (!button) return;
  const fx = songPlayer.fx;
  const busy = fx.state === "queued" || fx.state === "running" || Boolean(fx.pendingUrl);
  const pattern = songPlayer.mode === "pattern";
  button.hidden = pattern;
  button.setAttribute("aria-pressed", String(fxActive()));
  button.classList.toggle("on", fxActive());
  button.classList.toggle("busy", busy);
  if (fx.url) {
    button.textContent = fx.on ? "FX on" : "FX off";
    button.title = fx.on
      ? (fx.source === "export"
        ? "Playing the export from FL Studio that sits next to the project. Click to hear the samples without effects."
        : fx.source === "fl"
          ? "Playing the render FL Studio made, with every effect and plugin. Click to hear the samples without effects."
          : "Playing with the mixer, effects and plugins, like in a session. Click to hear the samples without effects.")
      : "Playing the samples without effects. Click to hear it with the mixer, effects and plugins.";
  } else if (busy) {
    button.textContent = fx.pendingUrl ? "FX …" : `FX ${Math.max(0, Math.min(99, Math.round(fx.progress || 0)))}%`;
    button.title = "Rendering with the mixer, effects and plugins; the player switches over when it is ready.";
  } else {
    button.textContent = "FX";
    button.title = fx.state === "unavailable"
      ? (fx.error || "The render engine is not available.")
      : "Render with the mixer, effects and plugins";
  }
  if (note) {
    let text = "";
    if (busy) text = "Playing without effects for now — the version with effects is being rendered and takes over by itself.";
    else if (fx.state === "failed" && !fx.url) text = `The render with effects failed: ${fx.error || "unknown error"}`;
    else if (fxActive()) text = fx.source === "export"
      ? "With effects: the export from FL Studio next to the project."
      : fx.source === "fl"
        ? "With effects: rendered by FL Studio itself. The channel faders below do not apply."
        : "With effects: mixer, effects and plugins, like in a session. The channel faders below do not apply.";
    note.textContent = text;
    note.hidden = !text || pattern;
  }
  songPlayer.els.channels?.classList.toggle("pp-fx-muted", fxActive());
}

async function loadProjectPlayer(projectId, root = document.getElementById("ppRoot"), keep = null, options = {}) {
  stopProjectPlayer();
  songPlayer.projectId = projectId;
  songPlayer.root = root;
  songPlayer.lazy = Boolean(options.lazy);
  songPlayer.preview = Boolean(options.preview);
  songPlayer.soloInsert = options.solo === undefined ? null : options.solo;
  const stillWanted = () =>
    songPlayer.projectId === projectId && (keep ? keep() : state.drawerId === projectId);
  if (root) root.innerHTML = '<p class="drawer-empty">Loading the player…</p>';
  try {
    const data = await api(`/api/projects/${projectId}/player`);
    if (!stillWanted()) return;
    songPlayer.data = data;
    songPlayer.sampleFx = new Map(data.channels
      .filter((channel) => channel.audio_url && (channel.normalize || channel.invert))
      .map((channel) => [channel.audio_url, { normalize: Boolean(channel.normalize), invert: Boolean(channel.invert) }]));
    songPlayer.flGain = Number.isFinite(data.master_gain) ? data.master_gain : 1;
    if (songPlayer.eq) applyAudioEq(relax.eq);
    songPlayer.mode = data.mode;
    songPlayer.pattern = data.patterns.length ? data.patterns[0].id : null;
    loadPlayerSettingsFor(projectId);
    if (!songPlayer.preview) await fxCheck(projectId, Boolean(options.renderNow));
    if (!stillWanted()) return;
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
const tokenFilters = { category: "", plugin: "", bpmMin: "", bpmMax: "", label: "", missing: false, musicKey: "" };

const SEARCH_KEYS = [
  { key: "bpm", hint: "bpm:>120 · bpm:120-140 · bpm:128" },
  { key: "key", hint: "key:Am · key:F#m · key:Eb" },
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
    words: [], category: "", plugin: "", bpmMin: "", bpmMax: "", labelId: "", missing: false, musicKey: "",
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
    } else if (key === "key") {
      parsed.musicKey = value;
      continue;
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
  for (const key of ["category", "plugin", "bpmMin", "bpmMax", "label", "missing", "musicKey"]) {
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

/* ------------------------------------------------------- command palette */

const PALETTE_ITEMS = [
  { label: "Show all projects", run: () => goToView("all") },
  { label: "Show favorites", run: () => goToView("favorites") },
  { label: "Show folders", run: () => goToView("folders") },
  { label: "Show albums", run: () => goToView("albums") },
  { label: "Show insights", run: () => goToView("insights") },
  { label: "Show missing samples", run: () => goToView("missing") },
  { label: "Show unused audio", run: () => goToView("cleanup") },
  { label: "Show audio by length", run: () => goToView("audio") },
  { label: "Start shuffle", run: () => goToView("relax") },
  { label: "Show music albums", run: () => goToView("music") },
  { label: "Scan now", run: () => els.scanBtn.click() },
  { label: "Open the render studio", run: () => goToView("render") },
  { label: "Show the release agenda", run: () => goToView("releases") },
  { label: "Import an artist's picks (feedback code)", run: () => importFeedbackFromClipboard() },
  { label: "Artist profiles", run: () => openArtists() },
  { label: "Start a review", run: () => startReview() },
  { label: "Open settings", run: () => els.settingsBtn.click() },
];

const palette = { items: [], index: 0, projects: [], timer: 0, query: "" };

/* Eén ingang voor elke viewwissel. De zijbalk wil een tweede klik op dezelfde
   view als toggle terug naar All projects; het startscherm, het commandopalet
   en de terugknoppen willen juist altijd naar hun doel. De gedeelde transitie
   sluit ook het mobiele menu en stopt shuffle/muziek voordat een andere view
   begint, zodat er geen audio of overlay blijft hangen. */
function selectAppView(view, { toggle = false } = {}) {
  setMenuOpen(false);
  closeFilters();
  if (view === "review") {
    if (state.view === "review") return;
    if (state.view === "relax") stopRelax();
    if (state.view === "music") stopMusicPlayback();
    review.album = null;
    startReview();
    return;
  }
  if (view === "relax") {
    if (state.view === "relax") {
      if (toggle) leaveRelax();
      return;
    }
    if (state.view === "music") stopMusicPlayback();
    enterRelax();
    return;
  }
  if (toggle && state.view === view) view = "all";
  if (state.view === "relax") stopRelax();
  if (state.view === "music" && view !== "music" && view !== "spatial") stopMusicPlayback();
  state.collection = "";
  state.list = "";
  state.view = view;
  if (view === "folders") state.folderPage = 0;
  if (view === "albums") state.albumPage = 0;
  if (view === "audio") state.audioPage = 0;
  resetPageAndLoad();
  updateCounts();
}

function goToView(view) {
  // De DAW-keuze hoort bij de inbox; op een andere pagina zou hij stil
  // doorwerken in dezelfde query.
  if (view !== "all" && view !== "favorites") state.kindFilter = "";
  selectAppView(view);
}

function navigateFromWelcome(view) {
  selectAppView(view);
}

window.dawscannerNavigate = navigateFromWelcome;

function openPalette() {
  if (!els.commandPalette.open) els.commandPalette.showModal();
  els.paletteInput.value = "";
  palette.index = 0;
  renderPaletteList();
  setTimeout(() => els.paletteInput.focus(), 0);
}

/* Het palet zoekt ook projecten: Enter opent het in FL Studio of Logic,
   Shift+Enter toont de details. Commando's staan erboven. */
function paletteProjectItems() {
  return palette.projects.map((item) => ({
    label: baseTitle(item),
    sub: item.kind === "logic" ? "Logic" : "FL",
    project: item,
    run: (shift) => (shift ? openDrawer(item.id) : launchFromList(item)),
  }));
}

function searchPaletteProjects() {
  clearTimeout(palette.timer);
  const query = els.paletteInput.value.trim();
  if (query.length < 2) {
    palette.projects = [];
    palette.query = "";
    return;
  }
  palette.timer = setTimeout(async () => {
    try {
      const data = await api(`/api/projects?q=${encodeURIComponent(query)}&page_size=8&dedupe=1&sort=recent`);
      if (els.paletteInput.value.trim() !== query) return;
      palette.projects = data.items || [];
      palette.query = query;
      renderPaletteList();
    } catch {
      /* zonder projecten blijven de commando's gewoon werken */
    }
  }, 140);
}

function renderPaletteList() {
  const query = els.paletteInput.value.trim().toLowerCase();
  const commands = PALETTE_ITEMS.filter((item) => !query || tr(item.label).toLowerCase().includes(query) || item.label.toLowerCase().includes(query));
  const projects = query.length >= 2 && palette.query.toLowerCase() === query ? paletteProjectItems() : [];
  // Typ je een naam, dan komen de projecten eerst; anders de commando's.
  palette.items = commands.length && commands.length <= 3 && !projects.length ? commands : [...projects, ...commands];
  palette.index = Math.max(0, Math.min(palette.index, palette.items.length - 1));
  els.paletteList.innerHTML = palette.items.length
    ? palette.items.map((item, index) => `<li><button type="button" role="option" aria-selected="${index === palette.index}" class="palette-item${index === palette.index ? " active" : ""}${item.project ? " palette-project" : ""}" data-palette="${index}">${item.project ? `<span class="kind-tag">${esc(item.sub)}</span>` : ""}<span>${esc(item.project ? item.label : tr(item.label))}</span>${item.project ? `<span class="palette-sub">${esc(tr("Enter opens · ⇧ Enter details"))}</span>` : ""}</button></li>`).join("")
    : `<li class="muted small">${esc(tr("No command or project with that name."))}</li>`;
}

function runPalette(index = palette.index, shift = false) {
  const item = palette.items[index];
  if (!item) return;
  els.commandPalette.close();
  item.run(shift);
}

document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    openPalette();
  }
});

els.paletteInput.addEventListener("input", () => {
  palette.index = 0;
  renderPaletteList();
  searchPaletteProjects();
});

els.paletteInput.addEventListener("keydown", (event) => {
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    if (!palette.items.length) return;
    const step = event.key === "ArrowDown" ? 1 : -1;
    palette.index = (palette.index + step + palette.items.length) % palette.items.length;
    renderPaletteList();
  } else if (event.key === "Enter") {
    event.preventDefault();
    runPalette(palette.index, event.shiftKey);
  } else if (event.key === "Escape") {
    els.commandPalette.close();
  }
});

els.paletteList.addEventListener("click", (event) => {
  const row = event.target.closest("[data-palette]");
  if (row) runPalette(Number(row.dataset.palette));
});

els.insightsRefresh.addEventListener("click", loadInsights);

/* Toonsoorten: de achtergrondtaak starten en laten zien hoe ver hij is. */
const keysWatch = { timer: 0 };

async function pollKeys() {
  clearTimeout(keysWatch.timer);
  let status;
  try {
    status = await api("/api/keys");
  } catch {
    return;
  }
  const label = document.getElementById("keysStatus");
  if (label) {
    label.textContent = status.running
      ? `${tr("Finding keys")} ${status.done}/${status.total || "…"}`
      : status.error ? status.error
      : status.finished_at ? `${status.found} ${tr("keys found")}` : "";
  }
  const button = document.getElementById("keysDetect");
  if (button) button.disabled = Boolean(status.running);
  if (status.running) keysWatch.timer = setTimeout(pollKeys, 1500);
  else if (status.finished_at && state.view !== "insights") loadProjects();
}

document.getElementById("keysDetect")?.addEventListener("click", async () => {
  try {
    const status = await api("/api/keys/detect", { method: "POST", body: {} });
    if (!status.started && !status.running) toast(status.error || "Every render already has its key.");
  } catch (error) {
    toast(error.message, "error");
  }
  pollKeys();
});
els.insightsBack.addEventListener("click", () => goToView("all"));


els.drawerBody.addEventListener("click", (event) => {
  const sample = event.target.closest("[data-sample-use]");
  if (sample) {
    showSampleUsage(sample.dataset.sampleUse);
    return;
  }
  const variant = event.target.closest("[data-ab-variant]");
  if (!variant) return;
  const slot = variant.closest(".ab-block");
  const audio = slot && slot.querySelector(".ab-audio");
  if (!audio) return;
  const playing = !audio.paused && !audio.ended;
  const at = audio.currentTime || 0;
  audio.src = variant.dataset.abUrl;
  const note = slot.querySelector("[data-ab-note]");
  if (note) note.textContent = `Now playing: ${variant.textContent}`;
  slot.querySelectorAll("[data-ab-variant]").forEach((button) => {
    button.classList.toggle("active", button === variant);
  });
  audio.addEventListener("loadedmetadata", () => {
    if (at) audio.currentTime = Math.min(at, audio.duration || at);
  }, { once: true });
  audio.addEventListener("canplay", () => {
    if (playing) audio.play().catch(() => {});
  }, { once: true });
  audio.load();
});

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

/* Ontbrekende samples zelf zoeken: samplemappen, projectmappen, Splice, Muziek,
   Downloads en de packs van FL Studio. Eén klik in plaats van per map kiezen. */
document.getElementById("samplesAuto")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const label = button.textContent;
  button.disabled = true;
  button.textContent = tr("Searching…");
  try {
    const data = await api("/api/samples/auto", { method: "POST", body: {} });
    toast(data.names
      ? `Found ${data.names === 1 ? "1 sample" : `${data.names} samples`} — ${data.projects === 1 ? "1 project" : `${data.projects} projects`} fixed`
      : `Nothing found in ${data.folders.length} folders (${(data.searched || 0).toLocaleString()} files searched).`, data.names ? "" : "error");
    await Promise.all([loadMissingSamples(), loadFacets(), loadLabels()]);
    loadProjects();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
});

async function loadSlowPlugins() {
  const field = document.getElementById("slowPluginsField");
  if (!field) return;
  let names = [];
  try {
    names = (await api("/api/renders/slow-plugins")).plugins || [];
  } catch {
    names = [];
  }
  field.hidden = !names.length;
  document.getElementById("slowPluginsList").innerHTML = names.map((name) => `<li><span>${esc(name)}</span>
    <button type="button" class="btn btn-ghost btn-mini" data-slow-forget="${esc(name)}">${esc(tr("Try again"))}</button></li>`).join("");
}

async function forgetSlowPlugin(name) {
  try {
    await api("/api/renders/slow-plugins/forget", { method: "POST", body: { name } });
    toast(name ? `${name} is used again in the next render.` : "Every plugin is used again in the next render.");
  } catch (error) {
    toast(error.message, "error");
  }
  loadSlowPlugins();
}

document.getElementById("slowPluginsList")?.addEventListener("click", (event) => {
  const button = event.target.closest("[data-slow-forget]");
  if (button) forgetSlowPlugin(button.dataset.slowForget);
});
document.getElementById("slowPluginsForgetAll")?.addEventListener("click", () => forgetSlowPlugin(""));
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

document.getElementById("versionsBtn")?.addEventListener("click", () => {
  state.groupVersions = !state.groupVersions;
  try {
    localStorage.setItem(VERSIONS_KEY, state.groupVersions ? "1" : "0");
  } catch {
    /* keuze geldt dan alleen deze sessie */
  }
  renderVersionsBtn();
  resetPageAndLoad();
});
renderVersionsBtn();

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
  button.addEventListener("click", () => selectAppView(button.dataset.view, { toggle: true }));
});


/* Smal venster: het menu klapt in achter de knop Menu, zodat de lijst bovenaan
   staat. Een keuze in het menu klapt het weer in. */
function setMenuOpen(open) {
  if (open) {
    // De bovenbalk wikkelt op een smal venster; de vaste rail moet onder de
    // echte hoogte beginnen, ook als het venster net is veranderd.
    const bar = document.querySelector(".topbar");
    if (bar) document.documentElement.style.setProperty("--topbar-h", `${Math.round(bar.getBoundingClientRect().height)}px`);
  }
  document.body.classList.toggle("menu-open", open);
}
document.querySelector(".sidebar")?.addEventListener("click", (event) => {
  if (event.target.closest(".side-item:not(.filters-toggle)")) setMenuOpen(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.classList.contains("menu-open")) setMenuOpen(false);
});
/* De drie streepjes: een menu met de pagina's van de app. */
const navMenu = document.getElementById("navMenu");
const navMenuBtn = document.getElementById("navMenuBtn");
const bootMenuBtn = document.getElementById("bootMenuBtn");
function setNavMenuOpen(open) {
  if (!navMenu || !navMenuBtn) return;
  if (open) {
    navMenu.querySelectorAll("[data-nav-view]").forEach((button) => {
      button.classList.toggle("is-current", button.dataset.navView === state.view);
    });
  }
  navMenu.hidden = !open;
  for (const button of [navMenuBtn, bootMenuBtn]) {
    if (button) button.setAttribute("aria-expanded", String(open));
  }
  if (open) navMenu.querySelector("[data-nav-view]")?.focus();
}
navMenuBtn.addEventListener("click", (event) => {
  event.stopPropagation();
  setNavMenuOpen(navMenu.hidden);
});
// Het welkomstscherm heeft dezelfde drie streepjes.
bootMenuBtn?.addEventListener("click", (event) => {
  event.stopPropagation();
  setNavMenuOpen(navMenu.hidden);
});
navMenu.addEventListener("click", (event) => {
  const item = event.target.closest("[data-nav-view]");
  if (!item) return;
  setNavMenuOpen(false);
  // Vanuit het welkomstscherm eerst dat scherm sluiten, anders blijft het
  // over de gekozen pagina heen staan.
  const bootScreen = document.getElementById("bootScreen");
  if (bootScreen && !bootScreen.hidden) window.dawscannerBoot?.close?.();
  goToView(item.dataset.navView);
});
document.addEventListener("click", (event) => {
  if (navMenu.hidden) return;
  if (event.target.closest("#navMenu, #navMenuBtn, #bootMenuBtn")) return;
  setNavMenuOpen(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || navMenu.hidden) return;
  // Esc sluit eerst dit menu; de pagina eronder blijft staan.
  event.preventDefault();
  event.stopImmediatePropagation();
  setNavMenuOpen(false);
  navMenuBtn.focus();
});

els.homeBtn.addEventListener("click", () => {
  setMenuOpen(false);
  setNavMenuOpen(false);
  // Het startscherm is een stille plek: laat geen spelende preview, muziek of
  // shuffle-audio doorlopen achter de modal.
  stopProjectPlayer();
  if (!els.musicAudio.paused) els.musicAudio.pause();
  if (!els.relaxAudio.paused) els.relaxAudio.pause();
  const boot = window.dawscannerBoot;
  if (boot) boot.show(els.homeBtn);
  else selectAppView("all");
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
  stopRelax("Stopped. Press Start shuffle to begin again.");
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
  } else if (kind === "key") {
    state.musicKey = "";
    dropSearchTokens(["key"]);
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
  let selectBox = event.target.closest("[data-select]");
  // De hele cel van het vinkje is klikbaar, niet alleen het kleine vakje.
  if (!selectBox && event.target.closest("td.col-select")) {
    selectBox = row.querySelector("[data-select]");
    if (selectBox) selectBox.checked = !selectBox.checked;
  }
  if (selectBox) {
    const index = state.items.findIndex((entry) => entry.id === id);
    toggleRowSelection(index, selectBox.checked, event.shiftKey);
    return;
  }
  if (actionButton) {
    if (actionButton.dataset.action === "fav") {
      toggleFavorite(id);
    } else if (actionButton.dataset.action === "play" && item) {
      if (inboxMode()) {
        selectInboxItem(item.id);
        toggleInboxAudio();
      } else {
        playListItem(item);
      }
    } else if (actionButton.dataset.action === "flp") {
      toggleInlineFlp(item);
    } else if (actionButton.dataset.action === "launch" && item) {
      launchFromList(item, actionButton);
    } else if (actionButton.dataset.action === "release" && item) {
      openProjectReleaseDialog(item);
    } else if (actionButton.dataset.action === "versions") {
      showProjectVersions(id);
    }
    return;
  }
  if (inboxMode()) {
    selectInboxItem(id);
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

/* Een release klaarzetten: distributeur kiezen, deadline zien, exporteren en
daarna de uploadpagina van die distributeur openen. De app uploadt niets zelf;
geen van de DIY-distributeurs heeft daar een publieke API voor. */
const release = {
  profiles: null, buma: null, ids: [], plans: [], planId: null, month: null,
  albumId: null, trackPlanId: null,
  view: "agenda", selectedId: null, week: null,
};

function isoDay(date) {
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function selectedReleaseProfile() {
  return (release.profiles || []).find((profile) => profile.slug === els.releaseDistributor.value) || null;
}

function releaseDeadlineDate() {
  const profile = selectedReleaseProfile();
  const value = els.releaseDate.value;
  if (!profile || !value) return null;
  const date = new Date(`${value}T12:00:00`);
  if (Number.isNaN(date.getTime())) return null;
  date.setDate(date.getDate() - Number(profile.lead_days || 0));
  return date;
}

function releaseDateLabel(date) {
  return date.toLocaleDateString(dateLocale(), { year: "numeric", month: "short", day: "numeric" });
}

function renderReleaseRules() {
  const profile = selectedReleaseProfile();
  if (!profile) {
    els.releaseRules.innerHTML = "";
    els.releaseDeadline.textContent = "—";
    return;
  }
  const deadline = releaseDeadlineDate();
  els.releaseRules.innerHTML = `<dl>
    <div><dt>Upload by</dt><dd>${deadline ? esc(releaseDateLabel(deadline)) : "—"}</dd></div>
    <div><dt>Audio rules</dt><dd>${esc(profile.audio || "")}</dd></div>
    <div><dt>Cover rules</dt><dd>${esc(profile.artwork || "")}</dd></div>
    <div><dt>Lead time</dt><dd>${esc(profile.lead_note || "")}</dd></div>
    <div><dt>Upload page</dt><dd><code>${esc(profile.url || "")}</code></dd></div>
  </dl>`;
  if (!deadline) {
    els.releaseDeadline.textContent = "—";
    return;
  }
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Math.round((deadline - today) / 86400000);
  els.releaseDeadline.innerHTML = days < 0
    ? `${esc(releaseDateLabel(deadline))} · <span class="release-late">already passed</span>`
    : esc(releaseDateLabel(deadline));
}

async function loadReleaseProfiles() {
  if (release.profiles && release.buma) return;
  const data = await api("/api/release/profiles");
  release.profiles = data.distributors || [];
  release.buma = data.buma || null;
  els.releaseDistributor.innerHTML = release.profiles.map((profile) =>
    `<option value="${esc(profile.slug)}">${esc(profile.name)}</option>`).join("");
  if (release.buma) {
    els.releaseBumaText.textContent = release.buma.note;
    if (release.buma.works_url) els.releaseBumaLink.href = release.buma.works_url;
  }
}

function releaseDayLabel(days) {
  if (days === null || days === undefined || days === "") return "";
  const value = Number(days);
  if (Number.isNaN(value)) return "";
  if (value < 0) return "deadline passed";
  if (value === 0) return "upload today";
  return `in ${value} day${value === 1 ? "" : "s"}`;
}

function releaseStatusOptions(selected) {
  return ["planned", "uploaded", "released"].map((status) => {
    const label = status[0].toUpperCase() + status.slice(1);
    return `<option value="${status}"${status === selected ? " selected" : ""}>${label}</option>`;
  }).join("");
}

/* De agenda als maandkalender: een release en de uploaddeadline van die release
   staan elk op hun eigen dag, zodat je in één oogopslag ziet wanneer er iets
   moet. De week begint bij maandag, net als een papieren agenda. */
function releaseMonthStart() {
  if (!release.month) {
    const now = new Date();
    release.month = new Date(now.getFullYear(), now.getMonth(), 1);
  }
  return release.month;
}

function shiftReleaseMonth(delta) {
  const month = releaseMonthStart();
  release.month = new Date(month.getFullYear(), month.getMonth() + delta, 1);
  renderReleaseCalendar();
}

function resetReleaseMonth() {
  const now = new Date();
  release.month = new Date(now.getFullYear(), now.getMonth(), 1);
  renderReleaseCalendar();
}

function releaseDayEvents() {
  const events = {};
  const add = (day, entry) => {
    if (!day) return;
    events[day] = events[day] || [];
    events[day].push(entry);
  };
  for (const plan of release.plans) {
    add(plan.release_date, { kind: "release", plan });
    if (plan.deadline && plan.deadline !== plan.release_date) add(plan.deadline, { kind: "deadline", plan });
  }
  return events;
}

/* De hoes die bij een release hoort (eigen keuze of geleend van het album),
   of niets als er geen is of het bestand weg is. */
function releaseCover(plan) {
  const cover = plan && plan.cover;
  return cover && cover.exists && cover.url ? cover : null;
}

function releaseChipsHtml(events) {
  return events.map(({ kind, plan }) => {
    const title = kind === "release"
      ? `${plan.name} comes out`
      : `Upload ${plan.name} by this day`;
    const cover = kind === "release" ? releaseCover(plan) : null;
    // Op de releasedag zelf staat de hoes in de agenda; de deadline houdt het klokje.
    const art = cover
      ? `<img class="release-chip-cover" src="${esc(cover.url)}" alt="" loading="lazy" decoding="async">`
      : "";
    return `<button type="button" class="release-chip ${kind}${cover ? " has-cover" : ""}" data-release-day="${plan.id}" title="${esc(title)}">`
      + art
      + `<span class="release-chip-label"><span aria-hidden="true">${kind === "release" ? "↑" : "⏰"}</span>`
      + `<span class="release-chip-name">${esc(plan.name)}</span></span></button>`;
  }).join("");
}

function renderReleaseCalendar() {
  if (!els.releaseCalendar) return;
  const month = releaseMonthStart();
  els.releaseMonthLabel.textContent = month.toLocaleDateString(dateLocale(), { month: "long", year: "numeric" });
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const offset = (first.getDay() + 6) % 7; // maandag eerst
  const gridStart = new Date(first);
  gridStart.setDate(gridStart.getDate() - offset);
  const daysInMonth = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cells = Math.ceil((offset + daysInMonth) / 7) * 7;
  const events = releaseDayEvents();
  const today = isoDay(new Date());
  // Maandag eerst, in de taal van de interface.
  const weekdays = Array.from({ length: 7 }, (_, index) =>
    `<span class="release-dow" aria-hidden="true">${esc(new Date(2024, 0, 1 + index)
      .toLocaleDateString(dateLocale(), { weekday: "short" }))}</span>`).join("");
  const days = [];
  for (let index = 0; index < cells; index += 1) {
    const day = new Date(gridStart);
    day.setDate(gridStart.getDate() + index);
    const key = isoDay(day);
    const classes = ["release-day"];
    if (day.getMonth() !== month.getMonth()) classes.push("outside");
    if (key === today) classes.push("today");
    days.push(`<div class="${classes.join(" ")}" role="gridcell" data-release-date="${key}">
      <span class="release-day-num">${day.getDate()}</span>
      <span class="release-day-events">${releaseChipsHtml(events[key] || [])}</span>
    </div>`);
  }
  els.releaseCalendar.innerHTML = weekdays + days.join("");
}

/* Wat er als eerste moet: de eerstvolgende uploaddeadline of release, ook als
   die in een andere maand valt dan de maand die je bekijkt. */
function renderReleaseNext() {
  if (!els.releaseNext) return;
  const stamp = isoDay(new Date());
  const upcoming = [];
  for (const plan of release.plans) {
    if (plan.deadline) upcoming.push({ day: plan.deadline, plan, kind: "deadline" });
    if (plan.release_date) upcoming.push({ day: plan.release_date, plan, kind: "release" });
  }
  upcoming.sort((a, b) => String(a.day).localeCompare(String(b.day)));
  const next = upcoming.find((entry) => entry.day >= stamp);
  if (!next) {
    els.releaseNext.textContent = release.plans.length
      ? "Every deadline for these releases has passed."
      : "Nothing planned yet: the calendar fills up as soon as you plan a release.";
    return;
  }
  const date = new Date(`${next.day}T12:00:00`);
  const days = Math.round((new Date(`${next.day}T00:00:00`) - new Date(`${stamp}T00:00:00`)) / 86400000);
  const when = days === 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`;
  els.releaseNext.textContent = next.kind === "deadline"
    ? `Next: upload “${next.plan.name}” by ${releaseDateLabel(date)} (${when})`
    : `Next: “${next.plan.name}” comes out ${releaseDateLabel(date)} (${when})`;
}

/* Een release is meer dan een lijst: elk nummer heeft een fase (van idee tot
   master) en de mensen die eraan meeschrijven met hun aandeel. De fasebalk is
   de tijdlijn van de release; de percentages zijn een waarschuwing, geen slot,
   want tijdens het invullen klopt de som zelden meteen. */
const RELEASE_KIND_LABELS = { single: "Single", ep: "EP", album: "Album" };
const RELEASE_PHASES = ["idea", "progress", "mix", "master", "done"];
const RELEASE_PHASE_LABELS = {
  idea: "Idea", progress: "In progress", mix: "Mix", master: "Master", done: "Done",
};
const RELEASE_SPLIT_ROLES = { composer: "Composer", lyricist: "Lyricist", producer: "Producer" };
const RELEASE_SPLIT_STATES = { pending: "Waiting", approved: "Approved", action: "Needs to deliver" };

function releaseKindBadge(plan) {
  return `<span class="release-kind">${esc(RELEASE_KIND_LABELS[plan.kind] || "Album")}</span>`;
}

function releasePhaseDots(item) {
  const current = Math.max(0, RELEASE_PHASES.indexOf(item.status));
  return `<span class="release-phases" aria-hidden="true">${RELEASE_PHASES.map((phase, index) =>
    `<i class="${index < current ? "done" : index === current ? "current" : ""}"></i>`).join("")}</span>`;
}

function releaseItemMeta(item) {
  const bits = [item.kind === "audio" ? "bounce" : "project"];
  if (!item.exists) bits.push(item.kind === "audio" ? "file missing" : "not in the index (any more)");
  if (!item.has_render) bits.push("no render");
  if (item.duration) bits.push(fmtTime(item.duration));
  if (item.tempo) bits.push(`${item.tempo} BPM`);
  if (item.status !== "done" && item.samples_missing) {
    bits.push(`${item.samples_missing} sample${item.samples_missing === 1 ? "" : "s"} missing`);
  }
  return bits.join(" · ");
}

function releaseSplitRowHtml(split) {
  const source = split || {};
  const role = source.role || "composer";
  const state = source.status || "pending";
  return `<li class="release-split">
    <input class="release-split-name" data-split-name list="releaseContacts" maxlength="120" value="${esc(source.name || "")}" placeholder="Name" aria-label="Credit">
    <select class="release-split-role" data-split-role aria-label="Role">${Object.entries(RELEASE_SPLIT_ROLES).map(([value, label]) =>
      `<option value="${value}"${value === role ? " selected" : ""}>${label}</option>`).join("")}</select>
    <input class="release-split-share" data-split-share type="number" min="0" max="100" step="0.5" value="${source.share ?? ""}" placeholder="%" aria-label="Share in percent">
    <select class="release-split-state" data-split-state aria-label="Status">${Object.entries(RELEASE_SPLIT_STATES).map(([value, label]) =>
      `<option value="${value}"${value === state ? " selected" : ""}>${label}</option>`).join("")}</select>
    <button type="button" class="icon-btn" data-split-remove title="Remove this credit from the track" aria-label="Remove this credit">✕</button>
  </li>`;
}

function releaseSplitsHtml(item) {
  const splits = item.splits || [];
  const summary = splits.length
    ? `${splits.length} credit${splits.length === 1 ? "" : "s"} · ${item.share_total}%${item.share_ok ? "" : " · not 100%"}`
    : "Splits";
  return `<details class="release-splits">
    <summary>${esc(summary)}</summary>
    <ul class="release-split-list" data-split-list>${splits.map(releaseSplitRowHtml).join("")}</ul>
    <div class="release-split-actions">
      <button type="button" class="btn btn-ghost btn-mini" data-split-add>+ Credit</button>
      <button type="button" class="btn btn-primary btn-mini" data-split-save>Save splits</button>
      <span class="hint">The shares should add up to 100%.</span>
    </div>
    ${item.share_warning ? `<p class="release-warning">${esc(item.share_warning)}</p>` : ""}
  </details>`;
}

function releaseItemHtml(item, index, count) {
  const title = item.title || item.name || "Untitled";
  return `<li class="release-item${item.has_render ? "" : " missing"}" data-item="${item.id}">
    <span class="release-item-index">${index + 1}</span>
    <span class="release-item-main">
      <span class="release-item-title" title="${esc(item.path || title)}">${esc(title)}</span>
      <span class="release-item-meta">${esc(releaseItemMeta(item))}</span>
    </span>
    ${releasePhaseDots(item)}
    <select class="release-item-status" data-item-status aria-label="Phase of ${esc(title)}">${RELEASE_PHASES.map((phase) =>
      `<option value="${phase}"${phase === item.status ? " selected" : ""}>${RELEASE_PHASE_LABELS[phase]}</option>`).join("")}</select>
    <span class="release-item-actions">
      <button type="button" class="icon-btn" data-item-move="up"${index === 0 ? " disabled" : ""} title="Move up" aria-label="Move up">↑</button>
      <button type="button" class="icon-btn" data-item-move="down"${index === count - 1 ? " disabled" : ""} title="Move down" aria-label="Move down">↓</button>
      <button type="button" class="icon-btn" data-item-remove title="Take this track off the release; the project and the audio stay" aria-label="Remove from the release">✕</button>
    </span>
    ${releaseSplitsHtml(item)}
  </li>`;
}

function releaseCardHtml(plan) {
  const date = plan.release_date
    ? releaseDateLabel(new Date(`${plan.release_date}T12:00:00`)) : "—";
  const deadline = plan.deadline
    ? releaseDateLabel(new Date(`${plan.deadline}T12:00:00`)) : "—";
  const dayLabel = releaseDayLabel(plan.days_left);
  const items = plan.items || [];
  const warnings = (plan.warnings || []).map((warning) =>
    `<div class="release-warning">${esc(warning)}</div>`).join("");
  const cover = releaseCover(plan);
  const coverNote = cover && cover.source === "album"
    ? `Cover from the album “${cover.album}”` : "Release cover";
  const coverHtml = cover
    ? `<img class="release-cover" src="${esc(cover.url)}" alt="${esc(coverNote)}" title="${esc(coverNote)}" loading="lazy" decoding="async">`
    : '<span class="release-cover release-cover-empty" aria-hidden="true">▷</span>';
  const ownCover = plan.cover && plan.cover.source === "release";
  const collaborators = plan.collaborators
    ? `${plan.collaborators} credit${plan.collaborators === 1 ? "" : "s"}${plan.splits_pending
      ? ` · ${plan.splits_pending} not approved yet` : " · all approved"}`
    : "No splits yet";
  const shareIssues = plan.share_issues
    ? ` · <span class="release-warning">${plan.share_issues} track${plan.share_issues === 1 ? "" : "s"} without 100%</span>`
    : "";
  return `<article class="folder-card release-card" data-release="${plan.id}">
    ${coverHtml}
    <div class="folder-main">
      <div class="folder-title">
        ${releaseKindBadge(plan)}
        <strong>${esc(plan.name)}</strong>
        ${plan.artist ? `<span class="folder-rel">${esc(plan.artist)}</span>` : ""}
        <span class="folder-rel">${esc(plan.distributor_name || plan.distributor)}</span>
      </div>
      <div class="folder-meta">${esc(date)} · upload by ${esc(deadline)}
        ${dayLabel ? ` · ${esc(dayLabel)}` : ""} · ${plan.track_count} track${plan.track_count === 1 ? "" : "s"}
        · ${plan.done || 0} ready</div>
      <div class="album-progress" title="${plan.done || 0} of ${plan.track_count} tracks ready"><i style="width:${plan.progress || 0}%"></i></div>
      ${plan.note ? `<p class="release-note-text">${esc(plan.note)}</p>` : ""}
      ${warnings}
      <div class="release-people">${esc(collaborators)}${shareIssues}</div>
      <ol class="release-timeline">${items.map((item, index) =>
        releaseItemHtml(item, index, items.length)).join("") || '<li class="empty-note">No tracks on this release yet.</li>'}</ol>
    </div>
    <div class="release-actions">
      <select class="release-status" data-release-status aria-label="Release status">${releaseStatusOptions(plan.status)}</select>
      <button type="button" class="btn btn-ghost" data-release-add>+ Track…</button>
      <button type="button" class="btn btn-ghost" data-release-edit>Edit</button>
      ${plan.album_id ? '<button type="button" class="btn btn-ghost" data-release-album title="Open the music album this release came from">Open album</button>' : ""}
      <button type="button" class="btn btn-ghost" data-release-cover title="Pick the artwork for this release; the image stays where it is">${cover ? "Cover…" : "+ Cover…"}</button>
      ${ownCover ? '<button type="button" class="btn btn-ghost" data-release-cover-clear title="Stop using this image for the release; the file stays">Remove cover</button>' : ""}
      <button type="button" class="btn btn-ghost" data-release-export>Export</button>
      <button type="button" class="btn btn-ghost" data-release-delete>Delete</button>
    </div>
  </article>`;
}

/* ------------------------------------------------ de agenda van de hub */
/* De release-hub toont elke release als een regel in een agenda: het nummer
   van de release, de titel, de datum, het label, waar hij staat en hoe ver
   hij is. Daaronder staan de miljalen van de gekozen release en waar de
   distributie staat. De maandkalender blijft bestaan als Plan view. */

const RELEASE_MONTHS_SHORT = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];

function releaseDateOf(plan) {
  if (!plan || !plan.release_date) return null;
  const date = new Date(`${plan.release_date}T12:00:00`);
  return Number.isNaN(date.getTime()) ? null : date;
}

function isoWeekOf(date) {
  const day = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const weekday = day.getUTCDay() || 7;
  day.setUTCDate(day.getUTCDate() + 4 - weekday);
  const yearStart = new Date(Date.UTC(day.getUTCFullYear(), 0, 1));
  return Math.ceil(((day - yearStart) / 86400000 + 1) / 7);
}

function releaseCode(plan) {
  const date = String(plan.release_date || "").replace(/-/g, "") || "00000000";
  return `REL_${date}_${String(plan.id).padStart(2, "0")}`;
}

/* De kleur van een regel komt uit de stand van de release, niet uit een
   verzonnen status. */
function releaseTone(plan) {
  if (plan.status === "released") return "ok";
  if (plan.status === "uploaded") return "info";
  if (!plan.track_count) return "draft";
  if (Number.isFinite(plan.days_left) && plan.days_left <= 7) return "urgent";
  return "work";
}

function releaseToneLabel(plan) {
  return {
    ok: tr("Released"),
    info: tr("Delivered"),
    urgent: tr("High priority"),
    draft: tr("Draft"),
    work: tr("Preparing"),
  }[releaseTone(plan)];
}

function releaseAgendaWeeks() {
  const weeks = new Map();
  for (const plan of release.plans) {
    const date = releaseDateOf(plan);
    if (!date) continue;
    const key = `${date.getFullYear()}-${isoWeekOf(date)}`;
    if (!weeks.has(key)) {
      weeks.set(key, { date, number: isoWeekOf(date), items: [] });
    }
    weeks.get(key).items.push(plan);
  }
  return [...weeks.values()].sort((a, b) => a.date - b.date);
}

function selectedReleasePlan() {
  const plans = release.plans;
  if (!plans.length) return null;
  return plans.find((plan) => Number(plan.id) === Number(release.selectedId)) || plans[0];
}

function releaseWeeksHtml(plans) {
  const weeks = releaseAgendaWeeks();
  if (!weeks.length) return "";
  const selected = selectedReleasePlan();
  const activeKey = selected && releaseDateOf(selected)
    ? `${releaseDateOf(selected).getFullYear()}-${isoWeekOf(releaseDateOf(selected))}`
    : null;
  const chips = weeks.map((week, index) => {
    const key = `${week.date.getFullYear()}-${week.number}`;
    return `<button type="button" class="relhub-week${key === activeKey ? " is-active" : ""}" data-release-week="${index}" title="${esc(releaseDateLabel(week.date))}">
      <small>${esc(tr("Week"))} ${week.number}</small>
      <b>${RELEASE_MONTHS_SHORT[week.date.getMonth()]} ${week.date.getDate()}</b>
    </button>`;
  }).join("");
  if (chips) release.week = activeKey;
  return `${chips}${plans.length > 1 ? `<span class="relhub-weeks-note">${plans.length} ${esc(tr("releases"))}</span>` : ""}`;
}

function releaseRowHtml(plan) {
  const tone = releaseTone(plan);
  const date = releaseDateOf(plan);
  const progress = Math.max(0, Math.min(100, Number(plan.progress) || 0));
  const active = Number(plan.id) === Number(release.selectedId);
  const label = plan.distributor_name || plan.distributor || "—";
  return `<button type="button" class="relhub-tr relhub-row${active ? " is-active" : ""}" data-release-row="${plan.id}" role="row" aria-pressed="${active ? "true" : "false"}">
    <span class="relhub-id" role="cell">${esc(releaseCode(plan))}</span>
    <span class="relhub-name" role="cell">
      <span class="relhub-pill ${tone}">${esc(plan.name)}</span>
      <small>${plan.track_count} ${esc(plan.track_count === 1 ? tr("track") : tr("tracks"))} · ${plan.done || 0} ${esc(tr("ready"))}</small>
    </span>
    <span role="cell" class="relhub-date">${date ? `${plan.release_date}` : "—"}</span>
    <span role="cell" class="relhub-label">${esc(label)}</span>
    <span role="cell" class="relhub-state"><span class="relhub-status ${tone}"><i aria-hidden="true"></i>${esc(releaseToneLabel(plan))}</span></span>
    <span role="cell" class="relhub-progress" title="${progress}%">
      <span class="relhub-track"><i style="width:${progress}%"></i></span><b>${progress}%</b>
    </span>
  </button>`;
}

function releaseMilestonesHtml(plan) {
  if (!plan) {
    return `<h2>${esc(tr("Release milestones"))}</h2><p class="relhub-muted">${esc(tr("Plan a release to see its milestones here."))}</p>`;
  }
  const date = releaseDateOf(plan);
  const deadline = plan.deadline ? new Date(`${plan.deadline}T12:00:00`) : null;
  const days = Number.isFinite(plan.days_left) ? plan.days_left : null;
  const nodes = [
    { label: tr("Upload by"), date: deadline },
    { label: tr("Release"), date },
    { label: tr("Tracks ready"), text: `${plan.done || 0}/${plan.track_count || 0}` },
  ].map((node) => `<li class="relhub-node${node.date && node.date < new Date() ? " is-past" : ""}">
      <i aria-hidden="true"></i>
      <span>${esc(node.label)}</span>
      <b>${node.text ? esc(node.text) : (node.date ? `${RELEASE_MONTHS_SHORT[node.date.getMonth()]} ${node.date.getDate()}` : "—")}</b>
    </li>`).join("");
  return `<div class="relhub-card-head">
      <h2>${esc(tr("Release milestones"))}</h2>
      <code>${esc(releaseCode(plan))}</code>
    </div>
    <ol class="relhub-nodes">${nodes}</ol>
    <div class="relhub-facts">
      <div><span>${esc(tr("Status"))}</span><b class="relhub-status ${releaseTone(plan)}"><i aria-hidden="true"></i>${esc(releaseToneLabel(plan))}</b></div>
      <div><span>${esc(tr("Label"))}</span><b>${esc(plan.distributor_name || plan.distributor || "—")}</b></div>
      <div><span>${esc(tr("Stream progress"))}</span><b>${Math.max(0, Math.min(100, Number(plan.progress) || 0))}%${days === null ? "" : ` · ${days} ${esc(days === 1 ? tr("day left") : tr("days left"))}`}</b></div>
    </div>`;
}

function releaseDistributionHtml(plan) {
  if (!plan) {
    return `<h2>${esc(tr("Distribution status"))}</h2><p class="relhub-muted">${esc(tr("Pick a release to see where the distribution stands."))}</p>`;
  }
  const progress = Math.max(0, Math.min(100, Number(plan.progress) || 0));
  const total = plan.track_count || 0;
  const done = plan.done || 0;
  const rows = [
    { name: plan.distributor_name || plan.distributor || tr("No distributor yet"), value: progress, note: `${done}/${total} ${tr("ready")}` },
    { name: tr("Tracks ready"), value: total ? Math.round((done / total) * 100) : 0, note: `${done} ${tr("of")} ${total}` },
    { name: tr("Upload deadline"), value: Number.isFinite(plan.days_left) ? Math.max(0, Math.min(100, 100 - plan.days_left * 4)) : 0, note: plan.deadline ? releaseDateLabel(new Date(`${plan.deadline}T12:00:00`)) : "—" },
  ].map((row) => `<div class="relhub-dist-row">
      <span class="relhub-dist-name">${esc(row.name)}</span>
      <span class="relhub-track"><i style="width:${Math.round(row.value)}%"></i></span>
      <b>${Math.round(row.value)}%</b>
      <small>${esc(row.note)}</small>
    </div>`).join("");
  return `<div class="relhub-card-head"><h2>${esc(tr("Distribution status"))}</h2></div>${rows}`;
}

function renderReleaseAgenda() {
  const plans = [...release.plans].sort((a, b) => String(a.release_date || "").localeCompare(String(b.release_date || "")) || Number(a.id) - Number(b.id));
  if (!release.selectedId && plans.length) release.selectedId = plans[0].id;
  const selected = selectedReleasePlan();
  els.releaseWeeks.innerHTML = releaseWeeksHtml(plans);
  // Zonder releases is er ook geen wekenstrook om te tonen.
  els.releaseWeeks.hidden = !plans.length;
  els.releaseRows.innerHTML = plans.map(releaseRowHtml).join("");
  els.releaseAgendaEmpty.hidden = plans.length > 0;
  if (!plans.length) {
    els.releaseAgendaEmpty.innerHTML = `<strong>${esc(tr("No releases in the agenda yet"))}</strong><p>${esc(tr("Plan a single, EP or album and it shows up here with its date, label and progress."))}</p>`;
  }
  els.releaseMilestones.innerHTML = releaseMilestonesHtml(selected);
  els.releaseDistribution.innerHTML = releaseDistributionHtml(selected);
  fitInboxScreen();
  els.relhubHeading.textContent = release.view === "plan" ? tr("Plan view") : tr("Agenda view");
}

function setReleaseView(view) {
  release.view = view === "plan" ? "plan" : "agenda";
  const plan = release.view === "plan";
  if (els.releaseAgendaView) els.releaseAgendaView.hidden = plan;
  if (els.releasePlanView) els.releasePlanView.hidden = !plan;
  document.querySelectorAll("[data-release-view]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.releaseView === release.view));
  });
  renderReleaseAgenda();
}

function exportReleaseAgenda() {
  const head = ["Project ID", "Title", "Release date", "Label", "Status", "Progress"];
  const rows = release.plans.map((plan) => [
    releaseCode(plan), plan.name || "", plan.release_date || "",
    plan.distributor_name || plan.distributor || "", releaseToneLabel(plan),
    `${Math.max(0, Math.min(100, Number(plan.progress) || 0))}%`,
  ]);
  const csv = [head, ...rows]
    .map((row) => row.map((cell) => `"${String(cell).replace(/"/g, "\"\"")}"`).join(","))
    .join("\r\n");
  const blob = new Blob([`\ufeff${csv}`], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `dawscanner-release-agenda-${isoDay(new Date())}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast(release.plans.length ? `Exported ${release.plans.length} releases as CSV.` : "The agenda is empty; nothing to export yet.");
}

function renderReleases(items) {
  release.plans = items || [];
  els.countReleases.textContent = release.plans.length || "";
  renderReleaseCalendar();
  renderReleaseNext();
  renderReleaseAgenda();
  if (!release.plans.length) {
    els.releaseList.innerHTML = "";
    els.releaseEmpty.hidden = false;
    els.releaseEmpty.textContent = "No releases planned yet. Tick the boxes in front of the projects in the list, press Release…, or plan one straight from a music album.";
    return;
  }
  els.releaseEmpty.hidden = true;
  els.releaseList.innerHTML = release.plans.map(releaseCardHtml).join("");
}

/* Na een wijziging aan één nummer stuurt de server de hele release terug; die
   vervangt de kaart zonder de agenda opnieuw op te halen. */
function replaceReleasePlan(plan) {
  if (!plan || !plan.id) return;
  const index = release.plans.findIndex((item) => Number(item.id) === Number(plan.id));
  if (index >= 0) release.plans[index] = plan;
  // Een fase verzetten bouwt de kaarten opnieuw op. Zonder dit sloeg dat een
  // opengeklapte splitsrij dicht en waren namen en percentages die je al typte
  // weg. Onthoud wat open stond en zet het terug.
  const kept = captureReleaseEditors();
  renderReleases(release.plans);
  restoreReleaseEditors(kept);
}

function captureReleaseEditors() {
  const kept = [];
  els.releaseList.querySelectorAll("article[data-release]").forEach((card) => {
    card.querySelectorAll("details.release-splits[open]").forEach((panel) => {
      const item = panel.closest("li[data-item]");
      kept.push({
        release: card.dataset.release,
        item: item ? item.dataset.item : "",
        values: [...panel.querySelectorAll("input, select")].map((field) => field.value),
      });
    });
  });
  return kept;
}

function restoreReleaseEditors(kept) {
  for (const entry of kept) {
    const card = els.releaseList.querySelector(`article[data-release="${entry.release}"]`);
    if (!card) continue;
    const panel = entry.item
      ? card.querySelector(`li[data-item="${entry.item}"] details.release-splits`)
      : card.querySelector("details.release-splits");
    if (!panel) continue;
    panel.open = true;
    const fields = () => [...panel.querySelectorAll("input, select")];
    const add = panel.querySelector("[data-split-add]");
    // Een rij die je net toevoegde maar nog niet opsloeg bestaat na het
    // opnieuw tekenen niet meer; zet hem terug voordat de waarden erin gaan.
    while (add && fields().length < entry.values.length) add.click();
    fields().forEach((field, index) => {
      if (index < entry.values.length) field.value = entry.values[index];
    });
  }
}

async function loadReleases() {
  try {
    loadReleaseContacts();
    const data = await api("/api/release/agenda");
    renderReleases(data.items || []);
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ``options.album`` plant een muziekalbum als release: de songs van dat album
   worden de nummers, en de twee pagina's blijven naar elkaar wijzen. */
async function openReleaseDialog(plan = null, options = {}) {
  const album = options.album || null;
  // Een losse FLP uit de lijst plant ook een release; dan komen de ids uit de
  // rij in plaats van uit de vinklijst.
  const ids = options.ids ? [...options.ids] : [...state.selected];
  if (!plan && !album && !ids.length) {
    toast("Tick the projects in the list first, or plan a release from a music album.", "error");
    return;
  }
  release.ids = ids;
  release.planId = plan ? Number(plan.id) : null;
  release.albumId = album ? Number(album.id) : null;
  els.releaseError.hidden = true;
  els.releaseError.textContent = "";
  els.releaseDeadline.textContent = "—";
  els.releaseExport.disabled = true;
  els.releaseSave.disabled = true;
  try {
    await loadReleaseProfiles();
  } catch (error) {
    toast(error.message, "error");
    return;
  }
  loadReleaseContacts();
  const today = new Date();
  const target = new Date(today);
  target.setDate(target.getDate() + 42);
  if (plan) {
    els.releaseName.value = plan.name || "";
    els.releaseKind.value = plan.kind || "album";
    els.releaseArtist.value = plan.artist || "";
    els.releaseNote.value = plan.note || "";
    if ((release.profiles || []).some((profile) => profile.slug === plan.distributor)) {
      els.releaseDistributor.value = plan.distributor;
    }
    els.releaseDate.value = plan.release_date || "";
    els.releaseTracksHint.textContent = `${plan.track_count} track${plan.track_count === 1 ? "" : "s"} on this release. Add tracks, set their phase and their splits on the release card.`;
  } else {
    if (release.profiles.length) els.releaseDistributor.value = release.profiles[0].slug;
    const count = album ? (album.track_count || 0) : ids.length;
    els.releaseName.value = album ? album.name : `release ${isoDay(today)}`;
    els.releaseKind.value = count <= 1 ? "single" : count <= 6 ? "ep" : "album";
    els.releaseArtist.value = (album && album.artist) || "";
    els.releaseNote.value = "";
    els.releaseDate.value = isoDay(target);
    els.releaseTracksHint.textContent = album
      ? `${count} song${count === 1 ? "" : "s"} from “${album.name}” go on this release.`
      : `${count} project${count === 1 ? "" : "s"} from your selection go on this release.`;
  }
  els.releaseExport.disabled = false;
  els.releaseSave.disabled = false;
  renderReleaseRules();
  if (!els.releaseDialog.open) els.releaseDialog.showModal();
  els.releaseName.focus();
  els.releaseName.select();
}

function loadReleaseContacts() {
  // Geen adresboek meer: de suggesties komen uit de namen die al op de kaart
  // staan, zodat je dezelfde schrijfwijze kunt hergebruiken.
  const list = document.getElementById("releaseContacts");
  const names = [...new Set([...document.querySelectorAll("[data-split-name]")]
    .map((input) => (input.value || "").trim()).filter(Boolean))];
  if (list) {
    list.innerHTML = names.map((name) => `<option value="${esc(name)}"></option>`).join("");
  }
  return names;
}

let releaseTrackTimer = 0;

function openReleaseTrackDialog(plan) {
  release.trackPlanId = Number(plan.id);
  els.releaseTrackTitle.textContent = `Add a track to “${plan.name}”`;
  els.releaseTrackSearch.value = "";
  els.releaseTrackResults.innerHTML = "";
  if (!els.releaseTrackDialog.open) els.releaseTrackDialog.showModal();
  els.releaseTrackSearch.focus();
  runReleaseTrackSearch("");
}

async function runReleaseTrackSearch(term) {
  const text = String(term || "").trim();
  const planId = release.trackPlanId;
  try {
    const [musicData, projectData] = await Promise.all([
      text.length >= 2
        ? api(`/api/music/search?q=${encodeURIComponent(text)}`)
        : Promise.resolve({ items: [] }),
      api(`/api/projects?q=${encodeURIComponent(text)}&page_size=8&page=0`),
    ]);
    if (planId !== release.trackPlanId) return;
    const songs = (musicData.items || []).filter((item) => item.kind === "track").slice(0, 8);
    const projects = (projectData.items || []).slice(0, 8);
    const row = (name, meta, attribute, id) => `<li class="music-library-item">
      <span class="music-library-main">
        <span class="music-library-name">${esc(name)}</span>
        <span class="music-library-meta">${esc(meta)}</span>
      </span>
      <button type="button" class="btn btn-ghost btn-mini" ${attribute}="${id}">Add</button>
    </li>`;
    const songRows = songs.map((song) => row(
      song.title || song.name,
      [song.artist, song.duration ? fmtTime(song.duration) : "", "bounce"].filter(Boolean).join(" · "),
      "data-release-add-song", song.id)).join("");
    const projectRows = projects.map((project) => row(
      project.title || project.name,
      ["project", project.tempo ? `${project.tempo} BPM` : "",
       project.samples_missing ? `${project.samples_missing} samples missing` : ""].filter(Boolean).join(" · "),
      "data-release-add-project", project.id)).join("");
    els.releaseTrackResults.innerHTML =
      `<li class="release-pick-head">Songs from your music</li>`
      + (songRows || '<li class="empty-note">No bounces match. Add songs to an album under Music albums first.</li>')
      + `<li class="release-pick-head">Projects</li>`
      + (projectRows || '<li class="empty-note">No projects match.</li>');
  } catch (error) {
    toast(error.message, "error");
  }
}

/* Eén FLP uit de lijst meteen op een release zetten, met de fase die hij nu
   heeft. Dezelfde route als "+ Track…" op de releasekaart, dus je kunt de fase
   daar later gewoon verzetten; het project zelf blijft waar het staat. */
let projectReleaseTarget = null;
let projectReleaseToken = 0;

function projectReleasePlanOptions() {
  return (release.plans || []).map((plan) => {
    const kind = RELEASE_KIND_LABELS[plan.kind] ? ` · ${RELEASE_KIND_LABELS[plan.kind]}` : "";
    const date = plan.release_date ? ` · ${plan.release_date}` : "";
    return `<option value="${plan.id}">${esc(plan.name)}${kind}${date}</option>`;
  }).join("");
}

async function openProjectReleaseDialog(item) {
  projectReleaseTarget = item;
  const token = ++projectReleaseToken;
  els.projectReleaseTitle.textContent = `Send “${baseTitle(item)}” to the release agenda`;
  els.projectReleaseError.hidden = true;
  els.projectReleaseError.textContent = "";
  els.projectReleaseStatus.innerHTML = RELEASE_PHASES.map((phase) =>
    `<option value="${phase}"${phase === "progress" ? " selected" : ""}>${RELEASE_PHASE_LABELS[phase]}</option>`).join("");
  els.projectReleasePlan.innerHTML = "";
  els.projectReleasePlan.disabled = true;
  els.projectReleaseSave.disabled = true;
  els.projectReleaseSave.textContent = "Send to the agenda";
  els.projectReleaseHint.textContent = "Checking the release agenda…";
  // Meteen open, nog voor het ophalen: een trage index mag de klik niet stil
  // laten verdwijnen.
  if (!els.projectReleaseDialog.open) els.projectReleaseDialog.showModal();
  els.projectReleasePlanNew.focus();
  let data = null;
  // Altijd vers ophalen: zo weet de dialoog of dit project al op een release
  // staat, en dan hoort hij de fase bij te werken in plaats van een tweede
  // regel met hetzelfde nummer te maken.
  try {
    data = await api("/api/release/agenda");
  } catch (error) {
    if (token !== projectReleaseToken) return;
    els.projectReleaseHint.textContent = "";
    els.projectReleaseError.textContent = error.message;
    els.projectReleaseError.hidden = false;
    return;
  }
  if (token !== projectReleaseToken || !els.projectReleaseDialog.open) return;
  release.plans = data.items || [];
  els.projectReleasePlan.innerHTML = projectReleasePlanOptions();
  const none = !release.plans.length;
  els.projectReleasePlan.disabled = none;
  els.projectReleaseSave.disabled = none;
  els.projectReleaseHint.textContent = "";
  if (none) els.projectReleaseHint.textContent = "There is no release planned yet. Plan one and this project goes on it.";
  else syncProjectReleaseStatus();
  if (none) els.projectReleasePlanNew.focus();
  else els.projectReleaseStatus.focus();
}

/* Staat dit project al op de gekozen release, dan is "sturen" eigenlijk de
   fase verzetten. Dat scheelt dubbele regels met hetzelfde nummer. */
function projectReleaseOnPlan(plan) {
  if (!plan || !projectReleaseTarget) return null;
  return (plan.items || []).find((entry) => entry.kind === "project"
    && Number(entry.project_id) === Number(projectReleaseTarget.id)) || null;
}

function projectReleasePlan() {
  const planId = Number(els.projectReleasePlan.value);
  return (release.plans || []).find((entry) => Number(entry.id) === planId) || null;
}

function syncProjectReleaseStatus() {
  const existing = projectReleaseOnPlan(projectReleasePlan());
  if (existing) els.projectReleaseStatus.value = existing.status;
  els.projectReleaseHint.textContent = existing
    ? "This project is already on this release; sending it again moves it to the phase you pick."
    : "The project goes on the release with this phase; you can change it later on the release card.";
  els.projectReleaseSave.textContent = existing ? "Update the phase" : "Send to the agenda";
}

async function sendProjectToRelease() {
  const item = projectReleaseTarget;
  const plan = projectReleasePlan();
  if (!item || !plan) return;
  const status = els.projectReleaseStatus.value;
  els.projectReleaseSave.disabled = true;
  try {
    // Eén route: de server zet een project dat er al staat naar de nieuwe fase,
    // dus opnieuw sturen is altijd een POST.
    await api(`/api/release/agenda/${plan.id}/items`, {
      method: "POST",
      body: { kind: "project", project_id: item.id, status },
    });
    els.projectReleaseDialog.close();
    projectReleaseTarget = null;
    toast(`“${baseTitle(item)}” is on “${plan.name}” · ${RELEASE_PHASE_LABELS[status] || status}`);
    if (state.view === "releases") loadReleases();
  } catch (error) {
    els.projectReleaseError.textContent = error.message;
    els.projectReleaseError.hidden = false;
  } finally {
    els.projectReleaseSave.disabled = false;
  }
}

function releaseFormValues() {
  const ids = release.ids.length ? release.ids : [...state.selected];
  const name = els.releaseName.value.trim();
  const distributor = els.releaseDistributor.value;
  const releaseDate = els.releaseDate.value;
  if (!name) {
    els.releaseError.textContent = "Give the release a name.";
    els.releaseError.hidden = false;
    els.releaseName.focus();
    return null;
  }
  if (!distributor || !releaseDate) {
    els.releaseError.textContent = "Choose a distributor and a release date first.";
    els.releaseError.hidden = false;
    return null;
  }
  const body = {
    name,
    distributor,
    release_date: releaseDate,
    kind: els.releaseKind.value,
    artist: els.releaseArtist.value.trim(),
    note: els.releaseNote.value.trim(),
  };
  if (release.planId) {
    // Een bestaande release houdt zijn nummers; die beheer je op de kaart.
    body.release_id = release.planId;
    return body;
  }
  if (release.albumId) {
    body.album_id = release.albumId;
    return body;
  }
  if (!ids.length) {
    els.releaseError.textContent = "Tick the projects you want to release first.";
    els.releaseError.hidden = false;
    return null;
  }
  body.project_ids = ids;
  return body;
}

async function saveReleasePlan() {
  const body = releaseFormValues();
  if (!body) return null;
  els.releaseSave.disabled = true;
  try {
    const data = await api(release.planId ? `/api/release/agenda/${release.planId}` : "/api/release/agenda", {
      method: release.planId ? "PATCH" : "POST",
      body,
    });
    release.planId = Number(data.id);
    toast("Release saved to the agenda");
    if (state.view === "releases") loadReleases();
    return data;
  } catch (error) {
    els.releaseError.textContent = error.message;
    els.releaseError.hidden = false;
    return null;
  } finally {
    els.releaseSave.disabled = false;
  }
}

async function submitRelease(event) {
  event.preventDefault();
  const body = releaseFormValues();
  if (!body) return;
  els.releaseExport.disabled = true;
  try {
    const data = await api("/api/release/export", {
      method: "POST",
      body: {
        ...body,
        copy_audio: Boolean(els.releaseCopyAudio.checked),
      },
    });
    els.releaseDialog.close();
    const count = Number(data.count) || 0;
    const copied = Number(data.copied) || 0;
    const noRender = Number(data.without_render) || 0;
    const removed = Number(data.removed_audio) || 0;
    const failed = (data.audio_errors || []).length;
    let message = `${count} project${count === 1 ? "" : "s"} written to ${data.folder}`;
    if (copied) message += ` · ${copied} track${copied === 1 ? "" : "s"} copied`;
    if (removed) message += ` · ${removed} old cop${removed === 1 ? "y" : "ies"} removed`;
    if (noRender) message += ` · ${noRender} without a render`;
    toast(message, failed ? "error" : "");
    if (state.view === "releases") loadReleases();
    try {
      await api("/api/release/reveal", { method: "POST", body: { folder: data.folder } });
    } catch (error) {
      // The folder is a convenience; the export itself already succeeded.
    }
    if (data.distributor) {
      try {
        await api("/api/release/open", { method: "POST", body: { distributor: data.distributor.slug } });
      } catch (error) {
        toast(`Open ${data.distributor.name} at ${data.distributor.url}`, "error");
      }
    }
  } catch (error) {
    els.releaseError.textContent = error.message;
    els.releaseError.hidden = false;
  } finally {
    els.releaseExport.disabled = false;
  }
}

els.bulkFav.addEventListener("click", applyBulkFavorite);
els.bulkRelease.addEventListener("click", () => openReleaseDialog());
els.releaseSave.addEventListener("click", async () => {
  const saved = await saveReleasePlan();
  if (saved) els.releaseDialog.close();
});
els.releasesBack.addEventListener("click", () => goToView("all"));
/* Geen selectie: breng de gebruiker naar de lijst en laat zien waar je vinkt. */
let selectHintTimer = 0;
function hintSelectBoxes(tries = 12) {
  const shell = els.tableShell;
  if (!shell) return;
  shell.classList.add("select-hint");
  clearTimeout(selectHintTimer);
  selectHintTimer = setTimeout(() => shell.classList.remove("select-hint"), 2800);
  const first = shell.querySelector("tbody [data-select]");
  if (first) {
    // Naar de eerste rij, zodat de oplichtende vakjes meteen in beeld staan.
    first.closest("tr")?.scrollIntoView({ block: "center", behavior: "smooth" });
    return;
  }
  if (tries > 0) setTimeout(() => hintSelectBoxes(tries - 1), 150);
  else shell.classList.remove("select-hint");
}

document.querySelectorAll("[data-release-view]").forEach((button) => {
  button.addEventListener("click", () => setReleaseView(button.dataset.releaseView));
});
els.releaseExportAgenda.addEventListener("click", exportReleaseAgenda);
els.releaseRows.addEventListener("click", (event) => {
  const row = event.target.closest("[data-release-row]");
  if (!row) return;
  release.selectedId = Number(row.dataset.releaseRow);
  renderReleaseAgenda();
});
els.releaseWeeks.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-release-week]");
  if (!chip) return;
  const weeks = releaseAgendaWeeks();
  const week = weeks[Number(chip.dataset.releaseWeek)];
  if (!week || !week.items.length) return;
  release.selectedId = week.items[0].id;
  renderReleaseAgenda();
});
els.releaseNew.addEventListener("click", () => {
  if (![...state.selected].length) {
    goToView("all");
    hintSelectBoxes();
    toast("Tick the boxes in front of the finished tracks in the list — they light up now.", "error");
    return;
  }
  openReleaseDialog();
});
els.releasePrevMonth.addEventListener("click", () => shiftReleaseMonth(-1));
els.releaseNextMonth.addEventListener("click", () => shiftReleaseMonth(1));
els.releaseToday.addEventListener("click", resetReleaseMonth);
els.releaseCalendar.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-release-day]");
  if (!chip) return;
  const plan = release.plans.find((item) => Number(item.id) === Number(chip.dataset.releaseDay));
  if (plan) openReleaseDialog(plan);
});
els.releaseList.addEventListener("click", async (event) => {
  const card = event.target.closest("[data-release]");
  if (!card) return;
  const plan = release.plans.find((item) => Number(item.id) === Number(card.dataset.release));
  if (!plan) return;
  if (event.target.closest("[data-release-add]")) {
    openReleaseTrackDialog(plan);
    return;
  }
  if (event.target.closest("[data-release-album]")) {
    goToView("music");
    loadMusicPage(plan.album_id, undefined, "albums");
    return;
  }
  const move = event.target.closest("[data-item-move]");
  if (move) {
    const itemId = Number(move.closest("[data-item]").dataset.item);
    move.disabled = true;
    try {
      const updated = await api(`/api/release/agenda/${plan.id}/items/${itemId}`, {
        method: "PATCH",
        body: { delta: move.dataset.itemMove === "up" ? -1 : 1 },
      });
      replaceReleasePlan(updated);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      move.disabled = false;
    }
    return;
  }
  const removeItem = event.target.closest("[data-item-remove]");
  if (removeItem) {
    const itemId = Number(removeItem.closest("[data-item]").dataset.item);
    if (!window.confirm("Take this track off the release? The project and the audio stay where they are.")) return;
    try {
      const updated = await api(`/api/release/agenda/${plan.id}/items/${itemId}`, { method: "DELETE" });
      replaceReleasePlan(updated);
      toast("Track taken off the release");
    } catch (error) {
      toast(error.message, "error");
    }
    return;
  }
  const splitAdd = event.target.closest("[data-split-add]");
  if (splitAdd) {
    const list = splitAdd.closest(".release-splits").querySelector("[data-split-list]");
    list.insertAdjacentHTML("beforeend", releaseSplitRowHtml());
    list.lastElementChild.querySelector("[data-split-name]").focus();
    return;
  }
  const splitRemove = event.target.closest("[data-split-remove]");
  if (splitRemove) {
    splitRemove.closest(".release-split").remove();
    return;
  }
  const splitSave = event.target.closest("[data-split-save]");
  if (splitSave) {
    const itemId = Number(splitSave.closest("[data-item]").dataset.item);
    const list = splitSave.closest(".release-splits").querySelector("[data-split-list]");
    const splits = [...list.querySelectorAll(".release-split")].map((line) => ({
      name: line.querySelector("[data-split-name]").value.trim(),
      role: line.querySelector("[data-split-role]").value,
      share: line.querySelector("[data-split-share]").value || 0,
      status: line.querySelector("[data-split-state]").value,
    })).filter((split) => split.name);
    splitSave.disabled = true;
    try {
      const updated = await api(`/api/release/agenda/${plan.id}/items/${itemId}/splits`, {
        method: "POST",
        body: { splits },
      });
      replaceReleasePlan(updated);
      const item = (updated.items || []).find((entry) => Number(entry.id) === itemId);
      if (item && !item.share_ok) toast(item.share_warning, "error");
      else toast("Splits saved");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      splitSave.disabled = false;
    }
    return;
  }
  if (event.target.closest("[data-release-delete]")) {
    if (!window.confirm(`Delete the plan for “${plan.name}”? The projects and renders stay.`)) return;
    try {
      await api(`/api/release/agenda/${plan.id}`, { method: "DELETE" });
      toast("Release removed from the agenda");
      loadReleases();
    } catch (error) {
      toast(error.message, "error");
    }
    return;
  }
  const coverButton = event.target.closest("[data-release-cover], [data-release-cover-clear]");
  if (coverButton) {
    const clear = coverButton.hasAttribute("data-release-cover-clear");
    coverButton.disabled = true;
    try {
      const result = await api(`/api/release/agenda/${plan.id}/cover`, {
        method: "POST", body: clear ? { clear: true } : {},
      });
      if (!result.cancelled) {
        toast(clear ? "Cover removed from the release; the image stays." : "Cover added to the release.");
        loadReleases();
      }
    } catch (error) {
      toast(error.message, "error");
    } finally {
      coverButton.disabled = false;
    }
    return;
  }
  if (event.target.closest("[data-release-edit]") || event.target.closest("[data-release-export]")) {
    openReleaseDialog(plan);
  }
});
els.releaseList.addEventListener("change", async (event) => {
  const itemSelect = event.target.closest("[data-item-status]");
  if (itemSelect) {
    const item = itemSelect.closest("[data-item]");
    const card = itemSelect.closest("[data-release]");
    itemSelect.disabled = true;
    try {
      const updated = await api(
        `/api/release/agenda/${card.dataset.release}/items/${item.dataset.item}`,
        { method: "PATCH", body: { status: itemSelect.value } });
      replaceReleasePlan(updated);
    } catch (error) {
      toast(error.message, "error");
      itemSelect.disabled = false;
    }
    return;
  }
  const select = event.target.closest("[data-release-status]");
  if (!select) return;
  const card = select.closest("[data-release]");
  const plan = release.plans.find((item) => Number(item.id) === Number(card.dataset.release));
  if (!plan) return;
  try {
    await api(`/api/release/agenda/${plan.id}`, { method: "PATCH", body: { status: select.value } });
    toast("Release status updated");
  } catch (error) {
    toast(error.message, "error");
  }
  loadReleases();
});
els.releaseTrackClose.addEventListener("click", () => els.releaseTrackDialog.close());
els.projectReleaseClose.addEventListener("click", () => els.projectReleaseDialog.close());
els.projectReleaseCancel.addEventListener("click", () => els.projectReleaseDialog.close());
els.projectReleaseDialog.addEventListener("close", () => { projectReleaseTarget = null; });
els.projectReleaseSave.addEventListener("click", sendProjectToRelease);
els.projectReleasePlan.addEventListener("change", syncProjectReleaseStatus);
/* Nog geen release? Dan gaat dezelfde FLP mee naar de gewone release-dialoog. */
els.projectReleasePlanNew.addEventListener("click", () => {
  const item = projectReleaseTarget;
  projectReleaseTarget = null;
  els.projectReleaseDialog.close();
  if (item) openReleaseDialog(null, { ids: [item.id] });
});
els.releaseTrackSearch.addEventListener("input", () => {
  clearTimeout(releaseTrackTimer);
  releaseTrackTimer = setTimeout(() => runReleaseTrackSearch(els.releaseTrackSearch.value), 220);
});
els.releaseTrackResults.addEventListener("click", async (event) => {
  const song = event.target.closest("[data-release-add-song]");
  const project = event.target.closest("[data-release-add-project]");
  if (!song && !project) return;
  const button = song || project;
  const body = song
    ? { kind: "audio", track_id: Number(song.dataset.releaseAddSong) }
    : { kind: "project", project_id: Number(project.dataset.releaseAddProject) };
  button.disabled = true;
  try {
    const plan = await api(`/api/release/agenda/${release.trackPlanId}/items`, {
      method: "POST", body,
    });
    replaceReleasePlan(plan);
    toast("Added to the release");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
  }
});
els.releaseClose.addEventListener("click", () => els.releaseDialog.close());
els.releaseCancel.addEventListener("click", () => els.releaseDialog.close());
els.releaseForm.addEventListener("submit", submitRelease);
els.releaseDistributor.addEventListener("change", renderReleaseRules);
els.releaseDate.addEventListener("input", renderReleaseRules);
els.releaseDate.addEventListener("change", renderReleaseRules);
els.releaseBumaLink.addEventListener("click", async (event) => {
  event.preventDefault();
  try {
    await api("/api/release/open", { method: "POST", body: { distributor: "bumastemra" } });
  } catch (error) {
    toast(error.message, "error");
  }
});
els.bulkClear.addEventListener("click", clearSelection);

els.reviewBtn.addEventListener("click", () => {
  review.album = null;
  startReview();
});
els.reviewClose.addEventListener("click", closeReview);
els.reviewSkip.addEventListener("click", skipReview);
els.reviewSearch.addEventListener("input", () => {
  review.query = els.reviewSearch.value;
  review.index = 0;
  renderReview();
});
els.reviewKind.addEventListener("change", () => {
  review.kind = els.reviewKind.value;
  review.index = 0;
  renderReview();
});
els.reviewDate.addEventListener("change", () => {
  review.dateDays = Number(els.reviewDate.value) || 0;
  review.index = 0;
  renderReview();
});
function applyReviewBpm() {
  const min = Math.max(0, Math.min(300, Number(els.reviewBpmMin.value) || 0));
  const max = Math.max(min, Math.min(300, Number(els.reviewBpmMax.value) || 300));
  review.bpmMin = min;
  review.bpmMax = max;
  review.index = 0;
  renderReview();
}
els.reviewBpmMin.addEventListener("change", applyReviewBpm);
els.reviewBpmMax.addEventListener("change", applyReviewBpm);
els.reviewQuick.addEventListener("change", () => {
  review.quick = els.reviewQuick.checked;
  els.reviewBody.classList.toggle("quick", review.quick);
  renderReviewList();
});
els.reviewBody.addEventListener("click", (event) => {
  const categoryButton = event.target.closest("[data-review-category]");
  if (categoryButton) {
    const card = categoryButton.closest("[data-review-id]");
    const raw = categoryButton.dataset.reviewCategory;
    labelReview(raw ? Number(raw) : null, card ? Number(card.dataset.reviewId) : null);
    return;
  }
  const labelButton = event.target.closest("[data-review-label]");
  if (labelButton) {
    const card = labelButton.closest("[data-review-id]");
    labelReview(Number(labelButton.dataset.reviewLabel), card ? Number(card.dataset.reviewId) : null);
    return;
  }
  const action = event.target.closest("[data-review]");
  if (action) {
    const kind = action.dataset.review;
    if (kind === "play") toggleReviewAudio();
    else if (kind === "skip") skipReview();
    else if (kind === "mute") {
      const audio = $("reviewAudio");
      if (audio) {
        audio.muted = !audio.muted;
        syncReviewAudioUi(audio);
      }
    }
    else if (kind === "labels") toggleReviewCategory(action);
    else if (kind === "restart") restartReview();
    else if (kind === "clear-filters") clearReviewFilters();
    else if (kind === "clear-filter") clearReviewFilter();
    else if (kind === "details") openReviewDetails();
    else if (kind === "launch") launchReviewProject();
    else if (kind === "render") openRenderDialog(currentReviewItem());
    else if (kind === "close") closeReview();
    return;
  }
  if (event.target.closest("textarea, input, audio, .rh-note, .rh-track, .rh-category-picker")) return;
  const card = event.target.closest("[data-review-card]");
  if (card) selectReview(Number(card.dataset.reviewCard));
});
els.reviewBody.addEventListener("focusout", (event) => {
  const note = event.target.closest("[data-review-note]");
  if (note) saveReviewNote(note);
});
els.reviewBody.addEventListener("keydown", (event) => {
  const card = event.target.closest("[data-review-card]");
  if (!card || event.target !== card) return;
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    selectReview(Number(card.dataset.reviewCard));
  }
});
window.addEventListener("resize", scheduleInboxFit);
// De ruimte boven de inbox verandert als de melding bovenaan komt of gaat.
if (typeof ResizeObserver === "function") {
  const inboxFitObserver = new ResizeObserver(() => scheduleInboxFit());
  const layoutEl = document.querySelector(".layout") || document.body;
  if (layoutEl) inboxFitObserver.observe(layoutEl);
}
let reviewResizeTimer = null;
window.addEventListener("resize", () => {
  if (!review.open) return;
  clearTimeout(reviewResizeTimer);
  reviewResizeTimer = setTimeout(() => {
    for (const entry of reviewVisibleEntries()) {
      const canvas = els.reviewBody.querySelector(`[data-review-wave="${entry.item.id}"]`);
      if (canvas) drawReviewWave(canvas, entry.item);
    }
  }, 120);
});

els.empty.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  if (button.dataset.action === "open-settings") openSettings();
  if (button.dataset.action === "use-suggestion" && state.suggestion) {
    // Alleen de zoekwoorden vervangen; filters als bpm: of cat: blijven staan.
    const text = els.search.value;
    els.search.value = state.q && text.includes(state.q) ? text.replace(state.q, state.suggestion) : state.suggestion;
    els.search.dispatchEvent(new Event("input", { bubbles: true }));
    return;
  }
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
  const tabButton = event.target.closest("[data-drawer-tab]");
  if (tabButton) {
    showDrawerTab(tabButton.dataset.drawerTab);
    return;
  }
  const labelButton = event.target.closest("[data-set-label]");
  if (labelButton) {
    const raw = labelButton.dataset.setLabel;
    await setDrawerLabel(raw ? Number(raw) : null);
    return;
  }
  const engineButton = event.target.closest("[data-action='engine-render']");
  if (engineButton && state.drawerProject) {
    const options = {};
    if (engineButton.dataset.mixer !== undefined) options.mixer = engineButton.dataset.mixer === "1";
    if (engineButton.dataset.plugins !== undefined) options.plugins = engineButton.dataset.plugins === "1";
    if (engineButton.dataset.raw === "1") options.raw = true;
    if (engineButton.dataset.daw === "1") options.daw = true;
    // Een andere keuze is een andere render, ook als er al een is.
    await startEngineRender([state.drawerProject.id], true, options);
    return;
  }
  const noteButton = event.target.closest("[data-action='save-note']");
  if (noteButton && state.drawerProject) {
    const input = els.drawerBody.querySelector("[data-project-note]");
    noteButton.disabled = true;
    try {
      const result = await api(`/api/projects/${state.drawerProject.id}/note`, {
        method: "POST", body: { body: input ? input.value : "" },
      });
      state.drawerProject.note = result;
      const saved = els.drawerBody.querySelector("[data-note-saved]");
      if (saved) saved.textContent = result.body ? "Saved" : "";
      toast(result.body ? "Note saved." : "Note removed.");
    } catch (error) {
      toast(error.message, "error");
    } finally {
      noteButton.disabled = false;
    }
    return;
  }
  const tagsButton = event.target.closest("[data-action='save-tags']");
  if (tagsButton && state.drawerProject) {
    const input = els.drawerBody.querySelector("[data-project-tags]");
    const tags = (input ? input.value : "").split(",").map((tag) => tag.trim()).filter(Boolean);
    tagsButton.disabled = true;
    try {
      const result = await api(`/api/projects/${state.drawerProject.id}/tags`, {
        method: "POST", body: { tags },
      });
      state.drawerProject.tags = result.tags;
      if (input) input.value = result.tags.join(", ");
      toast(result.tags.length ? "Tags saved." : "Tags removed.");
      updateCounts();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      tagsButton.disabled = false;
    }
    return;
  }
  const studioButton = event.target.closest("[data-action='studio']");
  if (studioButton && state.drawerProject) {
    openRenderStudio([state.drawerProject.id]);
    return;
  }
  const tracksButton = event.target.closest("[data-action='tracks']");
  if (tracksButton && state.drawerProject) {
    openTracksDialog(state.drawerProject);
    return;
  }
  const stemsButton = event.target.closest("[data-action='stems']");
  if (stemsButton && state.drawerProject) {
    if (!confirm("Write the stems for this project? Every mixer insert becomes a wet and a dry FLAC in the renders folder; that can take a while and a few hundred MB.")) return;
    stemsButton.disabled = true;
    try {
      engine.status = await api(`/api/projects/${state.drawerProject.id}/stems`, { method: "POST", body: {} });
      toast("Stems queued — the render bar shows the progress.");
      engine.open = true;
      renderEngineStatus();
      pollEngine();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      stemsButton.disabled = false;
    }
    return;
  }
  const sessionButton = event.target.closest("[data-action='session']");
  if (sessionButton && state.drawerProject) {
    sessionButton.disabled = true;
    try {
      const result = await api(`/api/projects/${state.drawerProject.id}/session`, { method: "POST", body: {} });
      toast(`Wrote session.rpp with ${result.tracks} track${result.tracks === 1 ? "" : "s"} next to the stems.`);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      sessionButton.disabled = false;
    }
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
  const revealPath = event.target.closest("[data-action='reveal-path']");
  if (revealPath) {
    const id = state.drawerId;
    if (!id) return;
    try {
      await api(`/api/projects/${id}/launch`, { method: "POST", body: { target: "reveal" } });
    } catch (error) {
      toast(error.message, "error");
    }
    return;
  }
  const copyButton = event.target.closest("[data-action='copy-path']");
  if (copyButton) {
    const path = els.drawerBody.querySelector(".detail-path [data-path-text]")?.textContent || "";
    try {
      await navigator.clipboard.writeText(path);
      toast("Path copied.");
    } catch {
      toast("Copying failed.", "error");
    }
    return;
  }
  if (event.target.closest("[data-key-select]")) return;  // een keuzelijst: de wijziging telt
  if (event.target.closest("[data-credit-add]")) {
    const list = els.drawerBody.querySelector("[data-credit-list]");
    if (list) {
      list.insertAdjacentHTML("beforeend", creditRowHtml({}));
      list.lastElementChild.querySelector("[data-credit-name]")?.focus();
    }
    return;
  }
  const creditRemove = event.target.closest("[data-credit-remove]");
  if (creditRemove) {
    creditRemove.closest("[data-credit-row]")?.remove();
    scheduleCreditSave();
    return;
  }
  const momentSeek = event.target.closest("[data-moment-seek]");
  if (momentSeek) {
    seekMoment(Number(momentSeek.dataset.momentSeek));
    return;
  }
  const momentRemove = event.target.closest("[data-moment-remove]");
  if (momentRemove) {
    await saveMoment({ remove: Number(momentRemove.dataset.momentRemove) });
    return;
  }
  if (event.target.closest("[data-moment-add]")) {
    await addMomentFromInput();
    return;
  }
  if (event.target.closest("[data-action='choose-export']")) {
    openSettings("sharing", "exportDirInput");
    return;
  }
  const liveButton = event.target.closest("[data-action='live-share']");
  if (liveButton) {
    await shareProjectLive(liveButton);
    return;
  }
  const zipButton = event.target.closest("[data-action='zip']");
  if (zipButton) {
    await makeZip(zipButton);
    return;
  }
  const exportMenuButton = event.target.closest("[data-action='export-menu']");
  if (exportMenuButton) {
    const note = exportMenuButton.closest("[data-export-path]");
    const rect = exportMenuButton.getBoundingClientRect();
    openExportMenu(rect.left, rect.bottom + 4, note?.dataset.exportPath || "");
    return;
  }
  const openExportButton = event.target.closest("[data-action='open-export-folder']");
  if (openExportButton) {
    const note = openExportButton.closest("[data-export-path]");
    await revealExport(note?.dataset.exportPath || lastExportFor(state.drawerProject || {})?.path || "");
    return;
  }
  const transferButton = event.target.closest("[data-action='wetransfer']");
  if (transferButton) {
    await sendWithWeTransfer(transferButton);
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
els.drawerBody.addEventListener("change", async (event) => {
  const keySelect = event.target.closest("[data-key-select]");
  if (keySelect && state.drawerProject) {
    const id = state.drawerProject.id;
    try {
      const result = await api(`/api/projects/${id}/key`, { method: "POST", body: { key: keySelect.value } });
      state.drawerProject.musical_key = result.key || (keySelect.value ? keySelect.value : state.drawerProject.musical_key);
      state.drawerProject.key_checked = result.manual ? -1 : null;
      const item = state.items.find((entry) => entry.id === id);
      if (item) {
        item.musical_key = result.key || "";
        renderRows();
        setRowCursorById(id);
      }
      toast(result.key ? `Key: ${shortKey(result.key)}` : "Key: DAWScanner finds it in the render again.");
    } catch (error) {
      toast(error.message, "error");
    }
    return;
  }
  const box = event.target.closest("[data-zip-content]");
  if (!box || !state.drawerProject) return;
  setZipChoice(state.drawerProject, box.dataset.zipContent, box.checked);
});
els.drawerBody.addEventListener("input", (event) => {
  if (event.target.closest("[data-credit-row]")) scheduleCreditSave();
});
els.drawerBody.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && event.target.closest("[data-moment-input]")) {
    event.preventDefault();
    addMomentFromInput();
  }
});
els.drawerBody.addEventListener("contextmenu", (event) => {
  const note = event.target.closest("[data-export-path]");
  if (!note) return;
  event.preventDefault();
  openExportMenu(event.clientX, event.clientY, note.dataset.exportPath || "");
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
  try { event.dataTransfer.setData("text/plain", "dawscanner"); } catch { /* oudere browsers */ }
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
els.soundsScanBtn?.addEventListener("click", startSoundScan);
els.soundsBack?.addEventListener("click", () => {
  state.view = "all";
  state.page = 0;
  applyViewVisibility();
  updateCounts();
  loadProjects();
});
els.soundsList?.addEventListener("click", (event) => {
  const play = event.target.closest("[data-sound-play]");
  if (play) {
    playSrc(play.dataset.soundPlay, play.dataset.soundName || "sound");
    return;
  }
  const more = event.target.closest("[data-sound-more]");
  if (more) loadSoundMatches(more.dataset.soundMore, more);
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
els.maintenanceCheckBtn?.addEventListener("click", startMaintenance);
els.maintenanceBack?.addEventListener("click", () => {
  state.view = "all";
  state.page = 0;
  clearTimeout(state.maintenanceTimer);
  applyViewVisibility();
  updateCounts();
  loadProjects();
});
els.maintenancePage?.addEventListener("click", (event) => {
  if (event.target.closest("[data-maint-settings]")) {
    els.settingsBtn.click();
    return;
  }
  const goto = event.target.closest("[data-maint-goto]");
  if (goto) {
    goToView(goto.dataset.maintGoto);
    return;
  }
  const button = event.target.closest("[data-maint-action]");
  if (button) repairMaintenance(button.dataset.maintAction, button.dataset);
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
    els.renderLinkError.textContent = "Enter a path or choose a file.";
    els.renderLinkError.hidden = false;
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
  els.renderLinkError.hidden = true;
  try {
    const data = await api("/api/pick-file", { method: "POST", body: {} });
    if (data.path) els.renderPath.value = data.path;
  } catch (error) {
    els.renderLinkError.textContent = error.message;
    els.renderLinkError.hidden = false;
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
  const id = window.DAWScannerThemes.setSurface(chip.dataset.surfaceId);
  renderSurfaces();
  renderThemePreview();
  const match = window.DAWScannerThemes.SURFACES.find((item) => item.id === id);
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
    window.DAWScannerThemes.removeCustom(remove.dataset.themeRemove);
    renderThemes();
  }
});
els.compactIndexBtn.addEventListener("click", startCompactIndex);
els.exportBackupBtn.addEventListener("click", exportBackup);
els.supportReportBtn.addEventListener("click", saveSupportReport);
els.soundSettingsBtn.addEventListener("click", async () => {
  try {
    const data = await api("/api/system/sound-settings", { method: "POST", body: {} });
    if (!data.opened) toast("This computer has no sound settings I can open.", "error");
  } catch (error) {
    toast(error.message, "error");
  }
});

/* Een fout in de interface belandt in hetzelfde log als de server: in een
   venster-app is er geen console, en dan is dit het enige spoor. */
function reportClientError(message, stack) {
  if (!message) return;
  api("/api/client-log", {
    method: "POST",
    body: {
      message: String(message).slice(0, 300),
      stack: String(stack || "").slice(0, 2000),
      url: location.pathname,
    },
  }).catch(() => {});
}
window.addEventListener("error", (event) => {
  if (event && event.message) {
    reportClientError(event.message, event.error && event.error.stack);
  }
});
window.addEventListener("unhandledrejection", (event) => {
  const reason = event && event.reason;
  reportClientError(
    (reason && (reason.message || reason)) || "Unhandled promise rejection",
    reason && reason.stack,
  );
});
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
els.settingsBtn.addEventListener("click", () => openSettings());
els.receiveBtn?.addEventListener("click", () => receiveShared());
async function loadInstalledPlugins(refresh) {
  if (!els.pluginsSummary) return;
  els.pluginsSummary.textContent = refresh ? "Looking…" : els.pluginsSummary.textContent;
  try {
    const data = await api(`/api/plugins${refresh ? "?refresh=1" : ""}`);
    const total = data.plugins.length;
    els.pluginsSummary.textContent = (total
      ? `${total} plugin${total === 1 ? "" : "s"}: ${data.vst3} VST3 · ${data.au} Audio Unit${data.au === 1 ? "" : "s"}`
      : "No VST3 or Audio Unit plugins found in the plugin folders.")
      + (data.vst2 ? ` · ${data.vst2} VST2 (a render cannot load VST2; it uses the VST3 or AU of the same plugin)` : "");
    els.pluginsList.innerHTML = data.plugins.map((row) => `<li${row.problem ? ` class="plugin-problem" title="${esc(row.problem)}"` : ""}><span>${row.problem ? "⚠ " : ""}${esc(row.name)}</span>
      <span class="muted small">${esc([row.vendor, row.format.toUpperCase(), row.instrument ? "instrument" : "", row.problem ? "does not load outside its DAW" : ""].filter(Boolean).join(" · "))}</span></li>`).join("");
  } catch (error) {
    els.pluginsSummary.textContent = error.message;
  }
}
els.pluginsRefreshBtn.addEventListener("click", () => loadInstalledPlugins(true));

// De taal wisselt meteen, zonder op Bewaren te hoeven drukken.
els.languageInput.addEventListener("change", async () => {
  const lang = els.languageInput.value === "nl" ? "nl" : "en";
  state.language = lang;
  if (window.dawscannerI18n) window.dawscannerI18n.setLanguage(lang);
  try {
    await api("/api/settings", { method: "PUT", body: { language: lang } });
  } catch (error) {
    toast(error.message, "error");
  }
});

// Effectniveau staat per browser, net als het thema: het is een visuele
// voorkeur en hoeft niet naar de index of een andere machine.
els.effectsInput.addEventListener("change", () => {
  if (window.DAWScannerThemes) window.DAWScannerThemes.setEffects(els.effectsInput.value);
});
// De pagina "Gedeelde projecten" is uit de app; de bedrading ervan hangt aan
// elementen die er niet meer zijn, dus starten we hem alleen als hij bestaat.
if (els.sharedPage) initShared();
initMusic();
initWeTransferDialog();
document.addEventListener("input", (event) => {
  const field = event.target.closest?.("[data-zip-message]");
  if (field && state.drawerProject) state.zipMessage[state.drawerProject.id] = field.value;
});
els.settingsForm.addEventListener("submit", saveSettings);
els.settingsTabs.addEventListener("click", (event) => {
  const button = event.target.closest("[data-settings-tab]");
  if (button) selectSettingsTab(button.dataset.settingsTab);
});
els.settingsTabs.addEventListener("keydown", (event) => {
  const buttons = [...els.settingsTabs.querySelectorAll("[data-settings-tab]")];
  const index = buttons.indexOf(document.activeElement);
  if (index < 0) return;
  let next = null;
  if (event.key === "ArrowRight") next = buttons[(index + 1) % buttons.length];
  else if (event.key === "ArrowLeft") next = buttons[(index - 1 + buttons.length) % buttons.length];
  else if (event.key === "Home") next = buttons[0];
  else if (event.key === "End") next = buttons[buttons.length - 1];
  if (!next) return;
  event.preventDefault();
  selectSettingsTab(next.dataset.settingsTab);
  next.focus();
});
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
initFiltersToggle();
initColumnFit();
initEngine();
initRenderStudio();
updateThemeCount(themeCustomCount());

els.playerClose.addEventListener("click", closePlayer);
els.playerToggle.addEventListener("click", toggleMiniPlayer);
els.playerTrack.addEventListener("pointerdown", startMiniPlayerSeek);
els.playerTrack.addEventListener("keydown", onMiniPlayerKey);
for (const name of ["timeupdate", "loadedmetadata", "durationchange", "seeking", "seeked"]) {
  els.playerAudio.addEventListener(name, updateMiniPlayer);
}
els.playerAudio.addEventListener("play", () => {
  updateMiniPlayer();
  startMiniPlayerTicker();
});
els.playerAudio.addEventListener("pause", () => {
  updateMiniPlayer();
  stopMiniPlayerTicker();
});
els.playerAudio.addEventListener("ended", () => { closePlayer(); });

els.prevPage.addEventListener("click", () => {
  if (state.page > 0) { state.page -= 1; loadProjects(); }
});
els.nextPage.addEventListener("click", () => {
  state.page += 1;
  loadProjects();
});

els.dupBack?.addEventListener("click", leaveDuplicates);
els.dupPrev?.addEventListener("click", () => {
  if (state.dupPage > 0) { state.dupPage -= 1; loadDuplicates(); }
});
els.dupNext?.addEventListener("click", () => {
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
function toggleAlbumSingles() {
  state.albumSingles = !state.albumSingles;
  const button = document.getElementById("albumSingles");
  if (button) button.setAttribute("aria-pressed", String(state.albumSingles));
  state.albumPage = 0;
  loadAlbums();
}
document.getElementById("albumSingles")?.addEventListener("click", toggleAlbumSingles);
els.albumEmpty.addEventListener("click", (event) => {
  if (event.target.closest("[data-album-singles]")) toggleAlbumSingles();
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
els.dupGroups?.addEventListener("click", async (event) => {
  const trashButton = event.target.closest("[data-dup-trash]");
  if (trashButton) {
    const group = state.dupGroups[Number(trashButton.dataset.dupTrash)];
    if (!group || !group.copies.length) return;
    const count = group.copies.length;
    if (!confirm(`Move ${count} ${count === 1 ? "copy" : "copies"} to the trash? They stay there, with their original path in a manifest, until you delete them in the trash.`)) return;
    trashButton.disabled = true;
    try {
      const result = await api("/api/duplicates/trash", { method: "POST", body: { paths: group.copies.map((item) => item.path) } });
      toast(`${result.moved} ${result.moved === 1 ? "copy" : "copies"} moved to the trash.`);
      loadDuplicates();
      loadProjects();
      updateCounts();
    } catch (error) {
      toast(error.message, "error");
      trashButton.disabled = false;
    }
    return;
  }
  const row = event.target.closest("[data-open]");
  if (row) openDrawer(Number(row.dataset.open));
});
els.dupGroups?.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const row = event.target.closest("[data-open]");
  if (row) {
    event.preventDefault();
    openDrawer(Number(row.dataset.open));
  }
});

/* ------------------------------------------- snel werken in de lijst */
/* De rij onder de cursor (j/k, of de laatst aangeklikte) is "het project".
   Toetsen: spatie speelt, 1–9 geeft een label, 0 haalt het weg, f maakt
   favoriet, o opent in FL/Logic, r toont het in Finder/Verkenner. Rechtsklik
   geeft dezelfde dingen in een menu, dubbelklik opent in FL. */

function anyModalOpen() {
  return Boolean(document.querySelector("dialog[open]"));
}

function listShortcutsActive() {
  return !els.tableShell.hidden && !review.open;
}

function cursorRowItem() {
  const rows = [...els.rows.querySelectorAll("tr[data-id]")];
  const row = rows[rowCursor];
  const id = row ? Number(row.dataset.id) : state.drawerId;
  return id ? (state.items.find((entry) => entry.id === id) || null) : null;
}

function setRowCursorById(id) {
  const rows = [...els.rows.querySelectorAll("tr[data-id]")];
  const index = rows.findIndex((row) => Number(row.dataset.id) === id);
  if (index < 0) return;
  rowCursor = index;
  rows.forEach((row, i) => row.classList.toggle("cursor", i === index));
}

async function labelListItem(item, labelId, noUndo = false) {
  if (!item) return;
  const before = item.label_id ?? null;
  try {
    const result = await api(`/api/projects/${item.id}/label`, { method: "POST", body: { label_id: labelId } });
    item.label = result.label;
    item.label_id = labelId;
    if (state.drawerId === item.id) updateDrawerLabelChips(result.label);
    if (state.labelFilter) await loadProjects();
    else renderRows();
    setRowCursorById(item.id);
    await loadLabels();
    renderLabelbar();
    const text = result.label ? `Label: ${result.label.name}` : "Label cleared";
    if (noUndo || before === (labelId ?? null)) toast(text);
    else toastUndo(text, () => labelListItem(item, before, true));
  } catch (error) {
    toast(error.message, "error");
  }
}

async function revealListItem(item) {
  if (!item) return;
  try {
    await api(`/api/projects/${item.id}/launch`, { method: "POST", body: { target: "reveal" } });
  } catch (error) {
    toast(error.message, "error");
  }
}

async function wetransferListItem(item) {
  if (!item) return;
  await openDrawer(item.id);
  showDrawerTab("share");
  els.drawerBody.querySelector("[data-action='wetransfer']")?.click();
}

const rowMenu = { el: null, item: null };

function closeRowMenu() {
  if (rowMenu.el) rowMenu.el.hidden = true;
  rowMenu.item = null;
}

function rowMenuHtml(item) {
  const fl = item.kind !== "logic";
  const app = fl ? "FL Studio" : "Logic Pro";
  const noFl = engine.status && engine.status.fl_studio === null;
  const entry = (action, text, key = "", disabled = false) => `<button type="button" role="menuitem" data-row-menu="${action}"${disabled ? " disabled" : ""}><span>${esc(tr(text))}</span>${key ? `<kbd>${esc(key)}</kbd>` : ""}</button>`;
  const labels = state.labels.slice(0, 9).map((label, index) => `<button type="button" role="menuitem" class="row-menu-label${item.label_id === label.id ? " active" : ""}" data-row-label="${label.id}" style="--label-color:${label.color}" title="${esc(label.name)} (${index + 1})"><span class="label-dot"></span>${esc(label.name)}</button>`).join("");
  return `${entry("launch", `Open in ${app}`, "O")}
    ${entry("reveal", "Show in Finder / Explorer", "R")}
    ${entry("play", "Play", "Space")}
    ${item.preview_url ? entry("timeline", "Play the project's timeline") : ""}
    <div class="row-menu-sep"></div>
    <div class="row-menu-labels" role="group" aria-label="${esc(tr("Label"))}">${labels}<button type="button" role="menuitem" class="row-menu-label none" data-row-label="">${esc(tr("None"))}</button></div>
    ${entry("fav", item.favorite ? "Remove from favorites" : "Add to favorites", "F")}
    <div class="row-menu-sep"></div>
    ${fl ? entry("tracksfx", "Separate tracks · with effects", "", noFl) : ""}
    ${fl ? entry("instrumental", "Instrumental", "", noFl) : ""}
    ${fl ? entry("acapella", "Acapella", "", noFl) : ""}
    ${entry("studio", "Render studio…")}
    <div class="row-menu-sep"></div>
    ${entry("wetransfer", "Send with WeTransfer…")}
    ${entry("release", "To the release agenda…")}
    ${entry("copy", "Copy the path")}`;
}

function openRowMenu(x, y, item) {
  if (!rowMenu.el) {
    const el = document.createElement("div");
    el.className = "export-menu row-menu";
    el.setAttribute("role", "menu");
    el.hidden = true;
    el.addEventListener("click", async (event) => {
      const target = rowMenu.item;
      const labelButton = event.target.closest("[data-row-label]");
      const action = event.target.closest("[data-row-menu]")?.dataset.rowMenu;
      if (!target || (!labelButton && !action)) return;
      closeRowMenu();
      if (labelButton) {
        const raw = labelButton.dataset.rowLabel;
        await labelListItem(target, raw ? Number(raw) : null);
        return;
      }
      if (action === "launch") launchFromList(target);
      else if (action === "reveal") revealListItem(target);
      else if (action === "play") playListItem(target);
      else if (action === "timeline") toggleInlineFlp(target);
      else if (action === "fav") toggleFavorite(target.id);
      else if (["tracksfx", "instrumental", "acapella"].includes(action)) openRenderStudio([target.id], action);
      else if (action === "studio") openRenderStudio([target.id]);
      else if (action === "wetransfer") wetransferListItem(target);
      else if (action === "release") openProjectReleaseDialog(target);
      else if (action === "copy") {
        try {
          await navigator.clipboard.writeText(target.path);
          toast("Path copied.");
        } catch {
          toast("Copying failed.", "error");
        }
      }
    });
    document.body.appendChild(el);
    document.addEventListener("pointerdown", (event) => {
      if (rowMenu.el && !rowMenu.el.hidden && !rowMenu.el.contains(event.target)) closeRowMenu();
    }, true);
    window.addEventListener("blur", closeRowMenu);
    document.addEventListener("scroll", closeRowMenu, true);
    rowMenu.el = el;
  }
  const el = rowMenu.el;
  rowMenu.item = item;
  el.innerHTML = rowMenuHtml(item);
  if (window.dawscannerI18n) window.dawscannerI18n.translate(el);
  el.hidden = false;
  el.style.left = "0px";
  el.style.top = "0px";
  const rect = el.getBoundingClientRect();
  el.style.left = `${Math.max(8, Math.min(x, window.innerWidth - rect.width - 8))}px`;
  el.style.top = `${Math.max(8, Math.min(y, window.innerHeight - rect.height - 8))}px`;
  el.querySelector("button:not([disabled])")?.focus();
}

els.rows.addEventListener("contextmenu", (event) => {
  const row = event.target.closest("tr[data-id]");
  if (!row) return;
  const item = state.items.find((entry) => entry.id === Number(row.dataset.id));
  if (!item) return;
  event.preventDefault();
  setRowCursorById(item.id);
  openRowMenu(event.clientX, event.clientY, item);
});

els.rows.addEventListener("dblclick", (event) => {
  if (event.target.closest("[data-action], [data-select], input, button, a")) return;
  const row = event.target.closest("tr[data-id]");
  const item = row && state.items.find((entry) => entry.id === Number(row.dataset.id));
  if (!item) return;
  launchFromList(item);
  // De eerste klik van de dubbelklik opende het paneel; dat hoeft niet als FL opent.
  setTimeout(() => { if (state.drawerId === item.id) closeDrawer(); }, 350);
});

// Een klik op een rij zet ook de cursor daar, zodat de toetsen daarna op dat project werken.
els.rows.addEventListener("click", (event) => {
  const row = event.target.closest("tr[data-id]");
  if (row) setRowCursorById(Number(row.dataset.id));
}, true);

document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && !event.shiftKey && event.key.toLowerCase() === "z") {
    const active = document.activeElement;
    if (active && (active.tagName === "INPUT" || active.tagName === "TEXTAREA" || active.isContentEditable)) return;
    if (undo.run && Date.now() <= undo.until) {
      event.preventDefault();
      runUndo();
    }
  }
});

function handleListShortcut(event) {
  if (!listShortcutsActive() || event.ctrlKey || event.metaKey || event.altKey) return false;
  if (rowMenu.el && !rowMenu.el.hidden) {
    if (event.key === "Escape") {
      closeRowMenu();
      return true;
    }
    return false;
  }
  const key = event.key;
  // Spatie op een knop met focus blijft die knop indrukken.
  if (key === " " && document.activeElement && /^(BUTTON|A|SUMMARY)$/.test(document.activeElement.tagName)) return false;
  if (!(key === " " || /^[0-9]$/.test(key) || ["f", "F", "o", "O", "r", "R"].includes(key))) return false;
  const item = cursorRowItem();
  if (!item) return false;
  event.preventDefault();
  if (key === " ") playListItem(item);
  else if (key === "0") labelListItem(item, null);
  else if (/^[1-9]$/.test(key)) {
    const label = state.labels[Number(key) - 1];
    if (label) labelListItem(item, label.id);
  } else if (key === "f" || key === "F") toggleFavorite(item.id);
  else if (key === "o" || key === "O") launchFromList(item);
  else if (key === "r" || key === "R") revealListItem(item);
  return true;
}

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
          review.index = 0;
          renderReview();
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
      if (relax.project && relax.project.kind === "logic" && songPlayer.projectId !== relax.project.id) {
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
      stopRelax("Stopped. Press Start shuffle to begin again.");
      return;
    }
  }
  if (!typing && !anyModalOpen() && !document.querySelector(".tour-layer:not([hidden])") && handleListShortcut(event)) return;
  if (event.key === "/" && !typing && !els.settingsDialog.open && !els.browserDialog.open
      && !els.columnsDialog.open && !els.labelsDialog.open && !els.triageDialog.open
      && !els.renderDialog.open) {
    event.preventDefault();
    openPalette();
  }
  const anyDialogOpen = els.settingsDialog.open || els.browserDialog.open || els.columnsDialog.open
    || els.labelsDialog.open || els.triageDialog.open || els.renderDialog.open;
  const tourOpen = Boolean(document.querySelector(".tour-layer:not([hidden])"));
  if ((event.key === "j" || event.key === "k") && !typing && !anyDialogOpen && !tourOpen) {
    event.preventDefault();
    moveRowCursor(event.key === "j" ? 1 : -1);
  }
  if (event.key === "Enter" && !typing && !anyDialogOpen && !tourOpen && rowCursor >= 0) {
    event.preventDefault();
    openRowCursor();
  }
  if (event.key === "Escape") {
    if (document.activeElement === els.search && els.search.value) {
      els.clearSearch.click();
      return;
    }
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

function loadListState() {
  try {
    const raw = localStorage.getItem(LIST_KEY);
    const value = raw ? JSON.parse(raw) : null;
    return value && typeof value === "object" ? value : null;
  } catch {
    return null;
  }
}

function saveListState() {
  try {
    localStorage.setItem(LIST_KEY, JSON.stringify({
      view: state.view === "review" ? review.scope : state.view,
      sort: state.sort, sortDir: state.sortDir, q: state.q, page: state.page,
    }));
  } catch {
    /* opslag geblokkeerd: de stand geldt dan alleen deze sessie */
  }
}

function restoreListState() {
  const saved = loadListState();
  if (!saved) return;
  const views = new Set([...document.querySelectorAll("[data-view]")].map((button) => button.dataset.view));
  // De review is een werkplek, geen beginpunt: hij opent nooit vanzelf.
  if (typeof saved.view === "string" && saved.view !== "review" && views.has(saved.view)) {
    state.view = saved.view;
  }
  if (typeof saved.sort === "string" && [...els.sort.options].some((option) => option.value === saved.sort)) {
    state.sort = saved.sort;
    els.sort.value = saved.sort;
  }
  if (saved.sortDir === "asc" || saved.sortDir === "desc") state.sortDir = saved.sortDir;
  if (typeof saved.q === "string") {
    state.q = saved.q;
    els.search.value = saved.q;
    els.clearSearch.hidden = !saved.q;
  }
  if (Number.isInteger(saved.page) && saved.page >= 0) state.page = saved.page;
}

/* ----------------------------------------------------------------- init */

async function init() {
  els.loading.hidden = false;
  els.empty.hidden = true;
  restoreListState();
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
  const boot = window.dawscannerBoot;
  if (boot && boot.shouldShow()) {
    // Het welkomstscherm is de startpagina, ook als de mappen al staan.
    boot.show();
  } else if (!state.onboarded) {
    openSetup();
  } else if (!state.tourDone) {
    setTimeout(() => window.scannerGuide.onboard(), 600);
  }
  await Promise.all([loadFacets(), loadLabels(), loadProjects()]);
  if (state.scan && state.scan.running) {
    schedulePoll();
  }
}

init();


/* ------------------------------------------------- vast of scrollend */
const LAYOUT_KEY = "dawscanner.layout";

function layoutMode() {
  try {
    return localStorage.getItem(LAYOUT_KEY) === "fixed" ? "fixed" : "scroll";
  } catch {
    return "scroll";
  }
}

function applyLayout(mode) {
  const next = mode === "fixed" ? "fixed" : "scroll";
  document.documentElement.dataset.layout = next;
  for (const button of document.querySelectorAll("[data-layout-mode]")) {
    const active = button.dataset.layoutMode === next;
    button.setAttribute("aria-pressed", String(active));
    button.classList.toggle("active", active);
  }
  try {
    localStorage.setItem(LAYOUT_KEY, next);
  } catch {
    /* privé-modus: de keuze geldt dan alleen voor deze pagina */
  }
}

applyLayout(layoutMode());

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-layout-mode]");
  if (!button) return;
  applyLayout(button.dataset.layoutMode);
});

/* De vaste hoogte van de renderstudio volgt de echte bovenkant van de pagina:
   de bovenbalk kan wikkelen en er kan een scanbalk boven de pagina staan. */
function syncStudioLayout() {
  const bar = document.querySelector(".topbar");
  document.documentElement.style.setProperty("--topbar-h", `${Math.round(bar ? bar.getBoundingClientRect().height : 56)}px`);
  const page = document.getElementById("renderPage");
  if (!page || page.hidden) return;
  const top = Math.round(page.getBoundingClientRect().top);
  if (top > 0) document.documentElement.style.setProperty("--render-page-h", `${Math.max(280, Math.round(window.innerHeight - top - 18))}px`);
}
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", syncStudioLayout);
} else {
  syncStudioLayout();
}
window.addEventListener("resize", syncStudioLayout);
if (window.ResizeObserver) {
  const studioObserver = new ResizeObserver(() => syncStudioLayout());
  for (const el of document.querySelectorAll(".topbar, .scanbar, #renderPage")) studioObserver.observe(el);
}

/* De navigatie onderin is één horizontale rij: het muiswiel scrolt hem opzij. */
const dockScroll = document.querySelector(".side-scroll");
const dockShell = document.getElementById("sideScrollShell");
const dockPrev = document.getElementById("sideScrollPrev");
const dockNext = document.getElementById("sideScrollNext");

function syncDockScroll() {
  if (!dockScroll) return;
  const max = dockScroll.scrollWidth - dockScroll.clientWidth;
  const more = max > 2 && dockScroll.scrollLeft < max - 2;
  const back = dockScroll.scrollLeft > 2;
  if (dockPrev) dockPrev.hidden = !back;
  if (dockNext) dockNext.hidden = !more;
  dockShell?.classList.toggle("has-more", more);
  dockShell?.classList.toggle("has-back", back);
}

if (dockScroll) {
  dockScroll.addEventListener("wheel", (event) => {
    if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
    if (dockScroll.scrollWidth <= dockScroll.clientWidth) return;
    event.preventDefault();
    dockScroll.scrollLeft += event.deltaY;
  }, { passive: false });

  const step = (direction) => dockScroll.scrollBy({
    left: direction * Math.max(240, Math.round(dockScroll.clientWidth * 0.7)),
    behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
  });
  dockPrev?.addEventListener("click", () => step(-1));
  dockNext?.addEventListener("click", () => step(1));
  dockScroll.addEventListener("scroll", syncDockScroll, { passive: true });
  window.addEventListener("resize", syncDockScroll);
  syncDockScroll();
}
