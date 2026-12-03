/* Taal van de interface: Engels (de brontekst) of Nederlands.
 *
 * De app is in het Engels geschreven. Dit bestand vertaalt wat er op het
 * scherm komt, ook wat later verschijnt (meldingen, lijsten, panelen):
 *
 * - exacte zinnen en knoppen via een woordenboek;
 * - zinnen met een getal of naam erin via patronen ("Saved {} in {}");
 * - alinea's met opmaak (<b>, <code>) in hun geheel, zodat de zinsvolgorde
 *   in het Nederlands klopt.
 *
 * Jouw eigen gegevens (projectnamen, paden, labels, samples) worden nooit
 * vertaald. Terugschakelen naar Engels zet alles terug zonder te herladen.
 */
"use strict";

(function () {
  const SKIP = [
    "script", "style", "code", "kbd", "textarea", "[translate='no']", ".notranslate",
    "#drawerTitle", ".title", ".file", ".detail-path", ".render-file", ".sample-list", ".tag-list",
    ".facet-btn span:first-child", ".label-chip", ".label-name", ".label-pill", "[data-set-label]",
    ".dup-name", ".folder-name", ".pp-insert-name", ".pp-fx", ".ses-clip-name", ".ses-name",
    "#relaxTitle", "#playerTitle", "#musicNow", ".music-album-name", ".music-track-name",
    ".music-library-name", ".music-album-note", ".review-title", ".review-file", ".studio-peer-open",
    ".search-suggest", ".pp-name", ".path", ".row-menu-label", ".palette-project",
    ".maint-name:not(.maint-static)", ".maint-path",
  ].join(",");
  const ATTRS = ["title", "placeholder", "aria-label"];

  const state = {
    lang: "en",
    exact: new Map(),
    html: new Map(),
    patterns: [],
    index: new Map(), // woord -> patronen waar het in voorkomt, om snel te zoeken
    original: new WeakMap(), // tekstknoop -> Engelse tekst
    originalAttr: new WeakMap(), // element -> {attr: Engelse tekst}
    originalHtml: new Map(), // element -> Engelse innerHTML
    written: new WeakMap(), // tekstknoop -> wat wij er zelf in zetten
    observer: null,
  };

  const norm = (text) => String(text).replace(/\s+/g, " ").trim();

  function compile(template, output) {
    const parts = template.split("{}");
    const escaped = parts.map((part) => part.replace(/[.*+?^$()|[\]\\]/g, "\\$&"));
    // "{} project{}": een {} direct achter een letter is een meervouds-s, geen
    // vrije tekst. Anders slokt hij de rest van de regel op ("1 project · 1
    // unique · …" werd "1 projecten").
    let source = escaped[0];
    for (let index = 1; index < escaped.length; index += 1) {
      source += /[A-Za-z]$/.test(parts[index - 1]) ? "([a-z]{0,3})" : "(.*?)";
      source += escaped[index];
    }
    // "{} files", "{} reviewed": vooraan staat een getal (of grootte), geen willekeurige zin.
    if (/^\{\} [A-Za-z/]/.test(template) && !template.startsWith("{} in ")) source = source.replace(/^\(\.\*\?\)/, "([\\d][\\d.,]*(?: ?[KMGT]?B)?)");
    const regex = new RegExp(`^${source}$`, "s");
    const words = (template.match(/[A-Za-z]{4,}/g) || []).map((word) => word.toLowerCase());
    return { regex, output, words, template };
  }

  function load(dict) {
    state.exact = new Map(Object.entries(dict.exact || {}).map(([key, value]) => [norm(key), value]));
    state.html = new Map(Object.entries(dict.html || {}).map(([key, value]) => [norm(key), value]));
    state.patterns = (dict.patterns || []).map(([template, output]) => compile(norm(template), output));
    state.index = new Map();
    for (const pattern of state.patterns) {
      const key = pattern.words[0] || "*";
      if (!state.index.has(key)) state.index.set(key, []);
      state.index.get(key).push(pattern);
    }
  }

  function fill(output, values) {
    return output.replace(/\{(\d+)(?:\?([^:}]*):([^}]*))?\}/g, (match, number, yes, no) => {
      const value = values[Number(number)] ?? "";
      if (yes !== undefined) return value ? yes : no;
      const whole = translate(value);
      if (whole !== null) return whole;
      // Opsommingen ("2 with their own settings, 1 not installed"): per stuk.
      if (value.includes(", ")) return value.split(", ").map((part) => translate(part) ?? part).join(", ");
      return value;
    });
  }

  /* Eén stuk tekst; geeft de vertaling, of null als er niets te vertalen is. */
  function translate(text) {
    if (state.lang === "en") return null;
    const key = norm(text);
    if (!key || !/[A-Za-z]/.test(key)) return null;
    const hit = state.exact.get(key);
    if (hit !== undefined) return hit;
    const words = new Set((key.match(/[A-Za-z]{4,}/g) || []).map((word) => word.toLowerCase()));
    const candidates = [];
    for (const word of words) {
      const list = state.index.get(word);
      if (list) candidates.push(...list);
    }
    if (state.index.has("*")) candidates.push(...state.index.get("*"));
    for (const pattern of candidates) {
      const match = pattern.regex.exec(key);
      if (match) return fill(pattern.output, match.slice(1));
    }
    // Lijstjes als "12 projects · 3 albums": per stuk.
    if (key.includes(" · ")) {
      const pieces = key.split(" · ");
      const done = pieces.map((piece) => translate(piece));
      if (done.some((piece) => piece !== null)) {
        return pieces.map((piece, i) => done[i] ?? piece).join(" · ");
      }
    }
    // Een melding van de server begint soms met een kleine letter of eindigt met een punt.
    const bare = key.replace(/\.$/, "");
    if (bare !== key && state.exact.has(bare)) return `${state.exact.get(bare)}.`;
    const capital = key.charAt(0).toUpperCase() + key.slice(1);
    if (capital !== key && state.exact.has(capital)) return state.exact.get(capital);
    return null;
  }

  function skipped(element) {
    return Boolean(element.closest && element.closest(SKIP));
  }

  function textNode(node) {
    if (state.written.get(node) === node.nodeValue) return;
    const english = state.original.get(node);
    if (english !== undefined && state.written.get(node) !== node.nodeValue) {
      // De app heeft er zelf nieuwe tekst in gezet: dat is de nieuwe Engelse bron.
      state.original.delete(node);
    }
    const source = node.nodeValue;
    const result = translate(source);
    if (result === null) return;
    const lead = source.match(/^\s*/)[0];
    const tail = source.match(/\s*$/)[0];
    state.original.set(node, source);
    const value = lead + result + tail;
    state.written.set(node, value);
    node.nodeValue = value;
  }

  function attributes(element) {
    for (const name of ATTRS) {
      const value = element.getAttribute(name);
      if (!value) continue;
      const saved = state.originalAttr.get(element) || {};
      if (saved[`_${name}`] === value) continue; // al door ons vertaald
      const result = translate(value);
      if (result === null) continue;
      saved[name] = value;
      saved[`_${name}`] = result;
      state.originalAttr.set(element, saved);
      element.setAttribute(name, result);
    }
  }

  function element(el) {
    if (el.nodeType !== 1) return;
    // Een tekstvak houdt zijn inhoud onvertaald, maar de placeholder is
    // gewoon een zin uit de bron en hoort wel mee te wisselen.
    if (el.matches("textarea")) attributes(el);
    if (skipped(el)) return;
    attributes(el);
    // Alinea's met opmaak in hun geheel, anders klopt de zinsvolgorde niet.
    if (el.children.length && !el.matches("select, ul, ol, table, tbody, thead, tr, dl, nav, section, main, aside, header, footer, dialog, form, div.layout")) {
      const html = norm(el.innerHTML);
      const hit = state.html.get(html);
      if (hit !== undefined) {
        if (!state.originalHtml.has(el)) state.originalHtml.set(el, el.innerHTML);
        el.innerHTML = hit;
        return;
      }
    }
    for (const child of el.childNodes) {
      if (child.nodeType === 3) textNode(child);
      else if (child.nodeType === 1) element(child);
    }
  }

  function translateTree(root) {
    if (state.lang === "en" || !root) return;
    if (root.nodeType === 3) {
      if (root.parentElement && !skipped(root.parentElement)) textNode(root);
      return;
    }
    element(root);
  }

  function restore() {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const english = state.original.get(node);
      if (english !== undefined && state.written.get(node) === node.nodeValue) node.nodeValue = english;
      state.original.delete(node);
      state.written.delete(node);
    }
    for (const el of document.querySelectorAll("[title], [placeholder], [aria-label]")) {
      const saved = state.originalAttr.get(el);
      if (!saved) continue;
      for (const name of ATTRS) {
        if (saved[name] !== undefined && el.getAttribute(name) === saved[`_${name}`]) el.setAttribute(name, saved[name]);
      }
      state.originalAttr.delete(el);
    }
    for (const [el, html] of state.originalHtml) {
      if (el.isConnected) el.innerHTML = html;
    }
    state.originalHtml.clear();
  }

  function observe() {
    if (state.observer) return;
    state.observer = new MutationObserver((mutations) => {
      if (state.lang === "en") return;
      for (const mutation of mutations) {
        if (mutation.type === "childList") {
          for (const node of mutation.addedNodes) translateTree(node);
        } else if (mutation.type === "characterData") {
          translateTree(mutation.target);
        } else if (mutation.type === "attributes" && mutation.target.nodeType === 1 && !skipped(mutation.target)) {
          attributes(mutation.target);
        }
      }
    });
    state.observer.observe(document.documentElement, {
      childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS,
    });
  }

  function setLanguage(lang) {
    const next = lang === "nl" ? "nl" : "en";
    if (next === state.lang) return;
    if (next === "en") {
      state.lang = "en";
      restore();
    } else {
      state.lang = "nl";
      if (window.DAWSCANNER_NL) load(window.DAWSCANNER_NL);
      translateTree(document.body);
      document.title = "DAWScanner";
    }
    document.documentElement.lang = next;
  }

  window.dawscannerI18n = {
    setLanguage,
    get lang() { return state.lang; },
    translate: (root) => translateTree(root),
    t: (text) => translate(text) ?? text,
    // Een stuk tekst met opmaak (<b>…</b>) in zijn geheel, zoals de ⓘ-uitleg.
    html: (markup) => (state.lang === "en" ? markup : state.html.get(norm(markup)) ?? markup),
  };

  const start = () => {
    observe();
    setLanguage(document.documentElement.lang);
  };
  // Meteen beginnen: wat de parser hierna nog toevoegt, ziet de observer.
  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start);
})();
