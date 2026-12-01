const customGrid = document.getElementById("custom-grid");
const customEditButton = document.getElementById("custom-edit-button");
const CUSTOM_DRAG_DELAY_MS = 160;
const CUSTOM_DRAG_SLOP_PX = 8;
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
  combo: "Keyboard Shortcut",
  app: "Open App",
  website: "Open Website",
  text: "Type Text",
  shortcut: "Run a Mac Shortcut",
  media: "Media & Volume",
  system: "Mac Action",
};
const MEDIA_ACTIONS = {
  play_pause: { label: "Play / Pause", icon: "play-circle" },
  next: { label: "Next", icon: "next" },
  previous: { label: "Previous", icon: "previous" },
  volume_up: { label: "Volume Up", icon: "plus" },
  volume_down: { label: "Volume Down", icon: "minus" },
  mute: { label: "Mute", icon: "mute" },
};
const SYSTEM_ACTIONS = {
  missionControl: { label: "Mission Control", icon: "mission", run: () => deckAction("missionControl") },
  showDesktop: { label: "Show Desktop", icon: "desktop", run: () => deckAction("showDesktop") },
  screenshot: { label: "Screenshot", icon: "screenshot", run: () => send({ type: "shortcut", name: "screenshot" }) },
  record: { label: "Record Screen", icon: "record", run: () => send({ type: "shortcut", name: "record_screen" }) },
  stopRecording: { label: "Stop Recording", icon: "stop", run: () => send({ type: "shortcut", name: "stop_recording" }) },
  lock: { label: "Lock Screen", icon: "lock", run: () => send({ type: "combo", key: "q", modifiers: ["control", "command"] }) },
};
const ICON_CHOICES = ["command", "star", "bolt", "heart", "moon", "lock", "text", "music", "layers", "play-circle", "screenshot", "record", "mission", "desktop", "globe", "apps", "find", "keyboard", "return", "mute", "fullscreen", "close", "quit", "remote"];
const COLORS = { gray: "", blue: "#0a84ff", green: "#30d158", orange: "#ff9f0a", red: "#ff453a", purple: "#bf5af2", pink: "#ff375f", teal: "#40c8e0", indigo: "#5e5ce6" };
let customButtons = loadCustomButtons();
let customEditing = false;
let macShortcutNames = null;
let editorDraft = null;
let customDrag = null;

function loadCustomButtons() {
  const stored = readList("customButtons", []);
  return stored.filter(button => button && typeof button.id === "string" && button.action && ACTION_KINDS[button.action.kind]);
}

function saveCustomButtons() {
  saveList("customButtons", customButtons);
}

function keySymbol(key) {
  if (KEY_SYMBOLS[key]) return KEY_SYMBOLS[key];
  return key.length === 1 ? key.toUpperCase() : key.toUpperCase();
}

function comboText(action) {
  return MODIFIER_NAMES.filter(name => (action.modifiers || []).includes(name)).map(name => MODIFIER_SYMBOLS[name]).join("") + keySymbol(action.key || "");
}

function defaultLabel(action) {
  if (action.kind === "combo") return comboText(action);
  if (action.kind === "app") return action.name || "App";
  if (action.kind === "website") return siteHost(action.url || "") || "Website";
  if (action.kind === "text") return (action.value || "Text").split("\n")[0].slice(0, 24);
  if (action.kind === "shortcut") return action.name || "Shortcut";
  if (action.kind === "media") return (MEDIA_ACTIONS[action.name] || {}).label || "Media";
  return (SYSTEM_ACTIONS[action.name] || {}).label || "Action";
}

function defaultIcon(action) {
  if (action.kind === "app" || action.kind === "website") return "auto";
  if (action.kind === "combo") return "combo";
  if (action.kind === "text") return "text";
  if (action.kind === "shortcut") return "layers";
  if (action.kind === "media") return (MEDIA_ACTIONS[action.name] || {}).icon || "music";
  return (SYSTEM_ACTIONS[action.name] || {}).icon || "bolt";
}

function tileVisual(button) {
  const icon = button.icon || defaultIcon(button.action);
  if (icon === "auto" && (button.action.kind === "app" || button.action.kind === "website")) return '<img class="tile-icon" alt="">';
  if (icon === "combo" || (icon === "auto" && button.action.kind === "combo")) return `<b class="tile-combo">${escapeText(comboText(button.action))}</b>`;
  const glyph = icon === "auto" ? defaultIcon(button.action) : icon;
  return `<svg class="glyph"><use href="#g-${escapeText(glyph)}"/></svg>`;
}

