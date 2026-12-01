const pagesTrack = document.getElementById("pages-track");
const pageDots = [...document.querySelectorAll("#page-dots button")];
const actionTitle = document.getElementById("action-title");
const actionBody = document.getElementById("action-body");
const SWIPE_DISTANCE_PX = 40;
let currentPage = 0;
let pageSwipe = null;
let installedApps = [];
let latestFindId = 0;
let findTimer = null;
let frontApp = null;

function showPage(index) {
  currentPage = index;
  pagesTrack.style.transform = `translateX(${-index * 100}%)`;
  pageDots.forEach((dot, dotIndex) => dot.setAttribute("aria-current", String(dotIndex === index)));
}

pageDots.forEach((dot, index) => dot.addEventListener("click", () => { haptic(); showPage(index); }));

function startPageSwipe(event) {
  const touch = event.touches[0];
  const startedOnRemoteKey = currentPage === 0 && event.target.closest("button") && !event.target.closest("#page-dots");
  pageSwipe = startedOnRemoteKey || event.touches.length > 1 ? null : { x: touch.clientX, y: touch.clientY };
}

function movePageSwipe(event) {
  if (!pageSwipe) return;
  const touch = event.touches[0];
  const deltaX = touch.clientX - pageSwipe.x;
  const deltaY = touch.clientY - pageSwipe.y;
  if (Math.abs(deltaX) > SWIPE_DISTANCE_PX && Math.abs(deltaX) > Math.abs(deltaY) * 1.5) {
    const nextPage = deltaX < 0 ? Math.min(1, currentPage + 1) : Math.max(0, currentPage - 1);
    if (nextPage !== currentPage) {
      haptic();
      showPage(nextPage);
    }
    pageSwipe = null;
  }
}

[document.getElementById("pages"), document.getElementById("page-dots")].forEach(element => {
  element.addEventListener("touchstart", startPageSwipe, { passive: true });
  element.addEventListener("touchmove", movePageSwipe, { passive: true });
});

function readRecent(key) {
  try { return JSON.parse(localStorage.getItem(key)) || []; } catch { return []; }
}

function rememberRecent(key, value) {
  const recent = [value, ...readRecent(key).filter(item => item !== value)].slice(0, 8);
  try { localStorage.setItem(key, JSON.stringify(recent)); } catch {}
}

