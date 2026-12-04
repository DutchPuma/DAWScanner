/* Het startscherm: een HUD-dashboard dat de app bij elke start opent. Rond de
   draaiende scanner liggen vier panelen — bibliotheek, releaseagenda, review en
   albums — die elk naar hun eigen pagina springen. De cijfers komen uit dezelfde
   API als de rest van de app; de grafieken, de maandkalender en de klok lopen
   vanzelf door. Met het DS-logo in de bovenbalk of via Instellingen → Weergave →
   Welcome screen kom je er terug. */
"use strict";

(function () {
  const screen = document.getElementById("bootScreen");
  if (!screen) return;
  const start = document.getElementById("bootStart");
  const skip = document.getElementById("bootSkip");
  const dateEl = document.getElementById("bootDate");
  const timeEl = document.getElementById("bootTime");
  let lastFocus = null;
  let focusTimer = 0;
  let clockTimer = 0;
  let sparkTimer = 0;
  let backgroundObserver = null;
  const supportsInert = "inert" in HTMLElement.prototype;
  const inerted = new Set();
  const ariaHidden = new Map();

  function inertBackgroundChild(element) {
    // Het paginamenu hoort bij dit scherm: het ligt erboven en moet bruikbaar
    // blijven, ook al staat de rest van de app stil.
    if (element === screen || element.id === "navMenu" || element.tagName === "SCRIPT" || element.inert) return;
    if (supportsInert) {
      element.setAttribute("inert", "");
      inerted.add(element);
    } else if (!ariaHidden.has(element)) {
      // macOS 11 heeft nog geen inert; houd de achtergrond dan in ieder geval
      // buiten de accessibility tree. De focus-trap doet de rest.
      ariaHidden.set(element, element.getAttribute("aria-hidden"));
      element.setAttribute("aria-hidden", "true");
    }
  }

  function setBackgroundInert(value) {
    if (value) {
      for (const element of document.body.children) inertBackgroundChild(element);
      // Een toast of dialoog die tijdens het startscherm wordt toegevoegd,
      // hoort ook achter de inert-grens te vallen.
      if (backgroundObserver) backgroundObserver.disconnect();
      backgroundObserver = new MutationObserver((records) => {
        for (const record of records) {
          for (const node of record.addedNodes) {
            if (node.nodeType === Node.ELEMENT_NODE) inertBackgroundChild(node);
          }
        }
      });
      backgroundObserver.observe(document.body, { childList: true });
      return;
    }
    if (backgroundObserver) {
      backgroundObserver.disconnect();
      backgroundObserver = null;
    }
    for (const element of inerted) element.removeAttribute("inert");
    inerted.clear();
    for (const [element, value] of ariaHidden) {
      if (value === null) element.removeAttribute("aria-hidden");
      else element.setAttribute("aria-hidden", value);
    }
    ariaHidden.clear();
  }

  function canFocus(element) {
    if (!element || !element.isConnected || typeof element.focus !== "function" || element.tabIndex < 0) return false;
    if (element.disabled || element.closest("[aria-disabled='true']")) return false;
    if (element.getClientRects().length === 0 || getComputedStyle(element).visibility === "hidden") return false;
    if (element.closest("[inert]")) return false;
    return true;
  }

  function focusWhenVisible(element) {
    if (!canFocus(element)) return false;
    element.focus({ preventScroll: true });
    return document.activeElement === element;
  }

  function focusableControls() {
    return [...screen.querySelectorAll("button, [href], input, select, textarea, [tabindex]")]
      .filter(canFocus);
  }

  function focusAnyVisibleControl() {
    for (const element of document.querySelectorAll("button, [href], input, select, textarea, [tabindex]")) {
      if (element.closest("#bootScreen")) continue;
      if (focusWhenVisible(element)) return true;
    }
    return false;
  }

  /* ------------------------------------------------------------ de HUD-data */

  const numbers = new Intl.NumberFormat("en-US");
  const dateFormat = new Intl.DateTimeFormat("en-US", { weekday: "short", day: "2-digit", month: "short", year: "numeric" });
  const values = new Map();

  // De "Next"-kaart in de releaseagenda wisselt elke vijf minuten van
  // eerstvolgende afspraak, zodat meerdere releases en datums langskomen.
  const AGENDA_ROTATE_MS = 5 * 60 * 1000;
  let agendaTimer = 0;
  let agendaQueue = [];
  let agendaIndex = 0;
  let agendaSignature = "";

  function setValue(key, text) {
    values.set(key, text);
  }

  function paintValues() {
    for (const [key, text] of values) {
      for (const node of screen.querySelectorAll(`[data-boot-value="${key}"]`)) node.textContent = text;
    }
  }

  // De ringen zijn 2πr met r = 24: 151 omtrek, dus de offset bepaalt de boog.
  // Elke meter heeft zijn eigen cijfer: de index, de sterren en het reviewen.
  function setDial(name, percent) {
    const share = Math.max(0, Math.min(100, percent)) / 100;
    for (const dial of screen.querySelectorAll(`[data-boot-dial="${name}"]`)) {
      dial.style.strokeDashoffset = String(151 * (1 - share));
    }
  }

  function formatPercent(part, total) {
    if (!total) return 0;
    return Math.max(0, Math.min(100, Math.round((part / total) * 100)));
  }

  function updateClock() {
    const now = new Date();
    if (dateEl) dateEl.textContent = dateFormat.format(now).replace(/,/g, " ·").toUpperCase();
    if (timeEl) {
      timeEl.textContent = now.toLocaleTimeString("en-GB", { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
    }
  }

  async function readJson(url) {
    try {
      const response = await fetch(url, { headers: { Accept: "application/json" } });
      return response.ok ? await response.json() : null;
    } catch (error) {
      return null;
    }
  }

  async function loadHudData() {
    const [projects, favorites, state, agenda, albums, labels] = await Promise.all([
      readJson("/api/projects?page_size=1&dedupe=1"),
      readJson("/api/projects?page_size=1&favorite=1&dedupe=1"),
      readJson("/api/state"),
      readJson("/api/release/agenda"),
      readJson("/api/albums?page_size=4"),
      readJson("/api/labels"),
    ]);
    if (screen.hidden) return;

    const total = Number.isFinite(projects?.total) ? projects.total : 0;
    const starred = Number.isFinite(favorites?.total) ? favorites.total : 0;
    const scan = state?.scan || null;
    const seen = Number.isFinite(scan?.projects_seen) ? scan.projects_seen : 0;
    const planned = Number.isFinite(scan?.projects_total) ? scan.projects_total : 0;
    const scanning = Boolean(scan?.running);
    // Tijdens een scan telt de voortgang; daarbuiten is de index compleet.
    const indexed = scanning ? formatPercent(seen, planned) : 100;
    const starredShare = formatPercent(starred, total);

    setValue("projects", total ? numbers.format(total) : "0");
    setValue("favorites", numbers.format(starred));
    setValue("indexed", `${indexed}%`);
    setValue("favorite-share", `${starredShare}%`);
    setDial("indexed", indexed);
    setDial("favorites", starredShare);
    renderAgenda(Array.isArray(agenda?.items) ? agenda.items : []);
    renderReview(albums?.summary, labels);
    renderAlbum(albums?.summary, albums);
    paintValues();
  }

  /* ------------------------------------------------- releaseagenda in het klein */

  const dayLabel = new Intl.DateTimeFormat("en-US", { day: "2-digit", month: "short" });
  const isoDay = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

  /* De agenda als miniatuur: een maandkalender die elke release- en uploaddag
     markeert, met daarnaast de eerstvolgende afspraak. */
  function renderAgenda(plans) {
    const grid = screen.querySelector("[data-boot-agenda]");
    const today = new Date();
    const stamp = isoDay(today);
    const marks = new Map();
    const mark = (key, kind) => {
      if (!key) return;
      const kinds = new Set(marks.get(key) || []);
      kinds.add(kind);
      marks.set(key, [...kinds]);
    };
    for (const plan of plans) {
      mark(plan.deadline, "deadline");
      mark(plan.release_date, "release");
    }
    if (grid) {
      const offset = (new Date(today.getFullYear(), today.getMonth(), 1).getDay() + 6) % 7;
      const length = new Date(today.getFullYear(), today.getMonth() + 1, 0).getDate();
      const cells = [];
      for (let index = 0; index < Math.ceil((offset + length) / 7) * 7; index += 1) {
        const date = new Date(today.getFullYear(), today.getMonth(), 1 - offset + index);
        const key = isoDay(date);
        const classes = ["boot-day"];
        if (date.getMonth() !== today.getMonth()) classes.push("out");
        if (key === stamp) classes.push("today");
        for (const kind of marks.get(key) || []) classes.push(kind);
        const days = marks.get(key);
        const title = days ? `${dayLabel.format(date)}: ${days.join(", ")}` : dayLabel.format(date);
        cells.push(`<i class="${classes.join(" ")}" title="${title}">${date.getDate()}</i>`);
      }
      grid.innerHTML = cells.join("");
      const month = stamp.slice(0, 7);
      setValue("agenda-planned", numbers.format([...marks.keys()].filter((key) => key.startsWith(month)).length));
    }

    const upcoming = [];
    for (const plan of plans) {
      if (plan.deadline) upcoming.push({ day: plan.deadline, plan, kind: "Deadline" });
      if (plan.release_date) upcoming.push({ day: plan.release_date, plan, kind: "Release" });
    }
    upcoming.sort((a, b) => String(a.day).localeCompare(String(b.day)));
    agendaQueue = upcoming.filter((entry) => entry.day >= stamp);
    const signature = agendaQueue
      .map((entry) => `${entry.plan.id}:${entry.kind}:${entry.day}`)
      .join("|");
    // Een andere lijst (release erbij of voorbij) begint weer bij de eerste;
    // bij een gewone verversing blijft de kaart staan die je nu ziet.
    if (signature !== agendaSignature) {
      agendaSignature = signature;
      agendaIndex = 0;
    }
    if (agendaIndex >= agendaQueue.length) agendaIndex = 0;
    paintAgendaNext();
    if (agendaQueue.length > 1 && !agendaTimer) {
      agendaTimer = setInterval(rotateAgenda, AGENDA_ROTATE_MS);
    }
  }

  /* De eerstvolgende afspraak schilderen: datum, naam, hoes en de regels
     eronder. De hoes komt uit de release zelf of van het album waar de renders
     in staan (zie indexer._release_cover). */
  function paintAgendaNext() {
    const coverBox = screen.querySelector("#bootNextCoverBox");
    const cover = screen.querySelector("#bootNextCover");
    const entry = agendaQueue[agendaIndex];
    if (!entry) {
      setValue("agenda-when", "—");
      setValue("agenda-next", "Nothing planned");
      setValue("agenda-meta", "Plan a release");
      if (cover && coverBox) {
        cover.removeAttribute("src");
        cover.alt = "";
        coverBox.hidden = true;
      }
      paintValues();
      return;
    }
    setValue("agenda-when", dayLabel.format(new Date(`${entry.day}T12:00:00`)).toUpperCase());
    setValue("agenda-next", entry.plan.name || "Release");
    const tracks = Array.isArray(entry.plan.items) ? entry.plan.items.length : 0;
    const bits = [entry.kind];
    const distributor = entry.plan.distributor_name || entry.plan.distributor;
    if (distributor) bits.push(distributor);
    if (tracks) bits.push(`${numbers.format(tracks)} ${tracks === 1 ? "track" : "tracks"}`);
    setValue("agenda-meta", bits.join(" · "));
    const art = entry.plan.cover && entry.plan.cover.exists ? entry.plan.cover.url : "";
    if (cover && coverBox) {
      if (art) {
        if (cover.getAttribute("src") !== art) cover.setAttribute("src", art);
        cover.alt = `${entry.plan.name || "Release"} cover`;
        coverBox.hidden = false;
      } else {
        cover.removeAttribute("src");
        cover.alt = "";
        coverBox.hidden = true;
      }
    }
    paintValues();
  }

  function rotateAgenda() {
    if (agendaQueue.length < 2) return;
    agendaIndex = (agendaIndex + 1) % agendaQueue.length;
    paintAgendaNext();
  }

  /* ---------------------------------------------------------- review en album */

  function renderReview(summary, labels) {
    const tracks = Number.isFinite(summary?.tracks) ? summary.tracks : 0;
    const reviewed = Number.isFinite(summary?.reviewed) ? summary.reviewed : 0;
    const share = formatPercent(reviewed, tracks);
    setValue("review-pct", `${share}%`);
    setValue("review-open", numbers.format(Math.max(0, tracks - reviewed)));
    setDial("review", share);
    const box = screen.querySelector("[data-boot-grades]");
    if (!box) return;
    const grades = Array.isArray(labels?.labels) ? labels.labels : [];
    box.replaceChildren(...grades.map((label) => {
      const chip = document.createElement("span");
      const dot = document.createElement("i");
      dot.style.setProperty("--grade", label.color || "#00e5ff");
      const count = document.createElement("b");
      count.textContent = numbers.format(label.count || 0);
      chip.title = `${label.name || ""}: ${label.count || 0}`;
      chip.append(dot, count);
      return chip;
    }));
  }

  function renderAlbum(summary, page) {
    const albums = Number.isFinite(summary?.albums) ? summary.albums : 0;
    const tracks = Number.isFinite(summary?.tracks) ? summary.tracks : 0;
    const reviewed = Number.isFinite(summary?.reviewed) ? summary.reviewed : 0;
    setValue("albums", numbers.format(albums));
    setValue("album-tracks", numbers.format(tracks));
    setValue("album-open", numbers.format(Math.max(0, tracks - reviewed)));
    const shelf = screen.querySelector("[data-boot-albums]");
    if (!shelf) return;
    const items = Array.isArray(page?.items) ? page.items.slice(0, 3) : [];
    shelf.replaceChildren(...items.map((album) => {
      const row = document.createElement("span");
      row.className = "boot-album-card";
      const spine = document.createElement("i");
      const grade = (album.labels || []).find((label) => label && label.color);
      spine.style.setProperty("--spine", grade ? grade.color : "#00e5ff");
      const name = document.createElement("span");
      name.textContent = album.name || "Album";
      const count = document.createElement("b");
      count.textContent = numbers.format(album.tracks || 0);
      row.append(spine, name, count);
      return row;
    }));
  }

  /* -------------------------------------------------- grafieken en golfvorm */

  const series = { projects: [], favorites: [] };
  const SPARK_POINTS = 18;

  function drift(points) {
    if (!points.length) {
      return Array.from({ length: SPARK_POINTS }, (_, index) => 34 + Math.sin(index / 2.2) * 14 + Math.random() * 18);
    }
    const next = points.slice(-(SPARK_POINTS - 1));
    const last = next[next.length - 1] ?? 50;
    next.push(Math.max(8, Math.min(92, last + (Math.random() - 0.5) * 30)));
    return next;
  }

  function drawSpark(key) {
    const line = screen.querySelector(`[data-boot-spark="${key}"]`);
    const area = screen.querySelector(`[data-boot-area="${key}"]`);
    const points = series[key];
    if (!line || points.length < 2) return;
    // De grafiekvlak is 160 x 46: de lijn loopt tussen y = 8 en y = 40, het
    // gevulde vlak sluit op de onderste rasterlijn.
    const coordinates = points.map((value, index) => {
      const x = (index / (SPARK_POINTS - 1)) * 158 + 1;
      const y = 40 - (value / 100) * 32;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    line.setAttribute("points", coordinates.join(" "));
    if (area) area.setAttribute("points", `1,43 ${coordinates.join(" ")} 159,43`);
  }

  function motionAllowed() {
    const level = document.documentElement.dataset.effects;
    if (level === "reduced" || level === "off") return false;
    return !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  /* ---------------------------------------- panelen, boog en gloeiende rand */

  const stage = screen.querySelector(".boot-stage");
  const core = screen.querySelector(".boot-core");

  function degrees(dx, dy) {
    const value = (Math.atan2(dy, dx) * 180) / Math.PI;
    return value < 0 ? value + 360 : value;
  }

  /* Het stuk van de ring (R + 12) dat precies langs de holle rand van één
     paneel loopt; levert de boog in procenten van de omtrek. */
  function arcSpan(panel, cx, cy, ring) {
    const left = panel.offsetLeft;
    const top = panel.offsetTop;
    const right = left + panel.offsetWidth;
    const bottom = top + panel.offsetHeight;
    const isLeft = panel.classList.contains("boot-panel-library") || panel.classList.contains("boot-panel-agenda");
    const isTop = panel.classList.contains("boot-panel-library") || panel.classList.contains("boot-panel-review");
    const edgeX = isLeft ? right : left;
    const edgeY = isTop ? bottom : top;
    const alongY = ring * ring - (edgeX - cx) ** 2;
    const alongX = ring * ring - (edgeY - cy) ** 2;
    if (alongY <= 0 || alongX <= 0) return null; // de ring raakt dit paneel niet
    const innerY = isTop ? cy - Math.sqrt(alongY) : cy + Math.sqrt(alongY);
    const innerX = isLeft ? cx - Math.sqrt(alongX) : cx + Math.sqrt(alongX);
    const a1 = degrees(innerX - cx, edgeY - cy);
    const a2 = degrees(edgeX - cx, innerY - cy);
    // De boog loopt met de klok mee en is altijd de korte kant op (over 0° heen
    // bij de rechterpanelen).
    let start = a1;
    let length = a2 - a1;
    if (length < 0) length += 360;
    if (length > 180) {
      start = a2;
      length = 360 - length;
    }
    if (length < 0.05) return null;
    return { start: (start / 360) * 100, length: (length / 360) * 100 };
  }

  /* Masker en boog komen uit de echte maten: het logo uit zijn rect, het paneel
     uit zijn layout-offset (de geroteerde rect zou de boog verschuiven). */
  function layoutPanels() {
    if (!stage || !core) return;
    const stageRect = stage.getBoundingClientRect();
    const coreRect = core.getBoundingClientRect();
    if (!coreRect.height) return;
    const cx = coreRect.left + coreRect.width / 2;
    const cy = coreRect.top + coreRect.height / 2;
    const ring = coreRect.height / 2 + 12;
    for (const panel of stage.querySelectorAll(".boot-panel")) {
      const left = stageRect.left + panel.offsetLeft;
      const top = stageRect.top + panel.offsetTop;
      panel.style.setProperty("--arc-x", `${cx - left}px`);
      panel.style.setProperty("--arc-y", `${cy - top}px`);
      panel.style.setProperty("--arc-r", `${ring}px`);
    }
    const arcs = stage.querySelector(".boot-arcs");
    if (!arcs) return;
    arcs.style.left = `${cx - stageRect.left - ring}px`;
    arcs.style.top = `${cy - stageRect.top - ring}px`;
    arcs.style.width = `${ring * 2}px`;
    arcs.style.height = `${ring * 2}px`;
    for (const arc of arcs.querySelectorAll(".boot-arc")) {
      const panel = stage.querySelector(`.boot-panel-${arc.dataset.bootArc}`);
      // De paneelhoeken zijn wrapper-coördinaten; het middelpunt moet mee.
      const span = panel ? arcSpan(panel, cx - stageRect.left, cy - stageRect.top, ring) : null;
      if (!span) {
        arc.setAttribute("stroke-dasharray", "0 100");
        continue;
      }
      arc.setAttribute("stroke-dasharray", `${span.length.toFixed(2)} ${(100 - span.length).toFixed(2)}`);
      arc.setAttribute("stroke-dashoffset", `${(-span.start).toFixed(2)}`);
    }
  }

  function relayoutHud() {
    layoutPanels();
  }

  function startHud() {
    updateClock();
    clearInterval(clockTimer);
    clockTimer = setInterval(updateClock, 1000);
    layoutPanels();
    window.addEventListener("resize", relayoutHud);
    loadHudData().then(relayoutHud, () => {});
    series.projects = drift(series.projects);
    series.favorites = drift(series.favorites);
    drawSpark("projects");
    drawSpark("favorites");
    if (!motionAllowed()) return;
    clearInterval(sparkTimer);
    sparkTimer = setInterval(() => {
      series.projects = drift(series.projects);
      series.favorites = drift(series.favorites);
      drawSpark("projects");
      drawSpark("favorites");
    }, 2400);
  }

  function stopHud() {
    clearInterval(clockTimer);
    clearInterval(sparkTimer);
    clearInterval(agendaTimer);
    agendaTimer = 0;
    agendaQueue = [];
    agendaIndex = 0;
    agendaSignature = "";
    window.removeEventListener("resize", relayoutHud);
    clockTimer = 0;
    sparkTimer = 0;
  }

  /* ------------------------------------------------------- openen en sluiten */

  function show(returnFocus = null) {
    lastFocus = returnFocus || document.activeElement;
    screen.hidden = false;
    // Ook op <html>: anders blijft de pagina erachter scrollen.
    document.documentElement.classList.add("boot-open");
    document.body.classList.add("boot-open");
    setBackgroundInert(true);
    startHud();
    clearTimeout(focusTimer);
    // De start-knop krijgt de focus even later, zodat het dashboard eerst staat.
    // Heeft iemand binnen die tijd al iets anders op de kaart gekozen, dan
    // blijft die keuze staan.
    focusTimer = setTimeout(() => {
      const active = document.activeElement;
      if (start && (!active || !screen.contains(active) || active === screen)) {
        start.focus({ preventScroll: true });
      }
    }, 60);
  }

  function close() {
    if (screen.hidden) return;
    clearTimeout(focusTimer);
    stopHud();
    screen.hidden = true;
    document.documentElement.classList.remove("boot-open");
    document.body.classList.remove("boot-open");
    setBackgroundInert(false);
    const target = lastFocus;
    lastFocus = null;
    if (!focusWhenVisible(target)) {
      focusWhenVisible(document.getElementById("settingsBtn")) ||
        focusWhenVisible(document.getElementById("homeBtn")) ||
        focusAnyVisibleControl();
    }
  }

  function shouldShow() {
    // De app opent altijd met dit scherm; het is de startpagina, niet alleen
    // de eerste kennismaking.
    return true;
  }

  function navigate(target) {
    close();
    setTimeout(() => {
      if (target === "settings") {
        if (typeof window.openSettings === "function") {
          window.openSettings();
          return;
        }
        document.getElementById("settingsBtn")?.click();
        return;
      }
      if (typeof window.dawscannerNavigate === "function") {
        window.dawscannerNavigate(target);
        return;
      }
      const fallback = target === "review"
        ? document.getElementById("reviewNav")
        : document.querySelector(`.side-item[data-view="${target}"]`);
      fallback?.click();
    }, 0);
  }

  for (const control of screen.querySelectorAll("[data-boot-target]")) {
    control.addEventListener("click", () => navigate(control.dataset.bootTarget));
  }

  start?.addEventListener("click", () => {
    close();
    if (typeof window.openSetup === "function") window.openSetup();
  });
  skip?.addEventListener("click", close);
  document.getElementById("welcomeReplayBtn")?.addEventListener("click", () => {
    const dialog = document.querySelector("dialog[open]");
    if (dialog) dialog.close();
    show(document.getElementById("settingsBtn"));
  });

  document.addEventListener("keydown", (event) => {
    if (screen.hidden) return;
    // Staat het paginamenu open, dan gaat Esc en Tab naar dat menu.
    const menuOpen = !(document.getElementById("navMenu")?.hidden ?? true);
    if (event.key === "Escape") {
      if (menuOpen) return;
      event.preventDefault();
      close();
      return;
    }
    // Houd de focus binnen het scherm. De panelen en de acties zijn echte
    // knoppen, dus de trap loopt over alles wat zichtbaar focusbaar is;
    // de main blijft erin zodat PageDown en de pijltjes kunnen scrollen.
    if (event.key !== "Tab" || menuOpen) return;
    const controls = focusableControls();
    if (!controls.length) return;
    const index = controls.indexOf(document.activeElement);
    event.preventDefault();
    if (index === -1) {
      controls[0].focus({ preventScroll: true });
      return;
    }
    const step = event.shiftKey ? -1 : 1;
    controls[(index + step + controls.length) % controls.length].focus({ preventScroll: true });
  });

  // Een thema- of effectwissel in Instellingen geldt meteen voor dit scherm.
  if (window.matchMedia) {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => {
      if (screen.hidden) return;
      stopHud();
      startHud();
    };
    media.addEventListener?.("change", sync);
  }

  window.dawscannerBoot = { show, close, shouldShow };
})();
