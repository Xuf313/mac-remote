const buttonBar = document.getElementById("button-bar");
const buttonKeys = document.getElementById("button-keys");
const deckGrid = document.getElementById("deck-grid");
const customizeBanner = document.getElementById("customize-banner");
const DRAG_DELAY_MS = 160;
const DRAG_SLOP_PX = 8;
const DECK_FILL_ROWS = 4;
const BAR_DIVIDERS_BEFORE = [2, 4, 6, 8];
const MODIFIER_SYMBOLS = { control: "⌃", option: "⌥", shift: "⇧", command: "⌘" };
const MODIFIER_NAMES = ["control", "option", "shift", "command"];
const KEY_LABELS = {
  return: "Return ↩", tab: "Tab ⇥", space: "Space", delete: "Delete ⌫", forward_delete: "Forward Delete ⌦", escape: "Esc",
  left: "← Left", right: "→ Right", up: "↑ Up", down: "↓ Down", home: "Home", end: "End", page_up: "Page Up", page_down: "Page Down",
};
const KEY_SYMBOLS = { return: "↩", tab: "⇥", space: "␣", delete: "⌫", forward_delete: "⌦", escape: "esc", left: "←", right: "→", up: "↑", down: "↓", home: "↖", end: "↘", page_up: "⇞", page_down: "⇟" };
const COMBO_KEYS = [
  ..."abcdefghijklmnopqrstuvwxyz".split(""), ..."0123456789".split(""),
  "return", "tab", "space", "delete", "forward_delete", "escape", "left", "right", "up", "down", "home", "end", "page_up", "page_down",
  ...Array.from({ length: 12 }, (_, index) => `f${index + 1}`),
  "-", "=", "[", "]", ";", "'", ",", ".", "/", "\\", "`",
];
const ACTION_KINDS = {
  builtin: "Remote Action",
  app: "Open App",
  website: "Open Website",
  combo: "Keyboard Shortcut",
  text: "Type Text",
  shortcut: "Run a Mac Shortcut",
  media: "Media & Volume",
};
const shortcutKey = name => () => send({ type: "shortcut", name });
const BUILTIN_ACTIONS = {
  keyboard: { label: "Keyboard", icon: "keyboard", onClick: true, run: () => toggleKeyboard() },
  center: { label: "Center", icon: "center", run: () => send({ type: "center" }) },
  rightClick: { label: "Right Click", icon: "mouse", run: () => send({ type: "click", button: "right", clickState: 1 }) },
  drag: { label: "Hold to Drag", icon: "drag", hold: true },
  escape: { label: "Esc", icon: "esc", run: () => send({ type: "key", name: "escape" }) },
  return: { label: "Return", icon: "return", run: () => send({ type: "key", name: "enter" }) },
  fullscreen: { label: "Full Screen", icon: "fullscreen", run: shortcutKey("fullscreen") },
  browserBack: { label: "Back", icon: "arrow-left", run: shortcutKey("browser_back") },
  browserForward: { label: "Forward", icon: "arrow-right", run: shortcutKey("browser_forward") },
  previousTab: { label: "Previous Tab", icon: "tab-previous", run: shortcutKey("previous_tab") },
  nextTab: { label: "Next Tab", icon: "tab-next", run: shortcutKey("next_tab") },
  previousDesktop: { label: "Previous Desktop", icon: "space-previous", run: shortcutKey("previous_space") },
  nextDesktop: { label: "Next Desktop", icon: "space-next", run: shortcutKey("next_space") },
  closeWindow: { label: "Close", icon: "close", run: shortcutKey("close_window") },
  quitSheet: { label: "Quit", icon: "quit", onClick: true, danger: true, run: () => openQuitSheet() },
  findSheet: { label: "Find in Finder", icon: "find", onClick: true, run: () => openFindSheet() },
  openAppPicker: { label: "Open App", icon: "apps", onClick: true, run: () => openAppSheet() },
  openWebsitePicker: { label: "Open Website", icon: "globe", onClick: true, run: () => openWebsiteSheet() },
  missionControl: { label: "Mission Control", icon: "mission", run: () => deckAction("missionControl") },
  showDesktop: { label: "Show Desktop", icon: "desktop", run: () => deckAction("showDesktop") },
  screenshot: { label: "Screenshot", icon: "screenshot", run: shortcutKey("screenshot") },
  record: { label: "Record Screen", icon: "record", run: shortcutKey("record_screen") },
  stopRecording: { label: "Stop Recording", icon: "stop", run: shortcutKey("stop_recording") },
  lock: { label: "Lock Screen", icon: "lock", run: () => send({ type: "combo", key: "q", modifiers: ["control", "command"] }) },
  presentation: { label: "Presentation Mode", icon: "play-circle", onClick: true, run: () => openPresentation() },
};
const MEDIA_ACTIONS = {
  play_pause: { label: "Play / Pause", icon: "play-pause" },
  next: { label: "Next", icon: "next" },
  previous: { label: "Previous", icon: "previous" },
  volume_up: { label: "Volume Up", icon: "plus", repeat: true },
  volume_down: { label: "Volume Down", icon: "minus", repeat: true },
  mute: { label: "Mute", icon: "mute" },
};
const ICON_CHOICES = ["command", "star", "bolt", "heart", "moon", "lock", "text", "music", "layers", "play-pause", "play-circle", "screenshot", "record", "mission", "desktop", "globe", "apps", "find", "keyboard", "return", "mute", "fullscreen", "close", "quit", "remote", "mouse", "drag", "center", "arrow-left", "arrow-right", "tab-previous", "tab-next", "space-previous", "space-next", "plus", "minus"];
const COLORS = { gray: "", white: "#ffffff", blue: "#0a84ff", green: "#30d158", orange: "#ff9f0a", red: "#ff453a", purple: "#bf5af2", pink: "#ff375f", teal: "#40c8e0", indigo: "#5e5ce6" };
const builtin = (name, extra = {}) => ({ label: "", icon: "", color: "gray", ...extra, action: { kind: "builtin", name } });
const media = (name, extra = {}) => ({ label: "", icon: "", color: "gray", ...extra, action: { kind: "media", name } });
const DEFAULT_LAYOUT = {
  bar: ["escape", "fullscreen", "browserBack", "browserForward", "previousTab", "nextTab", "previousDesktop", "nextDesktop", "return"].map(name => builtin(name)),
  keys: ["keyboard", "center", "closeWindow", "quitSheet"].map(name => builtin(name)),
  round: [builtin("rightClick"), builtin("drag"), media("mute"), media("previous"), media("play_pause", { color: "white" }), media("next")],
  deck: ["screenshot", "record", "stopRecording", "missionControl", "showDesktop", "findSheet", "openAppPicker", "openWebsitePicker", "quitSheet"].map(name => builtin(name)),
};
const SLOT_COUNTS = { bar: 9, keys: 4, round: 6 };
let buttonLayout = loadButtonLayout();
let customizing = false;
let macShortcutNames = null;
let editorDraft = null;
let editorTarget = null;
let deckDrag = null;

