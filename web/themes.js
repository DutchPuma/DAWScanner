/* Thema's voor DAWScanner.
 *
 * Een thema is maar drie dingen: een tint (hue), een modus (donker of licht)
 * en een naam. Alle kleuren komen uit `palette()`, zodat een gegenereerd thema
 * net zo compleet is als een ingebouwd thema: achtergrond, panelen, randen,
 * tekst, accent, waarschuwingen en de gekleurde badges.
 *
 * De keuze staat in localStorage; `boot()` zet de variabelen op :root nog vóór
 * de eerste tekening, zodat je geen flits van het standaardthema ziet.
 */
(function () {
  const ACTIVE_KEY = "dawscanner.theme";
  const CUSTOM_KEY = "dawscanner.themes";
  const SURFACE_KEY = "dawscanner.surface";
  const EFFECTS_KEY = "dawscanner.effects";
  const DEFAULT_THEME = "soundcore";
  const DEFAULT_SURFACE = "core";

  // Het eerste thema is precies de kleuren die de app altijd had; de rest
  // komt uit de generator.
  const MIDDERNACHT = {
    "--bg": "#0d1015",
    "--bg-rgb": "13, 16, 21",
    "--bg-soft": "#11151c",
    "--panel": "#141922",
    "--panel-2": "#1a212c",
    "--panel-3": "#202936",
    "--line": "#232c3a",
    "--line-soft": "#1c2430",
    "--line-strong": "#33415a",
    "--text": "#e8edf6",
    "--text-soft": "#b9c4d6",
    "--muted": "#9ba7ba",
    "--muted-2": "#8592a7",
    "--accent": "#ff9f1c",
    "--accent-rgb": "255, 159, 28",
    "--accent-2": "#ffb43c",
    "--accent-3": "#f27c0c",
    "--accent-text": "#ffd08a",
    "--accent-ink": "#221302",
    "--accent-soft": "rgba(255, 159, 28, 0.12)",
    "--accent-line": "rgba(255, 159, 28, 0.45)",
    "--red": "#ff6470",
    "--red-rgb": "255, 100, 112",
    "--red-2": "#ff4050",
    "--red-text": "#ffc2c7",
    "--red-soft": "rgba(255, 100, 112, 0.12)",
    "--green": "#3dd6a3",
    "--green-rgb": "61, 214, 163",
    "--green-soft": "rgba(61, 214, 163, 0.12)",
    "--blue": "#76a7ff",
    "--blue-rgb": "118, 167, 255",
    "--blue-text": "#d3e2ff",
    "--violet": "#b9a6ff",
    "--violet-rgb": "185, 166, 255",
    "--shadow": "0 18px 50px rgba(0, 0, 0, 0.45)",
  };

  /* De vaste bibliotheek. `hue` is de tint van het oppervlak, `accent` de tint
   * van de accentkleur als die een andere mag zijn — een zwart thema met
   * elektrisch blauw, of een violet thema met cyaan. */
  const SOUND_CORE = {
    "--bg": "#050a12",
    "--bg-rgb": "5, 10, 18",
    "--bg-soft": "#081321",
    "--panel": "#0a1728",
    "--panel-2": "#0e2036",
    "--panel-3": "#142a46",
    "--line": "#1b3552",
    "--line-soft": "#132a43",
    "--line-strong": "#2b5275",
    "--text": "#eef6ff",
    "--text-soft": "#c5d9ea",
    "--muted": "#95aabd",
    "--muted-2": "#7e95aa",
    "--accent": "#66e3ff",
    "--accent-rgb": "102, 227, 255",
    "--accent-2": "#8aeaff",
    "--accent-3": "#35c8ee",
    "--accent-text": "#bff6ff",
    "--accent-ink": "#03121b",
    "--accent-soft": "rgba(102, 227, 255, 0.12)",
    "--accent-line": "rgba(102, 227, 255, 0.45)",
    "--red": "#ff6b7d",
    "--red-rgb": "255, 107, 125",
    "--red-2": "#ff4b62",
    "--red-text": "#ffc7d0",
    "--red-soft": "rgba(255, 107, 125, 0.12)",
    "--green": "#4ee0b0",
    "--green-rgb": "78, 224, 176",
    "--green-soft": "rgba(78, 224, 176, 0.12)",
    "--blue": "#76a7ff",
    "--blue-rgb": "118, 167, 255",
    "--blue-text": "#d3e2ff",
    "--violet": "#9b8cff",
    "--violet-rgb": "155, 140, 255",
    "--shadow": "0 18px 50px rgba(0, 0, 0, 0.5)",
  };

  const BUILTIN = [
    { id: "systeem", name: "System", hue: 212, mode: "dark", system: true },
    { id: "soundcore", name: "Sound Core", hue: 205, mode: "dark", vars: SOUND_CORE },
    { id: "middernacht", name: "Midnight", hue: 32, mode: "dark", vars: MIDDERNACHT },
    { id: "studio", name: "Studio", hue: 212, mode: "dark" },
    { id: "mint", name: "Mint", hue: 162, mode: "dark" },
    { id: "magenta", name: "Magenta", hue: 312, mode: "dark" },
    { id: "papier", name: "Paper", hue: 34, mode: "light" },
    { id: "daglicht", name: "Daylight", hue: 214, mode: "light" },

    /* Blauw en wit. */
    { id: "hemel", name: "Sky", hue: 202, mode: "light", accent: 205 },
    { id: "wolk", name: "Cloud", hue: 208, mode: "light", accent: 212 },
    { id: "ijs", name: "Ice", hue: 188, mode: "light", accent: 195 },
    { id: "kobalt", name: "Cobalt", hue: 224, mode: "dark", accent: 218 },
    { id: "elektrisch", name: "Electric Blue", hue: 216, mode: "dark", accent: 196 },

    /* Roze en warm. */
    { id: "hotpink", name: "Hot Pink", hue: 330, mode: "dark", accent: 328 },
    { id: "bubblegum", name: "Bubblegum", hue: 338, mode: "light", accent: 332 },
    { id: "rozenwater", name: "Rosewater", hue: 348, mode: "light", accent: 344 },
    { id: "zonsondergang", name: "Sunset", hue: 14, mode: "dark", accent: 28 },
    { id: "amber", name: "Amber", hue: 40, mode: "dark", accent: 34 },
    { id: "oranje", name: "Orange", hue: 24, mode: "dark", accent: 22 },
    { id: "koffie", name: "Coffee", hue: 26, mode: "light", accent: 22 },
    { id: "zand", name: "Sand", hue: 44, mode: "light", accent: 38 },

    /* Donker. */
    { id: "middernachtzwart", name: "Midnight Black", hue: 222, mode: "dark", accent: 222 },
    { id: "staal", name: "Steel", hue: 208, mode: "dark", accent: 204 },
    { id: "bos", name: "Forest", hue: 140, mode: "dark", accent: 146 },
    { id: "terminaal", name: "Terminal", hue: 118, mode: "dark", accent: 128 },
    { id: "limoen", name: "Lime", hue: 82, mode: "dark", accent: 90 },
    { id: "bloedmaan", name: "Blood Moon", hue: 356, mode: "dark", accent: 356 },
    { id: "ultraviolet", name: "Ultraviolet", hue: 272, mode: "dark", accent: 280 },
    { id: "cyber", name: "Cyberpunk", hue: 292, mode: "dark", accent: 190 },

    /* Licht. */
    { id: "lavendel", name: "Lavender", hue: 262, mode: "light", accent: 266 },
    { id: "zeegroen", name: "Seafoam", hue: 168, mode: "light", accent: 172 },
    { id: "matcha", name: "Matcha", hue: 96, mode: "light", accent: 104 },
  ];

  /* Oppervlaktestijlen staan los van het thema: je kiest een tint en een
   * materiaal. `vlak` is de app zoals hij altijd was. */
  const SURFACES = [
    { id: "core", name: "Core", hint: "The first-start look: a deep grid, glass and cyan glow." },
    { id: "vlak", name: "Standard", hint: "Solid panels with a soft edge." },
    { id: "glas", name: "Glass", hint: "Translucent panels with blur; the colour cloud behind the app shows through." },
    { id: "neon", name: "Neon", hint: "Accent glow along edges, buttons and the active row." },
    { id: "mat", name: "Matte", hint: "Flat and quiet: no shadow, no gloss, just edges." },
    { id: "zacht", name: "Soft", hint: "Wide round corners and one broad, quiet shadow. Buttons become pills." },
    { id: "raster", name: "Grid", hint: "A faint technical grid behind square, hairline panels." },
    { id: "papier", name: "Paper", hint: "Dry and flat, with a fine grain and a hairline edge." },
    { id: "metaal", name: "Metal", hint: "Brushed panels with a bright top edge and a deep shadow." },
    { id: "diep", name: "Deep", hint: "Everything sinks into the background: dark panels, one vignette." },
    { id: "brutaal", name: "Brutal", hint: "Thick borders and a hard offset shadow. Nothing is rounded." },
  ];

  function surfaceId(value) {
    return SURFACES.some((item) => item.id === value) ? value : DEFAULT_SURFACE;
  }

  function surface() {
    try {
      return surfaceId(window.localStorage.getItem(SURFACE_KEY));
    } catch {
      return DEFAULT_SURFACE;
    }
  }

  // Spiegel van de <option>-waarden in index.html: hier alleen om een
  // opgeslagen of programmatische waarde te valideren.
  const EFFECTS = ["full", "reduced", "off"];

  function effectsId(value) {
    return EFFECTS.includes(value) ? value : "full";
  }

  function effects() {
    try {
      const stored = window.localStorage.getItem(EFFECTS_KEY);
      if (stored) return effectsId(stored);
    } catch {
      /* opslag geblokkeerd: respecteer nog steeds de systeemstand */
    }
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "reduced" : "full";
  }

  function setEffects(value) {
    const clean = effectsId(value);
    try {
      window.localStorage.setItem(EFFECTS_KEY, clean);
    } catch {
      /* opslag geblokkeerd: geldt alleen deze sessie */
    }
    document.documentElement.dataset.effects = clean;
    return clean;
  }

  /* Glas maakt de panelen van het thema zelf doorschijnend. Zo houdt elk thema
   * zijn eigen tint — ook Middernacht, dat niet uit de generator komt — en
   * blijft de tekst leesbaar: de panelen zijn transparant, niet weg. */
  const GLASS_ALPHA = {
    "--panel": 0.62,
    "--panel-2": 0.7,
    "--panel-3": 0.8,
    "--bg-soft": 0.6,
    "--line": 0.75,
    "--line-soft": 0.6,
    "--line-strong": 0.85,
  };

  function withAlpha(color, alpha) {
    const match = /^#([0-9a-f]{6})$/i.exec(String(color).trim());
    if (!match) return color;
    const n = parseInt(match[1], 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
  }

  function glassVars(base) {
    const vars = {};
    for (const [name, alpha] of Object.entries(GLASS_ALPHA)) {
      vars[name] = withAlpha(base[name], alpha);
    }
    return vars;
  }

  function varsFor(theme, surfaceOverride) {
    const material = surfaceOverride || surface();
    const vars = { ...(theme.vars || palette(theme.hue, theme.mode, theme.accent)) };
    if (material === "glas") Object.assign(vars, glassVars(vars));
    if (material === "mat") vars["--shadow"] = "none";
    if (material === "neon") {
      vars["--shadow"] = "0 0 0 1px rgba(var(--accent-rgb), 0.16), 0 20px 50px rgba(0, 0, 0, 0.5)";
    }
    return vars;
  }

  function hslToRgb(h, s, l) {
    const hue = ((h % 360) + 360) % 360;
    const sat = Math.min(1, Math.max(0, s / 100));
    const light = Math.min(1, Math.max(0, l / 100));
    const c = (1 - Math.abs(2 * light - 1)) * sat;
    const x = c * (1 - Math.abs(((hue / 60) % 2) - 1));
    const m = light - c / 2;
    let rgb;
    if (hue < 60) rgb = [c, x, 0];
    else if (hue < 120) rgb = [x, c, 0];
    else if (hue < 180) rgb = [0, c, x];
    else if (hue < 240) rgb = [0, x, c];
    else if (hue < 300) rgb = [x, 0, c];
    else rgb = [c, 0, x];
    return rgb.map((value) => Math.round((value + m) * 255));
  }

  function hex(h, s, l) {
    return "#" + hslToRgb(h, s, l).map((v) => v.toString(16).padStart(2, "0")).join("");
  }

  function triple(h, s, l) {
    return hslToRgb(h, s, l).join(", ");
  }

  /* Een volledige set CSS-variabelen voor één tint en modus. */
  function palette(hue, mode, accentHue) {
    const dark = mode !== "light";
    const h = ((hue % 360) + 360) % 360;
    // Zonder eigen opgave is het accent de eigen tint; met `accent` haalt een
    // thema zijn accent uit een andere tint (zwart met elektrisch blauw).
    const a = Number.isFinite(Number(accentHue))
      ? ((Math.round(Number(accentHue)) % 360) + 360) % 360
      : h;
    if (dark) {
      const accent = hex(a, 92, 58);
      return {
        "--bg": hex(h, 24, 6),
        "--bg-rgb": triple(h, 24, 6),
        "--bg-soft": hex(h, 22, 9),
        "--panel": hex(h, 20, 11),
        "--panel-2": hex(h, 19, 14),
        "--panel-3": hex(h, 18, 17),
        "--line": hex(h, 18, 21),
        "--line-soft": hex(h, 18, 17),
        "--line-strong": hex(h, 20, 29),
        "--text": hex(h, 16, 94),
        "--text-soft": hex(h, 14, 82),
        // Grijze tekst haalt zo op elke tint minstens 4,5:1 (WCAG AA).
        "--muted": hex(h, 12, 70),
        "--muted-2": hex(h, 10, 60),
        "--accent": accent,
        "--accent-rgb": triple(a, 92, 58),
        "--accent-2": hex(a, 92, 68),
        "--accent-3": hex(a, 88, 47),
        "--accent-text": hex(a, 90, 79),
        "--accent-ink": hex(a, 60, 8),
        "--accent-soft": `rgba(${triple(a, 92, 58)}, 0.12)`,
        "--accent-line": `rgba(${triple(a, 92, 58)}, 0.45)`,
        "--red": hex(355, 84, 68),
        "--red-rgb": triple(355, 84, 68),
        "--red-2": hex(355, 86, 56),
        "--red-text": hex(355, 90, 84),
        "--red-soft": `rgba(${triple(355, 84, 68)}, 0.12)`,
        "--green": hex(158, 64, 56),
        "--green-rgb": triple(158, 64, 56),
        "--green-soft": `rgba(${triple(158, 64, 56)}, 0.12)`,
        "--blue": hex(218, 96, 74),
        "--blue-rgb": triple(218, 96, 74),
        "--blue-text": hex(218, 100, 88),
        "--violet": hex(258, 96, 82),
        "--violet-rgb": triple(258, 96, 82),
        "--shadow": "0 18px 50px rgba(0, 0, 0, 0.5)",
        "--scheme": "dark",
      };
    }
    return {
      "--bg": hex(h, 26, 95),
      "--bg-rgb": triple(h, 26, 95),
      "--bg-soft": hex(h, 26, 98),
      "--panel": hex(h, 30, 99),
      "--panel-2": hex(h, 26, 96),
      "--panel-3": hex(h, 24, 92),
      "--line": hex(h, 18, 86),
      "--line-soft": hex(h, 18, 90),
      "--line-strong": hex(h, 18, 74),
      "--text": hex(h, 26, 14),
      "--text-soft": hex(h, 16, 30),
      // Grijze tekst haalt zo op elke tint minstens 4,5:1 (WCAG AA).
      "--muted": hex(h, 10, 36),
      "--muted-2": hex(h, 9, 39),
      // Op een lichte achtergrond moet het accent donker genoeg zijn om als
      // tekst te lezen; daarom zit het hier lager in helderheid dan in donker.
      "--accent": hex(a, 76, 38),
      "--accent-rgb": triple(a, 76, 38),
      "--accent-2": hex(a, 78, 46),
      "--accent-3": hex(a, 80, 30),
      "--accent-text": hex(a, 72, 30),
      "--accent-ink": hex(a, 90, 97),
      "--accent-soft": `rgba(${triple(a, 76, 38)}, 0.12)`,
      "--accent-line": `rgba(${triple(a, 76, 38)}, 0.4)`,
      "--red": hex(355, 68, 48),
      "--red-rgb": triple(355, 68, 48),
      "--red-2": hex(355, 72, 40),
      "--red-text": hex(355, 70, 34),
      "--red-soft": `rgba(${triple(355, 68, 48)}, 0.1)`,
      "--green": hex(160, 66, 32),
      "--green-rgb": triple(160, 66, 32),
      "--green-soft": `rgba(${triple(160, 66, 32)}, 0.1)`,
      "--blue": hex(218, 78, 48),
      "--blue-rgb": triple(218, 78, 48),
      "--blue-text": hex(218, 70, 32),
      "--violet": hex(258, 58, 52),
      "--violet-rgb": triple(258, 58, 52),
      "--shadow": "0 18px 40px rgba(20, 25, 40, 0.16)",
      "--scheme": "light",
    };
  }

  function isTheme(value) {
    return Boolean(value)
      && typeof value.name === "string"
      && Number.isFinite(Number(value.hue))
      && (value.mode === "dark" || value.mode === "light");
  }

  function systemMode() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  /* Een thema met `system: true` volgt de lichte of donkere stand van het
   * systeem; de opgeslagen keuze blijft "systeem", zodat hij bij de volgende
   * start opnieuw de dan geldende stand pakt. */
  function shown(theme) {
    return theme && theme.system ? { ...theme, mode: systemMode() } : theme;
  }

  function readJSON(key, fallback) {
    try {
      const raw = window.localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function writeJSON(key, value) {
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch {
      /* opslag geblokkeerd: het thema geldt dan alleen deze sessie */
    }
  }

  function custom() {
    const stored = readJSON(CUSTOM_KEY, []);
    return Array.isArray(stored) ? stored.filter(isTheme) : [];
  }

  function apply(theme) {
    const look = shown(theme);
    const vars = varsFor(look);
    const root = document.documentElement;
    for (const [name, value] of Object.entries(vars)) {
      if (name === "--scheme") continue;
      root.style.setProperty(name, value);
    }
    root.dataset.scheme = look.mode;
    root.dataset.theme = look.id || "eigen";
    root.dataset.surface = surface();
    root.dataset.effects = effects();
    writeJSON(ACTIVE_KEY, theme);
    return vars;
  }

  /* Wisselen van oppervlak herberekent de kleuren, want glas heeft andere
   * paneelwaarden dan vlak. */
  function setSurface(id) {
    const clean = surfaceId(id);
    try {
      window.localStorage.setItem(SURFACE_KEY, clean);
    } catch {
      /* opslag geblokkeerd: geldt alleen deze sessie */
    }
    apply(current());
    return clean;
  }

  function current() {
    const stored = readJSON(ACTIVE_KEY, null);
    if (isTheme(stored)) return stored;
    return BUILTIN.find((theme) => theme.id === DEFAULT_THEME) || BUILTIN[0];
  }

  function saveCustom(theme) {
    const id = theme.id || `eigen-${Date.now().toString(36)}`;
    const clean = { id, name: theme.name.trim() || "Custom theme", hue: Number(theme.hue), mode: theme.mode };
    const list = custom().filter((item) => item.id !== id);
    list.push(clean);
    writeJSON(CUSTOM_KEY, list);
    return clean;
  }

  function removeCustom(id) {
    const list = custom().filter((item) => item.id !== id);
    writeJSON(CUSTOM_KEY, list);
    const active = current();
    if (active && active.id === id) apply(BUILTIN.find((theme) => theme.id === DEFAULT_THEME) || BUILTIN[0]);
  }

  function list() {
    return [...BUILTIN, ...custom()];
  }

  function boot() {
    const theme = shown(current());
    const vars = varsFor(theme);
    const root = document.documentElement;
    for (const [name, value] of Object.entries(vars)) {
      if (name === "--scheme") continue;
      root.style.setProperty(name, value);
    }
    root.dataset.scheme = theme.mode;
    root.dataset.theme = theme.id || "eigen";
    root.dataset.surface = surface();
    root.dataset.effects = effects();
  }

  if (window.matchMedia) {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const follow = () => { if (current().system) apply(current()); };
    if (media.addEventListener) media.addEventListener("change", follow);
    else if (media.addListener) media.addListener(follow);
  }

  window.DAWScannerThemes = {
    BUILTIN,
    SURFACES,
    EFFECTS,
    surface,
    setSurface,
    effects,
    setEffects,
    boot,
    palette,
    varsFor,
    apply,
    current,
    list,
    saveCustom,
    removeCustom,
    isTheme,
  };

  boot();
})();