function renderCustomPage() {
  customGrid.classList.toggle("editing", customEditing);
  customEditButton.textContent = customEditing ? "Done" : "Edit";
  customEditButton.hidden = customButtons.length === 0 && !customEditing;
  const tiles = customButtons.map(button => {
    const color = COLORS[button.color] || "";
    const style = color ? ` style="background:${color}"` : "";
    const visual = tileVisual(button);
    const label = button.label || (visual.startsWith('<b class="tile-combo"') ? "" : defaultLabel(button.action));
    return `<button class="tile custom-tile${color ? " colored" : ""}" data-custom="${escapeText(button.id)}"${style} aria-label="${escapeText(button.label || defaultLabel(button.action))}"><i class="delete-badge" data-delete="${escapeText(button.id)}" aria-label="Delete">−</i>${visual}${label ? `<span>${escapeText(label)}</span>` : ""}</button>`;
  });
  const hint = customButtons.length === 0 ? '<p class="custom-empty">Make buttons for anything: keyboard shortcuts, apps, websites, text snippets, media keys, or your Mac\'s Shortcuts.</p>' : "";
  customGrid.innerHTML = tiles.join("") + '<button class="tile add-tile" id="add-custom-button"><svg class="glyph"><use href="#g-plus"/></svg><span>Add Button</span></button>' + hint;
  customButtons.forEach(button => {
    const tile = customGrid.querySelector(`[data-custom="${CSS.escape(button.id)}"]`);
    const icon = button.icon || defaultIcon(button.action);
    if (tile && icon === "auto" && (button.action.kind === "app" || button.action.kind === "website")) {
      const kind = button.action.kind === "app" ? "app" : "site";
      showTileIcon(tile, tileIconSources(kind, button.action.kind === "app" ? button.action.name : button.action.url), button.label || defaultLabel(button.action));
    }
  });
}

function runCustomButton(button) {
  const action = button.action;
  if (action.kind === "combo") send({ type: "combo", key: action.key, modifiers: action.modifiers || [] });
  if (action.kind === "app") deckAction("openApp", { name: action.name });
  if (action.kind === "website") deckAction("openUrl", { url: action.url });
  if (action.kind === "text") {
    send({ type: "text", value: action.value || "" });
    if (action.pressReturn) send({ type: "key", name: "enter" });
  }
  if (action.kind === "shortcut") deckAction("runShortcut", { name: action.name });
  if (action.kind === "media") send({ type: "media", name: action.name });
  if (action.kind === "system" && SYSTEM_ACTIONS[action.name]) SYSTEM_ACTIONS[action.name].run();
}

function setCustomEditing(editing) {
  customEditing = editing;
  renderCustomPage();
}

customEditButton.addEventListener("click", () => {
  haptic();
  setCustomEditing(!customEditing);
});

customGrid.addEventListener("click", event => {
  if (customDrag && customDrag.moved) return;
  const deleter = event.target.closest("[data-delete]");
  if (deleter) {
    haptic();
    customButtons = customButtons.filter(button => button.id !== deleter.dataset.delete);
    saveCustomButtons();
    renderCustomPage();
    return;
  }
  if (event.target.closest("#add-custom-button")) {
    haptic();
    openButtonEditor(null);
    return;
  }
  const tile = event.target.closest("[data-custom]");
  if (!tile) return;
  const button = customButtons.find(item => item.id === tile.dataset.custom);
  if (!button) return;
  haptic();
  if (customEditing) openButtonEditor(button);
  else runCustomButton(button);
});

customGrid.addEventListener("touchstart", event => {
  if (!customEditing || event.touches.length > 1 || event.target.closest("[data-delete]")) return;
  const tile = event.target.closest("[data-custom]");
  if (!tile) return;
  const touch = event.touches[0];
  customDrag = { tile, startX: touch.clientX, startY: touch.clientY, started: false, moved: false, slot: null, offsetX: 0, offsetY: 0 };
  customDrag.timer = setTimeout(() => { if (customDrag && customDrag.tile === tile) beginCustomDrag(touch.clientX, touch.clientY); }, CUSTOM_DRAG_DELAY_MS);
}, { passive: true });