function escapeText(value) {
  return String(value).replace(/[&<>"']/g, character => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}

function openActionSheet(title, html) {
  actionTitle.textContent = title;
  actionBody.innerHTML = html;
  document.body.classList.add("action-open");
}

function closeActionSheet() {
  if (document.activeElement && document.activeElement.tagName === "INPUT") document.activeElement.blur();
  document.body.classList.remove("action-open");
}

document.getElementById("action-cancel").addEventListener("click", closeActionSheet);
document.getElementById("action-scrim").addEventListener("click", closeActionSheet);

function deckAction(action, details = {}) {
  send({ type: "deck", action, ...details });
}

function listButton(attributes, title, detail) {
  return `<button ${attributes}>${escapeText(title)}${detail ? `<small>${escapeText(detail)}</small>` : ""}</button>`;
}

const LONG_PRESS_MS = 550;
const pinGlyph = '<svg class="glyph"><use href="#g-pin"/></svg>';
let pinnedApp = readText("pinnedApp");
let pinnedSite = readText("pinnedSite");

function readText(key) {
  try { return localStorage.getItem(key) || ""; } catch { return ""; }
}

function writeText(key, value) {
  try {
    if (value) localStorage.setItem(key, value); else localStorage.removeItem(key);
  } catch {}
}

function pickRow(attribute, value, title, detail, pinned) {
  const safeValue = escapeText(value);
  return `<div class="pick"><button class="pick-main" data-${attribute}="${safeValue}">${escapeText(title)}${detail ? `<small>${escapeText(detail)}</small>` : ""}</button><button class="pin-toggle" data-pin-${attribute}="${safeValue}" aria-pressed="${pinned}" aria-label="${pinned ? "Unpin" : "Pin to tile"}">${pinGlyph}</button></div>`;
}

function siteHost(address) {
  try { return new URL(address).hostname.replace(/^www\./, ""); } catch { return ""; }
}

function isSearchAddress(address) {
  return address.startsWith("https://www.google.com/search?");
}

function tileIconSources(kind, value) {
  if (kind === "app") return [`/app-icon?name=${encodeURIComponent(value)}&token=${encodeURIComponent(token)}`];
  if (isSearchAddress(value)) return [];
  const host = (() => { try { return new URL(value).host; } catch { return ""; } })();
  return host ? [`https://${host}/apple-touch-icon.png`, `https://${host}/favicon.ico`] : [];
}

function showTileIcon(tile, sources, letter) {
  const fallback = () => {
    const badge = document.createElement("span");
    badge.className = "tile-letter";
    badge.textContent = (letter || "?").slice(0, 1).toUpperCase();
    const image = tile.querySelector(".tile-icon");
    if (image) image.replaceWith(badge);
  };
  const image = tile.querySelector(".tile-icon");
  const remaining = [...sources];
  const tryNext = () => {
    const source = remaining.shift();
    if (!source) { fallback(); return; }
    image.src = source;
  };
  image.addEventListener("error", tryNext);
  image.addEventListener("load", () => { if (image.naturalWidth < 16) tryNext(); });
  tryNext();
}

function renderPinnedTiles() {
  const appTile = document.querySelector('[data-deck="openApp"]');
  const siteTile = document.querySelector('[data-deck="openWebsite"]');
  appTile.classList.toggle("pinned", Boolean(pinnedApp));
  siteTile.classList.toggle("pinned", Boolean(pinnedSite));
  if (pinnedApp) {
    appTile.innerHTML = `<img class="tile-icon" alt=""><span>${escapeText(pinnedApp)}</span><svg class="pin-badge glyph"><use href="#g-pin"/></svg>`;
    showTileIcon(appTile, tileIconSources("app", pinnedApp), pinnedApp);
  } else {
    appTile.innerHTML = '<svg class="glyph"><use href="#g-apps"/></svg><span>Open App</span>';
  }
  if (pinnedSite) {
    const label = isSearchAddress(pinnedSite) ? siteLabel(pinnedSite) : siteHost(pinnedSite);
    siteTile.innerHTML = `<img class="tile-icon" alt=""><span>${escapeText(label)}</span><svg class="pin-badge glyph"><use href="#g-pin"/></svg>`;
    showTileIcon(siteTile, tileIconSources("site", pinnedSite), label);
  } else {
    siteTile.innerHTML = '<svg class="glyph"><use href="#g-globe"/></svg><span>Open Website</span>';
  }
}

function setPinnedApp(name) {
  pinnedApp = name;
  writeText("pinnedApp", name);
  renderPinnedTiles();
}

function setPinnedSite(address) {
  pinnedSite = address;
  writeText("pinnedSite", address);
  renderPinnedTiles();
}

function renderAppList(names) {
  installedApps = names || [];
  const list = document.getElementById("app-list");
  if (!list) return;
  const query = document.getElementById("app-search").value.trim().toLowerCase();
  const recent = readRecent("recentApps").filter(name => installedApps.includes(name));
  const matching = installedApps.filter(name => name.toLowerCase().includes(query));
  const ordered = query ? matching : [...recent, ...installedApps.filter(name => !recent.includes(name))];
  const pinnedFirst = !query && pinnedApp && installedApps.includes(pinnedApp) ? [pinnedApp, ...ordered.filter(name => name !== pinnedApp)] : ordered;
  list.innerHTML = pinnedFirst.length
    ? pinnedFirst.map(name => pickRow("app", name, name, name === pinnedApp ? "Pinned to the tile" : !query && recent.includes(name) ? "Recent" : "", name === pinnedApp)).join("")
    : `<p class="empty-note">${installedApps.length ? "No matching apps" : "Loading apps…"}</p>`;
}

function openAppSheet() {
  openActionSheet("Open App", `<input class="field" id="app-search" type="search" placeholder="Search apps" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false"><div class="list" id="app-list"></div>`);
  const search = document.getElementById("app-search");
  search.addEventListener("input", () => renderAppList(installedApps));
  document.getElementById("app-list").addEventListener("click", event => {
    const pin = event.target.closest("[data-pin-app]");
    if (pin) {
      haptic();
      setPinnedApp(pin.dataset.pinApp === pinnedApp ? "" : pin.dataset.pinApp);
      renderAppList(installedApps);
      return;
    }
    const button = event.target.closest("[data-app]");
    if (!button) return;
    deckAction("openApp", { name: button.dataset.app });
    rememberRecent("recentApps", button.dataset.app);
    closeActionSheet();
  });
  renderAppList(installedApps);
  deckAction("listApps");
  search.focus();
}

function websiteAddress(input) {
  const text = input.trim();
  if (!text) return null;
  if (/^https?:\/\//i.test(text)) return text;
  if (!/\s/.test(text) && /^[^\s/]+\.[a-z]{2,}(\/.*)?$/i.test(text)) return `https://${text}`;
  return `https://www.google.com/search?q=${encodeURIComponent(text)}`;
}

function siteLabel(address) {
  const search = address.match(/^https:\/\/www\.google\.com\/search\?q=(.*)$/);
  if (search) return `Search "${decodeURIComponent(search[1])}"`;
  return address.replace(/^https?:\/\//, "");
}

function renderSiteList() {
  const list = document.getElementById("site-list");
  if (!list) return;
  const recent = readRecent("recentSites");
  const sites = pinnedSite ? [pinnedSite, ...recent.filter(site => site !== pinnedSite)] : recent;
  list.innerHTML = sites.map(site => pickRow("site", site, siteLabel(site), site === pinnedSite ? "Pinned to the tile" : "", site === pinnedSite)).join("");
  document.getElementById("site-list-label").hidden = sites.length === 0;
}

function openWebsiteSheet() {
  openActionSheet("Open Website", `<form class="field-row" id="site-form" novalidate><input class="field" id="site-input" type="text" inputmode="url" placeholder="Website or search" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" enterkeyhint="go"><button type="submit">Open</button></form><p class="list-label" id="site-list-label">Recent · tap the pin to keep one on the tile</p><div class="list" id="site-list"></div>`);
  renderSiteList();
  const openSite = address => {
    if (!address) return;
    deckAction("openUrl", { url: address });
    rememberRecent("recentSites", address);
    closeActionSheet();
  };
  document.getElementById("site-form").addEventListener("submit", event => {
    event.preventDefault();
    openSite(websiteAddress(document.getElementById("site-input").value));
  });
  document.getElementById("site-list").addEventListener("click", event => {
    const pin = event.target.closest("[data-pin-site]");
    if (pin) {
      haptic();
      setPinnedSite(pin.dataset.pinSite === pinnedSite ? "" : pin.dataset.pinSite);
      renderSiteList();
      return;
    }
    const button = event.target.closest("[data-site]");
    if (button) openSite(button.dataset.site);
  });
  document.getElementById("site-input").focus();
}

function renderQuitChoices(app) {
  frontApp = app;
  const body = document.getElementById("quit-body");
  if (!body) return;
  if (!app) {
    body.innerHTML = '<p class="empty-note">Couldn\'t tell which app is in front.</p>';
    return;
  }
  const name = escapeText(app.name);
  body.innerHTML = `<p class="front-app">In front on the Mac<b>${name}</b></p><button class="big-button danger" id="quit-app-button">Quit ${name}</button><button class="big-button" id="close-window-button">Close ${name}'s Window</button>`;
  document.getElementById("quit-app-button").addEventListener("click", () => { haptic(); deckAction("quitApp", { pid: frontApp.pid }); closeActionSheet(); });
  document.getElementById("close-window-button").addEventListener("click", () => { haptic(); deckAction("closeWindow", { pid: frontApp.pid }); closeActionSheet(); });
}

function openQuitSheet() {
  openActionSheet("Quit", '<div id="quit-body" style="display:grid;gap:12px"><p class="empty-note">Checking which app is in front…</p></div>');
  deckAction("frontApp");
}

function renderFindResults(id, results) {
  if (id !== latestFindId) return;
  const list = document.getElementById("find-list");
  if (!list) return;
  list.innerHTML = results && results.length
    ? results.map(result => listButton(`data-path="${escapeText(result.path)}"`, result.name, result.folder)).join("")
    : '<p class="empty-note">Nothing found</p>';
}

function openFindSheet() {
  openActionSheet("Find in Finder", `<input class="field" id="find-input" type="search" placeholder="File or folder name" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" enterkeyhint="search"><div class="list" id="find-list"></div>`);
  const input = document.getElementById("find-input");
  input.addEventListener("input", () => {
    clearTimeout(findTimer);
    const query = input.value.trim();
    if (!query) {
      document.getElementById("find-list").innerHTML = "";
      return;
    }
    findTimer = setTimeout(() => {
      latestFindId += 1;
      deckAction("find", { query, id: latestFindId });
    }, 300);
  });
  document.getElementById("find-list").addEventListener("click", event => {
    const button = event.target.closest("[data-path]");
    if (!button) return;
    deckAction("reveal", { path: button.dataset.path });
    closeActionSheet();
  });
  input.focus();
}

const deckActions = {
  screenshot: () => send({ type: "shortcut", name: "screenshot" }),
  record: () => send({ type: "shortcut", name: "record_screen" }),
  stopRecording: () => send({ type: "shortcut", name: "stop_recording" }),
  missionControl: () => deckAction("missionControl"),
  showDesktop: () => deckAction("showDesktop"),
  find: openFindSheet,
  openApp: () => {
    if (!pinnedApp) { openAppSheet(); return; }
    deckAction("openApp", { name: pinnedApp });
    rememberRecent("recentApps", pinnedApp);
  },
  openWebsite: () => {
    if (!pinnedSite) { openWebsiteSheet(); return; }
    deckAction("openUrl", { url: pinnedSite });
    rememberRecent("recentSites", pinnedSite);
  },
  quit: openQuitSheet,
};

document.getElementById("quit-key-button").addEventListener("click", () => {
  haptic();
  openQuitSheet();
});

const longPressSheets = { openApp: openAppSheet, openWebsite: openWebsiteSheet };

document.querySelectorAll("[data-deck]").forEach(tile => {
  let longPressTimer = null;
  let longPressed = false;
  const endPress = () => {
    tile.classList.remove("pressed");
    clearTimeout(longPressTimer);
  };
  tile.addEventListener("pointerdown", () => {
    tile.classList.add("pressed");
    longPressed = false;
    const sheet = longPressSheets[tile.dataset.deck];
    if (sheet) {
      longPressTimer = setTimeout(() => {
        longPressed = true;
        haptic();
      }, LONG_PRESS_MS);
    }
  });
  ["pointerup", "pointercancel", "pointerleave"].forEach(type => tile.addEventListener(type, endPress));
  tile.addEventListener("contextmenu", event => event.preventDefault());
  tile.addEventListener("click", () => {
    if (longPressed) {
      longPressed = false;
      longPressSheets[tile.dataset.deck]();
      return;
    }
    haptic();
    deckActions[tile.dataset.deck]();
  });
});

renderPinnedTiles();

showPage(0);
setMode(mode);
applyPreviewSetting();
connect();
