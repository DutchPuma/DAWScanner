/* Het eerste-startscherm: één rustige, donkere kennismaking voordat de
   bibliotheek wordt ingesteld. Het is geen tour en geen instellingenscherm —
   alleen de vraag: waar staan je projecten? Dezelfde kaart is later terug te
   openen via Instellingen → Weergave → Welcome screen. */
"use strict";

(function () {
  const KEY = "dawscanner.bootSeen";
  const screen = document.getElementById("bootScreen");
  if (!screen) return;
  const start = document.getElementById("bootStart");
  const skip = document.getElementById("bootSkip");
  let lastFocus = null;
  let focusTimer = 0;
  let backgroundObserver = null;
  const supportsInert = "inert" in HTMLElement.prototype;
  const inerted = new Set();
  const ariaHidden = new Map();

  function inertBackgroundChild(element) {
    if (element === screen || element.tagName === "SCRIPT" || element.inert) return;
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

  function focusWhenVisible(element) {
    if (!element || !element.isConnected || typeof element.focus !== "function" || element.tabIndex < 0) return false;
    if (element.disabled || element.closest("[aria-disabled='true']")) return false;
    if (element.getClientRects().length === 0 || getComputedStyle(element).visibility === "hidden") return false;
    if (element.closest("[inert]")) return false;
    element.focus({ preventScroll: true });
    return document.activeElement === element;
  }

  function focusAnyVisibleControl() {
    for (const element of document.querySelectorAll("button, [href], input, select, textarea, [tabindex]")) {
      if (element.closest("#bootScreen")) continue;
      if (focusWhenVisible(element)) return true;
    }
    return false;
  }

  function seen() {
    try {
      return localStorage.getItem(KEY) === "1";
    } catch (error) {
      return false;
    }
  }

  function remember() {
    try {
      localStorage.setItem(KEY, "1");
    } catch (error) {
      /* opslag geblokkeerd: dan blijft de kaart bij de volgende start komen */
    }
  }

  function show(returnFocus = null) {
    lastFocus = returnFocus || document.activeElement;
    screen.hidden = false;
    document.body.classList.add("boot-open");
    setBackgroundInert(true);
    clearTimeout(focusTimer);
    focusTimer = setTimeout(() => start && start.focus({ preventScroll: true }), 60);
  }

  function close() {
    if (screen.hidden) return;
    clearTimeout(focusTimer);
    screen.hidden = true;
    document.body.classList.remove("boot-open");
    setBackgroundInert(false);
    remember();
    const target = lastFocus;
    lastFocus = null;
    if (!focusWhenVisible(target)) {
      focusWhenVisible(document.getElementById("settingsBtn")) ||
        focusWhenVisible(document.getElementById("homeBtn")) ||
        focusAnyVisibleControl();
    }
  }

  function shouldShow() {
    return !seen();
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
    if (event.key === "Escape") {
      event.preventDefault();
      close();
      return;
    }
    // Houd de focus binnen het scherm. De main is focusbaar zodat PageDown
    // en de pijltjes de kaarten op een lage viewport kunnen bereiken.
    const main = screen.querySelector(".boot-main");
    if (event.key === "Tab" && start && skip && main) {
      const cycle = [main, start, skip];
      const index = cycle.indexOf(document.activeElement);
      if (index !== -1) {
        event.preventDefault();
        const step = event.shiftKey ? -1 : 1;
        cycle[(index + step + cycle.length) % cycle.length].focus();
      }
    }
  });

  window.dawscannerBoot = { show, close, shouldShow };
})();
