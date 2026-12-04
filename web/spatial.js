/* De ruimtelijke wand: elk nummer is een echt vlak in een 3D-scène.

   Dit is een eigen weergavemodus naast de gewone muziekpagina. De kaarten
   staan op de vlakken van een doos (voor, rechts, links), elk met zijn eigen
   golfvorm als CanvasTexture. De camera is een PerspectiveCamera; slepen
   draait, scrollen zoomt, shift-slepen schuift, en een klik speelt het
   nummer via dezelfde afspeler als de rest van de app.

   De golfvormen komen van /api/music/tracks/<id>/peaks — echte audio die de
   server één keer met ffmpeg meet en daarna uit de index leest. */
/* Elke plek die een wand wil (de spatial-pagina, het startscherm) maakt zijn
   eigen instantie: eigen scène, eigen camera, eigen vorm en pagina's. */
function createSpatialGrid() {
  "use strict";

  const THREE = window.THREE;
  const CARD_W = 1.5;
  const CARD_H = 0.95;
  const GAP = 0.14;
  const DEFAULT_COLS = 4;
  const DEFAULT_ROWS = 3;
  const DEFAULT_DEPTH = 3;
  const TEXTURE_W = 512;
  const TEXTURE_H = 324;
  const PEAK_POINTS = 52;

  const PALETTES = [
    { line: "#6ef2ff", soft: "rgba(110,242,255,0.34)", edge: "rgba(126,240,255,0.46)", halo: 0x39e6ff },
    { line: "#b98bff", soft: "rgba(185,139,255,0.32)", edge: "rgba(190,150,255,0.42)", halo: 0xa77bff },
    { line: "#ff86e0", soft: "rgba(255,134,224,0.3)", edge: "rgba(255,150,225,0.42)", halo: 0xff7cd8 },
    { line: "#63f7cd", soft: "rgba(99,247,205,0.3)", edge: "rgba(110,247,210,0.42)", halo: 0x4ff0c4 },
  ];

  const view = {
    mounted: false,
    host: null,
    options: null,
    renderer: null,
    scene: null,
    camera: null,
    cards: [],
    raycaster: null,
    pointer: null,
    frame: 0,
    clock: 0,
    started: 0,
    selectedId: null,
    hovered: null,
    glow: null,
    cameraState: null,
    peakCache: new Map(),
    coverCache: new Map(),
    listeners: [],
    resizeObserver: null,
    drag: null,
    peakQueue: [],
    peakWorkers: 0,
    all: [],
    page: 0,
    followedId: null,
  };

  /* De vorm van deze wand: standaard de doos van 4 × 3 met drie kaarten diep,
     maar het startscherm geeft zijn eigen maten mee (4 × 3, twee diep). */
  function grid() {
    const cols = Math.max(1, Math.round(Number(view.cols) || DEFAULT_COLS));
    const rows = Math.max(1, Math.round(Number(view.rows) || DEFAULT_ROWS));
    const depth = Math.max(0, Math.round(Number(view.depth ?? DEFAULT_DEPTH)));
    const front = cols * rows;
    const side = depth * rows;
    // Pijlen schuiven één zijvlak verder (of wat de wand zelf opgeeft); een
    // platte wand bladert per pagina.
    const wanted = Math.round(Number(view.step) || 0);
    const step = Math.min(front + side || front, wanted > 0 ? wanted : (side || front));
    return { cols, rows, depth, front, side, cards: front + side * 2, step };
  }

  /* ------------------------------------------------------------ teksten */

  function roundedPath(ctx, x, y, w, h, r) {
    const radius = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + radius, y);
    ctx.arcTo(x + w, y, x + w, y + h, radius);
    ctx.arcTo(x + w, y + h, x, y + h, radius);
    ctx.arcTo(x, y + h, x, y, radius);
    ctx.arcTo(x, y, x + w, y, radius);
    ctx.closePath();
  }

  function clip(text, max) {
    const value = String(text || "");
    return value.length > max ? value.slice(0, Math.max(1, max - 1)) + "…" : value;
  }

  /* Een golfvorm die nog geen echte data heeft: wel dezelfde vorm per
     nummer, zodat een kaart niet leeg op de wand staat. */
  function placeholderPeaks(id) {
    const seed = (Number(id) || 1) * 1.618;
    const peaks = [];
    for (let index = 0; index < PEAK_POINTS; index += 1) {
      const wave = Math.sin(index * 0.42 + seed) * 0.5 + Math.sin(index * 0.11 + seed * 2) * 0.5;
      const envelope = Math.sin((index / PEAK_POINTS) * Math.PI) * 0.6 + 0.35;
      peaks.push(Math.max(0.06, Math.min(1, Math.abs(wave) * envelope)));
    }
    return peaks;
  }

  /* De hoes van een nummer, één keer per adres geladen. Zolang het beeld
     onderweg is staat de kaart er al; daarna tekent hij zichzelf opnieuw. */
  function coverImage(url) {
    if (!url) return null;
    let entry = view.coverCache.get(url);
    if (!entry) {
      entry = { image: new Image(), loaded: false };
      entry.image.decoding = "async";
      entry.image.addEventListener("load", () => {
        entry.loaded = true;
        redrawCovers(url);
      });
      entry.image.src = url;
      view.coverCache.set(url, entry);
    }
    return entry.loaded ? entry.image : null;
  }

  function redrawCovers(url) {
    for (const card of view.cards) {
      if (!card.track || !card.track.cover || card.track.cover.url !== url) continue;
      drawCard(card.canvas, card.track, card.index, card.peaks || placeholderPeaks(card.track.id));
      card.texture.needsUpdate = true;
    }
  }

  function drawCard(canvas, track, index, peaks) {
    const ctx = canvas.getContext("2d");
    const palette = PALETTES[index % PALETTES.length];
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    // De hoes vult de kaart; zonder hoes blijft het donkere glas staan.
    const art = track.cover && track.cover.url ? coverImage(track.cover.url) : null;
    if (art && art.width && art.height) {
      ctx.save();
      roundedPath(ctx, 3, 3, w - 6, h - 6, 18);
      ctx.clip();
      const scale = Math.max(w / art.width, h / art.height);
      ctx.drawImage(art, (w - art.width * scale) / 2, (h - art.height * scale) / 2,
        art.width * scale, art.height * scale);
      ctx.restore();
    }

    const bg = ctx.createLinearGradient(0, 0, w * 0.4, h);
    if (art) {
      // Over een hoes ligt een lichter verloop: het beeld blijft zichtbaar en
      // de titel en de golf blijven leesbaar.
      bg.addColorStop(0, "rgba(4,12,22,0.34)");
      bg.addColorStop(0.5, "rgba(4,12,22,0.52)");
      bg.addColorStop(1, "rgba(3,9,18,0.86)");
    } else {
      bg.addColorStop(0, "rgba(7,22,38,0.93)");
      bg.addColorStop(0.55, "rgba(5,16,30,0.88)");
      bg.addColorStop(1, "rgba(4,11,22,0.94)");
    }
    roundedPath(ctx, 3, 3, w - 6, h - 6, 18);
    ctx.fillStyle = bg;
    ctx.fill();

    const sheen = ctx.createLinearGradient(0, 0, 0, h * 0.5);
    sheen.addColorStop(0, "rgba(150,230,255,0.13)");
    sheen.addColorStop(1, "rgba(150,230,255,0)");
    ctx.save();
    roundedPath(ctx, 3, 3, w - 6, h - 6, 18);
    ctx.clip();
    ctx.fillStyle = sheen;
    ctx.fillRect(0, 0, w, h * 0.5);
    ctx.restore();

    roundedPath(ctx, 3, 3, w - 6, h - 6, 18);
    ctx.lineWidth = 2;
    ctx.strokeStyle = track.selected ? "rgba(120,246,255,0.9)" : palette.edge;
    ctx.stroke();

    const baseY = h * 0.47;
    const span = w * 0.5 - 26;
    const step = (span * 2) / PEAK_POINTS;
    const barW = Math.max(2.5, step * 0.62);
    ctx.save();
    ctx.shadowColor = palette.soft;
    ctx.shadowBlur = 14;
    for (let i = 0; i < PEAK_POINTS; i += 1) {
      const value = Math.max(0.04, Math.min(1, peaks[i] || 0));
      const height = Math.max(2.5, value * h * 0.3);
      const x = w / 2 - span + i * step;
      const gradient = ctx.createLinearGradient(0, baseY - height, 0, baseY + height);
      gradient.addColorStop(0, palette.line);
      gradient.addColorStop(0.5, palette.line);
      gradient.addColorStop(1, "rgba(90,160,200,0.35)");
      ctx.fillStyle = gradient;
      roundedPath(ctx, x, baseY - height, barW, height * 2, barW / 2);
      ctx.fill();
    }
    ctx.restore();

    ctx.fillStyle = "rgba(150,225,255,0.28)";
    ctx.fillRect(28, baseY, w - 56, 1);

    ctx.textBaseline = "alphabetic";
    ctx.fillStyle = "#e4fbff";
    ctx.font = "600 26px 'Helvetica Neue', Helvetica, Arial, sans-serif";
    ctx.fillText(clip(track.title || track.name, 26), 26, h - 52);

    ctx.fillStyle = "rgba(140,190,215,0.85)";
    ctx.font = "500 17px ui-monospace, SFMono-Regular, Menlo, monospace";
    const meta = [String(track.format || "").toUpperCase(), track.duration ? clockText(track.duration) : ""]
      .filter(Boolean)
      .join("  ·  ");
    ctx.fillText(meta, 26, h - 24);
    if (track.playing) {
      ctx.fillStyle = palette.line;
      ctx.beginPath();
      ctx.arc(w - 34, h - 32, 7, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function clockText(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
  }

  function glowTexture() {
    const canvas = document.createElement("canvas");
    canvas.width = 256;
    canvas.height = 256;
    const ctx = canvas.getContext("2d");
    const gradient = ctx.createRadialGradient(128, 128, 0, 128, 128, 128);
    gradient.addColorStop(0, "rgba(255,255,255,0.85)");
    gradient.addColorStop(0.35, "rgba(150,240,255,0.42)");
    gradient.addColorStop(0.7, "rgba(60,190,255,0.16)");
    gradient.addColorStop(1, "rgba(30,120,200,0)");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 256, 256);
    const texture = new THREE.CanvasTexture(canvas);
    texture.encoding = THREE.sRGBEncoding;
    return texture;
  }

  function frameTexture() {
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 324;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, 512, 324);
    ctx.save();
    ctx.shadowColor = "rgba(60,230,255,0.95)";
    ctx.shadowBlur = 26;
    ctx.strokeStyle = "rgba(140,248,255,0.95)";
    ctx.lineWidth = 9;
    roundedPath(ctx, 8, 8, 496, 308, 22);
    ctx.stroke();
    ctx.restore();
    ctx.strokeStyle = "rgba(210,255,255,0.9)";
    ctx.lineWidth = 3;
    roundedPath(ctx, 12, 12, 488, 300, 20);
    ctx.stroke();
    const texture = new THREE.CanvasTexture(canvas);
    texture.encoding = THREE.sRGBEncoding;
    return texture;
  }

  /* ------------------------------------------------------------- scène */

  function cardSlots(count) {
    const g = grid();
    const slots = [];
    const totalW = g.cols * (CARD_W + GAP);
    const totalH = g.rows * (CARD_H + GAP);
    const halfW = totalW / 2;
    const halfD = (g.depth * (CARD_W + GAP)) / 2;
    const yFor = (row) => totalH / 2 - CARD_H / 2 - row * (CARD_H + GAP);

    for (let row = 0; row < g.rows; row += 1) {
      for (let col = 0; col < g.cols; col += 1) {
        slots.push({
          position: [-halfW + CARD_W / 2 + col * (CARD_W + GAP), yFor(row), halfD],
          rotation: [0, 0, 0],
        });
      }
    }
    for (let row = 0; row < g.rows; row += 1) {
      for (let depth = 0; depth < g.depth; depth += 1) {
        slots.push({
          position: [halfW, yFor(row), halfD - CARD_W / 2 - depth * (CARD_W + GAP)],
          rotation: [0, Math.PI / 2, 0],
        });
      }
    }
    for (let row = 0; row < g.rows; row += 1) {
      for (let depth = 0; depth < g.depth; depth += 1) {
        slots.push({
          position: [-halfW, yFor(row), halfD - CARD_W / 2 - depth * (CARD_W + GAP)],
          rotation: [0, -Math.PI / 2, 0],
        });
      }
    }
    return slots.slice(0, count);
  }

  function makeCard(slot, index) {
    const group = new THREE.Group();
    group.position.set(slot.position[0], slot.position[1], slot.position[2]);
    group.rotation.set(slot.rotation[0], slot.rotation[1], slot.rotation[2]);

    const canvas = document.createElement("canvas");
    canvas.width = TEXTURE_W;
    canvas.height = TEXTURE_H;
    const texture = new THREE.CanvasTexture(canvas);
    texture.encoding = THREE.sRGBEncoding;
    texture.anisotropy = 4;
    drawCard(canvas, { id: 0, title: "", name: "" }, index, placeholderPeaks(0));

    const bezel = new THREE.Mesh(
      new THREE.PlaneGeometry(CARD_W + 0.06, CARD_H + 0.06),
      new THREE.MeshBasicMaterial({ color: 0x04101c, transparent: true, opacity: 0.92 })
    );
    bezel.position.z = -0.012;
    group.add(bezel);

    const mesh = new THREE.Mesh(
      new THREE.PlaneGeometry(CARD_W, CARD_H),
      new THREE.MeshBasicMaterial({ map: texture, transparent: true, opacity: 0.96 })
    );
    group.add(mesh);

    const frame = new THREE.Mesh(
      new THREE.PlaneGeometry(CARD_W * 1.05, CARD_H * 1.05),
      new THREE.MeshBasicMaterial({
        map: frameTexture(),
        transparent: true,
        opacity: 0.35,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    frame.position.z = 0.004;
    group.add(frame);

    const progress = new THREE.Mesh(
      new THREE.PlaneGeometry(CARD_W * 0.84, 0.035),
      new THREE.MeshBasicMaterial({
        color: 0xa8f8ff,
        transparent: true,
        opacity: 0.95,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    progress.position.set(-CARD_W * 0.42, -CARD_H / 2 + 0.1, 0.01);
    progress.geometry.translate(CARD_W * 0.42, 0, 0);
    progress.scale.x = 0.0001;
    progress.visible = false;
    group.add(progress);

    mesh.userData.track = null;
    mesh.userData.card = group;
    return {
      track: null,
      index,
      group,
      mesh,
      canvas,
      texture,
      frame,
      progress,
      basePosition: group.position.clone(),
      palette: PALETTES[index % PALETTES.length],
      peaks: null,
      born: performance.now(),
      delay: index * 35,
    };
  }

  /* De wand heeft vaste plekken; een andere pagina zet andere nummers op
     dezelfde 30 vlakken. Zo kost bladeren geen nieuwe scène, geen nieuwe
     geometry en geen nieuwe texture — alleen een hertekende kaart. */
  function setCardTrack(card, track) {
    card.track = track;
    card.mesh.userData.track = track;
    if (!track) {
      card.group.visible = false;
      card.peaks = null;
      return;
    }
    card.group.visible = true;
    const peaks = view.peakCache.get(track.id) || null;
    card.peaks = peaks;
    drawCard(card.canvas, { ...track, selected: track.id === view.selectedId }, card.index,
      peaks || placeholderPeaks(track.id));
    card.texture.needsUpdate = true;
  }

  /* De wand schuift 9 nummers per klik: zoveel als er op een zijvlak passen.
     De voorkant toont er 12 vanaf die plek, het rechtervlak de 9 die daarna
     komen en het linkervlak de 9 ervóór (op het begin van de lijst: de eersten). */
  function wallSteps() {
    const g = grid();
    const total = view.all.length;
    const maxStart = Math.max(0, total - g.front);
    // Zoveel stappen tot de laatste nummers ook echt op de wand staan: de
    // voorkant plus het rechtervlak is wat je per stand ziet. Een lange wand
    // schuift door tot het einde van de lijst, dus daar telt alleen de
    // voorkant — anders blijven de laatste nummers op het zijvlak hangen.
    const slide = Boolean(view.options && view.options.slide);
    const rest = Math.max(0, total - (slide ? g.front : g.front + g.side));
    const steps = Math.max(1, Math.ceil(rest / g.step) + 1);
    return { total, maxStart, steps, step: g.step, g };
  }

  function startFor(page) {
    const { maxStart, steps, step } = wallSteps();
    const clamped = Math.max(0, Math.min(steps - 1, Number(page) || 0));
    return Math.min(maxStart, clamped * step);
  }

  function trackAtSlot(start, slot) {
    const g = grid();
    const all = view.all;
    if (slot < g.front + g.side) return all[start + slot] || null;
    // Linkervlak: de nummers vóór de wand, zodat je terug kunt kijken.
    const back = Math.max(0, start - g.side) + (slot - g.front - g.side);
    return all[back] || null;
  }

  /* Welke pagina hoort bij dit nummer (voorkant of rechtervlak)? */
  function pageForIndex(index) {
    if (!(index >= 0)) return 0;
    const { steps, step } = wallSteps();
    return Math.max(0, Math.min(steps - 1, Math.floor(index / step)));
  }

  function pageInfo() {
    const { total, steps, step, g } = wallSteps();
    const page = Math.max(0, Math.min(steps - 1, view.page));
    const start = startFor(page);
    const shown = Math.max(0, Math.min(total, start + g.front + g.side) - start);
    return {
      page,
      pages: steps,
      shown,
      total,
      // hoeveel nummers er nu buiten de wand vallen, en of de wand überhaupt
      // meer nummers heeft dan er kaarten zijn
      away: Math.max(0, total - shown),
      more: total > g.front + g.side,
      pageSize: g.front + g.side,
      // Hoeveel kaarten de voorkant telt: de pager toont daarmee welk stuk
      // van de lijst je nu voor je hebt.
      front: g.front,
      start,
      step,
    };
  }

  function applyPage(page) {
    const { steps } = wallSteps();
    view.page = Math.max(0, Math.min(steps - 1, Number(page) || 0));
    const start = startFor(view.page);
    view.cards.forEach((card, slot) => {
      setCardTrack(card, trackAtSlot(start, slot));
    });
    view.hovered = null;
    const onPage = view.cards.some((card) => card.track && card.track.id === view.selectedId);
    setSelection(onPage ? view.selectedId : null);
    queuePeaks();
    view.options?.onPage?.(pageInfo());
    return pageInfo();
  }

  function setSelection(id) {
    view.selectedId = id;
    let target = null;
    for (const card of view.cards) {
      const selected = Boolean(card.track) && card.track.id === id;
      if (selected) target = card;
      if (card.track) card.track.selected = selected;
      card.frame.material.opacity = selected ? 1 : 0.32;
      if (card.track) {
        drawCard(card.canvas, { ...card.track, selected }, card.index,
          card.peaks || placeholderPeaks(card.track.id));
        card.texture.needsUpdate = true;
      }
      card.group.scale.setScalar(selected ? 1.06 : 1);
    }
    if (view.glow) {
      // Een nummer dat niet op deze pagina staat heeft geen kaart om op te
      // lichten; de gloed mag dan niet aan de vorige kaart blijven hangen.
      if (view.glow.parent) view.glow.parent.remove(view.glow);
      if (target) {
        target.group.add(view.glow);
        view.glow.position.set(0, 0, -0.02);
        view.glow.scale.set(CARD_W * 1.85, CARD_H * 2.2, 1);
        view.glow.material.color.setHex(target.palette.halo);
      }
    }
    if (view.options && typeof view.options.onSelection === "function") {
      view.options.onSelection(id);
    }
  }

  function applyPeaks(card, peaks) {
    card.peaks = peaks;
    drawCard(card.canvas, card.track, card.index, peaks);
    card.texture.needsUpdate = true;
  }

  async function queuePeaks() {
    const pending = view.cards.filter((card) => card.track && !view.peakCache.has(card.track.id));
    view.peakQueue = pending;
    const workers = Math.min(4, pending.length);
    if (!workers) return;
    const run = async () => {
      while (view.peakQueue.length && view.mounted) {
        const card = view.peakQueue.shift();
        if (!card || !card.track) return;
        const id = card.track.id;
        try {
          const response = await fetch(`/api/music/tracks/${id}/peaks?points=${PEAK_POINTS}`);
          if (!response.ok) continue;
          const data = await response.json();
          if (!view.mounted) return;
          if (Array.isArray(data.peaks) && data.peaks.length > 4) {
            view.peakCache.set(id, data.peaks);
            // De kaart kan intussen een nummer van een andere pagina dragen.
            if (card.track && card.track.id === id) applyPeaks(card, data.peaks);
          }
        } catch (error) {
          /* zonder golfvorm blijft de plaatsvervanger staan */
        }
      }
    };
    for (let i = 0; i < workers; i += 1) run();
  }

  /* Het mikpunt van een passende camera: het midden van het voorvlak, want
     daar staan de kaarten. Het midden van de doos ligt dieper, en dan zakt de
     wand onder in beeld. */
  function fitTarget() {
    const cell = CARD_W + GAP;
    return new THREE.Vector3(0, 0, (grid().depth * cell) / 2);
  }

  /* Past de camera op deze wand en dit venster: zoekt de kleinste afstand
     waarbij de kaarten (het voorvlak, plus een beetje lucht voor de lijst)
     binnen het beeld blijven. De projectie komt van een tijdelijke camera,
     zodat dit exact rekent zoals de echte camera kijkt — een eigen sommetje
     ernaast zat er naast en liet de onderste rij tegen de rand lopen. */
  function fittedRadius() {
    const g = grid();
    const options = view.options || {};
    const theta = Number.isFinite(Number(options.theta)) ? Number(options.theta) : 0.56;
    const phi = Number.isFinite(Number(options.phi)) ? Number(options.phi) : 1.3;
    const fov = view.camera ? view.camera.fov : 46;
    const { width: w, height: h } = sizes();
    const aspect = Math.max(0.35, w / h);
    const cell = CARD_W + GAP;
    const target = fitTarget();
    // Een beetje lucht erbij: de kaartlijst is net iets groter dan de kaart.
    const halfW = (g.cols * cell) / 2 + 0.05;
    const halfH = (g.rows * (CARD_H + GAP)) / 2 + 0.05;
    // Niet precies tot de rand: dan plakken de kaarten tegen de band aan.
    const room = 0.97;
    const corners = [];
    for (const x of [-halfW, halfW]) {
      for (const y of [-halfH, halfH]) corners.push([x, y, target.z]);
    }
    const probe = new THREE.PerspectiveCamera(fov, aspect, 0.1, 120);
    const point = new THREE.Vector3();
    const seen = (radius) => {
      probe.position.set(
        target.x + radius * Math.sin(phi) * Math.sin(theta),
        target.y + radius * Math.cos(phi),
        target.z + radius * Math.sin(phi) * Math.cos(theta)
      );
      probe.lookAt(target);
      probe.updateMatrixWorld();
      for (const corner of corners) {
        point.set(corner[0], corner[1], corner[2]).project(probe);
        if (Math.abs(point.x) > room || Math.abs(point.y) > room) return false;
      }
      return true;
    };
    let near = 2;
    let far = 48;
    if (seen(far)) { for (let i = 0; i < 32; i += 1) { const mid = (near + far) / 2; if (seen(mid)) far = mid; else near = mid; } }
    return Math.max(3.2, Math.min(48, far));
  }

  function resetCamera() {
    const options = view.options || {};
    const theta = Number.isFinite(Number(options.theta)) ? Number(options.theta) : 0.56;
    const phi = Number.isFinite(Number(options.phi)) ? Number(options.phi) : 1.3;
    const radius = options.fit
      ? fittedRadius() * (Number(options.fitMargin) || 1)
      : (Number(options.radius) || 9.9);
    // Een passende camera kijkt naar het voorvlak van de wand; de doos van de
    // spatial-pagina houdt zijn eigen, iets verschoven mikpunt.
    const target = options.fit
      ? fitTarget()
      : new THREE.Vector3(0.2, -0.05, -0.2);
    view.zoomed = false;
    view.radiusMin = Number(options.radiusMin) || (options.fit ? radius * 0.55 : 6.2);
    view.radiusMax = Number(options.radiusMax) || (options.fit ? radius * 2.4 : 26);
    view.cameraState = { theta, phi, radius, target };
    updateCamera();
  }

  function updateCamera() {
    const camera = view.camera;
    const state = view.cameraState;
    if (!camera || !state) return;
    const { theta, phi, radius, target } = state;
    camera.position.set(
      target.x + radius * Math.sin(phi) * Math.sin(theta),
      target.y + radius * Math.cos(phi),
      target.z + radius * Math.sin(phi) * Math.cos(theta)
    );
    camera.lookAt(target);
  }

  function sizes() {
    const host = view.host;
    if (!host) return { width: 1, height: 1 };
    return { width: Math.max(1, host.clientWidth), height: Math.max(1, host.clientHeight) };
  }

  function resize() {
    if (!view.renderer || !view.camera) return;
    const { width, height } = sizes();
    view.renderer.setSize(width, height, false);
    view.camera.aspect = width / height;
    view.camera.updateProjectionMatrix();
    // Een wand die zich aan het venster aanpast, past zich ook opnieuw aan als
    // het venster verandert — tenzij je zelf hebt ingezoomd.
    const options = view.options || {};
    if (options.fit && view.cameraState && !view.zoomed) {
      const fitted = fittedRadius() * (Number(options.fitMargin) || 1);
      view.cameraState.radius = fitted;
      view.radiusMin = fitted * 0.55;
      view.radiusMax = fitted * 2.4;
      updateCamera();
    }
  }

  function updatePlayback() {
    const state = typeof window.dawscannerSpatialState === "function" ? window.dawscannerSpatialState() : null;
    if (state && state.id != null && state.id !== view.followedId) {
      view.followedId = state.id;
      // Loopt de wachtrij voorbij de kaarten op deze pagina, dan bladert de
      // wand mee in plaats van stil te blijven staan.
      const index = view.all.findIndex((track) => track.id === state.id);
      if (index >= 0) {
        const page = pageForIndex(index);
        if (page !== view.page) applyPage(page);
      }
    }
    for (const card of view.cards) {
      const active = Boolean(card.track) && state && state.id === card.track.id;
      card.progress.visible = Boolean(active);
      if (active) {
        card.progress.scale.x = Math.max(0.0001, Math.min(1, state.fraction || 0));
        card.progress.material.opacity = state.playing ? 0.95 : 0.5;
      }
      if (active && view.selectedId !== card.track.id) setSelection(card.track.id);
    }
    const playing = view.cards.some((card) => card.track && state && card.track.id === state.id);
    if (view.glow) {
      const pulse = 0.82 + Math.sin(view.clock * 2.1) * 0.16;
      view.glow.material.opacity = playing && state && state.playing ? pulse * 0.95 : 0.62;
    }
  }

  function animate() {
    if (!view.mounted) return;
    view.frame = requestAnimationFrame(animate);
    view.frames = (view.frames || 0) + 1;
    view.clock = performance.now() / 1000;
    const now = performance.now();
    for (const card of view.cards) {
      const elapsed = now - card.born - card.delay;
      const progress = Math.max(0, Math.min(1, elapsed / 420));
      const eased = 1 - Math.pow(1 - progress, 3);
      const selected = Boolean(card.track) && card.track.id === view.selectedId;
      const scale = (selected ? 1.06 : 1) * (0.86 + 0.14 * eased);
      card.group.scale.setScalar(scale);
      card.mesh.material.opacity = 0.96 * eased;
      const float = Math.sin(view.clock * 0.7 + card.index * 0.6) * 0.018;
      card.group.position.y = card.basePosition.y + float;
      if (card.track && card.track.id === view.hovered && !selected) card.frame.material.opacity = 0.6;
      else if (!selected) card.frame.material.opacity = 0.32;
    }
    updatePlayback();
    view.renderer.render(view.scene, view.camera);
  }

  /* ------------------------------------------------------- interactie */

  function pointerToCard(event) {
    if (!view.camera || !view.renderer) return null;
    const rect = view.renderer.domElement.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    const y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    view.pointer.set(x, y);
    view.raycaster.setFromCamera(view.pointer, view.camera);
    const hits = view.raycaster.intersectObjects(view.cards.map((card) => card.mesh), false);
    return hits.length ? hits[0].object.userData.track : null;
  }

  function listen(target, type, handler, options) {
    target.addEventListener(type, handler, options);
    view.listeners.push(() => target.removeEventListener(type, handler, options));
  }

  function attachControls(dom) {
    listen(dom, "pointerdown", (event) => {
      try { dom.setPointerCapture?.(event.pointerId); } catch (error) { /* zonder capture werkt slepen ook */ }
      view.drag = {
        mode: event.button === 2 || event.shiftKey ? "pan" : "orbit",
        x: event.clientX,
        y: event.clientY,
        startX: event.clientX,
        startY: event.clientY,
        moved: 0,
        button: event.button,
        slidePx: 0,
      };
      dom.style.cursor = view.drag.mode === "pan" ? "grabbing" : "move";
    });

    listen(dom, "pointermove", (event) => {
      if (view.drag) {
        const dx = event.clientX - view.drag.x;
        const dy = event.clientY - view.drag.y;
        view.drag.x = event.clientX;
        view.drag.y = event.clientY;
        view.drag.moved += Math.abs(dx) + Math.abs(dy);
        const state = view.cameraState;
        if (view.drag.mode === "orbit") {
          // Slepen draait om de wand: de hoek om, zoals altijd.
          state.theta -= dx * 0.0055;
          state.phi = Math.max(0.42, Math.min(2.24, state.phi - dy * 0.0045));
        } else if (view.options && view.options.slide) {
          // Een lange wand schuift mee met shift-slepen: elke kolombreedte aan
          // beweging is één kolom verder langs de lijst.
          const column = Math.max(24, sizes().width / grid().cols);
          view.drag.slidePx += dx;
          const columns = Math.trunc(view.drag.slidePx / column);
          if (columns) {
            view.drag.slidePx -= columns * column;
            applyPage(view.page - columns);
          }
        } else {
          const scale = state.radius * 0.0016;
          state.target.x -= dx * scale * Math.cos(state.theta);
          state.target.z += dx * scale * Math.sin(state.theta);
          state.target.y = Math.max(-3.2, Math.min(3.2, state.target.y + dy * scale));
        }
        updateCamera();
        return;
      }
      const track = pointerToCard(event);
      const id = track ? track.id : null;
      if (id !== view.hovered) {
        view.hovered = id;
        dom.style.cursor = id ? "pointer" : "grab";
      }
    });

    const endDrag = (event) => {
      const drag = view.drag;
      view.drag = null;
      dom.style.cursor = "grab";
      if (!drag) return;
      if (drag.mode === "orbit" && drag.moved < 6) {
        const track = pointerToCard(event);
        if (track && view.options && typeof view.options.onSelect === "function") {
          view.options.onSelect(track);
        }
      }
    };
    listen(dom, "pointerup", endDrag);
    listen(dom, "pointercancel", () => { view.drag = null; });
    listen(dom, "contextmenu", (event) => event.preventDefault());
    listen(dom, "wheel", (event) => {
      event.preventDefault();
      const state = view.cameraState;
      const factor = Math.exp(event.deltaY * 0.0012);
      const low = view.radiusMin || 6.2;
      const high = view.radiusMax || 26;
      state.radius = Math.max(low, Math.min(high, state.radius * factor));
      view.zoomed = true;
      updateCamera();
    }, { passive: false });

    listen(window, "keydown", (event) => {
      if (!view.mounted) return;
      if (event.key === "Escape" && view.options && typeof view.options.onExit === "function") {
        view.options.onExit();
      }
      if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
        if (pageInfo().pages < 2) return;
        event.preventDefault();
        if (view.options && view.options.slide) {
          // Een lange wand: een scherm verder of terug.
          api.stepScreen(event.key === "ArrowRight" ? 1 : -1);
        } else {
          // Rechts: één zijvlak verder. Links: terug naar het begin van de lijst.
          applyPage(event.key === "ArrowRight" ? view.page + 1 : 0);
        }
      }
    });
  }

  /* ----------------------------------------------------------- publiek */

  const api = {
    mount(host, tracks, options) {
      if (!THREE) {
        options?.onError?.("Three.js kon niet geladen worden.");
        return false;
      }
      this.unmount();
      if (!host || !Array.isArray(tracks) || !tracks.length) return false;
      view.host = host;
      view.options = options || {};
      view.cols = view.options.cols ?? null;
      view.rows = view.options.rows ?? null;
      view.depth = view.options.depth ?? null;
      view.step = view.options.step ?? null;
      view.mounted = true;
      view.cards = [];
      view.hovered = null;
      view.selectedId = view.options.selectedId ?? null;

      try {
        view.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      } catch (error) {
        view.mounted = false;
        view.options.onError?.("WebGL is niet beschikbaar in deze browser.");
        return false;
      }
      const renderer = view.renderer;
      renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
      renderer.outputEncoding = THREE.sRGBEncoding;
      renderer.domElement.className = "spatial-canvas";
      renderer.domElement.setAttribute("aria-label", "3D waveform grid");
      host.appendChild(renderer.domElement);

      view.scene = new THREE.Scene();
      view.scene.fog = new THREE.FogExp2(0x030811, 0.028);
      // Een smalle lens (grotere brandpuntsafstand) houdt de kaarten aan de
      // rand bijna even groot als in het midden; de standaard 46° trekt een
      // brede, korte wand te veel uit elkaar.
      view.camera = new THREE.PerspectiveCamera(Number(view.options.fov) || 46, 1, 0.1, 120);
      view.raycaster = new THREE.Raycaster();
      view.pointer = new THREE.Vector2();
      // Normaal mengen, niet optellen: de scène is doorzichtig (de CSS-gradiënt
      // eronder is de achtergrond), en optellen op een leeg canvas geeft een
      // donkere rand in plaats van licht.
      view.glow = new THREE.Sprite(new THREE.SpriteMaterial({
        map: glowTexture(),
        color: 0x49f0ff,
        transparent: true,
        opacity: 0.62,
        depthWrite: false,
      }));

      view.all = tracks.slice();
      view.page = 0;
      view.followedId = null;
      // Altijd het volle raster: een pagina wisselt de nummers op deze
      // plekken, dus de scène wordt nooit opnieuw opgebouwd.
      const cardCount = grid().cards;
      const slots = cardSlots(cardCount);
      for (let index = 0; index < cardCount; index += 1) {
        const card = makeCard(slots[index], index);
        view.cards.push(card);
        view.scene.add(card.group);
      }

      resetCamera();
      resize();
      attachControls(renderer.domElement);
      if (typeof ResizeObserver === "function") {
        view.resizeObserver = new ResizeObserver(() => resize());
        view.resizeObserver.observe(host);
      }
      const selectedIndex = view.all.findIndex((track) => track.id === view.selectedId);
      view.page = pageForIndex(selectedIndex);
      applyPage(view.page);

      view.clock = performance.now() / 1000;
      animate();
      return true;
    },

    unmount() {
      view.mounted = false;
      if (view.frame) cancelAnimationFrame(view.frame);
      view.frame = 0;
      for (const off of view.listeners) off();
      view.listeners = [];
      if (view.resizeObserver) view.resizeObserver.disconnect();
      view.resizeObserver = null;
      for (const card of view.cards) {
        card.texture?.dispose();
        card.mesh.geometry.dispose();
        card.mesh.material.dispose();
        card.frame.geometry.dispose();
        card.frame.material.map?.dispose();
        card.frame.material.dispose();
        card.progress.geometry.dispose();
        card.progress.material.dispose();
        card.group.children[0]?.geometry.dispose();
        card.group.children[0]?.material.dispose();
      }
      view.cards = [];
      view.glow = null;
      if (view.renderer) {
        view.renderer.dispose();
        view.renderer.domElement.remove();
        view.renderer = null;
      }
      view.scene = null;
      view.camera = null;
      view.host = null;
    },

    setSelection(id) {
      if (!view.mounted) return;
      setSelection(Number(id));
    },

    reset() {
      if (view.mounted) resetCamera();
    },

    /* Langs de wand schuiven: een heel scherm (alle kolommen van de voorkant)
       verder of terug, voor de pijlen bij een lange wand. */
    stepScreen(direction) {
      if (!view.mounted) return pageInfo();
      const g = grid();
      const jump = Math.max(1, Math.round(g.front / Math.max(1, g.rows)));
      return applyPage(view.page + (direction < 0 ? -jump : jump));
    },

    /* Een pagina verder of terug; de scène blijft staan. */
    setPage(delta) {
      if (!view.mounted) return pageInfo();
      const step = Number(delta) || 0;
      // Terug (‹) gaat meteen naar het begin van de lijst.
      if (step < 0) return applyPage(0);
      return applyPage(view.page + Math.max(1, step));
    },

    pageInfo() {
      return pageInfo();
    },

    /* Zorg dat dit nummer op de wand staat: zit het op een andere pagina, dan
       bladert de wand ernaar toe. */
    showTrack(id) {
      if (!view.mounted) return pageInfo();
      const index = view.all.findIndex((track) => track.id === Number(id));
      if (index >= 0) {
        const page = pageForIndex(index);
        if (page !== view.page) return applyPage(page);
      }
      return pageInfo();
    },

    trackCount() {
      return view.cards.length;
    },

    libraryCount() {
      return view.all.length;
    },

    /* Voor het nakijken in de console: welke pagina, welke nummers er nu op
       de kaarten staan en of de animatielus nog loopt. */
    debug() {
      return {
        ...pageInfo(),
        followedId: view.followedId,
        frames: view.frames,
        ids: view.cards.map((card) => (card.track ? card.track.id : null)),
        // Waarmee de camera op deze wand staat: handig als een wand niet past.
        shape: grid(),
        camera: view.camera
          ? { fov: view.camera.fov, aspect: Number(view.camera.aspect.toFixed(3)) }
          : null,
        radius: view.cameraState ? Number(view.cameraState.radius.toFixed(3)) : null,
        angle: view.cameraState
          ? { theta: Number(view.cameraState.theta.toFixed(3)), phi: Number(view.cameraState.phi.toFixed(3)) }
          : null,
        target: view.cameraState
          ? [view.cameraState.target.x, view.cameraState.target.y, view.cameraState.target.z]
          : null,
      };
    },
  };

  return api;
}

window.createSpatialGrid = createSpatialGrid;
window.SpatialGrid = createSpatialGrid();