function newButtonId() {
  return `button-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

function withIds(buttons) {
  return buttons.map(button => ({ ...button, id: newButtonId() }));
}

function validButton(button) {
  if (!button || typeof button !== "object" || !button.action || !ACTION_KINDS[button.action.kind]) return false;
  if (button.action.kind === "builtin" && !BUILTIN_ACTIONS[button.action.name]) return false;
  if (button.action.kind === "media" && !MEDIA_ACTIONS[button.action.name]) return false;
  return true;
}

function freshDefaults() {
  return Object.fromEntries(Object.entries(DEFAULT_LAYOUT).map(([area, buttons]) => [area, withIds(JSON.parse(JSON.stringify(buttons)))]));
}

function loadButtonLayout() {
  const defaults = freshDefaults();
  let stored = null;
  try { stored = JSON.parse(localStorage.getItem("buttonLayout")); } catch {}
  if (!stored || typeof stored !== "object") return migrateOldButtons(defaults);
  const layout = {};
  for (const area of Object.keys(defaults)) {
    const items = Array.isArray(stored[area]) ? stored[area] : [];
    if (SLOT_COUNTS[area]) {
      layout[area] = defaults[area].map((fallback, index) => validButton(items[index]) ? { ...items[index], id: items[index].id || newButtonId() } : fallback);
    } else {
      layout[area] = Array.isArray(stored[area]) ? items.filter(validButton).map(item => ({ ...item, id: item.id || newButtonId() })) : defaults[area];
    }
  }
  return layout;
}

function migrateOldButtons(layout) {
  const pinnedApp = localStorage.getItem("pinnedApp");
  const pinnedSite = localStorage.getItem("pinnedSite");
  if (pinnedApp) layout.deck.push({ id: newButtonId(), label: "", icon: "", color: "gray", action: { kind: "app", name: pinnedApp } });
  if (pinnedSite) layout.deck.push({ id: newButtonId(), label: "", icon: "", color: "gray", action: { kind: "website", url: pinnedSite } });
  const oldCustom = readList("customButtons", []).filter(item => item && item.action && item.action.kind !== "system");
  layout.deck.push(...oldCustom.filter(validButton).map(item => ({ ...item, id: newButtonId() })));
  return layout;
}

function saveButtonLayout() {
  try { localStorage.setItem("buttonLayout", JSON.stringify(buttonLayout)); } catch {}
}

function keySymbol(key) {
  return KEY_SYMBOLS[key] || key.toUpperCase();
}

function comboText(action) {
  return MODIFIER_NAMES.filter(name => (action.modifiers || []).includes(name)).map(name => MODIFIER_SYMBOLS[name]).join("") + keySymbol(action.key || "");
}

function defaultLabel(action) {
  if (action.kind === "builtin") return (BUILTIN_ACTIONS[action.name] || {}).label || "Action";
  if (action.kind === "media") return (MEDIA_ACTIONS[action.name] || {}).label || "Media";
  if (action.kind === "combo") return comboText(action);
  if (action.kind === "app") return action.name || "App";
  if (action.kind === "website") return isSearchAddress(action.url || "") ? siteLabel(action.url) : siteHost(action.url || "") || "Website";
  if (action.kind === "text") return (action.value || "Text").split("\n")[0].slice(0, 24);
  return action.name || "Shortcut";
}

function defaultIcon(action) {
  if (action.kind === "builtin") return (BUILTIN_ACTIONS[action.name] || {}).icon || "bolt";
  if (action.kind === "media") return (MEDIA_ACTIONS[action.name] || {}).icon || "music";
  if (action.kind === "app" || action.kind === "website") return "auto";
  if (action.kind === "combo") return "combo";
  if (action.kind === "text") return "text";
  return "layers";
}

function buttonIcon(button) {
  return button.icon || defaultIcon(button.action);
}

function buttonLabel(button) {
  return button.label || defaultLabel(button.action);
}

function visualHtml(button) {
  const icon = buttonIcon(button);
  const kind = button.action.kind;
  if (icon === "auto" && (kind === "app" || kind === "website")) return '<img class="tile-icon" alt="">';
  if (icon === "combo" || icon === "auto") return `<b class="glyph-text">${escapeText(kind === "combo" ? comboText(button.action) : buttonLabel(button).slice(0, 3))}</b>`;
  if (icon === "esc") return '<b class="glyph-text">esc</b>';
  return `<svg class="glyph"><use href="#g-${escapeText(icon)}"/></svg>`;
}

function colorStyle(button) {
  const color = COLORS[button.color] || "";
  return color ? ` style="background:${color}"` : "";
}

function colorClass(button) {
  if (button.color === "white") return " primary";
  return COLORS[button.color] ? " colored" : "";
}

function dataAttributes(area, index, button) {
  const builtinName = button.action.kind === "builtin" ? ` data-builtin="${escapeText(button.action.name)}"` : "";
  return `data-area="${area}" data-index="${index}"${builtinName} aria-label="${escapeText(buttonLabel(button))}"`;
}

function renderButtons() {
  buttonBar.innerHTML = buttonLayout.bar.map((button, index) => {
    const divider = BAR_DIVIDERS_BEFORE.includes(index) ? '<span class="bar-divider"></span>' : "";
    const tint = COLORS[button.color] ? ` style="color:${COLORS[button.color]}"` : "";
    return `${divider}<button class="slot" ${dataAttributes("bar", index, button)}${tint}>${visualHtml(button)}</button>`;
  }).join("");
  const labelled = buttonLayout.keys.map((button, index) => `<button class="labelled slot" ${dataAttributes("keys", index, button)}><span class="key${colorClass(button)}"${colorStyle(button)}>${visualHtml(button)}</span><small>${escapeText(buttonLabel(button))}</small></button>`);
  const round = buttonLayout.round.map((button, index) => `<button class="key slot${colorClass(button)}${button.action.name === "drag" ? " hold" : ""}" ${dataAttributes("round", index, button)}${colorStyle(button)}>${visualHtml(button)}</button>`);
  const volume = '<div class="volume"><button data-volume="volume_up" aria-label="Volume up"><svg class="glyph"><use href="#g-plus"/></svg></button><hr><button data-volume="volume_down" aria-label="Volume down"><svg class="glyph"><use href="#g-minus"/></svg></button></div>';
  buttonKeys.innerHTML = [...labelled, ...round.slice(0, 3), volume, ...round.slice(3)].join("");
  const deckTiles = buttonLayout.deck.map((button, index) => `<button class="tile deck-tile slot${colorClass(button)}${BUILTIN_ACTIONS[button.action.name] && BUILTIN_ACTIONS[button.action.name].danger && button.action.kind === "builtin" ? " danger" : ""}" ${dataAttributes("deck", index, button)}${colorStyle(button)}><i class="delete-badge" data-delete="${index}" aria-label="Delete">−</i>${visualHtml(button)}<span>${escapeText(buttonLabel(button))}</span></button>`);
  const addTile = customizing ? '<button class="tile add-tile" id="add-deck-button"><svg class="glyph"><use href="#g-plus"/></svg><span>Add Button</span></button>' : "";
  deckGrid.innerHTML = deckTiles.join("") + addTile;
  const tileCount = deckTiles.length + (customizing ? 1 : 0);
  const rows = Math.max(1, Math.ceil(tileCount / 3));
  deckGrid.style.gridTemplateRows = rows <= DECK_FILL_ROWS ? `repeat(${rows}, minmax(0, 1fr))` : "";
  deckGrid.classList.toggle("scrolling-deck", rows > DECK_FILL_ROWS);
  document.querySelectorAll(".slot").forEach(element => {
    const button = buttonAt(element.dataset.area, Number(element.dataset.index));
    if (button && buttonIcon(button) === "auto" && (button.action.kind === "app" || button.action.kind === "website")) {
      const isApp = button.action.kind === "app";
      showTileIcon(element, tileIconSources(isApp ? "app" : "site", isApp ? button.action.name : button.action.url), buttonLabel(button));
    }
    bindSlot(element);
  });
  buttonKeys.querySelectorAll("[data-volume]").forEach(element => bindRepeating(element, () => {
    if (!customizing) send({ type: "media", name: element.dataset.volume });
  }));
  markKeyboardButtons(document.activeElement === keyboardInput);
}

function buttonAt(area, index) {
  return (buttonLayout[area] || [])[index];
}

function runButton(button) {
  const action = button.action;
  if (action.kind === "builtin" && BUILTIN_ACTIONS[action.name] && BUILTIN_ACTIONS[action.name].run) BUILTIN_ACTIONS[action.name].run();
  if (action.kind === "media") send({ type: "media", name: action.name });
  if (action.kind === "combo") send({ type: "combo", key: action.key, modifiers: action.modifiers || [] });
  if (action.kind === "app") {
    deckAction("openApp", { name: action.name });
    rememberRecent("recentApps", action.name);
  }
  if (action.kind === "website") {
    deckAction("openUrl", { url: action.url });
    rememberRecent("recentSites", action.url);
  }
  if (action.kind === "text") {
    send({ type: "text", value: action.value || "" });
    if (action.pressReturn) send({ type: "key", name: "enter" });
  }
  if (action.kind === "shortcut") deckAction("runShortcut", { name: action.name });
}

function isHold(button) {
  return button.action.kind === "builtin" && button.action.name === "drag";
}

function isRepeating(button) {
  return button.action.kind === "media" && Boolean((MEDIA_ACTIONS[button.action.name] || {}).repeat);
}

function runsOnClick(button, area) {
  if (area === "deck") return true;
  return button.action.kind === "builtin" && Boolean((BUILTIN_ACTIONS[button.action.name] || {}).onClick);
}

function bindSlot(element) {
  const area = element.dataset.area;
  const index = Number(element.dataset.index);
  const current = () => buttonAt(area, index);
  const button = current();
  if (!button) return;
  element.addEventListener("click", event => {
    if (event.target.closest("[data-delete]")) return;
    if (customizing) {
      if (deckDrag && deckDrag.moved) return;
      haptic();
      openButtonEditor(area, index);
      return;
    }
    if (runsOnClick(current(), area) && !isHold(current()) && !isRepeating(current())) {
      haptic();
      runButton(current());
    }
  });
  element.addEventListener("contextmenu", event => event.preventDefault());
  if (isHold(button)) {
    let holding = false;
    bindPress(element, () => {
      if (customizing) return;
      holding = true;
      startHoldDrag();
    }, () => {
      if (!holding) return;
      holding = false;
      endHoldDrag();
    });
  } else if (isRepeating(button)) {
    bindRepeating(element, () => { if (!customizing) runButton(current()); });
  } else if (!runsOnClick(button, area)) {
    element.addEventListener("pointerdown", event => {
      if (customizing) return;
      event.preventDefault();
      element.classList.add("pressed");
      haptic();
      runButton(current());
    });
    ["pointerup", "pointercancel", "pointerleave"].forEach(type => element.addEventListener(type, () => element.classList.remove("pressed")));
  } else {
    element.addEventListener("pointerdown", () => { if (!customizing) element.classList.add("pressed"); });
    ["pointerup", "pointercancel", "pointerleave"].forEach(type => element.addEventListener(type, () => element.classList.remove("pressed")));
  }
}

function setCustomizing(active) {
  customizing = active;
  document.body.classList.toggle("customizing", active);
  customizeBanner.hidden = !active;
  document.getElementById("deck-edit-button").textContent = active ? "Done" : "Edit";
  if (active) keyboardInput.blur();
  renderButtons();
  refreshPadState();
}

document.getElementById("customize-button").addEventListener("click", () => {
  haptic();
  setSheetOpen(false);
  setCustomizing(true);
});
document.getElementById("customize-done").addEventListener("click", () => {
  haptic();
  setCustomizing(false);
});
document.getElementById("deck-edit-button").addEventListener("click", () => {
  haptic();
  setCustomizing(!customizing);
});
document.getElementById("reset-buttons-button").addEventListener("click", () => {
  if (!confirm("Put every button back the way it came?")) return;
  haptic();
  buttonLayout = freshDefaults();
  saveButtonLayout();
  renderButtons();
  showNotice("Buttons reset");
});

deckGrid.addEventListener("click", event => {
  const deleter = event.target.closest("[data-delete]");
  if (deleter && customizing) {
    haptic();
    buttonLayout.deck.splice(Number(deleter.dataset.delete), 1);
    saveButtonLayout();
    renderButtons();
    return;
  }
  if (event.target.closest("#add-deck-button")) {
    haptic();
    openButtonEditor("deck", null);
  }
});

function deckHasButton(kind, value) {
  return buttonLayout.deck.some(button => button.action.kind === kind && (kind === "app" ? button.action.name : button.action.url) === value);
}

function toggleDeckButton(kind, value) {
  haptic();
  if (deckHasButton(kind, value)) {
    buttonLayout.deck = buttonLayout.deck.filter(button => !(button.action.kind === kind && (kind === "app" ? button.action.name : button.action.url) === value));
    showNotice("Removed from the Actions page");
  } else {
    const action = kind === "app" ? { kind, name: value } : { kind, url: value };
    buttonLayout.deck.push({ id: newButtonId(), label: "", icon: "", color: "gray", action });
    showNotice("Added to the Actions page");
  }
  saveButtonLayout();
  renderButtons();
  if (kind === "app") renderAppList(installedApps);
  else renderSiteList();
}

deckGrid.addEventListener("touchstart", event => {
  if (!customizing || event.touches.length > 1 || event.target.closest("[data-delete]")) return;
  const tile = event.target.closest(".deck-tile");
  if (!tile) return;
  const touch = event.touches[0];
  deckDrag = { tile, startX: touch.clientX, startY: touch.clientY, started: false, moved: false, slot: null, offsetX: 0, offsetY: 0 };
  const drag = deckDrag;
  drag.timer = setTimeout(() => { if (deckDrag === drag && !drag.started) beginDeckDrag(drag.startX, drag.startY); }, DRAG_DELAY_MS);
}, { passive: true });

function beginDeckDrag(clientX, clientY) {
  const drag = deckDrag;
  drag.started = true;
  drag.startLeft = drag.tile.offsetLeft;
  drag.startTop = drag.tile.offsetTop;
  drag.startPoint = contentPoint(clientX, clientY);
  drag.slot = document.createElement("div");
  drag.slot.className = "drop-slot";
  drag.tile.style.width = `${drag.tile.offsetWidth}px`;
  drag.tile.style.height = `${drag.tile.offsetHeight}px`;
  drag.tile.before(drag.slot);
  drag.tile.classList.add("dragging");
  moveDeckTile(clientX, clientY);
  haptic();
}

function moveDeckTile(clientX, clientY) {
  const drag = deckDrag;
  const [contentX, contentY] = contentPoint(clientX, clientY);
  drag.tile.style.left = `${drag.startLeft + contentX - drag.startPoint[0]}px`;
  drag.tile.style.top = `${drag.startTop + contentY - drag.startPoint[1]}px`;
  const target = document.elementFromPoint(clientX, clientY);
  const over = target && target.closest(".deck-tile:not(.dragging)");
  if (!over) return;
  const overBox = over.getBoundingClientRect();
  const [overX] = contentPoint(overBox.left + overBox.width / 2, overBox.top + overBox.height / 2);
  if (contentX < overX) over.before(drag.slot);
  else over.after(drag.slot);
}

deckGrid.addEventListener("touchmove", event => {
  if (!deckDrag) return;
  const touch = event.touches[0];
  if (!deckDrag.started) {
    if (Math.hypot(touch.clientX - deckDrag.startX, touch.clientY - deckDrag.startY) <= DRAG_SLOP_PX) return;
    clearTimeout(deckDrag.timer);
    beginDeckDrag(touch.clientX, touch.clientY);
  }
  event.preventDefault();
  deckDrag.moved = true;
  moveDeckTile(touch.clientX, touch.clientY);
}, { passive: false });

function endDeckDrag() {
  if (!deckDrag) return;
  const drag = deckDrag;
  clearTimeout(drag.timer);
  if (drag.started) {
    drag.slot.replaceWith(drag.tile);
    const order = [...deckGrid.querySelectorAll(".deck-tile")].map(tile => Number(tile.dataset.index));
    buttonLayout.deck = order.map(index => buttonLayout.deck[index]).filter(Boolean);
    saveButtonLayout();
    renderButtons();
  }
  setTimeout(() => { if (deckDrag === drag) deckDrag = null; }, 0);
}

deckGrid.addEventListener("touchend", endDeckDrag);
deckGrid.addEventListener("touchcancel", endDeckDrag);

function optionList(values, selected, labelOf) {
  return values.map(value => `<option value="${escapeText(value)}"${value === selected ? " selected" : ""}>${escapeText(labelOf ? labelOf(value) : value)}</option>`).join("");
}

function actionFields(action) {
  if (action.kind === "builtin") {
    return `<p class="editor-label">Action</p><select class="field" id="editor-builtin">${optionList(Object.keys(BUILTIN_ACTIONS), action.name, name => BUILTIN_ACTIONS[name].label + (name === "openAppPicker" || name === "openWebsitePicker" ? " (choose each time)" : ""))}</select>`;
  }
  if (action.kind === "media") {
    return `<p class="editor-label">Media</p><select class="field" id="editor-media">${optionList(Object.keys(MEDIA_ACTIONS), action.name, name => MEDIA_ACTIONS[name].label)}</select>`;
  }
  if (action.kind === "combo") {
    const chips = MODIFIER_NAMES.map(name => `<button class="chip" data-modifier="${name}" aria-pressed="${(action.modifiers || []).includes(name)}" aria-label="${name}">${MODIFIER_SYMBOLS[name]}</button>`).join("");
    return `<p class="editor-label">Keys</p><div class="chips">${chips}</div><select class="field" id="editor-key">${optionList(COMBO_KEYS, action.key || "a", key => KEY_LABELS[key] || key.toUpperCase())}</select>`;
  }
  if (action.kind === "app") {
    const names = installedApps.length ? installedApps : (action.name ? [action.name] : []);
    return `<p class="editor-label">App</p><select class="field" id="editor-app">${names.length ? optionList(names, action.name) : '<option value="">Loading apps…</option>'}</select>`;
  }
  if (action.kind === "website") {
    return `<p class="editor-label">Website</p><input class="field" id="editor-url" type="text" inputmode="url" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="example.com" value="${escapeText(action.url || "")}">`;
  }
  if (action.kind === "text") {
    return `<p class="editor-label">Text to type</p><textarea class="field" id="editor-text" maxlength="1000" placeholder="Hello!">${escapeText(action.value || "")}</textarea><label class="check-row"><input type="checkbox" id="editor-return"${action.pressReturn ? " checked" : ""}> Press Return after typing</label>`;
  }
  const names = macShortcutNames || (action.name ? [action.name] : []);
  const placeholder = macShortcutNames === null ? "Loading Shortcuts…" : "No Shortcuts on this Mac";
  return `<p class="editor-label">Shortcut on the Mac</p><select class="field" id="editor-shortcut">${names.length ? optionList(names, action.name) : `<option value="">${placeholder}</option>`}</select>`;
}

function iconChoices(draft) {
  const choices = [];
  if (draft.action.kind === "app" || draft.action.kind === "website") choices.push("auto");
  if (draft.action.kind === "combo") choices.push("combo");
  const current = buttonIcon(draft);
  const glyphs = [...new Set([defaultIcon(draft.action), ...ICON_CHOICES])].filter(icon => icon !== "auto" && icon !== "combo");
  return [...choices, ...glyphs].map(icon => {
    const inner = icon === "auto" ? (draft.action.kind === "app" ? "App" : "Site") : icon === "combo" ? "⌘K" : icon === "esc" ? "esc" : `<svg class="glyph"><use href="#g-${icon}"/></svg>`;
    return `<button class="icon-choice" data-icon="${icon}" aria-pressed="${icon === current}" aria-label="${icon} icon">${inner}</button>`;
  }).join("");
}

function editorHtml(draft, area, isNew) {
  const kinds = optionList(Object.keys(ACTION_KINDS), draft.action.kind, kind => ACTION_KINDS[kind]);
  const colors = Object.entries(COLORS).map(([name, value]) => `<button class="color-choice${name === "white" ? " white" : ""}" data-color="${name}" aria-pressed="${(draft.color || "gray") === name}" aria-label="${name}" style="${value ? `background:${value}` : ""}"></button>`).join("");
  const extra = area === "deck"
    ? (isNew ? "" : '<button class="big-button danger" id="editor-delete">Delete Button</button>')
    : '<button class="big-button" id="editor-reset">Reset to Default</button>';
  return `<div class="editor">
    <p class="editor-label">Does</p><select class="field" id="editor-kind">${kinds}</select>
    <div class="editor" id="editor-fields" style="padding:0">${actionFields(draft.action)}</div>
    <p class="editor-label">Name</p><input class="field" id="editor-label" type="text" maxlength="40" placeholder="${escapeText(defaultLabel(draft.action))}" value="${escapeText(draft.label || "")}">
    <p class="editor-label">Icon</p><div class="icon-grid" id="editor-icons">${iconChoices(draft)}</div>
    <p class="editor-label">Colour</p><div class="color-row" id="editor-colors">${colors}</div>
    <div class="editor-actions"><button class="primary-button" id="editor-save">${isNew ? "Add Button" : "Save"}</button><button class="big-button" id="editor-test">Try It</button>${extra}</div>
  </div>`;
}

function readEditorFields() {
  const action = editorDraft.action;
  const value = id => { const element = document.getElementById(id); return element ? element.value : ""; };
  if (action.kind === "builtin") action.name = value("editor-builtin") || action.name;
  if (action.kind === "media") action.name = value("editor-media") || action.name;
  if (action.kind === "combo") {
    action.key = value("editor-key") || "a";
    action.modifiers = [...document.querySelectorAll("[data-modifier][aria-pressed=true]")].map(chip => chip.dataset.modifier);
  }
  if (action.kind === "app") action.name = value("editor-app");
  if (action.kind === "website") action.url = websiteAddress(value("editor-url")) || "";
  if (action.kind === "text") {
    action.value = value("editor-text");
    const returnBox = document.getElementById("editor-return");
    action.pressReturn = Boolean(returnBox && returnBox.checked);
  }
  if (action.kind === "shortcut") action.name = value("editor-shortcut");
  editorDraft.label = value("editor-label").trim();
}

function refreshEditor() {
  if (!editorDraft || !document.getElementById("editor-fields")) return;
  readEditorFields();
  document.getElementById("editor-fields").innerHTML = actionFields(editorDraft.action);
  document.getElementById("editor-icons").innerHTML = iconChoices(editorDraft);
  document.getElementById("editor-label").placeholder = defaultLabel(editorDraft.action);
}

function refreshEditorOptions() {
  if (!editorDraft || !document.getElementById("editor-fields")) return;
  const kind = editorDraft.action.kind;
  if (kind !== "app" && kind !== "shortcut") return;
  readEditorFields();
  if (kind === "app" && !editorDraft.action.name && installedApps.length) editorDraft.action.name = installedApps[0];
  if (kind === "shortcut" && !editorDraft.action.name && macShortcutNames && macShortcutNames.length) editorDraft.action.name = macShortcutNames[0];
  document.getElementById("editor-fields").innerHTML = actionFields(editorDraft.action);
  document.getElementById("editor-label").placeholder = defaultLabel(editorDraft.action);
}

function receiveShortcutNames(names) {
  macShortcutNames = Array.isArray(names) ? names : [];
  refreshEditorOptions();
}

function startingAction(kind) {
  if (kind === "builtin") return { kind, name: "missionControl" };
  if (kind === "media") return { kind, name: "play_pause" };
  if (kind === "combo") return { kind, key: "c", modifiers: ["command"] };
  if (kind === "app") return { kind, name: installedApps[0] || "" };
  if (kind === "shortcut") return { kind, name: (macShortcutNames || [])[0] || "" };
  return { kind };
}

function openButtonEditor(area, index) {
  const existing = index === null ? null : buttonAt(area, index);
  const isNew = !existing;
  editorTarget = { area, index };
  editorDraft = existing
    ? JSON.parse(JSON.stringify(existing))
    : { id: newButtonId(), label: "", icon: "", color: "gray", action: { kind: "app", name: installedApps[0] || "" } };
  openActionSheet(isNew ? "New Button" : "Edit Button", editorHtml(editorDraft, area, isNew));
  if (!installedApps.length) deckAction("listApps");
  if (macShortcutNames === null) deckAction("listShortcuts");
  const sheet = document.getElementById("action-body");
  sheet.onchange = event => {
    if (event.target.id === "editor-kind") {
      readEditorFields();
      editorDraft.action = startingAction(event.target.value);
      editorDraft.icon = "";
      refreshEditor();
    } else if (["editor-key", "editor-app", "editor-shortcut", "editor-media", "editor-builtin"].includes(event.target.id)) {
      editorDraft.icon = editorDraft.icon === defaultIcon(editorDraft.action) ? "" : editorDraft.icon;
      refreshEditor();
    }
  };
  sheet.onclick = event => {
    const chip = event.target.closest("[data-modifier]");
    if (chip) {
      haptic();
      chip.setAttribute("aria-pressed", String(chip.getAttribute("aria-pressed") !== "true"));
      refreshEditor();
      return;
    }
    const iconChoice = event.target.closest("[data-icon]");
    if (iconChoice) {
      haptic();
      editorDraft.icon = iconChoice.dataset.icon;
      document.querySelectorAll("[data-icon]").forEach(choice => choice.setAttribute("aria-pressed", String(choice === iconChoice)));
      return;
    }
    const colorChoice = event.target.closest("[data-color]");
    if (colorChoice) {
      haptic();
      editorDraft.color = colorChoice.dataset.color;
      document.querySelectorAll("[data-color]").forEach(choice => choice.setAttribute("aria-pressed", String(choice === colorChoice)));
      return;
    }
    if (event.target.closest("#editor-save")) saveEditor();
    if (event.target.closest("#editor-test")) {
      haptic();
      readEditorFields();
      if (isHold(editorDraft)) showNotice("Hold to Drag works on the button itself");
      else runButton(editorDraft);
    }
    if (event.target.closest("#editor-delete")) {
      haptic();
      buttonLayout.deck.splice(editorTarget.index, 1);
      saveButtonLayout();
      closeButtonEditor();
    }
    if (event.target.closest("#editor-reset")) {
      haptic();
      const fallback = DEFAULT_LAYOUT[editorTarget.area][editorTarget.index];
      buttonLayout[editorTarget.area][editorTarget.index] = { ...JSON.parse(JSON.stringify(fallback)), id: newButtonId() };
      saveButtonLayout();
      closeButtonEditor();
    }
  };
}

function saveEditor() {
  readEditorFields();
  const action = editorDraft.action;
  const missing = (action.kind === "app" && !action.name) || (action.kind === "website" && !action.url) || (action.kind === "text" && !action.value) || (action.kind === "shortcut" && !action.name);
  if (missing) {
    showNotice("Fill in what the button should do");
    return;
  }
  haptic();
  const button = { ...editorDraft };
  if (button.icon === defaultIcon(action)) button.icon = "";
  const { area, index } = editorTarget;
  if (index === null) buttonLayout[area].push(button);
  else buttonLayout[area][index] = button;
  saveButtonLayout();
  closeButtonEditor();
}

function clearEditor() {
  editorDraft = null;
  editorTarget = null;
  const sheet = document.getElementById("action-body");
  sheet.onchange = null;
  sheet.onclick = null;
}

function closeButtonEditor() {
  clearEditor();
  closeActionSheet();
  renderButtons();
}

[document.getElementById("action-cancel"), document.getElementById("action-scrim")].forEach(element => element.addEventListener("click", () => {
  if (editorDraft) clearEditor();
}));

const WIDGET_BUILTINS = ["missionControl", "showDesktop", "screenshot", "record", "stopRecording", "lock", "escape", "return", "fullscreen", "browserBack", "browserForward", "previousTab", "nextTab", "previousDesktop", "nextDesktop", "closeWindow", "center", "rightClick"];

function widgetCapable(button) {
  if (button.action.kind === "builtin") return WIDGET_BUILTINS.includes(button.action.name);
  return true;
}

function widgetCandidates() {
  const mediaButtons = Object.keys(MEDIA_ACTIONS).map(name => ({ label: "", action: { kind: "media", name } }));
  const all = [...mediaButtons, ...buttonLayout.deck, ...buttonLayout.keys, ...buttonLayout.round, ...buttonLayout.bar].filter(widgetCapable);
  const seen = new Set();
  return all.filter(button => {
    const key = JSON.stringify(button.action);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function widgetLink(button) {
  const action = { ...button.action };
  return `/api/widget-shortcut?token=${encodeURIComponent(token)}&name=${encodeURIComponent(buttonLabel(button))}&action=${encodeURIComponent(JSON.stringify(action))}`;
}

function openWidgetSheet() {
  const rows = widgetCandidates().map((button, index) => listButton(`data-widget="${index}"`, buttonLabel(button), "Add to Shortcuts")).join("");
  openActionSheet("Home Screen Widget", `<div class="widget-steps">
    <p><b>1.</b> Once: install <a href="/remote.crt">this Mac's certificate</a>, then turn it on in Settings → General → About → Certificate Trust Settings. Shortcuts needs it to reach your Mac.</p>
    <p><b>2.</b> Tap a button below, then <b>Open in Shortcuts → Add Shortcut</b>. Repeat for each button you want.</p>
    <p><b>3.</b> Touch and hold the Home Screen → <b>Edit → Add Widget → Shortcuts</b>, pick a size, then tap the widget to choose your Mac Remote shortcuts. They also work in Control Center and on the Lock Screen.</p>
  </div><div class="list" id="widget-list">${rows}</div>`);
  const candidates = widgetCandidates();
  document.getElementById("widget-list").addEventListener("click", event => {
    const row = event.target.closest("[data-widget]");
    if (!row) return;
    haptic();
    showNotice("Making the shortcut on your Mac…");
    window.location.href = widgetLink(candidates[Number(row.dataset.widget)]);
  });
}

document.getElementById("widget-button").addEventListener("click", () => {
  haptic();
  setSheetOpen(false);
  openWidgetSheet();
});

renderButtons();