function beginCustomDrag(clientX, clientY) {
  const drag = customDrag;
  const box = drag.tile.getBoundingClientRect();
  drag.started = true;
  drag.offsetX = clientX - box.left;
  drag.offsetY = clientY - box.top;
  drag.slot = document.createElement("div");
  drag.slot.className = "drop-slot";
  drag.tile.before(drag.slot);
  drag.tile.classList.add("dragging");
  drag.tile.style.width = `${box.width}px`;
  drag.tile.style.height = `${box.height}px`;
  moveDraggedTile(clientX, clientY);
  haptic();
}

function moveDraggedTile(clientX, clientY) {
  const drag = customDrag;
  drag.tile.style.left = `${clientX - drag.offsetX}px`;
  drag.tile.style.top = `${clientY - drag.offsetY}px`;
  const target = document.elementFromPoint(clientX, clientY);
  const over = target && target.closest(".custom-tile:not(.dragging)");
  if (!over || over === drag.slot) return;
  const box = over.getBoundingClientRect();
  if (clientX < box.left + box.width / 2) over.before(drag.slot);
  else over.after(drag.slot);
}

customGrid.addEventListener("touchmove", event => {
  if (!customDrag) return;
  const touch = event.touches[0];
  if (!customDrag.started) {
    if (Math.hypot(touch.clientX - customDrag.startX, touch.clientY - customDrag.startY) > CUSTOM_DRAG_SLOP_PX) {
      clearTimeout(customDrag.timer);
      beginCustomDrag(touch.clientX, touch.clientY);
    } else {
      return;
    }
  }
  event.preventDefault();
  customDrag.moved = true;
  moveDraggedTile(touch.clientX, touch.clientY);
}, { passive: false });

function endCustomDrag() {
  if (!customDrag) return;
  const drag = customDrag;
  clearTimeout(drag.timer);
  if (drag.started) {
    drag.slot.replaceWith(drag.tile);
    drag.tile.classList.remove("dragging");
    drag.tile.removeAttribute("style");
    const order = [...customGrid.querySelectorAll("[data-custom]")].map(tile => tile.dataset.custom);
    customButtons = order.map(id => customButtons.find(button => button.id === id)).filter(Boolean);
    saveCustomButtons();
    renderCustomPage();
  }
  setTimeout(() => { if (customDrag === drag) customDrag = null; }, 0);
}

customGrid.addEventListener("touchend", endCustomDrag);
customGrid.addEventListener("touchcancel", endCustomDrag);

function newButtonId() {
  return `button-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

function optionList(values, selected, labelOf) {
  return values.map(value => `<option value="${escapeText(value)}"${value === selected ? " selected" : ""}>${escapeText(labelOf ? labelOf(value) : value)}</option>`).join("");
}

function actionFields(action) {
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
  if (action.kind === "shortcut") {
    const names = macShortcutNames || (action.name ? [action.name] : []);
    const placeholder = macShortcutNames === null ? "Loading Shortcuts…" : "No Shortcuts on this Mac";
    return `<p class="editor-label">Shortcut on the Mac</p><select class="field" id="editor-shortcut">${names.length ? optionList(names, action.name) : `<option value="">${placeholder}</option>`}</select>`;
  }
  if (action.kind === "media") {
    return `<p class="editor-label">Media</p><select class="field" id="editor-media">${optionList(Object.keys(MEDIA_ACTIONS), action.name, name => MEDIA_ACTIONS[name].label)}</select>`;
  }
  return `<p class="editor-label">Action</p><select class="field" id="editor-system">${optionList(Object.keys(SYSTEM_ACTIONS), action.name, name => SYSTEM_ACTIONS[name].label)}</select>`;
}

function iconChoices(draft) {
  const choices = [];
  if (draft.action.kind === "app" || draft.action.kind === "website") choices.push("auto");
  if (draft.action.kind === "combo") choices.push("combo");
  const current = draft.icon || defaultIcon(draft.action);
  const glyphs = [...new Set([defaultIcon(draft.action), ...ICON_CHOICES])].filter(icon => icon !== "auto" && icon !== "combo");
  return [...choices, ...glyphs].map(icon => {
    const inner = icon === "auto" ? (draft.action.kind === "app" ? "App" : "Site") : icon === "combo" ? "⌘K" : `<svg class="glyph"><use href="#g-${icon}"/></svg>`;
    return `<button class="icon-choice" data-icon="${icon}" aria-pressed="${icon === current}" aria-label="${icon} icon">${inner}</button>`;
  }).join("");
}

function editorHtml(draft) {
  const kinds = optionList(Object.keys(ACTION_KINDS), draft.action.kind, kind => ACTION_KINDS[kind]);
  const colors = Object.entries(COLORS).map(([name, value]) => `<button class="color-choice" data-color="${name}" aria-pressed="${(draft.color || "gray") === name}" aria-label="${name}" style="${value ? `background:${value}` : ""}"></button>`).join("");
  return `<div class="editor">
    <p class="editor-label">Does</p><select class="field" id="editor-kind">${kinds}</select>
    <div class="editor" id="editor-fields" style="padding:0">${actionFields(draft.action)}</div>
    <p class="editor-label">Name</p><input class="field" id="editor-label" type="text" maxlength="40" placeholder="${escapeText(defaultLabel(draft.action))}" value="${escapeText(draft.label || "")}">
    <p class="editor-label">Icon</p><div class="icon-grid" id="editor-icons">${iconChoices(draft)}</div>
    <p class="editor-label">Colour</p><div class="color-row" id="editor-colors">${colors}</div>
    <div class="editor-actions"><button class="primary-button" id="editor-save">${draft.isNew ? "Add Button" : "Save"}</button>${draft.isNew ? "" : '<button class="big-button" id="editor-test">Try It</button><button class="big-button danger" id="editor-delete">Delete Button</button>'}</div>
  </div>`;
}

function readEditorFields() {
  const action = editorDraft.action;
  const value = id => { const element = document.getElementById(id); return element ? element.value : ""; };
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
  if (action.kind === "media") action.name = value("editor-media") || "play_pause";
  if (action.kind === "system") action.name = value("editor-system") || "missionControl";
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
  if (kind === "app" || kind === "shortcut") {
    readEditorFields();
    if (kind === "app" && !editorDraft.action.name && installedApps.length) editorDraft.action.name = installedApps[0];
    if (kind === "shortcut" && !editorDraft.action.name && macShortcutNames && macShortcutNames.length) editorDraft.action.name = macShortcutNames[0];
    document.getElementById("editor-fields").innerHTML = actionFields(editorDraft.action);
    document.getElementById("editor-label").placeholder = defaultLabel(editorDraft.action);
  }
}

function receiveShortcutNames(names) {
  macShortcutNames = Array.isArray(names) ? names : [];
  refreshEditorOptions();
}

function startingAction(kind) {
  if (kind === "combo") return { kind, key: "c", modifiers: ["command"] };
  if (kind === "media") return { kind, name: "play_pause" };
  if (kind === "system") return { kind, name: "missionControl" };
  if (kind === "app") return { kind, name: installedApps[0] || "" };
  if (kind === "shortcut") return { kind, name: (macShortcutNames || [])[0] || "" };
  return { kind };
}

function openButtonEditor(button) {
  editorDraft = button
    ? { ...JSON.parse(JSON.stringify(button)), isNew: false }
    : { id: newButtonId(), label: "", icon: "", color: "gray", action: startingAction("combo"), isNew: true };
  openActionSheet(button ? "Edit Button" : "New Button", editorHtml(editorDraft));
  if (!installedApps.length) deckAction("listApps");
  if (macShortcutNames === null) deckAction("listShortcuts");
  const sheet = document.getElementById("action-body");
  sheet.onchange = event => {
    if (event.target.id === "editor-kind") {
      readEditorFields();
      editorDraft.action = startingAction(event.target.value);
      editorDraft.icon = "";
      refreshEditor();
    } else if (["editor-key", "editor-app", "editor-shortcut", "editor-media", "editor-system"].includes(event.target.id)) {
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
      runCustomButton(editorDraft);
    }
    if (event.target.closest("#editor-delete")) {
      haptic();
      customButtons = customButtons.filter(item => item.id !== editorDraft.id);
      saveCustomButtons();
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
  const { isNew, ...button } = editorDraft;
  if (button.icon === defaultIcon(action)) button.icon = "";
  const index = customButtons.findIndex(item => item.id === button.id);
  if (index >= 0) customButtons[index] = button;
  else customButtons.push(button);
  saveCustomButtons();
  closeButtonEditor();
}

function closeButtonEditor() {
  editorDraft = null;
  const sheet = document.getElementById("action-body");
  sheet.onchange = null;
  sheet.onclick = null;
  closeActionSheet();
  renderCustomPage();
}

[document.getElementById("action-cancel"), document.getElementById("action-scrim")].forEach(element => element.addEventListener("click", () => {
  if (!editorDraft) return;
  const sheet = document.getElementById("action-body");
  sheet.onchange = null;
  sheet.onclick = null;
  editorDraft = null;
}));

renderCustomPage();
